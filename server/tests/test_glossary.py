import json
from pathlib import Path
import re
import time

import pytest

from app.services import glossary_service
from app.services.glossary_service import GlossaryService

REPO_ROOT = Path(__file__).resolve().parents[2]
GLOSSARY_PATH = REPO_ROOT / "server" / "app" / "data" / "glossary.json"
STRESS_DATASET_PATH = REPO_ROOT / "dataset" / "eval" / "glossary_stress.jsonl"
NEGATIVE_GUARDS_PATH = REPO_ROOT / "dataset" / "eval" / "glossary_negative_guards.jsonl"
EVAL_DATASET_PATH = REPO_ROOT / "dataset" / "eval" / "eval.jsonl"

EXPECTED_CATEGORIES = frozenset(
    {
        "core",
        "ai_llm",
        "git_swe",
        "web_frontend",
        "backend_api",
        "devops_cloud",
        "database_data",
        "systems_concurrency",
        "security_auth",
        "testing_qa",
        "networking",
        "ui_ux_general",
    }
)
VALID_CASE_MODES = frozenset({"exact", "match_first", "preserve_allcaps"})


def _load_glossary_json() -> dict:
    return json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.fixture(autouse=True)
def _ensure_default_glossary_loaded():
    GlossaryService.reload()
    yield
    GlossaryService.reload()


class TestGlossarySchemaAndIntegrity:
    def test_schema_version_and_minimum_rule_count(self):
        data = _load_glossary_json()
        assert data.get("version") == "3.0"
        corrections = data.get("corrections")
        assert isinstance(corrections, list)
        assert len(corrections) >= 180

    def test_unique_non_empty_ids_and_all_12_categories(self):
        corrections = _load_glossary_json()["corrections"]
        seen_ids: set[str] = set()
        seen_categories: set[str] = set()

        for idx, entry in enumerate(corrections):
            rule_id = entry.get("id")
            assert isinstance(rule_id, str) and rule_id.strip(), (
                f"Missing/empty id at index {idx}: {entry!r}"
            )
            assert rule_id not in seen_ids, f"Duplicate glossary id: {rule_id!r}"
            seen_ids.add(rule_id)

            category = entry.get("category")
            assert category in EXPECTED_CATEGORIES, (
                f"Invalid category {category!r} in rule {rule_id!r}"
            )
            seen_categories.add(category)

        assert seen_categories == EXPECTED_CATEGORIES

    def test_valid_regex_fields_and_case_mode(self):
        corrections = _load_glossary_json()["corrections"]
        for entry in corrections:
            rule_id = entry["id"]
            for field in ("pattern", "context_any", "source_any", "context_none"):
                val = entry.get(field)
                if field == "pattern":
                    assert isinstance(val, str) and val, f"Empty pattern in {rule_id!r}"
                elif val is None:
                    continue
                else:
                    assert isinstance(val, str) and val, (
                        f"Invalid non-string/empty {field} in {rule_id!r}"
                    )
                try:
                    re.compile(val)
                except re.error as exc:
                    pytest.fail(f"Invalid regex in {rule_id!r}.{field}: {exc}")

            assert isinstance(entry.get("replacement"), str)
            case_mode = entry.get("case_mode", "exact")
            assert case_mode in VALID_CASE_MODES, (
                f"Invalid case_mode {case_mode!r} in rule {rule_id!r}"
            )

    def test_zero_noop_entries(self):
        corrections = _load_glossary_json()["corrections"]
        for entry in corrections:
            pattern = entry["pattern"]
            replacement = entry["replacement"]
            stripped_pattern = pattern.replace(r"\b", "")
            assert not (
                stripped_pattern == replacement
                and re.sub(pattern, replacement, replacement) == replacement
            ), f"No-op glossary entry found: {entry!r}"


