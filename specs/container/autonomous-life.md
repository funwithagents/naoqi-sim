---
code:
  - docker/naoqi/services/autonomous-life/naoqi_sim_life_qiservice.py
  - docker/naoqi/entrypoint-2.8.sh
  - docker/naoqi/entrypoint-lib.sh
  - docker/naoqi/entrypoint-2.1.sh
  - docker/naoqi/entrypoint-2.5.sh
  - docker/naoqi/Dockerfile.naoqi-2.8
  - src/naoqi_sim/suite.py
  - src/naoqi_sim/config.py
  - src/naoqi_sim/stack.py
  - docker/compose.yaml
tests:
  - tests/test_entrypoint.py
  - tests/test_suite.py
  - tests-e2e/test_boot_live.py
  - tests-e2e/test_life_live.py
  - tests-e2e/test_robot_state_live.py
  - tests-e2e/test_life_scenario_live.py
  - tests/test_config.py
---

# Autonomous Life and the main dialog

**Status:** Implemented

Decisions of Nov 25, 2026, on the surveys of Nov 20 and 21 (a real NAO 2.1 measured Nov 21). The boot state and the whole chain were measured on both sims on Nov 25, 2026; the open questions are deferrals. Built: the boot state, 2.1's `setState` and a NAO's Life configuration on 2.8, with the whole scenario's live test (Nov 25, 2026); the launchpad's people keys ([launchpad-people.md](../services/launchpad-people.md)); a Pepper's Life on 2.5 (Dec 4, 2026, plan [202612040314](../../plans/202612040314_pepper-2-5-life.md)). What is left is the open questions'.

## Purpose

On a NAO, Autonomous Life is what makes the robot stand, look at people and talk: in `solitary` it watches for somebody, and when a person comes close it goes `interactive` and runs the main dialog, the topics of every installed dialog package. A program can also leave Life off and drive the robot itself.

This spec says what naoqi-sim's images provide so that **Life and its main dialog run on the NAO sims (2.1, 2.8) as on a robot, once a client switches Life on**, and a Pepper's Life on 2.5 as far as "2.5: a Pepper's Life" says: the state the sim boots in, what each version needs to accept `setState`, to go to a person and to start the dialog, and what stays the user's to install. The services Life builds on have their own specs: the people ([people-perception.md](../services/people-perception.md)), their zones ([engagement-zones.md](../services/engagement-zones.md)), the launchpad's people keys ([launchpad-people.md](../services/launchpad-people.md)), the speech recognition ([speech-recognition.md](../services/speech-recognition.md)).

## Decided

### The state at boot

The config's `setup` block ([config.md](../runtime/config.md)) says what state the robot is in when the sim is ready: its posture, whether its stiffness is on (all joints, as after `wakeUp()`) or off (as after `rest()`), whether Life runs (user, Nov 25, 2026; the fields `posture`, `stiffness_on`, `life_on`). Only the states a NAO can be in are accepted:

| `posture` | `stiffness_on` | `life_on` | When ready | Versions |
|---|---|---|---|---|
| `crouch` | false | false | **The default**, below | all |
| `crouch` | true | false | Crouched, stiff | all |
| `stand` | true | false | Standing, as after `wakeUp()` | all |
| `stand` | true | true | Life `solitary`, standing | all |
| `sit` | false | false | Sitting, the stiffness off | 2.1, 2.8 |
| `sit` | true | false | Sitting, stiff | 2.1, 2.8 |
| `sit` | true | true | Life `solitary`, sitting | 2.1, 2.8 |

A Pepper (2.5) does not sit: `sit` is refused there, naming a Pepper's postures ([config.md](../runtime/config.md), "The robot").

