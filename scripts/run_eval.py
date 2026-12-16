"""Evaluation runner and pure-Python metrics for Mars Web Translator AI.

Supports:
- ``--offline``: validates golden dataset references against the backend
  sanitization, QA pipeline, and glossary rules while computing baseline metrics.
- ``--live``: translates evaluation samples through ``TranslatorService`` and
  local Ollama, measuring latency percentiles, chrF, Token F1, technical token
  preservation, fallback rate, and QA rejection rate.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from eval_core.cli_format import build_arg_parser, format_eval_summary  # noqa: E402
from eval_core.dataset_io import (  # noqa: E402
    DEFAULT_DATASET_PATH,
    EvalRecord,
    _strip_translate_prefix,
    load_eval_dataset,
    parse_eval_record,
    resolve_dataset_path,
)
from eval_core.metrics import (  # noqa: E402
    REPO_ROOT,
    SERVER_DIR,
    _ensure_server_on_path,
    _summarize_metrics,
    compute_chrf,
    compute_percentile,
    compute_target_term_accuracy,
    compute_technical_preservation,
    compute_token_f1,
    extract_technical_tokens,
    has_prompt_leak,
)
from eval_core.runners import (  # noqa: E402
    _REPEAT_STAT_KEYS,
    _compute_repeated_stats,
    run_live_eval,
    run_live_eval_async,
    run_offline_eval,
)
from eval_core.vram_monitor import (  # noqa: E402
    _VramMonitor,
    query_nvidia_smi_vram,
    query_ollama_process_vram_mb,
)


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    # Resolve runners via module globals so monkeypatch.setattr("run_eval.run_live_eval", ...) works.
    if args.offline:
        report = run_offline_eval(
            dataset_path=args.dataset,
            limit=args.limit,
            model=args.model,
            disable_glossary=args.no_glossary,
        )
    else:
        report = run_live_eval(
            dataset_path=args.dataset,
            limit=args.limit,
            model=args.model,
            batch_size=args.batch_size,
            use_cache=args.use_cache,
            disable_qa_glossary=args.no_qa_glossary,
            temperature=args.temperature,
            top_p=args.top_p,
            warmup_batches=args.warmup_batches,
            repeats=args.repeats,
            keep_xml_unescape=args.keep_xml_unescape,
            qa_mode=args.qa_mode,
            disable_glossary=args.no_glossary,
            shuffle_seed=args.shuffle_seed,
        )

    print(format_eval_summary(report))

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nReport written to {output_path}")

    if args.strict and report.get("qa_rejected_count", 0) > 0:
        return 1
    return 0


__all__ = [
    "DEFAULT_DATASET_PATH",
    "EvalRecord",
    "REPO_ROOT",
    "SERVER_DIR",
    "_REPEAT_STAT_KEYS",
    "_VramMonitor",
    "_compute_repeated_stats",
    "_ensure_server_on_path",
    "_strip_translate_prefix",
    "_summarize_metrics",
    "build_arg_parser",
    "compute_chrf",
    "compute_percentile",
    "compute_target_term_accuracy",
    "compute_technical_preservation",
    "compute_token_f1",
    "extract_technical_tokens",
    "format_eval_summary",
    "has_prompt_leak",
    "load_eval_dataset",
    "main",
    "parse_eval_record",
    "query_nvidia_smi_vram",
    "query_ollama_process_vram_mb",
    "resolve_dataset_path",
    "run_live_eval",
    "run_live_eval_async",
    "run_offline_eval",
    "time",
]


if __name__ == "__main__":
    raise SystemExit(main())
