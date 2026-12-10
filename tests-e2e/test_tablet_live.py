"""A Pepper's tablet on the 2.5 sim (specs/services/tablet.md, "Tests"): what only the running
tablet can show, called over qi as an application calls `ALTabletService` and checked on the
screen itself (what the tablet shows, its screenshot, a test's own Playwright through
`sim.tablet.cdp_url`) and by the signals a client receives. Every member's answer and the state it
leaves are the fast tier's (tests/test_tablet_core.py); here, in the contract's groups: pages in
Chromium, touches through it, images, a GIF and a video drawn, the input dialog, the screen's
brightness and sleep; then the tablet in Life's lifecycle, with the live tier's own
packages (the launcher activity Life starts for a person in front of the robot); and an
application doing what Choregraphe's tablet boxes do.

The content is our own package's (tests-e2e/packages/naoqi_sim_test_tablet): a page, an image, an
animated GIF, a video and the application. A launcher's menu, a page that starts applications, is
the launcher's to test, with the same means: these tests check the features it relies on."""

import json
import subprocess
import time
import urllib.parse

import numpy as np
import pytest
from playwright.sync_api import sync_playwright
from support import wait_until
from test_life_scenario_live import LAUNCHER, build

from naoqi_sim.tablet import TabletClient

ACTIVITY = "naoqi_sim_test_activity"
PACKAGE = "naoqi_sim_test_tablet"
BASE = f"http://198.18.0.1/apps/{PACKAGE}/"
PAGE = BASE + "features.html"
SIGNALS = (
    "onPageStarted",
    "onPageFinished",
    "onLoadPageError",
    "onJSEvent",
    "onConsoleMessage",
    "onTouchDown",
    "onTouchDownRatio",
    "onTouchMove",
    "onTouchUp",
    "onImageLoaded",
    "videoStarted",
    "videoFinished",
    "onInputText",
)


@pytest.fixture(scope="module")
def _installed(nao):
    """The test package, once installed, removed after the module's tests."""
    installed: list[bool] = []
    yield installed
    if installed and nao.running:
        nao.service("PackageManager").removePkg(PACKAGE)


@pytest.fixture
def content(nao, _installed, tmp_path):
    """The test package installed (once for the module: the sim keeps it)."""
    if nao.version.robot != "pepper":
        pytest.skip(f"a {nao.version.robot} has no tablet")
    pm = nao.service("PackageManager")
    if not _installed or not pm.hasPackage(PACKAGE):
        if pm.hasPackage(PACKAGE):  # left by an interrupted run: the volume keeps it
            pm.removePkg(PACKAGE)
        nao.container.copy_in(build(PACKAGE, tmp_path), "/tmp/t.pkg")
        assert pm.install("/tmp/t.pkg")
        _installed.append(True)


class Pepper:
    """The running Pepper: its `ALTabletService`, its tablet, and the signals raised since the
    test started."""

    def __init__(self, nao):
        self.nao = nao
        self.tablet = nao.service("ALTabletService")
        self.screen = nao.sim.tablet
        self.signals: list[tuple[str, tuple]] = []
        self.links = []
        for name in SIGNALS:
            signal = getattr(self.tablet, name)
            self.links.append(
                (
                    signal,
                    signal.connect(lambda *a, _n=name: self.signals.append((_n, a))),
                )
            )

    def fired(self, name: str) -> list[tuple]:
        return [a for n, a in self.signals if n == name]

    def wait_fired(self, name: str, timeout: float = 5) -> tuple:
        wait_until(lambda: bool(self.fired(name)), timeout, name)
        return self.fired(name)[-1]

    def close(self) -> None:
        for signal, link in self.links:
            try:
                signal.disconnect(link)
            except RuntimeError:  # its service went with an unplugged tablet
                pass
        # back to the tablet's defaults: awake, lit, the idle screen (the service again: a test
        # may have unplugged the tablet, and with it the object it had)
        self.tablet = self.nao.service("ALTabletService")
        self.tablet.setBrightness(1.0)
        self.tablet.wakeUp()


