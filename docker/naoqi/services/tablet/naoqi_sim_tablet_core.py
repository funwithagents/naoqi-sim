# -*- coding: utf-8 -*-
"""The tablet core (Python 2.7, inside NAOqi; importable under Python 3 for the host's fast tier):
ALTabletService's answers, the tablet's state, and the link the tablet connects to
(specs/services/tablet.md, "`ALTabletService` and `_NaoqiSimTablet`, added on 2.5").

The C++ front `ALTabletService` declares the members of naoqi_sim_tablet_api.txt and passes each
call here as `call(name, args)`. A call that changes the screen updates the state and goes to the
tablet; what the tablet reports (touches, pages, events, videos, dialogs) comes back through
`fire(signal, args)`, the front's signals, and `raise_event(key, value)`, ALMemory's events.

The link is the host link's framing (naoqi_sim_audio_device_core.encode/read_message), served on
LINK_PORT: the tablet connects, gets the whole state, and the newest connection wins.
"""
import os
import re
import socket
import sys
import threading
import time

import naoqi_sim_audio_device_core as framing

NAME = "_NaoqiSimTablet"
SERVICE = "ALTabletService"
LINK_PORT = int(os.environ.get("NAOQI_SIM_TABLET_LINK_PORT", "9568"))
ROBOT_IP = "198.18.0.1"  # the head, as the tablet sees it
TABLET_VERSION = "3.3.24"  # the tablet app's version (open question 1: what a robot's version() says)
MODEL = "LPT_200AR"  # a tablet model the app is built for
WIDTH, HEIGHT = 1280, 800
DEFAULT_SCALE = 1.34  # the web view's 1707 x 1067 CSS pixels on 1280 x 800
REPLY_TIMEOUT_S = 5.0
CONNECTED_KEY = "NaoqiSim/Tablet"
API_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "naoqi_sim_tablet_api.txt")

# The views onTouchDownRatio names (the tablet app's activities)
VIEWS = {"idle": "OpenGLActivity", "web": "BrowserActivity", "image": "ImageActivity",
         "gif": "GifActivity", "video": "VideoActivity", "dialog": "AlertActivity",
         "boot": "BootActivity"}
# _setOpenGLState's states (the tablet app's theme)
GL_STATES = {-1: "qidefault", 0: "disabled", 1: "asleep", 2: "stopApp", 101: "negative-excited",
             102: "negative", 103: "neutral", 104: "positive", 105: "positive-excited", 106: "boot"}
WIFI_STATUS = "CONNECTED"
WIFI_MAC = "00:00:00:00:00:00"
# a real Pepper 2.5.10.7's tablet's (Dec 7, 2026): Android input methods, by their ids
KEYBOARDS = [
    "jp.co.omronsoft.iwnnime.ml/.standardcommon.IWnnLanguageSwitcher",
    "com.android.inputmethod.latin/.LatinIME",
]
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _stderr(msg):
    sys.stderr.write("[naoqi_sim_tablet_core] %s\n" % msg)


def _shut(conn):
    """Closes a connection whose reader may still hold it (makefile): shutdown first, so the
    other side and our reader see it end."""
    try:
        conn.shutdown(socket.SHUT_RDWR)
    except (socket.error, OSError):
        pass
    try:
        conn.close()
    except (socket.error, OSError):
        pass


def plain(value):
    """`value` with every unicode string (what JSON gives Python 2.7) as UTF-8 bytes, which
    ALProxy passes as a string; a unicode string fails to reach the front's _naoqiSimFire."""
    try:
        text = unicode  # noqa: F821 (Python 2.7)
    except NameError:  # Python 3: str already
        return value
    if isinstance(value, text):
        return value.encode("utf-8")
    if isinstance(value, list):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return dict((plain(k), plain(v)) for k, v in value.items())
    return value


# --- the API table ----------------------------------------------------------------------------------

class Member(object):
    """One line of the table: a method (`ret` set) or a signal (`ret` None)."""

    def __init__(self, name, ret, params):
        self.name = name
        self.ret = ret
        self.params = params

    @property
    def is_signal(self):
        return self.ret is None

    def __repr__(self):
        return "%s::%s(%s)" % (self.name, self.ret or "", "".join(self.params))


