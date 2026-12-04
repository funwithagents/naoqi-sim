# A Pepper on NAOqi 2.5 recognises speech

**Status:** Done

Implements what `specs/services/speech-recognition.md` now says of NAOqi 2.5 ("What it listens for", "Object model"), and the recognition lines of `specs/runtime/config.md` ("The robot") and `specs/container/container.md` ("Entrypoint", open question 4). A Pepper's dialog and scripts hear through the NAO sims' recognition. It leaves out Life's main dialog (Life is not set up on 2.5 yet) and a Pepper's listening feedback, unmeasured.

Stacked on [202612040129_pepper-2-5-perception.md](202612040129_pepper-2-5-perception.md).

## Scope

- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_almodule.py` — the version from the image; 2.5 with 2.8's method table
- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py` — `methods()`: 2.8's contexts on every version but 2.1; `_getVersion` on 2.5
- `docker/naoqi/entrypoint-2.5.sh` — the module loaded and checked, the dialog's language set as on 2.1
- `docker/compose.yaml` — `naoqi25` gets `NAOQI_SIM_ASR_URL`
- `src/naoqi_sim/config.py` — recognition no longer in 2.5's `WITHOUT_YET`
- `examples/configs/2.5.json`
- `tests/` — `test_config.py`, `test_stack.py`, `test_entrypoint.py`
- `tests-e2e/` — `support.py` (the module runs on 2.5), `test_speech_recognition_live.py` (2.5's dialog calls)
- `specs/` — `speech-recognition.md`, `config.md`, `container.md`; `docs/`, `README.md`

## Steps

1. Load the 2.1 shell on 2.5 with 2.8's table, the engine's URL, the dialog's language.
2. Measure what the 2.5 dialog calls on a topic loaded by hand: 2.1's `compile`, 2.8's contexts and context sets, no bip or LED method.
3. Config, tests, specs, docs.

## Result (Dec 4, 2026)

Lint, types and the fast tier pass (874); the 2.5 image builds and verifies; the live tier on 2.5: 118 passed, 46 skipped, 9 xfailed; the recognition tests on 2.1 and 2.8 pass.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `naoqi-sim fetch-and-build-images --naoqi 2.5`.
- `uv run pytest tests-e2e` with `NAOQI_SIM_E2E_VERSION=2.5`; `tests-e2e/test_speech_recognition_live.py` on 2.1 and 2.8.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
