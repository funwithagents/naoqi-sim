"""The `NaoqiSim` object's lifecycle, against the fake `docker` (tests/fake_docker.py): what it
checks before starting anything, the order it starts things in, and that a failed start, a
cancelled one and `stop()` leave nothing running. The audio output is real, on a free port; the
image check and naoqi-viewer are replaced, each by a recorder."""

import asyncio
import dataclasses
import json
import logging
import re
import socket
import time
import urllib.request
import wave
from typing import ClassVar

import cv2
import numpy as np
import pytest
from ports import free_block, free_port, other_address
from test_audio_input import fake_sounddevice  # noqa: F401 (a fixture)

from naoqi_sim import docker_images, sim, stack, webcam
from naoqi_sim.audio_input import FakeAudioSource
from naoqi_sim.audio_output import DevicePlayer, MemorySink
from naoqi_sim.config import (
    DEFAULT_NAOQI_PORT,
    AudioInputSettings,
    AudioOutputSettings,
    CameraSettings,
    ControlsSettings,
    NaoqiSettings,
    NaoqiSimConfig,
    PerceptionSettings,
    SetupSettings,
    SpeechRecognitionSettings,
    VideoInputSettings,
    ViewerSettings,
)
from naoqi_sim.errors import (
    BootError,
    CameraNotFedError,
    DeviceUnavailableError,
    ImagesMissingError,
    MissingExtraError,
    NaoqiSimError,
    NotRunningError,
    PortInUseError,
)
from naoqi_sim.host_link import encode, read_message
from naoqi_sim.tablet import TabletClient, TabletError

HEADLESS = ViewerSettings(headless=True)
WINDOW = ViewerSettings(headless=False)


def sim_config(**blocks) -> NaoqiSimConfig:
    """A config on NAOqi 2.1, unless `blocks` names its own `naoqi`, on free ports of its own,
    never a running naoqi-sim's: its NAOqi port the first of a free block, which its other
    ports follow (specs/runtime/several-sims.md)."""
    naoqi = blocks.get("naoqi", NaoqiSettings(version="2.1"))
    if naoqi.port == DEFAULT_NAOQI_PORT:
        naoqi = dataclasses.replace(naoqi, port=free_block())
    blocks["naoqi"] = naoqi
    return NaoqiSimConfig(**blocks)


def container(config: NaoqiSimConfig, service: str) -> str:
    """A compose service's container in the config's sim's project."""
    return docker_images.container(service, stack.project(config))


RENDER = VideoInputSettings(
    top=CameraSettings(source="render"), bottom=CameraSettings(source="render")
)


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class Viewer:
    """Stands in for naoqi-viewer: records the config it was given and its lifecycle."""

    def __init__(self):
        self.events: list[str] = []
        self.config = None
        self.launch_fails = False
        self.touch = None  # the world's touch handler, as NaoqiSim set it
        self.screens: list[
            tuple
        ] = []  # the shapes of the pictures sent to the window's tablet

    def viewer_config(self, settings, url, robot):
        self.config = (settings, url, robot)
        return "viewer-config"

    def world(self, config, connect=None):
        viewer = self

        class World:
            def launch(self):
                viewer.events.append(f"launch {config}")
                if viewer.launch_fails:
                    raise RuntimeError("no display")

            def camera_frame(self, camera, width, height):
                return np.zeros((height, width, 3), np.uint8)

            def close(self):
                viewer.events.append("close")

            def set_touch(self, handler):
                viewer.touch = handler

            def set_screen(self, image):
                viewer.screens.append(image.shape)
                return True

            props = "the world's props"

        return World()


class Naoqi:
    """The qi session the video input opens: records each camera's first frame and the
    ALMemory writes into the viewer stand-in's event list, so their order against the viewer's
    lifecycle shows."""

    def __init__(self, events: list[str]):
        self.events = events
        self.cameras_fed: set[int] = set()

    def service(self, name):
        return self

    def putImage(self, camera, width, height, data):
        if camera not in self.cameras_fed:
            self.cameras_fed.add(camera)
            self.events.append(f"frame {camera} {width}x{height}")
        return True

    def insertData(self, key, value):
        self.events.append(f"{key} = {value}")

    def close(self):
        pass


class Tablet(TabletClient):
    """The tablet's client, its robot connected at once (or never, with `never`)."""

    waits: ClassVar[list[float]] = []
    never = False

    def frame(self, after=0, width=640, height=400, wait=2.0):
        if after == 0:
            return 1, np.zeros((height, width, 3), np.uint8)
        time.sleep(0.05)
        return None  # the screen still

    def wait_connected(self, timeout: float = 30.0) -> None:
        Tablet.waits.append(timeout)
        if Tablet.never:
            raise TabletError("the robot did not connect to its tablet")


@pytest.fixture
def env(docker, monkeypatch):
    """The fake Docker with the images in place, free ports, and a stand-in viewer."""
    checked: list[str] = []
    monkeypatch.setattr(docker_images, "check_images", checked.append)
    Tablet.waits, Tablet.never = [], False
    monkeypatch.setattr(sim, "TabletClient", Tablet)
    viewer = Viewer()
    monkeypatch.setattr(sim, "viewer_config", viewer.viewer_config)
    monkeypatch.setattr(sim, "SimWorld", viewer.world)
    naoqi = Naoqi(viewer.events)
    monkeypatch.setattr(stack, "connect", lambda url=stack.URL: naoqi)
    docker.checked = checked  # type: ignore[attr-defined]
    docker.viewer = viewer  # type: ignore[attr-defined]
    return docker


def compose_calls(docker) -> list[str]:
    """What compose was asked to do, its read-only listing of projects left out."""
    return [
        c
        for c in docker.calls
        if c.startswith("compose") and not c.startswith("compose ls")
    ]


