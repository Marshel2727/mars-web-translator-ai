"""Unit tests for scripts/run_live_e2e_suite.py, sample_tech_lecture.vtt, and Excel E2E auto-loading."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from export_live_db_audit import build_live_db_audit  # noqa: E402
from run_live_e2e_suite import (  # noqa: E402
    DEFAULT_VTT_PATH,
    compute_subtitle_metrics,
    load_api_token,
    parse_webvtt,
    render_webvtt,
    timestamp_to_seconds,
)


class TestWebVTTAndTokenResolution:
    def test_sample_tech_lecture_vtt_has_45_valid_cues(self):
        assert DEFAULT_VTT_PATH.exists()
        raw = DEFAULT_VTT_PATH.read_text(encoding="utf-8")
        cues = parse_webvtt(raw)
        assert len(cues) == 45
        assert timestamp_to_seconds(cues[-1]["end"]) == pytest.approx(180.0, abs=1.0)

        rendered = render_webvtt(cues, [c["text"] for c in cues])
        metrics = compute_subtitle_metrics(
            cues,
            rendered,
            [c["text"] for c in cues],
            elapsed_s=18.0,
        )
        assert metrics["cue_count"] == 45
        assert metrics["timestamp_integrity_pct"] == 100.0
        assert metrics["ttpr"] == 1.0
        assert metrics["rtf"] == pytest.approx(0.1, abs=0.005)
        assert metrics["parser_status"] == "PASS"

    def test_timestamp_to_seconds_supports_mm_ss_and_hh_mm_ss(self):
        assert timestamp_to_seconds("01:02:03.500") == pytest.approx(3723.5)
        assert timestamp_to_seconds("02:15.250") == pytest.approx(135.25)

    def test_compute_subtitle_metrics_detects_missing_tech_tokens(self):
        vtt = (
            "WEBVTT\n\n"
            "00:00:01.000 --> 00:00:04.000\n"
            "Call asyncio.gather() and check http://127.0.0.1:8000/api/v1/health.\n"
        )
        cues = parse_webvtt(vtt)
        translated = ["Panggil fungsi paralel dan periksa peladen."]
        rendered = render_webvtt(cues, translated)
        metrics = compute_subtitle_metrics(cues, rendered, translated, elapsed_s=1.5)
        assert metrics["timestamp_integrity_pct"] == 100.0
        assert metrics["parser_status"] == "PASS"
        assert metrics["ttpr"] < 1.0
        assert metrics["rtf"] == pytest.approx(0.375)

    def test_load_api_token_precedence(self, monkeypatch):
        monkeypatch.setenv("MARS_API_TOKEN", "env-token-12345678901234567890123456789012")
        assert load_api_token("cli-token-override") == "cli-token-override"
        assert load_api_token(None) == "env-token-12345678901234567890123456789012"

    def test_webvtt_preserves_notebook_cue_id_and_collapses_blank_lines(self):
        vtt = (
            "WEBVTT\n\n"
            "NOTE This is a comment block\n\n"
            "NOTEBOOK\n"
            "100:00:01.000 --> 100:00:04.000\n"
            "Run `pytest` now.\n"
        )
        cues = parse_webvtt(vtt)
        assert len(cues) == 1
        assert cues[0]["cue_id"] == "NOTEBOOK"
        assert cues[0]["start"] == "100:00:01.000"

        rendered = render_webvtt(cues, ["Baris 1\n\nBaris 2 `pytest`."])
        metrics = compute_subtitle_metrics(
            cues, rendered, ["Baris 1\n\nBaris 2 `pytest`."], elapsed_s=1.0
        )
        assert metrics["parser_status"] == "PASS"
        assert metrics["timestamp_integrity_pct"] == 100.0


class TestExcelLiveE2EIntegration:
    def test_compare_qa_defects_populates_uji_langsung_sheet_when_jsons_present(self, tmp_path):
        eval_dir = REPO_ROOT / "Artikel" / "eval_results"
        api_json = eval_dir / "live_api_e2e.json"
        sub_json = eval_dir / "live_subtitle_e2e.json"
        web_json = eval_dir / "live_browser_e2e.json"

        # Temporarily place mock JSONs only if real user runs do not exist yet,
        # and restore original state strictly in finally.
        created: list[Path] = []
        backups: dict[Path, bytes] = {}
        try:
            mock_files = {
                api_json: {
                    "tests": [
                        {"code": "E2E-1", "actual": "HTTP 401", "latency_ms": 2.1, "status": "PASS"},
                        {"code": "E2E-6", "actual": "20/20 item, TTFW=910 ms", "latency_ms": 910.0, "status": "PASS"},
                    ]
                },
                sub_json: {
                    "runs": [
                        {
                            "code": "SUB-1",
                            "cue_count": 45,
                            "video_duration_s": 180.0,
                            "elapsed_s": 19.5,
                            "timestamp_integrity_pct": 100.0,
                            "ttpr": 1.0,
                            "parser_status": "PASS",
                        },
                        {
                            "code": "SUB-2",
                            "cue_count": 45,
                            "video_duration_s": 180.0,
                            "elapsed_s": 0.05,
                            "timestamp_integrity_pct": 100.0,
                            "ttpr": 1.0,
                            "parser_status": "PASS",
                        },
                    ]
                },
                web_json: {
                    "sites": [
                        {
                            "code": "WEB-1",
                            "target": "Python Docs",
                            "translated_nodes": 120,
                            "protected_code_blocks": 45,
                            "code_corruption_pct": 0.0,
                            "ttft_cold_s": 1.85,
                            "warm_reload_ms": 18.4,
                            "ui_spa_integrity": "PASS",
                            "status": "PASS",
                        }
                    ]
                },
            }
            for p, payload in mock_files.items():
                if p.exists():
                    backups[p] = p.read_bytes()
                else:
                    created.append(p)
                p.write_text(json.dumps(payload), encoding="utf-8")

            dst_xlsx = tmp_path / "e2e_test.xlsx"
            shutil.copy2(REPO_ROOT / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator.xlsx", dst_xlsx)

            py_exe = shutil.which("python") or sys.executable
            script = (
                "import json, sys; from pathlib import Path; import openpyxl; "
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
                "from compare_qa_defects import build_affected_comparison, summarize_report_defects, update_excel_workbook; "
                f"repo_root = Path({str(REPO_ROOT)!r}); "
                f"dst_xlsx = Path({str(dst_xlsx)!r}); "
                "off_r = json.loads((repo_root / 'Artikel/eval_results/s1_off_t0.json').read_text(encoding='utf-8')); "
                "on_r = json.loads((repo_root / 'Artikel/eval_results/s1_mask_t0.json').read_text(encoding='utf-8')); "
                "s_off = summarize_report_defects('QA-Off', off_r); "
                "s_on = summarize_report_defects('QA-On', on_r); "
                "affected = build_affected_comparison([s_off, s_on]); "
                "update_excel_workbook(xlsx_path=dst_xlsx, summaries=[s_off, s_on], affected=affected, off_summary=s_off, on_summary=s_on, off_report=off_r, on_report=on_r, pytest_counts={'test_live_e2e_suite.py': 5}); "
                "wb = openpyxl.load_workbook(dst_xlsx, data_only=False); "
                "ws1 = wb['Checklist_Data_Bab3']; "
                "assert ws1['E17'].value == 'SUDAH ADA'; "
                "assert ws1['E18'].value == 'SUDAH ADA'; "
                "assert ws1['E19'].value == 'SUDAH ADA'; "
                "ws_e = wb['Uji_Langsung_E2E_Web']; "
                "assert ws_e['F6'].value == 'HTTP 401'; "
                "assert ws_e['H6'].value == 'PASS'; "
                "assert ws_e['E17'].value == 19.5; "
                "assert ws_e['D22'].value == 120; "
                "assert ws_e['E22'].value == 45;"
            )
            proc = subprocess.run([py_exe, "-c", script], capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr + proc.stdout
        finally:
            for p in created:
                if p.exists():
                    p.unlink()
            for p, content in backups.items():
                p.write_bytes(content)

    def test_build_live_db_audit_multisession_and_preserves_session1_log(self, tmp_path):
        db_path = tmp_path / "translation_cache.db"
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "CREATE TABLE translation_cache ("
                "id INTEGER PRIMARY KEY, "
                "mode TEXT, "
                "translation_profile TEXT, "
                "original_text TEXT, "
                "translated_text TEXT, "
                "created_at TEXT)"
            )
            rows = [
                # Session 1 (07:00 UTC) - two doc sites + technical token
                (
                    1,
                    "translate",
                    "prof1",
                    "Python asyncio guide uses `asyncio.gather()` for concurrent tasks.",
                    "Panduan asyncio Python memakai `asyncio.gather()` untuk tugas konkuren.",
                    "2026-12-14 07:00:10",
                ),
                (
                    2,
                    "translate",
                    "prof1",
                    "FastAPI path parameters support typed validation automatically.",
                    "Parameter jalur FastAPI mendukung validasi bertipe secara otomatis.",
                    "2026-12-14 07:01:20",
                ),
                # Session 2 (>= 600s gap -> 09:15 UTC) - general social web
                (
                    3,
                    "translate",
                    "prof1",
                    "Sign in to check your latest community updates today.",
                    "Masuk untuk melihat pembaruan komunitas terbaru Anda hari ini.",
                    "2026-12-14 09:15:00",
                ),
                # Session 3 (>= 600s gap -> 10:00 UTC) - YouTube subtitle session
                (
                    4,
                    "subtitle",
                    "prof2",
                    "In this lecture we inspect `--batch-size` tuning on local GPUs.",
                    "Pada kuliah ini kita memeriksa penyetelan `--batch-size` pada GPU lokal.",
                    "2026-12-14 10:00:00",
                ),
            ]
            conn.executemany(
                "INSERT INTO translation_cache (id, mode, translation_profile, original_text, translated_text, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()
        finally:
            conn.close()

        # Determine local hour for Session 1 (07:00 UTC) and pick a different hour for rotated log
        s1_local_hh = (
            datetime.strptime("2026-12-14 07:00:10", "%Y-%m-%d %H:%M:%S")
            .replace(tzinfo=timezone.utc)
            .astimezone()
            .hour
        )
        other_hh = (s1_local_hh + 3) % 24
        log_path = tmp_path / "server.log"
        log_path.write_text(
            f'[GIN] 2026/12/14 - {other_hh:02d}:05:01 | 200 |   450.0ms |       127.0.0.1 | POST     "/api/generate"\n'
            f'[GIN] 2026/12/14 - {other_hh:02d}:05:02 | 200 |    1.250s |       127.0.0.1 | POST     "/api/generate"\n'
            f'[GIN] 2026/12/14 - {other_hh:02d}:05:03 | 499 |   120.0ms |       127.0.0.1 | POST     "/api/generate"\n',
            encoding="utf-8",
        )

        existing_audit = tmp_path / "existing_audit.json"
        preserved_log = {
            "total_calls": 701,
            "http_200_calls": 673,
            "cancelled_or_non200_calls": 28,
            "mean_ms": 1528.1,
            "p50_ms": 1078.1,
            "p95_ms": 4000.5,
            "min_ms": 120.0,
            "max_ms": 9500.0,
        }
        existing_audit.write_text(
            json.dumps({"server_log_inference": preserved_log}),
            encoding="utf-8",
        )

        audit = build_live_db_audit(
            db_path=db_path,
            log_path=log_path,
            existing_audit_path=existing_audit,
        )

        assert audit["total_cached_nodes"] == 2
        assert audit["server_log_inference"] == preserved_log

        deep = audit["deep_analysis"]
        sessions = deep["sessions"]
        assert len(sessions) == 3
        assert sessions[0]["label"] == "Sesi 1: Dokumentasi Teknis Resmi (6 Situs)"
        assert sessions[0]["nodes"] == 2
        assert sessions[1]["label"] == "Sesi 2: Web Sosial & Umum (X / Login)"
        assert sessions[1]["nodes"] == 1
        assert sessions[2]["label"] == "Sesi 3: YouTube & Subtitel Live"
        assert sessions[2]["mode_counts"] == {"subtitle": 1}

        buckets = deep["word_length_buckets"]
        assert len(buckets) == 5
        assert sum(b["doc_count"] for b in buckets) == 2
        assert sum(b["social_count"] for b in buckets) == 1
        assert sum(b["subtitle_count"] for b in buckets) == 1

        sites = deep["site_breakdown"]
        assert sum(s["nodes"] for s in sites) == 2
        assert [s["site"] for s in sites] == [
            "Python Docs (asyncio)",
            "FastAPI Docs (path-params)",
        ]

        samples = deep["tech_token_samples"]
        assert len(samples) == 2
        assert any("asyncio.gather()" in s["tokens"] for s in samples)
        assert any("--batch-size" in s["tokens"] for s in samples)
        assert all(s["ttpr"] == 1.0 for s in samples)

        latest_log = deep["server_log_latest"]
        assert latest_log["total_calls"] == 3
        assert latest_log["http_200_calls"] == 2
        assert latest_log["cancelled_or_non200_calls"] == 1
        assert latest_log["hours_included"] == [other_hh]
        assert sum(b["count"] for b in deep["latency_buckets_latest"]) == 2

    def test_build_live_db_audit_handles_special_path_and_microseconds_and_item_tag_leak(
        self, tmp_path
    ):
        special_dir = tmp_path / "dir #1 with spaces"
        special_dir.mkdir(parents=True, exist_ok=True)
        db_path = special_dir / "cache#v2.db"
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "CREATE TABLE translation_cache ("
                "id INTEGER PRIMARY KEY, mode TEXT, translation_profile TEXT, "
                "original_text TEXT, translated_text TEXT, created_at TEXT)"
            )
            conn.execute(
                "INSERT INTO translation_cache (id, mode, translation_profile, original_text, translated_text, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    1,
                    "translate",
                    "prof1",
                    "Keep literal &amp; symbol intact.",
                    "Pertahankan simbol &amp; secara utuh.</item>",
                    "2026-12-14T07:00:10Z",
                ),
            )
            conn.commit()
        finally:
            conn.close()

        s1_local_hh = (
            datetime.strptime("2026-12-14 07:00:10", "%Y-%m-%d %H:%M:%S")
            .replace(tzinfo=timezone.utc)
            .astimezone()
            .hour
        )
        log_path = special_dir / "server.log"
        log_path.write_text(
            f'[GIN] 2026/12/14 - {s1_local_hh:02d}:05:01 | 200 |   500µs | 127.0.0.1 | POST "/api/generate"\n',
            encoding="utf-8",
        )

        audit = build_live_db_audit(
            db_path=db_path,
            log_path=log_path,
            existing_audit_path=None,
        )
        assert audit["total_cached_nodes"] == 1
        assert audit["defect_audit"]["xml_leaks"] == 1
        assert audit["server_log_inference"]["http_200_calls"] == 1
        assert audit["server_log_inference"]["p50_ms"] == 0.5
