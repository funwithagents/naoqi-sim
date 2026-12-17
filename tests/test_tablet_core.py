"""ALTabletService's core (specs/services/tablet.md, "`ALTabletService` and `_NaoqiSimTablet`"):
every member of the tablet app's table answered with its declared type, the tablet's state, and the
link, driven as the front and a tablet would drive it. The fake tablet speaks the host's framing
(naoqi_sim.host_link), so the core's Python 2.7 framing is checked against it."""

import socket
import threading
import time

import naoqi_sim_tablet_core as core
import pytest

from naoqi_sim.host_link import encode, read_message

# Code that runs in the Linux containers: its tests skip on Windows (tests/conftest.py).
pytestmark = pytest.mark.container_code

DOCUMENTED_METHODS = {
    "loadApplication",
    "loadUrl",
    "showWebview",
    "hideWebview",
    "reloadPage",
    "cleanWebview",
    "executeJS",
    "setOnTouchWebviewScaleFactor",
    "getOnTouchScaleFactor",
    "playVideo",
    "pauseVideo",
    "resumeVideo",
    "stopVideo",
    "getVideoPosition",
    "getVideoLength",
    "getLastVideoErrorLog",
    "showImage",
    "showImageNoCache",
    "preLoadImage",
    "hideImage",
    "pauseGif",
    "resumeGif",
    "setBackgroundColor",
    "showInputDialog",
    "showInputTextDialog",
    "showAlertView",
    "hideDialog",
    "configureWifi",
    "connectWifi",
    "disconnectWifi",
    "enableWifi",
    "disableWifi",
    "forgetWifi",
    "getWifiStatus",
    "getWifiMacAddress",
    "hide",
    "robotIp",
    "version",
    "getBrightness",
    "setBrightness",
    "setVolume",
    "setKeyboard",
    "getAvailableKeyboards",
    "setTabletLanguage",
    "turnScreenOn",
    "goToSleep",
    "wakeUp",
    "resetTablet",
    "getCurrentLifeActivity",
    "enableWebviewTouch",
    "disableWebviewTouch",
    "resetToDefaultValue",
}
DOCUMENTED_SIGNALS = {
    "onTouchDown",
    "onTouchDownRatio",
    "onTouchMove",
    "onTouchUp",
    "onTouch",
    "onPageStarted",
    "onPageFinished",
    "onLoadPageError",
    "onJSEvent",
    "onConsoleMessage",
    "videoStarted",
    "videoFinished",
    "onImageLoaded",
    "onInputText",
    "onWifiStatusChange",
}
# what a test passes for each qi parameter type
SAMPLE = {"s": "#123456", "b": True, "i": 3, "f": 0.5, "[s]": ["a"]}
PYTHON_TYPE = {"b": bool, "s": str, "i": int, "f": float}


def wait_until(predicate, timeout=3.0):
    end = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


class Head:
    """What the module around the core gives it: the front's signals and ALMemory."""

    def __init__(self):
        self.lock = threading.Lock()
        self.signals: list[tuple[str, list]] = []
        self.events: list[tuple[str, object]] = []
        self.data: dict = {}

    def fire(self, name, args):
        with self.lock:
            self.signals.append((name, list(args)))

    def raise_event(self, key, value):
        with self.lock:
            self.events.append((key, value))

    def insert_data(self, key, value):
        with self.lock:
            self.data[key] = value

    def fired(self, name):
        with self.lock:
            return [args for n, args in self.signals if n == name]


class FakeTablet:
    """A tablet on the link: records the head's messages, replies when told to, reports."""

    def __init__(self, port, reply=True):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=3)
        self.rfile = self.sock.makefile("rb")
        self.reply = reply
        self.lock = threading.Lock()
        self.received: list[dict] = []
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        while True:
            try:
                message = read_message(self.rfile)
            except OSError:
                return
            if message is None:
                return
            header, _ = message
            with self.lock:
                self.received.append(header)
            if self.reply and "id" in header:
                value = 42 if header["type"] == "video_time" else True
                self.send({"type": "reply", "id": header["id"], "value": value})

    def send(self, header):
        self.sock.sendall(encode(header))

    def of_type(self, kind):
        with self.lock:
            return [h for h in self.received if h["type"] == kind]

    def last_state(self):
        states = self.of_type("state")
        return states[-1]["state"] if states else None

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


