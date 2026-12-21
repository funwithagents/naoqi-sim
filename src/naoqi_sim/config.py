"""`NaoqiSimConfig`: which simulated robot to run and which host devices to attach (specs/runtime/config.md).

Conventions: frozen dataclasses, one per block; three
constructors on every class (`from_dict`, `from_json`, `from_json_file`) sharing one
validation path; unknown keys are errors; a `ConfigError` names the key path. A default is
declared once, on the dataclass field: a parser passes only the keys present. Imports neither
qi, nor naoqi_viewer, nor sounddevice.
"""

import json
import math
import re
from collections.abc import Callable
from dataclasses import MISSING, asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Literal, Self, get_args

NaoqiVersion = Literal["2.1", "2.5", "2.8"]
RobotType = Literal["nao", "pepper"]
AudioOutputMode = Literal["play", "silent", "record"]
AUDIO_LATENCIES = (
    "auto",
    "low",
    "high",
)  # audio_output.latency, besides a number of seconds
AudioInputSource = Literal["none", "mic", "fake"]
MonoPolicy = Literal["duplicate", "silence"]
VideoInputSource = Literal["none", "render", "webcam"]
ViewerVariant = Literal["auto", "placeholder", "aldebaran"]
RobotPosture = Literal["crouch", "stand", "sit"]

MAX_FPS = 30  # a NAO camera's highest frame rate
MAX_WEBCAM_SIDE = 8192  # the largest width or height a camera block may ask of a webcam
_ROBOT_NAME = re.compile(
    r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
)  # a hostname's label
# A Docker volume's name, as Docker accepts it (specs/container/container.md, "Package store")
_VOLUME_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]+")

# The robots each NAOqi version runs, as (type, version), its default first: the real pairs only
# (a NAO V4 or V5 ran NAOqi 2.1, a Pepper runs 2.5, a NAO V6 runs 2.8), whatever model files a
# suite ships (specs/runtime/config.md, "The robot").
ROBOTS: dict[str, tuple[tuple[str, str], ...]] = {
    "2.1": (("nao", "v5"), ("nao", "v4")),
    "2.5": (("pepper", "1.8"),),
    "2.8": (("nao", "v6"),),
}


# The colours each robot came in, its default first: what `robot.color` takes. The sim publishes
# the colour as a NAO does, in NAOqi's own naming (the status module's `COLORS`; the fast tier
# checks every colour here has a name there). A V5 is red by default, as Aldebaran's V5 model file
# says (specs/runtime/config.md, "The robot").
ROBOT_COLORS: dict[tuple[str, str], tuple[str, ...]] = {
    ("nao", "v4"): ("orange", "light-blue"),
    ("nao", "v5"): ("red", "blue", "orange"),
    ("nao", "v6"): ("grey",),
    ("pepper", "1.8"): ("white",),
}

# The postures `setup.posture` may ask of each robot type, of those the config knows: a Pepper
# does not sit (specs/runtime/config.md, "The robot").
ROBOT_POSTURES: dict[str, tuple[str, ...]] = {
    "nao": ("crouch", "stand", "sit"),
    "pepper": ("crouch", "stand"),
}

# What a NAOqi version's sim does not have yet: a config that asks for it is refused, and an engine's
# `enabled`, left out, is off there (specs/runtime/config.md, "The robot"). Its features: "window",
# "render" (the viewer's camera source, which needs the robot's model in naoqi-viewer, as the window
# does), "perception", "speech_recognition", "life". Every version has them all since Dec 4, 2026,
# when 2.5 got the window and the render; the table stays for a robot brought up in steps.
WITHOUT_YET: dict[str, tuple[str, ...]] = {}


def _robot_names(naoqi_version: str) -> str:
    return ", ".join(f"{kind} {version}" for kind, version in ROBOTS[naoqi_version])


# The language packs naoqi-sim has: a language a robot speaks, hears and talks in, with a voice in
# the speech engine and a model in the speech recognition engine (docker/asr-engine/server.py,
# `MODELS`; the fast tier checks them), in the speech engine's order. What
# `setup.available_languages` may install. Danish, Finnish and Norwegian have a voice only.
LANGUAGES = (
    "English",
    "French",
    "German",
    "Dutch",
    "Swedish",
    "Spanish",
    "Brazilian",
    "Czech",
    "Italian",
    "Polish",
    "Portuguese",
    "Russian",
    "Turkish",
)

