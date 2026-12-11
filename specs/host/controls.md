---
code:
  - src/naoqi_sim/controls.py
  - src/naoqi_sim/controls.html
  - src/naoqi_sim/config.py
  - src/naoqi_sim/sim.py
  - src/naoqi_sim/video_input.py
  - src/naoqi_sim/cli.py
  - src/naoqi_sim/audio_input.py
  - src/naoqi_sim/audio_output.py
tests:
  - tests/test_controls.py
  - tests/test_config.py
  - tests/test_sim.py
  - tests/test_cli.py
  - tests/test_video_input.py
  - tests-e2e/test_touch_live.py
  - tests-e2e/test_controls_robot_live.py
---

# Controls

**Status:** Implemented

## Purpose

What a person standing next to a NAO does to it with their hands, on a simulated one: touch its head, hold three sensors for three seconds, put a hand over its camera. The controls are a small web page a running `NaoqiSim` serves, with a button for each of these, and the HTTP API behind the page, which any program can call. The page also shows the robot's motors, posture and Autonomous Life, with buttons that ask NAOqi to change them ("The robot").

The controls own no signal. Each control drives the device or module that owns its signal: the touch sensors are the touch input's ([touch-input.md](touch-input.md)), the camera cover the video input's ([video-input.md](video-input.md)). A test in Python calls those through the `NaoqiSim` object and needs no page; the page is for a person, and its HTTP API for a program that is not Python or not the one that owns the `NaoqiSim`. More signals of the simulated robot get their control here as they are built (open question 1).

Two buttons are the user's rather than the robot's: muting their own microphone and their own loudspeakers ("The mutes"). Each drives the audio device that owns the signal, as the others do.

The robot's buttons are different: they own nothing either, and drive no device. Each one is a NAOqi call any qi client makes on a NAO (`ALMotion.wakeUp()`, `ALRobotPosture.goToPosture()`, `ALAutonomousLife.setState()`...), relayed by the server because a browser cannot speak qi. A program calls NAOqi itself, so `NaoqiSim` has no Python API for them.

## Decided

Decided Nov 25, 2026; the block's name, `controls`, is the user's.

### Why a page

- **Not the sim window.** naoqi-viewer's window ([viewer.md](viewer.md)) shows text, shapes in the scene and takes a few function keys; it has no buttons, and a mouse holds one thing at a time. The gesture that stops an activity on a NAO 2.1 is three sensors held 3 s ([touch-input.md](touch-input.md)).
- **It works without a window**: with a headless viewer, with no viewer, from another machine's browser through a tunnel.
- **No dependency**: Python's standard HTTP server and one static page; no GUI toolkit on three operating systems.
- The sim window stays where touches are seen, once naoqi-viewer shows the pressed sensors on the robot ([touch-input.md](touch-input.md), open question 1).

### The config block

```json
"controls": { "enabled": true, "port": null, "open": false }
```

| Key | Default | Meaning |
| --- | --- | --- |
| `enabled` | `false` | Serve the controls. Off by default: a library caller and a test drive the devices in Python |
| `port` | `null`: 5 above `naoqi.port`, 9564 on the default sim ([several-sims.md](../runtime/several-sims.md)) | The port, on `127.0.0.1` only |
| `open` | `false` | Open the page in the default browser once the robot is ready |

- The block is [config.md](../runtime/config.md)'s; the example files `2.1.json` and `2.8.json` turn it on and open the page, with both cameras fed (the webcam on the top one, the render on the bottom one) so either can be covered. `naoqi-sim run` does not turn it on by itself (decided Nov 27, 2026): off stays the default everywhere.
- `NaoqiSim.start()` checks the port is free with the others (step 1), starts the server after the input devices (step 7) and logs the page's address, which `naoqi-sim run` prints too; `stop()` stops it first and releases what it holds. `NaoqiSim.controls_url` is the address, `None` when the block is off.

### The page

One page, no build step, no external resource, shipped as package data (`src/naoqi_sim/controls.html`, served at `/`). It shows the robot's state as the server reports it, whoever changed it (the page, another page, a test in Python), polled a few times a second.

