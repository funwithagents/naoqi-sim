# The Pepper in the window

**Status:** Done

Implements what `specs/host/viewer.md` ("The robot drawn is the config's", open question 3), `specs/runtime/config.md` ("The robot"), `specs/host/video-input.md` ("A Pepper's cameras (2.5)") and `specs/host/props.md` now say: with naoqi-viewer's Pepper (its commit `727e136`), NAOqi 2.5 has the window, the rendered cameras and the props, and naoqi-sim tells the viewer which robot to draw. Leaves out Aldebaran's Pepper meshes (not published for naoqi-viewer yet: the Pepper is drawn with placeholder shapes) and the touch by double-click in the window, which is its own branch.

## Scope

- `pyproject.toml`, `uv.lock` — naoqi-viewer pinned to `727e136`
- `src/naoqi_sim/viewer.py` — `viewer_config` passes `world.robot`, the config's `robot.type`
- `src/naoqi_sim/sim.py` — hands the robot's type to `viewer_config`
- `src/naoqi_sim/config.py` — `WITHOUT_YET` empty: 2.5 takes the window and the `render` source
- `src/naoqi_sim/cli.py` — `fetch-meshes --robot`, passed to naoqi-viewer's, whose release now holds one archive per robot and asks for two `yes`
- `tests/test_viewer.py`, `tests/test_config.py`, `tests/test_cli.py` — the robot drawn; 2.5 taking the window and the render; the refusal itself tested on a version made to lack them
- `tests/test_versions_matrix.py` — an empty refused-fields table reads as none
- `tests-e2e/support.py` — `NO_RENDER` and `needs_render` gone, the video input's module out of `NOT_YET`
- `tests-e2e/test_video_input_live.py` — the cameras' field of view and the head's aim per robot
- `tests-e2e/test_life_live.py`, `test_perception_live.py`, `test_naoqisim_live.py`, `test_status_live.py`, `test_robot_info_live.py` — the render camera on every version; the face props at the top camera's height; the Pepper's portrait-fed Life test gone, the face props' test covering it
- `docs/` (features, the matrix, configuration, CLI, Python guide, getting started, troubleshooting, differences), `README.md`, `examples/configs/2.5.json` — the window and the render on 2.5
- the specs above, `specs/_versions.md`, `specs/_overview.md`, `specs/_index.md`
- the gaps a review of the specs and docs for NAO/Pepper symmetry found: stale lines, "both versions" rules that hold on every version, the Pepper in `touch-input.md`, the overview's tables
- and the rest of that review: `autonomous-life.md` to `Implemented`; `naoqi-fidelity.md` governing 2.8's entrypoint; stale "planned" lines; a Pepper's own facts in one place (`versions-and-robots.md`), linked from the features page, getting started and the differences page; the posture library's skip on a Pepper a `nao_only`, not a "not yet"; the README's opening as a list of versions and robots

## Steps

1. Pin naoqi-viewer; pass `world.robot` from `sim.py` through `viewer_config`.
2. Empty `WITHOUT_YET`; rework the fast tests that used 2.5 as the version lacking the window.
3. Live tier: drop the 2.5 skips of the render and props; give the camera test each robot's optics and an aim that puts the ball in view; run the render, props, perception and status modules on 2.5 and on 2.1 and 2.8.
4. The docs and the matrix: ✓ on 2.5, the refused table empty; the Pepper drawn with placeholder shapes until its meshes are published.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `NAOQI_SIM_E2E_VERSION=<version> uv run pytest tests-e2e/test_video_input_live.py tests-e2e/test_perception_live.py tests-e2e/test_life_live.py tests-e2e/test_status_live.py tests-e2e/test_naoqisim_live.py tests-e2e/test_robot_info_live.py` on 2.5, 2.8 and 2.1 (on 2.1 without `test_life_live`, unchanged there).
- `naoqi-sim run --naoqi 2.5 --viewer` opens a window with the Pepper (by hand).

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
