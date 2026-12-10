# The trimmed posture library keeps the six belly entries NAOqi's family reading needs

**Status:** Done

Implements what `specs/services/posture-library.md` ("What is left out") now says: six mirrored belly entries (1003005, 1003006, 1010022, 1300403, 1010023, 1010024) stay in the trimmed library on both versions, so a client reading the family while the robot sits down no longer aborts 2.1's `naoqi-bin`. With it, 2.1's crash backtrace in the container's log and the live tier's warnings kept ([container.md](../specs/container/container.md), "Entrypoint"; [testing.md](../specs/testing/testing.md)), through which the cause was found. Leaves out the 2.1 crash at boot (container.md, "Known issue"), whose cause is not found.

## Scope

- `docker/naoqi/services/posture-library/naoqi_sim_posture_library_core.py` — `READ_BY_THE_FAMILY`, never erased with `ASKED_BY_NAOQI` (`ALWAYS_KEPT`)
- `tests/test_posture_library_core.py` — the six stay, their siblings go
- `tests-e2e/test_posture_library_live.py` — the new counts (71 erased; 64 kept on 2.1, 97 on 2.8); the sit-down test no longer expects the abort on 2.1
- `docker/naoqi/entrypoint-lib.sh`, `docker/naoqi/entrypoint-2.1.sh` — libSegFault preloaded on 2.1, the backtrace printed when NAOqi dies
- `tests/test_entrypoint.py` — the crash trace, at boot, after ready, not again after a restart
- `tests-e2e/conftest.py` — the harness's boot retries and brought-back robots logged as warnings, with the container's last 80 lines
- `specs/services/posture-library.md`, `specs/container/container.md`, `specs/container/status-service.md`, `specs/testing/testing.md` — the design and the measurements

## Steps

1. Keep the six ids in the rule, beside 21007; a host test on a library holding them and a sibling.
2. Update the counts in the live test, the status key's example and the entrypoint's logged line; drop the sit-down test's known issue.
3. The crash trace and the harness warnings, with their host tests.

## Verification

`uv run ruff check .`, `uv run ruff format --check`, `uv run pyright`, `uv run pytest`; the live tier on CI for 2.1, 2.5 and 2.8, the posture library module's sit-down passing on 2.1 without its known issue.
