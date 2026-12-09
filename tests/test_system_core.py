"""ALSystem's core (specs/services/system.md): what it says about the robot, from a given
environment, hostname, memory, mounts and zone files; what it refuses; the methods per version;
every call logged."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import naoqi_sim_system_core as core
import pytest

pytestmark = pytest.mark.container_code

MODELS = "/opt/naoqi/share/alrobotmodel/models"
NAO_21 = {
    "NAOQI_SIM_NAOQI_VERSION": "2.1.4.13",
    "NAOQI_SIM_ROBOT_MODEL_FILE": f"{MODELS}/NAOH25V50.xml",
}
PEPPER_25 = {
    "NAOQI_SIM_NAOQI_VERSION": "2.5.10.7",
    "NAOQI_SIM_ROBOT_MODEL_FILE": f"{MODELS}/JULIETTEY20B2C.xml",
}
NAO_28 = {
    "NAOQI_SIM_NAOQI_VERSION": "2.8.7.4",
    "NAOQI_SIM_ROBOT_MODEL_FILE": f"{MODELS}/NAOH25V60.xml",
}
MEMINFO = "MemTotal:        8040772 kB\nMemFree:          512000 kB\nMemAvailable:    6000000 kB\n"
MOUNTS = (
    "overlay / overlay rw,relatime 0 0\n"
    "proc /proc proc rw 0 0\n"
    "/dev/vda1 /home/nao ext4 rw,relatime 0 0\n"
    "/dev/vda1 /home/nao/.local/share/PackageManager ext4 rw 0 0\n"
)


def statvfs(path):
    assert path == "/home/nao"
    return SimpleNamespace(f_blocks=1000, f_bavail=250, f_frsize=4096)


@pytest.fixture
def files(tmp_path: Path) -> SimpleNamespace:
    (tmp_path / "meminfo").write_text(MEMINFO)
    (tmp_path / "mounts").write_text(MOUNTS)
    zones = tmp_path / "zoneinfo"
    (zones / "Europe").mkdir(parents=True)
    (zones / "Europe" / "Paris").write_text("TZif")
    (zones / "Asia").mkdir()
    (zones / "Asia" / "Tokyo").write_text("TZif")
    return SimpleNamespace(dir=tmp_path, zones=zones)


def system(files, env=NAO_21, hostname="bobby", log=None) -> core.System:
    return core.System(
        env=env,
        hostname=hostname,
        meminfo=str(files.dir / "meminfo"),
        mounts=str(files.dir / "mounts"),
        zoneinfo=str(files.zones),
        statvfs=statvfs,
        log=log,
    )


def test_says_the_images_naoqi_version_as_a_robot_does(files):
    s = system(files)
    assert s.call("systemVersion", []) == "2.1.4.13"  # a real NAO 2.1.4.13's answer
    assert s.call("previousSystemVersion", []) == ""  # not just updated


@pytest.mark.parametrize(
    ("env", "build_id"),
    [
        (NAO_21, "nao-naoqi-sim-2.1.4.13"),
        (PEPPER_25, "pepper-naoqi-sim-2.5.10.7"),
        (NAO_28, "nao-naoqi-sim-2.8.7.4"),
    ],
)
def test_system_info_names_the_robot_the_sim_runs(files, env, build_id):
    """A Pepper's settings page tells a NAO by `nao-` in the build id."""
    version, date, bid = system(files, env=env).call("systemInfo", [])
    assert version == env["NAOQI_SIM_NAOQI_VERSION"]
    assert date == ""
    assert bid == build_id
    assert bid.startswith("nao-") == (env is not PEPPER_25)


def test_the_robots_name_is_the_hostname_and_cannot_be_changed(files):
    s = system(files, hostname="bobby")
    assert s.call("robotName", []) == "bobby"
    assert s.call("setRobotName", ["nao2"]) is False
    assert s.call("robotName", []) == "bobby"


def test_without_a_hostname_given_it_reads_the_machines(files):
    s = core.System(env=NAO_21, meminfo=str(files.dir / "meminfo"))
    import socket

    assert s.call("robotName", []) == socket.gethostname()


def test_a_known_time_zone_is_kept_an_unknown_one_refused(files):
    s = system(files)
    assert s.call("timezone", []) == "Etc/Universal"
    assert s.call("setTimezone", ["Asia/Tokyo"]) is True
    assert s.call("timezone", []) == "Asia/Tokyo"
    for bad in [
        "Mars/Olympus",
        "",
        "../zoneinfo/Europe/Paris",
        "/etc/passwd",
        "Europe",
        3,
    ]:
        assert s.call("setTimezone", [bad]) is False, bad
    assert s.call("timezone", []) == "Asia/Tokyo"


def test_memory_in_kb_from_the_containers_meminfo(files):
    s = system(files)
    assert s.call("totalMemory", []) == 8040772
    assert s.call("freeMemory", []) == 6000000  # available, not merely free


def test_free_memory_falls_back_to_memfree_on_an_old_kernel(files):
    (files.dir / "meminfo").write_text("MemTotal: 2048 kB\nMemFree: 1024 kB\n")
    assert system(files).call("freeMemory", []) == 1024


