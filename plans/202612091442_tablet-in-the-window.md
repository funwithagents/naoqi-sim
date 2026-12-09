# A Pepper's tablet on the robot in the sim window

**Status:** In progress

Implements [tablet.md](../specs/services/tablet.md) ("In the sim window", open question 5) and [viewer.md](../specs/host/viewer.md): the tablet's screen, each time it changes, painted on the Pepper drawn in naoqi-viewer's window, through naoqi-viewer's `set_screen` (its `screen.md`, commit `7407eb8`). Sim only, window only.

## Scope

- `docker/tablet/naoqi_sim_tablet.py` — `/api/frame` (the newest frame once newer than `after`, raw RGB at a size, its number), `Tablet.picture`, `decode_picture`
- `docker/tablet/Dockerfile` — Pillow, which decodes the screencast's JPEG frames
- `src/naoqi_sim/tablet.py` — `TabletClient.frame(after, width, height, wait)`
- `src/naoqi_sim/viewer.py` — `SimWorld.set_screen`, `TabletInWindow` (the forwarding thread)
- `src/naoqi_sim/sim.py` — started after the world when a window shows a Pepper with its tablet
- `pyproject.toml`, `uv.lock` — naoqi-viewer pinned to `7407eb8`
- `tests/test_tablet_driver.py`, `tests/test_tablet.py`, `tests/test_viewer.py`, `tests/test_sim.py`
- `specs/services/tablet.md`, `specs/host/viewer.md`

## Steps

1. naoqi-viewer: the display on its Pepper's tablet and `set_screen` (its own plan, `202612091435_tablet-screen.md` there).
2. The tablet: the frame counter and condition, `/api/frame` waiting up to 10 s, the decode cached per frame and size.
3. The host: `TabletClient.frame`, `TabletInWindow` asking for each newer frame at 640 × 400, at most 10 a second, stopping when the window closes or has no screen.
4. `NaoqiSim.start()`: after the world, with a window and a tablet; stopped first at teardown.
5. Specs.

## Verification

- Fast tier: the frame wait (a frame once newer, decoded once, nothing while still), the client's `frame`, the forwarding (each frame once, the rate, its stops), a windowed Pepper's start sending a picture and a headless one's not.
- By hand: `naoqi-sim run --naoqi 2.5 --viewer` with the images rebuilt, an application's page on the robot's chest in the window, with the placeholder and Aldebaran's meshes.
- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
