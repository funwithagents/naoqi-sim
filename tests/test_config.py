import json
import re
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest

import naoqi_sim.config as config_module
from naoqi_sim.config import (
    LANGUAGES,
    SPEECH_LANGUAGES,
    AudioInputSettings,
    AudioOutputSettings,
    CameraSettings,
    ConfigError,
    ControlsSettings,
    EngagementZonesSettings,
    NaoqiSettings,
    NaoqiSimConfig,
    PerceptionSettings,
    Ports,
    RobotSettings,
    SetupSettings,
    SpeechRecognitionSettings,
    VideoInputSettings,
    ViewerSettings,
)

CI_CONFIG = Path(__file__).resolve().parent.parent / "examples" / "configs" / "ci.json"


def on(version: str, **blocks) -> dict:
    """A config's data naming its NAOqi version, as every config must."""
    return {"naoqi": {"version": version}, **blocks}


def load(data: dict) -> NaoqiSimConfig:
    """`data` as a config on NAOqi 2.1, unless it names its own `naoqi` block."""
    return NaoqiSimConfig.from_dict({**on("2.1"), **data})


def defaults(version: str = "2.1") -> NaoqiSimConfig:
    return NaoqiSimConfig(naoqi=NaoqiSettings(version=version))  # type: ignore[arg-type]


def error_for(data) -> ConfigError:
    with pytest.raises(ConfigError) as info:
        load(data)
    return info.value


def test_a_config_must_name_its_naoqi_version():
    with pytest.raises(ConfigError) as missing:
        NaoqiSimConfig.from_dict({})
    assert missing.value.key == "naoqi" and "2.1" in missing.value.message
    with pytest.raises(ConfigError) as no_version:
        NaoqiSimConfig.from_dict({"naoqi": {"ready_timeout_s": 60}})
    assert no_version.value.key == "naoqi.version"
    with pytest.raises(TypeError):
        NaoqiSimConfig()  # type: ignore[call-arg]


def test_a_config_naming_only_its_naoqi_version_is_the_defaults():
    config = NaoqiSimConfig.from_dict(on("2.1"))

    assert config == defaults()
    assert config.naoqi.version == "2.1" and config.naoqi.ready_timeout_s == 240.0
    assert config.robot == RobotSettings(type="nao", version="v5", color="red")
    assert config.setup.available_languages == ("English", "French")
    assert config.setup.language == "English"
    # a NAO whose Life does not start at boot, at rest
    assert config.setup == SetupSettings(
        posture="crouch", stiffness_on=False, life_on=False
    )
    assert config.audio_output.mode == "play"
    assert config.audio_input.source == "none"
    assert config.video_input == VideoInputSettings(
        top=CameraSettings(source="none", fps=15, device=0, width=1280, height=720),
        bottom=CameraSettings(source="none", fps=15, device=0, width=1280, height=720),
    )
    # no window, no camera rendered: nothing that needs the viewer
    assert config.viewer == ViewerSettings(headless=True, scene="empty", variant="auto")


@pytest.mark.parametrize(
    ("naoqi", "robot", "runs"),
    [
        ("2.1", {}, ("nao", "v5")),
        ("2.1", {"type": "nao"}, ("nao", "v5")),
        ("2.1", {"version": "v4"}, ("nao", "v4")),
        ("2.1", {"type": "nao", "version": "v5"}, ("nao", "v5")),
        ("2.5", {}, ("pepper", "1.8")),
        ("2.5", {"type": "pepper"}, ("pepper", "1.8")),
        ("2.5", {"version": "1.8"}, ("pepper", "1.8")),
        ("2.8", {}, ("nao", "v6")),
        ("2.8", {"version": "v6"}, ("nao", "v6")),
        ("2.8", {"type": None, "version": None}, ("nao", "v6")),
    ],
)
def test_each_naoqi_version_has_a_default_robot_and_the_robots_it_runs(
    naoqi, robot, runs
):
    config = NaoqiSimConfig.from_dict(on(naoqi, robot=robot))
    assert (config.robot.type, config.robot.version) == runs
    # the config always names both, so its JSON does too and reads back equal
    assert config.to_dict()["robot"] == {
        "type": runs[0],
        "version": runs[1],
        "color": {"v4": "orange", "v5": "red", "v6": "grey", "1.8": "white"}[
            runs[1]
        ],  # its default
        "name": "nao",  # a new NAO's
    }
    assert NaoqiSimConfig.from_dict(config.to_dict()) == config


