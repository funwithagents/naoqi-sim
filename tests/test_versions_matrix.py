"""The pages that say what each NAOqi version has stay true to the code.

`docs/reference/versions-and-robots.md` is the user's matrix, `specs/_versions.md` the contributor's
map (specs/_versions.md). Both are written by hand; these tests hold their facts to `config.py`, the
touch input, the controls and the specs' frontmatter, so a change to one fails until the page follows.
"""

import re
from pathlib import Path
from typing import Any

import pytest

from naoqi_sim.config import (
    ROBOT_POSTURES,
    ROBOTS,
    WITHOUT_YET,
    ConfigError,
    NaoqiSimConfig,
)
from naoqi_sim.controls import STOP_GESTURE_VERSIONS
from naoqi_sim.touch_input import ROBOT_SENSORS

ROOT = Path(__file__).resolve().parent.parent
MATRIX_PAGE = ROOT / "docs" / "reference" / "versions-and-robots.md"
VERSIONS_SPEC = ROOT / "specs" / "_versions.md"
VERSIONS = tuple(ROBOTS)
NOT_YET = "*not yet*"

# Each `WITHOUT_YET` feature: the matrix rows it empties, and the config fields that ask for it.
FEATURES: dict[str, tuple[tuple[str, ...], tuple[dict[str, Any], ...]]] = {
    "window": (("The 3D window",), ({"viewer": {"headless": False}},)),
    "render": (
        ("Cameras from the 3D scene", "Faces and objects placed in the scene"),
        (
            {"video_input": {"top": {"source": "render"}}},
            {"video_input": {"bottom": {"source": "render"}}},
        ),
    ),
}


def _between(text: str, marker: str) -> str:
    match = re.search(rf"<!-- {marker} -->\n(.*?)<!-- /{marker} -->", text, re.DOTALL)
    assert match, f"no <!-- {marker} --> block in the page"
    return match.group(1)


def _table(block: str) -> list[list[str]]:
    rows = [line for line in block.strip().splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows[2:]]


def _matrix() -> dict[str, dict[str, str]]:
    """The matrix's rows: the feature's label → {NAOqi version: cell}."""
    block = _between(MATRIX_PAGE.read_text(encoding="utf-8"), "matrix")
    header = block.strip().splitlines()[0]
    columns = [cell.strip().split(" ")[0] for cell in header.strip("|").split("|")[1:]]
    assert columns == list(VERSIONS), (
        f"the matrix's columns are {columns}, the versions {VERSIONS}"
    )
    return {row[0]: dict(zip(VERSIONS, row[1:], strict=True)) for row in _table(block)}


def _row(matrix: dict[str, dict[str, str]], label: str) -> dict[str, str]:
    found = [cells for name, cells in matrix.items() if name.startswith(label)]
    assert len(found) == 1, f"one matrix row should start with {label!r}"
    return found[0]


def _robot_type(version: str) -> str:
    return ROBOTS[version][0][0]


def test_the_matrix_says_not_yet_exactly_where_a_version_lacks_a_feature():
    matrix = _matrix()
    for feature, (labels, _) in FEATURES.items():
        for label in labels:
            for version, cell in _row(matrix, label).items():
                lacks = feature in WITHOUT_YET.get(version, ())
                assert cell.startswith(NOT_YET) == lacks, (
                    f"{label!r} on {version}: {cell!r}, but WITHOUT_YET says "
                    + ("it is not there yet" if lacks else "it is there")
                )


def test_every_feature_a_version_lacks_is_in_the_matrix():
    unknown = {f for features in WITHOUT_YET.values() for f in features} - set(FEATURES)
    assert not unknown, (
        f"add a matrix row and its config fields to FEATURES for: {sorted(unknown)}"
    )


def test_the_matrix_gives_each_robot_its_postures_sensors_and_gesture():
    matrix = _matrix()
    postures = _row(matrix, "Postures at start")
    sensors = _row(matrix, "Touch sensors")
    gesture = _row(matrix, "Gesture that stops an activity")
    for version in VERSIONS:
        robot = _robot_type(version)
        assert postures[version] == ", ".join(ROBOT_POSTURES[robot]), version
        assert sensors[version] == str(len(ROBOT_SENSORS[robot])), version
        has_gesture = version in STOP_GESTURE_VERSIONS
        assert gesture[version].startswith(NOT_YET) != has_gesture, version


def test_the_versions_table_names_the_robots_each_version_runs():
    section = MATRIX_PAGE.read_text(encoding="utf-8").split("## The versions\n", 1)[1]
    rows = _table(section.split("\n## ", 1)[0])
    robots = {".".join(row[0].split(".")[:2]): row[1] for row in rows}
    assert set(robots) == set(ROBOTS)
    for version, pairs in ROBOTS.items():
        cell = robots[version]
        for kind, robot_version in pairs:
            name = (
                "NAO " + robot_version.upper()
                if kind == "nao"
                else f"Pepper {robot_version}"
            )
            assert name in cell, f"NAOqi {version} runs a {name}: {cell!r}"


def _refused_keys(version: str, feature: str) -> set[str]:
    keys = set()
    for fields in FEATURES[feature][1]:
        with pytest.raises(ConfigError) as info:
            NaoqiSimConfig.from_dict({"naoqi": {"version": version}, **fields})
        assert f"not on NAOqi {version} yet" in str(info.value)
        assert info.value.key
        keys.add(info.value.key)
    return keys


def test_the_refused_fields_table_is_what_a_config_refuses():
    block = _between(MATRIX_PAGE.read_text(encoding="utf-8"), "refused")
    listed = {
        (row[0], key.strip(" `")) for row in _table(block) for key in row[1].split(",")
    }
    refused = {
        (version, key)
        for version, features in WITHOUT_YET.items()
        for feature in features
        for key in _refused_keys(version, feature)
    }
    assert listed == refused


def _frontmatter_paths(spec: Path) -> set[str]:
    text = spec.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    return (
        set(re.findall(r"^\s+-\s+(\S+)$", match.group(1), re.MULTILINE))
        if match
        else set()
    )


def test_each_versions_spec_list_is_the_specs_that_govern_its_image():
    text = VERSIONS_SPEC.read_text(encoding="utf-8")
    for version in VERSIONS:
        recipe = {
            f"docker/naoqi/entrypoint-{version}.sh",
            f"docker/naoqi/Dockerfile.naoqi-{version}",
        }
        governing = {
            spec.relative_to(VERSIONS_SPEC.parent).as_posix()
            for spec in sorted(VERSIONS_SPEC.parent.rglob("*.md"))
            if _frontmatter_paths(spec) & recipe
        }
        line = re.search(rf"<!-- versions-specs:{re.escape(version)} -->\n(.*)", text)
        assert line, f"no spec list for {version} in specs/_versions.md"
        listed = set(re.findall(r"\]\(([^)]+\.md)\)", line.group(1)))
        assert listed == governing, (
            f"{version}: listed but not naming its entrypoint {sorted(listed - governing)}, "
            f"naming it but not listed {sorted(governing - listed)}"
        )