- **The title line**: the page's title and its connection status, and at its right end two small toggle buttons, one per mute ("The mutes"): **Mic** (a microphone icon) and **Robot** (a loudspeaker icon). Each shows only when its side can be muted: Mic with the `mic` source, Robot with a `DevicePlayer`. While muted, the button is filled in the warning colour, its icon struck through and its label says so ("Mic muted", "Robot muted"), so a forgotten mute is seen at once; `aria-pressed` and a tooltip say what it does. In a narrow window the title line wraps and the buttons stay at the top. On a Pepper with its tablet, the title line also links to the tablet's viewer, which opens in another tab ("Tablet ↗"; the state's `tablet.url`, [tablet.md](../services/tablet.md), "The viewer").
- **Touch**: an outline of the robot with its sensors (a NAO's 13, or a Pepper's 8 on its own outline, base and bumpers in place of legs and feet: the state names the robot's type and sensors, and the page draws those) and a legend for its two states, kept apart: **pressed** (filled: the robot feels it, whoever pressed it) and **selected** (a dashed outline: what the buttons press; the selection is the page's own and presses nothing). A click selects or unselects a sensor; "Select the head" selects the three head sensors, "Clear selection" empties it. The buttons press the selection, all its sensors together: "Tap" for 0.2 s, "Press for" the duration in the field beside it (0 to 60 s), "Keep pressed" until "Release all", which releases everything the page keeps pressed. Two lines under the buttons name the selected sensors and the pressed ones, with those the page keeps pressed.
- **Robot**, first in the side column, and first of all in one column (a narrow window, as beside the sim window), above Touch: four lines, each the robot's state as NAOqi reports it beside the buttons that change it ("The robot"): **Motors** (awake or resting) with "Wake up" and "Rest"; **Stiffness** (on, off, or partial with its range) with "On" and "Off"; **Posture** (NAOqi's name for it) with "Stand", "StandInit", "Sit" and "Crouch"; **Life** (its state and the focused activity) with "On" and "Off". While an action runs, the panel names it and its buttons are disabled; an action NAOqi refuses shows NAOqi's answer on the panel's own message line.
- **Cameras and gestures**, one panel: a "covered" switch per head camera, disabled for a camera with no source; "Stop the activity", which does the running version's gesture ([touch-input.md](touch-input.md), "What a touch does"): on 2.1 the three head sensors for 3.5 s; on 2.8 the top camera covered, the front sensor for 2 s, the camera uncovered. On 2.5 the button is not shown: a Pepper's gesture is not known yet ("The gesture").

### The HTTP API

JSON over HTTP on the same port; the page uses nothing else.

| Request | Body | Does |
| --- | --- | --- |
| `GET /` | | The page |
| `GET /api/state` | | `{"naoqi_version", "robot_type", "gestures": {"stop_activity": true}, "touch": {"sensors": [...], "pressed": [...], "held": [...]}, "cameras": {"top": {"covered": false, "fed": true}, "bottom": {...}}, "robot": {...}, "audio": {"input": {"mutable": true, "muted": false}, "output": {...}}}`: `robot_type` and `sensors` are the robot's (`nao` or `pepper`, and its touch sensors); `gestures.stop_activity` is true on every version today (false would be a version with no stop gesture); `pressed` by anyone, `held` by the controls; `robot` as "The robot" says; `audio` as "The mutes" says |
| `POST /api/touch/press` | `{"sensors": [...]}` | Presses them together |
| `POST /api/touch/release` | `{"sensors": [...]}`, or `{}` for all the controls hold | Releases them |
| `POST /api/touch/tap` | `{"sensors": [...], "duration_s": 0.2}` | Presses, waits, releases; answers at the release |
| `POST /api/cameras/<top or bottom>` | `{"covered": true}` | Covers or uncovers the camera |
| `POST /api/audio/input` | `{"muted": true}` | Mutes or unmutes the microphone ("The mutes") |
| `POST /api/audio/output` | `{"muted": true}` | Mutes or unmutes the loudspeakers |
| `POST /api/gestures/stop-activity` | | The version's stop gesture ("The gesture"); answers when it is done |
| `POST /api/robot/motors` | `{"action": "wake_up"}` or `"rest"` | `ALMotion.wakeUp()` or `rest()`; answers when it returns |
| `POST /api/robot/stiffness` | `{"on": true}` | `ALMotion.setStiffnesses("Body", 1.0 or 0.0)`. On a Pepper, 409 naming Wake up and Rest: its `ALMotion` ignores the call on the body with a warning in its log (`This API is not allowed on Body ... please use wakeUp() or rest()`, measured Dec 3, 2026), and a button that does nothing says nothing |
| `POST /api/robot/posture` | `{"posture": "Stand"}`: `Stand`, `StandInit`, `Sit` or `Crouch` | `ALRobotPosture.goToPosture(posture, 0.8)`; answers when it returns |
| `POST /api/robot/life` | `{"on": true}` | `ALAutonomousLife.setState("solitary" or "disabled")` |

Every `POST` answers the state as `GET /api/state` does, after the change.

