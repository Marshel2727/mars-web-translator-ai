"""Unit tests for the 15 reproducible experiment scripts in scripts/experiments/."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS_DIR = REPO_ROOT / "scripts" / "experiments"

EXPECTED_EXPERIMENT_SCRIPTS = (
    "exp_s1a_qa_off.py",
    "exp_s1b_qa_on.py",
    "exp_s2b_gemma4_2b.py",
    "exp_s2c_qwen35_4b.py",
    "exp_s2d_qwen3_8b.py",
    "exp_s2e_gemma4_12b.py",
    "exp_s3_batch_size_1.py",
    "exp_s3_batch_size_5.py",
    "exp_s3_batch_size_20.py",
    "exp_s4_warm_cache.py",
    "exp_glossary_ablation.py",
    "exp_live_api_ws.py",
    "exp_live_subtitle_vtt.py",
    "exp_live_db_audit.py",
    "build_excel_and_charts.py",
)

DETERMINISTIC_RUN_EVAL_SCRIPTS = (
    "exp_s1a_qa_off.py",
    "exp_s1b_qa_on.py",
    "exp_s2b_gemma4_2b.py",
    "exp_s2c_qwen35_4b.py",
    "exp_s2d_qwen3_8b.py",
    "exp_s2e_gemma4_12b.py",
    "exp_s3_batch_size_1.py",
    "exp_s3_batch_size_5.py",
    "exp_s3_batch_size_20.py",
    "exp_s4_warm_cache.py",
    "exp_glossary_ablation.py",
)

S1_TO_S4_MEASUREMENT_SCRIPTS = (
    "exp_s1a_qa_off.py",
    "exp_s1b_qa_on.py",
    "exp_s2b_gemma4_2b.py",
    "exp_s2c_qwen35_4b.py",
    "exp_s2d_qwen3_8b.py",
    "exp_s2e_gemma4_12b.py",
    "exp_s3_batch_size_1.py",
    "exp_s3_batch_size_5.py",
    "exp_s3_batch_size_20.py",
    "exp_s4_warm_cache.py",
)


def _run_dry_run(script_name: str, extra_args: tuple[str, ...] = ()) -> dict:
    script_path = EXPERIMENTS_DIR / script_name
    assert script_path.exists(), f"Missing experiment script: {script_path}"
    proc = subprocess.run(
        [sys.executable, str(script_path), "--dry-run", *extra_args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"{script_name} --dry-run failed: {proc.stderr}\n{proc.stdout}"
    payload = json.loads(proc.stdout)
    assert isinstance(payload, dict)
    assert payload.get("commands") and payload.get("steps")
    return payload


def _arg_value(args: list[str], flag: str) -> str | None:
    if flag not in args:
        return None
    idx = args.index(flag)
    return args[idx + 1] if idx + 1 < len(args) else None


class TestExperimentScripts:
    @pytest.mark.parametrize("script_name", EXPECTED_EXPERIMENT_SCRIPTS)
    def test_all_15_scripts_exist_and_pass_dry_run(self, script_name: str):
        payload = _run_dry_run(script_name)
        assert len(payload["commands"]) == len(payload["steps"])
        for step in payload["steps"]:
            assert step["command"][1] == step["script"]
            assert step["env"].get("NO_PROXY") == "127.0.0.1,localhost"

    @pytest.mark.parametrize("script_name", DETERMINISTIC_RUN_EVAL_SCRIPTS)
    def test_locked_temperature_and_top_p_on_eval_scripts(self, script_name: str):
        payload = _run_dry_run(script_name)
        for step in payload["steps"]:
            args = step["args"]
            assert _arg_value(args, "--temperature") == "0.0", f"{script_name}: {step['name']}"
            assert _arg_value(args, "--top-p") == "1.0", f"{script_name}: {step['name']}"

    @pytest.mark.parametrize("script_name", S1_TO_S4_MEASUREMENT_SCRIPTS)
    def test_s1_to_s4_measurement_steps_lock_repeats_and_warmup(self, script_name: str):
        payload = _run_dry_run(script_name)
        # For multi-step S4 warm cache, step 1 is warm-fill and final step is timed measurement.
        measure_step = payload["steps"][-1]
        args = measure_step["args"]
        assert _arg_value(args, "--repeats") == "3", f"{script_name}: {measure_step['name']}"
        assert _arg_value(args, "--warmup-batches") == "1", f"{script_name}: {measure_step['name']}"
        assert _arg_value(args, "--shuffle-seed") == "42", f"{script_name}: {measure_step['name']}"

    def test_s4_warm_cache_only_locks_shuffle_seed_on_measurement_step(self):
        payload = _run_dry_run("exp_s4_warm_cache.py")
        assert len(payload["steps"]) == 2
        warm_fill_args = payload["steps"][0]["args"]
        measure_args = payload["steps"][1]["args"]
        assert _arg_value(warm_fill_args, "--shuffle-seed") is None
        assert _arg_value(measure_args, "--shuffle-seed") == "42"

    def test_all_exp_json_outputs_are_unique_and_under_eval_results(self):
        seen_json_outputs: dict[str, str] = {}
        for script_name in EXPECTED_EXPERIMENT_SCRIPTS:
            if not script_name.startswith("exp_"):
                continue
            payload = _run_dry_run(script_name)
            json_outputs = [out for out in payload["outputs"] if out.endswith(".json")]
            assert json_outputs, f"{script_name} declares no .json output"
            for out in json_outputs:
                assert out.startswith("Artikel/eval_results/"), f"{script_name} -> {out}"
                assert out not in seen_json_outputs, (
                    f"Duplicate JSON output {out} in {script_name} and {seen_json_outputs[out]}"
                )
                seen_json_outputs[out] = script_name

    def test_build_excel_and_charts_dry_run_includes_all_three_stages(self):
        payload = _run_dry_run("build_excel_and_charts.py")
        scripts = [step["script"] for step in payload["steps"]]
        assert scripts == [
            "scripts/export_live_db_audit.py",
            "scripts/compare_qa_defects.py",
            "scripts/generate_charts.py",
        ]
        assert payload["steps"][1].get("lock_check") == "Artikel/~$Data_Evaluasi_Bab3_MarsTranslator.xlsx"
        assert all(step["runner"] == "system" for step in payload["steps"])
