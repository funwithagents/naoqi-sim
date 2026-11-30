"""naoqi-sim speech recognition engine: Vosk behind a small HTTP API, standard library only besides
vosk. It knows nothing about NAOqi (specs/container/asr-engine.md): it listens to the audio posted
to it for a list of phrases and says what it heard.

POST /start  {"language": "English", "phrases": [...], "word_spotting": false}
         ->  {"phrases": n, "respelled": {phrase: [heard as, ...]}, "dropped": [...],
              "build_ms": t}
             a new session for these phrases (any audio so far forgotten). A word the model does
             not know is listened for as words it knows that sound the same (`respelled`: "gangnam
             style" as "gang nam style"); `dropped` the phrases left with a word that has no such
             respelling. A phrase may begin or end with "<...>": unknown speech is then allowed
             there. An unknown language is a 400.
POST /prepare {"language": "English", "phrases": [...]}
         ->  {"unknown": n, "respelled": m, "build_ms": t}
             the respellings of these phrases' words the model does not know, made and
             remembered ahead of a /start so that it finds them made; the session, if any, goes
             on untouched. `unknown` such words, `respelled` those with a respelling.
POST /audio  raw PCM, 16 kHz mono signed 16-bit little-endian, any length
         ->  {"speech": bool, "final": null | {"phrase": p, "confidence": c, "text": t,
                                               "lead": bool, "trail": bool}}
             `speech` true while words are being heard; `final` with the buffer that ends an
             utterance: `phrase` the phrase as given when what was heard equals one (unknown speech
             around it allowed with word spotting, or where the phrase has "<...>"), else "".
POST /stop   drops the session.
GET  /health 200 {"ok": true, "recognizer": "vosk", "languages": [...], "models": {...}} once
             every installed language's model is loaded, 503 {"ok": false, ...} before.

Languages: NAOQI_SIM_LANGUAGES names the installed ones (NAOqi names, comma-separated: the
config's `setup.available_languages`). Each has one Vosk model (MODELS). The default languages'
models are in the image (BUILTIN_DIR); any other language's model is downloaded on its first use
into the language packs volume (MODEL_DIR), its SHA-256 checked (MODEL_SHA256).

Words a model does not know (asr-engine.md, "Words the model does not know"): each model has a
table of how its words sound (`<model>.sounds.tsv` beside it, written by eSpeak NG once: at the
image's build for the default languages, with `--sounds`, at a fetched model's first load for the
others), from which an unknown word's sound is spelled with known words.
"""

