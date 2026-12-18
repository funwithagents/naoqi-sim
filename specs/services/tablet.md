---
code:
  - docker/naoqi/Dockerfile.naoqi-2.5
  - docker/naoqi/entrypoint-2.5.sh
  - docker/compose.yaml
  - docker/compose.tablet.yaml
  - docker/naoqi/entrypoint-lib.sh
  - docker/naoqi/web/nginx-2.5.conf
  - docker/naoqi/services/tablet/naoqi_sim_tablet_api.txt
  - docker/naoqi/services/tablet/naoqi_sim_tablet_front.cpp
  - docker/naoqi/services/tablet/naoqi_sim_tablet_core.py
  - docker/naoqi/services/tablet/naoqi_sim_tablet_almodule.py
  - src/naoqi_sim/suite.py
  - src/naoqi_sim/stack.py
  - src/naoqi_sim/sim.py
  - src/naoqi_sim/tablet.py
  - src/naoqi_sim/config.py
  - src/naoqi_sim/cli.py
  - src/naoqi_sim/docker_images.py
  - src/naoqi_sim/viewer.py
  - docker/tablet/Dockerfile
  - docker/tablet/naoqi_sim_tablet.py
  - docker/tablet/shell.html
  - docker/tablet/viewer.html
tests:
  - tests/test_tablet_core.py
  - tests/test_entrypoint.py
  - tests/test_suite.py
  - tests/test_sim.py
  - tests/test_tablet.py
  - tests/test_tablet_driver.py
  - tests/test_viewer.py
  - tests/test_config.py
  - tests/test_cli.py
  - tests/test_stack.py
  - tests/test_docker_images.py
  - tests-e2e/test_tablet_live.py
---

# Tablet: ALTabletService and a Pepper's screen

**Status:** Implemented

## Purpose

A Pepper has a tablet on its chest. Applications and scripts show their content on it and react to it:
- web pages from an application's `html/` folder;
- images, videos and input dialogs;
- touches;
- events raised by a page's JavaScript;
- pages calling NAOqi through QiMessaging.

NAOqi's own modules use it too: Life puts the tablet back to its idle screen when it changes state, an application's end among those changes.

The desktop NAOqi 2.5 has none of this. The suite has no `ALTabletService` and no web server. On the sim today, a Show App box logs "Couldn't find tablet service", and a page has nowhere to load from.

This spec gives the 2.5 sim a Pepper's tablet, as close to a robot's as a container can be:
- **The API**: `ALTabletService` with the robot's methods, signals, signatures and ALMemory events, hidden members included.
- **The robot's web server**, serving applications' pages and QiMessaging to them, from the robot's own files.
- **The robot's own tablet module**, `_ALAutonomousTablet`, driven by the robot's Life configuration.
- **A screen** that runs the pages, which the user watches and touches in a browser and a test reads with Playwright.

An application runs unchanged, and its content shows and behaves as on a robot. The cases it has to serve:
- Choregraphe's Tablet boxes.
- An application package with its own pages, whose page calls NAOqi and raises events its behaviour waits for.
- A launcher of one's own (a robot package whose menu is a page started from the idle screen, which starts the other applications through Life).
- A test that reads the page.

**2.5, Pepper only.** A NAO has no tablet, and a config that asks for one on a NAO is refused.

## Decided

The design is settled (Stable, Dec 4, 2026). What is still to see on a real Pepper 2.5.10.7 (from Dec 7, 2026) is detail within it: timings, what the screens look like, the binding's extras. Those details are listed in the open questions, and the implementation adjusts to them.

### What a Pepper has, and what the desktop suite lacks

From the 2.5.10.7 robot image (the one the sim's 2.5 image data pins) and the 2.5 documentation the suite ships (`share/doc/`), read Dec 4, 2026:

- **The tablet is a separate Android device**, wired to the head.
  - On that link the head is `198.18.0.1` and the tablet `198.18.0.2`. `ALTabletService.robotIp()` gives the head's address as the tablet sees it.
  - Applications build their URLs from that address (`http://198.18.0.1/apps/<package>/...`); the documentation's examples hard-code it.
- **The tablet provides `ALTabletService` itself.**
  - Its app is the robot package `j-tablet-browser` 3.3.24. Its manifest calls it an "Android application using QiMessaging Java bindings to provide a 'TabletManager' NAOqi module. Its main activity provides a web widget". It registers the service with NAOqi over qi; the robot image has no implementation of the service.
  - The service exists while the tablet is connected, and callers are written for its absence: every Tablet box checks for it.
- **The head serves the pages.** nginx 1.4.7 on port 80:

  | Location | What it serves |
  | --- | --- |
  | `/apps/<package>/<path>` | `<path>` in the installed package's `html/` folder (`PackageManager`'s apps folder). `/apps/<package>/` is its `index.html` |
  | `/libs/qimessaging/1.0/qimessaging.js`, `/libs/qimessaging/2/qimessaging.js`, `/libs/qi/2/qi.js` | The JavaScript SDK, three generations, each bundling the socket.io 0.9.11 client |
  | `/libs/qimessaging/<version>/socket.io/` | Proxied to `qimessaging-json` on `127.0.0.1:8002`: a Python 2 service (tornado 3.1.1, TornadIO2 0.0.3, simplejson 3.3.0) that opens one qi session to `tcp://127.0.0.1:9559` per page. It relays calls, replies, signals and properties as socket.io events, in namespaces `1.0` and `2` |
  | `/` | The robot's settings page; also `/advanced`, `/licenses`, `/version` |

  The tablet's address gets the JavaScript SDK freely; any other client needs the robot's login for it.
- **The screen** is 1280×800 and multi-touch.
  - The web view lays pages out on 1707×1067 CSS pixels, a scale of 1.34 (`getOnTouchScaleFactor`, and `setOnTouchWebviewScaleFactor`, whose description on a robot says "the viewport is 1707 × 1067").
  - The documentation advises `<meta name="viewport" content="width=1280, user-scalable=no">` to pin the page's width to 1280. Pages made for the screen rely on it: a picture or a box of 1280×800 at its natural size fills the screen. The web view is a top-level mobile web view, so it applies the line.
- **The idle screen.** With nothing shown, the tablet shows its animated "bubbles" (`resetTablet` "gets back to the bubble views"). `_setOpenGLState(int)` chooses their state, which the tablet app's theme names:

  | State | Name |
  | --- | --- |
  | -1 | `qidefault` |
  | 0 | `disabled` |
  | 1 | `asleep` |
  | 2 | `stopApp` |
  | 101 to 105 | `negative-excited`, `negative`, `neutral`, `positive`, `positive-excited` |
  | 106 | `boot` |

  The emotion states are set through `_ALAutonomousTablet.setEmotionState`, which nothing in the 2.5.10.7 suite calls.
- **The web view gives pages `ALTabletBinding`.** `ALTabletBinding.raiseEvent(name)` becomes the `onJSEvent` signal, as in the documentation's `executeJS` example. The tablet app also names `getToken`, `closeWindow`, `exit` and an object `Naoqi` (open question 3).
- **NAOqi's own modules drive it**, through `_ALAutonomousTablet`:
  - A Pepper autoloads it after the dialog: `autonomoustablet._ALAutonomousTablet` is in the robot image's `autoload.ini`. The suite ships the module (`lib/libautonomoustablet.so`) and does not load it.
  - Its API: `setEnabled`, `isEnabled`, `setMode`, `getMode`, `setEmotionState`, `setFocusedActivity`, `showBubblesView`, and the signal `mode`.
  - Its modes: `DisplayApplications`, `DisplayLoadingScreen`, `DisplayAppScreen`, `StopAppFeedback`, `SleepFeedback`, `Sleep`, `Emotion`.
  - It drives the tablet with `resetTablet`, `turnScreenOn`, `_setOpenGLState`, `_launchApk` (the Android launcher, `jp.softbank.rb.rald`) and `_finishApk`. It also calls `selectApp`, `defaultScreen` and `_isRunDialogInstalled`.
