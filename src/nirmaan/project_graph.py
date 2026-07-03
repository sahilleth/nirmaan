"""Project symbol graph — files, defs, imports, dependencies."""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

GRAPH_PATH = Path(".nirmaan/project_graph.json")
SKIP_DIRS = {".git", ".nirmaan", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache"}


@dataclass
class SymbolRecord:
    name: str
    kind: str  # function | class | module
    path: str
    line: int

    def to_dict(self) -> dict:
        return {"name": self.name, "kind": self.kind, "path": self.path, "line": self.line}


@dataclass
class ProjectGraph:
    symbols: list[SymbolRecord] = field(default_factory=list)
    imports: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "symbols": [s.to_dict() for s in self.symbols],
            "imports": self.imports,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ProjectGraph:
        symbols = [
            SymbolRecord(
                name=str(s["name"]),
                kind=str(s["kind"]),
                path=str(s["path"]),
                line=int(s.get("line", 0)),
            )
            for s in data.get("symbols", [])
            if isinstance(s, dict)
        ]
        imports_raw = data.get("imports", {})
        if isinstance(imports_raw, dict):
            imports = {str(k): list(v) for k, v in imports_raw.items()}
        else:
            imports = {}
        return cls(symbols=symbols, imports=imports)

    def save(self, workspace: Path) -> Path:
        path = workspace / GRAPH_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, workspace: Path) -> ProjectGraph:
        path = workspace / GRAPH_PATH
        if not path.is_file():
            return cls()
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            return cls()


def _scan_python_file(rel_path: str, text: str) -> tuple[list[SymbolRecord], list[str]]:
    symbols: list[SymbolRecord] = []
    imports: list[str] = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return symbols, imports

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
        elif isinstance(node, ast.FunctionDef):
            symbols.append(
                SymbolRecord(node.name, "function", rel_path, node.lineno)
            )
        elif isinstance(node, ast.ClassDef):
            symbols.append(
                SymbolRecord(node.name, "class", rel_path, node.lineno)
            )
    return symbols, imports


def _scan_js_ts(rel_path: str, text: str) -> list[SymbolRecord]:
    symbols: list[SymbolRecord] = []
    for match in re.finditer(
        r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)|^(?:export\s+)?class\s+(\w+)",
        text,
        re.MULTILINE,
    ):
        name = match.group(1) or match.group(2)
        if name:
            line = text[: match.start()].count("\n") + 1
            kind = "function" if match.group(1) else "class"
            symbols.append(SymbolRecord(name, kind, rel_path, line))
    return symbols


def index_workspace(workspace: Path, *, max_files: int = 500) -> ProjectGraph:
    graph = ProjectGraph()
    count = 0
    for root, dirs, files in _walk(workspace):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for name in files:
            if count >= max_files:
                return graph
            path = Path(root) / name
            try:
                rel = str(path.relative_to(workspace))
            except ValueError:
                continue
            if name.endswith(".py"):
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                syms, imps = _scan_python_file(rel, text)
                graph.symbols.extend(syms)
                if imps:
                    graph.imports[rel] = imps
                count += 1
            elif name.endswith((".js", ".ts", ".tsx")):
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                graph.symbols.extend(_scan_js_ts(rel, text))
                count += 1
    return graph


def _walk(workspace: Path):
    import os

    yield from os.walk(workspace)


def find_symbol(graph: ProjectGraph, name: str, *, limit: int = 20) -> list[SymbolRecord]:
    needle = name.lower()
    hits = [s for s in graph.symbols if needle in s.name.lower()]
    hits.sort(key=lambda s: (s.name.lower() != needle, s.path))
    return hits[:limit]


def related_files(graph: ProjectGraph, path: str) -> list[str]:
    importers: list[str] = []
    module_guess = path.replace("/", ".").removesuffix(".py")
    for file_path, imps in graph.imports.items():
        if any(module_guess in imp or imp in module_guess for imp in imps):
            importers.append(file_path)
    return sorted(set(importers))[:20]


def system_block(graph: ProjectGraph, query: str) -> str:
    terms = [t for t in re.findall(r"[A-Za-z_]\w+", query) if len(t) > 2][:5]
    if not terms:
        return ""
    lines = ["[Project graph — symbol hints]"]
    seen: set[str] = set()
    for term in terms:
        for sym in find_symbol(graph, term, limit=3):
            key = f"{sym.path}:{sym.name}"
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"- {sym.kind} {sym.name} @ {sym.path}:{sym.line}")
    return "\n".join(lines) if len(lines) > 1 else ""