@pytest.mark.parametrize(
    ("naoqi", "robot", "key", "runs"),
    [
        ("2.8", {"version": "v5"}, "robot.version", "nao v6"),
        ("2.1", {"version": "v6"}, "robot.version", "nao v5, nao v4"),
        ("2.1", {"version": "V5"}, "robot.version", "nao v5, nao v4"),
        ("2.8", {"type": "pepper"}, "robot.type", "nao v6"),
        ("2.5", {"type": "nao"}, "robot.type", "pepper 1.8"),
        ("2.5", {"version": "v6"}, "robot.version", "pepper 1.8"),
        ("2.1", {"type": "romeo"}, "robot.type", None),
        ("2.1", {"version": 5}, "robot.version", None),
        ("2.1", {"model": "nao-v5"}, "robot", None),
    ],
)
def test_a_robot_its_naoqi_does_not_run_is_refused_naming_those_it_runs(
    naoqi, robot, key, runs
):
    with pytest.raises(ConfigError) as info:
        NaoqiSimConfig.from_dict(on(naoqi, robot=robot))
    assert info.value.key == key
    if runs:
        assert f"NAOqi {naoqi}" in info.value.message and runs in info.value.message


def test_missing_fields_keep_their_defaults_in_a_partial_block():
    config = NaoqiSimConfig.from_dict(
        {"naoqi": {"version": "2.8"}, "viewer": {"scene": "table"}}
    )

    assert config.naoqi == NaoqiSettings(version="2.8", ready_timeout_s=240.0)
    assert config.viewer == ViewerSettings(headless=True, scene="table")


def test_to_dict_reads_back_to_an_equal_config(tmp_path):
    config = NaoqiSimConfig.from_dict(
        {
            "naoqi": {"version": "2.8", "ready_timeout_s": 60},
            "robot": {"type": "nao", "version": "v6"},
            "setup": {
                "available_languages": ["French", "English"],
                "language": "French",
            },
            "audio_output": {"mode": "record", "record": str(tmp_path / "out.wav")},
            "audio_input": {"source": "fake", "mono": "silence"},
            "video_input": {
                "top": {
                    "source": "webcam",
                    "fps": 30,
                    "device": 1,
                    "width": 640,
                    "height": 480,
                },
                "bottom": {"source": "render", "fps": 5},
            },
            "viewer": {"headless": True, "scene": "table", "variant": "placeholder"},
            "perception": {"enabled": False},
            "speech_recognition": {"enabled": False},
        }
    )

    data = config.to_dict()
    assert json.loads(json.dumps(data)) == data
    assert NaoqiSimConfig.from_dict(data) == config


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"naoqi": {"version": "2.6"}}, "naoqi.version"),
        ({"naoqi": {"version": 2.1}}, "naoqi.version"),
        ({"naoqi": {"version": "2.1", "ready_timeout_s": 0}}, "naoqi.ready_timeout_s"),
        (
            {"naoqi": {"version": "2.1", "ready_timeout_s": True}},
            "naoqi.ready_timeout_s",
        ),
        ({"setup": {"available_languages": []}}, "setup.available_languages"),
        ({"setup": {"available_languages": "English"}}, "setup.available_languages"),
        (
            {"setup": {"available_languages": ["English", 2]}},
            "setup.available_languages",
        ),
        (
            {"setup": {"available_languages": ["English", "Klingon"]}},
            "setup.available_languages",
        ),
        (
            {"setup": {"available_languages": ["English", "French", "French"]}},
            "setup.available_languages",
        ),
        ({"setup": {"language": "German"}}, "setup.language"),  # not installed
        ({"speech": {"languages": ["English"]}}, None),  # the block is gone
        # the robot block is which robot it is: its languages and state moved to `setup`
        ({"robot": {"language": "French"}}, "robot"),
        ({"robot": {"posture": "crouch"}}, "robot"),
        # the robot's name is its hostname: one label
        ({"robot": {"name": ""}}, "robot.name"),
        ({"robot": {"name": "my robot"}}, "robot.name"),
        ({"robot": {"name": "-nao"}}, "robot.name"),
        ({"robot": {"name": "x" * 64}}, "robot.name"),
        ({"robot": {"name": 7}}, "robot.name"),
        ({"robot": {"color": 7}}, "robot.color"),
        ({"audio_output": {"mode": "loud"}}, "audio_output.mode"),
        ({"audio_output": {"latency": "tiny"}}, "audio_output.latency"),
        ({"audio_output": {"latency": 0}}, "audio_output.latency"),
        ({"audio_output": {"latency": True}}, "audio_output.latency"),
        ({"audio_input": {"mono": "left"}}, "audio_input.mono"),
        ({"video_input": {"top": {"device": -1}}}, "video_input.top.device"),
        ({"video_input": {"bottom": {"device": 1.5}}}, "video_input.bottom.device"),
        ({"video_input": {"top": {"width": 0}}}, "video_input.top.width"),
        ({"video_input": {"top": {"height": 8193}}}, "video_input.top.height"),
        ({"video_input": {"bottom": {"width": 1280.0}}}, "video_input.bottom.width"),
        # one webcam feeding both cameras is one capture: one size
        (
            {
                "video_input": {
                    "top": {"source": "webcam", "device": 0},
                    "bottom": {"source": "webcam", "device": 0, "height": 960},
                }
            },
            "video_input.bottom",
        ),
        ({"video_input": {"bottom": {"source": "lidar"}}}, "video_input.bottom.source"),
        ({"video_input": {"top": "render"}}, "video_input.top"),
        (
            {"video_input": {"source": "render"}},
            "video_input",
        ),  # the old shape: per camera now
        ({"video_input": {"top": {"fps": 0}}}, "video_input.top.fps"),
        ({"video_input": {"bottom": {"fps": 31}}}, "video_input.bottom.fps"),
        ({"video_input": {"top": {"fps": 12.5}}}, "video_input.top.fps"),
        ({"video_input": {"top": {"fps": "15"}}}, "video_input.top.fps"),
        ({"video_input": {"fps": 15}}, "video_input"),  # per camera now
        ({"viewer": {"headless": "yes"}}, "viewer.headless"),
        ({"viewer": {"scene": ""}}, "viewer.scene"),
        ({"viewer": {"variant": "shiny"}}, "viewer.variant"),
        ({"viewer": []}, "viewer"),
    ],
)
def test_a_bad_value_names_its_key_path(data, key):
    assert error_for(data).key == key


