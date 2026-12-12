# The packages volume, and the live tier's own

**Status:** Done

Implements [container.md](../specs/container/container.md) ("Package store", another volume), [config.md](../specs/runtime/config.md) ("The packages volume"), [cli.md](../specs/runtime/cli.md) (`--packages-volume`) and [testing.md](../specs/testing/testing.md) ("Live tier": the robot's packages are the tier's own). `naoqi.packages_volume` names the Docker volume of the robot's installed packages, kept apart from the sim's own. The live tier runs every robot on a volume of its own (`naoqi-sim_packages-<version>-test`), deleted before its first boot and after its last stop, so the packages a user installed on their sim never change the tier's results and the tier never touches them. A sim's own volume keeps its name, so an upgrade keeps what was installed.

## Scope

- `src/naoqi_sim/config.py`: `NaoqiSettings.packages_volume`, `None` or a name Docker accepts.
- `src/naoqi_sim/stack.py`: `packages_volume(config)`, the volume a config mounts; `NAOQI_SIM_PACKAGES_VOLUME` in `compose_env`.
- `docker/compose.yaml`: each version's volume named `${NAOQI_SIM_PACKAGES_VOLUME:-<project>_packages-<version>}`.
- `src/naoqi_sim/cli.py`: `--packages-volume VOLUME` among the robot options.
- `examples/configs/2.*.json`: regenerated (`"packages_volume": null`).
- `tests/test_config.py`, `tests/test_stack.py`, `tests/test_cli.py`: the field's checks, the volume each config mounts (Python and compose agree, a call naming none resolves the sim's own), the option.
- `tests-e2e/support.py`, `tests-e2e/conftest.py`, `tests-e2e/test_several_sims_live.py`: `live_packages_volume`, `remove_packages_volume`; every live robot on its own volume.
- Docs: `docs/reference/configuration.md`, `docs/reference/cli.md`, `AGENTS.md`.

## Steps

1. The config field and its check; the volume in `stack` and compose, the sim's own unchanged (`naoqi-sim_packages-2.8`, `naoqi-sim-9659_packages-2.8`).
2. The CLI option; the example files.
3. The live tier on its own volumes, deleted around each version's run and around the second sim.
4. Run the 2.5 tests that failed on a volume of a real Pepper's apps (the launchpad test, the two tablet activity tests) with that volume in place: they pass, and the user's volume is unchanged after.
5. The full live tier on 2.5, and the several-sims tests on 2.1 and 2.8.

## What the work found

- A real Pepper's 80 apps in the user's 2.5 volume failed three live tests: `run_dialog_dev` (a Pepper's dialog activity, launched when a tracked person is in zone 1 with a focused user) took Life to interactive, the focus and the tablet. With the tier on its own volume, the three pass beside that volume, which is left as it was (Dec 12, 2026).
- Results: the full 2.5 live tier, 189 passed; the several-sims and packages tests on 2.1 and 2.8, 6 passed each; no test volume left after.

## Verification

`uv run ruff check .`, `uv run pyright`, `uv run pytest`; steps 4 and 5; the CI of the pull request. Mark this plan `Done` (here and in [_index.md](_index.md)) once all pass.
