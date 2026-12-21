---
code:
  - src/naoqi_sim/config.py
  - docker/compose.yaml
  - examples/configs/2.1.json
  - examples/configs/2.5.json
  - examples/configs/2.8.json
  - examples/configs/ci.json
tests:
  - tests/test_config.py
  - tests/test_project_map.py
---

# Configuration

**Status:** Implemented

## Purpose

One declarative description of *which simulated NAO to run and which devices to attach to it*. A [`NaoqiSim`](api.md) is built from it, the `naoqi-sim` CLI loads it from a file, and a program that runs a simulated NAO can embed it in its own config. Before it the same facts were spread over `docker compose` profiles, environment variables (`NAOQI_SIM_VERSION`, `NAOQI_SIM_LANGUAGES`) and the audio output's flags; a config file makes a setup reproducible and lets a test, a CLI user and a Python program describe the same stack the same way.

Its conventions (frozen dataclasses, three loaders sharing one validation path, unknown keys rejected, errors naming the key path; below) keep it self-contained, so a naoqi-sim config can be pasted unchanged into a larger JSON config and loaded from there with `NaoqiSimConfig.from_dict`.

This config is the **host-level** description. The container keeps its own interface, the entrypoint's environment variables ([container.md](../container/container.md), "Entrypoint"); `NaoqiSim` generates the compose environment from the config, and nobody writes those variables by hand any more.

## Decided

### `NaoqiSimConfig`: top-level structure

```json
{
  "naoqi": { "version": "2.1", "port": 9559, "ready_timeout_s": 240, "packages_volume": null },
  "robot": { "type": "nao", "version": "v5", "color": "red", "name": "nao" },
  "setup": { "available_languages": ["English", "French"], "language": "English", "posture": "crouch", "stiffness_on": false, "life_on": false,
             "engagement_zones": { "first_limit_distance": 1.5, "second_limit_distance": 2.5, "limit_angle": 90 } },
  "audio_output": { "mode": "play", "record": null, "latency": "auto" },
  "audio_input": { "source": "none", "mono": "duplicate" },
  "video_input": { "top": { "source": "none", "fps": 15, "device": 0, "width": 1280, "height": 720 }, "bottom": { "source": "none", "fps": 15, "device": 0, "width": 1280, "height": 720 } },
  "viewer": { "headless": true, "scene": "empty", "variant": "auto", "cameras_display": false, "people_display": false },
  "perception": { "enabled": true },
  "speech_recognition": { "enabled": true },
  "controls": { "enabled": false, "port": null, "open": false },
  "tablet": { "enabled": false, "port": null, "open": false, "share": false, "window": true }
}
```