@pytest.mark.parametrize(
    "bottom",
    [
        {
            "source": "webcam",
            "device": 1,
            "width": 640,
            "height": 480,
        },  # its own webcam
        {"source": "render", "width": 640, "height": 480},  # not a webcam: not applied
        {
            "source": "webcam",
            "device": 0,
            "width": 1280,
            "height": 720,
        },  # the same size
    ],
)
def test_two_cameras_ask_for_different_sizes_only_of_different_webcams(bottom):
    config = NaoqiSimConfig.from_dict(
        {
            "naoqi": {"version": "2.1"},
            "video_input": {"top": {"source": "webcam", "device": 0}, "bottom": bottom},
        }
    )
    assert config.video_input.top.size == (1280, 720)
    assert config.video_input.bottom.size == (bottom["width"], bottom["height"])


@pytest.mark.parametrize("fps", [1, 30])
def test_the_frame_rate_takes_a_nao_cameras_range(fps):
    assert load({"video_input": {"bottom": {"fps": fps}}}).video_input.rates == {
        "top": 15,
        "bottom": fps,
    }


def test_unknown_keys_are_errors_naming_them():
    e = error_for({"viewer": {"headles": True}})
    assert e.key == "viewer"
    assert "viewer.headles" in str(e)

    assert "camera" in str(error_for({"camera": {}}))


def test_cross_field_requirements():
    assert error_for({"audio_output": {"mode": "record"}}).key == "audio_output.record"
    # A field that does not apply is validated but not required: switching is one word.
    config = load({"audio_output": {"mode": "play", "record": "x.wav"}})
    assert config.audio_output.record == Path("x.wav")
    # The cameras' pictures are drawn in the window: a headless viewer has none.
    assert (
        error_for({"viewer": {"headless": True, "cameras_display": True}}).key
        == "viewer.cameras_display"
    )
    assert (
        error_for({"viewer": {"headless": True, "people_display": True}}).key
        == "viewer.people_display"
    )


