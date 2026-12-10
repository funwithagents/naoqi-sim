# Differences from a real robot

naoqi-sim behaves like the robot in its API: the same services, the same calls, the same events. Its NAOqi is Aldebaran's desktop build, made to run on a computer, not a robot's, and there is no body: nothing is simulated physically. This page lists what follows from that, so you know what a test on naoqi-sim does and does not tell you about the robot.

What each version has, and what it does not have yet, is in [versions-and-robots.md](versions-and-robots.md). This page is about what differs even where a feature is there. What naoqi-sim adds, replaces and stubs, and why, is in [how-naoqi-sim-completes-naoqi.md](how-naoqi-sim-completes-naoqi.md). The design reference for a NAO, with every difference measured and dated, is [specs/container/naoqi-fidelity.md](../../specs/container/naoqi-fidelity.md).

## Every robot

### No physics

- **The robot cannot fall, slip or collide with anything.** NAOqi moves the joints where it is asked and the window shows them. A motion that would make a real robot fall plays without a problem.

### Hardware that is not there

- **The services of the robot's hardware are absent**: sound localization, photo and video capture, landmark and barcode detection, infrared, laser, among others.
- **`ALSystem` cannot reboot or shut down the robot.** It gives the NAOqi version and the robot's name as a robot's does, but `reboot`, `shutdown`, `upgrade`, `factoryReset` and `changePassword` raise an error; `setRobotName` answers `False` (the name is the config's `robot.name`), and `setTimezone` changes only what `timezone` answers. To tell the sim from a robot, look for the `NaoqiSim` service.
- **LEDs cannot be read back.** `ALLeds` accepts every command, but there is no LED state behind it: `getIntensity` fails.

### Senses

- **The voice is not the robot's.** It is an open-source voice per language (a child's voice in English and French), with the robot's API, tags, events and timing. `sayToFileAndPlay` and `getLanguageEncoding` are missing.
- **Speech recognition is another engine.** It recognises the phrases the robot is listening for, in thirteen languages, with the robot's API and events; what it accepts and its confidence values are its own, so thresholds tuned on the sim need checking on the robot. A word its model does not have (a name, a word written as it sounds, like "Gangnam style") is listened for by its sound, which is less sure than a word it knows.
- **Faces are detected, not recognised.** `ALFaceDetection` finds faces; learning a face and recognising a person do nothing. Gaze analysis, sitting-people and waving detection answer and report nothing.
- **A person's distance comes from the size of their face** in the image.
- **A webcam does not turn with the robot's head**, so the robot keeps turning towards a face that stays off-centre. The rendered cameras do turn.
- **Sound has no direction.** A microphone or a mono sound reaches all four of the robot's microphones alike, and there is no sound localization.

### Autonomous Life

- **Life is off when the robot starts**, and the robot is crouched, at rest. Switch it on from the controls page, with `ALAutonomousLife.setState("solitary")`, or in the config.
- **Nothing is installed but the packages [versions-and-robots.md](versions-and-robots.md) lists.** Dialog topics, applications and the launcher that starts them are yours to install, as on a robot out of the box.

## A NAO (NAOqi 2.1, 2.8)