@pytest.fixture
def pepper(nao, content):
    p = Pepper(nao)
    yield p
    p.close()


def shot(pepper) -> np.ndarray:
    time.sleep(0.5)  # the screen painted
    return pepper.screen.screenshot()


def color(pixels: np.ndarray, y: int, x: int) -> tuple:
    return tuple(int(v) for v in pixels[y, x])


# --- the tablet ------------------------------------------------------------------------------


def test_the_robots_tablet_is_connected(pepper):
    assert pepper.nao.service("ALMemory").getData("NaoqiSim/Tablet")
    assert pepper.tablet.robotIp() == "198.18.0.1"
    assert pepper.tablet.version()
    assert pepper.screen.state()["connected"] is True


def test_an_unplugged_tablet_takes_its_service_and_comes_back_fresh(pepper):
    """Unplugging (tablet.md, "Unplugging the tablet"): the robot loses the tablet and with it
    ALTabletService, as a Pepper whose tablet drops; plugged back, the service returns and the
    tablet starts over on its idle screen, its settings kept."""
    nao = pepper.nao

    def served() -> bool:
        return "ALTabletService" in {s["name"] for s in nao.session.services()}

    assert pepper.tablet.setVolume(7) is True
    assert pepper.tablet.showWebview(BASE + "index.html") is True
    pepper.screen.wait_for("web", 5)
    try:
        pepper.screen.unplug()
        wait_until(lambda: not served(), 5, "ALTabletService gone")
        assert not nao.service("ALMemory").getData("NaoqiSim/Tablet")
        assert pepper.screen.state()["plugged"] is False
        assert color(shot(pepper), 400, 640) == (0, 0, 0)  # the screen dark
    finally:
        pepper.screen.plug()
    wait_until(served, 5, "ALTabletService back")
    tablet = nao.service(
        "ALTabletService"
    )  # a new object: the old one went with the tablet
    pepper.tablet = tablet
    state = pepper.screen.wait_for("idle", 10)
    assert state["url"] == ""
    assert state["volume"] == 7
    assert tablet.showWebview(BASE + "index.html") is True  # and it works as before
    pepper.screen.wait_for("web", 5)
    tablet.hideWebview()
    tablet.setVolume(10)


# --- the web view ----------------------------------------------------------------------------


def test_a_page_shown_read_and_clicked_with_playwright(pepper):
    """showWebview(url): the page's loading signals and console, read and clicked with a test's
    Playwright, its `ALTabletBinding.raiseEvent` as `onJSEvent`, its QiSession through the robot's
    web server, and `executeJS` run in it."""
    assert pepper.tablet.showWebview(PAGE) is True
    pepper.wait_fired("onPageFinished")
    assert pepper.fired("onPageStarted")
    pepper.screen.wait_for("web", 5)
    with sync_playwright() as p:
        page = TabletClient.web_frame(
            p.chromium.connect_over_cdp(pepper.screen.cdp_url)
        )
        assert page.url == PAGE
        assert page.locator("#msg").inner_text() == "Welcome"
        page.wait_for_function(
            "document.getElementById('robot').textContent === 'robot at 198.18.0.1'",
            timeout=10000,
        )
        page.get_by_role("button", name="Start").click()
        page.wait_for_function(
            "document.getElementById('msg').textContent === 'Started'"
        )
    wait_until(lambda: pepper.fired("onJSEvent") == [("go",)], 5, "onJSEvent('go')")
    assert ("features page loaded",) in pepper.fired("onConsoleMessage")
    pepper.tablet.executeJS(
        "ALTabletBinding.raiseEvent(document.getElementById('msg').textContent)"
    )
    wait_until(
        lambda: pepper.fired("onJSEvent")[-1] == ("Started",), 5, "executeJS ran"
    )