@pytest.fixture
def head():
    return Head()


@pytest.fixture
def tablet(head):
    t = core.Tablet(
        head.fire,
        head.raise_event,
        head.insert_data,
        app_exists=lambda p: p == "my-app",
        port=0,
        reply_timeout=0.5,
    )
    yield t
    t.close()


@pytest.fixture
def connected(tablet, head):
    fake = FakeTablet(tablet.link.port)
    wait_until(lambda: head.data.get(core.CONNECTED_KEY) is True)
    yield fake
    fake.close()


def test_the_table_is_the_tablet_apps_api_with_the_documented_members():
    api = core.load_api()
    methods = {m.name for m in api if not m.is_signal}
    signals = {m.name for m in api if m.is_signal}
    assert DOCUMENTED_METHODS <= methods
    assert DOCUMENTED_SIGNALS <= signals
    # the hidden members the robot's own modules call
    assert {
        "_setOpenGLState",
        "_launchApk",
        "resetTablet",
        "turnScreenOn",
        "_startExtendedTabletService",
    } <= methods
    by_sig = {repr(m) for m in api}
    assert {
        "showWebview::b()",
        "showWebview::b(s)",
        "onTouchDownRatio::(ffs)",
        "onLoadPageError::(iss)",
        "getAvailableKeyboards::[s]()",
        "_setOpenGLState::v(i)",
        "showAlertView::v(fsi)",
    } <= by_sig


def test_signatures_split_into_qi_types():
    assert core.split_types("ss[s]i") == ["s", "s", "[s]", "i"]
    assert core.split_types("(ff)s") == ["(ff)", "s"]
    with pytest.raises(ValueError):
        core.split_types("[s")


def test_every_method_answers_a_value_of_its_declared_type(tablet):
    # no tablet connected: what a sim answers before its tablet comes up
    t = tablet
    for m in t.api:
        if m.is_signal:
            continue
        answer = t.call(m.name, [SAMPLE.get(p, "x") for p in m.params])
        if m.ret == "v":
            assert answer is None, m
        elif m.ret in PYTHON_TYPE:
            assert type(answer) is PYTHON_TYPE[m.ret], (m, answer)
        else:
            assert isinstance(answer, list), (m, answer)


def test_a_call_with_no_such_overload_or_member_is_refused(tablet):
    with pytest.raises(RuntimeError, match="takes 0 or 1 arguments"):
        tablet.call("showWebview", ["a", "b"])
    with pytest.raises(RuntimeError, match="no method"):
        tablet.call("showDialog", [])


def test_without_a_tablet_the_content_calls_fail_and_the_state_is_kept(tablet, head):
    assert head.data[core.CONNECTED_KEY] is False
    assert tablet.call("showWebview", ["http://198.18.0.1/apps/my-app/"]) is False
    state = tablet.snapshot()
    assert state["view"] == "web" and state["url"] == "http://198.18.0.1/apps/my-app/"
    assert tablet.call("robotIp", []) == "198.18.0.1"


def test_a_tablet_that_connects_gets_the_whole_state(tablet, head):
    tablet.call("setBackgroundColor", ["#ff0000"])
    tablet.call("_setOpenGLState", [1])
    fake = FakeTablet(tablet.link.port)
    try:
        wait_until(lambda: fake.last_state() is not None)
        state = fake.last_state()
        assert state is not None
        assert (
            state["background"] == "#FF0000"
            and state["gl_state"] == 1
            and state["view"] == "idle"
        )
        wait_until(lambda: head.data[core.CONNECTED_KEY] is True)
    finally:
        fake.close()
    wait_until(lambda: head.data[core.CONNECTED_KEY] is False)


def test_content_goes_to_the_tablet_and_its_answer_comes_back(tablet, connected):
    assert tablet.call("showWebview", ["http://198.18.0.1/apps/my-app/"]) is True
    load = connected.of_type("load")[-1]
    assert load["url"] == "http://198.18.0.1/apps/my-app/" and load["show"] is True
    assert tablet.call("playVideo", ["http://198.18.0.1/apps/my-app/v.mp4"]) is True
    assert tablet.snapshot()["view"] == "video"
    assert tablet.call("getVideoPosition", []) == 42


