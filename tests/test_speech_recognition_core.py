"""ALSpeechRecognition's core with fake NAOqi services and a scripted engine: the statuses and
events in a NAO's order, vocabularies and word spotting, pause and unsubscribe, the dialog's
grammar and callbacks, the methods each version answers (specs/services/speech-recognition.md)."""

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import naoqi_sim_speech_recognition_core as core
import pytest

pytestmark = pytest.mark.container_code

LISTEN_ON = [
    ("bip", "begin"),
    ("ALSpeechRecognition/Status", "ListenOn"),
    ("ALSpeechRecognition/IsRunning", True),
    ("ALSpeechRecognition/ActiveListening", True),
    ("leds", "listening"),
]


class Trace:
    """One ordered list of what the module did: memory events, bips, LEDs, dialog calls."""

    def __init__(self):
        self.items: list[tuple] = []
        self.inserted: dict[str, Any] = {}
        self.changed = threading.Condition()

    def add(self, item):
        with self.changed:
            self.items.append(item)
            self.changed.notify_all()

    def wait(self, predicate: Callable[[list], bool], timeout=3.0):
        with self.changed:
            assert self.changed.wait_for(lambda: predicate(self.items), timeout), (
                self.items
            )


class Memory:
    def __init__(self, trace):
        self.trace = trace

    def insert(self, key, value):
        self.trace.inserted[key] = value

    def raise_event(self, key, value):
        self.trace.add((key, value))


class Engine:
    """Scripted: each audio buffer gets the next reply; `start` records the phrases."""

    url = "http://asr:8080"

    def __init__(self, trace):
        self.trace = trace
        self.sessions: list[tuple] = []
        self.replies: list[dict] = []
        self.buffers: list[bytes] = []
        self.respelled: dict[str, list[str]] = {}  # what the engine says it respelled
        self.prepared: list[tuple] = []
        self.unknown = (
            0,
            0,
        )  # the words it says it did not know, and those it respelled

    def start(self, language, phrases, spotting):
        self.sessions.append((language, list(phrases), spotting))
        return {"phrases": len(phrases), "dropped": [], "respelled": self.respelled}

    def prepare(self, language, phrases):
        self.prepared.append((language, list(phrases)))
        return {"unknown": self.unknown[0], "respelled": self.unknown[1]}

    def audio(self, pcm):
        self.buffers.append(pcm)
        return self.replies.pop(0) if self.replies else {"speech": False, "final": None}

    def stop(self):
        self.trace.add(("engine", "stop"))


class Feedback:
    def __init__(self, trace):
        self.trace = trace

    def begin_bip(self):
        self.trace.add(("bip", "begin"))

    def end_bip(self):
        self.trace.add(("bip", "end"))

    def listening(self):
        self.trace.add(("leds", "listening"))

    def heard(self, recognised):
        self.trace.add(("leds", "green" if recognised else "off"))

    def idle(self):
        self.trace.add(("leds", "idle"))

    def start_eyes(self):
        self.trace.add(("leds", "eyes on"))


class Dialog:
    """ALDialog's two callbacks; the second blocks while `answering` is set, as the real one
    returns once its answer has been said."""

    def __init__(self, trace):
        self.trace = trace
        self.answering = threading.Event()
        self.released = threading.Event()
        self.released.set()
        self.threshold = 0.5

    def getASRConfidenceThreshold(self):
        return self.threshold

    def wordsRecognizedCallback(self, value, words):
        self.trace.add(("dialog", "words", value, words))

    def endOfUtteranceCallback(self):
        self.answering.set()
        self.released.wait(5)
        self.answering.clear()
        self.trace.add(("dialog", "end"))
        return False


class Rig:
    def __init__(
        self,
        version,
        installed=("English", "French"),
        engine=True,
    ):
        self.trace = Trace()
        self.engine = Engine(self.trace) if engine else None
        self.dialog = Dialog(self.trace)
        self.callback: Callable | None = None
        self.listened = threading.Event()
        self.reports: list[str] = []  # the lines for NAOqi's log
        self.rec = core.Recognition(
            version,
            Memory(self.trace),
            self.engine,
            self._listen,
            self._unlisten,
            Feedback(self.trace),
            lambda: self.dialog,
            installed=installed,
            log=lambda msg: None,
            report=self.reports.append,
        )

    def _listen(self, callback):
        self.callback = callback
        self.listened.set()

    def _unlisten(self):
        self.callback = None
        self.listened.clear()

    def hear(self, *replies):
        """The engine answers these to the next buffers; a buffer is sent for each."""
        assert self.listened.wait(2) and self.engine is not None
        self.engine.replies.extend(replies)
        for _ in replies:
            assert self.callback is not None
            self.callback(1, 1365, [0, 0], b"\0\0" * 1365)

    def since(self, mark: int) -> list[tuple]:
        return self.trace.items[mark:]

    def mark(self) -> int:
        return len(self.trace.items)

    def close(self):
        self.dialog.released.set()
        self.rec.close()


