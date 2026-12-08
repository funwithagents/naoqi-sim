# Speech recognition on 2.8: `ListenOn` raised again

**Status:** Done

Implements [specs/services/speech-recognition.md](../specs/services/speech-recognition.md) ("Listening: statuses, events, timing"). [202612082141_speech-recognition-2-8-feedback.md](202612082141_speech-recognition-2-8-feedback.md) stopped raising `Status` `ListenOn` on 2.8. The 2.8 dialog turns `Dialog/Status` to "Listening" on it, and signs-and-feedback gives its begin bip on that, so the main dialog under Life lost all its bips. This plan raises it again on every version and adds a live check of the bip. The hidden bip methods following the audio expression and the silent-next-bip switches stay as they are.

## Scope

- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py`: `ListenOn` raised at each start of listening on every version.
- `tests/test_speech_recognition_core.py`: the 2.8 test asserts `ListenOn` at each start of listening.
- `tests-e2e/test_speech_recognition_live.py`: `ListenOn` expected on every version.
- `tests-e2e/test_life_scenario_live.py`: on 2.8, a begin bip once Life is `interactive` and the main dialog listens.
- `specs/services/speech-recognition.md`, `specs/_index.md`: `Updated` → `Implemented` once done.

## Steps

1. Drop the version flag that kept `ListenOn` from 2.8 in `_start_listening`.
2. Fast tier: the 2.8 test counts `ListenOn` at each start of listening (subscribe, after a recognised and a rejected utterance, after a pause).
3. Live tier: `check_listen_on` expects `ListenOn` on every version; the Life scenario asserts, on 2.8, a playback of a bip's length after the person came within zone 1.
4. Statuses: spec back to `Implemented`, this plan `Done`.

## Verification

`uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`. Live, on 2.8 with the image rebuilt from the branch: `tests-e2e/test_speech_recognition_live.py` (the tests that check `ListenOn`) and `tests-e2e/test_life_scenario_live.py`.

Done Dec 8, 2026: lint, type check and the fast tier pass. Live, images rebuilt from the branch, on 2.8, 2.1 and 2.5: the speech recognition tests that check `ListenOn` and the bips, and the whole Life scenario (on 2.8 with its new bip check), all passing.
