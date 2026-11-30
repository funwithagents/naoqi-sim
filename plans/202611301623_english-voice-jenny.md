# English voice: Jenny

**Status:** Done

Implements the English row of `specs/container/tts-engine.md` ("Voices"): the English voice becomes `en_GB-jenny_dioco-medium` in place of `en_US-ljspeech-medium`, chosen by ear on Nov 30, 2026 among the permissive English voices, each rendered at the engine's ×1.15 pitch. The pitch factor, the other languages and the engine's behaviour are unchanged.

## Scope

- `docker/tts-engine/server.py` — `VOICES["English"]`, the docstring's example reply, the licence comment (Jenny's own terms)
- `docker/tts-engine/Dockerfile` — bakes Jenny in place of LJ Speech
- `tests/test_tts_engine.py` — the voice name and its piper-voices path
- `specs/container/tts-engine.md`, `specs/_overview.md` — the English row, its licence and attribution
- `README.md` — the credits: "Jenny (Dioco)", as the dataset's terms ask, and SIWIS, which the spec already said the README credited

## Steps

1. Check the dataset's terms (`dioco-group/jenny-tts-dataset`, README): commercial use permitted, the voice referred to as "Jenny" and where practical "Jenny (Dioco)" in software generating audio with it.
2. Swap the voice in the engine table and the Dockerfile; update the tests' expected names.
3. Update the spec's table and posture paragraph (English's tier-A alternative is now `ljspeech`), the overview's licence line and the README's credits.
4. Rebuild the speech engine image and hear it speak.

## Verification

`uv run ruff check .`, `uv run pyright`, `uv run pytest` (`tests/test_tts_engine.py` checks the Dockerfile bakes exactly the default languages' voices); the image rebuilt and a `/say` in English answering with `"engine": "en_GB-jenny_dioco-medium"`.