import hashlib
import itertools
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
import types
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RECOGNIZER = "vosk"
SAMPLE_RATE = 16000
UNKNOWN = "[unk]"  # the token Vosk gives for speech outside the grammar
MARKER = "<...>"  # unknown speech allowed here, in a phrase
# NAOqi's language names with a Vosk model, in the speech engine's table order (the config's
# LANGUAGES repeats them: a language pack is a voice and a model; the fast tier checks both).
# One small model per language (asr-engine.md, "Models"); Portuguese has no model of its own
# and recognises with the Brazilian one.
MODELS = {
    "English": "vosk-model-small-en-us-0.15",
    "French": "vosk-model-small-fr-0.22",
    "German": "vosk-model-small-de-0.15",
    "Dutch": "vosk-model-small-nl-0.22",
    "Swedish": "vosk-model-small-sv-rhasspy-0.15",
    "Spanish": "vosk-model-small-es-0.42",
    "Brazilian": "vosk-model-small-pt-0.3",
    "Czech": "vosk-model-small-cs-0.4-rhasspy",
    "Italian": "vosk-model-small-it-0.22",
    "Polish": "vosk-model-small-pl-0.22",
    "Portuguese": "vosk-model-small-pt-0.3",
    "Russian": "vosk-model-small-ru-0.22",
    "Turkish": "vosk-model-small-tr-0.3",
}
# Each model's archive, as fetched from MODEL_URL (the Dockerfile pins the defaults' the same).
MODEL_SHA256 = {
    "vosk-model-small-en-us-0.15": "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498",
    "vosk-model-small-fr-0.22": "cabf6180e177eb9b3a9a9d43a437bd5e549f3a7d09525e5d69a3fed787be12ad",
    "vosk-model-small-de-0.15": "b7e53c90b1f0a38456f4cd62b366ecd58803cd97cd42b06438e2c131713d5e43",
    "vosk-model-small-nl-0.22": "039811c3b829de64e4f123a9f684a53784005b212a346ac0b899dc7efce2ed0a",
    "vosk-model-small-sv-rhasspy-0.15": "5b54f2ca8cacf9766588d05f6c8ca7e8921f054f050726e29d3516e78aefe054",
    "vosk-model-small-es-0.42": "09b239888f633ef2f0b4e09736e3d9936acfd810bc65d53fad45261762c6511f",
    "vosk-model-small-pt-0.3": "6e1ce909032e1afa7a88e68a3d628ecafff302bdf195befab308826c395e93b7",
    "vosk-model-small-cs-0.4-rhasspy": "287c3bbefc8ad67b4ab9636eecef3d62acc3719990777d03e226db5a7f19fbda",
    "vosk-model-small-it-0.22": "9ec65e75861d1c6c2e457cccd932705340dcdf233f5b239f00733b4de0bf3267",
    "vosk-model-small-pl-0.22": "c4cd16498ea544f446f9e9a55cbd602b71cfe5a2b6f2b0834d81e1b6fce15f0d",
    "vosk-model-small-ru-0.22": "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4",
    "vosk-model-small-tr-0.3": "8c8d07cec1bce31add14967c16891c84152cdf76d391e33c08278119b9ea96e5",
}
MODEL_URL = "https://alphacephei.com/vosk/models/"
# The eSpeak NG voice that says each model's words, for the words a model does not know.
ESPEAK_VOICES = {
    "vosk-model-small-en-us-0.15": "en-us",
    "vosk-model-small-fr-0.22": "fr",
    "vosk-model-small-de-0.15": "de",
    "vosk-model-small-nl-0.22": "nl",
    "vosk-model-small-sv-rhasspy-0.15": "sv",
    "vosk-model-small-es-0.42": "es",
    "vosk-model-small-pt-0.3": "pt-br",
    "vosk-model-small-cs-0.4-rhasspy": "cs",
    "vosk-model-small-it-0.22": "it",
    "vosk-model-small-pl-0.22": "pl",
    "vosk-model-small-ru-0.22": "ru",
    "vosk-model-small-tr-0.3": "tr",
}
ESPEAK = "espeak-ng"
WORD_VARIANTS = 3  # respellings kept for an unknown word
RESPELLING = (
    1  # to raise when `Sounds.respell` changes: remembered respellings are forgotten
)
PHRASE_VARIANTS = 4  # ways a phrase with unknown words is listened for
# How far what was heard may be from a respelled phrase and still be it: the share of the
# phrase's sounds that differ.
SOUND_TOLERANCE = 0.2
# Their models are in the image (the Dockerfile fetches exactly these); the config's default too.
DEFAULT_LANGUAGES = ("English", "French")
BUILTIN_DIR = os.environ.get("NAOQI_SIM_BUILTIN_MODELS", "/asr-models-builtin")
MODEL_DIR = os.environ.get(
    "NAOQI_SIM_ASR_MODELS", "/language-packs/asr-models"
)  # the volume
# The installed languages: set from NAOQI_SIM_LANGUAGES when the server starts.
LANGUAGES = DEFAULT_LANGUAGES

_lock = threading.Lock()  # one session at a time, and the models while loading
_models = None  # language -> model, once loaded (`/health` answers 503 before)
_session = None


class VoskModel:
    """One language's model: whether it knows a word, how to say one it does not know with
    words it knows, and a recogniser for a phrase list."""

    def __init__(self, path):
        import vosk  # imported here so the HTTP plumbing is testable without vosk

        vosk.SetLogLevel(-1)
        self._vosk = vosk
        self._model = vosk.Model(path)
        voice = ESPEAK_VOICES.get(os.path.basename(path))
        table = ensure_sounds(path, voice) if voice else None
        self._respeller = Respeller(table, voice, respelled_file(path))

    def knows(self, word):
        return self._model.vosk_model_find_word(word) >= 0

    def say(self, words):
        return self._respeller.say(words)

    def respell(self, sounds):
        return self._respeller.respell(sounds)

    def recognizer(self, phrases):
        rec = self._vosk.KaldiRecognizer(
            self._model,
            SAMPLE_RATE,
            json.dumps(phrases + [UNKNOWN], ensure_ascii=False),
        )
        rec.SetWords(True)
        return rec


def normalise(text):
    """Lower case; letters, digits and apostrophes kept, anything else a space."""
    kept = "".join(c if c.isalnum() or c == "'" else " " for c in text.lower())
    return " ".join(kept.split())


def parse_phrase(phrase):
    """A phrase as given -> (its normalised words, unknown speech allowed before, after)."""
    text = phrase.strip()
    lead = text.startswith(MARKER)
    trail = text.endswith(MARKER) and len(text) > len(MARKER)
    return normalise(text.replace(MARKER, " ")), lead, trail


