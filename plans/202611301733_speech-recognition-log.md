# The speech recognition's story in NAOqi's log

**Status:** Done

Implements `specs/services/speech-recognition.md` ("Object model, boot, diagnostics": NAOqi's log tells the listening). `ALSpeechRecognition` logs, in NAOqi's own log under a NAO's category `audio.alspeechrecognition`, when it starts and stops listening (and why), when speech starts, and each utterance's result with its confidence, the dialog's threshold, or what was heard when it is none of the phrases. Before, results were logged nowhere, and a person testing a dialog could not tell a sentence misheard from one heard too unsure for the dialog. On 2.8 the lines reach NAOqi's log but not the container's output (its service manager writes each service's output to a file of its own), so the 2.8 entrypoint now relays those files, the dialog's included, into the container's output, as `specs/container/container.md` ("Entrypoint") says. Leaves out the engine container's own output, which stays quiet.

## Scope

- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py` — `Recognition` takes a `report(message)`; the worker reports listening on/off with the reason, speech detected, a new session, and one result line per utterance (`_result_line`, the dialog's threshold from `ALDialog.getASRConfidenceThreshold()`); `LOG_CATEGORY`
- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_almodule.py`, `…_qiservice.py` — a `qi.Logger(LOG_CATEGORY)`: `report` at info, `log` (what went wrong) at warning, both also to the JSON lines
- `tests/test_speech_recognition_core.py` — the lines for a recognition, a rejection with and without words, word spotting, the dialog's threshold both ways, the reasons listening stops
- `docker/naoqi/entrypoint-2.8.sh` — the earlier boot's service log files removed before `naoqi-bin` starts, then each `*.log` in `NAOQI_SIM_SERVICE_LOGS` followed into the output while NAOqi runs
- `tests/test_entrypoint.py` — a service's lines, and a file that appears later, relayed; an earlier boot's not
- `tests-e2e/test_speech_recognition_live.py` — the result line in the container's log, for a dialog topic and a sentence outside a vocabulary, on both versions
- `specs/services/speech-recognition.md` — the log's lines; `specs/container/container.md` — the 2.8 relay

## Steps

1. The core's `report` and its lines; the "listening for N phrases" diagnostic becomes the `listening ON` line.
2. The shells' `qi.Logger`, messages as UTF-8 bytes (`core.native`).
3. Fast-tier tests with a recording `report` and a dialog fake that answers its threshold.
4. 2.8: the entrypoint's relay of the service log files, with its fast-tier test.
5. Live check on both versions: rebuild the image, run the sim, say a sentence of a loaded topic and one outside it, read the lines in the container's log (the live tests now check it).

## Verification

`uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`; the live check of step 4 on 2.1 and 2.8, the lines read in the container's log.
