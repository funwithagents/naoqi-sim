# -*- coding: utf-8 -*-
"""The posture library without its lying entries (specs/services/posture-library.md).

ALRobotPosture names the robot's posture family after the nearest entry of its posture library. On
the desktop NAOqi the comparison leaves the torso's tilt out, so a lying entry comes nearest to a
standing robot in the middle of a gesture. The sim cannot lie down, so naoqi-sim writes a library
without the entries only the lying postures use, and has ALRobotPosture load it once NAOqi has
booted: the family then never names a lying one.

Python 2.7, as everything that runs inside NAOqi; no NAOqi import, so the host tests run it."""
import heapq
import re
import xml.etree.ElementTree as ElementTree

NAME = "_NaoqiSimPostureLibrary"
STATUS_KEY = "NaoqiSim/PostureLibrary"
# The families of a robot on its feet or sitting: the ones the fall recovery does not take for a fall.
UPRIGHT = frozenset(["Standing", "Sitting", "SittingOnChair", "Crouching"])
ROOT_END = "</boost_serialization>"
FILE = "naoqi_sim_postures.xml"  # our library, written beside the suite's
SUITE_FILE = "postures_naoh25.xml"  # a NAO's (every robot naoqi-sim runs has a NAO H25's body)
# The entry NAOqi asks for by its id at each sit-down, whatever the library holds: the first of the
# left side. Left out, both versions log that it is not in the library, and 2.1's naoqi-bin then
# aborts two sit-downs in three (free(): invalid size; measured Dec 4, 2026). Kept, as it is.
ASKED_BY_NAOQI = frozenset([21007])
# The mirrored belly entries ALRobotPosture's family reading needs: left out, 2.1's naoqi-bin aborts
# (free(): invalid size, in determineNearestPosturesCartesian) when a client reads the family while
# the robot sits down, one sit-down in two; kept, none in 160, the family never read as lying
# (measured on CI, Dec 10, 2026). Not on a route between the upright postures.
READ_BY_THE_FAMILY = frozenset([1003005, 1003006, 1010022, 1010023, 1010024, 1300403])
ALWAYS_KEPT = ASKED_BY_NAOQI | READ_BY_THE_FAMILY


class LibraryError(Exception):
    pass


class Entry(object):
    def __init__(self, id, name, family, neighbours):
        self.id = id
        self.name = name  # "" for an entry that is only a step of a route
        self.family = family
        self.neighbours = neighbours  # [(id, cost)]: the entries a move can go to from here


def _tree(text):
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        # NAOqi's files end without closing their root element
        try:
            root = ElementTree.fromstring(text + ROOT_END)
        except ElementTree.ParseError as e:
            raise LibraryError("the posture library is not readable: %s" % e)
    postures = root.find("postures")
    if postures is None or postures.find("item") is None:
        raise LibraryError("the posture library has no postures")
    return root, postures


def parse(text):
    """The entries of a posture library file, by id."""
    root, postures = _tree(text)
    entries = {}
    for item in postures.findall("item"):
        second = item.find("second")
        neighbours = second.find("neighbours")
        entries[int(second.findtext("id"))] = Entry(
            int(second.findtext("id")), (second.findtext("name") or "").strip(),
            (second.findtext("familyName") or "").strip(),
            [(int(n.findtext("postureIndex")), float(n.findtext("cost")))
             for n in (neighbours.findall("item") if neighbours is not None else [])])
    return entries


def _costs(entries, links, start):
    """The cheapest cost from start to every entry it reaches, over links[id] = [(id, cost)]."""
    costs = {start: 0.0}
    queue = [(0.0, start)]
    while queue:
        cost, at = heapq.heappop(queue)
        if cost > costs[at]:
            continue
        for to, step in links.get(at, ()):
            if to in entries and cost + step < costs.get(to, float("inf")):
                costs[to] = cost + step
                heapq.heappush(queue, (cost + step, to))
    return costs


def _route(entries, start, to_end):
    """The cheapest route from start to the entry `to_end` holds the costs to; where several cost
    the same, the lowest id at each step."""
    route = [start]
    at = start
    while to_end[at] > 0:
        at = min(to for to, step in entries[at].neighbours
                 if to in to_end and abs(step + to_end[to] - to_end[at]) < 1e-9)
        route.append(at)
    return route


