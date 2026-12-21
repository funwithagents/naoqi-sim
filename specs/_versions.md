# naoqi-sim — The NAOqi versions

What is particular to each NAOqi version naoqi-sim runs, in one place: how its image is laid out, the specs that govern it, and what is not built on it yet. It is an index: the measurements and the reasons stay in the concept specs this page links to. Like [_overview.md](_overview.md), it carries no status. The user's view of the same facts is [docs/reference/versions-and-robots.md](../docs/reference/versions-and-robots.md).

`tests/test_versions_matrix.py` checks this page's spec lists against the specs' frontmatter, and the user matrix against `config.py`.

## The versions

| | 2.1.4.13 | 2.5.10.7 | 2.8.7.4 |
| --- | --- | --- | --- |
| Robots (`ROBOTS`, [config.md](runtime/config.md), "The robot") | NAO V5 (default), NAO V4 | Pepper 1.8 | NAO V6 |
| Image | Ubuntu 14.04, boot about 5 s | Ubuntu 14.04, boot about 6 s | Ubuntu 16.04, boot about 15 s |
| Recipe | `Dockerfile.naoqi-2.1`, `entrypoint-2.1.sh` | `Dockerfile.naoqi-2.5`, `entrypoint-2.5.sh` | `Dockerfile.naoqi-2.8`, `entrypoint-2.8.sh` |
| Public port ([container.md](container/container.md), "Network layout") | `naoqi-bin` broker on 9559 | `naoqi-service` alone, as the service directory, on 9559 | the suite's gateway on 9559, `naoqi-bin` on loopback 9558 |
| Our modules' object model ([service-replacement.md](container/service-replacement.md), "Object model per version") | `naoqi.ALModule` shells (`_almodule`) on the broker | as 2.1, in `naoqi-service`; `ALSystem`, `_ALBrightnessStatistics` and `_UserIdentification` as qi services on NAOqi's own session | `qi.Session` services (`_qiservice`), `@qi.multiThreaded()` |
| Replacing a built-in | its autoload entry left out, ours loaded in its place | as 2.1 | the same, in `naoqi-service`'s autoload |
| Built-ins added back ([naoqi-fidelity.md](container/naoqi-fidelity.md), [autonomous-life.md](container/autonomous-life.md)) | expressiveness, basic awareness, blinking, autonomous moves | expressiveness, blinking, autonomous moves | none needed (package services) |
| Life at boot ([autonomous-life.md](container/autonomous-life.md), "The state at boot") | the suite boots it `disabled`; `_setStateChangeEnabled(True)` lets a client's `setState` through | `AL_DISABLE_LIFE=1` keeps it `disabled` | a module of ours sets a NAO's Life-at-boot switch off; a NAO's Life configuration from the robot image |
| Speech recognition ([speech-recognition.md](services/speech-recognition.md)) | 2.1's method table, the dialog's grammar | 2.8's method table on 2.1's object model; its own bips and LEDs, as 2.1 | 2.8's, with `_AsrCompiler1` |
| Gesture that stops an activity ([controls.md](host/controls.md), "The gesture") | three head sensors, 3 s | top camera covered, front sensor, as 2.8 | top camera covered, front sensor ([brightness-statistics.md](services/brightness-statistics.md)) |
| Posture library ([posture-library.md](services/posture-library.md)) | trimmed: no lying entries | the suite's: a Pepper's five entries are upright | trimmed: no lying entries |
| Robot packages in the image ([container.md](container/container.md)) | `animations` | `animations`, a Pepper's `altactilegesture` and `signs-and-feedback` | `animations`, `altactilegesture`, `signs-and-feedback` |
| Window and rendered cameras ([viewer.md](host/viewer.md)) | a NAO | a Pepper | a NAO |
| Web server ([tablet.md](services/tablet.md), "The robot's web server") | none | nginx with the robot's locations and the robot's QiMessaging bridge, on 9566 | none |
| Tablet ([tablet.md](services/tablet.md)) | none | `ALTabletService` (a C++ front over a Python core) and `_ALAutonomousTablet`, the screen a `tablet` container on the robot's link; on by default | none |

## The specs of each version's image

The specs whose frontmatter names the version's entrypoint or Dockerfile: they govern what runs in that image. A spec that governs a version's behaviour lists that version's entrypoint (or its Dockerfile) in its `code:`; the test holds these lists to it.

