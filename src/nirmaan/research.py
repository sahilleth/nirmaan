"""Research trace export and benchmark comparison."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from nirmaan.bench import BenchReport


def _label_event(event: dict[str, Any], session_id: str) -> dict[str, Any]:
    kind = event.get("kind", "")
    data = event.get("data", {}) if isinstance(event.get("data"), dict) else {}
    labels: dict[str, Any] = {"kind": kind, "session_id": session_id}

    if kind == "tool_result":
        preview = str(data.get("preview", ""))
        labels["tool_success"] = not preview.startswith("Error")
    if kind == "turn_end":
        labels["turn_success"] = bool(data.get("success", True))
        labels["tokens"] = int(data.get("tokens", 0) or 0)
    if kind == "compact":
        labels["compaction"] = True
        labels["tokens_saved"] = int(data.get("before_tokens", 0)) - int(
            data.get("after_tokens", 0)
        )
        labels["cache_invalidated"] = bool(data.get("cache_invalidated"))
        labels["stable_prefix_preserved"] = bool(data.get("stable_prefix_preserved"))
    if kind == "cache_stats":
        labels["cached_tokens"] = int(data.get("cached_tokens", 0) or 0)
        labels["cache_hit_rate"] = float(data.get("cache_hit_rate", 0) or 0)
    if kind == "verification_fail":
        labels["verify_pass"] = False
    if kind == "error":
        labels["turn_success"] = False

    labels["bench_success"] = kind != "error"
    return labels


def export_research_traces(workspace: Path, output: Path) -> int:
    """Export events with research-oriented labels."""
    sessions_dir = workspace / ".nirmaan" / "sessions"
    dataset: list[dict[str, Any]] = []
    for events_path in sorted(sessions_dir.glob("**/events.jsonl")):
        session_id = events_path.parent.name
        for line in events_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            dataset.append(
                {
                    "session_id": session_id,
                    "event": event,
                    "labels": _label_event(event, session_id),
                }
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(dataset, indent=2, default=str), encoding="utf-8")
    return len(dataset)


def load_bench_report(path: Path) -> BenchReport:
    data = json.loads(path.read_text(encoding="utf-8"))
    from nirmaan.bench import BenchResult

    results = [BenchResult(**r) for r in data.get("results", [])]
    return BenchReport(
        suite=str(data.get("suite", path.stem)),
        results=results,
        ablation=dict(data.get("ablation", {})),
    )


def compare_bench_reports(paths: list[Path]) -> dict[str, Any]:
    """Compare success rates and token usage across bench JSON reports."""
    rows: list[dict[str, Any]] = []
    for path in paths:
        if not path.is_file():
            continue
        report = load_bench_report(path)
        total_tokens = sum(r.tokens for r in report.results)
        rows.append(
            {
                "file": str(path),
                "suite": report.suite,
                "success_rate": report.success_rate,
                "tasks": len(report.results),
                "total_tokens": total_tokens,
                "ablation": report.ablation,
            }
        )
    baseline = rows[0]["success_rate"] if rows else 0.0
    for row in rows:
        row["delta_vs_first"] = row["success_rate"] - baseline
    return {"reports": rows, "count": len(rows)}
