"""CLI argument parser and summary formatting helpers for run_eval.py."""

from __future__ import annotations

import argparse
from typing import Any

from eval_core.dataset_io import DEFAULT_DATASET_PATH


def format_eval_summary(report: dict[str, Any]) -> str:
    """Format a human-readable evaluation summary for CLI output."""
    mode = report["mode"]
    lines = [
        f"=== Mars Web Translator AI Eval ({mode.upper()}) ===",
        f"Dataset                  : {report['dataset']}",
        f"Model                    : {report['model']}",
        f"Total items              : {report['total_items']}",
        f"Mean chrF                : {report['mean_chrf']:.2f}",
        f"Mean Token F1            : {report['mean_token_f1']:.2f}",
        f"Tech preservation (all)  : {report['mean_technical_preservation']:.4f}",
        (
            "Tech preservation (toks) : "
            f"{report['mean_technical_preservation_with_tokens']:.4f} "
            f"({report['technical_token_items']} items)"
        ),
        f"Prompt leaks             : {report['prompt_leak_count']}",
        f"QA accepted              : {report['qa_accepted_count']}",
        f"QA unchanged             : {report['qa_unchanged_count']}",
    ]

    if report.get("target_term_total", 0) > 0:
        lines.append(
            "Target term accuracy     : "
            f"{report['target_term_matched']}/{report['target_term_total']} "
            f"({report['target_term_accuracy_pct']:.2f}%)"
        )
    lines.append(f"Token regressions        : {report.get('token_regression_count', 0)}")

    if mode == "offline":
        lines.extend(
            [
                f"QA rejected              : {report['qa_rejected_count']} ({report['qa_rejection_rate']:.2f}%)",
                f"QA pass rate             : {report['qa_pass_rate']:.2f}%",
                f"Glossary enabled         : {report.get('glossary_enabled', True)}",
                f"Glossary changed         : {report['glossary_changed_count']}",
                f"Sanitize changed         : {report['sanitize_changed_count']}",
                f"Source skipped as ID     : {report['skip_translation_count']}",
            ]
        )
    else:
        qa_mode_val = report.get(
            "qa_mode", "mask" if report.get("qa_glossary_enabled", True) else "off"
        )
        qa_mode = f"{qa_mode_val.upper()}" if report.get("qa_glossary_enabled", True) else "OFF (raw)"
        if not report.get("qa_glossary_enabled", True) and report.get(
            "keep_xml_unescape", False
        ):
            qa_mode += " + keep_xml_unescape"
        vram_mb = report.get("gpu_vram_mb")
        gpu_pct = report.get("gpu_percent", 0)
        vram_str = (
            f"{vram_mb:.1f} MiB ({gpu_pct}% layer offload GPU)"
            if vram_mb is not None
            else "N/A"
        )
        init_rej = report.get("initial_qa_rejected_count", 0)
        init_rej_rate = report.get("initial_qa_rejection_rate", 0.0)
        final_fs = report.get("final_failsafe_count", report.get("qa_rejected_count", 0))
        final_fs_rate = report.get(
            "final_failsafe_rate", report.get("qa_rejection_rate", 0.0)
        )
        glossary_hits = report.get("glossary_changed_count", 0)
        lines.extend(
            [
                f"Initial QA rejects       : {init_rej} ({init_rej_rate:.2f}%)",
                f"Final fail-safe          : {final_fs} ({final_fs_rate:.2f}%)",
                f"Glossary enabled / hits  : {report.get('glossary_enabled', True)} / {glossary_hits}",
                f"QA Mode                  : {qa_mode}",
                f"Temperature / Top-p      : {report.get('temperature')} / {report.get('top_p')}",
                f"Warmup batches           : {report.get('warmup_batches', 0)}",
            ]
        )
        if report.get("shuffle_seed") is not None:
            lines.append(f"Shuffle seed             : {report['shuffle_seed']}")
        lines.extend(
            [
                f"Batch size / count       : {report['batch_size']} / {report['batch_count']}",
                f"Total elapsed            : {report['total_elapsed_s']:.2f}s",
                f"Throughput               : {report.get('segments_per_sec', 0.0):.2f} seg/s | {report.get('tokens_per_sec', 0.0):.1f} tok/s",
                f"Ollama VRAM (size_vram)  : {vram_str}",
            ]
        )
        proc_vram = report.get("ollama_process_vram_mb")
        total_vram = report.get("gpu_vram_total_mb")
        if proc_vram is not None:
            proc_pct = report.get("ollama_process_vram_pct")
            if total_vram and proc_pct is not None:
                lines.append(
                    f"Ollama Process VRAM      : {proc_vram:.1f} MiB / {total_vram:.1f} MiB ({proc_pct:.1f}% total VRAM)"
                )
            else:
                lines.append(f"Ollama Process VRAM      : {proc_vram:.1f} MiB")
        nv_peak = report.get("nvidia_vram_peak_mb")
        nv_mean = report.get("nvidia_vram_mean_mb")
        if nv_peak is not None:
            peak_pct = report.get("gpu_vram_util_peak_pct")
            base_mb = report.get("nvidia_vram_baseline_mb")
            mean_str = f"{nv_mean:.1f}" if nv_mean is not None else "N/A"
            tot_str = f" / {total_vram:.1f} MiB" if total_vram else " MiB"
            pct_str = f"{peak_pct:.1f}% VRAM" if peak_pct is not None else "N/A"
            base_str = f"; baseline {base_mb:.1f} MiB" if base_mb is not None else ""
            lines.append(
                f"GPU Total VRAM (nv-smi)  : avg {mean_str} MiB | peak {nv_peak:.1f}{tot_str} ({pct_str}{base_str})"
            )
        lines.extend(
            [
                f"Request latency p50/p95  : {report['latency_p50_ms']:.1f}ms / {report['latency_p95_ms']:.1f}ms",
                (
                    "Per-item latency p50/p95 : "
                    f"{report['per_item_latency_p50_ms']:.1f}ms / "
                    f"{report['per_item_latency_p95_ms']:.1f}ms"
                ),
                f"Batch fallback calls     : {report['fallback_calls']} ({report['fallback_rate']:.2f}%)",
            ]
        )
        repeated_stats = report.get("repeated_stats")
        if report.get("repeats", 1) > 1 and isinstance(repeated_stats, dict):
            lines.append(f"Repeated runs (n={report['repeats']}) mean ± SD:")
            for metric_label, key, unit in (
                ("Total elapsed", "total_elapsed_s", "s"),
                ("Batch p50", "latency_p50_ms", "ms"),
                ("Batch p95", "latency_p95_ms", "ms"),
                ("Item p50", "per_item_latency_p50_ms", "ms"),
                ("Item p95", "per_item_latency_p95_ms", "ms"),
                ("Throughput seg/s", "segments_per_sec", "seg/s"),
                ("Throughput tok/s", "tokens_per_sec", "tok/s"),
                ("Mean chrF", "mean_chrf", ""),
                ("Mean Token F1", "mean_token_f1", ""),
            ):
                stat = repeated_stats.get(key)
                if stat:
                    suffix = f" {unit}" if unit else ""
                    lines.append(
                        f"  - {metric_label:<18}: {stat['mean']:.2f} ± {stat['sd']:.2f}{suffix}"
                    )

    rejected = report.get("rejected_items", [])
    if rejected:
        lines.append("")
        lines.append(f"Rejected items ({len(rejected)}):")
        for item in rejected[:10]:
            lines.append(
                f"  - [{item['id']}] {item['feedback']} | src={item['source']!r} | ref={item['reference']!r}"
            )
        if len(rejected) > 10:
            lines.append(f"  ... and {len(rejected) - 10} more")

    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run offline or live evaluation against the Mars Web Translator golden dataset."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--offline",
        action="store_true",
        help="Validate reference translations against backend QA pipeline and glossary.",
    )
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Translate dataset items via TranslatorService against local Ollama.",
    )
    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET_PATH),
        help="Path to JSONL evaluation dataset (default: dataset/eval/eval.jsonl).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of dataset items to evaluate.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional path to save full JSON evaluation report.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional Ollama model name override.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10,
        help="Batch size per translate_batch call in --live mode (default: 10).",
    )
    parser.add_argument(
        "--use-cache",
        action="store_true",
        help="Reuse production SQLite cache during --live evaluation (disabled by default).",
    )
    parser.add_argument(
        "--no-qa-glossary",
        action="store_true",
        help="Disable sanitization, QA pipeline, and glossary rewrites in --live mode (maps to --qa-mode off).",
    )
    parser.add_argument(
        "--qa-mode",
        choices=("off", "base", "mask"),
        default="mask",
        help="QA pipeline mode in --live mode: off, base (no operator spacing/code masking), or mask (full QA-Mask).",
    )
    parser.add_argument(
        "--no-glossary",
        action="store_true",
        help="Skip GlossaryService.apply in --offline or --live mode while keeping QA active (G-Off).",
    )
    parser.add_argument(
        "--keep-xml-unescape",
        action="store_true",
        help="When combined with --no-qa-glossary, selectively unescape &lt;/&gt;/&amp; when <, >, & appear in source.",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Optional Ollama sampling temperature override in --live mode (e.g., 0.0).",
    )
    parser.add_argument(
        "--top-p",
        type=float,
        default=None,
        help="Optional Ollama nucleus sampling top-p override in --live mode.",
    )
    parser.add_argument(
        "--warmup-batches",
        type=int,
        default=0,
        help="Number of untimed warm-up batches before timed --live measurement (default: 0).",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=1,
        help="Number of independent timed --live passes to run and aggregate (default: 1).",
    )
    parser.add_argument(
        "--shuffle-seed",
        type=int,
        default=None,
        help="Optional PRNG base seed for per-repeat record shuffling in --live mode (uses seed + repeat_idx).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any QA rejections occur.",
    )
    return parser