def play(
    port: int, seconds: float = 0.2, rate: int = 8000, host: str = "127.0.0.1"
) -> None:
    header = {"cmd": "play", "rate": rate, "channels": 1, "format": "s16le"}
    with socket.create_connection((host, port)) as s:
        s.sendall(
            json.dumps(header).encode() + b"\n" + b"\x10\x00" * int(rate * seconds)
        )
        s.shutdown(socket.SHUT_WR)
        while s.recv(4096):
            pass


def test_start_runs_the_robot_and_stop_takes_it_down(env):
    sink = MemorySink()
    config = sim_config(
        setup=SetupSettings(
            available_languages=("English", "French"), language="French"
        ),
        viewer=HEADLESS,
    )
    naoqisim = sim.NaoqiSim(config, sink=sink)
    assert not naoqisim.running

    asyncio.run(naoqisim.start())
    try:
        assert naoqisim.running
        assert naoqisim.url == f"tcp://127.0.0.1:{config.naoqi.port}"
        assert env.checked == ["2.1"]
        [up] = [c for c in compose_calls(env) if " up " in c]
        assert "--profile 2.1" in up
        assert up.endswith("up -d --no-build tts perception asr naoqi21")
        # the language at boot first: the containers read it there
        assert env.read()["up_languages"] == "French,English"
        assert env.read()["up_perception_url"] == "http://perception:8080"
        assert env.read()["up_asr_url"] == "http://asr:8080"
        assert env.read()["containers"] == {
            container(config, s): "healthy"
            for s in ("naoqi21", "tts", "perception", "asr")
        }
        # The audio output is up: what the containers stream reaches the sink.
        play(config.ports.audio_output)
        assert sink.wait_for(lambda p: True).duration_s == pytest.approx(0.2)
        assert env.viewer.events == []  # headless, no render camera: no viewer
    finally:
        asyncio.run(naoqisim.stop())

    assert not naoqisim.running
    assert env.read()["containers"] == {}
    assert not listening(config.ports.audio_output)
    with pytest.raises(NotRunningError):
        naoqisim.url  # noqa: B018
    asyncio.run(naoqisim.stop())  # a no-op once stopped


def test_a_version_string_is_the_one_liner():
    assert sim.NaoqiSim("2.8").config == NaoqiSimConfig(
        naoqi=NaoqiSettings(version="2.8")
    )


def test_async_with_runs_the_version_and_stops_it(env):
    naoqisim = sim.NaoqiSim(
        sim_config(naoqi=NaoqiSettings(version="2.8"), viewer=HEADLESS),
        sink=MemorySink(),
    )

    async def run():
        async with naoqisim:
            assert naoqisim.running
        assert not naoqisim.running

    asyncio.run(run())
    assert any(
        c.endswith("up -d --no-build tts perception asr naoqi28")
        for c in compose_calls(env)
    )


def test_the_window_runs_the_viewer_and_stop_closes_it(env):
    config = sim_config(viewer=WINDOW)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    asyncio.run(naoqisim.stop())

    settings, url, robot = env.viewer.config
    # the viewer is given this sim's NAOqi, on its own port
    assert settings == WINDOW and robot == "nao"
    assert url == f"tcp://127.0.0.1:{config.naoqi.port}"
    assert env.viewer.events == ["launch viewer-config", "close"]


def test_a_pepper_on_2_5_gets_the_window_drawing_a_pepper(env):
    """The viewer draws the config's robot (viewer.md, "The robot drawn is the config's")."""
    naoqisim = sim.NaoqiSim(
        sim_config(
            naoqi=NaoqiSettings(version="2.5"), viewer=WINDOW, video_input=RENDER
        ),
        sink=MemorySink(),
    )
    asyncio.run(naoqisim.start())
    asyncio.run(naoqisim.stop())

    settings, _, robot = env.viewer.config
    assert settings == WINDOW and robot == "pepper"
    assert env.viewer.events[0] == "launch viewer-config"


def test_the_render_camera_runs_after_the_viewer_and_stops_before_it(env):
    config = sim_config(video_input=RENDER, viewer=HEADLESS)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    deadline = time.monotonic() + 2
    while "frame 1 640x480" not in env.viewer.events:
        assert time.monotonic() < deadline, env.viewer.events
        time.sleep(0.01)
    asyncio.run(naoqisim.stop())

    assert env.viewer.events == [
        "launch viewer-config",  # headless, but the render cameras need the viewer
        "NaoqiSim/Camera/Top/Source = render",
        "NaoqiSim/Camera/Bottom/Source = render",
        "NaoqiSim/Camera/Source = render",
        "frame 0 640x480",  # the top camera, then the bottom one
        "frame 1 640x480",
        "NaoqiSim/Camera/Top/Source = none",
        "NaoqiSim/Camera/Bottom/Source = none",
        "NaoqiSim/Camera/Source = none",
        "close",
    ]


def test_a_viewer_that_cannot_launch_never_starts_the_camera(env):
    env.viewer.launch_fails = True
    config = sim_config(video_input=RENDER, viewer=HEADLESS)
    with pytest.raises(RuntimeError, match="no display"):
        asyncio.run(sim.NaoqiSim(config, sink=MemorySink()).start())
    assert env.viewer.events == ["launch viewer-config", "close"]


class Camera:
    """A host webcam behind OpenCV's seam: counts the captures opened on it and released."""

    def __init__(self):
        self.opening = True
        self.opens = 0
        self.released = 0
        self.asked: list[tuple[int, float]] = []  # what was set on the captures

    def open(self, device):
        self.opens += 1
        camera = self

        class Capture:
            def isOpened(self):
                return camera.opening

            def set(self, prop, value):
                camera.asked.append((prop, value))
                return True

            def read(self):
                time.sleep(0.01)
                return True, np.zeros((720, 1280, 3), np.uint8)

            def getBackendName(self):
                return "FAKE"

            def release(self):
                camera.released += 1

        return Capture()


