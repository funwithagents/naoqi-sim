"""The containers of a running naoqi-sim, and what other terminals read from them (specs/runtime/api.md).

`up`/`down`/`wait_ready` are the container steps of `NaoqiSim.start()` and `stop()`.
`list_sims`, `read_status` and `cleanup` serve `naoqi-sim status` and `naoqi-sim cleanup`, run
from any terminal: they read Docker and the `NaoqiSim` service, so they need no `NaoqiSim` object.
Each sim is a compose project of its own, named from its NAOqi port
(specs/runtime/several-sims.md): `naoqi-sim` on 9559, `naoqi-sim-<port>` otherwise.
"""

import asyncio
import ipaddress
import json
import logging
import os
import socket
import subprocess
import threading
from dataclasses import dataclass

from naoqi_sim import docker_images, files
from naoqi_sim.config import DEFAULT_NAOQI_PORT, NaoqiSimConfig, Ports
from naoqi_sim.docker_images import COMPOSE, IMAGES, port_of, run
from naoqi_sim.errors import BootError, NaoqiSimError

log = logging.getLogger(__name__)


def naoqi_url(port: int = DEFAULT_NAOQI_PORT) -> str:
    """Where the sim whose NAOqi answers on `port` is, for any qi client."""
    return f"tcp://127.0.0.1:{port}"


URL = naoqi_url()  # the default sim's
# A Pepper's web server, the robot's port 80 (specs/services/tablet.md): on the NAOqi versions
# whose container serves one
WEB_SERVER_VERSIONS = frozenset({"2.5"})
# naoqi-bin's port Choregraphe 2.1 plays behaviors through, published on the default sim only
# (specs/runtime/several-sims.md, open question 1)
BEHAVIOR_PORT = 15000
# The addresses the host's own servers listen on beside 127.0.0.1, comma-separated, in place of
# Docker's bridge (specs/host/devices.md, "Where the host listens")
HOST_LISTEN_ENV = "NAOQI_SIM_HOST_LISTEN"
LOOPBACK = "127.0.0.1"


def _is_local(address: str) -> bool:
    """`address` is one of this machine's own: a socket binds to it."""
    try:
        with socket.socket() as s:
            s.bind((address, 0))
    except OSError:
        return False
    return True


def _bridge_gateways() -> list[str]:
    """The gateways of Docker's default bridge, which the containers' `host-gateway` names on a
    Docker Engine running on this machine; none when Docker has no such network."""
    res = run(
        "docker",
        "network",
        "inspect",
        "bridge",
        "--format",
        "{{range .IPAM.Config}}{{.Gateway}} {{end}}",
    )
    return res.stdout.split() if res.returncode == 0 else []


def host_addresses() -> list[str]:
    """The addresses the audio output and the host link listen on: 127.0.0.1, where Docker
    Desktop and OrbStack deliver the containers' `host.docker.internal`, and Docker's bridge
    when it is an address of this machine (a Docker Engine on Linux), or the addresses
    `NAOQI_SIM_HOST_LISTEN` names in its place. Never every interface unless that names it."""
    named = os.environ.get(HOST_LISTEN_ENV)
    if named is None:
        extra = [a for a in _bridge_gateways() if _is_ipv4(a) and _is_local(a)]
    else:
        extra = [a.strip() for a in named.split(",") if a.strip()]
        for address in extra:
            if not _is_ipv4(address) or not _is_local(address):
                raise NaoqiSimError(
                    f"{HOST_LISTEN_ENV}: {address!r} is not an IPv4 address of this machine"
                )
    if "0.0.0.0" in extra:
        return ["0.0.0.0"]  # holds 127.0.0.1 and the others
    return list(dict.fromkeys([LOOPBACK, *extra]))


def _is_ipv4(address: str) -> bool:
    try:
        ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class NaoqiSimStatus:
    """What the `NaoqiSim` service inside NAOqi reports (specs/container/status-service.md)."""

    version: str
    naoqi_version: str
    ready: bool
    camera_source: str
    audio_source: str
    # "engine" when the perception engine serves the modules, "none" when they find nobody
    perception_source: str = "none"
    # "engine" when the speech recognition engine serves ALSpeechRecognition, "none" otherwise
    speech_recognition_source: str = "none"


