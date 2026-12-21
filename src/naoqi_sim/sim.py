"""`NaoqiSim`: the one object that runs a simulated NAO on the host (specs/runtime/api.md).

Built from a `NaoqiSimConfig`, its `start()` checks the machine, starts the audio output and the host
link, the containers, the simulated world, the video, audio and touch inputs and the controls, and
returns once the robot is ready; `stop()` takes them all down. Every step that starts something registers how to undo it, so a failed start, a
cancelled one and `stop()` share one teardown, run in reverse.
"""

import asyncio
import logging
import secrets
import sys
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

from naoqi_sim import docker_images, stack
from naoqi_sim.audio_input import AudioInput, FakeAudioSource, MicSource, check_mic
from naoqi_sim.audio_output import (
    AudioOutput,
    AudioSink,
    DevicePlayer,
    NullSink,
    Server,
    WavSink,
)
from naoqi_sim.config import SIM_SPACING, NaoqiSettings, NaoqiSimConfig, NaoqiVersion
from naoqi_sim.controls import Controls, Robot, stop_activity_gesture
from naoqi_sim.errors import (
    CameraNotFedError,
    NaoqiSimError,
    NotRunningError,
    PortInUseError,
)
from naoqi_sim.host_link import HostLink
from naoqi_sim.stack import WEB_SERVER_VERSIONS, NaoqiSimStatus
from naoqi_sim.tablet import TabletClient, network_address
from naoqi_sim.touch_input import Touch, TouchInput, WindowTouch
from naoqi_sim.video_input import FrameSource, RenderSource, VideoInput
from naoqi_sim.viewer import (
    SimProps,
    SimWorld,
    TabletInWindow,
    needs_viewer,
    viewer_config,
)
from naoqi_sim.webcam import Webcam, check_webcam

log = logging.getLogger(__name__)


def _sink_for(config: NaoqiSimConfig) -> AudioSink:
    settings = config.audio_output
    if settings.mode == "record":
        assert settings.record is not None  # checked by the config
        return WavSink(settings.record)
    if settings.mode == "silent":
        return NullSink()
    return DevicePlayer(
        latency=None if settings.latency == "auto" else settings.latency
    )


async def _to_its_end[T](
    fn: Callable[..., T], *args: Any, on_cancel: Callable[[], None] | None = None
) -> T:
    """`fn(*args)` on a thread, awaited to its end however many times the caller is cancelled
    meanwhile (each Ctrl-C of `naoqi-sim run` cancels the start again): `on_cancel` is called
    at the first, and the cancel is raised once `fn` has returned."""
    future = asyncio.ensure_future(asyncio.to_thread(fn, *args))
    cancelled: asyncio.CancelledError | None = None
    while not future.done():
        try:
            await asyncio.wait([future])
        except asyncio.CancelledError as e:
            if cancelled is None and on_cancel is not None:
                on_cancel()
            cancelled = cancelled or e
    if cancelled is not None:
        raise cancelled
    return future.result()