class Session:
    """One listening session: the phrases, the recogniser, whether speech is being heard."""

    def __init__(self, model, phrases, word_spotting):
        self.word_spotting = bool(word_spotting)
        # what the recogniser listens for -> (phrase as given, lead allowed, trail allowed):
        # the phrase normalised, or its respellings when it has words the model does not know
        self.phrases = {}
        self.respelled = {}  # phrase as given -> what it is listened for as
        self.model = model
        self.by_sound = {}  # a respelled phrase's sound -> its entry
        self.dropped = []
        known = {}  # word -> whether the model knows it
        pending = {}  # normalised -> (phrase, lead, trail), those with unknown words
        for phrase in phrases:
            key, lead, trail = parse_phrase(phrase)
            if not key or key in self.phrases or key in pending:
                continue
            for word in key.split():
                if word not in known:
                    known[word] = model.knows(word)
            if all(known[w] for w in key.split()):
                self.phrases[key] = (phrase, lead, trail)
            else:
                pending[key] = (phrase, lead, trail)
        if pending:
            said = model.say([w for w, ok in known.items() if not ok])
            respellings = model.respell(list(said.values()))
            sayable = {w: respellings[s] for w, s in said.items() if s in respellings}
            for key, entry in pending.items():
                # a phrase the list has as it is keeps its place: a respelling never takes it
                heard_as = [
                    v
                    for v in phrase_variants(key, known, sayable)
                    if v not in self.phrases
                ]
                for variant in heard_as:
                    self.phrases[variant] = entry
                if heard_as:
                    self.respelled[entry[0]] = heard_as
                    sounds = model.say(key.split())
                    self.by_sound.setdefault(
                        "".join(sounds.get(w, "") for w in key.split()), entry
                    )
                else:
                    self.dropped.append(entry[0])
        self.recognizer = model.recognizer(sorted(self.phrases))
        self.speech = False

    def feed(self, pcm):
        final = None
        if self.recognizer.AcceptWaveform(pcm):
            result = json.loads(self.recognizer.Result())
            if result.get("text") or self.speech:
                final = self.decide(result)
            self.speech = False
        else:
            partial = json.loads(self.recognizer.PartialResult()).get("partial", "")
            if partial:
                self.speech = True
        return {"speech": self.speech, "final": final}

    def nearest_by_sound(self, tokens):
        """The respelled phrase the utterance sounds like, as `decide`'s (i, j, entry), or
        None. The recogniser hears a word it does not know as whichever words of the list are
        nearest ("gangnam style" as "can nom style", when the list has "can"), not always as
        the respelling it was given, so what was heard is also compared by its sound: a
        respelled phrase within SOUND_TOLERANCE of it, and nearer than any other, is the one
        heard. Unknown speech is allowed around it as for any phrase."""
        if not self.by_sound:
            return None
        i, j = 0, len(tokens)
        while i < j and tokens[i] == UNKNOWN:
            i += 1
        while j > i and tokens[j - 1] == UNKNOWN:
            j -= 1
        heard = tokens[i:j]
        if not heard or UNKNOWN in heard:
            return None
        sounds = self.model.say(heard)
        if any(w not in sounds for w in heard):
            return None
        said = "".join(sounds[w] for w in heard)
        ranked = sorted(
            (distance(said, sound) / len(sound), sound) for sound in self.by_sound
        )
        if ranked[0][0] > SOUND_TOLERANCE or (
            len(ranked) > 1 and ranked[1][0] == ranked[0][0]
        ):
            return None
        entry = self.by_sound[ranked[0][1]]
        _, lead_ok, trail_ok = entry
        if (i > 0 and not (self.word_spotting or lead_ok)) or (
            j < len(tokens) and not (self.word_spotting or trail_ok)
        ):
            return None
        return i, j, entry

    def decide(self, result):
        """What an utterance's result means: the phrase heard, or "" (unknown speech). Without
        word spotting the utterance must equal a phrase; with it (or on the side of a phrase
        that has a `<...>` marker) other speech may come before and after, whatever the
        recogniser made of it (it may hear an unknown word as one of the list's words), and
        the longest phrase found as consecutive words wins."""
        text = result.get("text", "")
        tokens = text.split()
        words = result.get("result", [])
        best = None
        for i in range(len(tokens)):
            for j in range(len(tokens), i, -1):
                if best is not None and j - i <= best[1] - best[0]:
                    break
                entry = self.phrases.get(" ".join(tokens[i:j]))
                if entry is None or UNKNOWN in tokens[i:j]:
                    continue
                _, lead_ok, trail_ok = entry
                if (i > 0 and not (self.word_spotting or lead_ok)) or (
                    j < len(tokens) and not (self.word_spotting or trail_ok)
                ):
                    continue
                best = (i, j, entry)
        if best is None:
            best = self.nearest_by_sound(tokens)
        if best is None:
            return {
                "phrase": "",
                "confidence": 0.0,
                "text": text,
                "lead": False,
                "trail": False,
            }
        i, j, entry = best
        # the phrase's own words' confidences, when the result lists every word of the text
        span = words[i:j] if len(words) == len(tokens) else words
        confidences = [
            float(w.get("conf", 1.0)) for w in span if w.get("word") != UNKNOWN
        ]
        return {
            "phrase": entry[0],
            "confidence": round(min(confidences), 4) if confidences else 0.0,
            "text": text,
            "lead": i > 0,
            "trail": j < len(tokens),
        }


