"""What other terminals read and do without a `NaoqiSim` object, against the fake `docker`
(tests/fake_docker.py): `list_sims`, `read_status` and `cleanup`, for the default sim and for sims
on other ports (specs/runtime/several-sims.md), and the compose environment of a sim. The qi read
of the `NaoqiSim` service is replaced; the live tier covers it. A sim these tests call alive or
dead is on a free block of ports, never on a sim that may run on the machine."""

import asyncio
import re
import socket
import subprocess
import threading
import time

import pytest
from ports import free_block, other_address

from naoqi_sim import docker_images, files, stack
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


def left(port: int, *services: str) -> dict[str, str]:
    """The containers a sim on that NAOqi port left, by name."""
    project = docker_images.project(port)
    return {f"{project}-{s}": "running" for s in services}


def alive(port: int) -> socket.socket:
    """The sim on that port is alive: its audio output's port is held."""
    s = socket.socket()
    s.bind(("127.0.0.1", port + 3))
    s.listen()
    return s


def test_cleanup_removes_what_a_dead_run_left(docker):
    port = free_block()
    docker.set(containers=left(port, "naoqi21", "tts", "perception"))

    removed = asyncio.run(stack.cleanup(port))

    project = f"naoqi-sim-{port}"
    assert removed == [f"{project}-naoqi21", f"{project}-perception", f"{project}-tts"]
    assert docker.read()["containers"] == {}
    assert any(f"-p {project} --profile * down" in c for c in docker.calls)
    assert asyncio.run(stack.cleanup(port)) == []


def test_cleanup_refuses_while_a_run_is_alive(docker):
    port = free_block()
    docker.set(containers=left(port, "naoqi21", "tts"))
    with alive(port), pytest.raises(NaoqiSimError, match=f"port {port}.*Ctrl-C"):
        asyncio.run(stack.cleanup(port))
    with alive(port), pytest.raises(NaoqiSimError, match=f"port {port}.*Ctrl-C"):
        asyncio.run(stack.cleanup())  # the only sim found, alive: nothing to clean
    assert len(docker.read()["containers"]) == 2
    assert not any("down" in c for c in docker.calls)


def test_cleanup_without_a_port_removes_every_dead_sim_and_leaves_the_live_ones(
    docker, caplog
):
    dead, dead_too, live = free_block(), free_block(), free_block()
    docker.set(
        containers={
            **left(dead, "naoqi28", "tts"),
            **left(dead_too, "naoqi25", "tts", "tablet"),
            **left(live, "naoqi21", "tts"),
        }
    )
    with alive(live), caplog.at_level("INFO", logger="naoqi_sim"):
        removed = asyncio.run(stack.cleanup())

    assert sorted(removed) == sorted(
        [*left(dead, "naoqi28", "tts"), *left(dead_too, "naoqi25", "tts", "tablet")]
    )
    assert docker.read()["containers"] == left(live, "naoqi21", "tts")
    assert (
        f"the naoqi-sim on port {live} is still running: left as it is"
        in caplog.messages
    )


def test_the_sims_are_found_by_their_projects(docker):
    other = free_block()
    assert asyncio.run(stack.list_sims()) == []
    docker.set(
        containers={
            **left(9559, "naoqi28", "tts"),
            **left(other, "naoqi21"),
            # a project that is not a sim's: never listed, never cleaned
            "naoqi-sim-dev-tts": "running",
        }
    )
    assert asyncio.run(stack.list_sims()) == [9559, other]


def test_the_status_of_a_sim_on_another_port_is_read_on_that_port(docker, qi_reads):
    port = free_block()
    docker.set(containers={**left(port, "tts"), f"naoqi-sim-{port}-naoqi28": "healthy"})

    status = asyncio.run(stack.read_status(port))

    assert [c.name for c in status.containers] == [
        f"naoqi-sim-{port}-naoqi28",
        f"naoqi-sim-{port}-tts",
    ]
    assert status.ready and qi_reads == [f"tcp://127.0.0.1:{port}"]
    # the default sim's status knows nothing of it
    assert asyncio.run(stack.read_status()).containers == []


def test_a_port_is_traced_to_the_sim_whose_ports_hold_it(docker):
    port = free_block()
    docker.set(containers=left(port, "naoqi28"))
    assert [stack.sim_holding(port + i) for i in (0, 3, 4, 8)] == [port] * 4
    assert stack.sim_holding(port + 9) is None
    assert stack.sim_holding(port - 1) is None


