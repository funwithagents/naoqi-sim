"""The speech recognition engine's sessions and HTTP plumbing with a fake model and a scripted
recogniser (no Vosk, no network), and the recipe's pins (specs/container/asr-engine.md)."""

import hashlib
import importlib.util
import io
import json
import re
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from naoqi_sim.config import LANGUAGES, SPEECH_LANGUAGES, SetupSettings

_ENGINE = Path(__file__).resolve().parent.parent / "docker" / "asr-engine"


def _load_server() -> Any:
    # By path: the other engines' server.py also want the name `server`.
    spec = importlib.util.spec_from_file_location("asr_server", _ENGINE / "server.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = _load_server()


class ScriptedRecognizer:
    """Plays a script, one step per buffer: ("partial", text) while hearing, ("silence",) for
    nothing, ("final", text, [confidences]) to end an utterance with that text."""

    def __init__(self, grammar, script):
        self.grammar = grammar
        self.script = list(script)
        self.buffers: list[bytes] = []
        self._step: tuple = ("silence",)

    def AcceptWaveform(self, pcm):
        self.buffers.append(pcm)
        self._step = self.script.pop(0) if self.script else ("silence",)
        return self._step[0] == "final"

    def PartialResult(self):
        text = self._step[1] if self._step[0] == "partial" else ""
        return json.dumps({"partial": text})

    def Result(self):
        _, text, confidences = self._step
        words = [{"word": w, "conf": c} for w, c in zip(text.split(), confidences)]
        return json.dumps({"text": text, "result": words})


class FakeModel:
    """Knows the words given; every recogniser it builds plays `script`. `sounds` says how
    words sound (its own and others), as the real model's table and eSpeak NG do."""

    def __init__(self, words, script=(), sounds=None):
        self.words = set(words)
        self.script = list(script)
        self.recognizers: list[ScriptedRecognizer] = []
        self.sounds = dict(sounds or {})

    def knows(self, word):
        return word in self.words

    def say(self, words):
        return {w: self.sounds[w] for w in words if w in self.sounds}

    def respell(self, sounds):
        index = server.Sounds(
            [(w, s) for w, s in self.sounds.items() if w in self.words]
        )
        found = {sound: index.respell(sound) for sound in sounds}
        return {sound: variants for sound, variants in found.items() if variants}

    def recognizer(self, phrases):
        rec = ScriptedRecognizer(phrases + [server.UNKNOWN], self.script)
        self.recognizers.append(rec)
        return rec


WORDS = [
    "hello",
    "robot",
    "what",
    "time",
    "is",
    "it",
    "je",
    "veux",
    "une",
    "pomme",
    "quelle",
    "heure",
    "est",
    "il",
    "yes",
    "no",
]


def _session(script, phrases=("hello robot", "what time is it"), spotting=False):
    model = FakeModel(WORDS, script)
    return server.Session(model, list(phrases), spotting), model


def test_each_language_pack_has_a_recognition_model():
    """The config's languages are the ones with a voice and a model: the engine has the models
    of exactly those (Danish, Finnish and Norwegian have a voice only), each hash-pinned."""
    assert tuple(server.MODELS) == LANGUAGES
    assert set(LANGUAGES) == set(SPEECH_LANGUAGES) - {"Danish", "Finnish", "Norwegian"}
    assert set(server.MODEL_SHA256) == set(server.MODELS.values())
    assert (
        server.MODELS["Portuguese"] == server.MODELS["Brazilian"]
    )  # no model of its own
    assert server.DEFAULT_LANGUAGES == SetupSettings().available_languages


def test_the_installed_languages_are_named_once_each_and_need_a_model():
    assert server.installed_languages("German, English ,German") == (
        "German",
        "English",
    )
    assert server.installed_languages("") == server.DEFAULT_LANGUAGES
    with pytest.raises(ValueError, match="no model for Danish"):
        server.installed_languages("English,Danish")


# -- models: the image, the volume, a first use's download -------------------------


@pytest.fixture
def model_roots(tmp_path, monkeypatch):
    """An image root and a volume root for the models, both empty."""
    builtin, volume = tmp_path / "builtin", tmp_path / "volume"
    monkeypatch.setattr(server, "BUILTIN_DIR", str(builtin))
    monkeypatch.setattr(server, "MODEL_DIR", str(volume))
    return builtin, volume


def put_model(root: Path, name: str) -> Path:
    (root / name / "conf").mkdir(parents=True)
    return root / name


def archive(name: str) -> bytes:
    """A model's archive as the model site serves it: one folder named after the model. The same
    bytes at every call: its entries carry a fixed time, where `writestr` with a bare name stamps
    the clock's, and the pin is hashed from another call than the one the site serves."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for entry, data in (
            (f"{name}/conf/model.conf", b"--min-active=200\n"),
            (f"{name}/am/final.mdl", b"weights"),
        ):
            z.writestr(zipfile.ZipInfo(entry, date_time=(2020, 1, 1, 0, 0, 0)), data)
    return buffer.getvalue()


@pytest.fixture
def model_site(monkeypatch):
    """A fake model site: the URLs fetched, each answered with the model's archive, whose hash
    the engine is pinned to."""
    urls: list[str] = []
    archives: dict[str, bytes] = {}

    def urlopen(url, timeout=0):
        urls.append(url)
        name = url.rsplit("/", 1)[1].removesuffix(".zip")
        return io.BytesIO(archives.setdefault(name, archive(name)))

    pins = {
        name: hashlib.sha256(archive(name)).hexdigest() for name in server.MODEL_SHA256
    }
    monkeypatch.setattr(server, "MODEL_SHA256", pins)
    monkeypatch.setattr(server.urllib.request, "urlopen", urlopen)
    return urls, archives


def test_a_model_in_the_image_is_never_fetched(model_roots, model_site):
    builtin, _ = model_roots
    path = put_model(builtin, server.MODELS["English"])
    assert server.ensure_model("English") == str(path)
    assert model_site[0] == []


def test_a_model_the_volume_has_is_reused(model_roots, model_site):
    _, volume = model_roots
    path = put_model(volume, server.MODELS["German"])
    assert server.ensure_model("German") == str(path)
    assert model_site[0] == []


def test_a_missing_model_is_fetched_into_the_volume_checked_and_unpacked(
    model_roots, model_site
):
    _, volume = model_roots
    name = server.MODELS["Spanish"]
    path = server.ensure_model("Spanish")
    assert model_site[0] == [f"https://alphacephei.com/vosk/models/{name}.zip"]
    assert path == str(volume / name)
    assert (volume / name / "am" / "final.mdl").read_bytes() == b"weights"
    assert sorted(p.name for p in volume.iterdir()) == [
        name
    ]  # no archive, no temp folder
    assert server.ensure_model("Spanish") == path and len(model_site[0]) == 1


def test_a_model_with_the_wrong_hash_is_refused_and_leaves_nothing(
    model_roots, model_site
):
    _, volume = model_roots
    name = server.MODELS["Italian"]
    model_site[1][name] = archive(name) + b"tampered"
    with pytest.raises(ValueError, match=f"{name}.zip has SHA-256"):
        server.ensure_model("Italian")
    assert list(volume.iterdir()) == []


def test_a_download_that_dies_leaves_no_half_model(model_roots, monkeypatch):
    _, volume = model_roots

    class Dies(io.BytesIO):
        def read(self, size=-1, /):
            raise OSError("connection reset")

    monkeypatch.setattr(server.urllib.request, "urlopen", lambda url, timeout=0: Dies())
    with pytest.raises(OSError):
        server.ensure_model("Russian")
    assert list(volume.iterdir()) == []


def test_the_installed_languages_models_are_loaded_once_each(model_roots, model_site):
    """Portuguese and Brazilian share one model, loaded once; English comes from the image."""
    builtin, _ = model_roots
    put_model(builtin, server.MODELS["English"])
    loaded: list[str] = []

    class Loaded:
        def __init__(self, path):
            loaded.append(Path(path).name)

    models = server.load_models(("English", "Brazilian", "Portuguese"), Loaded)
    assert list(models) == ["English", "Brazilian", "Portuguese"]
    assert models["Brazilian"] is models["Portuguese"]
    assert loaded == [server.MODELS["English"], server.MODELS["Brazilian"]]
    assert model_site[0] == [
        f"https://alphacephei.com/vosk/models/{server.MODELS['Brazilian']}.zip"
    ]


def test_phrases_are_normalised_and_those_with_unknown_words_dropped():
    session, model = _session(
        [], ["Hello, Robot!", "Quelle heure est-il ?", "hello robot", "bonjour kiwi"]
    )
    assert sorted(session.phrases) == ["hello robot", "quelle heure est il"]
    assert session.dropped == ["bonjour kiwi"]
    # the recogniser gets each phrase once, normalised, and the unknown-speech token
    assert model.recognizers[0].grammar == [
        "hello robot",
        "quelle heure est il",
        "[unk]",
    ]


# --- Words the model does not know ------------------------------------------------------

# How the fake model's words sound, one letter a sound, and two words it does not know.
SOUNDS = {
    "gang": "gaN",
    "nam": "nam",
    "can": "kan",
    "style": "stYl",
    "dance": "dans",
    "hello": "helo",
    "gangnam": "gaNnam",
    "zzyx": "qqq",
}
KNOWN = ["gang", "nam", "can", "style", "dance", "hello"]


def _sound_session(script, phrases, spotting=False):
    model = FakeModel(KNOWN, script, SOUNDS)
    return server.Session(model, list(phrases), spotting), model


def test_a_phrase_with_an_unknown_word_is_listened_for_as_known_words_that_sound_the_same():
    session, model = _sound_session(
        [("partial", "gang"), ("final", "gang nam style", [0.9, 0.8, 1.0])],
        ["Gangnam Style!", "hello", "zzyx dance"],
    )
    assert session.respelled == {"Gangnam Style!": ["gang nam style"]}
    assert session.dropped == ["zzyx dance"]  # no known words sound like it
    assert model.recognizers[0].grammar == ["gang nam style", "hello", "[unk]"]
    session.feed(b"")
    final = session.feed(b"")["final"]
    # the caller gets its own phrase back, never the respelling
    assert final["phrase"] == "Gangnam Style!" and final["confidence"] == 0.8
    assert final["text"] == "gang nam style"


def test_a_respelling_never_takes_the_place_of_a_phrase_the_list_has():
    session, _ = _sound_session(
        [("final", "gang nam style", [1.0, 1.0, 1.0])],
        ["gangnam style", "gang nam style"],
    )
    assert session.respelled == {} and session.dropped == ["gangnam style"]
    assert session.feed(b"")["final"]["phrase"] == "gang nam style"


def test_a_respelled_phrase_heard_as_other_words_of_the_list_is_matched_by_its_sound():
    # "gangnam style" (gaNnamstYl) heard as "can nam style" (kannamstYl): 2 sounds of 10
    session, _ = _sound_session(
        [("final", "can nam style", [0.7, 0.9, 1.0])], ["gangnam style", "can", "dance"]
    )
    final = session.feed(b"")["final"]
    assert final["phrase"] == "gangnam style" and final["confidence"] == 0.7


@pytest.mark.parametrize(
    "heard",
    [
        "gang style",  # 3 sounds of 10 missing: too far
        "can dance",
        "can [unk] style",
    ],
)
def test_speech_that_does_not_sound_like_a_respelled_phrase_is_unknown(heard):
    session, _ = _sound_session(
        [("final", heard, [1.0] * len(heard.split()))],
        ["gangnam style", "can", "dance"],
    )
    assert session.feed(b"")["final"]["phrase"] == ""


def test_a_phrase_of_known_words_is_never_matched_by_sound():
    # "can nam" is one sound from the listed "gang nam", whose words the model all knows
    session, _ = _sound_session([("final", "can nam", [1.0, 1.0])], ["gang nam", "can"])
    assert session.feed(b"")["final"]["phrase"] == ""


def test_matching_by_sound_follows_word_spotting():
    script = [("final", "[unk] can nam style", [1.0, 0.7, 0.9, 1.0])]
    plain, _ = _sound_session(script, ["gangnam style", "dance"])
    assert plain.feed(b"")["final"]["phrase"] == ""
    spotting, _ = _sound_session(script, ["gangnam style", "dance"], spotting=True)
    final = spotting.feed(b"")["final"]
    assert final["phrase"] == "gangnam style"
    assert (final["lead"], final["trail"]) == (True, False)


def test_a_sound_is_spelled_with_the_fewest_known_words():
    index = server.Sounds(
        [("gang", "gaN"), ("nam", "nam"), ("ga", "ga"), ("n", "N"), ("gangs", "gaNs")]
    )
    # one word when one sounds so; else the fewest, the one-sound word last
    assert index.respell("gaN")[0] == (1.0, "gang")
    assert [words for _, words in index.respell("gaNnam")] == ["gang nam"]
    assert index.respell("xyz") == []


def test_a_word_one_sound_away_stands_for_a_piece_but_never_with_another_first_sound():
    index = server.Sounds([("stable", "stabl"), ("able", "tajl"), ("la", "la")])
    # "stajl": "stabl" has one other sound; "tajl" lacks the first sound and is not taken
    assert [words for _, words in index.respell("stajl")] == ["stable"]
    assert index.respell("stajl")[0][0] == 1.0 + server.Sounds.NEAR
    # one sound less, one sound more
    assert [w for _, w in index.respell("stbl")] == ["stable"]
    assert [w for _, w in index.respell("staabl")] == ["stable"]
    assert index.respell("xtabl") == []


def test_phonemes_become_plain_sounds():
    assert server.sound_of("ɡˈæŋnɑːm") == "ɡæŋnɑm"
    # a word eSpeak NG says in another language keeps its sounds, not the marks
    assert server.sound_of("(en)lˈaʊndʒ(fr)") == "laʊndʒ"
    assert server.distance("kannamstYl", "gaNnamstYl") == 2
    assert server.distance("abc", "abc") == 0 and server.distance("", "abc") == 3


def test_a_batch_espeak_miscounts_is_halved_until_the_word_at_fault_is_alone():
    calls = []

    def espeak(words, voice):
        calls.append(list(words))
        # "bad" comes back as two lines: any batch holding it is refused
        return None if "bad" in words else [w.upper() for w in words]

    assert server.phonemize(["a", "b", "bad", "c"], "en-us", espeak) == [
        "A",
        "B",
        "",
        "C",
    ]
    assert calls[0] == ["a", "b", "bad", "c"] and ["bad"] in calls
    assert server.phonemize([], "en-us", espeak) == []


def _symbol_table(symbols):
    table = server.SYMBOL_TABLE_MAGIC + b"\x09\0\0\0words.txt"
    table += (len(symbols)).to_bytes(8, "little") * 2
    for key, symbol in enumerate(symbols):
        raw = symbol.encode()
        table += len(raw).to_bytes(4, "little") + raw + key.to_bytes(8, "little")
    return table


def test_a_models_words_come_from_its_graph_or_its_word_list(tmp_path):
    small = tmp_path / "small" / "graph"
    small.mkdir(parents=True)
    # the magic's bytes met by chance before the real table, then arcs after it
    graph = b"fst header" + server.SYMBOL_TABLE_MAGIC + b"\xff" * 12
    graph += _symbol_table(
        ["<eps>", "!SIL", "[unk]", "aujourd'hui", "été", "a-ligne", "#0"]
    )
    (small / "Gr.fst").write_bytes(graph + b"arcs" * 10)
    assert server.model_words(str(tmp_path / "small")) == ["aujourd'hui", "été"]
    listed = tmp_path / "listed" / "graph"
    listed.mkdir(parents=True)
    (listed / "words.txt").write_text("<eps> 0\nhallo 1\nroboter 2\n#0 3\n")
    assert server.model_words(str(tmp_path / "listed")) == ["hallo", "roboter"]
    assert server.model_words(str(tmp_path / "none")) == []


def test_a_models_sounds_are_written_beside_it_once_and_read_back(
    tmp_path, monkeypatch
):
    graph = tmp_path / "model-x" / "graph"
    graph.mkdir(parents=True)
    (graph / "words.txt").write_text("gang 1\nnam 2\nmute 3\n")
    said = {"gang": "ɡˈæŋ", "nam": "nˈæm", "mute": ""}
    calls = []

    def espeak(words, voice):
        calls.append(voice)
        return [said[w] for w in words]

    monkeypatch.setattr(server, "_espeak", espeak)
    model = str(tmp_path / "model-x")
    # a word eSpeak NG cannot say has no line
    assert server.ensure_sounds(model, "en-us") == [("gang", "ɡæŋ"), ("nam", "næm")]
    written = (tmp_path / "model-x.sounds.tsv").read_text(encoding="utf-8")
    assert written == "gang\tɡæŋ\nnam\tnæm\n"
    assert not list(tmp_path.glob("*.part")) and calls == ["en-us"]
    # the second load reads the file: eSpeak NG is not run again
    monkeypatch.setattr(server, "_espeak", lambda words, voice: 1 / 0)
    assert server.ensure_sounds(model, "en-us") == [("gang", "ɡæŋ"), ("nam", "næm")]


def test_without_espeak_there_is_no_sounds_table_and_the_engine_still_loads(
    tmp_path, monkeypatch, capsys
):
    graph = tmp_path / "model-y" / "graph"
    graph.mkdir(parents=True)
    (graph / "words.txt").write_text("gang 1\n")
    monkeypatch.setattr(server, "ESPEAK", str(tmp_path / "no-such-program"))
    assert server.ensure_sounds(str(tmp_path / "model-y"), "en-us") is None
    assert "model-y" in capsys.readouterr().err
    assert not (tmp_path / "model-y.sounds.tsv").exists()


TABLE = [("gang", "gaN"), ("nam", "nam"), ("style", "stYl"), ("tie", "taj")]


def _espeak_saying(said, calls):
    def espeak(words, voice):
        calls.extend(words)
        return [said[w] for w in words]

    return espeak


def test_respellings_are_remembered_so_the_next_run_builds_no_index_and_runs_no_espeak(
    tmp_path, monkeypatch
):
    kept = tmp_path / "volume" / "model-x.respelled.json"
    calls: list[str] = []
    said = {"gangnam": "gaNnam", "zzyx": "qqq", "taichi": "tajtaj"}
    monkeypatch.setattr(server, "_espeak", _espeak_saying(said, calls))
    first = server.Respeller(TABLE, "en-us", str(kept))
    sounds = first.say(["gangnam", "zzyx", "style"])
    assert sounds == {"gangnam": "gaNnam", "zzyx": "qqq", "style": "stYl"}
    answer = first.respell(["gaNnam", "qqq"])
    assert answer == {"gaNnam": [(2.0, "gang nam")]}
    assert calls == ["gangnam", "zzyx"] and not list(kept.parent.glob("*.part"))

    # the next run: the same words need neither eSpeak NG nor the index, the word with no
    # respelling included
    monkeypatch.setattr(server, "_espeak", lambda words, voice: 1 / 0)
    monkeypatch.setattr(server.Sounds, "__init__", lambda self, table: 1 / 0)
    second = server.Respeller(TABLE, "en-us", str(kept))
    assert second.say(["gangnam", "zzyx", "style"]) == sounds
    assert second.respell(["gaNnam", "qqq"]) == answer
    monkeypatch.undo()

    # a word never met: said, respelled with the index, and remembered with the others
    monkeypatch.setattr(server, "_espeak", _espeak_saying(said, calls))
    assert second.say(["taichi"]) == {"taichi": "tajtaj"}
    assert second.respell(["tajtaj"]) == {"tajtaj": [(2.0, "tie tie")]}
    assert set(json.loads(kept.read_text())["words"]) == {"gangnam", "zzyx", "taichi"}


def test_the_index_is_built_for_new_sounds_only_and_not_kept(tmp_path, monkeypatch):
    built: list = []
    init = server.Sounds.__init__

    def counted(self, table):
        built.append(self)
        init(self, table)

    monkeypatch.setattr(server.Sounds, "__init__", counted)
    monkeypatch.setattr(
        server, "_espeak", _espeak_saying({"gangnam": "gaNnam", "taichi": "tajtaj"}, [])
    )
    respeller = server.Respeller(TABLE, "en-us", str(tmp_path / "m.respelled.json"))
    respeller.respell(list(respeller.say(["gangnam"]).values()))
    assert len(built) == 1
    # nothing of the respeller holds it once the sounds have their respellings
    assert not any(isinstance(v, server.Sounds) for v in vars(respeller).values())
    respeller.respell(list(respeller.say(["gangnam"]).values()))
    assert len(built) == 1
    # a later new word builds it again, and is respelled
    assert respeller.respell(list(respeller.say(["taichi"]).values())) == {
        "tajtaj": [(2.0, "tie tie")]
    }
    assert len(built) == 2


class RespellingModel(FakeModel):
    """A model that says and respells as the real one does, with a `Respeller`."""

    def __init__(self, table, remembered, script=()):
        super().__init__([w for w, _ in table], script)
        self.respeller = server.Respeller(table, "en-us", remembered)

    def say(self, words):
        return self.respeller.say(words)

    def respell(self, sounds):
        return self.respeller.respell(sounds)


def test_prepare_makes_the_respellings_a_later_start_finds_made(
    engine, tmp_path, monkeypatch
):
    calls: list[str] = []
    said = {"gangnam": "gaNnam", "zzyx": "qqq"}
    monkeypatch.setattr(server, "_espeak", _espeak_saying(said, calls))
    kept = str(tmp_path / "model-x.respelled.json")
    server.set_models({"English": RespellingModel(TABLE, kept)})
    phrases = ["Gangnam style", "<...> zzyx", "tie"]
    status, reply = _request(
        engine, "/prepare", json_body={"language": "English", "phrases": phrases}
    )
    assert status == 200 and (reply["unknown"], reply["respelled"]) == (2, 1)
    assert calls == ["gangnam", "zzyx"]

    # the start that follows, and the next run's, say and respell nothing
    monkeypatch.setattr(server, "_espeak", lambda words, voice: 1 / 0)
    monkeypatch.setattr(server.Sounds, "__init__", lambda self, table: 1 / 0)
    for model in (server._models["English"], RespellingModel(TABLE, kept)):
        server.set_models({"English": model})
        status, reply = _request(
            engine, "/start", json_body={"language": "English", "phrases": phrases}
        )
        assert status == 200
        assert reply["respelled"] == {"Gangnam style": ["gang nam style"]}
        assert reply["dropped"] == ["<...> zzyx"]


def test_prepare_leaves_the_listening_session_as_it_is(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_espeak", _espeak_saying({"gangnam": "gaNnam"}, []))
    script = [("partial", "tie"), ("final", "tie", [0.9])]
    model = RespellingModel(TABLE, str(tmp_path / "m.respelled.json"), script)
    server.set_models({"English": model})
    _request(engine, "/start", json_body={"language": "English", "phrases": ["tie"]})
    assert _request(engine, "/audio", b"\1\0" * 160)[1]["speech"] is True
    _request(
        engine, "/prepare", json_body={"language": "English", "phrases": ["gangnam"]}
    )
    reply = _request(engine, "/audio", b"\1\0" * 160)[1]
    assert reply["final"]["phrase"] == "tie" and len(model.recognizers) == 1


def test_respellings_made_from_other_words_or_other_rules_are_forgotten(
    tmp_path, monkeypatch
):
    kept = tmp_path / "model-x.respelled.json"
    calls: list[str] = []
    monkeypatch.setattr(server, "_espeak", _espeak_saying({"gangnam": "gaNnam"}, calls))

    def run(table):
        respeller = server.Respeller(table, "en-us", str(kept))
        return respeller.respell(list(respeller.say(["gangnam"]).values()))

    assert run(TABLE) == {"gaNnam": [(2.0, "gang nam")]}
    # another model's words: the file's respelling is not used
    other = [("gan", "gaN"), ("gnam", "nam")]
    assert run(other) == {"gaNnam": [(2.0, "gan gnam")]}
    assert calls == ["gangnam", "gangnam"]
    # other rules
    monkeypatch.setattr(server, "RESPELLING", server.RESPELLING + 1)
    assert run(other) == {"gaNnam": [(2.0, "gan gnam")]}
    assert calls == ["gangnam"] * 3
    # a file that is not one of ours is ignored, then replaced
    kept.write_text("not json")
    assert run(other) == {"gaNnam": [(2.0, "gan gnam")]}
    assert json.loads(kept.read_text())["words"]["gangnam"][0] == "gaNnam"


def test_respellings_that_cannot_be_written_still_work_and_it_is_said_once(
    tmp_path, monkeypatch, capsys
):
    blocked = tmp_path / "a-file"
    blocked.write_text("")
    monkeypatch.setattr(
        server, "_espeak", _espeak_saying({"gangnam": "gaNnam", "x": "taj"}, [])
    )
    respeller = server.Respeller(TABLE, "en-us", str(blocked / "model.respelled.json"))
    assert respeller.respell(list(respeller.say(["gangnam"]).values())) == {
        "gaNnam": [(2.0, "gang nam")]
    }
    assert respeller.respell(list(respeller.say(["x"]).values())) == {
        "taj": [(1.0, "tie")]
    }
    assert capsys.readouterr().err.count("cannot write") == 1


def test_respellings_are_kept_in_the_language_packs_volume_for_the_images_models_too():
    path = server.respelled_file(server.BUILTIN_DIR + "/vosk-model-small-en-us-0.15")
    kept = Path(server.MODEL_DIR) / "vosk-model-small-en-us-0.15.respelled.json"
    assert Path(path) == kept
    # without a sounds table nothing is said, respelled or written
    none = server.Respeller(None, None, path)
    assert none.say(["gangnam"]) == {} and none.respell(["gaNnam"]) == {}


def test_every_model_has_a_voice_to_say_its_words_and_the_recipe_writes_the_images_tables():
    assert set(server.ESPEAK_VOICES) == set(server.MODELS.values())
    dockerfile = (_ENGINE / "Dockerfile").read_text()
    assert " espeak-ng" in dockerfile
    # after the models and the server are in the image
    assert dockerfile.index("COPY server.py") < dockerfile.index(
        "RUN python /app/server.py --sounds"
    )


def test_an_utterance_equal_to_a_phrase_gives_the_phrase_as_given_and_its_lowest_confidence():
    session, _ = _session(
        [
            ("partial", "hello"),
            ("partial", "hello robot"),
            ("final", "hello robot", [0.9, 0.7]),
        ],
        phrases=["Hello robot"],
    )
    replies = [session.feed(b"\0\0") for _ in range(3)]
    assert [r["speech"] for r in replies] == [True, True, False]
    assert replies[0]["final"] is None and replies[1]["final"] is None
    assert replies[2]["final"] == {
        "phrase": "Hello robot",
        "confidence": 0.7,
        "text": "hello robot",
        "lead": False,
        "trail": False,
    }


@pytest.mark.parametrize(
    "heard",
    [
        "hello what",  # a mix of the list's words
        "[unk] hello robot",  # unknown speech before, without word spotting
        "hello robot [unk]",
        "hello [unk] robot",
        "[unk]",
    ],
)
def test_anything_not_equal_to_a_phrase_is_unknown_speech(heard):
    session, _ = _session([("partial", heard), ("final", heard, [1.0] * 4)])
    session.feed(b"\0\0")
    final = session.feed(b"\0\0")["final"]
    assert final["phrase"] == "" and final["confidence"] == 0.0
    assert final["text"] == heard


def test_word_spotting_allows_unknown_speech_around_a_phrase_and_says_where():
    session, _ = _session(
        [("final", "[unk] what time is it [unk]", [1.0, 0.8, 0.8, 0.8, 0.8, 1.0])],
        spotting=True,
    )
    final = session.feed(b"\0\0")["final"]
    assert final["phrase"] == "what time is it"
    assert final["lead"] and final["trail"]
    assert final["confidence"] == 0.8


def test_word_spotting_finds_a_phrase_among_words_of_the_list_heard_around_it():
    # measured on a real voice: "tell me what time is it please" with only "what time is it"
    # in the list, "please" heard as "is"
    session, _ = _session(
        [("final", "[unk] what time is it is", [1.0, 0.9, 0.9, 0.6, 0.9, 0.3])],
        spotting=True,
    )
    final = session.feed(b"\0\0")["final"]
    assert final["phrase"] == "what time is it"
    assert final["lead"] and final["trail"]
    assert final["confidence"] == 0.6  # the phrase's own words, not the stray "is"


def test_without_word_spotting_words_of_the_list_around_a_phrase_reject_it():
    session, _ = _session([("final", "what time is it is", [1.0] * 5)])
    assert session.feed(b"\0\0")["final"]["phrase"] == ""


def test_word_spotting_prefers_the_longest_phrase_heard():
    session, _ = _session(
        [("final", "[unk] hello robot what time is it", [1.0] * 7)],
        phrases=["hello robot", "what time is it", "robot"],
        spotting=True,
    )
    final = session.feed(b"\0\0")["final"]
    assert final["phrase"] == "what time is it"
    assert final["lead"] and not final["trail"]


def test_a_phrase_with_markers_allows_unknown_speech_only_where_it_has_them():
    phrases = ["<...> hello robot", "what time is it <...>"]
    for heard, expected in [
        ("[unk] hello robot", "<...> hello robot"),
        ("hello robot [unk]", ""),
        ("what time is it [unk]", "what time is it <...>"),
        ("[unk] what time is it", ""),
    ]:
        session, _ = _session([("final", heard, [1.0] * 6)], phrases=phrases)
        assert session.feed(b"\0\0")["final"]["phrase"] == expected, heard


def test_silence_ends_no_utterance_but_speech_that_fades_out_does():
    session, _ = _session(
        [("silence",), ("final", "", []), ("partial", "[unk]"), ("final", "", [])]
    )
    assert session.feed(b"\0\0") == {"speech": False, "final": None}
    assert session.feed(b"\0\0") == {
        "speech": False,
        "final": None,
    }  # Vosk's empty segment
    assert session.feed(b"\0\0") == {"speech": True, "final": None}
    final = session.feed(b"\0\0")["final"]  # something was heard: it must end
    assert final is not None and final["phrase"] == ""


# --- HTTP -----------------------------------------------------------------------------------


@pytest.fixture
def engine():
    server.set_models(None)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        server.set_models(None)


def _request(url, path, body=None, json_body=None):
    headers = {}
    if json_body is not None:
        body = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url + path, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_health_is_503_until_the_models_are_loaded_then_names_the_languages(engine):
    assert _request(engine, "/health") == (
        503,
        {"ok": False, "languages": list(server.LANGUAGES)},
    )
    server.set_models({"French": FakeModel(WORDS), "German": FakeModel(WORDS)})
    assert _request(engine, "/health") == (
        200,
        {
            "ok": True,
            "recognizer": "vosk",
            "languages": ["French", "German"],
            "models": {
                "French": "vosk-model-small-fr-0.22",
                "German": "vosk-model-small-de-0.15",
            },
        },
    )


def test_a_session_over_http_hears_a_phrase_then_stop_forgets_it(engine):
    model = FakeModel(WORDS, [("partial", "yes"), ("final", "yes", [0.95])])
    server.set_models({"English": model})
    status, reply = _request(
        engine,
        "/start",
        json_body={"language": "English", "phrases": ["yes", "no", "maybe"]},
    )
    assert status == 200
    assert reply["phrases"] == 2 and reply["dropped"] == ["maybe"]
    assert reply["respelled"] == {}
    assert _request(engine, "/audio", b"\1\0" * 160) == (
        200,
        {"speech": True, "final": None},
    )
    status, reply = _request(engine, "/audio", b"\1\0" * 160)
    assert reply["final"]["phrase"] == "yes" and reply["final"]["confidence"] == 0.95
    assert model.recognizers[0].buffers == [b"\1\0" * 160] * 2
    assert _request(engine, "/stop", b"")[0] == 200
    assert _request(engine, "/audio", b"\1\0" * 160) == (
        200,
        {"speech": False, "final": None},
    )


def test_a_new_start_forgets_the_previous_session(engine):
    model = FakeModel(WORDS)
    server.set_models({"English": model})
    _request(engine, "/start", json_body={"language": "English", "phrases": ["yes"]})
    _request(engine, "/audio", b"\0\0" * 8)
    _request(engine, "/start", json_body={"language": "English", "phrases": ["no"]})
    _request(engine, "/audio", b"\0\0" * 8)
    assert [r.grammar for r in model.recognizers] == [["yes", "[unk]"], ["no", "[unk]"]]
    assert [len(r.buffers) for r in model.recognizers] == [1, 1]


@pytest.mark.parametrize(
    "path, body, json_body",
    [
        ("/start", None, {"language": "Danish", "phrases": ["ja"]}),
        ("/start", None, {"language": "English", "phrases": "yes"}),
        ("/start", b"not json", None),
        ("/prepare", None, {"language": "Danish", "phrases": ["ja"]}),
        ("/prepare", None, {"language": "English", "phrases": "yes"}),
        ("/prepare", b"not json", None),
        ("/audio", b"\0\0\0", None),  # an odd length is not 16-bit samples
    ],
)
def test_bad_requests_are_400(engine, path, body, json_body):
    server.set_models({"English": FakeModel(WORDS)})
    _request(engine, "/start", json_body={"language": "English", "phrases": []})
    assert _request(engine, path, body, json_body)[0] == 400


def test_a_start_before_the_models_are_loaded_is_503_and_unknown_paths_404(engine):
    assert (
        _request(engine, "/start", json_body={"language": "English", "phrases": []})[0]
        == 503
    )
    assert (
        _request(engine, "/prepare", json_body={"language": "English", "phrases": []})[
            0
        ]
        == 503
    )
    assert _request(engine, "/detect", b"")[0] == 404


def test_the_recipe_bakes_the_default_languages_models_hash_checked():
    dockerfile = (_ENGINE / "Dockerfile").read_text()
    assert "vosk==0.3.45" in dockerfile
    assert "sha256sum -c" in dockerfile
    baked = re.findall(r"ARG \w+_MODEL=(\S+)", dockerfile)
    assert baked == [server.MODELS[lang] for lang in server.DEFAULT_LANGUAGES]
    for name in baked:
        assert server.MODEL_SHA256[name] in dockerfile
    # the image's models where the server looks for them first
    assert f"WORKDIR {server.BUILTIN_DIR}" in dockerfile


def test_compose_gives_the_engine_the_languages_and_the_shared_language_packs_volume():
    compose = (_ENGINE.parent / "compose.yaml").read_text()
    section = compose[compose.index("  asr:") : compose.index("  naoqi21:")]
    tts = compose[compose.index("  tts:") : compose.index("  perception:")]
    assert "naoqi-sim/asr:dev" in section and "/health" in section
    assert "NAOQI_SIM_LANGUAGES: ${NAOQI_SIM_LANGUAGES:-English,French}" in section
    # one volume for the voices and the models, at the root both engines' folders are under
    assert "- language-packs:/language-packs" in section
    assert "- language-packs:/language-packs" in tts
    assert server.MODEL_DIR == "/language-packs/asr-models"
    # one volume for every NAOqi version and every sim: named, so not a project's
    volumes = compose[compose.index("\nvolumes:") :]
    assert "  language-packs:\n    name: naoqi-sim_language-packs\n" in volumes
    # one per NAOqi service: 2.1, 2.5, 2.8
    assert compose.count("${NAOQI_SIM_ASR_URL-http://asr:8080}") == 3