# --- Words the model does not know --------------------------------------------------------
# A model hears only the words of its own list; a phrase with any other word ("gangnam", a
# name, a word written as it sounds) would make the recogniser ignore the whole phrase list. So
# such a word is listened for as known words that sound the same ("gang nam"): eSpeak NG says
# how every word of the model sounds, once, and how the unknown word does, and the unknown
# word's sound is spelled with the fewest known words. The recogniser, held to the phrase
# list, needs no more than a near sound.


def phrase_variants(key, known, sayable):
    """The ways a normalised phrase is listened for, best first: its known words kept, each
    unknown one replaced by its respellings (`sayable`); none when a word has no respelling."""
    choices = []
    for word in key.split():
        if known[word]:
            choices.append([(0.0, word)])
        elif word in sayable:
            choices.append(sayable[word])
        else:
            return []
    combos = sorted(
        itertools.islice(itertools.product(*choices), 500),
        key=lambda combo: sum(cost for cost, _ in combo),
    )
    variants = []
    for combo in combos[:PHRASE_VARIANTS]:
        text = " ".join(words for _, words in combo)
        if text not in variants:
            variants.append(text)
        if len(variants) == PHRASE_VARIANTS:
            break
    return variants


def sound_of(ipa):
    """eSpeak NG's phonemes for a word as a plain string of sounds: no stress or length marks,
    no separators, none of its marks of a word said in another language ("(en)")."""
    return "".join(c for c in re.sub(r"\([a-z-]+\)", "", ipa) if c not in "ˈˌː .-_|")


def _espeak(words, voice):
    """One line of phonemes per word, or None when eSpeak NG answers anything else (a word it
    says as two sentences, or as none)."""
    text = "".join(w + " .\n\n" for w in words)
    out = subprocess.run(
        [ESPEAK, "-q", "--ipa", "-v", voice, "--stdin"],
        input=text.encode(),
        capture_output=True,
        check=True,
    ).stdout.decode()
    lines = [line.strip() for line in out.split("\n") if line.strip()]
    return lines if len(lines) == len(words) else None


def phonemize(words, voice, espeak=None):
    """How the voice says each word (eSpeak NG's phonemes, "" for a word it cannot say). The
    words go in batches; a batch that does not come back one line per word is halved until
    the word at fault is alone."""
    espeak = espeak or _espeak
    if not words:
        return []
    lines = espeak(words, voice)
    if lines is not None:
        return lines
    if len(words) == 1:
        return [""]
    half = len(words) // 2
    return phonemize(words[:half], voice, espeak) + phonemize(
        words[half:], voice, espeak
    )


def model_words(path):
    """The words a model knows, from its graph: `words.txt`, or the word list inside the
    graph files (OpenFst's symbol table; the small models carry no `words.txt`)."""
    listing = os.path.join(path, "graph", "words.txt")
    if os.path.exists(listing):
        with open(listing, encoding="utf-8") as f:
            words = [line.split()[0] for line in f if line.strip()]
    else:
        words = []
        for name in ("Gr.fst", "HCLG.fst", "HCLr.fst"):
            graph = os.path.join(path, "graph", name)
            if os.path.exists(graph):
                with open(graph, "rb") as f:
                    words = symbol_table(f.read())
                if words:
                    break
    # plain words only: no marker (<eps>, #0, [unk], !SIL), nothing a phrase cannot hold
    return [w for w in words if all(c.isalpha() or c == "'" for c in w)]


SYMBOL_TABLE_MAGIC = struct.pack("<i", 2125658996)


