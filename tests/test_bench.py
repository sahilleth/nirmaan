"""Tests for benchmark harness."""

from __future__ import annotations

from pathlib import Path

from nirmaan.bench import export_traces, list_suites, run_suite_mock


def test_list_suites():
    assert "harness-smoke" in list_suites()
    assert "humaneval-mini" in list_suites()


def test_run_suite_mock(workspace):
    report = run_suite_mock("harness-smoke", workspace=workspace)
    assert report.success_rate == 1.0
    assert len(report.results) == 1


def test_export_traces(tmp_path: Path):
    events_dir = tmp_path / ".nirmaan" / "sessions" / "sess1"
    events_dir.mkdir(parents=True)
    (events_dir / "events.jsonl").write_text(
        '{"kind":"turn_start","data":{"message":"hi"}}\n',
        encoding="utf-8",
    )
    out = tmp_path / "out.json"
    count = export_traces(tmp_path, out)
    assert count == 1
    assert out.is_file()
