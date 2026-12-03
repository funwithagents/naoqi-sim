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

Decided and built Nov 30, 2026 (the side's family and the load from a file: user, the same day), after the posture family's misreading became blocking: applications paused by a fall recovery, speech without gestures, the robot drawn through the floor. Plan: [202611302125_posture-library-trim.md](../../plans/202611302125_posture-library-trim.md).

## Purpose

`ALRobotPosture` names the robot's posture and its family (`Standing`, `Sitting`, `LyingBack`...) after the nearest entry of its posture library, a file of 135 body shapes on 2.1 and 168 on 2.8. On a robot the comparison includes the torso's tilt. On the desktop NAOqi it does not ([naoqi-fidelity.md](../container/naoqi-fidelity.md), "Desktop NAOqi facts"), so the shape of a lying entry comes nearest to a standing robot in the middle of a gesture, and the family turns to `LyingBack` or `LyingBelly` while the robot stands.

Measured Nov 30, 2026, on both sims as shipped, the family sampled every 0.2 s:

| | 2.1 | 2.8 |
|---|---|---|
| 120 s of `ALAnimatedSpeech` from `StandInit` | lying in 384 of 522 samples | 530 of 548 |
| 120 s from `Stand` | 233 of 555 | 542 of 542 |
| A real NAO 2.1's recorded gestures replayed (180 s; the robot itself read `Standing` throughout) | 229 of 867 | 104 of 843 |

What follows from a lying reading, each seen on the sims:

- **Speech loses its gestures.** `ALAnimatedSpeech` moves the arms and the head only in a family it allows: 2.1 logs `robotbodytalk: Cannot move the arms in that posture` (153 times in the seven minutes above). With no gesture the joints stop moving, and the reading can stay.
- **A fall recovery starts.** A NAO's `fall-recovery` application takes every family but `Standing`, `Sitting`, `SittingOnChair` and `Crouching` for a fall, and Life then starts its recovery over the running activity.
- **The robot stands up from the ground it is not on.** With the family on `LyingBack`, `goToPosture("Stand")` plays the 26 s way up from lying on a standing robot: in the sim window the body goes up to 11 cm below the floor (measured on 2.8 with the viewer's model).
- **Life's disable leaves the robot standing**, its stiffness off, instead of crouched.
- **2.8 cannot sit.** `goToPosture("Sit")` from `Stand` answered `False` after 16 s, the robot still standing.

The sim cannot lie down: nothing in it knows where the floor is. So naoqi-sim takes the lying entries out of the library.

## Decided

### What is left out

The library is also the graph `goToPosture` moves through: each entry lists the entries a move can go to from it, with a cost. An entry is left out when both hold:

- its family is not an upright one (`Standing`, `Sitting`, `SittingOnChair`, `Crouching`: the four a fall recovery does not take for a fall);
- the route between two named upright postures (`Stand`, `StandInit`, `StandZero`, `Crouch`, `Sit`, `SitRelax`, 2.1's `SitOnChair`) does not go through it. The route is the cheapest one, followed in its own direction; where several cost the same, the one with the lowest id at each step.

The second rule keeps the entries the robot sits down over: sitting down goes over the right side, four entries of family `Right`. Over the left side costs the same, and NAOqi never took it on the sims; its four entries (`Left`, the higher ids) are left out with the others. **Kept, they stop 2.8 from sitting**: measured Dec 1, 2026, 24 times `goToPosture` from `Stand` to `Sit` or `SitRelax`, the robot sat down 6 times with them, left standing the other times, and 24 times without.

On both versions that leaves out 78 entries (every `LyingBack`, `LyingBelly`, `LyingLeft`, `LyingRight`, `Belly`, `Left` and `Unknown` one) and keeps the rest: 57 on 2.1, 90 on 2.8.

### The side the robot sits down over reads `Sitting`

The four kept `Right` entries take the family `Sitting`. A NAO reads a side family while it sits down and gets up (a real NAO 2.1, Life off, measured Oct 16, 2026: `Left` for 4 s on the way down, `Right` for 2 s on the way up), and a NAO's `fall-recovery` application takes a side for a fall. Measured Nov 30, 2026 on the 2.1 sim, Life `solitary`, the application installed, the entries still `Right`: `goToPosture("Sit")` read `Right`, the recovery took the focus at once and stood the robot up again, the call answering `False`. With the entries `Sitting`, the robot sits and stays, and gets up, the recovery never started ("What changes for a client"). Whether a real NAO's recovery starts the same way is not measured (open question 1); on the sim, sitting down must work under Life.

### How

naoqi-sim writes a library of its own and has `ALRobotPosture` load it. The suite's file is read, never changed, and no list of ids is written in naoqi-sim: the rule is computed from the file at each boot (`share/naoqi/robot_posture/postures_naoh25.xml`; every robot naoqi-sim runs has a NAO H25's body).

A hidden module, `_NaoqiSimPostureLibrary`, with one method:

| Method | What it does |
|---|---|
| `trim()` | Reads the suite's library file and writes ours, `naoqi_sim_postures.xml`, beside it (the suite's folder is the one place where both versions' `ALRobotPosture` finds a library by name: 2.1 also looks in the user's data folder, 2.8 does not, measured): the kept entries, without their links to the others, the side's family changed. Then `ALRobotPosture._loadPostureLibraryFromName("naoqi_sim_postures.xml")` and `_generateCartesianMap()`: the family is read from a map of the library's shapes, which a load leaves as it was (measured without it: the family reads empty through gestures, and NAOqi logs `posture with id "5001" is not in the posture library` hundreds of times). Answers `[left out, kept]`, and writes `NaoqiSim/PostureLibrary` (`erased 78, kept 57`) |

- **Called by the entrypoint**, once NAOqi has booted and before anything moves the robot ([container.md](../container/container.md), "Entrypoint"). A failure fails the boot: a sim whose family can read lying is not ready.
- **Called twice, it loads the same library twice.**
- **A library NAOqi does not load is an error**: a failed load leaves 2.1's `ALRobotPosture` with no library at all (2.8's keeps the one it had), so the module loads the suite's back and raises.
- **The file is in NAOqi's own format**: each type of the archive declared on its first element, an unnamed entry's name written in long form (`<name></name>`: NAOqi's reader stops at the short one), the counts corrected.
- **NAOqi logs no error at the load or while the robot gestures.** While it sits down, both versions log `posture: unexpectedly, posture with id "21007" is not in the posture library` a few times at each `goToPosture`: the first entry of the left side, which NAOqi asks for whatever the library holds (measured too with the trimmed library in the suite file's place from NAOqi's start). The move then goes over the right side.
- One core (`naoqi_sim_posture_library_core.py`: the file's parsing, the rule, the written library, the load) under an `ALModule` on 2.1 and a qi service on 2.8 ([service-replacement.md](../container/service-replacement.md)).

Erasing the entries from the running library instead (`_erasePosture`, then `_generateCartesianMap`) was built first and works the same, but NAOqi logs an error for each link an erased entry leaves, about 25 lines at boot, and an entry's family cannot be changed that way.

### What changes for a client

Measured Dec 1, 2026, on the images built with it, the same loads as above:

| | 2.1 | 2.8 |
|---|---|---|
| Lying readings, the three loads above | 0 of 2,045 samples | 0 of 2,036 |
| 2.1's `Cannot move the arms` and `the head` warnings | 0 | |
| Twelve transitions through `Sit` and `SitRelax` (from and to `Stand`, `StandInit`, `Crouch`) | 12 of 12 | the robot in the posture 12 of 12, the call answering `True` 10 times ("Known issue") |
| Life on, 40 s of gestures, `setState("disabled")`, four times | `Standing` throughout, then `Crouch`, 4 of 4 | the same, 4 of 4 |
| Life `solitary`, `goToPosture("Sit")` then `("Stand")` | sits, stays 20 s, gets up, both `True`; a NAO 2.1's `fall-recovery` installed, never started | sits, stays 20 s, gets up, both `True` |

- **The family is always an upright one.**
- **2.8 sits down.** Its failure was the same misreading, not the missing inertial sensor. The call's answer is not always `True` ("Known issue"). A config may start the 2.8 robot sitting: `setup.posture = "sit"` is no longer refused there ([autonomous-life.md](../container/autonomous-life.md), "The state at boot").
- **The lying postures are gone**: `getPostureList()` no longer names `LyingBack` and `LyingBelly`, and `goToPosture` to them answers `False` at once. On 2.8 they already failed; on 2.1 they were played, the robot through the floor.
- **No fall recovery starts by mistake**, during gestures or while the robot sits down, with a NAO 2.1's `fall-recovery` installed and Life on.
- **An application may still change the robot once it sits.** A NAO 6's "Stay relaxed" (`stay-relaxed`, a solitary activity launched after 5 s in the `Sitting` family) takes the stiffness of the arms and legs off, as it does on a robot, so `robotIsWakeUp()` turns false: seen on a 2.8 sim whose package store had it.

### Known issue: on 2.8, sitting down sometimes answers `False`

On 2.8, `goToPosture` to `Sit` or `SitRelax` from a standing posture sits the robot down every time, and now and then answers `False`: measured Dec 1, 2026, on a freshly started sim, 6 of 24 calls, and 7 of 72 in another run. The robot is in `Sit` after 11 s either way; a `True` comes after about 18 s, a `False` after about 16.7 s, NAOqi logging `PostureManager: Perturbation during gotoPosture`. The same call again answers `True` within 5 s. Slower moves fail less (speed 0.5: 1 of 10; 1.0: 4 of 10). 2.1 does not do it (12 of 12). The library is not the cause: the entries erased from the running library, the side left `Right`, and the trimmed library in place from NAOqi's start all gave the same.

- **Workaround**: a client that needs the answer reads `getPosture()`, or calls again.
- The boot's `setup.posture = "sit"` reads the posture, not the answer.

### What it does not do

- **The robot cannot lie down or fall.** A lying posture needs to know where the floor is.
- **The family does not read `Left` or `Right` while the robot sits down**, where a NAO's does: a client that waits for a side family never gets it.

## Tests

- **Fast tier** (`tests/test_posture_library_core.py`), on small libraries written for the tests in NAOqi's format: the lying entries go and the side the robot sits down over stays; of two equally cheap routes the lower ids stay; a route is followed in its direction; a file with or without its closing tag reads the same; the written library has the kept entries and no link to another; the side reads `Sitting`; the file keeps NAOqi's format when its first entry is left out; the load, twice the same, and a library NAOqi refuses fails with the suite's loaded back; an unreadable file is an error. `tests/test_entrypoint.py`: the call's place in each version's sequence, before any move, its log line, and a boot that fails when it fails.
- **Live tier** (`tests-e2e/test_posture_library_live.py`), on both versions: the key says what was left out; through 30 s of animated speech the family stays `Standing`; a lying posture is refused; under Life the robot sits down, stays sitting and gets up, the family never a side. `tests-e2e/test_motion_live.py`: the robot sits down, on 2.8 as on 2.1. Both check the posture reached, and the call's answer on 2.1 only ("Known issue").

## Open questions

1. **A real NAO's fall recovery while it sits down under Life.** A real NAO reads a side family on its way down, and its `fall-recovery` takes one for a fall, so its recovery may start there too. To measure on a real NAO 2.1, Life `solitary`, `goToPosture("Sit")` from a client. If it does not start, what keeps it from starting is what the sim lacks; if it does, the sim is kinder than a robot here, by decision.
