"""A Pepper's tablet on the 2.5 sim (specs/services/tablet.md), as an application and a test use
it: a page from an installed package's html/ folder shown with ALTabletService, read and clicked
with the test's own Playwright through `sim.tablet.cdp_url`, its event received as `onJSEvent`; a
touch from `sim.tablet` received as `onTouchDown`; an image and an input dialog; the page's
QiSession through the robot's web server; and Life clearing the tablet as on a Pepper."""

import time
import urllib.request

import pytest
from playwright.sync_api import sync_playwright
from support import wait_until

from naoqi_sim.tablet import TabletClient

APPS = "/home/nao/.local/share/PackageManager/apps"
PAGE = """<!DOCTYPE html>
<html><head><meta name="viewport" content="width=1280, user-scalable=no">
<script src="/libs/qimessaging/2/qimessaging.js"></script></head>
<body style="margin:0; background:#c33">
<h1 id="msg" style="font-size:80px; color:#fff">Welcome</h1>
<button id="go" style="font-size:60px; width:600px; height:200px">Start</button>
<p id="robot"></p>
<script>
document.getElementById('go').addEventListener('click', function () {
  document.getElementById('msg').textContent = 'Started';
  ALTabletBinding.raiseEvent('go');
});
QiSession(function (session) {
  session.service('ALTabletService').then(function (t) { return t.robotIp(); })
    .then(function (ip) { document.getElementById('robot').textContent = 'robot at ' + ip; });
});
</script>
</body></html>
"""
SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
    '<rect width="400" height="300" fill="#00aa00"/></svg>'
)
URL = "http://198.18.0.1/apps/livetablet/"


@pytest.fixture
def pepper(nao, tmp_path):
    """The running Pepper, its tablet, the test package's page installed, and the signals
    ALTabletService raised during the test."""
    if nao.version.robot != "pepper":
        pytest.skip(f"a {nao.version.robot} has no tablet")
    package = tmp_path / "livetablet"
    (package / "html").mkdir(parents=True)
    (package / "html" / "index.html").write_text(PAGE)
    (package / "html" / "pic.svg").write_text(SVG)
    nao.container.copy_in(package, APPS + "/")
    tablet = nao.service("ALTabletService")
    signals: list[tuple[str, tuple]] = []
    links = []
    for name in (
        "onTouchDown",
        "onTouchDownRatio",
        "onJSEvent",
        "onPageFinished",
        "onImageLoaded",
        "onInputText",
    ):
        signal = getattr(tablet, name)
        links.append(
            (signal, signal.connect(lambda *a, _n=name: signals.append((_n, a))))
        )
    nao.signals = signals
    yield nao
    for signal, link in links:
        signal.disconnect(link)
    tablet.hide()


def fired(nao, name):
    return [a for n, a in nao.signals if n == name]


def test_the_robots_tablet_is_connected(pepper):
    assert pepper.service("ALMemory").getData("NaoqiSim/Tablet")
    assert pepper.service("ALTabletService").robotIp() == "198.18.0.1"
    assert pepper.sim.tablet.state()["connected"] is True


def test_a_page_shown_read_and_clicked_with_playwright(pepper):
    tablet = pepper.service("ALTabletService")
    assert tablet.showWebview(URL) is True
    wait_until(lambda: bool(fired(pepper, "onPageFinished")), 5, "the page finished")
    pepper.sim.tablet.wait_for("web", 5)
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(pepper.sim.tablet.cdp_url)
        page = TabletClient.web_frame(browser)
        assert page.url == URL
        assert page.locator("#msg").inner_text() == "Welcome"
        # the page's QiSession reached NAOqi through the robot's web server
        page.wait_for_function(
            "document.getElementById('robot').textContent === 'robot at 198.18.0.1'",
            timeout=10000,
        )
        page.get_by_role("button", name="Start").click()
        page.wait_for_function(
            "document.getElementById('msg').textContent === 'Started'"
        )
    wait_until(lambda: fired(pepper, "onJSEvent") == [("go",)], 5, "onJSEvent('go')")
    # a click is a touch: in the page's CSS pixels, on the web view
    down = fired(pepper, "onTouchDownRatio")[-1]
    assert down[2] == "BrowserActivity"


