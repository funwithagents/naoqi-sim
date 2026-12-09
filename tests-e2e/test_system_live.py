"""ALSystem on a running naoqi-sim, on each NAOqi version (specs/services/system.md): what the
robot says about itself, as a robot's does; what it would do to the machine, refused with NAOqi
still answering; and a box's ALProxy("ALSystem") in its onLoad, as Follow Me's."""

import json

import pytest
from support import _run


def field(struct, name: str, index: int):
    """A struct's field: by name from a qi service (2.5, 2.8: a dict, as a robot's), by position
    from 2.1's ALModule (a list in the struct's order)."""
    return struct[name] if isinstance(struct, dict) else struct[index]


def test_it_says_what_the_robot_runs(nao):
    system = nao.service("ALSystem")
    memory = nao.service("ALMemory")
    assert system.systemVersion() == memory.getData("NaoqiSim/NaoqiVersion")
    assert system.systemVersion() == nao.version.naoqi_version
    assert system.previousSystemVersion() == ""
    assert system.robotName() == nao.sim.config.robot.name
    info = system.systemInfo()
    assert field(info, "systemVersion", 0) == nao.version.naoqi_version
    build_id = field(info, "buildID", 2)
    robot = "pepper" if nao.version.name == "2.5" else "nao"
    assert build_id == f"{robot}-naoqi-sim-{nao.version.naoqi_version}"
    assert memory.getData("NaoqiSim/System/Source") == "stub"


def test_memory_and_disk_are_the_containers(nao):
    system = nao.service("ALSystem")
    assert 0 < system.freeMemory() <= system.totalMemory()
    [partition] = system.diskFree(False)
    path, size, free = (
        field(partition, k, i) for i, k in ((1, "path"), (2, "size"), (3, "free"))
    )
    assert path in ("/", "/home/nao")
    assert 0 < free <= size


def test_the_name_stays_and_a_known_time_zone_is_kept(nao):
    system = nao.service("ALSystem")
    name = system.robotName()
    assert system.setRobotName("somebody") is False
    assert system.robotName() == name
    before = system.timezone()
    try:
        assert system.setTimezone("Asia/Tokyo") is True
        assert system.timezone() == "Asia/Tokyo"
        assert system.setTimezone("Olympus") is False  # not a zone, on every image
        assert system.timezone() == "Asia/Tokyo"
    finally:
        system.setTimezone(before)


@pytest.mark.parametrize("method", ["reboot", "shutdown"])
def test_reboot_and_shutdown_are_refused_and_naoqi_stays(nao, method):
    with pytest.raises(RuntimeError, match=f"ALSystem.{method}: naoqi-sim does not"):
        getattr(nao.service("ALSystem"), method)()
    assert nao.service("NaoqiSim").isReady() is True


def test_a_box_that_asks_the_version_in_its_onload_runs(nao):
    """Follow Me's first box: ALProxy("ALSystem") in onLoad, then systemVersion compared with
    2.1.2. Without ALSystem the proxy raised and the behavior never loaded."""
    body = """
from naoqi import ALProxy
def run():
    system = ALProxy("ALSystem")
    return [system.systemVersion(), system.robotName()]
"""
    version, name = nao.run_in_naoqi(body)
    assert version == nao.version.naoqi_version
    assert name == nao.sim.config.robot.name


def test_every_call_is_in_the_modules_log(nao):
    nao.service("ALSystem").systemVersion()
    res = _run("docker", "exec", nao.version.container, "cat", "/home/nao/system.jsonl")
    entries = [json.loads(line) for line in res.stdout.splitlines() if line]
    assert any(e["method"] == "registered" for e in entries), entries[:3]
    assert any(e["method"] == "systemVersion" for e in entries)
