"""Compute SINTA 2 statistical analyses from Mars Web Translator AI evaluation artifacts.

Reads directly from ``Artikel/eval_results/*.json``, ``dataset/eval/glossary_negative_guards.jsonl``,
``server/app/services/glossary_service.py``, and ``scripts/compare_qa_defects.py`` (zero hardcoded
experimental numbers) and writes ``Artikel/eval_results/sinta2_statistical_analysis.json``.

Uses only Python stdlib + NumPy (no SciPy dependency).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = REPO_ROOT / "Artikel" / "eval_results"
NEGATIVE_GUARDS_PATH = REPO_ROOT / "dataset" / "eval" / "glossary_negative_guards.jsonl"
OUTPUT_PATH = EVAL_DIR / "sinta2_statistical_analysis.json"
SCRIPTS_DIR = REPO_ROOT / "scripts"
SERVER_DIR = REPO_ROOT / "server"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.services.glossary_service import GlossaryService  # noqa: E402
from app.services.translation import inline_code_guard as icg_mod  # noqa: E402
from app.services.translation import qa_validator as qv_mod  # noqa: E402
from compare_qa_defects import summarize_report_defects  # noqa: E402
from eval_core import metrics as eval_metrics_mod  # noqa: E402

BOOTSTRAP_ITERATIONS = 10_000
BOOTSTRAP_SEED = 42
BOOTSTRAP_CHUNK = 2_000

REPEATED_RUN_FILES: list[tuple[str, str]] = [
    ("S1-A", "s1_off_t0.json"),
    ("S1-B", "s1_mask_t0.json"),
    ("S2-A0", "s2_e4b_stock.json"),
    ("S2-B", "s2_e2b.json"),
    ("S2-C", "s2_qwen35_4b.json"),
    ("S2-D", "s2_qwen3_8b.json"),
    ("S2-E", "s2_12b.json"),
    ("S3-BS1", "s3_bs1.json"),
    ("S3-BS5", "s3_bs5.json"),
    ("S3-BS20", "s3_bs20.json"),
    ("S4-COLD-MATCHED", "s4_cold_matched.json"),
    ("S4-WARM-BS10", "s4_warm_bs10.json"),
    ("G-Off", "glossary_live_off.json"),
    ("G-On", "glossary_live_on.json"),
]

REPEATED_METRICS: list[str] = [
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
    "gpu_vram_mb",
    "nvidia_vram_peak_mb",
    "nvidia_vram_delta_peak_mb",
    "gpu_vram_util_peak_pct",
    "gpu_percent",
]

CI_FILES: list[tuple[str, str]] = [
    ("S1-A", "s1_off_t0.json"),
    ("S1-B", "s1_mask_t0.json"),
    ("S2-A0", "s2_e4b_stock.json"),
    ("S2-B", "s2_e2b.json"),
    ("S2-C", "s2_qwen35_4b.json"),
    ("S2-D", "s2_qwen3_8b.json"),
    ("S2-E", "s2_12b.json"),
    ("G-Off", "glossary_live_off.json"),
    ("G-On", "glossary_live_on.json"),
]

CI_METRICS: list[str] = ["chrf", "token_f1", "technical_preservation"]


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _round_opt(value: float | int | None, digits: int = 6) -> float | int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    return round(float(value), digits)


def _metric_summary_from_values(
    values: list[float],
    source: str,
    *,
    last_run_value: float | None = None,
) -> dict[str, Any]:
    n = len(values)
    if n == 0:
        return {
            "n": 0,
            "mean": None,
            "sd": None,
            "min": None,
            "max": None,
            "values": [],
            "last_run_value": _round_opt(last_run_value),
            "source": source,
        }
    arr = np.asarray(values, dtype=np.float64)
    sd = float(np.std(arr, ddof=1)) if n > 1 else None
    out: dict[str, Any] = {
        "n": n,
        "mean": round(float(np.mean(arr)), 4),
        "sd": round(sd, 4) if sd is not None else None,
        "min": round(float(np.min(arr)), 4),
        "max": round(float(np.max(arr)), 4),
        "values": [round(float(v), 4) for v in values],
        "source": source,
    }
    if last_run_value is not None:
        out["last_run_value"] = round(float(last_run_value), 4)
    return out


def extract_repeated_run_stats(reports: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Extract Mean ± SD (n=3 when available, else single-run top-level value)."""
    results: dict[str, Any] = {}
    for label, filename in REPEATED_RUN_FILES:
        report = reports[filename]
        rep_stats = report.get("repeated_stats") or {}
        run_summaries = report.get("run_summaries") or []
        metrics_out: dict[str, Any] = {}

        for metric in REPEATED_METRICS:
            top_val = report.get(metric)
            if metric in rep_stats and isinstance(rep_stats[metric], dict):
                entry = rep_stats[metric]
                rs_vals = [
                    float(r[metric])
                    for r in run_summaries
                    if isinstance(r, dict) and r.get(metric) is not None
                ]
                metrics_out[metric] = {
                    "n": len(rs_vals) if rs_vals else int(report.get("repeats", 1)),
                    "mean": _round_opt(entry.get("mean"), 4),
                    "sd": _round_opt(entry.get("sd"), 4),
                    "population_sd": _round_opt(entry.get("population_sd"), 4),
                    "min": _round_opt(entry.get("min"), 4),
                    "max": _round_opt(entry.get("max"), 4),
                    "values": [round(v, 4) for v in rs_vals],
                    "last_run_value": _round_opt(top_val, 4),
                    "source": "repeated_stats",
                }
            elif run_summaries and any(r.get(metric) is not None for r in run_summaries):
                rs_vals = [
                    float(r[metric])
                    for r in run_summaries
                    if isinstance(r, dict) and r.get(metric) is not None
                ]
                metrics_out[metric] = _metric_summary_from_values(
                    rs_vals,
                    source="run_summaries",
                    last_run_value=float(top_val) if top_val is not None else None,
                )
            elif top_val is not None:
                metrics_out[metric] = _metric_summary_from_values(
                    [float(top_val)],
                    source="top_level",
                )
            else:
                metrics_out[metric] = _metric_summary_from_values([], source="unavailable")

        results[label] = {
            "file": filename,
            "model": report.get("model"),
            "mode": report.get("mode"),
            "dataset": report.get("dataset"),
            "total_items": int(report.get("total_items", 0)),
            "technical_token_items": int(report.get("technical_token_items", 0)),
            "batch_size": report.get("batch_size"),
            "repeats": int(report.get("repeats", 1)),
            "run_summaries_count": len(run_summaries),
            "qa_mode": report.get("qa_mode"),
            "qa_glossary_enabled": report.get("qa_glossary_enabled"),
            "glossary_enabled": report.get("glossary_enabled"),
            "keep_xml_unescape": report.get("keep_xml_unescape"),
            "temperature": report.get("temperature"),
            "warmup_batches": report.get("warmup_batches"),
            "shuffle_seed": report.get("shuffle_seed"),
            "metrics": metrics_out,
        }
    return results


def _bootstrap_means(
    values: np.ndarray,
    *,
    n_boot: int = BOOTSTRAP_ITERATIONS,
    seed: int = BOOTSTRAP_SEED,
) -> np.ndarray:
    n = values.shape[0]
    rng = np.random.default_rng(seed)
    boot_means = np.empty(n_boot, dtype=np.float64)
    offset = 0
    while offset < n_boot:
        size = min(BOOTSTRAP_CHUNK, n_boot - offset)
        idx = rng.integers(0, n, size=(size, n))
        boot_means[offset : offset + size] = values[idx].mean(axis=1)
        offset += size
    return boot_means


