---
code:
  - docker/naoqi/services/system/naoqi_sim_system_core.py
  - docker/naoqi/services/system/naoqi_sim_system_almodule.py
  - docker/naoqi/services/system/naoqi_sim_system_qiservice.py
  - docker/naoqi/entrypoint-2.1.sh
  - docker/naoqi/entrypoint-2.5.sh
  - docker/naoqi/entrypoint-2.8.sh
tests:
  - tests/test_system_core.py
  - tests/test_entrypoint.py
  - tests/test_qi_service_session.py
  - tests-e2e/test_system_live.py
---

# ALSystem

**Status:** Implemented

Designed and built Dec 9, 2026, by [plans/202612091409_alsystem.md](../../plans/202612091409_alsystem.md).

## Purpose

`ALSystem` added on every version: the robot's system service, which none of the desktop suites has. Until now naoqi-sim left it out on purpose, so that its absence would tell a client it was not on a robot ([naoqi-fidelity.md](../container/naoqi-fidelity.md)). That signal has no reader left: every client that tells naoqi-sim from a robot asks for the `NaoqiSim` service first ([status-service.md](../container/status-service.md)), and naoqi-viewer's pose source only reads `ALSystem` once `NaoqiSim` is not there. Meanwhile robot software that a NAO or a Pepper always has `ALSystem` for fails on the sim:

| Caller | Calls | On the sim without `ALSystem` |
| --- | --- | --- |
| Follow Me and Walk to the Ball (a NAO 2.1's applications) | `systemVersion`, from a box's `onLoad` (`ALProxy("ALSystem")`) | The behavior does not load: the application never starts |
| The shutdown dialog (`dialog_shutdown`, 2.1) | `reboot`, `shutdown`, in a `try` | Says it cannot |
| A Pepper's settings page (`robot-page`, 2.5), served by the robot's web server ([tablet.md](tablet.md)) | `robotName`, `systemVersion`, `systemInfo` (reading its `buildID` and `buildDate` fields), `timezone`, `setTimezone`, `setRobotName`, `changePassword`, `reboot`, `shutdown` | "Cannot find service 'ALSystem'": the page does not start |
| A Pepper's applications and services (`boot-config`, `move-pepper`, the cloud services, `pepper-play`) | `systemVersion`, `robotName`, `systemInfo`, `timezone` | Fail where they ask |

So naoqi-sim gives every version an `ALSystem` that answers what a robot's says about itself, and refuses what it does to the machine.

## Decided

### What it answers

The API is the robot's: the methods of the public ALSystem reference for each version, with the hidden ones a real NAO 2.1's `ALSystem` lists (read on one, Nov 2026).

| Method | Answer |
| --- | --- |
| `systemVersion()` | The image's NAOqi version (`NAOQI_SIM_NAOQI_VERSION`, the same as `NaoqiSim/NaoqiVersion`): `2.1.4.13`, `2.5.10.7`, `2.8.7.4`. A real NAO 2.1.4.13 says `2.1.4.13` |
| `previousSystemVersion()` | `""`: as a robot that has not just been updated, the reference says |
| `systemInfo()` | `SystemInfo` (`systemVersion`, `buildDate`, `buildID`): the version above, `""` for the date (not known), and `<robot>-naoqi-sim-<version>` for the id (`nao-naoqi-sim-2.1.4.13`, `pepper-naoqi-sim-2.5.10.7`), the robot read from the model file the entrypoint chose. A Pepper's settings page tells a NAO from a Pepper by `nao-` in the id, so it names the robot the sim runs |
| `robotName()` | The robot's name, `robot.name` from the config: the container's hostname, where NAOqi's dialog reads it ([config.md](../runtime/config.md), "The robot") |
| `setRobotName(name)` | `False`, nothing changed, `ALSystem/RobotNameChanged` not raised: the name is the config's, and a robot's new name only takes effect at its next boot, which the sim does not do |
| `timezone()` | The time zone last set, `Etc/Universal` at first: what a Pepper's settings page sets for any language but Japanese |
| `setTimezone(timezone)` | `True` and kept for `timezone()` when the image knows the zone (`/usr/share/zoneinfo/<timezone>`), `False` otherwise; 2.8's image has no zone files, so there any name of the zones' form (`Area/Location`, as `Europe/Paris`) is taken. Only the answer changes: the container's clock and NAOqi's stay as they are |
| `freeMemory()`, `totalMemory()` | The container's available and total memory in kB, from `/proc/meminfo`, the unit the reference gives |
| `diskFree(all)` | One `PartitionInfo` (`filesystem`, `path`, `size`, `free`, in bytes): the partition that holds the user's data (`/home/nao`), as 2.8's reference says; `all` is taken and has no effect, as there |
| `_prepareNaoqiStop()`, `_initializeSystemNotification()` | Nothing, at once: NAOqi's own calls must never slow its stop |
| `_boardFirmwareUpdateError()` | `[]`: no board on the sim |
| `reboot()`, `shutdown()`, `upgrade(image, checksum)`, `factoryReset(image, checksum)`, `changePassword(old, new)` | Refused: an error naming the method and saying naoqi-sim does not do it (below) |

- **What it does to the machine is refused, never faked.** A client that reboots the robot then waits for it to go away and come back; a stub that answered and did nothing would leave it waiting. An error says at once that the sim does not do it. The robot's own callers already expect a failure: the shutdown dialog calls them in a `try`. Restarting NAOqi on `reboot` is left for later (open question 1).
- **Per version**: 2.1's `ALSystem` has `upgrade` and not `factoryReset`, as a real NAO 2.1's; 2.5 and 2.8 have both, as their reference does. `robotIcon` is left out: nothing is known to call it, and the sim has no robot icon file.
- **Signals and events.** On 2.5 and 2.8 the service declares the robot's signals (`systemUpdateFailed`, `systemUpdateSucceeded`, `userDiskError`, `userDiskSpaceFull`, `userDiskSpaceNearlyFull`) and never raises them; on 2.1 an `ALModule` has no signals. `ALSystem/RobotNameChanged` is never raised, since the name never changes.
- **Every call is logged** to `/home/nao/system.jsonl` in the container, with its arguments and answer or error, as the perception stubs log theirs.
- **The status service says it is ours**: the module writes `NaoqiSim/System/Source` = `stub` at load (`none` before), so a client or a test tells it from a robot's ([status-service.md](../container/status-service.md)).

### Telling the sim from a robot

`ALSystem` existing no longer means a robot. A client tells naoqi-sim from a robot by the `NaoqiSim` service, as the overview prescribes and every known client does; [status-service.md](../container/status-service.md) is the contract. A client that took `ALSystem` for a robot now sees a robot, which is what the sim is for.

### Where it runs

A Python 2.7 module of ours inside NAOqi ([service-replacement.md](../container/service-replacement.md)), in `docker/naoqi/services/system/`: a core tested on the host, under one shell per object model.

- **2.1**: an `ALModule` on the broker (`naoqi_sim_system_almodule`), so a behavior's `ALProxy("ALSystem")` finds it; its hidden methods bound by hand, as an `ALModule` binds no method whose name starts with `_`. An `ALModule` declares no struct: `systemInfo` and `diskFree` answer lists in the structs' order, where a Python 3 client of a robot's gets them by field name. It answers integers in 32 bits, so `diskFree`'s sizes are doubles (exact up to 2^53): as integers a 561 GB disk came back as 1.7 GB, its free space larger than its size (measured Dec 9, 2026).
- **2.5 and 2.8**: a qi service (`naoqi_sim_system_qiservice`), as the brightness statistics are on both ([brightness-statistics.md](brightness-statistics.md)), so `systemInfo` and `diskFree` declare their structs: a Pepper's settings page reads `systemInfo`'s fields by name, and a Python 3 client gets them as dicts (measured on both). A box's `ALProxy("ALSystem")` finds it. On 2.5 it registers on NAOqi's own session, the Python bridge's, so it advertises NAOqi's port and a host reaching published ports alone reaches it; on 2.8 on a session of its own, which the gateway relays ([several-sims.md](../runtime/several-sims.md), "Our qi services on 2.5: on NAOqi's own session").
- The loader loads it right after the status module, before any built-in that could ask for it; the entrypoint checks `ALSystem` answers with our other added names.

### Tests

- **Fast tier** (`tests/test_system_core.py`): each answer from a given environment, hostname, memory, mounts and zone files; the time zone kept only when known; `setRobotName` refused and the name unchanged; each refused method's error names it; the method set per version; every call logged. The entrypoint test checks each version loads the module and waits for `ALSystem`.
- **Live tier** (`tests-e2e/test_system_live.py`, each version; passing on all three, Dec 9, 2026): `systemVersion` equals `NaoqiSim/NaoqiVersion`, `robotName` the config's name, `systemInfo`'s id names the robot, `NaoqiSim/System/Source` is `stub`, `reboot` and `shutdown` fail and NAOqi still answers; on 2.1 a behavior that creates `ALProxy("ALSystem")` in its `onLoad` and calls `systemVersion` loads and runs, as Follow Me's does.

### Measured

- **Follow Me and Walk to the Ball run on the 2.1 sim** (a real NAO 2.1's packages, Dec 9, 2026): both start and are still running 4 s later, and the log shows each one's `systemVersion` call; before, their behavior did not load.
- A box's `ALProxy("ALSystem")` finds it on every version, the qi service of 2.5 and 2.8 included.

## Open questions

Every question left is a deferral.

1. **`reboot` as a NAOqi restart.** A test of an application that reboots the robot would need the container's NAOqi restarted and the sim's devices to reconnect; not needed by any caller yet.
2. **2.5's and 2.8's methods on a real robot.** Taken from the public reference; a real Pepper's and a NAO 6's method lists, hidden ones included, are to read. Their build ids' form too.
3. **What NAOqi's own modules call.** Measured Dec 9, 2026 from the module's log, over a boot, a minute of running and a stop: on 2.1 and 2.8 nothing of NAOqi's calls it; on 2.5 one of the suite's modules (which one is not known: no Python of the suite names the methods) asks `systemVersion` and `systemInfo` once, the moment `ALSystem` registers. None calls `_prepareNaoqiStop`, `shutdown` or `reboot`; their answers stay as decided in case a robot's module does.
