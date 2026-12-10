# A Pepper's tablet: the web view applies a page's viewport line

**Status:** Done

Implements [tablet.md](../specs/services/tablet.md) ("The screen, a `tablet` container"): a page's `<meta name="viewport">` sets the width the web view lays it out on, as the tablet's top-level mobile web view does. The documentation's `width=1280` gives 1280×800, so a page made for the screen fills it. Without the line, the page stays on 1707×1067 at 0.75. It leaves out what a robot gives for `device-width`, `initial-scale` and widths other than 1280, which is still to measure (open question 3).

## Scope

- `docker/tablet/naoqi_sim_tablet.py`: the frame script reads the page's viewport line and tells the shell its layout width (`postMessage`); a touch in a page carries its scale (1280 over `innerWidth`); `touch_report` takes it.
- `docker/tablet/shell.html`: `viewport(width)`, the web view's frame that wide, 16:10, scaled to 1280, on the message from the web view's own frame.
- `tests/test_tablet_driver.py`: a touch on a page laid out on 1280 reported in the screen's own pixels.
- `tests-e2e/packages/naoqi_sim_test_tablet/html/sized.html`, `unsized.html`: a 1280×800 box with and without the line.
- `tests-e2e/test_tablet_live.py`: `innerWidth`/`innerHeight` 1280×800 with the line, the box filling the screen; 1707×1067 without it, the box on three quarters, white around it.
- `specs/services/tablet.md`: the web view, what was measured, the live test, open question 3.

## Steps

1. The frame script: in the web view's frame only (its parent the top page), the line's width (`width=<n>`; `device-width` or no line 1707; `initial-scale` alone 1707 divided by it; clamped 1 to 10000), told when the line is parsed (a mutation observer) and at `DOMContentLoaded`, only when it changed.
2. The shell sizes the frame on the message, checked to come from the web view's frame.
3. Touches in a page use the page's own width.
4. Tests, then the 2.5 image rebuilt and its live tier run.

## Verification

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`; the 2.5 live tier on an image built from the branch, the new test included.