def symbol_table(data):
    """The symbols of the first OpenFst symbol table found in a graph file's bytes: after the
    magic number, the table's name, two 64-bit counts, then each symbol and its 64-bit key."""
    at = 0
    while True:
        at = data.find(SYMBOL_TABLE_MAGIC, at)
        if at < 0:
            return []
        try:
            pos = at + 4
            (n,) = struct.unpack_from("<i", data, pos)
            if not 0 <= n < 1000:
                raise ValueError("not a table name")
            pos += 4 + n
            _, size = struct.unpack_from("<qq", data, pos)
            if not 0 < size < 10_000_000:
                raise ValueError("not a symbol count")
            pos += 16
            symbols = []
            for _ in range(size):
                (n,) = struct.unpack_from("<i", data, pos)
                if not 0 <= n < 1000:
                    raise ValueError("not a symbol")
                symbols.append(data[pos + 4 : pos + 4 + n].decode("utf-8"))
                pos += 4 + n + 8
            return symbols
        except (struct.error, ValueError):  # the magic's bytes met by chance
            at += 1


def sounds_file(path):
    """Where a model's sounds table is: beside the model's folder."""
    return path.rstrip("/") + ".sounds.tsv"


def build_sounds(path, voice):
    """Writes the model's sounds table, one `word<TAB>sound` line per word eSpeak NG can say,
    through a temporary name. A minute of eSpeak NG on one core for a model's 150,000 words,
    so the batches run side by side."""
    words = model_words(path)
    batches = [words[k : k + 500] for k in range(0, len(words), 500)]
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as pool:
        said = pool.map(lambda batch: phonemize(batch, voice), batches)
        sounds = [sound_of(ipa) for lines in said for ipa in lines]
    table = [(w, s) for w, s in zip(words, sounds) if s]
    part = sounds_file(path) + ".part"
    with open(part, "w", encoding="utf-8") as f:
        f.writelines(f"{w}\t{s}\n" for w, s in table)
    os.replace(part, sounds_file(path))
    return table


def ensure_sounds(path, voice):
    """The model's sounds table [(word, sound), ...]: read from its file, else built (a
    fetched model's first load). None when it cannot be had (no eSpeak NG, a model without
    a word list): the phrases with unknown words are then dropped, as they were."""
    try:
        if os.path.exists(sounds_file(path)):
            with open(sounds_file(path), encoding="utf-8") as f:
                return [
                    tuple(line.rstrip("\n").split("\t")) for line in f if "\t" in line
                ]
        t = time.time()
        table = build_sounds(path, voice)
        print(
            f"wrote how the {len(table)} words of {os.path.basename(path)} sound "
            f"in {time.time() - t:.1f}s",
            flush=True,
        )
        return table
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        print(
            f"naoqi-sim asr: no sounds table for {os.path.basename(path)} ({e!r}): the "
            "phrases with words it does not know will not be heard",
            file=sys.stderr,
            flush=True,
        )
        return None


def respelled_file(path):
    """Where a model's respellings are remembered from one run to the next: in the language
    packs volume, the image's models' too (what is written in the image is lost)."""
    return os.path.join(
        MODEL_DIR, os.path.basename(path.rstrip("/")) + ".respelled.json"
    )