- **Refused at load**, with a `ConfigError` saying why: `stand` with the stiffness off (a NAO cannot stand without it: that state is `crouch`), Life with the stiffness off (Life needs it), and Life in `crouch` (Life stands the robot up).
- **`sit` on 2.1 and 2.8**, with or without Life (measured on 2.1: `True` in 15.5 s from Crouch, in 11.7 s under Life, which then keeps the robot sitting; on 2.8 the three sitting states boot: `Sit` with the stiffness off, `Sit` stiff, and `Sit` with Life `solitary`). The entrypoint checks the posture reached, not the call's answer, which 2.8 does not always give `True` ([posture-library.md](../services/posture-library.md), "Known issue"). What the robot's applications then do is theirs, as on a NAO: a NAO's "Stay relaxed", when installed, takes the arms' and legs' stiffness off once the robot sits, and a NAO's `fall-recovery`, when installed, takes a robot sat down under Life from outside an activity for a fallen one and stands it up again (measured on 2.1: ready in `Sit`, then `Crouch` and Life `interactive`; [posture-library.md](../services/posture-library.md), "The side the robot sits down over").
- **The entrypoint brings the robot there** after the languages (2.8), in this order: Life first, since `setState("solitary")` stands the robot up (measured from Crouch and from Sit at rest, both versions); then the posture: `rest()` for `crouch`, or `wakeUp()` and `goToPosture("Crouch", 0.8)` for a stiff crouch, `wakeUp()` for `stand` (when Life has not already stood it), `wakeUp()` and `goToPosture("Sit", 0.8)` for `sit`, the posture checked afterwards (`getPosture()` is `Sit`, or the boot fails); then, for `sit` with the stiffness off, `setStiffnesses("Body", 0)`: `rest()` from Sit crouches the simulated robot (measured on both). Each of these moves may take up to 60 s ([container.md](container.md), "Entrypoint").
- **The engagement zones** of `setup.engagement_zones`, when they are not a NAO's defaults, are set just before this state ([engagement-zones.md](../services/engagement-zones.md), "The settings"), so Life starts with them: its launchpad's people keys come from the zones ([launchpad-people.md](../services/launchpad-people.md)).
- **Life on at boot** is switched on by `setState("solitary")` after the languages, not by the robot's Life-at-boot preference, which stays off: Life would preload the 2.8 dialog before its languages are chosen, and it would have no grammar ([speech-recognition.md](../services/speech-recognition.md), "What it listens for").

#### The default: Life off, at rest

On every version, with the default `setup` block:

| | Value |
|---|---|
| `ALAutonomousLife.getState()` | `disabled` |
| `ALMotion.robotIsWakeUp()` | false |
| Posture | `Crouch`, the stiffness off (0) |

- This is a NAO whose Life-at-boot switch is off (the preference `com.aldebaran.debug` / `DisableLifeAndDialog` at `"1"`), found at rest in Crouch each time we connected to one.
- A client that wants the robot standing calls `ALMotion.wakeUp()`, and one that wants Life calls `ALAutonomousLife.setState("solitary")`, which stands the robot itself. A script that forgets `wakeUp()` now sees a crouched robot.
- **2.1**: the desktop suite boots standing and stiff with Life `disabled`. The entrypoint calls `ALMotion.rest()` before the sim is declared ready (measured: Crouch, stiffness 0, in 5.3 s).
- **2.8**: the desktop suite starts Life in `solitary`, which wakes the robot. Life reads the robot's switch itself when it starts: with the preference at `"1"` it stays `disabled` (measured on the sim), and a client's `setState("solitary")` still works. A module of ours, `naoqi_sim_life_qiservice`, loaded with our other modules before the package services start, sets the preference (`ALPreferenceManager.setValue`). The entrypoint then calls `ALMotion.rest()` as on 2.1, since the simulated robot is standing and stiff when Life does not start (measured; `rest()` takes 5.1 s).
- **The dialog is not preloaded at boot** when Life is off, on a robot (its boot package preloads it only when Life is on) as on the sim (measured). It is preloaded when Life is switched on, or at `_runMain()`. On 2.8 the entrypoint chooses the robot's languages before that, which is what makes the dialog write its grammar ([speech-recognition.md](../services/speech-recognition.md), "What it listens for").
- **2.5**: the desktop suite starts a Pepper's Life in `solitary`, the robot standing in `StandInit`. `naoqi-service` started with `AL_DISABLE_LIFE=1` in its environment keeps Life `disabled` (measured Dec 3, 2026, both ways), and a client's `setState("solitary")` and `setState("disabled")` still work, without 2.1's `_setStateChangeEnabled`. The entrypoint then calls `ALMotion.rest()` as on the others: a Pepper rests in its `Crouch`, stiffness off. `setup.life_on` switches Life on at boot as on the NAO sims (since Dec 4, 2026; "2.5: a Pepper's Life" below).
- **Measured from this state**, 2.1 and 2.8: `setState("solitary")` stands the robot (3.8 s on 2.1, as on a real NAO; 4.5 s on 2.8), `setState("disabled")` brings it back to Crouch with the stiffness off (5.3 s).
- **A joint command moves a joint at stiffness 0** on both sims, where a real NAO's motor does not move (measured: `angleInterpolation` and `setAngles` on the head at rest). So a script that forgets `wakeUp()` shows a crouched robot, and still works. Recorded in [naoqi-fidelity.md](naoqi-fidelity.md) as a limitation.

