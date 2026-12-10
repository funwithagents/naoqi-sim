"""TEMPORARY (crash-trace hunt, remove before merging): does 2.1's naoqi-bin abort at a sit-down
only when a client polls ALRobotPosture.getPostureFamily while the robot moves, and with our
trimmed library only?

HUNT_ARM picks the arm:
- poll:  our trimmed library, a client polling getPostureFamily every 0.1 s during the moves
- still: our trimmed library, nothing polled
- suite: the suite's own library loaded back, polled as in `poll`

Each cycle is a test, Stand -> Sit -> Stand: a cycle whose NAOqi died fails, and the harness logs
the container's last lines (the backtrace) and brings the robot back for the next cycle."""

import os
import threading
import time

import pytest

ARM = os.environ.get("HUNT_ARM", "poll")
CYCLES = int(os.environ.get("HUNT_CYCLES", "50"))
SUITE_FILE = "postures_naoh25.xml"
SUITE_SIZE = 135  # the suite's 2.1 library: our 58 kept and the 77 erased


@pytest.mark.parametrize("cycle", range(CYCLES))
def test_cycle(nao, cycle):
    if nao.version.name != "2.1":
        pytest.skip("the hunt is 2.1's")
    posture = nao.service("ALRobotPosture")
    if ARM == "suite" and posture._getLibrarySize() != SUITE_SIZE:
        # again after each restart: the boot loads our trimmed library
        posture._loadPostureLibraryFromName(SUITE_FILE)
        posture._generateCartesianMap()
        assert posture._getLibrarySize() == SUITE_SIZE
    nao.service("ALMotion").wakeUp()
    posture.goToPosture("Stand", 0.8)
    done = threading.Event()
    polls = 0

    def sample():
        nonlocal polls
        while not done.is_set():
            try:
                posture.getPostureFamily()
            except RuntimeError:
                return  # NAOqi died: the main thread fails the cycle
            polls += 1
            time.sleep(0.1)

    sampler = threading.Thread(target=sample)
    if ARM != "still":
        sampler.start()
    started = time.monotonic()
    try:
        sat = posture.goToPosture("Sit", 0.8)
        stood = posture.goToPosture("Stand", 0.8)
    finally:
        done.set()
        if sampler.is_alive():
            sampler.join()
    print(
        f"HUNT arm={ARM} cycle={cycle} sat={sat} stood={stood} polls={polls} "
        f"{time.monotonic() - started:.1f}s"
    )
