# A Pepper's tablet: Life's reset takes the web view's page away

**Status:** Done

Implements [tablet.md](../specs/services/tablet.md) ("`ALTabletService` and `_NaoqiSimTablet`", "As measured"): `resetTablet`, which Life's reset (`showBubblesView()`) and `wakeUp()` call, takes the web view's page away, as a Pepper's tablet does. The page it hid no longer answers `executeJS`, a page loading then is cut, a page loaded after it stays, and `showWebview()` without an address shows the blank page. It leaves `hideWebview()` and `hide()` as they are (no robot data) and Life's later reset on a Pepper (known difference).

## Scope

- `docker/naoqi/services/tablet/naoqi_sim_tablet_core.py`: `m_resetTablet` sends `unload` after the new state, unless the reset is disabled.
- `docker/tablet/naoqi_sim_tablet.py`: `unload` loads the blank page (`about:blank`) into the web view.
- `tests/test_tablet_core.py`: `unload` after the state on `resetTablet` and `wakeUp`, a load after it coming after it, none on `hideWebview` or with the reset disabled.
- `tests-e2e/test_tablet_live.py`: after Life's reset the page no longer answers `executeJS` and `showWebview()` shows the blank page; a page `hideWebview()` hid still answers.
- `specs/services/tablet.md`, `docs/reference/differences-from-a-real-robot.md`: the behaviour, what a Pepper showed, the blank page and the reset's timing as known differences, open question 1.

## Steps

1. The core's `unload`, after the state.
2. The driver's `unload`: the web view to the blank page. The link's messages are handled one at a time in order, so a load before the reset ends before it (cut), and one after it starts after it (kept).
3. Tests; the 2.5 image rebuilt and its tablet live tests run.

## Verification

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`; the 2.5 tablet live tests on an image built from the branch.
