"""The containers' entrypoints (one per NAOqi version) and the healthcheck, run on the host against fake `naoqi-bin` and `qicli`.

Our modules load inside NAOqi's boot, from the autoload copy the entrypoint writes
(specs/container/service-replacement.md, "Replacing a built-in"), so the entrypoint calls nothing
but `NaoqiSim.setReady`: it writes the copy, starts `naoqi-bin`, waits for a settled service list
and checks names. The fakes sit first on PATH. `qicli` logs every invocation, lists
`FAKE_QICLI_SERVICES` (minus the names that are "down", plus names that appear late) on `info`
without a name, answers `info NAME` with failure while NAME is down (a module that did not load),
hangs on the `info` calls `FAKE_QICLI_HANG` numbers (`first-last`), fails the calls of the methods
`FAKE_QICLI_REFUSE` names (a value refused), and serves
`NaoqiSim.setReady` and `NaoqiSim.isReady` in either suite's output style.
`naoqi-bin` records its arguments and the environment the loader reads. `iptables` logs its
arguments, knows the one rule it was given, and refuses to add it when `FAKE_IPTABLES_REFUSE` is set
(a host without the NET_ADMIN capability); `hostname -I` answers `FAKE_HOSTNAME_I`. 2.8's core
package is a small zip with the gateway's manifest entry, and the package store's installed
manifest is absent until a test writes it; the gateway's port is rewritten by this Python, not the
robot's python2 (which stands for 2.5's bridge here).
"""

import os
import signal
import stat
import subprocess
import sys
import textwrap
import time
import zipfile
from pathlib import Path

import pytest
from ports import free_port

# Code that runs in the Linux containers: its tests skip on Windows (tests/conftest.py).
pytestmark = pytest.mark.container_code

DOCKER = Path(__file__).resolve().parent.parent / "docker"
ENTRYPOINTS = {
    v: DOCKER / "naoqi" / f"entrypoint-{v}.sh" for v in ("2.1", "2.5", "2.8")
}
HEALTHCHECK = DOCKER / "naoqi" / "healthcheck.sh"

FAKE_QICLI = textwrap.dedent(
    """\
    import os, sys
    fake = os.environ["FAKE_DIR"]
    args = sys.argv[1:]
    with open(os.path.join(fake, "qicli.log"), "a") as f:
        f.write(" ".join(args) + "\\n")
    down_file = os.path.join(fake, "down")
    down = set(open(down_file).read().split()) if os.path.exists(down_file) else set()
    counter = os.path.join(fake, "info.count")
    if args[0] == "info":
        n = int(open(counter).read()) + 1 if os.path.exists(counter) else 1
        open(counter, "w").write(str(n))
        first, _, last = os.environ.get("FAKE_QICLI_HANG", "0-0").partition("-")
        if int(first) <= n <= int(last):  # these polls never answer
            import time
            time.sleep(60)
        if n <= int(os.environ.get("FAKE_QICLI_READY_AFTER", "0")):
            sys.exit(1)
        if args[1] == "--qi-url":  # no name: list the services, as `NNN [Name]` lines
            late = dict(
                item.split(":") for item in os.environ.get("FAKE_QICLI_LATE", "").split(",") if item
            )
            for i, name in enumerate(os.environ["FAKE_QICLI_SERVICES"].split()):
                if name not in down and n >= int(late.get(name, 0)):
                    print("%03d [%s]" % (i + 1, name))
            sys.exit(0)
        sys.exit(1 if args[1] in down else 0)
    target = args[1]
    if target.split(".")[0] in down:  # a call on a service that did not load
        sys.stderr.write("Call failed: no such service\\n"); sys.exit(1)
    if target in os.environ.get("FAKE_QICLI_REFUSE", "").split(","):  # a value the service refuses
        sys.stderr.write("Call failed: the value is refused\\n"); sys.exit(1)
    if target == "_NaoqiSimPostureLibrary.trim":
        print("[77,58]")
    if target == "ALRobotPosture.getPosture":
        print(os.environ.get("FAKE_QICLI_POSTURE", "Sit"))
    if target == "ALMotion.rest":  # a move, slower than an answer
        import time
        time.sleep(float(os.environ.get("FAKE_QICLI_REST_SECONDS", "0")))
    if target == "ALSpeechRecognition.getAvailableLanguages":
        print(os.environ.get("FAKE_QICLI_RECOGNISED", '["English", "French"]'))
    if target.startswith("NaoqiSim."):
        if "NaoqiSim" in down:
            sys.stderr.write("Call failed: no such service\\n"); sys.exit(1)
        if target == "NaoqiSim.setReady":
            open(os.path.join(fake, "ready"), "w").close()
        if target == "NaoqiSim.isReady":
            value = "true" if os.path.exists(os.path.join(fake, "ready")) else "false"
            if os.environ.get("FAKE_QICLI_STYLE") == "2.8":  # bare value, then warnings on stdout
                print(value + "\\n[W] 1791533267.881648 1744 qitype.signal: disconnect: No subscription")
            else:
                print("NaoqiSim.isReady: " + value)
    sys.exit(0)
    """
)

FAKE_NAOQI_BIN = textwrap.dedent(
    """\
    #!/bin/bash
    echo "$@" > "$FAKE_DIR/naoqi-bin.args"
    basename "$0" > "$FAKE_DIR/naoqi-bin.binary"
    echo "${AL_AUTOLOAD_FILE:-unset}" > "$FAKE_DIR/naoqi-bin.autoload-env"
    echo "${QI_SDK_PREFIX:-unset}" > "$FAKE_DIR/naoqi-bin.prefix"
    echo "${AL_DISABLE_LIFE:-unset}" > "$FAKE_DIR/naoqi-bin.disable-life"
    pwd -P > "$FAKE_DIR/naoqi-bin.cwd"
    echo "${NAOQI_SIM_INTERNAL_PORT:-unset}" > "$FAKE_DIR/naoqi-bin.port"
    echo "${NAOQI_SIM_PYTHON_MODULES:-unset}" > "$FAKE_DIR/naoqi-bin.modules"
    echo "${NAOQI_SIM_MODULES_DIR:-unset}" > "$FAKE_DIR/naoqi-bin.modules-dir"
    echo "${NAOQI_SIM_LOOPBACK_9559:-unset}" > "$FAKE_DIR/naoqi-bin.loopback"
    echo "${NAOQI_SIM_ROBOT_MODEL_FILE:-unset}" > "$FAKE_DIR/naoqi-bin.model-file"
    cat "$NAOQI_HOME/etc/naoqi/ALRobotModel.xml" > "$FAKE_DIR/naoqi-bin.model-preference"
    echo "${LD_PRELOAD:-unset}" > "$FAKE_DIR/naoqi-bin.preload"
    [ -n "${FAKE_NAOQI_EXIT:-}" ] && exit "$FAKE_NAOQI_EXIT"
    # $FAKE_DIR/crash: dies as glibc's heap check aborts it, leaving libSegFault's report
    crash() {
      [ -n "${SEGFAULT_OUTPUT_NAME:-}" ] && printf '%s\n' "*** Aborted" "Register dump:" "" \
        " RAX: 0000000000000000" "" "Backtrace:" \
        "/lib/x86_64-linux-gnu/libc.so.6(abort+0x148)[0x7ffffea3c028]" \
        "/opt/naoqi/lib/libalmotion.so(+0x12d3a9)[0x7fffff1243a9]" "" "Memory map:" "" \
        "00400000-00401000 r-xp 00000000 00:35 12802927 /opt/naoqi/bin/naoqi-bin" \
        > "$SEGFAULT_OUTPUT_NAME"
      exit 134
    }
    # A stop: NAOqi's shutdown takes $FAKE_NAOQI_SHUTDOWN_S seconds, then it says it is done.
    shut_down() {
      if [ -n "${FAKE_NAOQI_SHUTDOWN_S:-}" ]; then
        sleep "$FAKE_NAOQI_SHUTDOWN_S"
        touch "$FAKE_DIR/naoqi-bin.shut-down"
      fi
      exit 0
    }
    trap shut_down TERM INT
    while :; do [ -e "$FAKE_DIR/crash" ] && crash; sleep 0.1; done
    """
)

FAKE_IPTABLES = textwrap.dedent(
    """\
    #!/bin/bash
    echo "$@" >> "$FAKE_DIR/iptables.log"
    case " $* " in
      *" -C "*) [ -e "$FAKE_DIR/iptables.rule" ] ;;
      *" -A "*)
        if [ -n "${FAKE_IPTABLES_REFUSE:-}" ]; then
          echo "iptables v1.6.0: can't initialize iptables table nat: Permission denied" >&2
          exit 3
        fi
        touch "$FAKE_DIR/iptables.rule" ;;
    esac
    """
)

