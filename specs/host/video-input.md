---
code:
  - src/naoqi_sim/video_input.py
  - src/naoqi_sim/webcam.py
  - src/naoqi_sim/config.py
  - src/naoqi_sim/sim.py
  - src/naoqi_sim/viewer.py
tests:
  - tests/test_video_input.py
  - tests/test_webcam.py
  - tests/test_config.py
  - tests/test_sim.py
  - tests/test_viewer.py
  - tests-e2e/test_video_input_live.py
---

# Video input

**Status:** Implemented

## Purpose

The robot's head cameras as a host device ([devices.md](devices.md)). It feeds frames into `ALVideoDevice` so a client that subscribes to a camera gets images through `getImageRemote` as on a NAO, with NAO conventions: camera indices, resolutions, colorspace names, timestamps. naoqi-sim's own `ALFaceDetection` reads those frames back through the same API to detect faces ([face-detection.md](../services/face-detection.md)); the device never looks at them.

No NAOqi service is replaced: `ALVideoDevice.putImage(camera, width, height, rgb)` is public, so the device is an ordinary qi client. Verified on 2.1 and 2.8: injected frames come back through `subscribeCamera`/`getImageRemote`.

The reference, a real NAO V5 on 2.1 (measured Oct 16, 2026): `getImageRemote` answers 12 fields, `[width, height, layers, colorspace, seconds, microseconds, data, camera id, left angle, top angle, right angle, bottom angle]`, the angles `0.5315, 0.4154, -0.5315, -0.4154` rad (60.9° by 47.6°, the V5 geometry naoqi-viewer renders), the timestamp from the robot's own clock (this robot's was years off, so a client cannot treat it as the epoch). QVGA RGB came at 30 frames per second, VGA at about 5 to 9 (the robot's own `FrameGetter` subscribers hold each camera at 5), 4VGA (1280 by 960, 3.7 MB a frame) at about 2.5; a VGA call took 100 to 330 ms.

## Decided

### Sources

The `video_input` block of [config.md](../runtime/config.md) ("The video input: one block per camera") has one block per head camera, `top` and `bottom`, each picking its `source`, so what feeds each camera is a config choice:

| `source` | Frames for that camera | Built |
| --- | --- | --- |
| `none` (default) | Nothing; the camera's key stays `none` and NAOqi serves its placeholder (see "As measured") | — |
| `render` | The camera as naoqi-viewer renders it at the robot's current pose ([viewer.md](viewer.md)) | First: the only source CI can test. Top camera Oct 9, 2026; either camera Oct 16 |
| `webcam` | The host webcam `device`, centre-cropped to 4:3 and scaled to VGA | After `render`: Oct 16, 2026 |

- **Render** closes the loop: NAOqi moves the head, naoqi-viewer renders what the camera sees (`NaoqiViewer.camera_frame(camera, 640, 480)`, RGB), the device injects it, NAOqi serves it. It needs the viewer, so `render` on either camera makes the viewer run, windowed or headless ([viewer.md](viewer.md), "Which viewer runs").
- **Webcam**: a host camera captured with OpenCV, centre-cropped to the NAO camera's 4:3 and scaled to VGA ("The webcam source" below). Off unless a camera's block says `webcam`, with the indicator of [devices.md](devices.md) ("Off unless asked"); while the source is on, the webcam captures. Each block names its own `device`, so a laptop's one webcam feeds the top camera (the bottom one rendered or unfed), or two webcams feed the two cameras; two blocks naming the same `device` share one capture, so they must ask it for the same `width` and `height` (refused at load otherwise, [config.md](../runtime/config.md)).
- The device publishes each camera's key, `NaoqiSim/Camera/Top/Source` and `NaoqiSim/Camera/Bottom/Source` (`render`, `webcam`, or `none` for a camera not fed), then the summary `NaoqiSim/Camera/Source` that `status()` reads (`none` when no camera is fed, the one source feeding them, `mixed` when they differ) when it starts, and `none` everywhere when it stops ([status-service.md](../container/status-service.md), which seeds all three at boot).

### Frames: fixed rate, VGA, both cameras, whoever subscribes

The device injects frames on its own schedule, **independently of `ALVideoDevice`'s subscribers**: it never reads `getSubscribers()` and never converts a frame.

- **Rate**: each camera's `fps` (an integer from 1 to 30, default 15), on its own fixed schedule, all the schedules starting together at the device's start: a slot calls for one frame of that camera. A slot that is missed is skipped, never caught up, so no camera's rate exceeds its `fps`. `VideoInput.missed_by_camera` counts, per camera, the frames of its schedule that never reached NAOqi: a slot skipped by a render that ran past it, or a frame replaced by the next one before injection (`missed` is their sum); a camera's frames put plus its missed is its schedule, which the fast tier checks against the time the device actually ran (measured around `start()` and `stop()`), rather than a frame count in a fixed second a loaded machine can't hold. Two rates let a client-heavy top camera run fast while the bottom one, often unused, runs slow: bandwidth to the clients, and renders to the viewer (below).
- **Size and format**: one RGB frame of 640×480 (VGA) per slot, the largest size both versions accept: 2.8's `putImage` refuses anything above VGA and silently downgrades a 4VGA subscription to QVGA; 2.1 accepts up to 4VGA. Odd sizes are refused erratically on both, so the device sends VGA only.
- **Both cameras, each from its source**: a source's thread takes the frame of each of its cameras whose slot is due, `CameraTop` (index 0) then `CameraBottom` (index 1), and each is injected into its own index ("One thread per source" below). A client subscribing to a fed camera gets frames, as on a NAO. Two cameras at the same `fps` share their slots, back to back so both show the same pose, and a client reading both sees the same moment (two timestamps a `putImage` apart); at different rates they meet only when both are due. On a machine whose render outlasts a slot (CI's software renderer, about 110 ms a VGA frame), each camera skips its own slots and the two schedules drift apart, so the cameras are rendered in turn: no longer the same moment, but neither starves the other, which is why the live tier runs the bottom camera at 5 fps there and pins the shared slots in the fast tier. Renders are what the viewer pays: one per frame, at one per 60 Hz tick. Both cameras at the default 15 fps are 30 renders per second, half the ceiling, and 15 holds exactly; both at 30 fill every slot with two renders, so slots get missed (skipped, never caught up): the top camera, rendered first in each shared slot, keeps its 30, and the bottom one, rendered after it, gets 15 to 17; 30 on the top camera with 10 on the bottom one are 40 renders per second, and both rates hold (see "As measured"). The maximum stays 30, a NAO camera's.
- **NAOqi does the rest.** One injected RGB frame serves every subscriber of that camera at its own resolution and colorspace (RGB, BGR, YUV422, Y...), scaled up or down, with a timestamp NAOqi sets at `putImage`. A client asking for more than `fps` gets the last frame again, as `getImageRemote` returns it immediately with the same timestamp.
- NAOqi's own subscribers (`FrameGetter/*` on both versions; on 2.8 also people perception's `VideoDevice_TopCamera<QVGA>`, the depth camera's and `ALBasicAwareness`'s) need no special case: the device does not look at subscribers.
- **Taking frames and injecting them run on separate threads**, the newest frame of each camera winning, so a `putImage` (1–5 ms under emulation) never makes the next render miss naoqi-viewer's 60 Hz tick: 30 fps held on both versions with one camera; with two, see "As measured".