class Respeller:
    """How words sound and how the unknown ones are respelled, for one model: its sounds
    table, eSpeak NG for any other word, and the respellings, remembered in a file so that a
    later run that meets the same unknown words builds no index and runs no eSpeak NG. The
    file holds a stamp of what the respellings were made from (the table, the rules): another
    stamp and it is forgotten."""

    def __init__(self, table, voice, remembered=None):
        self._table = table  # None: no sounds table, nothing can be respelled
        self._voice = voice
        self._file = remembered
        self._lock = threading.RLock()  # /prepare works beside the session
        self._known = (
            None  # a word of the model -> its sound, from the table when first needed
        )
        self._unknown = {}  # any other word met -> its sound ("" when it cannot be said)
        self._respellings = {}  # a sound -> its respellings (none: [])
        self._stamp = None
        self._unwritable = False
        if table and remembered:
            self._stamp = self.stamp(table)
            self._recall()

    @staticmethod
    def stamp(table):
        """What the respellings depend on: the model's words and sounds, and the rules."""
        rules = (
            RESPELLING,
            WORD_VARIANTS,
            Sounds.WORD,
            sorted(Sounds.SHORT.items()),
            Sounds.NEAR,
            Sounds.NEAR_MIN,
            Sounds.MARGIN,
            Sounds.LONGEST,
        )
        digest = hashlib.sha256(repr(rules).encode())
        for word, sound in table:
            digest.update(f"{word}\t{sound}\n".encode())
        return digest.hexdigest()

    def _recall(self):
        try:
            with open(self._file, encoding="utf-8") as f:
                kept = json.load(f)
            if kept.get("stamp") != self._stamp:
                return
            for word, (sound, variants) in kept["words"].items():
                self._unknown[word] = sound
                if variants is not None:
                    self._respellings[sound] = [(c, text) for c, text in variants]
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            self._unknown, self._respellings = {}, {}  # no file yet, or not one of ours

    def _remember(self):
        if self._unwritable or not self._file:
            return
        words = {
            word: [sound, self._respellings.get(sound)]
            for word, sound in self._unknown.items()
        }
        try:
            os.makedirs(os.path.dirname(self._file), exist_ok=True)
            with open(self._file + ".part", "w", encoding="utf-8") as f:
                json.dump({"stamp": self._stamp, "words": words}, f, ensure_ascii=False)
            os.replace(self._file + ".part", self._file)
        except OSError as e:
            self._unwritable = True  # said once; the respellings stay in memory
            print(
                f"naoqi-sim asr: cannot write {self._file} ({e!r}): the respellings are "
                "made again at the next run",
                file=sys.stderr,
                flush=True,
            )

    def say(self, words):
        """word -> how it sounds, for the model's words and any other eSpeak NG can say;
        nothing without the model's sounds table."""
        if not self._table:
            return {}
        with self._lock:
            if self._known is None:
                self._known = dict(self._table)
            new = [
                w
                for w in dict.fromkeys(words)
                if w not in self._known and w not in self._unknown
            ]
            for word, ipa in zip(new, phonemize(new, self._voice)):
                self._unknown[word] = sound_of(ipa)
            sounds = {w: self._known.get(w) or self._unknown.get(w, "") for w in words}
            return {w: sound for w, sound in sounds.items() if sound}

    def respell(self, sounds):
        """sound -> [(cost, known words that sound like it), ...] best first, for the sounds
        that can be said with the model's words."""
        if not self._table or not sounds:
            return {}
        with self._lock:
            new = [
                sound
                for sound in dict.fromkeys(sounds)
                if sound not in self._respellings
            ]
            if new:
                # the words by their sound: several times the table, so built for these
                # sounds and not kept
                index = Sounds(self._table)
                for sound in new:
                    self._respellings[sound] = index.respell(sound)
                del index
                self._remember()
            found = {sound: self._respellings[sound] for sound in sounds}
            return {sound: variants for sound, variants in found.items() if variants}


class Sounds:
    """A model's words by how they sound, and the spelling of any sound with them."""

    WORD = 1.0  # each word used: the fewest words win
    # more for a word of one or two sounds, the easiest to mishear
    SHORT = types.MappingProxyType({1: 1.5, 2: 0.3})
    NEAR = 2.0  # more for a word one sound away from the piece it stands for
    NEAR_MIN = 4  # the shortest piece a near word may stand for
    MARGIN = 1.0  # a respelling this much dearer than the best one is not kept
    LONGEST = 16  # sounds in one word, at most

    def __init__(self, table):
        self.exact = {}  # sound -> word (the shortest spelling when several sound the same)
        for word, sound in table:
            held = self.exact.get(sound)
            if held is None or len(word) < len(held):
                self.exact[sound] = word
        # (k, a sound less its k-th sound) -> the sound; never its first sound, which a
        # near word must share with the piece
        self.near = {}
        for sound in self.exact:
            if len(sound) >= self.NEAR_MIN:
                for k in range(1, len(sound)):
                    self.near.setdefault((k, sound[:k] + sound[k + 1 :]), sound)

    def word_for(self, piece):
        """(extra cost, word) for a piece of sound: the word that sounds so, else one a single
        sound away after its first (one other, one less, one more); None when there is
        neither."""
        if piece in self.exact:
            return 0.0, self.exact[piece]
        if len(piece) < self.NEAR_MIN:
            return None
        for k in range(1, len(piece)):
            less = piece[:k] + piece[k + 1 :]
            other = self.near.get((k, less))  # the k-th sound is another
            if other is not None:
                return self.NEAR, self.exact[other]
            if less in self.exact:  # the piece without its k-th sound
                return self.NEAR, self.exact[less]
        for k in range(1, len(piece) + 1):
            more = self.near.get((k, piece))  # the piece with a sound added
            if more is not None:
                return self.NEAR, self.exact[more]
        return None

    def respell(self, sound, count=WORD_VARIANTS):
        """[(cost, "known words"), ...], the `count` cheapest ways to say `sound` with the
        model's words; empty when it cannot be said."""
        best = {0: [(0.0, ())]}  # sounds covered -> the cheapest ways to cover them
        for end in range(1, len(sound) + 1):
            ways = []
            for begin in range(max(0, end - self.LONGEST), end):
                if begin not in best:
                    continue
                found = self.word_for(sound[begin:end])
                if found is None:
                    continue
                extra, word = found
                cost = self.WORD + extra + self.SHORT.get(end - begin, 0.0)
                ways.extend((c + cost, words + (word,)) for c, words in best[begin])
            kept = []
            for way in sorted(ways):
                if all(way[1] != other[1] for other in kept):
                    kept.append(way)
                if len(kept) == count:
                    break
            if kept:
                best[end] = kept
        ways = best.get(len(sound), [])
        return [
            (round(c, 2), " ".join(words))
            for c, words in ways
            if c <= ways[0][0] + self.MARGIN
        ]


