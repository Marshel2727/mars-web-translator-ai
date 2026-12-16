"""GPU VRAM hardware and process telemetry helpers for live evaluation."""

from __future__ import annotations

import subprocess
import sys
import threading


def query_nvidia_smi_vram() -> dict[str, float] | None:
    """Query total, used, and free GPU VRAM (MiB) via nvidia-smi."""
    run_kwargs: dict[str, object] = {
        "capture_output": True,
        "text": True,
        "check": False,
        "timeout": 3.0,
    }
    if sys.platform == "win32":
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.total,memory.used,memory.free",
                "--format=csv,noheader,nounits",
            ],
            **run_kwargs,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    for line in proc.stdout.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        try:
            total_mb = float(parts[0])
            used_mb = float(parts[1])
            free_mb = float(parts[2])
        except ValueError:
            continue
        if total_mb > 0:
            return {
                "total_mb": round(total_mb, 1),
                "used_mb": round(used_mb, 1),
                "free_mb": round(free_mb, 1),
            }
    return None


def query_ollama_process_vram_mb() -> float | None:
    """Query Windows WDDM Dedicated GPU Memory (MiB) used by Ollama processes."""
    if sys.platform != "win32":
        return None
    ps_cmd = (
        "$pids = @(Get-Process -ErrorAction SilentlyContinue | "
        "Where-Object { $_.ProcessName -match '^(ollama|llama-server)' } | "
        "Select-Object -ExpandProperty Id); "
        "if ($pids.Count -eq 0) { exit 0 }; "
        "$samples = (Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' "
        "-ErrorAction SilentlyContinue).CounterSamples; "
        "$sum = 0.0; "
        "foreach ($s in $samples) { "
        "if ($s.InstanceName -match '^pid_(\\d+)_' -and ($pids -contains [int]$Matches[1])) { "
        "$sum += [double]$s.CookedValue } }; "
        "if ($sum -gt 0) { [math]::Round($sum / 1MB, 1) }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            check=False,
            timeout=5.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    non_empty_lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not non_empty_lines:
        return None
    last_line = non_empty_lines[-1].replace(",", ".")
    try:
        val = float(last_line)
    except ValueError:
        return None
    return round(val, 1) if val > 0 else None


def _resolve_vram_probe(attr: str, fallback: object) -> object:
    mod = sys.modules.get("run_eval")
    if mod is not None and hasattr(mod, attr):
        return getattr(mod, attr)
    return fallback


class _VramMonitor:
    """Background 1 Hz nvidia-smi sampler with zero impact on inference timings."""

    def __init__(self, interval_s: float = 1.0) -> None:
        self.interval_s = interval_s
        self._stop_event = threading.Event()
        self._samples: list[float] = []
        self._total_mb: float | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def _record_sample(self) -> None:
        probe = _resolve_vram_probe("query_nvidia_smi_vram", query_nvidia_smi_vram)
        info = probe()  # type: ignore[operator]
        if not info:
            return
        with self._lock:
            self._samples.append(info["used_mb"])
            if self._total_mb is None:
                self._total_mb = info["total_mb"]

    def _run(self) -> None:
        while not self._stop_event.wait(self.interval_s):
            self._record_sample()

    def start(self) -> None:
        self._record_sample()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> dict[str, float | int | None]:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._record_sample()
        with self._lock:
            samples = list(self._samples)
            total_mb = self._total_mb
        if not samples:
            return {
                "total_mb": total_mb,
                "mean_mb": None,
                "peak_mb": None,
                "sample_count": 0,
            }
        return {
            "total_mb": total_mb,
            "mean_mb": round(sum(samples) / len(samples), 1),
            "peak_mb": round(max(samples), 1),
            "sample_count": len(samples),
        }