def to_erase(entries):
    """The ids to erase, sorted: the entries of a family that is not upright, but the ones the
    route between two named upright postures goes through (sitting down goes over a side).
    Sitting down over the left side costs the same as over the right; NAOqi takes the right, the
    lower ids, and the left's entries, kept, make 2.8's Sit fail half the time (measured)."""
    backward = {}
    for e in entries.values():
        for to, cost in e.neighbours:
            backward.setdefault(to, []).append((e.id, cost))
    named = [e.id for e in entries.values() if e.name and e.family in UPRIGHT]
    on_a_route = set()
    for b in named:
        to_b = _costs(entries, backward, b)
        for a in named:
            if a != b and a in to_b:
                on_a_route.update(_route(entries, a, to_b))
    return sorted(i for i, e in entries.items()
                  if e.family not in UPRIGHT and i not in on_a_route and i not in ALWAYS_KEPT)


def _typed(root):
    """The elements that open a type of the archive, in the file's order: [((parent tag, tag), element)].
    The archive declares each type (class_id, tracking_level, version) on its first element."""
    found = []

    def walk(element):
        for child in element:
            found.append(((element.tag, child.tag), child))
            walk(child)

    walk(root)
    return found


def rewrite(text):
    """The library file without its lying entries: (text, erased, kept). The erased entries and
    every link to them are left out; the kept entries keep their family, the side the robot sits
    down over reading a side as on a NAO."""
    root, postures = _tree(text)
    entries = parse(text)
    erase = set(to_erase(entries))
    declared = {}
    for key, element in _typed(root):
        if element.attrib and key not in declared:
            declared[key] = dict(element.attrib)
    kept = 0
    for item in postures.findall("item"):
        second = item.find("second")
        entry = entries[int(second.findtext("id"))]
        if entry.id in erase:
            postures.remove(item)
            continue
        kept += 1
        neighbours = second.find("neighbours")
        if neighbours is not None:
            for link in neighbours.findall("item"):
                if int(link.findtext("postureIndex")) in erase:
                    neighbours.remove(link)
            neighbours.find("count").text = str(len(neighbours.findall("item")))
    postures.find("count").text = str(kept)
    # each type declared on its first element again, where an erased one carried it
    seen = set()
    for key, element in _typed(root):
        if key in declared and key not in seen:
            seen.add(key)
            element.attrib.update(declared[key])
    body = ElementTree.tostring(root)
    if not isinstance(body, str):  # bytes on the host tests' Python 3
        body = body.decode("utf-8")
    # NAOqi's reader does not take an empty element's short form (<name />): an unnamed entry
    body = re.sub(r"<(\w+)([^<>]*?)\s*/>", r"<\1\2></\1>", body)
    header = text[:text.index("<boost_serialization")]
    return header + body + "\n", len(erase), kept


def install(posture, text, write):
    """Has a running ALRobotPosture load the library of `text` without its lying entries, written
    with write(file name, text) beside the suite's. Returns [erased, kept]. Raises
    LibraryError when NAOqi does not load it, the suite's own library loaded back."""
    ours, erased, kept = rewrite(text)
    write(FILE, ours)
    loaded = posture._loadPostureLibraryFromName(FILE)
    size = posture._getLibrarySize()
    if not loaded or size != kept:
        posture._loadPostureLibraryFromName(SUITE_FILE)  # a failed load leaves 2.1 no library at all
        posture._generateCartesianMap()
        raise LibraryError("ALRobotPosture did not load %s: %s, %d entries for %d" % (FILE, loaded, size, kept))
    # the family is read from a map of the library's shapes, which a load leaves as it was: without
    # this the nearest shape is still a left-out entry's, and the family reads empty
    posture._generateCartesianMap()
    return [erased, kept]


def folder(naoqi_home):
    """The suite's posture libraries: the one folder where both versions' ALRobotPosture finds a
    library by name (2.1 also looks in the user's data folder, 2.8 does not: measured)."""
    return naoqi_home + "/share/naoqi/robot_posture"


def status(erased, kept):
    return "erased %d, kept %d" % (erased, kept)