@pytest.fixture
def camera(monkeypatch):
    camera = Camera()
    monkeypatch.setattr(webcam, "open_capture", camera.open)
    return camera


def webcams(top: int | None = 0, bottom: int | None = None) -> VideoInputSettings:
    def block(device):
        if device is None:
            return CameraSettings()
        return CameraSettings(source="webcam", device=device)

    return VideoInputSettings(top=block(top), bottom=block(bottom))


def test_a_webcam_that_cannot_open_fails_before_anything_starts(env, camera):
    camera.opening = False
    config = sim_config(video_input=webcams(top=None, bottom=1), viewer=HEADLESS)
    with pytest.raises(
        DeviceUnavailableError,
        match=r"^video_input.bottom.source 'webcam': webcam 1 does not open",
    ):
        asyncio.run(sim.NaoqiSim(config, sink=MemorySink()).start())
    assert compose_calls(env) == []
    assert not listening(config.ports.audio_output)
    assert camera.released == camera.opens == 1


def test_a_webcam_feeds_a_headless_robot_without_the_viewer(env, camera):
    config = sim_config(video_input=webcams(top=0), viewer=HEADLESS)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    deadline = time.monotonic() + 5
    while "frame 0 640x480" not in env.viewer.events:
        assert time.monotonic() < deadline, env.viewer.events
        time.sleep(0.01)
    asyncio.run(naoqisim.stop())

    assert (
        env.viewer.events
        == [  # no launch: nothing is rendered and there is no window
            "NaoqiSim/Camera/Top/Source = webcam",
            "NaoqiSim/Camera/Bottom/Source = none",
            "NaoqiSim/Camera/Source = webcam",
            "frame 0 640x480",
            "NaoqiSim/Camera/Top/Source = none",
            "NaoqiSim/Camera/Bottom/Source = none",
            "NaoqiSim/Camera/Source = none",
        ]
    )
    # Opened by the check, then by the capture; both released by the end of stop().
    assert camera.opens == 2 and camera.released == 2


def test_two_cameras_on_one_webcam_share_its_capture(env, camera):
    config = sim_config(video_input=webcams(top=0, bottom=0), viewer=HEADLESS)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    deadline = time.monotonic() + 5
    while not {"frame 0 640x480", "frame 1 640x480"} <= set(env.viewer.events):
        assert time.monotonic() < deadline, env.viewer.events
        time.sleep(0.01)
    asyncio.run(naoqisim.stop())

    assert camera.opens == 2  # one check, one capture, for the two cameras
    assert camera.released == 2


def test_the_webcam_is_asked_for_the_configured_size_by_the_check_and_the_capture(
    env, camera
):
    config = sim_config(
        video_input=VideoInputSettings(
            top=CameraSettings(source="webcam", device=0, width=640, height=480)
        ),
        viewer=HEADLESS,
    )
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    deadline = time.monotonic() + 5
    while "frame 0 640x480" not in env.viewer.events:
        assert time.monotonic() < deadline, env.viewer.events
        time.sleep(0.01)
    asyncio.run(naoqisim.stop())

    size = [(cv2.CAP_PROP_FRAME_WIDTH, 640), (cv2.CAP_PROP_FRAME_HEIGHT, 480)]
    assert camera.asked == size * 2  # the check's capture, then the running one


def test_missing_images_fail_before_anything_starts(env, monkeypatch):
    def missing(version):
        raise ImagesMissingError("naoqi-sim/naoqi:2.1.4.13 is not built: run ...")

    monkeypatch.setattr(docker_images, "check_images", missing)
    with pytest.raises(ImagesMissingError):
        asyncio.run(sim.NaoqiSim(sim_config(viewer=HEADLESS)).start())
    assert compose_calls(env) == []


def test_a_missing_viewer_extra_fails_before_anything_starts(env, monkeypatch):
    def no_extra(settings, url, robot):
        raise MissingExtraError("install it with `pip install naoqi-sim[viewer]`")

    monkeypatch.setattr(sim, "viewer_config", no_extra)
    with pytest.raises(MissingExtraError, match=r"naoqi-sim\[viewer\]"):
        asyncio.run(sim.NaoqiSim(sim_config(viewer=WINDOW), sink=MemorySink()).start())
    assert compose_calls(env) == []