def test_the_volume_reaches_the_tablet_which_plays_its_sound_at_it(tablet, connected):
    """The tablet's sound plays at its volume (specs/services/tablet.md, "The tablet's sound"):
    a new volume goes to the tablet at once, in its state."""
    wait_until(lambda: connected.last_state() is not None)
    assert tablet.call("setVolume", [4]) is True
    wait_until(lambda: connected.last_state()["volume"] == 4)
    assert tablet.call("setVolume", [16]) is False
    assert connected.last_state()["volume"] == 4


def test_load_application_needs_the_package_and_loads_its_page(tablet, connected):
    assert tablet.call("loadApplication", ["missing"]) is False
    assert connected.of_type("load") == []
    assert tablet.call("loadApplication", ["my-app"]) is True
    assert connected.of_type("load")[-1]["url"] == "http://198.18.0.1/apps/my-app/"
    assert tablet.snapshot()["view"] == "idle"  # loaded, not shown until showWebview()
    assert tablet.call("showWebview", []) is True
    wait_until(lambda: connected.last_state()["view"] == "web")


def test_a_tablet_that_does_not_answer_gives_the_default_after_the_timeout(
    tablet, head
):
    fake = FakeTablet(tablet.link.port, reply=False)
    try:
        wait_until(lambda: head.data[core.CONNECTED_KEY] is True)
        t0 = time.monotonic()
        assert tablet.call("loadUrl", ["http://example.invalid/"]) is False
        assert 0.4 < time.monotonic() - t0 < 2.0
    finally:
        fake.close()


def test_touches_become_the_robots_signals_in_the_views_coordinates(
    tablet, connected, head
):
    connected.send(
        {"type": "touch", "phase": "down", "x": 640, "y": 400, "view": "idle"}
    )
    connected.send(
        {"type": "touch", "phase": "down", "x": 100, "y": 200, "view": "web"}
    )
    connected.send(
        {"type": "touch", "phase": "move", "x": 110, "y": 200, "view": "web"}
    )
    connected.send({"type": "touch", "phase": "up", "x": 110, "y": 200, "view": "web"})
    wait_until(lambda: len(head.fired("onTouchUp")) == 1)
    assert head.fired("onTouchDown") == [
        [640.0, 400.0],
        [pytest.approx(134.0), pytest.approx(268.0)],
    ]
    assert head.fired("onTouchDownRatio") == [
        [0.5, 0.5, "OpenGLActivity"],
        [pytest.approx(100 / 1280), 0.25, "BrowserActivity"],
    ]
    assert len(head.fired("onTouch")) == 2  # the deprecated signal, on each touch down
    assert head.fired("onTouchMove") == [[pytest.approx(147.4), pytest.approx(268.0)]]


def test_the_scale_factor_and_webview_touch_apply_to_the_web_view(
    tablet, connected, head
):
    tablet.call("setOnTouchWebviewScaleFactor", [1.0])
    assert tablet.call("getOnTouchScaleFactor", []) == 1.0
    connected.send(
        {"type": "touch", "phase": "down", "x": 100, "y": 200, "view": "web"}
    )
    wait_until(lambda: len(head.fired("onTouchDown")) == 1)
    assert head.fired("onTouchDown") == [[100.0, 200.0]]
    tablet.call("disableWebviewTouch", [])
    connected.send({"type": "touch", "phase": "down", "x": 1, "y": 1, "view": "web"})
    connected.send({"type": "touch", "phase": "down", "x": 2, "y": 2, "view": "image"})
    wait_until(lambda: len(head.fired("onTouchDown")) == 2)
    assert head.fired("onTouchDown")[-1] == [2.0, 2.0]


def test_the_pages_reports_become_signals_and_events(tablet, connected, head):
    connected.send({"type": "page", "event": "started"})
    connected.send({"type": "page", "event": "finished"})
    connected.send(
        {
            "type": "page",
            "event": "error",
            "code": -2,
            "description": "unknown host",
            "url": "http://x/",
        }
    )
    connected.send({"type": "js_event", "name": "start"})
    connected.send({"type": "console", "text": "hello"})
    connected.send({"type": "message", "text": "a message"})
    wait_until(lambda: any(k == "ALTabletService/message" for k, _ in head.events))
    assert head.fired("onPageStarted") == [[]] and head.fired("onPageFinished") == [[]]
    assert head.fired("onLoadPageError") == [[-2, "unknown host", "http://x/"]]
    assert head.fired("onJSEvent") == [["start"]]
    assert head.fired("onConsoleMessage") == [["hello"]]
    assert ("ALTabletService/error", "http://x/: unknown host") in head.events