def test_a_sim_on_another_port_is_its_own_project_on_its_own_ports():
    """specs/runtime/several-sims.md, "One field" and "What a sim owns"."""
    default = stack.compose_env(NaoqiSimConfig(naoqi=NaoqiSettings(version="2.1")))
    other = stack.compose_env(
        NaoqiSimConfig(naoqi=NaoqiSettings(version="2.1", port=9659))
    )
    keys = (
        "NAOQI_SIM_PROJECT",
        "NAOQI_SIM_PUBLIC_PORT",
        "NAOQI_SIM_AUDIO_OUTPUT_PORT",
        "NAOQI_SIM_HOST_LINK_PORT",
        "NAOQI_SIM_TABLET_PORT",
        "NAOQI_SIM_HOST_WEB_PORT",
        "NAOQI_SIM_HOST_DEVTOOLS_PORT",
        "NAOQI_SIM_BEHAVIOR_PORT",
    )
    assert [default[k] for k in keys] == [
        "naoqi-sim",
        "9559",
        "9562",
        "9563",
        "9565",
        "9566",
        "9567",
        "15000",
    ]
    # 2.1's behavior port is the default sim's only: elsewhere Docker picks one
    assert [other[k] for k in keys] == [
        "naoqi-sim-9659",
        "9659",
        "9662",
        "9663",
        "9665",
        "9666",
        "9667",
        "",
    ]


def test_a_sim_starts_and_stops_in_its_own_project(docker):
    config = NaoqiSimConfig(naoqi=NaoqiSettings(version="2.8", port=9659))
    stack.up(config)
    assert docker.read()["up_ports"]["NAOQI_SIM_PROJECT"] == "naoqi-sim-9659"
    stack.down(config)
    up, down = [c for c in docker.calls if " up " in c or c.endswith(" down")]
    assert " -p naoqi-sim-9659 " in up and " -p naoqi-sim-9659 " in down


def test_a_second_tablet_names_the_sim_whose_tablet_holds_the_link(docker):
    """One sim has a tablet at a time (specs/runtime/several-sims.md, "One tablet at a time")."""
    docker.set(
        tablet_link="naoqi-sim",
        up_fails="network naoqi-sim-9659_tablet: invalid pool request: Pool overlaps with "
        "other one on this address space",
    )
    second = NaoqiSimConfig(naoqi=NaoqiSettings(version="2.5", port=9659))
    with pytest.raises(BootError, match=r"the sim on port 9559's tablet.*--no-tablet"):
        stack.up(second)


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
    assert name(RobotSettings(name="robby")) == "robby"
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


def test_only_a_pepper_with_its_tablet_takes_the_tablets_link(docker):
    """A Pepper whose tablet is unplugged leaves 198.18.0.0/24 free for a sim that has one
    (specs/runtime/several-sims.md, "One tablet at a time")."""
    with_tablet = NaoqiSimConfig(naoqi=NaoqiSettings(version="2.5", port=9659))
    unplugged = NaoqiSimConfig.from_dict(
        {"naoqi": {"version": "2.5", "port": 9669}, "tablet": {"enabled": False}}
    )
    stack.up(with_tablet)
    stack.up(unplugged)
    stack.down(with_tablet)
    calls = [c for c in docker.calls if c.startswith("compose ")]
    tablet = [c for c in calls if "compose.tablet.yaml" in c]
    assert len(tablet) == 2 and all("-p naoqi-sim-9659 " in c for c in tablet)
    assert any("-p naoqi-sim-9669 " in c for c in calls)
    # the head is on the link only through that file
    base = (files.RECIPES / "compose.yaml").read_text()
    naoqi25 = base[base.index("  naoqi25:") : base.index("  tablet:\n    profiles")]
    lines = [line for line in naoqi25.splitlines() if not line.lstrip().startswith("#")]
    assert not any("198.18.0.1" in line for line in lines)
    override = (files.RECIPES / "compose.tablet.yaml").read_text()
    assert "naoqi25:" in override and "ipv4_address: 198.18.0.1" in override