# NAOqi's language names the speech engine has a voice for, in the engine's table order
# (docker/tts-engine/server.py, `VOICES`; the fast tier checks the two lists agree)
# (specs/container/tts-engine.md, "Languages").
SPEECH_LANGUAGES = (
    "English",
    "French",
    "German",
    "Dutch",
    "Swedish",
    "Spanish",
    "Brazilian",
    "Czech",
    "Danish",
    "Finnish",
    "Italian",
    "Norwegian",
    "Polish",
    "Portuguese",
    "Russian",
    "Turkish",
)


class ConfigError(ValueError):
    """An invalid config; `key` is the offending key path (`audio_output.record`)."""

    def __init__(self, message: str, key: str | None = None):
        super().__init__(message)
        self.message = message
        self.key = key

    def within(self, path: str) -> "ConfigError":
        """The same error, its key prefixed with an enclosing block's path."""
        if not path:
            return self
        return ConfigError(self.message, f"{path}.{self.key}" if self.key else path)

    def __str__(self) -> str:
        return f"{self.key}: {self.message}" if self.key else self.message


# --- Value parsers: JSON value -> field value, or ConfigError ------------------------

Parser = Callable[[Any], Any]


def _as_str(value: Any) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"must be a string, got {value!r}")
    return value


def _as_bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"must be true or false, got {value!r}")
    return value


def _as_optional_bool(value: Any) -> bool | None:
    return None if value is None else _as_bool(value)


def _as_number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigError(f"must be a number, got {value!r}")
    return float(value)


def _as_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"must be an integer, got {value!r}")
    return value


def _as_optional_int(value: Any) -> int | None:
    return None if value is None else _as_int(value)


def _as_optional_str(value: Any) -> str | None:
    return None if value is None else _as_str(value)


def _as_latency(value: Any) -> str | float:
    return value if isinstance(value, str) else _as_number(value)


def _as_path(value: Any) -> Path | None:
    return None if value is None else Path(_as_str(value))


def _as_str_tuple(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"must be a list of strings, got {value!r}")
    return tuple(value)


def _check_choice(value: Any, kind: Any, key: str) -> None:
    choices = get_args(kind)
    if value not in choices:
        raise ConfigError(
            f"must be one of {', '.join(map(repr, choices))}, got {value!r}", key=key
        )


# What a missing required key is told: every config names its NAOqi version.
_REQUIRED = {
    "naoqi": 'is required: the NAOqi to run, as {"version": "2.1"}, {"version": "2.5"} '
    'or {"version": "2.8"}',
    "version": "is required: the NAOqi version to run, '2.1', '2.5' or '2.8'",
}


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _parse_block[T](
    cls: type[T], data: Any, path: str, parsers: dict[str, Parser]
) -> T:
    """Build `cls` from the keys present in `data`, each through its parser."""
    if not isinstance(data, dict):
        raise ConfigError(f"must be an object, got {data!r}", key=path or None)
    names = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    if unknown := sorted(set(data) - names):
        prefix = f"{path}." if path else ""
        raise ConfigError(
            f"unknown key(s) {', '.join(prefix + k for k in unknown)}; "
            f"expected {', '.join(sorted(names))}",
            key=path or None,
        )
    values = {}
    for key, value in data.items():
        try:
            values[key] = parsers[key](value)
        except ConfigError as e:
            # A value's error gets its key here; a nested block's already has its full path.
            raise (e if e.key else ConfigError(e.message, _join(path, key))) from None
    for f in fields(cls):  # type: ignore[arg-type]
        if (
            f.name not in values
            and f.default is MISSING
            and f.default_factory is MISSING
        ):
            raise ConfigError(
                _REQUIRED.get(f.name, "is required"), key=_join(path, f.name)
            )
    try:
        return cls(**values)
    except ConfigError as e:
        raise e.within(path) from None