def test_an_input_dialogs_answer_closes_it_and_is_signalled_and_raised(
    tablet, connected, head
):
    tablet.call("showInputTextDialog", ["Your name?", "OK", "Cancel"])
    assert tablet.snapshot()["dialog"]["kind"] == "input"
    wait_until(
        lambda: (connected.last_state()["dialog"] or {}).get("title") == "Your name?"
    )
    connected.send({"type": "input", "button": 1, "text": "Pepper"})
    wait_until(lambda: head.fired("onInputText") == [[1, "Pepper"]])
    assert ("ALTabletService/onInputText", [1, "Pepper"]) in head.events
    assert tablet.snapshot()["dialog"] is None
    wait_until(
        lambda: connected.last_state()["dialog"] is None
    )  # closed on the screen too


def test_a_video_that_ends_leaves_the_video_view(tablet, connected, head):
    tablet.call("playVideo", ["http://198.18.0.1/apps/my-app/v.mp4"])
    connected.send({"type": "video", "event": "started"})
    connected.send({"type": "video", "event": "finished"})
    wait_until(lambda: head.fired("videoFinished") == [[]])
    assert head.fired("videoStarted") == [[]]
    assert tablet.snapshot()["view"] == "idle"
    assert tablet.call("stopVideo", []) is False  # nothing playing any more


def test_reset_brings_the_idle_screen_back_and_keeps_the_settings(tablet):
    tablet.call("setBrightness", [0.3])
    tablet.call("showImage", ["http://198.18.0.1/img/x.png"])
    tablet.call("_setOpenGLState", [2])
    tablet.call("resetTablet", [])
    state = tablet.snapshot()
    assert state["view"] == "idle" and state["image"] == "" and state["gl_state"] == -1
    assert state["brightness"] == 0.3
    tablet.call("_enableResetTablet", [False])
    tablet.call("showImage", ["http://198.18.0.1/img/x.png"])
    tablet.call("resetTablet", [])
    assert tablet.snapshot()["view"] == "image"


def test_a_reset_unloads_the_web_views_page_after_the_state(tablet, connected):
    """Life's reset (resetTablet, and wakeUp with it) takes the page away, as on a Pepper; a
    page loaded after it comes after on the link, so it stays. A hide keeps the page."""
    tablet.call("showWebview", ["http://198.18.0.1/apps/my-app/"])
    tablet.call("hideWebview", [])
    time.sleep(0.2)
    assert connected.of_type("unload") == []
    tablet.call("resetTablet", [])
    wait_until(lambda: len(connected.of_type("unload")) == 1)
    kinds = [h["type"] for h in connected.received]
    assert (
        kinds[kinds.index("unload") - 1] == "state"
    )  # the idle screen, then the page goes
    tablet.call("loadUrl", ["http://198.18.0.1/apps/my-app/next.html"])
    kinds = [h["type"] for h in connected.received]
    assert kinds[kinds.index("unload") :].count("load") == 1
    tablet.call("wakeUp", [])
    wait_until(lambda: len(connected.of_type("unload")) == 2)
    tablet.call("_enableResetTablet", [False])
    tablet.call("resetTablet", [])
    time.sleep(0.2)
    assert len(connected.of_type("unload")) == 2


def test_settings_refuse_what_the_robot_refuses(tablet):
    assert tablet.call("setBackgroundColor", ["red"]) is False
    assert tablet.call("setBrightness", [1.5]) is False
    assert tablet.call("setVolume", [16]) is False
    assert tablet.call("setKeyboard", ["Klingon"]) is False
    assert tablet.call("setKeyboard", ["English"]) is False  # an id, not a language
    assert tablet.call("_setOpenGLState", [7]) is None
    assert tablet.snapshot()["gl_state"] == -1


