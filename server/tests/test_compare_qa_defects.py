from pathlib import Path
import csv
import json
import sys

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from compare_qa_defects import (  # noqa: E402
    _build_table5_note,
    _format_fallback_failsafe_cell,
    build_affected_comparison,
    classify_item_defects,
    collect_pytest_counts,
    main as compare_main,
    render_markdown_report,
    summarize_report_defects,
)


class TestClassifyItemDefects:
    def test_detects_leaked_xml_entity_and_item_tag_without_false_positive_on_literal(self):
        leaked = classify_item_defects(
            {
                "id": "xml-1",
                "source": "You may see `Array<number>` or `T<U>`.",
                "reference": "Anda mungkin melihat `Array<number>` atau `T<U>`.",
                "hypothesis": "Anda mungkin melihat `Array&lt;number&gt;` atau `T&lt;U&gt;`.",
                "qa_status": "accepted",
            }
        )
        assert leaked["xml_entity_or_tag_leak"] is True
        assert leaked["is_defective"] is True

        leaked_tag = classify_item_defects(
            {
                "id": "xml-tag",
                "source": "Show more options",
                "reference": "Tampilkan opsi lainnya",
                "hypothesis": "Tampilkan opsi lainnya</item>",
                "qa_status": "accepted",
            }
        )
        assert leaked_tag["xml_entity_or_tag_leak"] is True

        literal = classify_item_defects(
            {
                "id": "xml-lit",
                "source": "Use literal &lt;br&gt; in docs.",
                "reference": "Gunakan literal &lt;br&gt; di dokumentasi.",
                "hypothesis": "Gunakan literal &lt;br&gt; di dokumentasi.",
                "qa_status": "accepted",
            }
        )
        assert literal["xml_entity_or_tag_leak"] is False
        assert literal["is_clean_translated_intact"] is True

    def test_distinguishes_corrupted_token_vs_operator_whitespace_drift(self):
        corrupted = classify_item_defects(
            {
                "id": "tok-1",
                "source": "A `Future-like` object that runs a Python coroutine.",
                "reference": "Objek `Future-like` yang menjalankan coroutine Python.",
                "hypothesis": "Objek `Future` yang menjalankan coroutine Python.",
                "qa_status": "accepted",
            }
        )
        assert corrupted["tech_token_corrupted"] is True
        assert corrupted["tech_token_whitespace_drift"] is False
        assert corrupted["corrupted_tokens"] == ["Future-like"]
        assert corrupted["is_defective"] is True

        drift = classify_item_defects(
            {
                "id": "tok-2",
                "source": "Check `sys.prefix!= sys.base_prefix` to detect a venv.",
                "reference": "Periksa `sys.prefix!= sys.base_prefix` untuk mendeteksi venv.",
                "hypothesis": "Periksa `sys.prefix != sys.base_prefix` untuk mendeteksi venv.",
                "qa_status": "accepted",
            }
        )
        assert drift["tech_token_corrupted"] is False
        assert drift["tech_token_whitespace_drift"] is True
        assert drift["whitespace_drift_tokens"] == ["sys.prefix!= sys.base_prefix"]
        assert drift["is_defective"] is True

    def test_detects_prompt_leak_cjk_empty_and_failsafe_vs_untranslated_silent(self):
        prompt = classify_item_defects(
            {
                "id": "p-1",
                "source": "Save configuration.",
                "reference": "Simpan konfigurasi.",
                "hypothesis": "ATURAN OUTPUT: Simpan konfigurasi.",
                "qa_status": "accepted",
            }
        )
        assert prompt["prompt_leak"] is True

        cjk = classify_item_defects(
            {
                "id": "c-1",
                "source": "Save configuration.",
                "reference": "Simpan konfigurasi.",
                "hypothesis": "Simpan konfigurasi 系统 ini.",
                "qa_status": "accepted",
            }
        )
        assert cjk["cjk_contamination"] is True

        empty = classify_item_defects(
            {
                "id": "e-1",
                "source": "Save configuration.",
                "reference": "Simpan konfigurasi.",
                "hypothesis": "   ",
                "qa_status": "accepted",
            }
        )
        assert empty["empty_output"] is True

        failsafe = classify_item_defects(
            {
                "id": "f-1",
                "source": "The system is the best tool for this kind of operation.",
                "reference": "Sistem ini adalah alat terbaik untuk operasi ini.",
                "hypothesis": "The system is the best tool for this kind of operation.",
                "qa_status": "rejected",
            }
        )
        assert failsafe["failsafe_reverted"] is True
        assert failsafe["untranslated_silent"] is False
        assert failsafe["is_defective"] is False
        assert failsafe["is_clean_translated_intact"] is False

        silent = classify_item_defects(
            {
                "id": "u-1",
                "source": "The system is the best tool for this kind of operation.",
                "reference": "Sistem ini adalah alat terbaik untuk operasi ini.",
                "hypothesis": "The system is the best tool for this kind of operation.",
                "qa_status": "accepted",
            }
        )
        assert silent["failsafe_reverted"] is False
        assert silent["untranslated_silent"] is True
        assert silent["is_defective"] is True

        silent_unchanged = classify_item_defects(
            {
                "id": "u-2",
                "source": "Squash and merge pull request",
                "reference": "Gabungkan dan rapikan Pull Request",
                "hypothesis": "Squash and merge pull request",
                "qa_status": "unchanged",
            }
        )
        assert silent_unchanged["failsafe_reverted"] is False
        assert silent_unchanged["untranslated_silent"] is True
        assert silent_unchanged["is_defective"] is True

        legit_unchanged = classify_item_defects(
            {
                "id": "u-3",
                "source": "pip install numpy",
                "reference": "pip install numpy",
                "hypothesis": "pip install numpy",
                "qa_status": "unchanged",
            }
        )
        assert legit_unchanged["untranslated_silent"] is False
        assert legit_unchanged["is_defective"] is False