@pytest.mark.parametrize("which", ["naoqi", "audio_output", "host_link"])
def test_a_taken_port_fails_before_anything_starts(env, which):
    config = sim_config(viewer=HEADLESS, audio_input=AudioInputSettings(source="fake"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", getattr(config.ports, which)))
        s.listen()
        with pytest.raises(PortInUseError, match=str(getattr(config.ports, which))):
            asyncio.run(sim.NaoqiSim(config).start())
    assert compose_calls(env) == []


def test_a_port_another_sim_holds_names_that_sim(env):
    """specs/runtime/several-sims.md, "One field": what the user needs is the other sim's port."""
    other = sim_config(viewer=HEADLESS)
    holder = other.naoqi.port
    env.set(containers={container(other, "naoqi21"): "healthy"})
    # this sim's NAOqi port is the other's audio output
    config = sim_config(
        naoqi=NaoqiSettings(version="2.1", port=holder + 3), viewer=HEADLESS
    )
    with socket.socket() as s:
        s.bind(("127.0.0.1", holder + 3))
        s.listen()
        with pytest.raises(
            PortInUseError,
            match=rf"127\.0\.0\.1:{holder + 3} \(NAOqi\) is taken by the naoqi-sim on "
            rf"port {holder}: .*--port.*10 or more",
        ):
            asyncio.run(sim.NaoqiSim(config, sink=MemorySink()).start())
    assert compose_calls(env) == []


@pytest.mark.parametrize(
    ("version", "refused"), [("2.5", True), ("2.1", False), ("2.8", False)]
)
def test_a_taken_web_server_port_fails_a_naoqi_that_serves_pages(env, version, refused):
    """9566 is a Pepper's web server (specs/services/tablet.md): only 2.5 needs it free."""
    config = sim_config(naoqi=NaoqiSettings(version=version), viewer=HEADLESS)
    with socket.socket() as s:
        s.bind(("127.0.0.1", config.ports.web))
        s.listen()
        if refused:
            with pytest.raises(PortInUseError, match=str(config.ports.web)):
                asyncio.run(sim.NaoqiSim(config).start())
            assert compose_calls(env) == []
        else:
            naoqisim = sim.NaoqiSim(config, sink=MemorySink())
            asyncio.run(naoqisim.start())
            asyncio.run(naoqisim.stop())


def test_the_host_link_port_is_free_to_use_without_an_audio_input(env):
    config = sim_config(viewer=HEADLESS)
    with socket.socket() as s:
        s.bind(("127.0.0.1", config.ports.host_link))
        s.listen()
        naoqisim = sim.NaoqiSim(config, sink=MemorySink())
        asyncio.run(naoqisim.start())
        asyncio.run(naoqisim.stop())


def reached(address: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((address, port)) == 0


def test_the_audio_output_and_the_host_link_are_not_on_the_network(env):
    """specs/host/devices.md, "Where the host listens": neither port authenticates its peer, and
    the host link serves the microphone, so by default both answer on 127.0.0.1 alone."""
    outward = other_address()
    if outward is None:
        pytest.skip("this machine has no address but 127.0.0.1")
    env.set(bridge_gateway="192.0.2.1")  # Docker's bridge inside its VM, as on a Mac
    config = sim_config(viewer=HEADLESS, audio_input=AudioInputSettings(source="fake"))
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        for port in (config.ports.audio_output, config.ports.host_link):
            assert reached("127.0.0.1", port) and not reached(outward, port)
    finally:
        asyncio.run(naoqisim.stop())


def test_the_audio_output_and_the_host_link_listen_on_dockers_bridge_too(env, caplog):
    """A Docker Engine on Linux: the containers reach the host at the bridge's address."""
    bridge = other_address()
    if bridge is None:
        pytest.skip("this machine has no address but 127.0.0.1")
    env.set(bridge_gateway=bridge)
    config = sim_config(viewer=HEADLESS, audio_input=AudioInputSettings(source="fake"))
    sink = MemorySink()
    naoqisim = sim.NaoqiSim(config, sink=sink)
    with caplog.at_level(logging.INFO, logger="naoqi_sim"):
        asyncio.run(naoqisim.start())
    ports = (config.ports.audio_output, config.ports.host_link)
    try:
        assert all(reached(a, p) for a in ("127.0.0.1", bridge) for p in ports)
        assert f"the containers reach this machine at {bridge}" in caplog.text
        play(config.ports.audio_output, host=bridge)  # one audio output behind both
        assert len(sink.playbacks) == 1
    finally:
        asyncio.run(naoqisim.stop())
    assert not any(reached(a, p) for a in ("127.0.0.1", bridge) for p in ports)


def test_the_fake_audio_input_serves_the_link_from_boot_to_stop(env, monkeypatch):
    up = stack.up
    link_open_at_up: list[bool] = []

    def recording_up(config, *args):
        link_open_at_up.append(listening(config.ports.host_link))
        return up(config, *args)

    monkeypatch.setattr(stack, "up", recording_up)
    config = sim_config(
        viewer=HEADLESS,
        video_input=RENDER,
        audio_input=AudioInputSettings(source="fake", mono="silence"),
    )
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    with pytest.raises(NotRunningError):
        naoqisim.fake_audio  # noqa: B018
    asyncio.run(naoqisim.start())
    try:
        assert link_open_at_up == [True]  # open before the containers boot
        assert isinstance(naoqisim.fake_audio, FakeAudioSource)
        # ALAudioDevice's side of the link gets audio once it says what it needs.
        with socket.create_connection(("127.0.0.1", config.ports.host_link)) as s:
            s.sendall(encode({"type": "hello", "service": "ALAudioDevice"}))
            fmt = {"rate": 16000, "channel": "front", "deinterleaved": False}
            s.sendall(encode({"type": "need", "formats": [fmt], "energy": False}))
            header, payload = read_message(s.makefile("rb")) or ({}, b"")
            assert header["format"] == fmt and len(payload) == 2 * 1365
    finally:
        asyncio.run(naoqisim.stop())
    events = env.viewer.events
    keys = [e for e in events if e.startswith("NaoqiSim/")]
    assert keys == [
        "NaoqiSim/Camera/Top/Source = render",
        "NaoqiSim/Camera/Bottom/Source = render",
        "NaoqiSim/Camera/Source = render",
        "NaoqiSim/Audio/Source = fake",
        "NaoqiSim/Audio/Channels = silence",
        "NaoqiSim/Audio/Source = none",  # the audio input stops first
        "NaoqiSim/Audio/Channels = none",
        "NaoqiSim/Camera/Top/Source = none",
        "NaoqiSim/Camera/Bottom/Source = none",
        "NaoqiSim/Camera/Source = none",
    ]
    assert events[-1] == "close"
    assert not listening(config.ports.host_link)


def test_start_and_stop_log_each_step_as_it_comes(env, caplog):
    config = sim_config(
        viewer=HEADLESS,
        video_input=VideoInputSettings(top=CameraSettings(source="render")),
        audio_input=AudioInputSettings(source="fake", mono="silence"),
    )
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    with caplog.at_level(logging.INFO, logger="naoqi_sim"):
        asyncio.run(naoqisim.start())
        started = len(caplog.records)
        asyncio.run(naoqisim.stop())

    def said(records) -> list[str]:
        return [r.getMessage() for r in records if r.levelno == logging.INFO]

    assert said(caplog.records[:started]) == [
        "NAOqi 2.1 (sim): starting",
        "NAOqi 2.1 (sim): checking Docker, the images and the ports",
        "NAOqi 2.1 (sim): starting the audio output (MemorySink)",
        f"NAOqi 2.1 (sim): opening the host link on port {config.ports.host_link}",
        "NAOqi 2.1 (sim): starting the containers (tts, perception, asr, naoqi21)",
        "NAOqi 2.1 (sim): containers up, waiting for NAOqi to start (up to 240 s)",
        "NAOqi 2.1 (sim): NAOqi started",
        (
            "NAOqi 2.1 (sim): waiting for the speech engine to load the voices of "
            "English, French (a language's first use downloads its voice)"
        ),
        "NAOqi 2.1 (sim): speech engine ready",
        "NAOqi 2.1 (sim): waiting for the perception engine",
        "NAOqi 2.1 (sim): perception engine ready",
        (
            "NAOqi 2.1 (sim): waiting for the speech recognition engine to load the models "
            "of English, French (a language's first use downloads its model)"
        ),
        "NAOqi 2.1 (sim): speech recognition engine ready",
        "NAOqi 2.1 (sim): starting naoqi-viewer (headless)",
        "NAOqi 2.1 (sim): starting the video input (top from render)",
        "NAOqi 2.1 (sim): starting the audio input (fake source)",
        "NAOqi 2.1 (sim): starting the touch input",
    ]
    # Newest first, so the containers' `down` is seen coming.
    assert said(caplog.records[started:]) == [
        "NAOqi 2.1 (sim): stopping",
        "NAOqi 2.1 (sim): stopping the touch input",
        "NAOqi 2.1 (sim): stopping the audio input",
        "NAOqi 2.1 (sim): stopping the video input",
        "NAOqi 2.1 (sim): stopping the viewer",
        "NAOqi 2.1 (sim): stopping the containers",
        "NAOqi 2.1 (sim): stopping the host link",
        "NAOqi 2.1 (sim): stopping the audio output",
        "NAOqi 2.1 (sim): NAOqi stopped",
    ]


def test_without_the_perception_engine_its_container_is_neither_started_nor_awaited(
    env, caplog
):
    config = sim_config(viewer=HEADLESS, perception=PerceptionSettings(enabled=False))
    env.set(perception_health="exited")  # would fail the start if it were awaited
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    with caplog.at_level(logging.INFO, logger="naoqi_sim"):
        asyncio.run(naoqisim.start())
    try:
        [up] = [c for c in compose_calls(env) if " up " in c]
        assert up.endswith("up -d --no-build tts asr naoqi21")
        assert env.read()["up_perception_url"] == ""  # the modules reach no engine
        assert container(config, "perception") not in env.read()["containers"]
        assert (
            "NAOqi 2.1 (sim): starting the containers (tts, asr, naoqi21)"
            in caplog.messages
        )
        assert not any("perception engine" in m for m in caplog.messages)
    finally:
        asyncio.run(naoqisim.stop())


def test_a_perception_engine_that_dies_fails_the_start(env):
    env.set(perception_health="exited")
    naoqisim = sim.NaoqiSim(sim_config(viewer=HEADLESS), sink=MemorySink())
    with pytest.raises(BootError, match="perception engine did not start"):
        asyncio.run(naoqisim.start())
    assert not naoqisim.running
    assert env.read()["containers"] == {}


def test_without_the_speech_recognition_engine_its_container_is_neither_started_nor_awaited(
    env, caplog
):
    config = sim_config(
        viewer=HEADLESS, speech_recognition=SpeechRecognitionSettings(enabled=False)
    )
    env.set(asr_health="exited")  # would fail the start if it were awaited
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    with caplog.at_level(logging.INFO, logger="naoqi_sim"):
        asyncio.run(naoqisim.start())
    try:
        [up] = [c for c in compose_calls(env) if " up " in c]
        assert up.endswith("up -d --no-build tts perception naoqi21")
        assert env.read()["up_asr_url"] == ""  # ALSpeechRecognition reaches no engine
        assert container(config, "asr") not in env.read()["containers"]
        assert not any("speech recognition engine" in m for m in caplog.messages)
    finally:
        asyncio.run(naoqisim.stop())


def test_a_speech_recognition_engine_that_dies_fails_the_start(env):
    env.set(asr_health="exited")
    naoqisim = sim.NaoqiSim(sim_config(viewer=HEADLESS), sink=MemorySink())
    with pytest.raises(BootError, match="speech recognition engine did not start"):
        asyncio.run(naoqisim.start())
    assert not naoqisim.running
    assert env.read()["containers"] == {}


def test_fake_audio_needs_the_fake_source(env):
    naoqisim = sim.NaoqiSim(sim_config(viewer=HEADLESS), sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        with pytest.raises(NaoqiSimError, match="not 'fake'"):
            naoqisim.fake_audio  # noqa: B018
    finally:
        asyncio.run(naoqisim.stop())


def test_a_microphone_that_cannot_open_fails_before_anything_starts(env, monkeypatch):
    def no_mic():
        raise DeviceUnavailableError(
            "audio_input.source 'mic': no default input device"
        )

    monkeypatch.setattr(sim, "check_mic", no_mic)
    config = sim_config(viewer=HEADLESS, audio_input=AudioInputSettings(source="mic"))
    with pytest.raises(DeviceUnavailableError, match="no default input device"):
        asyncio.run(sim.NaoqiSim(config).start())
    assert compose_calls(env) == []
    assert not listening(config.ports.audio_output)


def test_a_failed_boot_stops_what_was_started(env):
    env.set(boot="exited")
    config = sim_config(viewer=HEADLESS)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())

    with pytest.raises(BootError, match="did not boot"):
        asyncio.run(naoqisim.start())
    assert not naoqisim.running
    assert env.read()["containers"] == {}  # compose down ran
    assert not listening(config.ports.audio_output)


def test_a_boot_slower_than_the_timeout_fails(env):
    env.set(boot="starting")
    config = sim_config(
        naoqi=NaoqiSettings(version="2.1", ready_timeout_s=0.1), viewer=HEADLESS
    )
    with pytest.raises(BootError, match="not healthy after"):
        asyncio.run(sim.NaoqiSim(config, sink=MemorySink()).start())
    assert env.read()["containers"] == {}


def test_a_viewer_that_cannot_launch_stops_everything(env):
    env.viewer.launch_fails = True
    config = sim_config(viewer=WINDOW)
    with pytest.raises(RuntimeError, match="no display"):
        asyncio.run(sim.NaoqiSim(config, sink=MemorySink()).start())
    assert env.viewer.events == ["launch viewer-config", "close"]
    assert env.read()["containers"] == {}
    assert not listening(config.ports.audio_output)


def test_a_cancelled_start_stops_what_was_started(env):
    # Never healthy: the start waits. `up` takes its time, as a real one does: the cancel comes
    # while it is in flight, and the teardown must not race it.
    env.set(boot="starting", up_s=0.5)
    config = sim_config(viewer=HEADLESS)

    async def run():
        naoqisim = sim.NaoqiSim(config, sink=MemorySink())
        task = asyncio.create_task(naoqisim.start())
        while not listening(config.ports.audio_output) or not any(
            " up " in c for c in compose_calls(env)
        ):
            await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return naoqisim

    naoqisim = asyncio.run(run())
    assert not naoqisim.running
    assert env.read()["containers"] == {}
    assert not listening(config.ports.audio_output)


def test_a_start_cancelled_again_and_again_still_waits_for_the_step_in_flight(env):
    # Ctrl-C pressed repeatedly: each cancels the start again, while `up` is in flight then
    # while the teardown runs. Neither is left halfway, so no container comes up after `down`.
    env.set(boot="starting", up_s=0.5)
    config = sim_config(viewer=HEADLESS)

    async def run():
        naoqisim = sim.NaoqiSim(config, sink=MemorySink())
        task = asyncio.create_task(naoqisim.start())
        while not any(" up " in c for c in compose_calls(env)):
            await asyncio.sleep(0.02)
        while not task.done():
            task.cancel()
            await asyncio.sleep(0.02)
        with pytest.raises(asyncio.CancelledError):
            await task
        return naoqisim

    naoqisim = asyncio.run(run())
    assert not naoqisim.running
    assert env.read()["containers"] == {}
    assert not listening(config.ports.audio_output)


def test_start_twice_is_an_error(env):
    async def run():
        async with sim.NaoqiSim(
            sim_config(viewer=HEADLESS), sink=MemorySink()
        ) as naoqisim:
            with pytest.raises(NaoqiSimError, match="already running"):
                await naoqisim.start()

    asyncio.run(run())


def test_stop_carries_on_through_a_failure_and_raises_it(env, monkeypatch, caplog):
    config = sim_config(viewer=HEADLESS)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())

    def down_fails(config):
        raise NaoqiSimError("docker compose down failed")

    monkeypatch.setattr(sim.stack, "down", down_fails)
    with (
        caplog.at_level(logging.INFO, logger="naoqi_sim"),
        pytest.raises(NaoqiSimError, match="down failed"),
    ):
        asyncio.run(naoqisim.stop())
    assert not naoqisim.running
    assert not listening(config.ports.audio_output)  # the audio output stopped anyway
    assert "NAOqi 2.1 (sim): NAOqi stopped" not in caplog.messages  # it may not have


def test_record_mode_writes_the_audio_to_a_wav_file(env, tmp_path):
    path = tmp_path / "played.wav"
    config = sim_config(
        audio_output=AudioOutputSettings(mode="record", record=path), viewer=HEADLESS
    )
    naoqisim = sim.NaoqiSim(config)
    asyncio.run(naoqisim.start())
    play(config.ports.audio_output, seconds=0.3)
    asyncio.run(naoqisim.stop())

    with wave.open(str(path)) as w:
        # The mix, as the robot's loudspeakers play it: 48 kHz stereo.
        assert (w.getframerate(), w.getnchannels()) == (48000, 2)
        frames = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2)
    # The 0.3 s sound whole. Its end reaching the mixer a tick late (a loaded machine) plays
    # its last frame in one more tick: a tick of silence at most, then the run ends.
    assert np.count_nonzero(frames.any(axis=1)) == 14400
    assert len(frames) in (14400, 14400 + 960)


def test_constructing_does_nothing(env):
    config = sim_config(viewer=HEADLESS)
    sim.NaoqiSim(config)
    time.sleep(0.05)
    assert env.calls == []
    assert not listening(config.ports.audio_output)


def test_props_are_the_worlds_while_running(env):
    naoqisim = sim.NaoqiSim(sim_config(viewer=WINDOW), sink=MemorySink())
    with pytest.raises(NotRunningError):
        naoqisim.props  # noqa: B018
    asyncio.run(naoqisim.start())
    try:
        assert naoqisim.props == "the world's props"
    finally:
        asyncio.run(naoqisim.stop())
    with pytest.raises(NotRunningError):
        naoqisim.props  # noqa: B018


def test_props_need_a_viewer(env):
    naoqisim = sim.NaoqiSim(sim_config(viewer=HEADLESS), sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        with pytest.raises(NaoqiSimError, match="runs no viewer"):
            naoqisim.props  # noqa: B018
    finally:
        asyncio.run(naoqisim.stop())


def test_the_touch_input_runs_with_the_robot_and_releases_at_stop(env):
    naoqisim = sim.NaoqiSim(sim_config(viewer=HEADLESS), sink=MemorySink())
    with pytest.raises(NotRunningError):
        naoqisim.touch  # noqa: B018
    assert naoqisim.controls_url is None  # the controls are off by default

    async def scenario() -> None:
        async with naoqisim:
            await naoqisim.touch.press("Head/Touch/Front")
            assert naoqisim.touch.pressed() == ["Head/Touch/Front"]
            with pytest.raises(CameraNotFedError):  # no camera gets frames
                await naoqisim.cover_camera("top")

    asyncio.run(scenario())
    key = "Device/SubDeviceList/Head/Touch/Front/Sensor/Value"
    writes = [e for e in env.viewer.events if e.startswith(key)]
    assert writes == [f"{key} = 1.0", f"{key} = 0.0"]  # released at stop


def test_the_controls_serve_while_running_and_cover_a_fed_camera(env):
    port = free_port()
    config = sim_config(
        viewer=HEADLESS,
        video_input=VideoInputSettings(top=CameraSettings(source="render")),
        controls=ControlsSettings(enabled=True, port=port),
    )
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())

    async def scenario() -> None:
        async with naoqisim:
            assert naoqisim.controls_url == f"http://127.0.0.1:{port}/"
            assert listening(port)
            await naoqisim.cover_camera("top")
            url = f"{naoqisim.controls_url}api/state"
            answer = await asyncio.to_thread(lambda: urllib.request.urlopen(url).read())
            state = json.loads(answer)
            assert state["cameras"]["top"] == {"covered": True, "fed": True}
            await naoqisim.uncover_camera("top")
            with pytest.raises(CameraNotFedError):
                await naoqisim.cover_camera("bottom")

    asyncio.run(scenario())
    assert not listening(port)


def test_a_taken_controls_port_fails_before_anything_starts(env):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        config = sim_config(
            viewer=HEADLESS, controls=ControlsSettings(enabled=True, port=port)
        )
        with pytest.raises(PortInUseError):
            asyncio.run(sim.NaoqiSim(config, sink=MemorySink()).start())
    assert compose_calls(env) == []


def test_the_loudspeakers_mute_from_python_shows_on_the_page_and_ends_with_the_run(env):
    port = free_port()
    player = DevicePlayer()  # opens no device until something plays
    config = sim_config(
        viewer=HEADLESS, controls=ControlsSettings(enabled=True, port=port)
    )
    naoqisim = sim.NaoqiSim(config, sink=player)

    async def scenario() -> None:
        async with naoqisim:
            await naoqisim.mute_output()
            assert player.muted
            url = f"{naoqisim.controls_url}api/state"
            answer = await asyncio.to_thread(lambda: urllib.request.urlopen(url).read())
            audio = json.loads(answer)["audio"]
            assert audio["output"] == {"mutable": True, "muted": True}
            assert audio["input"] == {"mutable": False, "muted": False}  # no microphone
            with pytest.raises(NaoqiSimError, match="not 'mic'"):
                await naoqisim.mute_input()

    asyncio.run(scenario())
    asyncio.run(naoqisim.start())  # the next run starts unmuted
    try:
        assert not player.muted
    finally:
        asyncio.run(naoqisim.stop())


def test_the_mutes_need_the_microphone_and_the_loudspeakers(env):
    naoqisim = sim.NaoqiSim(sim_config(viewer=HEADLESS), sink=MemorySink())
    with pytest.raises(NotRunningError):
        asyncio.run(naoqisim.mute_output())

    async def scenario() -> None:
        async with naoqisim:
            with pytest.raises(NaoqiSimError, match="MemorySink, not the loudspeakers"):
                await naoqisim.mute_output()
            with pytest.raises(NaoqiSimError, match="not 'mic'"):
                await naoqisim.mute_input(False)

    asyncio.run(scenario())


def test_the_microphone_mute_from_python_switches_the_device_off(
    env,
    monkeypatch,
    fake_sounddevice,  # noqa: F811
):
    streams, _ = fake_sounddevice
    monkeypatch.setattr(sim, "check_mic", lambda: None)
    config = sim_config(viewer=HEADLESS, audio_input=AudioInputSettings(source="mic"))
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())

    async def scenario() -> None:
        async with naoqisim:
            assert streams[0].calls == ["start"]  # live for the run
            await naoqisim.mute_input()
            assert streams[0].calls == ["start", "stop", "close"]
            await naoqisim.mute_input(False)
            assert len(streams) == 2 and streams[1].calls == ["start"]

    asyncio.run(scenario())
    assert streams[1].calls == ["start", "stop", "close"]


