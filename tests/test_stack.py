"""What other terminals read and do without a `NaoqiSim` object, against the fake `docker`
(tests/fake_docker.py): `read_status` and `cleanup`. The qi read of the `NaoqiSim` service is
replaced; the live tier covers it."""

import asyncio
import socket
import subprocess
import threading
import time

import pytest
from ports import free_port

from naoqi_sim import files, stack
from naoqi_sim.config import (
    EngagementZonesSettings,
    NaoqiSettings,
    NaoqiSimConfig,
    NaoqiVersion,
    PerceptionSettings,
    RobotSettings,
    SetupSettings,
    SpeechRecognitionSettings,
)
from naoqi_sim.errors import BootError, DockerUnavailableError, NaoqiSimError
from naoqi_sim.stack import ContainerState, NaoqiSimStatus

STATUS = NaoqiSimStatus("0.0.1", "2.1.4.13", True, "none", "none", "engine")


@pytest.fixture
def qi_reads(monkeypatch) -> list[str]:
    reads: list[str] = []

    def read(url=stack.URL):
        reads.append(url)
        return STATUS

    monkeypatch.setattr(stack, "read_naoqisim_status", read)
    return reads


def test_nothing_running(docker, qi_reads):
    status = asyncio.run(stack.read_status())

    assert status.containers == [] and status.naoqi is None and not status.ready
    assert qi_reads == []


def test_a_ready_robot(docker, qi_reads):
    docker.set(
        containers={
            "naoqi-sim-naoqi28": "healthy",
            "naoqi-sim-tts": "running",
            "naoqi-sim-perception": "healthy",
        }
    )

    status = asyncio.run(stack.read_status())

    assert status.containers == [
        ContainerState("naoqi-sim-naoqi28", "naoqi28", "running", "healthy"),
        ContainerState("naoqi-sim-perception", "perception", "running", "healthy"),
        ContainerState("naoqi-sim-tts", "tts", "running", ""),
    ]
    assert status.naoqi == STATUS and status.ready
    assert STATUS.perception_source == "engine"  # what `naoqi-sim status` prints
    assert qi_reads == ["tcp://127.0.0.1:9559"]


@pytest.mark.parametrize("boot", ["starting", "unhealthy", "exited"])
def test_the_service_is_read_only_once_naoqi_is_healthy(docker, qi_reads, boot):
    docker.set(containers={"naoqi-sim-naoqi21": boot, "naoqi-sim-tts": "running"})

    status = asyncio.run(stack.read_status())

    assert len(status.containers) == 2
    assert status.naoqi is None and not status.ready
    assert qi_reads == []


def test_cleanup_removes_what_a_dead_run_left(docker, monkeypatch):
    monkeypatch.setattr(stack, "AUDIO_OUTPUT_PORT", free_port())
    docker.set(
        containers={
            "naoqi-sim-naoqi21": "healthy",
            "naoqi-sim-tts": "running",
            "naoqi-sim-perception": "running",
        }
    )

    removed = asyncio.run(stack.cleanup())

    assert removed == ["naoqi-sim-naoqi21", "naoqi-sim-perception", "naoqi-sim-tts"]
    assert docker.read()["containers"] == {}
    assert any("--profile * down" in c for c in docker.calls)
    assert asyncio.run(stack.cleanup()) == []


def test_cleanup_refuses_while_a_run_is_alive(docker, monkeypatch):
    docker.set(containers={"naoqi-sim-naoqi21": "healthy", "naoqi-sim-tts": "running"})
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        monkeypatch.setattr(stack, "AUDIO_OUTPUT_PORT", s.getsockname()[1])
        with pytest.raises(NaoqiSimError, match="Ctrl-C"):
            asyncio.run(stack.cleanup())
    assert len(docker.read()["containers"]) == 2
    assert not any("down" in c for c in docker.calls)


def test_both_need_docker(docker):
    docker.set(down=True)
    with pytest.raises(DockerUnavailableError):
        asyncio.run(stack.read_status())
    with pytest.raises(DockerUnavailableError):
        asyncio.run(stack.cleanup())


