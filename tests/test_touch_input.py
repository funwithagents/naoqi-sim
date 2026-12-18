"""The touch input against a fake ALMemory: the keys a press and a release write, sensors pressed
together, two holders of one sensor, the release at stop, and the `sim.touch` API over it."""

import asyncio
import time

import pytest

from naoqi_sim.touch_input import (
    HEAD,
    KEY,
    PEPPER_SENSORS,
    SENSORS,
    Touch,
    TouchInput,
    WindowTouch,
    resolve,
)


class FakeMemory:
    """A qi session whose ALMemory records every write, in order."""

    def __init__(self):
        self.writes: list[tuple[str, float, float]] = []
        self.closed = False

    def service(self, name):
        assert name == "ALMemory"
        return self

    def insertData(self, key, value):
        self.writes.append((key, value, time.monotonic()))

    def close(self):
        self.closed = True

    def values(self) -> list[tuple[str, float]]:
        return [(key, value) for key, value, _ in self.writes]


def key(sensor: str) -> str:
    return KEY.format(sensor)


@pytest.fixture
def memory():
    return FakeMemory()


@pytest.fixture
def device(memory):
    device = TouchInput(connect=lambda: memory)
    device.start()
    yield device
    device.stop()


def test_the_thirteen_sensors_are_altouchs():
    assert len(SENSORS) == 13
    assert "ChestBoard/Button" not in SENSORS
    assert resolve(["RFoot/Bumper/Left", "Head"]) == [*HEAD, "RFoot/Bumper/Left"]
    with pytest.raises(ValueError, match="unknown touch sensor 'Head/Touch/Top'"):
        resolve(["Head/Touch/Top"])


def test_a_press_writes_1_and_a_release_0_into_the_sensors_value_key(device, memory):
    device.press("api", ["Head/Touch/Front"])
    assert device.pressed() == ["Head/Touch/Front"]
    device.release("api", ["Head/Touch/Front"])
    assert memory.values() == [
        ("Device/SubDeviceList/Head/Touch/Front/Sensor/Value", 1.0),
        ("Device/SubDeviceList/Head/Touch/Front/Sensor/Value", 0.0),
    ]
    assert device.pressed() == []


def test_head_presses_the_three_head_sensors_together(device, memory):
    device.press("api", ["Head"])
    assert memory.values() == [(key(s), 1.0) for s in HEAD]
    # written back to back, so ALTouch (which reads them every 40 ms) sees one touch
    times = [at for _, _, at in memory.writes]
    assert times[-1] - times[0] < 0.04
    device.release("api")
    assert memory.values()[3:] == [(key(s), 0.0) for s in HEAD]


def test_a_sensor_stays_pressed_while_one_holder_holds_it(device, memory):
    device.press("api", ["Head/Touch/Front"])
    device.press("controls", ["Head/Touch/Front", "LHand/Touch/Back"])
    assert memory.values() == [
        (key("Head/Touch/Front"), 1.0),  # pressed once, not twice
        (key("LHand/Touch/Back"), 1.0),
    ]
    device.release("api")
    assert device.pressed() == ["Head/Touch/Front", "LHand/Touch/Back"]
    assert device.held("api") == []
    assert device.held("controls") == ["Head/Touch/Front", "LHand/Touch/Back"]
    assert len(memory.writes) == 2  # the controls still hold the front sensor
    device.release("controls", ["Head/Touch/Front"])
    assert memory.values()[-1] == (key("Head/Touch/Front"), 0.0)
    assert device.pressed() == ["LHand/Touch/Back"]


def test_releasing_what_a_holder_does_not_hold_writes_nothing(device, memory):
    device.press("controls", ["RHand/Touch/Left"])
    device.release("api", ["RHand/Touch/Left", "Head/Touch/Rear"])
    assert memory.values() == [(key("RHand/Touch/Left"), 1.0)]


def test_stop_releases_every_sensor_then_closes(memory):
    device = TouchInput(connect=lambda: memory)
    device.start()
    device.press("api", ["Head/Touch/Rear"])
    device.press("controls", ["LFoot/Bumper/Left"])
    device.stop()
    assert memory.values()[-2:] == [
        (key("Head/Touch/Rear"), 0.0),
        (key("LFoot/Bumper/Left"), 0.0),
    ]
    assert memory.closed
    device.stop()  # idempotent
    with pytest.raises(RuntimeError, match="not started"):
        device.press("api", ["Head"])


