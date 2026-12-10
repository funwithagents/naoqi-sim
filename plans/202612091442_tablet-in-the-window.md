# A Pepper's tablet on the robot in the sim window

**Status:** Done

Implements [tablet.md](../specs/services/tablet.md) ("In the sim window", open question 5) and [viewer.md](../specs/host/viewer.md): the tablet's screen, each time it changes, painted on the Pepper drawn in naoqi-viewer's window, through naoqi-viewer's `set_screen` (its `screen.md`, commit `8748114`). Sim only, window only.

## Scope

- `docker/tablet/naoqi_sim_tablet.py` — `/api/frame` (the newest frame once newer than `after`, raw RGB at a size, its number), `Tablet.picture`, `decode_picture`
- `docker/tablet/Dockerfile` — Pillow, which decodes the screencast's JPEG frames
- `docker/tablet/shell.html` — the idle screen drawn 6 times a second on a timer, one distinct look per state
- `src/naoqi_sim/tablet.py` — `TabletClient.frame(after, width, height, wait)`
- `src/naoqi_sim/viewer.py` — `SimWorld.set_screen`, `TabletInWindow` (the forwarding thread)
- `src/naoqi_sim/sim.py` — started after the world when a window shows a Pepper with its tablet
- `pyproject.toml`, `uv.lock` — naoqi-viewer pinned to `8748114`
- `tests/test_tablet_driver.py`, `tests/test_tablet.py`, `tests/test_viewer.py`, `tests/test_sim.py`
- `specs/services/tablet.md`, `specs/host/viewer.md`

## Steps

1. naoqi-viewer: the display on its Pepper's tablet and `set_screen` (its own plan, `202612091435_tablet-screen.md` there).
2. The tablet: the frame counter and condition, `/api/frame` waiting up to 10 s, the decode cached per frame and size.
3. The host: `TabletClient.frame`, `TabletInWindow` asking for each newer frame at 640 × 400, at most 6 a second, stopping when the window closes or has no screen.
4. `NaoqiSim.start()`: after the world, with a window and a tablet; stopped first at teardown.
5. The cost measured (Dec 9, 2026: the tablet container's CPU per process, the idle screen's rate, the screencast on and off, the window's rate): the idle screen on a timer at 6 frames a second instead of a frame loop at 15, the screencast only while watched, the window at 6 pictures a second (every idle frame; 10 cost a video page 12% more of a core for no visible gain), its picture decoded straight at half size.
6. Specs.

## Verification

- Fast tier: the frame wait (a frame once newer, decoded once, nothing while still), the client's `frame`, the forwarding (each frame once, the rate, its stops), a windowed Pepper's start sending a picture and a headless one's not.
- Measured: the tablet container at about 9% of a core with nobody watching, 19% with the window (it was 31% and 36%).
- By hand: `naoqi-sim run --naoqi 2.5 --viewer` with the images rebuilt, an application's page on the robot's chest in the window, with the placeholder and Aldebaran's meshes.
- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
