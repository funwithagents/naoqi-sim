"""The touch input: the robot's touch sensors, a NAO's head, hands and feet or a Pepper's head,
hands and base (specs/host/touch-input.md).

An ordinary qi client: a press writes 1.0 into the sensor's value key in ALMemory, a release 0.0,
and the robot's own `ALTouch` raises the sensor's event and `TouchChanged` from it, as it does from
a NAO's sensors. The device holds one set of pressed sensors shared by its holders (the Python
API, the controls page, the sim window): a sensor stays pressed while at least one of them holds it.
"""

import asyncio
import logging
import threading
from collections.abc import Callable, Iterable
from typing import Any

from naoqi_sim import stack

log = logging.getLogger(__name__)

HEAD = ("Head/Touch/Front", "Head/Touch/Middle", "Head/Touch/Rear")
HANDS = tuple(
    f"{hand}/Touch/{side}"
    for hand in ("LHand", "RHand")
    for side in ("Back", "Left", "Right")
)
FEET = tuple(
    f"{foot}/Bumper/{side}" for foot in ("LFoot", "RFoot") for side in ("Left", "Right")
)
# A NAO's: ALTouch.getSensorList()'s 13 sensors, in its groups' order.
SENSORS = (*HEAD, *HANDS, *FEET)
# A Pepper's 8: the head's three, the back of each hand, the base's three bumpers.
PEPPER_BUMPERS = ("Bumper/Back", "Bumper/FrontLeft", "Bumper/FrontRight")
PEPPER_SENSORS = (*HEAD, "LHand/Touch/Back", "RHand/Touch/Back", *PEPPER_BUMPERS)
# Each robot type's sensors, as its ALTouch lists them.
ROBOT_SENSORS: dict[str, tuple[str, ...]] = {"nao": SENSORS, "pepper": PEPPER_SENSORS}
# Names that stand for several sensors.
GROUPS = {"Head": HEAD}
KEY = "Device/SubDeviceList/{}/Sensor/Value"
# The sensors whose device is not named as ALTouch names them: a Pepper's bumpers.
DEVICES = {
    "Bumper/Back": "Platform/Back/Bumper",
    "Bumper/FrontLeft": "Platform/FrontLeft/Bumper",
    "Bumper/FrontRight": "Platform/FrontRight/Bumper",
}
TAP_S = 0.2  # a tap's default duration


def key(sensor: str) -> str:
    """The ALMemory key of the sensor's value."""
    return KEY.format(DEVICES.get(sensor, sensor))


def resolve(names: Iterable[str], sensors: tuple[str, ...] = SENSORS) -> list[str]:
    """The sensors `names` designate among `sensors` (a NAO's by default), in their order,
    `"Head"` expanded; `ValueError` on a name that robot does not have."""
    wanted: set[str] = set()
    for name in names:
        if name in GROUPS:
            wanted.update(GROUPS[name])
        elif name in sensors:
            wanted.add(name)
        else:
            raise ValueError(
                f"unknown touch sensor {name!r}: expected one of "
                f"{', '.join([*GROUPS, *sensors])}"
            )
    return [s for s in sensors if s in wanted]


class TouchInput:
    """The pressed sensors of a robot of type `robot`, by holder, written to ALMemory from
    `start()` to `stop()`."""

    def __init__(self, connect: Callable[[], Any] | None = None, robot: str = "nao"):
        self.robot = robot
        self.sensors = ROBOT_SENSORS[robot]
        self._connect = connect or (lambda: stack.connect())  # a qi session
        self._session: Any = None
        self._memory: Any = None
        self._holders: dict[str, set[str]] = {}  # sensor -> who holds it
        self._lock = threading.Lock()

    def start(self) -> None:
        self._session = self._connect()
        self._memory = self._session.service("ALMemory")

    def resolve(self, names: Iterable[str]) -> list[str]:
        """The sensors `names` designate on this robot; `ValueError` on one it does not have."""
        return resolve(names, self.sensors)

    def stop(self) -> None:
        """Release every sensor, then close the session, as best it can (NAOqi may be gone).
        Idempotent."""
        with self._lock:
            if self._session is None:
                return
            for sensor in [s for s in self.sensors if self._holders.get(s)]:
                try:
                    self._write(sensor, 0.0)
                except Exception as e:  # noqa: BLE001 (best effort: NAOqi may be gone)
                    log.debug("touch input: %s not released at stop: %s", sensor, e)
            self._holders.clear()
            session, self._session, self._memory = self._session, None, None
        try:
            session.close()
        except Exception as e:  # noqa: BLE001 (best effort, as the release)
            log.debug("touch input: the session did not close: %s", e)

    def press(self, holder: str, sensors: Iterable[str]) -> None:
        """`holder` presses the sensors; those nobody held yet are written 1.0, one after the
        other, so `ALTouch` reports them together."""
        names = self.resolve(sensors)
        with self._lock:
            self._require()
            for sensor in names:
                holders = self._holders.setdefault(sensor, set())
                if not holders:
                    self._write(sensor, 1.0)
                holders.add(holder)

    def release(self, holder: str, sensors: Iterable[str] | None = None) -> None:
        """`holder` lets go of the sensors (every one it holds when `None`); those nobody holds
        any more are written 0.0."""
        with self._lock:
            self._require()
            names = (
                [s for s in self.sensors if holder in self._holders.get(s, ())]
                if sensors is None
                else self.resolve(sensors)
            )
            for sensor in names:
                holders = self._holders.get(sensor)
                if holders is None or holder not in holders:
                    continue
                if holders == {holder}:
                    self._write(sensor, 0.0)  # first: a failed write leaves it held
                holders.discard(holder)

    def pressed(self) -> list[str]:
        """The sensors pressed now, whoever holds them, in the robot's sensors' order."""
        with self._lock:
            return [s for s in self.sensors if self._holders.get(s)]

    def held(self, holder: str) -> list[str]:
        """The sensors `holder` holds."""
        with self._lock:
            return [s for s in self.sensors if holder in self._holders.get(s, ())]

    def _require(self) -> None:
        if self._memory is None:
            raise RuntimeError("the touch input is not started")

    def _write(self, sensor: str, value: float) -> None:
        self._memory.insertData(key(sensor), value)