def test_the_wav_source_is_gone():
    # Never built, replaced by the fake source: a file that still uses it fails at load.
    assert error_for({"audio_input": {"source": "wav"}}).key == "audio_input.source"
    unknown = error_for({"audio_input": {"wav": "x.wav"}})
    assert unknown.key == "audio_input" and "wav" in str(unknown)
    # The gate's tail went with the gate: the robot hears itself, as a NAO does.
    gate = error_for({"audio_input": {"gate_tail_s": 0.3}})
    assert gate.key == "audio_input" and "gate_tail_s" in str(gate)
    assert load({"audio_input": {"source": "fake"}}).audio_input == (
        AudioInputSettings(source="fake")
    )


def test_every_default_is_declared_once_on_the_dataclass():
    for cls in (
        RobotSettings,
        SetupSettings,
        AudioOutputSettings,
        AudioInputSettings,
        VideoInputSettings,
        ViewerSettings,
        PerceptionSettings,
        SpeechRecognitionSettings,
    ):
        assert cls.from_dict({}) == cls()
        assert {f.name for f in fields(cls)} == set(cls().to_dict())


def test_json_errors(tmp_path):
    with pytest.raises(ConfigError, match="invalid JSON"):
        NaoqiSimConfig.from_json("{")
    bad = tmp_path / "bad.json"
    bad.write_text("{")
    with pytest.raises(ConfigError, match=re.escape(str(bad))):
        NaoqiSimConfig.from_json_file(bad)
    with pytest.raises(ConfigError, match="cannot read"):
        NaoqiSimConfig.from_json_file(tmp_path / "missing.json")


def test_paths_in_a_file_resolve_against_its_folder(tmp_path):
    folder = tmp_path / "configs"
    folder.mkdir()
    path = folder / "sim.json"
    path.write_text(
        json.dumps(
            {
                "naoqi": {"version": "2.1"},
                "audio_output": {"mode": "record", "record": "out/played.wav"},
                "viewer": {"scene": "scenes/room.xml"},
            }
        )
    )

    config = NaoqiSimConfig.from_json_file(path)
    assert config.audio_output.record == folder / "out" / "played.wav"
    assert config.viewer.scene == str(folder / "scenes" / "room.xml")
    # A bundled scene name is not a path.
    path.write_text(json.dumps(on("2.1", viewer={"scene": "table"})))
    assert NaoqiSimConfig.from_json_file(path).viewer.scene == "table"
    # From a dict, paths stay as written (relative to the working directory).
    assert load(
        {"audio_output": {"mode": "record", "record": "a.wav"}}
    ).audio_output.record == Path("a.wav")


def test_the_ci_example_needs_nothing_of_the_host():
    # examples/configs/ci.json: no window, no loudspeaker, no microphone, no meshes; the cameras
    # rendered so the robot still sees. Only what differs from the defaults is written.
    ci = NaoqiSimConfig.from_json_file(CI_CONFIG)
    assert ci.naoqi.version == "2.8" and ci.robot == RobotSettings("nao", "v6", "grey")
    assert ci.viewer == ViewerSettings(headless=True, variant="placeholder")
    assert ci.video_input.sources == {"top": "render", "bottom": "render"}
    assert ci.video_input.rates == {"top": 15, "bottom": 5}
    assert ci.audio_output.mode == "silent"
    assert ci.audio_input.source == "fake"


def test_a_language_is_available_only_with_its_language_pack():
    """A voice and a recognition model, as a NAO's language pack installs them; a language with
    a voice only (Danish) is refused, naming the languages that have one."""
    config = load({"setup": {"available_languages": ["French"], "language": "French"}})
    assert config.setup.available_languages == ("French",)
    assert config.to_dict()["setup"]["available_languages"] == ["French"]
    in_code: Any = ["French"]  # a list in code is kept as a tuple
    setup = SetupSettings(available_languages=in_code, language="French")
    assert setup.available_languages == ("French",)
    german = load(
        {
            "setup": {
                "available_languages": ["German", "Portuguese"],
                "language": "German",
            }
        }
    )
    assert german.setup.available_languages == ("German", "Portuguese")
    error = error_for({"setup": {"available_languages": ["English", "Danish"]}})
    assert "'Danish' has no language pack" in str(error)
    assert "English, French, German, Dutch" in str(error)
    for voice_only in ("Danish", "Finnish", "Norwegian", "Japanese"):
        assert voice_only not in LANGUAGES
    assert set(LANGUAGES) <= set(SPEECH_LANGUAGES)  # each has a voice
    assert LANGUAGES == tuple(
        l for l in SPEECH_LANGUAGES if l in LANGUAGES
    )  # its order


