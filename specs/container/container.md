---
code:
  - docker/naoqi/Dockerfile.naoqi-2.1
  - docker/naoqi/Dockerfile.naoqi-2.5
  - docker/naoqi/Dockerfile.naoqi-2.8
  - docker/compose.yaml
  - docker/naoqi/entrypoint-2.1.sh
  - docker/naoqi/entrypoint-2.5.sh
  - docker/naoqi/entrypoint-2.8.sh
  - docker/naoqi/entrypoint-lib.sh
  - docker/naoqi/healthcheck.sh
  - docker/naoqi/Dockerfile.naoqi-2.1.dockerignore
  - docker/naoqi/Dockerfile.naoqi-2.5.dockerignore
  - docker/naoqi/Dockerfile.naoqi-2.8.dockerignore
  - src/naoqi_sim/suite.py
  - src/naoqi_sim/docker_images.py
  - docker/naoqi/services/audio-device/naoqi_sim_audio_device_relay.cpp
  - docker/naoqi/services/speech/naoqi_sim_speech_front.cpp
  - docker/naoqi/services/audio-player/naoqi_sim_audio_player_front.cpp
  - docker/naoqi/services/naoqi_sim_front_core.h
  - docker/naoqi/services/service-replacement/naoqi_sim_loader.cpp
tests:
  - tests/test_suite.py
  - tests/test_docker_images.py
  - tests-e2e/test_docker_images_live.py
  - tests-e2e/test_speech_live.py
  - tests/test_suite.py
  - tests/test_entrypoint.py
  - tests-e2e/test_packages_live.py
  - tests-e2e/test_status_live.py
  - tests-e2e/test_modules_live.py
  - tests-e2e/test_robot_software_live.py
---

# NAOqi container

**Status:** Implemented

## Purpose

The container gives the desktop `naoqi-bin` from the user's Choregraphe suite the old Linux it expects, on every platform, and exposes it on one port as a real robot would: `127.0.0.1:9559`. It is the only way naoqi-sim runs NAOqi (there is no native mode). How built-in services are replaced inside it is in [service-replacement.md](service-replacement.md); this spec covers the image, the network layout, boot and the entrypoint's configuration interface. How each image compares with a NAO of the same version, module by module and difference by difference, is in [naoqi-fidelity.md](naoqi-fidelity.md).

## Decided

### Image data and licensing

Each image is built from two Aldebaran files per version (2.1.4.13, 2.5.10.7, 2.8.7.4), kept in the image data folder's `<version>/` (`docker/image-data/` in a checkout, gitignored; the user data directory for an installed naoqi-sim; [api.md](../runtime/api.md), "Files on disk"): the Choregraphe suite and the robot's `animations` package. The image is built locally, tagged locally (`naoqi-sim/naoqi:<version>`) and never pushed: it contains Aldebaran's software.

