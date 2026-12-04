# What is simulated

naoqi-sim runs Aldebaran's own NAOqi, so most of what a NAO does is NAOqi itself doing it: motion, postures, behaviors, the dialog engine, Autonomous Life, ALMemory, the package manager. This page lists what naoqi-sim adds or replaces so that the rest behaves as on a robot, and what connects the robot to your machine. Where it falls short of a real robot is in [reference/differences-from-a-real-robot.md](reference/differences-from-a-real-robot.md).

The tables below describe a NAO, on NAOqi 2.1 or 2.8. A Pepper, on NAOqi 2.5, has most of them: [reference/versions-and-robots.md](reference/versions-and-robots.md) says which, version by version, and [A Pepper on NAOqi 2.5](#a-pepper-on-naoqi-25) what is a Pepper's own.

## The robot

| | |
|---|---|
| **NAOqi 2.1.4.13, 2.5.10.7 and 2.8.7.4** | Aldebaran's desktop NAOqi of each version, in its own Docker image, on `127.0.0.1:9559` |
| **A NAO V4, V5 or V6, or a Pepper** | 2.1 runs a NAO V5 by default, or a V4; 2.5 runs a Pepper; 2.8 runs a NAO V6. The robot's `RobotConfig/Body/Type` and `RobotConfig/Body/Version` keys say which, as on a robot |
| **Any qi client** | Choregraphe, Python or C++ scripts, existing applications: no naoqi-sim-specific code |
| **Packages** | Behaviors, dialog topics and applications install from Choregraphe or over qi, and stay installed between runs |
| **The robot's animations** | The `animations/Stand/Gestures/...` behaviors a NAO or a Pepper ships with, so animated speech moves as on a robot |
| **Its state at start** | Crouched and at rest by default; a config can start it standing, stiff, or with Autonomous Life on |

## Speech and sound

| | |
|---|---|
| **`ALTextToSpeech`** | A real voice on your loudspeaker, with a NAO's API, tags, events and timing; a child's voice in English and French. `ALAnimatedSpeech` and the Say boxes work on top of it, and stop as on a robot |
| **Languages** | Thirteen: English, French, German, Dutch, Swedish, Spanish, Brazilian, Czech, Italian, Polish, Portuguese, Russian, Turkish. English and French are installed by default; the others are a config field, downloaded on first use |
| **`ALAudioPlayer`** | Sound files (WAV, OGG, MP3), volume and pan, loops, sound sets, mixed with the voice |
| **`ALAudioDevice`** | The robot's four microphones, fed from your microphone or from sounds a test plays; a module subscribes and receives the buffers as on a NAO. The robot hears its own voice, as a NAO does |
| **`ALSpeechRecognition`** | Recognises what the microphones hear, in the thirteen languages, with a NAO's API and events; the dialog listens through it |

## Vision and people

| | |
|---|---|
| **`ALVideoDevice`** | Both head cameras, fed from your webcam or from the 3D scene as the robot's cameras see it |
| **`ALFaceDetection`** | Detects faces in the camera images, `FaceDetected` in a NAO's format |
| **`ALPeoplePerception`** | The people around the robot, with their distance and position, from the detected faces |
| **`ALEngagementZones`** | Sorts those people into the robot's zones |
| **`ALBasicAwareness`, `ALTracker`** | NAOqi's own: the robot turns to the people it sees and follows them |

## Autonomous Life and dialog

| | |
|---|---|
| **`ALAutonomousLife`** | NAOqi's own, on 2.1, 2.5 and 2.8: `solitary` and `interactive`, focused activities, launch conditions that depend on people. A Pepper does not go `interactive` by itself yet ([below](#a-pepper-on-naoqi-25)) |
| **`ALDialog`** | NAOqi's own, listening through the speech recognition and speaking through the voice |
| **Stopping an activity** | Each version's gesture: the three head sensors held three seconds on 2.1; a hand over the top camera and the front sensor on 2.8; none yet on a Pepper (2.5) |

## Touch and controls

| | |
|---|---|
| **Touch sensors** | A NAO's 13 head, hand and foot sensors, or a Pepper's 8 head, hand and bumper sensors, pressed from the controls page, from Python or over HTTP; `ALTouch` and the touch events follow |
| **The controls page** | A web page on `127.0.0.1` to wake the robot up or rest it, set its stiffness and posture, switch Life on and off, touch its sensors, cover a camera, stop the running activity; mute your microphone or your loudspeakers |

## The window

| | |
|---|---|
| **A 3D view of the robot** | [naoqi-viewer](https://github.com/funwithagents/naoqi-viewer) shows the robot moving as NAOqi moves it, in a scene, with Aldebaran's meshes if you installed them. A Pepper is drawn with simple shapes: its meshes are not published for the window yet |
| **What the robot sees and perceives** | The two camera images and the people NAOqi lists, drawn in the window |
| **A scene to test in** | Faces and objects a test puts in front of the robot, which its cameras render and its perception detects |

## For programs and tests

| | |
|---|---|
| **The `naoqi-sim` command** | Run a robot from a terminal with a few options, or from a config file |
| **A Python API** | `NaoqiSim`: start, stop, play a sound into the microphones, place a face in the scene, press a sensor, capture what the robot said |
| **The `NaoqiSim` service** | Tells a client it is on naoqi-sim, with the versions and what feeds each sense |
| **Headless** | No window, no sound device, no microphone needed: it runs on a server and in CI |

## A Pepper on NAOqi 2.5

NAOqi 2.5 (2.5.10.7) runs a Pepper. The Pepper speaks, hears, recognises speech, moves, feels touch, shows in the window, and sees faces and people through your webcam or in the 3D scene. What it has and does not have yet, row by row against a NAO, is in [reference/versions-and-robots.md](reference/versions-and-robots.md).

```bash
naoqi-sim fetch-and-build-images --naoqi 2.5    # about 1.3 GB of downloads, a 3.7 GB image
naoqi-sim run --naoqi 2.5 --viewer --webcam --mic --controls
```

`run` takes the same options on 2.5 as on the other versions. NAOqi answers on `127.0.0.1:9559` as for a NAO, and Choregraphe 2.5.10.7 connects to it. [examples/configs/2.5.json](../examples/configs/2.5.json) is the config of the command above.

What is a Pepper's own:

| | |
|---|---|
| **Speech** | `ALAnimatedSpeech` with the 208 standing gestures of a Pepper's `animations` package |
| **Cameras** | Top and bottom, with a Pepper's field of view (57.2° by 44.3°), fed from your webcam or rendered from the 3D scene at the Pepper's height. The depth camera gets no frames |
| **In the window** | A Pepper drawn with simple shapes, moving its joints and its base as NAOqi moves them |
| **Motion** | A Pepper's 17 joints and 3 wheels; `ALMotion.moveTo` moves the base. Its `ALMotion` ignores `setStiffnesses` on the body, so the controls page's stiffness switch answers that it does not take it: use Wake up or Rest |
| **Postures** | `Crouch`, `Stand`, `StandInit`, `StandZero`. A Pepper does not sit |
| **Touch** | Its 8 sensors: the three on the head, the back of each hand, the three bumpers of the base, from the controls page or from Python |
| **Autonomous Life** | `solitary`: basic awareness follows a face it sees, the person counts in the engagement zones, and Life opens a user session on them. It does not go `interactive` by itself yet: on a real Pepper an application from its robot packages does that, and which one is not measured yet |
| **Its state at start** | As a NAO's: Autonomous Life off, at rest in its `Crouch`. A config can start it standing, or with Life on |