class _Loaders:
    """The three constructors every config class shares."""

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        raise NotImplementedError

    def _relative_to(self, directory: Path) -> Self:
        """Resolve the config's relative paths against `directory` (the config file's)."""
        return self

    @classmethod
    def from_dict(cls, data: Any) -> Self:
        return cls.parse(data, "")

    @classmethod
    def from_json(cls, text: str) -> Self:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ConfigError(f"invalid JSON: {e}") from None
        return cls.from_dict(data)

    @classmethod
    def from_json_file(cls, path: str | Path) -> Self:
        path = Path(path)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            raise ConfigError(f"cannot read {path}: {e.strerror or e}") from None
        try:
            config = cls.from_json(text)
        except ConfigError as e:
            if e.key is None:
                raise ConfigError(f"{path}: {e.message}") from None
            raise
        return config._relative_to(path.parent)

    def to_dict(self) -> dict[str, Any]:
        """Every field as JSON-compatible data; `from_dict` reads it back to an equal config."""

        def plain(value: Any) -> Any:
            if isinstance(value, Path):
                return str(value)
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items()}
            if isinstance(value, tuple):
                return [plain(v) for v in value]
            return value

        return plain(asdict(self))  # type: ignore[call-overload]  # every subclass is a dataclass


def _relative(path: Path | None, directory: Path) -> Path | None:
    return directory / path if path is not None and not path.is_absolute() else path


# --- The sim's ports ----------------------------------------------------------------

# NAOqi's port on the default sim; every other port of a sim is at its distance from it
DEFAULT_NAOQI_PORT = 9559
MIN_NAOQI_PORT = 1024  # no privileged port
_PORT_OFFSETS = {
    "audio_output": 3,  # 9562
    "host_link": 4,  # 9563
    "controls": 5,  # 9564
    "tablet": 6,  # 9565, the tablet's viewer
    "web": 7,  # 9566, a Pepper's web server
    "devtools": 8,  # 9567, the tablet's DevTools
}
# How far apart two sims' NAOqi ports should be, so their blocks never overlap
SIM_SPACING = 10
# The ports a NAOqi version's own processes hold inside its container, where the sim's NAOqi
# also listens: 2.8's launcher and its core package's public service directory.
NAOQI_INNER_PORTS: dict[str, dict[int, str]] = {
    "2.8": {9558: "naoqi-bin", 9560: "publicsd"},
}


@dataclass(frozen=True)
class Ports:
    """Every port a sim takes on the host, from its NAOqi port: the default sim's are 9559 and
    9562 to 9567. The controls' and the tablet viewer's are the config's when it sets them."""

    naoqi: int
    audio_output: int
    host_link: int
    controls: int
    tablet: int
    web: int
    devtools: int

    @classmethod
    def following(
        cls, naoqi: int, *, controls: int | None = None, tablet: int | None = None
    ) -> Self:
        at = {name: naoqi + offset for name, offset in _PORT_OFFSETS.items()}
        return cls(
            naoqi=naoqi,
            audio_output=at["audio_output"],
            host_link=at["host_link"],
            controls=at["controls"] if controls is None else controls,
            tablet=at["tablet"] if tablet is None else tablet,
            web=at["web"],
            devtools=at["devtools"],
        )

    def names(self) -> dict[int, str]:
        """Each port with what takes it, for messages."""
        return {
            self.naoqi: "NAOqi",
            self.audio_output: "the audio output",
            self.host_link: "the host link",
            self.controls: "the controls",
            self.tablet: "the tablet's viewer",
            self.web: "the web server",
            self.devtools: "the tablet's DevTools",
        }


# --- Blocks --------------------------------------------------------------------------


@dataclass(frozen=True)
class NaoqiSettings(_Loaders):
    """Which NAOqi runs, the port it answers on, and how long `start()` waits for it. The
    version has no default: every config names it. The port is the sim's: every other port of
    the sim follows it (`Ports`), so sims whose ports differ run together
    (specs/runtime/several-sims.md). The packages volume is the Docker volume holding the robot's
    installed packages: None the sim's own, a name another volume, kept apart (a test's, an empty
    robot's)."""

    version: NaoqiVersion
    port: int = DEFAULT_NAOQI_PORT
    ready_timeout_s: float = 240.0
    packages_volume: str | None = None

    def __post_init__(self) -> None:
        _check_choice(self.version, NaoqiVersion, "version")
        top = 65535 - max(_PORT_OFFSETS.values())
        if not MIN_NAOQI_PORT <= self.port <= top:
            raise ConfigError(
                f"must be a port from {MIN_NAOQI_PORT} to {top}, so that every port of the "
                f"sim, up to {max(_PORT_OFFSETS.values())} above it, is one; got {self.port}",
                key="port",
            )
        if self.port in NAOQI_INNER_PORTS.get(self.version, {}):
            raise ConfigError(
                f"{self.port} is taken inside NAOqi {self.version}'s container by "
                f"{NAOQI_INNER_PORTS[self.version][self.port]}: choose another port",
                key="port",
            )
        if not (math.isfinite(self.ready_timeout_s) and self.ready_timeout_s > 0):
            raise ConfigError(
                f"must be a positive number, got {self.ready_timeout_s!r}",
                key="ready_timeout_s",
            )
        if self.packages_volume is not None and not (
            isinstance(self.packages_volume, str)
            and _VOLUME_NAME.fullmatch(self.packages_volume)
        ):
            raise ConfigError(
                "must be null or a Docker volume's name: letters, digits, '_', '.' and '-', "
                f"at least two, starting with a letter or a digit; got {self.packages_volume!r}",
                key="packages_volume",
            )

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "version": _as_str,
                "port": _as_int,
                "ready_timeout_s": _as_number,
                "packages_volume": _as_optional_str,
            },
        )


