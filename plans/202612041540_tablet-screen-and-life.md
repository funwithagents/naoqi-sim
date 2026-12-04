# The tablet's screen, its viewer, and Life's tablet

**Status:** In progress

Implements step 3 of `specs/services/tablet.md`:
- "The tablet's link";
- "`_ALAutonomousTablet` and Life's transitions";
- "The screen, a `tablet` container";
- "The viewer";
- "On the host".

It also covers the first live tests of step 4. A Pepper's sim has its tablet by default: the screen runs in a container, the user watches and touches it in a browser, `sim.tablet` drives it from Python, and Life clears it as on a robot.

It deliberately leaves out:
- the tablet in naoqi-viewer's window;
- the video's sound;
- unplugging the tablet while the sim runs;
- the menu-page test package (the rest of step 4).

The previous plan, [202612041431](202612041431_tablet-head-web-server-and-service.md), built the head's side and is In progress only for its live verification. The live tests here cover that too.

## Scope

**The `tablet` container** (`docker/tablet/`, new): a Debian image with Debian's Chromium (H.264), Python 3.12, Playwright (driving the browser over the DevTools protocol) and aiohttp.
- `naoqi_sim_tablet.py`, the driver:
  - Starts Chromium headless with a DevTools port, site isolation off.
  - Connects to the head's link on `198.18.0.1:9568`, retrying every second.
  - Draws the state the head sends in its shell page: the layers, the idle states, the dialogs.
  - Answers the head's requests (`load`, `image`, `video`, `video_time`, `preload`, `js`, `reload`).
  - Reports pages, touches, events, console messages, videos, images and dialog input back to the head.
  - Serves on 9565 the viewer (a screencast over a WebSocket, keeping the last frame), the HTTP API `sim.tablet` uses (`/api/state`, `/api/screenshot`, `/api/touch`, `/api/type`) and `/health`.
  - Relays the DevTools port to the container's address for the published 9567.
- `shell.html` and `viewer.html`, our own pages: no Aldebaran artwork.
- `Dockerfile`.

**Compose** (`docker/compose.yaml`):
- the `tablet` network, `198.18.0.0/24`, gateway `198.18.0.254`;
- `naoqi25` on it at `198.18.0.1`, beside its default network, and given `NAOQI_SIM_TABLET`;
- the `tablet` service (profile `2.5`) at `198.18.0.2`, publishing `127.0.0.1:${NAOQI_SIM_TABLET_PORT:-9565}:9565` and `127.0.0.1:9567:9567`, with a healthcheck on `/health`.

**The 2.5 image**:
- `Dockerfile.naoqi-2.5`: the robot's `autonomy.cfg` installed at `/home/nao/.config/naoqi/autonomy.cfg`, as 2.8 installs a NAO's.
- `entrypoint-2.5.sh`: with `NAOQI_SIM_TABLET=1`, `autonomoustablet._ALAutonomousTablet` after `dialog`, checked at boot.

**Host code**:
- `src/naoqi_sim/config.py`: the `tablet` block, `TabletSettings(enabled, port, open)`.
  - `enabled` defaults to true on a Pepper and false on a NAO; true on a NAO is a `ConfigError`.
  - `port` must not be 9567 or one of the sim's fixed ports.
- `src/naoqi_sim/docker_images.py`: `TABLET_IMAGE`, `TABLET_CONTAINER`, the 2.5 tags; the `tablet` image built and verified with 2.5; `wait_tablet`.
- `src/naoqi_sim/stack.py`: the `tablet` service when the config runs it; `NAOQI_SIM_TABLET` and `NAOQI_SIM_TABLET_PORT`; waiting for the tablet's health and then for the head to see it (`NaoqiSim/Tablet`).
- `src/naoqi_sim/tablet.py` (new module): `TabletClient` over the HTTP API:
  - `state()`, `screenshot()` (an RGB array), `touch(x, y)`, `drag(points)`, `type(text)`, `wait_for(view, timeout)`;
  - `cdp_url`, and `web_frame(browser)` for a test's Playwright.
- `src/naoqi_sim/sim.py`:
  - step 1 checks the tablet's ports;
  - `NaoqiSim.tablet` (a `TabletClient`, `None` without a tablet) and `NaoqiSim.tablet_url`;
  - the viewer opened in the browser when `tablet.open`.
- `src/naoqi_sim/cli.py`: `--tablet` (`tablet.open`) and `--no-tablet`; the tablet's address printed once ready.
- `src/naoqi_sim/__init__.py`: `TabletSettings`, `TabletClient`.

**Tests**:
- `tests/test_config.py`: defaults, the NAO refusal, the port checks.
- `tests/test_tablet.py`: the client against a fake tablet API.
- `tests/test_tablet_driver.py`: the driver's link and its state rendering against a fake head, without a browser where none is needed.
- `tests/test_stack.py`, `tests/test_sim.py`, `tests/test_cli.py`, `tests/test_docker_images.py`: services, environment, ports, URL, the build.
- `tests/test_entrypoint.py`: `_ALAutonomousTablet` with the tablet.
- `tests-e2e/test_tablet_live.py` (2.5), using the test's own Playwright over `sim.tablet.cdp_url`:
  - a page loaded and shown, its event received;
  - a touch received in the robot's coordinates;
  - a screenshot showing it;
  - Life started, an activity focused, the page cleared.
- `tests-e2e/test_absent_live.py`: `ALTabletService` present on a Pepper with its tablet.

**Docs and specs**:
- `docs/`: the configuration and CLI references, the Python guide, the matrix (the tablet ✓ on 2.5), the differences page.
- `examples/configs/2.5.json`.
- `specs/runtime/config.md`, `api.md`, `cli.md`, `specs/container/container.md`, `specs/container/autonomous-life.md`, `specs/_versions.md`, `specs/_index.md`, and `tablet.md`'s frontmatter.
- `AGENTS.md`: the project map.

## Steps

1. **The config block and its tests.**
2. **The `tablet` container**: the driver, its pages and its image, and the driver's fast tests against a fake head.
3. **Compose, the 2.5 image's Life configuration and `_ALAutonomousTablet`**, and the entrypoint's test.
4. **The host side**: `docker_images`, `stack`, the `tablet` module, `sim`, `cli`, and their tests.
5. **By hand on a 2.5 sim built from the branch**: a Choregraphe-style application's page shown in the viewer, a touch received, a video playing, Life clearing a page.
6. **The live tier**: `test_tablet_live.py`, `test_absent_live.py`, and the 2.5 live tier as a whole. This needs the machine's Docker idle and the image rebuilt from the branch, so ask the other sessions first.
7. **The docs, specs and indexes.**

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `naoqi-sim fetch-and-build-images --naoqi 2.5` from the branch, boot verified with the tablet.
- `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e`.
- By hand: `naoqi-sim run --naoqi 2.5 --tablet` opens the viewer; a page, a touch, a video.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
