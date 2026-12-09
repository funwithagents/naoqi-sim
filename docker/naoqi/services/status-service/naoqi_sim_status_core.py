# -*- coding: utf-8 -*-
"""Shared logic of the NaoqiSim status service (Python 2.7, inside NAOqi).

The identity of a naoqi-sim target: the naoqi-sim and NAOqi versions, which host devices are
attached, and whether boot is complete, published as ALMemory keys under `NaoqiSim/`.

Used by naoqi_sim_status_almodule (2.1, ALModule) and naoqi_sim_status_qiservice (2.8, qi service).
Kept importable under Python 3 so the host's fast tests cover it.
"""
import os
import re

SERVICE = "NaoqiSim"
PREFIX = "NaoqiSim/"
NONE = "none"  # no host device attached to that service
# "Camera" summarizes the two cameras' keys (specs/host/video-input.md)
DEVICES = ("Camera", "Camera/Top", "Camera/Bottom", "Audio")
DEFAULT_VERSION = "dev"
UNKNOWN = "unknown"


def versions(env=None):
    """(naoqi-sim version, NAOqi version) from the image's environment."""
    if env is None:
        env = os.environ
    return (
        env.get("NAOQI_SIM_VERSION") or DEFAULT_VERSION,
        env.get("NAOQI_SIM_NAOQI_VERSION") or UNKNOWN,
    )


# A model file's entries: `<Preference ... memoryName="<key>" ... value="<value>" ... />`
_ROBOT_KEY = re.compile(r'<Preference\b[^>]*\bmemoryName="([^"]+)"[^>]*\bvalue="([^"]*)"')


# The robot's colour, as a NAO publishes it: a colour word then a Pantone reference, kept on the
# robot's hardware, so in no model file but the V5's head key. `red` is measured on a red NAO V5,
# `orange` known from robot owners; the others' real names are not known, so a plain colour word
# stands for them (specs/container/status-service.md, "The robot's colour").
# The config's `ROBOT_COLORS` takes only these words (the fast tier checks it).
COLORS = {
    "red": "RedP185C",
    "orange": "Orange021C",
    "blue": "Blue",
    "light-blue": "LightBlue",
    "grey": "Grey",
}
COLOR_KEYS = ("RobotConfig/Body/Color", "RobotConfig/Head/Color")

# A robot's own values where they differ from its model file's, as read on a real one, by model
# file (specs/container/status-service.md, "The robot's keys"). A Pepper 1.8a on 2.5.10.7 says
# body 1.7.1 where JULIETTEY20B2C.xml says 1.1.0; its head's 1.1.1 is the file's (Dec 8, 2026).
MEASURED = {
    "JULIETTEY20B2C.xml": {"RobotConfig/Body/Version": "1.7.1"},
}


def model_keys(path):
    """The ALMemory keys the suite's model file at `path` gives the robot, with their values, in
    the file's order. Nothing without a readable file."""
    if not path:
        return []
    try:
        with open(path) as f:
            text = f.read()
    except (IOError, OSError):
        return []
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return _ROBOT_KEY.findall(text)


def robot_keys(path, color=None):
    """The robot's own keys, which a robot's NAOqi publishes and the desktop one does not: the
    model file's (`RobotConfig/Body/Type`, `RobotConfig/Body/Version` and the rest), then, for a
    known `color`, its name in both colour keys, in place of any the file gives. A value read on a
    real robot of that model (`MEASURED`) replaces the file's."""
    measured = MEASURED.get(os.path.basename(path or ""), {})
    keys = [(key, measured.get(key, value)) for key, value in model_keys(path)]
    name = COLORS.get(color or "")
    if name is None:
        return keys
    return [kv for kv in keys if kv[0] not in COLOR_KEYS] + [
        (key, name) for key in COLOR_KEYS
    ]


class Status(object):
    """Writes the NaoqiSim/ keys at creation and flips NaoqiSim/Ready on set_ready().

    insert(key, value) writes an ALMemory key; raise_event(key, value) also notifies the
    subscribers of that key (ALMemory.insertData / ALMemory.raiseEvent on the real thing)."""

    def __init__(self, insert, raise_event, env=None):
        if env is None:
            env = os.environ
        self.version, self.naoqi_version = versions(env)
        self.ready = False
        self._raise_event = raise_event
        insert(PREFIX + "Version", self.version)
        insert(PREFIX + "NaoqiVersion", self.naoqi_version)
        for device in DEVICES:
            insert(PREFIX + device + "/Source", NONE)
        insert(PREFIX + "Audio/Channels", NONE)  # the audio input's mono policy
        # the perception modules overwrite these at their load (specs/services/face-detection.md,
        # perception-stubs.md): `none` and no stub until then
        insert(PREFIX + "Perception/Source", NONE)
        insert(PREFIX + "Perception/Stubs", "")
        # ALSpeechRecognition overwrites it at its load (specs/services/speech-recognition.md)
        insert(PREFIX + "SpeechRecognition/Source", NONE)
        # ALSystem overwrites it at its load: `stub`, ours (specs/services/system.md)
        insert(PREFIX + "System/Source", NONE)
        # What robot software inside the container reaches on 127.0.0.1:9559: `naoqi` as on a robot,
        # `gateway` on a 2.8 host that refused the entrypoint's redirect (container.md, "Network layout")
        insert(PREFIX + "Loopback9559", env.get("NAOQI_SIM_LOOPBACK_9559") or UNKNOWN)
        # The robot's own keys, as on a robot: what the model file the entrypoint chose lists
        # (specs/container/status-service.md, "The robot's keys")
        # and its colour from the config, which a NAO keeps on its hardware ("The robot's colour")
        self.robot_keys = robot_keys(
            env.get("NAOQI_SIM_ROBOT_MODEL_FILE"), env.get("NAOQI_SIM_ROBOT_COLOR")
        )
        for key, value in self.robot_keys:
            insert(key, value)
        raise_event(PREFIX + "Ready", 0)

    def set_ready(self):
        self.ready = True
        self._raise_event(PREFIX + "Ready", 1)