@dataclass(frozen=True)
class RobotSettings(_Loaders):
    """Which robot the NAOqi runs: its type and its version, as `RobotConfig/Body/Type` and
    `RobotConfig/Body/Version` say on a robot, and its colour. Each left out takes the NAOqi
    version's default (`ROBOTS`: a NAO V5 on 2.1, a Pepper 1.8 on 2.5, a NAO V6 on 2.8) and that robot's colour
    (`ROBOT_COLORS`), which `NaoqiSimConfig` fills in, so a config's `robot` always names all
    three."""

    type: RobotType | None = None
    version: str | None = None  # a NAO's: "v4", "v5", "v6"; a Pepper's: "1.8"
    # The colour of its shell, one that robot came in: `RobotConfig/Body/Color` on a NAO
    color: str | None = None
    # The robot's name, as a NAO's owner gives it: the NAOqi container's hostname, which is
    # where the dialog reads it ("what's your name"); a new NAO is "nao"
    name: str = "nao"

    def __post_init__(self) -> None:
        if self.type is not None:
            _check_choice(self.type, RobotType, "type")
        if not isinstance(self.name, str) or not _ROBOT_NAME.fullmatch(self.name):
            raise ConfigError(
                "must be 1 to 63 letters, digits or hyphens, not starting or ending with a "
                f"hyphen (it is the robot's hostname, as on a NAO), got {self.name!r}",
                key="name",
            )

    def for_naoqi(self, naoqi_version: str) -> "RobotSettings":
        """This robot with the NAOqi version's defaults filled in; a `ConfigError` when that
        NAOqi does not run it."""
        robots = ROBOTS[naoqi_version]
        kinds = [kind for kind, _ in robots]
        kind = self.type if self.type is not None else kinds[0]
        if kind not in kinds:
            raise ConfigError(
                f"NAOqi {naoqi_version} does not run a {kind}; it runs: "
                + _robot_names(naoqi_version),
                key="type",
            )
        versions = [version for k, version in robots if k == kind]
        version = self.version if self.version is not None else versions[0]
        if version not in versions:
            raise ConfigError(
                f"NAOqi {naoqi_version} does not run a {kind} {version}; it runs: "
                + _robot_names(naoqi_version),
                key="version",
            )
        colors = ROBOT_COLORS[(kind, version)]
        color = self.color if self.color is not None else colors[0]
        if color not in colors:
            raise ConfigError(
                f"a {kind} {version} comes in: " + ", ".join(colors), key="color"
            )
        return RobotSettings(type=kind, version=version, color=color, name=self.name)  # type: ignore[arg-type]

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        def optional(value: Any) -> str | None:
            return None if value is None else _as_str(value)

        return _parse_block(
            cls,
            data,
            path,
            {
                "type": optional,
                "version": optional,
                "color": optional,
                "name": _as_str,
            },
        )


