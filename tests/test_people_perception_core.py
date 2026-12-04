"""The people perception core: the population built from the face detector's detections, the
keys and events of the people-perception contract (specs/services/people-perception.md)."""

import math
from typing import Any, ClassVar

import naoqi_sim_face_detection_core as fc
import naoqi_sim_people_perception_core as core
import pytest

# Code that runs in the Linux containers: its tests skip on Windows (tests/conftest.py).
pytestmark = pytest.mark.container_code

CAMERA_Z = 0.5
# the camera 0.5 m up, the world frame 2 m behind the robot's: the three transforms
TRANSFORMS = {
    core.FRAME_TORSO: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, CAMERA_Z - 0.3, 0, 0, 0, 1],
    core.FRAME_ROBOT: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, CAMERA_Z, 0, 0, 0, 1],
    core.FRAME_WORLD: [1, 0, 0, 2.0, 0, 1, 0, 0, 0, 0, 1, CAMERA_Z, 0, 0, 0, 1],
}


def size_at(distance):
    """The angular height of a face box at that distance: what gives the distance back."""
    return 2 * math.atan(core.HEAD_HEIGHT / 2 / distance)


def face(alpha=0.0, beta=0.0, distance=1.0, track_id=0):
    return fc.Face(
        [0, 0, 90, 106],
        0.9,
        [],
        alpha,
        beta,
        size_at(distance) * 0.85,
        size_at(distance),
        track_id,
    )


def detection(faces, t=100.0, camera=0):
    return fc.Detection(
        faces, [int(t), int((t % 1) * 1e6)], camera, [0.0] * 6, [0.1] * 6, TRANSFORMS
    )


class FakeDetector:
    def __init__(self):
        self.consumers = []
        self.pokes = 0

    def add_consumer(self, c):
        self.consumers.append(c)

    def poke(self):
        self.pokes += 1


class Memory:
    """Records inserts, removals and events in one sequence, so the order is checkable."""

    def __init__(self):
        self.data: dict = {}
        self.sequence: list[tuple] = []

    def insert(self, key, value):
        self.data[key] = value
        self.sequence.append(("insert", key, value))

    def remove(self, key):
        del self.data[key]
        self.sequence.append(("remove", key, None))

    def raise_event(self, key, value):
        self.sequence.append(("event", key, value))

    def events(self, name=None):
        return [
            (k, v)
            for kind, k, v in self.sequence
            if kind == "event" and (name is None or k == name)
        ]

    def person(self, pid, key):
        return self.data[f"PeoplePerception/Person/{pid}/{key}"]


class Rig:
    def __init__(self, version="2.1"):
        self.t = 100.0
        self.detector = FakeDetector()
        self.memory = Memory()
        self.signals: list[tuple] = []
        self.population = core.Population(
            self.detector,
            self.memory.insert,
            self.memory.remove,
            self.memory.raise_event,
            signal=lambda name, *a: self.signals.append((name, *a)),
            version=version,
            clock=lambda: self.t,
        )
        self.population.subscribe("ALBasicAwareness", 200, 0.0)

    def see(self, faces, dt=0.2):
        self.t += dt
        self.population.on_detection(detection(faces, self.t))


def test_a_face_becomes_a_person_at_the_distance_its_size_gives_in_the_three_frames():
    rig = Rig()
    rig.see([face(alpha=0.0, beta=0.0, distance=1.0)])
    m = rig.memory
    assert (
        m.data["PeoplePerception/PeopleList"]
        == [1]
        == m.data["PeoplePerception/VisiblePeopleList"]
    )
    assert m.data["PeoplePerception/NonVisiblePeopleList"] == []
    assert m.person(1, "PositionInRobotFrame") == pytest.approx([1.0, 0.0, CAMERA_Z])
    assert m.person(1, "PositionInTorsoFrame") == pytest.approx(
        [1.0, 0.0, CAMERA_Z - 0.3]
    )
    assert m.person(1, "PositionInWorldFrame") == pytest.approx([3.0, 0.0, CAMERA_Z])
    # from the camera, as a NAO measures them: the face's distance and its angles in the image
    assert m.person(1, "Distance") == pytest.approx(1.0)
    assert m.person(1, "AnglesYawPitch") == pytest.approx([0.0, 0.0])
    assert m.person(1, "IsVisible") is True and m.person(1, "IsFaceDetected") is True
    assert m.person(1, "NotSeenSince") == 0.0 and m.person(1, "PresentSince") == 0.0
    assert m.person(1, "RealHeight") == pytest.approx(CAMERA_Z + core.HEAD_TOP)


