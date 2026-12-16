import pytest
from app.services.glossary_service import GlossaryService
from app.services.translator_service import TranslatorService


class TestGlossary:
    def test_basic_corrections(self):
        tests = [
            ("Pengakuan perangkat keras", "Dukungan perangkat keras"),
            ("Gulungan Discord", "Discord Server"),
            ("Strategi Pengakuan", "Strategi Otentikasi"),
            ("Output Strukturi", "Structured Outputs"),
            ("KERTASANAKAN", "CIPHERTEXT"),
            ("Text biasa tanpa perubahan", "Text biasa tanpa perubahan"),
        ]
        for inp, expected in tests:
            assert GlossaryService.apply(inp) == expected, f"Failed: {inp!r}"

    def test_multiple_corrections(self):
        result = GlossaryService.apply(
            "Pengakuan perangkat keras dan Gulungan Discord"
        )
        assert "Dukungan perangkat keras" in result
        assert "Discord Server" in result

    def test_empty_string(self):
        assert GlossaryService.apply("") == ""
        assert GlossaryService.apply(None) is None

    def test_reload(self):
        GlossaryService.reload()
        assert GlossaryService.apply("Output Strukturi") == "Structured Outputs"


class TestQAChecks:
    def setup_method(self):
        self.srv = TranslatorService()

    def test_equality_check(self):
        assert self.srv._check_equality("Hello World", "Hello World") is True
        assert self.srv._check_equality("hello world", "HELLO WORLD") is True
        assert self.srv._check_equality("Hello World", " Halo Dunia ") is False

    def test_untranslated_detects_english(self):
        text = "The system is the best tool for this kind of operation"
        result = self.srv._check_untranslated(text)
        assert result is not None

    def test_untranslated_passes_indonesian(self):
        text = "Sistem ini adalah alat terbaik untuk jenis operasi ini"
        result = self.srv._check_untranslated(text)
        assert result is None

    def test_untranslated_short_text(self):
        assert self.srv._check_untranslated("Hello World") is None

    def test_chinese_detected(self):
        result = self.srv._check_chinese_chars("Halo Dunia \u4f60\u597d")
        assert result is not None

    def test_chinese_clean(self):
        result = self.srv._check_chinese_chars("Halo Dunia")
        assert result is None

    def test_pipeline_good_translation(self):
        result, feedback = self.srv._run_qa_pipeline("Hello World", "Halo Dunia")
        assert result == "Halo Dunia"
        assert feedback is None

    def test_pipeline_rejects_same(self):
        result, feedback = self.srv._run_qa_pipeline("Hello World", "Hello World")
        assert result is None
        assert feedback is not None

    def test_pipeline_rejects_chinese(self):
        result, feedback = self.srv._run_qa_pipeline("Hello World", "Halo Dunia \u4f60\u597d")
        assert result is None
        assert feedback is not None

    def test_pipeline_applies_glossary(self):
        result, feedback = self.srv._run_qa_pipeline(
            "Hardware support",
            "Pengakuan perangkat keras adalah hal penting",
        )
        assert result == "Dukungan perangkat keras adalah hal penting"
        assert feedback is None

    def test_pipeline_untranslated_rejected(self):
        long_en = "The system is the best tool for this kind of operation and it works well"
        result, feedback = self.srv._run_qa_pipeline(long_en, long_en)
        assert result is None
        assert feedback is not None

    def test_pipeline_prompt_leak_rejected(self):
        result, feedback = self.srv._run_qa_pipeline("Hello", "Halo <text_to_translate>")
        assert result is None
        assert feedback is not None

    def test_pipeline_empty_input(self):
        result, feedback = self.srv._run_qa_pipeline("", "")
        assert result is None
        assert feedback is not None

    def test_pipeline_null_input(self):
        result, feedback = self.srv._run_qa_pipeline("Hello", None)
        assert result is None
        assert feedback is not None

    def test_pipeline_mixed_id_en_ok(self):
        result, feedback = self.srv._run_qa_pipeline(
            "the API endpoint",
            "titik akhir API",
        )
        assert result == "Endpoint API"
        assert feedback is None

        unchanged, feedback_ok = self.srv._run_qa_pipeline(
            "the API server configuration",
            "konfigurasi server API",
        )
        assert unchanged == "konfigurasi server API"
        assert feedback_ok is None

    def test_pipeline_preserves_code_placeholder_and_url(self):
        result, feedback = self.srv._run_qa_pipeline(
            "Run {{CODE_0}} and visit https://example.com/docs for details",
            "Jalankan {{CODE_0}} dan kunjungi https://example.com/docs untuk detail",
        )
        assert result == "Jalankan {{CODE_0}} dan kunjungi https://example.com/docs untuk detail"
        assert feedback is None

    def test_pipeline_rejects_dropped_code_placeholder(self):
        result, feedback = self.srv._run_qa_pipeline(
            "Run {{CODE_0}} to start the server",
            "Jalankan untuk memulai server",
        )
        assert result is None
        assert feedback == "Token teknis atau URL penting hilang dari hasil terjemahan."

    def test_pipeline_rejects_dropped_url(self):
        result, feedback = self.srv._run_qa_pipeline(
            "Read the guide at https://example.com/docs/api",
            "Baca panduan di halaman dokumentasi",
        )
        assert result is None
        assert feedback == "Token teknis atau URL penting hilang dari hasil terjemahan."

    def test_pipeline_rejects_mutated_placeholder_index(self):
        result, feedback = self.srv._run_qa_pipeline(
            "Check {{CODE_1}} before running",
            "Periksa {{CODE_10}} sebelum menjalankan",
        )
        assert result is None
        assert feedback == "Token teknis atau URL penting hilang dari hasil terjemahan."

    def test_pipeline_allows_url_with_moved_trailing_period(self):
        result, feedback = self.srv._run_qa_pipeline(
            "See https://example.com/docs.",
            "Lihat https://example.com/docs untuk informasi lengkap.",
        )
        assert result == "Lihat https://example.com/docs untuk informasi lengkap."
        assert feedback is None

    def test_sanitize_unescapes_xml_entities_present_in_original(self):
        sanitized = self.srv._sanitize_model_output(
            original_text="Use <div> & <span> when x < y && y > z",
            translated_text="Gunakan &lt;div&gt; &amp; &lt;span&gt; saat x &lt; y &amp;&amp; y &gt; z",
        )
        assert sanitized == "Gunakan <div> & <span> saat x < y && y > z"

    def test_sanitize_preserves_literal_entities_when_angles_not_in_original(self):
        sanitized = self.srv._sanitize_model_output(
            original_text="Literal &lt;br&gt; entity",
            translated_text="Entitas literal &amp;lt;br&amp;gt;",
        )
        assert sanitized == "Entitas literal &lt;br&gt;"

    def test_sanitize_does_not_unescape_absent_special_chars(self):
        sanitized = self.srv._sanitize_model_output(
            original_text="Plain sentence without symbols",
            translated_text="Kalimat biasa &amp; &lt;tag&gt;",
        )
        assert sanitized == "Kalimat biasa &amp; &lt;tag&gt;"

    def test_sanitize_catches_escaped_prompt_leak(self):
        sanitized = self.srv._sanitize_model_output(
            original_text="Use <b>bold</b>",
            translated_text="Tebal &lt;text_to_translate&gt;",
        )
        assert sanitized is None

    def test_sanitize_strips_leaked_item_tags(self):
        assert (
            self.srv._sanitize_model_output("Show more", "Tampilkan lebih banyak</item>")
            == "Tampilkan lebih banyak"
        )
        assert (
            self.srv._sanitize_model_output(
                "Show original", '<item index="1">Tampilkan asli</item>'
            )
            == "Tampilkan asli"
        )
        assert (
            self.srv._sanitize_model_output("Show more", "Tampilkan lebih banyak&lt;/item&gt;")
            == "Tampilkan lebih banyak"
        )
        assert self.srv._sanitize_model_output("Show more", "</item>") is None

    def test_sanitize_preserves_literal_item_tag_from_original(self):
        assert (
            self.srv._sanitize_model_output(
                "Use <item> inside XML", "Gunakan <item> di dalam XML"
            )
            == "Gunakan <item> di dalam XML"
        )

    def test_technical_tokens_preserves_inline_code_brace_var_and_cli_flag(self):
        original = "Call `useState` for {user_id} with --dry-run enabled"
        preserved = "Panggil `useState` untuk {user_id} dengan --dry-run aktif"
        assert self.srv._check_technical_tokens(original, preserved) is None

        # Allowing model to drop backticks as long as inner identifier stays intact
        without_backticks = "Panggil useState untuk {user_id} dengan --dry-run aktif"
        assert self.srv._check_technical_tokens(original, without_backticks) is None

    def test_technical_tokens_catches_missing_inline_code(self):
        feedback = self.srv._check_technical_tokens(
            "Use `useState` to store component data",
            "Gunakan gunakanState untuk menyimpan data komponen",
        )
        assert feedback == "Token teknis atau URL penting hilang dari hasil terjemahan."

    def test_technical_tokens_catches_missing_single_brace_placeholder(self):
        feedback = self.srv._check_technical_tokens(
            "Fetch profile for {user_id} from server",
            "Ambil profil untuk {id_pengguna} dari server",
        )
        assert feedback == "Token teknis atau URL penting hilang dari hasil terjemahan."

    def test_technical_tokens_catches_missing_cli_flag(self):
        feedback = self.srv._check_technical_tokens(
            "Run migration with --dry-run first",
            "Jalankan migrasi terlebih dahulu",
        )
        assert feedback == "Token teknis atau URL penting hilang dari hasil terjemahan."

    def test_glossary_has_zero_noop_entries(self):
        import json
        import re
        from pathlib import Path

        glossary_path = (
            Path(__file__).resolve().parents[1] / "app" / "data" / "glossary.json"
        )
        data = json.loads(glossary_path.read_text(encoding="utf-8"))
        for entry in data["corrections"]:
            pattern = entry["pattern"]
            replacement = entry["replacement"]
            stripped_pattern = pattern.replace(r"\b", "")
            assert not (
                stripped_pattern == replacement
                and re.sub(pattern, replacement, replacement) == replacement
            ), f"No-op glossary entry found: {entry!r}"

    def test_sanitize_restores_verbatim_backtick_operator_spacing(self):
        sanitized_eq = self.srv._sanitize_model_output(
            original_text="Cukup periksa `sys.prefix!= sys.base_prefix` di kode.",
            translated_text="Cukup periksa `sys.prefix != sys.base_prefix` di kode.",
        )
        assert sanitized_eq == "Cukup periksa `sys.prefix!= sys.base_prefix` di kode."

        sanitized_gen = self.srv._sanitize_model_output(
            original_text="Use `Array<number>` as the return type.",
            translated_text="Gunakan `Array < number >` sebagai tipe kembalian.",
        )
        assert sanitized_gen == "Gunakan `Array<number>` sebagai tipe kembalian."

    def test_sanitize_skips_ambiguous_backtick_spacing_restore(self):
        sanitized = self.srv._sanitize_model_output(
            original_text="Compare `a!=b` and `a != b` carefully.",
            translated_text="Bandingkan `a != b` dan `a != b` dengan cermat.",
        )
        assert sanitized == "Bandingkan `a != b` dan `a != b` dengan cermat."

    def test_technical_tokens_allows_operator_whitespace_but_rejects_mutations(self):
        # Whitespace change around operator inside backticks is tolerated
        assert (
            self.srv._check_technical_tokens(
                "Check `sys.prefix!= sys.base_prefix` here.",
                "Periksa `sys.prefix != sys.base_prefix` di sini.",
            )
            is None
        )

        # Genuine mutations must still be rejected
        assert (
            self.srv._check_technical_tokens(
                "A `Future-like` object that runs a Python coroutine.",
                "Objek `Future` yang menjalankan coroutine Python.",
            )
            == "Token teknis atau URL penting hilang dari hasil terjemahan."
        )
        assert (
            self.srv._check_technical_tokens(
                "Ensure `x == 1` holds before continuing.",
                "Pastikan `x != 1` terpenuhi sebelum melanjutkan.",
            )
            == "Token teknis atau URL penting hilang dari hasil terjemahan."
        )
        assert (
            self.srv._check_technical_tokens(
                "Run migration with --dry-run first.",
                "Jalankan migrasi dengan --dry run terlebih dahulu.",
            )
            == "Token teknis atau URL penting hilang dari hasil terjemahan."
        )

    def test_sanitize_preserves_normal_indonesian_sentences_with_teks(self):
        assert (
            self.srv._sanitize_model_output(
                "Translate the selected text into your language.",
                "Terjemahkan teks yang dipilih ke bahasa Anda.",
            )
            == "Terjemahkan teks yang dipilih ke bahasa Anda."
        )
        assert (
            self.srv._sanitize_model_output(
                "Explain how this text parser works.",
                "Jelaskan cara kerja parser teks ini.",
            )
            == "Jelaskan cara kerja parser teks ini."
        )
        # Real uppercase prompt header leaks are still stripped
        assert (
            self.srv._sanitize_model_output(
                "Hello world",
                "Terjemahkan DATA berikut TEKS: Halo dunia",
            )
            == "Halo dunia"
        )

    def test_technical_tokens_handles_bracketed_urls(self):
        assert (
            self.srv._check_technical_tokens(
                "Refer to [https://example.com/docs] for details.",
                "Lihat https://example.com/docs untuk detail.",
            )
            is None
        )

    def test_language_detector_ignores_standalone_hyphens(self):
        from app.utils.language_detector import _normalize_words

        words = _normalize_words("Hello -- world --- test -value-")
        assert "--" not in words
        assert "---" not in words
        assert "value" in words
