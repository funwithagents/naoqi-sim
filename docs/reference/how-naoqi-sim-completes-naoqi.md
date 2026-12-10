# How naoqi-sim completes NAOqi

naoqi-sim runs Aldebaran's own NAOqi, the desktop build from a Choregraphe suite. That build was made for Choregraphe's virtual robot, not for a robot: it lacks the services that need the robot's hardware, and a few of the services it has behave differently without that hardware. This page lists what naoqi-sim adds, replaces or stubs on each NAOqi version, and the problems it works around.

What this means for a program, service by service, is in [differences-from-a-real-robot.md](differences-from-a-real-robot.md). The design behind each row is in the spec it links to.

## The rules

- **naoqi-sim never modifies NAOqi.** It changes which modules NAOqi loads at start and what NAOqi finds in ALMemory, and it adds modules of its own.
- **Every module naoqi-sim adds keeps the robot's API and events**, so a program talks to the sim exactly as to a robot, with no naoqi-sim-specific code.
- **What runs NAOqi's own logic stays NAOqi's**: motion, postures, behaviors, the dialog, Autonomous Life, ALMemory and the package manager are Aldebaran's code.

## What each version gets

**Added**: a service the desktop NAOqi does not have. **Replaced**: naoqi-sim's own module loaded in place of the built-in. **Stubbed**: the service answers its API and detects nothing. **Kept**: the suite's own. –: not on that version.

| Service | 2.1 (NAO) | 2.5 (Pepper) | 2.8 (NAO) | What naoqi-sim does | Spec |
|---|---|---|---|---|---|
| `ALTextToSpeech` | replaced | replaced | replaced | A real voice per language, with the robot's tags, events and timing | [speech.md](../../specs/services/speech.md) |
| `ALAudioPlayer` | replaced | replaced | replaced | Sound files mixed with speech on your loudspeakers | [audio-player.md](../../specs/services/audio-player.md) |
| `ALAudioDevice` | added | added | added | The robot's microphones, fed from your microphone or sounds a test plays | [audio-device.md](../../specs/services/audio-device.md) |
| `ALSpeechRecognition` | added | added | added | Speech recognition for scripts and for the dialog | [speech-recognition.md](../../specs/services/speech-recognition.md) |
| `ALFaceDetection` | added | added | added | Faces found in the top camera's image | [face-detection.md](../../specs/services/face-detection.md) |
| `ALPeoplePerception` | replaced | replaced | replaced | People built from the detected faces | [people-perception.md](../../specs/services/people-perception.md) |
| `ALEngagementZones` | replaced | replaced | replaced | The three zones around the robot, computed from those people | [engagement-zones.md](../../specs/services/engagement-zones.md) |
| `ALGazeAnalysis`, `ALSittingPeopleDetection` | stubbed | stubbed | stubbed | API only | [perception-stubs.md](../../specs/services/perception-stubs.md) |
| `ALWavingDetection` | – | stubbed | stubbed | API only; a NAO on 2.1 has none | [perception-stubs.md](../../specs/services/perception-stubs.md) |
| User identification, for user sessions | – | stubbed | stubbed | Remembers people for the run, so Life opens a user session on them | [perception-stubs.md](../../specs/services/perception-stubs.md) |
| Camera brightness, for the stop gesture | – | added | added | So a hand over the camera stops an activity, as on a NAO 6 | [brightness-statistics.md](../../specs/services/brightness-statistics.md) |
| Life's people keys (`Launchpad/NumPeopleZone1..3`, …) | written | written | written | So Autonomous Life goes to a person | [launchpad-people.md](../../specs/services/launchpad-people.md) |
| `ALRobotPosture`'s postures | without lying | kept | without lying | The lying postures removed (below) | [posture-library.md](../../specs/services/posture-library.md) |
| Basic awareness, expressiveness, blinking, autonomous moves | loaded | loaded, awareness kept | kept | In the suite but not started by it; a robot starts them | [naoqi-fidelity.md](../../specs/container/naoqi-fidelity.md) |
| `ALTabletService` and the web server | – | added | – | A Pepper's tablet in your browser | [tablet.md](../../specs/services/tablet.md) |
| `ALSystem` | stubbed | stubbed | stubbed | The NAOqi version, the robot's name, memory and disk; refuses `reboot` and `shutdown` | [system.md](../../specs/services/system.md) |
| `NaoqiSim` | added | added | added | Says the target is naoqi-sim and which NAOqi version; publishes the robot's `RobotConfig/` keys | [status-service.md](../../specs/container/status-service.md) |

`NaoqiSim/Perception/Stubs` in ALMemory lists the perception stubs a running sim has loaded, and `NaoqiSim/System/Source` is `stub` for its `ALSystem`.

### What a stub does

A stub answers the robot module's methods as a robot that sees nothing would. Its settings keep the last value set, and its subscriptions are listed. Its events are declared and never raised. A program that calls it gets an answer, never a "service not found".

### What stays absent

- **The robot's hardware services**: sound localization, photo and video capture, landmark and barcode detection, infrared, laser, among others. The suites do not have them, and nothing would feed them.