FAKE_HOSTNAME = textwrap.dedent(
    """\
    #!/bin/bash
    [ "$1" = -I ] && printf '%s\\n' "${FAKE_HOSTNAME_I:-}"
    """
)

# 2.5's web server (specs/services/tablet.md): nginx answers every GET on NAOQI_SIM_WEB_PORT, as
# the real one does for the libraries and, through the bridge, the socket.io handshake; with
# FAKE_DIR/web-down it exits at once. The bridge is any python2 run: it records what it ran.
FAKE_NGINX = textwrap.dedent(
    """\
    import os, sys
    from http.server import BaseHTTPRequestHandler, HTTPServer
    d = os.environ["FAKE_DIR"]
    with open(os.path.join(d, "nginx-args"), "w") as f:
        f.write(" ".join(sys.argv[1:]))
    if os.path.exists(os.path.join(d, "web-down")):
        sys.exit(1)
    class Ok(BaseHTTPRequestHandler):
        def do_GET(self):
            with open(os.path.join(d, "web-gets"), "a") as f:
                f.write(self.path + "\\n")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        def log_message(self, *a):
            pass
    HTTPServer(("127.0.0.1", int(os.environ["NAOQI_SIM_WEB_PORT"])), Ok).serve_forever()
    """
)
FAKE_PYTHON2 = textwrap.dedent(
    """\
    import os, sys, time
    with open(os.path.join(os.environ["FAKE_DIR"], "python2-args"), "w") as f:
        f.write(" ".join(sys.argv[1:]))
    time.sleep(3600)
    """
)

# The rule that makes 127.0.0.1:9559 NAOqi inside the 2.8 container (container.md, "Network layout").
LOOPBACK_RULE = (
    "OUTPUT -o lo -p tcp -d 127.0.0.1 --dport 9559 -j REDIRECT --to-ports 9558"
)

# 2.8's core package's manifest: the gateway on 9559, and a process on loopback 9560
CORE_MANIFEST = (
    '<service name="Gateway" autorun="true" execStart="./bin/qi-secure-gateway --qi-url [URL] '
    '--qi-listen-url tcp://0.0.0.0:9559" />\n'
    '<service name="PublicSD" execStart="./bin/publicsd --qi-listen-url tcp://127.0.0.1:9560" />\n'
)


def gateway_port(text: str) -> str:
    return text.split("qi-secure-gateway")[1].split("tcp://0.0.0.0:")[1].split('"')[0]


# The suites' model preference (2.8's names Pepper's model) and the model files both suites have
# between them (specs/container/container.md, "The robot model").
MODEL_PREFERENCE = (
    '<?xml version="1.0" encoding="UTF-8" ?>\n<ModulePreference>\n'
    '  <Preference name="model" description="file used to describe the model" '
    'value="JULIETTEY20B2C.xml" type="string" />\n</ModulePreference>\n'
)
MODEL_FILES = ("NAOH25V40.xml", "NAOH25V50.xml", "NAOH25V60.xml", "JULIETTEY20B2C.xml")

# A suite autoload with every entry either version's entrypoint edits.
AUTOLOAD = (
    "[core]\nlauncher\n[extra]\nbehaviormanager\naudioout\naudioplayer\nttsinterface\n"
    "pythonbridge\nanimatedspeech\nmodularityperception\npeopleperception\nsittingpeopledetection\n"
    "engagementzones\n"
    "gazeanalysis\nwavingdetection\nfastpersontracking\nfindpersonhead\nalpanoramacompass\n"
    "autonomouslife\ndialog\n"
)
# the people-perception library and the modules chained to it, left out on both versions...
PEOPLE_OUT = (
    "#replaced peopleperception\n#replaced sittingpeopledetection\n#replaced engagementzones\n"
    "#replaced gazeanalysis\n#replaced wavingdetection\n"
)
# the trackers stay on both versions; on 2.8 the sources they read load after modularityperception
TRACKERS = "fastpersontracking\nfindpersonhead\n"
MODULARITY = {
    "2.1": "modularityperception\n",
    "2.8": "modularityperception\nnaoqi_sim_perception_sources\n",
}
KEPT_28 = ["_ALFastPersonTracking", "_ALFindPersonHead"]
OURS = (
    "naoqi_sim_audio_device_relay\nnaoqi_sim_loader\n"
    "naoqi_sim_speech_front\nnaoqi_sim_audio_player_front\n"
)
REPLACED = ["ALTextToSpeech", "ALAudioPlayer", "ALPeoplePerception"]
STUBS = {  # the perception stubs each version serves (specs/services/perception-stubs.md)
    "2.1": ["ALEngagementZones", "ALGazeAnalysis", "ALSittingPeopleDetection"],
    "2.8": [
        "ALEngagementZones",
        "ALGazeAnalysis",
        "ALSittingPeopleDetection",
        "ALWavingDetection",
        "_UserIdentification",
    ],
}
ADDED = {
    v: [
        "ALSystem",
        "ALAudioDevice",
        "_NaoqiSimAudioRelay",
        "_NaoqiSimTextToSpeech",
        "_NaoqiSimAudioPlayer",
        "ALSpeechRecognition",
        *(["_AsrCompiler1"] if v == "2.8" else []),
        "ALFaceDetection",
        *STUBS[v],
        *(["_NaoqiSimPerceptionSources"] if v == "2.8" else []),
        "_NaoqiSimLaunchpadPeople",
        *(["_ALBrightnessStatistics"] if v == "2.8" else []),
        "_NaoqiSimPostureLibrary",
    ]
    for v in ("2.1", "2.8")
}
BUILTINS_21 = [
    "_ALExpressiveness",
    "ALBasicAwareness",
    "_ALAutonomousBlinking",
    "ALAutonomousMoves",
]
# What a booted NAOqi lists: the suite's, ours (registered from the autoload), the added built-ins.
SERVICES = " ".join(
    [
        "ServiceDirectory ALMemory ALLauncher ALPythonBridge ALServiceManager NaoqiSim",
        "LogManager PackageManager",  # 2.5: the launcher's, in the one process
        *REPLACED,
        *ADDED["2.8"],  # a superset of 2.1's
        *BUILTINS_21,
        "ALAutonomousBlinking",  # 2.5's public name
        *KEPT_28,
        "ALAnimatedSpeech ALAutonomousLife ALPanoramaCompass ALDialog",
    ]
)
MODULES = {
    "2.1": "naoqi_sim_status_almodule naoqi_sim_system_almodule naoqi_sim_speech_almodule "
    "naoqi_sim_audio_device_almodule naoqi_sim_audio_player_almodule "
    "naoqi_sim_speech_recognition_almodule "
    "naoqi_sim_face_detection_almodule naoqi_sim_people_perception_almodule "
    "naoqi_sim_engagement_zones_almodule naoqi_sim_launchpad_people_almodule "
    "naoqi_sim_perception_stubs_almodule naoqi_sim_posture_library_almodule",
    "2.8": "naoqi_sim_status_qiservice naoqi_sim_system_qiservice naoqi_sim_life_qiservice "
    "naoqi_sim_speech_qiservice "
    "naoqi_sim_audio_device_qiservice naoqi_sim_audio_player_qiservice "
    "naoqi_sim_speech_recognition_qiservice "
    "naoqi_sim_face_detection_qiservice naoqi_sim_people_perception_qiservice "
    "naoqi_sim_engagement_zones_qiservice naoqi_sim_launchpad_people_qiservice "
    "naoqi_sim_perception_stubs_qiservice naoqi_sim_brightness_statistics_qiservice "
    "naoqi_sim_posture_library_qiservice",
}
URLS = {"2.1": "--qi-url tcp://127.0.0.1:9559", "2.8": "--qi-url tcp://127.0.0.1:9558"}
# The vision modules put in 2D, as on a real NAO (no depth camera), before boot completes.
VISION_2D = {
    "2.1": ["ALFastPersonTracking", "ALFindPersonHead", "ALMovementDetection"],
    "2.8": ["_ALFastPersonTracking", "_ALFindPersonHead", "ALMovementDetection"],
}


# 2.8 chooses each installed language as a NAO 6's settings page does, the robot's own last.
CHOSEN = ["ALTextToSpeech", "ALSpeechRecognition", "ALDialog"]


# The calls that bring the robot to the config's state, by (posture, stiffness, life).
SIT = 'ALRobotPosture.goToPosture "Sit" 0.8 --json'
ROBOT_STATE = {
    ("crouch", "off", "off"): ["ALMotion.rest"],
    ("crouch", "on", "off"): [
        "ALMotion.wakeUp",
        'ALRobotPosture.goToPosture "Crouch" 0.8 --json',
    ],
    ("stand", "on", "off"): ["ALMotion.wakeUp"],
    ("stand", "on", "on"): ["ALAutonomousLife.setState solitary"],
    ("sit", "off", "off"): [
        "ALMotion.wakeUp",
        SIT,
        "ALRobotPosture.getPosture",
        'ALMotion.setStiffnesses "Body" 0.0 --json',
    ],
    ("sit", "on", "off"): ["ALMotion.wakeUp", SIT, "ALRobotPosture.getPosture"],
    ("sit", "on", "on"): [
        "ALAutonomousLife.setState solitary",
        SIT,
        "ALRobotPosture.getPosture",
    ],
}