@dataclass(frozen=True)
class EngagementZonesSettings(_Loaders):
    """`ALEngagementZones`' settings when the sim is ready (specs/runtime/config.md, "The
    engagement zones"): its two distances in meters and its limit angle in degrees, a NAO's
    defaults. Checked with the module's own rules and texts, so a bad value fails at load."""

    first_limit_distance: float = 1.5
    second_limit_distance: float = 2.5
    limit_angle: float = 90.0

    def __post_init__(self) -> None:
        for name in ("first_limit_distance", "second_limit_distance", "limit_angle"):
            value = getattr(self, name)
            if not math.isfinite(value):
                raise ConfigError(f"must be a finite number, got {value!r}", key=name)
        if not 0.0 <= self.limit_angle <= 180.0:
            raise ConfigError(
                "the limit angle must be between 0 and 180 degrees, "
                f"got {self.limit_angle!r}",
                key="limit_angle",
            )
        if not 0.0 <= self.first_limit_distance < self.second_limit_distance:
            raise ConfigError(
                "the first distance must be positive and smaller than the second "
                f"distance, got {self.first_limit_distance!r} and "
                f"{self.second_limit_distance!r}",
                key="first_limit_distance",
            )

    @property
    def is_default(self) -> bool:
        """A NAO's zones, which the entrypoint leaves as they are."""
        return self == EngagementZonesSettings()

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "first_limit_distance": _as_number,
                "second_limit_distance": _as_number,
                "limit_angle": _as_number,
            },
        )


@dataclass(frozen=True)
class SetupSettings(_Loaders):
    """How the robot is set up: its language packs, and its state when the sim is ready
    (specs/container/autonomous-life.md, "The state at boot"): its posture, whether its stiffness
    is on (all joints, as after `wakeUp()`) or off (as after `rest()`), whether Autonomous Life
    runs (`solitary`), its language, and its engagement zones. The default is a NAO in English
    whose Life does not start at boot, at rest."""

    # The installed language packs, as a NAO's: what getAvailableLanguages answers and
    # setLanguage accepts, on the speech, the recognition and the dialog (`LANGUAGES`)
    available_languages: tuple[str, ...] = ("English", "French")
    # The language at boot, one of available_languages
    language: str = "English"
    posture: RobotPosture = "crouch"
    stiffness_on: bool = False
    life_on: bool = False
    # ALEngagementZones' settings at boot, set before Life starts
    engagement_zones: EngagementZonesSettings = field(
        default_factory=EngagementZonesSettings
    )

    def __post_init__(self) -> None:
        _check_choice(self.posture, RobotPosture, "posture")
        languages = tuple(self.available_languages)
        object.__setattr__(self, "available_languages", languages)
        if not languages:
            raise ConfigError(
                "must name at least one language", key="available_languages"
            )
        for name in languages:
            if name not in LANGUAGES:
                raise ConfigError(
                    f"{name!r} has no language pack (a voice and a recognition model); "
                    "the languages with one: " + ", ".join(LANGUAGES),
                    key="available_languages",
                )
        if len(set(languages)) != len(languages):
            raise ConfigError("names a language twice", key="available_languages")
        if self.language not in languages:
            raise ConfigError(
                f"{self.language!r} is not one of available_languages "
                f"({', '.join(languages)})",
                key="language",
            )
        if self.posture == "stand" and not self.stiffness_on:
            raise ConfigError(
                "a NAO cannot stand with its stiffness off: 'crouch' is that state",
                key="stiffness_on",
            )
        if self.life_on and not self.stiffness_on:
            raise ConfigError(
                "Autonomous Life needs the stiffness on", key="stiffness_on"
            )
        if self.life_on and self.posture == "crouch":
            raise ConfigError(
                "Autonomous Life stands the robot up: 'stand' or 'sit'", key="posture"
            )

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "available_languages": _as_str_tuple,
                "language": _as_str,
                "posture": _as_str,
                "stiffness_on": _as_bool,
                "life_on": _as_bool,
                "engagement_zones": lambda d: EngagementZonesSettings.parse(
                    d, _join(path, "engagement_zones")
                ),
            },
        )


@dataclass(frozen=True)
class AudioOutputSettings(_Loaders):
    """The audio output (specs/host/audio-output.md): where the robot's audio goes."""

    mode: AudioOutputMode = "play"
    record: Path | None = None  # WAV file, required by "record"
    # The output device's buffer ("play"): "auto" (the platform's, audio_output.device_latency),
    # PortAudio's "low" or "high", or seconds
    latency: str | float = "auto"

    def __post_init__(self) -> None:
        _check_choice(self.mode, AudioOutputMode, "mode")
        named = isinstance(self.latency, str) and self.latency in AUDIO_LATENCIES
        seconds = (
            isinstance(self.latency, int | float)
            and not isinstance(self.latency, bool)
            and self.latency > 0
        )
        if not (named or seconds):
            raise ConfigError(
                f"must be one of {', '.join(map(repr, AUDIO_LATENCIES))} or a number of "
                f"seconds above 0, got {self.latency!r}",
                key="latency",
            )
        if self.mode == "record" and self.record is None:
            raise ConfigError("is required by mode 'record'", key="record")

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {"mode": _as_str, "record": _as_path, "latency": _as_latency},
        )

    def _relative_to(self, directory: Path) -> Self:
        return replace(self, record=_relative(self.record, directory))


