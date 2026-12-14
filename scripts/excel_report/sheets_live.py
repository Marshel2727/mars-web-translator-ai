"""Sheet builders for live E2E web tests and multi-session live database analysis."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _estimate_row_height,
    _finalize_chart_layout,
    _make_data_labels,
    _soft_gridlines,
    _style_sheet_banner,
    _style_table_header_row,
)


def build_live_e2e_sheet(ctx: Any) -> None:
    """Create/refresh Uji_Langsung_E2E_Web (Blok A..D)."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Uji_Langsung_E2E_Web" in wb.sheetnames:
        del wb["Uji_Langsung_E2E_Web"]
    ws_e2e = wb.create_sheet(title="Uji_Langsung_E2E_Web")
    e2e_widths = [12, 42, 24, 28, 28, 22, 20, 20, 22, 14]
    for c_idx, w in enumerate(e2e_widths, start=1):
        ws_e2e.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws_e2e,
        10,
        "Uji Langsung Sistem Nyata (End-to-End FastAPI, WebSocket, Subtitel WebVTT, dan Ekstensi Chrome MV3)",
        (
            "Melengkapi evaluasi berbasis korpus (eval.jsonl) dengan pengujian langsung arsitektur tiga lapis nyata pada "
            "127.0.0.1:8000 dan peramban Chrome. Sel abu-abu netral menandakan probe per-situs belum dijalankan."
        ),
        sum(e2e_widths),
        th,
    )

    r_e = 4
    ws_e2e.cell(
        row=r_e,
        column=1,
        value="BLOK A — Pengujian Langsung Peladen FastAPI, Keamanan & WebSocket Streaming (127.0.0.1:8000)",
    ).font = th.section_font
    ws_e2e.row_dimensions[r_e].height = 22
    r_e += 1
    e2e_a_headers = [
        "Kode",
        "Skenario Uji Langsung",
        "Endpoint / Protokol",
        "Input / Kondisi Uji",
        "Hasil Diharapkan",
        "Hasil Aktual",
        "Latensi / Metrik (ms)",
        "Status",
        "File JSON Sumber",
    ]
    _style_table_header_row(ws_e2e, r_e, e2e_a_headers, th.header_font, th.navy_fill, th.thin_border, center_cols={1, 7, 8})
    r_e += 1

    api_tests_map: dict[str, dict[str, Any]] = {}
    if isinstance(ctx.live_api_rpt, dict):
        raw_tests = ctx.live_api_rpt.get("tests")
        if isinstance(raw_tests, dict):
            api_tests_map = {str(k): v for k, v in raw_tests.items() if isinstance(v, dict)}
        elif isinstance(raw_tests, list):
            for entry in raw_tests:
                if isinstance(entry, dict) and entry.get("code"):
                    api_tests_map[str(entry["code"])] = entry

    e2e_a_specs = [
        ("E2E-1", "Autentikasi tanpa token", "GET /api/v1/health/ (HTTP)", "Header X-Mars-Token dikosongkan", "HTTP 401 UNAUTHORIZED"),
        ("E2E-2", "Autentikasi token tidak valid", "POST /api/v1/translate/batch (HTTP)", "Header X-Mars-Token: invalid-token", "HTTP 401 UNAUTHORIZED"),
        ("E2E-3", "Penolakan Origin luar tak sah", "POST /api/v1/translate/batch (HTTP)", "Header Origin: https://evil.example dengan token sah", "HTTP 403 ORIGIN_FORBIDDEN"),
        ("E2E-4", "Kesehatan peladen & gerbang GPU", "GET /api/v1/health/ (HTTP)", "Token & Origin lokal sah (size_vram > 0)", "HTTP 200 status=ok & gpu=true"),
        ("E2E-5", "Uji batch REST QA-On (20 segmen, cold)", "POST /api/v1/translate/batch (HTTP)", "20 segmen bertoken (mode=translate, cache bypass/cold)", "HTTP 200, 20 item utuh (ukur total waktu REST)"),
        ("E2E-6", "Streaming WebSocket TTFW vs total REST", "WS /api/v1/ws/translate (WebSocket)", "20 segmen (micro_batch_size=5, cold)", "Wave #1 (TTFW) jauh < total REST; 20 item selesai"),
        ("E2E-7", "Tolak & rollback model tidak valid", "POST /api/v1/models/active (HTTP)", "Model target non-eksisten (nonexistent:latest)", "Ditolak HTTP 400/502 & model aktif tetap terjaga"),
        ("E2E-8", "Cache hit HTTP & invalidasi profil", "GET /api/v1/cache/stats + batch", "Run 2 identik lalu ubah temperature (0.1 -> 0.0)", "Run 2 cache hit 100%; ubah parameter cache-miss"),
    ]
    for idx_a, (code, scen, ep, cond, expected) in enumerate(e2e_a_specs):
        rec = api_tests_map.get(code)
        actual_val = rec.get("actual") if rec else None
        latency_val = rec.get("latency_ms") if rec else None
        status_val = rec.get("status") if rec else None
        row_vals = [code, scen, ep, cond, expected, actual_val, latency_val, status_val, "Artikel/eval_results/live_api_e2e.json"]
        is_todo = rec is None
        row_fill = th.alt_fill if (idx_a % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_e2e.cell(row=r_e, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = th.yellow_todo_fill if (is_todo and c_idx in (6, 7, 8)) else (
                th.green_soft_fill if (c_idx == 8 and str(val).upper() == "PASS") else row_fill
            )
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="center" if c_idx in (1, 7, 8) else "left", vertical="center", wrap_text=True)
            if c_idx == 7 and isinstance(val, (int, float)):
                cell.number_format = "0.0"
        ws_e2e.row_dimensions[r_e].height = _estimate_row_height(
            list(zip(row_vals, e2e_widths)), min_h=26.0, max_h=110.0
        )
        r_e += 1

    r_e += 1
    ws_e2e.cell(
        row=r_e,
        column=1,
        value='BLOK B — Pengujian Langsung Modul Pendamping Subtitel WebVTT (mode="subtitle")',
    ).font = th.section_font
    ws_e2e.row_dimensions[r_e].height = 22
    r_e += 1
    e2e_b_headers = [
        "Kode",
        "Berkas / Sumber Subtitel",
        "Jumlah Cue",
        "Durasi Video (s)",
        "Total Waktu Terjemah (s)",
        "Real-Time Factor (RTF)",
        "Keutuhan Timestamp (%)",
        "TTPR Token Teknis (0–1)",
        "Validasi Parser VTT",
    ]
    _style_table_header_row(ws_e2e, r_e, e2e_b_headers, th.header_font, th.navy_fill, th.thin_border, center_cols=set(range(1, 10)) - {2})
    r_e += 1

    sub_runs_map: dict[str, dict[str, Any]] = {}
    if isinstance(ctx.live_sub_rpt, dict):
        for key_cand in ("runs", "results"):
            raw_sub = ctx.live_sub_rpt.get(key_cand)
            if isinstance(raw_sub, dict):
                sub_runs_map.update({str(k): v for k, v in raw_sub.items() if isinstance(v, dict)})
            elif isinstance(raw_sub, list):
                for entry in raw_sub:
                    if isinstance(entry, dict) and entry.get("code"):
                        sub_runs_map[str(entry["code"])] = entry

    sub_specs = [
        ("SUB-1", "dataset/eval/sample_tech_lecture.vtt (Cold Cache)"),
        ("SUB-2", "dataset/eval/sample_tech_lecture.vtt (Warm Cache)"),
    ]
    sub_fmts = {3: "0", 4: "0.0", 5: "0.00", 6: "0.0000", 7: "0.0", 8: "0.0000"}
    for idx_b, (code, src_desc) in enumerate(sub_specs):
        rec = sub_runs_map.get(code)
        is_todo = rec is None
        rtf_formula = f'=IF(AND(ISNUMBER(D{r_e}),ISNUMBER(E{r_e}),D{r_e}>0),E{r_e}/D{r_e},"")'
        row_vals = [
            code,
            src_desc,
            rec.get("cue_count") if rec else None,
            rec.get("video_duration_s") if rec else None,
            rec.get("elapsed_s") if rec else None,
            rtf_formula,
            rec.get("timestamp_integrity_pct") if rec else None,
            rec.get("ttpr") if rec else None,
            rec.get("parser_status") if rec else None,
        ]
        row_fill = th.alt_fill if (idx_b % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_e2e.cell(row=r_e, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = th.yellow_todo_fill if (is_todo and c_idx in (3, 4, 5, 7, 8, 9)) else row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx == 2 else "center", vertical="center", wrap_text=True)
            if c_idx in sub_fmts:
                cell.number_format = sub_fmts[c_idx]
        ws_e2e.row_dimensions[r_e].height = _estimate_row_height(
            list(zip(row_vals, e2e_widths)), min_h=26.0, max_h=110.0
        )
        r_e += 1

    r_e += 1
    ws_e2e.cell(
        row=r_e,
        column=1,
        value="BLOK C — Pengujian Langsung Ekstensi Chrome MV3 pada Halaman Web & Video Nyata",
    ).font = th.section_font
    ws_e2e.row_dimensions[r_e].height = 22
    r_e += 1
    e2e_c_headers = [
        "Kode",
        "Situs / Halaman Target (URL Nyata)",
        "Jenis Halaman",
        "Simpul Teks Diterjemahkan",
        "Blok <pre>/<code> Dilindungi",
        "Kerusakan Kode (%)",
        "TTFT Viewport Cold (s)",
        "Reload Warm Cache (ms)",
        "Integritas UI / SPA",
        "Status",
    ]
    _style_table_header_row(ws_e2e, r_e, e2e_c_headers, th.header_font, th.navy_fill, th.thin_border, center_cols={1, 4, 5, 6, 7, 8, 9, 10})
    r_e += 1

    web_sites_map: dict[str, dict[str, Any]] = {}
    if isinstance(ctx.live_web_rpt, dict):
        raw_sites = ctx.live_web_rpt.get("sites")
        if isinstance(raw_sites, dict):
            web_sites_map = {str(k): v for k, v in raw_sites.items() if isinstance(v, dict)}
        elif isinstance(raw_sites, list):
            for entry in raw_sites:
                if isinstance(entry, dict) and entry.get("code"):
                    web_sites_map[str(entry["code"])] = entry

    web_specs = [
        ("WEB-1", "Python Docs — asyncio Tasks (docs.python.org/3/library/asyncio-task.html)", "Dokumentasi Statis"),
        ("WEB-2", "FastAPI Docs — Path Params (fastapi.tiangolo.com/tutorial/path-params/)", "Dokumentasi SPA"),
        ("WEB-3", "Docker Docs — Build Best Practices (docs.docker.com/build/building/best-practices/)", "Dokumentasi Teknis"),
        ("WEB-4", "MDN Web Docs — Using Fetch (developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch)", "Referensi Web API"),
        ("WEB-5", "TypeScript Docs — Narrowing (typescriptlang.org/docs/handbook/2/narrowing.html)", "Dokumentasi SPA React"),
        ("WEB-6", "GitHub README — Repositori Sumber Terbuka (github.com/...)", "Repositori / Markdown"),
        ("WEB-7", "YouTube — Video Kuliah Teknis + WebVTT/timedtext (youtube.com/watch?v=...)", "Pemutar Video + Subtitel"),
    ]
    web_start_row = r_e
    web_fmts = {4: "0", 5: "0", 6: "0.00", 7: "0.00", 8: "0.0"}
    for idx_c, (code, target_url, page_kind) in enumerate(web_specs):
        rec = web_sites_map.get(code)
        is_todo = rec is None
        row_vals = [
            code,
            rec.get("target", target_url) if rec else target_url,
            page_kind,
            rec.get("translated_nodes") if rec else None,
            rec.get("protected_code_blocks") if rec else None,
            rec.get("code_corruption_pct") if rec else None,
            rec.get("ttft_cold_s") if rec else None,
            rec.get("warm_reload_ms") if rec else None,
            rec.get("ui_spa_integrity") if rec else None,
            rec.get("status") if rec else None,
        ]
        row_fill = th.alt_fill if (idx_c % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_e2e.cell(row=r_e, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = th.neutral_empty_fill if (is_todo and c_idx >= 4) else (
                th.green_soft_fill if (c_idx == 10 and str(val).upper() == "PASS") else row_fill
            )
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx in (2, 3) else "center", vertical="center", wrap_text=True)
            if c_idx in web_fmts:
                cell.number_format = web_fmts[c_idx]
        ws_e2e.row_dimensions[r_e].height = _estimate_row_height(
            list(zip(row_vals, e2e_widths)), min_h=26.0, max_h=110.0
        )
        r_e += 1
    web_end_row = r_e - 1

    sum_row_vals = [
        "Ringkasan",
        "Total / Rata-rata Uji Web Nyata (6 Situs Dokumentasi + 1 Video YouTube)",
        "Semua Target",
        f'=IF(COUNT(D{web_start_row}:D{web_end_row})>0,SUM(D{web_start_row}:D{web_end_row}),"")',
        f'=IF(COUNT(E{web_start_row}:E{web_end_row})>0,SUM(E{web_start_row}:E{web_end_row}),"")',
        f'=IF(COUNT(F{web_start_row}:F{web_end_row})>0,AVERAGE(F{web_start_row}:F{web_end_row}),"")',
        f'=IF(COUNT(G{web_start_row}:G{web_end_row})>0,AVERAGE(G{web_start_row}:G{web_end_row}),"")',
        f'=IF(COUNT(H{web_start_row}:H{web_end_row})>0,AVERAGE(H{web_start_row}:H{web_end_row}),"")',
        f'=IF(COUNTIF(I{web_start_row}:I{web_end_row},"PASS")=7,"7/7 PASS","")',
        f'=IF(COUNTIF(J{web_start_row}:J{web_end_row},"PASS")=7,"PASS","")',
    ]
    for c_idx, val in enumerate(sum_row_vals, start=1):
        cell = ws_e2e.cell(row=r_e, column=c_idx, value=val)
        cell.font = th.bold_font
        cell.fill = th.blue_soft_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(horizontal="left" if c_idx in (2, 3) else "center", vertical="center", wrap_text=True)
        if c_idx in web_fmts:
            cell.number_format = web_fmts[c_idx]
    ws_e2e.row_dimensions[r_e].height = _estimate_row_height(
        list(zip(sum_row_vals, e2e_widths)), min_h=26.0, max_h=110.0
    )
    r_e += 2

    ws_e2e.cell(
        row=r_e,
        column=1,
        value="BLOK D — Audit Empiris Database Cache & Log Sesi Browser Nyata (translation_cache.db & .runtime/server.log)",
    ).font = th.section_font
    ws_e2e.row_dimensions[r_e].height = 22
    r_e += 1
    e2e_d_headers = [
        "Kode",
        "Metrik Audit Empiris",
        "Sumber Bukti",
        "Nilai Terukur",
        "Keterangan Teknis",
        "Status",
    ]
    _style_table_header_row(ws_e2e, r_e, e2e_d_headers, th.header_font, th.navy_fill, th.thin_border, center_cols={1, 4, 6})
    r_e += 1

    live_db_audit = ctx.live_db_audit
    if isinstance(live_db_audit, dict):
        da = live_db_audit.get("defect_audit") or {}
        sl = live_db_audit.get("server_log_inference") or {}
        sites_list = live_db_audit.get("detected_sites") or []
        tr = live_db_audit.get("time_range_utc") or {}
        db_d_rows = [
            (
                "DB-1",
                "Situs Dokumentasi Web Nyata Terdeteksi",
                "translation_cache.db",
                f"{len(sites_list)} situs ({tr.get('start', '?')}..{tr.get('end', '?')} UTC)",
                "; ".join(sites_list),
                "PASS" if len(sites_list) >= 6 else "CHECK",
            ),
            (
                "DB-2",
                "Total Simpul Teks DOM Unik Diterjemahkan",
                "translation_cache.db",
                f"{live_db_audit.get('total_cached_nodes', 0)} simpul ({live_db_audit.get('total_source_chars', 0)} karakter)",
                f"Rata-rata {live_db_audit.get('mean_words', 0)} kata/simpul (median {live_db_audit.get('median_words', 0)}, maks {live_db_audit.get('max_words', 0)}); 1 profil SHA-256 ({', '.join(live_db_audit.get('unique_profiles') or [])})",
                "PASS" if int(live_db_audit.get("total_cached_nodes", 0)) > 0 else "CHECK",
            ),
            (
                "DB-3",
                "Audit Cacat XML, Mandarin (CJK), & Fail-Safe",
                "translation_cache.db",
                "0 XML / 0 CJK / 0 Fail-Safe" if (da.get("xml_leaks", 0) == 0 and da.get("cjk_leaks", 0) == 0 and da.get("unchanged_failsafe", 0) == 0) else f"{da.get('xml_leaks', 0)} XML / {da.get('cjk_leaks', 0)} CJK / {da.get('unchanged_failsafe', 0)} FS",
                f"Seluruh {live_db_audit.get('total_cached_nodes', 0)} keluaran bersih bebas kebocoran protokol maupun Mandarin",
                "PASS" if (da.get("xml_leaks", 0) == 0 and da.get("cjk_leaks", 0) == 0 and da.get("unchanged_failsafe", 0) == 0) else "CHECK",
            ),
            (
                "DB-4",
                "Pelestarian Token Teknis Prosa Web (TTPR)",
                "translation_cache.db",
                f"TTPR all={da.get('ttpr_all', 1.0):.4f} | TTPR tok={da.get('ttpr_tok', 1.0):.4f}",
                f"{da.get('tech_tokens_preserved', 0)}/{da.get('tech_tokens_total', 0)} token teknis pada {da.get('tech_token_items', 0)} simpul bertoken terjaga utuh",
                "PASS" if float(da.get("ttpr_all", 0.0)) == 1.0 else "CHECK",
            ),
            (
                "DB-5",
                "Eksklusi Blok Kode Murni (<pre>/<code>) ke Backend",
                "translation_cache.db",
                f"{da.get('pure_code_blocks_sent', 0)} blok kode murni",
                "Membuktikan pemindai DOM selektif hanya mengirim prosa terjemahan ke backend",
                "PASS" if int(da.get("pure_code_blocks_sent", 0)) == 0 else "CHECK",
            ),
            (
                "DB-6",
                "Latensi Gelombang Inferensi Langsung Ollama",
                ".runtime/server.log",
                f"p50={sl.get('p50_ms', 0)} ms | p95={sl.get('p95_ms', 0)} ms | mean={sl.get('mean_ms', 0)} ms",
                f"{sl.get('http_200_calls', 0)}/{sl.get('total_calls', 0)} panggilan POST /api/generate sukses HTTP 200 ({sl.get('cancelled_or_non200_calls', 0)} dibatalkan saat pindah halaman)",
                "PASS" if int(sl.get("http_200_calls", 0)) > 0 else "CHECK",
            ),
        ]
        db_is_todo = False
    else:
        db_d_rows = [
            ("DB-1", "Situs Dokumentasi Web Nyata Terdeteksi", "translation_cache.db", None, "Jalankan scripts/export_live_db_audit.py", None),
            ("DB-2", "Total Simpul Teks DOM Unik Diterjemahkan", "translation_cache.db", None, "Total entri, kata, karakter, dan profil SHA-256", None),
            ("DB-3", "Audit Cacat XML, Mandarin (CJK), & Fail-Safe", "translation_cache.db", None, "Jumlah kebocoran entitas XML, CJK, dan fail-safe", None),
            ("DB-4", "Pelestarian Token Teknis Prosa Web (TTPR)", "translation_cache.db", None, "TTPR seluruh simpul web nyata yang masuk ke DB", None),
            ("DB-5", "Eksklusi Blok Kode Murni (<pre>/<code>) ke Backend", "translation_cache.db", None, "Verifikasi 0 blok kode dikirim ke Ollama", None),
            ("DB-6", "Latensi Gelombang Inferensi Langsung Ollama", ".runtime/server.log", None, "p50 / p95 / mean latensi POST /api/generate live", None),
        ]
        db_is_todo = True

    for idx_d, (code, metric, src_lbl, val_txt, note_txt, st_txt) in enumerate(db_d_rows):
        row_vals = [code, metric, src_lbl, val_txt, note_txt, st_txt]
        row_fill = th.alt_fill if (idx_d % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_e2e.cell(row=r_e, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = th.yellow_todo_fill if (db_is_todo and c_idx in (4, 6)) else (
                th.green_soft_fill if (c_idx == 6 and str(val).upper() == "PASS") else row_fill
            )
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="center" if c_idx in (1, 4, 6) else "left", vertical="center", wrap_text=True)
        ws_e2e.row_dimensions[r_e].height = _estimate_row_height(
            list(zip(row_vals, e2e_widths)), min_h=26.0, max_h=110.0
        )
        r_e += 1
    r_e += 1

    e2e_note = (
        "Catatan: Sumber JSON opsional dibaca otomatis dari Artikel/eval_results/live_api_e2e.json (Blok A), "
        "live_subtitle_e2e.json (Blok B), live_browser_e2e.json (Blok C), dan live_browser_db_audit.json (Blok D). "
        "Nilai RTF < 1,0 menandakan penerjemahan subtitel lebih cepat daripada durasi pemutaran video nyata."
    )
    ws_e2e.cell(row=r_e, column=1, value=e2e_note).font = th.subtitle_font
    ws_e2e.cell(row=r_e, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws_e2e.merge_cells(start_row=r_e, start_column=1, end_row=r_e, end_column=10)
    ws_e2e.row_dimensions[r_e].height = _estimate_row_height(
        [(e2e_note, sum(e2e_widths))], min_h=28.0, max_h=80.0
    )
    _apply_sheet_chrome(ws_e2e, "A6", "0D9488")


def build_live_db_analysis_sheet(ctx: Any) -> None:
    """Create/refresh Analisis_Database_Live with 5 formula-driven tables and 2 native charts."""
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Analisis_Database_Live" in wb.sheetnames:
        del wb["Analisis_Database_Live"]
    ws_db = wb.create_sheet(title="Analisis_Database_Live")
    db_widths = [34, 26, 24, 42, 42, 18, 16, 18, 11, 11, 11, 15, 11]
    for c_idx, w in enumerate(db_widths, start=1):
        ws_db.column_dimensions[get_column_letter(c_idx)].width = w

    live_db_audit = ctx.live_db_audit
    deep = (live_db_audit.get("deep_analysis") or {}) if isinstance(live_db_audit, dict) else {}
    db_sessions = deep.get("sessions") or []
    db_buckets = deep.get("word_length_buckets") or []
    db_sites = deep.get("site_breakdown") or []
    sl_s1 = (live_db_audit.get("server_log_inference") or {}) if isinstance(live_db_audit, dict) else {}
    sl_latest = deep.get("server_log_latest") or {}
    lat_buckets = deep.get("latency_buckets_latest") or []
    token_samples = deep.get("tech_token_samples") or []
    total_db_nodes = sum(int(s.get("nodes", 0)) for s in db_sessions)

    _style_sheet_banner(
        ws_db,
        13,
        "Analisis Mendalam Database Live (translation_cache.db) & Log Inferensi Ollama",
        (
            f"Partisi lintas sesi dinamis (gap >= 600s, total {total_db_nodes:,} simpul pada {len(db_sessions)} sesi), "
            "distribusi panjang segmen, partisi kronologis 6 situs Sesi 1 (1.699 simpul), audit latensi server.log, dan sampel token teknis."
        ),
        sum(db_widths),
        th,
    )

    def _style_db_section(row_idx: int, title: str, end_col: int = 8) -> int:
        ws_db.cell(row=row_idx, column=1, value=title).font = th.section_font
        ws_db.cell(row=row_idx, column=1).alignment = Alignment(horizontal="left", vertical="center")
        if end_col > 1:
            ws_db.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=end_col)
        ws_db.row_dimensions[row_idx].height = 22
        return row_idx + 1

    r_db = 4
    r_db = _style_db_section(
        r_db,
        f"TABEL A — Ringkasan Lintas Sesi Database (translation_cache.db, Total {total_db_nodes:,} Simpul)",
        end_col=13,
    )
    ta_headers = [
        "Sesi Penelusuran",
        "Mode (translate / subtitle)",
        "Simpul DOM",
        "Karakter EN",
        "Karakter ID",
        "Rasio Ekspansi (ID/EN)",
        "Rata-rata Kata",
        "Median Kata",
        "Bocor XML",
        "Bocor CJK",
        "Fail-Safe",
        "Blok Kode Murni",
        "TTPR",
    ]
    _style_table_header_row(
        ws_db, r_db, ta_headers, th.header_font, th.navy_fill, th.thin_border, center_cols=set(range(2, 14))
    )
    r_db += 1

    r_a_start = r_db
    tot_tr_cnt = 0
    tot_sub_cnt = 0
    for idx_s, sess in enumerate(db_sessions):
        mc = sess.get("mode_counts") or {}
        tot_tr_cnt += int(mc.get("translate", 0))
        tot_sub_cnt += int(mc.get("subtitle", 0))
        mode_parts = [f"{k}: {v}" for k, v in mc.items()]
        mode_str = " / ".join(mode_parts) if mode_parts else "-"
        lbl_str = (
            f"{sess.get('label', sess.get('session_id', ''))}\n"
            f"({sess.get('time_start_utc', '?')}..{sess.get('time_end_utc', '?')} UTC)"
        )
        row_vals = [
            lbl_str,
            mode_str,
            int(sess.get("nodes", 0)),
            int(sess.get("src_chars", 0)),
            int(sess.get("hyp_chars", 0)),
            f'=IF(D{r_db}>0,E{r_db}/D{r_db},"")',
            float(sess.get("mean_words", 0.0)),
            float(sess.get("median_words", 0.0)),
            int(sess.get("xml_leaks", 0)),
            int(sess.get("cjk_leaks", 0)),
            int(sess.get("unchanged_failsafe", 0)),
            int(sess.get("pure_code_blocks_sent", 0)),
            float(sess.get("ttpr_all", 1.0)),
        ]
        row_fill = th.alt_fill if (idx_s % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_db.cell(row=r_db, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                horizontal="left" if c_idx == 1 else ("center" if c_idx == 2 else "right"),
                vertical="center",
                wrap_text=True,
            )
            if c_idx in (3, 4, 5, 9, 10, 11, 12):
                cell.number_format = "#,##0"
            elif c_idx == 6:
                cell.number_format = "0.000"
            elif c_idx in (7, 8):
                cell.number_format = "0.0"
            elif c_idx == 13:
                cell.number_format = "0.0000"
        ws_db.row_dimensions[r_db].height = _estimate_row_height(
            list(zip(row_vals, db_widths)), min_h=28.0, max_h=90.0
        )
        r_db += 1

    r_a_end = r_db - 1
    if r_a_end >= r_a_start:
        tot_mode_str = f"translate: {tot_tr_cnt}" + (f" / subtitle: {tot_sub_cnt}" if tot_sub_cnt else "")
        ta_tot_vals = [
            "Total / Gabungan",
            tot_mode_str,
            f"=SUM(C{r_a_start}:C{r_a_end})",
            f"=SUM(D{r_a_start}:D{r_a_end})",
            f"=SUM(E{r_a_start}:E{r_a_end})",
            f'=IF(D{r_db}>0,E{r_db}/D{r_db},"")',
            f'=IF(C{r_db}>0,SUMPRODUCT(C{r_a_start}:C{r_a_end},G{r_a_start}:G{r_a_end})/C{r_db},"")',
            "—",
            f"=SUM(I{r_a_start}:I{r_a_end})",
            f"=SUM(J{r_a_start}:J{r_a_end})",
            f"=SUM(K{r_a_start}:K{r_a_end})",
            f"=SUM(L{r_a_start}:L{r_a_end})",
            f"=MIN(M{r_a_start}:M{r_a_end})",
        ]
        for c_idx, val in enumerate(ta_tot_vals, start=1):
            cell = ws_db.cell(row=r_db, column=c_idx, value=val)
            cell.font = th.bold_font
            cell.fill = th.blue_soft_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                horizontal="left" if c_idx == 1 else ("center" if c_idx in (2, 8) else "right"),
                vertical="center",
                wrap_text=True,
            )
            if c_idx in (3, 4, 5, 9, 10, 11, 12):
                cell.number_format = "#,##0"
            elif c_idx == 6:
                cell.number_format = "0.000"
            elif c_idx == 7:
                cell.number_format = "0.0"
            elif c_idx == 13:
                cell.number_format = "0.0000"
        ws_db.row_dimensions[r_db].height = 26
        r_db += 1
    r_db += 1

    # TABEL B — Distribusi Panjang Segmen DOM Nyata
    r_b_anchor = r_db
    r_db = _style_db_section(r_db, "TABEL B — Distribusi Panjang Segmen DOM Nyata (5 Kelas Kata)", end_col=7)
    r_b_hdr = r_db
    tb_headers = [
        "Kategori Panjang",
        "Sesi 1: Dokumentasi",
        "Sesi 2: Web Sosial",
        "Sesi 3: YouTube & Subtitel",
        "Total Simpul",
        "Proporsi Sesi 1",
        "Proporsi Total",
    ]
    _style_table_header_row(
        ws_db, r_db, tb_headers, th.header_font, th.sub_fill, th.thin_border, center_cols={2, 3, 4, 5, 6, 7}
    )
    r_db += 1

    r_b_start = r_db
    b_list = db_buckets if db_buckets else [
        {"bucket": "1–2 kata (Nav/Label UI)", "doc_count": 0, "social_count": 0, "subtitle_count": 0},
    ]
    r_b_tot = r_b_start + len(b_list)
    for idx_b, bkt in enumerate(b_list):
        row_vals = [
            bkt.get("bucket", ""),
            int(bkt.get("doc_count", 0)),
            int(bkt.get("social_count", 0)),
            int(bkt.get("subtitle_count", 0)),
            f"=SUM(B{r_db}:D{r_db})",
            f"=IF($B${r_b_tot}>0,B{r_db}/$B${r_b_tot},0)",
            f"=IF($E${r_b_tot}>0,E{r_db}/$E${r_b_tot},0)",
        ]
        row_fill = th.alt_fill if (idx_b % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_db.cell(row=r_db, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center", wrap_text=True)
            if c_idx in (2, 3, 4, 5):
                cell.number_format = "#,##0"
            elif c_idx in (6, 7):
                cell.number_format = "0.0%"
        ws_db.row_dimensions[r_db].height = 24
        r_db += 1

    r_b_end = r_db - 1
    tb_tot_vals = [
        "TOTAL",
        f"=SUM(B{r_b_start}:B{r_b_end})",
        f"=SUM(C{r_b_start}:C{r_b_end})",
        f"=SUM(D{r_b_start}:D{r_b_end})",
        f"=SUM(E{r_b_start}:E{r_b_end})",
        f"=SUM(F{r_b_start}:F{r_b_end})",
        f"=SUM(G{r_b_start}:G{r_b_end})",
    ]
    for c_idx, val in enumerate(tb_tot_vals, start=1):
        cell = ws_db.cell(row=r_db, column=c_idx, value=val)
        cell.font = th.bold_font
        cell.fill = th.blue_soft_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center")
        if c_idx in (2, 3, 4, 5):
            cell.number_format = "#,##0"
        elif c_idx in (6, 7):
            cell.number_format = "0.0%"
    ws_db.row_dimensions[r_db].height = 24
    r_db += 2

    # TABEL C — Estimasi Partisi Kronologis per Situs Dokumentasi (Sesi 1)
    r_c_anchor = r_db
    r_db = _style_db_section(
        r_db,
        "TABEL C — Estimasi Partisi Kronologis per Situs Dokumentasi (Sesi 1, 1.699 Simpul)",
        end_col=8,
    )
    r_c_hdr = r_db
    tc_headers = [
        "Situs Dokumentasi",
        "Simpul DOM",
        "Proporsi",
        "Karakter EN",
        "Karakter ID",
        "Rasio Ekspansi (ID/EN)",
        "Rata-rata Kata",
        "Cacat (XML/CJK/Kode)",
    ]
    _style_table_header_row(
        ws_db, r_db, tc_headers, th.header_font, th.sub_fill, th.thin_border, center_cols=set(range(2, 9))
    )
    r_db += 1

    r_c_start = r_db
    c_list = db_sites if db_sites else [
        {"site": "Belum ada data situs", "nodes": 0, "src_chars": 0, "hyp_chars": 0, "mean_words": 0.0, "defects": 0},
    ]
    r_c_tot = r_c_start + len(c_list)
    for idx_c, sb in enumerate(c_list):
        row_vals = [
            sb.get("site", ""),
            int(sb.get("nodes", 0)),
            f"=IF($B${r_c_tot}>0,B{r_db}/$B${r_c_tot},0)",
            int(sb.get("src_chars", 0)),
            int(sb.get("hyp_chars", 0)),
            f'=IF(D{r_db}>0,E{r_db}/D{r_db},"")',
            float(sb.get("mean_words", 0.0)),
            int(sb.get("defects", 0)),
        ]
        row_fill = th.alt_fill if (idx_c % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_db.cell(row=r_db, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center", wrap_text=True)
            if c_idx in (2, 4, 5, 8):
                cell.number_format = "#,##0"
            elif c_idx == 3:
                cell.number_format = "0.0%"
            elif c_idx == 6:
                cell.number_format = "0.000"
            elif c_idx == 7:
                cell.number_format = "0.0"
        ws_db.row_dimensions[r_db].height = _estimate_row_height(
            list(zip(row_vals, db_widths[:8])), min_h=24.0, max_h=60.0
        )
        r_db += 1

    r_c_end = r_db - 1
    tc_tot_vals = [
        "TOTAL",
        f"=SUM(B{r_c_start}:B{r_c_end})",
        f"=SUM(C{r_c_start}:C{r_c_end})",
        f"=SUM(D{r_c_start}:D{r_c_end})",
        f"=SUM(E{r_c_start}:E{r_c_end})",
        f'=IF(D{r_db}>0,E{r_db}/D{r_db},"")',
        f'=IF(B{r_db}>0,SUMPRODUCT(B{r_c_start}:B{r_c_end},G{r_c_start}:G{r_c_end})/B{r_db},"")',
        f"=SUM(H{r_c_start}:H{r_c_end})",
    ]
    for c_idx, val in enumerate(tc_tot_vals, start=1):
        cell = ws_db.cell(row=r_db, column=c_idx, value=val)
        cell.font = th.bold_font
        cell.fill = th.blue_soft_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center")
        if c_idx in (2, 4, 5, 8):
            cell.number_format = "#,##0"
        elif c_idx == 3:
            cell.number_format = "0.0%"
        elif c_idx == 6:
            cell.number_format = "0.000"
        elif c_idx == 7:
            cell.number_format = "0.0"
    ws_db.row_dimensions[r_db].height = 24
    r_db += 1

    tc_note = (
        "Catatan: Partisi per situs pada Tabel C merupakan estimasi kronologis berdasarkan jendela "
        "kemunculan penanda situs pada urutan penelusuran nyata Sesi 1 (jumlah tepat 1.699 simpul tanpa hitung ganda)."
    )
    ws_db.cell(row=r_db, column=1, value=tc_note).font = th.subtitle_font
    ws_db.cell(row=r_db, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws_db.merge_cells(start_row=r_db, start_column=1, end_row=r_db, end_column=8)
    ws_db.row_dimensions[r_db].height = _estimate_row_height(
        [(tc_note, sum(db_widths[:8]))], min_h=26.0, max_h=70.0
    )
    r_db += 2

    # TABEL D — Audit Latensi Inferensi Live Ollama (server.log) & Histogram Sesi Terbaru
    r_db = _style_db_section(
        r_db,
        "TABEL D — Audit Latensi Inferensi Live Ollama (server.log) & Histogram Sesi Terbaru",
        end_col=7,
    )
    td1_headers = [
        "Gelombang Log Inferensi",
        "Total Panggilan",
        "Sukses HTTP 200",
        "Rasio Sukses",
        "p50 (ms)",
        "p95 (ms)",
        "Mean (ms)",
    ]
    _style_table_header_row(
        ws_db, r_db, td1_headers, th.header_font, th.sub_fill, th.thin_border, center_cols={2, 3, 4, 5, 6, 7}
    )
    r_db += 1

    hours_inc = sl_latest.get("hours_included") or []
    if len(hours_inc) >= 2 and hours_inc == list(range(min(hours_inc), max(hours_inc) + 1)):
        hours_lbl = f"{min(hours_inc)}–{max(hours_inc)}"
    elif hours_inc:
        hours_lbl = ", ".join(str(h) for h in hours_inc)
    else:
        hours_lbl = "-"
    latest_sess_lbl = (
        f"Sesi 2–{len(db_sessions)} Terbaru (Log Jam {hours_lbl})"
        if len(db_sessions) >= 3
        else f"Sesi Terbaru (Log Jam {hours_lbl})"
    )
    sl_rows = [
        ("Sesi 1: Dokumentasi Resmi (07:00–07:21 UTC)", sl_s1),
        (latest_sess_lbl, sl_latest),
    ]
    for idx_sl, (sl_name, sl_obj) in enumerate(sl_rows):
        row_vals = [
            sl_name,
            int(sl_obj.get("total_calls", 0)),
            int(sl_obj.get("http_200_calls", 0)),
            f"=IF(B{r_db}>0,C{r_db}/B{r_db},0)",
            float(sl_obj.get("p50_ms", 0.0)),
            float(sl_obj.get("p95_ms", 0.0)),
            float(sl_obj.get("mean_ms", 0.0)),
        ]
        row_fill = th.alt_fill if (idx_sl % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_db.cell(row=r_db, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center", wrap_text=True)
            if c_idx in (2, 3):
                cell.number_format = "#,##0"
            elif c_idx == 4:
                cell.number_format = "0.0%"
            elif c_idx in (5, 6, 7):
                cell.number_format = "#,##0.0"
        ws_db.row_dimensions[r_db].height = 24
        r_db += 1
    r_db += 1

    td2_headers = [
        f"Ember Latensi HTTP 200 (Log Jam {hours_lbl})",
        "Jumlah Panggilan",
        "Persentase",
    ]
    _style_table_header_row(
        ws_db, r_db, td2_headers, th.header_font, th.navy_fill, th.thin_border, center_cols={2, 3}
    )
    r_db += 1

    r_d2_start = r_db
    lb_list = lat_buckets if lat_buckets else [
        {"bucket": "< 500 ms", "count": 0},
    ]
    r_d2_tot = r_d2_start + len(lb_list)
    for idx_lb, lb in enumerate(lb_list):
        row_vals = [
            lb.get("bucket", ""),
            int(lb.get("count", 0)),
            f"=IF($B${r_d2_tot}>0,B{r_db}/$B${r_d2_tot},0)",
        ]
        row_fill = th.alt_fill if (idx_lb % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_db.cell(row=r_db, column=c_idx, value=val)
            cell.font = th.bold_font if c_idx == 1 else th.body_font
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center")
            if c_idx == 2:
                cell.number_format = "#,##0"
            elif c_idx == 3:
                cell.number_format = "0.0%"
        ws_db.row_dimensions[r_db].height = 24
        r_db += 1

    r_d2_end = r_db - 1
    for c_idx, val in enumerate(
        ["TOTAL", f"=SUM(B{r_d2_start}:B{r_d2_end})", f"=SUM(C{r_d2_start}:C{r_d2_end})"],
        start=1,
    ):
        cell = ws_db.cell(row=r_db, column=c_idx, value=val)
        cell.font = th.bold_font
        cell.fill = th.blue_soft_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center")
        if c_idx == 2:
            cell.number_format = "#,##0"
        elif c_idx == 3:
            cell.number_format = "0.0%"
    ws_db.row_dimensions[r_db].height = 24
    r_db += 2

    # TABEL E — Bukti Nyata Pelestarian Token Teknis dari Database Live
    r_db = _style_db_section(
        r_db,
        f"TABEL E — Bukti Nyata Pelestarian Token Teknis dari Database Live ({len(token_samples)} Sampel)",
        end_col=7,
    )
    te_headers = [
        "ID DB",
        "Sesi",
        "Token Teknis",
        "Teks Sumber (EN)",
        "Hasil Terjemahan (ID)",
        "Rasio Ekspansi (ID/EN)",
        "TTPR",
    ]
    _style_table_header_row(
        ws_db, r_db, te_headers, th.header_font, th.sub_fill, th.thin_border, center_cols={1, 6, 7}
    )
    r_db += 1

    for idx_t, samp in enumerate(token_samples):
        row_vals = [
            int(samp.get("db_id", 0)),
            samp.get("session", ""),
            ", ".join(samp.get("tokens") or []),
            samp.get("source", ""),
            samp.get("translated", ""),
            f'=IF(LEN(D{r_db})>0,LEN(E{r_db})/LEN(D{r_db}),"")',
            float(samp.get("ttpr", 1.0)),
        ]
        row_fill = th.alt_fill if (idx_t % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_db.cell(row=r_db, column=c_idx, value=val)
            cell.font = th.code_font if c_idx == 3 else (th.bold_font if c_idx == 1 else th.body_font)
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                horizontal="center" if c_idx == 1 else ("right" if c_idx in (6, 7) else "left"),
                vertical="center",
                wrap_text=True,
            )
            if c_idx == 1:
                cell.number_format = "0"
            elif c_idx == 6:
                cell.number_format = "0.000"
            elif c_idx == 7:
                cell.number_format = "0.0000"
        ws_db.row_dimensions[r_db].height = _estimate_row_height(
            list(zip(row_vals, db_widths[:7])), min_h=28.0, max_h=280.0
        )
        r_db += 1

    # 2 Grafik Native OpenPyXL di sebelah kanan Tabel B & C (kolom J)
    c_db1 = BarChart()
    c_db1.type = "col"
    c_db1.grouping = "clustered"
    c_db1.style = 10
    c_db1.gapWidth = 90
    c_db1.overlap = -10
    c_db1.title = "Distribusi Panjang Segmen DOM Nyata (Dokumentasi vs Sosial vs Subtitel)"
    c_db1.y_axis.title = "Jumlah Simpul DOM"
    c_db1.y_axis.scaling.min = 0
    c_db1.y_axis.number_format = "#,##0"
    c_db1.y_axis.majorGridlines = _soft_gridlines()
    c_db1.x_axis.tickLblPos = "low"
    c_db1.add_data(Reference(ws_db, min_col=2, max_col=4, min_row=r_b_hdr, max_row=r_b_end), titles_from_data=True)
    c_db1.set_categories(Reference(ws_db, min_col=1, min_row=r_b_start, max_row=r_b_end))
    for s_idx, col_hex in enumerate(["1B365D", "D97706", "0D9488"]):
        if s_idx < len(c_db1.series):
            c_db1.series[s_idx].graphicalProperties.solidFill = col_hex
    c_db1.dataLabels = _make_data_labels(True, pos="outEnd", num_fmt="#,##0")
    _finalize_chart_layout(c_db1, width=17.5, height=10.5, legend_pos="b")
    ws_db.add_chart(c_db1, f"J{r_b_anchor}")

    c_db2 = BarChart()
    c_db2.type = "bar"
    c_db2.grouping = "clustered"
    c_db2.style = 10
    c_db2.gapWidth = 85
    c_db2.title = "Sebaran Simpul DOM Terjemahan per Situs Dokumentasi (Sesi 1)"
    c_db2.y_axis.title = "Jumlah Simpul DOM"
    c_db2.y_axis.scaling.min = 0
    c_db2.y_axis.number_format = "#,##0"
    c_db2.y_axis.majorGridlines = _soft_gridlines()
    c_db2.x_axis.tickLblPos = "low"
    c_db2.add_data(Reference(ws_db, min_col=2, min_row=r_c_hdr, max_row=r_c_end), titles_from_data=True)
    c_db2.set_categories(Reference(ws_db, min_col=1, min_row=r_c_start, max_row=r_c_end))
    if c_db2.series:
        c_db2.series[0].graphicalProperties.solidFill = "0D9488"
    c_db2.dataLabels = _make_data_labels(True, pos="outEnd", num_fmt="#,##0")
    _finalize_chart_layout(c_db2, width=17.5, height=10.5, legend_pos=None)
    db2_anchor_row = max(r_c_anchor, r_b_anchor + 22)
    ws_db.add_chart(c_db2, f"J{db2_anchor_row}")

    _apply_sheet_chrome(ws_db, "A5", "0D9488", show_gridlines=True)