def robot_env(state: tuple[str, str, str]) -> dict[str, str]:
    posture, stiffness, life = state
    return {
        "NAOQI_SIM_ROBOT_POSTURE": posture,
        "NAOQI_SIM_ROBOT_STIFFNESS": stiffness,
        "NAOQI_SIM_ROBOT_LIFE": life,
    }


def expected_calls(
    version: str,
    languages: tuple[str, ...] = ("English",),
    state: tuple[str, str, str] = ("crouch", "off", "off"),
    zones: tuple[str, ...] = (),
) -> list[str]:
    url = URLS[version]
    chosen = (
        [
            f"call ALSpeechRecognition.getAvailableLanguages {url}",
            *(
                f"call {s}.setLanguage {language} {url}"
                for language in reversed(languages)
                for s in CHOSEN
            ),
        ]
        if version == "2.8"
        else []
    )
    # 2.1: the dialog in the robot's language; its desktop life accepts setState only once allowed.
    life = (
        [
            f"call ALSpeechRecognition.getAvailableLanguages {url}",
            f"call ALDialog.setLanguage {languages[0]} {url}",
            f"call ALAutonomousLife._setStateChangeEnabled true --hidden --json {url}",
        ]
        if version == "2.1"
        else []
    )
    return (
        [f"call {m}._setDetectionMode 2D {url}" for m in VISION_2D[version]]
        + chosen
        + life
        + [f"call ALEngagementZones.{z} --json {url}" for z in zones]
        + [f"call _NaoqiSimPostureLibrary.trim {url}"]
        + [f"call {c} {url}" for c in ROBOT_STATE[state]]
        + [f"call NaoqiSim.setReady {url}"]
    )