def test_disk_free_describes_the_user_data_partition_in_bytes(files):
    s = system(files)
    for show_all in (False, True):  # `all` has no effect, as on 2.8
        assert s.call("diskFree", [show_all]) == [
            ["/dev/vda1", "/home/nao", 4096000, 1024000]
        ]


def test_disk_sizes_fit_2_1s_answers_as_doubles(files):
    """A 2.1 ALModule answers integers in 32 bits: a 561 GB disk came back as 1.7 GB, its free
    space larger than its size (measured Dec 9, 2026). A double holds them exactly."""

    def big(path):
        return SimpleNamespace(
            f_blocks=137_000_000, f_bavail=121_000_000, f_frsize=4096
        )

    for env, kind in ((NAO_21, float), (NAO_28, int)):
        s = core.System(
            env=env, hostname="nao", mounts=str(files.dir / "mounts"), statvfs=big
        )
        [[_, _, size, free]] = s.call("diskFree", [False])
        assert type(size) is kind and type(free) is kind
        assert size == 137_000_000 * 4096 and free == 121_000_000 * 4096


def test_without_zone_files_a_well_formed_zone_is_kept(files):
    """2.8's image has no /usr/share/zoneinfo: a name of the zones' form is taken."""
    s = core.System(env=NAO_28, hostname="nao", zoneinfo=str(files.dir / "none"))
    assert s.call("setTimezone", ["America/Argentina/Buenos_Aires"]) is True
    assert s.call("timezone", []) == "America/Argentina/Buenos_Aires"
    for bad in [
        "Paris",
        "",
        "../etc/passwd",
        "/etc/passwd",
        "Europe/",
        "Europe/Paris\n",
    ]:
        assert s.call("setTimezone", [bad]) is False, bad


def test_disk_free_on_the_root_filesystem_when_home_is_not_mounted(files):
    (files.dir / "mounts").write_text(
        "overlay / overlay rw 0 0\nproc /proc proc rw 0 0\n"
    )
    assert system(files).call("diskFree", [False]) == [
        ["overlay", "/", 4096000, 1024000]
    ]


@pytest.mark.parametrize(
    ("method", "args", "what"),
    [
        ("reboot", [], "reboot the robot"),
        ("shutdown", [], "shut the robot down"),
        ("upgrade", ["/home/nao/image.opn", ""], "upgrade the system image"),
        ("changePassword", ["nao", "secret"], "change the robot's password"),
    ],
)
def test_what_it_would_do_to_the_machine_is_refused(files, method, args, what):
    with pytest.raises(RuntimeError) as e:
        system(files).call(method, args)
    assert str(e.value).startswith(f"ALSystem.{method}: naoqi-sim does not {what}")


def test_naoqis_own_calls_answer_at_once(files):
    s = system(files)
    assert s.call("_prepareNaoqiStop", []) is None
    assert s.call("_initializeSystemNotification", []) is None
    assert s.call("_boardFirmwareUpdateError", []) == []


def test_2_1_has_upgrade_and_no_factory_reset_as_a_real_nao_2_1(files):
    names21 = {name for name, _ in core.methods("2.1")}
    assert "upgrade" in names21 and "factoryReset" not in names21
    with pytest.raises(KeyError):
        system(files).call("factoryReset", ["", ""])
    for env in (PEPPER_25, NAO_28):
        s = system(files, env=env)
        with pytest.raises(RuntimeError, match="reset the robot to its factory state"):
            s.call("factoryReset", ["/home/nao/image.opn", ""])


@pytest.mark.parametrize("version", ["2.1", "2.5", "2.8"])
def test_every_method_has_an_answer(files, version):
    env = {"2.1": NAO_21, "2.5": PEPPER_25, "2.8": NAO_28}[version]
    s = system(files, env=env)
    assert s.version == version
    for name, arity in core.methods(version):
        args = [""] * arity
        try:
            s.call(name, args)
        except core.Refused:
            assert name in core.REFUSED
        else:
            assert name not in core.REFUSED


def test_a_shell_gets_one_method_per_name_with_its_arity(files):
    class Shell:
        def __init__(self, system):
            self.system = system

    core.install(Shell, "2.8", skip=("systemInfo",))
    shell = Shell(system(files, env=NAO_28))
    assert not hasattr(Shell, "systemInfo")
    assert shell.setTimezone("Europe/Paris") is True  # type: ignore[attr-defined]
    assert shell.timezone() == "Europe/Paris"  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        shell.robotName("extra")  # type: ignore[attr-defined]


def test_every_call_is_logged_with_its_answer_or_error(files, tmp_path):
    log_path = tmp_path / "system.jsonl"
    s = system(files, log=core.JsonLog(str(log_path)))
    s.call("systemVersion", [])
    with pytest.raises(RuntimeError):
        s.call("shutdown", [])
    lines = [json.loads(line) for line in log_path.read_text().splitlines()]
    assert [(e["method"], e.get("result"), "error" in e) for e in lines] == [
        ("systemVersion", "2.1.4.13", False),
        ("shutdown", None, True),
    ]
    assert "shut the robot down" in lines[1]["error"]


def test_an_unwritable_log_goes_to_stderr(capsys):
    core.JsonLog(os.path.join("/nonexistent", "dir", "system.jsonl"))(method="x")
    assert '"method": "x"' in capsys.readouterr().err
