# A Pepper's Life and main dialog, the whole scenario on 2.5

**Status:** Done

Implements "2.5: a Pepper's Life" of `specs/container/autonomous-life.md` (the main dialog in the activity that starts it), the 2.5 parts of `specs/container/container.md`'s "Robot packages in the image" and "Robot software in the image", and `NbHypotheses` on 2.5 in `specs/services/speech-recognition.md`.

What it delivers: on 2.5, a person walks up and Life goes `interactive` with the live tier's launcher. The main dialog runs in that activity with the installed topics. A sentence is answered, another starts an application by voice, and Life goes back to `solitary` when the person leaves. This is the scenario 2.1 and 2.8 already pass.

It deliberately leaves out:
- Which application of a real Pepper starts its main dialog (open question 9, to read on a real Pepper).
- A Pepper's other robot packages, `boot-config` and `sleep-reactions` (container.md, open question 5).

## Scope

- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py`: `NbHypotheses` accepted on 2.5 as on 2.8. Refused, it stopped the 2.5 dialog's stop half-way, and the main dialog never started again.
- `tests/test_speech_recognition_core.py`: 2.5 accepts and answers it.
- `src/naoqi_sim/suite.py`: the 2.5 robot image's `altactilegesture` 1.0.0 and `signs-and-feedback` 0.1.6, pinned by SHA-256.
- `tests/test_suite.py`: 2.5 and 2.8 fetch robot packages.
- `docker/naoqi/Dockerfile.naoqi-2.5`: both copied beside `animations.pkg`; `/data/home/nao`, a Pepper's home, linked to `/home/nao`.
- `tests-e2e/test_life_scenario_live.py`: the launcher installed on 2.5 as on 2.1.
- `tests-e2e/support.py`: the 2.5 `NOT_YET` entry removed.
- `tests-e2e/packages/naoqi_sim_test_launcher/manifest.xml`: its description.
- `tests-e2e/test_life_live.py`: its docstring.
- Specs:
  - `specs/container/autonomous-life.md`: the main dialog on 2.5, the fixtures, the live tier, open question 9.
  - `specs/container/container.md`: the 2.5 packages, `/data/home/nao`, open question 5.
  - `specs/services/speech-recognition.md`: `NbHypotheses`, the 2.5 dialog's calls.
  - `specs/_versions.md`, `specs/testing/testing.md`, `specs/_index.md`.
- Docs: `docs/reference/versions-and-robots.md`, `docs/reference/differences-from-a-real-robot.md`.

## Steps

1. Install the Pepper's two packages and the home link, then check that `ALSignsAndFeedback` starts and that Life's and the dialog's calls to it run.
2. Measure on the 2.5 sim with `QI_LOG_FILTERS` raising the dialog's categories (a local experiment, not committed), with a person kept in view:
   - start, stop and restart the dialog, with Life off;
   - compare with 2.8;
   - read the recognition's JSON log for the call it refused.
3. Accept `NbHypotheses` on 2.5, with its fast test.
4. Install the launcher on 2.5 in the Life scenario, and remove the `NOT_YET` entry.
5. Update the specs, the matrix and the docs.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- The 2.5 image rebuilt (`naoqi-sim fetch-and-build-images --naoqi 2.5`), boot verified.
- `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e`: the whole 2.5 tier, with both Life scenarios (English with the application started by voice, and French).