@pytest.fixture(autouse=True)
def no_guard(monkeypatch):
    monkeypatch.setattr(core, "GUARD_S", 0.0)


@pytest.fixture
def rig():
    rigs: list[Rig] = []

    def make(version="2.1", **kw) -> Rig:
        r = Rig(version, **kw)
        rigs.append(r)
        return r

    yield make
    for r in rigs:
        r.close()


SPEECH = {"speech": True, "final": None}


def final(phrase, confidence=0.9):
    return {
        "speech": False,
        "final": {"phrase": phrase, "confidence": confidence, "text": phrase},
    }


def test_subscribe_returns_listening_after_the_begin_bip(rig):
    r = rig("2.1")
    assert r.trace.inserted["ALSpeechRecognition/Status"] == "Idle"
    r.rec.set_vocabulary(["yes", "no"], False)
    r.rec.subscribe("Test")  # returns once the statuses are raised, as the robot's
    assert r.trace.items == LISTEN_ON
    assert r.engine.sessions[-1] == ("English", ["yes", "no"], False)
    assert r.rec.subscribers_info() == [["Test", 30, 0.0]]


@pytest.mark.parametrize("version", ["2.1", "2.5"])
def test_a_recognition_raises_the_robots_sequence_then_listens_again(rig, version):
    """A NAO 2.1's, and a Pepper 2.5's: seen on one, the same bips and LEDs (Dec 7, 2026)."""
    r = rig(version)
    r.rec.set_vocabulary(["yes", "no"], False)
    r.rec.subscribe("Test")
    m = r.mark()
    r.hear(SPEECH, final("yes", 0.83))
    r.trace.wait(
        lambda items: items[-1] == ("leds", "listening") and len(items) > m + 10
    )
    assert r.since(m) == [
        ("SpeechDetected", 1),
        ("ALSpeechRecognition/Status", "SpeechDetected"),
        ("SpeechDetected", 0),
        ("ALSpeechRecognition/Status", "ListenOff"),
        ("bip", "end"),
        ("ALSpeechRecognition/ActiveListening", False),
        ("leds", "green"),
        ("WordRecognizedAndGrammar", ["yes", 0.83, "modifiable_grammar"]),
        ("WordRecognized", ["yes", 0.83]),
        ("LastWordRecognized", ["yes", 0.83]),
        ("RecoLatency", r.since(m)[10][1]),
        ("ALSpeechRecognition/Status", "EndOfProcess"),
        ("SpeechRecognition/endOfProcess", 1),
        ("bip", "begin"),
        ("ALSpeechRecognition/Status", "ListenOn"),
        ("ALSpeechRecognition/ActiveListening", True),  # IsRunning was already true
        ("leds", "listening"),
    ]
    assert len(r.engine.sessions) == 2  # a fresh session for the next utterance


def test_speech_that_is_no_phrase_raises_no_word(rig):
    r = rig("2.1")
    r.rec.set_vocabulary(["yes"], False)
    r.rec.subscribe("Test")
    m = r.mark()
    r.hear(SPEECH, final(""))
    r.trace.wait(
        lambda items: items[-1] == ("leds", "listening") and len(items) > m + 5
    )
    keys = [k for k, *_ in r.since(m)]
    assert "WordRecognized" not in keys and "WordRecognizedAndGrammar" not in keys
    assert ("ALSpeechRecognition/Status", "EndOfProcess") in r.since(m)
    assert ("leds", "off") in r.since(m)


def test_word_spotting_marks_both_sides_and_names_its_grammar(rig):
    r = rig("2.1")
    r.rec.set_vocabulary(["yes"], True)
    r.rec.subscribe("Test")
    assert r.engine.sessions[-1][2] is True
    m = r.mark()
    r.hear(final("yes", 0.5))
    r.trace.wait(lambda items: any(k == "WordRecognized" for k, *_ in items[m:]))
    assert (
        "WordRecognizedAndGrammar",
        ["<...> yes <...>", 0.5, "modifiable_grammar_wordspotting"],
    ) in r.since(m)


def listening_again(r: Rig, mark: int):
    """Listening (again): ActiveListening true."""
    r.trace.wait(
        lambda items: ("ALSpeechRecognition/ActiveListening", True) in items[mark:]
    )