def distance(a, b):
    """The number of sounds to change, add or remove to make `a` into `b`."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def set_models(models):
    """The models the handler uses (the real ones at start, fakes in the tests); None unloads."""
    global _models, _session
    with _lock:
        _models = models
        _session = None


def start(request):
    global _session
    language = request.get("language")
    phrases = request.get("phrases") or []
    if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
        return 400, {"error": "phrases must be a list of strings"}
    with _lock:
        if _models is None:
            return 503, {"error": "the models are not loaded"}
        if language not in _models:
            return 400, {"error": f"no model for the language {language!r}"}
        t0 = time.perf_counter()
        _session = Session(
            _models[language], phrases, request.get("word_spotting", False)
        )
        return 200, {
            "phrases": len(_session.phrases),
            "respelled": _session.respelled,
            "dropped": _session.dropped,
            "build_ms": round((time.perf_counter() - t0) * 1000, 2),
        }


def prepare(request):
    """The respellings a /start with these phrases would make, made ahead of it."""
    language = request.get("language")
    phrases = request.get("phrases") or []
    if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
        return 400, {"error": "phrases must be a list of strings"}
    with _lock:
        if _models is None:
            return 503, {"error": "the models are not loaded"}
        if language not in _models:
            return 400, {"error": f"no model for the language {language!r}"}
        model = _models[language]
    # outside the lock: a session that is listening goes on being fed meanwhile
    t0 = time.perf_counter()
    words = dict.fromkeys(w for p in phrases for w in parse_phrase(p)[0].split())
    unknown = [w for w in words if not model.knows(w)]
    said = model.say(unknown)
    respellings = model.respell(list(said.values()))
    return 200, {
        "unknown": len(unknown),
        "respelled": sum(1 for sound in said.values() if sound in respellings),
        "build_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


def audio(pcm):
    if len(pcm) % 2:
        return 400, {"error": "16-bit samples: the body must have an even length"}
    with _lock:
        if _session is None:
            return 200, {"speech": False, "final": None}
        return 200, _session.feed(pcm)


def stop():
    global _session
    with _lock:
        _session = None
    return 200, {"ok": True}


def health():
    with _lock:
        if _models is None:
            return 503, {"ok": False, "languages": list(LANGUAGES)}
        return 200, {
            "ok": True,
            "recognizer": RECOGNIZER,
            "languages": list(_models),
            "models": {lang: MODELS[lang] for lang in _models},
        }


class Handler(BaseHTTPRequestHandler):
    def _reply(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._reply(*health())
        else:
            self._reply(404, {"error": "unknown path"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        try:
            if self.path in ("/start", "/prepare"):
                try:
                    request = json.loads(body or b"{}")
                except ValueError as e:
                    self._reply(400, {"error": f"not JSON: {e}"})
                    return
                if not isinstance(request, dict):
                    self._reply(400, {"error": "a JSON object is expected"})
                    return
                self._reply(*(start if self.path == "/start" else prepare)(request))
            elif self.path == "/audio":
                self._reply(*audio(body))
            elif self.path == "/stop":
                self._reply(*stop())
            else:
                self._reply(404, {"error": "unknown path"})
        except Exception as e:  # noqa: BLE001  (the caller gets the reason)
            self._reply(500, {"error": repr(e)})

    def log_message(self, fmt, *args):  # quieter
        pass


# --- Languages and models ----------------------------------------------------------------


def installed_languages(spec):
    """The languages NAOQI_SIM_LANGUAGES names (comma-separated), the defaults when empty; a
    name without a model is an error (the config refuses it before any container starts)."""
    names = [n.strip() for n in spec.split(",") if n.strip()] or list(DEFAULT_LANGUAGES)
    unknown = [n for n in names if n not in MODELS]
    if unknown:
        raise ValueError(
            f"no model for {', '.join(unknown)}; the languages with one: {', '.join(MODELS)}"
        )
    return tuple(dict.fromkeys(names))


def find_model(name):
    """The model's folder in the image, else in the volume; None when neither has it."""
    for root in (BUILTIN_DIR, MODEL_DIR):
        path = os.path.join(root, name)
        if os.path.isdir(path):
            return path
    return None