### One thread per source

Each source takes its cameras' frames on a thread of its own, so a source that stops answering holds up its own cameras only.

- **A source is the producer behind the frames**: the viewer for both `render` cameras, one capture per webcam `device`. Two cameras on the same source share its thread and its slots, back to back (the viewer's two renders at the same pose, a webcam's frame converted once); two cameras on different sources (a webcam and the render, or two webcams) never wait for each other. naoqi-viewer answers one request at a time anyway, so its two cameras would gain nothing from two threads.
- **Why**: a `camera_frame` call waits for the viewer's answer without a time limit, and the viewer answers from its window's render loop. A window that stops answering (a frozen window, a paused viewer process) blocks the call; with every camera on one thread, a webcam feeding the other camera stopped with it, though nothing was wrong with it, and nothing said so.
- **A source that stops answering is said once.** A thread watching the sources logs, at warning level, a source that has not answered for `STALL_S` (2 s, far above a render's 110 ms on CI's software renderer, below a webcam's 5 s without a frame): `video input: the viewer has not answered for 2 s: the robot's bottom camera gets no frames` (`the viewer` for `render`, `webcam 0` for a webcam, by its `device`). When it answers again, an info-level log says how long it took: `video input: the viewer answers again after 7.3 s`. Its cameras' keys keep their source: it is stuck, not gone. The frame it finally returns is injected, and the slots it ran past are counted in `missed_by_camera` then, skipped, never caught up, as for a slow render. A source still stuck at `stop()` is left behind (its thread is a daemon), as before.
- **A frame that fails** (any error but the viewer closed, `NoFrame` included) is a missed slot: counted in `missed_by_camera` and, but for `NoFrame`, logged once per run of failures. A time limit naoqi-viewer may give its requests one day comes back as such an error, so nothing more is needed here for it.

### The webcam source

Built Oct 16, 2026 (plan [202610161851_webcam-source.md](../../plans/202610161851_webcam-source.md)), in `src/naoqi_sim/webcam.py`.

- **OpenCV, behind the `webcam` extra.** `cv2.VideoCapture(device)` on the platform's own backend (AVFoundation on macOS, V4L2 on Linux, Media Foundation on Windows), from `opencv-python-headless`, which wheels cover on the three platforms with no system install. It comes with `naoqi-sim[webcam]`, imported only when a camera's source is `webcam`, so a CI or server install stays small; a config asking for a webcam without the extra fails at step 1 with `MissingExtraError` naming it ([api.md](../runtime/api.md), "Lifecycle").
- **`device` is an index**, OpenCV's (0 for the default camera). OpenCV gives no camera names, so the log names the index, the backend and the resolution the camera opened at; matching by name is open question 3.
- **The webcam is asked for a size, 1280×720 by default.** Each camera's block has a `width` and a `height` (default 1280 and 720), set on the capture (`CAP_PROP_FRAME_WIDTH`, `CAP_PROP_FRAME_HEIGHT`) before its first read, by the start check and by the capture both. No rate is asked. The size matters to the other programs, not to naoqi-sim, which fits any size into VGA: on macOS a webcam has one mode shared by every program reading it, and the last one to open it sets it, so a capture asking for nothing (OpenCV then takes the camera's largest mode, 1920×1080 on a laptop's) changed the picture of a program already reading the webcam at 1280×720, and left it changed after naoqi-sim let go (observed Dec 21, 2026, macOS 26, OpenCV's AVFoundation backend). 1280×720 is a mode almost every webcam offers, and its 4:3 centre (960×720) still covers VGA; a program reading the webcam at another size sets the same size in naoqi-sim's block to leave it undisturbed. A camera that does not offer the size quietly gives another mode, which the source fits into VGA all the same, and the log says the size it got next to the one asked ("The indicator" below). On Linux, a webcam is often taken by one reader only, so a second program fails to open it rather than changing its mode.
- **Centre-cropped to 4:3, scaled to VGA, not mirrored.** A wider frame (16:9) loses its sides, a taller one its top and bottom; the crop is scaled to 640×480 (OpenCV's area interpolation) and converted from OpenCV's BGR to RGB. Frames are what a camera looking at the room sees, as the robot's own camera would, not a mirror.
- **The webcam's own field of view, NAOqi's angles.** Frames keep the webcam's field of view (a laptop's is about 70° to 80° across, less the crop's sides); the angles `getImageRemote` reports and `ALVideoDevice`'s pixel-to-angle conversions stay the robot's: a NAO's 60.97° × 47.64°, a Pepper's 57.2° × 44.3°. A client turning pixels into angles is off by the ratio of the two; a crop to the robot's field of view, which would need the webcam's own `hfov` in the config, is open question 6. A webcam is also a **fixed** camera: it does not turn with the head. Anything that tracks a face by turning the head, NAOqi's own `ALBasicAwareness` and `ALTracker` included, never sees the face move toward the centre as the head turns.
- **Limitation: with a webcam, awareness drifts.** On a NAO, the head turns toward a person until they sit at the centre of the image, and stops. With the webcam on the top camera, a person to one side stays at the same place in the image whatever the head does, so face detection and people perception keep reporting them at the same angle, and `ALBasicAwareness` keeps turning the head until it reaches its limit (measured Oct 29, 2026: the head follows, then drifts). Detection, distances and the viewer's people markers are right; the closed loop is not. Workaround: check the awareness loop with the `render` camera and face props ([props.md](props.md)), as the live tier does; use the webcam for what a fixed camera can show. Levers, not built: pin the camera's pose for webcam frames, in naoqi-sim's people module and in the modularity sources fast person tracking reads, so the person's position no longer moves with the head (open question 8); or crop the webcam's wider view where the head points, which closes the loop for small head movements only.
- **Captured on its own thread, the newest frame served.** Each capture reads its camera continuously on a thread of its own, keeping the newest raw frame; the video input's thread for that webcam takes it at each slot of the camera's `fps`, cropped, scaled and converted then (once per captured frame, so two cameras sharing a webcam convert it once). A camera faster than `fps` drops frames; one slower than `fps` serves its newest frame again. A slot with no frame to serve (the capture not delivering yet, or none for 5 s) is skipped and counted in `missed_by_camera`, never logged per slot.
- **Checked at start, never fatal after.** Step 1 of `start()` opens each configured `device` and reads one frame, then releases it, failing with `DeviceUnavailableError` naming the device when it cannot: no camera at that index, or, on macOS, no camera permission for the application that started naoqi-sim (the terminal or editor; System Settings > Privacy & Security > Camera, which the error says). Once running, a camera that stops delivering (unplugged, taken by another application) is logged once at error level and reopened every 5 s, a recovery logged at info level; the robot and the other camera carry on, NAOqi serving the camera's last frame meanwhile, and its key stays `webcam`.
- **The indicator** is the terminal one of [devices.md](devices.md) ("Off unless asked"), as for the microphone: an info-level log when a webcam starts capturing (`webcam 0 is live: 1280x720 (AVFOUNDATION)`, or `webcam 0 is live: 1920x1080, asked 1280x720 (AVFOUNDATION)` when the camera gave another size than the one asked) and when it stops. An indicator in the sim window waits for naoqi-viewer to offer one.
- **Started before the video input, stopped after it**, by `NaoqiSim` at step 6; a webcam does not need the viewer, so a webcam-only config runs headless with no `viewer` extra.

### In a running `NaoqiSim`

- The device runs in-process on its own threads, with its own qi session (`stack.connect`, one attempt), started by `NaoqiSim.start()` once the robot is ready **and, for `render`, once the viewer is launched** (for `webcam`, once its captures run); `stop()` stops it before the viewer and the captures ([api.md](../runtime/api.md), "Lifecycle").
- **The window closed by the user** with a rendered camera: the next `camera_frame` raises `ViewerClosed`. The device drops every camera that source fed, writes their keys and the summary back (`none` once nothing is fed) and logs once, at warning level, that those cameras have no frames any more; NAOqi keeps serving their last frame. A camera fed by another source carries on; when none is left, the device stops. The robot keeps running, as for the window alone ([api.md](../runtime/api.md), "Lifecycle").
- A failing `putImage` or render (anything but `ViewerClosed`) is logged and the device carries on with the next slot; a run of failures is logged once, not once per frame. A viewer that stops answering without closing holds up the rendered cameras only, and is said once ("One thread per source").

### The camera cover

A hand over a camera, from the controls or `sim.cover_camera(camera)` ([controls.md](controls.md), "The camera cover"): while a camera is covered the device injects `COVERED` in place of its source's frame, the grey NAOqi turns into a luminance of 17.5, what a real NAO 2.1's top camera measured under a hand. NAOqi converts an injected RGB frame to luminance in studio range, Y = 16 + 219/255 × RGB (measured on 2.8, Nov 27, 2026: a grey of 17.5 read 31.0, above the 30 of Life's rule), so the grey is 1.75: in each 2×2 block three pixels at 2 and one at 1. The source still renders each slot, so a closed viewer is noticed as when uncovered, and a source that closes uncovers its cameras. A slot where the source has no frame (a webcam that stalled, `NoFrame`) still gets `COVERED` while the camera is covered, as a real hand darkens a camera whatever it delivers; the cover works the same whatever feeds the camera (`render` or `webcam`). Only a camera the device feeds can be covered (`CameraNotFedError` otherwise): an unfed camera serves NAOqi's all-zero placeholder, which [brightness-statistics.md](../services/brightness-statistics.md) treats as no picture.

### A Pepper's cameras (2.5)

Measured Dec 4, 2026 on the 2.5 image with a Pepper's model: `ALVideoDevice` lists four cameras, `CameraTop` (0), `CameraBottom` (1), the depth camera (2) and a stereo index (3); `putImage` takes the two head cameras' frames from QVGA to 2560×1920, and the depth camera refuses every size. `getImageRemote` answers a Pepper's angles, 0.4992 and 0.3866 rad (57.2° by 44.3°), so NAOqi's conversions are a Pepper's. The device's VGA frames on indices 0 and 1 serve a Pepper as they serve a NAO. Both sources work there as on a NAO: the `webcam`, and since Dec 4, 2026 the `render`, naoqi-viewer's Pepper model rendering the two head cameras at the robot's pose (its cameras 44.3° tall, as NAOqi's angles say; refused at load before naoqi-viewer had a Pepper). The depth camera gets nothing: nothing renders depth, and a Pepper's 3D modules are put in 2D at boot as a NAO's are.

### The image side

Nothing to change in the images. Both suites ship `/opt/naoqi/etc/naoqi/VideoDevice.xml` with `videoDeviceModule = Simulator` (2.8 adds simulated-camera preferences), and `putImage` works as shipped on both. There is no `VideoInput.xml` in either suite; the earlier plan to pin one is dropped.

### As measured

Measured Oct 9, 2026, both versions, OrbStack on Apple Silicon:

- Per-subscriber conversion: six subscribers on `CameraTop` (QQVGA/QVGA/VGA RGB, QVGA BGR, YUV422, Y), one RGB `putImage`, each served correctly in its own format with one timestamp.
- `putImage` sizes: 2.1 accepts 80×60 to 1280×960; 2.8 accepts 80×60 to 640×480; 4VGA on 2.8, 2560×1920 on both and odd sizes return `False` and drop the frame.
- `camera_frame` runs at 58–60 per second at any resolution (one answer per tick of naoqi-viewer's render loop); `putImage` takes 0.8–1.8 ms at VGA; a serial render-then-inject loop reaches 30–32 VGA frames per second.
- A `CameraBottom` subscriber on a fresh stack, nothing ever injected (measured with the plan that built the top camera, before the bottom one was fed): `getImageRemote` answers at once with a constant placeholder at the requested size and colorspace, (0, 154, 0) green and black in RGB/BGR, all zeros in Y, timestamp 0 on 2.1 and the current time on 2.8. No error. This is what a client sees on `CameraBottom` with the webcam source, and on either camera with `source = "none"`.

Oct 16, 2026, both cameras rendered (plan [202610161135_video-input-both-cameras.md](../../plans/202610161135_video-input-both-cameras.md)), same machine:

- Both cameras at `fps = 15`: 15.0 frames per second on each camera, on 2.1 and 2.8, read by a QVGA subscriber of each (`getImageRemote` polled, distinct timestamps counted over 4 s).
- Both cameras at `fps = 30`: 29.8 (top) and 17.5 (bottom) per second on 2.1, 29.8 and 15.0 on 2.8. Two renders at one per 60 Hz tick take the whole 33 ms slot, so the slightest overhead runs past it and a slot is skipped; the top camera's slot comes first, so the bottom camera's is the one skipped. (With the one schedule for both cameras this plan first built, both fell to 15 to 20.)
- Top camera at 30, bottom at 10: 29.8 and 10.0 on 2.1, 29.2 and 10.0 on 2.8: 40 renders per second fit the viewer's budget, and each camera keeps its rate, which is what the per-camera `fps` is for.
- The live tier's pinhole test of the bottom camera (`test_the_bottom_camera_looks_down_at_the_pillars_foot`) passes on both versions with its 15-row tolerance at QVGA: the viewer's `CameraBottom` pose and NAOqi's `getPosition("CameraBottom")` agree. Since Oct 18, 2026 the test looks down at a red ball spawned as a prop ([props.md](props.md)), `test_the_bottom_camera_looks_down_at_the_ball`, and passes on both versions with the same tolerance.

## Open questions

Deferrals; none blocks the render or the webcam source.

1. **30 fps on both cameras.** Two renders per slot cap the bottom camera at 15 to 17 per second when both ask for 30 ("As measured"). The lever is naoqi-viewer's: one `camera_frame` call returning both cameras' frames from one tick, which the device would take instead of two calls. Until a client needs 30 on both, 30 on the top and 10 to 15 on the bottom is the figure.
2. **Resolution and subscribers.** 4VGA on 2.1, or rendering a camera only while a client subscribes to it (which would need to tell NAOqi's own subscribers apart), if the fixed VGA streams prove wasteful or too small. Two cameras doubled the viewer's load, so this is the first lever if a small machine or CI's software renderer cannot hold the rate.
3. **Webcam selection.** An index (`device: 0`) is what OpenCV takes, but indices are not stable across reboots or USB changes, and OpenCV gives no names to match; a name match (through the platform's own device list) may be needed.
4. ~~**The webcam dependency.**~~ Decided Oct 16, 2026: `opencv-python-headless` behind the `webcam` extra ("The webcam source").
5. **NAO V6 cameras.** The render uses naoqi-viewer's V5 model (47.64° vertical field of view). Whether 2.8 (NAO V6) needs its own geometry is open on the naoqi-viewer side.
6. **The webcam's field of view.** Frames keep the webcam's own; cropping them to the robot's (a NAO's 60.97° × 47.64°, a Pepper's 57.2° × 44.3°) would make NAOqi's angles right for a client turning pixels into angles, at the cost of an `hfov` field per camera block (the webcam's own field of view, which OpenCV cannot read) and nothing to do for a webcam narrower than the robot's. Until a client needs it, the 4:3 centre crop is the figure.
7. **The webcam in the sim window.** An indicator while it captures, and perhaps the frames themselves, wait for naoqi-viewer to offer an overlay.
8. **A fixed camera that closes the awareness loop.** Pin `CameraTop`'s pose for webcam frames, where naoqi-sim's people module computes positions (it knows the source from `NaoqiSim/Camera/Top/Source`) and in `ALModularity`'s `Motion_CameraTop<...>` sources that fast person tracking reads (`setData`; whether NAOqi then overwrites them each frame is unmeasured), so the tracker turns the head toward the person and stops. Deferred Oct 29, 2026, until checking the loop on a real face matters more than the render.