def _compose_volume_names(env: dict[str, str]) -> dict[str, str]:
    """The package store volumes' names docker/compose.yaml gives under `env`, its
    ${VAR:-default} resolved as compose does."""
    compose = (files.RECIPES / "compose.yaml").read_text()
    names = re.findall(r"^  (packages-2\.\d):\n    name: (.+)$", compose, re.MULTILINE)

    def resolve(text: str) -> str:
        # innermost first, so a default that is itself ${...} resolves
        inner = re.compile(r"\$\{(\w+):-([^${}]*)\}")
        while inner.search(text):
            text = inner.sub(lambda m: env.get(m[1]) or m[2], text)
        return text

    return {volume: resolve(name) for volume, name in names}


@pytest.mark.parametrize(
    ("naoqi", "volume"),
    [
        ({"version": "2.8"}, "naoqi-sim_packages-2.8"),
        ({"version": "2.5", "port": 9659}, "naoqi-sim-9659_packages-2.5"),
        ({"version": "2.1", "packages_volume": "my-tests_2.1"}, "my-tests_2.1"),
        ({"version": "2.5", "port": 9659, "packages_volume": "other"}, "other"),
    ],
)
def test_the_robot_mounts_the_packages_volume_its_config_names(naoqi, volume):
    """specs/container/container.md, "Package store": the sim's own volume keeps the name it
    always had, so an upgrade keeps the packages installed; another is used as named."""
    config = NaoqiSimConfig.from_dict({"naoqi": naoqi})
    assert stack.packages_volume(config) == volume
    mounted = _compose_volume_names(stack.compose_env(config))
    assert mounted[f"packages-{config.naoqi.version}"] == volume
    # a compose call that names no volume (a status, a cleanup) resolves the sim's own
    env = stack.ports_env(config.ports)
    own = f"{stack.project(config)}_packages-{config.naoqi.version}"
    assert _compose_volume_names(env)[f"packages-{config.naoqi.version}"] == own


# An address no machine has (TEST-NET-1): Docker's bridge as a Mac or a Windows machine sees it,
# inside Docker's VM.
ELSEWHERE = "192.0.2.1"


def test_the_host_listens_on_loopback_alone_when_dockers_bridge_is_elsewhere(docker):
    """specs/host/devices.md, "Where the host listens": Docker Desktop and OrbStack deliver the
    containers' connections on 127.0.0.1, and their bridge is not an address of this machine."""
    docker.set(bridge_gateway=ELSEWHERE)
    assert stack.host_addresses() == ["127.0.0.1"]
    docker.set(bridge_gateway="")  # a Docker without the default bridge
    assert stack.host_addresses() == ["127.0.0.1"]


def test_the_host_listens_on_dockers_bridge_when_it_is_this_machines(docker):
    """A Docker Engine on Linux: `host-gateway` is the bridge, an address of the machine."""
    bridge = other_address()
    if bridge is None:
        pytest.skip("this machine has no address but 127.0.0.1")
    docker.set(bridge_gateway=f"{bridge} fd00::1")  # an IPv6 gateway is left out
    assert stack.host_addresses() == ["127.0.0.1", bridge]


def test_the_environment_names_the_addresses_in_place_of_dockers_bridge(
    docker, monkeypatch
):
    bridge = other_address()
    if bridge is None:
        pytest.skip("this machine has no address but 127.0.0.1")
    docker.set(bridge_gateway=ELSEWHERE)
    monkeypatch.setenv("NAOQI_SIM_HOST_LISTEN", f" {bridge} ,")
    assert stack.host_addresses() == ["127.0.0.1", bridge]
    assert not any(c.startswith("network inspect") for c in docker.calls)
    monkeypatch.setenv("NAOQI_SIM_HOST_LISTEN", "")  # loopback alone, Docker not asked
    assert stack.host_addresses() == ["127.0.0.1"]
    monkeypatch.setenv(
        "NAOQI_SIM_HOST_LISTEN", "0.0.0.0"
    )  # every interface, when asked
    assert stack.host_addresses() == ["0.0.0.0"]


@pytest.mark.parametrize("named", [ELSEWHERE, "docker0", "::1"])
def test_an_address_the_environment_names_must_be_this_machines(
    docker, monkeypatch, named
):
    monkeypatch.setenv("NAOQI_SIM_HOST_LISTEN", named)
    with pytest.raises(
        NaoqiSimError, match="NAOQI_SIM_HOST_LISTEN.*not an IPv4 address"
    ):
        stack.host_addresses()