class NaoqiSim:
    """A simulated NAO: `await start()`, connect any qi client to `url`, `await stop()`."""

    def __init__(
        self,
        config: NaoqiSimConfig | NaoqiVersion,
        *,
        sink: AudioSink | None = None,
    ):
        if isinstance(config, str):
            config = NaoqiSimConfig(naoqi=NaoqiSettings(version=config))
        self._config = config
        self._ports = config.ports
        self._url = stack.naoqi_url(self._ports.naoqi)
        self._sink = sink if sink is not None else _sink_for(config)
        self._audio_output: AudioOutput | None = None
        self._link: HostLink | None = None
        self._audio_input: AudioInput | None = None
        self._world: SimWorld | None = None
        self._video_input: VideoInput | None = None
        self._touch: TouchInput | None = None
        self._window_touch: WindowTouch | None = None
        self._controls: Controls | None = None
        self._tablet: TabletClient | None = None
        # A shared tablet viewer's token, one per NaoqiSim (specs/services/tablet.md, "The viewer")
        self._tablet_token = secrets.token_urlsafe(16) if config.tablet.share else ""
        self._undo: list[tuple[str, Callable[[], None]]] = []
        self._running = False
        self._busy = asyncio.Lock()

    @classmethod
    def from_dict(cls, data: Any, *, sink: AudioSink | None = None) -> Self:
        return cls(NaoqiSimConfig.from_dict(data), sink=sink)

    @classmethod
    def from_json(cls, text: str, *, sink: AudioSink | None = None) -> Self:
        return cls(NaoqiSimConfig.from_json(text), sink=sink)

    @classmethod
    def from_json_file(cls, path: str | Path, *, sink: AudioSink | None = None) -> Self:
        return cls(NaoqiSimConfig.from_json_file(path), sink=sink)

    @property
    def config(self) -> NaoqiSimConfig:
        return self._config

    @property
    def _label(self) -> str:
        return docker_images.label(self._config.naoqi.version)

    @property
    def running(self) -> bool:
        return self._running

    @property
    def url(self) -> str:
        if not self._running:
            raise NotRunningError("this NaoqiSim is not running: await start() first")
        return self._url

    @property
    def fake_audio(self) -> FakeAudioSource:
        """The fake audio source, which a test plays sounds through (specs/host/audio-input.md)."""
        self.url  # noqa: B018  (raises NotRunningError)
        source = self._audio_input.source if self._audio_input is not None else None
        if not isinstance(source, FakeAudioSource):
            raise NaoqiSimError(
                f"audio_input.source is {self._config.audio_input.source!r}, not 'fake': "
                "no fake audio source to play into"
            )
        return source

    @property
    def props(self) -> SimProps:
        """The props a test puts in the simulated world (specs/host/props.md): naoqi-viewer's
        calls, with poses in the scene's frame or the robot's (`frame="robot"`)."""
        self.url  # noqa: B018  (raises NotRunningError)
        if self._world is None:
            raise NaoqiSimError(
                "this config runs no viewer, so there is no world to put props in: "
                "set viewer.headless to false, or a camera's source to 'render'"
            )
        return self._world.props

    @property
    def touch(self) -> Touch:
        """The robot's touch sensors (specs/host/touch-input.md): `await sim.touch.tap("Head")`."""
        self.url  # noqa: B018  (raises NotRunningError)
        assert self._touch is not None  # started with the robot
        return Touch(self._touch)

    @property
    def controls_url(self) -> str | None:
        """The controls page's address (specs/host/controls.md); None when the `controls` block
        is off."""
        if not self._config.controls.enabled:
            return None
        self.url  # noqa: B018  (raises NotRunningError)
        assert self._controls is not None
        return self._controls.url

    @property
    def tablet(self) -> TabletClient:
        """A Pepper's tablet (specs/services/tablet.md, "On the host"): what it shows, its
        screenshot, touches, typed text, and `cdp_url` for a test's own Playwright."""
        self.url  # noqa: B018  (raises NotRunningError)
        if self._tablet is None:
            raise NaoqiSimError(
                f"this robot has no tablet ({self._config.robot.type}"
                + (
                    ", tablet.enabled is false"
                    if self._config.robot.type == "pepper"
                    else ""
                )
                + ")"
            )
        return self._tablet

    @property
    def tablet_url(self) -> str | None:
        """The tablet's viewer, to watch and touch it in a browser; None without a tablet."""
        if not self._config.tablet.enabled:
            return None
        return self.tablet.url

    @property
    def tablet_network_url(self) -> str | None:
        """The tablet's viewer for another machine or a touch tablet on the network, with its
        token, when the config shares it (`tablet.share`); None otherwise."""
        if not (self._config.tablet.enabled and self._config.tablet.share):
            return None
        return self.tablet.network_url(network_address())

    async def cover_camera(self, camera: str) -> None:
        """Put a hand over a head camera (`top` or `bottom`): it sees dark until uncovered
        (specs/host/controls.md, "The camera cover")."""
        await asyncio.to_thread(self._video("cover").cover, camera, True)

    async def uncover_camera(self, camera: str) -> None:
        await asyncio.to_thread(self._video("uncover").cover, camera, False)

    def _video(self, what: str) -> VideoInput:
        self.url  # noqa: B018  (raises NotRunningError)
        if self._video_input is None:
            raise CameraNotFedError(
                f"no camera gets frames (video_input's sources are none), so none to {what}"
            )
        return self._video_input

    async def mute_input(self, muted: bool = True) -> None:
        """Mute the host microphone (`False` unmutes it): its device is closed and the robot
        hears silence (specs/host/audio-input.md, "Muting the microphone")."""
        self.url  # noqa: B018  (raises NotRunningError)
        mic = self._mic()
        if mic is None:
            raise NaoqiSimError(
                f"audio_input.source is {self._config.audio_input.source!r}, not 'mic': "
                "no microphone to mute"
            )
        await asyncio.to_thread(mic.mute, muted)

    async def mute_output(self, muted: bool = True) -> None:
        """Mute the loudspeakers (`False` unmutes them): the device plays silence, the robot
        plays on (specs/host/audio-output.md, "Muting the loudspeakers")."""
        self.url  # noqa: B018  (raises NotRunningError)
        if not isinstance(self._sink, DevicePlayer):
            raise NaoqiSimError(
                f"the audio goes to a {type(self._sink).__name__}, not the loudspeakers "
                "(audio_output.mode 'play'): nothing to mute"
            )
        self._sink.muted = muted

    def _mic(self) -> MicSource | None:
        source = self._audio_input.source if self._audio_input is not None else None
        return source if isinstance(source, MicSource) else None

    async def stop_activity_gesture(self) -> None:
        """The gesture a person stops the focused activity with on this version
        (specs/host/touch-input.md, "What a touch does, per version"): on 2.1 the three head
        sensors held 3.5 s; on 2.5 and 2.8 the top camera covered and the front sensor held 2 s.
        Returns once the gesture is done; Life stops the activity a few seconds later."""
        self.url  # noqa: B018  (raises NotRunningError)
        assert self._touch is not None
        await asyncio.to_thread(
            stop_activity_gesture,
            self._config.naoqi.version,
            self._touch,
            self._video_input,
            Touch.HOLDER,
        )

    async def status(self) -> NaoqiSimStatus:
        """What the `NaoqiSim` service reports, read over qi."""
        self.url  # noqa: B018  (raises NotRunningError)
        return await asyncio.to_thread(stack.read_naoqisim_status, self._url)

    # --- Lifecycle ------------------------------------------------------------------

    async def start(self) -> None:
        """Check the machine, start everything, and return once the robot is ready."""
        async with self._busy:
            if self._running:
                raise NaoqiSimError("this NaoqiSim is already running")
            log.info("%s: starting", self._label)
            abort = threading.Event()
            try:
                world_config = await self._step(abort, self._check)
                self._check_webcams()
                await self._step(abort, self._start_audio_output)
                await self._step(abort, self._start_containers)
                await self._step(abort, stack.wait_ready, self._config, abort)
                if self._config.tablet.enabled:
                    await self._step(abort, self._start_tablet)
                world = None
                if world_config is not None:
                    world = await self._step(abort, self._start_world, world_config)
                    if (
                        self._tablet is not None
                        and self._config.tablet.window
                        and not self._config.viewer.headless
                    ):
                        await self._step(abort, self._start_tablet_in_window, world)
                if any(s != "none" for s in self._config.video_input.sources.values()):
                    await self._step(abort, self._start_video_input, world)
                if self._config.audio_input.source != "none":
                    await self._step(abort, self._start_audio_input)
                await self._step(abort, self._start_touch_input)
                if self._config.controls.enabled:
                    await self._step(abort, self._start_controls)
            except BaseException:
                await _to_its_end(self._teardown, False)
                raise
            self._running = True

    @staticmethod
    async def _step[T](abort: threading.Event, fn: Callable[..., T], *args: Any) -> T:
        """One step of `start()`, on a thread. A thread can't be interrupted: cancelled, the
        step still runs to its end (after `abort` tells a waiting step to give up), so the
        teardown never races what the step is starting, such as a `compose up` in flight."""
        return await _to_its_end(fn, *args, on_cancel=abort.set)

    async def stop(self) -> None:
        """Stop the audio and video inputs, the simulated world, the containers, the host link and
        the audio output; a no-op when not running. Carries on through every step and raises the
        first failure."""
        async with self._busy:
            if not self._running:
                return
            self._running = False
            log.info("%s: stopping", self._label)
            await _to_its_end(self._teardown, True)
            log.info("%s: NAOqi stopped", self._label)

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.stop()

    # --- Steps ----------------------------------------------------------------------

    def _check(self) -> Any:
        """Step 1: what the machine must offer before anything starts. Returns the viewer's
        config when the simulated world runs, else None."""
        config = self._config
        log.info("%s: checking Docker, the images and the ports", self._label)
        docker_images.require_docker()
        docker_images.check_images(config.naoqi.version)
        world_config = (
            viewer_config(config.viewer, self._url, config.robot.type or "nao")
            if needs_viewer(config)
            else None
        )
        if config.audio_input.source == "mic":
            check_mic()
        for port, what in self._used_ports():
            self._require_free(port, what)
        return world_config

    def _used_ports(self) -> list[tuple[int, str]]:
        """The host ports this run takes, each with what takes it
        (specs/runtime/several-sims.md, "One field")."""
        config, ports = self._config, self._ports
        used = [(ports.naoqi, "NAOqi"), (ports.audio_output, "the audio output")]
        if config.audio_input.source != "none":
            used.append((ports.host_link, "the host link"))
        if config.controls.enabled:
            used.append((ports.controls, "the controls"))
        if config.naoqi.version in WEB_SERVER_VERSIONS:
            used.append((ports.web, "the web server"))
        if config.tablet.enabled:
            used += [
                (ports.tablet, "the tablet's viewer"),
                (ports.devtools, "the tablet's DevTools"),
            ]
        return used

    @staticmethod
    def _require_free(port: int, what: str) -> None:
        """A port this run needs is free; taken, the error says which sim holds it, if one does."""
        try:
            docker_images.require_free(port, what)
        except PortInUseError:
            holder = stack.sim_holding(port)
            if holder is None:
                raise
            raise PortInUseError(
                f"127.0.0.1:{port} ({what}) is taken by the naoqi-sim on port {holder}: "
                f"run this one on another naoqi.port (`--port`), {SIM_SPACING} or more "
                f"away from {holder}"
            ) from None

    def _webcams(self) -> dict[int, tuple[tuple[int, int], list[str]]]:
        """Each webcam device the cameras' sources name, with the size asked of it (the same
        for two cameras on one device: the config checks it) and the config keys naming it."""
        webcams: dict[int, tuple[tuple[int, int], list[str]]] = {}
        for camera in self._config.video_input.cameras("webcam"):
            settings = getattr(self._config.video_input, camera)
            _, keys = webcams.setdefault(settings.device, (settings.size, []))
            keys.append(f"video_input.{camera}")
        return webcams

    def _check_webcams(self) -> None:
        """Step 1, on the calling thread rather than a step's: on macOS, OpenCV can only ask the
        user for the camera permission from the main thread."""
        for device, (size, keys) in self._webcams().items():
            log.info(
                "%s: opening webcam %d at %dx%d for %s%s",
                self._label,
                device,
                *size,
                ", ".join(keys),
                " (macOS may ask for the camera permission)"
                if sys.platform == "darwin"
                else "",
            )
            check_webcam(device, size, keys)

    def _start_audio_output(self) -> None:
        log.info(
            "%s: starting the audio output (%s)", self._label, type(self._sink).__name__
        )
        if isinstance(self._sink, DevicePlayer):
            self._sink.muted = False  # each run starts unmuted
        self._audio_output = AudioOutput(self._sink)
        # 127.0.0.1 and where this machine's Docker has the containers reach it, never every
        # interface (specs/host/devices.md, "Where the host listens")
        hosts = stack.host_addresses()
        if hosts != [stack.LOOPBACK]:
            log.info(
                "%s: the containers reach this machine at %s: listening there too",
                self._label,
                ", ".join(h for h in hosts if h != stack.LOOPBACK),
            )
        servers: list[Server] = []
        threads: list[threading.Thread] = []

        def stop_audio_output() -> None:
            for server in servers:
                server.shutdown()
                server.server_close()
            for thread in threads:
                thread.join(timeout=5)
            if isinstance(self._sink, WavSink):
                self._sink.close()

        self._undo.append(("audio output", stop_audio_output))
        for host in hosts:
            server = Server((host, self._ports.audio_output), self._audio_output)
            thread = threading.Thread(
                target=server.serve_forever, name="naoqi-sim-audio-output", daemon=True
            )
            thread.start()
            servers.append(server)
            threads.append(thread)
        if self._config.audio_input.source != "none":
            # Open before the containers boot, so ALAudioDevice finds it; closed after them.
            port = self._ports.host_link
            log.info("%s: opening the host link on port %d", self._label, port)
            self._link = HostLink(port, hosts)
            self._undo.append(("host link", self._close_link))

    def _close_link(self) -> None:
        link, self._link = self._link, None
        if link is not None:
            link.close()

    def _connect(self) -> Any:
        """A qi session to this sim's NAOqi, for a device of its own."""
        return stack.connect(self._url)

    def _start_containers(self) -> None:
        config = self._config
        log.info(
            "%s: starting the containers (%s)",
            self._label,
            ", ".join(stack.services(self._config)),
        )
        # Registered first: a failed `up` may have started some of them.
        self._undo.append(("containers", lambda: stack.down(config)))
        stack.up(self._config, self._tablet_token)

    def _start_tablet(self) -> None:
        """Until the robot is connected to its tablet (ALTabletService answers with it); then
        the viewer opened in the browser when the config asks."""
        settings = self._config.tablet
        tablet = TabletClient(
            self._ports.tablet,
            token=self._tablet_token,
            devtools_port=self._ports.devtools,
        )
        log.info("%s: waiting for the robot to connect to its tablet", self._label)
        tablet.wait_connected(self._config.naoqi.ready_timeout_s)
        self._undo.append(("tablet", self._forget_tablet))
        self._tablet = tablet
        log.info("%s: the tablet is at %s", self._label, tablet.url)
        if settings.share:
            log.info(
                "%s: the tablet is shared on the network at %s",
                self._label,
                tablet.network_url(network_address()),
            )
        if settings.open:
            webbrowser.open(tablet.url)

    def _start_tablet_in_window(self, world: SimWorld) -> None:
        """The tablet's screen on the robot in the window (tablet.md, "In the sim window")."""
        assert self._tablet is not None
        screen = TabletInWindow(self._tablet, world)
        self._undo.append(("tablet in the window", screen.stop))
        screen.start()

    def _forget_tablet(self) -> None:
        self._tablet = None  # the container stops with the others

    def _start_world(self, world_config: Any) -> SimWorld:
        log.info(
            "%s: starting naoqi-viewer (%s)",
            self._label,
            "headless" if self._config.viewer.headless else "window",
        )
        world = SimWorld(world_config, connect=self._connect)
        self._undo.append(("viewer", self._close_world))
        self._world = world
        world.launch()
        return world

    def _close_world(self) -> None:
        world, self._world = self._world, None
        if world is not None:
            world.close()

    def _start_video_input(self, world: SimWorld | None) -> None:
        """The cameras the config feeds, each from its source: the viewer's render, or a webcam
        (one capture per device, which both cameras can share), captures started first."""
        settings = self._config.video_input
        log.info(
            "%s: starting the video input (%s)",
            self._label,
            ", ".join(
                f"{camera} from "
                + (f"webcam {getattr(settings, camera).device}" if s == "webcam" else s)
                for camera, s in settings.sources.items()
                if s != "none"
            ),
        )
        sources: dict[str, FrameSource] = {}
        for camera in self._config.video_input.cameras("render"):
            assert world is not None  # needs_viewer() launched it for a rendered camera
            sources[camera] = RenderSource(world, camera)
        webcams: dict[int, Webcam] = {}
        for camera in self._config.video_input.cameras("webcam"):
            camera_settings = getattr(self._config.video_input, camera)
            index = camera_settings.device
            if index not in webcams:
                webcams[index] = Webcam(index, camera_settings.size)
                # Registered before the video input's, so the teardown stops it after.
                self._undo.append((f"webcam {index}", webcams[index].stop))
                webcams[index].start()
            sources[camera] = webcams[index]
        device = VideoInput(
            sources, self._config.video_input.rates, connect=self._connect
        )
        # Registered after the viewer's, so the teardown stops it first.
        self._undo.append(("video input", self._stop_video_input))
        self._video_input = device
        device.start()

    def _stop_video_input(self) -> None:
        device, self._video_input = self._video_input, None
        if device is not None:
            device.stop()

    def _start_audio_input(self) -> None:
        settings = self._config.audio_input
        log.info(
            "%s: starting the audio input (%s source)", self._label, settings.source
        )
        assert self._link is not None and self._audio_output is not None
        source = (
            FakeAudioSource(settings.mono)
            if settings.source == "fake"
            else MicSource(settings.mono)
        )
        device = AudioInput(source, settings.mono, connect=self._connect)
        self._audio_input = device
        if isinstance(source, FakeAudioSource):  # the fake room hears the robot speak
            self._audio_output.listeners.append(source.hear)
        # Registered last, so the teardown stops it first.
        self._undo.append(("audio input", self._stop_audio_input))
        self._link.register(AudioInput.service, device)
        device.start()

    def _stop_audio_input(self) -> None:
        device, self._audio_input = self._audio_input, None
        if device is not None:
            device.stop()

    def _start_touch_input(self) -> None:
        """Always on: it captures nothing of the user (specs/host/touch-input.md, "The device")."""
        log.info("%s: starting the touch input", self._label)
        device = TouchInput(
            connect=self._connect, robot=self._config.robot.type or "nao"
        )
        self._undo.append(("touch input", self._stop_touch_input))
        self._touch = device
        device.start()
        if self._world is not None:  # its double-clicks tap the sensors from now on
            self._window_touch = WindowTouch(device)
            self._world.set_touch(self._window_touch.touch)

    def _stop_touch_input(self) -> None:
        if self._world is not None:
            self._world.set_touch(None)
        window, self._window_touch = self._window_touch, None
        if window is not None:
            window.close()
        device, self._touch = self._touch, None
        if device is not None:
            device.stop()  # releases every sensor first

    def _start_controls(self) -> None:
        settings = self._config.controls
        assert self._touch is not None
        controls = Controls(
            self._ports.controls,
            self._config.naoqi.version,
            self._touch,
            self._video_input,
            # the robot's buttons, relayed to NAOqi on a session of its own
            robot=Robot(connect=self._connect, robot=self._config.robot.type or "nao"),
            mic=self._mic(),
            player=self._sink if isinstance(self._sink, DevicePlayer) else None,
            tablet_url=self._tablet.url if self._tablet is not None else None,
        )
        # Registered last, so the teardown stops it first and its holds are released.
        self._undo.append(("controls", self._stop_controls))
        self._controls = controls
        controls.start()
        log.info("%s: the controls are at %s", self._label, controls.url)
        if settings.open:
            webbrowser.open(controls.url)

    def _stop_controls(self) -> None:
        controls, self._controls = self._controls, None
        if controls is not None:
            controls.stop()

    def _teardown(self, raise_first: bool) -> None:
        """Undo every started step, newest first, through failures."""
        first: BaseException | None = None
        while self._undo:
            name, undo = self._undo.pop()
            log.info("%s: stopping the %s", self._label, name)
            try:
                undo()
            except Exception as e:  # noqa: BLE001 (stop carries on through every step)
                log.error("naoqi-sim stop: %s failed: %s", name, e)
                first = first or e
        if raise_first and first is not None:
            raise first