@pytest.mark.parametrize(
    ("page", "size", "fills"),
    [("sized.html", (1280, 800), True), ("unsized.html", (1707, 1067), False)],
)
def test_a_pages_viewport_line_sets_the_width_it_lays_out_on(pepper, page, size, fills):
    """`width=1280`, as the documentation advises, lays the page out 1280 CSS pixels wide on the
    1280 x 800 screen, so a box of that size fills it; without the line the page lays out on
    1707 x 1067 and the box takes three quarters of the screen, white around it."""
    assert pepper.tablet.showWebview(BASE + page) is True
    pepper.screen.wait_for("web", 5)
    with sync_playwright() as p:
        frame = TabletClient.web_frame(
            p.chromium.connect_over_cdp(pepper.screen.cdp_url)
        )
        frame.wait_for_function(f"window.innerWidth === {size[0]}", timeout=5000)
        assert frame.evaluate("[window.innerWidth, window.innerHeight]") == list(size)
    pixels = shot(pepper)
    box = (34, 34, 85)  # #225
    assert color(pixels, 550, 900) == pytest.approx(box, abs=3)
    corner = color(pixels, 790, 1270)
    assert (corner == pytest.approx(box, abs=3)) is fills
    if not fills:
        assert min(corner) > 240  # the page's white


def test_a_page_sees_the_tablets_device_and_zooms_from_it(pepper):
    """A page sees the tablet's device: `screen` and its window's outer size 1707 x 1067,
    `devicePixelRatio` 0.75; the shell keeps the screen's 1280 x 800 and 1:
    a page that sets its zoom from `screen.width` (1707 / 1280, 1.334) lays out about 1280 wide
    and its 1280 x 800 box fills the screen."""
    assert pepper.tablet.showWebview(BASE + "zoomed.html") is True
    pepper.screen.wait_for("web", 5)
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(pepper.screen.cdp_url)
        frame = TabletClient.web_frame(browser)
        device = (
            "[screen.width, screen.height, screen.availWidth, screen.availHeight,"
            " devicePixelRatio, outerWidth, outerHeight]"
        )
        assert frame.evaluate(device) == [1707, 1067, 1707, 1067, 0.75, 1707, 1067]
        shell = frame.page.main_frame  # the tablet's own page: the screen's pixels
        assert shell.evaluate("[screen.width, screen.height, devicePixelRatio]") == [
            1280,
            800,
            1,
        ]
        frame.wait_for_function("Math.abs(window.innerWidth - 1280) <= 1", timeout=5000)
    pixels = shot(pepper)
    box = (34, 34, 85)  # #225
    assert color(pixels, 550, 900) == pytest.approx(box, abs=3)
    assert color(pixels, 790, 1270) == pytest.approx(box, abs=3)


@pytest.mark.parametrize(
    ("before", "page", "size"),
    [
        ("unsized.html", "measured.html", [1280, 800]),
        ("sized.html", "measured-bare.html", [1707, 1067]),
    ],
)
def test_a_page_reads_its_own_size_from_its_first_script(pepper, before, page, size):
    """The web view is sized from the page's viewport line before the page is parsed, as the
    tablet's engine lays it out from the start: what its scripts read of the window while it
    loads is its own size, never the page before's."""
    assert pepper.tablet.showWebview(BASE + before) is True
    pepper.wait_fired("onPageFinished")
    pepper.signals.clear()
    assert pepper.tablet.showWebview(BASE + page) is True
    seen = json.loads(pepper.wait_fired("onJSEvent", 10)[0])
    assert seen == [[when, *size] for when in ("head", "body", "parsed", "loaded")]


