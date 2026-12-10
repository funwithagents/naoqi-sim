# A Pepper's tablet: the web view as the tablet's device

**Status:** Done

Implements [tablet.md](../specs/services/tablet.md) ("The screen, a `tablet` container"): the web view copies the tablet's model, a top-level mobile web view on a 1280×800 screen at a density of 0.75. A page sees a device of 1707×1067 CSS pixels (`screen`, the window's outer size) with `devicePixelRatio` 0.75. It is laid out as its viewport line asks, by Chromium's rules, from its first script. The shell, the image view and the idle screen keep 1280×800. It leaves out CSS media queries on `device-width`, the user agent, and a robot's own measurement (open questions 3 and 4).

## Scope

- `docker/tablet/shell.html`: `viewportWidth(content)`, the one set of rules (`width`, `device-width`, `initial-scale` within `minimum-scale`/`maximum-scale`, the wider of a width and a scale, the clamps, 1707 by default), and `applyViewport`, exposed as `shell.viewport`, used by the driver and by the page's message.
- `docker/tablet/naoqi_sim_tablet.py`: `viewport_content(html)`; the navigation route sizes the web view from the page's HTML before handing the page over; the frame script sets `screen`, `outerWidth`/`outerHeight` and `devicePixelRatio` in the web view's frames, and tells the shell the line's text when a script writes or changes it and once parsed.
- `tests/test_tablet_driver.py`: the line read from HTML (attribute order, quotes, case, comments, another meta, none).
- `tests-e2e/packages/naoqi_sim_test_tablet/html/zoomed.html`, `measured.html`, `measured-bare.html`, `rules.html`: a page that zooms from `screen.width`; a page that records its size while it loads, with and without the line; a page whose line comes from its address.
- `tests-e2e/test_tablet_live.py`: the page's device values and the shell's; a page reading its own size from its first script to its `load`, after a page of the other size; the rules, case by case.
- `specs/services/tablet.md`, `docs/reference/differences-from-a-real-robot.md`: the model, what is inferred, open question 3, known differences.

## Steps

1. The rules in the shell, applied from a line's text; the page's message carries the text.
2. The driver reads the line from the web view's page HTML in its navigation route and sizes the frame before fulfilling.
3. The device values in the web view's frames.
4. Tests; the 2.5 image rebuilt and its tablet live tests run.

## Verification

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`; the 2.5 tablet live tests on an image built from the branch.