@dataclass(frozen=True)
class AudioInputSettings(_Loaders):
    """The audio input, feeding the ALAudioDevice replacement (specs/host/audio-input.md)."""

    # "fake": silence, plus what code plays through NaoqiSim.fake_audio
    source: AudioInputSource = "none"
    mono: MonoPolicy = "duplicate"

    def __post_init__(self) -> None:
        _check_choice(self.source, AudioInputSource, "source")
        _check_choice(self.mono, MonoPolicy, "mono")

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "source": _as_str,
                "mono": _as_str,
            },
        )


@dataclass(frozen=True)
class CameraSettings(_Loaders):
    """What feeds one head camera (specs/host/video-input.md, "Sources")."""

    source: VideoInputSource = "none"
    fps: int = 15  # frames injected per second into this camera
    device: int = 0  # webcam index, used by "webcam"
    # The size asked of the webcam, used by "webcam": on macOS a webcam's mode is shared by
    # every program reading it, so asking for nothing (OpenCV's largest) changes theirs.
    width: int = 1280
    height: int = 720

    def __post_init__(self) -> None:
        _check_choice(self.source, VideoInputSource, "source")
        if not 1 <= self.fps <= MAX_FPS:
            raise ConfigError(
                f"must be an integer from 1 to {MAX_FPS}, got {self.fps!r}", key="fps"
            )
        if self.device < 0:
            raise ConfigError(
                f"must be a non-negative integer, got {self.device!r}", key="device"
            )
        for key in ("width", "height"):
            value = getattr(self, key)
            if not 1 <= value <= MAX_WEBCAM_SIDE:
                raise ConfigError(
                    f"must be an integer from 1 to {MAX_WEBCAM_SIDE}, got {value!r}",
                    key=key,
                )

    @property
    def size(self) -> tuple[int, int]:
        """The size asked of the webcam, (width, height)."""
        return (self.width, self.height)

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "source": _as_str,
                "fps": _as_int,
                "device": _as_int,
                "width": _as_int,
                "height": _as_int,
            },
        )


@dataclass(frozen=True)
class VideoInputSettings(_Loaders):
    """The video input, injected into ALVideoDevice (specs/host/video-input.md): a block per
    head camera."""

    top: CameraSettings = field(default_factory=CameraSettings)
    bottom: CameraSettings = field(default_factory=CameraSettings)

    def __post_init__(self) -> None:
        top, bottom = self.top, self.bottom
        if (
            top.source == bottom.source == "webcam"
            and top.device == bottom.device
            and top.size != bottom.size
        ):
            raise ConfigError(
                f"webcam {bottom.device} feeds both cameras, so they share one capture and "
                f"must ask it for the same size: the top camera asks "
                f"{top.width}x{top.height}, the bottom one {bottom.width}x{bottom.height}",
                key="bottom",
            )

    @property
    def sources(self) -> dict[str, VideoInputSource]:
        """Each camera's source, by camera name, in NAOqi's camera order."""
        return {"top": self.top.source, "bottom": self.bottom.source}

    @property
    def rates(self) -> dict[str, int]:
        """Each camera's `fps`, by camera name."""
        return {"top": self.top.fps, "bottom": self.bottom.fps}

    def cameras(self, source: VideoInputSource) -> tuple[str, ...]:
        """The cameras fed by `source`."""
        return tuple(c for c, s in self.sources.items() if s == source)

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "top": lambda d: CameraSettings.parse(d, _join(path, "top")),
                "bottom": lambda d: CameraSettings.parse(d, _join(path, "bottom")),
            },
        )