class TestGlossaryCoreAndRegressions:
    def test_existing_core_fixes(self):
        cases = [
            ("Pengakuan perangkat keras", "Dukungan perangkat keras"),
            ("Gulungan Discord", "Discord Server"),
            ("Strategi Pengakuan", "Strategi Otentikasi"),
            ("Output Strukturi", "Structured Outputs"),
            ("KERTASANAKAN", "CIPHERTEXT"),
        ]
        for inp, expected in cases:
            assert GlossaryService.apply(inp) == expected

    def test_paired_frontend_and_backend(self):
        assert (
            GlossaryService.apply("pengembangan ujung depan dan ujung belakang")
            == "pengembangan Frontend dan Backend"
        )
        assert (
            GlossaryService.apply("bagian ujung depan mobil terlihat modern")
            == "bagian ujung depan mobil terlihat modern"
        )

    def test_real_eval_fixes(self):
        assert (
            GlossaryService.apply("Jangan ulangi dirimu sendiri dalam kode.")
            == "Don't Repeat Yourself (DRY) dalam kode."
        )
        assert (
            GlossaryService.apply("Cabang hulu pada git ini sudah tertinggal.")
            == "Upstream Branch pada git ini sudah tertinggal."
        )
        assert (
            GlossaryService.apply("Temukan leluhur bersama kedua commit ini.")
            == "Temukan Common Ancestor kedua commit ini."
        )
        assert (
            GlossaryService.apply("Skrip konten berjalan di World utama ekstensi Chrome.")
            == "Skrip konten berjalan di Main World ekstensi Chrome."
        )


class TestGlossaryIdempotency:
    def test_stress_dataset_100_percent_idempotent(self):
        rows = _load_jsonl(STRESS_DATASET_PATH)
        assert len(rows) >= 180
        for row in rows:
            once = GlossaryService.apply(row["target"], source_text=row["source"])
            twice = GlossaryService.apply(once, source_text=row["source"])
            assert once == row["expected_glossary_target"], f"Mismatch on {row['id']}"
            assert twice == once, f"Non-idempotent output on {row['id']}: {once!r} -> {twice!r}"

    def test_double_acronym_regressions(self):
        cases = [
            (
                "Pengambilan yang ditambah generasi (RAG)",
                "Retrieval-Augmented Generation (RAG)",
            ),
            (
                "Penggantian modul panas (HMR)",
                "Hot Module Replacement (HMR)",
            ),
            (
                "Serangan pria di tengah (MITM)",
                "Serangan Man-in-the-Middle (MITM)",
            ),
            (
                "Rendering sisi server (SSR)",
                "Server-Side Rendering (SSR)",
            ),
            (
                "Skrip lintas situs (XSS)",
                "Cross-Site Scripting (XSS)",
            ),
            (
                "Berbagi sumber daya lintas asal (CORS)",
                "Cross-Origin Resource Sharing (CORS)",
            ),
        ]
        for mistranslated, expected in cases:
            once = GlossaryService.apply(mistranslated)
            twice = GlossaryService.apply(once)
            assert once == expected
            assert twice == expected
            assert GlossaryService.apply(expected) == expected


class TestGlossaryProtectedSpans:
    def test_protected_spans_never_modified(self):
        cases = [
            (
                "Contoh kode:\n```python\nmsg = 'Pengakuan perangkat keras'\nurl = 'Gulungan Discord'\n```\nSelesai.",
                "Contoh kode:\n```python\nmsg = 'Pengakuan perangkat keras'\nurl = 'Gulungan Discord'\n```\nSelesai.",
            ),
            (
                "Gunakan `Pengakuan perangkat keras` dan `Output Strukturi` di sini.",
                "Gunakan `Pengakuan perangkat keras` dan `Output Strukturi` di sini.",
            ),
            (
                "Buka https://example.com/Pengakuan-perangkat-keras/Gulungan-Discord sekarang.",
                "Buka https://example.com/Pengakuan-perangkat-keras/Gulungan-Discord sekarang.",
            ),
            (
                "Sisipkan {{CODE_0}} sebelum menjalankan langkah berikut.",
                "Sisipkan {{CODE_0}} sebelum menjalankan langkah berikut.",
            ),
            (
                "Kirim parameter {Pengakuan_perangkat_keras} dan {Gulungan_Discord}.",
                "Kirim parameter {Pengakuan_perangkat_keras} dan {Gulungan_Discord}.",
            ),
            (
                "Jalankan skrip dengan --output-strukturi dan --pengakuan-perangkat-keras.",
                "Jalankan skrip dengan --output-strukturi dan --pengakuan-perangkat-keras.",
            ),
            (
                "Render elemen <Pengakuan-perangkat-keras> dan <div title='Gulungan Discord'> secara langsung.",
                "Render elemen <Pengakuan-perangkat-keras> dan <div title='Gulungan Discord'> secara langsung.",
            ),
        ]
        for inp, expected in cases:
            assert GlossaryService.apply(inp) == expected

    def test_protected_tokens_still_trigger_adjacent_context_any(self):
        assert (
            GlossaryService.apply("Periksa `useEffect` dan pengait kustom.")
            == "Periksa `useEffect` dan Hook kustom."
        )
        assert (
            GlossaryService.apply("Jalankan migrasi dengan --dry-run untuk uji coba kering ini.")
            == "Jalankan migrasi dengan --dry-run untuk Dry Run ini."
        )

    def test_nul_sentinel_collision_safety(self):
        text = "Token \x00GLOS_0\x00 dan `useEffect` serta Pengakuan perangkat keras."
        expected = "Token \x00GLOS_0\x00 dan `useEffect` serta Dukungan perangkat keras."
        assert GlossaryService.apply(text) == expected