### Switching Life on

- **2.1**: the desktop suite's `ALAutonomousLife.setState` refuses every call ("Calls to the setState method are not currently allowed") until `ALAutonomousLife._setStateChangeEnabled(True)` is called. The entrypoint makes that call once Life answers, before its `rest()`. A real NAO needs no such call (measured: `setState("solitary")` works from `disabled` and stands the robot in 3.8 s).
- **2.8**: nothing to do.
- `setState("interactive")` stays an invalid transition, as on a robot: Life enters `interactive` itself.

### Going to a person, and starting the dialog

The two versions do it differently on a robot, and so do the sims.

| | 2.1 | 2.8 |
|---|---|---|
| What takes Life to `interactive` | An activity of nature `interactive` taking the focus: by `switchFocus`, or when its launch condition holds | A rule of Life's configuration: `Launchpad/NumPeopleZone1 > 0` for 0.25 s; or an interactive activity taking the focus |
| What starts the main dialog | The focused activity's behavior, calling `ALDialog._preloadMain()` then `_runMain()` | Life itself: `ALDialog._startDialog("FullyEngaged")` when it enters `interactive` with no activity |
| On a robot | `run_dialog_dev`, from the store, launch condition `('Launchpad/ZoneOfTrackedHuman' == 1) && ('UserSession/FocusedUser' >= 0)` | The `life` package's NAO configuration |
| Back to `solitary` | When nobody is tracked, the user session raises `UserSession/ShouldExitInteractiveActivity`; the activity stops the main dialog (`_stopMain()`) and ends | After 10 s `interactive`, nobody tracked or the tracked human beyond zone 2 for 20 s, no activity and no dialog input for 10 s |

**naoqi-sim ships no launcher application on either version** (user, Nov 25, 2026).

- **2.8 needs none**: the mechanism is Life's. The image only needs the NAO configuration (below).
- **2.1 has no mechanism without an activity.** The launcher is not in the public robot image, so it is the user's to install, as the dialog content is. With it installed, Life goes to a person and starts the dialog by itself (measured on the sim, Nov 21, 2026, with a real robot's applications: a face at 1 m, `interactive` 0.2 s after zone 1, "hello" answered, an application started by voice, `solitary` again 4 s after the face left). Without it, a client starts the main dialog with `_preloadMain()` and `_runMain()`, or loads its own topics.

### 2.5: a Pepper's Life

Measured Dec 4, 2026 on the 2.5 sim. Life runs as the desktop suite ships it: `solitary` with awareness on, `disabled` back to `Crouch`. What it calls and the suite does not load, each now there:

- **The speech's hidden `reset` and `languageTTS`** ("Error during reset of TTS"): the speech front has 2.8's hidden signals and `reset` on 2.5 too ([speech.md](../services/speech.md)).
- **`_ALBrightnessStatistics`** (`_start`, `_stop`): 2.8's module, loaded on 2.5 as it is, a qi service from a session of its own; only Life, in the container, calls it ([brightness-statistics.md](../services/brightness-statistics.md)).
- **`_ALExpressiveness`, `ALAutonomousBlinking`, `ALAutonomousMoves`**: built-ins a Pepper autoloads that the suite ships without loading; the entrypoint adds them, as 2.1's does a NAO's ([container.md](container.md), "Entrypoint"). On 2.5 blinking is a qi module with a public name.
- **The launchpad's people keys**: 2.5's launchpad, as the others', writes none, so naoqi-sim's module writes them ([launchpad-people.md](../services/launchpad-people.md)).

