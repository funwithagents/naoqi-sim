# A Pepper's body version as a real Pepper says it

**Status:** Done

Implements `specs/container/status-service.md` ("The robot's keys"): the sim's Pepper publishes `RobotConfig/Body/Version` `1.7.1`, as a real Pepper 1.8a on 2.5.10.7 does (read Dec 8, 2026), in place of its model file's `1.1.0`. The config keeps calling it `1.8` (`specs/runtime/config.md`, "The robot", open question 2). Leaves out the base version, cameras' and colour keys, not read on the robot.

## Scope

- `docker/naoqi/services/status-service/naoqi_sim_status_core.py` — `MEASURED`, a robot's values read on a real one by model file name, applied by `robot_keys`
- `tests/test_status_core.py` — the measured value replaces the file's for `JULIETTEY20B2C.xml` only
- `tests-e2e/test_robot_model_live.py` — the 2.5 sim says body `1.7.1`
- `specs/container/status-service.md`, `specs/runtime/config.md`, `specs/container/container.md`, `specs/_versions.md`, `docs/reference/configuration.md` — the measurement and the closed part of config.md's open question 2

## Steps

1. `MEASURED` in the status core, keyed by the model file's base name; `robot_keys` takes its values over the file's, before the colour.
2. The fast-tier test; the live test's expected Pepper keys.
3. The specs and the doc.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `naoqi-sim fetch-and-build-images --naoqi 2.5`, then `tests-e2e/test_robot_model_live.py` on 2.5.