@dataclass(frozen=True)
class ViewerSettings(_Loaders):
    """The simulated world (naoqi-viewer's sim mode, specs/host/viewer.md)."""

    # No window by default: a config that renders no camera then needs no `viewer` extra
    headless: bool = True
    scene: str = (
        "empty"  # a bundled scene name ("empty", "table") or an MJCF file (.xml)
    )
    variant: ViewerVariant = "auto"
    # the head cameras as ALVideoDevice serves them, as pictures in the window
    cameras_display: bool = False
    # the people NAOqi lists in ALMemory, as markers in the window
    people_display: bool = False

    def __post_init__(self) -> None:
        if not self.scene:
            raise ConfigError("must not be empty", key="scene")
        _check_choice(self.variant, ViewerVariant, "variant")
        if self.headless and self.cameras_display:
            raise ConfigError(
                "is drawn only in the window, and a headless viewer has none",
                key="cameras_display",
            )
        if self.headless and self.people_display:
            raise ConfigError(
                "is drawn only in the window, and a headless viewer has none",
                key="people_display",
            )

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "headless": _as_bool,
                "scene": _as_str,
                "variant": _as_str,
                "cameras_display": _as_bool,
                "people_display": _as_bool,
            },
        )

    def _relative_to(self, directory: Path) -> Self:
        if self.scene.endswith(".xml") and not Path(self.scene).is_absolute():
            return replace(self, scene=str(directory / self.scene))
        return self


@dataclass(frozen=True)
class PerceptionSettings(_Loaders):
    """The perception engine (specs/container/perception-engine.md): faces for ALFaceDetection
    and ALPeoplePerception."""

    # False starts no `perception` container: the modules still answer and find nobody. Left
    # out (None), `NaoqiSimConfig` fills it in: on where the NAOqi version has perception
    enabled: bool | None = None

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(cls, data, path, {"enabled": _as_optional_bool})


@dataclass(frozen=True)
class SpeechRecognitionSettings(_Loaders):
    """The speech recognition engine (specs/container/asr-engine.md): what ALSpeechRecognition
    hears (specs/services/speech-recognition.md)."""

    # False starts no `asr` container: ALSpeechRecognition still answers and hears nothing.
    # Left out (None), `NaoqiSimConfig` fills it in: on where the NAOqi version has recognition
    enabled: bool | None = None

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(cls, data, path, {"enabled": _as_optional_bool})


@dataclass(frozen=True)
class ControlsSettings(_Loaders):
    """The controls page and its HTTP API (specs/host/controls.md)."""

    enabled: bool = False
    # on 127.0.0.1 only; left out, it follows naoqi.port (9564 on the default sim)
    port: int | None = None
    open: bool = False  # open the page in the default browser once the robot is ready

    def __post_init__(self) -> None:
        if self.port is not None and not 1 <= self.port <= 65535:
            raise ConfigError(
                f"must be a port, 1 to 65535, got {self.port}", key="port"
            )

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {"enabled": _as_bool, "port": _as_optional_int, "open": _as_bool},
        )


@dataclass(frozen=True)
class TabletSettings(_Loaders):
    """A Pepper's tablet and its viewer (specs/services/tablet.md, "On the host"). `enabled`
    left out is the robot's: a Pepper has its tablet, a NAO none; `false` on a Pepper is its
    tablet unplugged."""

    enabled: bool | None = None
    # the viewer's, on 127.0.0.1 unless shared; left out, it follows naoqi.port (9565 on the
    # default sim)
    port: int | None = None
    open: bool = False  # open the viewer in the default browser once the robot is ready
    # the viewer on the network too, for another machine or a touch tablet, with a token
    share: bool = False
    # the tablet's screen on the robot in the sim window; the window only (no headless viewer)
    window: bool = True

    def __post_init__(self) -> None:
        if self.port is not None and not 1 <= self.port <= 65535:
            raise ConfigError(
                f"must be a port, 1 to 65535, got {self.port}", key="port"
            )

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "enabled": _as_optional_bool,
                "port": _as_optional_int,
                "open": _as_bool,
                "share": _as_bool,
                "window": _as_bool,
            },
        )


