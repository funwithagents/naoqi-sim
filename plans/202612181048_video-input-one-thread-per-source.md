# Video input: one thread per source

**Status:** Done

Implements [video-input.md](../specs/host/video-input.md) ("One thread per source"): each source takes its cameras' frames on its own thread, so a viewer that stops answering no longer freezes a webcam-fed camera, and a source that stops answering is logged once, then again when it recovers. Nothing changes in naoqi-viewer: a time limit on its requests, if it comes, needs nothing more here.

## Scope

- `src/naoqi_sim/video_input.py` — the cameras grouped by source (`FrameSource.group`, `RenderSource.group` the world), one taking thread per group in place of the single render thread, a watching thread logging a stalled source (`STALL_S`) and its recovery, a failed frame counted as missed, a closed source dropping its group's cameras
- `src/naoqi_sim/webcam.py` — nothing to change: a `Webcam` is its own group, shared by the cameras on its device
- `tests/test_video_input.py` — the fake render source names its group; a blocked render next to a delivering webcam, the stall said once and its recovery, a failed frame counted as missed
- `specs/host/video-input.md`, `specs/_index.md` — `Updated` with the design; `Implemented` once done

## Steps

1. `FrameSource` documents an optional `group`: sources of one group are taken on one thread, back to back; by default a source is its own group. `RenderSource.group` is its `SimWorld`, so the two rendered cameras share a thread, and `describe` names the source for the logs (`the viewer`, `webcam <device>`).
2. `VideoInput` builds its groups in camera order at construction. `start()` starts one `naoqi-sim-video-take-<n>` thread per group, the inject thread and a `naoqi-sim-video-watch` thread. Each taking thread runs today's slot loop over its own cameras and schedules, marking its group busy (since when) around each `frame()` call.
3. The watching thread wakes every `WATCH_S` (0.25 s): a group busy for `STALL_S` or more is logged once at warning level with its cameras. The taking thread, back from a stalled call, logs at info level how long it took. A thread back from `frame()` after `stop()` leaves at once.
4. A frame that raises anything but `WorldClosed` counts its slot in `missed_by_camera`. `WorldClosed` drops the cameras of that group (not every source of that name), as today; the device halts once no camera is left.
5. Tests: a render source that blocks next to a webcam that delivers, the webcam's frames still reaching `putImage`; the stall logged once with the bottom camera, the keys unchanged, the recovery logged once the source answers, the slots it ran past counted as missed; a failing render counted as missed.

## Verification

`uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`. The live tier's camera tests (`tests-e2e/test_video_input_live.py`) exercise the render on real images; the change keeps the rendered cameras on one thread, so their behaviour does not change.
