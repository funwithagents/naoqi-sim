"""The posture family on a robot that stands: never a lying one, since naoqi-sim erases the lying
entries of ALRobotPosture's library at boot (specs/services/posture-library.md). Before, both sims
read a standing robot as lying within seconds of animated speech."""

import threading
import time

import pytest

UPRIGHT = {"Standing", "Sitting", "SittingOnChair", "Crouching"}


@pytest.fixture(scope="module", autouse=True)
def rest_at_the_end(nao):
    yield
    nao.service("ALMotion").rest()


def test_the_lying_entries_were_erased_at_boot(nao):
    kept = {"2.1": 57, "2.8": 90}[nao.version.name]
    assert (
        nao.service("ALMemory").getData("NaoqiSim/PostureLibrary")
        == f"erased 78, kept {kept}"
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


def test_the_robot_sits_down_and_gets_up_under_life(nao):
    """A side family on the way down is a fall for a NAO's fall recovery, which then stands the
    robot up again: the side reads Sitting, so the robot sits, stays and gets up."""
    posture = nao.service("ALRobotPosture")
    life = nao.service("ALAutonomousLife")
    families: list[str] = []
    done = threading.Event()

    def sample():
        while not done.is_set():
            families.append(posture.getPostureFamily())
            time.sleep(0.1)

    life.setState("solitary")
    sampler = threading.Thread(target=sample)
    try:
        time.sleep(8)  # Life stands the robot up
        sampler.start()
        answer = posture.goToPosture("Sit", 0.8)
        # 2.8 sits every time and answers False now and then (posture-library.md, "Known issue")
        assert answer or nao.version.name == "2.8"
        time.sleep(6)  # long enough for a recovery to take the focus
        assert posture.getPosture() == "Sit"
        assert life.getState() == "solitary"
        assert posture.goToPosture("Stand", 0.8)
        assert posture.getPosture() == "Stand"
    finally:
        done.set()
        if sampler.is_alive():
            sampler.join()
        life.setState("disabled")
    assert set(families) <= UPRIGHT
    assert "Sitting" in families
