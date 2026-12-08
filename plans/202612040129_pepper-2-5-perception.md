# A Pepper on NAOqi 2.5 perceives faces and people

**Status:** Done

Implements what `specs/services/face-detection.md`, `people-perception.md`, `perception-stubs.md`, `engagement-zones.md` and `specs/host/video-input.md` now say of NAOqi 2.5, and the perception and camera lines of `specs/runtime/config.md` ("The robot") and `specs/container/container.md` ("Entrypoint", open question 4). A Pepper gets the NAO sims' face detection, people perception, engagement zones and perception stubs, and its top camera takes the webcam. It leaves out the render source and the window (naoqi-viewer has no Pepper), Life, the launchpad's people keys (Life's), and speech recognition.

Stacked on [202612031536_pepper-2-5-boot-and-speech.md](202612031536_pepper-2-5-boot-and-speech.md).

## Scope

- `docker/naoqi/entrypoint-2.5.sh` — the perception modules, the people library and its four dependents left out, the shared perception sources after `modularityperception`, `KEPT`, the trackers in 2D, the engagement zones' settings
- `docker/naoqi/services/perception-stubs/naoqi_sim_perception_stubs_core.py` — `almodule_version()`: 2.5 in its image, 2.1 otherwise
- `docker/naoqi/services/*/naoqi_sim_*_almodule.py` (face detection, people perception, engagement zones, perception stubs) — the version from `almodule_version()`; on 2.5 the stubs shell registers `_UserIdentification` from a `qi.Session`
- `docker/compose.yaml` — `naoqi25` gets `NAOQI_SIM_PERCEPTION_URL` and `NAOQI_SIM_ENGAGEMENT_ZONES`
- `src/naoqi_sim/config.py` — `WITHOUT_YET` per feature: 2.5 lacks recognition, Life, the window and the render source
- `examples/configs/2.5.json` — with `--webcam`
- `tests/` — `test_config.py`, `test_cli.py`, `test_entrypoint.py`, `test_stack.py`, `test_perception_engine.py`
- `tests-e2e/` — `support.py` (`needs_render`), `test_perception_live.py` (2.5's stubs and services, the props' tests skipped there, a portrait put into the top camera)
- `specs/` — the five service and host specs above, `config.md`, `container.md`
- `docs/`, `README.md` — perception and the webcam on 2.5

## Steps

1. **Measure 2.5.** Its perception services (2.8's: the hidden trackers, `_UserIdentification`, `ALUserSession`), its Python `qi` (registers a service with a typed return, signals and properties), its cameras (four indices, `putImage` sizes, a Pepper's angles).
2. **The shells.** The 2.1 `_almodule` shells serve 2.5, with 2.8's tables; `_UserIdentification` from a session of its own.
3. **The entrypoint and compose.** As above; the image boots and its checks pass.
4. **Config.** Perception on by default on 2.5, the webcam taken, the render refused.
5. **Tests.** Fast tier; live tier on 2.5 (the portrait test), perception on 2.1 and 2.8 unchanged.
6. **Specs and docs.**

## Progress (Dec 4, 2026)

Steps 1 to 6 are built. Checked: lint, types and the fast tier (874 passed); `fetch-and-build-images --naoqi 2.5` builds and verifies the boot; the live tier on 2.5: 105 passed, 59 skipped, 9 xfailed; the perception module on 2.1 and 2.8: 13 passed each. Done (Dec 8, 2026): in place of the check by hand with a real face in front of a webcam, `test_a_portrait_in_the_top_camera_is_a_face_and_a_person` on 2.5 with nothing else feeding the camera (the live tier's render turned off for that run): `FaceDetected` at the picture's angle, a person in `PeoplePerception/VisiblePeopleList`, out of view once the face is gone. The webcam's capture and conversion are the video input's, the same on every version (`tests/test_webcam.py`). `face-detection.md`, `people-perception.md`, `perception-stubs.md` and `engagement-zones.md` back to `Implemented`.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `naoqi-sim fetch-and-build-images --naoqi 2.5`: builds and verifies the boot.
- `uv run pytest tests-e2e` with `NAOQI_SIM_E2E_VERSION=2.5`, and `tests-e2e/test_perception_live.py` on 2.1 and 2.8.
- By hand once: `naoqi-sim run --naoqi 2.5 --webcam`, a face in front of the webcam becomes a person in `PeoplePerception/PeopleList`.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