- Sensor names are the touch input's, `"Head"` included. An unknown sensor, camera or gesture, a missing sensor list or a tap's `duration_s` outside 0 to 60 s answers 400 with `{"error": ...}`; an unknown path 404; a control whose device is not running (a camera with no source, a mute of a side that has none), a robot action while another runs, or `goToPosture` answering `False` 409; a failure inside NAOqi 500, with its message. Requests are served on their own threads, so a tap or a gesture in progress does not hold the page; gestures run one at a time.
- What the controls press is theirs: the touch input keeps a sensor pressed while the controls or the Python API hold it ([touch-input.md](touch-input.md), "The device"). The server releases its holds when it stops.
- **Local only.** The server binds `127.0.0.1` and has no authentication. Because any web page open in the user's browser can send requests to a local port, it refuses a request whose `Host` is not its own address (`127.0.0.1:<port>` or `localhost:<port>`) with 403, a `POST` whose `Origin` is another site's with 403, and one whose content type is not `application/json` with 415 (a form can post `text/plain` across sites without asking).

### The gesture

`stop_activity_gesture` in `controls.py`, which `sim.stop_activity_gesture()` runs with the API's hands and the controls with theirs:

- **2.1**: the three head sensors pressed together, held 3.5 s (past the 3 s threshold, [touch-input.md](touch-input.md)), released.
- **2.5 and 2.8**: the top camera covered, 0.5 s for the covered frames to reach [brightness-statistics.md](../services/brightness-statistics.md), the front sensor held 2 s (inside Life's 1 to 2.9 s window) and released, 0.5 s more so the release is seen while dark, as a hand leaves the head before the forehead, then the camera uncovered, unless it was covered before the gesture. `CameraNotFedError` (409 over HTTP) without a fed top camera.
  A Pepper's gesture is a NAO 6's: a real Pepper 2.5.10.7's Life configuration holds the same rule, and the front head sensor held under a hand over the camera, released before 3 s, stopped its running application (Dec 7, 2026; [touch-input.md](touch-input.md), "What a touch does, per version").

Life stops the activity a few seconds after the release on every version (2.6 s on the 2.1 sim, 0 to 3 s on 2.8, within the live tier's 8 s on 2.5); the gesture does not wait for it.

### The mutes

Decided Nov 27, 2026, at the user's request: the person at the computer silences their microphone or their loudspeakers without stopping the sim, from two buttons always in sight (the title line, not a panel).

- **The microphone** (`audio_input.source = "mic"`): its device is closed, the operating system's indicator goes off, and the robot hears silence at the normal cadence ([audio-input.md](audio-input.md), "Muting the microphone").
- **The loudspeakers** (`audio_output.mode = "play"`): the device plays silence; the robot plays on, its speech and sounds timed and reported as before, and a fake microphone still hears it ([audio-output.md](audio-output.md), "Muting the loudspeakers").
- `audio` in `GET /api/state`: per side, `mutable` (the `mic` source; a `DevicePlayer` sink) and `muted`. A mute of a side that is not mutable answers 409; `muted` missing or not a boolean 400.
- The state is the devices', so a mute from Python shows on the page. Neither survives a stop: the next run starts unmuted.
- In Python: `await sim.mute_input()`, `await sim.mute_output()`, `False` to unmute ([api.md](../runtime/api.md)).

### The robot

The four lines of the page's Robot panel, through the `/api/robot/*` requests. The server keeps its own qi session to NAOqi, opened when it starts and closed when it stops.

- **State**: `robot` in `GET /api/state` is `{"awake": ALMotion.robotIsWakeUp(), "stiffness": [min, max] of getStiffnesses("Body") (without a Pepper's three wheels, which have no stiffness and stay at 0, so a stiff Pepper reads on, not partial), "posture": ALRobotPosture.getPosture(), "life": ALAutonomousLife.getState(), "focus": focusedActivity(), "running": the action running or null}`, read at each request, so the page shows where the robot really is whoever moved it (the page, a qi client, Life). When NAOqi does not answer, `robot` is `{"error": ...}` and the rest of the state is served as usual.
- **One action at a time.** A posture takes up to 15 s; a second action while one runs answers 409 naming the running one, rather than two motions competing. The page disables the robot's buttons while `running` is set.
- **No rule of NAOqi's in the page.** A button is never disabled because of what the robot's state would make NAOqi do: NAOqi decides, and the page shows its answer. `goToPosture` answering `False` is a 409 naming the posture, an exception NAOqi raises a 500 with its message.
- **The postures** are the four a client uses most; the others of `getPostureList()` (`SitRelax`, `StandZero`, the lying ones, 2.1's `SitOnChair`) need physics the sim does not have.

As measured on both versions, Nov 27, 2026, with no client but the probe:

| Action | NAOqi does | Takes |
| --- | --- | --- |
| `goToPosture` with the stiffness off | Answers `True`: turns the stiffness on itself, then goes | 2 s to `Stand`, 12 to 15 s to `Sit` |
| `wakeUp()` | Stiffness on; from `Crouch` to `Stand`; seated, stays seated | 0 to 4 s |
| `rest()` | `Crouch`, stiffness off, `robotIsWakeUp()` false | 3 to 5 s |
| `setStiffnesses("Body", 0.0)` standing | Stiffness off, `robotIsWakeUp()` false; the robot stays standing: the sim has no physics | returns at once; 2.1 applies it a moment later, so the call's answer may show the old stiffness and the next poll the new |
| Life `solitary` from rest | Life wakes the robot and stands it up | 4 to 6 s |
| Life `disabled` | Life rests the robot: `Crouch`, stiffness off | 5 s |
| `rest()` with Life `solitary` | The robot rests; Life stays `solitary` | 5 s |
| `Stand` to `Crouch` or `Sit` | `True`, except that 2.8's `Sit` now and then answers `False` with the robot sitting ([posture-library.md](../services/posture-library.md), "Known issue"): the panel shows that `False` | 9 to 16 s |

`setState("interactive")` raises on 2.1 and is taken on 2.8; the page has no button for it (an activity's focus makes Life interactive).

### The camera cover

A covered camera sees what a hand over it gives, whatever feeds the camera: the video input injects a dark frame in place of its source's. On a real NAO 2.1 a hand over the top camera measures a mean of 17.5 and a deviation of 0.5 in 8-bit luminance, against 40 to 140 and 12 to 60 for the room (Nov 25, 2026); the dark frame is the grey that NAOqi turns into a luminance of 17.5 ([video-input.md](video-input.md), "The camera cover"). In Python: `await sim.cover_camera("top")`, `await sim.uncover_camera("top")`; [video-input.md](video-input.md), "The camera cover". What reads it:

- **2.8's stop gesture**, through [brightness-statistics.md](../services/brightness-statistics.md).
- **The people the robot tracks**: a covered camera loses them. On a NAO 2.1 the user session manager then asks the interactive activities to exit after 4 s, which the main dialog obeys (measured Nov 25, 2026).

### Specs this work changed

[config.md](../runtime/config.md) (the `controls` block), [api.md](../runtime/api.md) (`sim.touch`, `cover_camera`, `stop_activity_gesture`, `controls_url`, `CameraNotFedError`, the lifecycle steps), [video-input.md](video-input.md) (the cover), [devices.md](devices.md) (the touch input's row; the controls are not a device), [cli.md](../runtime/cli.md) (`run` prints the address).

### Tests

- **Fast tier** (`tests/test_controls.py`): the server over the real touch input and video input on fake NAOqi services: each request changes the device as the table says and `GET /api/state` shows it; the 400, 404 and 409 answers; the refused `Host`, `Origin` and content type; the holds released at stop; the page is served, names every sensor and loads nothing external; each version's gesture, step by step; the mutes over HTTP against the real `MicSource` and `DevicePlayer` on a fake `sounddevice` (the input stream closed and reopened, zeros written while muted, `audio` in the state, 409 for a side that is not mutable, 400 for a bad body), and the page's two buttons; the robot's buttons against a fake NAOqi that behaves as measured: each is its NAOqi call, the state is NAOqi's, one action at a time (409), `goToPosture` False (409), NAOqi raising (500) or not answering (`robot.error`, the rest of the state served), bad bodies (400).
- **Live tier** (`tests-e2e/test_touch_live.py`, the live tier runs with the controls on): through HTTP, a press reaches `ALTouch` and its event and the stop gesture stops a focused activity, on every version. `tests-e2e/test_controls_robot_live.py`: through HTTP, rest, a posture with the stiffness off, wake up, stiffness off and on, and Life on and off each reach NAOqi and show in `robot`, on both versions.

## Open questions

Decided Nov 27, 2026: `naoqi-sim run` leaves the controls off unless the config turns them on. Every question left is a deferral.

1. **More controls.** Candidates, each added with the signal's owner, none designed: the battery level and the charger, a push and a fall, the joints' temperature, a sound played into the fake microphone ([audio-input.md](audio-input.md)), a prop put in front of the robot ([props.md](props.md)).
2. **A command.** `naoqi-sim touch Head --for 3.5` and the like from another terminal, over this API. Deferred: `curl` does it today.
3. **The page's state transport.** Polling is enough for a handful of switches; server-sent events if the page gains anything that moves fast.
