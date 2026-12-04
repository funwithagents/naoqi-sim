# A Pepper's tablet, the test packages

**Status:** Done

Implements the remainder of step 4 of `specs/services/tablet.md` ("Steps", "Tests"): robot packages written as Pepper applications use the tablet in the 2.5 live tier, the way a Choregraphe application and a launcher of one's own do.

What it delivers:
- An application whose tablet boxes run on the sim as on a Pepper.
- A menu page started from the idle screen, starting applications through Life.
- The live tests the spec lists that are not written yet: a video, `executeJS`, an activity clearing a page.

It leaves out step 5 (the dialog, basic awareness, the video's sound, unplugging the tablet, the tablet in the sim window).

## Scope

- `tests-e2e/packages/naoqi_sim_test_tablet/` (new): a Choregraphe application doing what the tablet boxes do. In order:
  1. Show App: `loadApplication` then `showWebview`.
  2. It waits for the page's `ALTabletBinding.raiseEvent`.
  3. `executeJS`, whose script raises an event back.
  4. Show Image, from the package's `html/`.
  5. Play Video, of a clip of our own (a 3 s colour and tone, generated with ffmpeg).
  6. Tablet Touch: it waits for `onTouchDown`.

  Each step is reported on `NaoqiSimTest/Tablet`.
- `tests-e2e/packages/naoqi_sim_test_menu/` (new): a launcher of one's own.
  - Its service shows its menu page when the idle screen is touched.
  - The page lists, through its `QiSession`, the installed applications that support the robot's language, and starts the one touched with `ALAutonomousLife.switchFocus`.
- `tests-e2e/test_tablet_packages_live.py` (new):
  - the application run start to end, driven by `sim.tablet` touches;
  - the menu opened from the idle screen, an application started from it, and the tablet cleared as the activity starts;
  - an application without the robot's language not offered.
- `specs/services/tablet.md`: steps 3 and 4 marked built. The package services on 2.5 are already checked, since `test_robot_software_live.py` runs there. Also what a package without the robot's language does, as measured.
- `specs/services/tablet.md`: Implemented, steps 1 to 4 built, the live tests in its frontmatter.
- `specs/_index.md`, `plans/_index.md`: the statuses and this plan's row.

## Steps

1. The application package and its test. Then run it on the 2.5 sim, after checking with the other sessions that it is free.
2. The menu package and its test. Measure what `switchFocus` does with a package that lacks the robot's language, and write the test and the spec from that.
3. The spec, the indexes.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e/test_tablet_packages_live.py tests-e2e/test_tablet_live.py`.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