def split_types(signature):
    """The qi types of a parameter list, `ss[s]i` -> ['s', 's', '[s]', 'i']."""
    out, depth, cur = [], 0, ""
    for ch in signature:
        cur += ch
        if ch in "[({":
            depth += 1
        elif ch in "])}":
            depth -= 1
        if depth == 0:
            out.append(cur)
            cur = ""
    if cur:
        raise ValueError("unbalanced signature %r" % signature)
    return out


def parse_member(line):
    """`showWebview::b(s)` -> Member('showWebview', 'b', ['s']); `onTouchDown::(ff)` a signal."""
    name, sig = line.split("::", 1)
    i = sig.index("(")
    if not sig.endswith(")"):
        raise ValueError("no parameter list in %r" % line)
    ret = sig[:i] or None
    return Member(name, ret, split_types(sig[i + 1:-1]))


def load_api(path=API_FILE):
    with open(path) as f:
        return [parse_member(l.strip()) for l in f if l.strip() and not l.startswith("#")]


def default_of(t):
    """What a method of return type `t` answers when it has nothing to say."""
    return {"b": False, "s": "", "i": 0, "f": 0.0, "v": None}.get(t, [] if t.startswith("[") else None)


# --- the link ---------------------------------------------------------------------------------------

class Link(object):
    """The server the tablet connects to: one connection at a time, the newest winning.
    `on_connect()` gives the messages to send a new tablet; `on_message(header)` gets its reports;
    `on_change(connected)` when a tablet comes or goes."""

    def __init__(self, on_connect, on_message, on_change, port=LINK_PORT, host="0.0.0.0", log=_stderr):
        self.on_connect = on_connect
        self.on_message = on_message
        self.on_change = on_change
        self.log = log
        self.lock = threading.Lock()
        self.conn = None
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.closed = False
        t = threading.Thread(target=self._accept, name="tablet-link")
        t.daemon = True
        t.start()

    @property
    def connected(self):
        with self.lock:
            return self.conn is not None

    def send(self, header):
        """Sends one message to the tablet; False when there is none or it is gone."""
        with self.lock:
            conn = self.conn
        if conn is None:
            return False
        try:
            conn.sendall(framing.encode(header))
            return True
        except (socket.error, OSError):
            self._drop(conn)
            return False

    def close(self):
        self.closed = True
        try:
            # On Linux a close alone leaves the socket listening while _accept is blocked in
            # accept() on it, so a tablet still connects to a closed head: shutdown wakes the
            # accept and stops the listening (macOS and Windows refuse it on a listening
            # socket, where the close is enough).
            self.sock.shutdown(socket.SHUT_RDWR)
        except (socket.error, OSError):
            pass
        try:
            self.sock.close()
        except (socket.error, OSError):
            pass
        with self.lock:
            conn, self.conn = self.conn, None
        if conn is not None:
            _shut(conn)

    def _accept(self):
        while not self.closed:
            try:
                conn, _ = self.sock.accept()
            except (socket.error, OSError):
                return
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self.lock:
                old, self.conn = self.conn, conn
            if old is not None:
                self.log("a new tablet replaces the connected one")
                _shut(old)
            try:
                for header in self.on_connect():
                    conn.sendall(framing.encode(header))
            except (socket.error, OSError):
                self._drop(conn)
                continue
            try:
                self.on_change(True)
            except Exception as e:  # noqa: BLE001 (the accept thread outlives a failed report)
                self.log("the tablet's plugging failed to report: %r" % (e,))
            t = threading.Thread(target=self._read, args=(conn,), name="tablet-link-read")
            t.daemon = True
            t.start()

    def _read(self, conn):
        rfile = conn.makefile("rb")
        try:
            while True:
                header, _ = framing.read_message(rfile)
                try:
                    self.on_message(header)
                except Exception as e:  # a bad report never takes the link down
                    self.log("report %r failed: %s" % (header.get("type"), e))
        except (EOFError, socket.error, OSError, ValueError):
            pass
        self._drop(conn)

    def _drop(self, conn):
        with self.lock:
            if self.conn is not conn:
                return
            self.conn = None
        _shut(conn)
        self.on_change(False)


# --- the tablet ---------------------------------------------------------------------------------------