class TestGlossaryContextAndSourceGuards:
    def test_bidirectional_context_any(self):
        assert (
            GlossaryService.apply("Pada React, pengait sangat membantu.")
            == "Pada React, Hook sangat membantu."
        )
        assert (
            GlossaryService.apply("Pengait tersebut hanya berjalan di dalam React.")
            == "Hook tersebut hanya berjalan di dalam React."
        )

    def test_source_any_short_sentence_disambiguation(self):
        assert GlossaryService.apply("Hindari jalan buntu.") == "Hindari jalan buntu."
        assert (
            GlossaryService.apply("Hindari jalan buntu.", source_text="Avoid deadlocks.")
            == "Hindari Deadlock."
        )

    def test_context_none_veto(self):
        assert (
            GlossaryService.apply(
                "Perundingan diplomatik menemui jalan buntu di thread diskusi.",
                source_text="Avoid deadlocks.",
            )
            == "Perundingan diplomatik menemui jalan buntu di thread diskusi."
        )
        assert (
            GlossaryService.apply(
                "Ujung depan mobil ini memiliki sensor API.",
                source_text="Front end car API",
            )
            == "Ujung depan mobil ini memiliki sensor API."
        )

    def test_modes_filter_and_enabled_false_skip(self, monkeypatch, tmp_path):
        temp_glossary = tmp_path / "glossary_temp.json"
        temp_glossary.write_text(
            json.dumps(
                {
                    "version": "3.0",
                    "corrections": [
                        {
                            "id": "tmp.subtitle_only",
                            "category": "core",
                            "pattern": r"(?i:\bsalah satu istilah\b)",
                            "replacement": "SubtitleTerm",
                            "case_mode": "exact",
                            "modes": ["subtitle"],
                        },
                        {
                            "id": "tmp.disabled_rule",
                            "category": "core",
                            "pattern": r"(?i:\bistilah nonaktif\b)",
                            "replacement": "ShouldNotApply",
                            "case_mode": "exact",
                            "enabled": False,
                        },
                        {
                            "id": "tmp.enabled_rule",
                            "category": "core",
                            "pattern": r"(?i:\bistilah aktif\b)",
                            "replacement": "ActiveTerm",
                            "case_mode": "exact",
                            "enabled": True,
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(glossary_service, "_GLOSSARY_PATH", temp_glossary)
        GlossaryService.reload()

        st = GlossaryService.stats()
        assert st["total_rules"] == 3
        assert st["enabled_rules"] == 2

        assert GlossaryService.apply("Cek salah satu istilah", mode="subtitle") == "Cek SubtitleTerm"
        assert GlossaryService.apply("Cek salah satu istilah", mode="web") == "Cek salah satu istilah"
        assert GlossaryService.apply("Cek salah satu istilah") == "Cek SubtitleTerm"
        assert GlossaryService.apply("Cek istilah nonaktif") == "Cek istilah nonaktif"
        assert GlossaryService.apply("Cek istilah aktif") == "Cek ActiveTerm"


class TestGlossaryCaseModes:
    def test_case_mode_exact(self):
        assert GlossaryService.apply("gulungan discord") == "Discord Server"
        assert GlossaryService.apply("GULUNGAN DISCORD") == "Discord Server"

    def test_case_mode_match_first(self):
        assert GlossaryService.apply("pengakuan perangkat keras") == "dukungan perangkat keras"
        assert GlossaryService.apply("Pengakuan perangkat keras") == "Dukungan perangkat keras"
        assert GlossaryService.apply("PENGAKUAN PERANGKAT KERAS") == "DUKUNGAN PERANGKAT KERAS"

    def test_case_mode_preserve_allcaps(self):
        assert GlossaryService.apply("tanpa wilayah aturan") == "tanpa Warranties"
        assert GlossaryService.apply("Tanpa Wilayah aturan") == "Tanpa Warranties"
        assert GlossaryService.apply("TANPA WILAYAH ATURAN") == "TANPA WARRANTIES"


class TestGlossaryNegativeGuards:
    def test_negative_guards_dataset_unchanged(self):
        rows = _load_jsonl(NEGATIVE_GUARDS_PATH)
        assert len(rows) >= 200
        seen_ids: set[str] = set()
        seen_targets: set[str] = set()
        for row in rows:
            row_id = row["id"]
            target = row["target"]
            assert row_id not in seen_ids, f"Duplicate negative guard id: {row_id!r}"
            norm_target = target.strip().casefold()
            assert norm_target not in seen_targets, f"Duplicate negative guard target on {row_id!r}"
            seen_ids.add(row_id)
            seen_targets.add(norm_target)
            assert GlossaryService.apply(target) == target, (
                f"Negative guard failed without source_text on {row_id}"
            )
            assert (
                GlossaryService.apply(target, source_text=row["source"])
                == target
            ), f"Negative guard failed with source_text on {row_id}"


class TestGlossaryObservabilityAndLatency:
    def test_inspect_returns_text_and_matched_ids(self):
        transformed, ids = GlossaryService.inspect(
            "Pengakuan perangkat keras dan Gulungan Discord"
        )
        assert transformed == "Dukungan perangkat keras dan Discord Server"
        assert ids == ["core.hardware_support", "core.discord_server"]

        unchanged, empty_ids = GlossaryService.inspect("Kalimat biasa tanpa istilah.")
        assert unchanged == "Kalimat biasa tanpa istilah."
        assert empty_ids == []

        assert GlossaryService.inspect("") == ("", [])

    def test_stats_returns_expected_structure(self):
        st = GlossaryService.stats()
        assert st["version"] == "3.0"
        assert st["total_rules"] >= 180
        assert st["enabled_rules"] == st["total_rules"]
        assert set(st["by_category"].keys()) == EXPECTED_CATEGORIES
        assert sum(st["by_category"].values()) == st["enabled_rules"]

    def test_apply_latency_under_5ms_per_segment(self):
        raw_rows = _load_jsonl(EVAL_DATASET_PATH)[:200]
        segments: list[tuple[str, str]] = []
        for row in raw_rows:
            msgs = row.get("messages") or []
            user_msg = next((m["content"] for m in msgs if m["role"] == "user"), "")
            asst_msg = next((m["content"] for m in msgs if m["role"] == "assistant"), "")
            src = user_msg.split("\n", 1)[1] if "\n" in user_msg else user_msg
            segments.append((src, asst_msg))
        assert len(segments) == 200

        # Warm up compiled glossary cache before timing
        GlossaryService.apply("warmup")

        start = time.perf_counter()
        for src, tgt in segments:
            GlossaryService.apply(tgt, source_text=src)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        avg_ms = elapsed_ms / len(segments)
        assert avg_ms < 5.0, f"GlossaryService.apply too slow: {avg_ms:.3f} ms/segment"

    def test_token_index_handles_cascading_rules_and_non_word_bounded_fallback(
        self, monkeypatch, tmp_path
    ):
        temp_glossary = tmp_path / "glossary_cascade.json"
        temp_glossary.write_text(
            json.dumps(
                {
                    "version": "3.0",
                    "corrections": [
                        {
                            "id": "tmp.step1",
                            "category": "core",
                            "pattern": r"(?i:\bkata pertama\b)",
                            "replacement": "kata kedua",
                            "case_mode": "exact",
                        },
                        {
                            "id": "tmp.step2",
                            "category": "core",
                            "pattern": r"(?i:\bkata kedua\b)",
                            "replacement": "HASIL_AKHIR",
                            "case_mode": "exact",
                        },
                        {
                            "id": "tmp.substring_fallback",
                            "category": "core",
                            "pattern": r"xyz",
                            "replacement": "XYZ",
                            "case_mode": "exact",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(glossary_service, "_GLOSSARY_PATH", temp_glossary)
        GlossaryService.reload()

        transformed, ids = GlossaryService.inspect("Uji kata pertama dan abxyzcd.")
        assert transformed == "Uji HASIL_AKHIR dan abXYZcd."
        assert ids == ["tmp.step1", "tmp.step2", "tmp.substring_fallback"]