class TestSummarizeAndCli:
    def test_summarize_and_cli_exports_markdown_and_csv(self, tmp_path):
        off_report = {
            "model": "mars-translator-gemma4:latest",
            "qa_glossary_enabled": False,
            "mean_chrf": 75.0,
            "mean_token_f1": 78.0,
            "mean_technical_preservation": 0.67,
            "mean_technical_preservation_with_tokens": 0.5,
            "technical_token_items": 2,
            "gpu_vram_mb": 2824.6,
            "gpu_percent": 100,
            "total_elapsed_s": 10.0,
            "segments_per_sec": 0.3,
            "tokens_per_sec": 50.0,
            "fallback_calls": 0,
            "fallback_rate": 0.0,
            "qa_rejected_count": 0,
            "qa_rejection_rate": 0.0,
            "items": [
                {
                    "id": "i1",
                    "source": "Use `Future-like` and `Array<number>`.",
                    "reference": "Gunakan `Future-like` dan `Array<number>`.",
                    "hypothesis": "Gunakan `Future` dan `Array&lt;number&gt;`.",
                    "qa_status": "accepted",
                    "chrf": 60.0,
                    "token_f1": 65.0,
                    "technical_preservation": 0.0,
                },
                {
                    "id": "i2",
                    "source": "Check `sys.prefix!= sys.base_prefix`.",
                    "reference": "Periksa `sys.prefix!= sys.base_prefix`.",
                    "hypothesis": "Periksa `sys.prefix != sys.base_prefix`.",
                    "qa_status": "accepted",
                    "chrf": 95.0,
                    "token_f1": 96.0,
                    "technical_preservation": 0.0,
                },
                {
                    "id": "i3",
                    "source": "Save the file.",
                    "reference": "Simpan file tersebut.",
                    "hypothesis": "Simpan file tersebut.",
                    "qa_status": "accepted",
                    "chrf": 100.0,
                    "token_f1": 100.0,
                    "technical_preservation": 1.0,
                },
            ],
        }
        on_report = {
            "model": "mars-translator-gemma4:latest",
            "qa_glossary_enabled": True,
            "mean_chrf": 92.0,
            "mean_token_f1": 93.0,
            "mean_technical_preservation": 1.0,
            "mean_technical_preservation_with_tokens": 1.0,
            "technical_token_items": 2,
            "gpu_vram_mb": 2824.6,
            "gpu_percent": 100,
            "total_elapsed_s": 11.0,
            "segments_per_sec": 0.27,
            "tokens_per_sec": 52.0,
            "fallback_calls": 1,
            "fallback_rate": 100.0,
            "qa_rejected_count": 0,
            "qa_rejection_rate": 0.0,
            "items": [
                {
                    "id": "i1",
                    "source": "Use `Future-like` and `Array<number>`.",
                    "reference": "Gunakan `Future-like` dan `Array<number>`.",
                    "hypothesis": "Gunakan `Future-like` dan `Array<number>`.",
                    "qa_status": "accepted",
                    "chrf": 100.0,
                    "token_f1": 100.0,
                    "technical_preservation": 1.0,
                },
                {
                    "id": "i2",
                    "source": "Check `sys.prefix!= sys.base_prefix`.",
                    "reference": "Periksa `sys.prefix!= sys.base_prefix`.",
                    "hypothesis": "Periksa `sys.prefix!= sys.base_prefix`.",
                    "qa_status": "accepted",
                    "chrf": 100.0,
                    "token_f1": 100.0,
                    "technical_preservation": 1.0,
                },
                {
                    "id": "i3",
                    "source": "Save the file.",
                    "reference": "Simpan file tersebut.",
                    "hypothesis": "Simpan file tersebut.",
                    "qa_status": "accepted",
                    "chrf": 100.0,
                    "token_f1": 100.0,
                    "technical_preservation": 1.0,
                },
            ],
        }

        s_off = summarize_report_defects("QA OFF", off_report)
        s_on = summarize_report_defects("QA ON", on_report)

        assert s_off["clean_translated_intact_count"] == 1
        assert s_off["defective_items_count"] == 2
        assert s_off["failsafe_reverted_count"] == 0
        assert s_off["total_source_tech_tokens"] == 3
        assert s_off["broken_tech_tokens_count"] == 3
        assert s_off["category_counts"]["xml_entity_or_tag_leak"] == 1
        assert s_off["category_counts"]["tech_token_corrupted"] == 1
        assert s_off["category_counts"]["tech_token_whitespace_drift"] == 1

        assert s_on["clean_translated_intact_count"] == 3
        assert s_on["defective_items_count"] == 0
        assert s_on["broken_tech_tokens_count"] == 0

        affected = build_affected_comparison([s_off, s_on])
        assert [row["id"] for row in affected] == ["i1", "i2"]

        off_path = tmp_path / "off.json"
        on_path = tmp_path / "on.json"
        md_path = tmp_path / "report.md"
        csv_path = tmp_path / "report.csv"
        off_path.write_text(json.dumps(off_report), encoding="utf-8")
        on_path.write_text(json.dumps(on_report), encoding="utf-8")

        rc = compare_main(
            [
                "--input",
                f"QA OFF={off_path}",
                "--input",
                f"QA ON={on_path}",
                "--markdown",
                str(md_path),
                "--csv",
                str(csv_path),
            ]
        )
        assert rc == 0
        md_text = md_path.read_text(encoding="utf-8")
        assert "`i1`" in md_text
        assert "`i2`" in md_text
        assert "QA OFF" in md_text and "QA ON" in md_text

        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == 2
        assert rows[0]["label"] == "QA OFF"
        assert rows[0]["defective_items_count"] == "2"
        assert rows[0]["xml_protocol_only_defect_count"] == "1"
        assert rows[0]["xml_protocol_defect_ids"] == "i1"
        assert rows[0]["pure_llm_generative_defect_count"] == "1"
        assert rows[0]["pure_llm_generative_defect_ids"] == "i2"
        assert rows[1]["label"] == "QA ON"
        assert rows[1]["defective_items_count"] == "0"

    def test_defect_origin_breakdown_xml_vs_pure_llm_and_formal_labels(self):
        off_report = {
            "model": "mars-translator-gemma4:latest",
            "qa_glossary_enabled": False,
            "items": [
                {
                    "id": "eval-76",
                    "source": "Use `Array<number>` and `T<U>`.",
                    "reference": "Gunakan `Array<number>` dan `T<U>`.",
                    "hypothesis": "Gunakan `Array&lt;number&gt;` dan `T&lt;U&gt;`.",
                    "qa_status": "accepted",
                    "technical_preservation": 0.0,
                },
                {
                    "id": "eval-179",
                    "source": "Plain `--fixup=`<commit> creates a commit.",
                    "reference": "Flag `--fixup=`<commit> membuat commit.",
                    "hypothesis": "Flag `--fixup=`&lt;commit&gt; membuat commit.",
                    "qa_status": "accepted",
                    "technical_preservation": 1.0,
                },
                {
                    "id": "eval-55",
                    "source": "A `Future-like` object runs a coroutine.",
                    "reference": "Objek `Future-like` menjalankan coroutine.",
                    "hypothesis": "Objek `Future` menjalankan coroutine.",
                    "qa_status": "accepted",
                    "technical_preservation": 0.0,
                },
            ],
        }
        on_report = {
            "model": "mars-translator-gemma4:latest",
            "qa_glossary_enabled": True,
            "fallback_calls": 1,
            "fallback_rate": 5.0,
            "final_failsafe_count": 0,
            "final_failsafe_rate": 0.0,
            "items": [
                {
                    "id": "eval-76",
                    "source": "Use `Array<number>` and `T<U>`.",
                    "reference": "Gunakan `Array<number>` dan `T<U>`.",
                    "hypothesis": "Gunakan `Array<number>` dan `T<U>`.",
                    "qa_status": "accepted",
                    "technical_preservation": 1.0,
                },
                {
                    "id": "eval-179",
                    "source": "Plain `--fixup=`<commit> creates a commit.",
                    "reference": "Flag `--fixup=`<commit> membuat commit.",
                    "hypothesis": "Flag `--fixup=`<commit> membuat commit.",
                    "qa_status": "accepted",
                    "technical_preservation": 1.0,
                },
                {
                    "id": "eval-55",
                    "source": "A `Future-like` object runs a coroutine.",
                    "reference": "Objek `Future-like` menjalankan coroutine.",
                    "hypothesis": "Objek `Future-like` menjalankan coroutine.",
                    "qa_status": "accepted",
                    "technical_preservation": 1.0,
                },
            ],
        }

        s_off = summarize_report_defects("QA-Off", off_report)
        s_on = summarize_report_defects("QA-On", on_report)

        assert s_off["defective_items_count"] == 3
        assert s_off["xml_protocol_only_defect_count"] == 2
        assert s_off["xml_protocol_defect_ids"] == ["eval-76", "eval-179"]
        assert s_off["xml_overlap_tech_ids"] == ["eval-76"]
        assert s_off["pure_llm_generative_defect_count"] == 1
        assert s_off["pure_llm_generative_defect_ids"] == ["eval-55"]

        assert s_on["defective_items_count"] == 0
        assert s_on["xml_protocol_only_defect_count"] == 0
        assert s_on["pure_llm_generative_defect_count"] == 0

        affected = build_affected_comparison([s_off, s_on])
        md = render_markdown_report([s_off, s_on], affected)
        assert "QA-Off" in md and "QA-On" in md
        assert "Asal Cacat: Protokol Isolasi XML" in md
        assert "Asal Cacat: Generatif Murni LLM" in md
        assert "`eval-76`" in md
        for forbidden in ("Opsi B", "QA ON v1", "QA ON v2", "QA OFF"):
            assert forbidden not in md

        status_str, note_str = _build_table5_note(
            "eval-55",
            s_off["items_by_id"]["eval-55"],
            s_on["items_by_id"]["eval-55"],
        )
        assert "QA-Off" in status_str and "QA-On" in status_str
        assert "Opsi B" not in note_str and "QA-On" in note_str

    def test_collect_pytest_counts_includes_this_test_file(self):
        counts = collect_pytest_counts()
        assert "test_compare_qa_defects.py" in counts
        assert counts["test_compare_qa_defects.py"] >= 6
        assert "test_eval_runner.py" in counts
        assert counts["test_eval_runner.py"] >= 19

    def test_update_excel_workbook_formal_labels_and_headers(self, tmp_path):
        import importlib.util
        import shutil
        import subprocess

        repo_root = Path(__file__).resolve().parents[2]
        src_xlsx = repo_root / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator.xlsx"
        dst_xlsx = tmp_path / "copy.xlsx"
        shutil.copy2(src_xlsx, dst_xlsx)

        py_exe = (
            sys.executable
            if importlib.util.find_spec("openpyxl") is not None
            else (shutil.which("python") or sys.executable)
        )
        script = (
            "import json, sys; from pathlib import Path; import openpyxl; "
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "from compare_qa_defects import _format_fallback_failsafe_cell, build_affected_comparison, collect_vitest_counts, summarize_report_defects, update_excel_workbook; "
            f"repo_root = Path({str(repo_root)!r}); "
            f"dst_xlsx = Path({str(dst_xlsx)!r}); "
            "off_report = json.loads((repo_root / 'Artikel/eval_results/s1_off_t0.json').read_text(encoding='utf-8')); "
            "on_report = json.loads((repo_root / 'Artikel/eval_results/s1_mask_t0.json').read_text(encoding='utf-8')); "
            "s_off = summarize_report_defects('QA-Off', off_report); "
            "s_on = summarize_report_defects('QA-On', on_report); "
            "summaries = [s_off, s_on]; "
            "affected = build_affected_comparison(summaries); "
            "update_excel_workbook(xlsx_path=dst_xlsx, summaries=summaries, affected=affected, off_summary=s_off, on_summary=s_on, off_report=off_report, on_report=on_report, pytest_counts={'test_eval_runner.py': 24, 'test_extra.py': 5}); "
            "wb = openpyxl.load_workbook(dst_xlsx, data_only=False); "
            "assert 'Tabel5_Ablasi_Glosarium' in wb.sheetnames; "
            "assert 'Tabel6_Model_Batch_Cache' in wb.sheetnames; "
            "assert 'Tabel6_Kinerja_Model_Batch_Cache' not in wb.sheetnames; "
            "assert all(len(name) <= 31 for name in wb.sheetnames); "
            "import zipfile; "
            "assert 'Tabel7_Kualitatif' in wb.sheetnames; "
            "assert 'Grafik_Evaluasi_Bab3' in wb.sheetnames; "
            "assert 'Statistik_SINTA2' in wb.sheetnames; "
            "assert 'Analisis_Database_Live' in wb.sheetnames; "
            "assert len(wb['Analisis_Database_Live']._charts) == 2; "
            "ws_g = wb['Grafik_Evaluasi_Bab3']; "
            "assert len(ws_g._charts) == 6; "
            "assert all(str(ws_g[c].value).startswith('=') for c in ('B6', 'B12', 'C12', 'B21', 'B28', 'D28', 'B33', 'C33')); "
            "zf = zipfile.ZipFile(dst_xlsx); "
            "chart_xmls = [n for n in zf.namelist() if n.startswith('xl/charts/chart') and n.endswith('.xml')]; "
            "assert len(chart_xmls) == 8; "
            "assert all(('overlay val=\"0\"' in zf.read(n).decode('utf-8')) and ('overlay val=\"1\"' not in zf.read(n).decode('utf-8')) for n in chart_xmls); "
            "assert 'Tabel4_Batch_dan_Cache' not in wb.sheetnames; "
            "assert 'Tabel5_Kualitatif' not in wb.sheetnames; "
            "ws3 = wb['Tabel3_Mutu_dan_Model']; "
            "assert ws3['A5'].value == 'S1-A'; "
            "assert ws3['A6'].value == 'S1-B'; "
            "assert ws3['A7'].value == 'Delta'; "
            "assert ws3['A8'].value == 'S2-A'; "
            "assert ws3['A9'].value == 'S2-A0'; "
            "assert ws3['A13'].value == 'S2-E'; "
            "assert ws3.max_row == 15; "
            "assert ws3['I4'].value == 'Fallback / Fail-Safe (%)'; "
            "expected_fb_fs = _format_fallback_failsafe_cell(on_report); "
            "assert ws3['I6'].value == expected_fb_fs; "
            "glossary_data = json.loads((repo_root / 'server/app/data/glossary.json').read_text(encoding='utf-8')); "
            "n_rules = len(glossary_data.get('corrections') or []); "
            "live_glos_path = repo_root / 'Artikel/eval_results/glossary_live_on.json'; "
            "live_glos = json.loads(live_glos_path.read_text(encoding='utf-8')) if live_glos_path.exists() else None; "
            "expected_live_rules = int(live_glos.get('target_term_total', live_glos.get('total_items', n_rules))) if isinstance(live_glos, dict) else n_rules; "
            "ws5_g = wb['Tabel5_Ablasi_Glosarium']; "
            "assert ws5_g['B6'].value == f'0/{n_rules}'; "
            "assert ws5_g['B7'].value == f'{n_rules}/{n_rules}'; "
            "assert str(ws5_g['B11'].value).endswith(f'/{expected_live_rules})'); "
            "assert len(wb.sheetnames) == 11; "
            "assert all(wb[s].freeze_panes is not None and wb[s].sheet_properties.tabColor is not None and wb[s].page_setup.orientation == 'landscape' and wb[s].sheet_properties.pageSetUpPr.fitToPage is True for s in wb.sheetnames); "
            "ws7 = wb['Tabel7_Kualitatif']; "
            "assert (ws7.column_dimensions['D'].width or 0) >= 35; "
            "assert (ws7.column_dimensions['F'].width or 0) >= 35; "
            "ws_unit = wb['Ringkasan_Uji_Unit_3_1']; "
            "unit_files = [ws_unit.cell(r, 2).value for r in range(5, ws_unit.max_row + 1)]; "
            "assert 'server/tests/test_extra.py' in unit_files; "
            "expected_vitest = collect_vitest_counts(); "
            "vitest_rows = [(ws_unit.cell(r, 2).value, ws_unit.cell(r, 3).value) for r in range(5, ws_unit.max_row + 1) if str(ws_unit.cell(r, 2).value or '').startswith('extension/tests/') and str(ws_unit.cell(r, 2).value or '').endswith('.test.ts')]; "
            "assert len(vitest_rows) == len(expected_vitest); "
            "assert sum(int(c) for _, c in vitest_rows) == sum(expected_vitest.values()); "
            "assert sum(int(c) for _, c in vitest_rows) >= 57; "
            "ws_audit = wb['Audit_Kerusakan_QA']; "
            "audit_text = '\\n'.join(str(cell.value) for row in ws_audit.iter_rows() for cell in row if cell.value is not None); "
            "assert 'Asal Cacat: Protokol Isolasi XML' in audit_text; "
            "assert 'Asal Cacat: Generatif Murni LLM' in audit_text; "
            "assert all(f not in audit_text for f in ('Opsi B', 'QA ON v1', 'QA ON v2', 'QA OFF'));"
        )
        proc = subprocess.run([py_exe, "-c", script], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr + proc.stdout

    def test_format_fallback_failsafe_cell_uses_repeated_stats_means(self):
        assert _format_fallback_failsafe_cell(None) == "—"
        assert _format_fallback_failsafe_cell({}) == "—"

        # When repeated_stats has means, they must win over top-level last-run scalars.
        rpt_with_rep = {
            "fallback_rate": 9.0,
            "final_failsafe_rate": 7.5,
            "qa_rejection_rate": 6.0,
            "repeated_stats": {
                "fallback_rate": {"mean": 3.5},
                "final_failsafe_rate": {"mean": 1.25},
            },
        }
        assert _format_fallback_failsafe_cell(rpt_with_rep) == "3.50% / 1.25%"

        # Partial repeated_stats falls back per-key to top-level scalars / qa_rejection_rate.
        rpt_partial = {
            "fallback_rate": 4.0,
            "qa_rejection_rate": 2.25,
            "repeated_stats": {
                "fallback_rate": {"mean": 1.5},
            },
        }
        assert _format_fallback_failsafe_cell(rpt_partial) == "1.50% / 2.25%"

        # Absent repeated_stats falls back to top-level scalars.
        rpt_no_rep = {
            "fallback_rate": 4.0,
            "qa_rejection_rate": 0.5,
        }
        assert _format_fallback_failsafe_cell(rpt_no_rep) == "4.00% / 0.50%"

    def test_tabel3_and_tabel6_use_repeated_stats_and_shuffle_seed(self):
        import importlib.util
        import shutil
        import subprocess

        if importlib.util.find_spec("openpyxl") is None:
            sys_py = shutil.which("python")
            if not sys_py or Path(sys_py).resolve() == Path(sys.executable).resolve():
                pytest.skip("openpyxl not available in current or system Python")
            proc = subprocess.run(
                [
                    sys_py,
                    "-m",
                    "pytest",
                    str(Path(__file__)),
                    "-k",
                    "test_tabel3_and_tabel6_use_repeated_stats_and_shuffle_seed",
                    "-q",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert proc.returncode == 0, proc.stderr + proc.stdout
            return

        import openpyxl

        from excel_report import WorkbookContext, _rpt_val
        from excel_report.sheets_eval import build_tabel3_sheet, build_tabel6_perf_sheet
        from excel_report.styles import build_excel_theme

        off_rpt = {
            "total_items": 500,
            "technical_token_items": 340,
            "fallback_rate": 10.0,
            "final_failsafe_rate": 5.0,
            "repeated_stats": {
                "fallback_rate": {"mean": 1.0},
                "final_failsafe_rate": {"mean": 0.2},
                "mean_chrf": {"mean": 70.0},
                "mean_token_f1": {"mean": 72.0},
                "mean_technical_preservation": {"mean": 0.8},
                "mean_technical_preservation_with_tokens": {"mean": 0.7},
            },
        }
        on_rpt = {
            "total_items": 500,
            "technical_token_items": 340,
            "shuffle_seed": 42,
            "repeats": 3,
            "warmup_batches": 1,
            "fallback_rate": 12.0,
            "final_failsafe_rate": 4.0,
            "repeated_stats": {
                "fallback_rate": {"mean": 4.5},
                "final_failsafe_rate": {"mean": 0.6},
                "mean_chrf": {"mean": 81.0},
                "mean_token_f1": {"mean": 83.0},
                "mean_technical_preservation": {"mean": 1.0},
                "mean_technical_preservation_with_tokens": {"mean": 1.0},
                "total_elapsed_s": {"mean": 350.0},
                "latency_p50_ms": {"mean": 6800.0},
                "latency_p95_ms": {"mean": 9600.0},
                "per_item_latency_p50_ms": {"mean": 680.0},
                "per_item_latency_p95_ms": {"mean": 960.0},
                "segments_per_sec": {"mean": 1.43},
                "tokens_per_sec": {"mean": 66.5},
            },
        }
        s2b_rpt = {
            "repeats": 3,
            "warmup_batches": 1,
            "fallback_rate": 9.0,
            "repeated_stats": {
                "fallback_rate": {"mean": 2.25},
                "final_failsafe_rate": {"mean": 0.0},
                "total_elapsed_s": {"mean": 120.0},
                "latency_p50_ms": {"mean": 2400.0},
                "latency_p95_ms": {"mean": 3100.0},
                "per_item_latency_p50_ms": {"mean": 240.0},
                "per_item_latency_p95_ms": {"mean": 310.0},
                "segments_per_sec": {"mean": 4.17},
                "tokens_per_sec": {"mean": 80.0},
            },
        }

        wb = openpyxl.Workbook()
        ctx = WorkbookContext(
            wb=wb,
            theme=build_excel_theme(),
            summaries=[],
            affected=[],
            off_summary={"label": "QA-Off"},
            on_summary={"label": "QA-On"},
            off_report=off_rpt,
            on_report=on_rpt,
            base_report=None,
            tok_items=340,
            total_items=500,
            off_label="QA-Off",
            on_label="QA-On",
            effective_pytest_counts={},
            effective_vitest_counts={},
            glossary_replay_off=None,
            glossary_replay_on=None,
            glossary_live_off=None,
            glossary_live_on=None,
            n_glossary_rules=0,
            n_live_glossary_rules=0,
            live_api_rpt=None,
            live_sub_rpt=None,
            live_web_rpt=None,
            live_db_audit=None,
            s2_specs=[("S2-B", "gemma4:e2b", "Artikel/eval_results/s2_e2b.json")],
            s2_reports={"S2-B": s2b_rpt},
            s3_bs1_rpt=None,
            s3_bs5_rpt=None,
            s3_bs20_rpt=None,
            s4_cold_rpt=on_rpt,
            s4_cold_src="Artikel/eval_results/s1_mask_t0.json",
            s4_warm_rpt=None,
            s4_warm_src="Artikel/eval_results/s4_warm_cache.json",
            defect_categories=(),
            table5_default_ids=(),
            rpt_val=_rpt_val,
            format_fallback_failsafe_cell=_format_fallback_failsafe_cell,
            build_table5_note=lambda *args, **kwargs: ("", ""),
            status_badge=lambda r: "OK" if r else "TODO",
        )

        build_tabel3_sheet(ctx)
        build_tabel6_perf_sheet(ctx)

        ws3 = wb["Tabel3_Mutu_dan_Model"]
        assert ws3["I5"].value == "1.00% / 0.20%"
        assert ws3["I6"].value == "4.50% / 0.60%"
        assert ws3["I7"].value == "+3.50 / +0.40 pp"
        assert "shuffle_seed=42" in str(ws3["A2"].value)
        assert "shuffle_seed=42" in str(ws3.cell(row=ws3.max_row, column=1).value)

        ws6 = wb["Tabel6_Model_Batch_Cache"]
        assert ws6["I6"].value == 4.5
        assert ws6["I7"].value == 2.25
        assert "shuffle_seed=42" in str(ws6["A2"].value)
        assert "shuffle_seed=42" in str(ws6.cell(row=ws6.max_row, column=1).value)

    def test_live_db_sheet_and_rpt_val_handle_none_metrics_without_crashing(self):
        import importlib.util
        import shutil
        import subprocess

        from excel_report import _rpt_val

        assert _rpt_val({"mean_chrf": None, "repeated_stats": {"mean_chrf": {"mean": None}}}, "mean_chrf", 1.5) == 1.5
        assert _rpt_val({"repeated_stats": {"mean_chrf": None}}, "mean_chrf", 2.5) == 2.5

        if importlib.util.find_spec("openpyxl") is None:
            sys_py = shutil.which("python")
            if not sys_py or Path(sys_py).resolve() == Path(sys.executable).resolve():
                pytest.skip("openpyxl not available in current or system Python")
            proc = subprocess.run(
                [
                    sys_py,
                    "-m",
                    "pytest",
                    str(Path(__file__)),
                    "-k",
                    "test_live_db_sheet_and_rpt_val_handle_none_metrics_without_crashing",
                    "-q",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert proc.returncode == 0, proc.stderr + proc.stdout
            return

        import openpyxl

        from excel_report import WorkbookContext
        from excel_report.sheets_live import build_live_db_analysis_sheet
        from excel_report.styles import build_excel_theme

        wb = openpyxl.Workbook()
        ctx = WorkbookContext(
            wb=wb,
            theme=build_excel_theme(),
            summaries=[],
            affected=[],
            off_summary={},
            on_summary={},
            off_report={},
            on_report={},
            base_report=None,
            tok_items=0,
            total_items=0,
            off_label="QA-Off",
            on_label="QA-On",
            effective_pytest_counts={},
            effective_vitest_counts={},
            glossary_replay_off=None,
            glossary_replay_on=None,
            glossary_live_off=None,
            glossary_live_on=None,
            n_glossary_rules=0,
            n_live_glossary_rules=0,
            live_api_rpt=None,
            live_sub_rpt=None,
            live_web_rpt=None,
            live_db_audit={
                "total_cached_nodes": 1,
                "server_log_inference": {
                    "total_calls": 0,
                    "http_200_calls": 0,
                    "p50_ms": None,
                    "p95_ms": None,
                    "mean_ms": None,
                },
                "deep_analysis": {
                    "sessions": [],
                    "word_length_buckets": [],
                    "site_breakdown": [],
                    "server_log_latest": {
                        "total_calls": 0,
                        "http_200_calls": 0,
                        "p50_ms": None,
                        "p95_ms": None,
                        "mean_ms": None,
                        "hours_included": [],
                    },
                    "latency_buckets_latest": [],
                    "tech_token_samples": [],
                },
            },
            s2_specs=[],
            s2_reports={},
            s3_bs1_rpt=None,
            s3_bs5_rpt=None,
            s3_bs20_rpt=None,
            s4_cold_rpt={},
            s4_cold_src="",
            s4_warm_rpt=None,
            s4_warm_src="",
            defect_categories=(),
            table5_default_ids=(),
            rpt_val=_rpt_val,
            format_fallback_failsafe_cell=_format_fallback_failsafe_cell,
            build_table5_note=lambda *args, **kwargs: ("", ""),
            status_badge=lambda r: "OK" if r else "TODO",
        )
        build_live_db_analysis_sheet(ctx)
        assert "Analisis_Database_Live" in wb.sheetnames