def test_the_angles_place_the_person_to_the_left_and_the_events_follow_the_keys():
    rig = Rig()
    rig.see([face(alpha=0.3, distance=2.0)])
    m = rig.memory
    x, y, _ = m.person(1, "PositionInRobotFrame")
    assert (
        y > 0
        and math.atan2(y, x) == pytest.approx(0.3)
        and math.hypot(x, y) == pytest.approx(2.0)
    )
    assert m.person(1, "AnglesYawPitch")[0] == pytest.approx(0.3)
    kinds = [(kind, key) for kind, key, _ in m.sequence]
    last_insert = max(i for i, (kind, _) in enumerate(kinds) if kind == "insert")
    first_event = min(i for i, (kind, _) in enumerate(kinds) if kind == "event")
    assert last_insert < first_event  # the tracker reads the keys when the event comes
    assert [k for k, _ in m.events()] == [
        "PeoplePerception/JustArrived",
        "PeoplePerception/PopulationUpdated",
        "PeoplePerception/PeopleDetected",
    ]
    assert m.events("PeoplePerception/JustArrived") == [
        ("PeoplePerception/JustArrived", 1)
    ]
    stamp, people, _, pose_robot, camera = m.events(
        "PeoplePerception/PopulationUpdated"
    )[0][1]
    assert stamp == [100, 200000] and camera == 0 and pose_robot == [0.1] * 6
    ((pid, distance, _, yaw),) = people
    assert pid == 1 and distance == pytest.approx(2.0) and yaw == pytest.approx(0.3)
    assert rig.signals == [("justArrived", 1)]


def test_a_face_keeps_its_person_while_it_moves_a_little_and_two_faces_are_two_people():
    rig = Rig()
    rig.see([face(alpha=0.0), face(alpha=0.5, track_id=1)])
    assert rig.memory.data["PeoplePerception/PeopleList"] == [1, 2]
    rig.see(
        [face(alpha=0.1), face(alpha=0.55, track_id=1)]
    )  # 0.1 m and 0.05 m away: the same people
    assert rig.memory.data["PeoplePerception/PeopleList"] == [1, 2]
    assert rig.memory.person(1, "AnglesYawPitch")[0] == pytest.approx(0.1)
    # a third face in the same detection: a third person, however close
    rig.see([face(alpha=0.1), face(alpha=0.55, track_id=1), face(alpha=-0.4)])
    assert rig.memory.data["PeoplePerception/PeopleList"] == [1, 2, 3]
    # the head turns 0.3 rad: the face's angles change, the person's position in the world does not
    turned = detection([face(alpha=-0.7)], rig.t + 0.2)
    turned.transforms = {
        f: [
            math.cos(0.3),
            -math.sin(0.3),
            0,
            m[3],
            math.sin(0.3),
            math.cos(0.3),
            0,
            m[7],
            0,
            0,
            1,
            m[11],
            0,
            0,
            0,
            1,
        ]
        for f, m in TRANSFORMS.items()
    }
    rig.t += 0.2
    before = rig.memory.person(3, "PositionInWorldFrame")
    rig.population.on_detection(turned)
    assert rig.memory.data["PeoplePerception/PeopleList"] == [
        1,
        2,
        3,
    ]  # no fourth person
    assert rig.memory.person(3, "PositionInWorldFrame") == pytest.approx(
        before, abs=0.02
    )
    # the angles are the face's in the image (camera-relative): they follow the turned head
    assert rig.memory.person(3, "AnglesYawPitch")[0] == pytest.approx(-0.7)
    assert [v for k, v in rig.memory.events("PeoplePerception/JustArrived")] == [
        1,
        2,
        3,
    ]