class Fakes:
    def __init__(self, tmp_path: Path):
        self.dir = tmp_path / "fake"
        self.bin = self.dir / "bin"
        self.bin.mkdir(parents=True)
        (self.bin / "qicli").write_text(f"#!{sys.executable}\n{FAKE_QICLI}")
        (self.bin / "naoqi-bin").write_text(FAKE_NAOQI_BIN)
        (self.bin / "naoqi-service").write_text(FAKE_NAOQI_BIN)  # 2.5's NAOqi
        (self.bin / "iptables").write_text(FAKE_IPTABLES)
        (self.bin / "hostname").write_text(FAKE_HOSTNAME)
        (self.bin / "nginx").write_text(f"#!{sys.executable}\n{FAKE_NGINX}")
        (self.bin / "python2").write_text(f"#!{sys.executable}\n{FAKE_PYTHON2}")
        self.web_port = free_port()
        for f in self.bin.iterdir():
            f.chmod(0o755)
        self.naoqi_home = tmp_path / "naoqi"
        self.autoload = self.naoqi_home / "etc" / "naoqi" / "autoload.ini"
        self.autoload.parent.mkdir(parents=True)
        self.autoload.write_text(AUTOLOAD)
        # NAOqi's model preference, as the suite ships it, and the model files it may name
        self.model = self.naoqi_home / "etc" / "naoqi" / "ALRobotModel.xml"
        self.model.write_text(MODEL_PREFERENCE)
        self.models = self.naoqi_home / "share" / "alrobotmodel" / "models"
        self.models.mkdir(parents=True)
        for name in MODEL_FILES:
            (self.models / name).write_text("<ModulePreference/>")
        self.tmp = tmp_path / "tmp"
        self.service_logs = tmp_path / "service-logs"  # 2.8's per-service log files
        self.tmp.mkdir()
        # 2.8's core package, as the image has it, and where NAOqi installs its manifest
        self.core_package = self.naoqi_home / "share" / "naoqi" / "apps" / "core.pkg"
        self.core_package.parent.mkdir(parents=True)
        with zipfile.ZipFile(self.core_package, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in (
                ("manifest.xml", CORE_MANIFEST),
                ("bin/publicsd", "ELF"),
            ):
                entry = zipfile.ZipInfo(name)
                entry.external_attr = (stat.S_IFREG | 0o755) << 16
                entry.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(entry, data)
        self.core_installed = tmp_path / "store" / "apps" / "core" / "manifest.xml"

    def core_package_manifest(self) -> str:
        with zipfile.ZipFile(self.core_package) as z:
            return z.read("manifest.xml").decode()

    def env(self, extra: dict[str, str]) -> dict[str, str]:
        return {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "FAKE_DIR": str(self.dir),
            "NAOQI_HOME": str(self.naoqi_home),
            "TMPDIR": str(self.tmp),
            "NAOQI_SIM_SERVICE_LOGS": str(self.service_logs),
            "NAOQI_SIM_POLL_INTERVAL": "0.05",
            "FAKE_QICLI_SERVICES": SERVICES,
            "NAOQI_SIM_WEB_PORT": str(self.web_port),
            "NAOQI_SIM_CORE_PACKAGE": str(self.core_package),
            "NAOQI_SIM_CORE_MANIFEST": str(self.core_installed),
            "NAOQI_SIM_CORE_PYTHON": sys.executable,
            **extra,
        }

    def down(self, *names: str) -> None:
        """These names never register: the modules or libraries behind them did not load."""
        (self.dir / "down").write_text(" ".join(names))

    def calls(self) -> list[str]:
        log = self.dir / "qicli.log"
        return log.read_text().splitlines() if log.exists() else []

    def naoqi_bin(self, what: str) -> str:
        """What naoqi-bin got: its arguments (`args`), or the environment it and naoqi-service
        inherit (`port`, `modules`, `modules-dir`, `loopback`, `model-file`), or the model
        preference it found at its start (`model-preference`); and for 2.5, whose NAOqi is
        naoqi-service, the binary started (`binary`), where (`cwd`) and what it reads from its
        environment (`autoload-env`, `prefix`, `disable-life`)."""
        return (self.dir / f"naoqi-bin.{what}").read_text().strip()

    def iptables(self) -> list[str]:
        log = self.dir / "iptables.log"
        return log.read_text().splitlines() if log.exists() else []

    def started_naoqi(self) -> bool:
        return (self.dir / "naoqi-bin.args").exists()

    def booted_autoload(self) -> str:
        """The autoload copy naoqi-bin was started with."""
        return Path(self.naoqi_bin("args").split("--autoload-file ")[1]).read_text()


_STARTED: list["Entrypoint"] = []  # this test's entrypoints, stopped when it ends


class Entrypoint:
    """An entrypoint running against the fakes, in a process group of its own: the fake
    `naoqi-bin` never ends by itself, and the entrypoint has helpers in the background (2.8's
    log relay and its `tail`s, a `qicli` that hangs), so `stop` ends the whole group. A test
    need not call it: `no_entrypoint_left_running` does when the test ends, passed or failed."""

    def __init__(self, fakes: Fakes, version: str, extra: dict[str, str] | None = None):
        self.fakes = fakes
        if version == "2.5":
            pepper_suite(fakes)
        self.out = fakes.dir / "stdout"
        self.proc = subprocess.Popen(
            ["bash", str(ENTRYPOINTS[version])],
            env=fakes.env(extra or {}),
            stdout=self.out.open("w"),
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        _STARTED.append(self)

    def output(self) -> str:
        return self.out.read_text() if self.out.exists() else ""

    def wait_for_ready(self, timeout: float = 10) -> None:
        end = time.time() + timeout
        while "[entrypoint] naoqi-sim ready" not in self.output():
            if self.proc.poll() is not None:
                pytest.fail(
                    f"entrypoint exited {self.proc.returncode}:\n{self.output()}"
                )
            if time.time() > end:
                self.stop()
                pytest.fail(f"no ready line after {timeout}s:\n{self.output()}")
            time.sleep(0.05)

    def wait_exit(self, timeout: float = 10) -> int:
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self.stop()
            pytest.fail(f"entrypoint still running after {timeout}s:\n{self.output()}")

    def stop(self) -> None:
        """Ends the entrypoint as `docker stop` does, then whatever it left running."""
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except OSError:  # nothing of the group is left
            pass
        self.proc.wait(5)

    def left_running(self) -> bool:
        """Whether any process the entrypoint started is still there."""
        try:
            os.killpg(self.proc.pid, 0)
        except ProcessLookupError:
            return False
        except (
            PermissionError
        ):  # macOS, for a group with only ended processes not yet reaped
            return False
        return True


@pytest.fixture(autouse=True)
def no_entrypoint_left_running():
    yield
    while _STARTED:
        _STARTED.pop().stop()


@pytest.fixture
def fakes(tmp_path):
    return Fakes(tmp_path)


def calls_only(fakes: Fakes) -> list[str]:
    return [c for c in fakes.calls() if c.startswith("call ")]


def listings(fakes: Fakes) -> int:
    return sum(1 for c in fakes.calls() if c.startswith("info --qi-url"))


def test_sequence_on_2_1(fakes):
    ep = Entrypoint(fakes, "2.1")
    ep.wait_for_ready()
    ep.stop()

    url = URLS["2.1"]
    # Our modules loaded inside NAOqi's boot: nothing is exited, launched or loaded by a call.
    assert calls_only(fakes) == expected_calls("2.1")
    # The service list is polled until stable (1 + 3 polls), then every replaced, added and
    # added built-in name is checked, right before setReady.
    checked = REPLACED + ADDED["2.1"] + BUILTINS_21
    assert f"NAOqi ready after 4 polls, {len(SERVICES.split())} services" in ep.output()
    # the names checked, then the 2D calls, life allowed, the rest and setReady
    last = len(expected_calls("2.1"))
    assert fakes.calls()[-len(checked) - last : -last] == [
        f"info {name} {url}" for name in checked
    ]
    assert fakes.naoqi_bin("args").startswith("-b 0.0.0.0 -p 9559 --autoload-file ")
    # The copy: audioout (both built-ins) left out, ours right after pythonbridge, and the
    # built-ins a NAO 2.1 autoloads at a NAO's places, autonomouslife and dialog after them.
    assert fakes.booted_autoload() == (
        "[core]\nlauncher\n[extra]\nbehaviormanager\nexpressiveness\n#replaced audioout\n"
        f"audioplayer\nttsinterface\npythonbridge\n{OURS}animatedspeech\n"
        f"{MODULARITY['2.1']}{PEOPLE_OUT}{TRACKERS}alpanoramacompass\n"
        "basicawareness\nautonomousblinking\nautonomousmoves\nautonomouslife\ndialog\n"
    )
    # The loader's modules and their folder, which naoqi-bin's process inherits.
    assert fakes.naoqi_bin("modules") == MODULES["2.1"]
    assert fakes.naoqi_bin("modules-dir") == f"{fakes.naoqi_home}/modules"


# 2.5 loads the four modules a Pepper has so far, and the launcher's three services itself.
ADDED_25 = [
    "ALSystem",
    "ALAudioDevice",
    "_NaoqiSimAudioRelay",
    "_NaoqiSimTextToSpeech",
    "_NaoqiSimAudioPlayer",
    "ALSpeechRecognition",
    "ALFaceDetection",
    *STUBS["2.8"],  # 2.8's module set, on 2.1's object model
    "_NaoqiSimPerceptionSources",
    "_NaoqiSimLaunchpadPeople",
    "_ALBrightnessStatistics",
]
# The built-ins a Pepper autoloads that the 2.5 suite ships but does not, which Life calls.
BUILTINS_25 = ["_ALExpressiveness", "ALAutonomousBlinking", "ALAutonomousMoves"]
LAUNCHER_25 = ["LogManager", "PackageManager", "ALServiceManager"]


def pepper_suite(fakes) -> None:
    """The 2.5 suite autoloads basicawareness (2.1's does not), after alpanoramacompass."""
    text = fakes.autoload.read_text()
    if "basicawareness" in text:
        return
    fakes.autoload.write_text(
        text.replace("alpanoramacompass\n", "alpanoramacompass\nbasicawareness\n")
    )


URL_25 = "--qi-url tcp://127.0.0.1:9559"


def test_sequence_on_2_5(fakes):
    """One naoqi-service process on 9559 that is the whole NAOqi (container.md, "Network
    layout"): the launcher's services in its autoload, Life kept off by its own switch."""
    ep = Entrypoint(fakes, "2.5")
    ep.wait_for_ready()
    ep.stop()

    # the trackers in 2D, the dialog in the robot's language, the robot at rest, then ready:
    # no posture library yet
    assert calls_only(fakes) == [
        *(f"call {m}._setDetectionMode 2D {URL_25}" for m in VISION_2D["2.8"]),
        f"call ALSpeechRecognition.getAvailableLanguages {URL_25}",
        f"call ALDialog.setLanguage English {URL_25}",
        f"call ALMotion.rest {URL_25}",
        f"call NaoqiSim.setReady {URL_25}",
    ]
    checked = [*REPLACED, *ADDED_25, *LAUNCHER_25, *KEPT_28, *BUILTINS_25]
    # the checks come before the trackers' mode, the dialog's language and the state
    after = len(VISION_2D["2.8"]) + 4
    assert fakes.calls()[-len(checked) - after : -after] == [
        f"info {name} {URL_25}" for name in checked
    ]
    # naoqi-service alone, as its own service directory on the public port, from the suite's folder
    assert fakes.naoqi_bin("binary") == "naoqi-service"
    assert (
        fakes.naoqi_bin("args") == "--qi-standalone --qi-listen-url tcp://0.0.0.0:9559"
    )
    assert fakes.naoqi_bin("cwd") == str(fakes.naoqi_home.resolve())
    assert fakes.naoqi_bin("prefix") == str(fakes.naoqi_home)
    assert fakes.naoqi_bin("disable-life") == "1"
    assert fakes.naoqi_bin("loopback") == "naoqi"
    # The copy it reads: the launcher's three services after `launcher`, audioout (both
    # built-ins) and the people perception with its four dependents left out, ours right after
    # pythonbridge, the segmentation settings' loader right after modularityperception.
    copy = Path(fakes.naoqi_bin("autoload-env")).read_text()
    assert copy == (
        "[core]\nlauncher\nlogmanager.LogManager\npackagemanager.PackageManager\n"
        "servicemanager.ALServiceManager\n[extra]\nbehaviormanager\nexpressiveness\n"
        "#replaced audioout\n"
        f"audioplayer\nttsinterface\npythonbridge\n{OURS}animatedspeech\n"
        "modularityperception\nnaoqi_sim_perception_sources\n#replaced peopleperception\n"
        "#replaced sittingpeopledetection\n#replaced engagementzones\n"
        "#replaced gazeanalysis\n#replaced wavingdetection\nfastpersontracking\nfindpersonhead\n"
        "alpanoramacompass\nbasicawareness\nautonomousblinking.ALAutonomousBlinking\n"
        "autonomousmoves\nautonomouslife\ndialog\n"
    )
    assert fakes.naoqi_bin("modules") == (
        "naoqi_sim_status_almodule naoqi_sim_system_qiservice naoqi_sim_speech_almodule "
        "naoqi_sim_audio_device_almodule naoqi_sim_audio_player_almodule "
        "naoqi_sim_speech_recognition_almodule naoqi_sim_face_detection_almodule naoqi_sim_people_perception_almodule "
        "naoqi_sim_engagement_zones_almodule naoqi_sim_launchpad_people_almodule "
        "naoqi_sim_perception_stubs_almodule naoqi_sim_brightness_statistics_qiservice"
    )
    # a Pepper, the one robot this NAOqi runs
    assert fakes.naoqi_bin("model-file") == str(fakes.models / "JULIETTEY20B2C.xml")
    assert "robot: pepper 1.8 (JULIETTEY20B2C.xml)" in ep.output()


def test_2_5_serves_a_peppers_web_pages_before_it_is_ready(fakes):
    """nginx with the robot's locations and the robot's QiMessaging bridge, checked through nginx
    (a library, the bridge's socket.io handshake) before ready (specs/services/tablet.md)."""
    ep = Entrypoint(fakes, "2.5")
    ep.wait_for_ready()
    assert (fakes.dir / "nginx-args").read_text() == (
        f"-c {fakes.naoqi_home}/etc/naoqi-sim-nginx.conf -g daemon off;"
    )
    bridge = fakes.dir / "python2-args"  # the bridge's record, written as it starts
    end = time.time() + 5
    while not bridge.exists() and time.time() < end:
        time.sleep(0.05)
    # given NAOqi's URL, its one argument
    assert bridge.read_text() == (
        f"{fakes.naoqi_home}/bin/qimessaging-json tcp://127.0.0.1:9559"
    )
    gets = (fakes.dir / "web-gets").read_text().split()
    assert gets[-2:] == ["/libs/qi/2/qi.js", "/libs/qimessaging/2/socket.io/1/"]
    assert f"web server on {fakes.web_port}" in ep.output()
    ep.stop()


def test_2_5_fails_when_its_web_server_does_not_answer(fakes):
    (fakes.dir / "web-down").write_text("")
    ep = Entrypoint(fakes, "2.5")
    assert ep.wait_exit() == 1
    assert "nginx exited" in ep.output()
    assert not (fakes.dir / "ready").exists()


def test_2_5_loads_a_peppers_tablet_service_when_the_sim_has_a_tablet(fakes):
    """ALTabletService's front after the other fronts, its core the last of our modules, both
    checked at boot (specs/services/tablet.md)."""
    ep = Entrypoint(fakes, "2.5", {"NAOQI_SIM_TABLET": "1"})
    ep.wait_for_ready()
    ep.stop()
    copy = Path(fakes.naoqi_bin("autoload-env")).read_text()
    assert f"pythonbridge\n{OURS}naoqi_sim_tablet_front\nanimatedspeech\n" in copy
    # the suite's own _ALAutonomousTablet after the dialog, as a Pepper autoloads it
    assert copy.endswith("dialog\nautonomoustablet._ALAutonomousTablet\n")
    modules = fakes.naoqi_bin("modules").split()
    assert modules[-1] == "naoqi_sim_tablet_almodule"
    checked = [c for c in fakes.calls() if c.startswith("info ")]
    assert f"info ALTabletService {URL_25}" in checked
    assert f"info _NaoqiSimTablet {URL_25}" in checked
    assert f"info _ALAutonomousTablet {URL_25}" in checked


@pytest.mark.parametrize(("life", "set_state"), [("off", True), ("on", False)])
def test_2_5_shows_lifes_disabled_screen_when_life_is_off_at_boot(
    fakes, life, set_state
):
    """Life that starts `disabled` never takes the idle screen to its `disabled` state, as it
    does when it goes there: the boot does, after the robot's state (specs/services/tablet.md)."""
    env = {"NAOQI_SIM_TABLET": "1", **robot_env(("crouch", "off", life))}
    ep = Entrypoint(fakes, "2.5", env)
    ep.wait_for_ready()
    ep.stop()
    calls = calls_only(fakes)
    disabled = f"call ALTabletService._setOpenGLState 0 --hidden --json {URL_25}"
    assert (disabled in calls) is set_state
    if set_state:
        assert calls.index(disabled) > calls.index(f"call ALMotion.rest {URL_25}")
        assert "tablet: the idle screen in Life's disabled state" in ep.output()


def test_2_5_has_no_tablet_service_by_default(fakes):
    ep = Entrypoint(fakes, "2.5")
    ep.wait_for_ready()
    ep.stop()
    assert "tablet" not in Path(fakes.naoqi_bin("autoload-env")).read_text()
    assert "tablet" not in fakes.naoqi_bin("modules")
    assert not any("ALTabletService" in c for c in fakes.calls())


def test_2_5_fails_when_a_launcher_service_did_not_load(fakes):
    """Without PackageManager nothing installs: the one process must hold the launcher's too."""
    fakes.down("PackageManager")
    ep = Entrypoint(fakes, "2.5", {"NAOQI_SIM_READY_TRIES": "3"})
    assert ep.wait_exit() == 1
    assert "PackageManager" in ep.output()
    assert not (fakes.dir / "ready").exists()


def test_2_5_stands_a_pepper_when_the_config_asks(fakes):
    ep = Entrypoint(fakes, "2.5", robot_env(("stand", "on", "off")))
    ep.wait_for_ready()
    ep.stop()
    assert calls_only(fakes)[len(VISION_2D["2.8"]) + 2 : -1] == [
        f"call ALMotion.wakeUp {URL_25}"
    ]


def test_a_nao_is_not_a_robot_naoqi_2_5_boots_by_default(tmp_path):
    fakes = Fakes(tmp_path)
    entrypoint = Entrypoint(fakes, "2.5", {"NAOQI_SIM_ROBOT_VERSION": "v5"})
    assert entrypoint.proc.wait(timeout=10) == 1
    assert "unknown robot: pepper v5" in entrypoint.output()
    assert not fakes.started_naoqi()


def test_2_8_chooses_every_installed_language_the_robots_own_last(fakes):
    ep = Entrypoint(fakes, "2.8", {"NAOQI_SIM_LANGUAGES": "French,English"})
    ep.wait_for_ready()
    ep.stop()
    assert calls_only(fakes) == expected_calls("2.8", ("French", "English"))
    url = URLS["2.8"]
    # the dialog's language ends on French, the first of the list (then the library, rest, ready)
    assert calls_only(fakes)[-4] == f"call ALDialog.setLanguage French {url}"


def test_2_8_leaves_out_a_language_the_recognition_does_not_have(fakes):
    """Danish speaks (its voice is fetched) but has no recognition model: it is not chosen, on any
    of the three, and the boot goes on (a stack started by hand; the config refuses Danish)."""
    ep = Entrypoint(fakes, "2.8", {"NAOQI_SIM_LANGUAGES": "English,French,Danish"})
    ep.wait_for_ready()
    ep.stop()
    assert calls_only(fakes) == expected_calls("2.8", ("English", "French"))
    assert "Danish is not chosen" in ep.output()


@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_the_rest_may_take_longer_than_an_answer(fakes, version):
    """rest() moves the robot for about 5 s: the limit on qicli's answers does not apply to it."""
    ep = Entrypoint(
        fakes,
        version,
        {"FAKE_QICLI_REST_SECONDS": "1", "NAOQI_SIM_QICLI_TIMEOUT": "0.5"},
    )
    ep.wait_for_ready()
    ep.stop()
    assert calls_only(fakes) == expected_calls(version)


@pytest.mark.parametrize("state", list(ROBOT_STATE))
@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_the_robot_is_brought_to_the_configs_state(fakes, version, state):
    """Life first (it stands the robot up), then the posture, then the stiffness; the robot block's
    state is logged, then the sim is ready."""
    ep = Entrypoint(fakes, version, robot_env(state))
    ep.wait_for_ready()
    ep.stop()
    assert calls_only(fakes) == expected_calls(version, state=state)
    posture, stiffness, life = state
    assert f"robot: {posture}, stiffness {stiffness}, life {life}" in ep.output()


@pytest.mark.parametrize(
    ("zones", "calls"),
    [
        # zones that grow: the second distance first, the first would be refused over 2.5
        (
            "3.0,4.0,60.0",
            (
                "setSecondLimitDistance 4.0",
                "setFirstLimitDistance 3.0",
                "setLimitAngle 60.0",
            ),
        ),
        # zones that shrink under the first's 1.5 m: the first distance first
        (
            "0.5,1.0,90.0",
            (
                "setFirstLimitDistance 0.5",
                "setSecondLimitDistance 1.0",
                "setLimitAngle 90.0",
            ),
        ),
        # exactly 1.5: the first distance first, then the second
        (
            "1.0,1.5,30.0",
            (
                "setFirstLimitDistance 1.0",
                "setSecondLimitDistance 1.5",
                "setLimitAngle 30.0",
            ),
        ),
    ],
)
@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_the_engagement_zones_are_set_before_the_robots_state(
    fakes, version, zones, calls
):
    state = ("stand", "on", "on")  # Life starts with them
    ep = Entrypoint(
        fakes, version, {**robot_env(state), "NAOQI_SIM_ENGAGEMENT_ZONES": zones}
    )
    ep.wait_for_ready()
    ep.stop()
    assert calls_only(fakes) == expected_calls(version, state=state, zones=calls)
    first, second, angle = zones.split(",")
    assert f"engagement zones: {first} m, {second} m, {angle} degrees" in ep.output()


def test_a_naos_engagement_zones_call_nothing(fakes):
    ep = Entrypoint(fakes, "2.1", {"NAOQI_SIM_ENGAGEMENT_ZONES": ""})
    ep.wait_for_ready()
    ep.stop()
    assert not any("ALEngagementZones" in c for c in calls_only(fakes))
    assert "engagement zones" not in ep.output()


def test_a_refused_engagement_zone_fails_the_boot(fakes):
    ep = Entrypoint(
        fakes,
        "2.8",
        {
            "NAOQI_SIM_ENGAGEMENT_ZONES": "1.0,2.0,200.0",
            "FAKE_QICLI_REFUSE": "ALEngagementZones.setLimitAngle",
        },
    )
    assert ep.wait_exit() == 1
    assert "ALEngagementZones.setLimitAngle 200.0 failed" in ep.output()
    assert not any(c.startswith("call ALMotion") for c in calls_only(fakes))


def test_a_robot_that_did_not_sit_fails_the_boot(fakes):
    ep = Entrypoint(
        fakes,
        "2.1",
        {**robot_env(("sit", "on", "off")), "FAKE_QICLI_POSTURE": "Crouch"},
    )
    assert ep.wait_exit() == 1
    assert "the robot did not sit" in ep.output()


def test_2_1_sets_the_dialog_to_the_robots_language_when_the_recognition_has_it(fakes):
    ep = Entrypoint(fakes, "2.1", {"NAOQI_SIM_LANGUAGES": "French,English"})
    ep.wait_for_ready()
    ep.stop()
    assert f"call ALDialog.setLanguage French {URLS['2.1']}" in calls_only(fakes)
    fakes_danish = Entrypoint(fakes, "2.1", {"NAOQI_SIM_LANGUAGES": "Danish,English"})
    fakes_danish.wait_for_ready()
    fakes_danish.stop()
    assert not any("ALDialog.setLanguage Danish" in c for c in calls_only(fakes))
    assert "the recognition does not have Danish" in fakes_danish.output()


def test_sequence_on_2_8(fakes):
    ep = Entrypoint(fakes, "2.8")
    ep.wait_for_ready()
    ep.stop()

    url = URLS["2.8"]
    assert calls_only(fakes) == expected_calls("2.8")
    checked = REPLACED + ADDED["2.8"] + KEPT_28
    # the names checked, then the 2D calls, the languages, the rest and setReady
    last = len(expected_calls("2.8"))
    assert fakes.calls()[-len(checked) - last : -last] == [
        f"info {name} {url}" for name in checked
    ]
    assert fakes.naoqi_bin("args") == (
        f"--qi-listen-url tcp://127.0.0.1:9558 --autoload-file {fakes.tmp}/autoload.ini"
    )
    # Both built-ins' libraries left out, ours right after pythonbridge; nothing added.
    assert fakes.booted_autoload() == (
        "[core]\nlauncher\n[extra]\nbehaviormanager\naudioout\n#replaced audioplayer\n"
        f"#replaced ttsinterface\npythonbridge\n{OURS}animatedspeech\n"
        f"{MODULARITY['2.8']}{PEOPLE_OUT}{TRACKERS}alpanoramacompass\n"
        "autonomouslife\ndialog\n"
    )
    # naoqi-service inherits the loader's variables, and the port our qi services connect to.
    assert fakes.naoqi_bin("modules") == MODULES["2.8"]
    assert fakes.naoqi_bin("modules-dir") == f"{fakes.naoqi_home}/modules"
    assert fakes.naoqi_bin("port") == "9558"


def test_2_8_relays_every_services_log_into_its_output(fakes):
    """2.8's service manager writes each service's output to a file of its own: the entrypoint
    follows each into the container's output (what `naoqi-sim logs` shows), this boot's only."""
    fakes.service_logs.mkdir()
    (fakes.service_logs / "system.Naoqi.log").write_text(
        "[I] 1 2 an earlier boot: stale\n"
    )
    ep = Entrypoint(fakes, "2.8")
    ep.wait_for_ready()
    try:
        naoqi_service = fakes.service_logs / "system.Naoqi.log"
        naoqi_service.write_text(
            '[I] 1 2 audio.alspeechrecognition: result: "hello", confidence 0.8000\n'
        )
        dialog = fakes.service_logs / "dialog.ALDialog.log"  # a file that appears later
        dialog.write_text("[I] 1 2 Dialog: Human: hello\n")
        with naoqi_service.open("a") as f:  # and a line added to a followed file
            f.write("[I] 1 2 audio.alspeechrecognition: listening OFF: paused\n")
        end = time.time() + 5
        while "listening OFF: paused" not in ep.output() or "Human: hello" not in (
            ep.output()
        ):
            assert time.time() < end, ep.output()
            time.sleep(0.05)
    finally:
        ep.stop()
    out = ep.output()
    assert 'audio.alspeechrecognition: result: "hello", confidence 0.8000' in out
    assert "stale" not in out


def test_polls_until_naoqi_answers(fakes):
    ep = Entrypoint(fakes, "2.1", {"FAKE_QICLI_READY_AFTER": "4"})
    ep.wait_for_ready()
    ep.stop()
    assert (
        "NAOqi ready after 8 polls" in ep.output()
    )  # four refusals, then 1 + 3 stable


def test_waits_for_the_package_services_and_a_settled_list(fakes):
    # 2.8's ALDialog (a package service) only appears at the 3rd listing, and ALAudioPlayer keeps
    # the list changing until the 6th: stable at polls 7, 8, 9, so nothing is checked before.
    ep = Entrypoint(fakes, "2.8", {"FAKE_QICLI_LATE": "ALDialog:3,ALAudioPlayer:6"})
    ep.wait_for_ready()
    ep.stop()
    assert "NAOqi ready after 9 polls" in ep.output()
    assert listings(fakes) == 9


def test_gives_up_when_naoqi_never_answers(fakes):
    fakes.down("ALLauncher")
    ep = Entrypoint(fakes, "2.1", {"NAOQI_SIM_READY_TRIES": "3"})
    assert ep.wait_exit() == 1
    assert "not ready after 3 polls" in ep.output()
    assert "naoqi-sim ready" not in ep.output()
    assert calls_only(fakes) == []


@pytest.mark.parametrize(
    "version, missing",
    [("2.1", "ALPythonBridge"), ("2.1", "ALDialog"), ("2.8", "ALAutonomousLife")],
)
def test_gives_up_when_a_required_service_never_appears(fakes, version, missing):
    fakes.down(missing)
    ep = Entrypoint(fakes, version, {"NAOQI_SIM_READY_TRIES": "3"})
    assert ep.wait_exit() == 1
    assert "not ready after 3 polls" in ep.output()
    assert missing in ep.output()
    assert calls_only(fakes) == []


@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_fails_fast_when_naoqi_stops_answering(fakes, version):
    """Every poll hangs: the boot fails after three timed-out polls, in about a second here,
    not after the 120 polls (minutes) that only end when Docker calls the container unhealthy."""
    started = time.time()
    ep = Entrypoint(
        fakes, version, {"FAKE_QICLI_HANG": "1-999", "NAOQI_SIM_QICLI_TIMEOUT": "0.3"}
    )
    assert ep.wait_exit() == 1
    assert time.time() - started < 5
    out = ep.output()
    assert out.count("qicli info did not answer in 0.3s") == 3
    assert "NAOqi stopped answering: qicli info timed out 3 times in a row" in out
    assert "naoqi-sim ready" not in out


def test_a_poll_that_hangs_once_does_not_fail_the_boot(fakes):
    ep = Entrypoint(
        fakes, "2.8", {"FAKE_QICLI_HANG": "2-2", "NAOQI_SIM_QICLI_TIMEOUT": "0.3"}
    )
    ep.wait_for_ready()
    ep.stop()
    assert "qicli info did not answer in 0.3s (1 in a row)" in ep.output()


def test_says_what_it_is_still_waiting_for(fakes):
    fakes.down("ALDialog")
    ep = Entrypoint(fakes, "2.8", {"NAOQI_SIM_READY_TRIES": "12"})
    assert ep.wait_exit() == 1
    assert "[entrypoint] still waiting for: ALDialog (poll 10)" in ep.output()


@pytest.mark.parametrize("version", ["2.1", "2.8"])
@pytest.mark.parametrize(
    "missing, what",
    [
        (
            "ALTextToSpeech",
            "replaced",
        ),  # the speech front did not load: no ALTextToSpeech at all
        ("ALAudioPlayer", "replaced"),
        ("_NaoqiSimTextToSpeech", "added"),  # a core failed to import
        ("_NaoqiSimAudioPlayer", "added"),
        ("ALAudioDevice", "added"),
        ("_NaoqiSimAudioRelay", "added"),  # the relay registered nothing
        ("ALPeoplePerception", "replaced"),
        ("ALFaceDetection", "added"),
        ("ALSpeechRecognition", "added"),
        ("ALEngagementZones", "added"),  # a stub
    ],
)
def test_fails_when_one_of_our_names_does_not_register(fakes, version, missing, what):
    fakes.down(missing)
    ep = Entrypoint(fakes, version)
    assert ep.wait_exit() == 1
    assert f"{what} service {missing} does not answer" in ep.output()
    assert "naoqi-sim ready" not in ep.output()
    assert not [c for c in fakes.calls() if "setReady" in c]


def test_fails_when_an_added_built_in_registers_nothing(fakes):
    fakes.down("ALBasicAwareness")
    ep = Entrypoint(fakes, "2.1")
    assert ep.wait_exit() == 1
    assert "added built-in service ALBasicAwareness does not answer" in ep.output()
    assert not [c for c in fakes.calls() if "setReady" in c]


@pytest.mark.parametrize(
    "version, entry", [("2.1", "audioout"), ("2.8", "pythonbridge")]
)
def test_refuses_a_suite_autoload_without_an_entry_it_edits(fakes, version, entry):
    # Without it the copy would boot without our modules, or with the built-ins in their place.
    fakes.autoload.write_text(AUTOLOAD.replace(f"{entry}\n", ""))
    ep = Entrypoint(fakes, version)
    assert ep.wait_exit() == 1
    assert f"has no entry {entry}" in ep.output()
    assert not fakes.started_naoqi()


def test_fails_when_the_status_module_is_missing(fakes):
    fakes.down("NaoqiSim")
    ep = Entrypoint(fakes, "2.1")
    assert ep.wait_exit() == 1
    assert "NaoqiSim.setReady failed" in ep.output()
    assert "naoqi-sim ready" not in ep.output()


def test_fails_when_naoqi_bin_dies(fakes):
    fakes.down("ALLauncher")
    ep = Entrypoint(fakes, "2.1", {"FAKE_NAOQI_EXIT": "3"})
    assert ep.wait_exit() == 1
    assert "naoqi-bin exited" in ep.output()


CRASH_TRACE = [
    "[entrypoint] NAOqi crashed: *** Aborted",
    "[entrypoint]   Backtrace:",
    "[entrypoint]   /lib/x86_64-linux-gnu/libc.so.6(abort+0x148)[0x7ffffea3c028]",
    "[entrypoint]   /opt/naoqi/lib/libalmotion.so(+0x12d3a9)[0x7fffff1243a9]",
]


def crash_trace_env(fakes: Fakes) -> dict[str, str]:
    """libSegFault stands in as an empty file: the entrypoint preloads what is there."""
    library = fakes.dir / "libSegFault.so"
    library.touch()
    return {"NAOQI_SIM_CRASH_TRACE": str(library)}


def test_2_1_preloads_the_crash_trace_into_naoqi_bin(fakes):
    ep = Entrypoint(fakes, "2.1", crash_trace_env(fakes))
    ep.wait_for_ready()
    assert fakes.naoqi_bin("preload") == str(fakes.dir / "libSegFault.so")
    assert "NAOqi crashed" not in ep.output()


def test_2_1_without_the_library_starts_naoqi_bin_as_it_is(fakes):
    ep = Entrypoint(
        fakes, "2.1", {"NAOQI_SIM_CRASH_TRACE": str(fakes.dir / "absent.so")}
    )
    ep.wait_for_ready()
    assert fakes.naoqi_bin("preload") == "unset"


def test_a_crash_at_boot_prints_naoqis_backtrace(fakes):
    (fakes.dir / "crash").touch()
    ep = Entrypoint(fakes, "2.1", crash_trace_env(fakes))
    assert ep.wait_exit() == 1
    out = ep.output().splitlines()
    assert "[entrypoint] naoqi-bin exited" in out
    start = out.index(CRASH_TRACE[0])
    assert out[start : start + len(CRASH_TRACE)] == CRASH_TRACE
    assert "RAX" not in ep.output() and "Memory map" not in ep.output()


def test_a_crash_after_ready_prints_naoqis_backtrace(fakes):
    ep = Entrypoint(fakes, "2.1", crash_trace_env(fakes))
    ep.wait_for_ready()
    (fakes.dir / "crash").touch()
    ep.wait_exit()
    out = ep.output().splitlines()
    start = out.index(CRASH_TRACE[0])
    assert out[start : start + len(CRASH_TRACE)] == CRASH_TRACE


def test_a_restart_does_not_print_the_last_runs_crash(fakes):
    (fakes.dir / "crash").touch()
    env = crash_trace_env(fakes)
    Entrypoint(fakes, "2.1", env).wait_exit()
    (fakes.dir / "crash").unlink()
    ep = Entrypoint(fakes, "2.1", env)
    ep.wait_for_ready()
    ep.stop()
    assert "NAOqi crashed" not in ep.output()


@pytest.mark.parametrize("style", ["2.1", "2.8"])
def test_healthcheck_follows_the_ready_flag(fakes, style):
    def run() -> int:
        env = fakes.env({"FAKE_QICLI_STYLE": style})
        return subprocess.run(
            ["bash", str(HEALTHCHECK)], env=env, check=False
        ).returncode

    assert run() == 1  # NaoqiSim answers false before setReady
    (fakes.dir / "ready").touch()
    assert run() == 0
    (fakes.dir / "down").write_text("NaoqiSim")
    assert run() == 1  # the service is gone
    assert all("tcp://127.0.0.1:9559" in c for c in fakes.calls())


@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_fails_when_a_vision_module_cannot_be_put_in_2d(fakes, version):
    fakes.down("ALMovementDetection")
    ep = Entrypoint(fakes, version)
    assert ep.wait_exit() == 1
    assert "ALMovementDetection._setDetectionMode 2D failed" in ep.output()
    assert not [c for c in fakes.calls() if "setReady" in c]


def test_2_8_makes_the_loopback_naoqi_before_naoqi_starts(fakes):
    ep = Entrypoint(fakes, "2.8")
    ep.wait_for_ready()
    assert fakes.iptables() == [
        f"-w -t nat -C {LOOPBACK_RULE}",
        f"-w -t nat -A {LOOPBACK_RULE}",
    ]
    assert fakes.naoqi_bin("loopback") == "naoqi"  # what the status module publishes
    assert "127.0.0.1:9559 is NAOqi" in ep.output()


def test_2_8_adds_the_rule_once(fakes):
    (fakes.dir / "iptables.rule").touch()  # a restarted container that kept it
    ep = Entrypoint(fakes, "2.8")
    ep.wait_for_ready()
    assert fakes.iptables() == [f"-w -t nat -C {LOOPBACK_RULE}"]
    assert fakes.naoqi_bin("loopback") == "naoqi"


def test_2_8_boots_on_when_the_host_refuses_the_redirect(fakes):
    ep = Entrypoint(fakes, "2.8", {"FAKE_IPTABLES_REFUSE": "1"})
    ep.wait_for_ready()
    assert fakes.naoqi_bin("loopback") == "gateway"
    assert "127.0.0.1:9559 stays the gateway: iptables v1.6.0" in ep.output()
    assert calls_only(fakes) == expected_calls("2.8")  # the rest of the boot as usual


def test_2_1_needs_no_redirect(fakes):
    ep = Entrypoint(fakes, "2.1")
    ep.wait_for_ready()
    assert fakes.iptables() == []
    assert fakes.naoqi_bin("loopback") == "naoqi"  # its broker is 9559
    assert fakes.naoqi_bin("port") == "9559"  # where our modules reach it


# --- A sim on another port (specs/runtime/several-sims.md; container.md, "A sim on another port")


def redirect_to(port: int) -> str:
    return (
        f"OUTPUT -o lo -p tcp -d 127.0.0.1 --dport 9559 -j REDIRECT --to-ports {port}"
    )


def test_2_1_on_another_port_listens_there_and_redirects_9559_to_it(fakes):
    ep = Entrypoint(fakes, "2.1", {"NAOQI_SIM_PUBLIC_PORT": "9659"})
    ep.wait_for_ready()
    assert fakes.naoqi_bin("args").startswith("-b 0.0.0.0 -p 9659 --autoload-file ")
    assert all("tcp://127.0.0.1:9659" in c for c in fakes.calls())
    assert fakes.iptables() == [
        f"-w -t nat -C {redirect_to(9659)}",
        f"-w -t nat -A {redirect_to(9659)}",
    ]
    assert fakes.naoqi_bin("loopback") == "naoqi"  # redirected before NAOqi starts
    assert fakes.naoqi_bin("port") == "9659"


def test_2_1_on_another_port_boots_on_when_the_host_refuses_the_redirect(fakes):
    ep = Entrypoint(
        fakes, "2.1", {"NAOQI_SIM_PUBLIC_PORT": "9659", "FAKE_IPTABLES_REFUSE": "1"}
    )
    ep.wait_for_ready()
    assert fakes.naoqi_bin("loopback") == "nothing"  # no NAOqi on 127.0.0.1:9559
    assert "127.0.0.1:9559 stays the port of nothing" in ep.output()


def test_2_5_on_another_port_listens_there_and_gives_its_bridge_that_url(fakes):
    ep = Entrypoint(fakes, "2.5", {"NAOQI_SIM_PUBLIC_PORT": "9659"})
    ep.wait_for_ready()
    assert fakes.naoqi_bin("args").startswith(
        "--qi-standalone --qi-listen-url tcp://0.0.0.0:9659"
    )
    bridge = fakes.dir / "python2-args"
    end = time.time() + 5
    while not bridge.exists() and time.time() < end:
        time.sleep(0.05)
    assert bridge.read_text().endswith(" tcp://127.0.0.1:9659")
    assert fakes.iptables()[-1] == f"-w -t nat -A {redirect_to(9659)}"
    assert (fakes.naoqi_bin("loopback"), fakes.naoqi_bin("port")) == ("naoqi", "9659")


def test_2_8_on_the_default_port_rewrites_no_package(fakes):
    before = fakes.core_package.read_bytes()
    ep = Entrypoint(fakes, "2.8")
    ep.wait_for_ready()
    assert fakes.core_package.read_bytes() == before
    assert (
        "the gateway listens on 9559, as the image's core package has it" in ep.output()
    )


def test_2_8_on_another_port_moves_the_gateway_in_the_package_naoqi_installs(fakes):
    ep = Entrypoint(fakes, "2.8", {"NAOQI_SIM_PUBLIC_PORT": "9659"})
    ep.wait_for_ready()
    manifest = fakes.core_package_manifest()
    assert gateway_port(manifest) == "9659"
    assert "tcp://127.0.0.1:9560" in manifest  # the rest as it was
    with zipfile.ZipFile(fakes.core_package) as z:  # every entry keeps its mode bits
        assert {e.external_attr >> 16 for e in z.infolist()} == {stat.S_IFREG | 0o755}
    assert "the gateway listens on 9659, in the image's core package" in ep.output()
    # NAOqi itself stays on its loopback port, behind the gateway
    assert fakes.naoqi_bin("args").startswith("--qi-listen-url tcp://127.0.0.1:9558")


@pytest.mark.parametrize(("was", "port"), [("9600", "9659"), ("9659", "9559")])
def test_2_8_moves_the_gateway_in_the_manifest_a_package_store_installed(
    fakes, was, port
):
    """NAOqi never reinstalls a package its store holds: a store that booted on one port is
    moved to the next run's, back to 9559 included."""
    fakes.core_installed.parent.mkdir(parents=True)
    fakes.core_installed.write_text(
        CORE_MANIFEST.replace("0.0.0.0:9559", f"0.0.0.0:{was}")
    )
    before = fakes.core_package.read_bytes()
    ep = Entrypoint(fakes, "2.8", {"NAOQI_SIM_PUBLIC_PORT": port})
    ep.wait_for_ready()
    assert gateway_port(fakes.core_installed.read_text()) == port
    assert fakes.core_package.read_bytes() == before  # the image's package untouched
    assert (
        f"the gateway listens on {port}, in the installed core package" in ep.output()
    )


def test_2_8_fails_when_the_gateway_has_no_port_to_move(fakes):
    fakes.core_installed.parent.mkdir(parents=True)
    fakes.core_installed.write_text("<services/>")
    ep = Entrypoint(fakes, "2.8", {"NAOQI_SIM_PUBLIC_PORT": "9659"})
    assert ep.wait_exit() == 1
    assert "setting the gateway's port to 9659 failed: no gateway port" in ep.output()
    assert not fakes.started_naoqi()


def test_the_healthcheck_asks_naoqi_on_the_sims_port(fakes):
    (fakes.dir / "ready").touch()
    env = fakes.env({"NAOQI_SIM_PUBLIC_PORT": "9659"})
    assert (
        subprocess.run(["bash", str(HEALTHCHECK)], env=env, check=False).returncode == 0
    )
    assert fakes.calls() == ["call NaoqiSim.isReady --qi-url tcp://127.0.0.1:9659"]


@pytest.mark.parametrize(
    ("addresses", "url"),
    [
        ("192.168.97.5 ", "tcp://192.168.97.5:9559"),
        ("172.18.0.3 10.0.0.2", "tcp://172.18.0.3:9559"),
        ("", "tcp://127.0.0.1:9559"),
    ],
)
def test_2_8_healthcheck_goes_through_the_gateway_on_the_containers_address(
    fakes, addresses, url
):
    env = fakes.env(
        {
            "FAKE_QICLI_STYLE": "2.8",
            "NAOQI_SIM_HEALTH_VIA": "address",
            "FAKE_HOSTNAME_I": addresses,
        }
    )
    (fakes.dir / "ready").touch()
    assert (
        subprocess.run(["bash", str(HEALTHCHECK)], env=env, check=False).returncode == 0
    )
    assert fakes.calls() == [f"call NaoqiSim.isReady --qi-url {url}"]


@pytest.mark.parametrize("version", ["2.1", "2.5", "2.8"])
def test_a_stop_waits_for_naoqis_shutdown_and_exits_with_its_status(fakes, version):
    """`docker stop` signals PID 1 alone: the entrypoint forwards it, then must outlive NAOqi's
    shutdown, since its own exit would kill NAOqi mid-way."""
    ep = Entrypoint(fakes, version, {"FAKE_NAOQI_SHUTDOWN_S": "1"})
    ep.wait_for_ready()
    ep.proc.terminate()
    assert ep.wait_exit() == 0
    assert (fakes.dir / "naoqi-bin.shut-down").exists()
    assert "[entrypoint] NAOqi ended (status 0)" in ep.output()


@pytest.mark.parametrize("version", ["2.1", "2.5", "2.8"])
def test_stopping_an_entrypoint_leaves_none_of_its_processes(fakes, version):
    """These tests' own hygiene: a ready entrypoint holds `naoqi-bin` and, on 2.8, the log
    relay; left running after each test they pile up on the machine."""
    ep = Entrypoint(fakes, version)
    ep.wait_for_ready()
    assert ep.left_running()
    ep.stop()
    end = time.time() + 5
    while ep.left_running() and time.time() < end:
        time.sleep(0.05)
    assert not ep.left_running()


@pytest.mark.parametrize(
    ("version", "robot", "file"),
    [
        ("2.1", {}, "NAOH25V50.xml"),  # each NAOqi's default robot
        ("2.8", {}, "NAOH25V60.xml"),
        (
            "2.1",
            {"NAOQI_SIM_ROBOT_TYPE": "", "NAOQI_SIM_ROBOT_VERSION": ""},
            "NAOH25V50.xml",
        ),
        (
            "2.1",
            {"NAOQI_SIM_ROBOT_TYPE": "nao", "NAOQI_SIM_ROBOT_VERSION": "v4"},
            "NAOH25V40.xml",
        ),
        (
            "2.8",
            {"NAOQI_SIM_ROBOT_TYPE": "nao", "NAOQI_SIM_ROBOT_VERSION": "v6"},
            "NAOH25V60.xml",
        ),
    ],
)
def test_naoqi_starts_as_the_configs_robot(tmp_path, version, robot, file):
    fakes = Fakes(tmp_path)
    entrypoint = Entrypoint(fakes, version, robot)
    try:
        entrypoint.wait_for_ready()
    finally:
        entrypoint.stop()
    # NAOqi found its preference naming the robot's model file, and nothing else changed in it
    assert fakes.naoqi_bin("model-preference") == MODEL_PREFERENCE.strip().replace(
        "JULIETTEY20B2C.xml", file
    )
    # the status module is told the file, whose keys it publishes
    assert fakes.naoqi_bin("model-file") == str(fakes.models / file)
    assert f"({file})" in entrypoint.output()


@pytest.mark.parametrize(
    ("robot", "why"),
    [
        ({"NAOQI_SIM_ROBOT_TYPE": "pepper"}, "unknown robot: pepper v5"),
        ({"NAOQI_SIM_ROBOT_VERSION": "v7"}, "unknown robot: nao v7"),
    ],
)
def test_an_unknown_robot_fails_the_boot_before_naoqi_starts(tmp_path, robot, why):
    fakes = Fakes(tmp_path)
    entrypoint = Entrypoint(fakes, "2.1", robot)
    assert entrypoint.proc.wait(timeout=10) == 1
    assert why in entrypoint.output()
    assert not fakes.started_naoqi()


def test_a_robot_the_suite_has_no_model_of_fails_the_boot(tmp_path):
    fakes = Fakes(tmp_path)
    (fakes.models / "NAOH25V60.xml").unlink()
    entrypoint = Entrypoint(fakes, "2.8")
    assert entrypoint.proc.wait(timeout=10) == 1
    assert "no model file NAOH25V60.xml" in entrypoint.output()
    assert not fakes.started_naoqi()


@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_fails_when_the_posture_library_cannot_be_trimmed(fakes, version):
    """A sim whose family could read lying is not a ready sim."""
    ep = Entrypoint(
        fakes, version, {"FAKE_QICLI_REFUSE": "_NaoqiSimPostureLibrary.trim"}
    )
    assert ep.wait_exit() != 0
    assert "_NaoqiSimPostureLibrary.trim failed" in ep.output()
    assert not any(
        "ALMotion" in c for c in calls_only(fakes)
    )  # nothing moved the robot


@pytest.mark.parametrize("version", ["2.1", "2.8"])
def test_the_log_says_what_the_library_lost_before_the_robot_moves(fakes, version):
    ep = Entrypoint(fakes, version)
    ep.wait_for_ready()
    ep.stop()
    out = ep.output()
    loaded = out.index("posture library loaded without its lying entries")
    assert "[erased,kept] [77,58]" in out[loaded:].splitlines()[0]
    assert loaded < out.index("robot: crouch")
