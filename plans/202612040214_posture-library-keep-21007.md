# The posture library keeps the entry NAOqi asks for at each sit-down

**Status:** Done

Implements what `specs/services/posture-library.md` ("What is left out") now says: entry 21007, the left side's first, stays in the trimmed library, since NAOqi asks for it by its id at each sit-down and 2.1's `naoqi-bin` aborts without it. Nothing else of the trim changes.

## Scope

- `docker/naoqi/services/posture-library/naoqi_sim_posture_library_core.py` — `ASKED_BY_NAOQI`, never erased
- `tests/test_posture_library_core.py` — the entry stays, its link to an erased one gone
- `tests-e2e/test_posture_library_live.py`, `tests/test_entrypoint.py` — the new counts (77 erased; 58 kept on 2.1, 91 on 2.8)
- `specs/services/posture-library.md`, and the counts quoted in `container.md` and `status-service.md`

## Steps

1. Measure: the error and the abort on a fresh 2.1 sim, the same error on 2.8; neither an erase of the running library nor a removed link stops it; the entry kept, five sit-downs on 2.1 and ten on 2.8 with no error.
2. Keep the entry in `to_erase`; the core test.
3. The counts in the tests and the specs.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `naoqi-sim fetch-and-build-images --naoqi 2.1 2.8`.
- `tests-e2e/test_posture_library_live.py` and `test_motion_live.py` on 2.1 and 2.8, the sit-down test run five times on 2.1 with no abort.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
