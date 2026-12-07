"""The posture family on a robot that stands: never a lying one: naoqi-sim has ALRobotPosture
load its library without the lying entries at boot (specs/services/posture-library.md). With the
suite's own library, both sims read a standing robot as lying within seconds of animated speech."""

import threading
import time

import pytest
from support import known_issue, nao_only

UPRIGHT = {"Standing", "Sitting", "SittingOnChair", "Crouching"}


@pytest.fixture(scope="module", autouse=True)
def rest_at_the_end(nao):
    # not a "not yet": a Pepper's library has no lying entry, so naoqi-sim loads none of its own
    nao_only(nao, "a Pepper's posture library has no lying entry to leave out")
    yield
    # a NAOqi that died fails the test it died in, not this teardown too
    if not nao.gone:
        nao.service("ALMotion").rest()


def test_the_lying_entries_were_erased_at_boot(nao):
    kept = {"2.1": 58, "2.8": 91}[nao.version.name]
    assert (
        nao.service("ALMemory").getData("NaoqiSim/PostureLibrary")
        == f"erased 77, kept {kept}"
    )
    assert nao.service("ALRobotPosture")._getLibrarySize() == kept


def test_a_robot_that_gestures_stays_standing(nao):
    nao.service("ALMotion").wakeUp()
    posture = nao.service("ALRobotPosture")
    assert posture.goToPosture("StandInit", 0.8)
    speech = nao.service("ALAnimatedSpeech")
    families: list[str] = []
    done = threading.Event()

    def sample():
        while not done.is_set():
            families.append(posture.getPostureFamily())
            time.sleep(0.2)

    sampler = threading.Thread(target=sample)
    sampler.start()
    try:
        end = time.monotonic() + 30
        while time.monotonic() < end:
            # the gestures that read LyingBack and LyingBelly on the desktop's own library
            speech.say("let's go. hello, how are you today")
    finally:
        done.set()
        sampler.join()
    assert len(families) > 100
    assert set(families) == {"Standing"}


@pytest.mark.parametrize("lying", ["LyingBack", "LyingBelly"])
def test_a_lying_posture_is_refused(nao, lying):
    nao.service("ALMotion").wakeUp()
    posture = nao.service("ALRobotPosture")
    assert posture.goToPosture("Stand", 0.8)
    started = time.monotonic()
    assert posture.goToPosture(lying, 0.8) is False
    assert time.monotonic() - started < 2  # refused, not tried
    assert posture.getPostureFamily() in UPRIGHT
    assert posture.getPosture() == "Stand"
    assert lying not in posture.getPostureList()


def test_the_robot_sits_down_over_its_side_and_gets_up(request, nao):
    """The way to Sit goes over the right side, read as a side as on a NAO, never as lying."""
    known_issue(
        request,
        nao,
        "naoqi-bin sometimes aborts at a sit-down, the session closed "
        '(posture-library.md, "Known issue: on 2.1")',
        versions=("2.1",),
        intermittent=RuntimeError,
    )
    nao.service("ALMotion").wakeUp()
    posture = nao.service("ALRobotPosture")
    assert posture.goToPosture("Stand", 0.8)
    families: list[str] = []
    done = threading.Event()

    def sample():
        while not done.is_set():
            families.append(posture.getPostureFamily())
            time.sleep(0.1)

    sampler = threading.Thread(target=sample)
    sampler.start()
    try:
        answer = posture.goToPosture("Sit", 0.8)
        # 2.8 sits every time and answers False now and then (posture-library.md, "Known issue")
        assert answer or nao.version.name == "2.8"
        assert posture.getPosture() == "Sit"
        assert posture.goToPosture("Stand", 0.8)
        assert posture.getPosture() == "Stand"
    finally:
        done.set()
        sampler.join()
    assert set(families) <= UPRIGHT | {"Right"}
    assert {"Sitting", "Right"} <= set(families)