class GoneMemory(FakeMemory):
    """NAOqi died: every write fails, after `writes_left` that succeed."""

    def __init__(self, writes_left: int = 0):
        super().__init__()
        self.writes_left = writes_left

    def insertData(self, key, value):
        if self.writes_left <= 0:
            raise RuntimeError("ALMemory: the session is closed")
        self.writes_left -= 1
        super().insertData(key, value)


def test_stop_after_naoqi_died_still_closes_the_session():
    memory = GoneMemory(writes_left=1)
    device = TouchInput(connect=lambda: memory)
    device.start()
    device.press("api", ["Head/Touch/Rear"])
    device.stop()  # the release fails: NaoqiSim.stop() must not raise it
    assert memory.closed
    with pytest.raises(RuntimeError, match="not started"):
        device.press("api", ["Head"])


def test_a_release_that_failed_leaves_the_sensor_pressed():
    memory = GoneMemory(writes_left=1)
    device = TouchInput(connect=lambda: memory)
    device.start()
    device.press("api", ["Head/Touch/Rear"])
    with pytest.raises(RuntimeError, match="session is closed"):
        device.release("api", ["Head/Touch/Rear"])
    assert device.pressed() == ["Head/Touch/Rear"]  # as its key says: 1.0
    assert device.held("api") == ["Head/Touch/Rear"]


def test_the_api_taps_for_the_time_asked(device, memory):
    touch = Touch(device)
    asyncio.run(touch.tap("Head/Touch/Middle", duration_s=0.3))
    (_, pressed, at_press), (_, released, at_release) = memory.writes
    assert (pressed, released) == (1.0, 0.0)
    # held the time asked, to the monotonic clock's tick (about 15.6 ms on Windows, where a
    # sleep can end up to one tick early on that clock)
    tick = time.get_clock_info("monotonic").resolution
    assert at_release - at_press >= 0.3 - tick
    assert touch.pressed() == []


def test_the_api_releases_only_what_it_pressed(device, memory):
    touch = Touch(device)
    device.press("controls", ["Head/Touch/Front"])
    asyncio.run(touch.press("Head"))
    asyncio.run(touch.release())
    assert touch.pressed() == ["Head/Touch/Front"]


def test_the_api_refuses_an_unknown_sensor_before_pressing_anything(device, memory):
    touch = Touch(device)
    with pytest.raises(ValueError, match="unknown touch sensor"):
        asyncio.run(touch.press("Head", "Tail"))
    with pytest.raises(ValueError, match="at least one sensor"):
        asyncio.run(touch.tap())
    assert memory.writes == []


@pytest.fixture
def pepper(memory):
    device = TouchInput(connect=lambda: memory, robot="pepper")
    device.start()
    yield device
    device.stop()


def test_a_pepper_has_its_own_eight_sensors(pepper, memory):
    assert pepper.sensors == PEPPER_SENSORS and len(PEPPER_SENSORS) == 8
    pepper.press("api", ["Head", "RHand/Touch/Back"])
    assert pepper.pressed() == [*HEAD, "RHand/Touch/Back"]
    # the head and the hands are written where a NAO's are
    assert [k for k, _ in memory.values()] == [
        key(sensor) for sensor in (*HEAD, "RHand/Touch/Back")
    ]


def test_a_peppers_bumpers_are_written_under_its_platform(pepper, memory):
    """ALTouch names them `Bumper/<side>`; their value keys are the platform's (measured)."""
    bumpers = ["Bumper/Back", "Bumper/FrontLeft", "Bumper/FrontRight"]
    pepper.press("api", bumpers)
    pepper.release("api")
    written = [
        f"Device/SubDeviceList/Platform/{side}/Bumper/Sensor/Value"
        for side in ("Back", "FrontLeft", "FrontRight")
    ]
    assert memory.values() == [(k, 1.0) for k in written] + [(k, 0.0) for k in written]


def test_a_robot_refuses_a_sensor_it_does_not_have(pepper, device, memory):
    # a NAO's foot on a Pepper, a Pepper's bumper on a NAO: named, nothing pressed
    with pytest.raises(ValueError, match="unknown touch sensor 'LFoot/Bumper/Left'"):
        pepper.press("api", ["Head", "LFoot/Bumper/Left"])
    with pytest.raises(ValueError, match="Bumper/FrontRight"):
        asyncio.run(
            Touch(pepper).tap("LHand/Touch/Left")
        )  # the message lists a Pepper's
    with pytest.raises(ValueError, match="unknown touch sensor 'Bumper/Back'"):
        device.press("api", ["Bumper/Back"])
    assert memory.values() == []


