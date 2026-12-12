"""The simulated world: naoqi-viewer's sim mode, driven through its public API (specs/host/viewer.md).

`naoqi_viewer` comes with the `naoqi-sim[viewer]` extra and is imported only when a config needs
it. Closing the window stops the viewer only: the robot keeps running, and this module logs it.
"""

import logging
import math
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any, Literal

from naoqi_sim.config import ConfigError, NaoqiSimConfig, RobotType, ViewerSettings
from naoqi_sim.errors import MissingExtraError

log = logging.getLogger(__name__)


class WorldClosed(Exception):
    """The viewer is gone (its window closed by the user): it renders no more frames."""


def needs_viewer(config: NaoqiSimConfig) -> bool:
    """A window, or a headless viewer for a rendered camera (viewer.md, "Which viewer runs")."""
    return not config.viewer.headless or "render" in config.video_input.sources.values()


def viewer_config(settings: ViewerSettings, url: str, robot: RobotType) -> Any:
    """The `NaoqiViewerConfig` of naoqi-viewer's sim mode for naoqi-sim's NAOqi at `url`, drawing
    `robot` (the config's `robot.type`, so the viewer never waits for NAOqi to name it), checked by
    naoqi-viewer itself (an unknown bundled scene is a `ConfigError` on `viewer.scene`)."""
    try:
        import naoqi_viewer
    except ImportError:
        raise MissingExtraError(
            "this config needs the viewer (a window, or the render camera): install "
            "naoqi-sim with its `viewer` extra (`naoqi-sim[viewer]`), or run without it "
            "(no --viewer; in a config file, viewer.headless true and no camera on 'render')"
        ) from None
    try:
        return naoqi_viewer.NaoqiViewerConfig(
            mode="sim",
            headless=settings.headless,
            cameras_display=settings.cameras_display,
            people_display=settings.people_display,
            naoqi=naoqi_viewer.NaoqiSettings(url=url),
            world=naoqi_viewer.WorldSettings(
                scene=settings.scene,
                variant=settings.variant,  # type: ignore[arg-type]  # the same three variants
                robot=robot,  # naoqi-viewer's names for them are ours
            ),
        )
    except naoqi_viewer.ConfigError as e:
        key = getattr(e, "key", None)
        raise ConfigError(
            str(getattr(e, "message", e)), f"viewer.{key or 'scene'}"
        ) from None


Frame = Literal["world", "robot"]
FRAMES: tuple[Frame, ...] = ("world", "robot")


def robot_to_world(
    robot: Sequence[float], pos: Sequence[float], quat: Sequence[float] | None
) -> tuple[tuple[float, float, float], tuple[float, float, float, float] | None]:
    """`pos` and `quat` given in NAOqi's FRAME_ROBOT, in FRAME_WORLD, for the robot at `robot`:
    `[x, y, theta]`, what `ALMotion.getRobotPosition(True)` answers."""
    x, y, theta = (float(v) for v in robot)
    px, py, pz = (float(v) for v in pos)
    c, s = math.cos(theta), math.sin(theta)
    world_pos = (x + c * px - s * py, y + s * px + c * py, pz)
    if quat is None:
        return world_pos, None
    w, qx, qy, qz = (float(v) for v in quat)
    hw, hz = math.cos(theta / 2), math.sin(theta / 2)  # the heading, about the vertical
    world_quat = (
        hw * w - hz * qz,
        hw * qx - hz * qy,
        hw * qy + hz * qx,
        hw * qz + hz * w,
    )
    return world_pos, world_quat


IDENTITY = (1.0, 0.0, 0.0, 0.0)


class SimProps:
    """naoqi-viewer's props (specs/host/props.md). The viewer takes poses in the scene's frame,
    NAOqi's FRAME_WORLD; these calls take them in it (`frame="world"`) or in the robot's
    (`frame="robot"`, FRAME_ROBOT, from `ALMotion.getRobotPosition` read at the call).

    A rotation omitted at a robot-frame spawn is the robot frame's identity: a face then shows
    its picture back along the robot's axis, an object keeps the robot's axes."""

    def __init__(self, props: Any, robot_position: Callable[[], Sequence[float]]):
        self._props = props
        self._robot_position = robot_position

    def list(self) -> dict[str, Any]:
        return self._props.list()

    def spawn(
        self,
        kind: str,
        pos: Sequence[float],
        *,
        frame: Frame = "world",
        quat: Sequence[float] | None = None,
        **options: Any,
    ) -> Any:
        if frame == "robot" and quat is None:
            quat = IDENTITY
        pos, quat = self._to_world(frame, pos, quat)
        return self._props.spawn(kind, pos, quat=quat, **options)

    def place(
        self,
        name: str,
        pos: Sequence[float] | None = None,
        quat: Sequence[float] | None = None,
        *,
        frame: Frame = "world",
        duration: float = 0.0,
    ) -> Any:
        if pos is not None:
            pos, quat = self._to_world(frame, pos, quat)
        elif quat is not None and frame == "robot":
            _, quat = robot_to_world(self._robot_position(), (0, 0, 0), quat)
        return self._props.place(name, pos, quat, duration=duration)

    def despawn(self, name: str) -> Any:
        return self._props.despawn(name)

    def clear(self) -> dict[str, Any]:
        return self._props.clear()

    def _to_world(
        self, frame: Frame, pos: Sequence[float], quat: Sequence[float] | None
    ) -> tuple[Any, Any]:
        if frame not in FRAMES:
            raise ValueError(f"frame must be 'world' or 'robot', got {frame!r}")
        if frame == "world":
            return pos, quat
        return robot_to_world(self._robot_position(), pos, quat)