@dataclass(frozen=True)
class ContainerState:
    name: str
    service: str
    state: str  # running, exited, ...
    health: str  # healthy, starting, unhealthy, or "" without a healthcheck


@dataclass(frozen=True)
class StackStatus:
    """Whatever naoqi-sim runs on this machine: its containers, and its `NaoqiSim` service once
    the NAOqi container is healthy."""

    containers: list[ContainerState]
    naoqi: NaoqiSimStatus | None

    @property
    def ready(self) -> bool:
        return self.naoqi is not None and self.naoqi.ready


# --- The container steps of NaoqiSim.start() and stop() -------------------------------


def services(config: NaoqiSimConfig) -> list[str]:
    """The compose services a config runs: the engines, then the version's NAOqi service."""
    engines = ["tts"]
    if config.perception.enabled:
        engines.append("perception")
    if config.speech_recognition.enabled:
        engines.append("asr")
    if config.tablet.enabled:
        engines.append("tablet")
    return [*engines, IMAGES[config.naoqi.version].service]


def languages(config: NaoqiSimConfig) -> list[str]:
    """The robot's available languages, its language at boot first."""
    setup = config.setup
    return [setup.language] + [
        name for name in setup.available_languages if name != setup.language
    ]


def engagement_zones(config: NaoqiSimConfig) -> str:
    """The engagement zones the entrypoint sets, as `first,second,angle`; empty with a NAO's."""
    zones = config.setup.engagement_zones
    if zones.is_default:
        return ""
    values = (
        zones.first_limit_distance,
        zones.second_limit_distance,
        zones.limit_angle,
    )
    return ",".join(repr(float(v)) for v in values)


# A Pepper's link between its head and its tablet, the robot's addresses (docker/compose.yaml)
TABLET_SUBNET = "198.18.0.0/24"


def project(config: NaoqiSimConfig) -> str:
    """The sim's compose project (specs/runtime/several-sims.md, "What a sim owns")."""
    return docker_images.project(config.naoqi.port)


def packages_volume(config: NaoqiSimConfig) -> str:
    """The Docker volume holding the robot's installed packages: `naoqi.packages_volume`, or the
    sim's own (`naoqi-sim_packages-2.8`, `naoqi-sim-9659_packages-2.8`)
    (specs/container/container.md, "Package store")."""
    return (
        config.naoqi.packages_volume
        or f"{project(config)}_packages-{config.naoqi.version}"
    )


def ports_env(ports: Ports) -> dict[str, str]:
    """The sim's project and ports, which docker/compose.yaml publishes and hands the containers;
    every compose call on the sim's project gets them, so that its container names resolve."""
    return {
        **files.compose_env(),
        "NAOQI_SIM_PROJECT": docker_images.project(ports.naoqi),
        "NAOQI_SIM_PUBLIC_PORT": str(ports.naoqi),
        "NAOQI_SIM_AUDIO_OUTPUT_PORT": str(ports.audio_output),
        "NAOQI_SIM_HOST_LINK_PORT": str(ports.host_link),
        "NAOQI_SIM_HOST_WEB_PORT": str(ports.web),
        "NAOQI_SIM_HOST_DEVTOOLS_PORT": str(ports.devtools),
        # Empty on any other sim: Docker picks a port, so two 2.1 sims never collide on it.
        "NAOQI_SIM_BEHAVIOR_PORT": str(BEHAVIOR_PORT)
        if ports.naoqi == DEFAULT_NAOQI_PORT
        else "",
    }