def test_a_person_walking_in_keeps_their_id_however_few_the_detections():
    rig = Rig()
    rig.see([face(distance=2.0)])
    # one detection a second, as on a slow machine: 1 m closer is the same person walking in
    rig.see([face(distance=1.0)], dt=1.0)
    m = rig.memory
    assert m.data["PeoplePerception/PeopleList"] == [1]
    assert m.person(1, "Distance") == pytest.approx(1.0)
    assert [v for _, v in m.events("PeoplePerception/JustArrived")] == [1]
    # 0.2 s later, a face 1 m away from them is someone else: nobody walks that fast
    rig.see([face(distance=1.0), face(alpha=0.8, distance=1.0, track_id=1)], dt=0.2)
    assert m.data["PeoplePerception/PeopleList"] == [1, 2]
    # however long unseen, the walk counted is at most 1 s: 2 m away, 1.8 s later, a new person
    rig.see([face(distance=1.0)], dt=0.2)
    rig.see([face(distance=3.0)], dt=1.8)  # within the 3.5 m range
    assert m.data["PeoplePerception/PeopleList"] == [1, 2, 3]


def turned(yaw):
    """The three transforms with the head turned `yaw` to the left."""
    c, s = math.cos(yaw), math.sin(yaw)
    return {
        f: [c, -s, 0, m[3], s, c, 0, m[7], 0, 0, 1, m[11], 0, 0, 0, 1]
        for f, m in TRANSFORMS.items()
    }


def test_a_person_missed_by_a_detection_is_out_of_view_at_once():
    """A NAO 2.1 takes a person out of VisiblePeopleList at the next detection without their face."""
    rig = Rig()
    rig.see([face(alpha=0.0), face(alpha=0.4, track_id=1)])
    rig.see([face(alpha=0.0)])  # the second face gone, 0.2 s later
    m = rig.memory
    assert m.data["PeoplePerception/VisiblePeopleList"] == [1]
    assert m.data["PeoplePerception/NonVisiblePeopleList"] == [2]
    assert m.data["PeoplePerception/PeopleList"] == [1, 2]
    assert m.person(2, "IsVisible") is False and m.person(2, "IsFaceDetected") is False
    assert m.person(2, "NotSeenSince") == pytest.approx(0.2)
    assert m.person(1, "IsVisible") is True
    # PopulationUpdated lists the visible people only
    assert [p[0] for p in m.events("PeoplePerception/PopulationUpdated")[-1][1][1]] == [
        1
    ]
    # back the next detection: the same person, visible again
    rig.see([face(alpha=0.0), face(alpha=0.4, track_id=1)])
    assert m.data["PeoplePerception/VisiblePeopleList"] == [1, 2]
    assert [v for _, v in m.events("PeoplePerception/JustArrived")] == [1, 2]


def test_a_person_whose_place_the_camera_sees_empty_leaves_after_the_short_delay():
    """A NAO 2.1 forgets a person who stepped away from where it sees after
    TimeBeforeVisiblePersonDisappears (2 s): a despawned face prop is that case."""
    rig = Rig()
    rig.see([face(alpha=0.3)])
    rig.see([], dt=1.9)
    m = rig.memory
    assert m.data["PeoplePerception/NonVisiblePeopleList"] == [1]
    assert m.events("PeoplePerception/JustLeft") == []
    rig.see([], dt=0.2)  # 2.1 s unseen
    assert m.data["PeoplePerception/PeopleList"] == []
    assert m.data["PeoplePerception/NonVisiblePeopleList"] == []
    assert m.events("PeoplePerception/JustLeft") == [("PeoplePerception/JustLeft", 1)]
    assert not [k for k in m.data if k.startswith("PeoplePerception/Person/")]
    assert ("justLeft", 1) in rig.signals
    rig.see([face()])
    assert m.data["PeoplePerception/PeopleList"] == [2]  # ids are never reused


def test_a_person_whose_place_the_camera_does_not_see_leaves_after_the_long_delay():
    """With the head turned away, nothing says the person has gone: they are forgotten after
    TimeBeforePersonDisappears (10 s); the head turning back to their empty place, they are
    forgotten then."""
    rig = Rig()
    rig.see([face(alpha=0.0)])
    m = rig.memory

    def look(yaw, dt):
        rig.t += dt
        rig.population.on_detection(
            fc.Detection([], [int(rig.t), 0], 0, [0.0] * 6, [0.0] * 6, turned(yaw))
        )

    look(1.2, 0.2)  # the head 1.2 rad to the left: the place is out of a 61° view
    assert m.data["PeoplePerception/NonVisiblePeopleList"] == [1]
    look(1.2, 5.0)  # 5.2 s unseen
    assert m.data["PeoplePerception/PeopleList"] == [1]
    look(1.2, 5.0)  # 10.2 s
    assert m.data["PeoplePerception/PeopleList"] == []
    assert m.events("PeoplePerception/JustLeft") == [("PeoplePerception/JustLeft", 1)]
    # someone new, the head turned away for 3 s, then back to their empty place
    rig.see([face(alpha=0.0)])
    look(-1.2, 3.0)
    assert m.data["PeoplePerception/PeopleList"] == [2]
    look(0.1, 0.2)  # in view again, nobody there: past the 2 s already
    assert m.data["PeoplePerception/PeopleList"] == []
    assert [v for _, v in m.events("PeoplePerception/JustLeft")] == [1, 2]


