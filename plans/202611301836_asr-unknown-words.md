# Words the recognition's model does not know

**Status:** Done

Implements `specs/container/asr-engine.md` ("Words the model does not know"): a phrase holding a word outside the Vosk model's list ("Gangnam style", "Gangnam staïle") is listened for as known words that sound the same and matched by its sound, instead of being dropped. Leaves out: any change to the phrases of known words, larger models, a measurement on a person's voice.

## Scope

- `docker/asr-engine/server.py` — the model's words read from its graph, the sounds table written by eSpeak NG and kept beside the model, the respelling (`Sounds`), the session's respelled phrases and the match by sound, the respellings remembered in the volume (`Respeller`), the index built for new words and not kept, `respelled` in `/start`'s reply, `/prepare`, `--sounds`
- `docker/asr-engine/Dockerfile` — `espeak-ng`, the image's models' sounds tables written at build
- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py` — the log line naming the respelled phrases; the phrases sent ahead to `/prepare` while nothing listens
- `tests/test_asr_engine.py`, `tests/test_speech_recognition_core.py` — functional tests for the above
- `tests-e2e/test_speech_recognition_live.py` — a vocabulary and a dialog topic holding "Gangnam style", heard and answered on both versions (step 8)
- `specs/container/asr-engine.md`, `specs/services/speech-recognition.md`, `docs/reference/differences-from-a-nao.md`

## Steps

1. Done. Read a model's words: `graph/words.txt`, else the symbol table inside `Gr.fst`.
2. Done. The sounds table: eSpeak NG over the words in batches (a batch that miscounts halved), written beside the model through a temporary name; at the image's build for the default models, at a fetched model's first load otherwise; no table without eSpeak NG.
3. Done. The respelling and the session: the cheapest cover of an unknown word's sound with known words, the variants in the phrase list mapped back to the phrase as given, the match by sound for the respelled phrases only; `respelled` in the reply and in the module's log.
4. Done. The respellings remembered per model in the language packs volume, with a stamp of the table and the rules, so a later run builds no index.
5. Done. Measured in the built image on a real NAO 2.1's dialog content and the speech engine's voices (the spec's figures).
6. Done. The index dropped once the new sounds have their respellings (82 to 157 MB a language no longer held).
7. Done. `/prepare` on the engine, and the module's worker sending its phrases to it on an idle turn when they changed while nothing listens; measured in the image (the spec's figures).
8. Done (Dec 3, 2026, the images rebuilt). Two live tests on both versions, "Gangnam style" said in the room by the robot's own voice (the tier has no recording of it): in a script's vocabulary, recognised as given, the phrases sent ahead to `/prepare` while nothing listens; in a hand-loaded dialog topic, answered. The whole live tier run.

## Verification

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest` pass. The live tier, Dec 3, 2026, on the developer's machine: 285 passed, 3 failed. The German boot's test heard no word once on 2.8 and passed when run alone. On 2.1, Life went interactive with a person in zone 1 and a robot set to boot in `Sit` was in `SitOnChair`, both again when run alone; neither is in what this plan changes. On GitHub's runners the live tier passes on both versions for this branch.
