---
name: test-runner
description: Run focused pytest after changes
triggers: test, pytest, unit test
---

After code changes:
1. Identify the smallest relevant test file
2. Prefer `pytest tests/test_<module>.py -q`
3. Report pass/fail before claiming the task is done
