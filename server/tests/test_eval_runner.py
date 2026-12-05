import json
from pathlib import Path
import sys

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_eval import (  # noqa: E402
    DEFAULT_DATASET_PATH,
    compute_chrf,
    compute_percentile,
    compute_technical_preservation,
    compute_token_f1,
    extract_technical_tokens,
    has_prompt_leak,
    load_eval_dataset,
    main as eval_main,
    parse_eval_record,
    run_live_eval_async,
    run_offline_eval,
)


class TestMetrics:
    def test_chrf_exact_partial_and_mismatch(self):
        assert compute_chrf("Unduh file subtitle.", "Unduh file subtitle.") == 100.0
        # Short string shorter than default n=6 should still score 100.0 on exact match
        assert compute_chrf("Skema", "Skema") == 100.0

        partial = compute_chrf(
            "Jalankan server FastAPI lokal.",
            "Jalankan server lokal.",
        )
        assert 20.0 < partial < 95.0

        assert compute_chrf("Halo dunia", "xyz qwert") == 0.0
        assert compute_chrf("Halo dunia", "") == 0.0
        assert compute_chrf("", "") == 100.0

    def test_chrf_invalid_parameters(self):
        with pytest.raises(ValueError):
            compute_chrf("abc", "abc", n=0)
        with pytest.raises(ValueError):
            compute_chrf("abc", "abc", beta=0.0)

    def test_token_f1_exact_partial_and_mismatch(self):
        assert (
            compute_token_f1(
                "Simpan file state Terraform.",
                "simpan file state terraform!",
            )
            == 100.0
        )

        partial = compute_token_f1(
            "Konfigurasikan peran dan kebijakan IAM",
            "Konfigurasikan peran IAM",
        )
        # 3 overlap out of 5 ref and 3 hyp -> P=1.0, R=0.6, F1=75.0
        assert partial == pytest.approx(75.0)

        assert compute_token_f1("Satu dua tiga", "Empat lima enam") == 0.0
        assert compute_token_f1("Satu dua", "") == 0.0
        assert compute_token_f1("", "") == 100.0

    def test_extract_technical_tokens_categories(self):
        text = (
            "Run `npm run dev` with --dry-run and --max_items=5, "
            "visit https://example.com/docs/v1, pass {user_id} and {{CODE_0}}, "
            "and call getUserData with snake_case_var."
        )
        tokens = extract_technical_tokens(text)
        assert tokens == {
            "npm run dev",
            "--dry-run",
            "--max_items",
            "https://example.com/docs/v1",
            "{user_id}",
            "{{CODE_0}}",
            "getUserData",
            "snake_case_var",
        }

    def test_extract_technical_tokens_trims_url_punctuation(self):
        text = "Lihat dokumentasi di (https://ollama.com/library/qwen3)."
        tokens = extract_technical_tokens(text)
        assert tokens == {"https://ollama.com/library/qwen3"}

    def test_technical_preservation_ratios(self):
        source = (
            "Call getUserData({user_id}) via https://api.example.com "
            "using `npm install` and --verbose."
        )
        preserved_all = (
            "Panggil getUserData({user_id}) melalui https://api.example.com "
            "menggunakan `npm install` dan --verbose."
        )
        assert compute_technical_preservation(source, preserved_all) == pytest.approx(1.0)

        preserved_partial = (
            "Panggil getUserData({id_pengguna}) melalui https://api.example.com "
            "menggunakan pemasangan paket dan --verbose."
        )
        # 3 of 5 preserved: getUserData, https://api.example.com, --verbose
        assert compute_technical_preservation(source, preserved_partial) == pytest.approx(
            0.6
        )

        assert compute_technical_preservation(source, "Teks tanpa token.") == 0.0
        assert compute_technical_preservation("Plain sentence.", "Kalimat biasa.") == 1.0

    def test_compute_percentile_and_prompt_leak(self):
        assert compute_percentile([], 50.0) == 0.0
        assert compute_percentile([42.0], 95.0) == 42.0
        assert compute_percentile([10.0, 20.0, 30.0, 40.0, 50.0], 50.0) == 30.0
        assert compute_percentile([10.0, 20.0, 30.0, 40.0, 50.0], 95.0) == pytest.approx(
            48.0
        )

        assert has_prompt_leak("Hasil bersih.") is False
        assert has_prompt_leak("ATURAN OUTPUT: salin ini") is True
        assert has_prompt_leak("Halo <text_to_translate>") is True


