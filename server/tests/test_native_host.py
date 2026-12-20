import io
import json
import logging
from pathlib import Path
import struct
import subprocess
import sys
from unittest.mock import MagicMock

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1]
NATIVE_HOST_DIR = Path(__file__).resolve().parents[2] / "native_host"

for _path in (SERVER_DIR, NATIVE_HOST_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import native_host  # noqa: E402
import server_controller  # noqa: E402


def _make_test_paths(tmp_path: Path) -> server_controller.ControllerPaths:
    root = tmp_path / "repo"
    server_dir = root / "server"
    native_dir = root / "native_host"
    runtime_dir = root / ".runtime"
    (server_dir / "app" / "data").mkdir(parents=True, exist_ok=True)
    (server_dir / "venv" / "Scripts").mkdir(parents=True, exist_ok=True)
    (server_dir / "venv" / "Scripts" / "python.exe").write_text("", encoding="utf-8")
    native_dir.mkdir(parents=True, exist_ok=True)
    (native_dir / "server_controller.py").write_text("", encoding="utf-8")
    (native_dir / "native_host.bat").write_text("@echo off\n", encoding="utf-8")
    return server_controller.ControllerPaths(
        root_dir=root,
        server_dir=server_dir,
        env_file=server_dir / ".env",
        active_model_file=server_dir / "app" / "data" / "active_model.json",
        server_python=server_dir / "venv" / "Scripts" / "python.exe",
        runtime_dir=runtime_dir,
        state_file=runtime_dir / "server_state.json",
        server_log_file=runtime_dir / "server.log",
        native_host_log_file=runtime_dir / "native_host.log",
        controller_script=native_dir / "server_controller.py",
        native_host_bat=native_dir / "native_host.bat",
        manifest_file=native_dir / "com.mars.translator.json",
    )


def _frame_message(payload: dict) -> bytes:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return struct.pack("<I", len(raw)) + raw


def _decode_all_frames(buf: bytes) -> list[dict]:
    items: list[dict] = []
    offset = 0
    while offset < len(buf):
        assert offset + 4 <= len(buf)
        (length,) = struct.unpack("<I", buf[offset : offset + 4])
        offset += 4
        assert offset + length <= len(buf)
        items.append(json.loads(buf[offset : offset + length].decode("utf-8")))
        offset += length
    return items


def _make_null_logger() -> logging.Logger:
    logger = logging.getLogger("test_native_host_null")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    logger.propagate = False
    return logger


class TestNativeFraming:
    def test_4_byte_framing_round_trip_and_utf8(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        expected = {
            "ok": True,
            "status": "running",
            "phase": None,
            "backend_pid": 4321,
            "ollama_pid": 1234,
            "message": "Server aktif — siap menerjemahkan.",
        }
        monkeypatch.setattr(server_controller, "get_status", lambda _p=None: expected)

        raw_in = _frame_message({"action": "status"})
        stdin_buf = io.BytesIO(raw_in)
        stdout_buf = io.BytesIO()

        exit_code = native_host.serve_streams(
            stdin_buf,
            stdout_buf,
            logger=_make_null_logger(),
            paths=paths,
        )
        assert exit_code == 0

        responses = _decode_all_frames(stdout_buf.getvalue())
        assert responses == [expected]

    def test_unknown_action_and_invalid_json_return_error_schema(self, tmp_path):
        paths = _make_test_paths(tmp_path)
        bad_json = struct.pack("<I", 4) + b"{bad"
        raw_in = (
            _frame_message({"action": "restart_magic"})
            + bad_json
            + _frame_message({"action": 123})
        )
        stdin_buf = io.BytesIO(raw_in)
        stdout_buf = io.BytesIO()

        exit_code = native_host.serve_streams(
            stdin_buf,
            stdout_buf,
            logger=_make_null_logger(),
            paths=paths,
        )
        assert exit_code == 0

        responses = _decode_all_frames(stdout_buf.getvalue())
        assert len(responses) == 3
        for resp in responses:
            assert set(resp.keys()) == {
                "ok",
                "status",
                "phase",
                "backend_pid",
                "ollama_pid",
                "message",
            }
            assert resp["ok"] is False
            assert resp["status"] == "error"
            assert resp["backend_pid"] is None
            assert resp["ollama_pid"] is None
            assert resp["message"]

    def test_read_message_rejects_oversized_and_truncated(self):
        oversized = io.BytesIO(struct.pack("<I", native_host.MAX_MESSAGE_BYTES + 1))
        with pytest.raises(ValueError):
            native_host.read_message(oversized)

        truncated = io.BytesIO(struct.pack("<I", 10) + b"abc")
        with pytest.raises(EOFError):
            native_host.read_message(truncated)

    def test_serve_streams_stops_immediately_on_oversized_frame(self, tmp_path):
        paths = _make_test_paths(tmp_path)
        raw_in = (
            struct.pack("<I", native_host.MAX_MESSAGE_BYTES + 10)
            + b"trailing-garbage-bytes"
            + _frame_message({"action": "status"})
        )
        stdin_buf = io.BytesIO(raw_in)
        stdout_buf = io.BytesIO()

        exit_code = native_host.serve_streams(
            stdin_buf,
            stdout_buf,
            logger=_make_null_logger(),
            paths=paths,
        )
        assert exit_code == 1
        responses = _decode_all_frames(stdout_buf.getvalue())
        assert len(responses) == 1
        assert responses[0]["ok"] is False
        assert responses[0]["status"] == "error"
        assert "exceeds limit" in responses[0]["message"]


class TestEnvAndModelResolution:
    def test_read_env_and_active_model_canonicalization(self, tmp_path):
        paths = _make_test_paths(tmp_path)
        paths.env_file.write_text(
            '# comment\nMARS_API_TOKEN="secret-token-123"\nOLLAMA_MODEL=\'gemma4\'\n',
            encoding="utf-8",
        )
        env = server_controller.read_env_vars(paths.env_file)
        assert env["MARS_API_TOKEN"] == "secret-token-123"
        assert server_controller.resolve_active_model(env, paths.active_model_file) == "gemma4:latest"

        paths.active_model_file.write_text(
            json.dumps({"model": "hf.co/org/custom-model"}),
            encoding="utf-8",
        )
        assert (
            server_controller.resolve_active_model(env, paths.active_model_file)
            == "hf.co/org/custom-model:latest"
        )

        paths.active_model_file.write_text(
            json.dumps({"model": "mars-translator-gemma4:q8_0"}),
            encoding="utf-8",
        )
        assert (
            server_controller.resolve_active_model(env, paths.active_model_file)
            == "mars-translator-gemma4:q8_0"
        )

    def test_read_env_and_active_model_handle_utf8_bom(self, tmp_path):
        paths = _make_test_paths(tmp_path)
        paths.env_file.write_bytes(
            "\ufeffMARS_API_TOKEN=bom-secret-token\nOLLAMA_MODEL=gemma4\n".encode("utf-8")
        )
        env = server_controller.read_env_vars(paths.env_file)
        assert env["MARS_API_TOKEN"] == "bom-secret-token"
        assert env["OLLAMA_MODEL"] == "gemma4"

        paths.active_model_file.write_bytes(
            ("\ufeff" + json.dumps({"model": "qwen3:8b"})).encode("utf-8")
        )
        assert server_controller.resolve_active_model(env, paths.active_model_file) == "qwen3:8b"

    def test_resolve_ollama_base_url_respects_hostname_boundaries(self):
        assert (
            server_controller.resolve_ollama_base_url({"OLLAMA_BASE_URL": "http://localhost:11434/"})
            == "http://127.0.0.1:11434"
        )
        assert (
            server_controller.resolve_ollama_base_url({"OLLAMA_BASE_URL": "http://LOCALHOST:11434"})
            == "http://127.0.0.1:11434"
        )
        assert (
            server_controller.resolve_ollama_base_url(
                {"OLLAMA_BASE_URL": "http://localhost.localdomain:11434/"}
            )
            == "http://localhost.localdomain:11434"
        )

    def test_verify_model_uses_gpu_canonicalizes_target_and_kill_rejects_bool(self, monkeypatch):
        monkeypatch.setattr(
            server_controller,
            "get_ollama_running_models",
            lambda _u, timeout=10.0: [
                {"name": "mars-translator-gemma4:latest", "size_vram": 4_000_000_000}
            ],
        )
        # Should succeed even if caller passes model name without :latest suffix
        server_controller.verify_model_uses_gpu("http://127.0.0.1:11434", "mars-translator-gemma4")

        run_mock = MagicMock()
        monkeypatch.setattr(server_controller, "_run_hidden_command", run_mock)
        assert server_controller.kill_pid_tree(True) is False
        assert server_controller.kill_pid_tree(False) is False
        run_mock.assert_not_called()


class TestStartAndWorker:
    def test_single_instance_start_when_already_running(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok: (True, 200, {"status": "ok"}),
        )
        spawn_mock = MagicMock()
        monkeypatch.setattr(server_controller, "spawn_start_worker", spawn_mock)

        res = server_controller.start_server(paths)
        assert res["ok"] is True
        assert res["status"] == "running"
        spawn_mock.assert_not_called()

    def test_single_instance_start_when_already_starting(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        server_controller.write_state(
            paths,
            {
                "status": "starting",
                "phase": "loading_model",
                "worker_pid": 9999,
                "message": "Memuat model GPU...",
            },
        )
        monkeypatch.setattr(server_controller, "is_pid_running", lambda pid: pid == 9999)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok: (False, None, None),
        )
        spawn_mock = MagicMock()
        monkeypatch.setattr(server_controller, "spawn_start_worker", spawn_mock)

        res = server_controller.start_server(paths)
        assert res["ok"] is True
        assert res["status"] == "starting"
        assert res["phase"] == "loading_model"
        spawn_mock.assert_not_called()

    def test_fresh_start_writes_state_and_spawns_detached_worker(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        paths.active_model_file.write_text(
            json.dumps({"model": "mars-translator-gemma4"}),
            encoding="utf-8",
        )
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok: (False, None, None),
        )
        popen_mock = MagicMock()
        popen_mock.return_value.pid = 4455
        monkeypatch.setattr(server_controller.subprocess, "Popen", popen_mock)

        res = server_controller.start_server(paths)
        assert res == {
            "ok": True,
            "status": "starting",
            "phase": "starting_ollama",
            "backend_pid": None,
            "ollama_pid": None,
            "message": "Menyalakan Ollama...",
        }

        state = server_controller.read_state(paths)
        assert state["status"] == "starting"
        assert state["phase"] == "starting_ollama"
        assert state["worker_pid"] == 4455
        assert state["model"] == "mars-translator-gemma4:latest"

        popen_mock.assert_called_once()
        cmd, kwargs = popen_mock.call_args[0][0], popen_mock.call_args[1]
        assert cmd[-1] == "--run-start"
        assert kwargs["stdin"] is server_controller.subprocess.DEVNULL
        assert kwargs["stdout"] is server_controller.subprocess.DEVNULL
        assert kwargs["stderr"] is server_controller.subprocess.DEVNULL
        if server_controller.os.name == "nt":
            assert kwargs["creationflags"] == (
                server_controller.CREATE_NO_WINDOW
                | server_controller.CREATE_NEW_PROCESS_GROUP
            )
            assert kwargs["creationflags"] == server_controller.DETACHED_FLAGS
            assert (kwargs["creationflags"] & getattr(subprocess, "DETACHED_PROCESS", 0x00000008)) == 0
            assert kwargs["startupinfo"] is not None
            assert kwargs["startupinfo"].wShowWindow == 0

    def test_run_start_worker_full_flow_and_gpu_failure_cleanup(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        paths.env_file.write_text("MARS_API_TOKEN=tok-abc\n", encoding="utf-8")
        paths.active_model_file.write_text(
            json.dumps({"model": "mars-translator-gemma4:latest"}),
            encoding="utf-8",
        )
        paths.server_log_file.parent.mkdir(parents=True, exist_ok=True)
        paths.server_log_file.write_text("stale log line\n", encoding="utf-8")

        ready_calls = {"count": 0}

        def fake_ollama_ready(_url, timeout=2.0):
            ready_calls["count"] += 1
            return ready_calls["count"] >= 2

        popen_calls = []

        def fake_popen(cmd, **kwargs):
            proc = MagicMock()
            proc.poll.return_value = None
            proc.returncode = 0
            proc.pid = 7001 if "ollama" in str(cmd[0]).lower() else 7002
            popen_calls.append((cmd, kwargs))
            return proc

        http_calls = []

        def fake_http(url, *, method="GET", payload=None, headers=None, timeout=5.0):
            http_calls.append((url, method, payload, headers))
            if url.endswith("/api/tags"):
                return 200, {"models": [{"name": "mars-translator-gemma4:latest"}]}
            if url.endswith("/api/generate"):
                return 200, {"done": True}
            if url.endswith("/api/ps"):
                return 200, {
                    "models": [
                        {
                            "name": "mars-translator-gemma4:latest",
                            "size_vram": 4_500_000_000,
                        }
                    ]
                }
            raise AssertionError(f"Unexpected URL: {url}")

        health_calls = []

        def fake_health(token="", timeout=2.5):
            health_calls.append(token)
            return True, 200, {"status": "ok"}

        monkeypatch.setattr(server_controller, "is_ollama_ready", fake_ollama_ready)
        monkeypatch.setattr(server_controller, "http_request_json", fake_http)
        monkeypatch.setattr(server_controller, "check_backend_health", fake_health)
        monkeypatch.setattr(server_controller, "find_listening_pid", lambda _port=8000: None)
        monkeypatch.setattr(server_controller.subprocess, "Popen", fake_popen)
        monkeypatch.delenv("OLLAMA_MAX_LOADED_MODELS", raising=False)
        monkeypatch.delenv("OLLAMA_NUM_PARALLEL", raising=False)
        monkeypatch.delenv("OLLAMA_NUM_CTX", raising=False)

        res = server_controller.run_start_worker(
            paths,
            ollama_wait_attempts=3,
            ollama_wait_interval=0.0,
            backend_wait_attempts=3,
            backend_wait_interval=0.0,
        )

        assert res["ok"] is True
        assert res["status"] == "running"
        assert res["phase"] is None
        assert res["ollama_pid"] == 7001
        assert res["backend_pid"] == 7002
        assert health_calls == ["tok-abc"]

        # Verify stale log was truncated and new logs written
        log_text = paths.server_log_file.read_text(encoding="utf-8")
        assert "stale log line" not in log_text
        assert "GPU verification passed" in log_text

        # Verify Ollama env vars, warmup num_ctx, and uvicorn cwd=server/
        ollama_cmd, ollama_kwargs = popen_calls[0]
        assert ollama_cmd[1:] == ["serve"]
        assert ollama_kwargs["env"]["OLLAMA_FLASH_ATTENTION"] == "1"
        assert ollama_kwargs["env"]["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
        assert ollama_kwargs["env"]["OLLAMA_MAX_LOADED_MODELS"] == "1"
        assert ollama_kwargs["env"]["OLLAMA_NUM_PARALLEL"] == "1"

        generate_payloads = [p for (u, _m, p, _h) in http_calls if u.endswith("/api/generate")]
        assert generate_payloads
        assert generate_payloads[0]["options"]["num_ctx"] == 4096
        assert generate_payloads[0]["options"]["num_predict"] == 1

        uvicorn_cmd, uvicorn_kwargs = popen_calls[1]
        assert "-m" in uvicorn_cmd and "uvicorn" in uvicorn_cmd
        assert uvicorn_kwargs["cwd"] == str(paths.server_dir)

        # Now verify cleanup when size_vram == 0
        killed_pids = []
        monkeypatch.setattr(server_controller, "is_ollama_ready", lambda _u, timeout=2.0: False)
        monkeypatch.setattr(server_controller, "kill_pid_tree", lambda pid: killed_pids.append(pid) or True)

        def fake_http_cpu_only(url, *, method="GET", payload=None, headers=None, timeout=5.0):
            if url.endswith("/api/tags"):
                return 200, {"models": [{"name": "mars-translator-gemma4:latest"}]}
            if url.endswith("/api/generate"):
                return 200, {"done": True}
            if url.endswith("/api/ps"):
                return 200, {"models": [{"name": "mars-translator-gemma4:latest", "size_vram": 0}]}
            raise AssertionError(url)

        # Second call to is_ollama_ready after spawn -> True
        seq = {"n": 0}

        def fake_ready_seq(_u, timeout=2.0):
            seq["n"] += 1
            return seq["n"] >= 2

        monkeypatch.setattr(server_controller, "is_ollama_ready", fake_ready_seq)
        monkeypatch.setattr(server_controller, "http_request_json", fake_http_cpu_only)

        err_res = server_controller.run_start_worker(
            paths,
            ollama_wait_attempts=3,
            ollama_wait_interval=0.0,
        )
        assert err_res["ok"] is False
        assert err_res["status"] == "error"
        assert "size_vram=0" in err_res["message"]
        assert 7001 in killed_pids

    def test_run_start_worker_adopts_existing_healthy_backend_on_port_8000(
        self, tmp_path, monkeypatch
    ):
        paths = _make_test_paths(tmp_path)
        paths.env_file.write_text("MARS_API_TOKEN=tok-adopt\n", encoding="utf-8")
        paths.active_model_file.write_text(
            json.dumps({"model": "mars-translator-gemma4:latest"}),
            encoding="utf-8",
        )

        monkeypatch.setattr(server_controller, "is_ollama_ready", lambda _u, timeout=2.0: True)
        monkeypatch.setattr(
            server_controller,
            "get_ollama_installed_models",
            lambda _u, timeout=5.0: ["mars-translator-gemma4:latest"],
        )
        monkeypatch.setattr(
            server_controller, "load_ollama_model", lambda *_a, **_kw: None
        )
        monkeypatch.setattr(
            server_controller, "verify_model_uses_gpu", lambda *_a, **_kw: None
        )
        monkeypatch.setattr(server_controller, "find_listening_pid", lambda _port=8000: 8123)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok, timeout=2.5: (True, 200, {"status": "ok"}),
        )

        spawn_backend_mock = MagicMock()
        kill_mock = MagicMock()
        monkeypatch.setattr(server_controller, "_spawn_uvicorn_backend", spawn_backend_mock)
        monkeypatch.setattr(server_controller, "kill_pid_tree", kill_mock)

        res = server_controller.run_start_worker(
            paths,
            ollama_wait_attempts=2,
            ollama_wait_interval=0.0,
            backend_wait_attempts=2,
            backend_wait_interval=0.0,
            port_release_attempts=2,
            port_release_interval=0.0,
        )

        assert res["ok"] is True
        assert res["status"] == "running"
        assert res["backend_pid"] == 8123
        spawn_backend_mock.assert_not_called()
        kill_mock.assert_not_called()
        assert "Adopted existing healthy backend" in paths.server_log_file.read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        ("initial_health", "cmdline"),
        [
            ((False, 503, {"status": "degraded"}), None),
            (
                (False, None, None),
                r'"C:\repo\server\venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000',
            ),
        ],
    )
    def test_run_start_worker_kills_stale_mars_backend_before_spawning_fresh_uvicorn(
        self, tmp_path, monkeypatch, initial_health, cmdline
    ):
        paths = _make_test_paths(tmp_path)
        paths.env_file.write_text("MARS_API_TOKEN=tok-stale\n", encoding="utf-8")
        paths.active_model_file.write_text(
            json.dumps({"model": "mars-translator-gemma4:latest"}),
            encoding="utf-8",
        )

        monkeypatch.setattr(server_controller, "is_ollama_ready", lambda _u, timeout=2.0: True)
        monkeypatch.setattr(
            server_controller,
            "get_ollama_installed_models",
            lambda _u, timeout=5.0: ["mars-translator-gemma4:latest"],
        )
        monkeypatch.setattr(
            server_controller, "load_ollama_model", lambda *_a, **_kw: None
        )
        monkeypatch.setattr(
            server_controller, "verify_model_uses_gpu", lambda *_a, **_kw: None
        )

        port_state = {"pid": 9100}
        killed_pids = []
        unload_mock = MagicMock()

        def fake_kill(pid):
            killed_pids.append(pid)
            if pid == 9100:
                port_state["pid"] = None
            return True

        health_calls = {"n": 0}

        def fake_health(_tok, timeout=2.5):
            health_calls["n"] += 1
            if health_calls["n"] == 1:
                return initial_health
            return (True, 200, {"status": "ok"})

        fake_proc = MagicMock()
        fake_proc.pid = 7777
        fake_proc.poll.return_value = None
        spawn_backend_mock = MagicMock(return_value=fake_proc)

        monkeypatch.setattr(
            server_controller, "find_listening_pid", lambda _port=8000: port_state["pid"]
        )
        monkeypatch.setattr(server_controller, "get_process_cmdline", lambda _pid: cmdline)
        monkeypatch.setattr(server_controller, "kill_pid_tree", fake_kill)
        monkeypatch.setattr(server_controller, "check_backend_health", fake_health)
        monkeypatch.setattr(server_controller, "_spawn_uvicorn_backend", spawn_backend_mock)
        monkeypatch.setattr(server_controller, "unload_ollama_model", unload_mock)

        res = server_controller.run_start_worker(
            paths,
            ollama_wait_attempts=2,
            ollama_wait_interval=0.0,
            backend_wait_attempts=2,
            backend_wait_interval=0.0,
            port_release_attempts=3,
            port_release_interval=0.0,
        )

        assert res["ok"] is True
        assert res["status"] == "running"
        assert res["backend_pid"] == 7777
        assert killed_pids == [9100]
        spawn_backend_mock.assert_called_once()
        unload_mock.assert_not_called()

    def test_run_start_worker_refuses_to_kill_foreign_process_on_port_8000(
        self, tmp_path, monkeypatch
    ):
        paths = _make_test_paths(tmp_path)
        paths.env_file.write_text("MARS_API_TOKEN=tok-foreign\n", encoding="utf-8")
        paths.active_model_file.write_text(
            json.dumps({"model": "mars-translator-gemma4:latest"}),
            encoding="utf-8",
        )

        monkeypatch.setattr(server_controller, "is_ollama_ready", lambda _u, timeout=2.0: True)
        monkeypatch.setattr(
            server_controller,
            "get_ollama_installed_models",
            lambda _u, timeout=5.0: ["mars-translator-gemma4:latest"],
        )
        monkeypatch.setattr(
            server_controller, "load_ollama_model", lambda *_a, **_kw: None
        )
        monkeypatch.setattr(
            server_controller, "verify_model_uses_gpu", lambda *_a, **_kw: None
        )
        monkeypatch.setattr(server_controller, "find_listening_pid", lambda _port=8000: 9200)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok, timeout=2.5: (False, 404, None),
        )
        monkeypatch.setattr(
            server_controller,
            "get_process_cmdline",
            lambda _pid: r'"C:\Program Files\nodejs\node.exe" server.js',
        )

        killed_pids = []
        monkeypatch.setattr(
            server_controller, "kill_pid_tree", lambda pid: killed_pids.append(pid) or True
        )
        monkeypatch.setattr(
            server_controller, "unload_ollama_model", lambda *_a, **_kw: None
        )
        spawn_backend_mock = MagicMock()
        monkeypatch.setattr(server_controller, "_spawn_uvicorn_backend", spawn_backend_mock)

        res = server_controller.run_start_worker(
            paths,
            ollama_wait_attempts=2,
            ollama_wait_interval=0.0,
            backend_wait_attempts=2,
            backend_wait_interval=0.0,
            port_release_attempts=2,
            port_release_interval=0.0,
        )

        assert res["ok"] is False
        assert res["status"] == "error"
        assert "9200" in res["message"]
        assert 9200 not in killed_pids
        spawn_backend_mock.assert_not_called()

    def test_load_ollama_model_sends_num_ctx_and_spawn_ollama_sets_ram_caps(
        self, tmp_path, monkeypatch
    ):
        captured_payloads = []

        def fake_http(url, *, method="GET", payload=None, headers=None, timeout=5.0):
            captured_payloads.append((url, method, payload, timeout))
            return 200, {"done": True}

        monkeypatch.setattr(server_controller, "http_request_json", fake_http)
        server_controller.load_ollama_model("http://127.0.0.1:11434", "mars-translator-gemma4:latest")
        server_controller.load_ollama_model(
            "http://127.0.0.1:11434",
            "mars-translator-gemma4:latest",
            num_ctx=2048,
            keep_alive="15m",
        )

        assert captured_payloads[0][2]["keep_alive"] == "30m"
        assert captured_payloads[0][2]["options"] == {"num_predict": 1, "num_ctx": 4096}
        assert captured_payloads[1][2]["keep_alive"] == "15m"
        assert captured_payloads[1][2]["options"] == {"num_predict": 1, "num_ctx": 2048}

        # Config resolution precedence
        monkeypatch.setenv("OLLAMA_NUM_CTX", "8192")
        assert server_controller.resolve_ollama_num_ctx({}) == 8192
        assert server_controller.resolve_ollama_num_ctx({"DEFAULT_NUM_CTX": "4096"}) == 4096
        assert (
            server_controller.resolve_ollama_num_ctx(
                {"DEFAULT_NUM_CTX": "4096", "OLLAMA_NUM_CTX": "2048"}
            )
            == 2048
        )
        monkeypatch.delenv("OLLAMA_NUM_CTX", raising=False)
        assert server_controller.resolve_ollama_num_ctx({"OLLAMA_NUM_CTX": "invalid"}) == 4096

        monkeypatch.delenv("OLLAMA_KEEP_ALIVE", raising=False)
        assert server_controller.resolve_ollama_keep_alive({}) == "30m"
        assert server_controller.resolve_ollama_keep_alive({"OLLAMA_KEEP_ALIVE": "10m"}) == "10m"

        # _spawn_ollama_serve sets RAM/VRAM concurrency caps by default and honors overrides
        paths = _make_test_paths(tmp_path)
        popen_envs = []

        def fake_popen(_cmd, **kwargs):
            popen_envs.append(kwargs["env"])
            proc = MagicMock()
            proc.pid = 5001
            return proc

        monkeypatch.setattr(server_controller.subprocess, "Popen", fake_popen)
        monkeypatch.delenv("OLLAMA_MAX_LOADED_MODELS", raising=False)
        monkeypatch.delenv("OLLAMA_NUM_PARALLEL", raising=False)
        server_controller._spawn_ollama_serve(paths)
        assert popen_envs[0]["OLLAMA_MAX_LOADED_MODELS"] == "1"
        assert popen_envs[0]["OLLAMA_NUM_PARALLEL"] == "1"

        monkeypatch.setenv("OLLAMA_MAX_LOADED_MODELS", "2")
        monkeypatch.setenv("OLLAMA_NUM_PARALLEL", "3")
        server_controller._spawn_ollama_serve(paths)
        assert popen_envs[1]["OLLAMA_MAX_LOADED_MODELS"] == "2"
        assert popen_envs[1]["OLLAMA_NUM_PARALLEL"] == "3"

        # Cmdline matcher checks
        assert server_controller.is_mars_backend_cmdline(
            r"C:\repo\server\venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"
        )
        assert not server_controller.is_mars_backend_cmdline(
            r"C:\Program Files\nodejs\node.exe server.js"
        )
        assert not server_controller.is_mars_backend_cmdline(None)


class TestStatusRecoveryAndStop:
    def test_stale_pid_recovery(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        server_controller.write_state(
            paths,
            {
                "status": "starting",
                "phase": "starting_backend",
                "worker_pid": 1111,
                "backend_pid": 2222,
                "ollama_pid": 3333,
                "message": "Menjalankan server backend...",
            },
        )
        monkeypatch.setattr(server_controller, "is_pid_running", lambda _pid: False)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok: (False, None, None),
        )

        res = server_controller.get_status(paths)
        assert res["ok"] is True
        assert res["status"] == "stopped"
        assert res["phase"] is None
        assert res["backend_pid"] is None
        assert res["ollama_pid"] is None

        persisted = server_controller.read_state(paths)
        assert persisted["status"] == "stopped"
        assert persisted["worker_pid"] is None
        assert persisted["backend_pid"] is None
        assert persisted["ollama_pid"] is None

    def test_external_running_server_detection(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok: (True, 200, {"status": "ok"}),
        )

        res = server_controller.get_status(paths)
        assert res == {
            "ok": True,
            "status": "running",
            "phase": None,
            "backend_pid": None,
            "ollama_pid": None,
            "message": "Server aktif dan siap digunakan.",
        }

    def test_stop_flow_unloads_vram_kills_backend_and_ollama(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        server_controller.write_state(
            paths,
            {
                "status": "running",
                "phase": None,
                "backend_pid": 5555,
                "ollama_pid": 6666,
                "model": "mars-translator-gemma4:latest",
            },
        )

        observed_phases = []
        observed_worker_pids = []
        original_write_state = server_controller.write_state

        def spy_write_state(p, st):
            observed_phases.append((st.get("status"), st.get("phase")))
            observed_worker_pids.append((st.get("status"), st.get("worker_pid")))
            return original_write_state(p, st)

        monkeypatch.setattr(server_controller, "write_state", spy_write_state)
        monkeypatch.setattr(server_controller, "is_pid_running", lambda pid: pid in (5555, 6666))
        monkeypatch.setattr(server_controller, "find_listening_pid", lambda _port=8000: None)

        unloaded_models = []
        unload_payloads = []

        def fake_http(url, *, method="GET", payload=None, headers=None, timeout=5.0):
            if url.endswith("/api/ps"):
                return 200, {
                    "models": [
                        {"name": "mars-translator-gemma4:latest"},
                        {"model": "helper-model:latest"},
                    ]
                }
            if url.endswith("/api/generate"):
                unload_payloads.append(payload)
                unloaded_models.append((payload["model"], payload["keep_alive"]))
                return 200, {"done": True}
            raise AssertionError(url)

        monkeypatch.setattr(server_controller, "http_request_json", fake_http)

        run_cmds = []

        def fake_run_hidden(args, *, timeout=10.0):
            run_cmds.append(args)
            cp = MagicMock()
            cp.returncode = 0
            cp.stdout = ""
            return cp

        monkeypatch.setattr(server_controller, "_run_hidden_command", fake_run_hidden)

        res = server_controller.stop_server(paths)
        assert res == {
            "ok": True,
            "status": "stopped",
            "phase": None,
            "backend_pid": None,
            "ollama_pid": None,
            "message": "Server dihentikan.",
        }

        assert unloaded_models == [
            ("mars-translator-gemma4:latest", 0),
            ("helper-model:latest", 0),
        ]
        assert all(p.get("stream") is False for p in unload_payloads)
        assert observed_phases == [
            ("stopping", "unloading_model"),
            ("stopping", "stopping_backend"),
            ("stopping", "stopping_ollama"),
            ("stopped", None),
        ]
        assert all(
            wpid == server_controller.os.getpid()
            for st, wpid in observed_worker_pids
            if st == "stopping"
        )
        assert observed_worker_pids[-1] == ("stopped", None)
        assert ["taskkill", "/F", "/T", "/PID", "5555"] in run_cmds
        assert ["taskkill", "/F", "/T", "/PID", "6666"] in run_cmds
        assert ["taskkill", "/F", "/IM", "ollama.exe"] in run_cmds

    def test_stop_kills_external_uvicorn_when_backend_pid_untracked(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        killed = []
        monkeypatch.setattr(server_controller, "is_pid_running", lambda _pid: False)
        monkeypatch.setattr(server_controller, "find_listening_pid", lambda _port=8000: 8888)
        monkeypatch.setattr(server_controller, "kill_pid_tree", lambda pid: killed.append(pid) or True)
        monkeypatch.setattr(server_controller, "kill_ollama_processes", lambda: True)
        monkeypatch.setattr(server_controller, "get_ollama_running_models", lambda _u, timeout=5.0: [])

        res = server_controller.stop_server(paths)
        assert res["ok"] is True
        assert res["status"] == "stopped"
        assert killed == [8888]

    def test_get_status_preserves_stopping_state_while_stop_worker_alive(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        current_pid = server_controller.os.getpid()
        server_controller.write_state(
            paths,
            {
                "status": "stopping",
                "phase": "unloading_model",
                "worker_pid": current_pid,
                "message": "Melepas VRAM...",
            },
        )
        monkeypatch.setattr(server_controller, "is_pid_running", lambda pid: pid == current_pid)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok: (True, 200, {"status": "ok"}),
        )

        res = server_controller.get_status(paths)
        assert res["ok"] is True
        assert res["status"] == "stopping"
        assert res["phase"] == "unloading_model"

    def test_concurrent_get_status_during_spawn_keeps_starting_state(self, tmp_path, monkeypatch):
        paths = _make_test_paths(tmp_path)
        paths.active_model_file.write_text(
            json.dumps({"model": "mars-translator-gemma4-text:latest"}),
            encoding="utf-8",
        )
        starter_pid = server_controller.os.getpid()
        monkeypatch.setattr(server_controller, "is_pid_running", lambda pid: pid == starter_pid)
        monkeypatch.setattr(
            server_controller,
            "check_backend_health",
            lambda _tok: (False, None, None),
        )

        observed = {}

        def fake_spawn(p):
            mid_state = server_controller.read_state(p)
            observed["mid_worker_pid"] = mid_state.get("worker_pid")
            observed["mid_status"] = mid_state.get("status")
            observed["poll"] = server_controller.get_status(p)
            proc = MagicMock()
            proc.pid = 7788
            return proc

        monkeypatch.setattr(server_controller, "spawn_start_worker", fake_spawn)

        res = server_controller.start_server(paths)
        assert res["ok"] is True
        assert res["status"] == "starting"
        assert observed["mid_status"] == "starting"
        assert observed["mid_worker_pid"] == starter_pid
        assert observed["poll"]["ok"] is True
        assert observed["poll"]["status"] == "starting"
        assert observed["poll"]["phase"] == "starting_ollama"

        final_state = server_controller.read_state(paths)
        assert final_state["status"] == "starting"
        assert final_state["worker_pid"] == 7788


class TestManifestGeneration:
    def test_generate_manifest_valid_and_invalid_ids(self, tmp_path):
        paths = _make_test_paths(tmp_path)
        id1 = "a" * 32
        id2 = "bcdefghijklmnopabcdefghijklmnopq"[:32]
        # Replace q with p so all chars are in a-p
        id2 = "bcdefghijklmnopabcdefghijklmnopp"

        out = server_controller.generate_manifest(f" {id1} , {id2}, {id1} ", paths=paths)
        assert out == paths.manifest_file

        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["name"] == "com.mars.translator"
        assert data["type"] == "stdio"
        assert data["path"] == str(paths.native_host_bat.resolve())
        assert data["allowed_origins"] == [
            f"chrome-extension://{id1}/",
            f"chrome-extension://{id2}/",
        ]

        with pytest.raises(ValueError):
            server_controller.generate_manifest("invalid-short-id", paths=paths)

        with pytest.raises(ValueError):
            server_controller.generate_manifest("q" * 32, paths=paths)

    def test_generate_manifest_prefers_native_host_exe_when_present(self, tmp_path):
        paths = _make_test_paths(tmp_path)
        exe_path = paths.native_host_bat.parent / "native_host.exe"
        exe_path.write_text("", encoding="utf-8")
        id1 = "a" * 32

        out = server_controller.generate_manifest(id1, paths=paths)
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["path"] == str(exe_path.resolve())

    def test_compiled_native_host_exe_framed_smoke(self):
        exe_path = NATIVE_HOST_DIR / "native_host.exe"
        if not exe_path.exists():
            pytest.skip("native_host.exe belum dikompilasi")

        proc = subprocess.run(
            [str(exe_path)],
            input=_frame_message({"action": "unknown"}),
            capture_output=True,
            timeout=15,
        )
        assert proc.returncode == 0
        responses = _decode_all_frames(proc.stdout)
        assert len(responses) == 1
        assert responses[0]["ok"] is False
        assert responses[0]["status"] == "error"
