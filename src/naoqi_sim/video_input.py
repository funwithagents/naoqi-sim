"""The video input: the robot's head cameras, fed into `ALVideoDevice` (specs/host/video-input.md).

An ordinary qi client: at each camera's `fps` it takes a 640x480 RGB frame of that camera from
its source (the viewer's render of `CameraTop` and `CameraBottom`, back to back at the same pose
when their rates are equal; or a host webcam's newest frame, `naoqi_sim.webcam`) and injects it with the public `putImage` into the camera's index,
whoever subscribes. NAOqi serves every subscriber of a camera from that one frame, in the
subscriber's own resolution and colorspace. Each source's frames are taken on a thread of its
own (the viewer's two cameras together), so a viewer that stops answering never holds up a
webcam's camera, and a thread watching them says when a source stops answering. Injecting runs
on a thread of its own too, the newest frame of each camera winning, so a `putImage` never
makes the next render miss the viewer's tick.
"""

import logging
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol

import numpy as np

from naoqi_sim import stack
from naoqi_sim.errors import CameraNotFedError
from naoqi_sim.viewer import SimWorld, WorldClosed

log = logging.getLogger(__name__)

# VGA: the largest size both versions' putImage accepts (2.8 refuses anything above it).
WIDTH, HEIGHT = 640, 480
# NAOqi's camera indices by camera name, in injection order.
CAMERAS: dict[str, int] = {"top": 0, "bottom": 1}
# The summary key `status()` reads, and one key per camera (specs/container/status-service.md).
SOURCE_KEY = "NaoqiSim/Camera/Source"
MIXED = "mixed"  # the summary when the fed cameras have different sources


def camera_key(camera: str) -> str:
    return f"NaoqiSim/Camera/{camera.capitalize()}/Source"


def covered_frame() -> np.ndarray:
    """What a camera sees with a hand over it (specs/host/controls.md, "The camera cover"): the
    grey NAOqi turns into a luminance of mean 17.5, as a real NAO's top camera measured under a
    hand. NAOqi converts an injected RGB frame to luminance in studio range, Y = 16 + 219/255 *
    RGB (measured: a grey of 17.5 read 31), so the grey is 1.75: in each 2x2 block, three pixels
    at 2 and one at 1."""
    rows, cols = np.indices((HEIGHT, WIDTH))
    grey = np.where((rows % 2 == 1) & (cols % 2 == 1), 1, 2).astype(np.uint8)
    return np.repeat(grey[:, :, None], 3, axis=2)


COVERED = covered_frame()


# How long stop() waits for each thread: a source blocked longer is left behind (daemon).
JOIN_TIMEOUT_S = 1.0
# A source whose frame() has not returned for this long is said to get its cameras no frames
# (far above a render's 110 ms on CI's software renderer); the watching thread looks this often.
STALL_S = 2.0
WATCH_S = 0.25


class NoFrame(Exception):
    """A source has no frame for this slot (a webcam not delivering): the slot is skipped,
    counted as missed and not logged; the source says itself what is wrong."""


class FrameSource(Protocol):
    """Where one camera's frames come from; `name` is what its `NaoqiSim/Camera/*/Source` says.

    A source may have a `group`: the producer behind its frames (the viewer of both rendered
    cameras). Sources of one group are taken on one thread, back to back; by default a source
    is its own group (a webcam shared by both cameras is one source)."""

    name: str

    def frame(self) -> np.ndarray:
        """A (480, 640, 3) uint8 RGB image; `NoFrame` when there is none for now, `WorldClosed`
        when there will be no more."""
        ...


def describe(source: FrameSource) -> str:
    """The source as the logs name it: `the viewer`, `webcam 0`."""
    if source.name == "render":
        return "the viewer"
    device = getattr(source, "device", None)
    return f"{source.name} {device}" if device is not None else f"the {source.name}"


class RenderSource:
    """One head camera as naoqi-viewer renders it, at the robot's current pose."""

    name = "render"

    def __init__(self, world: SimWorld, camera: str):
        self._world = world
        self._camera = camera
        self.group = (
            world  # both cameras on one thread: the viewer answers one at a time
        )

    def frame(self) -> np.ndarray:
        return self._world.camera_frame(self._camera, WIDTH, HEIGHT)


class _Taker:
    """The cameras of one source, whose frames one thread takes; whether a `frame()` call is
    under way (since when) and whether it was said to be stalled."""

    def __init__(self, cameras: list[tuple[str, FrameSource]]):
        self.cameras = cameras  # emptied when the source closes
        self.what = describe(cameras[0][1])
        self.busy_since: float | None = None
        self.stalled = False


def _plural(cameras: list[str]) -> tuple[str, str, str]:
    """The cameras, and the endings of `camera` and `get` that agree with them."""
    many = len(cameras) > 1
    return " and ".join(cameras), "s" if many else "", "" if many else "s"