class TestDatasetAndOfflineEval:
    def test_parse_chatml_and_source_target_records(self):
        chatml = {
            "messages": [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "Terjemahkan:\nHello world"},
                {"role": "assistant", "content": "Halo dunia"},
            ]
        }
        rec1 = parse_eval_record(chatml, index=1)
        assert rec1.id == "eval-1"
        assert rec1.source == "Hello world"
        assert rec1.reference == "Halo dunia"

        flat = {"id": "custom-2", "source": "Run `pytest`", "target": "Jalankan `pytest`"}
        rec2 = parse_eval_record(flat, index=2)
        assert rec2.id == "custom-2"
        assert rec2.source == "Run `pytest`"
        assert rec2.reference == "Jalankan `pytest`"

    def test_load_golden_eval_dataset(self):
        records = load_eval_dataset(DEFAULT_DATASET_PATH, limit=10)
        assert len(records) == 10
        assert records[0].id == "eval-1"
        assert not records[0].source.startswith("Terjemahkan:")
        assert all(rec.source and rec.reference for rec in records)

    def test_run_offline_eval_golden_subset(self, tmp_path):
        report = run_offline_eval(DEFAULT_DATASET_PATH, limit=15)
        assert report["mode"] == "offline"
        assert report["total_items"] == 15
        assert report["qa_rejected_count"] == 0
        assert report["qa_rejection_rate"] == 0.0
        assert report["prompt_leak_count"] == 0
        assert report["mean_chrf"] > 90.0
        assert report["mean_token_f1"] > 90.0
        assert len(report["items"]) == 15

        # Also test CLI --offline with --output on a small source/target fixture
        sample_jsonl = tmp_path / "sample.jsonl"
        output_json = tmp_path / "report.json"
        sample_jsonl.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "source": "Use `useClient` from https://react.dev.",
                            "target": "Gunakan `useClient` dari https://react.dev.",
                        }
                    ),
                    json.dumps(
                        {
                            "source": "Save the configuration file before running tests.",
                            "target": "Simpan file konfigurasi sebelum menjalankan pengujian.",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        exit_code = eval_main(
            [
                "--offline",
                "--dataset",
                str(sample_jsonl),
                "--output",
                str(output_json),
                "--strict",
            ]
        )
        assert exit_code == 0
        saved = json.loads(output_json.read_text(encoding="utf-8"))
        assert saved["total_items"] == 2
        assert saved["qa_rejected_count"] == 0
        assert saved["mean_chrf"] == 100.0
        assert saved["mean_token_f1"] == 100.0
        assert saved["mean_technical_preservation"] == 1.0

    @pytest.mark.asyncio
    async def test_run_live_eval_with_mocked_ollama(self, mock_ollama_client, tmp_path):
        sample_jsonl = tmp_path / "live_sample.jsonl"
        sample_jsonl.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "source": "Save your work before exiting.",
                            "target": "Simpan pekerjaan Anda sebelum keluar.",
                        }
                    ),
                    json.dumps(
                        {
                            "source": "Use `npm install` to install packages.",
                            "target": "Gunakan `npm install` untuk menginstal paket.",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        mock_ollama_client.generate.return_value = (
            "[1] Simpan pekerjaan Anda sebelum keluar.\n"
            "[2] Gunakan `npm install` untuk menginstal paket."
        )

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
        )
        assert report["mode"] == "live"
        assert report["total_items"] == 2
        assert report["mean_chrf"] == 100.0
        assert report["mean_token_f1"] == 100.0
        assert report["mean_technical_preservation"] == 1.0
        assert report["qa_rejection_rate"] == 0.0
        assert report["fallback_calls"] == 0
        assert report["latency_p50_ms"] >= 0.0
        assert report["latency_p95_ms"] >= report["latency_p50_ms"]
