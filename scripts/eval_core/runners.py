"""Offline and live evaluation runners for Mars Web Translator AI."""

from __future__ import annotations

import asyncio
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time
from typing import Any

from eval_core.dataset_io import (
    DEFAULT_DATASET_PATH,
    load_eval_dataset,
    resolve_dataset_path,
)
from eval_core.metrics import (
    _ensure_server_on_path,
    _summarize_metrics,
    compute_chrf,
    compute_percentile,
    compute_technical_preservation,
    compute_token_f1,
    extract_technical_tokens,
    has_prompt_leak,
)
from eval_core.vram_monitor import (
    _VramMonitor,
    query_nvidia_smi_vram,
    query_ollama_process_vram_mb,
)

_REPEAT_STAT_KEYS: tuple[str, ...] = (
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
)


def _resolve_hook(attr: str, fallback: Any) -> Any:
    mod = sys.modules.get("run_eval")
    if mod is not None and hasattr(mod, attr):
        return getattr(mod, attr)
    return fallback


def run_offline_eval(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
    disable_glossary: bool = False,
) -> dict[str, Any]:
    """Run offline evaluation of golden references against QA and glossary rules."""
    _ensure_server_on_path()
    from app.services.glossary_service import GlossaryService
    from app.services.translator_service import (
        TranslatorService,
        UNCHANGED_RESULT_FEEDBACK,
    )
    from app.utils.language_detector import should_skip_translation

    resolved_path = resolve_dataset_path(dataset_path)
    records = load_eval_dataset(resolved_path, limit=limit)

    GlossaryService.reload()
    orig_glossary_descriptor = GlossaryService.__dict__["apply"]
    service = TranslatorService(model=model)

    item_results: list[dict[str, Any]] = []
    rejected_items: list[dict[str, Any]] = []
    glossary_changed_items: list[dict[str, Any]] = []

    qa_accepted_count = 0
    qa_unchanged_count = 0
    qa_rejected_count = 0
    glossary_changed_count = 0
    sanitize_changed_count = 0
    skip_translation_count = 0
    ref_tech_scores: list[float] = []

    try:
        if disable_glossary:
            setattr(GlossaryService, "apply", staticmethod(lambda text, *args, **kwargs: text))

        for rec in records:
            skip_source = should_skip_translation(rec.source)
            if skip_source:
                skip_translation_count += 1

            glossary_only = GlossaryService.apply(rec.reference, source_text=rec.source)
            if glossary_only != rec.reference:
                glossary_changed_count += 1
                glossary_changed_items.append(
                    {
                        "id": rec.id,
                        "source": rec.source,
                        "reference": rec.reference,
                        "glossary_applied": glossary_only,
                    }
                )

            sanitized = service._sanitize_model_output(
                original_text=rec.source,
                translated_text=rec.reference,
            )
            if sanitized != rec.reference.strip():
                sanitize_changed_count += 1

            validated, feedback = service._run_qa_pipeline(rec.source, sanitized)

            if feedback is None and validated is not None:
                qa_status = "accepted"
                qa_accepted_count += 1
                hypothesis = validated
            elif feedback == UNCHANGED_RESULT_FEEDBACK:
                qa_status = "unchanged"
                qa_unchanged_count += 1
                hypothesis = rec.source
            else:
                qa_status = "rejected"
                qa_rejected_count += 1
                hypothesis = rec.source
                rejected_items.append(
                    {
                        "id": rec.id,
                        "source": rec.source,
                        "reference": rec.reference,
                        "feedback": feedback,
                    }
                )

            eval_ref = (
                rec.expected_glossary_target
                if rec.expected_glossary_target is not None
                else rec.reference
            )
            src_tech_tokens = extract_technical_tokens(rec.source)
            chrf = compute_chrf(eval_ref, hypothesis)
            token_f1 = compute_token_f1(eval_ref, hypothesis)
            tech_pres = compute_technical_preservation(rec.source, hypothesis)
            ref_tech_pres = compute_technical_preservation(rec.source, eval_ref)
            ref_tech_scores.append(ref_tech_pres)
            leak = has_prompt_leak(hypothesis)

            item_results.append(
                {
                    "id": rec.id,
                    "source": rec.source,
                    "reference": rec.reference,
                    "expected_glossary_target": rec.expected_glossary_target,
                    "target_term": rec.target_term,
                    "target_term_matched": bool(
                        rec.target_term and rec.target_term in hypothesis
                    )
                    if rec.target_term
                    else None,
                    "hypothesis": hypothesis,
                    "qa_status": qa_status,
                    "qa_feedback": feedback,
                    "glossary_changed": glossary_only != rec.reference,
                    "skipped_by_detector": skip_source,
                    "chrf": round(chrf, 4),
                    "token_f1": round(token_f1, 4),
                    "technical_token_count": len(src_tech_tokens),
                    "technical_preservation": round(tech_pres, 4),
                    "reference_technical_preservation": round(ref_tech_pres, 4),
                    "prompt_leak": leak,
                }
            )
    finally:
        setattr(GlossaryService, "apply", orig_glossary_descriptor)

    total = len(records)
    summary = _summarize_metrics(records, item_results)
    summary.update(
        {
            "mode": "offline",
            "dataset": str(resolved_path),
            "model": service.model,
            "glossary_enabled": not disable_glossary,
            "qa_accepted_count": qa_accepted_count,
            "qa_unchanged_count": qa_unchanged_count,
            "qa_rejected_count": qa_rejected_count,
            "qa_pass_rate": round(
                ((qa_accepted_count + qa_unchanged_count) / total) * 100.0, 2
            )
            if total
            else 0.0,
            "qa_rejection_rate": round((qa_rejected_count / total) * 100.0, 2)
            if total
            else 0.0,
            "glossary_changed_count": glossary_changed_count,
            "sanitize_changed_count": sanitize_changed_count,
            "skip_translation_count": skip_translation_count,
            "reference_technical_preservation": round(
                sum(ref_tech_scores) / total, 4
            )
            if total
            else 0.0,
            "rejected_items": rejected_items,
            "glossary_changed_items": glossary_changed_items,
            "items": item_results,
        }
    )
    return summary