def test_the_field_of_view_is_the_detection_s_camera():
    rig = Rig()
    rig.see([face(alpha=0.0)])
    rig.t += 0.2
    # the head 0.4 rad away: in a NAO's 61° view, not in a 40° one
    narrow = fc.Detection(
        [], [int(rig.t), 0], 0, [0.0] * 6, [0.0] * 6, turned(0.4), fov=(0.7, 0.5)
    )
    rig.population.on_detection(narrow)
    rig.t += 2.0
    rig.population.on_detection(narrow)
    assert rig.memory.data["PeoplePerception/PeopleList"] == [1]
    rig.t += 0.2
    # the same head, a NAO's 61° view: in view, nobody there
    rig.population.on_detection(
        fc.Detection([], [int(rig.t), 0], 0, [0.0] * 6, [0.0] * 6, turned(0.4))
    )
    assert rig.memory.data["PeoplePerception/PeopleList"] == []


def test_the_delays_and_the_range_are_settings():
    rig = Rig()
    p = rig.population
    p.set("TimeBeforeVisiblePersonDisappears", 0.3)
    rig.see([face()])
    rig.see([], dt=0.2)
    assert rig.memory.data["PeoplePerception/NonVisiblePeopleList"] == [1]
    rig.see([], dt=0.2)  # 0.4 s, their place in view
    assert rig.memory.data["PeoplePerception/PeopleList"] == []
    p.set(
        "TimeBeforePersonDisappears", 0.3
    )  # the paused module's delay: nobody seen gone
    rig.see([face(alpha=0.2)])
    p.pause(True)
    rig.t += 0.4
    p.on_idle()
    assert rig.memory.data["PeoplePerception/PeopleList"] == []
    p.pause(False)
    rig.see([face(distance=4.0)])  # beyond the default 3.5 m: not a person
    assert rig.memory.data["PeoplePerception/PeopleList"] == []
    p.set_maximum_detection_range(5.0)
    assert rig.memory.events("PeoplePerception/MaximumDetectionRangeUpdated") == [
        ("PeoplePerception/MaximumDetectionRangeUpdated", 5.0)
    ]
    assert ("maximumDetectionRangeChanged", 5.0) in rig.signals
    rig.see([face(distance=4.0)])
    assert rig.memory.data["PeoplePerception/PeopleList"] == [3]


def test_reset_population_forgets_everyone_and_face_detection_off_sees_nobody():
    rig = Rig()
    rig.see([face(), face(alpha=0.5)])
    rig.population.reset_population()
    m = rig.memory
    assert m.data["PeoplePerception/PeopleList"] == [] and not [
        k for k in m.data if "/Person/" in k
    ]
    assert m.events("PeoplePerception/PopulationReset") == [
        ("PeoplePerception/PopulationReset", None)
    ]
    assert ("populationReset",) in rig.signals
    rig.population.set("FaceDetectionEnabled", False)
    rig.see([face()])
    assert m.data["PeoplePerception/PeopleList"] == []


def test_the_module_wants_detections_only_while_subscribed_and_not_paused():
    rig = Rig()
    assert rig.population.wants() == 200 and rig.detector.pokes >= 1
    rig.population.pause(True)
    assert rig.population.wants() is None and not rig.population.isProcessing()
    rig.population.pause(False)
    rig.population.unsubscribe("ALBasicAwareness")
    assert rig.population.wants() is None
    assert (
        rig.population.getEventList() == core.EVENTS
        and rig.population.getMemoryKeyList() == core.KEYS
    )