def test_the_log_tells_the_listening_and_each_result_with_its_confidence(rig):
    r = rig("2.1")
    r.rec.set_vocabulary(["yes", "no"], False)
    r.rec.subscribe("Test")
    m = r.mark()
    r.hear(SPEECH, final("yes", 0.4681))
    listening_again(r, m)
    assert r.reports == [
        "listening ON: 2 phrases in English (modifiable_grammar)",
        "speech detected",
        "listening OFF: end of utterance",
        'result: "yes", confidence 0.4681, grammar modifiable_grammar',
        "listening ON: 2 phrases in English (modifiable_grammar)",
    ]


def test_the_log_tells_what_was_heard_when_it_is_none_of_the_phrases(rig):
    r = rig("2.8")
    r.rec.set_vocabulary(["yes"], False)
    r.rec.subscribe("Test")
    m = r.mark()
    rejected = {"phrase": "", "confidence": 0.0, "text": "yes please"}
    r.hear(SPEECH, {"speech": False, "final": rejected})
    listening_again(r, m)
    m = r.mark()
    r.hear(SPEECH, {"speech": False, "final": {"phrase": "", "text": ""}})
    listening_again(r, m)
    results = [line for line in r.reports if line.startswith("no result")]
    assert results == [
        'no result: heard "yes please", not one of the 1 phrase',
        "no result: no words in the speech",
    ]


def test_the_log_says_which_phrases_are_listened_for_by_their_sound(rig):
    r = rig("2.1")
    r.engine.respelled = {
        "Gangnam style": ["gang nom style"],
        "taichi dance": ["tay chy dance", "tait shy dance"],
    }
    r.rec.set_vocabulary(["Gangnam style", "taichi dance", "yes"], False)
    r.rec.subscribe("Test")
    assert r.reports[:2] == [
        (
            "2 phrases with words the engine does not know are listened for by their "
            "sound, for example 'Gangnam style' as 'gang nom style'"
        ),
        "listening ON: 3 phrases in English (modifiable_grammar)",
    ]


def _settled(predicate, timeout=3.0):
    """True once `predicate` holds, within the time the worker takes to see nothing is asked."""
    end = time.time() + timeout
    while time.time() < end and not predicate():
        time.sleep(0.02)
    return predicate()


def test_phrases_set_while_nothing_listens_are_sent_ahead_to_the_engine_once(rig):
    r = rig("2.1")
    r.engine.unknown = (1, 1)
    r.rec.set_vocabulary(["Gangnam style", "yes"], False)
    assert _settled(lambda: r.engine.prepared)
    time.sleep(
        0.6
    )  # more of the worker's turns: nothing changed, nothing is sent again
    assert r.engine.prepared == [("English", ["Gangnam style", "yes"])]
    assert r.engine.sessions == []  # no session: nothing listens
    assert r.reports == [
        (
            "1 words the engine does not know in the 2 phrases to come in English: "
            "1 respelled by their sound"
        )
    ]
    # another language has other words: its phrases are sent too
    r.rec.set_language("French")
    assert _settled(lambda: len(r.engine.prepared) == 2)
    assert r.engine.prepared[1] == ("French", ["Gangnam style", "yes"])
    # the listening then starts with what was prepared, and prepares nothing more
    r.rec.subscribe("Test")
    time.sleep(0.6)
    assert r.engine.sessions == [("French", ["Gangnam style", "yes"], False)]
    assert len(r.engine.prepared) == 2


def test_the_dialogs_grammar_is_sent_ahead_as_the_phrases_its_listening_will_have(
    rig, tmp_path: Path
):
    r = rig("2.1")
    bnf, lcf = tmp_path / "BNFtestEnglish.bnf", tmp_path / "BNFtestEnglish.lcf"
    bnf.write_text(BNF)
    r.rec.compile(str(bnf), str(lcf), "English")
    r.rec.add_context(str(lcf), "BNFtestEnglish")
    r.rec.add_word_list_to_slot("BNFtestEnglish", "robotname", ["nao"])
    r.rec.activate_rule("BNFtestEnglish", "start")
    r.rec.activate_rule("BNFtestEnglish", "other trig")
    assert _settled(lambda: r.engine.prepared)
    r.rec.subscribe("ALDialogWordRecognized", 30, 0.0)
    language, phrases, _ = r.engine.sessions[0]
    assert phrases and r.engine.prepared[-1] == (language, phrases)


