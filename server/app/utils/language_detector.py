import re


INDONESIAN_WORDS = {
    "ada",
    "adalah",
    "agar",
    "akan",
    "anda",
    "apa",
    "atau",
    "aturan",
    "bagaimana",
    "bagian",
    "bagi",
    "bahasa",
    "berikut",
    "berkas",
    "bisa",
    "cara",
    "contoh",
    "daftar",
    "dalam",
    "dan",
    "dari",
    "data",
    "dengan",
    "di",
    "fungsi",
    "halaman",
    "hasil",
    "ini",
    "itu",
    "jalankan",
    "jika",
    "juga",
    "karena",
    "ke",
    "kembali",
    "kesalahan",
    "konfigurasi",
    "langkah",
    "lebih",
    "melakukan",
    "melalui",
    "membuat",
    "menampilkan",
    "mengatur",
    "menggunakan",
    "menghapus",
    "menyimpan",
    "nilai",
    "pada",
    "pastikan",
    "pengguna",
    "perintah",
    "pilihan",
    "proses",
    "sebagai",
    "sistem",
    "sudah",
    "tersebut",
    "tersedia",
    "tidak",
    "untuk",
    "yang",
}

ENGLISH_WORDS = {
    "about",
    "all",
    "also",
    "an",
    "and",
    "any",
    "are",
    "as",
    "at",
    "be",
    "before",
    "between",
    "both",
    "but",
    "by",
    "can",
    "each",
    "for",
    "from",
    "has",
    "have",
    "how",
    "if",
    "in",
    "into",
    "is",
    "it",
    "its",
    "may",
    "more",
    "must",
    "not",
    "of",
    "on",
    "only",
    "or",
    "other",
    "should",
    "some",
    "such",
    "than",
    "that",
    "the",
    "their",
    "then",
    "these",
    "this",
    "through",
    "to",
    "use",
    "using",
    "when",
    "where",
    "which",
    "while",
    "will",
    "with",
    "without",
    "would",
    "you",
    "your",
}

_STRIP_TECHNICAL_RE = re.compile(
    r"`[^`]+`|\{\{CODE_\d+\}\}|https?://\S+",
    re.IGNORECASE,
)
_NON_WORD_RE = re.compile(r"[^a-z\s-]")


def _normalize_words(text: str) -> list[str]:
    cleaned = _STRIP_TECHNICAL_RE.sub(" ", text)
    normalized = _NON_WORD_RE.sub(" ", cleaned.lower())
    return [
        stripped
        for word in normalized.split()
        if len(stripped := word.strip("-")) >= 2
    ]


def detect_language(text: str) -> tuple[str, float]:
    words = _normalize_words(text)

    if len(words) < 4:
        return "unknown", 0.0

    indonesian_hits = sum(1 for word in words if word in INDONESIAN_WORDS)
    english_hits = sum(1 for word in words if word in ENGLISH_WORDS)
    indonesian_score = indonesian_hits / len(words)
    english_score = english_hits / len(words)

    if indonesian_hits >= 2 and indonesian_score >= 0.18 and indonesian_score > english_score:
        return "id", indonesian_score

    if english_hits >= 2 and english_score >= 0.16 and english_score > indonesian_score * 1.2:
        return "en", english_score

    return "unknown", max(indonesian_score, english_score)


def should_skip_translation(text: str) -> bool:
    language, _confidence = detect_language(text)
    return language == "id"