- **Life calls `_ALAutonomousTablet` on its transitions**, from the robot image's Life configuration, `/opt/aldebaran/etc/naoqi/autonomy.cfg`. The suite's own configuration has no tablet lines:

  | Rule | Call | When |
  | --- | --- | --- |
  | Initialize tablet for life | `setEnabled(1)` | Entering `solitary` or `interactive` from `safeguard` or `disabled`, or on a forced state |
  | Prepare tablet for not interactive | `showBubblesView()` | When an activity is focused, or Life leaves `safeguard`, `disabled` or `interactive` for `solitary` (awake), `disabled` or `interactive`. Not while a system update is pending (`RobotsGate/pageEvent`). The configuration's comments: "`wakeUp()` implicitly includes a call to `resetTablet()`"; going to `disabled` from sleep resets the tablet "so that the tablet is usable for developers" |
  | Stopping the running activity (the stop gesture) | `setMode("StopAppFeedback")`, then `setMode("Emotion")` ("get rid of the green bubbles") | When the stop gesture stops the running activity |
  | Sleep | `setMode("SleepFeedback")`, then `setMode("Sleep")` ("Turn off tablet in sleep") | Going to sleep ("the tablet will also be turned off and previous apps images cleaned") |
  | Stop AutonomousTablet for disabled | `setEnabled(0)` | `disabled` |

  So on a Pepper the tablet goes back to its bubbles when Life changes state: an activity started while another is focused, an activity that ends, `interactive` back to `solitary`, the stop gesture. Measured on a real Pepper 2.5.10.7 (Dec 7, 2026), in the same order on the sim:
  - **Starting an activity while another is focused**, as on a Pepper with a person in front (its dialog's activity is focused) and an application started with `switchFocus`: Life ends the focused activity, waits for the speech to reset, names the next activity in `AutonomousLife/NextActivity` ("Will switch focus"), and calls `showBubblesView()` about 30 ms later, before the new activity starts. A page shown before the switch is hidden; a page shown once `NextActivity` names the new activity stays on screen while it runs.
  - **Starting an activity with none focused** (from `solitary` with no one in front) does not run the rule: the page stays. As a rule, not always: the rule is checked just before the activity starts, and its condition also holds while `Launchpad/PreviousState` still names `disabled`, `safeguard` or `interactive`. Life's state and the launchpad's previous state change within the same few milliseconds as a person walks up, and the activity starts about 60 ms later. On a loaded machine the check can come first and read the state before (Dec 9, 2026, on the sim, in about one CI run in two, right after a `setState("solitary")` from `disabled`). NAOqi's own Life, so as much a Pepper's as the sim's. An application's page, shown once it runs, is never caught by it.
  - **An activity that ends**, and `interactive` back to `solitary` (about 5 s after the person is lost): the rule runs about a second after the change, and the page is hidden.
  - An activity's start shows no screen of its own. `_ALAutonomousTablet` logs "Don't display loading screen" and "Don't display app screen because `ALDialog._isRunDialogInstalled` == True", and Life "Don't say loading sentence" for the same reason, which is the case on a Pepper, since `run_dialog` is installed there.
  - So an application's page shown once it is named, or once it runs, stays on screen while it runs, and does not outlive it.

  The robot's configuration otherwise matches the suite's, with three exceptions:
  - it subscribes to `ALMood` on a 1.91 GHz head only (`RobotConfig/Head/Device/Processor/Frequency`);
  - it leaves `ChestLeds` out of a sleep LED group (a Pepper has none);
  - it forces one state change.
- **Life resets the tablet's language** ("Resetting tablet language"). It calls `setTabletLanguage` with the preference `com.aldebaran.robotwebpage/ChosenLanguage`. That preference holds names such as `French`, whereas `setTabletLanguage` documents codes (`fr, fr_FR, en, us, it, ja ...`).

### The contract: a Pepper's `ALTabletService`

The API is as the tablet app 3.3.24 declares it, signatures included, with the 2.5 documentation's descriptions.

**Documented members.** By area:
- **Web view**: `loadApplication`, `loadUrl`, `showWebview` with and without a URL, `hideWebview`, `reloadPage`, `cleanWebview`, `executeJS`, `setOnTouchWebviewScaleFactor`, `getOnTouchScaleFactor`.
- **Video**: `playVideo`, `pauseVideo`, `resumeVideo`, `stopVideo`, `getVideoPosition`, `getVideoLength`, `getLastVideoErrorLog`.
- **Images**: `showImage`, `showImageNoCache`, `preLoadImage`, `hideImage`, `pauseGif`, `resumeGif`, `setBackgroundColor`.
- **Dialogs**: `showInputDialog`, `showInputTextDialog` (each with a pre-filled overload), `showAlertView`, `hideDialog`.
- **Wi-Fi**: `configureWifi`, `connectWifi`, `disconnectWifi`, `enableWifi`, `disableWifi`, `forgetWifi`, `getWifiStatus`, `getWifiMacAddress`.
- **System**: `hide`, `robotIp`, `version`, `getBrightness`, `setBrightness`, `setVolume`, `setKeyboard`, `getAvailableKeyboards`, `setTabletLanguage`, `turnScreenOn`, `goToSleep`, `wakeUp`, `resetTablet`, `getCurrentLifeActivity`, `enableWebviewTouch`, `disableWebviewTouch`, and four deprecated methods.
- **Signals**:
  - `onTouchDown`, `onTouchMove`, `onTouchUp` and the deprecated `onTouch`, each `(ff)`;
  - `onTouchDownRatio` `(ffs)`, with the view touched: `BrowserActivity`, `ImageActivity`, `VideoActivity`, `GifActivity`, `AlertActivity`, `OpenGLActivity` or `BootActivity`;
  - `onPageStarted`, `onPageFinished`, `onLoadPageError` `(iss)`, `onJSEvent`, `onConsoleMessage`;
  - `videoStarted`, `videoFinished`, `onImageLoaded`, `onInputText` `(is)`, `onWifiStatusChange`.
- **ALMemory events**: `ALTabletService/error`, `ALTabletService/message`, `ALTabletService/onInputText`.

**Return types.** The app returns a bool where the documentation says `void` for `showWebview`, `hideWebview`, `loadUrl`, `loadApplication`, `playVideo`, `pauseVideo`, `resumeVideo`, `stopVideo`, `showImage`, `showImageNoCache`, `preLoadImage`, `setBackgroundColor`, `setBrightness`, `setVolume`, `setKeyboard` and `setTabletLanguage`. `getVideoPosition` and `getVideoLength` are ints, and `getAvailableKeyboards` is a list of strings.

**Members the documentation does not list:**

| Members | Signatures | What they are |
| --- | --- | --- |
| `_launchApk`, `_installApk`, `_installSystemApk`, `_isApkExist` | `b(s)` | Android packages on the tablet |
| `_getApkVersion`, `_getApkVersionCode` | `s(s)` | |
| `_removeApk`, `_stopApk` | `v(s)` | `_stopApk` also `v()` |
| `_listApks` | `s()` | |
| `onApkInstalled`, `onSystemApkInstalled` | signals `(s)` | |
| `onSystemApkInstallError` | signal `(i)` | |
| `_getTabletModelName`, `_getTabletSerialno` | `s()` | The device |
| `_startExtendedTabletService` | `b()` | A second service of the tablet's (open question 2) |
| `_setOpenGLState` | `v(i)` | The idle screen's state |
| `_enableResetTablet` | `v(b)` | |
| `_clearWebviewCache` | `v(b)` | |
| `_setBlackScreenMode` `v(b)`, `_startAnimation` `b(s)`, `_stopAnimation` `v()`, `_displayToast` `v(si)` and `v(sii)` | | The screen |
| `_ping`, `_firmwareVersion`, `_launcherVersion`, `_test` | `s()` | The device |
| `_isTopApp` `b(s)`, `_isTopActivity` `b(ss)` | | Android's foreground |
| `_restart`, `_powerOff`, `_wipeData`, `_crash`, `_cancelReset`, `_openSettings`, `_uninstallApps`, `_uninstallBrowser`, `_uninstallLauncher` | `v()` | The device's maintenance |
| `_updateFirmware` `b(s)`, `_purgeInstallTabletUpdater` `b()`, `_setTimeZone` `v(s)`, `_getAutoDateTimeEnabled` `b()`, `_setAutoDateTimeEnabled` `v(b)`, `_setDebugEnabled`, `_setDebugCrossWalkViewEnable`, `_setAnimatedCrossWalkView`, `_setLifeDetectorEnabled` `v(b)`, `_setStackTraceDepth` `b(i)`, `resetToDefaultValue` `v()` | | Settings |
| `_setPreventCommandScreenOff` `v(b)`, `_update` `b()` | | |
| `_finishApk` | | Called by `_ALAutonomousTablet`; not in the app's API (open question 2) |

The app also declares three signals that may be its own rather than the service's: `onEvent` `(m)`, `onRebootRequested` and `onShutdownRequested` `()`. The service declares them once a robot lists them (open question 2).

### How each part is stood in for

Each part of a Pepper's tablet is either the robot's own (taken from the robot image or the suite), or ours where the robot's cannot run in a container:

| On a Pepper | On the sim | How close |
| --- | --- | --- |
| The tablet app's `ALTabletService` (Java, on Android) | `ALTabletService`, a C++ front in the 2.5 container's `naoqi-service` over a Python 2.7 core, with the app's whole API | Same members, signatures and return types; plus the `ALModule` generics every NAOqi module has |
| The tablet's loudspeakers | PulseAudio in the `tablet` container, its sound sent to the host's audio output as the `tablet` stream | Same sounds at the tablet's volume, heard with the robot's voice |
| The tablet's web view (Crosswalk, a 2015 Chromium) | A headless current Chromium in a `tablet` container, laying pages out on the same 1707×1067 viewport | Same pages, same URLs, same binding; a newer engine (see "Known differences") |
| `ALTabletBinding` | Defined in every page before its own scripts | `raiseEvent`, plus whatever open question 3 finds |
| The bubbles, the dialogs, the alert, the image and video views | Our own drawing of each, with no Aldebaran artwork, one look per `_setOpenGLState` state | Same states and transitions; another look |
| Android, its packages and its settings | Answered as a tablet with nothing installed (below) | What a caller can observe |
| The head's nginx | nginx in the 2.5 image, configured with the robot's locations | Same paths |
| `qimessaging-json` and the JavaScript SDK | The robot's own files, from the robot image | The robot's code |
| `_ALAutonomousTablet` | The suite's own module, loaded as on a Pepper | The robot's code |
| Life's tablet rules | The robot image's `autonomy.cfg` | The robot's file |
| The link between head and tablet | A Docker network with the robot's addresses | Same addresses, so the same URLs work |
| The user's finger on the glass | Touches from a viewer in the browser, from `sim.tablet` or from a test's Playwright | Touch events in the page and the robot's touch signals |

### The robot's web server, in the 2.5 image

- **nginx from Ubuntu 14.04** (1.4.6; the robot's is 1.4.7), configured with the robot's locations above. There is no login, since the sim has no robot password.
- **The QiMessaging bridge on 8002.**
  - The bridge is the robot's `qimessaging-json`, with its JavaScript libraries (`/opt/aldebaran/var/www/libs/`). They are taken from the robot image at fetch time and pinned by SHA-256, as 2.8 takes `altactilegesture` ([container.md](../container/container.md), "Robot packages in the image"), and never committed. Reusing the robot image's files was agreed Dec 4, 2026.
  - Its three Python dependencies are installed from PyPI at the robot's versions.
  - Using the robot's exact code means pages see exactly the robot's JavaScript API and its quirks.
  - If the 2014-era dependencies do not install on the image's Python, a small bridge of our own replaces it, speaking the same socket.io 0.9 protocol (one handshake and four events).
- **Measured** (Dec 4, 2026, the 2.5 image, Ubuntu's `nginx-light` 1.4.6, which lacks the uwsgi and scgi modules): a page installed under the package store's `apps/<package>/html/` opens at `http://127.0.0.1:9566/apps/<package>/`; in Chromium its `QiSession` (`/libs/qimessaging/2/qimessaging.js`) calls `ALTabletService.robotIp()` and `ALMemory.getData` within 0.2 s, and receives `onJSEvent` when the tablet reports a page's event. The three dependencies run as pure Python.
- **Published on the host as `127.0.0.1:9566`**, as a robot's port 80 is on its network.
  - A developer opens `http://127.0.0.1:9566/apps/<package>/` in a desktop browser, as they would open a robot's, and the page's `QiSession` reaches the sim.
  - It is HTTP, not qi, so the single-port rule of the network layout (libqi's advertised endpoints) does not apply to it.
  - Absolute links to `198.18.0.1` do not work from the host, just as they do not from a laptop next to a robot.

### The tablet's link

- **A compose network with the robot's addresses.**
  - The 2.5 container is `198.18.0.1` on it and the `tablet` container `198.18.0.2`, as on a Pepper. The 2.5 container joins it only with its tablet (`docker/compose.tablet.yaml`, added to the compose files then): a Pepper with its tablet unplugged takes none of the link's addresses ([several-sims.md](../runtime/several-sims.md), "One tablet at a time").
  - The network's gateway moves to `198.18.0.254`; otherwise Docker gives the network's first address to its gateway.
  - The tablet loads `http://198.18.0.1/apps/...` as is, with no rewriting, and nginx's rule for the tablet's address applies unchanged. `robotIp()` answers `198.18.0.1`.
- **A second network of the 2.5 service.** The 2.5 service keeps its default network, on which it reaches the engines by name (`tts`, `perception`, `asr`: [container.md](../container/container.md), "Network layout"). The `tablet` container is on the tablet's network only.
- **If the range is taken.** `198.18.0.0/15` is reserved for network benchmarks, so it is normally free. Decided Dec 9, 2026 (open question 8):
  - What refuses the network is another Docker network on these addresses: Docker says "Pool overlaps". `NaoqiSim.start()` then fails with a `BootError` naming the addresses and the way out: remove that network, or run the Pepper with its tablet unplugged (`--no-tablet`).
  - A VPN or proxy using the range on the host does not stop Docker: inside Docker Desktop's virtual machine it is not seen, and on Linux the tablet's network is a narrower route than theirs. The robot's addresses keep working for the tablet, and only those addresses of the VPN are out of reach from the host while the sim runs.
  - So the routing fallback the first design had (the tablet mapping `198.18.0.1` to the head) is not built: it would answer a collision that is not met, at the price of a second way the tablet reaches its pages.
- **The tablet connects to the head**, as a Pepper's tablet does.
  - It connects to the hidden `_NaoqiSimTablet` service, on a port of the 2.5 container on that network, with the host link's framing ([devices.md](../host/devices.md), "The host link"). It retries every second until the head answers.
  - On each connection the head sends the tablet's whole state, and the newest connection wins. A failure to report the plugging (`ALMemory` busy) is logged; the head goes on accepting and serving the tablet.
  - The tablet's app says when it has just started (`booted`), at its first connection after its start or after being plugged back ("Unplugging the tablet").
  - The link is not qi: the tablet needs no libqi (whose Linux wheels are x86_64 only), so its container runs on the machine's own architecture.

### `ALTabletService` and `_NaoqiSimTablet`, added on 2.5

- **A C++ front over a Python core**, as `ALTextToSpeech`'s ([service-replacement.md](../container/service-replacement.md), "Task ids, `wait` and `stop(id)`: a C++ front"). A Python `ALModule`, what 2.5 loads our Python modules as, cannot declare qi signals, and a Python module's own `qi.Session` would serve the service on a port of its own, which a host reaching only published ports cannot use ([container.md](../container/container.md), "Network layout"). A C++ `ALModule` in `naoqi-service` is served on 9559 with the built-ins and can declare signals: the speech front's `languageTTS` and `_started` are served so on 2.5.
  - **The front, `ALTabletService`** (`naoqi_sim_tablet_front`, in the autoload with the other fronts), declares its members from one table, the tablet app's signatures (`naoqi_sim_tablet_api.txt`, beside the modules): each method, overloads included, with its exact parameter and return signature through the module's `qi::DynamicObjectBuilder` (`xAdvertiseMethod`), each signal likewise (`xAdvertiseSignal`). Each method is passed to the core as its name and arguments, and its answer converted to the declared return type. A signal is fired on the module's own object (`asObject().metaPost`) when the core asks, through one hidden method of the front.
  - **The core, `_NaoqiSimTablet`**, a hidden Python `ALModule` loaded by the loader as our other modules: the tablet's state, the answers, the link to the tablet, the ALMemory events.
  - **As measured** (Dec 4, 2026, the 2.5 image with `NAOQI_SIM_TABLET=1`, a fake tablet on the link): from the host over 9559, the service lists the table's 121 members with their signatures (`showWebview` `b()` and `b(s)`, `onTouchDownRatio` `(ffs)`, `getAvailableKeyboards` `[s]()`); calls are answered by the core, a call the tablet answers comes back in under 10 ms, and `onTouchDown`, `onTouchDownRatio`, `onJSEvent`, `onInputText` and `onPageFinished` reach a host client with their arguments. Two things the front and the shell do for it: a dynamic method gets the object ahead of the caller's arguments, and the core's text goes to the front as UTF-8 bytes (a Python 2.7 `unicode` from the link's JSON does not pass `ALProxy` as a string).
- **The table is the contract.** The same file drives the front's declarations and the core's coverage test: a member missing from the core fails the fast tier.
- **The whole contract above**:
  - every member with the robot's signatures and return types;
  - the deprecated members answering as a robot's do;
  - the ALMemory events raised where the robot raises them.
- **It holds the tablet's state** and the tablet draws it:
  - the view shown: idle in its `_setOpenGLState` state, the web view, an image, a video, an input dialog or an alert over them, or the screen off or asleep;
  - the web view's URL and whether it is shown;
  - the image and its background colour, and the video;
  - brightness, volume, language and keyboard;
  - Wi-Fi: connected, to a network named after the sim;
  - the touch scale factor.
- **Its calls go to the tablet, and its signals come from it.**
  - A call that changes the screen is sent to the tablet.
  - Where a robot's answer depends on the content, the answer is the tablet's: `loadUrl`, `showWebview(url)`, `showImage`, `preLoadImage`, `playVideo`, `getVideoPosition`. Whether and how long they wait is open question 1.
  - What happens on the tablet comes back as the robot's signals and ALMemory events: a page started, finished or failed, a touch, an event raised by a page, a console message, a video started or finished, the text typed in a dialog.
- **A tablet without Android.**
  - `_launchApk`, `_installApk`, `_installSystemApk` and `_isApkExist` answer `False`, `_listApks` and the versions answer an empty string, `_removeApk`, `_stopApk` and `_finishApk` do nothing, and the install signals are never raised. A Pepper whose Android packages are missing behaves the same.
  - `_startExtendedTabletService` answers `False`, and no extended service registers.
  - The maintenance members (`_restart`, `_wipeData`, `_updateFirmware` and the others) answer without effect.
  - The device's getters answer a fixed tablet: a model the app is built for (`LPT_200AR`), with a real one's values read on the robot (open question 2).
- **The idle screen and the language.**
  - `_setOpenGLState` and `resetTablet` change the idle screen.
  - **`resetTablet` takes the web view's page away**, as a Pepper's tablet does when Life resets it (`showBubblesView()` and `wakeUp()` reset it; "As measured"). The core sends the tablet the new state, then `unload`, and the tablet loads its blank page into the web view: the page it hid no longer runs `executeJS` nor answers through `ALTabletBinding`, and `showWebview()` without an address afterwards shows the blank page. A page loaded just before the reset is cut the same way, and one loaded after it stays: the link carries the head's messages in order and the tablet handles them one at a time. With `_enableResetTablet(False)` nothing is reset or unloaded. `hideWebview()` and `hide()` only hide the web view, which keeps its page, running (open question 1).
  - `setTabletLanguage` is kept in the state and not applied to the page, until open question 11 says what a robot's does. It answers True; a real Pepper whose tablet was already in French answered False to `setTabletLanguage("fr")` (Dec 7, 2026), and with that one answer it is not known what it accepts.
  - `getAvailableKeyboards` answers a real Pepper's two Android input methods, by their ids (`jp.co.omronsoft.iwnnime.ml/.standardcommon.IWnnLanguageSwitcher` and `com.android.inputmethod.latin/.LatinIME`, Dec 7, 2026), and `setKeyboard` takes one of them.
- **The core holds the tablet's side**, so that `ALTabletService`'s object is a robot's and nothing else. It also tells the host whether a tablet is connected (`NaoqiSim/Tablet` in ALMemory, [status-service.md](../container/status-service.md)).
- **Before the tablet's first connection** (its container not started yet), `ALTabletService` answers from its state. The calls that need the tablet answer as a robot's tablet that does not respond (open question 1). Once a tablet has connected, losing it takes the service away ("Unplugging the tablet").

### Unplugging the tablet

A Pepper's tablet provides `ALTabletService` itself, so when it drops (a cable, a crash, a restart) the service goes, and every caller is written for that: each Tablet box checks for the service. Decided Dec 9, 2026 (open question 7): the sim's tablet can be unplugged and plugged back while it runs, and the service goes and comes with it.

- **`sim.tablet.unplug()`** pulls the cable: the tablet closes its link and makes none until `plug()`; its screen goes dark and its page stops. Its viewers still show it, saying it is unplugged.
- **The service goes with the tablet.** The core knows whether a tablet is plugged (`plugged()`: served before the tablet's first connection, as at boot, then while one is connected). The front asks it five times a second and takes `ALTabletService` out of NAOqi's service directory when it is not, and puts it back when it is. So a caller finds no `ALTabletService` while the tablet is out, and a new object once it is back, as on a Pepper: an object taken before is gone with its tablet. `NaoqiSim/Tablet` turns false and true with it.
- **`sim.tablet.plug()`** puts the cable back: the tablet's app starts over, connects, and says it booted. The head starts the screen over from the idle screen, the tablet's settings kept (brightness, volume, language, keyboard, Wi-Fi, the touch scale), as a tablet that restarts keeps its Android settings and loses its pages. `plug()` returns once the robot is connected to it again and serves `ALTabletService`, which the front registers at its next look, within 0.2 s of the connection (`plug()` waits 0.5 s more).
- **The same for a tablet that restarts on its own** (its container restarted): it boots, and the head starts its screen over. A connection lost and found again without a boot keeps the screen, as before.
- `enabled: false` remains the tablet unplugged from the start: no container and no service at all.

### `_ALAutonomousTablet` and Life's transitions

- **The suite's own `_ALAutonomousTablet` is loaded** on a Pepper with its tablet, after the dialog as on a Pepper, against the sim's `ALTabletService`. It is the robot's module, so the tablet changes with Life as a robot's does: a page stays on screen while its activity runs and is cleared when it ends.
- **Life on 2.5 reads the robot image's configuration**, which calls the module, instead of the suite's, which does not.
  - The file is taken from the robot image at fetch time (`/opt/aldebaran/etc/naoqi/autonomy.cfg`, SHA-256 `694b9ee95297ed7c6de659d8be0460a4d297c2a1629f85938b88c17075df8108`) and installed at `~/.config/naoqi/autonomy.cfg`, as 2.8 does with a NAO's ([autonomous-life.md](../container/autonomous-life.md), "2.8: a NAO's Life configuration").
  - Its other differences are harmless on the sim: the `ALMood` subscription is conditioned on a real head's processor, and `mood` is not loaded on 2.5.
- **Its calls are logged** by the sim's `ALTabletService` (debug log), per mode and per transition. That record of what each Life transition does to the tablet is checked against a `qicli trace` on a Pepper (open question 2).
- **Life is `disabled` at boot**, the 2.5 sim's default ([autonomous-life.md](../container/autonomous-life.md)). The module is then not enabled. With `setup.life_on` the module is enabled as on a robot. Once Life has gone `disabled` from another state, the module takes the idle screen to its `disabled` state (0), which a real Pepper 2.5.10.7 shows as a dot in the centre of a dark screen, now and then with pink bubbles (seen Dec 7, 2026); the sim draws that. Life that starts `disabled` never goes there, and the screen would keep the tablet's default look (blue bubbles) on a robot whose Life is off: so the 2.5 entrypoint, with a tablet and Life off at boot, sets that state itself (`ALTabletService._setOpenGLState(0)`, after the robot's state, logged `tablet: the idle screen in Life's disabled state`). The head keeps it until the tablet connects. What a real Pepper's tablet shows after a boot with Life off is not measured.
- **With the tablet unplugged** (`enabled: false`), the module is not loaded, as its calls would fail.

### The screen, a `tablet` container

The screen is a Chromium that naoqi-sim drives with Playwright, headless, in a container of its own (Debian, Python 3.12, the machine's own architecture), like the speech, recognition and perception engines. It is the tablet: it runs from the sim's start to its stop, whether or not anyone watches. This was decided Dec 4, 2026, over a first draft in which the user's browser was the tablet: there, a page ran only while someone had it open, and two tabs were two tablets.

- **It stops when asked.** The driver is the container's PID 1, to which the kernel applies no default signal action: it handles `SIGTERM` and `SIGINT` itself, ending its link and Chromium, so `docker compose down` does not wait out its 10 s grace period and then kill it.
- **Chromium is started by the tablet with a DevTools port.**
  - The tablet's driver is one client of that port; a test's Playwright is another.
  - Site isolation is off (`--disable-site-isolation-trials --disable-features=IsolateOrigins,site-per-process`). With it, the web view's frame (another origin than the tablet's page) runs in its own process, and a client that connects later does not see it. The tablet's 2015 engine had no site isolation.
- **The screen is 1280×800**, with the tablet's layers in one page of ours:
  - the idle screen, with one look per `_setOpenGLState` state, the screen off and asleep, and a reaction to a touch. Its bubbles drift (15 to 40 pixels a second at the default pace, each its own way) and swell (about 4 s), drawn 6 times a second on a timer: motion of a few pixels a picture looks alive at a low rate, where the first drift, 3 pixels a second at most, looked still, and each frame drawn costs (Dec 9, 2026, on Apple silicon: about 1.5% of a core per frame a second to paint and composite with no GPU, as much again for the screencast while one runs). A timer, not a frame loop, which kept Chromium's compositor ticking 60 times a second even with nothing drawn. Only a touch's ripple runs at the display's pace, for its 0.6 s. Each state its colour, brightness and pace, so a still frame tells it too: neutral grey-white, the excited states brighter, larger and faster. First drawn 15 times a second on a frame loop, which cost the container about 30% of a core with nobody watching;
  - the web view, a frame standing in for the tablet's web view, which is a top-level mobile web view on a 1280×800 screen at a density of 0.75: a page sees a device of 1707×1067 CSS pixels, and the engine applies the page's viewport line before laying it out. Inferred from the robot's description of the touch factor ("the viewport is 1707 × 1067"), the factor itself (1.34, 1707 / 1280), and a page whose zoom computed from `screen.width` (1707 / 1280 = 1.334) matches its hand-written 1.335; not measured on a robot (open question 3). The frame copies that model:
    - **Its size, from the page's viewport line.** A browser never applies the line in a frame (nor, on the desktop, in a top-level page), so the frame is sized from it: one set of rules in the shell, Chromium's for a mobile web view on a device 1707 wide. `width=<n>`, or `device-width` (1707); `initial-scale` alone asks 1707 divided by it, held within `minimum-scale` and `maximum-scale`; both a width and a scale, the wider of the two; widths held to 1 to 10000, scales to 0.1 to 10; no line, or a line that asks no size, 1707. The frame is that wide, its height the screen's 16:10 (800 for 1280), scaled to the screen's 1280.
    - **From the page's first script.** The driver, which fetches every page the web view loads (to drop a site's refusal to be framed), reads the line from the page's HTML (its first 64 KiB, comments left out) and sizes the frame before handing the page over, so a script that measures the window while the page loads reads the page's own size, as on the tablet. Sized after the page had loaded, a page read the size of the page before it until half a second after its `load` (measured Dec 10, 2026). The script the driver puts in every frame also tells the shell the line's text when a script writes or changes it, and once the document is parsed: a line a page's script changes relays the page out, as on the tablet, and a page that was not fetched (`data:`) is sized once parsed.
    - **The device a page sees.** `screen.width` and `availWidth` 1707, `screen.height` and `availHeight` 1067, `outerWidth` and `outerHeight` 1707 and 1067, `devicePixelRatio` 0.75 (a page's zoom never changes it), set by the frame script in each frame of the web view, where the browser gives its 1280×800 window and 1. Some pages set their zoom from `screen.width` (`initial-scale` = `screen.width` / 1280); with 1280 they got 1 and showed at three quarters of the screen (Dec 10, 2026). Each frame has its own, so the shell, the image view and the idle screen keep 1280×800 and 1.
    - **A touch in a page** is reported in the screen's pixels from the page's own width (1280 over `innerWidth`).
  - the image, letterboxed on the background colour, with GIFs animated;
  - the video player;
  - the input dialog and the alert, over the rest.
- **Pages get what the tablet's web view gives them**, through Playwright, in any page including the internet's:
  - `ALTabletBinding`, defined before the page's own scripts (an init script);
  - `executeJS`, run in the page;
  - the console relayed (`onConsoleMessage`);
  - the page's start, end and failure seen;
  - a site's refusal to be framed lifted (its response headers dropped), since the tablet's web view is no frame.
- **Touches** come from the viewers, from `sim.tablet` and from a test's own Playwright, in the tablet's 1280×800 pixels.
  - The page receives them as touch events: a mouse in a viewer is a finger on the tablet.
  - They are seen in the tablet's own page, by listeners ahead of the page's, not where they are sent from. So whatever touches the tablet, the head gets `onTouchDown`, `onTouchMove` and `onTouchUp` in the view's coordinates (the web view's scaled by the scale factor), `onTouchDownRatio` with the view's name, and the deprecated `onTouch`.
  - A drag on the tablet's own views (the idle screen, an image, a video) is never taken as a pan, so each move is reported. In a page, where the browser may pan, a cancelled pointer is reported as the finger's up.
  - Keys typed in a viewer go to the page or to the input dialog.
- **Images** are drawn in the image view on the background colour. A paused GIF shows the frame it was on, drawn over it until it is resumed.
- **Videos play in the tablet** in H.264 and AAC, as the tablet's documentation asks for. That takes Debian's Chromium, built with those codecs, rather than Playwright's own, built without. Their sound plays on the host ("The tablet's sound", below).
- **Built, verified and waited for** with the other engines, by `fetch-and-build-images` and `NaoqiSim.start()`. A healthcheck says Chromium is up. The container is started only for a Pepper with its tablet.

### The tablet's sound

A Pepper's tablet has its own loudspeakers: a video's sound, and whatever a page plays (an `<audio>`, Web Audio), comes from them, at the tablet's volume (`setVolume`, 0 to 15), not the robot's. Decided Dec 9, 2026 (open question 6): the sim plays it.

- **Chromium plays into PulseAudio** in the `tablet` container: one null sink, the tablet's loudspeakers, which nothing plays to a device. The driver reads its monitor, 48 kHz stereo, 20 ms at a time (`parec`).
- **It goes to the host's audio output as the `tablet` stream** ([audio-output.md](../host/audio-output.md)), mixed with the robot's speech and sounds: the user hears the tablet where they hear the robot, and the robot's microphones hear it too, as a Pepper's hear its tablet beside them.
- **Only while it sounds.** The stream opens at the first chunk that is not silence and closes after half a second of silence, so a tablet that plays nothing holds no stream open and the mix is not kept running.
- **At the tablet's volume.** The stream's gain is the tablet's volume over 15 (10 at boot, two thirds); `setVolume` changes a playing stream from its next tick. The robot's own volume does not change it, as on a Pepper.
- **No audio output, no sound**: a tablet that cannot reach it plays silently and tries again at its next sound.
- **A restarted tablet gets its sound back.** A container that restarts keeps what its PulseAudio left (a pid file, a runtime folder), which stops a new one from starting: the driver clears them first. If PulseAudio still does not start, the tablet runs silent rather than not at all.

### The viewer

- **A page the tablet serves**, published on the host as `127.0.0.1:<tablet.port>` (9565 by default).
  - It shows the tablet's screen in a bezel, scaled to the window, from Chromium's screencast: a JPEG frame each time the screen changes.
  - The screencast runs only while someone uses its frames, a viewer or the sim window: each of its frames is captured and encoded, watched or not. It starts with the first watcher, with a picture of the screen at once (it may have changed while nobody watched), and stops 5 s after the last one leaves, so a viewer that reloads or the window between two requests does not restart it. A watcher that comes before the browser is driven (a viewer page left open across a restart reconnects at once) waits for it; a start that fails leaves the screencast off, for the next watcher to start, never marked on with no frames coming.
  - The tablet keeps the last frame for a viewer that connects while nothing changes.
  - The mouse, touches and keys are sent back.
  - It is fine for pages, images and dialogs; a video is less smooth than in a desktop player.
- **Any number of viewers, one tablet.** Each sees the same screen and any can touch it; a page runs once, in the tablet. Closing every viewer changes nothing for the robot.
- **On `127.0.0.1` only by default**, with the controls' guards against other sites' requests ([controls.md](../host/controls.md), "Local only"), since the tablet obeys whoever reaches it. The tablet's server checks each request:
  - its `Host` must be this machine's own name for the port (`127.0.0.1` or `localhost`), which a site's own name pointing at `127.0.0.1` is not;
  - a request that changes something (a `POST`, the viewer's WebSocket) must come from no page or from the viewer's own (`Origin`);
  - a `POST`'s body must be JSON, which another site's form cannot send without the browser asking.

  The container's own requests (Chromium loading the shell, the healthcheck) come from `127.0.0.1` inside it and pass.
- **Shared on the network, opted into** (`tablet.share`): another machine, or a real touch tablet beside the user, watches and touches the tablet. Decided Dec 9, 2026:
  - the viewer is published on every address of the machine, and naoqi-sim prints its address there;
  - it has no login, so each run draws a token, and every request needs it: in the address's query (the viewer's page, which keeps it in a cookie), the cookie or a header (`sim.tablet`'s requests). The `Host` is not checked, since the viewer is reached by the machine's address; the `Origin` and JSON checks still apply;
  - the DevTools port is never shared: it is the browser's whole control.
- **The controls page links to it**, when the robot has a tablet ([controls.md](../host/controls.md)).

### In the sim window

naoqi-viewer's window is MuJoCo, with no web engine, but it can show pictures: its camera display already draws each head camera's images in the window ([viewer.md](../host/viewer.md), "The camera display"). Decided Dec 9, 2026 (open question 5): the window shows the tablet's screen **on the robot's own tablet**, in the sim only.

- **On the robot's chest, not beside it.** naoqi-viewer's Pepper has a display over its tablet's screen, kept with Aldebaran's meshes and laid at load on the tablet drawn (naoqi-viewer's `screen.md`, from its commit `8748114`). The window shows what the robot shows, in a demo or a recording, where a separate picture would only repeat the browser viewer, which stays the place to watch closely and touch the tablet.
- **From the tablet's own frames.** naoqi-sim asks the tablet for its screen each time it changes (`/api/frame`, waiting up to a second for a frame newer than the last; the tablet sends none while its screen is still), at the window texture's 640 × 400, as raw RGB the tablet decodes from its screencast (straight at half size, libjpeg's own scaling: a third of a full decode's time), and sends it to the window (`NaoqiViewer.set_screen`). At most 6 pictures a second, whatever the tablet's own rate: every frame of the idle screen, and a page or a video at a rate the small picture in the window needs. Measured Dec 9, 2026, on Apple silicon, the tablet container in % of one core: the idle screen 12 with nobody watching, 19 with the window at 3 a second, 21 at 6; a page redrawn 30 times a second 32, 41 at 3 or 6, 54 at 10. Most of a watched tablet's cost is the screencast itself (Chromium encoding each frame, Playwright relaying it), paid at the page's rate whatever the window takes; the window's own share, the decode and the copy, is a few percent. naoqi-sim's forwarding stays under 1%. A still tablet sends none.
- **The window only, unless turned off.** `tablet.window: false` leaves the robot's tablet blank in the window ("On the host", below). A headless viewer gets no picture, and the head cameras' renders show none: the robot's cameras never see its own chest.
- **Never from a real robot.** NAOqi offers no picture of a tablet's screen; only `adb shell screencap`, through the head, a few megabytes a picture on the tablet's slow processor, which would slow down the tablet the robot is using.

### On the host

- **Config**: a `tablet` block, `{ "enabled": true, "port": 9565, "open": false, "share": false, "window": true }`.
  - `enabled` defaults to true on a Pepper, whose tablet is part of the robot, and false elsewhere; true on a NAO is a `ConfigError`.
  - `enabled: false` on a Pepper is a Pepper whose tablet is unplugged: no `tablet` container, no `ALTabletService` and no `_ALAutonomousTablet`, as on a robot whose tablet is disconnected, the case every Tablet box handles. The head's web server still serves `/apps/`.
  - `port` is the viewer's.
  - `open` opens the viewer in the default browser once the robot is ready, as the controls' `open` does ([controls.md](../host/controls.md)). `naoqi-sim run --tablet` sets it.
  - `share` puts the viewer on the network with a token ("The viewer", above).
  - `window` shows the tablet's screen on the robot in the sim window ("In the sim window", above). `false` keeps the window and the tablet without it, for a run that wants neither the picture nor its cost (the window watches the tablet, so its screencast runs as long as the window is open).
- **`NaoqiSim`**:
  - Step 1 checks that the viewer's port and the web server's 9566 are free, along with the others.
  - `tablet_url` is the viewer's address (`None` without a tablet), with its token when it is shared. It is logged at start and printed by `naoqi-sim run`, and the controls page links to it.
  - `tablet_network_url` is the shared viewer's address on the network, this machine's address there with the token (`None` unless `share`). It is logged and printed too.
- **`sim.tablet`**, for Python and the tests, works over the tablet's HTTP API on the viewer's port, with no browser and no Playwright on the host:
  - `state()`, what the tablet shows;
  - `screenshot()`, an RGB array, 1280×800;
  - `touch(x, y)`, a tap, and a drag;
  - typing text;
  - waiting until something is shown;
  - `unplug()` and `plug()`, the tablet's cable ("Unplugging the tablet").
- **A test's own Playwright**, for what `sim.tablet` does not do: locators, `expect`, reading and clicking the page's elements.
  - The tablet's Chromium serves the DevTools protocol, published on `127.0.0.1:9567` only (it is the browser's whole control). `sim.tablet.cdp_url` gives its address.
  - A test connects with `chromium.connect_over_cdp(sim.tablet.cdp_url)`, takes the tablet's page, and works in the web view's frame (`page.frame_locator(...)`, or `sim.tablet.web_frame(browser)` to get it).
  - It needs only the `playwright` Python package on the host, with no browser download, since it drives the tablet's. The package is in the dev dependencies for the live tier and in an extra for other projects' tests.
  - A click from it is a touch like any other, and the head gets its signals.
  - Its `tap()` is refused: touch is an option of the tablet's own context, which another client does not know. Tests click, or call `sim.tablet.touch`.

### Known differences from a Pepper

- **A current Chromium, not the tablet's 2015 Crosswalk on a slow processor.** A page that relies on that engine's quirks, or is too heavy for the tablet, is not caught by the sim.
- **No Android.** Android packages, the Android launcher (`_launchApk("jp.softbank.rb.rald")`) and the tablet's own settings do not exist. The members that use them answer as for a tablet with nothing installed.
- **The idle screen is our own drawing**, in the robot's states, drawn 6 times a second where a Pepper's moves smoothly.
- **The tablet's language** is kept and not applied to pages (open question 11).
- **The tablet's sound comes from the robot's loudspeakers' place**, mixed with its voice, where on a Pepper it comes from the tablet's own, a little lower on its chest.
- **The web view's device is imitated from outside the engine** ("The screen, a `tablet` container"): CSS media queries on `device-width` and `device-height` still see the browser's 1280×800, and the user agent is the current Chromium's on Linux, not the tablet's Android web view (open question 4). A page's viewport rules are Chromium's as the sim applies them, inferred, not measured on a tablet (open question 3).
- **The web view's blank page** is `about:blank`, white, where a Pepper's is its own `none.html`, grey.
- **Life's reset comes sooner after an activity is named.** On a Pepper, `showBubblesView()` came about 30 ms after `AutonomousLife/NextActivity` named an application started from the main dialog, and about 1.5 s after it when the application said a sentence first; on the sim it comes about 3 ms after, the sim's speech having nothing to wait for. A page an application loads right after `NextActivity` names it can be cut on a Pepper and stay on the sim.
- **A drag a page pans** ends, for the head, where the pan began: Chromium cancels the pointer there, while Android reports the finger's moves and up whatever the page does with them.

### Options set aside

| Option | Why not |
| --- | --- |
| The user's browser as the tablet (a page that is a QiMessaging client of the head) | A page runs only while someone has it open: an application waiting on its page (a page raising an event as it loads, a video's end) stalls with no viewer, in CI and in a headless script alike. And two tabs are two tablets, each running the page. First draft, replaced Dec 4, 2026 |
| Running the robot's own tablet app in an Android emulator | Its web view is Crosswalk for 32-bit ARM only, built for Android 5.1. An ARM emulator for it does not run inside Docker on macOS, and it would need the tablet's launcher app and system around it. The fidelity it would buy (the old engine) is not worth a second virtual machine |
| Registering `ALTabletService` from the tablet, over qi, as a Pepper's tablet does | Clients in the 2.5 container's other processes (package services, the QiMessaging bridge itself) cannot reach a service registered from outside it ([service-replacement.md](../container/service-replacement.md), "Calling services registered on the host"), and the tablet would need libqi |
| A host-registered Python service opening the user's browser on each `loadApplication` (as a 2015 open-source emulator for NAOqi 2.4 did) | No screen state, no touches, no binding, no signals; and each call opens a new tab |
| Chromium in the 2.5 image | Ubuntu 14.04 is too old for a current Chromium, and the image is x86_64 where the tablet can run native |

### Steps

1. **The web server**: nginx, the bridge and the JavaScript libraries in the 2.5 image, published on 9566. Exit: an installed package's page opens in a desktop browser from the sim, and its `QiSession` calls `ALTextToSpeech.say`.
2. **`ALTabletService` and `_NaoqiSimTablet`**, against a fake tablet in the fast tier. Exit: every call answered and every signal raised as specified, with the fake tablet's reports.
3. **The tablet and its viewer**: the `tablet` container, the tablet's network, the viewer, the idle screen's states, the config block, `--tablet` and `sim.tablet`; `_ALAutonomousTablet` loaded, and Life on the robot image's configuration. Exit:
   - a Choregraphe application with Show App, Show Image, Play Video and Tablet Touch runs on the sim as on a Pepper, its page shown in a viewer and a touch received;
   - with Life running, a page stays while an activity runs and is cleared when it ends, as on a Pepper.
4. **The live tier**: what only the running tablet can show (below, "Tests"). It uses the live tier's own packages:
   - `naoqi_sim_test_tablet`: the content (a page, an image, an animated GIF and a video, all of our own) and an application doing what Choregraphe's tablet boxes do.
   - The launcher activity of the Life scenario, for an activity Life starts for a person.

   A launcher's menu (a page that lists the applications and starts them) is the launcher's to test, with the same means: a `NaoqiSim` on 2.5, `PackageManager.install`, `sim.tablet` and Playwright over `cdp_url`. The live tier checks the features it relies on: a touch on the idle screen (`onTouchDownRatio` naming `OpenGLActivity`), a page's `QiSession`, and Life clearing the tablet when the activity ends.

   Steps 1 to 4 are built.
5. **Later**: what the dialog and basic awareness do with the tablet, the tablet's language applied to pages. The tablet's sound, its unplugging and the tablet in the sim window are built (Dec 9, 2026).

### Tests

- **Fast tier**:
  - `ALTabletService`'s answers and signals against a fake tablet speaking the link's protocol: each method with its signature and return type, each report, a reconnect resending the state, no tablet connected;
  - the link's framing, Python 2.7 against Python 3;
  - the tablet's driver against a fake page where Playwright is not needed;
  - the viewer page loading nothing external;
  - the config's refusals and defaults, and the ports checked.
- **Live tier, 2.5**: only what needs the running tablet (Chromium, the screen, NAOqi's own modules), each feature once, called over qi as an application calls it and checked on the screen (its state, a screenshot, a test's Playwright over the DevTools protocol) and by the signals a client receives. Every member's answer, the state it leaves and the settings that do not reach the screen (volume, keyboard, Wi-Fi, an alert's state, the idle screen's state numbers) are the fast tier's.
  - **Pages**:
    - a page from an installed package, with its loading signals and console, read and clicked with Playwright, `ALTabletBinding.raiseEvent` as `onJSEvent`, its `QiSession` through the robot's web server, and `executeJS`;
    - `loadUrl` then `showWebview()`, `reloadPage`, `hideWebview`;
    - a page with the documentation's viewport line laid out on 1280×800, a box of that size filling the screen, and the same page without the line on 1707×1067, the box on three quarters of it;
    - a page's device (`screen` and outer size 1707×1067, `devicePixelRatio` 0.75) and the shell's (1280×800, 1), and a page that sets its zoom from `screen.width` filling the screen;
    - a page reading its own size from its first script to its `load`, after a page of the other size;
    - the viewport rules, each case of a line a script writes;
    - a page that does not load (`onLoadPageError` with Android's code).
  - **Touches**:
    - a tap and a drag on the idle screen: down, moves and up, in the screen's pixels, the view named `OpenGLActivity`;
    - a touch on a page, in its CSS pixels, the view named `BrowserActivity`.
  - **Images and video**:
    - an image on the background colour, then hidden;
    - an animated GIF paused and resumed, seen on the screen;
    - a video's length and position, held when paused, then stopped.
  - **The input dialog**: typed into from `sim.tablet` and answered.
  - **The screen**: dimmed by the brightness and in sleep, black when turned off, back on `wakeUp`.
  - **Life**:
    - its transitions through `_ALAutonomousTablet`;
    - Life's reset taking the page away: the hidden page no longer answers `executeJS`, and `showWebview()` without an address shows the blank page; a page `hideWebview()` hid still answers;
    - a page an activity shows staying until its end, with the launcher activity Life starts for a person. Shown once the activity runs, not before its start (the race above);
    - a switch of activity with one focused (`switchFocus`): a page shown before it hidden, a page shown once that is done kept while the new activity runs. Not shown as soon as `NextActivity` names it: the rule comes a few milliseconds later, and a loaded runner can deliver it after the page.
  - **An application**: the Choregraphe application of `naoqi_sim_test_tablet`, start to end:
    - Show App, then a touch on its page raising the event it waits for;
    - `executeJS`;
    - Show Image;
    - Play Video, to its end;
    - Tablet Touch.
- **What is absent**: `ALTabletService` leaves the absent list of `tests-e2e/test_absent_live.py` for a Pepper with its tablet, and stays on it on 2.1, 2.8 and a Pepper whose tablet is unplugged.

### As measured

A spike, Dec 4, 2026, on Apple silicon (OrbStack), with Debian's Chromium 156 driven over the DevTools protocol by Playwright 1.49.1. The head was an nginx with the robot's `/apps` locations.

**Network and page**:
- The `198.18.0.0/24` network works with the gateway moved to `.254`.
- A page in the web view sees `innerWidth` 1707 and `innerHeight` 1067 without a viewport line. Dec 10, 2026: with the documentation's `width=1280` it saw the same, the frame ignoring the line, and a page of 1280×800 showed at three quarters of the screen, white around it; since then the frame applies the line ("The screen, a `tablet` container"): 1280 and 800, from the page's first script.
- `ALTabletBinding` is defined before the page's scripts, and `raiseEvent` reaches the driver.

**Video**: `canPlayType` says `probably` for H.264 with AAC, and a 720p MP4 plays, with `playing` and `ended` firing.

**Screencast**:
- 30 frames a second while a video plays, none while nothing changes.
- A touch from a viewer shows on it about 20 ms later (median 21 ms, from 13 to 41).

**A test's Playwright**:
- It connects in under 0.1 s.
- The frame's locators, `click`, `expect` and `evaluate` work.
- A click is reported as a touch, and disconnecting leaves the tablet running.

**Cost**: idle, 0.6% of a core and 360 MB; 35% while a 720p video plays. The image is about 1.6 GB.

**The live tier on 2.5**, Dec 4, 2026, images built from the branch: 142 passed (the tablet's seven tests among them: a page shown, read and clicked with Playwright, `onJSEvent`, a touch, a screenshot, an image, an input dialog answered, the web server, Life clearing the tablet), the install test passing once run with its image data.

**The built tablet**, Dec 4, 2026: the 2.5 image and the `tablet` container (Chromium 156) on the robot's link, driven from the host over qi and `sim.tablet`:
- the tablet connects to the head while NAOqi is still booting, and the head sees it (`NaoqiSim/Tablet`);
- `showWebview` of an installed package's page shows it; the test's own Playwright, over `cdp_url`, finds the page in the web view's frame and reads it;
- a touch from `sim.tablet` on a page arrives as `onTouchDown` in the page's CSS pixels (857.6, 804 for the screen's 640, 600), with `onTouchDownRatio` naming `BrowserActivity`;
- `showImage` answers `True` and raises `onImageLoaded`; the screenshot shows the image;
- Life, from `disabled` to `solitary`, turns `_ALAutonomousTablet` on and brings the idle screen back over the page; back to `disabled`, it turns the module off and the idle screen takes its `disabled` state (0).

**The live tier's tablet tests**, Dec 5, 2026, on the 2.5 sim:
- The test application ran start to end as on a Pepper:
  - `loadApplication` and `showWebview`;
  - a touch from `sim.tablet` on its page, arriving as `onJSEvent`;
  - `executeJS`;
  - `showImage`;
  - `playVideo` of a 6 s H.264 and AAC clip, ending with `videoFinished`;
  - `hide`, then a touch on the idle screen as `onTouchDown` in the screen's pixels.
- **Life and an activity**: with the robot's Life configuration, an activity's start leaves the page on screen, and the idle screen comes back when the activity ends and Life is `solitary` again. That holds whether Life started the activity for a person (the launcher activity) or a client did (`switchFocus`). `getCurrentLifeActivity` names the focused activity.
  - Dec 7–8, 2026, on a real Pepper 2.5.10.7, **Life's reset takes the page away**: after it, the page it hid no longer answers as itself through `executeJS` and `ALTabletBinding`; a page loaded 0.05 s before the reset is cut, and the web view shows its blank page (`none.html`); one loaded after it stays; and `showWebview()` without an address shows the blank page, not the page before. An application can therefore ask its page whether it is still on screen. On the sim, before Dec 10, 2026, the hidden page stayed loaded and kept answering, so such an application took its page for shown: since then the reset unloads it ("`ALTabletService` and `_NaoqiSimTablet`").
  - Dec 7, 2026, against a real Pepper 2.5.10.7: that start is one with no activity focused. Started while another is focused (`switchFocus`), Life calls `showBubblesView()` about 3 ms after naming it in `NextActivity` on the sim (30 ms on the robot, after a half-second wait for the speech to reset that the sim's speech does not need): a page shown before the switch is hidden, one shown on `NextActivity` stays, on both.
  - `_ALAutonomousTablet` also logs "Error when displaying applications: Cannot find service 'ALRALManagerModule'", the Android launcher's, which the sim does not have. The idle screen comes back all the same.
- **A drag**: Chromium takes a finger's drag as a pan and cancels the pointer, so the moves after it are lost. The shell's views allow no pan, so a drag on the idle screen, an image or a video reports every move and its up where the finger left. In a page, a cancelled pointer is reported as the finger's up, where it last was.
- **A paused GIF**: the screen shows the frame it was on, until `resumeGif`.
- **For a launcher**, measured with a menu page of our own, not kept:
  - `PackageManager.packages()` gives each package's `langToName`, its `supportedLanguages`, and its `behaviors`, each with its `path` (`.` for the package's root) and `nature`.
  - Life names an activity `<package>/<path>`. A bare uuid is refused with "Invalid format: No / in activity name".
  - A page of 1707 × 1067 CSS pixels fills the 1280 × 800 screen, so a box from Playwright is scaled by 1280 / 1707 for a `sim.tablet` touch; on a page whose viewport line asks `width=1280`, by 1.
  - `switchFocus` to an application whose manifest does not support the robot's language raises "Cannot switchFocus to: <package>/.: permission violation(s): language", and nothing gets the focus.

**A real Pepper's applications**, Dec 9, 2026: a Pepper's store applications and a curated set prepared for Pepper, installed on the 2.5 sim and started as Life starts them, with the robot awake:
- **The tablet is not what fails.** Every application with pages showed them, through Choregraphe's Tablet boxes and its own code (`loadApplication`, `showWebview`, `showImage`, `playVideo`), with the parameters the application adds to the address. Pages connected over QiMessaging 1.0 and 2, read ALMemory and called services. No member of `ALTabletService` was missing or answered otherwise than an application expected.
- **What fails is the robot around the tablet**, each in its own spec: package services that need a Python module a Pepper's system has ([container.md](../container/container.md), "Robot software in the image"), and services or devices the desktop suite lacks.
- **A page's own mistakes show as on the robot**: a file its package lacks is a 404 from the robot's own nginx configuration, a package without `index.html` a 403.
- **Screens that are Android applications** (a package carrying APKs it installs and launches on the tablet, with an HTML loading page only) show that page and stop there, as on a tablet with nothing installed: out of the sim's reach by design ("Options set aside").
- **The robot's settings web page**, a store package of its own, is a web application over QiMessaging 1.0 for a desktop browser at the robot's address. Served by the sim's nginx under `/apps/`, it loads and connects. Without `ALSystem` it stopped there; with it ([system.md](system.md)) it reaches its first-run wizard and reads and writes its preferences, and stops at `ALStore`, which the store's own package provides and which waits, through the package's other services, for `ALConnectionManager`, a service the desktop suite lacks (open question 10).

## Specs this changes when it is built

- [autonomous-life.md](../container/autonomous-life.md): the robot's Life configuration on 2.5, and `ALTabletService` no longer failing.
- [container.md](../container/container.md): the web server and robot files in the 2.5 image, the tablet's network, `_ALAutonomousTablet` in the autoload, and open question 4.
- [config.md](../runtime/config.md): the `tablet` block.
- [api.md](../runtime/api.md): `tablet_url`, `sim.tablet` and the ports.
- [cli.md](../runtime/cli.md): `--tablet`.
- [controls.md](../host/controls.md): the link to the viewer.
- [status-service.md](../container/status-service.md): `NaoqiSim/Tablet`.
- [service-replacement.md](../container/service-replacement.md): the added modules.
- [testing.md](../testing/testing.md) and [ci.md](../testing/ci.md): the `tablet` image and Playwright.
- [_versions.md](../_versions.md) and the matrix in `docs/reference/versions-and-robots.md`.

## Open questions

Deferrals: each is a detail within the design, to read on the real Pepper 2.5.10.7 (from Dec 7, 2026) or to decide when its step comes, not a change to the design:

1. **The answers and their timing**:
   - whether `loadUrl`, `showWebview(url)`, `showImage` and `playVideo` wait for the content, and how long for a URL that does not answer;
   - the order of `onPageStarted`, `onPageFinished` and the call's return;
   - `onLoadPageError`'s codes;
   - the values of `version()` and `getWifiStatus()`, and brightness and volume at boot;
   - what `hideWebview`, `hide` and `resetTablet` show, and what they do to the web view's page: after Life's reset a Pepper's old page no longer answers ("As measured"), but whether it was unloaded to the blank page or only stopped, and whether the blank page answers `executeJS`, is not measured; the sim unloads it to its blank page, which does answer. `hideWebview` and `hide` keep the page, running, on the sim; a robot's is not recorded.
2. **The whole object and its callers**:
   - `ALTabletService`'s members as a robot lists them (`qicli info --show-doc --hidden ALTabletService`), with the device getters' values;
   - which NAOqi modules call which members (`qicli trace` of `ALTabletService`, `_ALAutonomousTablet` and `ALRALManagerModule`, the 2.5 launcher's service), while Life changes state, an application starts and stops, the stop gesture runs, the robot sleeps and the tablet is touched;
   - what `_finishApk` is, since `_ALAutonomousTablet` calls it and the app does not declare it;
   - whether `ExtendedTabletService` is registered, before and after `_startExtendedTabletService`.
3. **The page's geometry and binding**:
   - the web view's `window.innerWidth` and `innerHeight`, `screen.width` and `screen.height`, `outerWidth` and `outerHeight`, `devicePixelRatio` and user agent, read in a page's head, once parsed and once loaded, with no line, `width=1280`, `width=device-width`, `initial-scale=1.335`, a width and a scale together, and `minimum-scale`/`maximum-scale` (the sim's values, inferred: "The screen, a `tablet` container"; a robot's win);
   - the coordinates `onTouchDown` gives on the web view, an image and the idle screen;
   - what `ALTabletBinding` holds besides `raiseEvent` (`Object.keys`), whether a page sees `Naoqi`, what `getToken` returns and what `closeWindow` does.
4. **The tablet's user agent**: whether the tablet's Chromium should say it is the robot's browser, since some pages may test for it.
5. **The tablet in naoqi-viewer** (settled Dec 9, 2026: on the robot's own tablet, from the tablet's frames, in the sim's window only; "In the sim window").
6. **The video's sound** (settled Dec 9, 2026: the `tablet` stream of the audio output, at the tablet's volume; "The tablet's sound").
7. **Unplugging the tablet while the sim runs** (settled Dec 9, 2026: `sim.tablet.unplug()` and `plug()`, the service going and coming with the tablet; "Unplugging the tablet").
8. **The tablet's network on the user's machine** (settled Dec 9, 2026: a clear error when another Docker network takes the addresses, no fallback; "The tablet's link").
9. **A viewer elsewhere** (settled Dec 9, 2026: `tablet.share`, with a token per run; "The viewer").
10. **The robot's settings page** (`/`, the robot image's `robotsgate`): taken from the robot image as the bridge is, once it is known what it needs of the head to work. Its store package needs `ALSystem` (built, [system.md](system.md)) and `ALStore`, which waits for `ALConnectionManager` (Dec 9, 2026, "As measured"): it waits for those services, not for the web server.
11. **The tablet's language**: after the language is changed in the robot's settings page, the tablet's locale (`persist.sys.locale` and `persist.sys.language` through `adb`) and the web view's `navigator.language` and `Accept-Language`. That says whether the sim's tablet should follow `setTabletLanguage` or the robot's language.
12. **The idle screen in each state**:
    - filmed on a Pepper in each of Life's states (`disabled`, `solitary`, `interactive`, `safeguard`), during the stop gesture and sleep, and touched;
    - which state a Pepper shows with Life disabled (settled Dec 7, 2026: a dot in the centre, now and then pink bubbles, which the sim draws).
13. **Touch from the web view**: whether `onTouchDown`, `onTouchMove` and `onTouchUp` come from a page without `enableWebviewTouch` (deprecated), and which view `onTouchDownRatio` names on the idle screen.