def test_the_services_and_environment_follow_the_engines_switches():
    on = NaoqiSimConfig(naoqi=NaoqiSettings(version="2.8"))
    on_21 = NaoqiSettings(version="2.1")
    off = NaoqiSimConfig(naoqi=on_21, perception=PerceptionSettings(enabled=False))
    deaf = NaoqiSimConfig(
        naoqi=on_21, speech_recognition=SpeechRecognitionSettings(enabled=False)
    )
    assert stack.services(on) == ["tts", "perception", "asr", "naoqi28"]
    # a Pepper on 2.5: both engines, its tablet, and the entrypoint told the robot
    pepper = NaoqiSimConfig(naoqi=NaoqiSettings(version="2.5"))
    assert stack.services(pepper) == ["tts", "perception", "asr", "tablet", "naoqi25"]
    env = stack.compose_env(pepper, "tok")
    assert (env["NAOQI_SIM_TABLET"], env["NAOQI_SIM_TABLET_PORT"]) == ("1", "9565")
    # the viewer on 127.0.0.1 with no token, unless the config shares it
    assert (env["NAOQI_SIM_TABLET_BIND"], env["NAOQI_SIM_TABLET_TOKEN"]) == (
        "127.0.0.1",
        "",
    )
    shared = NaoqiSimConfig.from_dict(
        {"naoqi": {"version": "2.5"}, "tablet": {"share": True}}
    )
    env_shared = stack.compose_env(shared, "tok")
    assert (
        env_shared["NAOQI_SIM_TABLET_BIND"],
        env_shared["NAOQI_SIM_TABLET_TOKEN"],
    ) == (
        "0.0.0.0",
        "tok",
    )
    unplugged = NaoqiSimConfig.from_dict(
        {"naoqi": {"version": "2.5"}, "tablet": {"enabled": False, "port": 9600}}
    )
    assert "tablet" not in stack.services(unplugged)
    assert stack.compose_env(unplugged)["NAOQI_SIM_TABLET"] == "0"
    assert stack.compose_env(on)["NAOQI_SIM_TABLET"] == "0"  # a NAO has none
    assert (env["NAOQI_SIM_ROBOT_TYPE"], env["NAOQI_SIM_ROBOT_VERSION"]) == (
        "pepper",
        "1.8",
    )
    assert env["NAOQI_SIM_PERCEPTION_URL"] == "http://perception:8080"
    assert env["NAOQI_SIM_ASR_URL"] == "http://asr:8080"
    assert stack.services(off) == ["tts", "asr", "naoqi21"]
    assert stack.services(deaf) == ["tts", "perception", "naoqi21"]
    assert stack.compose_env(on)["NAOQI_SIM_PERCEPTION_URL"] == "http://perception:8080"
    assert stack.compose_env(off)["NAOQI_SIM_PERCEPTION_URL"] == ""
    assert stack.compose_env(on)["NAOQI_SIM_ASR_URL"] == "http://asr:8080"
    assert stack.compose_env(deaf)["NAOQI_SIM_ASR_URL"] == ""
    assert (
        stack.compose_env(deaf)["NAOQI_SIM_PERCEPTION_URL"] == "http://perception:8080"
    )


def test_a_tablet_network_another_takes_says_so(monkeypatch):
    """A Pepper's tablet needs the robot's addresses, 198.18.0.0/24 (specs/services/tablet.md,
    "The tablet's link"): when another Docker network takes them, the start says which network
    and how to go on, not Docker's words only."""
    overlap = (
        "network naoqi-sim_tablet: Error response from daemon: invalid pool request: "
        "Pool overlaps with other one on this address space"
    )
    monkeypatch.setattr(
        stack,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 1, "", overlap),
    )
    pepper = NaoqiSimConfig(naoqi=NaoqiSettings(version="2.5"))
    with pytest.raises(BootError, match=r"198\.18\.0\.0/24.*--no-tablet"):
        stack.up(pepper)
    unplugged = NaoqiSimConfig.from_dict(
        {"naoqi": {"version": "2.5"}, "tablet": {"enabled": False}}
    )
    with pytest.raises(BootError, match="docker compose up failed") as e:
        stack.up(unplugged)
    assert "--no-tablet" not in str(e.value)


def test_the_setup_block_reaches_the_entrypoint():
    on_21 = NaoqiSettings(version="2.1")
    default = stack.compose_env(NaoqiSimConfig(naoqi=on_21))
    assert (
        default["NAOQI_SIM_ROBOT_POSTURE"],
        default["NAOQI_SIM_ROBOT_STIFFNESS"],
        default["NAOQI_SIM_ROBOT_LIFE"],
    ) == ("crouch", "off", "off")
    life = stack.compose_env(
        NaoqiSimConfig(
            naoqi=on_21,
            setup=SetupSettings(posture="stand", stiffness_on=True, life_on=True),
        )
    )
    assert (
        life["NAOQI_SIM_ROBOT_POSTURE"],
        life["NAOQI_SIM_ROBOT_STIFFNESS"],
        life["NAOQI_SIM_ROBOT_LIFE"],
    ) == ("stand", "on", "on")