def test_phrases_set_as_the_listening_starts_go_to_the_session_alone(rig):
    r = rig("2.1")
    r.rec.set_vocabulary(["yes"], False)
    r.rec.subscribe("Test")
    time.sleep(0.6)
    assert r.engine.sessions == [("English", ["yes"], False)]
    assert r.engine.prepared == []
    assert r.reports == ["listening ON: 1 phrase in English (modifiable_grammar)"]


def test_the_log_shows_a_spotted_phrase_in_what_was_said(rig):
    r = rig("2.1")
    r.rec.set_vocabulary(["yes"], True)
    r.rec.subscribe("Test")
    m = r.mark()
    spotted = {"phrase": "yes", "confidence": 0.61, "text": "oh yes please"}
    r.hear({"speech": False, "final": spotted})
    listening_again(r, m)
    assert r.reports[0] == (
        "listening ON: 1 phrase in English "
        "(modifiable_grammar_wordspotting, word spotting)"
    )
    assert (
        'result: "yes" in "oh yes please", confidence 0.6100, '
        "grammar modifiable_grammar_wordspotting"
    ) in r.reports


def test_the_log_says_when_the_dialogs_threshold_drops_a_result(rig, tmp_path: Path):
    """The case a person testing a dialog needs: the phrase was heard, too unsure for it."""
    r = rig("2.1")
    bnf, lcf = tmp_path / "BNFtestEnglish.bnf", tmp_path / "BNFtestEnglish.lcf"
    bnf.write_text(BNF)
    r.rec.compile(str(bnf), str(lcf), "English")
    r.rec.add_context(str(lcf), "BNFtestEnglish")
    r.rec.add_word_list_to_slot("BNFtestEnglish", "robotname", ["nao"])
    r.rec.activate_rule("BNFtestEnglish", "start")
    r.rec.activate_rule("BNFtestEnglish", "other trig")
    r.rec.subscribe("ALDialogWordRecognized", 30, 0.0)
    for confidence in (0.42, 0.8):
        m = r.mark()
        r.hear(SPEECH, final("goodbye", confidence))
        listening_again(r, m)
    assert r.reports[0] == (
        "listening ON: 1 phrase in English (BNFtestEnglish, for ALDialog)"
    )
    results = [line for line in r.reports if line.startswith("result")]
    assert results == [
        (
            'result: "goodbye", confidence 0.4200, grammar BNFtestEnglish, '
            "under ALDialog's threshold 0.50: not understood"
        ),
        (
            'result: "goodbye", confidence 0.8000, grammar BNFtestEnglish, '
            "to ALDialog (threshold 0.50)"
        ),
    ]


def test_the_log_says_why_listening_stops(rig):
    r = rig("2.1")
    r.rec.set_vocabulary(["yes"], False)
    r.rec.subscribe("Test")
    r.rec.pause(True)
    r.rec.pause(False)
    r.rec.set_language("French")  # while listening: a new session, logged as such
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and r.engine.sessions[-1][0] != "French":
        time.sleep(0.02)
    r.rec.unsubscribe("Test")
    assert r.reports == [
        "listening ON: 1 phrase in English (modifiable_grammar)",
        "listening OFF: paused",
        "listening ON: 1 phrase in English (modifiable_grammar)",
        "listening for 1 phrase in French (modifiable_grammar)",
        "listening OFF: no subscriber",
    ]


def test_unsubscribe_resets_the_words_and_stops_running(rig):
    r = rig("2.1")
    r.rec.subscribe("Test")
    m = r.mark()
    r.rec.unsubscribe("Test")
    assert r.since(m) == [
        ("SpeechDetected", 0),
        ("RecoLatency", 0),
        ("NoiseRecognized", 0),
        ("WordRecognized", ["", -3.0]),
        ("WordRecognizedAndGrammar", ["", -3.0, ""]),
        ("ALSpeechRecognition/Status", "Stop"),
        ("ALSpeechRecognition/Status", "ListenOff"),
        ("bip", "end"),
        ("ALSpeechRecognition/ActiveListening", False),
        ("ALSpeechRecognition/IsRunning", False),
        ("leds", "idle"),
        ("engine", "stop"),
    ]
    assert not r.listened.is_set()  # the microphones are let go


def test_pause_stops_and_resumes_listening_but_keeps_running(rig):
    r = rig("2.1")
    r.rec.subscribe("Test")
    m = r.mark()
    r.rec.pause(True)
    assert r.since(m) == [
        ("SpeechDetected", 0),
        ("ALSpeechRecognition/Status", "Stop"),
        ("ALSpeechRecognition/Status", "ListenOff"),
        ("bip", "end"),
        ("ALSpeechRecognition/ActiveListening", False),
        ("leds", "idle"),
        ("engine", "stop"),
    ]
    m = r.mark()
    r.rec.pause(False)
    assert r.since(m) == [
        x for x in LISTEN_ON if x[0] != "ALSpeechRecognition/IsRunning"
    ]