def compose_env(config: NaoqiSimConfig, tablet_token: str = "") -> dict[str, str]:
    """The environment every compose call of a run gets, from the config: its project and
    ports, the installed languages, which robot it is, its state at boot and engagement zones,
    and the perception and speech recognition engines' URLs, each empty when its engine is off
    so the NAOqi modules reach none (compose keeps an empty value as is); with a shared tablet
    viewer, its run's token."""
    return {
        **ports_env(config.ports),
        # The volume of the robot's installed packages, which the NAOqi container mounts
        "NAOQI_SIM_PACKAGES_VOLUME": packages_volume(config),
        # The robot's language packs, its language at boot first (the containers read it there)
        "NAOQI_SIM_LANGUAGES": ",".join(languages(config)),
        # The robot's state when the sim is ready, which the NAOqi entrypoint brings it to.
        "NAOQI_SIM_ROBOT_POSTURE": config.setup.posture,
        "NAOQI_SIM_ROBOT_STIFFNESS": "on" if config.setup.stiffness_on else "off",
        "NAOQI_SIM_ROBOT_LIFE": "on" if config.setup.life_on else "off",
        # ALEngagementZones' settings, which the entrypoint sets before that state; empty with a
        # NAO's defaults, so nothing is called.
        "NAOQI_SIM_ENGAGEMENT_ZONES": engagement_zones(config),
        # Which robot the NAOqi runs: the entrypoint picks the suite's model file from them.
        "NAOQI_SIM_ROBOT_TYPE": config.robot.type or "",
        "NAOQI_SIM_ROBOT_VERSION": config.robot.version or "",
        # Its colour, which the status module publishes as a NAO does (RobotConfig/Body/Color).
        "NAOQI_SIM_ROBOT_COLOR": config.robot.color or "",
        # The robot's name: the NAOqi container's hostname, where the dialog reads it.
        "NAOQI_SIM_ROBOT_NAME": config.robot.name,
        "NAOQI_SIM_PERCEPTION_URL": docker_images.PERCEPTION_URL
        if config.perception.enabled
        else "",
        "NAOQI_SIM_ASR_URL": docker_images.ASR_URL
        if config.speech_recognition.enabled
        else "",
        # A Pepper's tablet: ALTabletService in NAOqi, and the viewer's port on the host.
        "NAOQI_SIM_TABLET": "1" if config.tablet.enabled else "0",
        "NAOQI_SIM_TABLET_PORT": str(config.ports.tablet),
        # Shared on the network (tablet.share): published on every address, with a token.
        "NAOQI_SIM_TABLET_BIND": "0.0.0.0" if config.tablet.share else "127.0.0.1",
        "NAOQI_SIM_TABLET_TOKEN": tablet_token if config.tablet.share else "",
    }


def up(config: NaoqiSimConfig, tablet_token: str = "") -> None:
    """Start the engines the config runs and the version's NAOqi service from the verified
    images."""
    images = IMAGES[config.naoqi.version]
    res = run(
        *images.compose(project(config), tablet=bool(config.tablet.enabled)),
        "up",
        "-d",
        "--no-build",
        *services(config),
        timeout=300,
        env=compose_env(config, tablet_token),
    )
    if res.returncode != 0:
        if config.tablet.enabled and "overlaps" in res.stderr:
            holder = _tablet_link_holder()
            if holder is not None:
                raise BootError(
                    f"a Pepper's tablet needs the network {TABLET_SUBNET}, its robot's "
                    f"addresses, and the sim on port {holder}'s tablet holds it: one sim has "
                    "a tablet at a time. Run this Pepper with its tablet unplugged "
                    "(`--no-tablet`), or stop that sim first"
                )
            raise BootError(
                f"a Pepper's tablet needs the network {TABLET_SUBNET}, its robot's addresses, "
                "and another Docker network already takes them: remove that network "
                "(`docker network ls`, `docker network inspect <name>`), or run the Pepper "
                f"with its tablet unplugged (`--no-tablet`):\n{res.stderr[-1000:]}"
            )
        raise BootError(
            f"docker compose up failed for NAOqi {images.version}:\n{res.stderr[-3000:]}"
        )


