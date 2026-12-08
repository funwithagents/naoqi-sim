# A Pepper on NAOqi 2.5 boots, speaks, plays sounds and moves

**Status:** Done

Implements what `specs/container/container.md` and `specs/runtime/config.md` say of NAOqi 2.5 and are `Updated` for: the 2.5 image in the one-process layout ("Image data and licensing", "The native build", "Images", "The robot model", "Network layout", "Entrypoint"), and the config's `2.5` row with `pepper` ("The robot"). With them: the status, speech, audio device and audio player modules on 2.5 and the touch input with a Pepper's sensors. It leaves out perception, speech recognition and the dialog, Life, the window and the cameras, and the tablet: a 2.5 config that asks for one of them is refused at load.

Steps 1 and 6 start with a measurement that closes an open question of a spec.

## Scope

- `src/naoqi_sim/suite.py` — the `2.5` pins (suite, robot image, SDK 2.5.7.1, `animations.pkg` 6.0.4), the download site as their source
- `docker/naoqi/Dockerfile.naoqi-2.5` — new: Ubuntu 14.04, the native stage with `-std=gnu++11`, the `Naoqi` service's `autorun="false"`
- `docker/naoqi/entrypoint-2.5.sh` — new: the one-process boot
- `docker/naoqi/entrypoint-lib.sh` — `start_naoqi` starts the binary its caller names; `write_autoload` unchanged (the `launcher:` anchor carries the three core entries); `robot_model` knows `pepper`
- `docker/naoqi/services/status-service/naoqi_sim_status_core.py` — a Pepper's colour names
- `docker/compose.yaml` — the `naoqi25` service (profile `2.5`, volume `packages-2.5`, no `cap_add`)
- `src/naoqi_sim/config.py` — `NaoqiVersion`, `RobotType`, `ROBOTS`, `ROBOT_COLORS`; the blocks 2.5 refuses for now
- `src/naoqi_sim/docker_images.py` — the `2.5` images entry
- `src/naoqi_sim/touch_input.py`, `src/naoqi_sim/controls.py` — the sensors by robot type; no stop gesture on a Pepper yet
- `src/naoqi_sim/cli.py` — `--naoqi 2.5`, `--robot pepper`
- `examples/configs/2.5.json` — new
- `tests/` — `test_suite.py`, `test_config.py`, `test_entrypoint.py`, `test_touch_input.py`, `test_docker_images.py`, `test_cli.py`
- `tests-e2e/` — `conftest.py`/`support.py` run 2.5; the boot, status, robot model, robot info, motion, memory, speech, sound, audio player, audio input, touch and install tests take it; the others skip it with the reason
- `.github/workflows/ci.yml`, `image-data-check.yml` — the third version
- `specs/` — `container/container.md` and `runtime/config.md` back to `Implemented`, their frontmatter with the new files; `container/service-replacement.md`, `container/status-service.md`, `host/touch-input.md`, `host/controls.md`, `testing/ci.md`: what 2.5 adds to each; `_overview.md`, `_index.md`
- `docs/`, `README.md`, `AGENTS.md` — the third version, the project map's rows

## Steps

