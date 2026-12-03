# The posture library without its lying entries

**Status:** Done

Implements [posture-library.md](../specs/services/posture-library.md): a hidden module the entrypoints call at boot writes `ALRobotPosture`'s library without the entries only the lying postures use, and has it loaded, so the posture family never reads a standing robot as lying, on both versions. The side the robot sits down over keeps its family, as on a NAO (first written as `Sitting`; undone Dec 3, 2026, once a real NAO 2.1 was measured doing the same as the sim). With it, 2.8 sits, so the config's refusal of a robot sitting at boot on 2.8 goes too. Left out: lying down, which needs a floor.

## Scope

- `docker/naoqi/services/posture-library/naoqi_sim_posture_library_core.py` — new: the library file's parsing, the rule (non-upright entries off the route between named upright postures), the written library, its load with `_loadPostureLibraryFromName`
- `docker/naoqi/services/posture-library/naoqi_sim_posture_library_almodule.py`, `naoqi_sim_posture_library_qiservice.py` — new: `_NaoqiSimPostureLibrary` on 2.1 and 2.8, one method, `trim()`, writing `NaoqiSim/PostureLibrary`
- `docker/naoqi/entrypoint-lib.sh` — `upright_posture_library`, failing the boot when the call fails
- `docker/naoqi/entrypoint-2.1.sh`, `entrypoint-2.8.sh` — the module in `MODULES` and `ADDED`, the step before `robot_state`
- `src/naoqi_sim/config.py` — `setup.posture = "sit"` accepted on 2.8
- `pyproject.toml` — the new folder in pyright's `extraPaths`
- `tests/test_posture_library_core.py` — new, on libraries written for the tests
- `tests/test_entrypoint.py` — the call in each sequence; a boot that fails with it
- `tests/test_config.py` — a 2.8 robot may sit
- `tests-e2e/test_posture_library_live.py` — new: the key, the family through gestures, a lying posture refused, sitting down under Life
- `tests-e2e/test_motion_live.py` — 2.8 sits (no expected failure); `tests-e2e/test_life_scenario_live.py` — crouched after Life's disable; `tests-e2e/test_boot_live.py` or its config tests as needed for a sitting 2.8
- Specs: `specs/services/posture-library.md` (new), `specs/_index.md`, `specs/container/naoqi-fidelity.md` (two limitations patched), `specs/container/autonomous-life.md` (the state at boot, the known issue), `specs/container/container.md` (lists, sequence), `specs/container/status-service.md` (the key), `specs/runtime/config.md`, `specs/host/controls.md` (Sit on 2.8)
- Docs: `docs/reference/differences-from-a-nao.md`, `docs/reference/configuration.md`; `AGENTS.md` (the project map)

## Steps

1. The core and its tests: parse NAOqi's file (its root element is left unclosed), compute the entries to leave out, write the library in NAOqi's format, load it. (Built first as an erase from the running library, which logs an error per broken link and cannot change a family.)
2. The two shells, the entrypoint step and its tests.
3. Rebuild both images; on each, measure the family through 120 s of animated speech from `StandInit` and from `Stand` and a real NAO's recorded gestures, twelve transitions through `Sit`, Life on and off four times, 2.1's body-talk warnings, and a NAO's `fall-recovery` under Life on 2.1, sitting down and getting up.
4. Lift the config's refusal of `sit` on 2.8 once its three sitting states boot.
5. The live tests, the specs and the docs with the measured numbers.

## Verification

- `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`.
- `uv run pytest tests-e2e` on both versions, with the rebuilt images.
- The measurements of step 3, recorded in the spec ("What changes for a client").