def test_the_output_device_buffer_comes_from_the_config():
    """`audio_output.latency`: the platform's own unless the config names one."""
    from naoqi_sim import audio_output
    from naoqi_sim.sim import _sink_for

    def player(**block) -> DevicePlayer:
        config = NaoqiSimConfig.from_dict(
            {"naoqi": {"version": "2.1"}, "audio_output": block}
        )
        sink = _sink_for(config)
        assert isinstance(sink, DevicePlayer)
        return sink

    assert player().latency == audio_output.DEVICE_LATENCY
    assert player(latency="high").latency == "high"
    assert player(latency=0.05).latency == 0.05


def test_the_windows_double_click_taps_a_sensor_while_the_touch_input_runs(env):
    naoqisim = sim.NaoqiSim(sim_config(viewer=WINDOW), sink=MemorySink())
    key = "Device/SubDeviceList/Head/Touch/Front/Sensor/Value"

    async def scenario() -> None:
        async with naoqisim:
            assert env.viewer.touch is not None
            env.viewer.touch("Head/Touch/Front")  # what SimWorld does with a TouchEvent
            assert naoqisim.touch.pressed() == ["Head/Touch/Front"]
            await asyncio.sleep(0.4)
            assert naoqisim.touch.pressed() == []

    asyncio.run(scenario())
    assert [e for e in env.viewer.events if e.startswith(key)] == [
        f"{key} = 1.0",
        f"{key} = 0.0",
    ]
    assert env.viewer.touch is None  # unset when the touch input stopped


