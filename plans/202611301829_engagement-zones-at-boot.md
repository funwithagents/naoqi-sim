# Engagement zones at boot

**Status:** Done

Implements `setup.engagement_zones` in [config.md](../specs/runtime/config.md) ("The engagement zones"), with the entrypoint's calls in [container.md](../specs/container/container.md) ("Entrypoint") and [engagement-zones.md](../specs/services/engagement-zones.md) ("The settings"). A config can set `ALEngagementZones`' two distances and its limit angle at boot, before Life starts. No command-line option: the zones are a config file's, like the languages. The module itself does not change.

## Scope

- `src/naoqi_sim/config.py`: `EngagementZonesSettings` (three floats, a NAO's defaults, checked with a NAO's rules) and `SetupSettings.engagement_zones`
- `src/naoqi_sim/stack.py`: `NAOQI_SIM_ENGAGEMENT_ZONES` in `compose_env`, empty with the defaults
- `docker/compose.yaml`: the variable passed to both NAOqi services
- `docker/naoqi/entrypoint-lib.sh`: `engagement_zones`, the setters in the order the values allow
- `docker/naoqi/entrypoint-2.1.sh`, `entrypoint-2.8.sh`: `engagement_zones` before `robot_state`
- `examples/configs/2.1.json`, `2.8.json`: the block written out (what `naoqi-sim config` prints)
- `docs/reference/configuration.md`: the block in the whole file and its table
- `tests/test_config.py`, `tests/test_stack.py`, `tests/test_entrypoint.py`: functional tests
- `tests-e2e/test_robot_state_live.py`: a sim started with the block answers its values

## Steps

1. `EngagementZonesSettings(_Loaders)`, frozen: `first_limit_distance=1.5`, `second_limit_distance=2.5`, `limit_angle=90.0`. `__post_init__` refuses a non-finite number, an angle outside 0 to 180, a first distance under 0 or not under the second, with the module's texts. `parse` reads the three with `_as_number`. `SetupSettings.engagement_zones` parses it as a nested block (`setup.engagement_zones.<key>` in errors).
2. `compose_env`: `NAOQI_SIM_ENGAGEMENT_ZONES` is `""` when the block equals `EngagementZonesSettings()`, otherwise `f"{first!r},{second!r},{angle!r}"` (floats, which qicli's `--json` reads as floats).
3. `compose.yaml`: `NAOQI_SIM_ENGAGEMENT_ZONES: ${NAOQI_SIM_ENGAGEMENT_ZONES:-}` on both NAOqi services.
4. `entrypoint-lib.sh`: `engagement_zones` returns at once when the variable is empty. Otherwise it splits the three values, calls `setSecondLimitDistance` then `setFirstLimitDistance` when the second is over 1.5 (the module's first at boot), the other order otherwise, then `setLimitAngle`, each with `--json`, a failure failing the boot, and logs `engagement zones: <first> m, <second> m, <angle> degrees`. The comparison goes through `awk` (bash has no floats).
5. Both entrypoints call `engagement_zones` right before `robot_state`.
6. Regenerate the example files with `naoqi-sim config --naoqi <v> --viewer --webcam --mic --controls`; update the docs page.
7. Tests (below); then the spec statuses back to `Implemented` and this plan `Done`.

## Verification

- `tests/test_config.py`: the default block; each refused value with its key path (`setup.engagement_zones.limit_angle`, ...); an unknown key; the round trip through `to_dict`/`from_dict`.
- `tests/test_stack.py`: the variable empty with the defaults and with the defaults written out, the three values otherwise.
- `tests/test_entrypoint.py`: no call with the variable empty; both orders (zones that grow, zones that shrink) before the robot's state on both versions; a refused setter failing the boot.
- `tests-e2e/test_robot_state_live.py`: the getters answer a configured block and compute with it, Life on (both versions).
- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