def test_the_vocabulary_cannot_change_while_listening_but_can_while_paused(rig):
    r = rig("2.1")
    r.rec.subscribe("Test")
    with pytest.raises(RuntimeError, match="You need to stop or pause the ASR engine"):
        r.rec.set_vocabulary(["yes"], False)
    r.rec.pause(True)
    r.rec.set_vocabulary(["yes"], False)
    r.rec.pause(False)
    assert r.engine.sessions[-1][1] == ["yes"]


def test_without_the_audio_expression_no_bip_is_played(rig):
    r = rig("2.1")
    r.rec.audio_expression = False
    r.rec.visual_expression = False
    r.rec.subscribe("Test")
    r.rec.unsubscribe("Test")
    assert not any(k in ("bip", "leds") for k, *_ in r.trace.items)


def test_a_naos_28_recognition_leaves_its_feedback_to_signs_and_feedback(rig):
    r = rig("2.8")
    r.rec.subscribe("Test")
    r.rec.unsubscribe("Test")
    assert not any(k in ("bip", "leds") for k, *_ in r.trace.items)
    # what signs-and-feedback calls instead
    handlers = {name: h for name, _, _, h in core.methods("2.8")}
    handlers["_playBipStart"](r.rec)
    handlers["_startEyesRotation"](r.rec)
    assert r.trace.items[-2:] == [("bip", "begin"), ("leds", "eyes on")]


def test_a_nao6s_recognition_raises_listen_on_each_time_it_listens(rig):
    """The 2.8 dialog says "Listening" on ListenOn, and signs-and-feedback bips on that: each
    start of listening raises it, after an utterance (recognised or not) and a pause too."""
    r = rig("2.8")
    r.rec.set_vocabulary(["yes"], False)
    r.rec.subscribe("Test")
    m = r.mark()
    r.hear(SPEECH, final("yes", 0.9))
    listening_again(r, m)
    m = r.mark()
    r.hear(SPEECH, {"speech": False, "final": {"phrase": "", "text": "no"}})
    listening_again(r, m)
    r.rec.pause(True)
    m = r.mark()
    r.rec.pause(False)
    listening_again(r, m)
    statuses = [v for k, v in r.trace.items if k == "ALSpeechRecognition/Status"]
    assert (
        statuses.count("ListenOn") == 4
    )  # subscribe, after each utterance, after the pause
    assert statuses.count("EndOfProcess") == 2 and "Stop" in statuses
    active = [v for k, v in r.trace.items if k == "ALSpeechRecognition/ActiveListening"]
    assert active.count(True) == 4  # subscribe, after each utterance, after the pause


def _hidden(version):
    return {name: h for name, _, _, h in core.methods(version)}


def bips(r: Rig, mark: int) -> list[str]:
    return [v for k, v in r.since(mark) if k == "bip"]


def test_a_nao6s_hidden_bips_are_silent_with_the_audio_expression_off(rig):
    r = rig("2.8")
    h = _hidden("2.8")
    m = r.mark()
    h["_playBipStart"](r.rec)
    h["_playBipStop"](r.rec)
    assert bips(r, m) == ["begin", "end"]
    r.rec.audio_expression = (
        False  # setAudioExpression(False): Life's stop gesture, sleep
    )
    m = r.mark()
    h["_playBipStart"](r.rec)
    h["_playBipStop"](r.rec)
    assert bips(r, m) == []


def test_a_nao6s_silent_next_bip_holds_until_listening_next_starts_or_stops(rig):
    r = rig("2.8")
    h = _hidden("2.8")
    r.rec.set_vocabulary(["yes"], False)
    h["_silentNextBipOn"](r.rec)
    h["_silentNextBipOff"](r.rec)
    m = r.mark()
    h["_playBipStart"](r.rec)
    h["_playBipStop"](r.rec)
    h["_playBipStart"](r.rec)  # still silenced: only listening consumes the switch
    assert bips(r, m) == []
    # listening starts: the begin switch is consumed, the end one stays
    r.rec.subscribe("Test")
    m = r.mark()
    h["_playBipStart"](r.rec)
    h["_playBipStop"](r.rec)
    assert bips(r, m) == ["begin"]
    # listening stops at the end of an utterance: the end switch is consumed
    m = r.mark()
    r.hear(SPEECH, final("yes", 0.9))
    listening_again(r, m)
    m = r.mark()
    h["_playBipStop"](r.rec)
    assert bips(r, m) == ["end"]
    # pause clears both, whatever comes after
    h["_silentNextBipOn"](r.rec)
    h["_silentNextBipOff"](r.rec)
    r.rec.pause(True)
    m = r.mark()
    h["_playBipStart"](r.rec)
    h["_playBipStop"](r.rec)
    assert bips(r, m) == ["begin", "end"]


