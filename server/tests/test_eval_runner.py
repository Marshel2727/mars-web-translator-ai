import json
from pathlib import Path
import re
import sys

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_eval import (  # noqa: E402
    DEFAULT_DATASET_PATH,
    REPO_ROOT,
    _VramMonitor,
    compute_chrf,
    compute_percentile,
    compute_target_term_accuracy,
    compute_technical_preservation,
    compute_token_f1,
    extract_technical_tokens,
    format_eval_summary,
    has_prompt_leak,
    load_eval_dataset,
    main as eval_main,
    parse_eval_record,
    query_nvidia_smi_vram,
    query_ollama_process_vram_mb,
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
    @pytest.fixture(autouse=True)
    def _disable_real_vram_probes(self, monkeypatch):
        import run_eval

        monkeypatch.setattr(run_eval, "query_nvidia_smi_vram", lambda: None)
        monkeypatch.setattr(run_eval, "query_ollama_process_vram_mb", lambda: None)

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
        assert report["qa_glossary_enabled"] is True

    @pytest.mark.asyncio
    async def test_run_live_eval_no_qa_glossary_preserves_raw_output(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "ablation_sample.jsonl"
        sample_jsonl.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "source": "Click the `Submit` button to save.",
                            "target": "Klik tombol `Submit` untuk menyimpan.",
                        }
                    ),
                    json.dumps(
                        {
                            "source": "Check server configuration first.",
                            "target": "Periksa konfigurasi peladen terlebih dahulu.",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        # Item 1 drops `Submit` backtick token + emits leaked prompt marker;
        # with disable_qa_glossary=True it must NOT trigger QA rejection/fallback or glossary rewrite.
        mock_ollama_client.generate.return_value = (
            "[1] ATURAN OUTPUT: Klik tombol Kirim untuk menyimpan.\n"
            "[2] Periksa konfigurasi server terlebih dahulu."
        )

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
            disable_qa_glossary=True,
        )
        assert report["qa_glossary_enabled"] is False
        assert report["qa_rejected_count"] == 0
        assert report["fallback_calls"] == 0
        assert report["prompt_leak_count"] == 1
        assert report["mean_technical_preservation_with_tokens"] == 0.0

    @pytest.mark.asyncio
    async def test_run_live_eval_records_throughput_and_vram_telemetry(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "telemetry_sample.jsonl"
        sample_jsonl.write_text(
            json.dumps(
                {
                    "source": "Enable GPU acceleration.",
                    "target": "Aktifkan akselerasi GPU.",
                }
            )
            + "\n",
            encoding="utf-8",
        )

        async def fake_generate(*args, **kwargs):
            mock_ollama_client.last_generate_stats = {
                "eval_count": 20,
                "eval_duration_ns": 500_000_000,
            }
            return "[1] Aktifkan akselerasi GPU."

        async def fake_gpu_info(model):
            return {
                "on_gpu": True,
                "size_bytes": 6_000_000_000,
                "vram_bytes": 6_144 * 1024 * 1024,
                "gpu_percent": 100,
            }

        mock_ollama_client.generate.side_effect = fake_generate
        mock_ollama_client.get_model_gpu_info.side_effect = fake_gpu_info

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=1,
            use_cache=False,
        )
        assert report["total_eval_tokens"] == 20
        assert report["tokens_per_sec"] == 40.0
        assert report["segments_per_sec"] > 0.0
        assert report["gpu_on_gpu"] is True
        assert report["gpu_vram_mb"] == 6144.0
        assert report["gpu_percent"] == 100

    def test_cli_no_qa_glossary_flag_forwarded(self, monkeypatch, tmp_path):
        captured: dict[str, object] = {}

        def fake_run_live_eval(**kwargs):
            captured.update(kwargs)
            return {
                "mode": "live",
                "dataset": "x",
                "model": "m",
                "qa_glossary_enabled": not kwargs.get("disable_qa_glossary", False),
                "total_items": 0,
                "mean_chrf": 0.0,
                "mean_token_f1": 0.0,
                "mean_technical_preservation": 1.0,
                "mean_technical_preservation_with_tokens": 1.0,
                "technical_token_items": 0,
                "prompt_leak_count": 0,
                "qa_accepted_count": 0,
                "qa_unchanged_count": 0,
                "qa_rejected_count": 0,
                "qa_rejection_rate": 0.0,
                "batch_size": 10,
                "batch_count": 0,
                "total_elapsed_s": 0.0,
                "latency_p50_ms": 0.0,
                "latency_p95_ms": 0.0,
                "per_item_latency_p50_ms": 0.0,
                "per_item_latency_p95_ms": 0.0,
                "fallback_calls": 0,
                "fallback_rate": 0.0,
            }

        monkeypatch.setattr("run_eval.run_live_eval", fake_run_live_eval)
        rc = eval_main(
            [
                "--live",
                "--no-qa-glossary",
                "--qa-mode",
                "base",
                "--no-glossary",
                "--keep-xml-unescape",
                "--temperature",
                "0.0",
                "--top-p",
                "0.9",
                "--warmup-batches",
                "1",
                "--repeats",
                "3",
                "--limit",
                "5",
            ]
        )
        assert rc == 0
        assert captured["disable_qa_glossary"] is True
        assert captured["qa_mode"] == "base"
        assert captured["disable_glossary"] is True
        assert captured["keep_xml_unescape"] is True
        assert captured["temperature"] == 0.0
        assert captured["top_p"] == 0.9
        assert captured["warmup_batches"] == 1
        assert captured["repeats"] == 3
        assert captured["limit"] == 5
        assert captured["shuffle_seed"] is None

    @pytest.mark.parametrize(
        ("cli_extra", "expected_seed"),
        [
            ([], None),
            (["--shuffle-seed", "42"], 42),
        ],
    )
    def test_cli_shuffle_seed_flag_forwarded(
        self, monkeypatch, cli_extra, expected_seed
    ):
        captured: dict[str, object] = {}

        def fake_run_live_eval(**kwargs):
            captured.update(kwargs)
            return {
                "mode": "live",
                "dataset": "x",
                "model": "m",
                "qa_glossary_enabled": True,
                "total_items": 0,
                "mean_chrf": 0.0,
                "mean_token_f1": 0.0,
                "mean_technical_preservation": 1.0,
                "mean_technical_preservation_with_tokens": 1.0,
                "technical_token_items": 0,
                "prompt_leak_count": 0,
                "qa_accepted_count": 0,
                "qa_unchanged_count": 0,
                "qa_rejected_count": 0,
                "qa_rejection_rate": 0.0,
                "batch_size": 10,
                "batch_count": 0,
                "total_elapsed_s": 0.0,
                "latency_p50_ms": 0.0,
                "latency_p95_ms": 0.0,
                "per_item_latency_p50_ms": 0.0,
                "per_item_latency_p95_ms": 0.0,
                "fallback_calls": 0,
                "fallback_rate": 0.0,
                "shuffle_seed": kwargs.get("shuffle_seed"),
            }

        monkeypatch.setattr("run_eval.run_live_eval", fake_run_live_eval)
        rc = eval_main(["--live", *cli_extra])
        assert rc == 0
        assert captured["shuffle_seed"] == expected_seed

    @pytest.mark.asyncio
    async def test_run_live_eval_forwards_temperature_and_top_p(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "temp_sample.jsonl"
        sample_jsonl.write_text(
            json.dumps(
                {
                    "source": "Save the configuration file.",
                    "target": "Simpan file konfigurasi.",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        mock_ollama_client.generate.return_value = "[1] Simpan file konfigurasi."

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=1,
            use_cache=False,
            temperature=0.0,
            top_p=0.85,
        )
        assert report["temperature"] == 0.0
        assert report["top_p"] == 0.85
        assert mock_ollama_client.generate.call_args.kwargs["options"] == {
            "temperature": 0.0,
            "top_p": 0.85,
        }

    @pytest.mark.asyncio
    async def test_run_live_eval_warmup_batches_reset_counters_and_cache(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "warmup_sample.jsonl"
        sample_jsonl.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "source": "First documentation sentence for testing.",
                            "target": "Kalimat dokumentasi pertama untuk pengujian.",
                        }
                    ),
                    json.dumps(
                        {
                            "source": "Second documentation sentence for testing.",
                            "target": "Kalimat dokumentasi kedua untuk pengujian.",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        async def fake_generate(*args, **kwargs):
            mock_ollama_client.last_generate_stats = {
                "eval_count": 12,
                "eval_duration_ns": 400_000_000,
            }
            return (
                "[1] Kalimat dokumentasi pertama untuk pengujian.\n"
                "[2] Kalimat dokumentasi kedua untuk pengujian."
            )

        mock_ollama_client.generate.side_effect = fake_generate

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
            warmup_batches=2,
        )
        assert report["warmup_batches"] == 2
        # 2 warmup batches + 1 timed batch = 3 total calls, but only 1 timed call counted
        assert mock_ollama_client.generate.await_count == 3
        assert report["ollama_generate_calls"] == 1
        assert report["total_eval_tokens"] == 12
        assert report["qa_accepted_count"] == 2
        assert all(item["qa_status"] == "accepted" for item in report["items"])

    @pytest.mark.asyncio
    async def test_run_live_eval_repeats_computes_mean_and_sd(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "repeats_sample.jsonl"
        sample_jsonl.write_text(
            json.dumps(
                {
                    "source": "Check server configuration first.",
                    "target": "Periksa konfigurasi server terlebih dahulu.",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        token_counts = iter([10, 20, 30])

        async def fake_generate(*args, **kwargs):
            mock_ollama_client.last_generate_stats = {
                "eval_count": next(token_counts),
                "eval_duration_ns": 500_000_000,
            }
            return "[1] Periksa konfigurasi server terlebih dahulu."

        mock_ollama_client.generate.side_effect = fake_generate

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=1,
            use_cache=False,
            repeats=3,
        )
        assert report["repeats"] == 3
        assert len(report["run_summaries"]) == 3
        stats = report["repeated_stats"]
        for key in (
            "total_elapsed_s",
            "latency_p50_ms",
            "latency_p95_ms",
            "per_item_latency_p50_ms",
            "per_item_latency_p95_ms",
            "segments_per_sec",
            "tokens_per_sec",
            "mean_chrf",
            "mean_token_f1",
            "mean_technical_preservation",
            "mean_technical_preservation_with_tokens",
            "fallback_rate",
            "final_failsafe_rate",
        ):
            assert key in stats
            assert {"mean", "sd", "population_sd", "min", "max"} <= set(stats[key].keys())
        # tokens_per_sec across runs: 20.0, 40.0, 60.0 -> mean 40.0, sample SD 20.0
        assert stats["tokens_per_sec"]["mean"] == pytest.approx(40.0)
        assert stats["tokens_per_sec"]["sd"] == pytest.approx(20.0)
        summary_txt = format_eval_summary(report)
        assert "Repeated runs (n=3) mean ± SD:" in summary_txt

    @pytest.mark.asyncio
    async def test_run_live_eval_shuffle_seed_orders_and_reproducibility(
        self, mock_ollama_client, monkeypatch, tmp_path
    ):
        from app.services.translator_service import TranslatorService

        rows = [
            {
                "id": f"item-{i}",
                "source": f"Documentation sentence number {i} for testing.",
                "target": f"Kalimat dokumentasi nomor {i} untuk pengujian.",
            }
            for i in range(1, 9)
        ]
        sample_jsonl = tmp_path / "shuffle_orders.jsonl"
        sample_jsonl.write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n",
            encoding="utf-8",
        )
        src_to_target = {r["source"]: r["target"] for r in rows}

        async def fake_generate(prompt, *args, **kwargs):
            matches = re.findall(r'<item index="(\d+)">(.*?)</item>', prompt, re.DOTALL)
            return "\n".join(f"[{idx}] {src_to_target[src]}" for idx, src in matches)

        mock_ollama_client.generate.side_effect = fake_generate

        recorded_batches: list[list[str]] = []
        orig_translate_batch = TranslatorService.translate_batch

        async def spy_translate_batch(self, items, mode, options=None):
            recorded_batches.append([item.id for item in items])
            return await orig_translate_batch(self, items, mode=mode, options=options)

        monkeypatch.setattr(TranslatorService, "translate_batch", spy_translate_batch)

        report_a = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=3,
            use_cache=False,
            repeats=3,
            shuffle_seed=42,
        )
        # 8 items at batch_size=3 -> 3 batches per repeat -> 9 batches across 3 repeats
        assert len(recorded_batches) == 9
        orders_a = [
            [item_id for batch in recorded_batches[r * 3 : (r + 1) * 3] for item_id in batch]
            for r in range(3)
        ]
        assert len({tuple(order) for order in orders_a}) == 3
        assert report_a["shuffle_seed"] == 42
        for r_idx in range(3):
            assert report_a["run_summaries"][r_idx]["shuffle_seed"] == 42 + r_idx
            assert report_a["run_summaries"][r_idx]["order_first5_ids"] == orders_a[r_idx][:5]
        assert "Shuffle seed             : 42" in format_eval_summary(report_a)

        # Re-running with the same shuffle_seed=42 must produce identical orders
        recorded_batches.clear()
        report_b = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=3,
            use_cache=False,
            repeats=3,
            shuffle_seed=42,
        )
        orders_b = [
            [item_id for batch in recorded_batches[r * 3 : (r + 1) * 3] for item_id in batch]
            for r in range(3)
        ]
        assert orders_b == orders_a
        assert [rs["order_first5_ids"] for rs in report_b["run_summaries"]] == [
            rs["order_first5_ids"] for rs in report_a["run_summaries"]
        ]

        # shuffle_seed=None must preserve exact original order across all repeats
        recorded_batches.clear()
        canonical_ids = [r["id"] for r in rows]
        report_unshuffled = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=3,
            use_cache=False,
            repeats=2,
            shuffle_seed=None,
        )
        orders_unshuffled = [
            [item_id for batch in recorded_batches[r * 3 : (r + 1) * 3] for item_id in batch]
            for r in range(2)
        ]
        assert orders_unshuffled == [canonical_ids, canonical_ids]
        assert report_unshuffled["shuffle_seed"] is None
        assert all(rs["shuffle_seed"] is None for rs in report_unshuffled["run_summaries"])
        assert all(
            rs["order_first5_ids"] == canonical_ids[:5]
            for rs in report_unshuffled["run_summaries"]
        )
        assert "Shuffle seed" not in format_eval_summary(report_unshuffled)

    @pytest.mark.asyncio
    async def test_run_live_eval_shuffle_preserves_canonical_order_and_latency_mapping(
        self, mock_ollama_client, monkeypatch, tmp_path
    ):
        import run_eval
        from app.services.translator_service import TranslatorService

        rows = [
            {
                "id": f"doc-{i}",
                "source": f"Sample paragraph number {i} for latency check.",
                "target": f"Contoh paragraf nomor {i} untuk cek latensi.",
            }
            for i in range(1, 7)
        ]
        sample_jsonl = tmp_path / "shuffle_latency.jsonl"
        sample_jsonl.write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n",
            encoding="utf-8",
        )
        src_to_target = {r["source"]: r["target"] for r in rows}

        async def fake_generate(prompt, *args, **kwargs):
            matches = re.findall(r'<item index="(\d+)">(.*?)</item>', prompt, re.DOTALL)
            return "\n".join(f"[{idx}] {src_to_target[src]}" for idx, src in matches)

        mock_ollama_client.generate.side_effect = fake_generate

        clock = [0.0]
        monkeypatch.setattr(run_eval.time, "perf_counter", lambda: clock[0])

        batch_latencies_ms = [10.0, 40.0, 90.0]
        expected_latency_by_id: dict[str, float] = {}
        batch_counter = 0
        orig_translate_batch = TranslatorService.translate_batch

        async def timed_translate_batch(self, items, mode, options=None):
            nonlocal batch_counter
            lat_ms = batch_latencies_ms[batch_counter]
            batch_counter += 1
            clock[0] += lat_ms / 1000.0
            amortized = lat_ms / len(items)
            for item in items:
                expected_latency_by_id[item.id] = round(amortized, 2)
            return await orig_translate_batch(self, items, mode=mode, options=options)

        monkeypatch.setattr(TranslatorService, "translate_batch", timed_translate_batch)

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
            repeats=1,
            shuffle_seed=42,
        )
        canonical_ids = [r["id"] for r in rows]
        assert [item["id"] for item in report["items"]] == canonical_ids
        assert report["mean_chrf"] == 100.0
        assert report["mean_token_f1"] == 100.0
        for item in report["items"]:
            assert item["latency_ms"] == expected_latency_by_id[item["id"]]
        # Confirm shuffling actually mixed latencies across canonical order
        assert len({item["latency_ms"] for item in report["items"]}) == 3

    @pytest.mark.asyncio
    async def test_run_live_eval_repeated_stats_includes_fallback_and_failsafe_rates(
        self, mock_ollama_client, tmp_path
    ):
        rows = [
            {
                "id": "fs-1",
                "source": "Check `Future-like` object behavior.",
                "target": "Periksa perilaku objek `Future-like`.",
            },
            {
                "id": "fs-2",
                "source": "Save the configuration file cleanly.",
                "target": "Simpan berkas konfigurasi dengan bersih.",
            },
        ]
        sample_jsonl = tmp_path / "failsafe_repeats.jsonl"
        sample_jsonl.write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n",
            encoding="utf-8",
        )

        repeat_state = {"call_num": 0}

        async def fake_generate(prompt, *args, **kwargs):
            repeat_state["call_num"] += 1
            # Repeat 1: call 1 (batch) drops `Future-like` -> triggers fallback;
            # call 2 (individual fallback for fs-1) also drops {{CODE_0}} -> final failsafe!
            # Repeat 2: call 3 (batch) succeeds cleanly for both items.
            matches = re.findall(r'<item index="(\d+)">(.*?)</item>', prompt, re.DOTALL)
            if matches:
                lines = []
                for idx, src in matches:
                    if "Future-like" in src or "{{CODE_0}}" in src:
                        if repeat_state["call_num"] == 1:
                            lines.append(f"[{idx}] Periksa perilaku objek `Future`.")
                        else:
                            token = "{{CODE_0}}" if "{{CODE_0}}" in src else "`Future-like`"
                            lines.append(f"[{idx}] Periksa perilaku objek {token}.")
                    else:
                        lines.append(f"[{idx}] Simpan berkas konfigurasi dengan bersih.")
                return "\n".join(lines)
            # Individual fallback prompt for fs-1: drop placeholder so QA rejects -> failsafe
            return "Periksa perilaku objek hilang."

        mock_ollama_client.generate.side_effect = fake_generate

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
            repeats=2,
            shuffle_seed=7,
        )
        assert report["run_summaries"][0]["fallback_rate"] == 100.0
        assert report["run_summaries"][0]["final_failsafe_rate"] == 50.0
        assert report["run_summaries"][1]["fallback_rate"] == 0.0
        assert report["run_summaries"][1]["final_failsafe_rate"] == 0.0

        stats = report["repeated_stats"]
        assert stats["fallback_rate"]["mean"] == pytest.approx(50.0)
        assert stats["fallback_rate"]["min"] == 0.0
        assert stats["fallback_rate"]["max"] == 100.0
        assert stats["final_failsafe_rate"]["mean"] == pytest.approx(25.0)
        assert stats["final_failsafe_rate"]["min"] == 0.0
        assert stats["final_failsafe_rate"]["max"] == 50.0

    @pytest.mark.asyncio
    async def test_run_live_eval_keep_xml_unescape_with_no_qa_glossary(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "xml_unescape.jsonl"
        sample_jsonl.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "source": "Use `Array<number>` for typed lists.",
                            "target": "Gunakan `Array<number>` untuk daftar bertipe.",
                        }
                    ),
                    json.dumps(
                        {
                            "source": "Keep literal &lt;br&gt; escaped in docs.",
                            "target": "Pertahankan literal &lt;br&gt; di dokumentasi.",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        mock_ollama_client.generate.return_value = (
            "[1] Gunakan `Array&lt;number&gt;` untuk daftar bertipe.\n"
            "[2] Pertahankan literal &lt;br&gt; di dokumentasi."
        )

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
            disable_qa_glossary=True,
            keep_xml_unescape=True,
        )
        assert report["qa_glossary_enabled"] is False
        assert report["keep_xml_unescape"] is True
        assert report["items"][0]["hypothesis"] == "Gunakan `Array<number>` untuk daftar bertipe."
        assert report["items"][1]["hypothesis"] == "Pertahankan literal &lt;br&gt; di dokumentasi."
        assert report["mean_technical_preservation"] == 1.0

    @pytest.mark.asyncio
    async def test_run_live_eval_tracks_initial_reject_failsafe_and_glossary_hits(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "qa_counters.jsonl"
        sample_jsonl.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "source": "Check `Future-like` object and hardware support.",
                            "target": "Periksa objek `Future-like` dan Dukungan perangkat keras.",
                        }
                    ),
                    json.dumps(
                        {
                            "source": "Save configuration file before running tests.",
                            "target": "Simpan berkas konfigurasi sebelum menjalankan pengujian.",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        responses = iter(
            [
                # Batch call: item 1 drops `-like` -> triggers initial QA reject + fallback
                (
                    "[1] Periksa objek `Future` dan Pengakuan perangkat keras.\n"
                    "[2] Simpan berkas konfigurasi sebelum menjalankan pengujian."
                ),
                # Fallback call for item 1 (with {{CODE_0}} masking): accepted + glossary rewrite
                "Periksa objek {{CODE_0}} dan Pengakuan perangkat keras.",
            ]
        )
        mock_ollama_client.generate.side_effect = lambda *args, **kwargs: next(responses)

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
        )
        assert report["initial_qa_rejected_count"] == 1
        assert report["initial_qa_rejection_rate"] == 50.0
        assert report["fallback_calls"] == 1
        assert report["qa_rejected_count"] == 0
        assert report["final_failsafe_count"] == 0
        assert report["final_failsafe_rate"] == 0.0
        assert report["glossary_changed_count"] == 1
        assert report["items"][0]["glossary_changed"] is True
        assert (
            report["items"][0]["hypothesis"]
            == "Periksa objek `Future-like` dan Dukungan perangkat keras."
        )

    def test_glossary_stress_dataset_covers_all_rules(self):
        from app.services.glossary_service import GlossaryService

        stress_path = REPO_ROOT / "dataset" / "eval" / "glossary_stress.jsonl"
        glossary_path = REPO_ROOT / "server" / "app" / "data" / "glossary.json"
        rules = json.loads(glossary_path.read_text(encoding="utf-8"))["corrections"]
        raw_rows = [
            json.loads(line)
            for line in stress_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        n = len(rules)
        assert n >= 180
        assert len(raw_rows) == n

        GlossaryService.reload()
        for row in raw_rows:
            assert row["target_term"] in row["expected_glossary_target"]
            assert row["target_term"] not in row["target"]
            assert (
                GlossaryService.apply(row["target"], source_text=row["source"])
                == row["expected_glossary_target"]
            )

        off_report = run_offline_eval(stress_path, disable_glossary=True)
        assert off_report["total_items"] == n
        assert off_report["glossary_enabled"] is False
        assert off_report["glossary_changed_count"] == 0
        assert off_report["target_term_total"] == n
        assert off_report["target_term_matched"] == 0
        assert off_report["target_term_accuracy_pct"] == 0.0

        on_report = run_offline_eval(stress_path)
        assert on_report["total_items"] == n
        assert on_report["glossary_enabled"] is True
        assert on_report["qa_accepted_count"] == n
        assert on_report["qa_rejected_count"] == 0
        assert on_report["glossary_changed_count"] == n
        assert on_report["target_term_total"] == n
        assert on_report["target_term_matched"] == n
        assert on_report["target_term_accuracy_pct"] == 100.0
        assert on_report["mean_chrf"] == 100.0
        assert on_report["mean_token_f1"] == 100.0
        assert on_report["mean_technical_preservation"] == 1.0
        assert on_report["token_regression_count"] == 0

    @pytest.mark.asyncio
    async def test_run_live_eval_qa_mode_base_vs_mask(self, mock_ollama_client, tmp_path):
        sample_jsonl = tmp_path / "base_vs_mask.jsonl"
        sample_jsonl.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "source": "Check `sys.prefix!= sys.base_prefix` right now.",
                            "target": "Periksa `sys.prefix!= sys.base_prefix` sekarang.",
                        }
                    ),
                    json.dumps(
                        {
                            "source": "A `Future-like` object runs a coroutine.",
                            "target": "Objek `Future-like` menjalankan coroutine.",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        base_responses = iter(
            [
                (
                    "[1] Periksa `sys.prefix != sys.base_prefix` sekarang.\n"
                    "[2] Objek `Future` menjalankan coroutine."
                ),
                "Periksa `sys.prefix != sys.base_prefix` sekarang.",
                "Objek `Future` menjalankan coroutine.",
            ]
        )
        mock_ollama_client.generate.side_effect = lambda *args, **kwargs: next(
            base_responses
        )
        base_report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
            qa_mode="base",
        )
        assert base_report["qa_mode"] == "base"
        assert base_report["final_failsafe_count"] == 2
        assert base_report["fallback_calls"] == 1

        mask_responses = iter(
            [
                (
                    "[1] Periksa `sys.prefix != sys.base_prefix` sekarang.\n"
                    "[2] Objek `Future` menjalankan coroutine."
                ),
                "Objek {{CODE_0}} menjalankan coroutine.",
            ]
        )
        mock_ollama_client.generate.side_effect = lambda *args, **kwargs: next(
            mask_responses
        )
        mask_report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=2,
            use_cache=False,
            qa_mode="mask",
        )
        assert mask_report["qa_mode"] == "mask"
        assert mask_report["final_failsafe_count"] == 0
        assert mask_report["mean_technical_preservation"] == 1.0

    @pytest.mark.asyncio
    async def test_run_live_eval_no_glossary_skips_glossary_only(
        self, mock_ollama_client, tmp_path
    ):
        sample_jsonl = tmp_path / "no_glossary.jsonl"
        sample_jsonl.write_text(
            json.dumps(
                {
                    "id": "g-1",
                    "source": "Check hardware support requirements.",
                    "target": "Periksa persyaratan Pengakuan perangkat keras.",
                    "expected_glossary_target": "Periksa persyaratan Dukungan perangkat keras.",
                    "target_term": "Dukungan perangkat keras",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        mock_ollama_client.generate.return_value = (
            "[1] Periksa persyaratan Pengakuan perangkat keras."
        )

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=1,
            use_cache=False,
            qa_mode="mask",
            disable_glossary=True,
        )
        assert report["qa_glossary_enabled"] is True
        assert report["glossary_enabled"] is False
        assert report["glossary_changed_count"] == 0
        assert report["target_term_total"] == 1
        assert report["target_term_matched"] == 0
        assert report["target_term_accuracy_pct"] == 0.0
        assert (
            report["items"][0]["hypothesis"]
            == "Periksa persyaratan Pengakuan perangkat keras."
        )

    def test_compute_target_term_accuracy_helper(self):
        recs = [
            parse_eval_record(
                {
                    "id": "t1",
                    "source": "Enable `Web Search`.",
                    "target": "Aktifkan `Pencarian Web`.",
                    "expected_glossary_target": "Aktifkan `Web Search`.",
                    "target_term": "Web Search",
                }
            )
        ]
        res = compute_target_term_accuracy(
            recs,
            [
                {
                    "id": "t1",
                    "hypothesis": "Aktifkan `Web Search`.",
                    "technical_preservation": 1.0,
                    "prompt_leak": False,
                }
            ],
        )
        assert res == {
            "target_term_total": 1,
            "target_term_matched": 1,
            "target_term_accuracy_pct": 100.0,
            "token_regression_count": 0,
        }


class TestVramTelemetry:
    def test_query_nvidia_smi_vram_parses_csv_and_handles_missing(self, monkeypatch):
        import subprocess
        from types import SimpleNamespace

        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(
                returncode=0, stdout="8188, 3412.5, 4775.5\n", stderr=""
            ),
        )
        parsed = query_nvidia_smi_vram()
        assert parsed == {"total_mb": 8188.0, "used_mb": 3412.5, "free_mb": 4775.5}

        def raise_missing(*args, **kwargs):
            raise FileNotFoundError("nvidia-smi")

        monkeypatch.setattr(subprocess, "run", raise_missing)
        assert query_nvidia_smi_vram() is None

    def test_vram_monitor_computes_mean_and_peak(self, monkeypatch):
        import run_eval

        samples = iter(
            [
                {"total_mb": 8188.0, "used_mb": 3000.0, "free_mb": 5188.0},
                {"total_mb": 8188.0, "used_mb": 3600.0, "free_mb": 4588.0},
                {"total_mb": 8188.0, "used_mb": 3300.0, "free_mb": 4888.0},
            ]
        )
        monkeypatch.setattr(
            run_eval,
            "query_nvidia_smi_vram",
            lambda: next(samples, {"total_mb": 8188.0, "used_mb": 3300.0, "free_mb": 4888.0}),
        )
        mon = _VramMonitor(interval_s=0.01)
        mon.start()
        import time as _time

        _time.sleep(0.03)
        stats = mon.stop()
        assert stats["total_mb"] == 8188.0
        assert stats["peak_mb"] == 3600.0
        assert stats["mean_mb"] is not None and 3000.0 <= stats["mean_mb"] <= 3600.0
        assert stats["sample_count"] >= 2

    def test_query_ollama_process_vram_mb_parses_windows_output(self, monkeypatch):
        import subprocess
        from types import SimpleNamespace

        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="3248.4\n", stderr=""),
        )
        assert query_ollama_process_vram_mb() == 3248.4

        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
        )
        assert query_ollama_process_vram_mb() is None

        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="   \r\n", stderr=""),
        )
        assert query_ollama_process_vram_mb() is None

        monkeypatch.setattr(sys, "platform", "linux")
        assert query_ollama_process_vram_mb() is None

    @pytest.mark.asyncio
    async def test_run_live_eval_records_hardware_and_process_vram(
        self, mock_ollama_client, monkeypatch, tmp_path
    ):
        import run_eval

        sample_jsonl = tmp_path / "hw_vram.jsonl"
        sample_jsonl.write_text(
            json.dumps(
                {
                    "source": "Check GPU memory telemetry.",
                    "target": "Periksa telemetri memori GPU.",
                }
            )
            + "\n",
            encoding="utf-8",
        )

        async def fake_generate(*args, **kwargs):
            mock_ollama_client.last_generate_stats = {
                "eval_count": 10,
                "eval_duration_ns": 500_000_000,
            }
            return "[1] Periksa telemetri memori GPU."

        gpu_calls = iter(
            [
                {"on_gpu": False, "size_bytes": None, "vram_bytes": None, "gpu_percent": 0},
                {
                    "on_gpu": True,
                    "size_bytes": 2_961_818_254,
                    "vram_bytes": 2_961_818_254,
                    "gpu_percent": 100,
                },
            ]
        )
        smi_samples = iter(
            [
                {"total_mb": 8188.0, "used_mb": 480.0, "free_mb": 7708.0},
                {"total_mb": 8188.0, "used_mb": 3400.0, "free_mb": 4788.0},
                {"total_mb": 8188.0, "used_mb": 3600.0, "free_mb": 4588.0},
            ]
        )
        async def fake_gpu_info(model):
            return next(gpu_calls)

        mock_ollama_client.generate.side_effect = fake_generate
        mock_ollama_client.get_model_gpu_info.side_effect = fake_gpu_info
        monkeypatch.setattr(
            run_eval,
            "query_nvidia_smi_vram",
            lambda: next(smi_samples, {"total_mb": 8188.0, "used_mb": 3500.0, "free_mb": 4688.0}),
        )
        monkeypatch.setattr(run_eval, "query_ollama_process_vram_mb", lambda: 3210.5)

        report = await run_live_eval_async(
            dataset_path=sample_jsonl,
            batch_size=1,
            use_cache=False,
        )
        assert report["gpu_vram_mb"] == 2824.6
        assert report["gpu_percent"] == 100
        assert report["gpu_vram_total_mb"] == 8188.0
        assert report["nvidia_vram_baseline_mb"] == 480.0
        assert report["nvidia_vram_peak_mb"] == 3600.0
        assert report["nvidia_vram_mean_mb"] == 3500.0
        assert report["nvidia_vram_delta_peak_mb"] == 3120.0
        assert report["gpu_vram_util_peak_pct"] == 44.0
        assert report["ollama_process_vram_mb"] == 3210.5
        assert report["ollama_process_vram_pct"] == 39.2

        summary_text = format_eval_summary(report)
        assert "Ollama VRAM (size_vram)" in summary_text
        assert "100% layer offload GPU" in summary_text
        assert "Ollama Process VRAM" in summary_text
        assert "3210.5 MiB / 8188.0 MiB (39.2% total VRAM)" in summary_text
        assert "GPU Total VRAM (nv-smi)" in summary_text
        assert "peak 3600.0 / 8188.0 MiB (44.0% VRAM; baseline 480.0 MiB)" in summary_text

    @pytest.mark.asyncio
    async def test_run_live_eval_restores_db_path_when_cache_init_fails(
        self, monkeypatch, tmp_path
    ):
        from app.services import cache_service as cache_module
        from app.services.cache_service import TranslationCacheService

        sample_jsonl = tmp_path / "init_fail.jsonl"
        sample_jsonl.write_text(
            json.dumps({"source": "Hello world.", "target": "Halo dunia."}) + "\n",
            encoding="utf-8",
        )
        original_db_path = cache_module._DB_PATH

        async def boom_init():
            raise RuntimeError("Simulated cache init failure")

        monkeypatch.setattr(TranslationCacheService, "initialize", staticmethod(boom_init))

        with pytest.raises(RuntimeError, match="Simulated cache init failure"):
            await run_live_eval_async(dataset_path=sample_jsonl, batch_size=1, use_cache=False)

        assert cache_module._DB_PATH == original_db_path