def test_the_language_at_boot_must_be_available():
    error = error_for(
        {"setup": {"available_languages": ["English"], "language": "French"}}
    )
    assert error.key == "setup.language" and "'French' is not one of" in error.message


def test_the_speech_recognition_engine_is_on_unless_the_config_turns_it_off():
    assert defaults().speech_recognition == SpeechRecognitionSettings(enabled=True)
    off = load({"speech_recognition": {"enabled": False}})
    assert not off.speech_recognition.enabled
    assert load(off.to_dict()) == off
    bad = error_for({"speech_recognition": {"enabled": "off"}})
    assert bad.key == "speech_recognition.enabled"
    unknown = error_for({"speech_recognition": {"languages": ["English"]}})
    assert unknown.key == "speech_recognition"


def test_the_perception_engine_is_on_unless_the_config_turns_it_off():
    # A NAO has no such switch: the modules are always loaded, the engine is the config's.
    assert defaults().perception == PerceptionSettings(enabled=True)
    assert load({"perception": {}}).perception.enabled
    off = load({"perception": {"enabled": False}})
    assert not off.perception.enabled
    assert load(off.to_dict()) == off

    assert error_for({"perception": {"enabled": "no"}}).key == "perception.enabled"
    assert error_for({"perception": {"enabled": 1}}).key == "perception.enabled"
    unknown = error_for({"perception": {"detector": "yunet"}})
    assert unknown.key == "perception" and "perception.detector" in str(unknown)


@pytest.mark.parametrize(
    "setup",
    [
        {},
        {"stiffness_on": True},
        {"posture": "stand", "stiffness_on": True},
        {"posture": "stand", "stiffness_on": True, "life_on": True},
        {"posture": "sit"},
        {"posture": "sit", "stiffness_on": True},
        {"posture": "sit", "stiffness_on": True, "life_on": True},
    ],
)
def test_the_robot_states_a_nao_can_be_in(setup):
    config = load({"setup": setup})
    assert config.setup == SetupSettings(**setup)


@pytest.mark.parametrize(
    ("setup", "key", "why"),
    [
        (
            {"posture": "stand"},
            "setup.stiffness_on",
            "cannot stand with its stiffness off",
        ),
        (
            {"posture": "sit", "life_on": True},
            "setup.stiffness_on",
            "Life needs the stiffness on",
        ),
        (
            {"stiffness_on": True, "life_on": True},
            "setup.posture",
            "stands the robot up",
        ),
        ({"posture": "lying"}, "setup.posture", "must be one of"),
    ],
)
def test_a_state_a_nao_cannot_be_in_is_refused_saying_why(setup, key, why):
    error = error_for({"setup": setup})
    assert error.key == key and why in error.message


def test_the_engagement_zones_default_to_a_naos_and_take_other_values():
    zones = defaults().setup.engagement_zones
    assert (
        zones.first_limit_distance,
        zones.second_limit_distance,
        zones.limit_angle,
    ) == (1.5, 2.5, 90.0)
    assert zones.is_default
    config = load(
        {
            "setup": {
                "engagement_zones": {
                    "first_limit_distance": 1,
                    "second_limit_distance": 2,
                    "limit_angle": 60,
                }
            }
        }
    )
    assert config.setup.engagement_zones == EngagementZonesSettings(1.0, 2.0, 60.0)
    assert not config.setup.engagement_zones.is_default
    # one value given, the others a NAO's
    wide = load({"setup": {"engagement_zones": {"second_limit_distance": 4}}})
    assert wide.setup.engagement_zones == EngagementZonesSettings(1.5, 4.0, 90.0)
    # written out in full, and read back the same
    assert config.to_dict()["setup"]["engagement_zones"] == {
        "first_limit_distance": 1.0,
        "second_limit_distance": 2.0,
        "limit_angle": 60.0,
    }
    assert NaoqiSimConfig.from_dict(config.to_dict()) == config