def test_on_2_1_the_silent_next_bip_switches_change_nothing(rig):
    r = rig("2.1")
    h = _hidden("2.1")
    r.rec.set_vocabulary(["yes"], False)
    h["_silentNextBipOn"](r.rec)
    h["_silentNextBipOff"](r.rec)
    m = r.mark()
    r.rec.subscribe("Test")
    r.rec.unsubscribe("Test")
    assert bips(r, m) == ["begin", "end"]
    assert ("ALSpeechRecognition/Status", "ListenOn") in r.since(m)


def test_the_beamformer_is_on_while_the_dialog_says_so(rig):
    """A Pepper's signs-and-feedback lights the shoulders only while it reads True."""
    r = rig("2.5")
    handlers = {name: h for name, _, _, h in core.methods("2.5")}
    assert handlers["_beamformerEnabled"](r.rec) is False
    handlers["_enableBeamformer"](r.rec)
    assert handlers["_beamformerEnabled"](r.rec) is True
    handlers["_disableBeamformer"](r.rec)
    assert handlers["_beamformerEnabled"](r.rec) is False


def test_the_module_knows_the_languages_the_engine_has_a_model_for():
    """The module's list and the engine's table agree (the config's language packs too)."""
    from naoqi_sim.config import LANGUAGES

    assert core.LANGUAGES == LANGUAGES


def test_languages_are_the_installed_ones_the_engine_has(rig):
    r = rig("2.1", installed=("Danish", "French", "German"))
    assert r.rec.languages == ["French", "German"] and r.rec.language == "French"
    with pytest.raises(
        RuntimeError, match="does not support the following language: Danish"
    ):
        r.rec.set_language("Danish")
    assert r.rec.language == "French"
    r.rec.set_language("German")
    assert r.rec.language == "German"
    deaf = rig("2.1", installed=("Japanese",))
    deaf.rec.subscribe("Test")  # nothing to listen in: no listening
    assert deaf.trace.items == []


def test_parameters_are_the_robots(rig):
    r21, r25, r28 = rig("2.1"), rig("2.5"), rig("2.8")
    assert r21.rec.get_parameter("Sensitivity") == 0.5
    r21.rec.set_parameter("Sensitivity", 0.7)
    assert r21.rec.get_parameter("Sensitivity") == 0.7
    with pytest.raises(
        RuntimeError, match="This engine does not support NbHypotheses setting"
    ):
        r21.rec.get_parameter("NbHypotheses")
    # the 2.5 and 2.8 dialogs set it as they stop; refused, the dialog never restarts
    r25.rec.set_parameter("NbHypotheses", 1.0)
    assert r25.rec.get_parameter("NbHypotheses") == 1.0
    r28.rec.set_parameter("NbHypotheses", 1.0)
    with pytest.raises(RuntimeError, match="does not support Timeout setting"):
        r28.rec.set_parameter("Timeout", 3000)
    assert r21.rec.get_context_param("ctx", "AccuracyRatio") == 1.0


BNF = """#BNF+EMV1.1;
!grammar "BNFtestEnglish";
!start <start>;
!slot<robotname>;
!activatable<greet trig>;
!activatable<other trig>;
<start>:<greet trig>|<other trig>;
<greet trig>:<r1>;
<other trig>:<r2>;
<r1>:hello <robotname>;
<r2>:goodbye;
"""