# --- A Pepper's tablet (specs/services/tablet.md, "On the host") -------------------------------


def pepper(**tablet) -> NaoqiSimConfig:
    return NaoqiSimConfig.from_dict(
        {
            "naoqi": {"version": "2.5", "port": free_block()},
            "viewer": {"headless": True},
            "tablet": tablet,
        }
    )


def test_a_pepper_starts_with_its_tablet_once_the_robot_is_connected_to_it(env):
    config = pepper()
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        up = next(c for c in compose_calls(env) if " up " in c)
        assert " tablet naoqi25" in up and env.read()["up_tablet"] == "1"
        assert Tablet.waits == [config.naoqi.ready_timeout_s]
        assert naoqisim.tablet_url == f"http://127.0.0.1:{config.ports.tablet}/"
        assert naoqisim.tablet.url == naoqisim.tablet_url
    finally:
        asyncio.run(naoqisim.stop())
    with pytest.raises(NotRunningError):
        naoqisim.tablet  # noqa: B018


@pytest.mark.parametrize(
    ("config", "why"),
    [
        (sim_config(viewer=HEADLESS), "(nao)"),
        (pepper(enabled=False), "tablet.enabled is false"),
    ],
)
def test_a_robot_without_a_tablet_has_none(env, config, why):
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        assert naoqisim.tablet_url is None
        with pytest.raises(NaoqiSimError, match=re.escape(why)):
            naoqisim.tablet  # noqa: B018
        assert env.read()["up_tablet"] == "0" and Tablet.waits == []
    finally:
        asyncio.run(naoqisim.stop())


