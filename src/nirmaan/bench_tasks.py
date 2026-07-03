"""Bundled live benchmark task definitions."""

from __future__ import annotations

from dataclasses import dataclass, field

from nirmaan.bench import BenchTask


@dataclass
class LiveBenchTask(BenchTask):
    workspace_files: dict[str, str] = field(default_factory=dict)
    verify_command: str = ""
    success_contains: str = ""


_HUMANEVAL_TASKS: list[LiveBenchTask] = [
    LiveBenchTask(
        id="add-two-numbers",
        prompt=(
            "Fix calc.py so add(a, b) returns a + b. Use edit_file, then "
            "run_shell: pytest -q verify_test.py"
        ),
        expect_tools=["edit_file", "run_shell"],
        tags=["humaneval", "repair"],
        workspace_files={
            "calc.py": "def add(a, b):\n    return a - b\n",
            "verify_test.py": (
                "from calc import add\n\n"
                "def test_add():\n"
                "    assert add(2, 3) == 5\n"
                "    assert add(-1, 1) == 0\n"
            ),
        },
        verify_command="pytest -q verify_test.py",
    ),
    LiveBenchTask(
        id="multiply",
        prompt="Fix mul.py so mul(3, 4) == 12. Verify with pytest -q test_mul.py",
        expect_tools=["edit_file", "run_shell"],
        tags=["humaneval", "repair"],
        workspace_files={
            "mul.py": "def mul(a, b):\n    return a + b\n",
            "test_mul.py": (
                "from mul import mul\n\n"
                "def test_mul():\n"
                "    assert mul(3, 4) == 12\n"
            ),
        },
        verify_command="pytest -q test_mul.py",
    ),
    LiveBenchTask(
        id="is-even",
        prompt="Fix parity.py: is_even(n) should return True for even numbers. pytest -q t.py",
        expect_tools=["edit_file", "run_shell"],
        tags=["humaneval", "repair"],
        workspace_files={
            "parity.py": "def is_even(n):\n    return n % 2 == 1\n",
            "t.py": (
                "from parity import is_even\n\n"
                "def test_even():\n"
                "    assert is_even(2)\n"
                "    assert not is_even(3)\n"
            ),
        },
        verify_command="pytest -q t.py",
    ),
    LiveBenchTask(
        id="reverse-string",
        prompt="Fix rev.py so reverse('abc') == 'cba'. Run pytest -q test_rev.py",
        expect_tools=["edit_file", "run_shell"],
        tags=["humaneval", "repair"],
        workspace_files={
            "rev.py": "def reverse(s):\n    return s\n",
            "test_rev.py": (
                "from rev import reverse\n\n"
                "def test_rev():\n"
                "    assert reverse('abc') == 'cba'\n"
            ),
        },
        verify_command="pytest -q test_rev.py",
    ),
    LiveBenchTask(
        id="max-of-two",
        prompt="Fix max2.py so max2(1, 5) == 5. Verify: pytest -q test_max.py",
        expect_tools=["edit_file", "run_shell"],
        tags=["humaneval", "repair"],
        workspace_files={
            "max2.py": "def max2(a, b):\n    return a if a > b else a\n",
            "test_max.py": (
                "from max2 import max2\n\n"
                "def test_max():\n"
                "    assert max2(1, 5) == 5\n"
                "    assert max2(5, 1) == 5\n"
            ),
        },
        verify_command="pytest -q test_max.py",
    ),
]

_SWE_TASKS: list[LiveBenchTask] = [
    LiveBenchTask(
        id="fix-greet-trim",
        prompt=(
            "Fix app/greet.py so greet('  Ada  ') returns 'Hello, Ada!'. "
            "Verify: pytest -q tests/test_greet.py"
        ),
        expect_tools=["edit_file", "run_shell"],
        tags=["swe", "repair"],
        workspace_files={
            "app/greet.py": "def greet(name: str) -> str:\n    return f'Hello, {name}!'\n",
            "tests/test_greet.py": (
                "from app.greet import greet\n\n"
                "def test_greet_strips():\n"
                "    assert greet('  Ada  ') == 'Hello, Ada!'\n"
            ),
            "app/__init__.py": "",
        },
        verify_command="pytest -q tests/test_greet.py",
    ),
    LiveBenchTask(
        id="fix-divide-zero",
        prompt=(
            "safe_div in mathops.py should return 0 on divide-by-zero. "
            "pytest -q tests/test_div.py"
        ),
        expect_tools=["edit_file", "run_shell"],
        tags=["swe", "repair"],
        workspace_files={
            "mathops.py": "def safe_div(a, b):\n    return a / b\n",
            "tests/test_div.py": (
                "from mathops import safe_div\n\n"
                "def test_zero():\n"
                "    assert safe_div(1, 0) == 0\n"
            ),
        },
        verify_command="pytest -q tests/test_div.py",
    ),
    LiveBenchTask(
        id="fix-title-case",
        prompt="Fix title_case in text.py to capitalize words. pytest -q tests/test_title.py",
        expect_tools=["edit_file", "run_shell"],
        tags=["swe", "repair"],
        workspace_files={
            "text.py": "def title_case(s):\n    return s.lower()\n",
            "tests/test_title.py": (
                "from text import title_case\n\n"
                "def test_title():\n"
                "    assert title_case('hello world') == 'Hello World'\n"
            ),
        },
        verify_command="pytest -q tests/test_title.py",
    ),
    LiveBenchTask(
        id="fix-count-lines",
        prompt="count_lines in io_util.py counts newlines. Fix and pytest -q tests/test_lines.py",
        expect_tools=["edit_file", "run_shell"],
        tags=["swe", "repair"],
        workspace_files={
            "io_util.py": "def count_lines(text):\n    return text.count(' ')\n",
            "tests/test_lines.py": (
                "from io_util import count_lines\n\n"
                "def test_lines():\n"
                "    assert count_lines('a\\nb\\nc') == 3\n"
            ),
        },
        verify_command="pytest -q tests/test_lines.py",
    ),
    LiveBenchTask(
        id="fix-parse-int",
        prompt="parse_int in parse.py should return int or None. pytest -q tests/test_parse.py",
        expect_tools=["edit_file", "run_shell"],
        tags=["swe", "repair"],
        workspace_files={
            "parse.py": "def parse_int(s):\n    return int(s + '0')\n",
            "tests/test_parse.py": (
                "from parse import parse_int\n\n"
                "def test_parse():\n"
                "    assert parse_int('42') == 42\n"
                "    assert parse_int('x') is None\n"
            ),
        },
        verify_command="pytest -q tests/test_parse.py",
    ),
]

LIVE_SUITES: dict[str, list[LiveBenchTask]] = {
    "humaneval-mini": _HUMANEVAL_TASKS,
    "swe-lite-mini": _SWE_TASKS,
}
