"""Tests for research export and bench comparison."""

from __future__ import annotations

import json

from nirmaan.bench import run_suite_mock
from nirmaan.research import compare_bench_reports, export_research_traces


def test_export_research_traces_labels(workspace):
    events_dir = workspace / ".nirmaan" / "sessions" / "s1"
    events_dir.mkdir(parents=True)
    (events_dir / "events.jsonl").write_text(
        '{"kind":"tool_result","data":{"preview":"Error: x"}}\n'
        '{"kind":"turn_end","data":{"success":true,"tokens":10}}\n',
        encoding="utf-8",
    )
    out = workspace / "research.json"
    count = export_research_traces(workspace, out)
    assert count == 2
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data[0]["labels"]["tool_success"] is False
    assert data[1]["labels"]["tokens"] == 10


def test_compare_bench_reports(workspace):
    report = run_suite_mock("harness-smoke", workspace=workspace)
    path = workspace / "bench-a.json"
    path.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    comparison = compare_bench_reports([path])
    assert comparison["count"] == 1
    assert comparison["reports"][0]["success_rate"] == 1.0