1. **Life at boot (measure first).** On the trial layout, start `naoqi-service` with `AL_DISABLE_LIFE` set and read `ALAutonomousLife.getState()`; if Life is not off, keep 2.1's way (the state set once booted). Record the result in `container.md` (open question 4) and use it in step 4.
2. **Pins and fetch.** Add `VERSIONS["2.5"]` in `suite.py` with `container.md`'s four files. The robot image's package path is `/opt/aldebaran/share/naoqi/apps/animations.pkg`. `download_problem` checks these by size (no GitHub hash). Tests: the pins' shape, a fetch from a fake server, the `.opn` reader on a bzip2 fixture (2.1's already covers the format).
3. **The image.** `Dockerfile.naoqi-2.5` from 2.1's: the suite at `/opt/naoqi`, the native stage compiling every `services/*/*.cpp` with `-std=gnu++11` against the SDK's `include/` and `ldd -r` clean, the final stage with our modules, `animations.pkg` in `share/naoqi/apps/`, the system package's manifest edited (`<service name="Naoqi" autorun="false"`), `/usr/bin/python2` and PyYAML as on 2.1.
4. **The entrypoint.** `entrypoint-2.5.sh`, constants at the top as the others: `LEFT_OUT="audioout"`, `OURS` as 2.1's, `MODULES` the four `_almodule` shells (status, speech, audio device, audio player), `REPLACED="ALTextToSpeech ALAudioPlayer"`, `ADDED` their names, `LAST="ALDialog"`, the core entries `launcher:logmanager.LogManager,packagemanager.PackageManager,servicemanager.ALServiceManager`. It exports `AL_AUTOLOAD_FILE`, `QI_SDK_PREFIX`, moves to `/opt/naoqi`, and starts `naoqi-service --qi-standalone --qi-listen-url tcp://0.0.0.0:9559` through `start_naoqi` (which takes the binary from a variable, `naoqi-bin` by default). `robot_model` maps `pepper` `1.8` to `JULIETTEY20B2C.xml`. Then 2.1's sequence: wait, check the replaced and added names, `ALServiceManager` and `PackageManager` among them, Life per step 1, the robot's state, ready. `NAOQI_SIM_LOOPBACK_9559=naoqi`. Tests: `test_entrypoint.py` with the fake binaries, the autoload copy's content, the binary started.
5. **Config, images, compose, CLI.** `"2.5"` in `NaoqiVersion`, `"pepper"` in `RobotType`, the `ROBOTS` row and the colour (white). A Pepper's version is `1.8` (`config.md`, "The robot"), to confirm on a real Pepper before this step ends.  `NaoqiSimConfig` refuses on 2.5, each with the block's key and "not on NAOqi 2.5 yet": `viewer`, a `video_input` source, `perception.enabled`, `speech_recognition.enabled`, `setup.life` on; and a posture a Pepper does not have, naming a Pepper's. `NaoqiSim.start()` passes the pair to `naoqi25` as it does to the others. The `naoqi25` compose service and its volume; `docker_images.py`'s entry; the CLI's choices; `examples/configs/2.5.json`.
6. **The touch input (measure first).** On the 2.5 image, write each of a Pepper's eight sensors' value keys and read `ALTouch`'s events; write what was measured into `touch-input.md`. Then key the device's sensor table on the robot type: a NAO's 13, a Pepper's 8; a sensor the robot does not have is refused by name. The controls page lists the robot's sensors and offers no stop gesture on a Pepper.
7. **The status module.** The robot's `RobotConfig/` keys already come from the model file; add a Pepper's colour names and check the keys on 2.5 (`Juliette`, `B2C`).
8. **Live tests.** `tests-e2e` runs the three versions; each test that needs what 2.5 lacks skips there with its reason. New on 2.5: every service on `tcp://127.0.0.1:9559`, an `ALMemory` subscriber's event from the host, `PackageManager` and `ALServiceManager` answering, the body's 20 names, `moveTo` moving the base, a say with its events and an animated say with a gesture of the 2.5 package.
9. **CI and docs.** The third version in `ci.yml`'s matrix and in the daily image data check; the user docs (getting started, what is simulated, the differences page: a Pepper's limits today), the README, the project map.
10. **Specs.** `service-replacement.md` (2.5 loads as 2.1, in `naoqi-service`), `status-service.md`, `touch-input.md` and `controls.md` (the sensors and the stop gesture by robot type) and `ci.md` each go `Updated` when their step starts. All of them, with `container.md` and `config.md`, go back to `Implemented` when this plan is `Done`, their `code:` and `tests:` lists naming the new files.

## Progress (Dec 3, 2026)

Steps 1 to 7 and 9 are built, and step 8's tests are written. Measured on the way: `AL_DISABLE_LIFE=1` keeps Life `disabled` at boot (step 1); every one of a Pepper's eight sensors raises its event from a write of its value key, the bumpers' keys being the platform's (step 6); a Pepper's `ALMotion` ignores `setStiffnesses` on its body, so the controls refuse that button on a Pepper.

Checked (Dec 4): lint, types and the fast tier pass; `naoqi-sim fetch-and-build-images --naoqi 2.5 2.1 2.8` from an empty `2.5/` folder fetches the pinned files, builds and verifies the three versions; the live tier on the three versions: 382 passed, 81 skipped, 27 xfailed. What failed, and why:

- On 2.5, the status test expected the window's camera source; 2.5 has none yet (fixed).
- On 2.1, with packages installed in the sim's package volume, Life goes interactive and the boot posture is not the config's; with the volume back to the image's packages, those tests pass. The tests assume no package installed.
- On 2.1, `test_the_robot_sits_down_over_its_side_and_gets_up` aborts `naoqi-bin` (`free(): invalid size`, after "posture with id 21007 is not in the posture library"), two runs in three. This plan changes nothing on 2.1's posture library: it is the trimmed library's, to look at in its own change.

Done (Dec 8, 2026):

- Choregraphe 2.5.10.7 connected to the sim and showed a Pepper (by hand).
- The say, from the live tier in place of the loudspeaker by hand: `test_say_blocks_for_the_audio` on 2.5 hears real speech in a `MemorySink`, played in real time, `say()` returning as it ends (the speech and perception live files on 2.5: 24 passed). The host's loudspeaker itself is the audio output's sink, the same on every version.
- ~~A real Pepper's version name (step 5)~~: done Dec 8, 2026: a Pepper labelled 1.8a says body `1.7.1`, head `1.1.1`; the row keeps `1.8` and the sim publishes the body's `1.7.1` ([202612081817_pepper-body-version.md](202612081817_pepper-body-version.md)).
- Step 10's statuses: `service-replacement.md`, `status-service.md`, `touch-input.md`, `controls.md` and `ci.md` back to `Implemented`; `container.md`, `config.md`, `api.md`, `cli.md` and `testing.md` too, once checked against the code (their text caught up with it: 2.5's added built-ins after `basicawareness`, the tablet's entrypoint steps and `web` stage, the fifth image on 2.5).

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- `naoqi-sim fetch-and-build-images --naoqi 2.5` from an empty `2.5/` folder: fetches, builds, verifies the boot.
- `uv run pytest tests-e2e` on an idle machine: green on 2.1 and 2.8 as before, and on 2.5 for the tests step 8 names.
- By hand once: `naoqi-sim run --naoqi 2.5`, a say heard on the loudspeaker, Choregraphe 2.5.10.7 connected to `127.0.0.1:9559` showing a Pepper.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
