# A Pepper's tablet, the live tests and their package

**Status:** Done

Implements step 4 of `specs/services/tablet.md` ("Steps", "Tests"). The live tier checks what only the running tablet can show; every member's answer and state stay in the fast tier.

What it delivers:
- The live tests, one per feature that needs Chromium, the screen or NAOqi's own modules.
- The tablet's place in Life's lifecycle, with the live tier's own launcher activity.
- An application doing what Choregraphe's tablet boxes do.
- Two fixes those tests found: a paused GIF is now frozen on screen, and a drag is reported to its end.

It leaves out:
- A launcher's menu, which is the launcher's to test, with the same means.
- Step 5: the dialog, basic awareness, the video's sound, unplugging the tablet, the tablet in the sim window.

## Scope

- `tests-e2e/packages/naoqi_sim_test_tablet/` (new): the tablet's test content, all of our own: a page, an image, an animated GIF and a 6 s video generated with ffmpeg. Also a Choregraphe application doing what the tablet boxes do, each step reported on `NaoqiSimTest/Tablet`:
  1. Show App, then waiting for the page's event;
  2. `executeJS`;
  3. Show Image;
  4. Play Video;
  5. Tablet Touch.
- `tests-e2e/test_tablet_live.py`: rewritten by the contract's groups.
  - Pages, touches, images and the GIF, the video, the input dialog, the screen.
  - Life's transitions, and a page outliving an activity's start but not its end, with the Life scenario's launcher activity.
  - The application.
- `docker/tablet/shell.html`: an image drawn as an element; a paused GIF frozen on a canvas; no pan on the tablet's own views.
- `docker/tablet/naoqi_sim_tablet.py`: a cancelled pointer reported as the finger's up.
- `tests-e2e/support.py`: why the Life scenario does not run on 2.5 yet. The main dialog needs `ALSignsAndFeedback`.
- `tests/test_sim.py`: a free tablet port in the shared config.
- Specs:
  - `specs/services/tablet.md`: Implemented; step 4 and the tests as built; Life and an activity as measured; drags and GIFs.
  - `specs/container/autonomous-life.md`: open question 9, why the main dialog does not start on 2.5.
  - `specs/container/container.md`: open question 5, the same.
- Docs:
  - `docs/features.md`, `docs/reference/versions-and-robots.md` and `docs/reference/differences-from-a-real-robot.md`: Life and the tablet, the dialog on a Pepper, drags in a page.
  - `docs/guides/python.md`: testing an application on the tablet.
- `specs/_index.md`, `plans/_index.md`: the statuses.

## Steps

1. Measure Life and an activity with the tablet on the 2.5 sim, using the live tier's own packages.
2. Write the test package and the tests. Fix what they find in the tablet.
3. Update the specs and docs. Tell the other sessions using the sim the strategy: naoqi-sim tests the tablet's features, and a launcher tests itself with `sim.tablet` and Playwright.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e`.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
