---
code:
  - src/naoqi_sim/touch_input.py
  - src/naoqi_sim/sim.py
  - src/naoqi_sim/viewer.py
tests:
  - tests-e2e/test_robot_software_live.py
  - tests/test_touch_input.py
  - tests/test_sim.py
  - tests-e2e/test_touch_live.py
---

# Touch input

**Status:** Implemented

## Purpose

The robot's touch sensors as a host device ([devices.md](devices.md)): a NAO's three head tactile sensors, six hand sensors and four foot bumpers; a Pepper's three head sensors, the back of each hand and the three bumpers of its base ("The sensors"). On naoqi-sim a test touches the robot through the API, and a person through the controls page ([controls.md](controls.md)) or with a double-click on a sensor in the sim window ("The sim window"), so code that reacts to touch runs as on the robot: Choregraphe's tactile head boxes, `ALBasicAwareness`'s touch stimulus, Autonomous Life's gesture that stops the running activity, a client's own handlers.

Several sensors held at once, for a chosen time, is the case that matters: it is how a person stops an activity on a NAO (below), and a mouse click on the robot cannot do it. So the API and the controls page come first, and the sim window's double-click on one sensor is a convenience on top.

## Decided

### The sensors

The sensors `ALTouch.getSensorList()` names, by those names. They are the robot's, so the device takes them from the config's `robot.type` ([config.md](../runtime/config.md), "The robot"), not from the NAOqi version. A NAO's 13, on 2.1 and 2.8:

| Group | Sensors |
| --- | --- |
| Head | `Head/Touch/Front`, `Head/Touch/Middle`, `Head/Touch/Rear` |
| Hands | `LHand/Touch/Back`, `LHand/Touch/Left`, `LHand/Touch/Right`, `RHand/Touch/Back`, `RHand/Touch/Left`, `RHand/Touch/Right` |
| Feet | `LFoot/Bumper/Left`, `LFoot/Bumper/Right`, `RFoot/Bumper/Left`, `RFoot/Bumper/Right` |

A Pepper's 8, on 2.5 (what its `ALTouch` lists, measured Dec 3, 2026):

| Group | Sensors |
| --- | --- |
| Head | `Head/Touch/Front`, `Head/Touch/Middle`, `Head/Touch/Rear` |
| Hands | `LHand/Touch/Back`, `RHand/Touch/Back` |
| Base | `Bumper/Back`, `Bumper/FrontLeft`, `Bumper/FrontRight` |

A sensor the robot does not have is refused by name, listing the robot's (a NAO's foot on a Pepper, a Pepper's bumper on a NAO): `ValueError` from the API, 400 from the controls.

The chest button is left out (decided Nov 25, 2026): `ALTouch` does not list it and `ALChestButton` runs on neither NAO sim.

### The device

- **One state, several hands.** The device holds the set of pressed sensors. The API (holder `api`), the controls page (`controls`) and the sim window (`window`) all press and release through it, so each sees what the others did, and a sensor stays pressed while at least one of them holds it.
- **Always on.** The device has no source to choose and captures nothing of the user, so it has no config block: a running `NaoqiSim` starts it with the other inputs (step 6 of "Lifecycle", [api.md](../runtime/api.md)) and stops it with them, releasing every sensor first. The stop is best effort: if NAOqi died while a sensor was held, the release fails, is logged at debug level, and the session is closed all the same. A release at any other time writes 0.0 before it forgets the holder, so a release that fails leaves the sensor pressed, as its key still says.
- **An ordinary qi client that writes one key per sensor**, as the video input calls one method: no service is replaced. A press writes 1.0 into the sensor's value key (`Device/SubDeviceList/<sensor>/Sensor/Value`), a release 0.0, and the sims' own `ALTouch` does the rest, as it does from a NAO's sensors (measured Nov 26, 2026, the same on 2.1 and 2.8):
  - the sensor's event (`FrontTactilTouched`, `HandRightBackTouched`, `LeftBumperPressed`...) with 1.0 within 40 ms of the press and 0.0 within 30 ms of the release; the event's value reads the same afterwards (`getData`), which Life's rules on 2.8 and `ALTactileGesture` rely on;
  - `TouchChanged` at the press, with the sensor and its body part (`[["Head", true, [1]], ["Head/Touch/Front", true, [1]]]`), sensors pressed together in one event; the release's `TouchChanged` comes 2 s after the release;
  - `ALTouch.getStatus()` follows the key.
  - **A Pepper on 2.5, the same** (measured Dec 3, 2026, each of the eight sensors): the write raises the sensor's event with 1.0 then 0.0 (`FrontTactilTouched`, `MiddleTactilTouched`, `RearTactilTouched`, `HandLeftBackTouched`, `HandRightBackTouched`, `BackBumperPressed`, `LeftBumperPressed`, `RightBumperPressed`), `TouchChanged` at the press with the sensor and its part (`Head`, `LArm`, `RArm`; a bumper alone), the release's `TouchChanged` later, and `getStatus()` follows. One difference: a bumper's value key is not named as `ALTouch` names the sensor. `Bumper/Back` is `Device/SubDeviceList/Platform/Back/Bumper/Sensor/Value`, and so for `FrontLeft` and `FrontRight`; the device maps the three.
  Nothing writes the key back: no sim has a `DCM` service. The device raises no event itself: an event raised by hand reaches its subscribers but leaves `ALTouch`'s status and the key unchanged.
