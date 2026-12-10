"""TEMPORARY (crash-trace hunt, remove before merging): which of the entries our trimmed posture
library erases make 2.1's naoqi-bin abort when a client polls ALRobotPosture.getPostureFamily during
a sit-down? (Measured: trimmed + polled, 1 cycle in 2; trimmed, not polled, or the suite's library
polled, 0 in 100.)

HUNT_ARM names the entries erased, from the suite's library, by our own rewrite (the posture
library module's): every cycle polls. The library is written beside the suite's and loaded once per
boot, over the one the boot loaded.

Each cycle is a test, Stand -> Sit -> Stand: a cycle whose NAOqi died fails, and the harness logs
the container's last lines (the backtrace) and brings the robot back for the next cycle."""

import logging
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(
        Path(__file__).parents[1] / "docker" / "naoqi" / "services" / "posture-library"
    ),
)
import naoqi_sim_posture_library_core as core

ARM = os.environ.get("HUNT_ARM", "current")
# sit: Stand -> Sit -> Stand; gesture: 30 s of animated speech; measure: 120 s of it, counted
MODE = os.environ.get("HUNT_MODE", "sit")
UPRIGHT = core.UPRIGHT
CYCLES = int(os.environ.get("HUNT_CYCLES", "40"))
FOLDER = "/opt/naoqi/share/naoqi/robot_posture"
FILE = "naoqi_sim_hunt.xml"
LOADED = "NaoqiSimHunt/Loaded"
FAMILIES: dict[int, str] = {}  # the suite library's entries' families, by id


def _hops_from_kept(entries, kept):
    links: dict[int, set[int]] = {}
    for e in entries.values():
        for n, _ in e.neighbours:
            links.setdefault(e.id, set()).add(n)
            links.setdefault(n, set()).add(e.id)
    hops = dict.fromkeys(kept, 0)
    frontier = list(kept)
    while frontier:
        nxt = []
        for a in frontier:
            for b in links.get(a, ()):
                if b not in hops:
                    hops[b] = hops[a] + 1
                    nxt.append(b)
        frontier = nxt
    return hops


def erased(entries) -> set[int]:
    # the trim before the fix (the six belly entries erased), whether or not the core has it
    current = set(core.to_erase(entries)) | set(getattr(core, "READ_BY_THE_FAMILY", ()))
    hops = _hops_from_kept(entries, set(entries) - current)
    # the erased mirror entries (1xxxxxx) within 3 links of a kept one: round 1's suspects
    near = {i for i in current if i >= 1000000 and hops.get(i, 99) <= 3}
    back = {i for i in near if entries[i].family == "LyingBack"}
    return {
        "none": set(),
        "current": current,
        "only-M": near,
        "keep-M": current - near,
        "keep-M1": current - {i for i in near if hops[i] == 1},
        "keep-M12": current - {i for i in near if hops[i] <= 2},
        "keep-M-back": current - back,
        "keep-M-belly": current - (near - back),
        # round 5: the entries a gesturing robot came nearest to on the suite's library, both versions
        "min": current & {5001, 5002, 1005002, 2104, 1002000, 1002104},
        "lyingback": {i for i in current if entries[i].family == "LyingBack"},
        "keep-all-belly": {
            i for i in current if entries[i].family not in ("Belly", "LyingBelly")
        },
    }[ARM]


def _docker(container: str, *args: str, stdin: str | None = None) -> str:
    return subprocess.run(
        ["docker", "exec", "-i", container, *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def load_arms_library(nao, posture) -> None:
    container = nao.version.container
    suite = _docker(container, "cat", f"{FOLDER}/{core.SUITE_FILE}")
    entries = core.parse(suite)
    FAMILIES.update({i: e.family for i, e in entries.items()})
    erase = erased(entries)
    core.to_erase = lambda _entries: sorted(
        erase
    )  # the rewrite erases the arm's entries
    text, n_erased, kept = core.rewrite(suite)
    assert n_erased == len(erase)
    _docker(container, "sh", "-c", f"cat > {FOLDER}/{FILE}", stdin=text)
    assert posture._loadPostureLibraryFromName(FILE)
    posture._generateCartesianMap()
    assert posture._getLibrarySize() == kept
    print(f"HUNT arm={ARM} erased={n_erased} kept={kept}", file=sys.__stderr__)


@pytest.mark.parametrize("cycle", range(CYCLES))
def test_cycle(nao, cycle):
    if nao.version.name not in ("2.1", "2.8"):
        pytest.skip("a NAO's library")
    posture = nao.service("ALRobotPosture")
    memory = nao.service("ALMemory")
    if LOADED not in memory.getDataListName():  # once per boot: ALMemory starts empty
        load_arms_library(nao, posture)
        memory.insertData(LOADED, ARM)
    nao.service("ALMotion").wakeUp()
    posture.goToPosture("Stand" if MODE == "sit" else "StandInit", 0.8)
    done = threading.Event()
    counts: Counter[str] = Counter()
    nearest: Counter[int] = (
        Counter()
    )  # measure: the library entry nearest at each sample

    def sample():
        while not done.is_set():
            try:
                counts[posture.getPostureFamily()] += 1
                if MODE == "measure":
                    nearest[int(posture._getPosture()[0][0])] += 1
            except RuntimeError:
                return  # NAOqi died: the main thread fails the cycle
            time.sleep(0.2 if MODE == "measure" else 0.1)

    sampler = threading.Thread(target=sample)
    sampler.start()
    try:
        if MODE in ("gesture", "measure"):
            # as test_a_robot_that_gestures_stays_standing: the gestures that read lying;
            # measure: 120 s, as posture-library.md's measurement of Nov 30
            speech = nao.service("ALAnimatedSpeech")
            end = time.monotonic() + (120 if MODE == "measure" else 30)
            while time.monotonic() < end:
                speech.say("let's go. hello, how are you today")
        else:
            posture.goToPosture("Sit", 0.8)
            posture.goToPosture("Stand", 0.8)
    finally:
        done.set()
        sampler.join()
    logging.getLogger("tests-e2e").warning(
        "HUNT %s %s arm=%s cycle=%d families %s",
        nao.version.name,
        MODE,
        ARM,
        cycle,
        dict(sorted(counts.items())),
    )
    if MODE == "measure":
        # the entries that came nearest, with their family in the suite's library
        logging.getLogger("tests-e2e").warning(
            "HUNT %s nearest arm=%s cycle=%d %s",
            nao.version.name,
            ARM,
            cycle,
            " ".join(
                f"{i}:{FAMILIES.get(i, '?')}:{n}" for i, n in nearest.most_common()
            ),
        )
    if MODE != "measure":
        families = set(counts)
        assert families <= UPRIGHT | {"Right"}, f"FAMILY {sorted(families - UPRIGHT)}"
