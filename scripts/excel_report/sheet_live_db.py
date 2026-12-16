"""Sheet builder for Analisis_Database_Live."""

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
    s1_nodes = int(live_db_audit.get("total_cached_nodes", 0)) if isinstance(live_db_audit, dict) else 0
    s1_nodes_fmt = f"{s1_nodes:,}".replace(",", ".")

    _style_sheet_banner(
        ws_db,
        13,
        "Analisis Mendalam Database Live (translation_cache.db) & Log Inferensi Ollama",
        (
            f"Partisi lintas sesi dinamis (gap >= 600s, total {total_db_nodes:,} simpul pada {len(db_sessions)} sesi), "
            f"distribusi panjang segmen, partisi kronologis situs Sesi 1 ({s1_nodes_fmt} simpul), audit latensi server.log, dan sampel token teknis."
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
        f"TABEL C — Estimasi Partisi Kronologis per Situs Dokumentasi (Sesi 1, {s1_nodes_fmt} Simpul)",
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
        f"kemunculan penanda situs pada urutan penelusuran nyata Sesi 1 (jumlah tepat {s1_nodes_fmt} simpul tanpa hitung ganda)."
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
        p50_raw = sl_obj.get("p50_ms")
        p95_raw = sl_obj.get("p95_ms")
        mean_raw = sl_obj.get("mean_ms")
        row_vals = [
            sl_name,
            int(sl_obj.get("total_calls") or 0),
            int(sl_obj.get("http_200_calls") or 0),
            f"=IF(B{r_db}>0,C{r_db}/B{r_db},0)",
            float(p50_raw) if p50_raw is not None else 0.0,
            float(p95_raw) if p95_raw is not None else 0.0,
            float(mean_raw) if mean_raw is not None else 0.0,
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