@pytest.mark.parametrize(
    ("line", "width"),
    [
        ("width=1280, user-scalable=no", 1280),
        ("width=device-width", 1707),
        ("initial-scale=1.335", 1279),  # 1707 / 1.335
        ("width=1280, initial-scale=2", 1280),  # both: the wider, 1280 over 853
        ("width=800, initial-scale=1", 1707),  # both: the wider, 1707 over 800
        ("initial-scale=3, maximum-scale=2", 854),  # the scale held to 2
        ("initial-scale=0.5, minimum-scale=1", 1707),  # the scale held to 1
        ("user-scalable=no", 1707),  # a line that asks no size
        ("", 1707),  # no line
    ],
)
def test_a_viewport_line_sets_the_layout_width_by_a_web_views_rules(
    pepper, line, width
):
    """The line a page's script writes, through the shell's rules (Chromium's, for a mobile web
    view on a device 1707 CSS pixels wide)."""
    query = "?" + urllib.parse.quote(line) if line else ""
    assert pepper.tablet.showWebview(BASE + "rules.html" + query) is True
    pepper.screen.wait_for("web", 5)
    with sync_playwright() as p:
        frame = TabletClient.web_frame(
            p.chromium.connect_over_cdp(pepper.screen.cdp_url)
        )
        frame.wait_for_function(
            f"Math.abs(window.innerWidth - {width}) <= 1", timeout=5000
        )
        height = frame.evaluate("window.innerHeight")
    assert abs(height - width * 800 / 1280) <= 1


def test_load_then_show_reload_and_hide(pepper):
    """loadUrl loads without showing; showWebview() shows what was loaded; reloadPage loads it
    again; hideWebview goes back to the idle screen."""
    assert pepper.tablet.loadUrl(PAGE) is True
    pepper.wait_fired("onPageFinished")
    assert pepper.screen.state()["view"] == "idle"
    assert pepper.tablet.showWebview() is True
    assert pepper.screen.wait_for("web", 5)["web_url"] == PAGE
    finished = len(pepper.fired("onPageFinished"))
    pepper.tablet.reloadPage(True)
    wait_until(
        lambda: len(pepper.fired("onPageFinished")) > finished, 5, "the page reloaded"
    )
    assert pepper.tablet.hideWebview() is True
    pepper.screen.wait_for("idle", 5)


def test_a_page_that_does_not_load(pepper):
    pepper.tablet.showWebview("http://198.18.0.1:81/")  # nothing listens there
    code, description, url = pepper.wait_fired("onLoadPageError", 10)
    assert (code, url) == (-6, "http://198.18.0.1:81/")  # Android's ERROR_CONNECT
    assert "REFUSED" in description


# --- touches ---------------------------------------------------------------------------------


def test_touches_on_the_idle_screen(pepper):
    """A touch from `sim.tablet` is a finger on the screen: down, up, and a move for a drag, in
    the screen's pixels; `onTouchDownRatio` names the idle screen's view."""
    pepper.tablet.hide()
    pepper.screen.wait_for("idle", 5)
    pepper.screen.touch(640, 400)
    assert pepper.wait_fired("onTouchDown") == pytest.approx((640.0, 400.0))
    assert pepper.wait_fired("onTouchUp") == pytest.approx((640.0, 400.0))
    assert pepper.fired("onTouchDownRatio")[-1] == pytest.approx(
        (0.5, 0.5, "OpenGLActivity")
    )
    pepper.screen.drag([(100, 100), (300, 140), (500, 180)])
    wait_until(lambda: len(pepper.fired("onTouchUp")) == 2, 5, "the drag's end")
    assert pepper.fired("onTouchMove")
    assert pepper.fired("onTouchUp")[-1] == pytest.approx((500.0, 180.0))


def test_a_touch_on_a_page(pepper):
    """On the web view, the coordinates are the page's CSS pixels and the view is the browser's."""
    assert pepper.tablet.showWebview(PAGE) is True
    pepper.wait_fired("onPageFinished")
    pepper.screen.touch(640, 600)
    assert pepper.wait_fired("onTouchDown") == pytest.approx((857.6, 804.0), abs=1)
    assert pepper.fired("onTouchDownRatio")[-1][2] == "BrowserActivity"


# --- images ----------------------------------------------------------------------------------


def test_an_image_shown_on_the_background_colour_then_hidden(pepper):
    assert pepper.tablet.setBackgroundColor("#0000FF") is True
    assert pepper.tablet.showImage(BASE + "pic.svg") is True
    pepper.wait_fired("onImageLoaded")
    pepper.screen.wait_for("image", 5)
    pixels = shot(pepper)
    assert pixels.shape == (800, 1280, 3)
    assert color(pixels, 400, 640) == pytest.approx((0, 170, 0), abs=12)  # the image
    assert color(pixels, 400, 20) == pytest.approx((0, 0, 255), abs=12)  # beside it
    pepper.tablet.hideImage()
    pepper.screen.wait_for("idle", 5)