With these, a face in front of the camera is a person in zone 1, awareness tracks them and Life opens a user session on them (`_UserIdentification`, [perception-stubs.md](../services/perception-stubs.md)). **Life stays `solitary`**: neither the suite's configuration nor the robot image's (`autonomy.cfg`, "Juliette 2.0.x Compatible. Limited continuous Dialog") has a rule into `interactive` on the people keys; raising them by hand changes nothing (measured). As on 2.1, an activity's launch condition is what goes to a person on a Pepper, and which package does it on a real one is open question 9. Left failing, harmlessly: `ALSignsAndFeedback` (a Pepper's robot packages, [container.md](container.md), open question 5), the sound set, `SoundDetection`; and, on a Pepper whose tablet is unplugged (`tablet.enabled` false), `ALTabletService` and `_ALAutonomousTablet`, as on a robot without its tablet.

**Life reads a Pepper's own configuration** (since Dec 4, 2026, plan [202612041540](../../plans/202612041540_tablet-screen-and-life.md)): the robot image's `autonomy.cfg`, installed at `~/.config/naoqi/autonomy.cfg` as 2.8 installs a NAO's. It is the suite's with the tablet's rules added (`_ALAutonomousTablet` on Life's transitions, [tablet.md](../services/tablet.md), "`_ALAutonomousTablet` and Life's transitions"); its other differences (an `ALMood` subscription conditioned on a real head's processor, a sleep LED group without `ChestLeds`, one forced state change) change nothing on the sim.

### 2.8: a NAO's Life configuration

- The desktop `life` package ships a configuration with no rule to `interactive` ("Juliette 2.0.x Compatible. Limited continuous Dialog"). A NAO 6 uses `autonomy-nao-romeo.cfg` ("Pure interactive state with Dialog") from the robot's `life` package.
- Life reads `~/.config/naoqi/autonomy.cfg` first. `fetch-and-build-images` extracts the NAO file from the public robot image, as it extracts the `animations` package ([container.md](container.md), "Image data and licensing"), and the image installs it there ([container.md](container.md), "Robot packages in the image"). Never committed.
- Of the launchpad's people keys this configuration reads two: `Launchpad/NumPeopleZone1` and `Launchpad/ZoneOfTrackedHuman`.
- Its other way into `interactive`, a double tap on the front head sensor (`ALTactileGesture/Gesture == "DoubleFront"`), does not fire, on the sim as, by its configuration, on a NAO 6. The image has the robot's `altactilegesture` package and the touch input taps the sensor ([touch-input.md](../host/touch-input.md), "Tactile gestures, 2.8"), so the event comes; the rule is what fails (measured Nov 27, 2026):
  - The configuration writes the value as `\"DoubleFront\"`, backslashes included, in a folded YAML block where they stay: the event raised as `DoubleFront`, `"DoubleFront"` or `\"DoubleFront\"` never matches. The same line is in the robot's `autonomy-juliette.cfg`.
  - With the backslashes removed from a copy, the first double tap after a boot takes Life to `interactive` ("Enter Interactive State Front Tactile Double Tap"), and none after: Life's condition checker subscribes to the key once it exists, and the service's removal of its event one second later takes that subscription with it. The checker logs "Could not unsubscribe to validated key" at the next state change and never subscribes again.
  - naoqi-sim keeps the robot's configuration as it is: it is the same Life and the same file as on a NAO 6, which is expected to behave the same (not measured on one).
- Calls of the rules that fail harmlessly on the sim: `_ALBrightnessStatistics` before its module answers, `boot-config`, the sound set when the user has not installed it. `ALSignsAndFeedback`, which Life calls for its LED states (`triggerBit("AllLedsReset")` after an application), is the robot's own package, installed in the image ([container.md](container.md), "Robot packages in the image").

### What stays the user's

As on a robot out of the box: the dialog content (`dialog_lexicon`, `dialog_applauncher`, ...), the applications, the sound set, and on 2.1 the dialog's launcher. A package installed in a running sim persists in its version's package store ([container.md](container.md), "Package store").

### Tests

- **Fixtures, written by us and committed** (no Aldebaran package can be: [container.md](container.md), "Image data and licensing"), in `tests-e2e/packages/`, zipped into `.pkg` files and installed by the test only:
  - `naoqi_sim_test_dialog`: one topic, English and French, a few rules on the recorded test sentences (`hello robot` is answered `hello human`, `je veux une pomme` `tu veux une pomme`), the same for both versions; one rule, `u:(the weather is nice today) let's go ^switchFocus(naoqi_sim_test_app/.)`, starts our application by voice;
  - `naoqi_sim_test_app`: an interactive application of one box, which raises `NaoqiSimTest/AppStarted` and ends;
  - `naoqi_sim_test_launcher`, for 2.1: an interactive activity with the robot launcher's condition (`('Launchpad/ZoneOfTrackedHuman' == 1) && ('UserSession/FocusedUser' >= 0)`), one Python box calling `_preloadMain()` and `_runMain()`, which stops the main dialog and ends when `UserSession/ShouldExitInteractiveActivity` is raised or the activity is stopped.
- **An application launched by voice through its manifest's trigger sentences is not tested.** On a robot those sentences reach the recognition through the dialog's application launcher, a dialog package of the robot's (`dialog_applauncher`); the scenario starts our application from a rule of our own topic instead (open question 8). The robot's way was measured by hand with a NAO 6's packages, Nov 25, 2026 ("Open questions").
- **Live tier, 2.1 and 2.8, one scenario** (2.5 skips it: a Pepper's Life does not go `interactive` by itself, open question 9), the viewer headless, perception and speech recognition on, the sentences played into the fake room:

| Step | Expected |
|---|---|
| Boot | Life `disabled`, at rest in Crouch |
| `setState("solitary")` | The robot stands, nobody focused |
| A face prop at 2 m | Tracked, zone 2, Life stays `solitary` |
| The face moves to 1 m | Zone 1, Life `interactive`, the main dialog started with our topic |
| A sentence of our topic | Recognised and answered |
| Another starts our application | Life focuses it, it raises its key |
| The face is removed | Life back to `solitary`, the dialog stopped |
| `setState("disabled")` | At rest again |

- **Built** (Nov 25, 2026): `tests-e2e/test_life_scenario_live.py`, on 2.1 and 2.8, after `setState("solitary")` (the boot state is checked by `test_boot_live.py`); again in French, without the application, on a sim booted with `setup.language` French.
- **`setState("disabled")` crouches the robot after an animation too**: measured Dec 1, 2026, Life on, 40 s of gestures and the disable, four times on each version, the robot in `Crouch` each time. It depends on the posture family reading `Standing` through the gestures, which the posture library loaded at boot ensures ([posture-library.md](../services/posture-library.md)): with a lying family, Life takes the stiffness off without crouching. The scenario checks the posture.
- The live tests that move joints wake the robot first.

## Specs it changed when it was built (Nov 25, 2026)

[container.md](container.md) (entrypoint steps, the extracted file, `/usr/bin/python2` if needed), [naoqi-fidelity.md](naoqi-fidelity.md) (2.1's `setState` becomes patched; the launchpad lines corrected: the desktop builds hold the plugins' code and never start it; the boot posture), [speech-recognition.md](../services/speech-recognition.md) (open questions 2 and 3), [testing.md](../testing/testing.md) (the wake-up fixture), [_overview.md](../_overview.md).

## Open questions

None before `Stable`: the points to measure were measured on Nov 25, 2026.

Measured the same day, and settled:

- **2.8, the whole chain with the built speech recognition**, the NAO configuration, our dialog package next to two of the user's, the launchpad keys written by a script: a face at 2 m is tracked and Life stays `solitary`; at 1 m Life is `interactive` 2.4 s later and the main dialog started (15 topics loaded, 8 activated); "hello robot" played in the room is recognised 1.9 s after it starts and answered "hello human"; the face removed, the person is lost 1.2 s later, forgotten after 8 s more, and Life is `solitary` 21 s after the removal, the dialog stopped.
- **2.8 does not need `run_dialog_dev`**: the same run passes with the package removed; the dialog logs "No model SLM found" once and goes on. Not installed.
- **2.1 with a robot's full dialog content** (37 packages of a real NAO 2.1, its launcher included, installed for the run): `interactive` 0.4 s after the face at 1 m, the main dialog ready 2 s after it (102 topics loaded, 47 activated), the recognition listening for 10,340 phrases (1,726 more the engine has no words for), "hello" and "what can you do" recognised about 1.6 s after they start and answered, `solitary` 6 s after the face left.
- **2.8 with a robot's full dialog content** (34 packages of a NAO 6, installed for the run), from a boot with Life off: `setState("solitary")`, Life `interactive` 2.3 s after the face at 1 m, the main dialog started with 68 topics loaded and 60 activated, the recognition listening for 12,421 phrases of the dialog's grammar, `solitary` 12 s after the face left.
- **2.8, an application launched by voice** (a NAO 6's `dialog_applauncher` and a dance installed for the run): the dance's trigger sentence played in the room is recognised 1.7 s after it starts, the dialog answers and raises `Dialog/StartApp`, life focuses the application and the joints move. The dialog gives the trigger sentences to the recognition itself, as a list of its grammar ([speech-recognition.md](../services/speech-recognition.md), "What it listens for"). On 2.1 the same was measured on Nov 21, 2026.
- **`signs-and-feedback`** (2.8's bips and LEDs around listening): installed in the 2.8 image since Nov 27, 2026, with the interpreter its service needs ([container.md](container.md), "Robot software in the image").

Deferred:

4. ~~A config field for Life at boot.~~ Settled Nov 25, 2026: the `setup` block, "The state at boot".
5. The double-tap trigger on 2.8.
6. A NAO 6's behaviour is judged from its public image: none at hand.
7. What a NAO does at boot with Life off (posture, stiffness): never watched, it takes a reboot of the real robot.
8. **An application launched by its manifest's trigger sentences in the live tier**: needs a launcher topic of our own that gives the dialog the installed applications' trigger sentences. The scenario starts our application from a rule of its topic.
9. **A Pepper going to a person (2.5).** Which package's activity takes a real Pepper on 2.5.10.7 to `interactive` and starts its main dialog, with what launch condition, and which launchpad keys its plugins write: to read on a real Pepper, then to install or document as for 2.1's launcher. Measured on the sim (Dec 4, 2026, a test launcher's activity taken by a person in zone 1, with a Pepper's tablet): the activity takes the focus and Life goes `interactive`, but the main dialog does not start during it (`Dialog/IsStarted` stays `0`, no topic activated), even when the activity or a client calls `ALDialog._preloadMain()` and `_runMain()`, even with a package named `run_dialog_dev`; outside an activity the same calls start it at once. Measured further on the sim, with an interactive activity calling `_preloadMain()` then `_runMain()`:
- Life's own `unengaged` start in `solitary` does start the dialog (`Dialog/IsStarted` goes to `1`).
- Every `_runMain()` or `_startDialog("FullyEngaged")`, inside an activity or not, is followed by "Dialog.state: Exit not engaged", then "Dialog: Stop main dialog".
- The main dialog has no content on the 2.5 sim:
  - "Number of packages: 0";
  - no `dialog_reflex` topic;
  - no SLM model;
  - no welcome grammar.

So the cause is the missing main dialog content, which a real Pepper gets from its dialog packages. Life's "Stop continuous dialog during activity" rule only stops the dialog once, before the activity. Dec 5, 2026, with the live tier's own packages on the sim (the dialog topic, the test application, the launcher activity) and a person at 1 m, which together give the dialog content:
- Life goes `interactive` and starts the launcher.
- In `solitary`, the topic compiles (`BNFwelcomeEnglish`, 3 trigger rules) and the dialog starts unengaged.
- When the launcher calls `_runMain()`, `ALDialog` logs "Couldn't play SignsAndFeedback at dialog start. Got: Cannot find service 'ALSignsAndFeedback'", then "Exit not engaged" and "Stop main dialog".
- The recognition also listens with "0 phrases" (`BNFwelcomeEnglish`, for `ALDialog`).

Two leads, to check one at a time:
- the Pepper's `signs-and-feedback` package of the robot image, which 2.8 installs and 2.5 does not yet ([container.md](container.md), open question 5). Its error is logged and the dialog carries on to stop, so it may not be fatal on its own;
- the dialog's phrases reaching the recognition on 2.5 ([speech-recognition.md](../services/speech-recognition.md)). Until then the Life scenario does not run on 2.5 (`tests-e2e/support.py`, `NOT_YET`). Whether to give the 2.5 sim that content, and which activity starts the main dialog on a Pepper, is the same question.
