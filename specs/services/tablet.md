---
code: []
tests: []
---

# Tablet

**Status:** Draft

## Purpose

A Pepper's tablet on the 2.5 sim. Applications and scripts written for a Pepper show their content on its tablet (web pages from the application's `html/` folder, images, videos, input dialogs) and react to it (touches, events raised by the page's JavaScript, pages calling NAOqi through QiMessaging). The desktop NAOqi 2.5 has none of it: the suite has no `ALTabletService` and no web server, so on today's sim a Show App box logs "Couldn't find tablet service" and a page has nowhere to load from.

This spec gives the sim the three parts a Pepper has: `ALTabletService` with a Pepper's API, the robot's web server that serves applications' pages and QiMessaging to them, and a screen the user looks at and touches, in their browser. An application runs unchanged, and its content shows as on a robot.

**2.5, Pepper only.** A NAO has no tablet; a config with a tablet on a NAO is refused.

## How a Pepper's tablet works

From the 2.5.10.7 robot image (the one the sim's 2.5 image data already pins) and the 2.5 documentation the suite ships (`share/doc/`), read Dec 4, 2026; what is still to measure on a real Pepper is in the open questions.

- **The tablet is a separate Android device**, wired to the head; the head is `198.18.0.1` on that link, the tablet `198.18.0.2`. `ALTabletService.robotIp()` gives the head's address as the tablet sees it, and applications build their URLs from it (`http://198.18.0.1/apps/<package>/...`); the documentation's examples hard-code it.
- **The tablet provides `ALTabletService` itself.** Its app, the robot package `j-tablet-browser` 3.3.24 ("Android application using QiMessaging Java bindings to provide a 'TabletManager' NAOqi module. Its main activity provides a web widget", its manifest says), registers the service with NAOqi over qi; the robot image has no implementation of it. The service exists while the tablet is connected, and callers are written for its absence (every Tablet box checks for it).
- **The head serves the pages.** nginx 1.4.7 on port 80:

  | Location | What it serves |
  | --- | --- |
  | `/apps/<package>/<path>` | `<path>` in the installed package's `html/` folder (`PackageManager`'s apps folder); `/apps/<package>/` is its `index.html` |
  | `/libs/qimessaging/1.0/qimessaging.js`, `/libs/qimessaging/2/qimessaging.js`, `/libs/qi/2/qi.js` | The JavaScript SDK, three generations, each bundling the socket.io 0.9.11 client |
  | `/libs/qimessaging/<version>/socket.io/` | Proxied to `qimessaging-json` on `127.0.0.1:8002`: a Python 2 service (tornado 3.1.1, TornadIO2 0.0.3, simplejson 3.3.0) that opens one qi session to `tcp://127.0.0.1:9559` per page and relays calls, replies, signals and properties as socket.io events, namespaces `1.0` and `2` |
  | `/` | The robot's settings page; `/advanced`, `/licenses`, `/version` |

  The tablet's address gets the JavaScript SDK freely; any other client needs the robot's login for it.
- **The webview gives pages `ALTabletBinding`**, a JavaScript object: `ALTabletBinding.raiseEvent(name)` becomes the `onJSEvent` signal (the documentation's `executeJS` example uses it).
- **The screen**: 1280×800, multi-touch. The web view lays pages out on 1707×1067 CSS pixels (a scale of 1.34; `getOnTouchScaleFactor`, `setOnTouchWebviewScaleFactor`, whose description on a robot says "the viewport is 1707 × 1067"); the documentation advises `<meta name="viewport" content="width=1280, user-scalable=no">` to pin the page's width to 1280. With nothing shown, the tablet shows its animated "bubbles" (`resetTablet` "gets back to the bubble views").
- **The API** (2.5's `ALTabletService` page): web view (`loadApplication`, `loadUrl`, `showWebview` with and without a URL, `hideWebview`, `reloadPage`, `cleanWebview`, `executeJS`, the touch scale factor), video (`playVideo`, `pauseVideo`, `resumeVideo`, `stopVideo`, position and length), images (`showImage`, `showImageNoCache`, `preLoadImage`, `hideImage`, GIF pause and resume, `setBackgroundColor`), dialogs (`showInputDialog`, `showInputTextDialog`, each with a pre-filled overload, `showAlertView`, `hideDialog`), Wi-Fi (`configureWifi`, `connectWifi`, `disconnectWifi`, `enableWifi`, `disableWifi`, `forgetWifi`, `getWifiStatus`, `getWifiMacAddress`), system (`hide`, `robotIp`, `version`, brightness, volume, keyboards, language, `turnScreenOn`, `goToSleep`, `wakeUp`, `resetTablet`), four deprecated methods; signals `onTouchDown`, `onTouchMove`, `onTouchUp`, `onTouchDownRatio` (with the view touched: `BrowserActivity`, `ImageActivity`, `VideoActivity`, `GifActivity`, `AlertActivity`, `OpenGLActivity`, `BootActivity`), the deprecated `onTouch`, `onPageStarted`, `onPageFinished`, `onLoadPageError`, `onJSEvent`, `onConsoleMessage`, `videoStarted`, `videoFinished`, `onImageLoaded`, `onInputText`, `onWifiStatusChange`; ALMemory events `ALTabletService/error`, `ALTabletService/message`, `ALTabletService/onInputText`.
- **Choregraphe's Tablet boxes** (2.5 suite): Show App (`loadApplication(packageUid)` then `showWebview()`), Show Image (`showImage("http://" + robotIp() + "/apps/<package>/<path>")`, with preload and hide inputs), Show Web View, Hide Web View, Play Video (`playVideo` with the same URLs, `videoStarted`, `videoFinished`, pause, resume, `stopVideo`), Tablet Touch (`onTouchDown`, `onTouchMove` or `onTouchUp`). Each box asks for the service at every start and logs a warning without it.
- **The object has hidden methods** a published dump of a real Pepper's `ALTabletService` lists (Android packages: `_installApk`, `_launchApk`, `_removeApk`, `_isApkExist`, `_getApkVersion`; the screen: `_setOpenGLState`, `_setBlackScreenMode`, `_startAnimation`, `_displayToast`; `_ping`, `_firmwareVersion`, `_launcherVersion`, and others), and it returns some values the documentation types `void` (`setBackgroundColor` and `resumeVideo` return a bool).
- **NAOqi's own modules use it too**, with methods the documentation does not list: a Pepper autoloads `_ALAutonomousTablet` after the dialog (the suite ships it and does not load it), and Life, basic awareness and the dialog talk to the tablet. Which calls they make is to read on a real Pepper (open question 2). On the sim today Life logs a harmless error for the missing service ([autonomous-life.md](../container/autonomous-life.md), "2.5: a Pepper's Life"); once the service exists, those calls reach it.

## Proposed design

The sim keeps a Pepper's split, and gives each part its own place: the head (the 2.5 container) holds `ALTabletService` and serves the pages; the tablet is a browser of its own, running in a container whether anyone looks or not; the user's browser only shows it. Decided Dec 4, 2026, over a first draft in which the user's browser was the tablet: there, a page ran only while someone had it open, and two tabs were two tablets.

| Part | Where | What it is |
| --- | --- | --- |
| `ALTabletService` and `_NaoqiSimTablet` | The 2.5 container | The robot's API and the tablet's state; the link to the tablet |
| The robot's web server | The 2.5 container | nginx and the QiMessaging bridge, as on the head |
| The tablet | A `tablet` container | Chromium driven by Playwright: loads the pages, runs their JavaScript, plays the videos, takes the touches |
| The tablet's viewer | The user's browser | A page showing the tablet's screen and sending it touches and keys; any number at once |

### The robot's web server, in the 2.5 image

- **nginx** from Ubuntu 14.04 (1.4.6; the robot's is 1.4.7), configured with the robot's locations above, without the login (the sim has no robot password).
- **The QiMessaging bridge on 8002**: the robot's `qimessaging-json` and its JavaScript libraries (`/opt/aldebaran/var/www/libs/`), taken from the robot image at fetch time and pinned by SHA-256, as 2.8 takes `altactilegesture` ([container.md](../container/container.md), "Robot packages in the image"), never committed (reusing the robot image's files is agreed, Dec 4, 2026); its three Python dependencies installed from PyPI at the robot's versions. The robot's exact code, so pages see exactly the robot's JavaScript API and its quirks. If the 2014-era dependencies do not install on the image's Python, a small bridge of our own speaking the same socket.io 0.9 protocol replaces it (the protocol is one handshake and four events).
- **Published on the host** as `127.0.0.1:9566`, as a robot's port 80 is on its network: a developer opens `http://127.0.0.1:9566/apps/<package>/` in a desktop browser, as they would open a robot's, and the page's `QiSession` reaches the sim. It is HTTP, not qi, so the single-port rule of the network layout (libqi's advertised endpoints) does not apply to it. Absolute links to `198.18.0.1` do not work from the host, as they do not from a laptop next to a robot.

### The tablet's link

- **A compose network with the robot's addresses**: the 2.5 container is `198.18.0.1` on it and the `tablet` container `198.18.0.2`, as on a Pepper, with the network's gateway moved to `198.18.0.254` (Docker gives a network's first address to its gateway otherwise). Measured in a spike, Dec 4, 2026 (OrbStack). The tablet loads `http://198.18.0.1/apps/...` as is, with no rewriting, and nginx's rule for the tablet's address applies unchanged. `robotIp()` answers `198.18.0.1`.
- `198.18.0.0/15` is reserved for network benchmarks, so it is normally free; some VPN and proxy tools use it for their own addresses (open question 8). Where the network cannot be created, the tablet maps `198.18.0.1` to the 2.5 container itself (Playwright's routing), with the same result for pages.
- **A second network of the 2.5 service**: it keeps the default one, on which it reaches the engines by name (`tts`, `perception`, `asr`: [container.md](../container/container.md), "Network layout"); the `tablet` container is on the tablet's network only.
- **The tablet connects to the head**, as a Pepper's tablet does: to `_NaoqiSimTablet` on a port of the 2.5 container on that network, with the host link's framing ([devices.md](../host/devices.md), "The host link"), retrying every second until it answers. On each connection the head sends the tablet's whole state; the newest connection wins. Not qi: the tablet needs no libqi (whose Linux wheels are x86_64 only), so its container runs on the machine's own architecture.

### `ALTabletService`, added on 2.5

- **A Python 2.7 qi service**, loaded from the autoload as our other added modules on 2.5 ([service-replacement.md](../container/service-replacement.md)). Nothing stops it by task id, so no C++ front.
- **A Pepper's API, whole**: every method and signal above with the robot's signatures, the deprecated ones answering as a robot's does, the ALMemory events raised where the robot raises them, and the hidden methods NAOqi's own modules call, as stubs that answer as a robot's (open question 2).
- **It holds the tablet's state**: the view shown (idle, web view, image, video, an input dialog or an alert over it, screen off or asleep), the web view's URL and whether it is shown, the image and its background colour, the video, brightness, volume, language, keyboard, Wi-Fi (connected, to a network named after the sim), the touch scale factor. The tablet draws it.
- **Its calls go to the tablet and its signals come from it.** A call that changes the screen is sent to the tablet, and its answer is the tablet's where a robot's depends on the content (`loadUrl`, `showWebview(url)`, `showImage`, `preLoadImage`, `playVideo`, `getVideoPosition`; open question 1 for whether they wait). What happens on the tablet (a page started, finished or failed, a touch, an event raised by a page, a console message, a video started or finished, the text typed in a dialog) comes back as the robot's signals and ALMemory events.
- **The tablet's side is a separate hidden service**, `_NaoqiSimTablet`, so `ALTabletService`'s object is a robot's and nothing else. It also tells the host whether a tablet is connected (`NaoqiSim/Tablet` in ALMemory, [status-service.md](../container/status-service.md)).
- **With no tablet connected** (its container not started yet, restarting), `ALTabletService` answers from its state and the calls that need the tablet answer as a robot's tablet that does not respond (open question 1).

### The tablet, a `tablet` container

A Chromium that naoqi-sim drives with Playwright, headless, in a container of its own (Debian, Python 3.12, the machine's own architecture), like the speech, recognition and perception engines. It is the tablet: it runs from the sim's start to its stop, whoever watches.

- **Chromium is started by the tablet with a DevTools port**, and the tablet's driver is one client of it, as a test's Playwright is another. Site isolation is off (`--disable-site-isolation-trials --disable-features=IsolateOrigins,site-per-process`): with it, the web view's frame (another origin than the tablet's page) runs in its own process, and a client that connects later does not see it (measured: a test's `frame_locator` found nothing). The tablet's 2015 engine had no site isolation.
- **Measured in the spike** (Dec 4, 2026, Apple silicon, Debian's Chromium 156): idle 0.6% of a core and 360 MB, 35% while a 720p video plays; the image about 1.5 GB.

- **The screen is 1280×800**, with the tablet's layers in one page of ours: the idle screen (our own drawing in the place of the bubbles, no Aldebaran artwork), the web view, the image (letterboxed on the background colour, GIFs animated), the video player, the input dialog and the alert over them, the screen off. The web view is a frame laying pages out as the tablet's does (1707×1067 CSS pixels at a scale of 0.75, open question 3; measured in the spike: the page sees `innerWidth` 1707, `innerHeight` 1067).
- **Pages get what the tablet's webview gives them**, through Playwright, in any page including the internet's: `ALTabletBinding` defined before the page's own scripts (an init script, with `raiseEvent` and whatever else a robot's has), `executeJS` run in the page, the console relayed (`onConsoleMessage`), the page's start, end and failure seen, a site's refusal to be framed lifted (its response headers dropped), as the tablet's webview is no frame.
- **Touches** come from the viewers, from `sim.tablet` and from a test's own Playwright (below), at the tablet's 1280×800 pixels: the page receives them as touch events (a mouse in a viewer is a finger on the tablet). They are seen in the tablet's own page, by listeners ahead of the page's, not where they are sent from, so whatever touches the tablet the head gets `onTouchDown`, `onTouchMove` and `onTouchUp` in the view's coordinates (the web view's scaled by the scale factor), `onTouchDownRatio` with the view's name, and the deprecated `onTouch`. Keys typed in a viewer go to the page or the input dialog.
- **Videos play in the tablet** (H.264 and AAC, as the tablet's documentation asks for: Debian's Chromium, built with them, rather than Playwright's own, built without; measured: `canPlayType` says `probably` for H.264 with AAC, and a 720p MP4 plays, `playing` and `ended` firing). Their sound is not played at first: a Pepper's video sound comes from the tablet's speakers, not the robot's; sending it to the audio output as its own `tablet` stream is open question 6.
- **Built, verified and waited for** with the other engines, by `fetch-and-build-images` and `NaoqiSim.start()`; a healthcheck says Chromium is up. Started for a Pepper with its tablet only.
- **Still not the tablet's engine.** The tablet's webview is a 2015 Chromium (Crosswalk) on a slow processor: a page that relies on that engine's quirks, or is too heavy for the tablet, is not caught by the sim. A known difference.

### The viewer

- **A page the tablet serves**, published on the host as `127.0.0.1:<tablet.port>` (9565 by default): the tablet's screen in a bezel, scaled to the window, from Chromium's screencast (a JPEG frame each time the screen changes: 30 a second during a video, none while nothing changes, so the tablet keeps the last frame for a viewer that connects; a touch shows on the viewer about 20 ms later, measured locally), with the mouse, touches and keys sent back. Fine for pages, images and dialogs; a video is less smooth than in a desktop player.
- **Any number of viewers, one tablet.** Each sees the same screen and any can touch it; a page runs once, in the tablet. Closing every viewer changes nothing for the robot.
- **On `127.0.0.1` only**, with the controls' guards against other sites' requests ([controls.md](../host/controls.md), "Local only"). A viewer on another machine or on a real touch tablet on the network is a later option, opted into, since it has no login (open question 9).

### On the host

- **Config**: a `tablet` block, `{ "enabled": true, "port": 9565, "open": false }`. `enabled` defaults to true on a Pepper, whose tablet is part of the robot (decided Dec 4, 2026), and false elsewhere; true on a NAO is a `ConfigError`. `false` on a Pepper is a Pepper whose tablet is unplugged: no `tablet` container and no `ALTabletService`, as on a robot whose tablet is disconnected, the case every Tablet box handles; the head's web server still serves `/apps/` (kept, decided Dec 4, 2026: it costs nothing). `port` is the viewer's. `open` opens the viewer in the default browser once the robot is ready, as the controls' `open` ([controls.md](../host/controls.md)); `naoqi-sim run --tablet` sets it.
- **`NaoqiSim`**: step 1 checks the viewer's port and the web server's 9566 are free with the others; `tablet_url` is the viewer's address (`None` without a tablet), logged at start and printed by `naoqi-sim run`. The controls page links to it.
- **`sim.tablet`**, for Python and the tests, over the tablet's HTTP API on the viewer's port: what the tablet shows (`state()`), `screenshot()` (an RGB array, 1280×800), `touch(x, y)` (a tap) and a drag, typing text, waiting until something is shown. No browser and no Playwright on the host.
- **A test's own Playwright**, for what `sim.tablet` does not do (locators, `expect`, reading and clicking the page's elements): the tablet's Chromium also serves the DevTools protocol, published on `127.0.0.1:9567` only (it is the browser's whole control), and `sim.tablet.cdp_url` gives its address. A test connects with `chromium.connect_over_cdp(sim.tablet.cdp_url)`, takes the tablet's page, and works in the web view's frame (`page.frame_locator(...)`, or `sim.tablet.web_frame(browser)` to get it). It needs only the `playwright` Python package on the host, no browser download (it drives the tablet's), in the dev dependencies for the live tier and an extra for other projects' tests. A click from it is a touch like any other: the head gets its signals. Its `tap()` is refused (touch is an option of the tablet's own context, which another client does not know): tests click, or call `sim.tablet.touch`. Measured in the spike: the frame's locators, `click`, `expect` and `evaluate` work, connecting takes under 0.1 s, and disconnecting leaves the tablet running.

### In the sim window

naoqi-viewer's window is MuJoCo, with no web engine, but it can show pictures: its camera display already draws each head camera's images in the window ([viewer.md](../host/viewer.md), "The camera display").

- **On the sim**: the tablet's frames are on its HTTP API, so naoqi-viewer can show them the same way, as a tablet display beside the camera display, from a source it polls as it polls the cameras. A click in it can come back as a touch, as the window's touches on the robot's sensors do. Painted on the robot's own tablet instead: naoqi-viewer draws a Pepper since its commit `727e136` (naoqi-sim's pin, [viewer.md](../host/viewer.md)), and its model has the tablet's screen as a part of its own (`tablet_screen`, a plain dark material today); the frame would become that part's texture, uploaded as it changes, so the window and the rendered cameras show what the tablet shows. A naoqi-viewer change, from the same source as the tablet display.
- **On a real robot**: a Pepper's tablet offers no picture of its screen through NAOqi (none of its documented methods). The head reaches the tablet with `adb` (the 2.5 app launcher restarts the tablet's browser with it), and `adb shell screencap` would give a picture, a few a second at best, through a login on the head. Whether that is acceptable for a viewer that otherwise only reads NAOqi, and how fast it is, is to read on the real Pepper (open question 5).

### Options set aside

| Option | Why not |
| --- | --- |
| The user's browser as the tablet (a page that is a QiMessaging client of the head) | A page runs only while someone has it open: an application waiting on its page (a page raising an event as it loads, a video's end) stalls with no viewer, in CI and in a headless script alike; and two tabs are two tablets, each running the page. First draft, replaced Dec 4, 2026 |
| Run the robot's own tablet app in an Android emulator | Its webview is Crosswalk for 32-bit ARM only, built for Android 5.1; an ARM emulator for it does not run inside Docker on macOS, and it would need the tablet's launcher app and system around it. The fidelity it would buy (the old engine) is not worth a second virtual machine |
| Register `ALTabletService` from the tablet, over qi, as a Pepper's tablet does | Clients in the 2.5 container's other processes (package services, the QiMessaging bridge itself) cannot reach a service registered from outside it ([service-replacement.md](../container/service-replacement.md), "Calling services registered on the host"), and the tablet would need libqi |
| A host-registered Python service opening the user's browser on each `loadApplication` (as a 2015 open-source emulator for NAOqi 2.4 did) | No screen state, no touches, no binding, no signals; and each call opens a new tab |
| Chromium in the 2.5 image | Ubuntu 14.04 is too old for a current Chromium, and the image is x86_64 where the tablet can run native |

## Steps

1. **The web server**: nginx, the bridge and the JavaScript libraries in the 2.5 image, published on 9566. Exit: an installed package's page opens in a desktop browser from the sim and its `QiSession` calls `ALTextToSpeech.say`.
2. **`ALTabletService` and `_NaoqiSimTablet`**, against a fake tablet in the fast tier. Exit: every call answered and every signal raised as specified, with the fake tablet's reports.
3. **The tablet and its viewer**: the `tablet` container, the tablet's network, the viewer, the config block, `--tablet` and `sim.tablet`. Exit: a Choregraphe application with Show App, Show Image, Play Video and Tablet Touch runs on the sim as on a Pepper, its page shown in a viewer, a touch received.
4. **The live tier**: a tablet application among the test packages (`tests-e2e/packages/`), its page raising an event the application waits for, touched through `sim.tablet`.
5. **Later**: `_ALAutonomousTablet` and what Life and the dialog do with the tablet, the video's sound, the tablet unplugged and plugged back while the sim runs, the tablet in the sim window.

## Testing

- **Fast tier**: `ALTabletService`'s answers and signals against a fake tablet speaking the link's protocol (each method, each report, a reconnect resending the state, no tablet connected); the link's framing, Python 2.7 against Python 3; the tablet's driver against a fake page where Playwright is not needed; the viewer page loads nothing external; the config's refusals and defaults; the ports checked.
- **What is absent**: `ALTabletService` leaves the absent list of `tests-e2e/test_absent_live.py` for a Pepper with its tablet, and stays in it on 2.1, 2.8 and a Pepper whose tablet is unplugged.
- **Live tier, 2.5** (with `playwright` connected over the DevTools protocol where a test reads the page): a page served at `/apps/<package>/` and its `QiSession` calling NAOqi; a test application's page loaded (`onPageFinished`), its `ALTabletBinding.raiseEvent` received as `onJSEvent`, `executeJS` run, a touch received as `onTouchDown` in the robot's coordinates, a screenshot showing the page; an image and a video shown.

## Open questions

To read on the real Pepper 2.5.10.7 (from Dec 7, 2026) before the design is settled:

1. **The answers and their timing**: whether `loadUrl`, `showWebview(url)`, `showImage` and `playVideo` wait for the content (and how long, for a URL that does not answer), the order of `onPageStarted`, `onPageFinished` and the call's return, `onLoadPageError`'s codes, `version()`, `getWifiStatus()`, brightness and volume at boot, what `hideWebview`, `hide` and `resetTablet` show.
2. **The whole object**: `ALTabletService`'s methods, signals and properties with the hidden ones (`qicli info --show-doc --hidden ALTabletService`), and which NAOqi modules call which (`qicli trace` while Life runs, an application starts and stops, the tablet is touched). Which of them the sim answers, and whether `_ALAutonomousTablet` is loaded once the service exists.
3. **The page's geometry**: the web view's `window.innerWidth` and `innerHeight`, `devicePixelRatio` and user agent (by `executeJS` and `onConsoleMessage`), with and without the documentation's viewport line; the coordinates `onTouchDown` gives on the web view, an image and the idle screen; what `ALTabletBinding` holds besides `raiseEvent`; what the idle screen looks like.
4. **The tablet's user agent**: whether the tablet's Chromium says it is the robot's browser (some pages may test for it).
5. **The tablet in naoqi-viewer**: a tablet display beside the camera display on the sim; on a real robot, `adb shell screencap` through the head (the login it needs, the rate it gives), or nothing.
6. **The video's sound**: played through the audio output as a `tablet` stream (the host's loudspeakers, but not the robot's), or left silent.
7. **Unplugging the tablet while the sim runs** (`sim.tablet.unplug()` and back), as a real tablet drops and restarts; `enabled: false` covers the tablet unplugged from the start.
8. **The tablet's network on the user's machine**: whether `198.18.0.0/24` collides with a VPN or proxy in practice (some use `198.18.0.0/15` for their own addresses), and so whether the routing fallback should be the default.
9. **A viewer elsewhere**: the viewer on the network (another machine, a real touch tablet), opted into, and what guards it then needs.
10. **The robot's settings page** (`/`, the robot image's `robotsgate`): taken from the robot image as the bridge is, once it is known what it needs of the head to work.