@pytest.mark.parametrize(
    ("zones", "key", "why"),
    [
        ({"limit_angle": 181}, "limit_angle", "between 0 and 180 degrees"),
        ({"limit_angle": -1}, "limit_angle", "between 0 and 180 degrees"),
        ({"first_limit_distance": -0.5}, "first_limit_distance", "positive"),
        # the first must be strictly under the second, the second's default included
        ({"first_limit_distance": 2.5}, "first_limit_distance", "smaller than"),
        (
            {"first_limit_distance": 1, "second_limit_distance": 0.5},
            "first_limit_distance",
            "smaller than",
        ),
        ({"limit_angle": "wide"}, "limit_angle", "must be a number"),
        ({"limit_angle": True}, "limit_angle", "must be a number"),
        ({"second_limit_distance": float("inf")}, "second_limit_distance", "finite"),
        ({"zone_count": 3}, "", "unknown key"),
    ],
)
def test_engagement_zones_a_nao_refuses_are_refused_at_load(zones, key, why):
    error = error_for({"setup": {"engagement_zones": zones}})
    assert error.key == "setup.engagement_zones" + (f".{key}" if key else "")
    assert why in error.message


def test_the_limits_are_included_as_on_a_nao():
    for zones in (
        {"limit_angle": 0},
        {"limit_angle": 180},
        {"first_limit_distance": 0},
    ):
        load({"setup": {"engagement_zones": zones}})


def test_a_pepper_on_2_5_takes_everything_a_nao_does():
    """Left out, perception and recognition are on everywhere; the window and the rendered
    cameras are on 2.5 too since naoqi-viewer has a Pepper (config.md, "The robot")."""
    pepper = NaoqiSimConfig.from_dict({"naoqi": {"version": "2.5"}})
    assert pepper.perception.enabled is True
    assert pepper.speech_recognition.enabled is True
    assert NaoqiSimConfig.from_dict(pepper.to_dict()) == pepper
    window = NaoqiSimConfig.from_dict(
        {
            "naoqi": {"version": "2.5"},
            "viewer": {"headless": False},
            "video_input": {
                "top": {"source": "render"},
                "bottom": {"source": "render"},
            },
            "audio_input": {"source": "mic"},
            "controls": {"enabled": True},
            "setup": {"posture": "stand", "stiffness_on": True, "life_on": True},
        }
    )
    assert window.viewer.headless is False
    assert window.video_input.sources == {"top": "render", "bottom": "render"}
    assert window.robot.type == "pepper"


def test_what_a_version_does_not_have_yet_is_refused_on_its_key(monkeypatch):
    """A version brought up in steps (WITHOUT_YET): what it lacks is refused at load, naming the
    field, and its engines, left out, are off (config.md, "The robot")."""
    monkeypatch.setattr(
        config_module,
        "WITHOUT_YET",
        {"2.5": ("window", "render", "perception", "speech_recognition", "life")},
    )
    lacking = NaoqiSimConfig.from_dict({"naoqi": {"version": "2.5"}})
    assert lacking.perception.enabled is False
    assert lacking.speech_recognition.enabled is False
    for data, key in (
        ({"viewer": {"headless": False}}, "viewer.headless"),
        ({"video_input": {"top": {"source": "render"}}}, "video_input.top.source"),
        (
            {"video_input": {"bottom": {"source": "render"}}},
            "video_input.bottom.source",
        ),
        ({"perception": {"enabled": True}}, "perception.enabled"),
        ({"speech_recognition": {"enabled": True}}, "speech_recognition.enabled"),
        (
            {"setup": {"life_on": True, "stiffness_on": True, "posture": "stand"}},
            "setup.life_on",
        ),
    ):
        with pytest.raises(ConfigError) as info:
            NaoqiSimConfig.from_dict({"naoqi": {"version": "2.5"}, **data})
        assert info.value.key == key
        assert "not on NAOqi 2.5 yet" in str(info.value)
    # the webcam is not the viewer's: it stays
    webcam = {"naoqi": {"version": "2.5"}, "video_input": {"top": {"source": "webcam"}}}
    assert NaoqiSimConfig.from_dict(webcam).video_input.sources["top"] == "webcam"
    # and the other versions are not touched
    nao = NaoqiSimConfig.from_dict(
        {"naoqi": {"version": "2.8"}, "viewer": {"headless": False}}
    )
    assert nao.perception.enabled is True and nao.viewer.headless is False


