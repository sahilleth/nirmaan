# Contributing to Nirmaan

Thanks for your interest in contributing.

## Setup

```bash
git clone https://github.com/sahilleth/nirmaan.git
cd nirmaan
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,mcp,otel]"
./demo
pytest tests -m "not integration"
ruff check src tests
```

## Pull requests

1. Fork and create a feature branch.
2. Add or update tests for behavior changes.
3. Run `ruff check src tests` and `pytest tests -m "not integration"`.
4. Keep commits focused; describe the **why** in the PR body.

## Code style

- Match existing module layout under `src/nirmaan/`.
- Line length 100 (ruff).
- Prefer small, testable functions over large refactors.

## Reporting issues

Include: OS, Python version, command run, and relevant `.nirmaan/sessions/*/events.jsonl` excerpts (redact secrets).