class Tablet(object):
    """ALTabletService's answers over the tablet's state.

    fire(signal, args): one of the front's signals. raise_event(key, value), insert_data(key, value):
    ALMemory. app_exists(package): whether an installed package has an html/index.html.
    focused_activity(): Life's focused activity (the deprecated getCurrentLifeActivity)."""

    def __init__(self, fire, raise_event, insert_data, app_exists=lambda package: False,
                 focused_activity=lambda: "", api=None, port=LINK_PORT, reply_timeout=REPLY_TIMEOUT_S,
                 log=_stderr):
        self.fire = fire
        self.raise_event = raise_event
        self.insert_data = insert_data
        self.app_exists = app_exists
        self.focused_activity = focused_activity
        self.reply_timeout = reply_timeout
        self.log = log
        self.api = api if api is not None else load_api()
        self.methods = {}
        for m in self.api:
            if not m.is_signal:
                self.methods.setdefault(m.name, []).append(m)
        self.lock = threading.Lock()
        self.state = self.initial_state()
        self.next_id = 1
        self.pending = {}  # request id -> [threading.Event, answer]
        self.link = None
        self.seen = False  # a tablet connected once: from then on, ALTabletService is its
        self.booted = False  # a tablet booted once: the next boot is the tablet plugged back
        insert_data(CONNECTED_KEY, False)
        if port is not None:
            self.start(port)

    def start(self, port=LINK_PORT):
        self.link = Link(self._hello, self._report, self._connected, port=port, log=self.log)
        return self.link.port

    def close(self):
        if self.link is not None:
            self.link.close()

    @staticmethod
    def initial_state():
        return {
            "view": "idle",  # idle, web, image, video
            "gl_state": -1,
            "url": "",
            "image": "", "gif_paused": False, "background": "#000000",
            "video": "", "video_paused": False,
            "dialog": None,  # {kind, ...}
            "screen_on": True, "asleep": False,
            "brightness": 1.0, "volume": 10, "language": "", "keyboard": KEYBOARDS[0],
            "scale": DEFAULT_SCALE, "webview_touch": True, "reset_enabled": True,
            "wifi": {"enabled": True, "status": WIFI_STATUS},
        }

    def snapshot(self):
        with self.lock:
            return dict(self.state, dialog=self.state["dialog"] and dict(self.state["dialog"]))

    # --- the front's entry ----------------------------------------------------------------------

    def call(self, name, args):
        """One call of ALTabletService, as the front passes it: the answer, of the declared type."""
        args = list(args or [])
        overloads = self.methods.get(name)
        if not overloads:
            raise RuntimeError("ALTabletService has no method %s" % name)
        member = next((m for m in overloads if len(m.params) == len(args)), None)
        if member is None:
            raise RuntimeError("ALTabletService.%s takes %s arguments, not %d"
                               % (name, " or ".join(str(len(m.params)) for m in overloads), len(args)))
        handler = getattr(self, "m_" + name.lstrip("_"), None) if not name.startswith("_") \
            else getattr(self, "h_" + name.lstrip("_"), None)
        answer = handler(*args) if handler is not None else None
        if answer is None and member.ret != "v":
            answer = default_of(member.ret)
        return None if member.ret == "v" else answer

    # --- the tablet's side ------------------------------------------------------------------------

    def plugged(self):
        """Whether ALTabletService is to be served: a Pepper's tablet provides it, so it goes
        with a tablet that was connected and comes back with it. Served from the start, before
        the tablet's first connection, as the service is at boot (the front asks, and registers
        or unregisters the service)."""
        return not self.seen or (self.link is not None and self.link.connected)

    def _hello(self):
        return [{"type": "state", "state": self.snapshot()}]

    def _connected(self, connected):
        self.log("tablet %s" % ("connected" if connected else "gone"))
        if connected:
            self.seen = True
        self.insert_data(CONNECTED_KEY, connected)
        if not connected:
            with self.lock:
                pending, self.pending = self.pending, {}
            for waiter in pending.values():
                waiter[0].set()

    def _send(self, header):
        if self.link is None:
            return False
        return self.link.send(header)

    def _show(self):
        """The new state to the tablet."""
        return self._send({"type": "state", "state": self.snapshot()})

    def _request(self, header, default):
        """A command whose answer is the tablet's; `default` without a tablet or an answer in time."""
        with self.lock:
            rid = self.next_id
            self.next_id += 1
            waiter = [threading.Event(), default]
            self.pending[rid] = waiter
        header = dict(header, id=rid)
        if not self._send(header):
            with self.lock:
                self.pending.pop(rid, None)
            return default
        waiter[0].wait(self.reply_timeout)
        with self.lock:
            self.pending.pop(rid, None)
        return waiter[1]

    def _report(self, h):
        kind = h.get("type")
        if kind == "reply":
            with self.lock:
                waiter = self.pending.get(h.get("id"))
            if waiter is not None:
                waiter[1] = h.get("value")
                waiter[0].set()
        elif kind == "touch":
            self._touch(h.get("phase"), float(h.get("x", 0)), float(h.get("y", 0)), h.get("view"))
        elif kind == "page":
            event = h.get("event")
            if event == "started":
                self.fire("onPageStarted", [])
            elif event == "finished":
                self.fire("onPageFinished", [])
            elif event == "error":
                code, desc, url = int(h.get("code", -1)), h.get("description", ""), h.get("url", "")
                self.fire("onLoadPageError", [code, desc, url])
                self.raise_event("ALTabletService/error", "%s: %s" % (url, desc))
        elif kind == "js_event":
            self.fire("onJSEvent", [h.get("name", "")])
        elif kind == "console":
            self.fire("onConsoleMessage", [h.get("text", "")])
        elif kind == "video":
            event = h.get("event")
            if event == "started":
                self.fire("videoStarted", [])
            elif event in ("finished", "error"):
                with self.lock:
                    if self.state["view"] == "video":
                        self.state["view"] = "idle"
                    self.state["video"] = ""
                if event == "finished":
                    self.fire("videoFinished", [])
                else:
                    self.raise_event("ALTabletService/error", "video: %s" % h.get("description", ""))
        elif kind == "image":
            if h.get("event") == "loaded":
                self.fire("onImageLoaded", [])
            else:
                self.raise_event("ALTabletService/error", "image: %s" % h.get("description", ""))
        elif kind == "input":
            button, text = int(h.get("button", 0)), h.get("text", "")
            with self.lock:
                self.state["dialog"] = None
            self._show()  # the dialog closed on every viewer, as on the tablet
            self.fire("onInputText", [button, text])
            self.raise_event("ALTabletService/onInputText", [button, text])
        elif kind == "message":
            self.raise_event("ALTabletService/message", h.get("text", ""))
        elif kind == "booted":
            # the tablet's app started: after the first time, the tablet was plugged back (or
            # restarted), and shows what a tablet that boots shows, its settings kept
            again, self.booted = self.booted, True
            if again:
                self.log("the tablet booted again: its screen starts over")
                with self.lock:
                    keep = {k: self.state[k] for k in ("brightness", "volume", "language",
                                                       "keyboard", "wifi", "scale")}
                    self.state = dict(self.initial_state(), **keep)
                self._show()
        else:
            self.log("unknown report %r" % kind)

    def _touch(self, phase, x, y, view):
        """A touch at (x, y) in the screen's 1280 x 800 pixels on `view` (a key of VIEWS)."""
        with self.lock:
            scale, webview_touch = self.state["scale"], self.state["webview_touch"]
        name = VIEWS.get(view, VIEWS["idle"])
        if view == "web":
            if not webview_touch:
                return
            vx, vy = x * scale, y * scale  # the page's CSS pixels
        else:
            vx, vy = x, y
        if phase == "down":
            self.fire("onTouchDown", [vx, vy])
            self.fire("onTouchDownRatio", [x / WIDTH, y / HEIGHT, name])
            self.fire("onTouch", [vx, vy])
        elif phase == "move":
            self.fire("onTouchMove", [vx, vy])
        elif phase == "up":
            self.fire("onTouchUp", [vx, vy])

    # --- documented methods: the web view -------------------------------------------------------

    def _set(self, **changes):
        with self.lock:
            self.state.update(changes)

    def m_loadApplication(self, package):
        if not self.app_exists(package):
            return False
        return self.m_loadUrl("http://%s/apps/%s/" % (ROBOT_IP, package))

    def m_loadUrl(self, url):
        self._set(url=url)
        return bool(self._request({"type": "load", "url": url}, False))

    def m_showWebview(self, url=None):
        if url is not None:
            self._set(url=url)
        self._set(view="web", dialog=None)
        if url is not None:
            self._show()  # the web view on screen, then the page into it
            return bool(self._request({"type": "load", "url": url, "show": True}, False))
        self._show()
        return True

    def m_hideWebview(self):
        with self.lock:
            shown = self.state["view"] == "web"
            if shown:
                self.state["view"] = "idle"
        self._show()
        return True

    def m_reloadPage(self, bypass_cache):
        self._send({"type": "reload", "bypass_cache": bool(bypass_cache)})

    def m_cleanWebview(self):
        self._set(url="")
        self._show()

    def m_executeJS(self, script):
        self._send({"type": "js", "script": script})

    def m_setOnTouchWebviewScaleFactor(self, scale):
        self._set(scale=float(scale))

    def m_getOnTouchScaleFactor(self):
        return self.snapshot()["scale"]

    def m_enableWebviewTouch(self):
        self._set(webview_touch=True)

    def m_disableWebviewTouch(self):
        self._set(webview_touch=False)

    def h_clearWebviewCache(self, _keep):
        self._send({"type": "clear_cache"})

    # --- video ----------------------------------------------------------------------------------

    def m_playVideo(self, url):
        self._set(view="video", video=url, video_paused=False, dialog=None)
        self._show()
        return bool(self._request({"type": "video", "url": url}, False))

    def m_pauseVideo(self):
        with self.lock:
            playing = self.state["view"] == "video" and not self.state["video_paused"]
            if playing:
                self.state["video_paused"] = True
        if playing:
            self._show()
        return playing

    def m_resumeVideo(self):
        with self.lock:
            paused = self.state["view"] == "video" and self.state["video_paused"]
            if paused:
                self.state["video_paused"] = False
        if paused:
            self._show()
        return paused

    def m_stopVideo(self):
        with self.lock:
            playing = self.state["view"] == "video"
            if playing:
                self.state.update(view="idle", video="", video_paused=False)
        self._show()
        return playing

    def m_getVideoPosition(self):
        return int(self._request({"type": "video_time", "what": "position"}, 0) or 0)

    def m_getVideoLength(self):
        return int(self._request({"type": "video_time", "what": "length"}, 0) or 0)

    # --- images ---------------------------------------------------------------------------------

    def m_showImage(self, url):
        self._set(view="image", image=url, gif_paused=False, dialog=None)
        self._show()
        return bool(self._request({"type": "image", "url": url}, False))

    def m_showImageNoCache(self, url):
        self._set(view="image", image=url, gif_paused=False, dialog=None)
        self._show()
        return bool(self._request({"type": "image", "url": url, "no_cache": True}, False))

    def m_preLoadImage(self, url):
        return bool(self._request({"type": "preload", "url": url}, False))

    def m_hideImage(self):
        with self.lock:
            if self.state["view"] == "image":
                self.state["view"] = "idle"
            self.state["image"] = ""
        self._show()

    def m_pauseGif(self):
        self._set(gif_paused=True)
        self._show()

    def m_resumeGif(self):
        self._set(gif_paused=False)
        self._show()

    def m_setBackgroundColor(self, color):
        if not _COLOR.match(color or ""):
            return False
        self._set(background=color.upper())
        self._show()
        return True

    # --- dialogs --------------------------------------------------------------------------------

    def m_showInputDialog(self, kind, title, ok, cancel, prefill=None, limit=None):
        self._set(dialog={"kind": "input", "input_type": kind, "title": title, "ok": ok, "cancel": cancel,
                          "text": prefill or "", "limit": limit if limit is not None else -1})
        self._show()

    def m_showInputTextDialog(self, title, ok, cancel, prefill=None, limit=None):
        self.m_showInputDialog("text", title, ok, cancel, prefill, limit)

    def m_showAlertView(self, radius, color, delay_ms):
        self._set(dialog={"kind": "alert", "radius": float(radius), "color": color, "delay": int(delay_ms)})
        self._show()

    def m_hideDialog(self):
        self._set(dialog=None)
        self._show()

    # --- Wi-Fi ----------------------------------------------------------------------------------

    def _wifi(self, **changes):
        with self.lock:
            self.state["wifi"] = dict(self.state["wifi"], **changes)
            wifi = dict(self.state["wifi"])
        return wifi

    def m_configureWifi(self, security, ssid, key):
        return True

    def m_connectWifi(self, ssid):
        if not self.snapshot()["wifi"]["enabled"]:
            return False
        self._wifi(status=WIFI_STATUS)
        self.fire("onWifiStatusChange", [WIFI_STATUS])
        return True

    def m_disconnectWifi(self):
        self._wifi(status="DISCONNECTED")
        self.fire("onWifiStatusChange", ["DISCONNECTED"])
        return True

    def m_enableWifi(self):
        self._wifi(enabled=True)

    def m_disableWifi(self):
        self._wifi(enabled=False, status="DISCONNECTED")
        self.fire("onWifiStatusChange", ["DISCONNECTED"])

    def m_forgetWifi(self, ssid):
        return True

    def m_getWifiStatus(self):
        return self.snapshot()["wifi"]["status"]

    def m_getWifiMacAddress(self):
        return WIFI_MAC

    # --- the system -----------------------------------------------------------------------------

    def m_hide(self):
        self._set(view="idle", dialog=None, video="", image="")
        self._show()

    def m_robotIp(self):
        return ROBOT_IP

    def m_version(self):
        return TABLET_VERSION

    def m_getBrightness(self):
        return self.snapshot()["brightness"]

    def m_setBrightness(self, value):
        value = float(value)
        if not 0.0 <= value <= 1.0:
            return False
        self._set(brightness=value)
        self._show()
        return True

    def m_setVolume(self, value):
        value = int(value)
        if not 0 <= value <= 15:
            return False
        self._set(volume=value)
        self._show()  # the tablet plays its sounds at it
        return True

    def m_getAvailableKeyboards(self):
        return list(KEYBOARDS)

    def m_setKeyboard(self, name):
        if name not in KEYBOARDS:
            return False
        self._set(keyboard=name)
        return True

    def m_setTabletLanguage(self, language):
        # kept, not applied to pages (open question 11)
        self._set(language=language)
        return True

    def m_turnScreenOn(self, on):
        self._set(screen_on=bool(on))
        self._show()

    def m_goToSleep(self):
        self._set(asleep=True)
        self._show()

    def m_wakeUp(self):
        # "wakeUp() implicitly includes a call to resetTablet()" (the robot's Life configuration)
        self._set(asleep=False, screen_on=True)
        self.m_resetTablet()

    def m_resetTablet(self):
        with self.lock:
            if not self.state["reset_enabled"]:
                return
            keep = {k: self.state[k] for k in ("brightness", "volume", "language", "keyboard", "wifi",
                                               "asleep", "screen_on")}
            self.state = dict(self.initial_state(), **keep)
        self._show()
        # The web view loses its page, as a Pepper's does when Life resets the tablet: the old
        # page no longer runs executeJS nor answers, a page loading then is cut, and
        # showWebview() without an address shows the blank page (specs/services/tablet.md).
        # After the state: a page the head loads next comes after it on the link, and stays.
        self._send({"type": "unload"})

    def m_resetToDefaultValue(self):
        self.m_resetTablet()

    def m_getCurrentLifeActivity(self):
        try:
            return self.focused_activity() or ""
        except Exception:
            return ""

    def m_getLastVideoErrorLog(self):
        return ""

    # --- hidden members: the idle screen, the device ----------------------------------------------

    def h_setOpenGLState(self, state):
        state = int(state)
        if state not in GL_STATES:
            self.log("_setOpenGLState(%d): not a state of the tablet's theme" % state)
            return
        self._set(gl_state=state)
        self._show()

    def h_enableResetTablet(self, enabled):
        self._set(reset_enabled=bool(enabled))

    def h_setBlackScreenMode(self, on):
        self._set(screen_on=not on)
        self._show()

    def h_getTabletModelName(self):
        return MODEL

    def h_getTabletSerialno(self):
        return "NAOQISIM0000"

    def h_firmwareVersion(self):
        return TABLET_VERSION

    def h_launcherVersion(self):
        return TABLET_VERSION

    def h_ping(self):
        return "pong"

    def h_setStackTraceDepth(self, depth):
        return True

    # No Android: _launchApk, _installApk, _installSystemApk, _isApkExist, _isTopApp,
    # _isTopActivity, _startExtendedTabletService, _updateFirmware, _purgeInstallTabletUpdater and
    # _startAnimation answer False, _listApks and the versions "", the rest nothing (the defaults).