class VideoInput:
    """Injects each camera's source's frames into that camera at that camera's `fps`, from
    `start()` to `stop()`. `sources` maps camera names (`top`, `bottom`) to their sources and
    `fps` to their rates; a camera left out is not fed. Each source's frames are taken on a
    thread of its own, so a source that stops answering holds up its own cameras only."""

    def __init__(
        self,
        sources: Mapping[str, FrameSource],
        fps: Mapping[str, int],
        connect: Callable[[], Any] | None = None,
    ):
        unknown = set(sources) - set(CAMERAS)
        if unknown or not sources:
            raise ValueError(
                f"cameras must be among {list(CAMERAS)}, got {list(sources)}"
            )
        if missing := set(sources) - set(fps):
            raise ValueError(f"no fps for {sorted(missing)}")
        # In injection order; a camera whose source is closed is dropped.
        self._cameras = [
            (camera, sources[camera]) for camera in CAMERAS if camera in sources
        ]
        # One taker per source group, in the order of their first camera.
        groups: dict[int, list[tuple[str, FrameSource]]] = {}
        for camera, source in self._cameras:
            group = getattr(source, "group", source)
            groups.setdefault(id(group), []).append((camera, source))
        self._takers = [_Taker(cameras) for cameras in groups.values()]
        self._periods = {camera: 1.0 / fps[camera] for camera in sources}
        self._connect = connect or (lambda: stack.connect())  # a qi session
        self._session: Any = None
        self._video: Any = None
        self._memory: Any = None
        self._stopping = threading.Event()
        self._ready = threading.Condition()
        self._lock = threading.Lock()  # the fed cameras and their keys
        self._watch_lock = threading.Lock()  # each taker's busy_since and stalled
        self._frames: dict[int, np.ndarray] = {}  # by camera index, awaiting injection
        self._failing: set[str] = set()
        self._covered: set[str] = (
            set()
        )  # cameras fed the covered frame in place of their source's
        self._threads: list[threading.Thread] = []
        # Frames of each camera's schedule that never reached NAOqi: a slot skipped by a source
        # that ran late, a frame that failed, or a frame replaced by the next one before
        # injection. Frames put + missed = the schedule, per camera. Each camera's count is
        # written by its source's thread only.
        self.missed_by_camera: dict[str, int] = dict.fromkeys(sources, 0)

    @property
    def missed(self) -> int:
        """The frames of every schedule that never reached NAOqi."""
        return sum(self.missed_by_camera.values())

    @property
    def fed(self) -> tuple[str, ...]:
        """The cameras this device feeds, in NAOqi's camera order."""
        return tuple(camera for camera, _ in self._cameras)

    def covered(self) -> dict[str, bool]:
        """Whether each camera (`top`, `bottom`) is covered."""
        return {camera: camera in self._covered for camera in CAMERAS}

    def cover(self, camera: str, covered: bool = True) -> None:
        """Covers the camera (a hand over it: `COVERED` injected in place of its source's frames)
        or uncovers it. `ValueError` for an unknown camera, `CameraNotFedError` for one this
        device does not feed."""
        if camera not in CAMERAS:
            raise ValueError(
                f"unknown camera {camera!r}: expected one of {list(CAMERAS)}"
            )
        if camera not in self.fed:
            raise CameraNotFedError(
                f"the {camera} camera gets no frames (video_input.{camera}.source is none, or "
                "its source closed), so there is nothing to cover"
            )
        if covered:
            self._covered.add(camera)
        else:
            self._covered.discard(camera)

    def start(self) -> None:
        self._session = self._connect()
        self._video = self._session.service("ALVideoDevice")
        self._memory = self._session.service("ALMemory")
        self._publish({camera: source.name for camera, source in self._cameras})
        start = time.monotonic()  # every schedule starts together
        threads: list[tuple[str, Callable[..., None], tuple[Any, ...]]] = [
            (f"take-{n}", self._take, (taker, start))
            for n, taker in enumerate(self._takers)
        ]
        threads += [("inject", self._inject, ()), ("watch", self._watch, ())]
        for name, target, args in threads:
            thread = threading.Thread(
                target=target, args=args, name=f"naoqi-sim-video-{name}", daemon=True
            )
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        """Stop the threads, write `none` back and close the session. Idempotent. A source's
        thread blocked longer than the join is left behind (daemon)."""
        self._halt()
        for thread in self._threads:
            thread.join(timeout=JOIN_TIMEOUT_S)
        self._threads = []
        if self._session is not None:
            self._publish({})
            self._session.close()
            self._session = None

    def _halt(self) -> None:
        with self._ready:
            self._stopping.set()
            self._ready.notify_all()

    def _take(self, taker: _Taker, start: float) -> None:
        """Takes each of one source's cameras' frames per slot of that camera's fixed schedule;
        a missed slot is skipped, not caught up."""
        due = {camera: start for camera, _ in taker.cameras}
        while taker.cameras:
            next_due = min(due[camera] for camera, _ in taker.cameras)
            if self._stopping.wait(max(0.0, next_due - time.monotonic())):
                return
            now = time.monotonic()
            images: dict[int, np.ndarray] = {}
            for camera, source in taker.cameras:
                if due[camera] > now:
                    continue  # not this camera's slot
                try:
                    image = self._frame(taker, source)  # taken even when covered: a
                    # closed viewer is noticed, and the scene's time keeps its pace
                    images[CAMERAS[camera]] = (
                        COVERED if camera in self._covered else image
                    )
                except NoFrame:
                    if camera in self._covered:
                        # a hand over the lens is dark whether or not the source delivers
                        images[CAMERAS[camera]] = COVERED
                    else:
                        self.missed_by_camera[camera] += 1
                except WorldClosed:
                    if not self._stopping.is_set():
                        self._closed(taker)
                    return
                except Exception as e:  # noqa: BLE001 (a bad frame must not end the device)
                    if self._stopping.is_set():
                        return
                    self._failed(f"render {camera}", e)
                    self.missed_by_camera[camera] += 1
                else:
                    if self._stopping.is_set():
                        return  # back from a source stuck past stop()
                    self._succeeded(f"render {camera}")
                period = self._periods[camera]
                due[camera] += period
                late = time.monotonic() - due[camera]
                if late >= 0:  # this camera's next slot is already past: skipped
                    skipped = int(late / period) + 1
                    self.missed_by_camera[camera] += skipped
                    due[camera] += skipped * period
            if images:
                with self._ready:
                    for camera, _ in taker.cameras:
                        index = CAMERAS[camera]
                        if index in images:
                            if index in self._frames:  # not injected yet: replaced
                                self.missed_by_camera[camera] += 1
                            self._frames[index] = images[index]
                    self._ready.notify_all()

    def _frame(self, taker: _Taker, source: FrameSource) -> np.ndarray:
        """The source's frame, the call marked as under way for the watching thread; a source
        said to be stalled is said to answer again."""
        with self._watch_lock:
            taker.busy_since = time.monotonic()
        try:
            return source.frame()
        finally:
            with self._watch_lock:
                since, taker.busy_since = taker.busy_since, None
                stalled, taker.stalled = taker.stalled, False
            if stalled and since is not None and not self._stopping.is_set():
                log.info(
                    "video input: %s answers again after %.1f s",
                    taker.what,
                    time.monotonic() - since,
                )

    def _watch(self) -> None:
        """Says once, for each source whose `frame()` has not returned for `STALL_S`, that its
        cameras get no frames."""
        while not self._stopping.wait(WATCH_S):
            now = time.monotonic()
            for taker in self._takers:
                with self._watch_lock:
                    since = taker.busy_since
                    if since is None or taker.stalled or now - since < STALL_S:
                        continue
                    taker.stalled = True
                cameras, s, ends = _plural([camera for camera, _ in taker.cameras])
                log.warning(
                    "video input: %s has not answered for %g s: the robot's %s camera%s "
                    "get%s no frames",
                    taker.what,
                    STALL_S,
                    cameras,
                    s,
                    ends,
                )

    def _closed(self, taker: _Taker) -> None:
        """A source has no more frames (the viewer's window closed): every camera it fed is
        dropped, said once, and its keys go back to `none`; the other cameras carry on, and the
        device stops once none is left."""
        gone = [camera for camera, _ in taker.cameras]
        taker.cameras = []
        self._covered.difference_update(gone)
        cameras, s, ends = _plural(gone)
        log.warning(
            "the viewer is closed: the robot's %s camera%s get%s no more frames",
            cameras,
            s,
            ends,
        )
        with self._lock:
            self._cameras = [(c, src) for c, src in self._cameras if c not in gone]
            self._publish({camera: source.name for camera, source in self._cameras})
            if not self._cameras:
                self._halt()

    def _inject(self) -> None:
        while True:
            with self._ready:
                while not self._frames and not self._stopping.is_set():
                    self._ready.wait()
                if self._stopping.is_set():
                    return
                pending = sorted(self._frames.items())
                self._frames.clear()
            for index, image in pending:
                try:
                    accepted = self._video.putImage(
                        index, WIDTH, HEIGHT, image.tobytes()
                    )
                except Exception as e:  # noqa: BLE001 (NAOqi may be busy; try the next frame)
                    self._failed("putImage", e)
                else:
                    if accepted:
                        self._succeeded("putImage")
                    else:
                        self._failed("putImage", "NAOqi refused the frame")

    def _failed(self, stage: str, error: object) -> None:
        """Logs the first failure of a run, then stays quiet until the stage succeeds again."""
        if stage not in self._failing:
            self._failing.add(stage)
            log.warning("video input: %s failed: %s", stage, error)

    def _succeeded(self, stage: str) -> None:
        if stage in self._failing:
            self._failing.discard(stage)
            log.info("video input: %s works again", stage)

    def _publish(self, fed: dict[str, str]) -> None:
        """Each camera's key (`none` for one not fed), then the summary: `none` when no camera
        is fed, the one source feeding them, or `mixed`."""
        names = set(fed.values())
        summary = "none" if not names else names.pop() if len(names) == 1 else MIXED
        for key, value in (
            *((camera_key(camera), fed.get(camera, "none")) for camera in CAMERAS),
            (SOURCE_KEY, summary),
        ):
            try:
                self._memory.insertData(key, value)
            except Exception as e:  # noqa: BLE001 (best effort: NAOqi may be stopping too)
                log.debug("video input: could not write %s = %s: %s", key, value, e)
