"""Robot packages written as Pepper applications, using the 2.5 sim's tablet (specs/services/tablet.md,
"Steps", step 4): an application doing what Choregraphe's tablet boxes do (Show App, executeJS,
Show Image, Play Video, Tablet Touch), touched through `sim.tablet`; and a launcher of one's own, a
menu page started from the idle screen that lists the applications in the robot's language through
its QiSession and starts one through Life, which clears the tablet as the activity starts. The
packages are ours (tests-e2e/packages/naoqi_sim_test_tablet, naoqi_sim_test_menu)."""

import shutil
from pathlib import Path

import pytest
import test_life_scenario_live
from playwright.sync_api import sync_playwright
from support import wait_until
from test_life_scenario_live import PACKAGES, build

from naoqi_sim.tablet import TabletClient

TABLET_APP = "naoqi_sim_test_tablet"
MENU = "naoqi_sim_test_menu"
APP = "naoqi_sim_test_app"
JAPANESE = "naoqi_sim_test_japanese"  # the test application, its manifest Japanese only


def pepper_only(nao) -> None:
    if nao.version.robot != "pepper":
        pytest.skip(f"a {nao.version.robot} has no tablet")


def japanese_package(tmp_path: Path) -> Path:
    """The test application as a package supporting Japanese only, under another uuid."""
    src = tmp_path / "src"
    shutil.copytree(PACKAGES / APP, src / JAPANESE)
    manifest = src / JAPANESE / "manifest.xml"
    manifest.write_text(
        manifest.read_text()
        .replace(f'uuid="{APP}"', f'uuid="{JAPANESE}"')
        .replace(
            "<language>en_US</language><language>fr_FR</language>",
            "<language>ja_JP</language>",
        )
    )
    original = test_life_scenario_live.PACKAGES
    test_life_scenario_live.PACKAGES = src
    try:
        return build(JAPANESE, tmp_path)
    finally:
        test_life_scenario_live.PACKAGES = original


@pytest.fixture
def packages(nao, tmp_path):
    """Installs the named packages (and the Japanese one), removing them after the test, the
    menu's service stopped first."""
    pepper_only(nao)
    pm = nao.service("PackageManager")
    installed: list[str] = []

    def install(*names: str) -> None:
        for name in names:
            if pm.hasPackage(name):  # left by an interrupted run: the volume keeps it
                remove(name)
            pkg = (
                japanese_package(tmp_path)
                if name == JAPANESE
                else build(name, tmp_path)
            )
            nao.container.copy_in(pkg, f"/tmp/{name}.pkg")
            assert pm.install(f"/tmp/{name}.pkg"), name
            installed.append(name)

    def remove(name: str) -> None:
        if name == MENU:
            nao.service("ALServiceManager").stopService("NaoqiSimTestMenu")
        pm.removePkg(name)

    yield install
    for name in installed:
        remove(name)


class Steps:
    """What the tablet application reports on NaoqiSimTest/Tablet, in order."""

    def __init__(self, nao, key: str):
        self.values: list = []
        self.subscriber = nao.service("ALMemory").subscriber(key)
        self.link = self.subscriber.signal.connect(self.values.append)

    def wait(self, value, timeout: float):
        def check() -> bool:
            failed = [v for v in self.values if str(v).startswith("failed")]
            assert not failed, failed
            return value in self.values

        wait_until(check, timeout, f"{value!r} reported, after {self.values}")

    def close(self) -> None:
        self.subscriber.signal.disconnect(self.link)


def test_an_application_runs_the_tablet_boxes_as_on_a_pepper(nao, packages):
    """Show App, a touch on its page raising an event the application waits for, executeJS, Show
    Image, Play Video to its end, then Tablet Touch: each step on the screen as the application
    asked, and the touches from `sim.tablet`."""
    packages(TABLET_APP)
    steps = Steps(nao, "NaoqiSimTest/Tablet")
    tablet = nao.sim.tablet
    try:
        nao.service("ALBehaviorManager").startBehavior(f"{TABLET_APP}/.")
        steps.wait("page", 15)
        state = tablet.wait_for("web", 5)
        assert state["web_url"] == f"http://198.18.0.1/apps/{TABLET_APP}/"
        tablet.touch(640, 400)  # the page is one button
        steps.wait("js ran", 15)
        assert tablet.wait_for("image", 5)["image"].endswith(f"/{TABLET_APP}/pic.svg")
        steps.wait("video", 10)
        assert tablet.wait_for("video", 2)["video"].endswith(f"/{TABLET_APP}/clip.mp4")
        steps.wait("video finished", 20)  # the 3 s clip played to its end
        steps.wait("waiting for a touch", 5)
        assert tablet.state()["view"] == "idle"
        tablet.touch(100, 200)
        steps.wait("touch 100 200", 5)
    finally:
        steps.close()
        nao.service("ALBehaviorManager").stopBehavior(f"{TABLET_APP}/.")


def test_a_menu_of_ones_own_started_from_the_idle_screen(nao, packages):
    """A touch on the idle screen shows the menu; it lists the applications in the robot's language,
    the Japanese one left out; touching one starts it through Life, which clears the tablet."""
    packages(MENU, APP, TABLET_APP, JAPANESE)
    memory = nao.service("ALMemory")
    life = nao.service("ALAutonomousLife")
    tablet = nao.sim.tablet
    wait_until(
        lambda: "NaoqiSimTestMenu" in {s["name"] for s in nao.session.services()},
        30,
        "the menu's service registered",
    )
    started: list = []
    subscriber = memory.subscriber("NaoqiSimTest/AppStarted")
    link = subscriber.signal.connect(started.append)
    before = life.getState()
    try:
        life.setState("solitary")
        tablet.wait_for("idle", 15)
        tablet.touch(640, 400)
        state = tablet.wait_for("web", 10)
        assert state["web_url"] == f"http://198.18.0.1/apps/{MENU}/"
        with sync_playwright() as p:
            page = TabletClient.web_frame(p.chromium.connect_over_cdp(tablet.cdp_url))
            page.wait_for_selector("body[data-ready=yes]", timeout=15000)
            assert page.locator("button").all_inner_texts() == [
                "naoqi-sim test application",
                "naoqi-sim tablet test",
            ]
            box = page.get_by_role(
                "button", name="naoqi-sim test application"
            ).bounding_box()
            scale = 1280 / page.evaluate("innerWidth")  # CSS pixels to the screen's
        assert box is not None
        tablet.touch(
            (box["x"] + box["width"] / 2) * scale,
            (box["y"] + box["height"] / 2) * scale,
        )
        wait_until(lambda: bool(started), 15, "the application started")
        tablet.wait_for("idle", 5)  # Life cleared the menu as the activity started
    finally:
        subscriber.signal.disconnect(link)
        life.setState(before)


def test_life_refuses_an_application_without_the_robots_language(nao, packages):
    packages(JAPANESE)
    life = nao.service("ALAutonomousLife")
    before = life.getState()
    try:
        life.setState("solitary")
        with pytest.raises(RuntimeError, match="permission violation.*language"):
            life.switchFocus(f"{JAPANESE}/.")
        assert life.focusedActivity() == ""
    finally:
        life.setState(before)