def test_engagement_zones_reach_the_entrypoint_unless_they_are_a_naos():
    on_21 = NaoqiSettings(version="2.1")

    def env(zones: EngagementZonesSettings) -> str:
        config = NaoqiSimConfig(
            naoqi=on_21, setup=SetupSettings(engagement_zones=zones)
        )
        return stack.compose_env(config)["NAOQI_SIM_ENGAGEMENT_ZONES"]

    assert (
        stack.compose_env(NaoqiSimConfig(naoqi=on_21))["NAOQI_SIM_ENGAGEMENT_ZONES"]
        == ""
    )
    # a NAO's values written out are still a NAO's: nothing to call
    assert env(EngagementZonesSettings(1.5, 2.5, 90)) == ""
    assert env(EngagementZonesSettings(1, 2, 60)) == "1.0,2.0,60.0"
    assert env(EngagementZonesSettings(limit_angle=45)) == "1.5,2.5,45.0"


@pytest.mark.parametrize(
    ("naoqi", "robot", "runs"),
    [
        ("2.1", RobotSettings(), ("nao", "v5")),
        ("2.1", RobotSettings(version="v4"), ("nao", "v4")),
        ("2.8", RobotSettings(), ("nao", "v6")),
    ],
)
def test_the_robot_reaches_the_entrypoint_with_its_defaults_filled_in(
    naoqi, robot, runs
):
    env = stack.compose_env(
        NaoqiSimConfig(naoqi=NaoqiSettings(version=naoqi), robot=robot)
    )
    assert (env["NAOQI_SIM_ROBOT_TYPE"], env["NAOQI_SIM_ROBOT_VERSION"]) == runs


def test_the_robot_s_name_reaches_compose_as_its_hostname():
    """The dialog reads the robot's name from the NAOqi container's hostname (measured on 2.1)."""

    def name(robot: RobotSettings) -> str:
        return stack.compose_env(
            NaoqiSimConfig(naoqi=NaoqiSettings(version="2.1"), robot=robot)
        )["NAOQI_SIM_ROBOT_NAME"]

    assert name(RobotSettings()) == "nao"  # a new NAO's
    assert name(RobotSettings(name="bobby")) == "bobby"
    compose = (files.RECIPES / "compose.yaml").read_text()
    assert (
        compose.count("hostname: ${NAOQI_SIM_ROBOT_NAME:-nao}") == 3
    )  # every NAOqi service


def test_a_status_without_an_engines_key_reads_none(monkeypatch):
    # An image built before the perception modules has no NaoqiSim/Perception/Source key; this
    # one has the speech recognition's.
    class Memory:
        def getData(self, key):
            if key.startswith("NaoqiSim/Perception"):
                raise RuntimeError("ALMemory::getData\n\tData not found " + key)
            if key.startswith("NaoqiSim/SpeechRecognition"):
                return "engine"
            return "render" if "Camera" in key else "fake"

    class NaoqiSim:
        def getVersion(self):
            return "0.0.1"

        def getNaoqiVersion(self):
            return "2.1.4.13"

        def isReady(self):
            return True

    class Session:
        def service(self, name):
            return Memory() if name == "ALMemory" else NaoqiSim()

        def close(self):
            pass

    monkeypatch.setattr(stack, "connect", lambda url=stack.URL: Session())
    assert stack.read_naoqisim_status() == NaoqiSimStatus(
        "0.0.1", "2.1.4.13", True, "render", "fake", "none", "engine"
    )


def test_a_failed_connect_is_not_retried():
    # A server that hangs up at once, as NAOqi 2.1 seemed to for libqi 3.1.6 (an instant
    # `disconnected`): one attempt, then NaoqiSimError naming the URL.
    accepted: list[socket.socket] = []
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(0.1)

        def hang_up() -> None:
            while server.fileno() != -1:
                try:
                    peer, _ = server.accept()
                except TimeoutError:
                    continue
                except OSError:  # the server closed
                    return
                accepted.append(peer)
                peer.close()

        threading.Thread(target=hang_up, daemon=True).start()
        url = f"tcp://127.0.0.1:{server.getsockname()[1]}"
        with pytest.raises(NaoqiSimError, match=url):
            stack.connect(url)
        time.sleep(1.0)  # room for a retry (the old one came after 0.5 s)
    assert len(accepted) == 1


def test_the_robot_s_colour_reaches_the_status_module():
    def color(naoqi: NaoqiVersion, robot: RobotSettings) -> str:
        return stack.compose_env(
            NaoqiSimConfig(naoqi=NaoqiSettings(version=naoqi), robot=robot)
        )["NAOQI_SIM_ROBOT_COLOR"]

    assert color("2.1", RobotSettings()) == "red"
    assert color("2.1", RobotSettings(color="blue")) == "blue"
    assert color("2.8", RobotSettings()) == "grey"
    compose = (files.RECIPES / "compose.yaml").read_text()
    # every NAOqi service passes it on
    assert compose.count("NAOQI_SIM_ROBOT_COLOR: ${NAOQI_SIM_ROBOT_COLOR:-}") == 3
