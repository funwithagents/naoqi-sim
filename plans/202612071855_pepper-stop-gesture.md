# A Pepper's stop gesture on 2.5

**Status:** Done

Implements "The gesture" of `specs/host/controls.md` and "What a touch does, per version" of `specs/host/touch-input.md` for NAOqi 2.5: a Pepper stops its running activity with a NAO 6's gesture, as measured on a real Pepper 2.5.10.7 on Dec 7, 2026. The 2.5 image already loads the robot's Life configuration and `_ALBrightnessStatistics`, so only the host side changes. It leaves out the gesture's other outcome, the robot going to sleep after a 3 s hold, which the sim does not drive.

## Scope

- `src/naoqi_sim/controls.py`: the covered-camera gesture on 2.5 as on 2.8; no version left without a gesture, so the guard is gone.
- `src/naoqi_sim/controls.html`: the button on every version, with the hint naming the version.
- `src/naoqi_sim/errors.py`, `src/naoqi_sim/__init__.py`: `GestureUnavailableError` removed, since no version raises it any more.
- `src/naoqi_sim/sim.py`: the docstring.
- `tests/test_controls.py`: a Pepper's gesture step by step over HTTP, and `CameraNotFedError` without a top camera.
- `tests/test_versions_matrix.py`: every version has a gesture.
- `tests-e2e/test_touch_live.py`: the gesture tests and the brightness test run on 2.5.
- `specs/host/controls.md`, `specs/host/touch-input.md`, `specs/runtime/api.md`, `specs/services/brightness-statistics.md`, `specs/_versions.md`, `docs/reference/versions-and-robots.md`, `docs/guides/python.md`: the 2.5 gesture.

## Steps

1. `stop_activity_gesture`: 2.1 holds the head; every other version covers the top camera and holds the front sensor 2 s.
2. Remove `GestureUnavailableError` and `gestures.stop_activity` false from the controls.
3. The tests above; the specs and docs.

## Verification

`uv run ruff check .`, `uv run pyright`, `uv run pytest`; `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e/test_touch_live.py`, and the same on 2.8 for the unchanged gesture.