def test_the_21_dialogs_grammar_is_compiled_and_its_active_rules_listened_for(
    rig, tmp_path: Path
):
    r = rig("2.1")
    bnf, lcf = tmp_path / "BNFtestEnglish.bnf", tmp_path / "BNFtestEnglish.lcf"
    bnf.write_text(BNF)
    # what the dialog calls, in its order (measured)
    r.rec.compile(str(bnf), str(lcf), "English")
    assert lcf.exists()  # the dialog finds the file it expects
    r.rec.remove_all_contexts()
    r.rec.add_context(str(lcf), "BNFtestEnglish")
    r.rec.deactivate_all_rules("BNFtestEnglish")
    r.rec.add_word_list_to_slot("BNFtestEnglish", "robotname", ["nao"])
    r.rec.activate_rule("BNFtestEnglish", "start")
    r.rec.activate_rule("BNFtestEnglish", "greet trig")
    r.rec.subscribe("ALDialogWordRecognized", 30, 0.0)
    assert r.engine.sessions[-1] == ("English", ["hello nao"], False)

    m = r.mark()
    r.dialog.released.clear()  # the dialog is saying its answer until released
    r.hear(SPEECH, final("hello nao", 0.7))
    assert r.dialog.answering.wait(2)
    # meanwhile the microphones hear the robot's answer: nothing of it is listened to
    heard_before = len(r.engine.buffers)
    if r.callback is not None:
        r.callback(1, 1365, [0, 0], b"\1\0" * 1365)
    r.dialog.released.set()
    r.trace.wait(
        lambda items: (
            items[-1] == ("leds", "listening") and ("dialog", "end") in items[m:]
        )
    )
    assert ("dialog", "words", ["hello nao", 0.7, "BNFtestEnglish"], 2) in r.since(m)
    assert (
        "WordRecognizedAndGrammar",
        ["hello nao", 0.7, "BNFtestEnglish"],
    ) in r.since(m)
    time.sleep(0.1)
    assert len(r.engine.buffers) == heard_before
    # listening again comes after the answer, never during it
    after = r.since(m)
    assert after.index(("dialog", "end")) < after.index(
        ("ALSpeechRecognition/Status", "ListenOn")
    )


def test_the_28_dialogs_grammar_comes_through_its_compiler_service(rig, tmp_path: Path):
    r = rig("2.8")
    bnf, lcf = tmp_path / "BNFwelcomeEnglish.bnf", tmp_path / "BNFwelcomeEnglish.lcf"
    bnf.write_text(BNF)
    # what the 2.8 dialog calls, in its order (measured): the grammar to the compiler service,
    # then the context on the recognition, its rules, its sets
    compile_ = {name: handler for name, _, _, handler in core.COMPILER_METHODS}[
        "compile"
    ]
    assert compile_(r.rec, str(bnf), str(lcf), "English") is True
    assert lcf.exists()  # the dialog looks for the file before it starts
    r.rec.create_context_set([], "SLM")
    r.rec.create_context(str(lcf), "BNFwelcomeEnglish")
    r.rec.deactivate_all_rules("BNFwelcomeEnglish")
    r.rec.activate_rule("BNFwelcomeEnglish", "start")
    r.rec.create_context_set(["BNFwelcomeEnglish"], "BNF")
    assert r.rec.get_context_sets() == ["BNF", "SLM"]
    r.rec.activate_rule("BNFwelcomeEnglish", "greet trig")
    r.rec.add_word_list_to_slot("BNFwelcomeEnglish", "robotname", ["nao"])
    r.rec.subscribe("ALDialogWordRecognized")
    assert r.engine.sessions[-1] == ("English", ["hello nao"], False)
    # 2.8 plays and lights nothing by itself: a NAO 6's feedback application does
    assert not any(k in ("bip", "leds") for k, *_ in r.trace.items)

    m = r.mark()
    r.hear(final("hello nao", 1.0))
    r.trace.wait(lambda items: ("dialog", "end") in items[m:])
    assert ("dialog", "words", ["hello nao", 1.0, "BNFwelcomeEnglish"], 2) in r.since(m)

    # a list the dialog fills later (an application's name) is listened for from then on
    r.rec.add_word_list_to_slot("BNFwelcomeEnglish", "robotname", ["nao", "robot"])
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and len(r.engine.sessions[-1][1]) < 2:
        time.sleep(0.02)
    assert r.engine.sessions[-1][1] == ["hello nao", "hello robot"]


def test_slot_words_given_as_utf8_bytes_are_listened_for(rig, tmp_path: Path):
    """NAOqi 2.1's Python hands the dialog's lists over as UTF-8 bytes: a French application's
    trigger ("Ardeur B\u00e8teur") once stopped the recognition from listening at all."""
    r = rig("2.1")
    bnf, lcf = tmp_path / "BNFtestEnglish.bnf", tmp_path / "BNFtestEnglish.lcf"
    bnf.write_text(BNF)
    r.rec.compile(str(bnf), str(lcf), "English")
    r.rec.add_context(str(lcf), "BNFtestEnglish")
    r.rec.add_word_list_to_slot(
        "BNFtestEnglish", b"robotname", ["Ardeur B\u00e8teur".encode("utf-8"), b"nao"]
    )
    r.rec.activate_rule("BNFtestEnglish", b"start")
    r.rec.activate_rule("BNFtestEnglish", b"greet trig")
    r.rec.subscribe("ALDialogWordRecognized", 30, 0.0)

    assert r.engine.sessions[-1] == (
        "English",
        ["hello Ardeur B\u00e8teur", "hello nao"],
        False,
    )