def test_a_shared_tablet_is_on_the_network_with_a_token_of_its_run(env, monkeypatch):
    """`tablet.share`: the viewer published on every address, with a token the container
    checks, its addresses (this machine's and the network's) carrying it, a new one each run."""
    monkeypatch.setattr(sim, "network_address", lambda: "192.168.1.20")
    config = pepper(share=True)
    tokens = []
    for _ in range(2):
        naoqisim = sim.NaoqiSim(config, sink=MemorySink())
        asyncio.run(naoqisim.start())
        try:
            state = env.read()
            token = state["up_tablet_token"]
            assert state["up_tablet_bind"] == "0.0.0.0" and len(token) >= 16
            port = config.ports.tablet
            assert naoqisim.tablet_url == f"http://127.0.0.1:{port}/?token={token}"
            assert naoqisim.tablet_network_url == (
                f"http://192.168.1.20:{port}/?token={token}"
            )
            assert naoqisim.tablet.token == token  # sim.tablet's requests carry it
            tokens.append(token)
        finally:
            asyncio.run(naoqisim.stop())
    assert tokens[0] != tokens[1]
    naoqisim = sim.NaoqiSim(pepper(), sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        assert naoqisim.tablet_network_url is None
        state = env.read()
        assert (state["up_tablet_bind"], state["up_tablet_token"]) == ("127.0.0.1", "")
    finally:
        asyncio.run(naoqisim.stop())


def test_a_peppers_controls_link_to_its_tablet(env):
    config = dataclasses.replace(
        pepper(), controls=ControlsSettings(enabled=True, port=free_port())
    )
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        assert naoqisim.controls_url is not None
        with urllib.request.urlopen(naoqisim.controls_url + "api/state") as r:
            assert json.load(r)["tablet"] == {"url": naoqisim.tablet_url}
    finally:
        asyncio.run(naoqisim.stop())


def test_a_peppers_tablet_is_on_the_robot_in_the_window(env):
    """In a window, the tablet's screen is sent to the robot drawn there (tablet.md, "In the
    sim window"), at the window's texture size; a headless viewer gets none."""
    config = dataclasses.replace(pepper(), viewer=WINDOW)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        end = time.monotonic() + 5
        while env.viewer.screens != [(400, 640, 3)]:
            assert time.monotonic() < end, env.viewer.screens
            time.sleep(0.02)
    finally:
        asyncio.run(naoqisim.stop())
    env.viewer.screens.clear()
    headless = sim.NaoqiSim(pepper(), sink=MemorySink())
    asyncio.run(headless.start())
    asyncio.run(headless.stop())
    assert env.viewer.screens == []


def test_a_tablet_kept_out_of_the_window_sends_it_nothing(env):
    """`tablet.window: false`: the window and the tablet both run, the robot's tablet left blank."""
    config = dataclasses.replace(pepper(window=False), viewer=WINDOW)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    try:
        assert naoqisim.tablet_url is not None
        assert "launch" in " ".join(env.viewer.events)  # the window is up
        time.sleep(
            1.0
        )  # a tablet in the window sends its first picture well within this
        assert env.viewer.screens == []
    finally:
        asyncio.run(naoqisim.stop())


def test_a_taken_tablet_port_fails_before_anything_starts(env):
    config = pepper()
    with socket.socket() as s:
        s.bind(("127.0.0.1", config.ports.tablet))
        s.listen()
        with pytest.raises(PortInUseError, match=str(config.ports.tablet)):
            asyncio.run(sim.NaoqiSim(config).start())
    assert compose_calls(env) == []


def test_the_tablet_opens_in_the_browser_when_the_config_asks(env, monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(sim.webbrowser, "open", opened.append)
    config = pepper(open=True)
    naoqisim = sim.NaoqiSim(config, sink=MemorySink())
    asyncio.run(naoqisim.start())
    asyncio.run(naoqisim.stop())
    assert opened == [f"http://127.0.0.1:{config.ports.tablet}/"]


def test_a_tablet_the_robot_never_connects_to_fails_the_start(env):
    Tablet.never = True
    with pytest.raises(TabletError, match="did not connect"):
        asyncio.run(sim.NaoqiSim(pepper(), sink=MemorySink()).start())
    assert any(c.endswith(" down") for c in compose_calls(env))  # nothing left running
    assert env.read()["containers"] == {}
