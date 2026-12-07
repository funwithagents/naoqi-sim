# A Pepper's listening feedback on 2.5

**Status:** Done

Implements "Bips and LEDs" of `specs/services/speech-recognition.md` for NAOqi 2.5: the bips and LEDs a real Pepper 2.5.10.7 gives when it listens (Dec 7, 2026), and the beamformer state its signs-and-feedback reads. It leaves the sound set's own bips aside (open question 4).

## Scope

- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py`: the module's own feedback on 2.5 as on 2.1; `_enableBeamformer`, `_disableBeamformer` and `_beamformerEnabled` keep and answer a state.
- `tests/test_speech_recognition_core.py`: 2.1's sequence on 2.5; none on 2.8 but through the hidden methods; the beamformer state.
- `tests-e2e/test_speech_recognition_live.py`: the bips test runs on 2.5.
- `specs/services/speech-recognition.md`, `specs/_versions.md`, `docs/reference/versions-and-robots.md`, `docs/reference/differences-from-a-real-robot.md`: the 2.5 feedback.

## Steps

1. `own_feedback` on 2.1 and 2.5.
2. The beamformer state.
3. The tests and the specs.

## Verification

`uv run ruff check .`, `uv run pyright`, `uv run pytest`; with the 2.5 image rebuilt, `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e/test_speech_recognition_live.py tests-e2e/test_life_scenario_live.py`.
