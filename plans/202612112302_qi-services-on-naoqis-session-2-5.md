# Our qi services on NAOqi 2.5: on NAOqi's own session

**Status:** Done

Implements [several-sims.md](../specs/runtime/several-sims.md) ("Our qi services on 2.5: on NAOqi's own session"), with [system.md](../specs/services/system.md), [brightness-statistics.md](../specs/services/brightness-statistics.md) and [perception-stubs.md](../specs/services/perception-stubs.md). On 2.5, `ALSystem`, `_ALBrightnessStatistics` and `_UserIdentification` register on NAOqi's own session, the Python bridge's in `naoqi-service`, instead of a `qi.Session` of their own, so they advertise NAOqi's port and a host reaching published ports alone (Windows, Docker Desktop) reaches them, on any sim. 2.8 is unchanged: its gateway relays every service.

## Scope

- `docker/naoqi/services/system/naoqi_sim_system_core.py`, `docker/naoqi/services/perception-stubs/naoqi_sim_perception_stubs_core.py`: `naoqi_session()`, NAOqi's own session on 2.5 (`inaoqi._getDefaultSession()`), a session of its own connected to `NAOQI_SIM_INTERNAL_PORT` on 2.8.
- `docker/naoqi/services/system/naoqi_sim_system_qiservice.py`, `docker/naoqi/services/brightness-statistics/naoqi_sim_brightness_statistics_qiservice.py`, `docker/naoqi/services/perception-stubs/naoqi_sim_perception_stubs_almodule.py`: register on `naoqi_session()`.
- `tests/test_qi_service_session.py`: which session each core gives, per version.
- `tests-e2e/test_several_sims_live.py`: the 2.5 exception and the strict expected failure removed; the second sim's check calls `ALSystem` through its port.
- The specs above and [autonomous-life.md](../specs/container/autonomous-life.md): the session the modules register on.

## Steps

1. Measure on a 2.5 sim on another port (9759): `ALSystem` registered on `inaoqi._getDefaultSession()` advertises `tcp://127.0.0.1:9759`, its typed `systemInfo` and `diskFree` answer (done Dec 11, 2026).
2. `naoqi_session()` in both cores; the three modules use it.
3. The fast test; the live test made strict on every version.
4. Rebuild the 2.5 image, run the 2.5 live tier (the several-sims, system, perception and Life tests above all); rebuild 2.8 and run its system, perception and several-sims tests (its modules take the 2.8 branch of the same helper).
5. On the pull request, the Windows live workflow on 2.5 (started by hand, [ci.md](../specs/testing/ci.md)): `test_system_live.py` and `test_several_sims_live.py` pass there.

## What the work found

- Through NAOqi's own session, `ALVideoDevice.getImageRemote`'s binary image fails its conversion to Python ("Type mismatch"): the brightness statistics, registered there, read no picture, and Life's brightness test failed. On 2.5 the module calls `ALVideoDevice` and `ALMemory` through NAOqi's in-process `ALProxy`, as the 2.5 face detection does; it registers on NAOqi's session still.
- Results: the 2.5 live tier, 186 passed and 4 failed before that fix (the brightness test, a touch test, and the launchpad and tablet-switch tests, which failed on the branch below too); after it, the touch, system, several-sims and perception tests pass on 2.5 (31) and 2.8 (29).

## Verification

`uv run ruff check .`, `uv run pyright`, `uv run pytest`; the live tiers of step 4 and the CI of the pull request; step 5's run is reported on the pull request. Mark this plan `Done` (here and in [_index.md](_index.md)) once all pass.