- **Real time.** A touch lasts as long as it is held: a press of 3 s is a press event, 3 s, then a release event. Nothing is shortened in tests.

### The API

`sim.touch` on a running `NaoqiSim` ([api.md](../runtime/api.md)), `NotRunningError` when not running. Sensors are named as above; `"Head"` stands for the three head sensors. An unknown name raises `ValueError` before anything is pressed, and so does a `press` or `tap` that names none.

| Call | Does |
| --- | --- |
| `await sim.touch.press(*sensors)` | Presses the sensors, together (one `TouchChanged`) |
| `await sim.touch.release(*sensors)` | Releases them; with no argument, every sensor the API pressed |
| `await sim.touch.tap(*sensors, duration_s=0.2)` | Presses, waits, releases |
| `sim.touch.pressed()` | The sensors pressed now, whoever pressed them |
| `await sim.stop_activity_gesture()` | The version's gesture that stops the focused activity (below), returning once done: on 2.1 `"Head"` held 3.5 s; on 2.5 and 2.8 the top camera covered, the front sensor held 2 s and released, the camera uncovered ([controls.md](controls.md), "The gesture") |

```python
await sim.touch.tap("Head/Touch/Front")  # a tap on the front of the head
await sim.touch.tap("Head", duration_s=3.5)  # a NAO 2.1's stop gesture
```

### What a touch does, per version

- **Awareness.** `ALBasicAwareness` subscribes to `TouchChanged` on every version ([_overview.md](../_overview.md), "Perception and speech recognition"); on a real NAO 2.1, `FrontTactilTouched 1.0` and `TouchChanged [["Head/Touch/Front", true]]` raised from a client give `StimulusDetected "Touch"` (measured Oct 16, 2026).
- **Stopping the running activity, 2.1.** Life itself listens to the three head events and `TouchChanged`: the three head sensors held 3 s stop the focused activity, at the release. On the 2.1 sim (Nov 26, 2026, an interactive activity focused, the keys written by a client): held 3.0, 3.1 and 3.5 s, the focus is lost 2.6 s after the release each time; held 2.0 to 2.9 s, nothing; one sensor or two held 4 s, nothing. A real NAO 2.1 does the same (Nov 25, 2026: held 3.4 s and 4.1 s, "Stopping activity" 0.1 s after the release; 1.7 to 2.5 s, nothing; the front sensor alone held 3.3 s, nothing), and the camera plays no part: the gesture worked with the camera uncovered, and covering it without a touch stopped nothing. So on 2.1 touches are enough.
- **Stopping the running activity, 2.8.** A rule of Life's configuration: the front sensor held while the top camera is dark, between 1 and 2.9 s, stops the activity at the release; 3 s puts the robot to sleep. Measured on the 2.8 sim with the two brightness keys written by a client (Nov 26, 2026): [brightness-statistics.md](../services/brightness-statistics.md), which is the camera half; the gesture as a whole is a control of [controls.md](controls.md).
- **Stopping the running activity, 2.5.** 2.8's rule: a real Pepper 2.5.10.7's Life configuration holds it word for word, and on that Pepper (Dec 7, 2026), the front head sensor pressed with a hand over the camera turned the eyes green with a sound each second; released before 3 s, it stopped the running application and the tablet's bubbles turned green, then back. The 2.5 image loads the robot's configuration and `_ALBrightnessStatistics` ([brightness-statistics.md](../services/brightness-statistics.md)), so the sim's gesture is 2.8's.
- **Tactile gestures, 2.8.** `ALTactileGesture` turns head touches into named gestures (`SingleFront`, `DoubleFront`, `SingleTap` for the three sensors at once, the holds...) on its `onGesture` signal and the `ALTactileGesture/Gesture` event. It is a Python service of the robot's `altactilegesture` package, not in the desktop suite: the 2.8 image installs the robot's own, from the public robot image ([container.md](../container/container.md), "Robot packages in the image"). It subscribes to the three head events, reads their values 40 ms after one changes, calls the touch a hold after 0.8 s and joins the touches less than 0.2 s apart into one gesture, so it needs nothing more of this device. On the 2.8 sim (Nov 27, 2026), from the touch input's keys, a client on the host gets `SingleFront`, `DoubleFront`, `SingleTap` and `SingleFrontHold` on the signal and the event.
  - **The event lasts one second.** The service raises `ALTactileGesture/Gesture`, then removes the key 1 s later (`ALMemory.removeData`), and the removal takes the key's subscribers with it: a `subscriber("ALTactileGesture/Gesture")` made before a gesture gets that gesture and no other. That is the robot's package; a client subscribes again after each gesture, or connects to `onGesture`, which lasts.
  - **Life's double tap into `interactive` does not fire**, and the cause is a NAO 6's own Life configuration ([autonomous-life.md](../container/autonomous-life.md), "2.8: a NAO's Life configuration").