def test_a_touch_from_sim_tablet_is_a_finger_on_the_screen(pepper):
    tablet = pepper.service("ALTabletService")
    tablet.hideWebview()
    pepper.sim.tablet.wait_for("idle", 5)
    pepper.sim.tablet.touch(640, 400)
    wait_until(lambda: bool(fired(pepper, "onTouchDown")), 5, "onTouchDown")
    assert fired(pepper, "onTouchDown")[-1] == pytest.approx((640.0, 400.0))
    assert fired(pepper, "onTouchDownRatio")[-1] == pytest.approx(
        (0.5, 0.5, "OpenGLActivity")
    )


def test_the_screenshot_shows_what_is_on_screen(pepper):
    tablet = pepper.service("ALTabletService")
    assert tablet.showWebview(URL) is True
    pepper.sim.tablet.wait_for("web", 5)
    time.sleep(0.5)  # the page painted
    shot = pepper.sim.tablet.screenshot()
    assert shot.shape == (800, 1280, 3)
    assert tuple(shot[700, 1200]) == pytest.approx(
        (204, 51, 51), abs=12
    )  # the page's red
    assert tablet.showImage(URL + "pic.svg") is True
    pepper.sim.tablet.wait_for("image", 5)
    wait_until(lambda: bool(fired(pepper, "onImageLoaded")), 5, "onImageLoaded")
    time.sleep(0.5)
    assert tuple(pepper.sim.tablet.screenshot()[400, 640]) == pytest.approx(
        (0, 170, 0), abs=12
    )


def test_an_input_dialog_typed_into_and_answered(pepper):
    tablet = pepper.service("ALTabletService")
    tablet.showInputTextDialog("Your name?", "OK", "Cancel")
    pepper.sim.tablet.wait_for(lambda s: bool(s.get("dialog")), 5)
    time.sleep(0.3)
    pepper.sim.tablet.type("Pepper")
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(pepper.sim.tablet.cdp_url)
        box = TabletClient.page(browser).locator("#dialog-ok").bounding_box()
    assert box is not None
    pepper.sim.tablet.touch(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    wait_until(lambda: bool(fired(pepper, "onInputText")), 5, "onInputText")
    assert fired(pepper, "onInputText")[-1] == (1, "Pepper")
    pepper.sim.tablet.wait_for(lambda s: s.get("dialog") is None, 5)


def test_a_page_is_served_to_a_desktop_browser_too(pepper):
    with urllib.request.urlopen(
        "http://127.0.0.1:9566/apps/livetablet/", timeout=5
    ) as r:
        assert b"ALTabletBinding.raiseEvent" in r.read()
    with urllib.request.urlopen(
        "http://127.0.0.1:9566/libs/qi/2/qi.js", timeout=5
    ) as r:
        assert r.status == 200


def test_life_clears_the_tablet_as_on_a_pepper(pepper):
    """The robot's Life configuration, through _ALAutonomousTablet: going solitary brings the
    idle screen back over a page; going disabled turns the module off, the idle screen in its
    disabled state."""
    tablet = pepper.service("ALTabletService")
    life = pepper.service("ALAutonomousLife")
    autonomous = pepper.service("_ALAutonomousTablet")
    before = life.getState()
    try:
        assert tablet.showWebview(URL) is True
        pepper.sim.tablet.wait_for("web", 5)
        life.setState("solitary")
        pepper.sim.tablet.wait_for("idle", 15)
        assert autonomous.isEnabled()
        life.setState("disabled")
        state = pepper.sim.tablet.wait_for(lambda s: s["gl_state"] == 0, 15)
        assert state["view"] == "idle"
        assert not autonomous.isEnabled()
    finally:
        life.setState(before)
