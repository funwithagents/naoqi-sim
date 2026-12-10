---
code:
  - docker/naoqi/services/posture-library/naoqi_sim_posture_library_core.py
  - docker/naoqi/services/posture-library/naoqi_sim_posture_library_almodule.py
  - docker/naoqi/services/posture-library/naoqi_sim_posture_library_qiservice.py
  - docker/naoqi/entrypoint-lib.sh
  - docker/naoqi/entrypoint-2.1.sh
  - docker/naoqi/entrypoint-2.8.sh
tests:
  - tests/test_posture_library_core.py
  - tests/test_entrypoint.py
  - tests-e2e/test_posture_library_live.py
  - tests-e2e/test_motion_live.py
---

# Posture library

**Status:** Implemented

Plans: [202611302125_posture-library-trim.md](../../plans/202611302125_posture-library-trim.md), [202612040214_posture-library-keep-21007.md](../../plans/202612040214_posture-library-keep-21007.md).

## Purpose

`ALRobotPosture` names the robot's posture and its family (`Standing`, `Sitting`, `LyingBack`...) after the nearest entry of its posture library, a file of 135 body shapes on 2.1 and 168 on 2.8. On a robot the comparison includes the torso's tilt. On the desktop NAOqi it does not ([naoqi-fidelity.md](../container/naoqi-fidelity.md), "Desktop NAOqi facts"), so the shape of a lying entry comes nearest to a standing robot in the middle of a gesture, and the family turns to `LyingBack` or `LyingBelly` while the robot stands.

Measured Nov 30, 2026, on both sims with the suite's own library, the family sampled every 0.2 s:

| | 2.1 | 2.8 |
|---|---|---|
| 120 s of `ALAnimatedSpeech` from `StandInit` | lying in 384 of 522 samples | 530 of 548 |
| 120 s from `Stand` | 233 of 555 | 542 of 542 |
| A real NAO 2.1's recorded gestures replayed (180 s; the robot itself read `Standing` throughout) | 229 of 867 | 104 of 843 |

What a lying reading does, each measured with the suite's own library:

- **Speech loses its gestures.** `ALAnimatedSpeech` moves the arms and the head only in a family it allows: 2.1 logs `robotbodytalk: Cannot move the arms in that posture` (153 times in the seven minutes above). With no gesture the joints stop moving, and the reading can stay.
- **A fall recovery starts.** A NAO's `fall-recovery` application takes every family but `Standing`, `Sitting`, `SittingOnChair` and `Crouching` for a fall, and Life then starts its recovery over the running activity.
- **The robot stands up from the ground it is not on.** With the family on `LyingBack`, `goToPosture("Stand")` plays the 26 s way up from lying on a standing robot: in the sim window the body goes up to 11 cm below the floor (measured on 2.8 with the viewer's model).
- **Life's disable leaves the robot standing**, its stiffness off, instead of crouched.
- **2.8 does not sit.** `goToPosture("Sit")` from `Stand` answers `False` after 16 s, the robot still standing.

The sim cannot lie down: nothing in it knows where the floor is. So naoqi-sim has `ALRobotPosture` use a library without the lying entries.

**A Pepper (2.5) needs none.** Its library (`postures_juliette.xml`) has five entries, all of family `Standing`: `Crouch`, `Stand`, `StandInit`, `StandZero` and an unnamed one between them, so no family can read lying: measured Dec 4, 2026 on the 2.5 sim, 60 s of `ALAnimatedSpeech` read `Standing` in all 305 samples. The module is not loaded there.

## Decided

### What is left out

The library is also the graph `goToPosture` moves through: each entry lists the entries a move can go to from it, with a cost. An entry is left out when both hold:

- its family is not an upright one (`Standing`, `Sitting`, `SittingOnChair`, `Crouching`);
- the route between two named upright postures (`Stand`, `StandInit`, `StandZero`, `Crouch`, `Sit`, `SitRelax`, 2.1's `SitOnChair`) does not go through it. The route is the cheapest one, followed in its own direction; where several cost the same, the one with the lowest id at each step.

The second rule keeps the entries the robot sits down over: sitting down goes over the right side, four entries of family `Right`. Over the left side costs the same, and NAOqi does not take it on the sims; its four entries (`Left`, the higher ids) are left out with the others. **Kept, they stop 2.8 from sitting**: measured Dec 1, 2026, 24 times `goToPosture` from `Stand` to `Sit` or `SitRelax`, the robot sat down 6 times with them, left standing the other times, and 24 times without them.

One entry stays whatever the rule says: **21007**, the left side's first, which NAOqi asks for by its id at each sit-down. Left out, both versions log `posture: unexpectedly, posture with id "21007" is not in the posture library` twice at each `goToPosture("Sit")`, and on 2.1 `naoqi-bin` then aborts (`free(): invalid size`) in two sit-downs out of three, every client losing its session (measured Dec 4, 2026, on a fresh sim and in the live tier). Neither erasing the running library first (`_eraseAllPostures`) nor removing the link to it (`_removeNeighbourFromPosture`) stops the lookup: NAOqi asks for the id itself. Kept as it is, a `Left` entry linked to the kept `Sitting` one before it, the error is gone and 2.1 sat down and stood up five times in five; on 2.8 the error is gone too, the robot in `Sit` ten times in ten (the call answering `True` 8 times: the "Known issue" below). Its one kept link goes to the `Sitting` entry before it, and only that entry links to it: it is on no route, and no route between the named postures costs less with it, so no move goes through it.

On both versions that leaves out 77 entries (every `LyingBack`, `LyingBelly`, `LyingLeft`, `LyingRight`, `Belly` and `Unknown` one, and the `Left` ones but 21007) and keeps the rest: 58 on 2.1, 91 on 2.8.

### The side the robot sits down over keeps its family, as on a NAO

The four kept entries are written as they are, `Right`: while it sits down or gets up, the sim's family reads `Right` for one to two seconds. A NAO reads a side there too: a real NAO 2.1 read `Left` for 2 to 4 s on the way down and `Left` or `Right` for about 2 s on the way up (measured Oct 16 and Dec 3, 2026).

A NAO's `fall-recovery` application takes a side for a fall, but only while Life is `solitary` with nothing focused: its launchpad plugin belongs to the `solitary` group. Measured Dec 3, 2026, on a real NAO 2.1 and on the 2.1 sim with the same application installed, Life `solitary`:

| | Real NAO 2.1 | 2.1 sim |
|---|---|---|
| `goToPosture("Sit")` from a client, nothing focused | reads `Left`, the recovery takes the focus 7 s after the call, the robot reaches `Sit` (the call answers `True`) and the recovery stands it up again | reads `Right`, the recovery takes the focus 7 s after the call, the robot reaches `Sit` (the call answers `False`) and the recovery stands it up again |
| `switchFocus("dialog_posture/bhv_sit_down")`, then `bhv_stand_up` (a NAO's own behaviors, each a `goToPosture`) | reads `Left` under the focused behavior, no recovery: the robot sits, stays, and gets up | reads `Right`, no recovery: the robot sits, stays, and gets up |

So under Life with that application, a robot is sat down by an activity, not by a client from outside, on a NAO as on the sim. Writing the entries as `Sitting` would let the outside call work, and make the sim do what a robot does not: they are left as they are.

### How

naoqi-sim writes a library of its own and has `ALRobotPosture` load it. The suite's file is read, never changed, and the rule is computed from the file at each boot, the one id NAOqi asks for aside (`share/naoqi/robot_posture/postures_naoh25.xml`; every robot naoqi-sim runs has a NAO H25's body).

A hidden module, `_NaoqiSimPostureLibrary`, with one method:

| Method | What it does |
|---|---|
| `trim()` | Reads the suite's library file and writes ours, `naoqi_sim_postures.xml`, beside it (the suite's folder is the one place where both versions' `ALRobotPosture` finds a library by name: 2.1 also looks in the user's data folder, 2.8 does not, measured): the kept entries, as they were but for their links to the others. Then `ALRobotPosture._loadPostureLibraryFromName("naoqi_sim_postures.xml")` and `_generateCartesianMap()`: the family is read from a map of the library's shapes, which a load leaves as it was (measured without it: the family reads empty through gestures, and NAOqi logs `posture with id "5001" is not in the posture library` hundreds of times). Answers `[left out, kept]`, and writes `NaoqiSim/PostureLibrary` (`erased 77, kept 58`) |

- **Called by the entrypoint**, once NAOqi has booted and before anything moves the robot ([container.md](../container/container.md), "Entrypoint"). A failure fails the boot: a sim whose family can read lying is not ready.
- **Called twice, it loads the same library twice.**
- **A library NAOqi does not load is an error**: a failed load leaves 2.1's `ALRobotPosture` with no library at all (2.8's keeps the one it had), so the module loads the suite's back and raises.
- **The file is in NAOqi's own format**: each type of the archive declared on its first element, an unnamed entry's name written in long form (`<name></name>`: NAOqi's reader stops at the short one), the counts corrected.
- **NAOqi logs no error at the load, while the robot gestures or while it sits down** (21007 kept: "What is left out"). The move goes over the right side.
- One core (`naoqi_sim_posture_library_core.py`: the file's parsing, the rule, the written library, the load) under an `ALModule` on 2.1 and a qi service on 2.8 ([service-replacement.md](../container/service-replacement.md)).

**Why a file, not an erase.** Erasing the entries from the running library (`_erasePosture`, then `_generateCartesianMap`) gives the same readings, but NAOqi logs an error for each link an erased entry leaves, about 25 lines at boot.

### What a client sees

Measured Dec 1, 2026, the same loads as in "Purpose":

| | 2.1 | 2.8 |
|---|---|---|
| Lying readings, the three loads above | 0 of 2,045 samples | 0 of 2,036 |
| 2.1's `Cannot move the arms` and `the head` warnings | 0 | |
| Twelve transitions through `Sit` and `SitRelax` (from and to `Stand`, `StandInit`, `Crouch`) | 12 of 12 | the robot in the posture 12 of 12, the call answering `True` 10 times ("Known issue") |
| Life on, 40 s of gestures, `setState("disabled")`, four times | `Standing` throughout, then `Crouch`, 4 of 4 | the same, 4 of 4 |

- **The family is never a lying one**: an upright one, or `Right` for a second or two while the robot sits down or gets up.
- **Both versions sit down.** On 2.8 the call's answer is not always `True` ("Known issue"). A config may start either robot sitting ([autonomous-life.md](../container/autonomous-life.md), "The state at boot").
- **There is no lying posture**: `getPostureList()` does not name `LyingBack` and `LyingBelly`, and `goToPosture` to them answers `False` at once.
- **No fall recovery starts by mistake** during gestures, with a NAO 2.1's `fall-recovery` installed and Life on. While the robot sits down it starts where a NAO's does (above).
- **An application may change the robot once it sits.** A NAO's "Stay relaxed" (`stay-relaxed`, a solitary activity launched once the family is `Sitting`) takes the stiffness of the arms and legs off, so `robotIsWakeUp()` turns false: seen on a 2.8 sim whose package store had it, and on a real NAO 2.1 one second after it sat down (Dec 3, 2026).

### Known issue: on 2.8, sitting down sometimes answers `False`

On 2.8, `goToPosture` to `Sit` or `SitRelax` from a standing posture sits the robot down every time, and now and then answers `False`: measured Dec 1, 2026, on a freshly started sim, 6 of 24 calls, and 7 of 72 in another run. The robot is in `Sit` after 11 s either way; a `True` comes after about 18 s, a `False` after about 16.7 s, NAOqi logging `PostureManager: Perturbation during gotoPosture`. The same call again answers `True` within 5 s. Slower moves fail less (speed 0.5: 1 of 10; 1.0: 4 of 10). 2.1 does not do it (12 of 12). How the library is trimmed does not change it: the entries erased from the running library, the side written as `Sitting`, and the trimmed library in the suite file's place from NAOqi's start all give the same.

- **Workaround**: a client that needs the answer reads `getPosture()`, or calls again.
- The boot's `setup.posture = "sit"` reads the posture, not the answer.

### Known issue: on 2.1, `naoqi-bin` sometimes aborts at a sit-down

On 2.1, `goToPosture("Sit")` from `Stand` sometimes ends with `naoqi-bin` aborting (`free(): invalid size` or `free(): invalid next size (fast)`), every client losing its session; NAOqi logs nothing about the posture library before it. Measured Dec 7, 2026:

- On CI, in about one live-tier run in two, always in `test_the_robot_sits_down_over_its_side_and_gets_up` (after the module's 30 s of animated speech), while `test_motion_live`'s sit-down passed in the same runs.
- On a desktop: that module, 1 run in 7; a loop of `Stand`, one animated sentence, `Sit`, 1 abort in 29 sit-downs; a loop of `Stand`, `Sit` without speech, 1 abort in about 50; 20 sit-downs after speech with the suite's own library loaded back, none, too few to clear or blame the trimmed library.

Measured again on CI, Dec 7 to 10, 2026: 19 of 63 2.1 live-tier runs, the CI job passing in most of them since the test expects it (below). In the same runs `naoqi-bin` also died three times at boot, right after `core.naoqi: NAOqi is ready...` and before the entrypoint moved the robot (`double free or corruption (!prev)`, once a segmentation fault), in sims the tests boot themselves; the harness's own boots retry and would hide others. Whether it is the same corruption is not known. The one boot that failed in `goToPosture` (`Socket disconnected`) was a config booting the robot sitting: the default boot does not call `goToPosture` (it rests the robot).

Cause not found. To find it, a 2.1 crash now leaves `naoqi-bin`'s backtrace in the container's log ([container.md](../container/container.md), "Entrypoint"), which the live tier shows.

- **Workaround**: none from a client; the live tier brings the robot back after it ([testing.md](../testing/testing.md)), and its sit-down test expects the closed session on 2.1, not strictly, as an intermittent known issue.

### What it does not do

- **The robot cannot lie down or fall.** A lying posture needs to know where the floor is.
- **The side is always the right one**: a NAO goes down over either side.

## Tests

- **Fast tier** (`tests/test_posture_library_core.py`), on small libraries written for the tests in NAOqi's format: the lying entries go and the side the robot sits down over stays; of two equally cheap routes the lower ids stay; a route is followed in its direction; a file with or without its closing tag reads the same; the written library has the kept entries and no link to another; the side keeps its family; the file keeps NAOqi's format when its first entry is left out; the load, twice the same, and a library NAOqi refuses fails with the suite's loaded back; an unreadable file is an error. `tests/test_entrypoint.py`: the call's place in each version's sequence, before any move, its log line, and a boot that fails when it fails.
- **Live tier** (`tests-e2e/test_posture_library_live.py`), on both versions: the key says what was left out; through 30 s of animated speech the family stays `Standing`; a lying posture is refused; the robot sits down over its side and gets up, the family a side on the way and never a lying one. `tests-e2e/test_motion_live.py`: the robot sits down, on 2.8 as on 2.1. Both check the posture reached, and the call's answer on 2.1 only ("Known issue").

## Open questions

None.