def test_a_pepper_does_not_sit():
    with pytest.raises(ConfigError) as info:
        NaoqiSimConfig.from_dict(
            {"naoqi": {"version": "2.5"}, "setup": {"posture": "sit"}}
        )
    assert info.value.key == "setup.posture"
    assert "a pepper has no 'sit' posture; it has: 'crouch', 'stand'" in str(info.value)


@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_a_robot_may_sit_on_both_versions(version):
    """Both versions sit: the posture library has no lying entries (posture-library.md)."""
    config = load({"naoqi": {"version": version}, "setup": {"posture": "sit"}})
    assert config.setup.posture == "sit"


def test_the_controls_are_off_unless_the_config_turns_them_on():
    assert defaults().controls == ControlsSettings(enabled=False, port=None, open=False)
    assert defaults().ports.controls == 9564  # left out, it follows NAOqi's port
    config = load({"controls": {"enabled": True, "port": 8000}})
    assert config.controls == ControlsSettings(enabled=True, port=8000)
    assert config.to_dict()["controls"] == {
        "enabled": True,
        "port": 8000,
        "open": False,
    }
    assert error_for({"controls": {"port": 0}}).key == "controls.port"
    assert error_for({"controls": {"enabled": "yes"}}).key == "controls.enabled"
    assert error_for({"controls": {"page": True}}).key == "controls"


@pytest.mark.parametrize(
    ("naoqi", "robot", "color"),
    [
        ("2.1", {}, "red"),  # a V5, as Aldebaran's V5 model file says
        ("2.1", {"version": "v4"}, "orange"),
        ("2.8", {}, "grey"),
        ("2.5", {}, "white"),
        ("2.1", {"color": "blue"}, "blue"),
        ("2.1", {"version": "v4", "color": "light-blue"}, "light-blue"),
        ("2.1", {"color": "orange"}, "orange"),  # an orange V5 too
    ],
)
def test_the_robot_s_colour_defaults_to_its_robot_s_first(naoqi, robot, color):
    config = NaoqiSimConfig.from_dict({**on(naoqi), "robot": robot})
    assert config.robot.color == color
    # filled in, so the JSON names it and reads back the same
    assert config.to_dict()["robot"]["color"] == color
    assert NaoqiSimConfig.from_dict(config.to_dict()) == config


@pytest.mark.parametrize(
    ("naoqi", "robot", "message"),
    [
        ("2.8", {"color": "red"}, "a nao v6 comes in: grey"),
        ("2.1", {"color": "grey"}, "a nao v5 comes in: red, blue, orange"),
        (
            "2.1",
            {"version": "v4", "color": "red"},
            "a nao v4 comes in: orange, light-blue",
        ),
        ("2.1", {"color": "Red"}, "a nao v5 comes in: red, blue, orange"),
    ],
)
def test_a_colour_its_robot_never_came_in_is_refused(naoqi, robot, message):
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict({**on(naoqi), "robot": robot})
    assert error.value.key == "robot.color"
    assert message in str(error.value)


# --- The tablet (specs/services/tablet.md, "On the host") ----------------------------------------


@pytest.mark.parametrize(
    ("naoqi", "has"), [("2.5", True), ("2.1", False), ("2.8", False)]
)
def test_a_pepper_has_its_tablet_and_a_nao_none(naoqi, has):
    config = NaoqiSimConfig.from_dict(on(naoqi))
    assert config.tablet.enabled is has
    assert (config.tablet.port, config.tablet.open) == (None, False)
    assert config.ports.tablet == 9565  # left out, it follows NAOqi's port


def test_the_tablet_is_in_the_window_unless_the_config_says_not():
    assert NaoqiSimConfig.from_dict(on("2.5")).tablet.window is True
    config = NaoqiSimConfig.from_dict({**on("2.5"), "tablet": {"window": False}})
    assert config.tablet.window is False and config.tablet.enabled is True
    assert NaoqiSimConfig.from_dict(config.to_dict()) == config
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict({**on("2.5"), "tablet": {"window": "no"}})
    assert error.value.key == "tablet.window"


def test_a_tablet_on_a_nao_is_refused():
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict({**on("2.8"), "tablet": {"enabled": True}})
    assert error.value.key == "tablet.enabled"
    assert "a nao has no tablet" in str(error.value)


def test_a_pepper_whose_tablet_is_unplugged():
    config = NaoqiSimConfig.from_dict({**on("2.5"), "tablet": {"enabled": False}})
    assert config.tablet.enabled is False
    assert NaoqiSimConfig.from_dict(config.to_dict()) == config  # it round-trips


