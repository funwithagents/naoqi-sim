# -*- coding: utf-8 -*-
"""ALSystem for naoqi-sim (Python 2.7, inside NAOqi): what a robot's system service says about
itself, answered from the image's environment, and what it does to the machine refused
(specs/services/system.md).

Used by naoqi_sim_system_almodule (2.1, ALModule) and naoqi_sim_system_qiservice (2.5 and 2.8, qi
service). Kept importable under Python 3 so the host's fast tests cover it.
"""
import json
import os
import re
import socket
import sys
import threading
import time

NAME = "ALSystem"
SOURCE_KEY = "NaoqiSim/System/Source"
SOURCE = "stub"
LOG_PATH = "/home/nao/system.jsonl"

# The structs a robot's ALSystem answers, as its qi signatures (2.5 and 2.8 declare them).
SYSTEM_INFO = "(sss)<SystemInfo,systemVersion,buildDate,buildID>"
PARTITIONS = "[(ssLL)<PartitionInfo,filesystem,path,size,free>]"

DEFAULT_TIMEZONE = "Etc/Universal"  # what a Pepper's settings page sets for any language but Japanese
ZONEINFO = "/usr/share/zoneinfo"
# A zone's name, for an image without zone files (2.8's): Area/Location, as Europe/Paris
ZONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9][A-Za-z0-9_+-]*)+\Z")
USER_DATA = "/home/nao"  # the partition diskFree describes
UNKNOWN = "unknown"

try:
    _STRING = basestring  # Python 2.7, inside NAOqi
except NameError:
    _STRING = str

# The robot's signals (2.5 and 2.8; an ALModule has none): declared, never raised.
SIGNALS = ("systemUpdateFailed", "systemUpdateSucceeded", "userDiskError", "userDiskSpaceFull",
           "userDiskSpaceNearlyFull")

# (name, arity) of every method, per version: the public reference's, with the hidden ones a real
# NAO 2.1's ALSystem lists. 2.1 has upgrade and not factoryReset, as a real NAO 2.1.
_COMMON = [
    ("systemVersion", 0), ("previousSystemVersion", 0), ("systemInfo", 0),
    ("robotName", 0), ("setRobotName", 1), ("timezone", 0), ("setTimezone", 1),
    ("freeMemory", 0), ("totalMemory", 0), ("diskFree", 1),
    ("reboot", 0), ("shutdown", 0), ("upgrade", 2), ("changePassword", 2),
    ("_prepareNaoqiStop", 0), ("_initializeSystemNotification", 0), ("_boardFirmwareUpdateError", 0),
]
METHODS = {
    "2.1": _COMMON,
    "2.5": _COMMON + [("factoryReset", 2)],
    "2.8": _COMMON + [("factoryReset", 2)],
}

# What the sim does not do to the machine, and how its error says so.
REFUSED = {
    "reboot": "reboot the robot",
    "shutdown": "shut the robot down",
    "upgrade": "upgrade the system image",
    "factoryReset": "reset the robot to its factory state",
    "changePassword": "change the robot's password",
}


def methods(version):
    """The (name, arity) of each method ALSystem has on `version` (2.1, 2.5 or 2.8)."""
    return METHODS.get(version, METHODS["2.1"])


def version_family(naoqi_version):
    """2.1, 2.5 or 2.8 from a full NAOqi version (`2.5.10.7`); 2.1 when unknown."""
    for family in ("2.5", "2.8"):
        if (naoqi_version or "").startswith(family + "."):
            return family
    return "2.1"


def naoqi_session():
    """The qi session a qi service module registers on. On 2.5, NAOqi's own (the Python bridge's
    default session, in naoqi-service): a service registered there advertises NAOqi's port, the
    sim's, which a host reaching published ports alone reaches; a session of its own would listen
    on a random port of its own (specs/runtime/several-sims.md). On 2.8, a session of its own,
    connected to NAOqi: the gateway relays every service through its port."""
    if os.environ.get("NAOQI_SIM_NAOQI_VERSION", "").startswith("2.5."):
        import inaoqi

        return inaoqi._getDefaultSession()
    import qi

    session = qi.Session()
    session.connect("tcp://127.0.0.1:%s" % os.environ.get("NAOQI_SIM_INTERNAL_PORT", "9559"))
    return session


def robot_of(model_file):
    """The robot a model file is of, as a build id names it: `pepper` for a Pepper's (JULIETTE...),
    `nao` otherwise."""
    return "pepper" if os.path.basename(model_file or "").upper().startswith("JULIETTE") else "nao"


class Refused(RuntimeError):
    pass


class JsonLog(object):
    """JSON lines to a file, with the time since the module loaded; stderr when the file cannot
    be written (a host test)."""

    def __init__(self, path, tag="naoqi_sim_system"):
        self.path = path
        self.tag = tag
        self.t0 = time.time()
        self.lock = threading.Lock()

    def __call__(self, **fields):
        fields["t"] = round(time.time() - self.t0, 3)
        line = json.dumps(fields, default=repr)
        with self.lock:
            try:
                with open(self.path, "a") as fh:
                    fh.write(line + "\n")
            except (IOError, OSError):
                sys.stderr.write("[%s] %s\n" % (self.tag, line))


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except (IOError, OSError):
        return ""


