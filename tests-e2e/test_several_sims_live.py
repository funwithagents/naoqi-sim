"""Several sims at once (specs/runtime/several-sims.md), on each NAOqi version: a second sim of the
same version on another port, beside the tier's own on 9559, from the same images. What it
checks holds on any Docker: every service of the second sim's NAOqi advertises its port on
127.0.0.1, so a client that reaches published ports only (Docker Desktop, Windows' WSL) reaches
them; none advertises 9559, which would be the other sim's."""

import socket
import time

import pytest
from conftest import Nao
from support import (
    _run,
    connect,
    live_packages_volume,
    remove_packages_volume,
    wait_until,
)

from naoqi_sim import MemorySink, NaoqiSim, list_sims
from naoqi_sim.config import (
    AudioOutputSettings,
    NaoqiSettings,
    NaoqiSimConfig,
    TabletSettings,
    ViewerSettings,
)
from naoqi_sim.docker_images import container
from naoqi_sim.errors import BootError
from naoqi_sim.stack import project


def free_naoqi_port() -> int:
    """A NAOqi port whose sim's ports (it and the eight above it) are all free."""
    for base in range(9659, 9999, 100):
        free = True
        for port in range(base, base + 9):
            with socket.socket() as s:
                s.settimeout(0.2)
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    free = False
                    break
        if free:
            return base
    raise AssertionError("no free block of ports from 9659 to 9999")


def second_config(nao: Nao, port: int, **blocks) -> NaoqiSimConfig:
    """Headless and silent, no camera, no microphone; a Pepper's tablet unplugged, as the tier's
    own sim holds the tablet link (several-sims.md, "One tablet at a time")."""
    settings = {
        "naoqi": NaoqiSettings(
            version=nao.version.name,  # type: ignore[arg-type]
            port=port,
            packages_volume=live_packages_volume(nao.version.name, port),
        ),
        "audio_output": AudioOutputSettings(mode="silent"),
        "viewer": ViewerSettings(headless=True, variant="placeholder"),
        "tablet": TabletSettings(
            enabled=False if nao.version.robot == "pepper" else None
        ),
        **blocks,
    }
    return NaoqiSimConfig(**settings)


@pytest.fixture(scope="module")
def second(nao: Nao):
    """A second sim of the version, beside the tier's own: booted once for this module's tests
    (a boot is the slow part), stopped by the last test or after them."""
    sink = MemorySink()
    sim = NaoqiSim(second_config(nao, free_naoqi_port()), sink=sink)
    remove_packages_volume(sim.config)
    nao.runner.run(sim.start())
    try:
        yield sim, sink
    finally:
        nao.runner.run(sim.stop())
        remove_packages_volume(sim.config)  # a second robot leaves no store behind


def not_on_the_port(sim: NaoqiSim) -> tuple[list[str], list[str]]:
    """The NAOqi services (its process, 2.8's gateway relaying them) that do not advertise the
    sim's port on 127.0.0.1, and every service that advertises 9559, the default sim's."""
    session = connect(sim.url)
    try:
        services = session.services()
    finally:
        session.close()
    directory = next(s for s in services if s["name"] == "ServiceDirectory")
    naoqi = [s for s in services if s["processId"] == directory["processId"]]
    assert len(naoqi) > 30
    mine = f"tcp://127.0.0.1:{sim.config.naoqi.port}"
    return (
        sorted(s["name"] for s in naoqi if mine not in s["endpoints"]),
        sorted(s["name"] for s in services if "tcp://127.0.0.1:9559" in s["endpoints"]),
    )


def test_a_second_sim_answers_on_its_own_port_only(nao, second):
    """What a client that reaches published ports only (Docker Desktop) can reach."""
    sim, _ = second
    assert sim.url == f"tcp://127.0.0.1:{sim.config.naoqi.port}"
    assert not_on_the_port(sim) == ([], [])
    # a call through the sim's port alone, ALSystem's answer the second sim's NAOqi version
    session = connect(sim.url)
    try:
        assert session.service("ALSystem").systemVersion() == nao.version.naoqi_version
    finally:
        session.close()


def test_two_sims_are_two_robots(nao, second):
    sim, sink = second
    session = connect(sim.url)
    try:
        theirs, mine = nao.service("ALMemory"), session.service("ALMemory")
        mine.insertData("NaoqiSimTest/Which", "second")
        with pytest.raises(RuntimeError):
            theirs.getData("NaoqiSimTest/Which")

        # an event through a subscriber, on the second sim's port alone
        got: list[int] = []
        subscriber = mine.subscriber("NaoqiSimTest/Event")
        subscriber.signal.connect(got.append)
        mine.raiseEvent("NaoqiSimTest/Event", 42)
        wait_until(lambda: got == [42], 10, "the second sim's event")

        # its speech plays in its own audio output, not the first sim's
        before = time.monotonic()
        session.service("ALTextToSpeech").say("I am the second robot")
        assert sink.wait_for(lambda p: p.started_at >= before, 20).duration_s > 0.5
        assert nao.played_if_any(before, settle=2) == 0.0

        assert set(nao.runner.run(list_sims())) >= {9559, sim.config.naoqi.port}
    finally:
        session.close()


def test_robot_software_inside_a_second_sim_finds_naoqi_on_9559(nao, second):
    """127.0.0.1:9559 is NAOqi inside every container, as on a robot (container.md, "A sim on
    another port"): the second sim's own, through the loopback redirect."""
    sim, _ = second
    session = connect(sim.url)
    try:
        assert session.service("ALMemory").getData("NaoqiSim/Loopback9559") == "naoqi"
    finally:
        session.close()
    name = container(nao.version.service, project(sim.config))
    res = _run(
        "docker",
        "exec",
        name,
        "qicli",
        "call",
        "ALSystem.robotName",
        "--qi-url",
        "tcp://127.0.0.1:9559",
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "nao" in res.stdout


def test_stopping_the_second_sim_leaves_the_first_running(nao, second):
    """The last test of the second sim: it stops it."""
    sim, _ = second
    nao.runner.run(sim.stop())
    assert nao.service("NaoqiSim").isReady()
    assert sim.config.naoqi.port not in nao.runner.run(list_sims())


def test_a_second_pepper_with_its_tablet_is_refused_while_the_first_has_one(nao):
    if nao.version.robot != "pepper":
        pytest.skip("a NAO has no tablet")
    assert nao.sim.config.tablet.enabled  # the tier's Pepper holds the tablet link
    config = second_config(nao, free_naoqi_port(), tablet=TabletSettings())
    sim = NaoqiSim(config, sink=MemorySink())
    with pytest.raises(BootError, match=r"the sim on port 9559's tablet.*--no-tablet"):
        nao.runner.run(sim.start())
    assert not sim.running
    assert config.naoqi.port not in nao.runner.run(list_sims())
