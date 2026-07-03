"""Tests for project symbol graph."""

from __future__ import annotations

from nirmaan.project_graph import ProjectGraph, find_symbol, index_workspace, related_files


def test_index_python_symbols(workspace):
    (workspace / "app.py").write_text(
        "import os\n\ndef hello():\n    return 1\n\nclass Widget:\n    pass\n",
        encoding="utf-8",
    )
    graph = index_workspace(workspace)
    assert len(graph.symbols) == 2
    hits = find_symbol(graph, "hello")
    assert hits[0].kind == "function"
    assert hits[0].path == "app.py"


def test_graph_save_and_load(workspace):
    (workspace / "m.py").write_text("def foo():\n    pass\n", encoding="utf-8")
    graph = index_workspace(workspace)
    graph.save(workspace)
    loaded = ProjectGraph.load(workspace)
    assert any(s.name == "foo" for s in loaded.symbols)


def test_related_files_by_import(workspace):
    (workspace / "util.py").write_text("X = 1\n", encoding="utf-8")
    (workspace / "main.py").write_text("import util\n", encoding="utf-8")
    graph = index_workspace(workspace)
    related = related_files(graph, "util.py")
    assert "main.py" in related