class System(object):
    """ALSystem's answers. `env` the image's environment, `hostname` the robot's name, and where
    to read memory, mounts and zones from; `statvfs` os.statvfs; `log` a JsonLog or None."""

    def __init__(self, env=None, hostname=None, meminfo="/proc/meminfo", mounts="/proc/mounts",
                 zoneinfo=ZONEINFO, user_data=USER_DATA, statvfs=None, log=None):
        if env is None:
            env = os.environ
        self.naoqi_version = env.get("NAOQI_SIM_NAOQI_VERSION") or UNKNOWN
        self.version = version_family(self.naoqi_version)
        self.robot = robot_of(env.get("NAOQI_SIM_ROBOT_MODEL_FILE"))
        self.name = hostname if hostname is not None else socket.gethostname()
        self.meminfo = meminfo
        self.mounts = mounts
        self.zoneinfo = zoneinfo
        self.user_data = user_data
        self.statvfs = statvfs or os.statvfs
        self.log = log
        self.zone = DEFAULT_TIMEZONE
        self.handlers = dict((name, getattr(self, "_" + name.lstrip("_"))) for name, _ in methods(self.version))

    # --- the dispatcher every shell calls -----------------------------------------------------

    def call(self, method, args):
        """Runs `method` with `args` and logs the call: its answer, or its error."""
        try:
            result = self.handlers[method](*args)
        except Exception as e:
            if self.log is not None:
                self.log(method=method, args=list(args), error=str(e))
            raise
        if self.log is not None:
            self.log(method=method, args=list(args), result=result)
        return result

    # --- what it says about the robot ---------------------------------------------------------

    def _systemVersion(self):
        return self.naoqi_version

    def _previousSystemVersion(self):
        return ""  # not the first boot after an update

    def _systemInfo(self):
        return [self.naoqi_version, "", "%s-naoqi-sim-%s" % (self.robot, self.naoqi_version)]

    def _robotName(self):
        return self.name

    def _setRobotName(self, name):
        return False  # the config's name; a robot's new one only counts from its next boot

    def _timezone(self):
        return self.zone

    def _setTimezone(self, zone):
        if not self._known_zone(zone):
            return False
        self.zone = zone
        return True

    def _known_zone(self, zone):
        if not isinstance(zone, _STRING):
            return False
        if not zone or zone.startswith("/") or ".." in zone.split("/"):
            return False
        if not os.path.isdir(self.zoneinfo):  # an image without zone files: a well-formed name
            return ZONE_NAME.match(zone) is not None
        return os.path.isfile(os.path.join(self.zoneinfo, zone))

    def _memory(self, field):
        for line in _read(self.meminfo).splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == field + ":":
                return int(parts[1])  # kB
        return None

    def _freeMemory(self):
        free = self._memory("MemAvailable")
        return free if free is not None else (self._memory("MemFree") or 0)

    def _totalMemory(self):
        return self._memory("MemTotal") or 0

    def _diskFree(self, all=False):
        st = self.statvfs(self.user_data)
        size = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        device, mount = self._mount_of(self.user_data)
        if self.version == "2.1":
            # An ALModule answers integers in 32 bits: a disk's bytes overflow them. A double
            # holds them exactly (up to 2**53).
            size, free = float(size), float(free)
        return [[device, mount, size, free]]

    def _mount_of(self, path):
        """The (device, mount point) holding `path`: the longest mount point it is under."""
        best = ("rootfs", "/")
        for line in _read(self.mounts).splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            device, mount = parts[0], parts[1]
            under = path == mount or path.startswith(mount.rstrip("/") + "/")
            if under and len(mount) >= len(best[1]):
                best = (device, mount)
        return best

    # --- NAOqi's own calls --------------------------------------------------------------------

    def _prepareNaoqiStop(self):
        return None

    def _initializeSystemNotification(self):
        return None

    def _boardFirmwareUpdateError(self):
        return []

    # --- what it does to the machine: refused -------------------------------------------------

    def _refuse(self, method):
        raise Refused("ALSystem.%s: naoqi-sim does not %s; stop or restart the sim from the host"
                      % (method, REFUSED[method]))

    def _reboot(self):
        self._refuse("reboot")

    def _shutdown(self):
        self._refuse("shutdown")

    def _upgrade(self, image, checksum):
        self._refuse("upgrade")

    def _factoryReset(self, image, checksum):
        self._refuse("factoryReset")

    def _changePassword(self, old, new):
        self._refuse("changePassword")


def make_method(name, arity):
    """A method `name(self, a0, a1...)` with real arguments (a 2.1 ALModule binds by argspec)
    that calls self.system.call(name, [args]). Python 2.7: built with exec."""
    params = ["a%d" % i for i in range(arity)]
    src = "def %s(self%s):\n    %r\n    return self.system.call(%r, [%s])\n" % (
        name, "".join([", " + p for p in params]), "naoqi-sim: ALSystem." + name, name, ", ".join(params))
    ns = {}
    exec(src, ns)
    return ns[name]


def install(cls, version, skip=()):
    """Adds every method ALSystem has on `version` to cls, but those in `skip` (a shell's own)."""
    for name, arity in methods(version):
        if name not in skip:
            setattr(cls, name, make_method(name, arity))