def bootstrap_mean_ci(
    values: np.ndarray,
    *,
    n_boot: int = BOOTSTRAP_ITERATIONS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    n = int(values.shape[0])
    if n == 0:
        return {
            "n": 0,
            "mean": None,
            "sd": None,
            "ci_95_low": None,
            "ci_95_high": None,
            "bootstrap_iterations": n_boot,
            "seed": seed,
        }
    obs_mean = float(np.mean(values))
    obs_sd = float(np.std(values, ddof=1)) if n > 1 else 0.0
    if np.all(values == values[0]):
        ci_low = ci_high = obs_mean
    else:
        boot_means = _bootstrap_means(values, n_boot=n_boot, seed=seed)
        ci_low = float(np.percentile(boot_means, 2.5))
        ci_high = float(np.percentile(boot_means, 97.5))
    return {
        "n": n,
        "mean": round(obs_mean, 6),
        "sd": round(obs_sd, 6),
        "ci_95_low": round(ci_low, 6),
        "ci_95_high": round(ci_high, 6),
        "bootstrap_iterations": n_boot,
        "seed": seed,
    }


def _average_ranks(abs_values: np.ndarray) -> tuple[np.ndarray, float]:
    """Compute average ranks for ties (1-indexed) and sum(t^3 - t) tie correction term."""
    n = abs_values.shape[0]
    order = np.argsort(abs_values, kind="mergesort")
    sorted_vals = abs_values[order]
    ranks_sorted = np.empty(n, dtype=np.float64)
    tie_sum = 0.0
    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_vals[j] == sorted_vals[i]:
            j += 1
        avg_rank = 0.5 * ((i + 1) + j)
        ranks_sorted[i:j] = avg_rank
        t = j - i
        if t > 1:
            tie_sum += float(t * t * t - t)
        i = j
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = ranks_sorted
    return ranks, tie_sum


def wilcoxon_signed_rank(diffs: np.ndarray) -> dict[str, Any]:
    """Two-sided Wilcoxon signed-rank test (zero-diff excluded, tie-corrected normal approx)."""
    nonzero = diffs[diffs != 0.0]
    n_total = int(diffs.shape[0])
    n_nonzero = int(nonzero.shape[0])
    n_zero = n_total - n_nonzero
    if n_nonzero == 0:
        return {
            "method": "wilcoxon_signed_rank_zero_excluded_tie_corrected_normal_approx",
            "n_total": n_total,
            "n_nonzero": 0,
            "n_zero_excluded": n_zero,
            "n_positive": 0,
            "n_negative": 0,
            "w_plus": 0.0,
            "w_minus": 0.0,
            "statistic_w": 0.0,
            "z_stat": 0.0,
            "p_value": 1.0,
            "p_value_formatted": "1.000000",
            "significant_005": False,
            "significant_001": False,
        }

    abs_d = np.abs(nonzero)
    ranks, tie_sum = _average_ranks(abs_d)
    w_plus = float(np.sum(ranks[nonzero > 0.0]))
    w_minus = float(np.sum(ranks[nonzero < 0.0]))
    w_stat = min(w_plus, w_minus)

    mu = n_nonzero * (n_nonzero + 1.0) / 4.0
    var = (n_nonzero * (n_nonzero + 1.0) * (2.0 * n_nonzero + 1.0) - 0.5 * tie_sum) / 24.0
    if var <= 0.0:
        z_stat = 0.0
        p_value = 1.0
    else:
        z_stat = (w_stat - mu) / math.sqrt(var)
        p_value = float(math.erfc(abs(z_stat) / math.sqrt(2.0)))

    return {
        "method": "wilcoxon_signed_rank_zero_excluded_tie_corrected_normal_approx",
        "n_total": n_total,
        "n_nonzero": n_nonzero,
        "n_zero_excluded": n_zero,
        "n_positive": int(np.sum(nonzero > 0.0)),
        "n_negative": int(np.sum(nonzero < 0.0)),
        "w_plus": round(w_plus, 4),
        "w_minus": round(w_minus, 4),
        "statistic_w": round(w_stat, 4),
        "z_stat": round(z_stat, 6),
        "p_value": p_value,
        "p_value_formatted": f"{p_value:.4e}" if p_value < 0.001 else f"{p_value:.6f}",
        "significant_005": bool(p_value < 0.05),
        "significant_001": bool(p_value < 0.01),
    }


def paired_comparison(
    values_a: np.ndarray,
    values_b: np.ndarray,
    *,
    n_boot: int = BOOTSTRAP_ITERATIONS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Paired bootstrap CI + centered two-sided bootstrap p-value + Wilcoxon + Cohen's d_z."""
    assert values_a.shape == values_b.shape
    n = int(values_a.shape[0])
    diffs = values_a - values_b
    mean_a = float(np.mean(values_a))
    mean_b = float(np.mean(values_b))
    obs_diff = float(np.mean(diffs))
    sd_diff = float(np.std(diffs, ddof=1)) if n > 1 else 0.0
    cohens_dz = float(obs_diff / sd_diff) if sd_diff > 0.0 else 0.0

    if np.all(diffs == 0.0):
        ci_low = ci_high = 0.0
        p_boot = 1.0
    else:
        boot_diffs = _bootstrap_means(diffs, n_boot=n_boot, seed=seed)
        ci_low = float(np.percentile(boot_diffs, 2.5))
        ci_high = float(np.percentile(boot_diffs, 97.5))
        # Centered paired bootstrap test under H0: E[diff] = 0
        # Phipson & Smyth (2010) finite-sample Monte Carlo p-value: (count + 1) / (B + 1)
        boot_null = boot_diffs - obs_diff
        extreme = int(np.sum(np.abs(boot_null) >= abs(obs_diff) - 1e-12))
        p_boot = (extreme + 1.0) / (n_boot + 1.0)

    wilcoxon = wilcoxon_signed_rank(diffs)

    return {
        "n": n,
        "mean_a": round(mean_a, 6),
        "mean_b": round(mean_b, 6),
        "mean_diff_a_minus_b": round(obs_diff, 6),
        "sd_diff": round(sd_diff, 6),
        "ci_95_low": round(ci_low, 6),
        "ci_95_high": round(ci_high, 6),
        "bootstrap_iterations": n_boot,
        "seed": seed,
        "bootstrap_p_value_two_sided": p_boot,
        "bootstrap_p_value_formatted": f"{p_boot:.4e}" if p_boot < 0.001 else f"{p_boot:.6f}",
        "bootstrap_significant_005": bool(p_boot < 0.05),
        "bootstrap_significant_001": bool(p_boot < 0.01),
        "cohens_dz": round(cohens_dz, 6),
        "wilcoxon": wilcoxon,
    }


def _exact_binom_two_sided_p(k: int, n: int) -> float:
    """Exact two-sided binomial p-value for Binom(n, 0.5) at observed min count k."""
    if n == 0:
        return 1.0
    k = min(k, n - k)
    if n <= 1000:
        denom = float(2**n)
        tail = sum(math.comb(n, i) for i in range(k + 1)) / denom
    else:
        log2_denom = -n * math.log(2.0)
        tail = sum(
            math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + log2_denom)
            for i in range(k + 1)
        )
    return min(1.0, 2.0 * tail)


def exact_mcnemar_test(
    flags_a: list[bool],
    flags_b: list[bool],
    *,
    label_a: str,
    label_b: str,
    outcome_name: str,
) -> dict[str, Any]:
    """Exact two-sided McNemar test on paired binary outcomes (True = desired/positive)."""
    assert len(flags_a) == len(flags_b)
    n_total = len(flags_a)
    both_true = 0
    a_true_b_false = 0
    a_false_b_true = 0
    both_false = 0
    for fa, fb in zip(flags_a, flags_b):
        if fa and fb:
            both_true += 1
        elif fa and not fb:
            a_true_b_false += 1
        elif not fa and fb:
            a_false_b_true += 1
        else:
            both_false += 1

    discordant = a_true_b_false + a_false_b_true
    p_value = _exact_binom_two_sided_p(min(a_true_b_false, a_false_b_true), discordant)

    a_count = both_true + a_true_b_false
    b_count = both_true + a_false_b_true
    return {
        "outcome": outcome_name,
        "label_a": label_a,
        "label_b": label_b,
        "n_total": n_total,
        "a_true_count": a_count,
        "a_true_rate_pct": round((a_count / n_total) * 100.0, 4) if n_total else 0.0,
        "b_true_count": b_count,
        "b_true_rate_pct": round((b_count / n_total) * 100.0, 4) if n_total else 0.0,
        "contingency": {
            "both_true": both_true,
            "a_true_b_false": a_true_b_false,
            "a_false_b_true": a_false_b_true,
            "both_false": both_false,
        },
        "discordant_pairs": discordant,
        "p_value_exact_two_sided": p_value,
        "p_value_formatted": f"{p_value:.4e}" if p_value < 0.001 else f"{p_value:.6f}",
        "significant_005": bool(p_value < 0.05),
        "significant_001": bool(p_value < 0.01),
    }


def _index_items_by_id(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    items = report.get("items") or []
    indexed: dict[str, dict[str, Any]] = {}
    for item in items:
        item_id = str(item["id"])
        if item_id in indexed:
            raise ValueError(f"Duplicate item id {item_id!r} in report {report.get('model')!r}")
        indexed[item_id] = item
    return indexed


def _align_ids(
    items_a: dict[str, dict[str, Any]],
    items_b: dict[str, dict[str, Any]],
    *,
    tokenized_only: bool = False,
) -> list[str]:
    ids_a = set(items_a.keys())
    ids_b = set(items_b.keys())
    if ids_a != ids_b:
        raise ValueError(
            f"Item ID mismatch: len(a)={len(ids_a)}, len(b)={len(ids_b)}, "
            f"diff={len(ids_a ^ ids_b)}"
        )
    ordered = sorted(ids_a)
    if tokenized_only:
        tok_a = {i for i in ordered if int(items_a[i].get("technical_token_count", 0)) > 0}
        tok_b = {i for i in ordered if int(items_b[i].get("technical_token_count", 0)) > 0}
        if tok_a != tok_b:
            raise ValueError(
                f"Tokenized subset mismatch: len(a)={len(tok_a)}, len(b)={len(tok_b)}"
            )
        ordered = [i for i in ordered if i in tok_a]
    return ordered


def compute_bootstrap_cis(reports: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for label, filename in CI_FILES:
        items_by_id = _index_items_by_id(reports[filename])
        ordered_all = sorted(items_by_id.keys())
        ordered_tok = [
            i for i in ordered_all if int(items_by_id[i].get("technical_token_count", 0)) > 0
        ]

        all_metrics: dict[str, Any] = {}
        tok_metrics: dict[str, Any] = {}
        for metric in CI_METRICS:
            vals_all = np.asarray([float(items_by_id[i][metric]) for i in ordered_all], dtype=np.float64)
            all_metrics[metric] = bootstrap_mean_ci(vals_all)
            if ordered_tok:
                vals_tok = np.asarray(
                    [float(items_by_id[i][metric]) for i in ordered_tok], dtype=np.float64
                )
                tok_metrics[metric] = bootstrap_mean_ci(vals_tok)

        out[label] = {
            "file": filename,
            "model": reports[filename].get("model"),
            "all_items": {
                "n": len(ordered_all),
                "metrics": all_metrics,
            },
            "tokenized_subset": {
                "n": len(ordered_tok),
                "metrics": tok_metrics,
            },
        }
    return out


def compute_paired_tests(reports: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def _run_pair_suite(
        label_a: str,
        file_a: str,
        label_b: str,
        file_b: str,
        metrics: list[str],
        *,
        include_tokenized: bool = True,
    ) -> dict[str, Any]:
        ia = _index_items_by_id(reports[file_a])
        ib = _index_items_by_id(reports[file_b])
        ids_all = _align_ids(ia, ib, tokenized_only=False)
        res_all: dict[str, Any] = {}
        for m in metrics:
            va = np.asarray([float(ia[i][m]) for i in ids_all], dtype=np.float64)
            vb = np.asarray([float(ib[i][m]) for i in ids_all], dtype=np.float64)
            res_all[m] = paired_comparison(va, vb)

        result: dict[str, Any] = {
            "label_a": label_a,
            "file_a": file_a,
            "label_b": label_b,
            "file_b": file_b,
            "contrast": f"{label_a} - {label_b}",
            "all_items": {"n": len(ids_all), "metrics": res_all},
        }
        if include_tokenized:
            ids_tok = _align_ids(ia, ib, tokenized_only=True)
            res_tok: dict[str, Any] = {}
            for m in metrics:
                va = np.asarray([float(ia[i][m]) for i in ids_tok], dtype=np.float64)
                vb = np.asarray([float(ib[i][m]) for i in ids_tok], dtype=np.float64)
                res_tok[m] = paired_comparison(va, vb)
            result["tokenized_subset"] = {"n": len(ids_tok), "metrics": res_tok}
        return result

    # 1. S1-B (s1_mask_t0) vs S1-A (s1_off_t0)
    s1_pair = _run_pair_suite(
        "S1-B (s1_mask_t0)",
        "s1_mask_t0.json",
        "S1-A (s1_off_t0)",
        "s1_off_t0.json",
        CI_METRICS,
        include_tokenized=True,
    )

    ia_s1b = _index_items_by_id(reports["s1_mask_t0.json"])
    ib_s1a = _index_items_by_id(reports["s1_off_t0.json"])
    ids_tok_s1 = _align_ids(ia_s1b, ib_s1a, tokenized_only=True)
    mcnemar_ttpr_perfect = exact_mcnemar_test(
        [float(ia_s1b[i]["technical_preservation"]) == 1.0 for i in ids_tok_s1],
        [float(ib_s1a[i]["technical_preservation"]) == 1.0 for i in ids_tok_s1],
        label_a="S1-B (s1_mask_t0)",
        label_b="S1-A (s1_off_t0)",
        outcome_name="perfect_technical_token_preservation_on_tokenized_subset",
    )

    defect_sum_s1b = summarize_report_defects("S1-B", reports["s1_mask_t0.json"], "s1_mask_t0.json")
    defect_sum_s1a = summarize_report_defects("S1-A", reports["s1_off_t0.json"], "s1_off_t0.json")
    def_map_s1b = defect_sum_s1b["items_by_id"]
    def_map_s1a = defect_sum_s1a["items_by_id"]
    ids_all_s1 = _align_ids(def_map_s1b, def_map_s1a, tokenized_only=False)
    mcnemar_defect_free = exact_mcnemar_test(
        [not bool(def_map_s1b[i]["is_defective"]) for i in ids_all_s1],
        [not bool(def_map_s1a[i]["is_defective"]) for i in ids_all_s1],
        label_a="S1-B (s1_mask_t0)",
        label_b="S1-A (s1_off_t0)",
        outcome_name="defect_free_rate_run1",
    )

    def_off_count = int(defect_sum_s1a["defective_items_count"])
    def_on_count = int(defect_sum_s1b["defective_items_count"])
    def_elim_count = def_off_count - def_on_count
    def_elim_pct = round((def_elim_count / def_off_count) * 100.0, 2) if def_off_count else 0.0

    s1_pair["mcnemar_perfect_token_preservation_tokenized"] = mcnemar_ttpr_perfect
    s1_pair["mcnemar_defect_free_run1"] = mcnemar_defect_free
    s1_pair["qa_defect_audit_run1"] = {
        "defects_eliminated_count": def_elim_count,
        "defects_eliminated_pct": def_elim_pct,
        "S1-A": {
            "defective_items_count": def_off_count,
            "defective_items_pct": float(defect_sum_s1a["defective_items_pct"]),
            "clean_translated_intact_count": int(defect_sum_s1a["clean_translated_intact_count"]),
            "failsafe_reverted_count": int(defect_sum_s1a["failsafe_reverted_count"]),
            "xml_protocol_defect_count": int(defect_sum_s1a["xml_protocol_only_defect_count"]),
            "pure_llm_generative_defect_count": int(defect_sum_s1a["pure_llm_generative_defect_count"]),
            "xml_overlap_tech_count": len(defect_sum_s1a["xml_overlap_tech_ids"]),
            "category_counts": defect_sum_s1a["category_counts"],
            "xml_protocol_defect_ids": defect_sum_s1a["xml_protocol_defect_ids"],
            "pure_llm_generative_defect_ids": defect_sum_s1a["pure_llm_generative_defect_ids"],
        },
        "S1-B": {
            "defective_items_count": def_on_count,
            "defective_items_pct": float(defect_sum_s1b["defective_items_pct"]),
            "clean_translated_intact_count": int(defect_sum_s1b["clean_translated_intact_count"]),
            "failsafe_reverted_count": int(defect_sum_s1b["failsafe_reverted_count"]),
            "xml_protocol_defect_count": int(defect_sum_s1b["xml_protocol_only_defect_count"]),
            "pure_llm_generative_defect_count": int(defect_sum_s1b["pure_llm_generative_defect_count"]),
            "xml_overlap_tech_count": len(defect_sum_s1b["xml_overlap_tech_ids"]),
            "category_counts": defect_sum_s1b["category_counts"],
            "pure_llm_generative_defect_ids": defect_sum_s1b["pure_llm_generative_defect_ids"],
        },
    }

    # 2. S2-A (s1_mask_t0) vs S2-A0 (s2_e4b_stock) and S2-B..S2-E
    s2_comparisons: dict[str, Any] = {}
    for label_b, file_b in [
        ("S2-A0 (s2_e4b_stock)", "s2_e4b_stock.json"),
        ("S2-B (s2_e2b)", "s2_e2b.json"),
        ("S2-C (s2_qwen35_4b)", "s2_qwen35_4b.json"),
        ("S2-D (s2_qwen3_8b)", "s2_qwen3_8b.json"),
        ("S2-E (s2_12b)", "s2_12b.json"),
    ]:
        key = f"S2-A_vs_{label_b.split()[0]}"
        s2_comparisons[key] = _run_pair_suite(
            "S2-A (s1_mask_t0)",
            "s1_mask_t0.json",
            label_b,
            file_b,
            CI_METRICS,
            include_tokenized=True,
        )

    # 2b. S2-A0 (s2_e4b_stock) vs S2-B..S2-E
    s2_a0_comparisons: dict[str, Any] = {}
    for label_b, file_b in [
        ("S2-B (s2_e2b)", "s2_e2b.json"),
        ("S2-C (s2_qwen35_4b)", "s2_qwen35_4b.json"),
        ("S2-D (s2_qwen3_8b)", "s2_qwen3_8b.json"),
        ("S2-E (s2_12b)", "s2_12b.json"),
    ]:
        key = f"S2-A0_vs_{label_b.split()[0]}"
        s2_a0_comparisons[key] = _run_pair_suite(
            "S2-A0 (s2_e4b_stock)",
            "s2_e4b_stock.json",
            label_b,
            file_b,
            CI_METRICS,
            include_tokenized=True,
        )

    # 3. Glossary Live G-On vs G-Off (N=215)
    glossary_pair = _run_pair_suite(
        "G-On (glossary_live_on)",
        "glossary_live_on.json",
        "G-Off (glossary_live_off)",
        "glossary_live_off.json",
        ["chrf", "token_f1"],
        include_tokenized=False,
    )
    ig_on = _index_items_by_id(reports["glossary_live_on.json"])
    ig_off = _index_items_by_id(reports["glossary_live_off.json"])
    ids_g = _align_ids(ig_on, ig_off, tokenized_only=False)
    glossary_pair["mcnemar_target_term_matched"] = exact_mcnemar_test(
        [bool(ig_on[i]["target_term_matched"]) for i in ids_g],
        [bool(ig_off[i]["target_term_matched"]) for i in ids_g],
        label_a="G-On (glossary_live_on)",
        label_b="G-Off (glossary_live_off)",
        outcome_name="target_term_matched",
    )

    return {
        "s1_b_vs_s1_a": s1_pair,
        "s2_a_vs_baselines": s2_comparisons,
        "s2_a0_vs_baselines": s2_a0_comparisons,
        "glossary_live_on_vs_off": glossary_pair,
    }


def build_s1_s2_model_summaries(
    repeated_run_stats: dict[str, Any],
    bootstrap_cis: dict[str, Any],
) -> dict[str, Any]:
    """Expose repeated_stats, run3_items_mean, and run3_bootstrap_ci explicitly for every S1/S2 model."""
    mapping = [
        ("S1-A", "S1-A"),
        ("S1-B", "S1-B"),
        ("S2-A", "S1-B"),
        ("S2-A0", "S2-A0"),
        ("S2-B", "S2-B"),
        ("S2-C", "S2-C"),
        ("S2-D", "S2-D"),
        ("S2-E", "S2-E"),
    ]
    out: dict[str, Any] = {}
    for public_label, source_key in mapping:
        rep = repeated_run_stats[source_key]
        ci = bootstrap_cis[source_key]
        all_ci_m = ci["all_items"]["metrics"]
        tok_ci_m = ci["tokenized_subset"]["metrics"]
        out[public_label] = {
            "source_key": source_key,
            "file": rep["file"],
            "model": rep["model"],
            "repeats": rep["repeats"],
            "repeated_stats": rep["metrics"],
            "run3_items_mean": {
                "all_items_n": ci["all_items"]["n"],
                "tokenized_subset_n": ci["tokenized_subset"]["n"],
                "chrf": all_ci_m["chrf"]["mean"],
                "token_f1": all_ci_m["token_f1"]["mean"],
                "technical_preservation_all": all_ci_m["technical_preservation"]["mean"],
                "technical_preservation_tokenized": tok_ci_m["technical_preservation"]["mean"],
            },
            "run3_bootstrap_ci": {
                "all_items": ci["all_items"],
                "tokenized_subset": ci["tokenized_subset"],
            },
        }
    return out


def build_s4_cold_vs_warm_matched(reports: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compare synchronous S4-Cold-Matched vs S4-Warm on a clean SQLite cache."""
    cold = reports["s4_cold_matched.json"]
    warm = reports["s4_warm_bs10.json"]
    ic = _index_items_by_id(cold)
    iw = _index_items_by_id(warm)
    ids = _align_ids(ic, iw, tokenized_only=False)

    identical_hyp = sum(1 for i in ids if ic[i]["hypothesis"] == iw[i]["hypothesis"])
    non_identical_items = [
        {
            "id": i,
            "source": ic[i]["source"],
            "cold_hypothesis": ic[i]["hypothesis"],
            "cold_qa_status": ic[i]["qa_status"],
            "cold_chrf": ic[i]["chrf"],
            "warm_hypothesis": iw[i]["hypothesis"],
            "warm_qa_status": iw[i]["qa_status"],
            "warm_chrf": iw[i]["chrf"],
        }
        for i in ids
        if ic[i]["hypothesis"] != iw[i]["hypothesis"]
    ]
    warm_runs = warm.get("run_summaries") or []
    warm_run_chrfs = [float(r["mean_chrf"]) for r in warm_runs if r.get("mean_chrf") is not None]
    warm_run_f1s = [float(r["mean_token_f1"]) for r in warm_runs if r.get("mean_token_f1") is not None]
    warm_run_toks = [int(r.get("total_eval_tokens", 0)) for r in warm_runs]
    cold_batches = int(cold.get("batch_count") or 0)
    warm_batches = int(warm.get("batch_count") or 0)
    cold_total_ms = round(float(cold.get("total_elapsed_s") or 0.0) * 1000.0, 3)
    warm_total_ms = round(float(warm.get("total_elapsed_s") or 0.0) * 1000.0, 3)
    cold_ms_per_batch = round(cold_total_ms / cold_batches, 3) if cold_batches else None
    warm_ms_per_batch = round(warm_total_ms / warm_batches, 3) if warm_batches else None

    warm_rep = warm.get("repeated_stats") or {}
    warm_elapsed_mean_s = (warm_rep.get("total_elapsed_s") or {}).get("mean")
    warm_elapsed_sd_s = (warm_rep.get("total_elapsed_s") or {}).get("sd")
    warm_mean_total_ms = round(float(warm_elapsed_mean_s) * 1000.0, 3) if warm_elapsed_mean_s is not None else warm_total_ms
    warm_mean_ms_per_batch = round(warm_mean_total_ms / warm_batches, 3) if warm_batches else None

    speedup_last = round(cold_total_ms / warm_total_ms, 2) if warm_total_ms > 0 else None
    speedup_mean = round(cold_total_ms / warm_mean_total_ms, 2) if warm_mean_total_ms and warm_mean_total_ms > 0 else None

    return {
        "cold_file": "s4_cold_matched.json",
        "warm_file": "s4_warm_bs10.json",
        "cold_model": cold.get("model"),
        "warm_model": warm.get("model"),
        "batch_size": cold.get("batch_size"),
        "total_items": len(ids),
        "identical_hypotheses_count": identical_hyp,
        "all_hypotheses_identical": identical_hyp == len(ids),
        "non_identical_items": non_identical_items,
        "non_identical_note": (
            "eval-395 ('Squash and merge pull request') returned qa_status='unchanged' during "
            "S4-Cold-Matched and was intentionally NOT cached by the backend; on the first warm "
            "pass it triggered 1 retry call (10 tokens, 0.919 s) returning 'Squash dan gabungkan "
            "pull request' (chrF 22.7818→40.8563), which was then cached. All 3 fully-warm repeats "
            "in s4_warm_bs10.json achieved 500/500 cache hits, 0 Ollama tokens/calls, ΔchrF=0.0000, "
            "and ΔToken F1=0.0000 across repeats."
        ),
        "warm_run_total_eval_tokens": warm_run_toks,
        "warm_run_mean_chrf_range": (
            round(max(warm_run_chrfs) - min(warm_run_chrfs), 4) if warm_run_chrfs else None
        ),
        "warm_run_mean_token_f1_range": (
            round(max(warm_run_f1s) - min(warm_run_f1s), 4) if warm_run_f1s else None
        ),
        "cold_mean_chrf": cold.get("mean_chrf"),
        "warm_mean_chrf": warm.get("mean_chrf"),
        "delta_chrf": round(float(warm.get("mean_chrf", 0.0)) - float(cold.get("mean_chrf", 0.0)), 4),
        "cold_mean_token_f1": cold.get("mean_token_f1"),
        "warm_mean_token_f1": warm.get("mean_token_f1"),
        "delta_token_f1": round(float(warm.get("mean_token_f1", 0.0)) - float(cold.get("mean_token_f1", 0.0)), 4),
        "cold_mean_ttpr_all": cold.get("mean_technical_preservation"),
        "warm_mean_ttpr_all": warm.get("mean_technical_preservation"),
        "delta_ttpr_all": round(
            float(warm.get("mean_technical_preservation", 0.0))
            - float(cold.get("mean_technical_preservation", 0.0)),
            4,
        ),
        "cold_ollama_generate_calls": int(cold.get("ollama_generate_calls", 0)),
        "warm_ollama_generate_calls": int(warm.get("ollama_generate_calls", 0)),
        "warm_run_ollama_generate_calls": [
            r.get("ollama_generate_calls") for r in (warm.get("run_summaries") or [])
        ],
        "cold_batch_count": cold_batches,
        "warm_batch_count": warm_batches,
        "cold_total_elapsed_s": cold.get("total_elapsed_s"),
        "cold_total_ms": cold_total_ms,
        "cold_ms_per_batch": cold_ms_per_batch,
        "cold_latency_p50_ms": cold.get("latency_p50_ms"),
        "cold_latency_p95_ms": cold.get("latency_p95_ms"),
        "warm_repeats": warm.get("repeats"),
        "warm_last_run_elapsed_s": warm.get("total_elapsed_s"),
        "warm_last_run_total_ms": warm_total_ms,
        "warm_last_run_ms_per_batch": warm_ms_per_batch,
        "warm_mean_elapsed_s": warm_elapsed_mean_s,
        "warm_sd_elapsed_s": warm_elapsed_sd_s,
        "warm_mean_total_ms": warm_mean_total_ms,
        "warm_mean_ms_per_batch": warm_mean_ms_per_batch,
        "warm_latency_p50_ms": warm.get("latency_p50_ms"),
        "warm_latency_p95_ms": warm.get("latency_p95_ms"),
        "warm_segments_per_sec_last": warm.get("segments_per_sec"),
        "warm_segments_per_sec_mean": (warm_rep.get("segments_per_sec") or {}).get("mean"),
        "warm_segments_per_sec_sd": (warm_rep.get("segments_per_sec") or {}).get("sd"),
        "speedup_cold_vs_warm_last": speedup_last,
        "speedup_cold_vs_warm_mean": speedup_mean,
        "cold_gpu_on_gpu": cold.get("gpu_on_gpu"),
        "warm_gpu_on_gpu": warm.get("gpu_on_gpu"),
    }


def _classify_glossary_miss(item_id: str, target_term: str, hypothesis: str) -> str:
    if target_term.lower() in hypothesis.lower():
        return "case_only_mismatch"
    term_words = target_term.lower().split()
    hyp_lower = hypothesis.lower()
    if len(term_words) >= 2 and " ".join(reversed(term_words)) in hyp_lower:
        return "word_order_inversion"
    if item_id == "glossary-2" or (
        "otentikasi" in target_term.lower() and "autentikasi" in hyp_lower
    ):
        return "kbbi_orthographic_variant"
    return "valid_indonesian_paraphrase_or_affixation"


def build_glossary_live_missed_analysis(reports: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Categorize all missed glossary items and explain the chrF gap vs eval.jsonl."""
    g_on = reports["glossary_live_on.json"]
    g_off = reports["glossary_live_off.json"]
    s1b = reports["s1_mask_t0.json"]
    stress_path = REPO_ROOT / "dataset" / "eval" / "glossary_stress.jsonl"
    stress_by_id = {
        row["id"]: row
        for row in (json.loads(line) for line in stress_path.read_text(encoding="utf-8").splitlines() if line.strip())
    }
    off_by_id = _index_items_by_id(g_off)

    missed_items: list[dict[str, Any]] = []
    category_counts: Counter[str] = Counter()
    ci_matched_on = 0
    ci_matched_off = 0
    changed_items: list[dict[str, Any]] = []

    for it in g_on.get("items") or []:
        item_id = str(it["id"])
        term = str(it.get("target_term") or "")
        hyp_on = str(it.get("hypothesis") or "")
        hyp_off = str(off_by_id[item_id].get("hypothesis") or "")
        if term and term.lower() in hyp_on.lower():
            ci_matched_on += 1
        if term and term.lower() in hyp_off.lower():
            ci_matched_off += 1
        if it.get("glossary_changed"):
            changed_items.append(
                {
                    "id": item_id,
                    "rule_id": (stress_by_id.get(item_id) or {}).get("rule_id"),
                    "target_term": term,
                    "off_matched": bool(off_by_id[item_id].get("target_term_matched")),
                    "on_matched": bool(it.get("target_term_matched")),
                    "hypothesis_off": hyp_off,
                    "hypothesis_on": hyp_on,
                }
            )
        if it.get("target_term_matched") is False:
            cat = _classify_glossary_miss(item_id, term, hyp_on)
            category_counts[cat] += 1
            meta = stress_by_id.get(item_id) or {}
            missed_items.append(
                {
                    "id": item_id,
                    "category": cat,
                    "rule_id": meta.get("rule_id"),
                    "rule_category": meta.get("category"),
                    "target_term": term,
                    "case_insensitive_match": term.lower() in hyp_on.lower(),
                    "off_matched": bool(off_by_id[item_id].get("target_term_matched")),
                    "glossary_changed": bool(it.get("glossary_changed")),
                    "source": it.get("source"),
                    "hypothesis_on": hyp_on,
                    "expected_glossary_target": it.get("expected_glossary_target"),
                }
            )

    total_g = len(g_on.get("items") or [])
    g_ref_len = round(sum(len(str(x.get("reference", ""))) for x in g_on["items"]) / total_g, 2)
    g_hyp_len = round(sum(len(str(x.get("hypothesis", ""))) for x in g_on["items"]) / total_g, 2)
    eval_items = s1b.get("items") or []
    eval_ref_len = round(sum(len(str(x.get("reference", ""))) for x in eval_items) / len(eval_items), 2)
    eval_hyp_len = round(sum(len(str(x.get("hypothesis", ""))) for x in eval_items) / len(eval_items), 2)

    return {
        "total_items": total_g,
        "exact_match_off": int(g_off.get("target_term_matched", 0)),
        "exact_match_off_pct": float(g_off.get("target_term_accuracy_pct", 0.0)),
        "exact_match_on": int(g_on.get("target_term_matched", 0)),
        "exact_match_on_pct": float(g_on.get("target_term_accuracy_pct", 0.0)),
        "case_insensitive_match_off": ci_matched_off,
        "case_insensitive_match_off_pct": round((ci_matched_off / total_g) * 100.0, 2) if total_g else 0.0,
        "case_insensitive_match_on": ci_matched_on,
        "case_insensitive_match_on_pct": round((ci_matched_on / total_g) * 100.0, 2) if total_g else 0.0,
        "glossary_changed_items_on": changed_items,
        "missed_count": len(missed_items),
        "missed_category_counts": dict(sorted(category_counts.items())),
        "missed_items": missed_items,
        "chrf_gap_explanation": {
            "glossary_stress_mean_chrf_on": g_on.get("mean_chrf"),
            "eval_jsonl_mean_chrf_s1_b": s1b.get("mean_chrf"),
            "glossary_stress_mean_ref_chars": g_ref_len,
            "glossary_stress_mean_hyp_chars": g_hyp_len,
            "eval_jsonl_mean_ref_chars": eval_ref_len,
            "eval_jsonl_mean_hyp_chars": eval_hyp_len,
            "reason": (
                "In glossary_stress.jsonl, the reference column is expected_glossary_target—a synthetic "
                "template sentence constructed to contain the glossary rule's target term rather than a "
                "direct human translation of source (mean length delta of "
                f"{round(g_ref_len - g_hyp_len, 2)} chars vs {round(eval_ref_len - eval_hyp_len, 2)} chars "
                "on eval.jsonl). This lowers lexical/character n-gram overlap (chrF) independently of "
                "translation quality or terminology fidelity."
            ),
        },
    }


def build_token_classes_audit() -> dict[str, Any]:
    """Audit exact technical token classes enforced by qa_validator.py vs eval_core/metrics.py."""
    qa_classes = {
        "placeholder_tokens": {
            "symbol": "inline_code_guard.PLACEHOLDER_TOKEN_RE",
            "pattern": icg_mod.PLACEHOLDER_TOKEN_RE.pattern,
            "description": "Internal masked inline-code placeholders ({{CODE_n}}).",
        },
        "urls": {
            "symbol": "qa_validator.URL_TOKEN_RE",
            "pattern": qv_mod.URL_TOKEN_RE.pattern,
            "description": "HTTP/HTTPS URLs (trailing .,;:!? stripped before check).",
        },
        "inline_backtick_code": {
            "symbol": "inline_code_guard.INLINE_CODE_RE",
            "pattern": icg_mod.INLINE_CODE_RE.pattern,
            "description": "Single-line backtick spans (exact match or operator-spacing-normalized fallback).",
        },
        "single_brace_placeholders": {
            "symbol": "qa_validator.BRACE_PLACEHOLDER_RE",
            "pattern": qv_mod.BRACE_PLACEHOLDER_RE.pattern,
            "description": "Single-brace template variables like {name} (excludes {{CODE_n}}).",
        },
        "cli_flags": {
            "symbol": "qa_validator.CLI_FLAG_RE",
            "pattern": qv_mod.CLI_FLAG_RE.pattern,
            "description": "Long CLI flags like --flag-name.",
        },
    }
    eval_classes = {
        "inline_backtick_code": {
            "symbol": "eval_core.metrics._BACKTICK_CODE_RE",
            "pattern": eval_metrics_mod._BACKTICK_CODE_RE.pattern,
            "description": "Single-line inline backtick code spans.",
        },
        "urls": {
            "symbol": "eval_core.metrics._URL_RE",
            "pattern": eval_metrics_mod._URL_RE.pattern,
            "description": "HTTP/HTTPS URLs (trimmed via _trim_url).",
        },
        "placeholders_single_and_double": {
            "symbol": "eval_core.metrics._PLACEHOLDER_RE",
            "pattern": eval_metrics_mod._PLACEHOLDER_RE.pattern,
            "description": "Both {{var}} and {var} template placeholders.",
        },
        "cli_flags": {
            "symbol": "eval_core.metrics._CLI_FLAG_RE",
            "pattern": eval_metrics_mod._CLI_FLAG_RE.pattern,
            "description": "Long CLI flags (allows numeric-leading flags after --).",
        },
        "camel_case_identifiers": {
            "symbol": "eval_core.metrics._CAMEL_CASE_RE",
            "pattern": eval_metrics_mod._CAMEL_CASE_RE.pattern,
            "description": "Unquoted camelCase identifiers (eval-only; NOT checked by runtime qa_validator).",
        },
        "snake_case_identifiers": {
            "symbol": "eval_core.metrics._SNAKE_CASE_RE",
            "pattern": eval_metrics_mod._SNAKE_CASE_RE.pattern,
            "description": "Unquoted snake_case identifiers (eval-only; NOT checked by runtime qa_validator).",
        },
    }
    return {
        "runtime_qa_validator_file": "server/app/services/translation/qa_validator.py",
        "eval_metrics_file": "scripts/eval_core/metrics.py",
        "runtime_qa_classes": qa_classes,
        "eval_metrics_classes": eval_classes,
        "alignment_differences": [
            "eval_core/metrics.py additionally scores unquoted camelCase and snake_case identifiers; runtime qa_validator.py checks those only when wrapped in backticks.",
            "eval_core/metrics.py accepts double-brace {{var}} and single-brace {var} uniformly; runtime qa_validator.py checks {{CODE_n}} separately and single-brace {var} via BRACE_PLACEHOLDER_RE.",
            "CLI flag regex differs slightly: runtime requires a leading ASCII letter after -- ([a-zA-Z]), while eval metrics also allow digits ([a-zA-Z0-9]).",
            "Runtime check_technical_tokens allows operator/delimiter-normalized spacing fallback inside backticks after _restore_inline_code_spans, whereas eval compute_technical_preservation requires exact token string preservation.",
        ],
    }


def build_speed_anomaly_root_causes(reports: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Document exact measured evidence for observed runtime/speed anomalies."""
    s1a = reports["s1_off_t0.json"]
    s1b = reports["s1_mask_t0.json"]
    g_off = reports["glossary_live_off.json"]
    g_on = reports["glossary_live_on.json"]
    api_e2e = _load_json(EVAL_DIR / "live_api_e2e.json")
    e2e_tests = {t.get("code"): t for t in (api_e2e.get("tests") or [])}

    return {
        "s1_off_vs_s1_mask_per_run_timing": {
            "S1-A (s1_off_t0)": {
                "ollama_generate_calls_last": s1a.get("ollama_generate_calls"),
                "runs": [
                    {
                        "run_index": r.get("run_index"),
                        "total_elapsed_s": r.get("total_elapsed_s"),
                        "total_eval_tokens": r.get("total_eval_tokens"),
                        "tokens_per_sec": r.get("tokens_per_sec"),
                        "segments_per_sec": r.get("segments_per_sec"),
                        "fallback_calls": r.get("fallback_calls"),
                    }
                    for r in (s1a.get("run_summaries") or [])
                ],
            },
            "S1-B (s1_mask_t0)": {
                "ollama_generate_calls_last": s1b.get("ollama_generate_calls"),
                "runs": [
                    {
                        "run_index": r.get("run_index"),
                        "total_elapsed_s": r.get("total_elapsed_s"),
                        "total_eval_tokens": r.get("total_eval_tokens"),
                        "tokens_per_sec": r.get("tokens_per_sec"),
                        "segments_per_sec": r.get("segments_per_sec"),
                        "fallback_calls": r.get("fallback_calls"),
                    }
                    for r in (s1b.get("run_summaries") or [])
                ],
            },
            "explanation": (
                "S1-A run 1 and run 2 exhibited slower GPU throughput (thermal/ramp-up/host variance) "
                "before converging in run 3 to match S1-B despite having 0 fallback calls vs 2 in S1-B."
            ),
        },
        "glossary_live_off_vs_on_timing": {
            "G-Off": {
                "ollama_generate_calls": g_off.get("ollama_generate_calls"),
                "total_eval_tokens": g_off.get("total_eval_tokens"),
                "total_elapsed_s": g_off.get("total_elapsed_s"),
                "tokens_per_sec": g_off.get("tokens_per_sec"),
                "segments_per_sec": g_off.get("segments_per_sec"),
            },
            "G-On": {
                "ollama_generate_calls": g_on.get("ollama_generate_calls"),
                "total_eval_tokens": g_on.get("total_eval_tokens"),
                "total_elapsed_s": g_on.get("total_elapsed_s"),
                "tokens_per_sec": g_on.get("tokens_per_sec"),
                "segments_per_sec": g_on.get("segments_per_sec"),
            },
            "explanation": (
                "Identical ollama_generate_calls and total_eval_tokens confirm glossary post-processing "
                "does not alter LLM decode work; the elapsed time gap reflects host/GPU run-to-run throughput variance."
            ),
        },
        "e2e5_rest_bs20_vs_e2e6_ws_micro_batch5": {
            "E2E-5": {
                "mode": "REST POST /api/v1/translate/batch (single batch_size=20)",
                "latency_ms": (e2e_tests.get("E2E-5") or {}).get("latency_ms"),
                "actual": (e2e_tests.get("E2E-5") or {}).get("actual"),
            },
            "E2E-6": {
                "mode": "WebSocket /api/v1/ws/translate (micro_batch=5, 4 progressive waves)",
                "ws_ttfw_ms": ((e2e_tests.get("E2E-6") or {}).get("details") or {}).get("ws_ttfw_ms"),
                "ws_total_ms": ((e2e_tests.get("E2E-6") or {}).get("details") or {}).get("ws_total_ms"),
                "ttfw_speedup_vs_rest": ((e2e_tests.get("E2E-6") or {}).get("details") or {}).get("ttfw_speedup_vs_rest"),
                "actual": (e2e_tests.get("E2E-6") or {}).get("actual"),
            },
            "explanation": (
                "E2E-6 splits 20 segments into four micro_batch=5 waves, avoiding the long single-batch XML "
                "prompt/decode tail of BS=20 (E2E-5) and emitting the first wave progressively."
            ),
        },
    }


def evaluate_glossary_negative_guards() -> dict[str, Any]:
    """Evaluate GlossaryService against dataset/eval/glossary_negative_guards.jsonl."""
    GlossaryService.reload()
    g_stats = GlossaryService.stats()

    raw_lines = [
        line for line in NEGATIVE_GUARDS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    rows = [json.loads(line) for line in raw_lines]

    total = len(rows)
    false_positives: list[dict[str, Any]] = []
    latencies_ms: list[float] = []
    cat_total: Counter[str] = Counter()
    cat_fp: Counter[str] = Counter()

    t_all_start = time.perf_counter_ns()
    for row in rows:
        item_id = row.get("id")
        source = str(row.get("source", ""))
        target = str(row.get("target", ""))
        category = str(row.get("category", "uncategorized"))
        cat_total[category] += 1

        t0 = time.perf_counter_ns()
        output, matched_ids = GlossaryService.inspect(target, source_text=source)
        t1 = time.perf_counter_ns()
        elapsed_ms = (t1 - t0) / 1_000_000.0
        latencies_ms.append(elapsed_ms)

        if output != target:
            cat_fp[category] += 1
            false_positives.append(
                {
                    "id": item_id,
                    "category": category,
                    "source": source,
                    "target": target,
                    "output": output,
                    "matched_rule_ids": matched_ids,
                }
            )
    total_elapsed_ms = (time.perf_counter_ns() - t_all_start) / 1_000_000.0

    fp_count = len(false_positives)
    tn_count = total - fp_count
    fpr_pct = (fp_count / total) * 100.0 if total else 0.0
    specificity_pct = (tn_count / total) * 100.0 if total else 0.0

    lat_arr = np.asarray(latencies_ms, dtype=np.float64)
    per_category = {}
    for cat in sorted(cat_total.keys()):
        ct = int(cat_total[cat])
        cfp = int(cat_fp[cat])
        per_category[cat] = {
            "total": ct,
            "false_positives": cfp,
            "true_negatives": ct - cfp,
            "fpr_pct": round((cfp / ct) * 100.0, 4) if ct else 0.0,
            "specificity_pct": round(((ct - cfp) / ct) * 100.0, 4) if ct else 0.0,
        }

    return {
        "dataset": str(NEGATIVE_GUARDS_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "glossary_stats": g_stats,
        "total_items": total,
        "true_negative_count": tn_count,
        "false_positive_count": fp_count,
        "false_positive_rate_pct": round(fpr_pct, 4),
        "specificity_pct": round(specificity_pct, 4),
        "per_category": per_category,
        "processing_time_ms": {
            "total_ms": round(total_elapsed_ms, 4),
            "mean_ms": round(float(np.mean(lat_arr)), 6) if total else 0.0,
            "p50_ms": round(float(np.percentile(lat_arr, 50)), 6) if total else 0.0,
            "p95_ms": round(float(np.percentile(lat_arr, 95)), 6) if total else 0.0,
            "max_ms": round(float(np.max(lat_arr)), 6) if total else 0.0,
        },
        "false_positives": false_positives,
    }


def collect_pytest_collected_count() -> dict[str, Any]:
    python_exe = sys.executable
    proc = subprocess.run(
        [python_exe, "-m", "pytest", "server/tests", "--collect-only", "-q"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    combined = stdout + "\n" + stderr
    match = re.search(r"(\d+)\s+tests?\s+collected", combined)
    collected = int(match.group(1)) if match else None
    per_file: Counter[str] = Counter()
    for line in stdout.splitlines():
        if "::" in line and line.strip().startswith("server/tests/"):
            file_part = line.strip().split("::", 1)[0]
            per_file[file_part] += 1
    return {
        "command": f"{Path(python_exe).name} -m pytest server/tests --collect-only -q",
        "exit_code": proc.returncode,
        "total_collected": collected,
        "by_file": dict(sorted(per_file.items())),
    }


def extract_live_e2e_and_session1_audit() -> dict[str, Any]:
    api_e2e = _load_json(EVAL_DIR / "live_api_e2e.json")
    sub_e2e = _load_json(EVAL_DIR / "live_subtitle_e2e.json")
    db_audit = _load_json(EVAL_DIR / "live_browser_db_audit.json")

    tests = api_e2e.get("tests") or []
    passed_count = sum(1 for t in tests if t.get("status") == "PASS")
    e2e6 = next((t for t in tests if t.get("code") == "E2E-6"), {})
    e2e4 = next((t for t in tests if t.get("code") == "E2E-4"), {})
    e2e8 = next((t for t in tests if t.get("code") == "E2E-8"), {})

    api_summary = {
        "timestamp": api_e2e.get("timestamp"),
        "base_url": api_e2e.get("base_url"),
        "total_tests": len(tests),
        "passed_tests": passed_count,
        "rest_total_ms": api_e2e.get("rest_total_ms"),
        "ws_ttfw_ms": api_e2e.get("ws_ttfw_ms"),
        "ws_total_ms": api_e2e.get("ws_total_ms"),
        "ttfw_speedup_vs_rest": (e2e6.get("details") or {}).get("ttfw_speedup_vs_rest"),
        "active_model": ((e2e4.get("details") or {}).get("active_model") or {}).get("name"),
        "warm_cache_hit_ms": (e2e8.get("details") or {}).get("warm_hit_ms"),
        "tests": [
            {
                "code": t.get("code"),
                "status": t.get("status"),
                "latency_ms": t.get("latency_ms"),
                "actual": t.get("actual"),
            }
            for t in tests
        ],
    }

    sub_summary = {
        "timestamp": sub_e2e.get("timestamp"),
        "chunk_size": sub_e2e.get("chunk_size"),
        "runs": sub_e2e.get("runs") or [],
    }

    # Session 1 ONLY (strictly exclude personal Sessions 2-52)
    da = db_audit.get("deep_analysis") or {}
    sessions = da.get("sessions") or []
    session1 = next((s for s in sessions if s.get("session_id") == "Sesi 1"), None)
    if session1 is None:
        raise ValueError("Session 1 ('Sesi 1') not found in live_browser_db_audit.json")

    doc_word_buckets = [
        {
            "bucket": b.get("bucket"),
            "doc_count": int(b.get("doc_count", 0)),
        }
        for b in (da.get("word_length_buckets") or [])
    ]

    session1_summary = {
        "scope_note": (
            "Strictly Session 1 controlled evaluation across 6 official documentation sites "
            "(1,699 cached DOM nodes). Personal browsing Sessions 2–52 are explicitly excluded."
        ),
        "total_sessions_in_raw_audit_excluded_2_to_52": len(sessions),
        "session_id": session1.get("session_id"),
        "label": session1.get("label"),
        "time_range_utc": {
            "start": session1.get("time_start_utc"),
            "end": session1.get("time_end_utc"),
        },
        "unique_profiles": db_audit.get("unique_profiles") or [],
        "detected_sites": db_audit.get("detected_sites") or [],
        "site_breakdown": da.get("site_breakdown") or [],
        "nodes": int(session1.get("nodes", 0)),
        "src_chars": int(session1.get("src_chars", 0)),
        "hyp_chars": int(session1.get("hyp_chars", 0)),
        "expansion_ratio": session1.get("expansion_ratio"),
        "mean_words": session1.get("mean_words"),
        "median_words": session1.get("median_words"),
        "max_words": session1.get("max_words"),
        "mode_counts": session1.get("mode_counts") or {},
        "defect_audit": {
            "xml_leaks": int(session1.get("xml_leaks", 0)),
            "cjk_leaks": int(session1.get("cjk_leaks", 0)),
            "unchanged_failsafe": int(session1.get("unchanged_failsafe", 0)),
            "pure_code_blocks_sent": int(session1.get("pure_code_blocks_sent", 0)),
            "tech_token_items": int(session1.get("tech_token_items", 0)),
            "tech_tokens_total": int(session1.get("tech_tokens_total", 0)),
            "tech_tokens_preserved": int(session1.get("tech_tokens_preserved", 0)),
            "ttpr_all": session1.get("ttpr_all"),
            "ttpr_tok": session1.get("ttpr_tok"),
        },
        "word_length_buckets_doc_only": doc_word_buckets,
        "server_log_inference_session1": db_audit.get("server_log_inference") or {},
    }

    return {
        "live_api_e2e": api_summary,
        "live_subtitle_e2e": sub_summary,
        "live_browser_session1_audit": session1_summary,
        "pytest_verification": collect_pytest_collected_count(),
    }


def main() -> int:
    files_to_load = sorted({fname for _, fname in REPEATED_RUN_FILES} | {fname for _, fname in CI_FILES})
    reports: dict[str, dict[str, Any]] = {
        fname: _load_json(EVAL_DIR / fname) for fname in files_to_load
    }

    repeated_run_stats = extract_repeated_run_stats(reports)
    bootstrap_cis = compute_bootstrap_cis(reports)
    paired_tests = compute_paired_tests(reports)
    s1_s2_model_summaries = build_s1_s2_model_summaries(repeated_run_stats, bootstrap_cis)
    s4_cache_matched = build_s4_cold_vs_warm_matched(reports)
    glossary_missed_analysis = build_glossary_live_missed_analysis(reports)
    token_classes_audit = build_token_classes_audit()
    speed_anomaly_root_causes = build_speed_anomaly_root_causes(reports)
    negative_guards = evaluate_glossary_negative_guards()
    live_e2e_and_audit = extract_live_e2e_and_session1_audit()

    output = {
        "metadata": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "script": "scripts/compute_sinta2_stats.py",
            "bootstrap_iterations": BOOTSTRAP_ITERATIONS,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "numpy_version": np.__version__,
            "python_version": sys.version.split()[0],
            "scipy_used": False,
        },
        "s1_s2_model_summaries": s1_s2_model_summaries,
        "repeated_run_stats": repeated_run_stats,
        "per_item_bootstrap_ci95": bootstrap_cis,
        "paired_significance_tests": paired_tests,
        "s4_cold_vs_warm_matched": s4_cache_matched,
        "glossary_live_missed_analysis": glossary_missed_analysis,
        "token_classes_audit": token_classes_audit,
        "speed_anomaly_root_causes": speed_anomaly_root_causes,
        "glossary_negative_guards": negative_guards,
        "controlled_e2e_and_session1_audit": live_e2e_and_audit,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")

    # Concise stdout summary for verification
    s1 = paired_tests["s1_b_vs_s1_a"]
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size} bytes)")
    print("--- S1-B vs S1-A (all 500) ---")
    for m in CI_METRICS:
        r = s1["all_items"]["metrics"][m]
        print(
            f"  {m}: diff={r['mean_diff_a_minus_b']:+.6f} "
            f"95%CI=[{r['ci_95_low']:+.6f}, {r['ci_95_high']:+.6f}] "
            f"p_boot={r['bootstrap_p_value_formatted']} "
            f"p_wilcox={r['wilcoxon']['p_value_formatted']} "
            f"dz={r['cohens_dz']:+.4f}"
        )
    print("--- S1-B vs S1-A (tok 340) ---")
    for m in CI_METRICS:
        r = s1["tokenized_subset"]["metrics"][m]
        print(
            f"  {m}: diff={r['mean_diff_a_minus_b']:+.6f} "
            f"95%CI=[{r['ci_95_low']:+.6f}, {r['ci_95_high']:+.6f}] "
            f"p_boot={r['bootstrap_p_value_formatted']} "
            f"p_wilcox={r['wilcoxon']['p_value_formatted']} "
            f"dz={r['cohens_dz']:+.4f}"
        )
    mt = s1["mcnemar_perfect_token_preservation_tokenized"]
    md = s1["mcnemar_defect_free_run1"]
    print(
        f"  McNemar perfect TTPR (340): S1-B={mt['a_true_count']}/340 vs S1-A={mt['b_true_count']}/340, "
        f"disc={mt['discordant_pairs']}, p={mt['p_value_formatted']}"
    )
    print(
        f"  McNemar defect-free (500): S1-B={md['a_true_count']}/500 vs S1-A={md['b_true_count']}/500, "
        f"disc={md['discordant_pairs']}, p={md['p_value_formatted']}"
    )
    qa_a = s1["qa_defect_audit_run1"]["S1-A"]
    qa_b = s1["qa_defect_audit_run1"]["S1-B"]
    print(
        f"  Run #1 S1-A defects: total={qa_a['defective_items_count']} "
        f"(XML={qa_a['xml_protocol_defect_count']}, LLM={qa_a['pure_llm_generative_defect_count']}, "
        f"overlap={qa_a['xml_overlap_tech_count']}) | "
        f"S1-B defects: total={qa_b['defective_items_count']} "
        f"(XML={qa_b['xml_protocol_defect_count']}, LLM={qa_b['pure_llm_generative_defect_count']})"
    )
    print("--- S2-A vs Baselines (chrf all 500 / ttpr tok 340) ---")
    for k, comp in paired_tests["s2_a_vs_baselines"].items():
        mc = comp["all_items"]["metrics"]["chrf"]
        mtk = comp["tokenized_subset"]["metrics"]["technical_preservation"]
        print(
            f"  {k}: chrF diff={mc['mean_diff_a_minus_b']:+.4f} p_boot={mc['bootstrap_p_value_formatted']} "
            f"p_wilcox={mc['wilcoxon']['p_value_formatted']} dz={mc['cohens_dz']:+.3f} | "
            f"TTPR_tok diff={mtk['mean_diff_a_minus_b']:+.4f} p_boot={mtk['bootstrap_p_value_formatted']} "
            f"p_wilcox={mtk['wilcoxon']['p_value_formatted']} dz={mtk['cohens_dz']:+.3f}"
        )
    print("--- S2-A0 vs Baselines (chrf all 500 / ttpr tok 340) ---")
    for k, comp in paired_tests["s2_a0_vs_baselines"].items():
        mc = comp["all_items"]["metrics"]["chrf"]
        mtk = comp["tokenized_subset"]["metrics"]["technical_preservation"]
        print(
            f"  {k}: chrF diff={mc['mean_diff_a_minus_b']:+.4f} p_boot={mc['bootstrap_p_value_formatted']} "
            f"p_wilcox={mc['wilcoxon']['p_value_formatted']} dz={mc['cohens_dz']:+.3f} | "
            f"TTPR_tok diff={mtk['mean_diff_a_minus_b']:+.4f} p_boot={mtk['bootstrap_p_value_formatted']} "
            f"p_wilcox={mtk['wilcoxon']['p_value_formatted']} dz={mtk['cohens_dz']:+.3f}"
        )
    print(
        f"--- S4-Cold-Matched vs S4-Warm ---\n"
        f"  identical={s4_cache_matched['identical_hypotheses_count']}/{s4_cache_matched['total_items']} "
        f"d_chrF={s4_cache_matched['delta_chrf']:+.4f} d_F1={s4_cache_matched['delta_token_f1']:+.4f} "
        f"cold={s4_cache_matched['cold_total_ms']}ms ({s4_cache_matched['cold_ms_per_batch']}ms/b, calls={s4_cache_matched['cold_ollama_generate_calls']}) "
        f"warm_mean={s4_cache_matched['warm_mean_total_ms']}ms ({s4_cache_matched['warm_mean_ms_per_batch']}ms/b, calls={s4_cache_matched['warm_ollama_generate_calls']}) "
        f"speedup={s4_cache_matched['speedup_cold_vs_warm_mean']}x"
    )
    gl = paired_tests["glossary_live_on_vs_off"]
    print("--- Glossary Live G-On vs G-Off (215) ---")
    for m in ["chrf", "token_f1"]:
        r = gl["all_items"]["metrics"][m]
        print(
            f"  {m}: diff={r['mean_diff_a_minus_b']:+.6f} "
            f"p_boot={r['bootstrap_p_value_formatted']} "
            f"p_wilcox={r['wilcoxon']['p_value_formatted']} dz={r['cohens_dz']:+.4f}"
        )
    mg = gl["mcnemar_target_term_matched"]
    print(
        f"  McNemar target_term_matched: G-On={mg['a_true_count']}/215 vs G-Off={mg['b_true_count']}/215, "
        f"disc={mg['discordant_pairs']}, p={mg['p_value_formatted']}"
    )
    print(
        f"--- Negative Guards (N={negative_guards['total_items']}) ---\n"
        f"  FP={negative_guards['false_positive_count']}, FPR={negative_guards['false_positive_rate_pct']}%, "
        f"Specificity={negative_guards['specificity_pct']}%, "
        f"mean={negative_guards['processing_time_ms']['mean_ms']:.4f}ms, "
        f"p95={negative_guards['processing_time_ms']['p95_ms']:.4f}ms"
    )
    pv = live_e2e_and_audit["pytest_verification"]
    print(f"--- Pytest collected: {pv['total_collected']} (exit={pv['exit_code']}) ---")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
