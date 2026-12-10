"""The posture library's trim: which entries naoqi-sim erases from ALRobotPosture's library so the
posture family only names an upright one (specs/services/posture-library.md)."""

import naoqi_sim_posture_library_core as core
import pytest

# Code that runs in the Linux containers: its tests skip on Windows (tests/conftest.py).
pytestmark = pytest.mark.container_code


def library(*entries: tuple, closed: bool = False) -> str:
    """A library file in NAOqi's format: (id, name, family, {neighbour: cost})."""
    items = "".join(
        f"<item><first>{i}</first><second><id>{i}</id><name>{name}</name><familyId>0</familyId>"
        f"<familyName>{family}</familyName><neighbours><count>{len(to)}</count>"
        + "".join(
            f"<item><postureIndex>{n}</postureIndex><cost>{cost}</cost></item>"
            for n, cost in to.items()
        )
        + "</neighbours><signature><jointAngles><count>0</count></jointAngles></signature>"
        "</second></item>"
        for i, name, family, to in entries
    )
    text = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n<!DOCTYPE boost_serialization>\n'
        f'<boost_serialization signature="serialization::archive" version="10">\n'
        f"<postures><count>{len(entries)}</count>{items}</postures>\n"
    )
    return (
        text + "</boost_serialization>\n" if closed else text
    )  # NAOqi's files end unclosed


# Stand (1) sits down (5) over a side (3, 4), or over a dearer detour through a lying entry (6);
# lying on the back (10) is reached from sitting through 8 and 9, and gets up through 11.
LIBRARY = library(
    (1, "Stand", "Standing", {2: 1, 6: 5}),
    (2, "", "Standing", {1: 1, 3: 1}),
    (3, "", "Right", {2: 1, 4: 1}),
    (4, "", "Right", {3: 1, 5: 1}),
    (5, "Sit", "Sitting", {4: 1, 8: 1}),
    (6, "", "LyingBelly", {5: 5, 1: 5}),
    (7, "Crouch", "Crouching", {2: 1}),
    (8, "", "Unknown", {9: 1, 5: 1}),
    (9, "", "LyingBack", {10: 1, 8: 1}),
    (10, "LyingBack", "LyingBack", {11: 1, 9: 1}),
    (11, "", "Belly", {2: 30}),
)


class Posture:
    """ALRobotPosture's hidden library methods, over the files NAOqi finds by name."""

    def __init__(self, files, refuses=()):
        self.files = files  # name -> text
        self.refuses = set(refuses)
        self.entries: dict = {}
        self.map: set = set()
        self.loaded: list[str] = []

    def _loadPostureLibraryFromName(self, name):
        self.loaded.append(name)
        if name in self.refuses or name not in self.files:
            self.entries = {}  # a failed load leaves no library
            return False
        self.entries = core.parse(self.files[name])
        return True

    def _getLibrarySize(self):
        return len(self.entries)

    def _generateCartesianMap(self):
        self.map = set(self.entries)  # the entries the family is compared with


def test_the_lying_entries_go_and_the_side_the_robot_sits_down_over_stays():
    entries = core.parse(LIBRARY)
    # 3 and 4 are not upright, but sitting down goes over them; 6 is on a dearer way only
    assert core.to_erase(entries) == [6, 8, 9, 10, 11]


def test_of_two_equally_cheap_routes_the_lower_ids_stay():
    """Sitting down over the left side costs the same as over the right: NAOqi takes the right, the
    lower ids, and only that side stays (the left's entries, kept, make 2.8's Sit fail)."""
    entries = core.parse(
        library(
            (1, "Stand", "Standing", {2: 1, 3: 1}),
            (2, "", "Right", {4: 1}),
            (3, "", "Left", {4: 1}),
            (4, "Sit", "Sitting", {2: 1, 3: 1}),
            (5, "", "LyingLeft", {3: 1}),
        )
    )
    assert core.to_erase(entries) == [3, 5]


def test_the_entry_naoqi_asks_for_by_its_id_stays():
    """NAOqi asks for the left side's first entry, 21007, at each sit-down: without it, 2.1's
    naoqi-bin aborts. It stays as in a NAO's library: a side entry hanging off a sitting one, on
    no route, with its link to the kept one."""
    text = library(
        (1, "Stand", "Standing", {2: 1}),
        (2, "", "Right", {3: 1}),
        (3, "Sit", "Sitting", {2: 1, 4: 1}),
        (4, "", "Sitting", {3: 1, 21007: 1}),
        (21007, "", "Left", {4: 1, 21008: 1}),
        (21008, "", "Left", {21007: 1}),
    )
    assert core.to_erase(core.parse(text)) == [21008]
    written = core.parse(core.rewrite(text)[0])
    assert sorted(written) == [1, 2, 3, 4, 21007]
    assert written[21007].family == "Left"
    assert written[21007].neighbours == [(4, 1.0)]  # its link to 21008, erased, is gone


