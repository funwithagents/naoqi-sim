# What is simulated

naoqi-sim runs Aldebaran's own NAOqi, so most of what a NAO does is NAOqi itself doing it: motion, postures, behaviors, the dialog engine, Autonomous Life, ALMemory, the package manager. This page lists what naoqi-sim adds or replaces so that the rest behaves as on a robot, and what connects the robot to your machine. Where it falls short of a real NAO is in [reference/differences-from-a-nao.md](reference/differences-from-a-nao.md).

The tables below describe a NAO, on NAOqi 2.1 or 2.8. A Pepper, on NAOqi 2.5, is a first step and has part of them: [A Pepper on NAOqi 2.5](#a-pepper-on-naoqi-25) says which.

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
| **`ALVideoDevice`** | Both head cameras, fed from your webcam or from the 3D scene as the robot's cameras see it (the scene: not on a Pepper yet) |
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
| **A 3D view of the robot** | [naoqi-viewer](https://github.com/funwithagents/naoqi-viewer) shows the robot moving as NAOqi moves it, in a scene, with Aldebaran's meshes if you installed them |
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

NAOqi 2.5 (2.5.10.7) runs a Pepper. It is a first step: a Pepper without a window, which speaks, hears, recognises speech, moves, feels touch, and sees faces and people through your webcam.

```bash
naoqi-sim fetch-and-build-images --naoqi 2.5    # about 1.3 GB of downloads, a 3.7 GB image
naoqi-sim run --naoqi 2.5 --webcam --mic --controls
```

`run` takes `--webcam`, `--mic`, `--controls`, `--robot-name` and `--config` on 2.5. NAOqi answers on `127.0.0.1:9559` as for a NAO, and Choregraphe 2.5.10.7 connects to it. [examples/configs/2.5.json](../examples/configs/2.5.json) is the config of the command above.

What it has today:

| | |
|---|---|
| **Speech** | `ALTextToSpeech`, and `ALAnimatedSpeech` with the 208 standing gestures of a Pepper's `animations` package |
| **Sound** | `ALAudioPlayer`; `ALAudioDevice` fed from your microphone or from sounds a test plays |
| **Speech recognition** | `ALSpeechRecognition`, with the same engine as on a NAO: a script's `setVocabulary`, `subscribe` and `WordRecognized` work, from your microphone (`--mic`) or from sounds a test plays. The robot plays no bip and no LED animation when it starts and stops listening |
| **Dialog** | `ALDialog` hears you: a topic loaded by hand (`loadTopic`, `activateTopic`, `subscribe`) answers a spoken sentence, as on a NAO |
| **Cameras** | `ALVideoDevice`'s top and bottom cameras, with a Pepper's field of view (57.2° by 44.3°), fed from your webcam (`--webcam`, a camera's `source: "webcam"`). The depth camera gets no frames |
| **Perception** | `ALFaceDetection`, `ALPeoplePerception` and `ALEngagementZones`, as on a NAO: with a webcam, the Pepper detects the faces and people in front of it. `ALGazeAnalysis`, `ALSittingPeopleDetection` and `ALWavingDetection` answer and report nothing |
| **Motion** | A Pepper's 17 joints and 3 wheels; `ALMotion.moveTo` moves the base |
| **Postures** | `Crouch`, `Stand`, `StandInit`, `StandZero`. A Pepper does not sit |
| **Touch** | Its 8 sensors: the three on the head, the back of each hand, the three bumpers of the base, from the controls page or from Python |
| **Autonomous Life** | `solitary` and `disabled`, at boot (`setup.life_on`) or from a client's `ALAutonomousLife.setState`. In `solitary`, basic awareness follows a face the webcam sees, the person counts in the engagement zones, and Life opens a user session on them (`ALUserSession`) |
| **The controls page** | Draws a Pepper's sensors; wake up, rest, stiffness and posture as for a NAO |
| **The rest of NAOqi** | `ALMemory`, behaviors, installing packages, and the `NaoqiSim` service |
| **Its state at start** | As a NAO's: Autonomous Life off, at rest in its `Crouch`. A config can start it standing, or with Life on |

What it does not have yet. A config that asks for the window or the rendered scene is refused when it loads, with a message ending in `not on NAOqi 2.5 yet`:

| | |
|---|---|
| **The window** | `--viewer`, `viewer.headless: false`: there is no Pepper to draw yet |
| **The rendered scene** | A camera's `source: "render"`: there is no Pepper to render the cameras of, so faces placed in a scene (`sim.props`) are not seen either |
| **Life's main dialog** | Life does not go `interactive` by itself and does not start its dialog when someone walks up: on a real Pepper an application from its robot packages does that, and which one is not measured yet. A topic loaded by hand works with the dialog |
| **The gesture that stops an activity** | Not on the controls page; `sim.stop_activity_gesture()` raises `GestureUnavailableError` |
| **The tablet** | `ALTabletService` does not exist in the desktop NAOqi |
| **A Pepper's robot packages** | Such as signs-and-feedback: none are installed. Life logs a few harmless errors for them and for the tablet |