class WindowTouch:
    """The sim window's hands on the touch input (holder `window`): a double-click on a sensor in
    naoqi-viewer's window taps it (touch-input.md, "The sim window")."""

    HOLDER = "window"

    def __init__(self, device: TouchInput, tap_s: float = TAP_S):
        self._device = device
        self._tap_s = tap_s
        self._lock = threading.Lock()
        # sensor -> the number of its latest touch: only that touch's timer releases it. Not a
        # deadline on the clock: a timer may fire before `time.monotonic()` reaches its delay
        # (Windows, Python 3.12: a 15.6 ms clock), and a release skipped then never came.
        self._latest: dict[str, int] = {}
        self._count = 0
        self._timers: set[threading.Timer] = set()
        self._closed = False

    def touch(self, sensor: str) -> None:
        """Tap `sensor`: press it now, release it `tap_s` later; a touch of a sensor already
        tapped makes its tap end `tap_s` after this one."""
        if sensor not in self._device.sensors:
            log.debug(
                "the sim window touched %s, which this robot's ALTouch does not list: ignored",
                sensor,
            )
            return
        with self._lock:
            if self._closed:
                return
            try:
                self._device.press(self.HOLDER, [sensor])
            except RuntimeError:  # the touch input is stopping
                return
            self._count += 1
            self._latest[sensor] = self._count
            timer = threading.Timer(
                self._tap_s, self._end_tap, args=(sensor, self._count)
            )
            timer.daemon = True
            self._timers.add(timer)
            timer.start()

    def close(self) -> None:
        """Stop tapping: cancel the pending releases (the touch input's stop releases them)."""
        with self._lock:
            self._closed = True
            for timer in self._timers:
                timer.cancel()
            self._timers.clear()
            self._latest.clear()

    def _end_tap(self, sensor: str, touch: int) -> None:
        with self._lock:
            self._timers = {t for t in self._timers if t.is_alive()}
            if self._closed or self._latest.get(sensor) != touch:
                return  # closed, or a newer touch's timer ends the tap
            del self._latest[sensor]
            try:
                self._device.release(self.HOLDER, [sensor])
            except RuntimeError:
                pass  # the touch input stopped: it released everything


class Touch:
    """`NaoqiSim.touch`: the Python API's hands on the touch input (holder `api`)."""

    HOLDER = "api"

    def __init__(self, device: TouchInput):
        self._device = device

    async def press(self, *sensors: str) -> None:
        """Press the sensors, together; `"Head"` is the three head sensors."""
        if not sensors:
            raise ValueError("name at least one sensor to press")
        self._device.resolve(sensors)  # an unknown name raises here, nothing pressed
        await asyncio.to_thread(self._device.press, self.HOLDER, sensors)

    async def release(self, *sensors: str) -> None:
        """Release the sensors; with none named, every sensor the API pressed."""
        self._device.resolve(sensors)
        await asyncio.to_thread(
            self._device.release, self.HOLDER, sensors if sensors else None
        )

    async def tap(self, *sensors: str, duration_s: float = TAP_S) -> None:
        """Press the sensors, wait `duration_s`, release them."""
        if duration_s < 0:
            raise ValueError(f"duration_s must not be negative, got {duration_s}")
        await self.press(*sensors)  # raises when none is named
        try:
            await asyncio.sleep(duration_s)
        finally:
            await self.release(*sensors)

    def pressed(self) -> list[str]:
        """The sensors pressed now, by the API, the controls or anyone else."""
        return self._device.pressed()