```python
@dataclass
class NaoqiSimConfig:
    naoqi: NaoqiSettings  # required
    robot: RobotSettings = field(default_factory=RobotSettings)
    setup: SetupSettings = field(default_factory=SetupSettings)
    audio_output: AudioOutputSettings = field(default_factory=AudioOutputSettings)
    audio_input: AudioInputSettings = field(default_factory=AudioInputSettings)
    video_input: VideoInputSettings = field(default_factory=VideoInputSettings)
    viewer: ViewerSettings = field(default_factory=ViewerSettings)
    perception: PerceptionSettings = field(default_factory=PerceptionSettings)
    speech_recognition: SpeechRecognitionSettings = field(
        default_factory=SpeechRecognitionSettings
    )
    controls: ControlsSettings = field(default_factory=ControlsSettings)
    tablet: TabletSettings = field(default_factory=TabletSettings)


@dataclass
class NaoqiSettings:
    # "2.1" | "2.5" | "2.8"; required, no default
    version: NaoqiVersion
    # the port NAOqi answers on; every other port of the sim follows it
    port: int = 9559
    # start() waits this long for the container to be healthy
    ready_timeout_s: float = 240.0
    # the Docker volume of the robot's installed packages: None the sim's own
    packages_volume: str | None = None


@dataclass
class RobotSettings:
    """Which robot the NAOqi runs ("The robot")."""

    # "nao" | "pepper"; None takes the NAOqi version's default robot
    type: RobotType | None = None
    # a NAO's: "v4" | "v5" | "v6"; a Pepper's: "1.8"; None takes the NAOqi version's default for that type
    version: str | None = None
    # its shell's colour, one that robot came in; None takes that robot's default
    color: str | None = None
    # the robot's name, its owner's choice: the NAOqi container's hostname
    name: str = "nao"


@dataclass
class SetupSettings:
    """How the robot is set up: its language packs, and its state when the sim is ready
    (autonomous-life.md, "The state at boot")."""

    # The installed language packs, as a NAO's: what getAvailableLanguages answers and
    # setLanguage accepts on the speech, the recognition and the dialog, by NAOqi name. Each
    # needs a voice in the speech engine and a model in the speech recognition engine
    # (LANGUAGES: English, French, German, Dutch, Swedish, Spanish, Brazilian, Czech, Italian,
    # Polish, Portuguese, Russian, Turkish)
    available_languages: tuple[str, ...] = ("English", "French")
    # The language at boot, one of available_languages
    language: str = "English"
    # "crouch" | "stand" | "sit"
    posture: RobotPosture = "crouch"
    # every joint's stiffness on (1, as after wakeUp()) or off (0, as after rest())
    stiffness_on: bool = False
    # Autonomous Life running (solitary) or disabled
    life_on: bool = False
    # ALEngagementZones' three settings at boot ("The engagement zones")
    engagement_zones: EngagementZonesSettings = field(
        default_factory=EngagementZonesSettings
    )


@dataclass
class EngagementZonesSettings:
    """ALEngagementZones' settings when the sim is ready (engagement-zones.md, "The settings"):
    a NAO's defaults."""

    # meters, 0 or more and under second_limit_distance
    first_limit_distance: float = 1.5
    # meters, over first_limit_distance
    second_limit_distance: float = 2.5
    # degrees, 0 to 180
    limit_angle: float = 90.0


@dataclass
class AudioOutputSettings:
    """The audio output (audio-output.md)."""

    # "play" | "silent" | "record"
    mode: AudioOutputMode = "play"
    # WAV file, required by "record"
    record: Path | None = None
    # the output device's buffer: "auto" | "low" | "high" | seconds
    latency: str | float = "auto"


@dataclass
class AudioInputSettings:
    """The audio input, feeding the ALAudioDevice replacement (audio-input.md)."""

    # "none" | "mic" | "fake" (code plays sounds through NaoqiSim.fake_audio)
    source: AudioInputSource = "none"
    # "duplicate" | "silence", published as NaoqiSim/Audio/Channels
    mono: MonoPolicy = "duplicate"


@dataclass
class CameraSettings:
    """What feeds one head camera (video-input.md, "Sources")."""

    # "none" | "render" | "webcam"
    source: VideoInputSource = "none"
    # frames injected per second into this camera, 1 to 30
    fps: int = 15
    # webcam index, used by "webcam"
    device: int = 0
    # the size asked of the webcam, used by "webcam", 1 to 8192 each
    width: int = 1280
    height: int = 720


@dataclass
class VideoInputSettings:
    """The video input, injected into ALVideoDevice (video-input.md): a block per head camera."""

    top: CameraSettings = field(default_factory=CameraSettings)
    bottom: CameraSettings = field(default_factory=CameraSettings)


@dataclass
class ViewerSettings:
    """The simulated world (naoqi-viewer sim mode)."""

    # no window by default: a config that renders no camera then needs no extra
    headless: bool = True
    # a bundled scene name ("empty", "table") or a path to an MJCF file
    scene: str = "empty"
    # "auto" | "placeholder" | "aldebaran" (naoqi-viewer's world.variant)
    variant: ViewerVariant = "auto"
    # the head cameras as ALVideoDevice serves them, as pictures in the window
    cameras_display: bool = False
    # the people NAOqi lists in ALMemory, as markers in the window
    people_display: bool = False


@dataclass
class PerceptionSettings:
    """The perception engine (perception-engine.md): faces for ALFaceDetection and ALPeoplePerception."""

    # False starts no `perception` container: the modules still answer and find nobody.
    # Left out: on
    enabled: bool | None = None


@dataclass
class SpeechRecognitionSettings:
    """The speech recognition engine (asr-engine.md): what ALSpeechRecognition hears."""

    # False starts no `asr` container: ALSpeechRecognition still answers and hears nothing.
    # Left out: on
    enabled: bool | None = None


@dataclass
class ControlsSettings:
    """The controls page and its HTTP API (controls.md)."""

    enabled: bool = False
    port: int | None = (
        None  # on 127.0.0.1 only; None follows naoqi.port (9564 on the default sim)
    )
    open: bool = False  # open the page in the default browser once the robot is ready


@dataclass
class TabletSettings:
    """A Pepper's tablet and its viewer (tablet.md)."""

    # Left out: the robot's (true on a Pepper, false on a NAO)
    enabled: bool | None = None
    port: int | None = (
        None  # the viewer's, on 127.0.0.1 unless shared; None follows naoqi.port (9565)
    )
    open: bool = False  # open the viewer in the default browser once the robot is ready
    share: bool = False  # the viewer on the network too, with a token
    window: bool = True  # the tablet's screen on the robot in the sim window
```

