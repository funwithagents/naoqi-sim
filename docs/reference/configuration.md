# The config file

A config file describes the whole simulated robot in JSON: which NAOqi, which robot, how it is set up, and what your machine lends it for senses. `naoqi-sim run --config FILE` runs it, and `NaoqiSim.from_json_file(FILE)` does the same from Python.

You rarely write one from nothing. `naoqi-sim config` prints the file of a set of options, with every field ([cli.md](cli.md#config)), and [examples/configs/](../../examples/configs/) has one per NAOqi version, plus a short one for a CI job or a server:

```bash
naoqi-sim config --naoqi 2.8 --viewer --mic > my-nao.json
```

## The whole file

Every block and field, with its default. Only `naoqi.version` is required; leave out anything you do not change.

```json
{
  "naoqi": { "version": "2.8", "port": 9559, "ready_timeout_s": 240, "packages_volume": null },
  "robot": { "type": "nao", "version": "v6", "color": "grey", "name": "nao" },
  "setup": {
    "available_languages": ["English", "French"],
    "language": "English",
    "posture": "crouch",
    "stiffness_on": false,
    "life_on": false,
    "engagement_zones": { "first_limit_distance": 1.5, "second_limit_distance": 2.5, "limit_angle": 90 }
  },
  "audio_output": { "mode": "play", "record": null, "latency": "auto" },
  "audio_input": { "source": "none", "mono": "duplicate" },
  "video_input": {
    "top": { "source": "none", "fps": 15, "device": 0, "width": 1280, "height": 720 },
    "bottom": { "source": "none", "fps": 15, "device": 0, "width": 1280, "height": 720 }
  },
  "viewer": {
    "headless": true,
    "scene": "empty",
    "variant": "auto",
    "cameras_display": false,
    "people_display": false
  },
  "perception": { "enabled": true },
  "speech_recognition": { "enabled": true },
  "controls": { "enabled": false, "port": null, "open": false },
  "tablet": { "enabled": false, "port": null, "open": false, "share": false, "window": true }
}
```

That is a NAO V6 on NAOqi 2.8. A Pepper on NAOqi 2.5 has other defaults in `robot`: [On NAOqi 2.5](#on-naoqi-25).

A misspelt or unknown key, a wrong value or an impossible combination is refused when the file loads, with the key named: `setup.language: 'German' is not one of available_languages (English, French)`.

## `naoqi`: which NAOqi

| Field | Values | Default | |
|---|---|---|---|
| `version` | `"2.1"`, `"2.5"`, `"2.8"` | Required | The NAOqi version: 2.1.4.13, 2.5.10.7 or 2.8.7.4 |
| `port` | 1024 to 65527; on 2.8, not 9558 nor 9560 | `9559` | The port NAOqi answers on, `tcp://127.0.0.1:<port>`. The robot's other ports follow it: see [Several robots at once](#several-robots-at-once) |
| `ready_timeout_s` | A positive number | `240` | How long a start waits for NAOqi to be ready before failing |
| `packages_volume` | `null`, or a Docker volume's name | `null`: the robot's usual volume, `naoqi-sim_packages-<version>` | The Docker volume where the robot's installed packages are kept. Another name gives the robot that volume, kept apart from its usual one; a new volume starts with the robot's own packages only: to try something on a robot with nothing of yours installed, or to keep two sets of apps. One volume per NAOqi version: packages are version-specific. Delete it with `docker volume rm` to start afresh |

## `robot`: which robot

| Field | Values | Default | |
|---|---|---|---|
| `type` | `"nao"`, `"pepper"` | The NAOqi version's robot: a Pepper on 2.5, a NAO on the others | The robot's type |
| `version` | A NAO's `"v4"`, `"v5"`, `"v6"`; a Pepper's `"1.8"` | `"v5"` on NAOqi 2.1, `"1.8"` on 2.5, `"v6"` on 2.8 | The robot's version |
| `color` | A colour that robot came in: V4 `"orange"`, `"light-blue"`; V5 `"red"`, `"blue"`, `"orange"`; V6 `"grey"`; Pepper `"white"` | The robot's first: `"orange"`, `"red"`, `"grey"`, `"white"` | The colour of its shell, which the window paints it in |
| `name` | 1 to 63 letters, digits or hyphens | `"nao"` | The robot's name, as its owner gives it: what it answers to and says it is called in its dialog |

Each NAOqi version runs the robots that really ran it: 2.1 a NAO V5 or V4, 2.5 a Pepper, 2.8 a NAO V6. Any other pair is refused. A Pepper is `1.8`, the name people call it by (a real one is labelled 1.8a, and says body `1.7.1`, head `1.1.1`, as the sim does). The robot chosen is the model NAOqi loads, and what its `RobotConfig/Body/Type` and `RobotConfig/Body/Version` keys say, as on a robot. On NAOqi 2.1, a V4 and a V5 have the same joints, limits and cameras; NAOqi reports another version and slightly different masses. The window draws the same NAO for all three, and a Pepper for a Pepper. The colour is published as a NAO publishes its own, in `RobotConfig/Body/Color` and `RobotConfig/Head/Color` (`RedP185C` for red), and changes nothing else.

## `setup`: how the robot is set up

| Field | Values | Default | |
|---|---|---|---|
| `available_languages` | A list of language names | `["English", "French"]` | The languages installed on the robot, for its voice, its recognition and its dialog: what `getAvailableLanguages` answers |
| `language` | One of them | `"English"` | The robot's language when it is ready |
| `posture` | `"crouch"`, `"stand"`, `"sit"` | `"crouch"` | Its posture when it is ready. A Pepper does not sit: `"sit"` is refused on 2.5 |
| `stiffness_on` | `true`, `false` | `false` | Its motors on, as after `wakeUp()`, or off, as after `rest()` |
| `life_on` | `true`, `false` | `false` | Autonomous Life running, or off |
| `engagement_zones` | A block, below | A NAO's | The zones `ALEngagementZones` sorts people into |

- **The languages**: English, French, German, Dutch, Swedish, Spanish, Brazilian, Czech, Italian, Polish, Portuguese, Russian, Turkish. English and French are in the images; another one is downloaded the first time a robot starts with it, so that start takes longer.
- **Only states a NAO can be in**: standing needs the stiffness on; Autonomous Life needs the stiffness on and a posture of `"stand"` or `"sit"`, since Life stands the robot up.
- A NAO whose Life starts at boot is `{"posture": "stand", "stiffness_on": true, "life_on": true}`.

### `setup.engagement_zones`: the robot's zones

`ALEngagementZones` sorts the people the robot sees into three zones: 1, near and in front; 2, farther or on the side; 3, far. Autonomous Life uses these zones to decide when someone is close enough to talk to. The block sets the zones when the robot is ready, before Life starts:

| Field | Values | Default | |
|---|---|---|---|
| `first_limit_distance` | Meters, 0 or more, under the second | `1.5` | The edge of zone 1 |
| `second_limit_distance` | Meters, over the first | `2.5` | The edge of zone 2 |
| `limit_angle` | Degrees, 0 to 180 | `90` | How far from the robot's axis a person still counts as in front |

- **The same as calling the setters.** naoqi-sim calls `setFirstLimitDistance`, `setSecondLimitDistance` and `setLimitAngle` for you at boot, so `getFirstLimitDistance` and the others answer your values. A real NAO has no such setting: it starts with the defaults, and a program sets the zones after boot. A program written for a real NAO should still set the zones itself.
- A value a NAO would refuse is refused when the file loads, for example `setup.engagement_zones.limit_angle: the limit angle must be between 0 and 180 degrees, got 200.0`.
- A robot that talks to people only when they are within a meter is `{"first_limit_distance": 1.0, "second_limit_distance": 2.0}`.

## `audio_output`: the robot's loudspeakers

| Field | Values | Default | |
|---|---|---|---|
| `mode` | `"play"`, `"silent"`, `"record"` | `"play"` | On your loudspeaker, nowhere, or into a WAV file |
| `record` | A file path | `null` | The WAV file, required by `"record"`; relative to the config file |
| `latency` | `"auto"`, `"low"`, `"high"`, or seconds | `"auto"` | The output device's buffer in `"play"` mode. Leave it unless the robot's voice crackles (naoqi-sim then logs that the device ran dry): try `"high"`, or a number such as `0.05` |

## `audio_input`: the robot's microphones

| Field | Values | Default | |
|---|---|---|---|
| `source` | `"none"`, `"mic"`, `"fake"` | `"none"` | Nothing, your default microphone, or silence plus the sounds a Python program plays ([guides/python.md](../guides/python.md)) |
| `mono` | `"duplicate"`, `"silence"` | `"duplicate"` | A one-channel source on all four of the robot's microphones, or on the front one with the others silent |

With `"none"`, a module that subscribes to the microphones receives nothing, and the robot recognises no speech.

## `video_input`: the robot's cameras

One block per head camera, `top` and `bottom`:

| Field | Values | Default | |
|---|---|---|---|
| `source` | `"none"`, `"render"`, `"webcam"` | `"none"` | Not fed, the 3D scene as that camera sees it, or a webcam |
| `fps` | 1 to 30 | `15` | Frames per second given to that camera |
| `device` | 0 or more | `0` | Which webcam, for `"webcam"` |
| `width`, `height` | 1 to 8192 | `1280`, `720` | The size asked of the webcam, for `"webcam"`. naoqi-sim fits any size into the robot's 640×480, so this is for the other programs: on macOS, every program reading a webcam shares one size, and the last to open it sets it. If another program reads the same webcam, give its size here and naoqi-sim leaves its picture alone. A webcam without that size gives another, which naoqi-sim logs. Both cameras on one webcam ask for the same size |

`"render"` needs the `viewer` extra, with or without a window; `"webcam"` needs the `webcam` extra. A webcam does not turn with the robot's head ([cli.md](cli.md#run)).

## `viewer`: the 3D scene and its window

| Field | Values | Default | |
|---|---|---|---|
| `headless` | `true`, `false` | `true` | No window, or the window |
| `scene` | A scene name, or the path of a MuJoCo `.xml` file | `"empty"` | What surrounds the robot: `"empty"`, `"table"`, or a scene of yours, relative to the config file |
| `variant` | `"auto"`, `"placeholder"`, `"aldebaran"` | `"auto"` | How the robot is drawn: with Aldebaran's meshes when installed, with simple shapes, or with the meshes or fail |
| `cameras_display` | `true`, `false` | `false` | The robot's two camera images in the window |
| `people_display` | `true`, `false` | `false` | The people the robot perceives, as markers in the window |

The window, or a camera on `"render"`, needs the `viewer` extra. The two displays need the window.

## `perception` and `speech_recognition`: the engines

| Field | Values | Default | |
|---|---|---|---|
| `perception.enabled` | `true`, `false` | `true` | Face detection. Off, the robot's vision modules still answer and find nobody |
| `speech_recognition.enabled` | `true`, `false` | `true` | Speech recognition. Off, `ALSpeechRecognition` still answers and hears nothing |

Turning one off spares its container on a machine that does not use it.

## `controls`: the controls page

| Field | Values | Default | |
|---|---|---|---|
| `enabled` | `true`, `false` | `false` | Serves the page on `127.0.0.1` |
| `port` | 1 to 65535, or `null` | `null`: 5 above `naoqi.port`, so `9564` | Its port |
| `open` | `true`, `false` | `false` | Opens it in your browser once the robot is ready |

## `tablet`: a Pepper's tablet

| Field | Values | Default | |
|---|---|---|---|
| `enabled` | `true`, `false` | `true` on a Pepper, `false` on a NAO | The robot's tablet: refused on a NAO, which has none. `false` on a Pepper is its tablet unplugged |
| `port` | 1 to 65535, or `null` | `null`: 6 above `naoqi.port`, so `9565` | The viewer's port, on `127.0.0.1` |
| `open` | `true`, `false` | `false` | Opens the viewer in your browser once the robot is ready |
| `share` | `true`, `false` | `false` | Also puts the viewer on your network, for another computer or a touch tablet, with a password-like token in its address |
| `window` | `true`, `false` | `true` | Shows the tablet's screen on the robot in the sim window. `false` leaves the robot's tablet blank there, which saves the tablet some work; the tablet itself and its viewer are unchanged |

The tablet runs whether or not anyone watches it: applications show their pages on it and wait on them as on a Pepper. Its viewer, the tablet's screen in your browser, is at `http://127.0.0.1:9565/`, and any number of browsers can show it at once. Each one shows the same screen, and any of them can touch it. The controls page links to it. With `share`, `naoqi-sim run` also prints the viewer's address on your network, `http://<your address>:9565/?token=…`: open it on the other device. The token changes each run, and without it the viewer refuses everything. Only share it on a network you trust. A Pepper's web server is on `127.0.0.1:9566` with or without the tablet: an installed package's page is at `http://127.0.0.1:9566/apps/<package>/`.

## Several robots at once

Each robot takes a block of ports on `127.0.0.1`, all following `naoqi.port`. Two robots run together when their `naoqi.port` differ by at least 10:

| Port | Default robot | A robot on `"port": 9659` |
|---|---|---|
| NAOqi | 9559 | 9659 |
| The robot's loudspeakers | 9562 | 9662 |
| The robot's microphones | 9563 | 9663 |
| The controls page | 9564 | 9664 |
| A Pepper's tablet viewer | 9565 | 9665 |
| A Pepper's web server | 9566 | 9666 |
| The tablet's DevTools | 9567 | 9667 |

- `controls.port` and `tablet.port` left `null` follow `naoqi.port`; set, they keep their value. Keep them `null` in a file you copy for a second robot, so that changing `naoqi.port` is enough.
- Each robot has its own containers, its own speech and recognition engines and its own installed packages. The voices and models downloaded for other languages are shared.
- Only one robot at a time has a Pepper's tablet. Run a second Pepper with `"tablet": { "enabled": false }` (`--no-tablet`).
- On NAOqi 2.1, Choregraphe's Play uses a port of its own, 15000, which only the robot on 9559 has. Every other qi call works on the other robots.
- On the command line it is `--port`: `naoqi-sim run --naoqi 2.8 --port 9659`.

## On NAOqi 2.5

`{"naoqi": {"version": "2.5"}}` is a Pepper: `robot` is filled in as `{"type": "pepper", "version": "1.8", "color": "white"}`. [examples/configs/2.5.json](../../examples/configs/2.5.json) is the whole file.

The window and the `"render"` cameras show the Pepper, with its meshes once `naoqi-sim fetch-meshes` installed them ([versions-and-robots.md](versions-and-robots.md) has what works on each version).

`setup.posture` takes `"crouch"` or `"stand"`: `"sit"` is refused, since a Pepper has no such posture. The `tablet` block is on (above). Every other field works as on a NAO.

## In another program's config

A naoqi-sim config pastes unchanged as one block of a larger JSON config; the program hands that block to `NaoqiSimConfig.from_dict`. The design, with the reasons behind each default, is in [specs/runtime/config.md](../../specs/runtime/config.md).