def fetch_model(name):
    """Downloads a model's archive into the volume, checks its SHA-256 and unpacks it. The
    archive goes through a temporary name and the folder appears by a rename, so a container
    killed mid-download leaves no half model under the final name."""
    os.makedirs(MODEL_DIR, exist_ok=True)
    part = os.path.join(MODEL_DIR, name + ".zip.part")
    unpacked = os.path.join(MODEL_DIR, "." + name + ".unpacking")
    digest = hashlib.sha256()
    try:
        url = MODEL_URL + name + ".zip"
        with urllib.request.urlopen(url, timeout=60) as response, open(part, "wb") as f:
            for chunk in iter(lambda: response.read(1 << 20), b""):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != MODEL_SHA256[name]:
            raise ValueError(
                f"{name}.zip has SHA-256 {digest.hexdigest()}, not {MODEL_SHA256[name]}"
            )
        shutil.rmtree(unpacked, ignore_errors=True)
        with zipfile.ZipFile(part) as archive:
            archive.extractall(unpacked)
        os.replace(os.path.join(unpacked, name), os.path.join(MODEL_DIR, name))
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)
        if os.path.exists(part):
            os.remove(part)
    return os.path.join(MODEL_DIR, name)


def ensure_model(language):
    """The folder of the language's model: from the image or the volume, else downloaded into
    the volume (the language's first use; 30 to 290 MB)."""
    name = MODELS[language]
    path = find_model(name)
    if path is not None:
        return path
    print(f"fetching the {language} model {name} into {MODEL_DIR}", flush=True)
    t = time.time()
    path = fetch_model(name)
    print(f"fetched {name} in {time.time() - t:.1f}s", flush=True)
    return path


def load_models(languages, model_class=VoskModel):
    """language -> loaded model, for the installed languages, each model fetched if missing and
    loaded once (Portuguese and Brazilian share theirs)."""
    loaded = {}
    models = {}
    for lang in languages:
        name = MODELS[lang]
        if name not in loaded:
            t = time.time()
            loaded[name] = model_class(ensure_model(lang))
            print(f"loaded {name} ({lang}) in {time.time() - t:.2f}s", flush=True)
        models[lang] = loaded[name]
    return models


if __name__ == "__main__":
    if sys.argv[1:] == ["--sounds"]:
        # The image's build: the sounds tables of the models it carries, beside them.
        for model_name in sorted(os.listdir(BUILTIN_DIR)):
            model_path = os.path.join(BUILTIN_DIR, model_name)
            if os.path.isdir(model_path) and model_name in ESPEAK_VOICES:
                written = build_sounds(model_path, ESPEAK_VOICES[model_name])
                print(f"{model_name}: how {len(written)} words sound")
        sys.exit(0)
    # The server is the container's PID 1, to which the kernel applies no default signal action:
    # without this handler `docker stop` would wait its grace period and kill it.
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))
    try:
        LANGUAGES = installed_languages(os.environ.get("NAOQI_SIM_LANGUAGES", ""))
    except ValueError as e:
        print(f"naoqi-sim asr: {e}", file=sys.stderr, flush=True)
        sys.exit(1)
    print(
        f"naoqi-sim asr: languages={','.join(LANGUAGES)}, models from {BUILTIN_DIR} (image) "
        f"and {MODEL_DIR} (volume)",
        flush=True,
    )
    # /health answers (503) while the models load, so the healthcheck sees the engine starting.
    httpd = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        set_models(load_models(LANGUAGES))
    except Exception as e:  # noqa: BLE001
        print(
            f"naoqi-sim asr: cannot load the models: {e!r}", file=sys.stderr, flush=True
        )
        sys.exit(1)
    print(
        f"speech recognition engine ready: {RECOGNIZER}, {', '.join(LANGUAGES)}",
        flush=True,
    )
    while True:
        time.sleep(3600)
