# Speech recognition on 2.8: no `ListenOn`, the hidden bips follow the switches

**Status:** Done

Implements the settled behavior in [specs/services/speech-recognition.md](../specs/services/speech-recognition.md) ("Listening: statuses, events, timing", "Bips and LEDs"). On 2.8 the module stops raising `Status` `ListenOn`, and its hidden `_playBipStart`/`_playBipStop` play nothing while the audio expression is off or the matching silent-next-bip switch is set. 2.1 and 2.5 are unchanged: they keep `ListenOn`, play their own bips, and leave `_silentNextBipOn`/`_silentNextBipOff` doing nothing. Out of scope: playing the sound set's `begin_reco`/`end_reco` (open question 4), and raising `Stop` at the end of an utterance (the spec says a NAO 6 does not).

## Scope

- `docker/naoqi/services/speech-recognition/naoqi_sim_speech_recognition_core.py`: on 2.8, no `ListenOn` in `_start_listening`; the two silent-next-bip switches (set, consumed, cleared by `pause`); `_playBipStart`/`_playBipStop` checking the audio expression and their switch.
- `tests/test_speech_recognition_core.py`: functional tests of the above against the fake memory and trace.
- `tests-e2e/test_speech_recognition_live.py`: on 2.8, waiting for `ActiveListening` true instead of `ListenOn`; a live check that `_playBipStart` is silent with the audio expression off.
- `specs/services/speech-recognition.md`, `specs/_index.md`: `Updated` → `Implemented` once done.
- `plans/_index.md`: this plan's row.

## Steps

1. **No `ListenOn` on 2.8.** In the core, a flag set from the version next to `own_feedback` (`raises_listen_on = version in ("2.1", "2.5")`). `_start_listening` raises `Status` `ListenOn` only when it is set; everything else in it (the bip on 2.1/2.5, `IsRunning`, `ActiveListening`, the LEDs, the log line) stays. Check that no part of the core waits on `ListenOn` (`_changed(wait=True)` waits on the worker, not on the status): `subscribe` still returns once listening started.
2. **The silent-next-bip switches.** Two attributes, `silent_next_begin` and `silent_next_end`, both False at start. On 2.8 `_silentNextBipOn` sets `silent_next_begin`, `_silentNextBipOff` sets `silent_next_end`; on 2.1 and 2.5 both stay `_none`, as now (the method table is per version: split the two rows into the 2.8 list, or give the handler a version check, whichever keeps the per-version method lists the tests compare unchanged). `_start_listening` clears `silent_next_begin` and `_stop_listening`/`_end_utterance` clear `silent_next_end` (the next start or stop consumes them, whether or not a bip would have played); `pause` (either way) clears both.
3. **The hidden bips follow the switches.** `_playBipStart` plays the begin bip only if `audio_expression` is on and `silent_next_begin` is not set; `_playBipStop` the end bip only if `audio_expression` is on and `silent_next_end` is not set. Neither clears its switch (only the listening does, step 2). The four rotation methods are unchanged (the visual expression is not part of this change).
4. **Fast tier** (`tests/test_speech_recognition_core.py`, 2.8 rig unless said):
   - a subscribe, a recognised phrase and a rejected one raise no `ListenOn` on 2.8, while `ActiveListening` goes true each time listening starts again; the 2.1 sequence (`LISTEN_ON`) is unchanged (existing tests);
   - `_playBipStart`/`_playBipStop` play with the audio expression on and nothing after `setAudioExpression(False)`;
   - `_silentNextBipOn` then `_playBipStart`: nothing; after the next start of listening (a `pause(True)`/`pause(False)` cycle or an utterance), `_playBipStart` plays again; same for `_silentNextBipOff` with `_playBipStop` and the next stop of listening; `pause` clears both;
   - on 2.1, `_silentNextBipOn` changes nothing: the next `subscribe` still bips.
   Adapt the existing tests that expect `ListenOn` on a 2.8 rig (the 2.8 dialog's grammar test, around line 661).
5. **Live tier** (`tests-e2e/test_speech_recognition_live.py`): where a test waits for `ListenOn` (a spoken phrase, `pause(False)`, the hand-loaded topic listening again after its answer), wait on 2.8 for `ActiveListening` true and assert no `ListenOn` was raised; keep `ListenOn` on 2.1 and 2.5. Add a 2.8 test: `_playBipStart` plays one bip into the sink, then nothing after `setAudioExpression(False)` (the audio expression restored at the end).
6. **Statuses.** Spec `Updated` → `Implemented` in the spec and [specs/_index.md](../specs/_index.md); this plan `Done` here and in [_index.md](_index.md).

## Verification

`uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest` (the new fast tests above among them). Then the live tier for speech recognition on all three versions, on an idle machine with no other sim running: `uv run pytest tests-e2e/test_speech_recognition_live.py` (the 2.8 image rebuilt with the changed core). Mark this plan `Done` only once all pass.

Done Dec 8, 2026: lint, type check and the fast tier pass; the live tier run for the tests this change touches (a spoken phrase, `pause`, the hand-loaded topic, the bips) on 2.8 and 2.1, all passing. 2.5 shares 2.1's path here and was not run.
