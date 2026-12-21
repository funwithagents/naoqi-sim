# Versions and robots

What runs on each NAOqi version, side by side. Where the simulated robot differs from a real one, on every version, is in [differences-from-a-real-robot.md](differences-from-a-real-robot.md).

## The versions

| NAOqi | Robot | Choregraphe to connect with | Disk (downloads, image) |
|---|---|---|---|
| 2.1.4.13 | NAO V5 (the default) or NAO V4 | 2.1.4.13 | about 7 GB |
| 2.5.10.7 | Pepper 1.8 | 2.5.10.7 | about 7 GB |
| 2.8.7.4 | NAO V6 | 2.8.7.4 | about 11 GB |

The three engines (voice, faces, speech recognition) are shared by every version: their 1.5 GB is part of each figure above and is stored once. Each NAOqi version runs the robots that ran it, and no other: `--naoqi` picks the version, and `--robot-version` (or `robot.version`) the robot among that version's.

## What works where

✓: as on that robot. *not yet*: refused or missing on that version for now. –: that robot does not have it.

<!-- matrix -->
| | 2.1 · NAO V5, V4 | 2.5 · Pepper | 2.8 · NAO V6 |
|---|---|---|---|
| Voice (`ALTextToSpeech`, `ALAnimatedSpeech`), thirteen languages | ✓ | ✓ | ✓ |
| Sound files (`ALAudioPlayer`) | ✓ | ✓ | ✓ |
| Microphones (`ALAudioDevice`): your microphone, or sounds a test plays | ✓ | ✓ | ✓ |
| Speech recognition and the dialog | ✓ | ✓ | ✓ |
| Cameras from your webcam (`--webcam`) | ✓ | ✓, top and bottom; the depth camera gets no frames | ✓ |
| Cameras from the 3D scene (`"render"`) | ✓ | ✓, top and bottom | ✓ |
| Faces and objects placed in the scene (`sim.props`) | ✓ | ✓ | ✓ |
| The 3D window (`--viewer`) | ✓ | ✓ | ✓ |
| Face detection, people perception, engagement zones | ✓ | ✓ | ✓ |
| Autonomous Life `solitary`: follows a face, opens a user session | ✓ | ✓ | ✓ |
| Life goes `interactive` when a person walks up | ✓, with an activity you install | ✓, with an activity you install | ✓, with an activity you install |
| Gesture that stops an activity | ✓, three head sensors held 3 s | ✓, a hand over the top camera and the front head sensor | ✓, a hand over the top camera and the front head sensor |
| Touch sensors | 13 | 8 | 13 |
| Motion | ✓ | ✓, 17 joints and 3 wheels: `moveTo` moves the base | ✓ |
| Postures at start (`setup.posture`) | crouch, stand, sit | crouch, stand | crouch, stand, sit |
| The robot's system service (`ALSystem`): NAOqi version, robot's name; no reboot or shutdown | ✓ | ✓ | ✓ |
| Robot packages installed | `animations` | `animations`, tactile gestures, signs and feedback | `animations`, tactile gestures, signs and feedback |
| The robot's web server: applications' pages at `http://127.0.0.1:9566/apps/<package>/`, `QiSession` in a page | *not yet* | ✓ | *not yet* |
| Tablet (`ALTabletService`), seen and touched in your browser (`--tablet`) | – | ✓ | – |
<!-- /matrix -->

What is built and measured on each version, with the reasons, is in [specs/_versions.md](../../specs/_versions.md).

## Refused when a config loads

A config that asks a version for what it does not have yet is refused when it loads, naming the field, with a reason ending in `not on NAOqi <version> yet`. Every version takes every field today:

<!-- refused -->
None.
<!-- /refused -->

A posture the robot does not have is refused too: `setup.posture: a pepper has no 'sit' posture; it has: 'crouch', 'stand'`. So is a robot the version does not run: `robot.version: NAOqi 2.8 does not run a nao v5; it runs: nao v6`.

## Each robot

| | NAO V4, V5 (2.1) | Pepper 1.8 (2.5) | NAO V6 (2.8) |
|---|---|---|---|
| Touch sensors | `Head/Touch/Front`, `Middle`, `Rear`; each hand's `Back`, `Left`, `Right`; each foot's `Bumper/Left`, `Bumper/Right` | `Head/Touch/Front`, `Middle`, `Rear`; `LHand/Touch/Back`, `RHand/Touch/Back`; `Bumper/Back`, `Bumper/FrontLeft`, `Bumper/FrontRight` | as the V5 |
| NAOqi's postures | Stand, StandInit, StandZero, Crouch, Sit, SitRelax | Crouch, Stand, StandInit, StandZero | as the V5 |
| Head cameras' field of view | 60.97° × 47.64° | 57.2° × 44.3° | as the V5 |
| In the window | Aldebaran's NAO meshes after `naoqi-sim fetch-meshes`, simple shapes otherwise | Aldebaran's Pepper meshes after `naoqi-sim fetch-meshes`, simple shapes otherwise | as the V5 |
| Colours (`robot.color`, the first is the default) | V4: orange, light-blue; V5: red, blue, orange | white | grey |

### A Pepper's own

| | |
|---|---|
| **Speech** | `ALAnimatedSpeech` with the 208 standing gestures of a Pepper's `animations` package |
| **Cameras** | Top and bottom, fed from your webcam or rendered from the 3D scene at the Pepper's height. The depth camera gets no frames |
| **Motion** | 17 joints and 3 wheels; `ALMotion.moveTo` moves the base, in the window too. Its `ALMotion` ignores `setStiffnesses` on the body, so the controls page's stiffness switch answers that it does not take it: use Wake up or Rest |
| **Tablet** | `ALTabletService` with the tablet's whole API, the robot's web server on `127.0.0.1:9566`, the screen a browser of its own, watched and touched at `http://127.0.0.1:9565/`. Life brings its idle screen back when an application ends, as on a Pepper. `--no-tablet` unplugs it |
| **Autonomous Life** | `solitary`: basic awareness follows a face it sees, the person counts in the engagement zones, and Life opens a user session on them. It goes `interactive` for a person with an activity you install, as on a NAO 2.1, and the main dialog the activity starts runs in it with your topics. A real Pepper starts it from a store application, which is not public and not in naoqi-sim |
