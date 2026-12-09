"""The NaoqiSim status service's shared logic: what it publishes in ALMemory and when it is ready."""

import naoqi_sim_status_core as core
import pytest

# Code that runs in the Linux containers: its tests skip on Windows (tests/conftest.py).
pytestmark = pytest.mark.container_code


class FakeMemory:
    """Records insertData/raiseEvent as the real ALMemory would see them."""

    def __init__(self):
        self.data: dict[str, object] = {}
        self.events: list[tuple[str, object]] = []

    def insert(self, key, value):
        self.data[key] = value

    def raise_event(self, key, value):
        self.data[key] = value
        self.events.append((key, value))


ENV = {
    "NAOQI_SIM_VERSION": "0.3.1",
    "NAOQI_SIM_NAOQI_VERSION": "2.8.7.4",
    "NAOQI_SIM_LOOPBACK_9559": "naoqi",
}


def test_publishes_versions_and_idle_sources_at_load():
    memory = FakeMemory()
    status = core.Status(memory.insert, memory.raise_event, env=ENV)

    assert status.version == "0.3.1"
    assert status.naoqi_version == "2.8.7.4"
    assert memory.data == {
        "NaoqiSim/Version": "0.3.1",
        "NaoqiSim/NaoqiVersion": "2.8.7.4",
        "NaoqiSim/Ready": 0,
        "NaoqiSim/Camera/Source": "none",
        "NaoqiSim/Camera/Top/Source": "none",
        "NaoqiSim/Camera/Bottom/Source": "none",
        "NaoqiSim/Audio/Source": "none",
        "NaoqiSim/Audio/Channels": "none",
        "NaoqiSim/Perception/Source": "none",
        "NaoqiSim/Perception/Stubs": "",
        "NaoqiSim/SpeechRecognition/Source": "none",
        "NaoqiSim/System/Source": "none",
        "NaoqiSim/Loopback9559": "naoqi",
    }


@pytest.mark.parametrize(
    ("set_by_entrypoint", "published"),
    [("naoqi", "naoqi"), ("gateway", "gateway"), (None, "unknown")],
)
def test_publishes_what_robot_software_reaches_on_the_loopback(
    set_by_entrypoint, published
):
    env = {**ENV, "NAOQI_SIM_LOOPBACK_9559": set_by_entrypoint or ""}
    memory = FakeMemory()
    core.Status(memory.insert, memory.raise_event, env=env)
    assert memory.data["NaoqiSim/Loopback9559"] == published


def test_versions_default_when_the_image_sets_none():
    assert core.versions({}) == ("dev", "unknown")
    assert core.versions({"NAOQI_SIM_VERSION": "", "NAOQI_SIM_NAOQI_VERSION": ""}) == (
        "dev",
        "unknown",
    )


def test_not_ready_until_set_ready_then_the_event_is_raised():
    memory = FakeMemory()
    status = core.Status(memory.insert, memory.raise_event, env=ENV)
    assert status.ready is False
    assert memory.events == [("NaoqiSim/Ready", 0)]

    status.set_ready()

    assert status.ready is True
    assert memory.data["NaoqiSim/Ready"] == 1
    assert memory.events[-1] == ("NaoqiSim/Ready", 1)


V5_MODEL = """<?xml version="1.0" encoding="UTF-8" ?>
<ModulePreference name="aldebaran-robotics.com@Device_Head">
    <Preference name="Key3" memoryName="RobotConfig/Head/BaseVersion" description="" value="V5.0" type="string" /> <!-- deprecated use RobotConfig/Head/Version -->
    <Preference name="Key11" memoryName="RobotConfig/Body/Device/LeftArm/Version" description="" value="3" type="string" /> <!-- -1 no arm, 2 extended arm V3.3 -->
    <Preference name="Key13" memoryName="RobotConfig/Body/Version" description="" value="5.0.0" type="string" />
    <Preference name="Key15" memoryName="RobotConfig/Body/Type" description="" value="Nao" type="string" />
    <!-- <Preference memoryName="RobotConfig/Body/Color" description="" value="Blue" type="string" /> -->
</ModulePreference>
"""
# 2.8's model files name no `name` attribute
V6_MODEL = """<ModulePreference>
    <Preference memoryName="RobotConfig/Body/Version" description="" value="6.0.0" type="string" />
    <Preference memoryName="RobotConfig/Body/Type" description="" value="Nao" type="string" />
</ModulePreference>
"""


@pytest.mark.parametrize(
    ("model", "keys"),
    [
        (
            V5_MODEL,
            {
                "RobotConfig/Head/BaseVersion": "V5.0",
                "RobotConfig/Body/Device/LeftArm/Version": "3",
                "RobotConfig/Body/Version": "5.0.0",
                "RobotConfig/Body/Type": "Nao",
            },
        ),
        (
            V6_MODEL,
            {"RobotConfig/Body/Version": "6.0.0", "RobotConfig/Body/Type": "Nao"},
        ),
    ],
)
def test_publishes_the_robots_own_keys_from_its_model_file(tmp_path, model, keys):
    path = tmp_path / "model.xml"
    path.write_text(model)
    memory = FakeMemory()
    core.Status(
        memory.insert,
        memory.raise_event,
        env={**ENV, "NAOQI_SIM_ROBOT_MODEL_FILE": str(path)},
    )
    robot = {k: v for k, v in memory.data.items() if not k.startswith("NaoqiSim/")}
    assert (
        robot == keys
    )  # as a robot's: under their own names, commented entries left out


def test_without_a_model_file_no_robot_key_is_published(tmp_path):
    for env in (ENV, {**ENV, "NAOQI_SIM_ROBOT_MODEL_FILE": str(tmp_path / "gone.xml")}):
        memory = FakeMemory()
        core.Status(memory.insert, memory.raise_event, env=env)
        assert all(key.startswith("NaoqiSim/") for key in memory.data)


