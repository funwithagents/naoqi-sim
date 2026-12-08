# Python: no upper bound

**Status:** Done

Implements the settled behavior in `specs/project.md` ("Python version"): `requires-python` becomes `>=3.12`, with no upper bound, as in naoqi-viewer, whose pin moves to the commit that dropped its own. It leaves out a Python matrix in CI (the spec's open question 2).

## Scope

- `pyproject.toml` — `requires-python = ">=3.12"`; naoqi-viewer pinned at `a150aef` (its PR #17, "Python: no upper bound")
- `uv.lock` — re-locked for the wider range
- `tests-e2e/test_install_live.py` — the scratch project declares `>=3.12`, as a user's would
- `specs/project.md`, `specs/_index.md`, `README.md`, `docs/guides/python.md` — the range, and why it is open-ended

## Steps

1. Drop the bound, move the naoqi-viewer pin, `uv lock`.
2. Check the lock holds cp314 wheels of every runtime dependency with a compiled part for the three platforms (numpy, `qi`, cffi, MuJoCo, OpenCV, PyYAML, websockets; the others are Python-agnostic wheels).
3. Run the fast tier on Python 3.14 in a separate environment: `UV_PROJECT_ENVIRONMENT=… uv sync --locked --python 3.14 --no-dev --extra viewer --extra webcam`, then pytest and pytest-xdist into it. The `dev` group does not install on 3.14: `playwright==1.49.1` pins `greenlet` 3.1.1, which fails to build there.

## Verification

Lint, format check, type check and the fast tier on 3.12 (the dev venv); the fast tier on 3.14.6: 966 passed, 1 skipped (Dec 8, 2026).