@dataclass(frozen=True)
class NaoqiSimConfig(_Loaders):
    """A simulated robot: its NAOqi, which robot it is, how it is set up, its engines, its host
    devices and its viewer."""

    naoqi: NaoqiSettings  # required: its version has no default
    robot: RobotSettings = field(default_factory=RobotSettings)
    setup: SetupSettings = field(default_factory=SetupSettings)
    audio_output: AudioOutputSettings = field(default_factory=AudioOutputSettings)
    audio_input: AudioInputSettings = field(default_factory=AudioInputSettings)
    video_input: VideoInputSettings = field(default_factory=VideoInputSettings)
    viewer: ViewerSettings = field(default_factory=ViewerSettings)
    perception: PerceptionSettings = field(default_factory=PerceptionSettings)
    speech_recognition: SpeechRecognitionSettings = field(
        default_factory=SpeechRecognitionSettings
    )
    controls: ControlsSettings = field(default_factory=ControlsSettings)
    tablet: TabletSettings = field(default_factory=TabletSettings)

    def __post_init__(self) -> None:
        try:
            robot = self.robot.for_naoqi(self.naoqi.version)
        except ConfigError as e:
            raise e.within("robot") from None
        object.__setattr__(self, "robot", robot)
        version = self.naoqi.version
        without = WITHOUT_YET.get(version, ())
        not_yet = f"is not on NAOqi {version} yet"
        for name in ("perception", "speech_recognition"):
            block = getattr(self, name)
            has = name not in without
            if block.enabled is None:
                object.__setattr__(self, name, replace(block, enabled=has))
            elif block.enabled and not has:
                raise ConfigError(not_yet, key=f"{name}.enabled")
        postures = ROBOT_POSTURES[robot.type or "nao"]
        if self.setup.posture not in postures:
            raise ConfigError(
                f"a {robot.type} has no {self.setup.posture!r} posture; it has: "
                + ", ".join(map(repr, postures)),
                key="setup.posture",
            )
        has_tablet = robot.type == "pepper"
        if self.tablet.enabled is None:
            object.__setattr__(self, "tablet", replace(self.tablet, enabled=has_tablet))
        elif self.tablet.enabled and not has_tablet:
            raise ConfigError(f"a {robot.type} has no tablet", key="tablet.enabled")
        self._check_ports()
        if "life" in without and self.setup.life_on:
            raise ConfigError(f"Autonomous Life {not_yet}", key="setup.life_on")
        if "window" in without and not self.viewer.headless:
            raise ConfigError(f"the window {not_yet}", key="viewer.headless")
        for camera, source in self.video_input.sources.items():
            if source in without:
                raise ConfigError(
                    f"the {source!r} source {not_yet}: the webcam is",
                    key=f"video_input.{camera}.source",
                )

    @property
    def ports(self) -> Ports:
        """Every port this sim takes on the host (specs/runtime/several-sims.md)."""
        return Ports.following(
            self.naoqi.port, controls=self.controls.port, tablet=self.tablet.port
        )

    def _check_ports(self) -> None:
        """A port the config sets may not be another of the sim's, nor the other's."""
        ports = self.ports
        others = {
            ports.naoqi: "NAOqi",
            ports.audio_output: "the audio output",
            ports.host_link: "the host link",
            ports.web: "the web server",
            ports.devtools: "the tablet's DevTools",
        }
        for name, block in (("controls", self.controls), ("tablet", self.tablet)):
            if block.port is not None and block.enabled and block.port in others:
                raise ConfigError(
                    f"{block.port} is {others[block.port]}'s port", key=f"{name}.port"
                )
        if (
            self.tablet.enabled
            and self.controls.enabled
            and ports.tablet == ports.controls
        ):
            raise ConfigError(
                f"{ports.tablet} is the controls' port too", key="tablet.port"
            )

    @classmethod
    def parse(cls, data: Any, path: str) -> Self:
        return _parse_block(
            cls,
            data,
            path,
            {
                "naoqi": lambda d: NaoqiSettings.parse(d, "naoqi"),
                "robot": lambda d: RobotSettings.parse(d, "robot"),
                "setup": lambda d: SetupSettings.parse(d, "setup"),
                "audio_output": lambda d: AudioOutputSettings.parse(d, "audio_output"),
                "audio_input": lambda d: AudioInputSettings.parse(d, "audio_input"),
                "video_input": lambda d: VideoInputSettings.parse(d, "video_input"),
                "viewer": lambda d: ViewerSettings.parse(d, "viewer"),
                "perception": lambda d: PerceptionSettings.parse(d, "perception"),
                "speech_recognition": lambda d: SpeechRecognitionSettings.parse(
                    d, "speech_recognition"
                ),
                "controls": lambda d: ControlsSettings.parse(d, "controls"),
                "tablet": lambda d: TabletSettings.parse(d, "tablet"),
            },
        )

    def _relative_to(self, directory: Path) -> Self:
        return replace(
            self,
            audio_output=self.audio_output._relative_to(directory),
            viewer=self.viewer._relative_to(directory),
        )