### The sim window

Decided Dec 3, 2026: a double-click on one of the robot's touch sensors in the sim window taps it, as "Tap" on the controls page does for one sensor.

- **The window reports, naoqi-sim presses.** naoqi-viewer turns a double-click on a touch zone of its model into a `touch` event naming the sensor (`TouchEvent(sensor, zone)`, its `viewer.md` "Touch by double-click" and `api.md` "Events") and flashes the zone; it writes nothing to NAOqi. The simulated world ([viewer.md](viewer.md)) receives the event and hands the sensor to the touch input, which presses it for the holder `window` and releases it `TAP_S` (0.2 s) later. So the window's touch is seen by `sim.touch.pressed()` and the controls page like any other, and the stop of the touch input releases it with the rest.
- **One sensor, one tap.** A mouse holds one thing at a time and the window has no buttons, so the window neither holds a sensor nor presses several: the stop gesture and every hold stay the controls page's and the API's. A second double-click on a sensor the window is already tapping starts its 0.2 s again, so two quick double-clicks are one press that lasts until 0.2 s after the second.
- **Only the robot's sensors, by `ALTouch`'s names.** The event names the sensor as `ALTouch` does, a Pepper's base bumpers included (`Bumper/FrontLeft`, not their key's `Platform/FrontLeft/Bumper`), so it is the name the touch input takes. A sensor the running robot does not have is dropped (logged at debug level): the NAO model's chest button, which no sim has ("The sensors").
- **Only while the touch input runs.** The world starts before the touch input (step 5 and step 6 of "Lifecycle", [api.md](../runtime/api.md)): the touch input becomes the world's handler when it starts and stops being it when it stops; a double-click outside that time is dropped. A headless viewer has no window, so no touch.
- In the code: `WindowTouch` in `touch_input.py` (the holder `window` and its release timers); `SimWorld.set_touch` in `viewer.py`, which `NaoqiSim` calls when the touch input starts and stops.

### Tests

- **Fast tier**: the device against a fake memory: the keys and events of a press and a release, several sensors in one `TouchChanged`, two holders of one sensor, the release at stop. The sim window: a touch event pressed for `window` and released 0.2 s later, a Pepper's bumper pressed by its name, a second touch extending the press, the chest button dropped, a touch before the handler is set or after it is unset dropped, the release when the touch input stops; `SimWorld` handing a `TouchEvent` from naoqi-viewer to its handler.
- **Fast tier, a Pepper**: its eight sensors, the bumpers' keys, a sensor of the other robot refused.
- **Live tier**, a Pepper on 2.5: a tap of a head sensor and of a bumper raises the sensor's event and `TouchChanged`, and `ALTouch.getStatus()` follows; with Life on and an activity focused, the stop gesture stops it, and a front touch with the camera uncovered does not.
- **Live tier**, 2.1 and 2.8: a tap raises the sensor's event and `TouchChanged`, and `ALTouch.getStatus()` follows; awareness answers `StimulusDetected "Touch"`; with Life on and an activity focused, each version's stop gesture stops it. On 2.8, `ALTactileGesture` reached from the host: a double tap gives `DoubleFront` on `onGesture` and on its event (`tests-e2e/test_robot_software_live.py`). The sims ship no interactive activity, and one borrowed from a robot lost the focus by itself now and then during the measurements, so the test installs a minimal activity of its own that keeps the focus until stopped.

## Open questions

Decided Nov 27, 2026: the device publishes no `NaoqiSim/Touch/Source` key (it is always on with one source, so the key would say nothing).

1. ~~**Clicks in the sim window.**~~ Settled Dec 3, 2026: a double-click on a sensor taps it ("The sim window"). Still open: showing the sensors pressed by anyone on the robot in the window (naoqi-viewer would read them from `ALTouch`, which works on a real robot too), and a hold from the window, which waits for a need the controls page does not meet.
2. ~~`ALTactileGesture` on the 2.8 image.~~ Settled Nov 27, 2026: the image installs the robot's package and makes it reachable from the host ("What a touch does, per version"). Of the three gaps found on Nov 26, the interpreter and the reach were the image's ([container.md](../container/container.md), "Robot software in the image"); the event seen once is the package's own design.