def test_the_table_serves_every_setting_and_the_hidden_methods():
    rig = Rig()

    import naoqi_sim_perception_stubs_core as ext

    class Shell:
        HANDLERS: ClassVar[dict] = {}

        def _call(self, name, args):
            return ext.call(rig.population, Shell.HANDLERS, name, args)

    ext.install(Shell, core.METHODS)
    s: Any = Shell()
    s.setTimeBeforePersonDisappears(3.5)
    assert s.getTimeBeforePersonDisappears() == 3.5
    s.setFastModeEnabled(True)
    assert s.isFastModeEnabled() is True
    s.setMaximumDetectionRange(1.0)
    assert s.getMaximumDetectionRange() == 1.0 and rig.signals[-1] == (
        "maximumDetectionRangeChanged",
        1.0,
    )
    assert s._getLTMContent() == [] and s._removeAllFromLTM() is True
    s._setDetectionMode("fast")
    assert s._getDetectionMode() == "fast"
    assert "ALPeoplePerception" in s.whoami()


def test_a_person_is_identified_as_a_nao_s_user_sessions_ask():
    """Life's user sessions identify a person: long-term memory first, then the mid-term one,
    which makes an entry for someone new, as a NAO's does. Answering "no match" there left the
    person anonymous, retried every 3 s with an error in NAOqi's log."""
    p = Rig().population
    assert p.match_in_ltm(1) == -1  # never stored: not in the long-term memory
    assert p.match_in_database(1, create=False) == -1  # new: no entry yet
    entry = p.match_in_database(1)  # made
    assert entry > 0
    assert p.match_in_database(1) == entry  # the same person, the same entry
    assert p.match_in_database(1, create=False) == entry
    assert p.match_in_database(2) not in (-1, entry)  # someone else, their own entry
    # stored in the long-term memory, they are matched there from then on
    assert p.store_in_ltm(entry, 42) is True
    assert p.match_in_ltm(1) == 42 and p.ltm_content() == [42]
    assert p.store_in_ltm(999, 7) is False  # no such entry
    assert p.remove_from_ltm(42) is True and p.match_in_ltm(1) == -1
    assert p.remove_from_ltm(42) is False


def test_the_last_subscriber_leaving_clears_the_population_as_a_nao_does():
    """Measured on a real NAO 2.1: when the last subscriber leaves, the population is cleared at
    once and PopulationReset raised (no JustLeft), even when it was already empty."""
    rig = Rig()
    rig.see([face(), face(alpha=0.5)])
    rig.population.subscribe("client", 500, 0.0)
    rig.population.unsubscribe(
        "ALBasicAwareness"
    )  # another subscriber left: nothing happens
    m = rig.memory
    assert m.data["PeoplePerception/PeopleList"] == [1, 2] and not m.events(
        "PeoplePerception/PopulationReset"
    )
    rig.population.unsubscribe("client")
    assert (
        m.data["PeoplePerception/PeopleList"] == []
        and m.data["PeoplePerception/VisiblePeopleList"] == []
    )
    assert not [k for k in m.data if "/Person/" in k]
    assert m.events("PeoplePerception/PopulationReset") == [
        ("PeoplePerception/PopulationReset", None)
    ]
    assert (
        m.events("PeoplePerception/JustLeft") == []
        and ("populationReset",) in rig.signals
    )
    rig.population.subscribe("again", 200, 0.0)
    rig.population.unsubscribe("again")  # empty, and still announced
    assert len(m.events("PeoplePerception/PopulationReset")) == 2


def test_paused_the_timers_still_run():
    """Paused, no detection comes: the person turns invisible after 2 s and, seen at the last
    detection, leaves after 10 s, rather than staying "visible" forever (a paused NAO's behaviour
    is not measured)."""
    rig = Rig()
    rig.see([face()])
    rig.population.pause(True)
    assert rig.population.wants() is None
    m = rig.memory
    rig.t += 1.0
    rig.population.on_idle()
    assert m.data["PeoplePerception/VisiblePeopleList"] == [1]
    events = len(m.events())
    rig.population.on_idle()
    assert len(m.events()) == events  # nothing changed: nothing raised
    rig.t += 1.5  # 2.5 s unseen
    rig.population.on_idle()
    assert (
        m.data["PeoplePerception/VisiblePeopleList"] == []
        and m.person(1, "IsVisible") is False
    )
    rig.t += 8.0  # 10.5 s
    rig.population.on_idle()
    assert m.data["PeoplePerception/PeopleList"] == []
    assert m.events("PeoplePerception/JustLeft") == [("PeoplePerception/JustLeft", 1)]