def test_the_keyboards_are_a_real_tablets_input_methods(tablet):
    keyboards = tablet.call("getAvailableKeyboards", [])
    assert keyboards == [
        "jp.co.omronsoft.iwnnime.ml/.standardcommon.IWnnLanguageSwitcher",
        "com.android.inputmethod.latin/.LatinIME",
    ]
    assert tablet.snapshot()["keyboard"] == keyboards[0]
    assert tablet.call("setKeyboard", [keyboards[1]]) is True
    assert tablet.snapshot()["keyboard"] == keyboards[1]


def test_a_tablet_without_android_has_nothing_installed(tablet):
    assert tablet.call("_launchApk", ["jp.softbank.rb.rald"]) is False
    assert tablet.call("_isApkExist", ["jp.softbank.rb.rald"]) is False
    assert tablet.call("_listApks", []) == ""
    assert tablet.call("_startExtendedTabletService", []) is False


def test_the_newest_tablet_wins_and_a_gone_tablet_is_noticed(tablet, head):
    first = FakeTablet(tablet.link.port)
    wait_until(lambda: first.last_state() is not None)
    second = FakeTablet(tablet.link.port)
    try:
        wait_until(lambda: second.last_state() is not None)
        tablet.call("hideWebview", [])
        wait_until(lambda: len(second.of_type("state")) == 2)
        assert len(first.of_type("state")) == 1
        assert head.data[core.CONNECTED_KEY] is True
    finally:
        second.close()
        first.close()
    wait_until(lambda: head.data[core.CONNECTED_KEY] is False)
    assert tablet.call("loadUrl", ["http://198.18.0.1/"]) is False


# --- unplugging the tablet (specs/services/tablet.md, "Unplugging the tablet") ---------------------


def test_the_service_goes_with_a_tablet_that_was_connected_and_comes_back_with_it(
    tablet,
):
    """A Pepper's tablet provides ALTabletService: the front serves it while `plugged()`, which
    is true at boot before any tablet, while one is connected, and false once it is gone."""
    assert tablet.plugged() is True  # NAOqi booting, the tablet not connected yet
    first = FakeTablet(tablet.link.port)
    wait_until(lambda: tablet.link.connected)
    assert tablet.plugged() is True
    first.close()
    wait_until(lambda: not tablet.link.connected)
    assert tablet.plugged() is False
    second = FakeTablet(tablet.link.port)
    try:
        wait_until(tablet.plugged)
    finally:
        second.close()


def test_a_tablet_plugged_back_boots_to_the_idle_screen_with_its_settings(tablet, head):
    """The tablet's app tells the head it booted: the first time, the head's state stays (what
    NAOqi set during its boot); after that, the tablet was plugged back or restarted, and its
    screen starts over, its settings (brightness, volume, keyboard...) kept."""
    first = FakeTablet(tablet.link.port)
    first.send({"type": "booted"})
    tablet.call("setVolume", [3])
    tablet.call("showWebview", ["http://198.18.0.1/apps/my-app/"])
    wait_until(lambda: (first.last_state() or {}).get("view") == "web")
    first.close()
    wait_until(lambda: not tablet.link.connected)
    second = FakeTablet(tablet.link.port)
    try:
        wait_until(lambda: second.last_state() is not None)
        assert (second.last_state() or {}).get(
            "view"
        ) == "web"  # a reconnection alone keeps the page
        second.send({"type": "booted"})
        wait_until(lambda: (second.last_state() or {}).get("view") == "idle")
        state = second.last_state() or {}
        assert (state["url"], state["volume"]) == ("", 3)
    finally:
        second.close()


def test_a_failed_plugging_report_does_not_stop_the_link_accepting():
    """The accept thread outlives a failed `on_change` (ALMemory busy at plugging): a tablet
    that connects next is still served."""
    reports = []

    def on_change(connected):
        reports.append(connected)
        if len(reports) == 1:
            raise RuntimeError("ALMemory busy")

    link = core.Link(
        lambda: [{"type": "hello"}],
        lambda h: None,
        on_change,
        port=0,
        host="127.0.0.1",
        log=lambda msg: None,
    )
    try:
        first = FakeTablet(link.port)
        wait_until(lambda: reports[:1] == [True])
        second = FakeTablet(link.port)
        wait_until(lambda: len(reports) >= 2)
        wait_until(lambda: any(h["type"] == "hello" for h in second.received))
        first.close()
        second.close()
    finally:
        link.close()