def wait_ready(config: NaoqiSimConfig, abort: threading.Event | None = None) -> None:
    """Until NAOqi is healthy, then until the speech engine is, then until the perception and
    speech recognition engines are when the config runs them: they boot in parallel, and the
    speech engine's first use of a language downloads its voice, which NAOqi's boot usually
    hides, as the recognition engine's first use of a language downloads its model."""
    images = IMAGES[config.naoqi.version]
    timeout = config.naoqi.ready_timeout_s
    name = project(config)
    docker_images.wait_healthy(images, timeout=timeout, abort=abort, project=name)
    docker_images.wait_tts(
        images, languages(config), timeout=timeout, abort=abort, project=name
    )
    if config.perception.enabled:
        docker_images.wait_perception(
            images, timeout=timeout, abort=abort, project=name
        )
    if config.speech_recognition.enabled:
        docker_images.wait_asr(
            images, languages(config), timeout=timeout, abort=abort, project=name
        )
    if config.tablet.enabled:
        docker_images.wait_tablet(images, timeout=timeout, abort=abort, project=name)


def down(config: NaoqiSimConfig) -> None:
    """`docker compose down` on the sim's project: removes its containers and networks, keeps
    the volumes (its package store, the shared language packs)."""
    version = config.naoqi.version
    res = run(
        *IMAGES[version].compose(project(config), tablet=bool(config.tablet.enabled)),
        "down",
        timeout=300,
        env=ports_env(config.ports),
    )
    if res.returncode != 0:
        raise NaoqiSimError(
            f"docker compose down failed for NAOqi {version}:\n{res.stderr[-3000:]}"
        )


def _tablet_link_holder() -> int | None:
    """The NAOqi port of the sim whose tablet holds the tablet link's network, if one does."""
    res = run(
        "docker",
        "network",
        "ls",
        "--filter",
        "label=com.docker.compose.network=tablet",
        "--format",
        '{{.Label "com.docker.compose.project"}}',
    )
    if res.returncode != 0:
        return None
    for name in res.stdout.split():
        port = port_of(name)
        if port is not None:
            return port
    return None


# --- Without a NaoqiSim object --------------------------------------------------------


def _sims() -> list[int]:
    """The NAOqi ports of the compose projects of sims, running or left behind."""
    res = run("docker", "compose", "ls", "-a", "--format", "json")
    if res.returncode != 0:
        raise NaoqiSimError(f"docker compose ls failed:\n{res.stderr[-3000:]}")
    text = res.stdout.strip()
    rows = json.loads(text) if text else []
    found = {port_of(r.get("Name", "")) for r in rows}
    return sorted(p for p in found if p is not None)


async def list_sims() -> list[int]:
    """The NAOqi ports of the sims on this machine, running or left behind, in order."""

    def find() -> list[int]:
        docker_images.require_docker()
        return _sims()

    return await asyncio.to_thread(find)


def sim_holding(port: int) -> int | None:
    """The NAOqi port of the sim one of whose ports is `port`, if a sim's project is there."""
    try:
        sims = _sims()
    except NaoqiSimError:
        return None
    for naoqi in sims:
        if port in Ports.following(naoqi).names():
            return naoqi
    return None


def _containers(port: int = DEFAULT_NAOQI_PORT) -> list[ContainerState]:
    res = run(
        "docker",
        "compose",
        "-p",
        docker_images.project(port),
        "ps",
        "-a",
        "--format",
        "json",
    )
    if res.returncode != 0:
        raise NaoqiSimError(f"docker compose ps failed:\n{res.stderr[-3000:]}")
    # One JSON object per line (Compose 2.21+), or one array (older releases).
    text = res.stdout.strip()
    rows = (
        json.loads(text)
        if text.startswith("[")
        else [json.loads(line) for line in text.splitlines() if line.strip()]
    )
    return sorted(
        (
            ContainerState(
                r.get("Name", ""),
                r.get("Service", ""),
                r.get("State", ""),
                r.get("Health", ""),
            )
            for r in rows
        ),
        key=lambda c: c.name,
    )


def connect(url: str = URL):
    """A qi session to the robot, in one attempt (libqi 3.1.8 fixed the failed connects that
    3.1.6 needed retries for)."""
    import qi

    session = qi.Session()
    try:
        session.connect(url)
    except RuntimeError as e:
        session.close()
        raise NaoqiSimError(f"could not connect to {url}: {e}") from None
    return session