def test_a_gif_paused_and_resumed(pepper):
    """The GIF (red, then blue, half a second each) stops on its frame when paused."""
    assert pepper.tablet.showImage(BASE + "anim.gif") is True
    pepper.wait_fired("onImageLoaded")

    def frames(n: int) -> set:
        seen = set()
        for _ in range(n):
            seen.add(color(pepper.screen.screenshot(), 400, 640)[::2])  # red or blue
            time.sleep(0.2)
        return seen

    assert len(frames(8)) == 2  # animated
    pepper.tablet.pauseGif()
    pepper.screen.wait_for(lambda s: s["gif_paused"], 5)
    time.sleep(0.3)
    assert len(frames(8)) == 1  # one frame
    pepper.tablet.resumeGif()
    time.sleep(0.3)
    assert len(frames(8)) == 2


# --- videos ----------------------------------------------------------------------------------


def test_a_video_played_paused_resumed_and_stopped(pepper):
    """The 6 s clip, blue with a tone: its start, length and position, held when paused."""
    assert pepper.tablet.playVideo(BASE + "clip.mp4") is True
    pepper.wait_fired("videoStarted", 10)
    pepper.screen.wait_for("video", 5)
    assert pepper.tablet.getVideoLength() == pytest.approx(6000, abs=200)
    assert color(shot(pepper), 400, 640) == pytest.approx((0, 0, 204), abs=20)
    assert pepper.tablet.pauseVideo() is True
    held = pepper.tablet.getVideoPosition()
    assert held > 0
    time.sleep(1.0)
    assert pepper.tablet.getVideoPosition() == held
    assert pepper.tablet.resumeVideo() is True
    wait_until(lambda: pepper.tablet.getVideoPosition() > held, 5, "playing again")
    assert pepper.tablet.stopVideo() is True
    pepper.screen.wait_for("idle", 5)


def tablet_sound(pepper, volume: int, after: float):
    """The clip played at the tablet's `volume`: the `tablet` stream it gave, and the loudest
    run of the mix since `after` (the robot's loudspeakers, where the tablet's sound plays)."""
    assert pepper.tablet.setVolume(volume) is True
    assert pepper.tablet.playVideo(BASE + "clip.mp4") is True
    pepper.wait_fired("videoStarted", 10)
    time.sleep(2.0)
    assert pepper.tablet.stopVideo() is True
    sink = pepper.nao.sink
    stream = sink.wait_for(
        lambda p: p.stream == "tablet" and p.started_at >= after and p.ended_at, 5
    )
    mix = max(
        (m for m in sink.mixes if m.started_at >= after),
        key=lambda m: len(m.pcm),
    )
    return stream, np.abs(np.frombuffer(mix.pcm, "<i2").astype(np.int32)).max()


def test_a_videos_sound_plays_on_the_host_at_the_tablets_volume(pepper):
    """The tablet's sound (tablet.md, "The tablet's sound"): the clip's tone reaches the audio
    output as the `tablet` stream while it plays, ends with it, and plays at the volume."""
    try:
        loud, loud_peak = tablet_sound(pepper, 15, time.monotonic())
        assert (loud.rate, loud.channels) == (48000, 2)
        samples = np.frombuffer(loud.pcm, "<i2")
        assert np.abs(samples).max() > 3000  # the tone, not silence
        assert 1.5 <= loud.duration_s <= 4.0  # the 2 s played, and a short quiet end
        _, quiet_peak = tablet_sound(pepper, 5, loud.ended_at or time.monotonic())
        assert quiet_peak == pytest.approx(loud_peak / 3, rel=0.25)
    finally:
        pepper.tablet.setVolume(10)