def test_a_vocabulary_given_as_utf8_bytes_is_listened_for(rig):
    r = rig("2.1")
    r.rec.set_vocabulary(["\u00e9t\u00e9".encode("utf-8"), b"oui"], False)
    r.rec.subscribe("script", 30, 0.0)

    assert r.engine.sessions[-1] == ("English", ["\u00e9t\u00e9", "oui"], False)


def test_a_context_without_a_grammar_is_listened_for_as_nothing(rig, tmp_path: Path):
    """The dialog names a compiled file it never had compiled: the context exists, empty."""
    r = rig("2.8")
    r.rec.create_context(str(tmp_path / "missing.lcf"), "")
    r.rec.activate_rule("", "start")
    r.rec.subscribe("ALDialogWordRecognized")
    assert r.engine.sessions[-1] == ("English", [], False)
    assert r.rec.get_contexts() == [""]


def test_without_an_engine_the_statuses_follow_and_the_microphones_stay_free(rig):
    r = rig("2.1", engine=False)
    r.rec.subscribe("Test")
    assert ("ALSpeechRecognition/Status", "ListenOn") in r.trace.items
    time.sleep(0.3)
    assert not r.listened.is_set()


# The methods the dialog calls (measured with a recording module, Nov 2026): a missing one stops
# the dialog without a word.
DIALOG_21 = [
    "pause",
    "getAudioExpression",
    "setAudioExpression",
    "getLanguage",
    "setLanguage",
    "getAvailableLanguages",
    "compile",
    "addContext",
    "removeContext",
    "removeAllContext",
    "pushContexts",
    "popContexts",
    "setContextParam",
    "activateRule",
    "deactivateRule",
    "deactivateAllRules",
    "addWordListToSlot",
    "_enableAudioLogging",
    "_enableFreeSpeechToText",
    "_disableFreeSpeechToText",
    "_isFreeSpeechToTextAvailable",
    "_remoteConsumptionOk",
    "_getVersion",
    "subscribe",
    "unsubscribe",
    "setVisualExpressionMode",
]
DIALOG_28 = [
    "pause",
    "getAudioExpression",
    "setAudioExpression",
    "getLanguage",
    "setLanguage",
    "getAvailableLanguages",
    "addContext",
    "removeContext",
    "removeAllContext",
    "setContextParam",
    "activateRule",
    "deactivateRule",
    "deactivateAllRules",
    "addWordListToSlot",
    "_enableAudioLogging",
    "_enableFreeSpeechToText",
    "_disableFreeSpeechToText",
    "_isFreeSpeechToTextAvailable",
    "_remoteConsumptionOk",
    "createContext",
    "deleteContext",
    "getContexts",
    "createContextSet",
    "addContextSet",
    "addContextToSet",
    "removeContextFromSet",
    "removeContextSet",
    "eraseContextSet",
    "deleteAllContextSets",
    "getContextSets",
    "activateAllRules",
    "setParameter",
    "setVisualExpression",
    "subscribe",
    "unsubscribe",
    "_connectRemote",
    "_disconnectRemote",
    "_enableBeamformer",
    "_disableBeamformer",
    "_playBipStart",
    "_playBipStop",
    "_startEyesRotation",
    "_stopEyesRotation",
    "_startEarsRotation",
    "_stopEarsRotation",
]


@pytest.mark.parametrize(
    ("version", "called"), [("2.1", DIALOG_21), ("2.8", DIALOG_28)]
)
def test_every_method_the_dialog_calls_is_answered(version, called):
    names = [name for name, *_ in core.methods(version)]
    assert sorted(set(called) - set(names)) == []
    assert len(names) == len(set(names))
    versions = {name: handler for name, _, _, handler in core.methods(version)}
    assert versions["_getVersion"](None) == core.VERSIONS[version]


def test_the_engine_client_reports_silence_when_unreachable():
    logged: list[str] = []
    engine = core.Engine("http://127.0.0.1:9", timeout=0.2, log=logged.append)
    assert engine.start("English", ["yes"], False) is None
    assert engine.audio(b"\0\0") is None
    assert len(logged) == 1  # once per run of failures
    assert core.Engine("", log=logged.append).audio(b"\0\0") is None


def test_the_bips_are_short_tones(tmp_path: Path):
    import wave

    path = core.write_bip(str(tmp_path / "bip.wav"), 900.0, 1500.0)
    with wave.open(path) as w:
        assert w.getnchannels() == 1 and w.getframerate() == 16000
        assert abs(w.getnframes() / 16000 - core.BIP_S) < 0.001