- **Every config names its NAOqi version**: `naoqi.version` is the one required field, with no default, so a file always says which NAOqi it runs and `NaoqiSimConfig()` with no argument is not valid (in code a `TypeError`; from JSON a `ConfigError` on `naoqi`, or on `naoqi.version` when the block is there without it). The smallest config is `{"naoqi": {"version": "2.8"}}`.
- Every other block is optional. Missing blocks and fields take the defaults above. **A default is declared once**, on the dataclass field; the loaders read it from there (`dataclasses.fields`), so a default cannot drift between direct construction and JSON.
- **The device blocks are named after the device** ([devices.md](../host/devices.md)): `audio_output`, `audio_input`, `video_input`, each specified in its own spec under `host/`.
- **A language is available only with its language pack**, as on a NAO, where a language pack installs the voice, the recognition and the dialog's data together: `setup.available_languages` takes the languages that have a voice in the speech engine and a model in the speech recognition engine (`LANGUAGES`: English, French, German, Dutch, Swedish, Spanish, Brazilian, Czech, Italian, Polish, Portuguese, Russian and Turkish; the fast tier checks both engines' tables). A language with a voice only (Danish, Finnish, Norwegian) is refused, naming the languages that have one. English and French are in the images; another language's voice and model are fetched on its first use into the language packs volume ([asr-engine.md](../container/asr-engine.md), "Models"), so its first start takes longer (tens of seconds; Swedish's model is 290 MB).
- **`setup.language` is the robot's language at boot**: its speech, its recognition and its dialog, on every version (measured Nov 25, 2026 with French, and by the French run of the Life scenario: [autonomous-life.md](../container/autonomous-life.md), "Tests"). `NaoqiSim.start()` passes the available languages to the containers with it first (`NAOQI_SIM_LANGUAGES`).
- **A config that names only its NAOqi version is valid and useful, and needs no extra**: that version's default robot ("The robot"), crouched with its stiffness off and Life off, with speech on the host loudspeaker, no window, and no video or audio input (each `NaoqiSim/*/Source` key stays `none`). What a person usually turns on (the window, the webcam, the microphone, the controls) is one option each on the command line ([cli.md](cli.md), "The robot options").
- **Three blocks say what the robot is**: `naoqi` the NAOqi it runs, `robot` which robot that is, `setup` how it is set up once ready (its language packs and language, its posture, stiffness and Life, its engagement zones). Until Nov 27, 2026 one `robot` block held what `setup` holds now: a file with `robot.posture` or `robot.language` fails at load with an unknown key, naming it.
- The `audio_output` block picks the audio output's sink when the caller passes none ([audio-output.md](../host/audio-output.md), "Audio sinks"; [api.md](api.md)): `play` a `DevicePlayer`, `silent` a `NullSink`, `record` a `WavSink`. A sink passed in code (`MemorySink` in tests) wins over the block. `audio_output.latency` is the `DevicePlayer`'s buffer ([audio-output.md](../host/audio-output.md), "The device's buffer"): `"auto"`, the platform's own, PortAudio's `"low"` or `"high"`, or a number of seconds above 0; anything else is refused. It applies to `play` only.
- Paths (`audio_output.record`, and `viewer.scene` when it ends in `.xml`) are resolved relative to the config file when loaded with `from_json_file`, and relative to the working directory otherwise.

### The robot

`naoqi.version` is what a NAO user chooses first; which robot runs it follows, and can be chosen where that NAOqi ran on more than one. Each NAOqi version has a default robot, the first of its row, and runs the robots of its row only:

| `naoqi.version` | Robots (`robot.type` `robot.version`), the default first |
| --- | --- |
| `2.1` | `nao` `v5`, `nao` `v4` |
| `2.5` | `pepper` `1.8` |
| `2.8` | `nao` `v6` |

