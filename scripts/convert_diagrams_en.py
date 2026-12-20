"""Generate 100% English, international-format diagrams (SVG + 2x PNG) for Khazanah Informatika (SINTA 2).

Reads the four read-only Indonesian source SVGs under Artikel/assets/figcraft/
and writes translated, verified SVG + 300-DPI-ready PNG pairs into
Artikel/sinta2(Khazanah)/assets/ without modifying any source files.

Usage:
    server\\venv\\Scripts\\python.exe scripts/convert_diagrams_en.py
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.charts.renderer import SINTA2_ASSETS_DIR, SVGS_DIR, rasterize_svg  # noqa: E402

# Guardrail regexes for automated QA on every generated SVG.
INDONESIAN_LEFTOVERS = re.compile(
    r"\b("
    r"Identifikasi|Masalah|Studi|Pustaka|Perancangan|Arsitektur|Kurasi|Korpus|"
    r"Implementasi|Klien|Ekstensi|Peladen|Inferensi|Lokal|Pengujian|Evaluasi|"
    r"Empiris|Analisis|Hasil|Kesimpulan|Penjaga|Negatif|Glosarium|Sadar|"
    r"Subtitel|Lapis|Antrean|Latar|Prioritas|Pemindaian|Jalur|Utama|Tambahan|"
    r"Intersepsi|Urai|Penapis|Kode|Sesi|Tanpa|Asli|Gagal|Ditolak|Hilang|"
    r"Lolos|Simpan|Kembalikan|Langsung|Cek|Sanitasi|Gerbang|Pertahankan|"
    r"Teks|Terisolasi|Ulangi|Akhir|Aturan|Terkompilasi|Konektor|Tahap|"
    r"Lingkungan|Sepenuhnya|Keamanan|Tolak|Profil|Deduplikasi|Manajemen|"
    r"Verifikasi|Validasi|Aman|Optimasi|Memori|Konsumen|Eksekusi|Kontrol|"
    r"Seimbang|Kualitas|Tinggi|Lintas|Entri|Peramban|Dokumentasi|Privasi|"
    r"Proteksi|Struktur|Batas|Tingkat|Uji|Skenario|Ablasi|Cacat|Latensi|"
    r"Percepatan|Efisiensi|Bila|Tetap|Sebuah|Atau|Untuk|Dengan|Dari|Pada|"
    r"Yang|Tidak|Dalam|Sebagai|Hanya|Semua|Setiap|Buka|Tutup|Mutasi|Simpul|"
    r"Rute|Menengah|Perlu|Akses|Izin|Layar|Peta|Halaman|Teknis|Bahasa|"
    r"Kosong|Spasi|Tergabung|Berhasil|Selesai|Pengguna|Sumber|"
    r"Keluar|Masuk|Lihat|Pesan|Gambar|Tabel|kar\."
    r")\b",
    re.IGNORECASE,
)

# Decimal comma: digit,comma,digit NOT followed by 2 more digits (so 1,699 / 3,000 pass).
DECIMAL_COMMA_RE = re.compile(r"\d,\d(?!\d{2}\b)")

# Diagram specifications: (source_svg, output_stem, width, height, replacements, id_renames)
DIAGRAM_SPECS: list[dict] = [
    {
        "src": "gambar1_alur_penelitian.svg",
        "stem": "fig1_research_workflow_en",
        "width": 1660,
        "height": 560,
        "replacements": [
            # Group IDs
            ('id="Tahap_1"', 'id="Stage_1"'),
            ('id="Tahap_2"', 'id="Stage_2"'),
            ('id="Tahap_3A"', 'id="Stage_3A"'),
            ('id="Tahap_3B"', 'id="Stage_3B"'),
            ('id="Tahap_4"', 'id="Stage_4"'),
            ('id="Tahap_5"', 'id="Stage_5"'),
            ('id="Konektor_Gambar_1"', 'id="Connectors_Fig_1"'),
            # Stage 1
            (">1. Identifikasi Masalah<", ">1. Problem Identification<"),
            (">&amp; Studi Pustaka<", ">&amp; Literature Review<"),
            (">Dokumentasi EN–ID, privasi<", ">EN–ID technical docs, local<"),
            (">lokal, proteksi struktur kode,<", ">privacy, code-structure safety,<"),
            (">ekstensi Chrome MV3 &amp; batas<", ">Chrome MV3 extension &amp;<"),
            (">VRAM GPU konsumen.<", ">consumer GPU VRAM limits.<"),
            # Stage 2
            (">2. Perancangan Arsitektur<", ">2. Architecture Design<"),
            (">&amp; Kurasi Korpus<", ">&amp; Corpus Curation<"),
            (">Arsitektur 3 lapis, cache 3<", ">Three-tier design, 3-level<"),
            (">tingkat SHA-256, korpus uji<", ">SHA-256 cache, benchmark<"),
            (">N=500 + 215 glosarium +<", ">N=500 (340 tokenized) + 215<"),
            (">200 penjaga negatif.<", ">glossary + 200 negative guards.<"),
            # Stage 3A
            (">3A. Implementasi Klien<", ">3A. Client Implementation<"),
            (">Ekstensi Chrome MV3<", ">(Chrome MV3 Extension)<"),
            (">WXT/React/TS, DOM sadar-kode<", ">WXT/React/TS, code-aware DOM<"),
            (">(Read→Write, anti-flicker),<", ">(Read→Write, anti-flicker),<"),
            (">Cache L1+L2, WebSocket,<", ">L1+L2 cache, WebSocket,<"),
            (">Subtitel MAIN &amp; Timed Overlay.<", ">MAIN subtitles &amp; Timed Overlay.<"),
            # Stage 3B
            (">3B. Implementasi Peladen<", ">3B. Server Implementation<"),
            (">Inferensi Lokal<", ">(Local Inference)<"),
            (">FastAPI REST &amp; WebSocket,<", ">FastAPI REST &amp; WebSocket,<"),
            (">QA 6-gerbang, Glosarium v3.0<", ">6-gate QA, Glossary v3.0<"),
            (">(215 AST), SQLite WAL V2,<", ">(215 AST rules), SQLite WAL V2,<"),
            (">Native Messaging &amp; Ollama GPU.<", ">Native Messaging &amp; Ollama GPU.<"),
            # Stage 4
            (">4. Pengujian Unit &amp;<", ">4. Unit Testing &amp;<"),
            (">Evaluasi Empiris<", ">Empirical Evaluation<"),
            (">375 uji unit (276 pytest +<", ">375 tests (276 pytest +<"),
            (">99 vitest), 4 skenario ablasi<", ">99 vitest), 4 ablation scenarios<"),
            (">(N=500, n=3) &amp; uji langsung<", ">(N=500, n=3) &amp; live E2E tests<"),
            (">E2E (API, WebVTT, peramban).<", ">(API, WebVTT, 1,699 DOM nodes).<"),
            # Stage 5
            (">5. Analisis Hasil &amp;<", ">5. Results Analysis &amp;<"),
            (">Kesimpulan<", ">Conclusion<"),
            (">chrF, Token F1, TTPR token<", ">chrF, Token F1, technical-token<"),
            (">teknis, audit cacat QA,<", ">TTPR, QA defect audit,<"),
            (">latensi, percepatan cache &amp;<", ">latency, cache speedup &amp;<"),
            (">efisiensi VRAM GPU.<", ">GPU VRAM efficiency.<"),
            # Slightly smaller body/title fonts so every English line has generous right padding
            ('font-size="19.5"', 'font-size="18.8"'),
            ('font-size="16.5"', 'font-size="15.8"'),
        ],
        "must_contain": [
            "N=500 (340 tokenized)",
            "215",
            "200 negative guards",
            "375 tests (276 pytest +",
            "99 vitest)",
            "1,699 DOM nodes",
        ],
    },
    {
        "src": "gambar2_arsitektur_sistem.svg",
        "stem": "fig2_system_architecture_en",
        "width": 1720,
        "height": 724,
        "replacements": [
            # Group IDs
            ('id="Batas_Lingkungan_Lokal"', 'id="Local_Environment_Boundary"'),
            ('id="Lapis_1_Klien_MV3"', 'id="Tier_1_Client_MV3"'),
            ('id="Lapis_1_Klien_MV3_Card_1"', 'id="Tier_1_Client_MV3_Card_1"'),
            ('id="Lapis_1_Klien_MV3_Card_2"', 'id="Tier_1_Client_MV3_Card_2"'),
            ('id="Lapis_1_Klien_MV3_Card_3"', 'id="Tier_1_Client_MV3_Card_3"'),
            ('id="Lapis_1_Klien_MV3_Card_4"', 'id="Tier_1_Client_MV3_Card_4"'),
            ('id="Lapis_2_FastAPI"', 'id="Tier_2_FastAPI"'),
            ('id="Lapis_2_FastAPI_Card_1"', 'id="Tier_2_FastAPI_Card_1"'),
            ('id="Lapis_2_FastAPI_Card_2"', 'id="Tier_2_FastAPI_Card_2"'),
            ('id="Lapis_2_FastAPI_Card_3"', 'id="Tier_2_FastAPI_Card_3"'),
            ('id="Lapis_2_FastAPI_Card_4"', 'id="Tier_2_FastAPI_Card_4"'),
            ('id="Lapis_3_Ollama_GPU"', 'id="Tier_3_Ollama_GPU"'),
            ('id="Lapis_3_Ollama_GPU_Card_1"', 'id="Tier_3_Ollama_GPU_Card_1"'),
            ('id="Lapis_3_Ollama_GPU_Card_2"', 'id="Tier_3_Ollama_GPU_Card_2"'),
            ('id="Lapis_3_Ollama_GPU_Card_3"', 'id="Tier_3_Ollama_GPU_Card_3"'),
            ('id="Konektor_Antar_Lapis"', 'id="Inter_Tier_Connectors"'),
            # Outer boundary pill (slightly tightened for shorter English label)
            (
                '<rect x="44" y="10" width="516" height="38" rx="19" fill="#FFFFFF" stroke="#334155" stroke-width="1.6" />',
                '<rect x="44" y="10" width="468" height="38" rx="19" fill="#FFFFFF" stroke="#334155" stroke-width="1.6" />',
            ),
            (
                '<text x="302" y="35" text-anchor="middle" font-family="Segoe UI, Arial, Helvetica, sans-serif" font-size="18" font-weight="700" fill="#0F172A">Lingkungan Sepenuhnya Lokal (Tanpa Cloud — 127.0.0.1)</text>',
                '<text x="278" y="35" text-anchor="middle" font-family="Segoe UI, Arial, Helvetica, sans-serif" font-size="18" font-weight="700" fill="#0F172A">Fully Local Environment (No Cloud — 127.0.0.1)</text>',
            ),
            # Tier 1
            (">1. Klien (Chrome MV3)<", ">1. Client (Chrome MV3)<"),
            (">Cache L1<", ">L1 Cache<"),
            (">DOM Sadar-Kode (Read→Write, Anti-Flicker),<", ">Code-Aware DOM (Read→Write, Anti-Flicker),<"),
            (">Antrean Viewport/Latar, SPA, storage.local (3.000)<", ">Viewport/Bg Queues, SPA, storage.local (3,000)<"),
            (">MAIN-world (document_start), Opt-in WebVTT<", ">MAIN-world (document_start), Opt-in WebVTT<"),
            (">&amp; YouTube timedtext, Timed Overlay (100 ms)<", ">&amp; YouTube timedtext, Timed Overlay (100 ms)<"),
            (">Kontrol, Telemetri VRAM/GPU, 3 Preset<", ">Controls, VRAM/GPU Telemetry, 3 Presets<"),
            (">(Subtitle Video, Seimbang, Kualitas Tinggi)<", ">(Video Subtitle, Balanced, High Quality)<"),
            (">Cache L2<", ">L2 Cache<"),
            (">storage.session Lintas-Tab (1.500 entri),<", ">Cross-Tab storage.session (1,500 entries),<"),
            (">X-Mars-Token &amp; Localhost Only<", ">X-Mars-Token &amp; Localhost Only<"),
            # Tier 2
            (">2. Orkestrasi &amp; Cache (FastAPI)<", ">2. Orchestration &amp; Cache (FastAPI)<"),
            (">Keamanan API &amp; WebSocket<", ">API &amp; WebSocket Security<"),
            (">Token ≥32 kar. (compare_digest) &amp; Origin MV3<", ">Token ≥32 chars (compare_digest) &amp; MV3 Origin<"),
            (">Tolak HTTP 401/403 &amp; WS 4401/4403<", ">Reject HTTP 401/403 &amp; WS 4401/4403<"),
            (">Cache L3<", ">L3 Cache<"),
            (">Cache Profil SHA-256<", ">SHA-256 Profile Cache<"),
            (">SQLite WAL V2 (UNIQUE profil + hash),<", ">SQLite WAL V2 (UNIQUE profile + hash),<"),
            (">Deduplikasi &amp; Batch Lookup ≤900<", ">Deduplication &amp; Batch Lookup ≤900<"),
            (">Pipeline Terjemahan &amp; QA<", ">Translation &amp; QA Pipeline<"),
            (">Batch ≤20, QA 6-Gerbang, Glosarium v3.0<", ">Batch ≤20, 6-Gate QA, Glossary v3.0<"),
            (">(215 AST), Fallback per Item {{CODE_n}}<", ">(215 AST rules), Per-Item {{CODE_n}} Fallback<"),
            (">Manajemen Model &amp; GPU Gate<", ">Model Manager &amp; GPU Gate<"),
            (">Verifikasi GPU, Unload-Before-Load,<", ">GPU Verification, Unload-Before-Load,<"),
            (">Validasi Model &amp; Rollback Aman<", ">Model Validation &amp; Safe Rollback<"),
            # Tier 3
            (">3. Inferensi GPU (Ollama)<", ">3. GPU Inference (Ollama)<"),
            (">Model Gemma 4 E4B QAT<", ">Gemma 4 E4B QAT Model<"),
            (">(gemma4:e4b-it-qat, 2.842 MiB / 100% GPU;<", ">(gemma4:e4b-it-qat, 2,842.1 MiB / 100% GPU;<"),
            (">opsi produksi Modelfile.text)<", ">production Modelfile alias)<"),
            (">Optimasi Memori Inferensi<", ">Inference Memory Optimization<"),
            (">num_ctx=4096, keep_alive, T=0,0–0,1<", ">num_ctx=4096, keep_alive, T=0.0–0.1<"),
            (">GPU Konsumen (RTX 4060 8 GB)<", ">Consumer GPU (RTX 4060 8 GB)<"),
            (">Eksekusi 100% GPU Tanpa Offload<", ">100% GPU Execution (Zero Offload)<"),
            (">&amp; Telemetri VRAM Real-Time<", ">&amp; Real-Time VRAM Telemetry<"),
            # Inter-tier connectors (exact mounted FastAPI WebSocket route)
            (">/ws/translate<", ">/api/v1/ws/translate<"),
            (">HTTP Lokal<", ">Local HTTP<"),
            # Bottom bar
            (
                ">Native Messaging (com.mars.translator) — Kontrol Start / Stop / Status Peladen Lokal &amp; Ollama<",
                ">Native Messaging (com.mars.translator) — Local Server &amp; Ollama Start / Stop / Status Control<",
            ),
            # Slightly adjust dense card subtitle size for crisp horizontal padding
            ('font-size="15.5"', 'font-size="14.8"'),
        ],
        "must_contain": [
            "3,000",
            "1,500",
            "215 AST rules",
            "2,842.1 MiB",
            "T=0.0–0.1",
            "/api/v1/ws/translate",
        ],
    },
    {
        "src": "gambar3_alur_klien.svg",
        "stem": "fig3_client_pipeline_en",
        "width": 1700,
        "height": 620,
        "replacements": [
            # Group IDs
            ('id="Jalur_Utama_DOM"', 'id="Main_Path_DOM"'),
            ('id="DOM_4_Antrean"', 'id="DOM_4_Queues"'),
            ('id="Jalur_Tambahan_Subtitel"', 'id="Auxiliary_Path_Subtitles"'),
            ('id="Target_Peladen_FastAPI"', 'id="Target_Local_Server_FastAPI"'),
            # Main lane
            (
                ">Jalur Utama: Pemindaian DOM Sadar-Kode (Isolated World)<",
                ">Main Path: Code-Aware DOM Scanning (Isolated World)<",
            ),
            (">WeakMap &amp;<", ">WeakMap &amp;<"),
            (">Penapis Kode<", ">Code Filter<"),
            (">sintaks &amp; bahasa<", ">syntax &amp; language<"),
            (">Cache Klien<", ">Client Cache<"),
            (">L1 local (3.000) +<", ">L1 local (3,000) +<"),
            (">L2 session (1.500)<", ">L2 session (1,500)<"),
            (">Antrean Ganda<", ">Dual Priority &amp;<"),
            (">Prioritas/Latar<", ">Background Queues<"),
            (">Latar ≤500 (1.500 ms)<", ">Background ≤500 (1,500 ms)<"),
            (">Deduplikasi, WS 5 /<", ">Deduplication, WS 5 /<"),
            (">Latar 12 (maks ≤20)<", ">Bg 12 (max ≤20)<"),
            (">MutationObserver &amp; Rute SPA<", ">MutationObserver &amp; SPA Routing<"),
            (
                ">Scroll throttle 150 ms • Mutasi langsung ≤200 simpul<",
                ">Scroll throttle 150 ms • Direct mutations ≤200 nodes<",
            ),
            # Subtitle lane
            (
                ">Jalur Tambahan: Intersepsi Subtitel (Main → Isolated World)<",
                ">Auxiliary Path: Subtitle Interception (Main → Isolated World)<",
            ),
            (">postMessage + Token Sesi<", ">postMessage + Session Token<"),
            (">Opt-in Manual per Tab Tanpa Refresh<", ">Manual Per-Tab Opt-In (Zero Refresh)<"),
            (">Urai cue (json3/XML/VTT), Batch ≤20,<", ">Parse cues (json3/XML/VTT), Batch ≤20,<"),
            (">Timed Overlay sinkron 100 ms<", ">Timed Overlay synced at 100 ms<"),
            (
                ">Timeout Adaptif (25–45 s) &amp; Fail-Safe → Asli<",
                ">Adaptive Timeout (25–45 s) &amp; Fail-Safe → Original<",
            ),
            # Target column
            (">Peladen Lokal (FastAPI)<", ">Local Server (FastAPI)<"),
            (">Lapis Orkestrasi &amp; Cache L3<", ">Orchestration &amp; L3 Cache<"),
            # Slightly smaller body text on tight 240px boxes so zero overflow occurs
            ('font-size="15.2"', 'font-size="14.5"'),
            ('font-size="16.5"', 'font-size="15.5"'),
        ],
        "must_contain": [
            "3,000",
            "1,500",
            "1,500 ms",
            "/api/v1/ws/translate",
            "Fail-Safe → Original",
        ],
    },
    {
        "src": "gambar4_pipeline_qa_fallback.svg",
        "stem": "fig4_qa_fallback_pipeline_en",
        "width": 1730,
        "height": 666,
        "replacements": [
            # Group IDs
            ('id="Konektor_Branch_QA"', 'id="Connectors_Branch_QA"'),
            # Top bypass green pill (widen slightly for comfortable horizontal padding)
            (
                '<rect x="646" y="12" width="538" height="32" rx="16" fill="#ECFDF5" stroke="#059669" stroke-width="1.5" />',
                '<rect x="630" y="12" width="570" height="32" rx="16" fill="#ECFDF5" stroke="#059669" stroke-width="1.5" />',
            ),
            (
                ">Cache Hit (SQLite WAL V2) → Langsung Kembalikan (0 GPU, ~0,018 s)<",
                ">Cache Hit (SQLite WAL V2) → Return Immediately (0 GPU, ~0.018 s)<",
            ),
            # Row 1
            (">1. Cek Cache L3<", ">1. Check L3 Cache<"),
            (">&amp; Deduplikasi Segmen Unik<", ">&amp; Unique Segment Deduplication<"),
            (">2. Chunking &amp; Prompt XML v5<", ">2. Chunking &amp; XML Prompt v5<"),
            (">≤20 item, ≤4.000 kar., escape XML<", ">≤20 items, ≤4,000 chars, XML escape<"),
            (">3. Inferensi &amp; Parse<", ">3. Inference &amp; Parse<"),
            (">Ollama GPU → Blok [1]..[N]<", ">Ollama GPU → Blocks [1]..[N]<"),
            (">4. Sanitasi &amp; QA 6-Gerbang (QA-On)<", ">4. Sanitize &amp; 6-Gate QA (QA-On)<"),
            (
                ">Sanitasi XML &amp; spasi kode → QA 6-Gerbang:<",
                ">Sanitize XML &amp; spacing → empty, leak, unchanged, CJK, lang<",
            ),
            (
                ">kosong, leak, unchanged, CJK, 5 token teknis, bahasa<",
                ">5 tech classes: {{CODE_n}}, URL, `code`, {var}, --flag<",
            ),
            # Branch labels (white masks resized cleanly)
            (
                '<rect x="428" y="199" width="194" height="28" rx="4" fill="#FFFFFF" />',
                '<rect x="432" y="199" width="186" height="28" rx="4" fill="#FFFFFF" />',
            ),
            (">Gagal Parse Chunk<", ">Chunk Parse Error<"),
            (
                '<rect x="722" y="235" width="206" height="28" rx="4" fill="#FFFFFF" />',
                '<rect x="716" y="235" width="218" height="28" rx="4" fill="#FFFFFF" />',
            ),
            (">Ditolak QA / Hilang<", ">QA Rejected / Missing<"),
            (">Lolos QA<", ">QA Passed<"),
            # Row 2 - Left fallback card
            (">Fallback Terisolasi per Item ({{CODE_n}})<", ">Per-Item Isolated Fallback ({{CODE_n}})<"),
            (">Masking {{CODE_n}} → Ulangi per Segmen →<", ">Mask {{CODE_n}} → Retry per Segment →<"),
            (">Sanitasi → QA 6-Gerbang → Glosarium v3.0<", ">Sanitize → 6-Gate QA → Glossary v3.0<"),
            (">Graceful Degradation (Fail-Safe Akhir)<", ">Graceful Degradation (Final Fail-Safe)<"),
            (
                ">Kembalikan teks asli bila validasi QA tetap gagal<",
                ">Return original text if QA validation still fails<",
            ),
            # Row 2 - Middle unchanged card
            (">Pertahankan Teks Asli<", ">Keep Original Text<"),
            (">(Tanpa Fallback / Tanpa Cache)<", ">(No Fallback / No Cache)<"),
            # Row 2 - Right glossary card
            (">Glosarium v3.0 (AST-Indexed)<", ">Glossary v3.0 (AST-Indexed)<"),
            (
                ">215 Aturan Regex Terkompilasi (glossary.json)<",
                ">215 Compiled Regex Rules (SHA-256 Versioned)<",
            ),
            (
                ">Hash SHA-256 • Protected Spans • 0/200 False Positive<",
                ">SHA-256 Hash • Protected Spans • 0/200 False Positives<",
            ),
            # Row 3 - Exit bar
            (
                ">Simpan Cache Batch &amp; Kembalikan Hasil (REST / WebSocket)<",
                ">Persist Batch Cache &amp; Return Results (REST / WebSocket)<",
            ),
            (
                ">Simpan hasil lolos QA ke SQLite WAL V2 &amp; kembalikan ke klien lokal<",
                ">Store QA-passed outputs in SQLite WAL V2 &amp; return to local client<",
            ),
        ],
        "must_contain": [
            "~0.018 s",
            "4,000 chars",
            "215 Compiled Regex Rules",
            "0/200 False Positives",
            "6-Gate QA",
        ],
    },
]


def _extract_visible_text(svg_xml: str) -> str:
    root = ET.fromstring(svg_xml)
    parts: list[str] = []
    for elem in root.iter():
        if elem.tag.endswith("text") and elem.text:
            parts.append(elem.text)
    return "\n".join(parts)


def convert_one(spec: dict) -> dict:
    src_path = SVGS_DIR / spec["src"]
    if not src_path.exists():
        raise FileNotFoundError(f"Source SVG not found: {src_path}")

    content = src_path.read_text(encoding="utf-8")
    for old, new in spec["replacements"]:
        if old not in content:
            raise ValueError(f"[{spec['stem']}] Expected snippet not found in {spec['src']}: {old!r}")
        content = content.replace(old, new)

    # Validate XML well-formedness and ensure zero leftover Indonesian words or comma decimals.
    visible_text = _extract_visible_text(content)
    id_hits = sorted(set(m.group(0) for m in INDONESIAN_LEFTOVERS.finditer(visible_text)))
    if id_hits:
        raise ValueError(f"[{spec['stem']}] Leftover Indonesian token(s) detected: {id_hits}")

    # Also check group IDs for Indonesian remnants.
    group_ids = re.findall(r'id="([^"]+)"', content)
    id_attr_hits = [gid for gid in group_ids if INDONESIAN_LEFTOVERS.search(gid.replace("_", " "))]
    if id_attr_hits:
        raise ValueError(f"[{spec['stem']}] Leftover Indonesian group ID(s): {id_attr_hits}")

    dec_hits = DECIMAL_COMMA_RE.findall(visible_text)
    if dec_hits:
        raise ValueError(f"[{spec['stem']}] Decimal comma(s) detected: {dec_hits}")

    for needle in spec["must_contain"]:
        if needle not in visible_text:
            raise ValueError(f"[{spec['stem']}] Missing required parity string: {needle!r}")

    # Ensure viewBox matches target width/height.
    expected_vb = f'viewBox="0 0 {spec["width"]} {spec["height"]}"'
    if expected_vb not in content:
        raise ValueError(f"[{spec['stem']}] viewBox mismatch; expected {expected_vb}")

    svg_out = SINTA2_ASSETS_DIR / f"{spec['stem']}.svg"
    png_out = SINTA2_ASSETS_DIR / f"{spec['stem']}.png"
    svg_out.parent.mkdir(parents=True, exist_ok=True)
    svg_out.write_text(content, encoding="utf-8", newline="\n")

    px_w, px_h = rasterize_svg(svg_out, png_out, spec["width"], spec["height"])
    return {
        "stem": spec["stem"],
        "svg": svg_out,
        "png": png_out,
        "svg_bytes": svg_out.stat().st_size,
        "png_bytes": png_out.stat().st_size,
        "px_w": px_w,
        "px_h": px_h,
    }


def main() -> int:
    results = [convert_one(spec) for spec in DIAGRAM_SPECS]
    print("Generated English SINTA 2 diagrams:")
    for r in results:
        print(
            f"  - {r['stem']}: "
            f"SVG {r['svg_bytes']:,} B | "
            f"PNG {r['png_bytes']:,} B ({r['px_w']}x{r['px_h']} px)\n"
            f"      {r['svg']}\n"
            f"      {r['png']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
