# Worker threads outlive their failures

**Status:** Done

Implements the sentences added to [face-detection.md](../specs/services/face-detection.md) ("Detection"), [brightness-statistics.md](../specs/services/brightness-statistics.md) ("The service"), [audio-device.md](../specs/services/audio-device.md), [tablet.md](../specs/services/tablet.md) ("The tablet's link"), [audio-input.md](../specs/host/audio-input.md) ("On the host link") and [audio-output.md](../specs/host/audio-output.md) ("Audio sinks"): the threads that died silently on an unexpected exception while their state still said they ran now log it and carry on. It leaves out the host link's `_serve` (a handler's exception ends one connection, which the container side re-opens) and the locking problems around sends, a later change.

## Scope

- `docker/naoqi/services/face-detection/naoqi_sim_face_detection_core.py` — `_run` guards each turn (`_turn`), lets the camera go after a failure; the angle map made before the subscription is kept
- `docker/naoqi/services/brightness-statistics/naoqi_sim_brightness_statistics_core.py` — each sample guarded; a stop event per thread
- `docker/naoqi/services/audio-device/naoqi_sim_audio_device_core.py` — a message that fails is logged and skipped
- `docker/naoqi/services/tablet/naoqi_sim_tablet_core.py` — the accept thread survives a failed `on_change`
- `src/naoqi_sim/audio_input.py` — `_produce` starts over after a failed block; the fake source reads a take's samples once
- `src/naoqi_sim/audio_output.py` — a sink's stream method that raises is logged once per stream
- `tests/test_face_detection_core.py`, `tests/test_brightness_statistics_core.py`, `tests/test_audio_device_core.py`, `tests/test_tablet_core.py`, `tests/test_audio_input.py`, `tests/test_audio_output.py` — one test per guard; the detector's pacing test times the camera's reads, not the callbacks

## Steps

1. The detector: the loop body as `_turn(state)`, `_run` catching any exception, logging `detector-failed` once a streak and `detector-recovered` after it, unsubscribing and waiting a tick.
2. The brightness service: `_run(halt)` with its own event, each sample guarded, `sample-failed`/`sample-recovered`.
3. The `ALAudioDevice` link and the tablet's accept thread: the handler call guarded, logged.
4. The audio input: `_produce` restarting `_produce_blocks`, warning once with the traceback; `FakeAudioSource.read` slicing the samples it took.
5. The audio output: `_record` guarded, warned once per (method, stream).

## Verification

- Fast tier: an ALMotion failure and a reply without a box (detector logs once, recovers, subscribes again); a failed angle map leaves no subscription; a failed raise and a start during a stop (brightness); a malformed `pcm` (audio device); a failed plugging report (tablet link); failing reads and a cut take (audio input); a failing `stream_feed` (audio output).
- Lint, type check and the whole fast tier pass. No live run: nothing a client sees changes unless a failure happens.