- **No inertial sensor on 2.8.** The 2.8 robot has no accelerometer or gyroscope; 2.1's reports an upright torso whatever the robot does.
- **Fewer services than a robot.** A NAO V5 on 2.1 has 117 public services and the 2.1 sim 87; the 77 they share have the same methods.
- **Far fewer hardware keys in ALMemory.** 2.1 has the joints' `Device/SubDeviceList` keys, a few per joint where a robot has dozens; 2.8 has none, so the joints' temperature keys are missing and the Motor Heat and Get Temperature boxes find no value.
- **No body id on a NAO V6.** A V4 or V5 reports the placeholder its model file carries.
- **A depth camera that a NAO does not have, on 2.1.** The 2.1 virtual robot lists a third, depth camera, which nothing feeds.
- **A NAO cannot lie down.** `ALRobotPosture.goToPosture("LyingBack")` and `("LyingBelly")` answer `False`: naoqi-sim removes the lying postures from NAOqi's posture library when it starts. Without that, NAOqi takes a standing robot for a lying one in the middle of a gesture (its speech loses its gestures, a fall recovery starts), because the desktop NAOqi does not use the torso's tilt. Only `LyingBack` shapes were measured to cause it; the others go too, as a margin ([how naoqi-sim completes NAOqi](how-naoqi-sim-completes-naoqi.md)). Stand, StandInit, StandZero, Crouch, Sit and SitRelax work.
- **On NAOqi 2.8, sitting down sometimes answers `False`.** `goToPosture("Sit")` sits the robot down every time, and about one time in five answers `False`. Read `getPosture()`, or call it again: it answers `True` within a few seconds.
- **The robot always sits down over its right side**, the posture family reading `Right` for a second or two; a NAO goes over either side. As on a NAO, the fall-recovery application takes that for a fall when Autonomous Life is on and no activity has the focus: sit the robot down from an activity, not from a script outside.
- **On 2.1, activities whose launch conditions read the battery, the temperature, the posture or the time are not launched by themselves**: the robot's plugins that write those conditions do not exist on the desktop NAOqi. Conditions on people work on 2.1 and 2.8.
- **One NAO model for every NAO** in the window. A NAO V4, V5 or V6 is drawn, and its cameras rendered, the same.

## A Pepper (NAOqi 2.5)

What a Pepper does not have yet is in [versions-and-robots.md](versions-and-robots.md). Where what it has differs from a real Pepper:

- **The depth camera gets no frames**; the top and bottom cameras take a webcam or the 3D scene.
- **Of a Pepper's robot packages, only its tactile gestures and signs-and-feedback** are installed.
- **No main dialog until you install an activity that starts it.** A real Pepper's comes from a store application, which is not public. A real Pepper's dialog also listens in `solitary` with no activity running. Whether the sim does the same is not measured.
- **The tablet is a current Chromium, not the tablet's 2015 web view.** A page that relies on that old engine's quirks, or is too heavy for the tablet's processor, is not caught. The tablet has no Android: `_launchApk` and the other Android calls answer as on a tablet with nothing installed. Its idle screen is naoqi-sim's own drawing in the robot's states. Its sound (a video's, a page's) plays with the robot's voice, at the tablet's volume, rather than from the tablet's own loudspeakers. In a page that scrolls, a finger's drag reaches the robot only up to where the scroll begins. A page sees the tablet's screen as a Pepper's web view gives it, 1707×1067 CSS pixels at a pixel ratio of 0.75, laid out as its viewport line asks (`width=1280` fills the screen); these values come from the robot's documentation, not from a measurement, and CSS media queries on `device-width` still see 1280×800. When Life resets the tablet, the page it hid is gone, as on a Pepper; the blank page left in the web view is white, where a Pepper's is grey, and Life resets the tablet a little sooner after naming an application than a Pepper does.
- **It can lie down no more than a NAO**, but a Pepper's posture library has no lying posture to remove: its `Crouch`, `Stand`, `StandInit` and `StandZero` are as NAOqi has them.
- **Launch conditions on the battery, the temperature or the time** are not measured on a Pepper yet; conditions on people work.
- **Service counts and hardware keys** have not been compared with a real Pepper yet.

## What you can rely on

Anything that is NAOqi's own logic runs as on the robot, because it is the same code: `ALMotion`'s joint trajectories and kinematics, `ALRobotPosture`'s transitions (with the exceptions above), behaviors and their timelines, `ALDialog`'s rules, `ALAutonomousLife`'s states and focus, ALMemory and its events, the package manager. What naoqi-sim replaces (the voice, the sound player, the microphones, speech recognition, face detection, people perception) keeps the robot's API and event sequences.

So a program that passes on naoqi-sim is right in what it asks NAOqi and in how it reacts to what NAOqi says. Whether the robot stays on its feet, hears you across the room and recognises your face is still to be tried on the robot.