# Aldebaran's V5 file has the head's colour only; a NAO publishes both (measured on a red V5)
V5_COLOURED_MODEL = """<ModulePreference>
    <Preference memoryName="RobotConfig/Body/Version" description="" value="5.0.0" type="string" />
    <Preference memoryName="RobotConfig/Head/Color" description="" value="RedP185C" type="string" />
    <Preference memoryName="RobotConfig/Head/Device/Micro/Version" description="" value="2" type="string" />
</ModulePreference>
"""


def published(tmp_path, model, **env):
    path = tmp_path / "model.xml"
    path.write_text(model)
    memory = FakeMemory()
    core.Status(
        memory.insert,
        memory.raise_event,
        env={**ENV, "NAOQI_SIM_ROBOT_MODEL_FILE": str(path), **env},
    )
    return {k: v for k, v in memory.data.items() if not k.startswith("NaoqiSim/")}


def test_the_robot_s_colour_is_published_in_both_keys_in_place_of_the_file_s(tmp_path):
    blue = published(tmp_path, V5_COLOURED_MODEL, NAOQI_SIM_ROBOT_COLOR="blue")
    assert blue == {
        "RobotConfig/Body/Version": "5.0.0",
        "RobotConfig/Head/Device/Micro/Version": "2",
        "RobotConfig/Body/Color": "Blue",
        "RobotConfig/Head/Color": "Blue",  # not the file's RedP185C
    }
    red = published(tmp_path, V5_COLOURED_MODEL, NAOQI_SIM_ROBOT_COLOR="red")
    assert red["RobotConfig/Body/Color"] == red["RobotConfig/Head/Color"] == "RedP185C"
    # a V6's file has no colour key: both added
    grey = published(tmp_path, V6_MODEL, NAOQI_SIM_ROBOT_COLOR="grey")
    assert grey["RobotConfig/Body/Color"] == grey["RobotConfig/Head/Color"] == "Grey"
    # published with the robot's other keys, before NaoqiSim/Ready is raised
    memory = FakeMemory()
    path = tmp_path / "model.xml"
    path.write_text(V6_MODEL)
    core.Status(
        memory.insert,
        memory.raise_event,
        env={
            **ENV,
            "NAOQI_SIM_ROBOT_MODEL_FILE": str(path),
            "NAOQI_SIM_ROBOT_COLOR": "grey",
        },
    )
    keys = list(memory.data)
    assert keys.index("RobotConfig/Body/Color") < keys.index("NaoqiSim/Ready")


@pytest.mark.parametrize(
    "env", [{}, {"NAOQI_SIM_ROBOT_COLOR": ""}, {"NAOQI_SIM_ROBOT_COLOR": "purple"}]
)
def test_without_a_known_colour_the_model_file_s_keys_stay_as_they_are(tmp_path, env):
    assert published(tmp_path, V5_COLOURED_MODEL, **env) == {
        "RobotConfig/Body/Version": "5.0.0",
        "RobotConfig/Head/Color": "RedP185C",
        "RobotConfig/Head/Device/Micro/Version": "2",
    }


PEPPER_MODEL = """<ModulePreference>
    <Preference memoryName="RobotConfig/Body/Type" description="" value="Juliette" type="string" />
    <Preference memoryName="RobotConfig/Body/Color" description="" value="0" type="string" />
    <Preference memoryName="RobotConfig/Head/Color" description="" value="0" type="string" />
</ModulePreference>
"""


def test_a_peppers_colour_keys_stay_as_its_model_file_has_them(tmp_path):
    """White has no name in NAOqi's naming yet: the file's own value is published."""
    pepper = published(tmp_path, PEPPER_MODEL, NAOQI_SIM_ROBOT_COLOR="white")
    assert pepper["RobotConfig/Body/Type"] == "Juliette"
    assert pepper["RobotConfig/Body/Color"] == "0"
    assert pepper["RobotConfig/Head/Color"] == "0"


PEPPER_VERSIONS_MODEL = """<ModulePreference>
    <Preference memoryName="RobotConfig/Head/Version" description="" value="1.1.1" type="string" />
    <Preference memoryName="RobotConfig/Body/Version" description="" value="1.1.0" type="string" />
</ModulePreference>
"""


def test_a_value_read_on_a_real_robot_replaces_its_model_file_s(tmp_path):
    """A real Pepper 1.8a's body says 1.7.1 where JULIETTEY20B2C.xml says 1.1.0; its head is the
    file's. The same keys in another model file stay as that file has them."""
    pepper = tmp_path / "JULIETTEY20B2C.xml"
    pepper.write_text(PEPPER_VERSIONS_MODEL)
    memory = FakeMemory()
    core.Status(
        memory.insert,
        memory.raise_event,
        env={**ENV, "NAOQI_SIM_ROBOT_MODEL_FILE": str(pepper)},
    )
    assert memory.data["RobotConfig/Body/Version"] == "1.7.1"
    assert memory.data["RobotConfig/Head/Version"] == "1.1.1"
    other = published(tmp_path, PEPPER_VERSIONS_MODEL)  # model.xml: no measured values
    assert other["RobotConfig/Body/Version"] == "1.1.0"


def test_every_colour_the_config_takes_has_a_naoqi_name():
    from naoqi_sim.config import ROBOT_COLORS

    taken = {
        color
        for (kind, _), colors in ROBOT_COLORS.items()
        if kind == "nao"
        for color in colors
    }
    assert taken == set(core.COLORS)
    # A Pepper's white has no name yet: its model file's own value stays (config.md).
    assert ROBOT_COLORS[("pepper", "1.8")] == ("white",)
    assert "white" not in core.COLORS