| Version | Suite (from the repository's `Choregraphe/Linux/Binaries` or root) | Robot image the package comes from | `animations.pkg` |
| --- | --- | --- | --- |
| 2.1.4.13 (NAO V4/V5) | [aldebaran/NAO-V5-ressources](https://github.com/aldebaran/NAO-V5-ressources), `choregraphe-suite-2.1.4.13-linux64.tar.gz` (431 MB), SHA-256 `bad0212956e2223f36736cff33bdc1e008311b8bf9efd81a52dcf05895c8abce` | Same repository, `NAOqi 2.1.4.13/NAOqi Images/opennao-atom-system-image-2.1.4.13_2015-08-27.opn` (377 MB), SHA-256 `5d18427ba6f5199d30cf29941b20ad5fa6a06b8f64a29126953cdfa33dbb9a24`; package at `/usr/share/naoqi/apps/animations.pkg` | version 5.0.9, SHA-256 `a1d46221f5f28b91c8e7564ade4532f390e5911f14210787b3352a84c2b507e1` |
| 2.8.7.4 (NAO V6) | [aldebaran/nao6-binaries](https://github.com/aldebaran/nao6-binaries), branch `master`, `choregraphe-suite-2.8.7.4-linux64.tar.gz` (1.33 GB), SHA-256 `edf95da2ae8ec7573e3a590b6db47a472f9d2733280a4a597841fbf0c1e6c63c` | Same repository, `nao-x86-2.8.7.4_20210820_094013.opn` (732 MB), SHA-256 `d82e5dd221712555f20c430f3ebcbe46825d5179f1bc0e2594629489855e24a4`; package at `/opt/aldebaran/share/naoqi/apps/animations.pkg` | version 7.0.3, SHA-256 `8866ddf4bb45eab79068cfe5746c66f3b8f507356fd93affed204bc834002f2c` |
| 2.5.10.7 (Pepper) | Aldebaran's download site, `https://community-static.aldebaran.com/resources/2.5.10/Choregraphe/`, `choregraphe-suite-2.5.10.7-linux64.tar.gz` (347 MB), SHA-256 `ebbd8c080ff3aad8458b3933e0046bcfba743385cb27e52c09623bb4a295414a` | Same site, `https://community-static.aldebaran.com/resources/2.5.10/Image%20System/pepper-x86-2.5.10.7_2018-04-23.opn` (578 MB), SHA-256 `66aa412e68a8cbd9c4cba1be72df4b11f8761da2df28aa950dd26a170536a32c`; package at `/opt/aldebaran/share/naoqi/apps/animations.pkg` | version 6.0.4, SHA-256 `30ed438cbe15c0637f40569f95357baab009ac555706da0a8246cd5179bd6e1f` |

- All files are Git LFS: they are downloaded from `media.githubusercontent.com/media/aldebaran/<repo>/<branch>/<path>` (the raw URL returns a pointer). The pins (URL, file name, SHA-256, size, path inside the image) live in `src/naoqi_sim/suite.py`.
- **2.5's files are plain downloads from Aldebaran's download site**; no repository holds them. 2.5.10.7 is the last public NAOqi 2.5, a Pepper's (NAOqi 2.9 is Android's, with no desktop NAOqi: out of scope). Its robot image reads as a NAO's: the same `.opn` layout, bzip2. Its `animations` package is behaviours and sounds only, as the NAOs', with 208 `Stand/Gestures` behaviours; it installs at boot as a system package and an animated say runs its gestures (measured Dec 3, 2026). The image also has a Pepper's own packages (`altactilegesture` 1.0.0, `signs-and-feedback` 0.1.6, `boot-config`, `sleep-reactions`, `animation-mode`, the tablet's): 2.5 takes the first two, as 2.8 takes a NAO 6's (below); the others are open question 5. 2.5 takes plain files of the robot image instead: its web server's QiMessaging bridge and JavaScript SDK, and a Pepper's Life configuration, each pinned by SHA-256 ([tablet.md](../services/tablet.md), "The robot's web server").
- Nothing says Aldebaran keeps these files online: CI asks every day whether each URL still serves its file, by its size and, on GitHub, its hash ([ci.md](../testing/ci.md), "The daily image data check").
- Use the Binaries tarball, not the 2.1 `.run` setup: it is a static self-extractor that crashes under Rosetta (`bss_size overflow`).
- Neither suite has the `animations` package (the `animations/Stand/Gestures/*` behaviours that `ALAnimatedSpeech` runs): the robot image is its only public source. Both versions' packages are behaviours (`.xar`) and `.ogg` only, no native code, with the same 224 `Stand/Gestures` behaviours. The robot images have no sound set: that stays the user's to install (see "Package store").
- **2.5 and 2.8 also take two of the robot's own services from the same image** (see "Robot packages in the image"), each a package of Python only, kept whole under a plain name (2.5's `altactilegesture` is the same file as 2.8's):

| File in `2.5/` or `2.8/` | Path in the robot image | Version | SHA-256 |
| --- | --- | --- | --- |
| `altactilegesture.pkg` (both) | `/opt/aldebaran/share/naoqi/apps/altactilegesture-1.0.0.pkg` | 1.0.0 | `e3fde7b3f27f5aca090e13036ca79f4a3a5ab2c0c7e84beb220136ef028e3b4a` |
| `signs-and-feedback.pkg` (2.5) | `/opt/aldebaran/share/naoqi/apps/signs-and-feedback-0.1.6.pkg` | 0.1.6 | `d6d2e6f90081c65c23f5fc315feb0ee3e0757309239043ef48d9664c25a8475c` |
| `signs-and-feedback.pkg` (2.8) | `/opt/aldebaran/share/naoqi/apps/signs-and-feedback-0.3.11-.pkg` | 0.3.11 | `e6c1bdf3d5363ee073f2251130d278b6d866a6213e05af86aefcf7d526213b48` |

  The 2.1 robot image has neither (`signs-and-feedback` asks for NAOqi 2.7).
- The download fetches Aldebaran's own public files to the user's machine, as the user would by hand; nothing is redistributed.

#### Build files: the C++ SDK

Our C++ NAOqi modules (the native relay, [service-replacement.md](service-replacement.md), "Binary arguments: the native relay", and the C++ fronts) are compiled in the image build against the version's own C++ SDK, kept in the same `<version>/` folder and fetched by the same step. It never reaches the final image: only the compiled modules do.

| Version | File | Source | SHA-256 | Used for |
| --- | --- | --- | --- | --- |
| 2.1 | `naoqi-sdk-2.1.4.13-linux64.tar.gz` (334 MB) | Aldebaran's public C++ SDK, `https://community-static.aldebaran.com/resources/2.1.4.13/sdk-c%2B%2B/` | `a1669524819088b7aac82e04450e2c5dce6ffdd11c968444db89b6831955683b` | The NAOqi module API (`alcommon`, `alvalue`, `alerror`), libqi (`qi`, `qitype`, `qimessaging`) and boost 1.55 headers: the same release as the suite |
| 2.8 | `naoqi-sdk-2.8.7.4-linux64.tar.gz` (1.3 GB) | Aldebaran's GitHub repository `aldebaran/nao6-doc-sdk` (Git LFS, `https://media.githubusercontent.com/media/aldebaran/nao6-doc-sdk/master/`) | `e42c8b95e6e3de349cf76100d006a9f5b48bd625f0236b0a0fe094fc29970967` | The NAOqi module API, libqi (`qi`, `ka`) and boost 1.64 headers: the same release as the suite |
| 2.5 | `naoqi-sdk-2.5.7.1-linux64.tar.gz` (353 MB) | Aldebaran's download site, `https://community-static.aldebaran.com/resources/2.5.10/NAOqi%20SDK/` | `9139f4c984d13ed6cac0e487ebc6da3fe356975896734a1e6971b38aed05178d` | The NAOqi module API, libqi and boost 1.59 headers: the last SDK published for 2.5, three releases behind the suite |

- The pins live in `src/naoqi_sim/suite.py` with the others, and follow the same rules (kept when the hash matches, `.part` and hash check, `FetchError`). 2.8's SDK comes from GitHub like its suite and robot image (`aldebaran/nao6-binaries`); 2.1's from Aldebaran's download site, since no repository holds it (`aldebaran/NAO-V5-ressources` has the suite and image only).
- Each SDK is its suite's own release, so the header code compiled into our modules (the `ALProxy` and `qi::AnyObject` call templates) matches the suite's libraries. Until Oct 12, 2026 the 2.8 build used the 2.8.5.10 SDK's module API headers with libqi `qi-framework-v1.8.7` (our fork) and boost 1.64 first on the include path: it linked and the relay worked, but those libqi headers differ from 2.8.7.4's in 57 files, and typed calls from C++ to Python services sent "Invalid" values that crashed `naoqi-service` (measured Oct 12, 2026, building the speech front).
- **2.5's SDK is not its suite's release, and is usable** (measured Dec 3, 2026): the libraries our modules link against (`qi`, `alcommon`, `alvalue`, `alerror`) export the same symbols in the 2.5.7.1 SDK and the 2.5.10.7 suite but for template instantiations and one added function; our five C++ sources compile against the SDK and link against the suite's libraries with no undefined symbol; loaded in the suite's NAOqi, typed calls from the fronts to their Python cores round-trip (a list of strings, a float parameter, a volume, a stopped say) and the process stays up. 2.8's fault with headers of another release does not show.
- Like the suite, the SDKs are Aldebaran's public files downloaded to the user's machine; nothing is redistributed, and an image that contains the relay is local, as every naoqi-sim image is.

#### Fetching the image data

The first step of `naoqi-sim fetch-and-build-images --naoqi VERSION [VERSION] [--image-data DIR]` ([api.md](../runtime/api.md), "Images"; the versions named, into the image data folder, `docker/image-data/` in a checkout, see api.md's "Files on disk"), which then builds and verifies the images. `suite.fetch` (`src/naoqi_sim/suite.py`) makes `<image-data>/<version>/` hold the pinned suite and `animations.pkg`.

- A file already there with the pinned hash is kept, so re-running is cheap: nothing is downloaded, and a file whose size and modification time match its entry in `<image-data>/hashes.json` (written after each verification) is not even hashed again. A missing or unreadable record only means hashing again.
- A file there with another hash (a Git LFS pointer, a partial copy) is an error and is left untouched; the user deletes it to fetch again.
- Every download goes to `<file>.part`, is hashed while it streams and takes its final name only if the hash matches; otherwise it is deleted and the step fails with a `FetchError` (the command exits 1).
- `animations.pkg`, when missing, is extracted from the version's robot image:
  1. The image (`.opn`) is used from `<image-data>/<version>/` if the user put it there with the pinned hash, otherwise downloaded there and deleted after the extraction (a user's own copy is kept).
  2. Layout of a `.opn`: a 4096-byte `ALDIMAGE` header, an installer shell script whose variables give `MAGIC_SIZE`, `SIZE_BASE`, `INSTALLER_SIZE` and `IMAGE_CMP_SIZE`, then the compressed ext3 root filesystem at byte `MAGIC_SIZE + INSTALLER_SIZE × SIZE_BASE`, `IMAGE_CMP_SIZE × SIZE_BASE` bytes long (bzip2 on 2.1, gzip on 2.8, told apart by their magic bytes). The host decompresses it in Python.
  3. No host tool reads ext3 on macOS, and naoqi-sim needs Docker anyway: the decompressed filesystem is streamed into `docker run -i --rm alpine:3.20`, which installs `e2fsprogs-extra`, stores it in the container and writes the package to stdout with `debugfs -R "cat <path>"`. The container is removed with its copy; nothing is mounted, no root is needed on the host.
  4. The package goes through the same `.part`, hash check and rename.
- **2.8 only: `autonomy.cfg`**, a NAO's Life configuration ([autonomous-life.md](autonomous-life.md), "2.8: a NAO's Life configuration"), when missing, is extracted the same way from the same robot image: the robot's `life` package (`/opt/aldebaran/share/naoqi/apps/life-0.0.13-agility-274-atom.pkg`, SHA-256 `5502364f8787498c9084205be6141f69c394dd58af7e89f4bbfe7b4b98977859`) is read by `debugfs`, hashed, and its `etc/naoqi/autonomy-nao-romeo.cfg` (SHA-256 `587dfce272003c01e21c045f6c143b52dcd9e5f56e0df32ed2c171fa2c9a5917`) taken out of it (a package is a zip archive) and written through the same `.part` and hash check.
- **2.5 and 2.8: `altactilegesture.pkg` and `signs-and-feedback.pkg`**, when missing, are extracted as `animations.pkg` is, each under its plain name.
- Whatever is missing, the robot image is downloaded once; only a missing file is extracted, one `debugfs` pass each. An image data folder filled by an earlier naoqi-sim lacks the two packages: the next `fetch-and-build-images` downloads the robot image again for them.
- Output is progress lines on stderr.

### Robot packages in the image

- The Dockerfile copies `animations.pkg` from the `image-data` build context (`COPY --from=image-data`) to `/opt/naoqi/share/naoqi/apps/animations.pkg`. At boot, NAOqi's `PackageManager` installs every `.pkg` in that directory as a *system* package, as a robot does with its factory packages (the 2.8 suite installs its own `core`, `dialog`, `expressivity`, `life` and `semantic` this way). Measured on both versions: `Successfully installed system package` in the log, `PackageManager.hasPackage("animations")` and `ALBehaviorManager.isBehaviorInstalled("animations/Stand/Gestures/Hey_1")` are true once the entrypoint is ready.
- **2.8**: the Dockerfile also copies `autonomy.cfg` to `/home/nao/.config/naoqi/autonomy.cfg`, owned by `nao`, where Life reads its configuration first.
- **2.8: the robot's `altactilegesture` and `signs-and-feedback`**, copied beside `animations.pkg`, so `PackageManager` installs them at boot as a NAO 6 has them, and `ALServiceManager` starts their services (`autorun`), unmodified:
  - `ALTactileGesture` (`/usr/bin/python2 lib/altactilegesture.py`) turns head touches into gestures ([touch-input.md](../host/touch-input.md), "Tactile gestures, 2.8").
  - `ALSignsAndFeedback` (`./python bin/signs_and_feedback`, a wrapper that runs `python`) is the robot's feedback: the listening bips and the eye and ear rotations, through `ALSpeechRecognition`'s hidden methods ([speech-recognition.md](../services/speech-recognition.md), "Bips and LEDs"), and the LED states Life asks for with `triggerBit` (`AllLedsReset` after an application, and others). It reads a NAO's configuration (`config_nao_signs_and_feedback.yaml`, chosen because `ALRobotModel.getRobotType()` is `Nao`).
  - Both are Python services written for the robot: what they need from the image is in "Robot software in the image". Measured Nov 27, 2026 on a 2.8 image with that: installed and started at boot, both reached from the host, `ALTactileGesture` answering a single tap, a double tap, the three sensors and a hold from the touch input on its `onGesture` signal and its event, `ALSignsAndFeedback.triggerBit("AllLedsReset")` in 0.14 s, and Life's own calls no longer failing ("Cannot find service 'ALSignsAndFeedback'" was logged by Life and `ALLeds` before).
  - `signs-and-feedback`'s manifest asks for Pepper (`robotRequirement JULIETTE`); `PackageManager` installs it on the NAO model all the same, as the robot image has it.
- **2.5: a Pepper's `altactilegesture` and `signs-and-feedback`** (0.1.6), the same way. `ALSignsAndFeedback` reads a Pepper's configuration and gives the LED states Life asks for and the dialog's signs at its start; 2.5's dialog asked for it ("Couldn't play SignsAndFeedback at dialog start") before. Measured Dec 5, 2026: both installed and started at boot, Life's `triggerBit("AllLedsReset")` and the dialog's `DialogStartBit` run.
- Copying the unzipped package into the package store does not work: `PackageManager` only knows the packages in its registry (`~/.local/share/PackageManager/pm.db`, SQLite, table `packages(uuid, path, installer)`).
- Once built, the image needs neither the suite nor the package. A rebuild (after changing the modules or the entrypoint) still needs both in the image data folder: Docker checks every file a `COPY` uses, even for a cached step. The same holds for the build files.

### Robot software in the image

A package written for a robot assumes the robot's system: its interpreter at a fixed path, its Python modules, its folders, NAOqi on `127.0.0.1:9559`. The image gives it those, so robot packages (the two above, the user's own) run unmodified:

| | On a robot | In the image |
| --- | --- | --- |
| `/usr/bin/python2` and `/usr/bin/python` (service lines name them: `altactilegesture`, a NAO 2.1's `daps` and `dialog_utilities`; `signs-and-feedback`'s wrapper runs `python`) | The system Python 2.7, with the qi bindings | Links to the suite's own interpreter, `/opt/naoqi/bin/python2.orig` (2.7.8, the one NAOqi embeds, which the bindings are built for). Not the suite's `bin/python2` script, which replaces the caller's `PYTHONPATH` and so loses a package's own `lib/`; not Ubuntu's `python2.7`, a second interpreter the bindings are not built for. `/opt/naoqi/lib` is registered with the linker (`/etc/ld.so.conf.d/zz-naoqi.conf`, read after the system's folders, so it only adds libraries) and the interpreter starts with an empty environment too. 2.1's bindings are in `/opt/naoqi/lib`, put on the interpreter's path by `naoqi.pth` in its `site-packages`; 2.8's are in that `site-packages` |
| PyYAML (`signs-and-feedback` reads its configuration with it) | 3.10 on a Pepper 2.5, 3.13 on a NAO 6 | The pure Python `yaml` package of the base's Ubuntu (`python-yaml`, 3.10 on 14.04, 3.11 on 16.04; MIT), copied into the suite interpreter's `site-packages` from the `native` stage: Ubuntu's interpreter and the C extension stay out of the image |
| The Python packages of the robot's system that robot packages import (their services exit at the first import of a missing one): numpy, `sqlite3` and dateutil (every version), Pillow with its old top-level names, `import Image` (2.5, 2.8), OpenCV's `cv2` (2.5) | In each robot image's system Python, among many others (requests, six, tornado, crypto, dbus, gstreamer, ROS...) | The base's Ubuntu's, copied from the `native` stage into the suite interpreter by `robot_python.sh`, with the libraries they link that the suite lacks (the suite's own OpenCV 2.4.9 serves `cv2` on 2.5): numpy 1.8.2, dateutil 1.5, Pillow 2.3 and OpenCV 2.4.8's module on 2.1 and 2.5 (Ubuntu 14.04); numpy 1.11, dateutil 2.4.2 (with six, which it needs) and Pillow 3.1.2 on 2.8 (Ubuntu 16.04); `_sqlite3` of Ubuntu's `python2.7` into the suite's `lib-dynload` (built for Ubuntu's 2.7.6 or 2.7.12, whose ABI, UCS4, the suite's 2.7.8 shares). The old names are one-line modules (`from PIL.Image import *`), as a robot's `pil_compat` gives them. Ubuntu's interpreter stays out. Chosen from what real robot packages import (Dec 9, 2026: about 250 packages for NAO 2.1, Pepper 2.5 and NAO 6 2.8, scanned for their imports, against each robot image's own list): a robot's other system packages are imported by none of them, or only by copies a package brings itself, and are left out until one is; numpy is on every version, robot packages importing it on two of the three robots. The versions are Ubuntu's nearest to the robot's. Each image grows by a few tens of MB. A package's service that provides a service the suite also has (`ALPreferenceManager`) then registers it in the suite's place, as on a robot, where the package provides it |
| `/data/home` (2.8), `/data/home/nao` (2.5) | A NAO 6's and a Pepper's home is `/data/home/nao` | A link to the home folder (2.8: `/home`; 2.5: `/home/nao`): `signs-and-feedback` reads its configuration from `/data/home/nao/.local/share/PackageManager/apps/signs-and-feedback/` and stops without it (its fallback path is wrong) |
| `127.0.0.1:9559` from inside (2.8) | NAOqi | NAOqi, through a loopback redirect ("Network layout") |

