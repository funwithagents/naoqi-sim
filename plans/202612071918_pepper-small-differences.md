# A Pepper's tablet keyboards and disabled screen, from a real Pepper

**Status:** Done

Implements what `specs/services/tablet.md` now says from a real Pepper 2.5.10.7 (Dec 7, 2026):
- `getAvailableKeyboards` answers the tablet's two Android input methods;
- the idle screen's `disabled` state is a dot in the centre, now and then with pink bubbles.

It also settles `specs/container/autonomous-life.md`'s open question 9 (a real Pepper's main dialog is a store package), with no code. It leaves out two things that one measurement does not settle: what `setTabletLanguage` accepts, and the dialog that runs without an activity (autonomous-life.md, open question 10).

## Scope

- `docker/naoqi/services/tablet/naoqi_sim_tablet_core.py`: the keyboards by their ids.
- `docker/tablet/shell.html`: the `disabled` state's drawing.
- `tests/test_tablet_core.py`: the keyboards.
- `specs/services/tablet.md`, `specs/container/autonomous-life.md`, `specs/_versions.md`, `docs/reference/versions-and-robots.md`, `docs/reference/differences-from-a-real-robot.md`.

## Steps

1. The keyboards.
2. The `disabled` drawing.
3. The specs and docs.

## Verification

`uv run ruff check .`, `uv run pyright`, `uv run pytest`; with the 2.5 images rebuilt, `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e/test_tablet_live.py`, and a screenshot of the `disabled` state.