FRONT = "Device/SubDeviceList/Head/Touch/Front/Sensor/Value"


def wait_until(condition, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def test_a_window_touch_taps_the_sensor(device, memory):
    window = WindowTouch(device, tap_s=0.1)
    window.touch("Head/Touch/Front")
    assert device.held("window") == ["Head/Touch/Front"]
    wait_until(lambda: device.pressed() == [])
    (_, pressed, at_press), (_, released, at_release) = memory.writes
    assert (pressed, released) == (1.0, 0.0)
    # less one tick of the clock that stamps both (Windows, Python 3.12: 15.6 ms)
    assert at_release - at_press >= 0.1 - 0.016


def test_a_second_window_touch_extends_the_tap(device, memory):
    # Margins a loaded runner's late sleeps cannot cross: the second touch lands 0.3 to 1 s into
    # the first tap, and the check comes 0.1 s past the first tap's end, before the second's.
    window = WindowTouch(device, tap_s=1.0)
    first = time.monotonic()
    window.touch("Head/Touch/Front")
    time.sleep(0.3)
    window.touch("Head/Touch/Front")  # still pressed: no second 1.0
    time.sleep(max(0.0, first + 1.1 - time.monotonic()))  # past the first tap's end
    assert device.pressed() == ["Head/Touch/Front"]
    wait_until(lambda: device.pressed() == [])
    assert memory.values() == [(FRONT, 1.0), (FRONT, 0.0)]


def test_a_window_tap_ends_when_its_timer_fires_whatever_the_clock_says(
    device, memory, monkeypatch
):
    # A timer can fire before `time.monotonic()` has moved by its delay (Windows, Python 3.12: the
    # clock ticks every 15.6 ms). Frozen here: the tap must still end, a second touch extend it.
    # `threading` keeps its own reference to the clock, so the timers still run.
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)
    window = WindowTouch(device, tap_s=0.1)
    window.touch("Head/Touch/Front")
    window.touch("Head/Touch/Front")
    deadline = time.perf_counter() + 2.0
    while device.pressed():
        assert time.perf_counter() < deadline, "the tap never ended"
        time.sleep(0.005)
    assert memory.values() == [(FRONT, 1.0), (FRONT, 0.0)]


def test_a_window_touch_keeps_what_another_holder_presses(device, memory):
    device.press("controls", ["Head/Touch/Front"])
    window = WindowTouch(device, tap_s=0.05)
    window.touch("Head/Touch/Front")
    time.sleep(0.15)
    assert device.pressed() == ["Head/Touch/Front"]  # the controls still hold it
    assert memory.values() == [(FRONT, 1.0)]


def test_the_window_touch_ignores_the_chest_button(device, memory):
    WindowTouch(device).touch("ChestBoard/Button")
    assert memory.writes == []


def test_a_closed_window_touch_taps_nothing_and_the_stop_releases(memory):
    device = TouchInput(connect=lambda: memory)
    device.start()
    window = WindowTouch(device, tap_s=10)
    window.touch("RFoot/Bumper/Left")
    window.close()
    window.touch("Head/Touch/Front")  # closed: nothing
    device.stop()  # the pending tap is released with the rest
    assert memory.values() == [
        (KEY.format("RFoot/Bumper/Left"), 1.0),
        (KEY.format("RFoot/Bumper/Left"), 0.0),
    ]
    WindowTouch(device).touch("Head/Touch/Front")  # a stopped device: dropped, no error


def test_a_window_touch_on_a_pepper_taps_a_bumper_by_its_name(pepper, memory):
    window = WindowTouch(pepper, tap_s=0.05)
    window.touch("Bumper/FrontLeft")
    window.touch("LHand/Touch/Left")  # a NAO's sensor: not on a Pepper, dropped
    wait_until(lambda: len(memory.writes) == 2)
    bumper = "Device/SubDeviceList/Platform/FrontLeft/Bumper/Sensor/Value"
    assert memory.values() == [(bumper, 1.0), (bumper, 0.0)]