- **Type and version are two fields** because they are two things: a NAO is a V4, a V5 or a V6, another robot type has versions of its own. They are also how NAOqi itself names a robot (`RobotConfig/Body/Type`, `RobotConfig/Body/Version`), which is what the sim publishes for the robot chosen ([status-service.md](../container/status-service.md), "The robot's keys").
- **Each one left out takes its default from the NAOqi version**: the type the default robot's, the version that type's first in the row. `NaoqiSimConfig` fills them in when it is built, so `config.robot` always names both, and so does the JSON `to_dict()` gives (and `naoqi-sim config` prints).
- **The real pairs only.** A robot outside its NAOqi's row is refused at load, on `robot.type` or `robot.version`, naming the row: `robot.version: NAOqi 2.8 does not run a nao v5; it runs: nao v6`. The 2.8 suite does ship a NAO V5 model file; no NAO V5 ever ran NAOqi 2.8, so the sim does not either.
- **What the choice changes**: the model file NAOqi loads and the robot's ALMemory keys; between a NAO V4 and a V5 on 2.1, the versions `ALMotion` reports and a few masses, the joints, their limits and the cameras being the same ([container.md](../container/container.md), "The robot model"). The window shows naoqi-viewer's NAO model whatever the NAO, and its Pepper model for a Pepper ([viewer.md](../host/viewer.md), open question 3).
- **A second robot type: a Pepper, on NAOqi 2.5.** `robot.type` takes `pepper`, on 2.5 only, where it is the default: `{"naoqi": {"version": "2.5"}}` is a Pepper, as `{"naoqi": {"version": "2.8"}}` is a NAO V6. The rules above hold across types, so a robot named for the wrong NAOqi is refused the same way: `robot.type: NAOqi 2.5 does not run a nao; it runs: pepper 1.8`, `robot.type: NAOqi 2.8 does not run a pepper; it runs: nao v6`. The 2.5 suite ships NAO model files and the 2.8 suite a Pepper's; no public NAO image runs 2.5 and no Pepper ran the desktop 2.8, so the sim runs neither.
- **A Pepper's version is the one people call it by**: `1.8`, as a NAO's is `v5`; `1.6` and `1.7` are the earlier ones. The sim runs one Pepper, the model a Pepper's robot image on 2.5.10.7 names ([container.md](../container/container.md), "The robot model"), and the row calls it `1.8`, the last Pepper, as 2.5.10.7 is the last 2.5. The suite's files name it by Aldebaran's internal codes only; a real Pepper labelled 1.8a confirmed it on Dec 8, 2026: its head version is that model's, and the suite's second model is an older Pepper, with no place in the row (open question 2). The label's `a` is left out, as a NAO's `v5` is not `v5.0`.
- **From the config to NAOqi, the same path for every robot**: `NaoqiSim.start()` picks the NAOqi container from `naoqi.version` (`naoqi21`, `naoqi25` or `naoqi28`) and passes it the pair as `NAOQI_SIM_ROBOT_TYPE` and `NAOQI_SIM_ROBOT_VERSION`; that version's entrypoint maps the pair to its model file and points NAOqi at it before it starts ([container.md](../container/container.md), "The robot model"). Nothing else reads the NAOqi version to know the robot.
- **What depends on the robot follows `robot.type`, not the NAOqi version**: the touch input's sensors ([touch-input.md](../host/touch-input.md)), the postures `setup.posture` may ask for (a Pepper has `Crouch`, `Stand`, `StandInit` and `StandZero`), the stop gesture the controls offer ([controls.md](../host/controls.md)), the model the window shows (`world.robot`, [viewer.md](../host/viewer.md)). Each was keyed on the NAOqi version while every version ran one type.
- **What a version's sim does not have yet is refused at load** on its key, with `not on NAOqi <version> yet` (`WITHOUT_YET`, in `config.py`: the window, `viewer.headless: false`; the `render` source on a camera, `video_input.<camera>.source`; an engine's `enabled`; `setup.life_on`). No version lacks any of them since Dec 4, 2026: 2.5 lacked the window and the `render` source until naoqi-viewer had a Pepper ([viewer.md](../host/viewer.md), open question 3). The table stays, for the next robot or version brought up in steps. The two engine switches, left out, are filled in like the robot: on where the NAOqi version has the engine's modules (both everywhere since Dec 4, 2026), so `{"naoqi": {"version": "2.5"}}` alone is a config that runs, and the config a `NaoqiSimConfig` holds or prints always says `true` or `false`. The stop gesture is not a config key: every version has its own ([controls.md](../host/controls.md), "The gesture").
- **`setup.posture` takes the robot's postures**: a Pepper does not sit, so `sit` on 2.5 is refused naming a Pepper's, `setup.posture: a pepper has no 'sit' posture; it has: 'crouch', 'stand'`. A Pepper at rest is in its own `Crouch`, and `stand` is its `StandInit`, where `wakeUp` leaves it (measured Dec 3, 2026).
- `ROBOTS`, in `config.py`, is the table; the entrypoint maps a pair to its model file.
- **The robot's name**, `robot.name`, is what its owner calls it, `nao` by default as a new NAO. It is the NAOqi container's hostname (`NAOQI_SIM_ROBOT_NAME`, compose's `hostname`), because that is where a NAO keeps it and where NAOqi's dialog reads it: the dialog listens for the name ("robby, what did I say", for a robot named robby) and says it ("what's your name"). Measured Nov 30, 2026 on 2.1: the dialog's own robot-name list is the hostname, `nao` or `robby` alike. Until then the container's random hostname (`d9a592b66441`) was the robot's name. One hostname label, as a NAO's: 1 to 63 letters, digits or hyphens, not starting or ending with a hyphen; anything else is refused at load on `robot.name`. Neither desktop suite has `ALSystem`; naoqi-sim's answers this name in `ALSystem.robotName` and refuses `setRobotName` ([system.md](../services/system.md)).
- **The robot's colour**, `robot.color`, is the colour of its shell, one that robot came in, its default first:

  | Robot | `robot.color`, the default first |
  | --- | --- |
  | NAO V4 | `orange`, `light-blue` |
  | NAO V5 | `red`, `blue`, `orange` |
  | NAO V6 | `grey` |
  | Pepper | `white` |

  Left out, it takes the robot's default, which `NaoqiSimConfig` fills in like the type and the version; another colour is refused at load, naming the robot's: `robot.color: a nao v6 comes in: grey`. The sim publishes it as a NAO does, under `RobotConfig/Body/Color` and `RobotConfig/Head/Color`, in NAOqi's own naming (`RedP185C`; [status-service.md](../container/status-service.md), "The robot's colour"), so a client such as naoqi-viewer paints the robot in it, the same way on a robot and on the sim. The V5's default is red because Aldebaran's V5 model file says `RedP185C`, as a real red NAO V5 does. A colour changes nothing else: NAOqi itself does not read it. A Pepper's model file gives both keys the value `0`, which the sim leaves as it is for `white` until a real Pepper's keys are read.

### Constructors and validation

- Every config class has the same three constructors: `from_dict(data)`, `from_json(text)` (parses, then calls `from_dict`), and `from_json_file(path)` (reads, then calls `from_json`; an invalid-JSON error names the path). All three share one validation path.
- Errors raise `ConfigError(ValueError)`, with a message that names the offending key path (e.g. `audio_output.record`). A block's own checks raise `ConfigError(message, key=<field>)`, and each enclosing loader prefixes `key` with its own path; the message is never parsed to find the key.
- **Unknown keys are errors**, so a typo fails when the config loads.
- **Type and range checks:** each `Literal` field takes one of its values; `controls.port` is an integer from 1 to 65535; `ready_timeout_s` is a positive, finite number; a camera's `fps` is an integer from 1 to 30 (a NAO camera's maximum) its `device` a non-negative integer, and its `width` and `height` integers from 1 to 8192; `viewer.scene` is a non-empty string; `setup.available_languages` is a non-empty list of distinct names, each with a language pack (`LANGUAGES`), so a language NAOqi supports but naoqi-sim cannot hear or speak (`Japanese`, `Danish`) fails at load, naming the languages that have one; `setup.language` is one of them; `setup.engagement_zones` takes finite numbers, a `limit_angle` from 0 to 180 and a `first_limit_distance` of 0 or more under its `second_limit_distance` ("The engagement zones"). In code a list is accepted and kept as a tuple.
- **Cross-field checks at load:** `robot` must be one its `naoqi.version` runs, and `robot.color` one that robot came in ("The robot"); the `setup` block takes only the states a NAO can be in, each refusal saying why ([autonomous-life.md](../container/autonomous-life.md), "The state at boot"): `posture: "stand"` needs `stiffness_on` (a NAO cannot stand with its stiffness off: that state is `crouch`) and `life_on` needs `stiffness_on` and a `posture` of `stand` or `sit` (Life stands the robot up); `audio_output.mode = "record"` needs `audio_output.record`; two cameras whose source is `webcam` on the same `device` must ask for the same `width` and `height`, as they share one capture (refused on `video_input.bottom`); `viewer.cameras_display` and `viewer.people_display` are refused with `viewer.headless` (the pictures and the markers are drawn in the window, as naoqi-viewer refuses them). Other fields that do not apply (`device`, `width` and `height` without a webcam, `record` with `play`) are validated but not applied, so switching a source is a one-word change.
- **Environment checks are not config checks.** Whether the `viewer` extra is installed, Docker answers, the images are built and verified, a webcam or a microphone exists, a language's voice can be fetched: `NaoqiSim.start()` checks these ([api.md](api.md)), so a config file stays valid on any machine.
- `config.py` imports neither `qi`, nor `naoqi_viewer`, nor `sounddevice`.

