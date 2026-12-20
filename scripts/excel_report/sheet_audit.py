"""Sheet builder for Audit_Kerusakan_QA."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _estimate_row_height,
    _style_sheet_banner,
)


def build_audit_sheet(ctx: Any) -> None:
    """Create/refresh Audit_Kerusakan_QA."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    sheet_name = "Audit_Kerusakan_QA"
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]
    ws_audit = wb.create_sheet(title=sheet_name)
    n_cols = max(6, 2 + len(ctx.summaries) * 2)
    audit_widths: list[float] = [38.0]
    for c_idx in range(2, n_cols + 1):
        if c_idx <= 1 + len(ctx.summaries):
            audit_widths.append(24.0)
        elif c_idx == 2 + len(ctx.summaries):
            audit_widths.append(48.0)
        else:
            audit_widths.append(34.0)
    for c_idx, w in enumerate(audit_widths, start=1):
        ws_audit.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws_audit,
        n_cols,
        "Audit Perbandingan Kerusakan & Perlindungan QA (Data Riil Bab 3)",
        (
            f"Dihasilkan otomatis oleh scripts/compare_qa_defects.py (run #3 (vektor per-item N={ctx.total_items}), "
            "memisahkan segmen bersih, cacat nyata, dan pengaman fail-safe; Tabel 3 melaporkan rata-rata n=3 ulangan)."
        ),
        sum(audit_widths),
        th,
    )

    off_s = ctx.off_summary
    on_s = ctx.on_summary

    ws_audit["A4"] = f"BAGIAN A — Perbandingan Langsung: {off_s['label']} vs {on_s['label']}"
    ws_audit["A4"].font = th.section_font

    sec_a_direct_headers = [
        "Metrik / Kategori Cacat",
        off_s["label"],
        on_s["label"],
        f"Selisih ({on_s['label']} - {off_s['label']})",
        "Keterangan",
    ]
    for c_idx, text in enumerate(sec_a_direct_headers, start=1):
        cell = ws_audit.cell(row=5, column=c_idx, value=text)
        cell.font = th.header_font
        cell.fill = th.navy_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            horizontal="center" if c_idx in (2, 3, 4) else "left",
            vertical="center",
            wrap_text=True,
        )
    ws_audit.row_dimensions[5].height = 26

    other_off_cnt = sum(
        off_s["category_counts"][k]
        for k, _ in ctx.defect_categories
        if k not in ("xml_entity_or_tag_leak", "tech_token_corrupted")
    )
    other_on_cnt = sum(
        on_s["category_counts"][k]
        for k, _ in ctx.defect_categories
        if k not in ("xml_entity_or_tag_leak", "tech_token_corrupted")
    )

    clean_diff = on_s["clean_translated_intact_count"] - off_s["clean_translated_intact_count"]
    clean_pct_diff = on_s["clean_translated_intact_pct"] - off_s["clean_translated_intact_pct"]
    defect_diff = on_s["defective_items_count"] - off_s["defective_items_count"]
    defect_pct_diff = on_s["defective_items_pct"] - off_s["defective_items_pct"]
    xml_orig_diff = on_s["xml_protocol_only_defect_count"] - off_s["xml_protocol_only_defect_count"]
    xml_orig_pct_diff = on_s["xml_protocol_only_defect_pct"] - off_s["xml_protocol_only_defect_pct"]
    llm_orig_diff = on_s["pure_llm_generative_defect_count"] - off_s["pure_llm_generative_defect_count"]
    llm_orig_pct_diff = on_s["pure_llm_generative_defect_pct"] - off_s["pure_llm_generative_defect_pct"]
    failsafe_diff = on_s["failsafe_reverted_count"] - off_s["failsafe_reverted_count"]
    failsafe_pct_diff = on_s["failsafe_reverted_pct"] - off_s["failsafe_reverted_pct"]
    fb_diff = on_s["fallback_calls"] - off_s["fallback_calls"]
    fb_pct_diff = on_s["fallback_rate"] - off_s["fallback_rate"]

    xml_note_parts = [
        f"{s['label']}: {', '.join(s['category_item_ids']['xml_entity_or_tag_leak'])}"
        for s in (off_s, on_s)
        if s["category_item_ids"]["xml_entity_or_tag_leak"]
    ]
    tok_note_parts = [
        f"{s['label']}: {', '.join(s['category_item_ids']['tech_token_corrupted'])}"
        for s in (off_s, on_s)
        if s["category_item_ids"]["tech_token_corrupted"]
    ]
    xml_orig_note_parts = [
        f"{s['label']}: {', '.join(s['xml_protocol_defect_ids'])}"
        for s in (off_s, on_s)
        if s["xml_protocol_defect_ids"]
    ]
    llm_orig_note_parts = [
        f"{s['label']}: {', '.join(s['pure_llm_generative_defect_ids'])}"
        for s in (off_s, on_s)
        if s["pure_llm_generative_defect_ids"]
    ]

    def _exact_mcnemar_two_sided(b: int, c: int) -> float:
        import math

        n = b + c
        if n == 0:
            return 1.0
        k = min(b, c)
        tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
        return min(1.0, 2.0 * tail)

    s2_stats = getattr(ctx, "sinta2_stats", None)
    mc_def = None
    qa_audit_s2 = None
    if isinstance(s2_stats, dict):
        s1_pair = (s2_stats.get("paired_significance_tests") or {}).get("s1_b_vs_s1_a") or {}
        mc_def = s1_pair.get("mcnemar_defect_free_run1")
        qa_audit_s2 = s1_pair.get("qa_defect_audit_run1")

    if isinstance(mc_def, dict) and isinstance(mc_def.get("contingency"), dict):
        b_disc = int(mc_def["contingency"].get("a_true_b_false", 0))
        c_disc = int(mc_def["contingency"].get("a_false_b_true", 0))
        mc_p = float(mc_def.get("p_value_exact_two_sided", _exact_mcnemar_two_sided(b_disc, c_disc)))
    else:
        off_items = off_s.get("items_by_id") or {}
        on_items = on_s.get("items_by_id") or {}
        shared_ids = set(off_items) & set(on_items)
        b_disc = sum(
            1 for i in shared_ids
            if not on_items[i].get("is_defective", False) and off_items[i].get("is_defective", False)
        )
        c_disc = sum(
            1 for i in shared_ids
            if on_items[i].get("is_defective", False) and not off_items[i].get("is_defective", False)
        )
        mc_p = _exact_mcnemar_two_sided(b_disc, c_disc)

    off_def_cnt = int(off_s.get("defective_items_count", 0))
    elim_cnt = (
        int(qa_audit_s2.get("defects_eliminated_count", b_disc))
        if isinstance(qa_audit_s2, dict)
        else b_disc
    )
    elim_pct = (
        float(qa_audit_s2.get("defects_eliminated_pct", (elim_cnt / off_def_cnt * 100.0) if off_def_cnt > 0 else 0.0))
        if isinstance(qa_audit_s2, dict)
        else ((elim_cnt / off_def_cnt * 100.0) if off_def_cnt > 0 else 0.0)
    )
    mc_p_str = f"{mc_p:.2e}" if mc_p < 1e-4 else f"{mc_p:.4f}"

    r = 6
    direct_rows: list[tuple[str, Any, Any, Any, str, str | None, str | None]] = [
        ("Total Segmen Evaluasi", off_s["total_items"], on_s["total_items"], "__DIFF_FORMULA__", "Jumlah segmen dokumentasi resmi (eval.jsonl)", "0", "total"),
        ("Segmen Bersih & Utuh (Terterjemah, 0 Cacat)", f"{off_s['clean_translated_intact_count']} ({off_s['clean_translated_intact_pct']:.2f}%)", f"{on_s['clean_translated_intact_count']} ({on_s['clean_translated_intact_pct']:.2f}%)", f"{clean_diff:+d} ({clean_pct_diff:+.2f}%)", "Berhasil diterjemahkan ke ID dengan 0 cacat dan 0 fail-safe", None, "clean"),
        ("Segmen Rusak (>= 1 Cacat Nyata)", f"{off_s['defective_items_count']} ({off_s['defective_items_pct']:.2f}%)", f"{on_s['defective_items_count']} ({on_s['defective_items_pct']:.2f}%)", f"{defect_diff:+d} ({defect_pct_diff:+.2f}%)", "Gabungan unik segmen cacat protokol XML maupun generatif murni LLM", None, "defect"),
        ("Uji Exact McNemar (Bebas Cacat, 2-sisi)", f"b = {b_disc}, c = {c_disc}", f"p = {mc_p_str}", f"{elim_cnt}/{off_def_cnt} ({elim_pct:.1f}%)" if off_def_cnt > 0 else "0/0", f"Eliminasi {elim_cnt}/{off_def_cnt} ({elim_pct:.1f}%) cacat; exact binomial McNemar berpasangan", None, "mcnemar"),
        ("Asal Cacat: Protokol Isolasi XML", f"{off_s['xml_protocol_only_defect_count']} ({off_s['xml_protocol_only_defect_pct']:.2f}%)", f"{on_s['xml_protocol_only_defect_count']} ({on_s['xml_protocol_only_defect_pct']:.2f}%)", f"{xml_orig_diff:+d} ({xml_orig_pct_diff:+.2f}%)", "; ".join(xml_orig_note_parts) if xml_orig_note_parts else "0 kasus", None, "cat_xml"),
        ("Asal Cacat: Generatif Murni LLM", f"{off_s['pure_llm_generative_defect_count']} ({off_s['pure_llm_generative_defect_pct']:.2f}%)", f"{on_s['pure_llm_generative_defect_count']} ({on_s['pure_llm_generative_defect_pct']:.2f}%)", f"{llm_orig_diff:+d} ({llm_orig_pct_diff:+.2f}%)", "; ".join(llm_orig_note_parts) if llm_orig_note_parts else "0 kasus", None, "cat_tok"),
        ("Segmen Fail-Safe Akhir (Ditolak QA -> Teks Asli)", f"{off_s['failsafe_reverted_count']} ({off_s['failsafe_reverted_pct']:.2f}%)", f"{on_s['failsafe_reverted_count']} ({on_s['failsafe_reverted_pct']:.2f}%)", f"{failsafe_diff:+d} ({failsafe_pct_diff:+.2f}%)", "Ditahan oleh QA dan dikembalikan ke teks sumber agar sintaks kode tetap aman", None, "failsafe"),
        ("Token Teknis Rusak / Hilang", off_s["broken_tech_tokens_count"], on_s["broken_tech_tokens_count"], "__DIFF_FORMULA__", f"Dari total {on_s['total_source_tech_tokens']} token teknis di korpus", "0", "broken_tok"),
        ("Cacat: Bocor Entitas XML / Tag <item>", off_s["category_counts"]["xml_entity_or_tag_leak"], on_s["category_counts"]["xml_entity_or_tag_leak"], "__DIFF_FORMULA__", "; ".join(xml_note_parts) if xml_note_parts else "0 kasus", "0", "cat_xml"),
        ("Cacat: Token Teknis Rusak / Hilang", off_s["category_counts"]["tech_token_corrupted"], on_s["category_counts"]["tech_token_corrupted"], "__DIFF_FORMULA__", "; ".join(tok_note_parts) if tok_note_parts else "0 kasus", "0", "cat_tok"),
        ("Cacat Lainnya (Drift Spasi, Prompt Leak, CJK, Kosong, Gagal Diam-Diam)", other_off_cnt, other_on_cnt, "__DIFF_FORMULA__", "0 kasus pada kedua konfigurasi" if (other_off_cnt == 0 and other_on_cnt == 0) else "Gabungan 5 kategori cacat lainnya", "0", "cat_other"),
        ("Mean chrF (0–100)", round(off_s["mean_chrf"], 2), round(on_s["mean_chrf"], 2), "__DIFF_FORMULA__", "Kesamaan karakter terhadap referensi emas", "0.00", "metric"),
        ("Mean Token F1 (0–100)", round(off_s["mean_token_f1"], 2), round(on_s["mean_token_f1"], 2), "__DIFF_FORMULA__", "Kesamaan kata terhadap referensi emas", "0.00", "metric"),
        (f"TTPR Semua {ctx.total_items} (0–1)", round(off_s["mean_technical_preservation"], 4), round(on_s["mean_technical_preservation"], 4), "__DIFF_FORMULA__", "Rata-rata rasio pelestarian token seluruh segmen", "0.0000", "metric"),
        (f"TTPR {ctx.tok_items} Bertoken (0–1)", round(off_s["mean_technical_preservation_with_tokens"], 4), round(on_s["mean_technical_preservation_with_tokens"], 4), "__DIFF_FORMULA__", "Rata-rata rasio pelestarian khusus segmen bertoken teknis", "0.0000", "metric"),
        ("Penolakan Awal / Batch Fallback Calls", f"{off_s['fallback_calls']} ({off_s['fallback_rate']:.2f}%)", f"{on_s['fallback_calls']} ({on_s['fallback_rate']:.2f}%)", f"{fb_diff:+d} ({fb_pct_diff:+.2f}%)", "Panggilan fallback satu-per-satu + masking {{CODE_n}}", None, "fallback"),
        ("VRAM size_vram (MB)", round(float(off_s["gpu_vram_mb"]), 1) if off_s["gpu_vram_mb"] is not None else None, round(float(on_s["gpu_vram_mb"]), 1) if on_s["gpu_vram_mb"] is not None else None, "__DIFF_FORMULA__", "Alokasi VRAM GPU lokal", "0.0", "metric"),
        ("GPU (%)", int(off_s.get("gpu_percent", 0)), int(on_s.get("gpu_percent", 0)), "__DIFF_FORMULA__", "Persentase layer model di GPU", "0", "metric"),
        ("Peak Hardware VRAM nv-smi (MB)", round(float(off_s["nvidia_vram_peak_mb"]), 1) if off_s.get("nvidia_vram_peak_mb") is not None else None, round(float(on_s["nvidia_vram_peak_mb"]), 1) if on_s.get("nvidia_vram_peak_mb") is not None else None, "__DIFF_FORMULA__", "Puncak total VRAM GPU perangkat keras selama inferensi", "0.0", "metric"),
        ("Delta Model VRAM nv-smi (MB)", round(float(off_s["nvidia_vram_delta_peak_mb"]), 1) if off_s.get("nvidia_vram_delta_peak_mb") is not None else None, round(float(on_s["nvidia_vram_delta_peak_mb"]), 1) if on_s.get("nvidia_vram_delta_peak_mb") is not None else None, "__DIFF_FORMULA__", "Kenaikan VRAM puncak terhadap kondisi idle sebelum model dimuat", "0.0", "metric"),
        ("Util Peak (% Total VRAM)", round(float(off_s["gpu_vram_util_peak_pct"]), 1) if off_s.get("gpu_vram_util_peak_pct") is not None else None, round(float(on_s["gpu_vram_util_peak_pct"]), 1) if on_s.get("gpu_vram_util_peak_pct") is not None else None, "__DIFF_FORMULA__", "Persentase puncak pemakaian terhadap kapasitas total VRAM GPU", "0.0", "metric"),
    ]

    for idx_row, (metric_name, off_v, on_v, diff_v, note, num_fmt, kind) in enumerate(direct_rows):
        if diff_v == "__DIFF_FORMULA__":
            diff_v = f'=IF(AND(ISNUMBER(C{r}),ISNUMBER(B{r})),C{r}-B{r},"")'
        row_fill = th.alt_fill if (idx_row % 2 == 0) else th.white_fill
        c1 = ws_audit.cell(row=r, column=1, value=metric_name)
        c1.font = th.bold_font if kind in ("clean", "defect", "failsafe", "broken_tok") else th.body_font
        c1.fill = row_fill
        c1.border = th.thin_border
        c1.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

        for col_i, val in ((2, off_v), (3, on_v), (4, diff_v)):
            cell = ws_audit.cell(row=r, column=col_i, value=val)
            cell.font = th.bold_font if (kind in ("clean", "defect", "failsafe", "broken_tok") or col_i == 4) else th.body_font
            cell.fill = th.blue_soft_fill if col_i == 4 else row_fill
            if kind == "clean" and col_i == 3 and on_s["clean_translated_intact_count"] > off_s["clean_translated_intact_count"] and on_s["xml_protocol_only_defect_count"] == 0:
                cell.fill = th.green_soft_fill
            elif kind == "defect":
                if col_i == 2 and off_s["defective_items_count"] > 0:
                    cell.fill = th.red_soft_fill
                elif col_i == 3:
                    cell.fill = th.green_soft_fill if on_s["defective_items_count"] == 0 else th.amber_soft_fill
            elif kind == "mcnemar" and col_i == 3 and mc_p < 0.001:
                cell.fill = th.green_soft_fill
            elif kind in ("broken_tok", "cat_xml", "cat_tok"):
                if col_i == 2 and isinstance(val, int) and val > 0:
                    cell.fill = th.red_soft_fill
                elif col_i == 3 and val == 0:
                    cell.fill = th.green_soft_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if num_fmt and (isinstance(val, (int, float)) or (isinstance(val, str) and val.startswith("="))):
                if num_fmt == "0" and col_i == 4:
                    cell.number_format = "+0;-0;0"
                elif num_fmt in ("0.00", "0.0000", "0.0") and col_i == 4:
                    cell.number_format = f"+{num_fmt};-{num_fmt};{num_fmt}"
                else:
                    cell.number_format = num_fmt

        c5 = ws_audit.cell(row=r, column=5, value=note)
        c5.font = th.body_font
        c5.fill = row_fill
        c5.border = th.thin_border
        c5.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws_audit.row_dimensions[r].height = _estimate_row_height(
            list(zip([metric_name, off_v, on_v, diff_v, note], audit_widths[:5])),
            min_h=24.0,
            max_h=120.0,
        )
        r += 1

    r += 1
    ws_audit.cell(
        row=r,
        column=1,
        value="BAGIAN B — Progres Lengkap Semua Konfigurasi (" + " vs ".join(s["label"] for s in ctx.summaries) + ")",
    ).font = th.section_font
    r += 1

    sec_b_summary_headers = ["Metrik / Kategori Cacat", *[s["label"] for s in ctx.summaries], "Keterangan"]
    for c_idx, text in enumerate(sec_b_summary_headers, start=1):
        cell = ws_audit.cell(row=r, column=c_idx, value=text)
        cell.font = th.header_font
        cell.fill = th.navy_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            horizontal="center" if 2 <= c_idx <= 1 + len(ctx.summaries) else "left",
            vertical="center",
            wrap_text=True,
        )
    ws_audit.row_dimensions[r].height = 26
    r += 1

    xml_origin_notes = [
        f"{s['label']}: {', '.join(s['xml_protocol_defect_ids'])}"
        for s in ctx.summaries
        if s["xml_protocol_defect_ids"]
    ]
    llm_origin_notes = [
        f"{s['label']}: {', '.join(s['pure_llm_generative_defect_ids'])}"
        for s in ctx.summaries
        if s["pure_llm_generative_defect_ids"]
    ]

    sec_a_rows: list[tuple[str, list[Any], str, str | None]] = [
        ("Total Segmen Evaluasi", [s["total_items"] for s in ctx.summaries], "Jumlah segmen dokumentasi resmi (eval.jsonl)", "0"),
        ("Segmen Bersih & Utuh (Terterjemah, 0 Cacat)", [f"{s['clean_translated_intact_count']} ({s['clean_translated_intact_pct']:.2f}%)" for s in ctx.summaries], "Berhasil diterjemahkan ke ID dengan 0 cacat dan 0 fail-safe", None),
        ("Segmen Rusak (>= 1 Cacat Nyata)", [f"{s['defective_items_count']} ({s['defective_items_pct']:.2f}%)" for s in ctx.summaries], "Gabungan unik segmen cacat protokol XML maupun generatif murni LLM", None),
        ("Asal Cacat — Protokol Isolasi XML", [f"{s['xml_protocol_only_defect_count']} ({s['xml_protocol_only_defect_pct']:.2f}%)" for s in ctx.summaries], "; ".join(xml_origin_notes) if xml_origin_notes else "0 kasus di seluruh konfigurasi", None),
        ("Asal Cacat — Generatif Murni LLM", [f"{s['pure_llm_generative_defect_count']} ({s['pure_llm_generative_defect_pct']:.2f}%)" for s in ctx.summaries], "; ".join(llm_origin_notes) if llm_origin_notes else "0 kasus di seluruh konfigurasi", None),
        ("Segmen Fail-Safe Akhir (Ditolak QA -> Teks Asli)", [f"{s['failsafe_reverted_count']} ({s['failsafe_reverted_pct']:.2f}%)" for s in ctx.summaries], "Ditahan oleh QA dan dikembalikan ke teks sumber agar sintaks kode tetap aman", None),
        ("Total Token Teknis di Korpus", [s["total_source_tech_tokens"] for s in ctx.summaries], "Total URL, inline backtick, CLI flag, placeholder, camelCase, snake_case", "0"),
        ("Token Teknis Rusak / Drift", [s["broken_tech_tokens_count"] for s in ctx.summaries], "Jumlah instance token teknis sumber yang tidak cocok persis di keluaran", "0"),
        ("Mean chrF (0–100)", [round(s["mean_chrf"], 2) for s in ctx.summaries], "Kesamaan karakter terhadap referensi emas", "0.00"),
        ("Mean Token F1 (0–100)", [round(s["mean_token_f1"], 2) for s in ctx.summaries], "Kesamaan kata terhadap referensi emas", "0.00"),
        (f"TTPR Semua {ctx.total_items} (0–1)", [round(s["mean_technical_preservation"], 4) for s in ctx.summaries], "Rata-rata rasio pelestarian token seluruh segmen", "0.0000"),
        (f"TTPR {ctx.tok_items} Bertoken (0–1)", [round(s["mean_technical_preservation_with_tokens"], 4) for s in ctx.summaries], "Rata-rata rasio pelestarian khusus segmen bertoken teknis", "0.0000"),
        ("Penolakan Awal / Batch Fallback Calls", [f"{s['fallback_calls']} ({s['fallback_rate']:.2f}%)" for s in ctx.summaries], "Jumlah panggilan fallback satu-per-satu (+ masking {{CODE_n}})", None),
        ("VRAM size_vram (MB)", [round(float(s["gpu_vram_mb"]), 1) if s["gpu_vram_mb"] is not None else "N/A" for s in ctx.summaries], "Alokasi VRAM GPU lokal", None),
    ]
    for cat_key, cat_label in ctx.defect_categories:
        vals = []
        ids_note_parts = []
        for s in ctx.summaries:
            cnt = s["category_counts"][cat_key]
            vals.append(cnt)
            if s["category_item_ids"][cat_key]:
                ids_note_parts.append(f"{s['label']}: {', '.join(s['category_item_ids'][cat_key])}")
        note = "; ".join(ids_note_parts) if ids_note_parts else "0 kasus di seluruh konfigurasi"
        sec_a_rows.append((f"Rincian Cacat — {cat_label}", vals, note, "0"))

    for idx_row, (metric_name, vals, note, num_fmt) in enumerate(sec_a_rows):
        row_fill = th.alt_fill if (idx_row % 2 == 0) else th.white_fill
        c1 = ws_audit.cell(row=r, column=1, value=metric_name)
        c1.font = th.bold_font if idx_row < 8 else th.body_font
        c1.fill = row_fill
        c1.border = th.thin_border
        c1.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

        for s_idx, val in enumerate(vals):
            cell = ws_audit.cell(row=r, column=2 + s_idx, value=val)
            cell.font = th.bold_font if idx_row in (1, 2, 5, 7) else th.body_font
            cell.fill = row_fill
            if idx_row == 2 and isinstance(val, str) and not val.startswith("0 "):
                cell.fill = th.red_soft_fill if s_idx == 0 else th.amber_soft_fill
            elif idx_row == 1 and isinstance(val, str) and (
                val.startswith(f"{ctx.total_items} ")
                or (
                    s_idx == 1
                    and on_s["clean_translated_intact_count"] > off_s["clean_translated_intact_count"]
                    and on_s["xml_protocol_only_defect_count"] == 0
                )
            ):
                cell.fill = th.green_soft_fill
            elif idx_row == 5 and isinstance(val, str) and not val.startswith("0 "):
                cell.fill = th.amber_soft_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if num_fmt and isinstance(val, (int, float)):
                cell.number_format = num_fmt

        c_note = ws_audit.cell(row=r, column=2 + len(ctx.summaries), value=note)
        c_note.font = th.body_font
        c_note.fill = row_fill
        c_note.border = th.thin_border
        c_note.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        row_b_vals = [metric_name, *vals, note]
        ws_audit.row_dimensions[r].height = _estimate_row_height(
            list(zip(row_b_vals, audit_widths[: len(row_b_vals)])),
            min_h=24.0,
            max_h=120.0,
        )
        r += 1

    overlap_ids = sorted(
        {item_id for s in ctx.summaries for item_id in s.get("xml_overlap_tech_ids", [])}
    )
    if overlap_ids:
        note_txt = (
            f"Catatan tumpang tindih kategori: {', '.join(overlap_ids)} memicu bocor entitas XML sekaligus "
            "token teknis rusak akibat nonaktifnya selective unescaping, sehingga jumlah kejadian per kategori "
            "dapat melampaui jumlah segmen rusak unik."
        )
        note_cell = ws_audit.cell(row=r, column=1, value=note_txt)
        note_cell.font = th.subtitle_font
        note_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws_audit.merge_cells(
            start_row=r, start_column=1, end_row=r, end_column=2 + len(ctx.summaries)
        )
        ws_audit.row_dimensions[r].height = _estimate_row_height(
            [(note_txt, sum(audit_widths[: 2 + len(ctx.summaries)]))], min_h=26.0, max_h=90.0
        )
        r += 1

    r += 1
    ws_audit.cell(
        row=r,
        column=1,
        value="BAGIAN C — Bukti Kasus Nyata per Segmen Bermasalah / Fail-Safe (Before vs After)",
    ).font = th.section_font
    r += 1

    sec_b_headers = ["ID", "Teks Sumber (EN)"]
    for s in ctx.summaries:
        sec_b_headers.append(f"Status ({s['label']})")
        sec_b_headers.append(f"Keluaran ({s['label']})")
    for c_idx, text in enumerate(sec_b_headers, start=1):
        cell = ws_audit.cell(row=r, column=c_idx, value=text)
        cell.font = th.header_font
        cell.fill = th.navy_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            horizontal="center" if c_idx == 1 else "left",
            vertical="center",
            wrap_text=True,
        )
    ws_audit.row_dimensions[r].height = 28
    r += 1

    if not ctx.affected:
        c = ws_audit.cell(row=r, column=1, value="Tidak ada segmen cacat atau fail-safe.")
        c.font = th.body_font
    else:
        for idx_case, case in enumerate(ctx.affected):
            row_fill = th.alt_fill if (idx_case % 2 == 0) else th.white_fill
            row_vals = [case["id"], case["source"]]
            for s in ctx.summaries:
                entry = case["by_label"].get(s["label"])
                if entry is None:
                    row_vals.extend(["N/A", ""])
                else:
                    row_vals.extend(
                        [
                            f"{ctx.status_badge(entry)}\n(chrF={entry['chrf']:.2f}, TTPR={entry['technical_preservation']:.2f})",
                            entry["hypothesis"],
                        ]
                    )
            for c_idx, val in enumerate(row_vals, start=1):
                cell = ws_audit.cell(row=r, column=c_idx, value=val)
                cell.font = th.code_font if c_idx == 1 else th.body_font
                cell.fill = row_fill
                cell.border = th.thin_border
                cell.alignment = Alignment(
                    horizontal="center" if c_idx == 1 else "left",
                    vertical="top",
                    wrap_text=True,
                )
            ws_audit.row_dimensions[r].height = _estimate_row_height(
                list(zip(row_vals, audit_widths)), min_h=56.0, max_h=170.0
            )
            r += 1

    _apply_sheet_chrome(ws_audit, "A6", "475569")