def _compute_repeated_stats(
    run_summaries: list[dict[str, Any]],
) -> dict[str, dict[str, float]]:
    """Compute mean, sample SD, population SD, min, and max across repeated runs."""
    stats: dict[str, dict[str, float]] = {}
    for key in _REPEAT_STAT_KEYS:
        vals = [float(run[key]) for run in run_summaries if key in run]
        if not vals:
            continue
        mean_val = statistics.mean(vals)
        sample_sd = statistics.stdev(vals) if len(vals) >= 2 else 0.0
        pop_sd = statistics.pstdev(vals)
        stats[key] = {
            "mean": round(mean_val, 4),
            "sd": round(sample_sd, 4),
            "population_sd": round(pop_sd, 4),
            "min": round(min(vals), 4),
            "max": round(max(vals), 4),
        }
    return stats


async def run_live_eval_async(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
    batch_size: int = 10,
    use_cache: bool = False,
    disable_qa_glossary: bool = False,
    temperature: float | None = None,
    top_p: float | None = None,
    warmup_batches: int = 0,
    repeats: int = 1,
    keep_xml_unescape: bool = False,
    qa_mode: str = "mask",
    disable_glossary: bool = False,
    shuffle_seed: int | None = None,
) -> dict[str, Any]:
    """Run live evaluation via TranslatorService against local Ollama."""
    _ensure_server_on_path()
    from app.clients.ollama_client import OllamaClient
    from app.core.config import settings
    from app.schemas.translate import OllamaOptionsPayload, TranslateItem
    from app.services import cache_service as cache_module
    from app.services import translator_service as ts_module
    from app.services.cache_service import TranslationCacheService
    from app.services.glossary_service import GlossaryService
    from app.services.model_service import get_active_model
    from app.services.translator_service import (
        TranslatorService,
        UNCHANGED_RESULT_FEEDBACK,
    )

    if batch_size < 1 or batch_size > settings.MAX_BATCH_ITEMS:
        raise ValueError(
            f"batch_size must be between 1 and {settings.MAX_BATCH_ITEMS}"
        )
    if warmup_batches < 0:
        raise ValueError("warmup_batches must be >= 0")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")

    normalized_qa_mode = qa_mode.strip().lower()
    if normalized_qa_mode not in ("off", "base", "mask"):
        raise ValueError("qa_mode must be one of: off, base, mask")
    if disable_qa_glossary:
        normalized_qa_mode = "off"

    qa_active = normalized_qa_mode != "off"
    glossary_active = qa_active and not disable_glossary

    options = (
        OllamaOptionsPayload(temperature=temperature, top_p=top_p)
        if (temperature is not None or top_p is not None)
        else None
    )

    resolved_path = resolve_dataset_path(dataset_path)
    records = load_eval_dataset(resolved_path, limit=limit)
    active_model = model or get_active_model()

    GlossaryService.reload()
    original_db_path = cache_module._DB_PATH
    temp_dir: tempfile.TemporaryDirectory[str] | None = None

    orig_glossary_descriptor = GlossaryService.__dict__["apply"]
    orig_glossary_apply = GlossaryService.apply
    orig_restore_spans = ts_module._restore_inline_code_spans
    orig_norm_spacing = ts_module._normalize_code_spacing
    orig_mask_code = ts_module._mask_inline_code

    try:
        await TranslationCacheService.close()
        if not use_cache:
            temp_dir = tempfile.TemporaryDirectory(prefix="mars_eval_cache_")
            cache_module._DB_PATH = Path(temp_dir.name) / "eval_cache.db"

        await TranslationCacheService.initialize()

        if normalized_qa_mode == "base":
            ts_module._restore_inline_code_spans = (  # type: ignore[assignment]
                lambda original_text, translated_text: translated_text
            )
            ts_module._normalize_code_spacing = (  # type: ignore[assignment]
                lambda code: code.strip()
            )
            ts_module._mask_inline_code = (  # type: ignore[assignment]
                lambda text: (text, {})
            )

        service = TranslatorService(model=active_model)
        qa_events_by_source: dict[str, list[str | None]] = {}
        glossary_changed_by_source: dict[str, bool] = {}
        fallback_calls = 0
        total_eval_tokens = 0
        total_eval_duration_ns = 0
        ollama_generate_calls = 0
        initial_qa_rejected_count = 0
        glossary_changed_count = 0

        orig_qa = service._run_qa_pipeline
        orig_sanitize = service._sanitize_model_output
        orig_individual = service._translate_items_individually
        orig_generate = service.ollama_client.generate

        def tracked_qa(
            original_text: str,
            translated_text: str | None,
            *args: Any,
            **kwargs: Any,
        ) -> tuple[str | None, str | None]:
            last_glossary_changed = False

            def tracked_glossary_apply(text: str, *g_args: Any, **g_kwargs: Any) -> str:
                nonlocal last_glossary_changed
                if not glossary_active:
                    return text
                result = orig_glossary_apply(text, *g_args, **g_kwargs)
                if result != text:
                    last_glossary_changed = True
                return result

            setattr(GlossaryService, "apply", staticmethod(tracked_glossary_apply))
            try:
                validated, feedback = orig_qa(original_text, translated_text, *args, **kwargs)
            finally:
                setattr(GlossaryService, "apply", orig_glossary_descriptor)

            qa_events_by_source.setdefault(original_text, []).append(feedback)
            if feedback is None and validated is not None:
                glossary_changed_by_source[original_text] = last_glossary_changed
            return validated, feedback

        def raw_sanitize(original_text: str, translated_text: str) -> str | None:
            cleaned = (translated_text or "").strip()
            if not cleaned:
                return None
            if keep_xml_unescape:
                if "<" in original_text:
                    cleaned = cleaned.replace("&lt;", "<")
                if ">" in original_text:
                    cleaned = cleaned.replace("&gt;", ">")
                if "&" in original_text:
                    cleaned = cleaned.replace("&amp;", "&")
            return cleaned or None

        def raw_qa_passthrough(
            original_text: str,
            translated_text: str | None,
            *args: Any,
            **kwargs: Any,
        ) -> tuple[str | None, str | None]:
            candidate = (translated_text or "").strip() or None
            qa_events_by_source.setdefault(original_text, []).append(None)
            return candidate, None

        async def tracked_individual(
            items: list[TranslateItem],
            mode: str,
            options: Any = None,
        ) -> dict[str, str]:
            nonlocal fallback_calls
            fallback_calls += 1
            return await orig_individual(items=items, mode=mode, options=options)

        async def tracked_generate(*args: Any, **kwargs: Any) -> str:
            nonlocal total_eval_tokens, total_eval_duration_ns, ollama_generate_calls
            result = await orig_generate(*args, **kwargs)
            ollama_generate_calls += 1
            stats = getattr(service.ollama_client, "last_generate_stats", None)
            if isinstance(stats, dict):
                ev_cnt = stats.get("eval_count")
                ev_dur = stats.get("eval_duration_ns")
                if isinstance(ev_cnt, int) and ev_cnt > 0:
                    total_eval_tokens += ev_cnt
                if isinstance(ev_dur, int) and ev_dur > 0:
                    total_eval_duration_ns += ev_dur
            return result

        if not qa_active:
            service._sanitize_model_output = raw_sanitize  # type: ignore[method-assign]
            service._run_qa_pipeline = raw_qa_passthrough  # type: ignore[method-assign]
        else:
            service._run_qa_pipeline = tracked_qa  # type: ignore[method-assign]
        service._translate_items_individually = tracked_individual  # type: ignore[method-assign]
        service.ollama_client.generate = tracked_generate  # type: ignore[method-assign]

        async def _reset_eval_state() -> None:
            nonlocal fallback_calls, total_eval_tokens, total_eval_duration_ns
            nonlocal ollama_generate_calls, initial_qa_rejected_count, glossary_changed_count
            qa_events_by_source.clear()
            glossary_changed_by_source.clear()
            fallback_calls = 0
            total_eval_tokens = 0
            total_eval_duration_ns = 0
            ollama_generate_calls = 0
            initial_qa_rejected_count = 0
            glossary_changed_count = 0
            if not use_cache:
                await service.cache.clear()

        pre_gpu_info: dict[str, Any] = {}
        try:
            raw_pre = await service.ollama_client.get_model_gpu_info(service.model)
            if isinstance(raw_pre, dict):
                pre_gpu_info = raw_pre
        except Exception:
            pass
        model_preloaded = bool(pre_gpu_info.get("on_gpu", False))
        smi_probe = _resolve_hook("query_nvidia_smi_vram", query_nvidia_smi_vram)
        baseline_smi = smi_probe()
        baseline_vram_mb = baseline_smi["used_mb"] if baseline_smi else None

        if warmup_batches > 0 and records:
            for w_idx in range(warmup_batches):
                if w_idx > 0 and not use_cache:
                    await service.cache.clear()
                warmup_records = [
                    records[j % len(records)] for j in range(batch_size)
                ]
                warmup_items = [
                    TranslateItem(id=f"__warmup_{w_idx}_{j}_{rec.id}", text=rec.source)
                    for j, rec in enumerate(warmup_records)
                ]
                await service.translate_batch(
                    warmup_items, mode="translate", options=options
                )
            await _reset_eval_state()

        run_summaries: list[dict[str, Any]] = []
        final_summary: dict[str, Any] = {}
        vram_monitor_cls = _resolve_hook("_VramMonitor", _VramMonitor)
        proc_vram_probe = _resolve_hook(
            "query_ollama_process_vram_mb", query_ollama_process_vram_mb
        )

        for repeat_idx in range(repeats):
            if repeat_idx > 0:
                await _reset_eval_state()

            run_seed = shuffle_seed + repeat_idx if shuffle_seed is not None else None
            run_records = list(records)
            if run_seed is not None:
                random.Random(run_seed).shuffle(run_records)

            request_latencies_ms: list[float] = []
            per_item_latencies_ms: list[float] = []
            per_item_latency_by_id: dict[str, float] = {}
            translations: dict[str, str] = {}
            vram_monitor = vram_monitor_cls(interval_s=1.0)
            vram_monitor.start()
            eval_start = time.perf_counter()

            try:
                for start in range(0, len(run_records), batch_size):
                    batch_records = run_records[start : start + batch_size]
                    batch_items = [
                        TranslateItem(id=rec.id, text=rec.source) for rec in batch_records
                    ]
                    t0 = time.perf_counter()
                    batch_output = await service.translate_batch(
                        batch_items, mode="translate", options=options
                    )
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    request_latencies_ms.append(elapsed_ms)
                    amortized_ms = elapsed_ms / len(batch_records)
                    per_item_latencies_ms.extend([amortized_ms] * len(batch_records))
                    for rec in batch_records:
                        per_item_latency_by_id[rec.id] = amortized_ms
                    translations.update(batch_output)

                total_elapsed_s = time.perf_counter() - eval_start
            finally:
                vram_stats = vram_monitor.stop()

            gpu_info: dict[str, int | bool | None] = {
                "on_gpu": False,
                "size_bytes": None,
                "vram_bytes": None,
                "gpu_percent": 0,
            }
            try:
                raw_gpu = await service.ollama_client.get_model_gpu_info(service.model)
                if isinstance(raw_gpu, dict) and "on_gpu" in raw_gpu:
                    gpu_info = raw_gpu
            except Exception:
                pass

            ollama_proc_vram_mb = proc_vram_probe()

            vram_bytes = gpu_info.get("vram_bytes")
            vram_mb = (
                round(vram_bytes / (1024 * 1024), 1)
                if isinstance(vram_bytes, int) and vram_bytes > 0
                else None
            )
            gpu_vram_total_mb = vram_stats.get("total_mb") or (
                baseline_smi["total_mb"] if baseline_smi else None
            )
            nvidia_vram_mean_mb = vram_stats.get("mean_mb")
            nvidia_vram_peak_mb = vram_stats.get("peak_mb")
            nvidia_vram_delta_peak_mb = (
                round(max(0.0, float(nvidia_vram_peak_mb) - float(baseline_vram_mb)), 1)
                if (
                    not model_preloaded
                    and nvidia_vram_peak_mb is not None
                    and baseline_vram_mb is not None
                )
                else None
            )
            gpu_vram_util_mean_pct = (
                round((float(nvidia_vram_mean_mb) / float(gpu_vram_total_mb)) * 100.0, 1)
                if (nvidia_vram_mean_mb is not None and gpu_vram_total_mb)
                else None
            )
            gpu_vram_util_peak_pct = (
                round((float(nvidia_vram_peak_mb) / float(gpu_vram_total_mb)) * 100.0, 1)
                if (nvidia_vram_peak_mb is not None and gpu_vram_total_mb)
                else None
            )
            ollama_process_vram_pct = (
                round((float(ollama_proc_vram_mb) / float(gpu_vram_total_mb)) * 100.0, 1)
                if (ollama_proc_vram_mb is not None and gpu_vram_total_mb)
                else None
            )
            total_eval_duration_s = (
                total_eval_duration_ns / 1_000_000_000
                if total_eval_duration_ns > 0
                else 0.0
            )
            tokens_per_sec = (
                round(total_eval_tokens / total_eval_duration_s, 2)
                if total_eval_duration_s > 0
                else 0.0
            )

            item_results: list[dict[str, Any]] = []
            rejected_items: list[dict[str, Any]] = []
            qa_accepted_count = 0
            qa_unchanged_count = 0
            qa_rejected_count = 0

            for rec in records:
                hypothesis = translations.get(rec.id, rec.source)
                events = qa_events_by_source.get(rec.source, [])
                first_feedback = events[0] if events else None
                last_feedback = events[-1] if events else None

                if (
                    first_feedback is not None
                    and first_feedback != UNCHANGED_RESULT_FEEDBACK
                ):
                    initial_qa_rejected_count += 1

                glossary_changed = False
                if not events:
                    qa_status = "skipped_or_cached"
                elif last_feedback is None:
                    qa_status = "accepted"
                    qa_accepted_count += 1
                    glossary_changed = bool(
                        glossary_changed_by_source.get(rec.source, False)
                    )
                    if glossary_changed:
                        glossary_changed_count += 1
                elif last_feedback == UNCHANGED_RESULT_FEEDBACK:
                    qa_status = "unchanged"
                    qa_unchanged_count += 1
                else:
                    qa_status = "rejected"
                    qa_rejected_count += 1
                    rejected_items.append(
                        {
                            "id": rec.id,
                            "source": rec.source,
                            "reference": rec.reference,
                            "hypothesis": hypothesis,
                            "feedback": last_feedback,
                        }
                    )

                eval_ref = (
                    rec.expected_glossary_target
                    if rec.expected_glossary_target is not None
                    else rec.reference
                )
                src_tech_tokens = extract_technical_tokens(rec.source)
                chrf = compute_chrf(eval_ref, hypothesis)
                token_f1 = compute_token_f1(eval_ref, hypothesis)
                tech_pres = compute_technical_preservation(rec.source, hypothesis)
                leak = has_prompt_leak(hypothesis)

                item_results.append(
                    {
                        "id": rec.id,
                        "source": rec.source,
                        "reference": rec.reference,
                        "expected_glossary_target": rec.expected_glossary_target,
                        "target_term": rec.target_term,
                        "target_term_matched": bool(
                            rec.target_term and rec.target_term in hypothesis
                        )
                        if rec.target_term
                        else None,
                        "hypothesis": hypothesis,
                        "qa_status": qa_status,
                        "qa_feedback": last_feedback,
                        "glossary_changed": glossary_changed,
                        "latency_ms": round(per_item_latency_by_id.get(rec.id, 0.0), 2),
                        "chrf": round(chrf, 4),
                        "token_f1": round(token_f1, 4),
                        "technical_token_count": len(src_tech_tokens),
                        "technical_preservation": round(tech_pres, 4),
                        "prompt_leak": leak,
                    }
                )

            total = len(records)
            batch_count = len(request_latencies_ms)
            final_failsafe_rate = (
                round((qa_rejected_count / total) * 100.0, 2) if total else 0.0
            )
            initial_qa_rejection_rate = (
                round((initial_qa_rejected_count / total) * 100.0, 2) if total else 0.0
            )
            summary = _summarize_metrics(records, item_results)
            summary.update(
                {
                    "mode": "live",
                    "dataset": str(resolved_path),
                    "model": service.model,
                    "qa_mode": normalized_qa_mode,
                    "qa_glossary_enabled": qa_active,
                    "glossary_enabled": glossary_active,
                    "keep_xml_unescape": bool(keep_xml_unescape),
                    "temperature": temperature,
                    "top_p": top_p,
                    "warmup_batches": warmup_batches,
                    "repeats": repeats,
                    "shuffle_seed": shuffle_seed,
                    "batch_size": batch_size,
                    "batch_count": batch_count,
                    "total_elapsed_s": round(total_elapsed_s, 3),
                    "segments_per_sec": round(total / total_elapsed_s, 3)
                    if total_elapsed_s > 0
                    else 0.0,
                    "total_eval_tokens": total_eval_tokens,
                    "total_eval_duration_s": round(total_eval_duration_s, 3),
                    "tokens_per_sec": tokens_per_sec,
                    "ollama_generate_calls": ollama_generate_calls,
                    "gpu_on_gpu": bool(gpu_info.get("on_gpu", False)),
                    "gpu_size_bytes": gpu_info.get("size_bytes"),
                    "gpu_vram_bytes": vram_bytes,
                    "gpu_vram_mb": vram_mb,
                    "gpu_percent": gpu_info.get("gpu_percent", 0),
                    "gpu_vram_total_mb": gpu_vram_total_mb,
                    "nvidia_vram_baseline_mb": baseline_vram_mb,
                    "nvidia_vram_mean_mb": nvidia_vram_mean_mb,
                    "nvidia_vram_peak_mb": nvidia_vram_peak_mb,
                    "nvidia_vram_delta_peak_mb": nvidia_vram_delta_peak_mb,
                    "gpu_vram_util_mean_pct": gpu_vram_util_mean_pct,
                    "gpu_vram_util_peak_pct": gpu_vram_util_peak_pct,
                    "ollama_process_vram_mb": ollama_proc_vram_mb,
                    "ollama_process_vram_pct": ollama_process_vram_pct,
                    "vram_model_preloaded": model_preloaded,
                    "latency_p50_ms": round(
                        compute_percentile(request_latencies_ms, 50.0), 2
                    ),
                    "latency_p95_ms": round(
                        compute_percentile(request_latencies_ms, 95.0), 2
                    ),
                    "per_item_latency_p50_ms": round(
                        compute_percentile(per_item_latencies_ms, 50.0), 2
                    ),
                    "per_item_latency_p95_ms": round(
                        compute_percentile(per_item_latencies_ms, 95.0), 2
                    ),
                    "qa_accepted_count": qa_accepted_count,
                    "qa_unchanged_count": qa_unchanged_count,
                    "initial_qa_rejected_count": initial_qa_rejected_count,
                    "initial_qa_rejection_rate": initial_qa_rejection_rate,
                    "qa_rejected_count": qa_rejected_count,
                    "qa_rejection_rate": final_failsafe_rate,
                    "final_failsafe_count": qa_rejected_count,
                    "final_failsafe_rate": final_failsafe_rate,
                    "glossary_changed_count": glossary_changed_count,
                    "fallback_calls": fallback_calls,
                    "fallback_rate": round((fallback_calls / batch_count) * 100.0, 2)
                    if batch_count
                    else 0.0,
                    "rejected_items": rejected_items,
                    "items": item_results,
                }
            )
            final_summary = summary
            run_summaries.append(
                {
                    "run_index": repeat_idx + 1,
                    "shuffle_seed": run_seed,
                    "order_first5_ids": [r.id for r in run_records[:5]],
                    "total_elapsed_s": summary["total_elapsed_s"],
                    "latency_p50_ms": summary["latency_p50_ms"],
                    "latency_p95_ms": summary["latency_p95_ms"],
                    "per_item_latency_p50_ms": summary["per_item_latency_p50_ms"],
                    "per_item_latency_p95_ms": summary["per_item_latency_p95_ms"],
                    "segments_per_sec": summary["segments_per_sec"],
                    "tokens_per_sec": summary["tokens_per_sec"],
                    "mean_chrf": summary["mean_chrf"],
                    "mean_token_f1": summary["mean_token_f1"],
                    "mean_technical_preservation": summary["mean_technical_preservation"],
                    "mean_technical_preservation_with_tokens": summary[
                        "mean_technical_preservation_with_tokens"
                    ],
                    "initial_qa_rejected_count": initial_qa_rejected_count,
                    "initial_qa_rejection_rate": initial_qa_rejection_rate,
                    "qa_rejected_count": qa_rejected_count,
                    "final_failsafe_count": qa_rejected_count,
                    "final_failsafe_rate": final_failsafe_rate,
                    "fallback_calls": fallback_calls,
                    "fallback_rate": summary["fallback_rate"],
                    "glossary_changed_count": glossary_changed_count,
                    "total_eval_tokens": total_eval_tokens,
                    "nvidia_vram_mean_mb": nvidia_vram_mean_mb,
                    "nvidia_vram_peak_mb": nvidia_vram_peak_mb,
                    "ollama_process_vram_mb": ollama_proc_vram_mb,
                    "gpu_vram_util_peak_pct": gpu_vram_util_peak_pct,
                }
            )

        if repeats > 1:
            final_summary["repeats"] = repeats
            final_summary["run_summaries"] = run_summaries
            final_summary["repeated_stats"] = _compute_repeated_stats(run_summaries)

        return final_summary
    finally:
        setattr(GlossaryService, "apply", orig_glossary_descriptor)
        ts_module._restore_inline_code_spans = orig_restore_spans
        ts_module._normalize_code_spacing = orig_norm_spacing
        ts_module._mask_inline_code = orig_mask_code
        if "service" in locals():
            service._run_qa_pipeline = orig_qa  # type: ignore[method-assign]
            service._sanitize_model_output = orig_sanitize  # type: ignore[method-assign]
            service._translate_items_individually = orig_individual  # type: ignore[method-assign]
            service.ollama_client.generate = orig_generate  # type: ignore[method-assign]
        await TranslationCacheService.close()
        await OllamaClient.close()
        cache_module._DB_PATH = original_db_path
        if temp_dir is not None:
            temp_dir.cleanup()


def run_live_eval(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
    batch_size: int = 10,
    use_cache: bool = False,
    disable_qa_glossary: bool = False,
    temperature: float | None = None,
    top_p: float | None = None,
    warmup_batches: int = 0,
    repeats: int = 1,
    keep_xml_unescape: bool = False,
    qa_mode: str = "mask",
    disable_glossary: bool = False,
    shuffle_seed: int | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper for ``run_live_eval_async``."""
    return asyncio.run(
        run_live_eval_async(
            dataset_path=dataset_path,
            limit=limit,
            model=model,
            batch_size=batch_size,
            use_cache=use_cache,
            disable_qa_glossary=disable_qa_glossary,
            temperature=temperature,
            top_p=top_p,
            warmup_batches=warmup_batches,
            repeats=repeats,
            keep_xml_unescape=keep_xml_unescape,
            qa_mode=qa_mode,
            disable_glossary=disable_glossary,
            shuffle_seed=shuffle_seed,
        )
    )