Measured Nov 27, 2026, the links made by hand: a test package of ours whose service is `/usr/bin/python2 lib/<service>.py`, connecting to `tcp://127.0.0.1:9559` and registering a service, starts at its install and registers on both versions; the interpreter imports `qi` and starts with an empty environment once the linker knows `/opt/naoqi/lib`.

### The native build

Each Dockerfile has three stages, so the compiler and the headers never reach the image (2.5's has a fourth, `web`, below):

1. **`suite`**: the suite extracted to `/opt/naoqi`.
2. **`native`**, `FROM suite`: installs `g++` and `python-yaml` (whose pure Python `yaml` folder the final stage takes, "Robot software in the image") from the base's own Ubuntu (the suite's compiler generation), extracts the version's headers from the C++ SDK (`COPY --from=image-data`), and compiles every `services/*/*.cpp` of `docker/naoqi/` into `lib<name>.so`: today `naoqi_sim_audio_device_relay.cpp`, the native relay, `naoqi_sim_loader.cpp`, which loads our Python modules from the autoload ([service-replacement.md](service-replacement.md), "Replacing a built-in"), and the C++ fronts `naoqi_sim_speech_front.cpp` (`ALTextToSpeech`, [speech.md](../services/speech.md), "Architecture") and `naoqi_sim_audio_player_front.cpp` (`ALAudioPlayer`, [audio-player.md](../services/audio-player.md)), with `services/naoqi_sim_front_core.h` beside them; 2.8 compiles with `-DNAOQISIM_NAOQI_28`, which switches on the fronts' 2.8 parts. Each is linked against the suite's libraries in `/opt/naoqi/lib`, and `ldd -r` must report no undefined symbol.
3. The final stage, `FROM suite`: our files, the Python of `services/*/` copied flat to `/opt/naoqi/modules/`, and only the `.so` files from `native`, in `/opt/naoqi/lib/naoqi/` beside the suite's modules, where an autoload entry `foo` finds `libfoo.so`.
- **2.5's `web` stage** (`alpine`) downloads, by pinned URL and hash, the pure Python packages a Pepper's QiMessaging bridge runs on (`tornado` 3.1.1, `tornadio2` 0.0.3, `simplejson` 3.3.0), which the final stage takes, with Ubuntu's `nginx-light` for the robot's web server ([tablet.md](../services/tablet.md), "The robot's web server").

| | 2.1 | 2.8 | 2.5 |
| --- | --- | --- | --- |
| Compiler | g++ 4.8 (Ubuntu 14.04); the suite was built with gcc 4.6.3, same C++ library ABI | g++ 5.4 (Ubuntu 16.04), as the suite | g++ 4.8 (Ubuntu 14.04), as the suite (GCC 4.8.4) |
| Flags | `-std=gnu++98` | `-std=gnu++14 -D_GLIBCXX_USE_CXX11_ABI=0` (the suite uses the old string ABI) | `-std=gnu++11 -DNAOQISIM_QI_SIGNALS`, without `-DNAOQISIM_NAOQI_28`: the sources' 2.1 parts, and the fronts' qi signals ([speech.md](../services/speech.md)); linked with `-lqi` |
| Include path | The SDK's `include/` | The SDK's `include/` | The SDK's `include/` |

