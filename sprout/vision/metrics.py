from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * q))]


def aggregate(records: list[dict[str, Any]], config: dict[str, Any], peak_rss_mb: float | None = None) -> dict[str, Any]:
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[(record.get("image", ""), int(record.get("repeat_index", 1)))].append(record)
    samples = 0
    correct = 0
    for (_image, _repeat), group in grouped.items():
        truth = next((r.get("ground_truth", "unknown") for r in group), "unknown")
        predicted = {r.get("trigger") for r in group if r.get("trigger") in {"plant", "human", "sun"}}
        if truth in {"plant", "human", "sun"}:
            samples += 1
            correct += truth in predicted
        elif truth == "negative":
            samples += 1
            correct += not predicted
    stage_values: dict[str, list[float]] = {k: [] for k in ("detector", "vlm", "llm", "total")}
    vlm_records: list[dict[str, Any]] = []
    llm_records: list[dict[str, Any]] = []
    errors = 0
    for record in records:
        errors += bool(record.get("error"))
        for stage, value in record.get("timing_seconds", {}).items():
            if stage in stage_values and value is not None:
                stage_values[stage].append(float(value))
        if record.get("vlm"):
            vlm_records.append(record["vlm"])
        if record.get("llm"):
            llm_records.append(record["llm"])
    lines = [r.get("line", "").strip().lower() for r in llm_records if r.get("line")]
    format_failures = sum(not r.get("format_ok", False) for r in vlm_records)
    vlm_fallbacks = sum(bool(r.get("used_fallback")) for r in vlm_records)
    llm_fallbacks = sum(bool(r.get("used_fallback")) for r in llm_records)
    accuracy = correct / samples if samples else None
    vlm_failure_rate = format_failures / len(vlm_records) if vlm_records else 0.0
    fallback_rate = (vlm_fallbacks + llm_fallbacks) / (len(vlm_records) + len(llm_records)) if (vlm_records or llm_records) else 0.0
    line_uniqueness = len(set(lines)) / len(lines) if lines else None
    thresholds = config.get("runs", {})
    checks = {
        "detection_accuracy": None if accuracy is None else accuracy >= float(thresholds.get("report_min_detection_accuracy", 0.70)),
        "vlm_format_failure_rate": vlm_failure_rate <= float(thresholds.get("report_max_format_failure_rate", 0.20)),
        "fallback_rate": fallback_rate <= float(thresholds.get("report_max_fallback_rate", 0.30)),
        "median_total_latency": (not stage_values["total"] or statistics.median(stage_values["total"]) <= float(thresholds.get("report_target_latency_seconds", 8.0))),
    }
    return {
        "record_count": len(records), "sample_count": samples, "errors": errors,
        "detection_accuracy": accuracy,
        "stage_latency_seconds": {k: {"mean": statistics.mean(v) if v else None,
            "median": statistics.median(v) if v else None, "p95": _percentile(v, 0.95)} for k, v in stage_values.items()},
        "vlm_format_failures": format_failures, "vlm_format_failure_rate": vlm_failure_rate,
        "vlm_fallbacks": vlm_fallbacks, "llm_fallbacks": llm_fallbacks, "fallback_rate": fallback_rate,
        "llm_line_count": len(lines), "llm_line_uniqueness": line_uniqueness,
        "peak_rss_mb": peak_rss_mb, "checks": checks,
        "passed": all(value is not False for value in checks.values()),
    }