### The ports

`naoqi.port` (default 9559) is the port NAOqi answers on, and the one field that moves a sim: every other port follows it at the same distance as on the default sim (the audio output's 9562, the host link's 9563, the controls' 9564, the tablet viewer's 9565, a Pepper's web server's 9566, the tablet's DevTools 9567), so two configs whose `naoqi.port` differ run together ([several-sims.md](several-sims.md), "One field: `naoqi.port`"). `controls.port` and `tablet.port` left out (`null`) follow it too, and stay `null`, so a copied file follows its `naoqi.port`; set, they are taken as given. `NaoqiSimConfig.ports` gives every port resolved. At load, `naoqi.port` is an integer from 1024 to 65527, and on 2.8 not 9558 nor 9560, which that NAOqi holds inside its container.

### The packages volume

`naoqi.packages_volume` (default `null`) is the Docker volume holding the robot's installed packages: `null` the sim's own (`naoqi-sim_packages-2.8`), which keeps what was installed from run to run; a name, that volume, used as given and kept apart (a test's, an empty robot's), a new one starting with the image's factory packages. At load it is `null` or a name Docker accepts: letters, digits, `_`, `.` and `-`, at least two, starting with a letter or a digit ([container.md](../container/container.md), "Package store").

### The perception engine

`perception.enabled` (default `true`) runs the `perception` container with the stack, so `ALFaceDetection` and `ALPeoplePerception` detect for real on the frames the cameras serve ([perception-engine.md](../container/perception-engine.md), [face-detection.md](../services/face-detection.md), [people-perception.md](../services/people-perception.md)); `NaoqiSim.start()` waits for it as for the `tts` engine ([api.md](api.md), "Lifecycle"). `false` starts no container and the modules find nobody, as a NAO in the dark: for a machine that never shows the robot a face, or a client that runs its own detector and pauses the robot's. The modules and the stubs are always loaded: the service list is a NAO's either way. A NAO has no such switch, so it is not a device block ([devices.md](../host/devices.md)): it is the engine's.

### The speech recognition engine

`speech_recognition.enabled` (default `true`) runs the `asr` container with the stack, so `ALSpeechRecognition` recognises for real what the microphones hear ([asr-engine.md](../container/asr-engine.md), [speech-recognition.md](../services/speech-recognition.md)); `NaoqiSim.start()` waits for it after the perception engine. `false` starts no container and the module hears nothing, as a NAO in a silent room; `ALDialog` then answers `forceInput` only. The module is always loaded. Like the perception switch, it is the engine's, not a device block.

### The controls

`controls.enabled` (default `false`) serves the controls page and its HTTP API on `127.0.0.1:<port>` while the robot runs, and `open` opens it in the default browser once the robot is ready ([controls.md](../host/controls.md)). Off by default: a library caller and a test drive the touch input and the camera cover in Python. The touch input itself has no block: it is always on ([touch-input.md](../host/touch-input.md)).

### The tablet

`tablet.enabled` left out is the robot's: true on a Pepper, whose tablet is part of the robot, false on a NAO, which has none ([tablet.md](../services/tablet.md), "On the host"). True on a NAO is a `ConfigError` (`tablet.enabled: a nao has no tablet`); false on a Pepper is its tablet unplugged. `port` is the viewer's, on `127.0.0.1`; left out, it follows `naoqi.port` ("The ports"); it may not be another port of the same sim (NAOqi's, the audio output's, the host link's, a Pepper's web server's, the tablet's DevTools) nor the controls' port. `open` opens the viewer in the default browser once the robot is ready, as the controls' `open`. `share` (default `false`) puts the viewer on the machine's network too, for another machine or a real touch tablet, with a token each run draws, which its address carries ([tablet.md](../services/tablet.md), "The viewer"). `window` (default `true`) shows the tablet's screen on the robot in the sim window ([tablet.md](../services/tablet.md), "In the sim window"); `false` keeps the window and the tablet, without the tablet's screen drawn in it, and with it the tablet's cost of a watched screen. It changes nothing without a window (a headless viewer) or without a tablet.

### The engagement zones

`setup.engagement_zones` holds `ALEngagementZones`' three settings when the sim is ready ([engagement-zones.md](../services/engagement-zones.md), "The settings"): `first_limit_distance` and `second_limit_distance` in meters, `limit_angle` in degrees, defaulting to a NAO's (1.5, 2.5, 90). A program that needs other zones gets them from boot, before Life reads them, without calling the setters itself.

- **A sim-only shortcut.** A NAO keeps these settings until NAOqi restarts and has no preference for them at boot: on a robot, a program sets them after boot. The block is the same three setters called by the entrypoint, so what a program reads (`getFirstLimitDistance`, ...) and what the module computes are what the setters would give.
- **Checked at load with a NAO's rules**, so a bad value fails when the file loads, not during the boot: `limit_angle` from 0 to 180, both included; `first_limit_distance` 0 or more and strictly under `second_limit_distance`. The refusals are worded as the module's (`setup.engagement_zones.limit_angle: the limit angle must be between 0 and 180 degrees, got 200.0`: a number read from JSON is a float).
- **The defaults call nothing.** With the three values a NAO's, `NaoqiSim.start()` passes no zones to the container (`NAOQI_SIM_ENGAGEMENT_ZONES` empty) and the entrypoint makes no call, so a config without the block boots exactly as before it. Otherwise it passes the three, as `first,second,angle`.
- **The entrypoint sets them before the robot's state at boot** ([autonomous-life.md](../container/autonomous-life.md), "The state at boot"), so Life, when the config starts it, starts with them. Each setter checks against the current value of the other distance, so the order follows the values: the second distance first when it is over the module's first (1.5 at boot), otherwise the first distance first. Either order passes every intermediate check for any pair the config accepts. A refused call fails the boot. The values are logged (`engagement zones: 1.0 m, 2.0 m, 60 degrees`).

### The video input: one block per camera

A NAO has two head cameras, and what feeds each one is a config choice: `video_input.top` and `video_input.bottom` are two `CameraSettings`, each with its `source` (`none`, `render`, `webcam`), its `fps` and, for a webcam, its `device` and the `width` and `height` asked of it (1280×720 by default: [video-input.md](../host/video-input.md), "The webcam source"). So the render can feed both cameras (the live tier), or one of them to spare a small machine half the renders; and once the webcam is built, a laptop's webcam can feed the top camera with the bottom one rendered or unfed, or two webcams the two cameras. A camera on `none` is not fed: a client subscribing to it gets NAOqi's placeholder for a camera never fed ([video-input.md](../host/video-input.md), "As measured").

`fps` is per camera, each on its own schedule: a fast top camera and a slow bottom one spare bandwidth to the clients and keep the viewer within its render budget (30 frames on the top camera and 10 on the bottom one are 40 renders per second, under its ceiling of 60, where 30 on both is not; [video-input.md](../host/video-input.md), "Frames"). Both default to 15. Two cameras at the same `fps` share their slots, so a client reading both sees the same moment.

The block's shape changed on Oct 16, 2026 from one `source`/`fps`/`device` for the whole device to one per camera: a file with the old `video_input.source` or `video_input.fps` fails at load with an unknown key, naming it.

### The viewer and the video input

`viewer.headless` and the cameras' sources together decide whether the simulated world runs ([viewer.md](../host/viewer.md), "Which viewer runs"):

| `viewer.headless` | Cameras' `source` | Sim process | Needs `naoqi-sim[viewer]` |
| --- | --- | --- | --- |
| `false` | any | `NaoqiViewer` in sim mode, with its window | Yes |
| `true` | `render` on either camera | `NaoqiViewer` in sim mode, headless | Yes |
| `true` | neither camera rendered (`none` or `webcam`) | None | No |

So the default (`headless` true, no camera rendered) runs no viewer and needs no extra, which is what a server wants; the window is `{"viewer": {"headless": false}}`, or `--viewer` on the command line, which also renders both cameras ([cli.md](cli.md)); CI runs a headless viewer with the render camera instead ([ci.md](../testing/ci.md)).

The `viewer` block is naoqi-sim's own, not an embedded `NaoqiViewerConfig`: `NaoqiSim` builds the viewer's config from it as `NaoqiViewerConfig(mode="sim", headless=headless, cameras_display=cameras_display, people_display=people_display, naoqi=NaoqiSettings(url=sim.url), world=WorldSettings(scene=scene, variant=variant, robot=robot.type))` ([viewer.md](../host/viewer.md), "The robot drawn is the config's"). The mode and the NAOqi URL follow from running naoqi-sim, so they are not settings; naoqi-viewer's other fields (`ghost`, `naoqi.rate_hz`, `launch_timeout_s`) keep naoqi-viewer's defaults. `cameras_display` (naoqi-viewer's camera display, from its commit `8f3976f`) shows the two head cameras in the window's top-right corner as `ALVideoDevice` serves them, read back over qi like any client: what naoqi-sim injected, render or webcam, so it checks the camera path end to end; it costs NAOqi one QVGA subscription at 10 fps, which the video input ignores like any subscriber. `people_display` (naoqi-viewer's people display) draws the people a client published under `PeoplePerception/` in ALMemory as markers in the window, never in a camera render ([viewer.md](../host/viewer.md), "Configuration"); it costs NAOqi a few ALMemory reads a second. `scene` and `variant` take naoqi-viewer's values and defaults (`empty`, `auto`); this module only checks their form (a non-empty string; one of the three variants), since `config.py` does not import `naoqi_viewer`. The rest is checked by naoqi-viewer itself, in `NaoqiSim.start()` ([api.md](api.md), "Lifecycle"): an unknown bundled scene when step 1 builds the `NaoqiViewerConfig` (re-raised as a `ConfigError` with key `viewer.scene`, before anything starts), missing meshes when the viewer launches.

### Sources not built yet

The config accepts every source value from the start (`webcam`, `render`, `mic`, `fake`), so config files written then stayed valid as the device specs landed. Until a device is built, `NaoqiSim.start()` fails with `DeviceNotBuiltError` naming the missing device instead of silently running without it. Every source is built since the webcam (Oct 16, 2026), so none fails this way today; the error stays for the next source accepted before its device.

- **The `wav` source is gone.** It was accepted from the start but never built (`NaoqiSim.start()` refused it); the `fake` source replaced it before any release ([audio-input.md](../host/audio-input.md), "Sources"), so a file that still says `"wav"`, or has a `wav` field, fails at load like any unknown value or key. `audio_input.gate_tail_s` went with the microphone gate ([audio-input.md](../host/audio-input.md), "The robot hears itself") and fails the same way.

### File format

JSON: a naoqi-sim file is pasted into another program's JSON config unchanged, and back, which a second format would break. The example files carry no comments; what each one is for is listed below and in the README.

### Embedding in other configs

- The `naoqi-sim` CLI reads a `NaoqiSimConfig` file as is (`naoqi-sim run --config sim.json`, see [cli.md](cli.md)).
- Another program embeds it as one block of its own config, exactly a `NaoqiSimConfig`: a naoqi-sim file pastes in unchanged and copies back out unchanged. The program hands that block to `NaoqiSimConfig.from_dict`, imported from `naoqi_sim.config` (which imports neither qi nor the devices' libraries); naoqi-sim knows nothing of the enclosing config.

### Example files

`examples/configs/` holds four files to read and to copy. Three are the full robot, `2.1.json`, `2.5.json` and `2.8.json`: that NAOqi's default robot with everything a person usually turns on, every field of every block written out, so a file shows all there is to change. Each is exactly what `naoqi-sim config --naoqi <version> --viewer --webcam --mic --controls` prints (`2.5.json` with `--tablet` too, a Pepper's tablet opened in the browser) ([cli.md](cli.md), "The `config` command"), which the fast tier checks, so they cannot drift from the config or from the command line: the window with both camera pictures and the people, speech on the loudspeaker, the robot hearing the host microphone, seeing the host's default webcam on its top camera and the render on its bottom one, and the controls opened in the browser. They need the `viewer` and `webcam` extras, and a camera and a microphone the terminal may use (macOS asks once).

A variation (Life on, more languages, another scene) is a copy with the fields changed, or the `config` command's output for other options, not a file of its own.

`ci.json` is a robot for a CI job or a server, which needs nothing of the host: NAOqi 2.8, headless viewer with the placeholder variant (no meshes to install), both cameras on `render` so the robot still sees (the bottom one at 5 fps: a runner rendering in software has little CPU to spare), silent audio output, `audio_input.source = "fake"`. Unlike the other three it writes only what differs from the defaults, which shows that a file can be short. It is the live tier's own settings, which the live tier builds in code for each version it runs (`live_config`, `tests-e2e/conftest.py`; [viewer.md](../host/viewer.md), "In the live tier and CI"); the fast tier checks the file loads and says what it should.

## Open questions

1. **More blocks.** Candidates, each deferred until its spec needs it: `speech.language` and voice, the audio output's device and volume ([audio-output.md](../host/audio-output.md), open questions), the microphone's device ([audio-input.md](../host/audio-input.md), open questions), an image data folder other than the default ([api.md](api.md), "Files on disk"), ~~ports~~ (decided Dec 11, 2026: `naoqi.port`, [several-sims.md](several-sims.md)), props spawned at start from the config ([props.md](../host/props.md), open questions). Adding a block does not break existing files.
2. **A Pepper's colour and remaining keys.** The version is settled (Dec 8, 2026): a real Pepper labelled 1.8a, on 2.5.10.7, says `RobotConfig/Body/Type` `Juliette`, body `1.7.1` and head `1.1.1`. The head is `JULIETTEY20B2C.xml`'s, which the sim loads (the suite's other Pepper, `JULIETTEY20MP.xml`, says 1.0.0 for both: an older Pepper, left out); the body's `1.7.1` is published in place of the file's `1.1.0` ([status-service.md](../container/status-service.md), "The robot's keys"). The row keeps `1.8`, the name people call it by, as a NAO's `v5`; the label's `a` is not part of it. Still to read on a real Pepper: `BaseVersion`, the cameras' keys and both colour keys, whose value names `white`.