A NAO V5 on 2.1 has 117 public services, and the 2.1 sim has 87; the 77 they share have the same methods. A Pepper has not been compared yet.

## Problems and fixes

What the desktop NAOqi did that a robot does not, and what naoqi-sim does about it.

### A standing robot was taken for a lying one (2.1, 2.8)

- **What happened.** In the middle of a gesture, NAOqi often named the posture `LyingBack` while the robot stood. Speech then lost its gestures, Autonomous Life started a fall recovery, and 2.8 would not sit. A real NAO doing the same gestures stays `Standing`.
- **What naoqi-sim does.** It removes the lying postures from NAOqi's posture library when it starts: 71 of its body shapes (135 on 2.1, 168 on 2.8), every lying one and the left side's. The simulated robot cannot lie down anyway: nothing in the sim knows where the floor is.
- **More than needed, on purpose.** Measured, a gesturing robot is only ever taken for one of a few `LyingBack` shapes (on 2.8, most of the time; on 2.1, about 2% of the time). Removing all of them is enough; naoqi-sim also removes the `LyingBelly`, side and belly shapes, as a margin, so the sim never shows a standing robot lying. The measurements, and the narrower trims that would bring `LyingBelly` back, are in [posture-library.md](../../specs/services/posture-library.md) ("A protective trim").
- **Six belly shapes stay.** NAOqi 2.1 needs them: without them it crashed when a program read the posture family while the robot sat down.
- **For you.** `goToPosture("LyingBack")` and `("LyingBelly")` answer `False`. Stand, StandInit, StandZero, Crouch, Sit and SitRelax work. A Pepper's postures are all standing ones, so nothing is removed on 2.5.

### Basic awareness did not follow a person

- **What happened.** The robot turned its head to a face once, then lost it. The desktop NAOqi's person tracking expected a depth camera, which a NAO does not have.
- **What naoqi-sim does.** It switches the tracking to 2D at start, as a NAO runs it.
- **For you.** Awareness follows a face moving in front of the robot, on every version.

### Autonomous Life never went to a person

- **What happened.** On a robot, Life knows how many people stand near it from a few ALMemory keys. The desktop NAOqi never writes them.
- **What naoqi-sim does.** It writes them from its own people perception while Life is on.
- **For you.** Life goes `interactive` when a person comes close, with an activity you install. On 2.1, launch conditions on the battery, temperature, posture or time are still never met.

### Autonomous Life at start

- **What happened.** The 2.1 desktop NAOqi refused to switch Life on. The 2.5 and 2.8 ones switched it on by themselves at start.
- **What naoqi-sim does.** Every version starts as a NAO whose Life is off at boot: crouched, at rest. Switching Life on and off works as on a robot.
- **For you.** Call `ALMotion.wakeUp()` or `ALAutonomousLife.setState("solitary")`, or set `setup.life_on` in the config.

### The stop gesture could not work on 2.8 and 2.5

- **What happened.** A NAO 6 stops an activity when you cover its forehead and touch its head. The desktop NAOqi has no way to tell that the camera is covered.
- **What naoqi-sim does.** It adds the camera brightness Life reads. The controls page covers the camera.

### Choregraphe's boxes could not stop a sentence or a sound

- **What happened.** The Say and Play Sound boxes stop what they started, which a replacement written only in Python could not honour.
- **What naoqi-sim does.** Its voice and sound player answer as a robot's do.
- **For you.** Stopping a box, or `ALAnimatedSpeech`, stops the sentence or the sound at once.

### The dialog did not hear anything

- **What happened.** The desktop NAOqi has no speech recognition, so `ALDialog` answered only typed input.
- **What naoqi-sim does.** Its speech recognition serves everything the dialog asks of it.
- **For you.** Hand-loaded topics and the main dialog answer what is said, through your microphone or sounds a test plays.

### The sound player could not play in Docker

- **What happened.** The desktop `ALAudioPlayer` plays through a program that does not work in a container.
- **What naoqi-sim does.** Its own player decodes the files and mixes them with speech, as a robot's sound server does.

### Robot packages could not reach NAOqi (2.8), and the host could not reach the services (2.5)

- **What happened.** 2.8's robot packages expect NAOqi at `127.0.0.1:9559`, where the desktop build puts something else. 2.5's desktop build keeps its services out of the host's reach.
- **What naoqi-sim does.** It sets up each container's network so that `127.0.0.1:9559` is NAOqi, inside the container and from your computer, as on a robot.
- **For you.** On 2.8, naoqi-sim asks Docker for a network capability on that container's own network. Where the host refuses it (rootless Docker), the services a robot package registers stay out of your reach, and `NaoqiSim/Loopback9559` says so.

## Still open

Problems with no fix yet. Each has a workaround in [differences-from-a-real-robot.md](differences-from-a-real-robot.md).

- **On 2.8, `goToPosture("Sit")` answers `False` about one time in five**, the robot sitting all the same.
- **On 2.1, NAOqi sometimes stops at a sit-down**, every client losing its connection. The cause is not found.
- **LEDs cannot be read back**, and 2.8 has no joint temperatures in ALMemory.
- **2.1 lists a depth camera** that a NAO does not have.