def test_a_restarted_tablet_comes_back_with_its_sound(pepper):
    """The tablet's container restarted (a crash, `docker restart`): it starts again, its sound
    with it, and the robot connects to it (tablet.md, "The tablet's sound")."""
    subprocess.run(["docker", "restart", "naoqi-sim-tablet"], check=True, timeout=60)
    pepper.screen.wait_connected(60)
    nao = pepper.nao
    wait_until(  # the robot serves ALTabletService again once connected to its tablet
        lambda: "ALTabletService" in {s["name"] for s in nao.session.services()},
        5,
        "ALTabletService back",
    )
    # a new service object, and its signals: what was connected went with the old tablet
    back = Pepper(nao)
    try:
        stream, _ = tablet_sound(back, 15, time.monotonic())
        assert np.abs(np.frombuffer(stream.pcm, "<i2")).max() > 3000
        back.tablet.setVolume(10)
    finally:
        back.close()
    pepper.tablet = nao.service("ALTabletService")


# --- dialogs ---------------------------------------------------------------------------------


def test_an_input_dialog_typed_into_and_answered(pepper):
    pepper.tablet.showInputTextDialog("Your name?", "OK", "Cancel")
    pepper.screen.wait_for(lambda s: bool(s.get("dialog")), 5)
    time.sleep(0.3)
    pepper.screen.type("Pepper")
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(pepper.screen.cdp_url)
        box = TabletClient.page(browser).locator("#dialog-ok").bounding_box()
    assert box is not None
    pepper.screen.touch(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    assert pepper.wait_fired("onInputText") == (1, "Pepper")
    pepper.screen.wait_for(lambda s: s.get("dialog") is None, 5)


# --- the screen and settings -----------------------------------------------------------------


def test_brightness_sleep_and_the_screen_off(pepper):
    """Seen on a page's red: dimmed by the brightness and in sleep, black with the screen off,
    back on wakeUp."""
    assert pepper.tablet.showWebview(PAGE) is True
    pepper.wait_fired("onPageFinished")
    pepper.screen.wait_for("web", 5)
    lit = color(shot(pepper), 700, 1200)[0]
    assert pepper.tablet.setBrightness(0.3) is True
    assert pepper.tablet.getBrightness() == pytest.approx(0.3)
    assert color(shot(pepper), 700, 1200)[0] < lit * 0.6
    pepper.tablet.setBrightness(1.0)
    pepper.tablet.goToSleep()
    pepper.screen.wait_for(lambda s: s["asleep"], 5)
    assert color(shot(pepper), 700, 1200)[0] < lit * 0.5
    pepper.tablet.turnScreenOn(False)
    pepper.screen.wait_for(lambda s: not s["screen_on"], 5)
    assert max(color(shot(pepper), 700, 1200)) < 10
    pepper.tablet.wakeUp()  # awake, on, and reset: the idle screen
    state = pepper.screen.wait_for("idle", 5)
    assert state["screen_on"] and not state["asleep"]


# --- the tablet in Life's lifecycle ----------------------------------------------------------


def test_life_clears_the_tablet_as_on_a_pepper(pepper):
    """The robot's Life configuration, through _ALAutonomousTablet: going solitary brings the
    idle screen back over a page; going disabled turns the module off, the idle screen in its
    disabled state."""
    life = pepper.nao.service("ALAutonomousLife")
    autonomous = pepper.nao.service("_ALAutonomousTablet")
    before = life.getState()
    try:
        assert pepper.tablet.showWebview(PAGE) is True
        pepper.screen.wait_for("web", 5)
        life.setState("solitary")
        pepper.screen.wait_for("idle", 15)
        assert autonomous.isEnabled()
        life.setState("disabled")
        state = pepper.screen.wait_for(lambda s: s["gl_state"] == 0, 15)
        assert state["view"] == "idle"
        assert not autonomous.isEnabled()
    finally:
        life.setState(before)


PROBE = "ALTabletBinding.raiseEvent('probe ' + window.location.href)"


def test_lifes_reset_takes_the_page_away(pepper):
    """When Life resets the tablet, the page it hid is gone, as on a Pepper: it no longer
    answers `executeJS`, and `showWebview()` without an address shows the blank page. A page
    hidden by `hideWebview()` is kept and still answers."""
    life = pepper.nao.service("ALAutonomousLife")
    before = life.getState()
    try:
        assert pepper.tablet.showWebview(PAGE) is True
        pepper.wait_fired("onPageFinished")
        assert pepper.tablet.hideWebview() is True
        pepper.screen.wait_for("idle", 5)
        pepper.tablet.executeJS(PROBE)
        assert pepper.wait_fired("onJSEvent") == ("probe " + PAGE,)  # hidden, not gone
        assert pepper.tablet.showWebview(PAGE) is True
        pepper.screen.wait_for("web", 5)
        life.setState("solitary")  # Life's reset (showBubblesView, then resetTablet)
        pepper.screen.wait_for("idle", 15)
        pepper.signals.clear()
        pepper.tablet.executeJS(PROBE)
        time.sleep(1.0)
        assert all(PAGE not in a[0] for a in pepper.fired("onJSEvent"))
        assert pepper.tablet.showWebview() is True
        pepper.screen.wait_for("web", 5)
        with sync_playwright() as p:
            frame = TabletClient.web_frame(
                p.chromium.connect_over_cdp(pepper.screen.cdp_url)
            )
            assert frame.url == "about:blank"
    finally:
        life.setState(before)


def test_a_page_an_activity_shows_stays_until_its_end(pepper, tmp_path):
    """The live tier's launcher activity (an interactive activity with a launcher's condition):
    a person walks up, Life goes interactive and starts it, showing no screen of its own ("Don't
    display app screen", as on a Pepper, whose run_dialog is installed), and
    `getCurrentLifeActivity` names it. A page shown once it runs stays; the person leaves, the
    activity ends, Life is solitary again and the idle screen is back over the page.

    The page is shown once the activity runs, as an application shows its own: whether a page
    shown before the start outlives it is a race in NAOqi's Life (tablet.md, "Life calls
    _ALAutonomousTablet on its transitions"), lost on a loaded runner."""
    nao = pepper.nao
    life = nao.service("ALAutonomousLife")
    pm = nao.service("PackageManager")
    if pm.hasPackage(LAUNCHER):  # left by an interrupted run: the volume keeps it
        pm.removePkg(LAUNCHER)
    nao.container.copy_in(build(LAUNCHER, tmp_path), f"/tmp/{LAUNCHER}.pkg")
    assert pm.install(f"/tmp/{LAUNCHER}.pkg")
    face = None
    try:
        life.setState("solitary")
        pepper.screen.wait_for("idle", 15)
        camera_z = nao.service("ALMotion").getPosition("CameraTop", 2, True)[2]
        face = nao.sim.props.spawn("face", (1.0, 0.0, camera_z), frame="robot")
        wait_until(lambda: life.getState() == "interactive", 20, "Life interactive")
        wait_until(
            lambda: life.focusedActivity() == f"{LAUNCHER}/.",
            10,
            "the activity focused",
        )
        assert pepper.tablet.getCurrentLifeActivity() == f"{LAUNCHER}/."
        time.sleep(1.0)  # Life's rule before the activity, if it ran, has run
        assert pepper.tablet.showWebview(PAGE) is True
        pepper.screen.wait_for("web", 5)
        time.sleep(2.0)
        assert pepper.screen.state()["view"] == "web"
        nao.sim.props.despawn(face.name)
        face = None
        wait_until(lambda: life.getState() == "solitary", 45, "Life solitary again")
        pepper.screen.wait_for("idle", 10)
    finally:
        if face is not None:
            nao.sim.props.despawn(face.name)
        life.setState("disabled")
        pm.removePkg(LAUNCHER)


def test_a_switch_of_activity_hides_the_page_before_it_not_after(pepper, tmp_path):
    """As on a Pepper, where the dialog's activity is focused while a person is in front and an
    application is started with `switchFocus`: Life reconfigures for the new activity with one
    still focused, and its rule brings the idle screen back as it names the next activity. A page
    shown before the switch is hidden; a page shown once `AutonomousLife/NextActivity` names the
    new activity (an application's starting screen) stays while it runs. Measured on a real
    Pepper 2.5.10.7: `showBubblesView()` 29 ms after "Will switch focus", a page shown on
    NextActivity still on the screen."""
    nao = pepper.nao
    life = nao.service("ALAutonomousLife")
    memory = nao.service("ALMemory")
    pm = nao.service("PackageManager")
    first, second = f"{LAUNCHER}/.", f"{ACTIVITY}/."
    for name in (LAUNCHER, ACTIVITY):
        if pm.hasPackage(name):
            pm.removePkg(name)
        nao.container.copy_in(build(name, tmp_path), f"/tmp/{name}.pkg")
        assert pm.install(f"/tmp/{name}.pkg")

    def switch(to: str) -> None:
        life.switchFocus(to, _async=True)
        wait_until(
            lambda: memory.getData("AutonomousLife/NextActivity") == to,
            10,
            "NextActivity",
        )

    try:
        life.setState("solitary")
        pepper.screen.wait_for("idle", 15)
        life.switchFocus(first)
        wait_until(
            lambda: life.focusedActivity() == first, 20, "the first activity focused"
        )
        time.sleep(3.0)  # settled: Life's rules see the focus
        # a page shown before the switch: hidden
        assert pepper.tablet.showWebview(PAGE) is True
        pepper.screen.wait_for("web", 5)
        switch(second)
        pepper.screen.wait_for("idle", 5)
        wait_until(
            lambda: life.focusedActivity() == second, 10, "the second activity focused"
        )
        time.sleep(3.0)
        # a page shown once Life's rule has hidden the one before, as the next activity
        # starts: it stays. Not shown as soon as NextActivity names the next one: the rule
        # comes a few milliseconds after, and a loaded runner can deliver it after the page.
        assert pepper.tablet.showWebview(PAGE) is True
        pepper.screen.wait_for("web", 5)
        switch(first)
        pepper.screen.wait_for("idle", 5)
        assert pepper.tablet.showWebview(PAGE) is True
        pepper.screen.wait_for("web", 5)
        wait_until(
            lambda: life.focusedActivity() == first,
            10,
            "the first activity focused again",
        )
        time.sleep(2.0)
        assert pepper.screen.state()["view"] == "web"
    finally:
        life.setState("disabled")
        for name in (LAUNCHER, ACTIVITY):
            pm.removePkg(name)


# --- an application ----------------------------------------------------------------------------


def test_an_application_runs_the_tablet_boxes_as_on_a_pepper(pepper):
    """Our Choregraphe application, doing what the tablet boxes do: Show App, a touch on its page
    raising an event it waits for, executeJS, Show Image, Play Video to its end, Tablet Touch,
    each step reported on NaoqiSimTest/Tablet."""
    nao = pepper.nao
    steps: list = []
    subscriber = nao.service("ALMemory").subscriber("NaoqiSimTest/Tablet")
    link = subscriber.signal.connect(steps.append)
    behaviors = nao.service("ALBehaviorManager")

    def reported(step, timeout: float) -> None:
        def check() -> bool:
            failed = [s for s in steps if str(s).startswith("failed")]
            assert not failed, failed
            return step in steps

        wait_until(check, timeout, f"{step!r} reported, after {steps}")

    try:
        behaviors.startBehavior(f"{PACKAGE}/.")
        reported("page", 15)
        assert pepper.screen.wait_for("web", 5)["web_url"] == BASE
        pepper.screen.touch(640, 400)  # the page is one button
        reported("js ran", 15)
        assert pepper.screen.wait_for("image", 5)["image"] == BASE + "pic.svg"
        reported("video", 10)
        assert pepper.screen.wait_for("video", 5)["video"] == BASE + "clip.mp4"
        reported("video finished", 20)
        reported("waiting for a touch", 5)
        assert pepper.screen.state()["view"] == "idle"
        pepper.screen.touch(100, 200)
        reported("touch 100 200", 5)
    finally:
        subscriber.signal.disconnect(link)
        behaviors.stopBehavior(f"{PACKAGE}/.")
