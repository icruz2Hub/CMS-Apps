---
name: run-tests
description: Use when running or checking RACCASEGEN's test suite — running pytest, verifying a change didn't break anything, investigating a test failure, or confirming coverage before finishing work. Triggers on "run the tests", "does this pass", "check the test suite", "verify my change".
---

# Run tests

> DRAFT scaffold. Confirm the real commands once the test setup exists.

Run the project's tests and report results honestly — if something fails, say so with the
output; don't claim success you didn't observe.

## Commands

> Invoke Python via `py.exe` (the Windows Python launcher), not `python`/`python3`.

```bash
# All tests
py.exe -m pytest

# A single file / test
py.exe -m pytest tests/test_generate.py
py.exe -m pytest tests/test_generate.py::test_overpayment_finding

# With coverage
py.exe -m pytest --cov=raccasegen
```

> TODO: confirm test runner, paths, and whether a virtualenv/`uv`/`poetry` env must be
> activated first (see [CLAUDE.md](../../../CLAUDE.md)).

## Workflow

1. Make sure the dev environment is set up (deps installed).
2. Run the relevant tests — narrow first (the file you touched), then the full suite.
3. If a test fails: read the traceback, find the root cause, fix it. Don't paper over it by
   loosening the assertion unless the assertion was genuinely wrong.
4. Report the actual result. If you skipped anything, say so.

## For nontrivial behavior changes

Prefer the built-in `/verify` skill to exercise the change end-to-end, not just run unit
tests — observe the affected flow actually producing correct output.