def read_naoqisim_status(url: str = URL) -> NaoqiSimStatus:
    """Read the `NaoqiSim` service and its ALMemory keys over qi."""
    session = connect(url)
    try:
        naoqisim = session.service("NaoqiSim")
        memory = session.service("ALMemory")
        try:
            perception_source = memory.getData("NaoqiSim/Perception/Source")
        except RuntimeError:  # an image built before the perception modules
            perception_source = "none"
        try:
            speech_recognition_source = memory.getData(
                "NaoqiSim/SpeechRecognition/Source"
            )
        except RuntimeError:  # an image built before the speech recognition module
            speech_recognition_source = "none"
        return NaoqiSimStatus(
            version=naoqisim.getVersion(),
            naoqi_version=naoqisim.getNaoqiVersion(),
            ready=bool(naoqisim.isReady()),
            camera_source=memory.getData("NaoqiSim/Camera/Source"),
            audio_source=memory.getData("NaoqiSim/Audio/Source"),
            perception_source=str(perception_source),
            speech_recognition_source=str(speech_recognition_source),
        )
    finally:
        session.close()


def _read_status(port: int) -> StackStatus:
    docker_images.require_docker()
    containers = _containers(port)
    naoqi_healthy = any(
        c.service in {i.service for i in IMAGES.values()}
        and c.state == "running"
        and c.health == "healthy"
        for c in containers
    )
    return StackStatus(
        containers, read_naoqisim_status(naoqi_url(port)) if naoqi_healthy else None
    )


async def read_status(port: int = DEFAULT_NAOQI_PORT) -> StackStatus:
    """The state of the sim whose NAOqi answers on `port`, the default sim's by default."""
    return await asyncio.to_thread(_read_status, port)


def alive(port: int) -> bool:
    """The sim on that NAOqi port still runs: its audio output, in its `NaoqiSim`'s process,
    holds its port."""
    return docker_images.taken(Ports.following(port).audio_output)


def _still_running(port: int) -> NaoqiSimError:
    return NaoqiSimError(
        f"the naoqi-sim on port {port} is still running (its audio output holds port "
        f"{Ports.following(port).audio_output}): press Ctrl-C in its terminal to stop it"
    )


def _down(port: int) -> list[str]:
    names = [c.name for c in _containers(port)]
    res = run(
        "docker",
        "compose",
        "-f",
        str(COMPOSE),
        "-p",
        docker_images.project(port),
        "--profile",
        "*",
        "down",
        timeout=300,
        env=ports_env(Ports.following(port)),
    )
    if res.returncode != 0:
        raise NaoqiSimError(f"docker compose down failed:\n{res.stderr[-3000:]}")
    return names


def _cleanup(port: int | None) -> list[str]:
    docker_images.require_docker()
    if port is not None:
        if alive(port):
            raise _still_running(port)
        return _down(port)
    sims = _sims()
    dead = [p for p in sims if not alive(p)]
    if sims and not dead:
        # Nothing left behind, and a sim running: say so, as for the one sim of old.
        raise (
            _still_running(sims[0])
            if len(sims) == 1
            else NaoqiSimError(
                "the naoqi-sims on ports "
                + ", ".join(map(str, sims))
                + " are still running: press Ctrl-C in their terminals to stop them"
            )
        )
    for p in sims:
        if p not in dead:
            log.info("the naoqi-sim on port %d is still running: left as it is", p)
    return [name for p in dead for name in _down(p)]


async def cleanup(port: int | None = None) -> list[str]:
    """Remove what sims that died without stopping left behind, the one on `port` or every
    one; returns the containers removed. Refuses a sim that still runs."""
    return await asyncio.to_thread(_cleanup, port)


def show_logs(
    follow: bool = False, tail: int | None = None, port: int = DEFAULT_NAOQI_PORT
) -> int:
    """`docker compose logs` on a sim's project, straight to the terminal."""
    docker_images.require_docker()
    args = ["docker", "compose", "-p", docker_images.project(port), "logs"]
    if follow:
        args.append("--follow")
    if tail is not None:
        args += ["--tail", str(tail)]
    try:
        return subprocess.run(docker_images.resolve(args), check=False).returncode
    except KeyboardInterrupt:
        return 0