<!-- versions-specs:2.1 -->
- **2.1**: [autonomous-life.md](container/autonomous-life.md), [container.md](container/container.md), [naoqi-fidelity.md](container/naoqi-fidelity.md), [service-replacement.md](container/service-replacement.md), [status-service.md](container/status-service.md), [audio-device.md](services/audio-device.md), [audio-player.md](services/audio-player.md), [engagement-zones.md](services/engagement-zones.md), [face-detection.md](services/face-detection.md), [launchpad-people.md](services/launchpad-people.md), [people-perception.md](services/people-perception.md), [perception-stubs.md](services/perception-stubs.md), [posture-library.md](services/posture-library.md), [speech-recognition.md](services/speech-recognition.md), [speech.md](services/speech.md), [system.md](services/system.md)
<!-- versions-specs:2.5 -->
- **2.5**: [autonomous-life.md](container/autonomous-life.md), [container.md](container/container.md), [service-replacement.md](container/service-replacement.md), [status-service.md](container/status-service.md), [audio-device.md](services/audio-device.md), [audio-player.md](services/audio-player.md), [brightness-statistics.md](services/brightness-statistics.md), [engagement-zones.md](services/engagement-zones.md), [face-detection.md](services/face-detection.md), [launchpad-people.md](services/launchpad-people.md), [people-perception.md](services/people-perception.md), [perception-stubs.md](services/perception-stubs.md), [speech-recognition.md](services/speech-recognition.md), [speech.md](services/speech.md), [system.md](services/system.md), [tablet.md](services/tablet.md)
<!-- versions-specs:2.8 -->
- **2.8**: [autonomous-life.md](container/autonomous-life.md), [container.md](container/container.md), [naoqi-fidelity.md](container/naoqi-fidelity.md), [service-replacement.md](container/service-replacement.md), [status-service.md](container/status-service.md), [audio-device.md](services/audio-device.md), [audio-player.md](services/audio-player.md), [brightness-statistics.md](services/brightness-statistics.md), [engagement-zones.md](services/engagement-zones.md), [face-detection.md](services/face-detection.md), [launchpad-people.md](services/launchpad-people.md), [people-perception.md](services/people-perception.md), [perception-stubs.md](services/perception-stubs.md), [posture-library.md](services/posture-library.md), [speech-recognition.md](services/speech-recognition.md), [speech.md](services/speech.md), [system.md](services/system.md)

On the host, what differs by version or robot is keyed on the config: the robots and what a version refuses ([config.md](runtime/config.md), "The robot"), the sensors ([touch-input.md](host/touch-input.md)), the cameras ([video-input.md](host/video-input.md)), the gesture ([controls.md](host/controls.md)), the CLI's options ([cli.md](runtime/cli.md)), the live tier's skips ([testing.md](testing/testing.md), "Per version").

## Not built yet

Each gap with the open question that owns it; the question stays in its spec.

- **2.1**
  - A NAO's web server (applications' pages, `QiSession` in a page): not designed; [tablet.md](services/tablet.md) builds a Pepper's.
  - Services of robot packages reached from the host on Docker Desktop ([container.md](container/container.md), open question 3).
- **2.5**
  - A real Pepper's main dialog, a store package, not public: on the sim an activity the user installs takes Life to `interactive` ([autonomous-life.md](container/autonomous-life.md), open question 9); the dialog running without an activity (open question 10).
  - A Pepper's other robot packages, `boot-config` and `sleep-reactions` ([container.md](container/container.md), open question 5), and the built-ins it autoloads after the dialog; the tablet's later steps: the dialog's and awareness's calls, the video's sound, the tablet in the sim window ([tablet.md](services/tablet.md), "Steps" and open questions).
  - A real Pepper's base version, cameras' keys and colour keys, not read yet ([config.md](runtime/config.md), open question 2).
  - How the image compares with a real Pepper ([naoqi-fidelity.md](container/naoqi-fidelity.md) covers the NAO images only).
- **2.8**
  - A NAO's web server (applications' pages, `QiSession` in a page): not designed; [tablet.md](services/tablet.md) builds a Pepper's.
  - `Sit` answering `False` about one time in five ([posture-library.md](services/posture-library.md), "Known issue").
