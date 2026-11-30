# Unknown speech tags dropped, a device buffer that holds a tick, MP3s played

**Status:** Done

Implements `specs/runtime/config.md` (`audio_output.latency`), `specs/services/speech.md` ("Behaviour", tags: every tag the module does not know is dropped) and `specs/host/audio-output.md` ("Audio sinks", the device's buffer). Faults heard with a NAO 2.1's applications on the 2.1 sim: the voice read the dialog's `\last\` tag aloud, the voice crackled on macOS, and the dances whose music is an MP3 danced in silence. Also `ALPeoplePerception`'s hidden methods on 2.1 (`specs/services/people-perception.md`), and the recognition after a switch to French (`specs/services/speech-recognition.md`, "The dialog's contract": text arriving as UTF-8 bytes on 2.1). Also implements `specs/services/audio-player.md` ("Formats": MP3 through mpg123). The third thing heard, no begin bip when Life's main dialog starts, is what a real NAO 2.1 does (measured, `specs/services/speech-recognition.md`, "Bips and LEDs"): no code, the measurement written down.

## Scope

- `docker/naoqi/services/speech/naoqi_sim_speech_core.py` — `parse` matches any `\name\` or `\name=value\` tag and drops those it does not act on; a piece of text with no letter or digit is not an item
- `src/naoqi_sim/audio_output.py` — `device_latency()`: `"high"` on macOS, `"low"` elsewhere; `DevicePlayer(latency=...)`; it counts the writes to a dry device and warns once, naming the setting
- `src/naoqi_sim/config.py`, `src/naoqi_sim/sim.py` — `audio_output.latency` (`"auto"`, `"low"`, `"high"` or seconds), given to the `DevicePlayer`
- `examples/configs/`, `docs/reference/configuration.md`, `specs/runtime/config.md` — the new field
- `tests/test_speech_core.py`, `tests/test_audio_output.py`, `tests/test_config.py`, `tests/test_sim.py` — the tests below
- `specs/services/speech.md`, `specs/host/audio-output.md` — the two rules and their measurements
- `docker/naoqi/services/perception-stubs/naoqi_sim_perception_stubs_core.py` — `bindings()`/`bind()`: a 2.1 shell binds the hidden methods by hand with the shorter overloads; the face detection, people perception, engagement zones and stubs shells use it; `_storeInLTM` takes two arguments, as a NAO's
- `tests/test_perception_stubs_core.py`, `tests-e2e/test_perception_live.py` — the hidden methods bound, and answering over qi on both versions
- `specs/services/people-perception.md`, `specs/container/service-replacement.md` — the same
- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py` — `text()`: the vocabulary, slot words and rule names decoded from UTF-8 bytes where they enter
- `tests/test_speech_recognition_core.py` — a slot list and a vocabulary given as UTF-8 bytes are listened for
- `specs/services/speech-recognition.md` — the main dialog's silent start, as measured on a robot; text as UTF-8 bytes on 2.1

- `docker/naoqi/services/audio-player/naoqi_sim_audio_player_core.py` — `decode` falls back to `mpg123 -w` for what libsndfile refuses, with the system's libraries; libsndfile's message when neither reads the file
- `docker/naoqi/Dockerfile.naoqi-2.1`, `docker/naoqi/Dockerfile.naoqi-2.8` — `mpg123` installed
- `tests/test_audio_player_core.py`, `tests-e2e/test_audio_player_live.py`, `tests-e2e/sounds/` — an MP3 decoded and played (a 440 Hz tone of our own, with how it was made), a file that is no sound refused
- `specs/services/audio-player.md`, `specs/_overview.md` (its state and the licensing row), `docs/features.md` — MP3

## Steps

1. `parse`: one pattern for every tag; the known ones act as before, the others vanish; lone punctuation between tags is skipped.
2. `decode`: libsndfile first; on its refusal mpg123 into the same temporary WAV; an empty result is a refusal.
3. `DevicePlayer.begin` opens the stream with `DEVICE_LATENCY`; `feed` keeps PortAudio's answer to each write; `end` warns once when more than a tenth of the run's ticks found the device dry.

## Verification

- Fast tier: an answer as the dialog sends it (`\style`, `\last`, `\eos`, a lone `.`) gives its words only and the known tags still act; the latency per platform, from the config when it names one, a bad value refused; a starved device reported once.
- By hand on macOS: a 6 s tone through the device sink, 0 dry writes out of 300 and 6.2 s (292 and 6.97 s before).
- Live tier, both versions: `tests-e2e/test_audio_player_live.py` after rebuilding the images (the MP3 tone at 44.1 kHz, 1 s, its 440 Hz found in what was played).
- Live tier, both versions: `tests-e2e/test_perception_live.py` (26 passed), and no "LTM match threw" left in a 2.1 Life session's log.
- By hand on the 2.1 sim with a NAO 2.1's applications: "can you speak french", "yes", then the recognition listens in French.
- Lint, type check and the fast tier pass.