class SimWorld:
    """One `NaoqiViewer` in sim mode, owned by a running `NaoqiSim`."""

    def __init__(self, config: Any, connect: Callable[[], Any] | None = None):
        from naoqi_viewer import NaoqiViewer

        from naoqi_sim import stack

        # a qi session to the sim's NAOqi, for the robot's frame
        self._connect = connect or (lambda: stack.connect())

        self._viewer = NaoqiViewer(config, on_event=self._on_event)
        self._touch: Callable[[str], None] | None = (
            None  # the touch input's, while it runs
        )
        self._touch_lock = threading.Lock()
        self._closing = False
        self._watcher: threading.Thread | None = None
        self._session: Any = None  # for the robot's frame, opened at its first use
        self._session_lock = threading.Lock()
        self.props = SimProps(self._viewer.props, self._robot_position)

    @property
    def running(self) -> bool:
        return self._viewer.running

    def launch(self) -> None:
        """Start the viewer process; returns once it can render (`LaunchError` otherwise)."""
        self._viewer.launch()
        self._watcher = threading.Thread(
            target=self._watch, name="naoqi-sim-viewer-watch", daemon=True
        )
        self._watcher.start()

    def set_touch(self, handler: Callable[[str], None] | None) -> None:
        """Who taps the sensor a double-click in the window touched (touch-input.md, "The sim
        window"); None drops the window's touches."""
        with self._touch_lock:
            self._touch = handler

    def _on_event(self, event: Any) -> None:
        """naoqi-viewer's events, on its own thread."""
        from naoqi_viewer import TouchEvent

        with self._touch_lock:
            handler = self._touch
        if isinstance(event, TouchEvent) and handler is not None:
            handler(event.sensor)
        else:
            log.debug("sim window event dropped: %s", event)

    def _watch(self) -> None:
        self._viewer.wait()
        if not self._closing:
            log.warning(
                "the sim window was closed: the robot is still running (Ctrl-C to stop it)"
            )

    def camera_frame(self, camera: str, width: int, height: int) -> Any:
        """What a head camera (`top`, `bottom`) sees: a (height, width, 3) uint8 RGB array.
        Raises `WorldClosed` once the viewer is gone."""
        from naoqi_viewer import ViewerClosed

        try:
            return self._viewer.camera_frame(camera, width, height).image  # type: ignore[arg-type]
        except ViewerClosed:
            raise WorldClosed("the viewer is closed") from None

    def set_screen(self, image: Any) -> bool:
        """A picture on the robot's tablet in the window (a Pepper's; naoqi-viewer's screen.md):
        whether it is shown. Raises `WorldClosed` once the viewer is gone."""
        from naoqi_viewer import ViewerClosed

        try:
            return self._viewer.set_screen(image)
        except ViewerClosed:
            raise WorldClosed("the viewer is closed") from None

    def _robot_position(self) -> Sequence[float]:
        with self._session_lock:
            if self._session is None:
                self._session = self._connect()
            return self._session.service("ALMotion").getRobotPosition(True)

    def close(self) -> None:
        self._closing = True
        with self._session_lock:
            session, self._session = self._session, None
        if session is not None:
            session.close()
        self._viewer.close()
        if self._watcher is not None:
            self._watcher.join(timeout=5)


class TabletInWindow:
    """A Pepper's tablet on the robot in the sim window (tablet.md, "In the sim window"): the
    tablet's screen, each time it changes, sent to the window, at most `max_fps` a second and
    at the window's texture size. Stops when the window closes, or at `stop()`."""

    WIDTH, HEIGHT = 640, 400  # the window's texture: half the tablet's 1280 x 800

    def __init__(self, tablet: Any, world: Any, max_fps: float = 6.0):
        self._tablet = tablet
        self._world = world
        self._period = 1.0 / max_fps
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="naoqi-sim-tablet-in-window", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        from naoqi_sim.tablet import TabletError

        seq = 0
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                got = self._tablet.frame(seq, self.WIDTH, self.HEIGHT, wait=1.0)
            except TabletError:
                self._stop.wait(1.0)  # the tablet restarting: again in a second
                continue
            if got is None:
                continue
            seq, picture = got
            try:
                shown = self._world.set_screen(picture)
            except WorldClosed:
                return
            if not shown:
                return  # no screen in this window (naoqi-viewer draws none): nothing to send
            self._stop.wait(max(0.0, self._period - (time.monotonic() - started)))