@pytest.mark.parametrize("port", [0, 70000, 9559, 9566, 9567])
def test_the_tablets_port_is_its_own(port):
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict({**on("2.5"), "tablet": {"port": port}})
    assert error.value.key == "tablet.port"


def test_the_tablet_and_the_controls_cannot_share_a_port():
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict(
            {
                **on("2.5"),
                "controls": {"enabled": True, "port": 9600},
                "tablet": {"port": 9600},
            }
        )
    assert error.value.key == "tablet.port"


# --- The ports (specs/runtime/several-sims.md, "One field: `naoqi.port`") ------------------


def test_the_default_sim_is_on_its_ports_of_old():
    config = NaoqiSimConfig.from_dict(on("2.1"))
    assert config.naoqi.port == 9559
    assert config.ports == Ports(
        naoqi=9559,
        audio_output=9562,
        host_link=9563,
        controls=9564,
        tablet=9565,
        web=9566,
        devtools=9567,
    )


def test_every_port_follows_naoqis():
    config = NaoqiSimConfig.from_dict({"naoqi": {"version": "2.5", "port": 9659}})
    assert config.ports == Ports(
        naoqi=9659,
        audio_output=9662,
        host_link=9663,
        controls=9664,
        tablet=9665,
        web=9666,
        devtools=9667,
    )
    # unset, the controls' and the tablet's stay unset, so a file copied from this one and
    # given another naoqi.port moves them too
    assert config.to_dict()["naoqi"]["port"] == 9659
    assert config.to_dict()["controls"]["port"] is None
    assert NaoqiSimConfig.from_dict(config.to_dict()) == config


def test_a_port_the_config_sets_is_kept():
    config = NaoqiSimConfig.from_dict(
        {
            "naoqi": {"version": "2.5", "port": 9659},
            "controls": {"enabled": True, "port": 8000},
            "tablet": {"port": 8001},
        }
    )
    assert (config.ports.controls, config.ports.tablet) == (8000, 8001)
    assert config.ports.audio_output == 9662


@pytest.mark.parametrize("port", [0, 1023, 65528, 70000])
def test_naoqis_port_leaves_room_for_the_ports_that_follow_it(port):
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict({"naoqi": {"version": "2.1", "port": port}})
    assert error.value.key == "naoqi.port"


def test_the_highest_naoqi_port_keeps_every_port_a_port():
    config = NaoqiSimConfig.from_dict({"naoqi": {"version": "2.1", "port": 65527}})
    assert config.ports.devtools == 65535


@pytest.mark.parametrize(("port", "holder"), [(9558, "naoqi-bin"), (9560, "publicsd")])
def test_2_8_cannot_take_the_ports_its_own_processes_hold(port, holder):
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict({"naoqi": {"version": "2.8", "port": port}})
    assert error.value.key == "naoqi.port" and holder in str(error.value)
    # elsewhere they are ports like any
    assert NaoqiSimConfig.from_dict({"naoqi": {"version": "2.1", "port": port}})


@pytest.mark.parametrize("port", [9659, 9662, 9663, 9666, 9667])
def test_the_controls_cannot_take_another_port_of_their_sim(port):
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict(
            {
                "naoqi": {"version": "2.5", "port": 9659},
                "controls": {"enabled": True, "port": port},
            }
        )
    assert error.value.key == "controls.port"


def test_a_robot_keeps_its_usual_packages_volume_unless_one_is_named():
    """specs/container/container.md, "Package store"."""
    assert defaults().naoqi.packages_volume is None
    config = NaoqiSimConfig.from_dict(
        {"naoqi": {"version": "2.8", "packages_volume": "naoqi-sim_packages-2.8-test"}}
    )
    assert config.naoqi.packages_volume == "naoqi-sim_packages-2.8-test"
    assert NaoqiSimConfig.from_dict(config.to_dict()) == config


@pytest.mark.parametrize(
    "name", ["", "x", "-test", "_a", "my volume", "a/b", "é1", 5, True]
)
def test_a_packages_volume_is_named_as_docker_names_one(name):
    with pytest.raises(ConfigError) as error:
        NaoqiSimConfig.from_dict({"naoqi": {"version": "2.5", "packages_volume": name}})
    assert error.value.key == "naoqi.packages_volume"
