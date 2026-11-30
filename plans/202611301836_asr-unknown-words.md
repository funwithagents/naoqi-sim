# Words the recognition's model does not know

**Status:** Done

Implements `specs/container/asr-engine.md` ("Words the model does not know"): a phrase holding a word outside the Vosk model's list ("Gangnam style", "Gangnam staïle") is listened for as known words that sound the same and matched by its sound, instead of being dropped. Leaves out: any change to the phrases of known words, larger models, a measurement on a person's voice.

## Scope

- `docker/asr-engine/server.py` — the model's words read from its graph, the sounds table written by eSpeak NG and kept beside the model, the respelling (`Sounds`), the session's respelled phrases and the match by sound, the respellings remembered in the volume (`Respeller`), the index built for new words and not kept, `respelled` in `/start`'s reply, `/prepare`, `--sounds`
- `docker/asr-engine/Dockerfile` — `espeak-ng`, the image's models' sounds tables written at build
- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py` — the log line naming the respelled phrases; the phrases sent ahead to `/prepare` while nothing listens
- `tests/test_asr_engine.py`, `tests/test_speech_recognition_core.py` — functional tests for the above
- `specs/container/asr-engine.md`, `specs/services/speech-recognition.md`, `docs/reference/differences-from-a-nao.md`

## Steps

1. Done. Read a model's words: `graph/words.txt`, else the symbol table inside `Gr.fst`.
2. Done. The sounds table: eSpeak NG over the words in batches (a batch that miscounts halved), written beside the model through a temporary name; at the image's build for the default models, at a fetched model's first load otherwise; no table without eSpeak NG.
3. Done. The respelling and the session: the cheapest cover of an unknown word's sound with known words, the variants in the phrase list mapped back to the phrase as given, the match by sound for the respelled phrases only; `respelled` in the reply and in the module's log.
4. Done. The respellings remembered per model in the language packs volume, with a stamp of the table and the rules, so a later run builds no index.
5. Done. Measured in the built image on a real NAO 2.1's dialog content and the speech engine's voices (the spec's figures).
6. Done. The index dropped once the new sounds have their respellings (82 to 157 MB a language no longer held).
7. Done. `/prepare` on the engine, and the module's worker sending its phrases to it on an idle turn when they changed while nothing listens; measured in the image (the spec's figures).
8. Not done in this plan, left for when the sims are free (they were in use on Nov 30, 2026): a live test on both versions, a vocabulary holding "Gangnam style" said in the room and recognised as given (no recording of it yet; English and French deserve a person's recording, by the tier's rule); the live tier; `naoqi-sim fetch-and-build-images` (the recipes changed, so the images are to be rebuilt and verified); and a look at the module's log on a running sim, that the dialog's grammar reaches `/prepare` before its first listening on both versions. Written as an open question of `asr-engine.md`.

## Verification

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest` pass (Nov 30, 2026: 792 passed, 1 skipped). The engine's side was measured in a locally built image, outside the sims (the spec's figures). The live tier was not run (step 8).
