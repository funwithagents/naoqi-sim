# A Pepper's tablet: the window switch, livelier bubbles, Life's disabled screen at boot

**Status:** Done

Implements three changes to [tablet.md](../specs/services/tablet.md) and [config.md](../specs/runtime/config.md): `tablet.window`, to keep the tablet's screen out of the sim window ("In the sim window", "On the host"); bubbles that visibly move on the idle screen ("The screen, a `tablet` container"); and the idle screen in Life's `disabled` state when a 2.5 sim boots with Life off ("`_ALAutonomousTablet` and Life's transitions"). It leaves out a `run` option for the window switch (the config file sets it) and what a real Pepper's tablet shows after a boot with Life off, which is not measured.

## Scope

- `src/naoqi_sim/config.py`: `TabletSettings.window`, default true, parsed as a bool.
- `src/naoqi_sim/sim.py`: the tablet sent to the window only with `tablet.window`.
- `docker/tablet/shell.html`: the bubbles' drift (15 to 40 px/s, each its own way) and swell (about 4 s).
- `docker/naoqi/entrypoint-2.5.sh`: `tablet_life_off`, `ALTabletService._setOpenGLState(0)` after the robot's state, with a tablet and Life off.
- `examples/configs/2.1.json`, `2.5.json`, `2.8.json`: the new field, as `naoqi-sim config` prints it.
- `specs/services/tablet.md`, `specs/runtime/config.md`, `docs/reference/configuration.md`: the field, the bubbles' pace, the boot's state.
- `tests/test_config.py`, `tests/test_sim.py`, `tests/test_entrypoint.py`: the field's default, parsing and refusal; a window with the tablet kept out of it gets no picture; the boot sets the state with Life off, not with Life on.

## Steps

1. `tablet.window` in the config, its spec and docs; `NaoqiSim` starts the tablet in the window only when it is true.
2. The bubbles: each a heading and a pace of 15 to 40 px/s at the default look's speed, the swell over about 4 s; checked by two pictures 1 s apart (about 10 times the old change).
3. The 2.5 entrypoint sets the idle screen's `disabled` state after `robot_state` when `NAOQI_SIM_TABLET` is 1 and `NAOQI_SIM_ROBOT_LIFE` is not `on`; the head keeps it until the tablet connects. Checked on a running 2.5 sim by hand (`qicli call ALTabletService._setOpenGLState 0 --hidden`: the tablet's state 0, the dot and pink bubbles).

## Verification

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`: all pass. Live: a 2.5 sim built from the branch boots with the tablet in state 0 and the bubbles moving; the 2.5 live tier's tablet tests pass.
