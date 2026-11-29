from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def new_run_dir(root: Path) -> Path:
    folder = root / datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = 1
    candidate = folder
    while candidate.exists():
        candidate = root / f"{folder.name}_{suffix}"
        suffix += 1
    candidate.mkdir(parents=True)
    return candidate


def write_report(records: list[dict[str, Any]], summary: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "results.jsonl").open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    latency = summary.get("stage_latency_seconds", {})
    lines = ["# Sprout test summary", "", f"**Status:** {'PASS' if summary.get('passed') else 'FAIL'}",
             f"**Records:** {summary.get('record_count')}  |  **Samples:** {summary.get('sample_count')}  |  **Errors:** {summary.get('errors')}",
             f"**Detection accuracy:** {fmt(summary.get('detection_accuracy'))}",
             f"**VLM format failure rate:** {fmt(summary.get('vlm_format_failure_rate'))}",
             f"**Fallback rate:** {fmt(summary.get('fallback_rate'))}",
             f"**LLM line uniqueness:** {fmt(summary.get('llm_line_uniqueness'))}", "", "## Stage latency (seconds)", "",
             "| Stage | Mean | Median | P95 |", "|---|---:|---:|---:|"]
    for stage, vals in latency.items():
        lines.append(f"| {stage} | {fmt(vals.get('mean'))} | {fmt(vals.get('median'))} | {fmt(vals.get('p95'))} |")
    lines += ["", "## Quality gates", "", "| Check | Result |", "|---|---|"]
    for key, value in summary.get("checks", {}).items():
        lines.append(f"| {key} | {'SKIPPED' if value is None else 'PASS' if value else 'FAIL'} |")
    (output_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    rows = []
    for r in records:
        vlm = r.get("vlm") or {}
        llm = r.get("llm") or {}
        timings = r.get("timing_seconds", {})
        rows.append("<tr>" + "".join(f"<td>{html.escape(str(value))}</td>" for value in [
            r.get("image", ""), r.get("ground_truth", ""), r.get("trigger", ""),
            llm.get("line", ""), vlm.get("format_ok", ""), vlm.get("used_fallback", ""),
            round(float(timings.get("total", 0)), 3), r.get("error", "")]) + "</tr>")
    report = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sprout test report</title><style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:1200px;margin:2rem auto;padding:0 1rem;color:#18312a;background:#f5f8f4}}h1{{color:#176b4b}}.card{{background:white;border:1px solid #d8e5db;border-radius:10px;padding:1rem;margin:1rem 0}}table{{border-collapse:collapse;width:100%;background:white}}th,td{{padding:.55rem;border:1px solid #d8e5db;text-align:left;vertical-align:top}}th{{background:#e7f2e9}}td:nth-child(4){{max-width:360px}}.status{{font-weight:700;color:{'#176b4b' if summary.get('passed') else '#a12e2e'}}}
</style></head><body><h1>Sprout test report</h1><section class="card"><div class="status">{'PASS' if summary.get('passed') else 'FAIL'}</div><p>Records: {summary.get('record_count')} · Samples: {summary.get('sample_count')} · Errors: {summary.get('errors')}</p><pre>{html.escape(json.dumps(summary, indent=2, ensure_ascii=False))}</pre></section><h2>Per-record results</h2><div style="overflow-x:auto"><table><thead><tr><th>Image</th><th>Truth</th><th>Trigger</th><th>Spoken line</th><th>VLM format OK</th><th>VLM fallback</th><th>Seconds</th><th>Error</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></body></html>"""
    (output_dir / "report.html").write_text(report, encoding="utf-8")


def fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)
