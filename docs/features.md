# What is simulated

naoqi-sim runs Aldebaran's own NAOqi, so most of what a NAO does is NAOqi itself doing it: motion, postures, behaviors, the dialog engine, Autonomous Life, ALMemory, the package manager. This page lists what naoqi-sim adds or replaces so that the rest behaves as on a robot, and what connects the robot to your machine. Where it falls short of a real robot is in [reference/differences-from-a-real-robot.md](reference/differences-from-a-real-robot.md).

The tables below describe a NAO, on NAOqi 2.1 or 2.8. A Pepper, on NAOqi 2.5, has most of them: [reference/versions-and-robots.md](reference/versions-and-robots.md) says which, version by version, and [what is a Pepper's own](reference/versions-and-robots.md#a-peppers-own); [A Pepper on NAOqi 2.5](#a-pepper-on-naoqi-25) how to run one.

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
| **`ALAutonomousLife`** | NAOqi's own, on 2.1, 2.5 and 2.8: `solitary` and `interactive`, focused activities, launch conditions that depend on people. A Pepper does not go `interactive` by itself yet ([a Pepper's own](reference/versions-and-robots.md#a-peppers-own)) |
| **`ALDialog`** | NAOqi's own, listening through the speech recognition and speaking through the voice |
| **Stopping an activity** | Each version's gesture: the three head sensors held three seconds on 2.1; a hand over the top camera and the front sensor on 2.8, and the same on a Pepper (2.5) |

## Touch and controls

| | |
|---|---|
| **Touch sensors** | A NAO's 13 head, hand and foot sensors, or a Pepper's 8 head, hand and bumper sensors, pressed from the controls page, from Python or over HTTP, or tapped with a double-click on the sensor in the sim window; `ALTouch` and the touch events follow |
| **The controls page** | A web page on `127.0.0.1` to wake the robot up or rest it, set its stiffness and posture, switch Life on and off, touch its sensors, cover a camera, stop the running activity; mute your microphone or your loudspeakers |
| **A Pepper's tablet** | On NAOqi 2.5, the tablet is a browser of its own. Applications show their pages, images, videos and dialogs on it with `ALTabletService`, and their pages call NAOqi through `QiSession`. You watch and touch it in your browser (`--tablet`), and a test touches it and reads its pages from Python or with Playwright. Life brings its idle screen back when an application ends, as on a Pepper |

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
| **Several robots at once** | Each on its own NAOqi port (`--port`), from the same images: robots that talk to each other, a NAO beside a Pepper, a test beside the robot you use. One of them has a Pepper's tablet ([configuration.md](reference/configuration.md#several-robots-at-once)) |

## A Pepper on NAOqi 2.5

NAOqi 2.5 (2.5.10.7) runs a Pepper, with most of what the tables above describe. What it has and does not have yet, row by row against a NAO, and what is a Pepper's own (its sensors, postures, cameras, wheels), is in [reference/versions-and-robots.md](reference/versions-and-robots.md).

```bash
naoqi-sim fetch-and-build-images --naoqi 2.5    # about 1.3 GB of downloads, a 3.7 GB image
naoqi-sim run --naoqi 2.5 --viewer --webcam --mic --controls
```

`run` takes the same options on 2.5 as on the other versions. NAOqi answers on `127.0.0.1:9559` as for a NAO, and Choregraphe 2.5.10.7 connects to it. [examples/configs/2.5.json](../examples/configs/2.5.json) is the config of the command above with `--tablet`, which opens the Pepper's tablet in your browser.