- `ALCALL` (the module entry points' export macro) is defined by qibuild, not by the SDK's headers: the source defines it as default visibility when absent.
- Measured on Oct 10, 2026: both relays compile, load with `launchLocal` and deliver correct buffers; a 2.8 relay built against the 2.8.5 SDK's own libqi headers does not load on 2.8.7.4.

### Package store

`PackageManager` keeps installed packages under `/home/nao/.local/share/PackageManager` (the unzipped `apps/<uuid>/` plus `pm.db`). Packages the user installs (`PackageManager.install` over qi, or Choregraphe), such as the sound set, go there as on a robot.

- Each NAOqi compose service mounts a named volume there (`packages-2.1`, `packages-2.5`, `packages-2.8`), so user-installed packages survive `docker compose down` and `up`, not only a stop and start. One volume per version: packages are version-specific.
- The image creates that directory owned by `nao`, so Docker initialises a new volume with that owner (an empty volume would otherwise be owned by root and `PackageManager` could not write).
- A package built with Python's `zipfile` must give each entry regular-file mode bits (`external_attr = (stat.S_IFREG | 0o644) << 16`, as `zip` on Linux writes): 2.8's `PackageManager` cannot read back an entry without them (`Invalid manifest`), which `ZipFile.writestr(name, data)` produces. 2.1 accepts both.
- `docker compose down -v` deletes the volumes: back to the image's factory packages, reinstalled at the next boot.
- The system packages (`animations`, and the 2.8 suite's own) are reinstalled from the image when missing from the store, so a volume created before an image change still gets them.

### Images

One image per version, `linux/amd64`, suite extracted to `/opt/naoqi`, override modules copied to `/opt/naoqi/modules/`, entrypoint at `/opt/naoqi/bin/naoqi-sim-entrypoint.sh`, healthcheck at `/opt/naoqi/bin/naoqi-sim-healthcheck.sh` ([status-service.md](status-service.md)).

- The build context is the image's own folder, `docker/naoqi/` (`naoqi_sim/docker/naoqi/` when installed); the speech engine's is `docker/tts-engine/`. The image data come from a second, named build context, `image-data`: compose sets it per service to `${NAOQI_SIM_IMAGE_DATA:-./image-data}/<version>`, so a build uploads only its own version's folder, and the Dockerfile copies from it with `COPY --from=image-data <file>`. Each Dockerfile keeps its own ignore file (`Dockerfile.naoqi-<version>.dockerignore`, read by BuildKit next to the Dockerfile), which leaves Python caches out of the context; the image data are in no build context but their own. BuildKit's named contexts need Docker Compose 2.17 or later.

| | 2.1 (`Dockerfile.naoqi-2.1`) | 2.8 (`Dockerfile.naoqi-2.8`) | 2.5 (`Dockerfile.naoqi-2.5`) |
| --- | --- | --- | --- |
| Base | Ubuntu 14.04 | Ubuntu 16.04 | Ubuntu 14.04 |
| Extra packages | `libglib2.0-0` | `libglib2.0-0 libsqlite3-0 libdbus-1-3 libpulse0` (without sqlite, `packagemanager` aborts); `iptables` and `libcap2-bin` for the loopback redirect | `libglib2.0-0`, as 2.1; `nginx-light` and `libcap2-bin` for the robot's web server on port 80 |
| Robot model | The suite's preference names `NAOH25V40.xml` (a NAO V4); the entrypoint points it at the config's robot, a NAO V5 by default (see "The robot model") | The suite's preference names Pepper (`JULIETTEY20B2C.xml`); the entrypoint points it at `NAOH25V60.xml` ("Nao", 26 joints), a NAO V6 | The suite's preference names `NAOH25V50.xml` (a NAO V5); the entrypoint points it at `JULIETTEY20B2C.xml`, a Pepper |
| Boot to ready | about 5 s | about 15 s | about 6 s |

- **2.5: the system package's `Naoqi` service does not start by itself.** The image sets `autorun="false"` on it in `share/naoqi/apps/naoqi/manifest.xml`: that service is `naoqi-service`, which on 2.5 the entrypoint starts itself ("Network layout"), and which the service manager would otherwise start a second time.
- `naoqi-bin` refuses to run as root: the image runs as user `nao` (uid 1000), which owns `/opt/naoqi`.
- Labels `io.naoqi-sim.version` and `io.naoqi-sim.recipes` on the NAOqi and `tts` images, set by compose (`build.labels`, from `NAOQI_SIM_VERSION` and `NAOQI_SIM_RECIPES`) so neither Dockerfile changes; `check_images` reads them to refuse an image built by another naoqi-sim version or from other recipes ([api.md](../runtime/api.md), "Images").
- Environment: `PATH`, `LD_LIBRARY_PATH=/opt/naoqi/lib`, `PYTHONPATH=/opt/naoqi/lib:/opt/naoqi/modules`, `NAOQI_SIM_NAOQI_VERSION` (the suite's full version) and `NAOQI_SIM_VERSION` (build argument, default `dev`; see [status-service.md](status-service.md)). The per-version boot facts are constants in each version's entrypoint (see "Entrypoint"), not environment variables.

### The robot's name

The NAOqi container's hostname is the robot's name, the config's `robot.name` (`NAOQI_SIM_ROBOT_NAME`, `nao` by default; [config.md](../runtime/config.md), "The robot"), set by compose's `hostname` on both NAOqi services: a NAO's name is its hostname, and NAOqi's dialog reads it there.

### The robot model

Which robot a NAOqi is comes from one preference, `etc/naoqi/ALRobotModel.xml`, which names a model file in `share/alrobotmodel/models/`. Each suite ships several: 2.1's has the NAO V4 and V5 (`NAOH25V40.xml`, `NAOH25V50.xml`) among older and partial bodies, 2.8's the NAO V6 (`NAOH25V60.xml`), the V5 and Pepper's, 2.5's two Peppers (`JULIETTEY20B2C.xml`, the one a Pepper's robot image names, and `JULIETTEY20MP.xml`) among the NAOs. The entrypoint points the preference at the config's robot before NAOqi starts, so one image per NAOqi version serves every robot that version runs, with no rebuild.

| `NAOQI_SIM_ROBOT_TYPE` | `NAOQI_SIM_ROBOT_VERSION` | Model file |
| --- | --- | --- |
| `nao` | `v4` | `NAOH25V40.xml` |
| `nao` | `v5` | `NAOH25V50.xml` |
| `nao` | `v6` | `NAOH25V60.xml` |
| `pepper` | `1.8` | `JULIETTEY20B2C.xml` |

- The two variables are the config's `robot` block ([config.md](../runtime/config.md), "The robot"), which `NaoqiSim.start()` passes through compose with its defaults filled in. Empty or unset (compose run by hand), the pair is the entrypoint's own default: `nao` `v5` on 2.1, `nao` `v6` on 2.8, `pepper` `1.8` on 2.5.
- Which pairs a NAOqi version runs is the config's decision (the real pairs only: no NAO V5 on 2.8, though the 2.8 suite has its file). The entrypoint only refuses what it cannot do: a pair outside the table (`unknown robot: nao v7`) or a file the suite lacks (`this NAOqi has no nao v6: no model file NAOH25V60.xml`), each before NAOqi starts, with exit 1.
- The robot's colour (`robot.color`) is not in any model file but the V5's, and the V5's has the head key only, so it does not choose a file: compose passes it to the container as `NAOQI_SIM_ROBOT_COLOR` (`red`, `orange`...; empty when not set) and the status module publishes it ([status-service.md](status-service.md), "The robot's colour").
- The entrypoint rewrites the preference's `value` in place (`/opt/naoqi` is the `nao` user's), logs `robot: nao v5 (NAOH25V50.xml)` and exports the file's path as `NAOQI_SIM_ROBOT_MODEL_FILE`, from which the status module publishes the robot's own ALMemory keys ([status-service.md](status-service.md), "The robot's keys").
- A model file is a list of ALMemory keys with their values (`RobotConfig/Body/Type`, `RobotConfig/Body/Version`, the versions of the hands, the legs, the cameras...). The V4 and V5 files differ in those values only: both versions 4.0.0 against 5.0.0, the hands 4 against 7, the feet 1 against 3, the legs 2 against 7, and the V5's head colour and microphones version. What NAOqi 2.1 makes of them, measured Nov 27, 2026 by booting it as each: `ALMotion.getRobotConfig()` reports `VERSION_50` or `VERSION_40` for the body, the head and the arms; the 26 joints, their limits (`getLimits("Body")`) and both cameras' positions are the same; the masses differ on nine joints (the head yaw, both shoulder pitches, hip rolls, knee pitches and ankle rolls: 10 to 18 g each), 5.305 kg in all as a V5 against 5.195 kg as a V4. Both wake up and stand.
- **2.5 as a Pepper**, measured Dec 3, 2026 by booting it with `JULIETTEY20B2C.xml` (the file's keys: type `Juliette`, base version `B2C`, body version 1.1.0, head 1.1.1; a real Pepper 1.8a says the same head and a body of 1.7.1, which the status module publishes, [status-service.md](status-service.md), "The robot's keys"):

  | | |
  | --- | --- |
  | Body | 20 names: 17 joints and the three wheels (`WheelFL`, `WheelFR`, `WheelB`) |
  | Postures | `Crouch`, `Stand`, `StandInit`, `StandZero`; boots in `StandInit`; `rest()` gives `Crouch` |
  | Base | `moveTo(0.3, 0, 0.5)` ends at (0.299, 0.002, 0.501) |
  | Touch sensors (`ALTouch.getSensorList`) | The three of the head, each hand's back, three bumpers (back, front left, front right) |
  | Cameras | Indexes 0 to 3: top, bottom, depth, stereo; the top's field of view 0.998 by 0.773 rad (57.2° by 44.3°) |
  | Life | `solitary` at boot; `setState` is not refused |
- Until Nov 27, 2026 the model was fixed at build: 2.1 ran the suite's default, a NAO V4, and 2.8's Dockerfile switched Pepper's model to the NAO V6's.

### Network layout

Port 9559 is the only qi port, published on the host as `127.0.0.1:9559`. 2.1 also publishes `naoqi-bin`'s port 15000 as `127.0.0.1:15000`: Choregraphe 2.1 pushes the behavior it plays there, not over qi, and without it Play fails with "could not connect to the robot" while every qi command works (measured Dec 7, 2026). 2.5 also publishes a Pepper's web server, its port 80, as `127.0.0.1:9566`: HTTP, which the single-port rule below does not concern ([tablet.md](../services/tablet.md), "The robot's web server").

- **2.1**: `naoqi-bin -b 0.0.0.0 -p 9559`. The broker is the public endpoint; every in-process service is served on it.
- **2.8**: `naoqi-bin` is only a launcher (ServiceDirectory, `ALServiceManager`, `PackageManager`). The services run in child processes (`naoqi-service`, one `qilaunch` per package service), each on its own random port, some on loopback only. The desktop suite's `core` package has a `qi-secure-gateway` that binds `0.0.0.0:9559` and relays every service, so a client outside the container, which reaches 9559 only, reaches them all. So `naoqi-bin` listens on `tcp://127.0.0.1:9558` (`--qi-listen-url`), leaving 9559 to the gateway; every service then advertises `tcp://<container>:9559` and `tcp://127.0.0.1:9559`.
- **2.8, inside the container: `127.0.0.1:9559` is NAOqi, as on a robot.** A NAO 6 has no such gateway: NAOqi itself listens on 9559 (`QI_LISTEN_URL="0.0.0.0"` in the robot image's `/etc/conf.d/naoqi`; the robot's `core` package has only TLS gateways, on 9503 and 9443). Robot software connects there (`altactilegesture` hard-codes `tcp://127.0.0.1:9559`, a `qi.Application` without `--qi-url` uses it). On the sim that port is the gateway, and a service registered through the gateway is not relayed: the gateway gives it a listener of its own on a random loopback port and advertises only that (`tcp://127.0.0.1:<port>`), so a client inside the container reaches it and one on the host gets "No reachable endpoint was found" (measured Nov 26 and 27, 2026). So before NAOqi starts, the entrypoint redirects the container's own connections to `127.0.0.1:9559` to 9558: `iptables -t nat -A OUTPUT -o lo -p tcp -d 127.0.0.1 --dport 9559 -j REDIRECT --to-ports 9558`. Software inside then registers its services with NAOqi itself, which advertises them on 9559 like its own, and the host reaches them through the gateway (measured Nov 27, 2026: both robot packages, unmodified, reached from the host). Connections from the host arrive on the container's network interface, not the loopback, and still meet the gateway; so does a connection from inside to the container's own address, which the healthcheck uses ([status-service.md](status-service.md), "Healthcheck").
  - Changing a container's network rules takes the `NET_ADMIN` capability, which Docker removes from containers by default: the 2.8 compose service adds it back (`cap_add`). It applies to the container's own network only, never the host's. The image runs as `nao`, so `iptables` carries that capability as a file capability (`setcap cap_net_admin,cap_net_raw+ep`), and its lock file, `/run/xtables.lock`, is created writable.
  - **A host that refuses the capability** (rootless Docker, a locked-down cluster): the rule fails, the entrypoint logs it and boots on. The sim then works as before this rule, and only the services robot packages register from their own processes stay out of the host's reach. `NaoqiSim/Loopback9559` says which ([status-service.md](status-service.md)).
  - The rule matches `127.0.0.1` only: software that connects to `localhost` resolved to `::1`, or to the container's own address, still meets the gateway. Robot software uses `127.0.0.1`.
- **2.1: no redirect.** 9559 is the broker, inside as outside. But a service a package registers from its own process listens on a port of its own (it advertises `tcp://<container>:<port>` and `tcp://127.0.0.1:<port>`): the host reaches it only where Docker routes the container's address to the host (measured on OrbStack, Nov 27, 2026; Linux's Docker Engine does too), not where only published ports reach a container (Docker Desktop). Open question 3.
- **2.5: one process, `naoqi-service`, as the service directory on 9559.** 2.5's `naoqi-bin` is a launcher, as 2.8's: it holds four services (`ServiceDirectory`, `LogManager`, `ALServiceManager`, `PackageManager`) and starts `naoqi-service`, where every module runs, on a random loopback port, so a client outside the container lists the services and reaches none. Measured Dec 3, 2026, with libqi 3.1.8 on the host:

  | Layout | Result |
  | --- | --- |
  | The suite's `qi-gateway` on 9559, `naoqi-bin` on loopback 9558 (2.8's layout) | Refused. 2.5's gateway listens on the container's own address only, never on loopback, and advertises every service there alone. Plain calls from the host work, but a call that returns an object fails: `ALMemory.subscriber` gives `Invalid signature` (2.5's own libqi through the same gateway gets its events) |
  | No gateway, `naoqi-service` on a second published port | Refused. It works where the host routes the container's address (OrbStack, Linux). Where the host reaches published ports only, libqi tries the container's address for the second port and never loopback, and reaches no service |
  | `naoqi-service --qi-standalone --qi-listen-url tcp://0.0.0.0:9559`, and no `naoqi-bin` | **Chosen.** One process holds the directory and every service, each advertised on `tcp://<container>:9559` and `tcp://127.0.0.1:9559`, as 2.1's broker. The host connects, calls and gets ALMemory events through a subscriber, 20 fresh connections of 20; the same from a client that reaches the published port only |

  - Why the host needs the one address: libqi opens one connection, to `127.0.0.1:9559`, and uses it for every service that advertises that address; it never tries a loopback address it did not connect to (measured with the container's address blocked for the client: 2.1 works, the two-port layout fails).
  - The launcher's three other services move into that process: each is a qi module of the suite, loaded from the autoload copy's `[core]` section right after `launcher` (`logmanager.LogManager`, `packagemanager.PackageManager`, `servicemanager.ALServiceManager`). `PackageManager` installs the system packages at boot and `ALServiceManager` runs the package services, as in the launcher.
  - `naoqi-service` reads its autoload from `AL_AUTOLOAD_FILE` (what `naoqi-bin --autoload-file` sets for it), with `QI_SDK_PREFIX=/opt/naoqi` and `/opt/naoqi` as its working directory.
  - What follows: `127.0.0.1:9559` inside the container is NAOqi itself, so no redirect and no `NET_ADMIN`; NAOqi's log is the process's output, so no per-service files to relay for the modules. One line at start is expected: `Failed to init logs: Cannot find service 'LogManager' in index`.
  - A service a package starts in its own process listens on a port of its own, as on 2.1 (open question 3).

### Compose

`docker/compose.yaml` has seven services:

- `tts`: the speech engine ([tts-engine.md](tts-engine.md)), native architecture, with the language packs volume at `/language-packs` for the voices of the languages its image lacks, and a healthcheck on its `/health` (healthy once every installed language's voice is loaded). The `asr` service mounts the same volume for its models: one volume, `naoqi-sim_language-packs`, for both NAOqi versions ([asr-engine.md](asr-engine.md), "Image and process").
- `perception`: the perception engine ([perception-engine.md](perception-engine.md)), native architecture, image `naoqi-sim/perception:dev`, a healthcheck on its `/health` (healthy once its model is loaded); started by `NaoqiSim` only when `perception.enabled` ([config.md](../runtime/config.md)).
- `asr`: the speech recognition engine ([asr-engine.md](asr-engine.md)), native architecture, image `naoqi-sim/asr:dev`, a healthcheck on its `/health` (healthy once its models are loaded); started by `NaoqiSim` only when `speech_recognition.enabled`.
- `naoqi21` (2.1, profile `2.1`).
- `naoqi28` (2.8, profile `2.8`).
- `naoqi25` (2.5, profile `2.5`), with no added capability, publishing its web server on `127.0.0.1:9566`, and on the `tablet` network as the head, `198.18.0.1`, beside its default network ([tablet.md](../services/tablet.md)).
- `tablet` (profile `2.5`): a Pepper's tablet, a headless Chromium, native architecture, at `198.18.0.2` on the `tablet` network (`198.18.0.0/24`, its gateway moved to `.254`), publishing its viewer on `127.0.0.1:${NAOQI_SIM_TABLET_PORT}` and its DevTools on `127.0.0.1:9567`; started by `NaoqiSim` only when `tablet.enabled` ([tablet.md](../services/tablet.md), "The screen, a `tablet` container"). Its image is built and verified with 2.5's.

Each NAOqi service sits behind its version's profile, with symmetric names (`naoqi21`/`naoqi25`/`naoqi28`, containers `naoqi-sim-naoqi21`/`naoqi-sim-naoqi25`/`naoqi-sim-naoqi28`), so a version is always named: `docker compose --profile 2.1 up -d tts naoqi21`. A bare `docker compose up` starts only `tts`.

`naoqi28` adds the `NET_ADMIN` capability (`cap_add`) for its loopback redirect ("Network layout").

Every NAOqi service publishes `127.0.0.1:9559`, so only one runs at a time, and each mounts its package store volume (`packages-2.1`, `packages-2.5`, `packages-2.8`; see "Package store"). They reach the speech engine at `http://tts:8080` (`NAOQI_SIM_TTS_URL`), the perception engine at `http://perception:8080` (`NAOQI_SIM_PERCEPTION_URL`, which `NaoqiSim` sets empty when the engine is off), the speech recognition engine at `http://asr:8080` (`NAOQI_SIM_ASR_URL`, the same way) and the host through `host.docker.internal` (`host-gateway` on Linux): the host link at `NAOQI_SIM_HOST_LINK=host.docker.internal:9563` ([devices.md](../host/devices.md), "The host link"). `NAOQI_SIM_LANGUAGES` (the config's `setup.available_languages`, `setup.language` first; `English,French` when unset) goes to the `tts` service and the NAOqi one alike: the engine loads those voices, `ALTextToSpeech` lists them ([speech.md](../services/speech.md), "Language"). A NAOqi service depends on `tts` being started, not healthy, and on nothing else (`perception` and `asr` are optional): the containers boot in parallel and `NaoqiSim.start()` waits for each ([api.md](../runtime/api.md), "Lifecycle"). `NAOQI_SIM_LANGUAGES` also goes to the `asr` service, which loads those models. `docker compose down` keeps the volumes; `down -v` removes them, the language packs included (the images' English and French remain).

### Entrypoint

One script per version, each reading top to bottom as that version's procedure: `entrypoint-2.1.sh`, `entrypoint-2.5.sh` and `entrypoint-2.8.sh`, copied to `/opt/naoqi/bin/naoqi-sim-entrypoint.sh` in their image. What they share is in `entrypoint-lib.sh`, which each sources (copied next to them): writing the autoload copy, starting NAOqi (`naoqi-bin`; on 2.5 `naoqi-service`, named by `NAOQI_BIN`), waiting for a settled service list, checking the replacements, marking boot complete. Our modules load inside NAOqi's own boot, from the autoload copy ([service-replacement.md](service-replacement.md), "Replacing a built-in"): the entrypoint loads, exits and restarts nothing. The version's facts are constants at the top of its script, not image environment variables:

| | `entrypoint-2.1.sh` | `entrypoint-2.8.sh` | `entrypoint-2.5.sh` |
| --- | --- | --- | --- |
| `naoqi-bin` | `-b 0.0.0.0 -p 9559`: the broker is the public port | `--qi-listen-url tcp://127.0.0.1:9558`, behind the suite's gateway on 9559 | Not started: `naoqi-service --qi-standalone --qi-listen-url tcp://0.0.0.0:9559` is the directory and holds every module, started from `/opt/naoqi` with `AL_AUTOLOAD_FILE` naming the copy, `QI_SDK_PREFIX=/opt/naoqi` (what `naoqi-bin` gives it in the suite's layout) and `AL_DISABLE_LIFE=1`, with which Life stays `disabled` at boot ([autonomous-life.md](autonomous-life.md)) |
| Reached from inside on | `tcp://127.0.0.1:9559` | `tcp://127.0.0.1:9558`, exported as `NAOQI_SIM_INTERNAL_PORT` for our qi services | `tcp://127.0.0.1:9559` |
| `127.0.0.1:9559` from inside (exported as `NAOQI_SIM_LOOPBACK_9559`, which the status module publishes) | `naoqi`: the broker | The loopback redirect to 9558, set first: `naoqi`, or `gateway` when the host refused it | `naoqi`: NAOqi itself |
| `LEFT_OUT` (the replaced built-ins' autoload entries, commented out of the copy as `#replaced <entry>`) | `audioout`; `peopleperception` and its modularity dependents `sittingpeopledetection engagementzones gazeanalysis wavingdetection` ([people-perception.md](../services/people-perception.md), [perception-stubs.md](../services/perception-stubs.md)) | `audioplayer ttsinterface`; `peopleperception` and the same four | As 2.1: `audioout`, `peopleperception` and the same four |
| `OURS` (our autoload entries, right after `pythonbridge`, in order) | `naoqi_sim_audio_device_relay naoqi_sim_loader naoqi_sim_speech_front naoqi_sim_audio_player_front` | Same | Same, and in `[core]` after `launcher`: `logmanager.LogManager packagemanager.PackageManager servicemanager.ALServiceManager`, the launcher's services |
| `MODULES` (our Python modules, which the loader loads in order; exported as `NAOQI_SIM_PYTHON_MODULES`, with `NAOQI_SIM_MODULES_DIR=/opt/naoqi/modules`) | `naoqi_sim_status_almodule naoqi_sim_speech_almodule naoqi_sim_audio_device_almodule naoqi_sim_audio_player_almodule naoqi_sim_speech_recognition_almodule naoqi_sim_face_detection_almodule naoqi_sim_people_perception_almodule naoqi_sim_engagement_zones_almodule naoqi_sim_launchpad_people_almodule naoqi_sim_perception_stubs_almodule naoqi_sim_posture_library_almodule` | The same names with `_qiservice`, `naoqi_sim_life_qiservice` after the status one ([autonomous-life.md](autonomous-life.md)) and `naoqi_sim_brightness_statistics_qiservice` before the posture library's ([brightness-statistics.md](../services/brightness-statistics.md)) | 2.1's `_almodule` shells of the status, speech, audio device, audio player, speech recognition, face detection, people perception, engagement zones, launchpad people and perception stubs modules, then 2.8's `naoqi_sim_brightness_statistics_qiservice`; no posture library module: a Pepper needs none ([posture-library.md](../services/posture-library.md)) |
| `REPLACED` (the built-in names our modules take) | `ALTextToSpeech ALAudioPlayer ALPeoplePerception` | Same | Same |
| `ADDED` (names no built-in holds, which our modules and the relay register) | `ALAudioDevice _NaoqiSimAudioRelay _NaoqiSimTextToSpeech _NaoqiSimAudioPlayer ALSpeechRecognition ALFaceDetection ALEngagementZones` ([speech-recognition.md](../services/speech-recognition.md), [engagement-zones.md](../services/engagement-zones.md)), the hidden `_NaoqiSimLaunchpadPeople` ([launchpad-people.md](../services/launchpad-people.md)) and `_NaoqiSimPostureLibrary` ([posture-library.md](../services/posture-library.md)), and the stubs `ALGazeAnalysis ALSittingPeopleDetection` | The same, with `_AsrCompiler1` after `ALSpeechRecognition` and `_ALBrightnessStatistics` ([brightness-statistics.md](../services/brightness-statistics.md)), the stubs being `ALGazeAnalysis ALSittingPeopleDetection ALWavingDetection _UserIdentification`, and `_NaoqiSimPerceptionSources`, which loads the shared perception sources after `modularityperception`; `KEPT`, the suite's `_ALFastPersonTracking _ALFindPersonHead`, checked too ([perception-stubs.md](../services/perception-stubs.md), "The tracking processes") | `ALAudioDevice _NaoqiSimAudioRelay _NaoqiSimTextToSpeech _NaoqiSimAudioPlayer ALSpeechRecognition ALFaceDetection ALEngagementZones`, 2.8's stubs, `_NaoqiSimPerceptionSources`, `_NaoqiSimLaunchpadPeople` and `_ALBrightnessStatistics`, and the launcher's `ALServiceManager PackageManager LogManager`; `KEPT` as on 2.8 (2.5's perception is 2.8's shape on 2.1's object model, [perception-stubs.md](../services/perception-stubs.md)) |
| Added built-ins (entries a NAO autoloads that the desktop suite ships but does not; see [naoqi-fidelity.md](naoqi-fidelity.md), "Matching a real NAOqi robot's modules"), written into the copy | `expressiveness` after `behaviormanager`; `basicawareness autonomousblinking autonomousmoves` after `alpanoramacompass`, so before `autonomouslife`, as on a NAO. `BUILTINS`, the names they register, are checked: `_ALExpressiveness ALBasicAwareness _ALAutonomousBlinking ALAutonomousMoves` | None | `expressiveness` after `behaviormanager`; `autonomousblinking.ALAutonomousBlinking autonomousmoves` after `basicawareness` (which autonomous moves needs loaded first: after `alpanoramacompass` it registers nothing), so before `autonomouslife`, the ones a Pepper's Life calls. `BUILTINS`: `_ALExpressiveness ALAutonomousBlinking ALAutonomousMoves` ([autonomous-life.md](autonomous-life.md), "2.5: a Pepper's Life") |
| With a tablet (2.5, `NAOQI_SIM_TABLET=1`; [tablet.md](../services/tablet.md)) | | | `naoqi_sim_tablet_front` added to `OURS`, `naoqi_sim_tablet_almodule` to `MODULES`, `ALTabletService _NaoqiSimTablet` to `ADDED`; the suite's `autonomoustablet._ALAutonomousTablet` after `dialog`, as a Pepper autoloads it, its `_ALAutonomousTablet` checked with the added built-ins |
| `LAST` (registered last at boot, waited for) | `ALDialog` (`dialog`, the last autoload entry) | `ALPanoramaCompass` (the last autoload entry) and the package services `ALAnimatedSpeech ALDialog ALAutonomousLife` | `ALDialog` (`dialog`, the last autoload entry) |

The tunables below exist so the host-side tests can run the scripts against fake `naoqi-bin` and `qicli`; the images never set them: `NAOQI_SIM_READY_TRIES` (polls, one per second, before giving up on NAOqi; 120), `NAOQI_SIM_SETTLE_POLLS` (consecutive polls the service list must stay unchanged; 3), `NAOQI_SIM_POLL_INTERVAL` (seconds between polls; 1), `NAOQI_SIM_QICLI_TIMEOUT` (seconds a `qicli` call may take before it is killed; 5), `NAOQI_SIM_MOVE_TIMEOUT` (the same for a call that moves the robot; 60), `NAOQI_SIM_QICLI_HANGS` (consecutive timed-out polls that fail the boot; 3), `NAOQI_HOME`.

Sequence (every version; where a step names only 2.1 and 2.8, 2.5 does 2.1's unless said):

0. Point NAOqi's model preference at the config's robot and export `NAOQI_SIM_ROBOT_MODEL_FILE` ("The robot model"); an unknown robot or a missing model file exits 1. On 2.8, add the loopback redirect ("Network layout") unless it is there already, and export `NAOQI_SIM_LOOPBACK_9559`: `naoqi` when the rule is in place, `gateway` when `iptables` failed (logged: `127.0.0.1:9559 stays the gateway: ...`), which does not stop the boot. On 2.1 and 2.5, export `naoqi`.
1. Write the autoload copy: the suite's `autoload.ini` with `LEFT_OUT` commented out, `OURS` after `pythonbridge` and, on 2.1, the added built-ins at their places; on 2.5, the launcher's three services after `launcher`; on 2.5 and 2.8, `naoqi_sim_perception_sources` after `modularityperception`. Export `NAOQI_SIM_PYTHON_MODULES` and `NAOQI_SIM_MODULES_DIR`, and start `naoqi-bin` with the copy (2.5: `naoqi-service`, which reads the copy's path from its environment).
   - **On 2.8, NAOqi's log is relayed into the container's output.** On 2.1 the whole of NAOqi's log is `naoqi-bin`'s output, so the container's log (`naoqi-sim logs`) has every module's lines. On 2.8 `naoqi-bin` prints only its own: its service manager writes each service's output to a file of its own in `/home/nao/.local/share/PackageManager/logs/` (`system.Naoqi.log` for `naoqi-service`, where our modules run; `dialog.ALDialog.log` and the like for each package's), measured Nov 30, 2026: the speech recognition's lines were in `system.Naoqi.log` and nowhere in `docker logs`. So before starting `naoqi-bin` the 2.8 entrypoint removes the files of an earlier boot (the image's verification), and while NAOqi runs it follows each `*.log` there from its first line as soon as it appears (`tail -F`, by name: a restarted service renames its file to `.old` and starts a new one). The folder is `NAOQI_SIM_SERVICE_LOGS`, for the fast tier's fakes.
2. Poll the service list (`qicli info`) until `ALLauncher`, `ALPythonBridge` and every `LAST` service are registered **and** the list has not changed for `NAOQI_SIM_SETTLE_POLLS` polls. If `naoqi-bin` exits, `NAOQI_SIM_READY_TRIES` polls fail, or three polls in a row time out (NAOqi stopped answering), exit 1; every 10 polls, log what is still awaited ([status-service.md](status-service.md), "Readiness"). On 2.8 the package services keep registering for a few seconds after the last autoload entry; the settling waits for them.
3. Check that every replaced, every added and (2.1, 2.5) every added built-in name answers (up to 10 s each); on 2.5 the launcher's three too and, as on 2.8, `KEPT`. On 2.5 the step then puts the trackers in 2D, sets the dialog's language as on 2.1 and the engagement zones, as below, and goes straight to the robot's state: a Pepper needs no posture library of ours, and its Life accepts state changes as it is. Then put the vision modules' detection in 2D, as on a real NAO, which has no depth camera (`_setDetectionMode 2D` on `ALFastPersonTracking`, `ALFindPersonHead`, `ALMovementDetection`; 2.8's hidden `_ALFastPersonTracking` and `_ALFindPersonHead`): in the desktop's default 3D mode awareness never follows a person ([naoqi-fidelity.md](naoqi-fidelity.md)). A call that fails exits 1. `launchPythonModule` does not report an import failure and a library may register nothing, so a missing name is how a failed load shows. If one does not answer, exit 1. On 2.8, then choose each installed language (`NAOQI_SIM_LANGUAGES`) the recognition has (`ALSpeechRecognition.getAvailableLanguages`; another is logged and left out) in turn, the robot's own, the first, last: `setLanguage` on `ALTextToSpeech`, `ALSpeechRecognition` and `ALDialog`, as a NAO 6's settings page does when its user picks a language, so the dialog writes its grammar in each ([speech-recognition.md](../services/speech-recognition.md), "What it listens for"). 2.8's `naoqi_sim_life_qiservice`, loaded with our modules before the package services start, has set the robot's Life-at-boot switch off by then ([autonomous-life.md](autonomous-life.md)). On 2.1, set the dialog to the robot's language, the first installed one, when the recognition has it (`ALDialog.setLanguage`; logged and left out otherwise): its speech and recognition start in it by themselves, the dialog does not. Then allow Life's state changes (`ALAutonomousLife._setStateChangeEnabled true`), which the desktop suite refuses until then. On both, when the config's `setup.engagement_zones` differs from a NAO's defaults (`NAOQI_SIM_ENGAGEMENT_ZONES`, `first,second,angle`; empty or unset, nothing is called), set `ALEngagementZones`' two distances, in the order the values allow, and its limit angle, and log them ([config.md](../runtime/config.md), "The engagement zones"); a refused value exits 1. Then have `ALRobotPosture` load its library without the lying entries (`_NaoqiSimPostureLibrary.trim`, logged: `posture library loaded without its lying entries, ...: [erased,kept] [77,58]`), before anything moves the robot, so a standing robot is never read as lying ([posture-library.md](../services/posture-library.md)). Last, bring the robot to the state the config's `setup` block asks (`NAOQI_SIM_ROBOT_POSTURE`, `NAOQI_SIM_ROBOT_STIFFNESS`, `NAOQI_SIM_ROBOT_LIFE`; [autonomous-life.md](autonomous-life.md), "The state at boot"): by default `ALMotion.rest()`, the robot crouched, its stiffness off, as a NAO whose Life does not start at boot. These calls move the robot for seconds, so each may take up to 60 s (`NAOQI_SIM_MOVE_TIMEOUT`), where every other call is bounded by `NAOQI_SIM_QICLI_TIMEOUT`. The state is logged (`robot: crouch, stiffness off, life off`). A call that fails exits 1.
4. On 2.5, start a Pepper's web server: nginx on port 80 (`NAOQI_SIM_WEB_PORT`) with the robot's locations, and its QiMessaging bridge on 8002, which nginx proxies socket.io to ([tablet.md](../services/tablet.md), "The robot's web server").
5. Call `NaoqiSim.setReady` (exit 1 if it fails: the status module is missing), print `[entrypoint] naoqi-sim ready` and wait on `naoqi-bin`. `SIGTERM`/`SIGINT` are forwarded to it.

Every exit 1 terminates `naoqi-bin` first, so a failed boot shows as an exited container, never as a running one without its overrides. The healthcheck ([status-service.md](status-service.md)) reports `healthy` only after step 5.

### Platforms

| Platform | How it runs | Note |
| --- | --- | --- |
| Linux x86\_64 | Docker Engine | No emulation |
| macOS Intel | Docker Desktop | No libqi wheel, so naoqi-sim's host side does not install ([project.md](../project.md), "Platforms") |
| macOS Apple Silicon | Docker Desktop or OrbStack, amd64 emulation (Rosetta) | Measured on OrbStack: boot times above, no visible lag. The `tts` container is native |
| Windows | Docker Desktop (WSL 2) | The host side installs and its fast tier runs on Windows in CI ([ci.md](../testing/ci.md)); the stack itself has not been run there yet (open question 1) |

### Linux containers on GitHub's Windows runner (measured)

Whether CI could run the live tier on Windows, measured on GitHub's hosted `windows-2025` runner (Windows Server 2025, 4 vCPUs) in October 2026, with a throwaway workflow on a scratch branch:

- **The preinstalled Docker runs Windows containers only** (`OSType=windows`): a Linux image fails with `no matching manifest for linux/amd64`. Docker Desktop is not installed.
- **WSL 2 works.** The runner exposes virtualization (Hyper-V, Virtual Machine Platform and WSL enabled); `Vampire/setup-wsl` installs Ubuntu 24.04 as a WSL 2 distribution (kernel `6.18.33.2-microsoft-standard-WSL2`) in about a minute.
- **Docker Engine inside WSL 2 runs Linux containers** (`docker.io` from Ubuntu, `dockerd` started by hand; amd64 images, no emulation).
- **Windows reaches a container's published port** (`-p 8080:80`, then `127.0.0.1:8080` from Windows): WSL forwards localhost, as clients would reach NAOqi on 9559.
- **A container reaches a server on Windows only once the firewalls let it**, which naoqi-sim needs (the containers connect out to 9562 and 9563). With WSL's default NAT networking, both WSL and its containers reach Windows at WSL's default gateway (`ip route show default`, a `172.x.y.1` address), after a Windows Firewall rule for the port and WSL's Hyper-V firewall set to inbound `Allow` (`Set-NetFirewallHyperVVMSetting -Name '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -DefaultInboundAction Allow`), then a WSL restart (`wsl --shutdown`): the Hyper-V firewall applies when the VM starts. Before that, ping goes through and TCP does not.
- **Mirrored networking is not available** on that runner: WSL answers `The specified request is unsupported` (`0x803b0015`) and falls back to no network.

**The live tier on Windows, measured once** (a one-off workflow on a scratch branch, never merged): naoqi-sim's host side on Windows against NAOqi 2.1 in Docker Engine inside WSL 2, in about 20 minutes cold. It took:

- **Docker Engine under systemd**, which Ubuntu's WSL distribution boots: `docker.io` starts a `dockerd` of its own, so it is configured (`/etc/docker/daemon.json`: `hosts` with a TCP socket, `"tls": false`, which Docker 27+ requires on a plain TCP socket, and `host-gateway-ip` at WSL's gateway, so the containers' `host.docker.internal` is Windows) with a unit override dropping its `-H fd://`, rather than doubled;
- **Windows' Docker CLI at the WSL VM's own address** (`DOCKER_HOST=tcp://<VM>:2375`): WSL's localhost relay did not carry `dockerd`'s socket, though it does carry a container published on `127.0.0.1` (NAOqi's 9559 is reached on `127.0.0.1` as on the other hosts), and the buildx plugin, which Compose builds with and Windows' CLI lacks;
- **the images built from Windows** (`naoqi-sim fetch-and-build-images --naoqi 2.1`, through that CLI);
- **paths handed to WSL computed in PowerShell**, as `wsl.exe` passes its arguments to a Linux shell, which eats backslashes and `$`.

Result: **54 passed, 6 skipped** (the audio loopback, which has no virtual sound device on Windows; the sim window, no display; the sound set; a 2.8 signal). On the way it found a gap in naoqi-sim (`naoqi-sim run` did not stop on Ctrl-Break, the console signal another process can send on Windows, [cli.md](../runtime/cli.md)) and four faults in the live tests (SIGINT sent to a process, a Windows path in a TOML string, the venv's `Scripts\` folder, backslashes in a file list). It is not Docker Desktop, which is what users run: open question 1 stands for it.

## Open questions

1. **Docker Desktop.** Everything was measured on OrbStack and Linux's Docker Engine; Docker Desktop on macOS, Linux and Windows is still to confirm. GitHub's Windows runner has no Docker Desktop, but runs Linux containers in WSL 2, and the live tier passed there once against them ("Linux containers on GitHub's Windows runner", above); Docker Desktop itself is what users run, and is still to run.
2. ~~**Starting the stack.**~~ Built: `naoqi-sim run` and `cleanup` ([cli.md](../runtime/cli.md)); `NaoqiSim.start()` waits on the container's health rather than on the log line ([api.md](../runtime/api.md)).
3. **2.1: services of robot packages on Docker Desktop.** A service a 2.1 package registers from its own process is reached from the host only where Docker routes the container's address ("Network layout"). Deferred: no 2.1 package in the image registers one, and a user's would need a relay on 9559, which 2.1's desktop suite does not have.
4. **2.5: what a Pepper's NAOqi still lacks**, each measured Dec 3, 2026 with 2.1's full module set loaded (the eleven modules register), to design in its own spec:
   - ~~Life~~: built Dec 4, 2026 ([autonomous-life.md](autonomous-life.md), "2.5: a Pepper's Life"). It runs `solitary` and opens user sessions; what takes a real Pepper to `interactive` is that spec's open question.
   - ~~Perception~~: built Dec 4, 2026 ([perception-stubs.md](../services/perception-stubs.md), "What is stubbed, per version"): 2.8's shape (the shared perception sources, `_UserIdentification`) on 2.1's object model. Its cameras take the webcam, and the render since Dec 4, 2026 ([video-input.md](../host/video-input.md)).
   - ~~The dialog asks `ALSpeechRecognition.createContextSet`~~: built Dec 4, 2026, the recognition with 2.8's method table ([speech-recognition.md](../services/speech-recognition.md), "What it listens for").
   - The built-ins a Pepper autoloads (92 entries, the suite's 59) and the suite ships without loading: ~~`expressiveness`, `autonomousblinking`, `autonomousmoves`~~ (added Dec 4, 2026, Life needs them: [autonomous-life.md](autonomous-life.md)), and after `dialog` `autonomoustablet`, `poddetection`, `alrecharge`, `mood`, the `semantic` ones.
   - ~~The window and the rendered cameras~~: built Dec 4, 2026, with naoqi-viewer's Pepper ([viewer.md](../host/viewer.md), open question 3).
   - The suite has no `ALTabletService`: designed in [tablet.md](../services/tablet.md) (Draft).
5. **2.5: a Pepper's other robot packages**: whether the sim takes `boot-config` and `sleep-reactions` too (`altactilegesture` and `signs-and-feedback` 0.1.6 are taken since Dec 5, 2026, "Robot packages in the image").