def test_the_belly_entries_the_family_reading_needs_stay():
    """Six mirrored belly entries stay, whatever their family: without them 2.1's naoqi-bin aborts
    when a client reads the family while the robot sits down. Their siblings go as before."""
    kept = (1003005, 1003006, 1010022, 1010023, 1010024, 1300403)
    text = library(
        (1, "Stand", "Standing", {2: 1}),
        (2, "Sit", "Sitting", {1: 1, 1003006: 1}),
        (1003006, "", "Belly", {2: 1, 1003005: 1, 3006: 1}),
        (1003005, "", "Belly", {1003006: 1}),
        (1010022, "", "Belly", {1010023: 1}),
        (1010023, "", "LyingBelly", {1010024: 1}),
        (1010024, "", "LyingBelly", {1300403: 1}),
        (1300403, "", "Belly", {1010022: 1}),
        (3006, "", "Belly", {1003006: 1}),
    )
    assert core.to_erase(core.parse(text)) == [3006]
    written = core.parse(core.rewrite(text)[0])
    assert sorted(written) == sorted((1, 2, *kept))
    assert written[1003006].family == "Belly"
    assert written[1003006].neighbours == [
        (2, 1.0),
        (1003005, 1.0),
    ]  # 3006, erased, is gone


def test_a_route_is_followed_in_its_direction():
    """A lying entry that only leads to the upright postures is on no route between them."""
    entries = core.parse(
        library(
            (1, "Stand", "Standing", {2: 3}),
            (2, "Sit", "Sitting", {1: 3}),
            (3, "", "Belly", {1: 1, 2: 1}),
        )
    )
    assert core.to_erase(entries) == [3]


def test_a_closed_file_reads_the_same():
    closed = library(
        (1, "Stand", "Standing", {2: 1}), (2, "", "LyingBack", {}), closed=True
    )
    assert core.to_erase(core.parse(closed)) == [2]


def test_the_written_library_has_the_kept_entries_and_no_link_to_an_erased_one():
    text, erased, kept = core.rewrite(LIBRARY)
    entries = core.parse(text)
    assert (erased, kept) == (5, 6)
    assert sorted(entries) == [1, 2, 3, 4, 5, 7]
    assert entries[5].neighbours == [(4, 1.0)]  # its link to 8, erased, is gone
    assert entries[1].neighbours == [(2, 1.0)]
    assert "<postures><count>6</count>" in text
    assert core.to_erase(entries) == []  # nothing lying is left to erase


def test_the_side_the_robot_sits_down_over_keeps_its_family():
    """A NAO reads a side family while it sits down: the kept entries are written as they were."""
    entries = core.parse(core.rewrite(LIBRARY)[0])
    before = core.parse(LIBRARY)
    assert {i: e.family for i, e in entries.items()} == {
        i: before[i].family for i in entries
    }
    assert entries[3].family == entries[4].family == "Right"
    assert (entries[1].name, entries[5].name, entries[7].name) == (
        "Stand",
        "Sit",
        "Crouch",
    )


def test_the_written_library_is_in_naoqis_format():
    """NAOqi's reader wants each type declared on its first element, an unnamed entry's name in
    long form, and the file's own header."""
    # the first entry, which declares the types, is a lying one here: it is erased
    source = library(
        (9, "", "LyingBack", {1: 1}),
        (1, "Stand", "Standing", {9: 1, 2: 1}),
        (2, "", "Standing", {1: 1}),
    )
    source = source.replace(
        "<item><first>9", '<item class_id="1" tracking_level="0"><first>9', 1
    )
    source = source.replace(
        "<item><postureIndex>1<",
        '<item class_id="4" tracking_level="0"><postureIndex>1<',
        1,
    )
    text, erased, kept = core.rewrite(source)
    assert (erased, kept) == (1, 2)
    assert text.startswith(source[: source.index("<boost_serialization")])
    assert '<item class_id="1" tracking_level="0"><first>1</first>' in text
    assert '<item class_id="4" tracking_level="0"><postureIndex>2<' in text
    assert "<name></name>" in text and "/>" not in text


def test_install_has_naoqi_load_the_written_library():
    files = {core.SUITE_FILE: LIBRARY}
    posture = Posture(files)
    assert core.install(posture, LIBRARY, files.__setitem__) == [5, 6]
    assert posture.loaded == [core.FILE]
    assert sorted(posture.entries) == [1, 2, 3, 4, 5, 7]
    # a load leaves the map the family is read from as it was: the family would read empty
    assert posture.map == {1, 2, 3, 4, 5, 7}


def test_install_twice_gives_the_same_library():
    files = {core.SUITE_FILE: LIBRARY}
    posture = Posture(files)
    core.install(posture, LIBRARY, files.__setitem__)
    assert core.install(posture, LIBRARY, files.__setitem__) == [5, 6]
    assert sorted(posture.entries) == [1, 2, 3, 4, 5, 7]


def test_a_library_naoqi_does_not_load_fails_with_the_suites_loaded_back():
    """A failed load leaves ALRobotPosture with no library at all: the robot could not move."""
    files = {core.SUITE_FILE: LIBRARY}
    posture = Posture(files, refuses=[core.FILE])
    with pytest.raises(core.LibraryError, match="did not load"):
        core.install(posture, LIBRARY, files.__setitem__)
    assert posture.loaded == [core.FILE, core.SUITE_FILE]
    assert len(posture.entries) == 11
    assert len(posture.map) == 11


@pytest.mark.parametrize(
    "text", ["", "<postures>", "<a><postures></postures></a>", "not xml"]
)
def test_an_unreadable_library_is_an_error(text):
    with pytest.raises(core.LibraryError):
        core.parse(text)
