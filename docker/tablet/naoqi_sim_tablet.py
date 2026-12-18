"""naoqi-sim's tablet: a Pepper's tablet as a headless Chromium (specs/services/tablet.md, "The
screen, a `tablet` container").

The driver starts Chromium with a DevTools port, drives it with Playwright, and connects to the
head's link (`ALTabletService`'s core in the 2.5 container, at 198.18.0.1:9568 on the tablet's
network) with the host link's framing. The head sends the tablet's state and its requests; the
driver draws the state in its shell page (the idle screen, the web view, the image, the video,
the dialogs), answers the requests, and reports what happens on the screen. It also serves, on
9565, the viewer (the screen as a screencast, touched and typed into from the user's browser) and
the HTTP API `sim.tablet` uses.

What needs no browser (the framing, the link, the reports) is plain Python here, tested in the
host's fast tier; aiohttp and Playwright are imported where the browser runs.
"""

import asyncio
import base64
import glob
import json
import logging
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

log = logging.getLogger("naoqi_sim_tablet")

APP = Path(__file__).resolve().parent
HEAD = os.environ.get("NAOQI_SIM_TABLET_HEAD", "198.18.0.1:9568")
HTTP_PORT = int(os.environ.get("NAOQI_SIM_TABLET_HTTP_PORT", "9565"))
# The viewer's port on the host (tablet.port), which the Host of a request from there names, and
# the token a viewer on the network needs (tablet.share), empty when it is local only
PUBLIC_PORT = int(os.environ.get("NAOQI_SIM_TABLET_PORT") or HTTP_PORT)
TOKEN = os.environ.get("NAOQI_SIM_TABLET_TOKEN", "")
# The host's audio output, where the tablet's sound plays as its `tablet` stream; empty: silent
SOUNDCARD = os.environ.get("NAOQI_SIM_SOUNDCARD", "")
CDP_PORT = int(os.environ.get("NAOQI_SIM_TABLET_CDP_PORT", "9567"))
CHROMIUM = os.environ.get("NAOQI_SIM_TABLET_CHROMIUM", "/usr/bin/chromium")
SHELL_URL = f"http://127.0.0.1:{HTTP_PORT}/shell"
WIDTH, HEIGHT = 1280, 800
BLANK = (
    "about:blank"  # the web view's page once the tablet is reset (a Pepper's none.html)
)
# the web view's 1707 x 1067 CSS pixels on the 1280 x 800 screen, for a page with no viewport line
WEB_SCALE = 0.75
LOAD_TIMEOUT_S = 4.5  # under the head's 5 s for an answer
RETRY_S = 1.0

# Chromium's net errors as Android's WebViewClient codes, which onLoadPageError gives on a robot
ERROR_CODES = {
    "ERR_NAME_NOT_RESOLVED": -2,  # ERROR_HOST_LOOKUP
    "ERR_NAME_RESOLUTION_FAILED": -2,
    "ERR_CONNECTION_REFUSED": -6,  # ERROR_CONNECT
    "ERR_CONNECTION_RESET": -6,
    "ERR_ADDRESS_UNREACHABLE": -6,
    "ERR_CONNECTION_TIMED_OUT": -8,  # ERROR_TIMEOUT
    "ERR_TIMED_OUT": -8,
    "ERR_FILE_NOT_FOUND": -14,  # ERROR_FILE_NOT_FOUND
    "ERR_INVALID_URL": -12,  # ERROR_BAD_URL
    "ERR_UNKNOWN_URL_SCHEME": -10,  # ERROR_UNSUPPORTED_SCHEME
}

# --- the host link's framing (specs/host/devices.md, "The host link") ---------------------------

_LENGTHS = struct.Struct(">II")


def encode(header: dict, payload: bytes = b"") -> bytes:
    head = json.dumps(header, separators=(",", ":")).encode()
    return _LENGTHS.pack(len(head), len(payload)) + head + payload


async def read_message(reader: asyncio.StreamReader) -> dict:
    """The next header from the head; IncompleteReadError when the link ends."""
    head_len, payload_len = _LENGTHS.unpack(await reader.readexactly(_LENGTHS.size))
    header = json.loads(await reader.readexactly(head_len))
    if payload_len:
        await reader.readexactly(payload_len)
    return header


def error_code(message: str) -> tuple[int, str]:
    """Android's code and a description for a navigation's error message from Chromium."""
    for name, code in ERROR_CODES.items():
        if name in message:
            return code, f"net::{name}"
    return -1, message.splitlines()[0] if message else "unknown error"  # ERROR_UNKNOWN


def touch_report(
    phase: str, x: float, y: float, frame: str, scale: float = WEB_SCALE
) -> dict[str, Any]:
    """A touch seen in the shell (`frame` "shell": the screen's pixels) or in the web view
    (`frame` "web": the page's CSS pixels, `scale` the screen's pixels per CSS pixel, 0.75 on
    1707 x 1067 and 1 on a page whose viewport line asks 1280), as the head wants it: the
    screen's pixels and the view. The shell tells its view in `frame` ("idle", "image", "video",
    "dialog")."""
    if frame == "web":
        x, y = x * scale, y * scale
    return {
        "type": "touch",
        "phase": phase,
        "x": round(x, 1),
        "y": round(y, 1),
        "view": frame,
    }


_COMMENT = re.compile(rb"<!--.*?-->", re.DOTALL)
_META = re.compile(rb"<meta\b[^>]*>", re.IGNORECASE)
_ATTRIBUTE = re.compile(rb"""([a-zA-Z_:-]+)\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+)""")


def viewport_content(html: bytes) -> str | None:
    """The `content` of a page's `<meta name="viewport">`, from its HTML (its first 64 KiB, its
    comments left out), or None without one: what the web view lays the page out by, read before
    the page is parsed (the shell's rules give the width)."""
    for tag in _META.findall(_COMMENT.sub(b"", html[:65536])):
        attributes = {
            key.lower(): value.strip(b"\"'") for key, value in _ATTRIBUTE.findall(tag)
        }
        if attributes.get(b"name", b"").strip().lower() == b"viewport":
            return attributes.get(b"content", b"").decode("utf-8", "replace")
    return None


TOKEN_COOKIE = "naoqi_sim_tablet"
TOKEN_HEADER = "X-Naoqi-Sim-Token"


class Access:
    """Who may use the viewer and the API (specs/services/tablet.md, "The viewer"): the tablet
    obeys whoever reaches it, so a page of another site must not.

    - **Local only** (no token): a request's Host must be this machine's own name for the port
      (127.0.0.1 or localhost), which a site's own name pointing at 127.0.0.1 is not; a request
      that changes something (a POST, the viewer's WebSocket) must come from no page or from
      the viewer's own (Origin); a POST's body must be JSON, which a form of another site
      cannot send without asking.
    - **Shared** (a token, `tablet.share`): any Host, since the viewer is reached by the
      machine's address on the network, but every request needs the token, from the address's
      query (the viewer's page, which keeps it in a cookie), the cookie or a header (sim.tablet);
      a request that changes something must come from no page or the viewer's own.

    The container's own requests (Chromium loading the shell, the healthcheck) come from
    127.0.0.1 and pass."""

    def __init__(self, public_port: int, token: str = "", own_port: int = HTTP_PORT):
        self.token = token
        self.hosts = {
            f"{name}:{port}"
            for name in ("127.0.0.1", "localhost")
            for port in {public_port, own_port}
        }

    def refusal(
        self,
        method: str,
        path: str,
        headers: Any,
        query: Any,
        cookies: Any,
        peer: str | None,
    ) -> tuple[int, str] | None:
        """(status, reason) when the request is refused, None when it is served."""
        if peer == "127.0.0.1":
            return None
        host = headers.get("Host", "")
        if self.token:
            given = (
                query.get("token")
                or cookies.get(TOKEN_COOKIE)
                or headers.get(TOKEN_HEADER)
            )
            if given != self.token:
                return 403, "the tablet's viewer needs its address with the token"
        elif host not in self.hosts:
            return 403, f"refused Host {host!r}"
        changes = method == "POST" or path == "/ws"
        origin = headers.get("Origin")
        if changes and origin is not None and origin != f"http://{host}":
            return 403, f"refused origin {origin}"
        if method == "POST":
            kind = (headers.get("Content-Type") or "").split(";")[0].strip()
            if kind != "application/json":
                return 415, "the body must be application/json"
        return None


def decode_picture(jpeg: bytes, width: int, height: int) -> bytes:
    """A screencast frame (JPEG) as raw RGB bytes at `width` x `height`, for a picture of the
    screen elsewhere (the sim window's robot: specs/services/tablet.md, "In the sim window")."""
    import io

    from PIL import Image

    with Image.open(io.BytesIO(jpeg)) as image:
        # libjpeg decodes straight at a half, a quarter or an eighth of the size when that is
        # enough: a third of the full decode's time at the window's half size
        image.draft("RGB", (width, height))
        return (
            image.convert("RGB")
            .resize((width, height), Image.Resampling.BILINEAR)
            .tobytes()
        )


# --- the tablet's sound (specs/services/tablet.md, "The tablet's sound") --------------------------

SOUND_RATE, SOUND_CHANNELS = 48000, 2
SOUND_CHUNK = SOUND_RATE * SOUND_CHANNELS * 2 // 50  # 20 ms of s16le stereo
SOUND_STREAM = "tablet"
MAX_VOLUME = 15  # ALTabletService.setVolume's


def sound_volume(volume: Any) -> float:
    """The audio output's gain for the tablet's volume, 0 to 15."""
    try:
        return max(0.0, min(1.0, float(volume) / MAX_VOLUME))
    except (TypeError, ValueError):
        return 1.0


class SoundRelay:
    """The tablet's loudspeakers: what Chromium plays (its sink's monitor, 20 ms at a time) sent
    to the host's audio output as one `tablet` stream while it sounds. A stream opens at the first
    chunk that is not silence and closes after `quiet_s` of silence, so the output's mix is not
    held open by a tablet that plays nothing. The tablet's volume is the stream's."""

    def __init__(
        self,
        address: str,
        quiet_s: float = 0.5,
        open_connection: Callable[..., Awaitable[Any]] = asyncio.open_connection,
    ):
        host, port = address.rsplit(":", 1)
        self.host, self.port = host, int(port)
        self.quiet_chunks = max(1, round(quiet_s * 50))
        self.open_connection = open_connection
        self.volume = sound_volume(10)
        self.writer: asyncio.StreamWriter | None = None
        self.silent = (
            0  # chunks of silence since the last sound, while a stream is open
        )

    async def feed(self, chunk: bytes) -> None:
        sounding = chunk.count(0) != len(chunk)
        if self.writer is None:
            if not sounding:
                return
            if not await self._open():
                return
        assert self.writer is not None
        self.silent = 0 if sounding else self.silent + 1
        try:
            self.writer.write(chunk)
            await self.writer.drain()
        except (ConnectionError, OSError):
            self.writer = None  # the output went away: a new stream at the next sound
            return
        if self.silent >= self.quiet_chunks:
            await self.close()

    async def set_volume(self, volume: Any) -> None:
        gain = sound_volume(volume)
        if gain == self.volume:
            return
        self.volume = gain
        if self.writer is not None:
            await self._command({"cmd": "set", "stream": SOUND_STREAM, "volume": gain})

    async def close(self) -> None:
        writer, self.writer = self.writer, None
        if writer is not None:
            try:
                writer.write_eof()  # the stream plays to its end
                await writer.drain()
            except (ConnectionError, OSError):
                pass
            writer.close()

    async def _open(self) -> bool:
        header = {
            "cmd": "play",
            "stream": SOUND_STREAM,
            "rate": SOUND_RATE,
            "channels": SOUND_CHANNELS,
            "format": "s16le",
            "volume": self.volume,
        }
        try:
            _, writer = await self.open_connection(self.host, self.port)
            writer.write(json.dumps(header).encode() + b"\n")
        except (ConnectionError, OSError) as e:
            log.debug("no audio output at %s:%d: %s", self.host, self.port, e)
            return False
        self.writer, self.silent = writer, 0
        return True

    async def _command(self, header: dict) -> None:
        try:
            _, writer = await self.open_connection(self.host, self.port)
            writer.write(json.dumps(header).encode() + b"\n")
            await writer.drain()
            writer.close()
        except (ConnectionError, OSError):
            pass


class Link:
    """The tablet's connection to the head: retried every second, the head's messages handed to
    `on_message`, `on_connect` called each time (the head then sends the whole state)."""

    def __init__(
        self,
        address: str,
        on_message: Callable[[dict], Awaitable[None]],
        on_connect: Callable[[bool], Awaitable[None]] | None = None,
        retry_s: float = RETRY_S,
    ):
        host, port = address.rsplit(":", 1)
        self.host, self.port = host, int(port)
        self.on_message = on_message
        self.on_connect = on_connect
        self.retry_s = retry_s
        self.writer: asyncio.StreamWriter | None = None
        self.connected = asyncio.Event()
        self.plugged = asyncio.Event()  # cleared: the tablet unplugged, no connection
        self.plugged.set()

    def unplug(self) -> None:
        """The cable out: the connection closes and none is made until `plug()`."""
        self.plugged.clear()
        writer = self.writer
        if writer is not None:
            writer.close()

    def plug(self) -> None:
        self.plugged.set()

    async def send(self, header: dict) -> bool:
        writer = self.writer
        if writer is None:
            return False
        try:
            writer.write(encode(header))
            await writer.drain()
            return True
        except (ConnectionError, OSError):
            return False

    async def run(self) -> None:
        first = True
        while True:
            await self.plugged.wait()
            try:
                reader, writer = await asyncio.open_connection(self.host, self.port)
            except OSError as e:
                if first:
                    log.info(
                        "the head is not there yet (%s): retrying every %.0f s",
                        e,
                        self.retry_s,
                    )
                    first = False
                await asyncio.sleep(self.retry_s)
                continue
            sock = writer.get_extra_info("socket")
            if sock is not None:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.writer = writer
            self.connected.set()
            log.info("connected to the head at %s:%d", self.host, self.port)
            if self.on_connect:
                await self.on_connect(True)
            try:
                while True:
                    await self.on_message(await read_message(reader))
            except (asyncio.IncompleteReadError, ConnectionError, OSError, ValueError):
                pass  # the head gone, or the cable pulled (a read on a closed connection)
            self.writer = None
            self.connected.clear()
            writer.close()
            log.info("the head is gone: reconnecting")
            if self.on_connect:
                await self.on_connect(False)
            first = True
            await asyncio.sleep(self.retry_s)


# --- the browser ---------------------------------------------------------------------------------

# In every frame, before the page's own scripts: what the tablet's web view gives pages, and the
# touch listeners, ahead of the page's (capture), whatever touches the screen.
INIT_SCRIPT = r"""
(() => {
  if (window.__naoqiSimTablet) return;
  window.__naoqiSimTablet = true;
  const report = (kind, data) => { try { window.__naoqiSimReport(kind, data); } catch (e) {} };
  const shell = location.href.startsWith('__SHELL__');
  if (!shell) {
    window.ALTabletBinding = {
      raiseEvent: (name) => report('js_event', {name: String(name)}),
    };
    // A page sees the tablet's device: its web view runs at a density of 0.75, so 1707 x 1067
    // CSS pixels on the 1280 x 800 screen. `screen` and the window's outer size are that, and
    // `devicePixelRatio` 0.75 (a page's zoom never changes it). Pages size their zoom from them
    // (1707 / 1280 = 1.334). Each frame has its own, so the shell, the image view and the idle
    // screen keep the browser's 1280 x 800 and 1.
    const SCREEN = {width: 1707, height: 1067, availWidth: 1707, availHeight: 1067};
    for (const [key, value] of Object.entries(SCREEN)) {
      try {
        Object.defineProperty(Screen.prototype, key, {get: () => value, configurable: true});
      } catch (e) {}
    }
    const WINDOW = {devicePixelRatio: 0.75, outerWidth: 1707, outerHeight: 1067};
    for (const [key, value] of Object.entries(WINDOW)) {
      try {
        Object.defineProperty(window, key, {get: () => value, configurable: true});
      } catch (e) {}
    }
  }
  // The web view's page tells the shell its viewport line's text (the shell's rules give the
  // width): when the line is parsed or changed, and once the document is, line or none. The
  // driver has sized the frame from the page's HTML before it was parsed; this covers a line a
  // script writes or changes, and a page that was not fetched (`data:`).
  const webview = !shell && window.parent !== window && window.parent === window.top;
  if (webview) {
    let told;
    const tell = () => {
      const meta = document.querySelector('meta[name="viewport" i]');
      const content = meta ? meta.getAttribute('content') : null;
      if (content === told) return;
      told = content;
      window.parent.postMessage({naoqiSimViewport: content}, '*');
    };
    new MutationObserver(() => {
      if (document.querySelector('meta[name="viewport" i]')) tell();
    }).observe(document, {childList: true, subtree: true, attributes: true,
                          attributeFilter: ['content']});
    document.addEventListener('DOMContentLoaded', tell);
  }
  // A finger's raw down, moves and up, as Android gives them: a drag the browser takes as a pan
  // ends in pointercancel, still the finger's up, where the finger last was.
  const phases = {pointerdown: 'down', pointermove: 'move', pointerup: 'up', pointercancel: 'up'};
  const last = {};
  for (const type of Object.keys(phases)) {
    window.addEventListener(type, (e) => {
      if (type === 'pointermove' && e.buttons === 0) return;
      // in the shell, a touch on the web view's frame is the frame's to report
      if (shell && e.target && e.target.id === 'webview') return;
      const frame = shell ? (window.shell ? window.shell.touchedView() : 'idle') : 'web';
      let x = e.clientX, y = e.clientY;
      if (type === 'pointercancel') {
        if (!last[e.pointerId]) return;
        [x, y] = last[e.pointerId];
      }
      if (phases[type] === 'up') delete last[e.pointerId]; else last[e.pointerId] = [x, y];
      // a page's CSS pixels to the screen's: 1280 over the width the page lays out on
      const scale = shell ? 1 : 1280 / window.innerWidth;
      report('touch', {phase: phases[type], x, y, frame, scale});
    }, true);
  }
})();
""".replace("__SHELL__", SHELL_URL)


class Screencast:
    """Chromium's screencast while someone uses its frames: a viewer, or the sim window asking for
    the screen. Each frame of it is captured and encoded, so it costs whether watched or not; it is
    started for the first watcher and stopped `linger_s` after the last one leaves (a viewer that
    reloads, the window between two requests). `start` and `stop` drive Chromium."""

    def __init__(
        self,
        start: Callable[[], Awaitable[None]],
        stop: Callable[[], Awaitable[None]],
        linger_s: float = 5.0,
    ):
        self._start, self._stop = start, stop
        self.linger_s = linger_s
        self.watchers = 0
        self.on = False
        self._stopping: asyncio.Task | None = None

    async def watch(self) -> None:
        self.watchers += 1
        if self._stopping is not None:
            self._stopping.cancel()
            self._stopping = None
        if not self.on:
            self.on = True
            try:
                await self._start()
            except BaseException:
                # not started: the next watcher starts it, not a screencast thought on forever
                self.on = False
                self.watchers = max(0, self.watchers - 1)
                raise

    async def unwatch(self) -> None:
        self.watchers = max(0, self.watchers - 1)
        if self.watchers == 0 and self.on and self._stopping is None:
            self._stopping = asyncio.ensure_future(self._stop_later())

    async def _stop_later(self) -> None:
        await asyncio.sleep(self.linger_s)
        self._stopping = None
        if self.watchers == 0 and self.on:
            self.on = False
            await self._stop()


class Tablet:
    """The browser, its shell page and the head's link."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = {"view": "idle", "gl_state": -1, "screen_on": True}
        self.connected = False
        self.last_frame: bytes | None = None
        self.frame_seq = 0  # screencast frames received
        self.frame_changed: asyncio.Condition | None = None  # made in the running loop
        self._picture: tuple[tuple[int, int, int], bytes] | None = (
            None  # the last one decoded
        )
        self.viewers: set[Any] = set()
        self.screencast = Screencast(self.start_screencast, self.stop_screencast)
        self.link = Link(HEAD, self.on_head, self.on_connect)
        self.page: Any = None
        self.cdp: Any = None
        self.ready = asyncio.Event()
        self.loading = False
        self.resync = False
        self.fresh = (
            True  # the tablet's app just started: the head is told at the connection
        )
        self.sound = SoundRelay(SOUNDCARD) if SOUNDCARD else None

    # --- what the head sends ---

    async def on_connect(self, connected: bool) -> None:
        self.connected = connected
        self.resync = (
            connected  # the head's first state: the page it names is loaded again
        )
        if connected and self.fresh:
            # a tablet that boots: it starts over, and tells the head, which starts its
            # screen over too after a first boot (specs/services/tablet.md, "Unplugging")
            self.fresh, self.resync = False, False
            await self.report({"type": "booted"})

    async def unplug(self) -> None:
        """The tablet's cable pulled: the head loses it, the screen goes dark, the page stops."""
        self.link.unplug()
        self.fresh = True
        self.state = {**self.state, "screen_on": False, "unplugged": True}
        if self.page is not None:
            await self.page.evaluate("(s) => window.shell.apply(s)", self.state)
            frame = self.webview()
            if frame is not None:
                await frame.goto("about:blank")
        if self.sound is not None:
            await self.sound.close()

    def plug(self) -> None:
        """The cable back: the tablet boots, connects, and shows what the head says."""
        self.link.plug()

    async def report(self, header: dict) -> None:
        await self.link.send(header)

    async def reply(self, message: dict, value: Any) -> None:
        await self.link.send({"type": "reply", "id": message["id"], "value": value})

    async def on_head(self, m: dict) -> None:
        await self.ready.wait()
        kind = m.get("type")
        try:
            if kind == "state":
                await self.apply(m["state"])
            elif kind == "load":
                ok = await self.load(m["url"])
                if "id" in m:
                    await self.reply(m, ok)
            elif kind == "unload":
                # the tablet reset: the web view's page goes, for the blank page; a page the
                # head loads next comes after this on the link and stays
                frame = self.webview()
                if frame is not None:
                    await frame.goto(BLANK)
            elif kind == "reload":
                await self.load(self.state.get("url") or "about:blank")
            elif kind == "js":
                await self.execute_js(m.get("script", ""))
            elif kind == "image":
                await self.reply(
                    m, await self.shell("image", m["url"], bool(m.get("no_cache")))
                )
            elif kind == "preload":
                await self.reply(m, await self.shell("preload", m["url"]))
            elif kind == "video":
                await self.reply(m, await self.shell("video", m["url"]))
            elif kind == "video_time":
                await self.reply(
                    m, await self.shell("videoTime", m.get("what", "position"))
                )
            elif kind == "clear_cache":
                if self.cdp is not None:
                    await self.cdp.send("Network.clearBrowserCache")
            else:
                log.warning("unknown message from the head: %r", kind)
        except Exception as e:  # noqa: BLE001  (one bad request never stops the tablet)
            log.warning("%s failed: %s", kind, e)
            if "id" in m:
                await self.reply(m, False)

    async def apply(self, state: dict) -> None:
        self.state = state
        if self.sound is not None and "volume" in state:
            await self.sound.set_volume(state["volume"])
        await self.page.evaluate("(s) => window.shell.apply(s)", state)
        # after a (re)connection only, the page the head's state names, if the web view has
        # another: otherwise the head's own request loads it
        resync, self.resync = self.resync, False
        url = state.get("url") or ""
        frame = self.webview()
        if (
            resync
            and url
            and frame is not None
            and frame.url != url
            and not self.loading
        ):
            asyncio.ensure_future(self.load(url))

    async def shell(self, method: str, *args: Any) -> Any:
        """One of the shell page's methods, awaited, with a time limit under the head's."""
        call = self.page.evaluate(f"(a) => window.shell.{method}(...a)", list(args))
        return await asyncio.wait_for(call, LOAD_TIMEOUT_S)

    def webview(self) -> Any:
        return next(
            (f for f in self.page.frames if f.parent_frame == self.page.main_frame),
            None,
        )

    async def load(self, url: str) -> bool:
        """The web view navigates to `url`: True once it has loaded, False on an error (reported
        as onLoadPageError) or after LOAD_TIMEOUT_S."""
        frame = self.webview()
        self.loading = True
        await self.report({"type": "page", "event": "started"})
        try:
            await asyncio.wait_for(frame.goto(url, wait_until="load"), LOAD_TIMEOUT_S)
        except TimeoutError:
            return False  # too slow for the head's answer
        except Exception as e:  # noqa: BLE001  (the tablet runs on whatever a page or the browser does)
            code, description = error_code(str(e))
            await self.report(
                {
                    "type": "page",
                    "event": "error",
                    "code": code,
                    "description": description,
                    "url": url,
                }
            )
            return False
        finally:
            self.loading = False
        await self.report({"type": "page", "event": "finished"})
        return True

    async def execute_js(self, script: str) -> None:
        frame = self.webview()
        try:
            await frame.evaluate(f"() => {{ {script}\n }}")
        except Exception as e:  # noqa: BLE001  (the tablet runs on whatever a page or the browser does)
            await self.report(
                {"type": "console", "text": f"Uncaught {str(e).splitlines()[0]}"}
            )

    # --- what the screen reports ---

    async def on_binding(self, source: dict, kind: str, data: dict | None) -> None:
        data = data or {}
        if kind == "touch":
            await self.report(
                touch_report(
                    data["phase"],
                    data["x"],
                    data["y"],
                    data["frame"],
                    float(data.get("scale") or WEB_SCALE),
                )
            )
        elif kind == "js_event":
            await self.report({"type": "js_event", "name": data.get("name", "")})
        elif kind in ("page", "video", "image", "input", "message"):
            await self.report({"type": kind, **data})

    # --- the screen for viewers and the API ---

    async def on_frame(self, params: dict) -> None:
        await self.cdp.send(
            "Page.screencastFrameAck", {"sessionId": params["sessionId"]}
        )
        await self.new_frame(base64.b64decode(params["data"]))

    async def new_frame(self, jpeg: bytes) -> None:
        """The screen's newest picture, to the viewers and whoever waits for it."""
        self.last_frame = jpeg
        self.frame_seq += 1
        if self.frame_changed is not None:
            async with self.frame_changed:
                self.frame_changed.notify_all()
        for ws in list(self.viewers):
            try:
                await ws.send_bytes(self.last_frame)
            except Exception:  # noqa: BLE001  (the tablet runs on whatever a page or the browser does)
                self.viewers.discard(ws)

    async def picture(
        self, after: int, width: int, height: int, wait_s: float
    ) -> tuple[int, bytes] | None:
        """The screen's newest frame once it is newer than `after` (waiting up to `wait_s`), as
        raw RGB at `width` x `height`, with its number; None when nothing newer came."""
        if self.frame_changed is None:
            self.frame_changed = asyncio.Condition()
        await self.screencast.watch()
        try:
            async with self.frame_changed:
                await asyncio.wait_for(
                    self.frame_changed.wait_for(
                        lambda: self.frame_seq > after and self.last_frame is not None
                    ),
                    wait_s,
                )
        except TimeoutError:
            return None
        finally:
            await self.screencast.unwatch()
        seq, jpeg = self.frame_seq, self.last_frame
        assert jpeg is not None
        key = (seq, width, height)
        if self._picture is None or self._picture[0] != key:
            rgb = await asyncio.to_thread(decode_picture, jpeg, width, height)
            self._picture = (key, rgb)
        return seq, self._picture[1]

    async def start_screencast(self) -> None:
        """Frames of the screen as it changes; and one of it now, should Chromium send none at
        once: the screen may have changed while nobody watched. A viewer can come before the
        browser is (one left open across a restart reconnects at once): it waits for it."""
        await self.ready.wait()
        seq = self.frame_seq
        await self.cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 75, "maxWidth": WIDTH, "maxHeight": HEIGHT},
        )
        await asyncio.sleep(0.3)
        if self.frame_seq == seq:
            shot = await self.cdp.send(
                "Page.captureScreenshot", {"format": "jpeg", "quality": 75}
            )
            await self.new_frame(base64.b64decode(shot["data"]))

    async def stop_screencast(self) -> None:
        if self.cdp is not None:
            await self.cdp.send("Page.stopScreencast")

    async def touch(self, phase: str, x: float, y: float) -> None:
        kind = {"down": "touchStart", "move": "touchMove", "up": "touchEnd"}[phase]
        points = [] if phase == "up" else [{"x": x, "y": y}]
        await self.cdp.send(
            "Input.dispatchTouchEvent", {"type": kind, "touchPoints": points}
        )

    async def tap(self, x: float, y: float) -> None:
        await self.touch("down", x, y)
        await self.touch("up", x, y)


PULSE_SOCKET = "/tmp/naoqi-sim-pulse/native"


# What a PulseAudio that ran in this container before leaves behind (its pid file and runtime folder),
# which a container restarted keeps, and which stop a new one from starting
PULSE_LEFTOVERS = (
    "/root/.config/pulse",
    "/tmp/pulse-*",
    "/run/pulse",
    "/var/run/pulse",
)


def start_pulse() -> bool:
    """PulseAudio with one sink, the tablet's speakers, which Chromium plays into (it finds the
    server through PULSE_SERVER) and whose monitor the relay reads. Nothing reaches a device.
    False when it does not start: the tablet then runs silent rather than not at all."""
    for pattern in (os.path.dirname(PULSE_SOCKET), *PULSE_LEFTOVERS):
        for path in glob.glob(pattern):
            shutil.rmtree(path, ignore_errors=True)
    os.makedirs(os.path.dirname(PULSE_SOCKET), exist_ok=True)
    try:
        subprocess.run(
            [
                "pulseaudio",
                "--daemonize=yes",
                "--exit-idle-time=-1",
                "--disallow-exit",
                "--system=no",
                "-n",  # no default configuration: only the modules below
                "--load=module-null-sink sink_name=tablet rate=48000 channels=2",
                f"--load=module-native-protocol-unix socket={PULSE_SOCKET} auth-anonymous=1",
                "--load=module-always-sink",
            ],
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as e:
        log.warning("the tablet's sound did not start (%s): it plays silent", e)
        return False
    os.environ["PULSE_SERVER"] = f"unix:{PULSE_SOCKET}"
    return True


async def pump_sound(relay: SoundRelay) -> None:  # pragma: no cover - the container's
    """The sink's monitor, read 20 ms at a time, into the relay, for as long as the tablet runs."""
    while True:
        rec = await asyncio.create_subprocess_exec(
            "parec",
            "--raw",
            "--device=tablet.monitor",
            f"--rate={SOUND_RATE}",
            f"--channels={SOUND_CHANNELS}",
            "--format=s16le",
            "--latency-msec=20",
            stdout=asyncio.subprocess.PIPE,
        )
        assert rec.stdout is not None
        try:
            while True:
                chunk = await rec.stdout.readexactly(SOUND_CHUNK)
                await relay.feed(chunk)
        except asyncio.IncompleteReadError:
            log.warning("the tablet's sound monitor stopped: restarting it")
        await relay.close()
        await asyncio.sleep(RETRY_S)


def start_chromium() -> subprocess.Popen:
    """Chromium, headless, with its DevTools port on 127.0.0.1, relayed to the container's own
    address (so the published port and the DevTools URLs it gives are the same)."""
    chromium = subprocess.Popen(
        [
            CHROMIUM,
            "--headless=new",
            "--no-sandbox",
            f"--remote-debugging-port={CDP_PORT}",
            "--remote-allow-origins=*",
            "--user-data-dir=/tmp/naoqi-sim-tablet",
            "--autoplay-policy=no-user-gesture-required",
            # a test's own Playwright, connecting later, sees the web view's frame
            "--disable-site-isolation-trials",
            "--disable-features=IsolateOrigins,site-per-process",
            f"--window-size={WIDTH},{HEIGHT}",
            "--hide-scrollbars",
            "about:blank",
        ]
    )
    address = socket.gethostbyname(socket.gethostname())
    subprocess.Popen(
        [
            "socat",
            f"TCP-LISTEN:{CDP_PORT},bind={address},fork,reuseaddr",
            f"TCP:127.0.0.1:{CDP_PORT}",
        ]
    )
    return chromium


async def main() -> None:  # pragma: no cover - the container's, tested in the live tier
    from aiohttp import WSMsgType, web
    from playwright.async_api import async_playwright

    # The script is the container's PID 1, to which the kernel applies no default signal action:
    # without handlers `docker stop` would wait its grace period, then kill it before the
    # `finally` below ends the link and Chromium.
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stopping.set)
    tablet = Tablet()
    if (
        tablet.sound is not None and not start_pulse()
    ):  # before Chromium, which finds it in the environment
        tablet.sound = None
    chromium = start_chromium()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", CDP_PORT), 0.2).close()
            break
        except OSError:
            await asyncio.sleep(0.1)

    # the viewer, the shell and the API, up before the browser loads the shell
    async def health(_: Any) -> Any:
        ok = tablet.ready.is_set()
        return web.json_response(
            {"ready": ok, "head": tablet.connected}, status=200 if ok else 503
        )

    async def state(_: Any) -> Any:
        url = (
            tablet.webview().url if tablet.page is not None and tablet.webview() else ""
        )
        return web.json_response(
            {
                "head": tablet.connected,
                "plugged": tablet.link.plugged.is_set(),
                "state": tablet.state,
                "web_url": url,
                "cdp_port": CDP_PORT,
            }
        )

    async def screenshot(request: Any) -> Any:
        png = await tablet.page.screenshot(type="png")
        if request.query.get("format") == "png":
            return web.Response(body=png, content_type="image/png")
        rgb = await tablet.page.evaluate(
            """async (b64) => {
                 const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
                 const c = new OffscreenCanvas(img.width, img.height); const g = c.getContext('2d');
                 g.drawImage(img, 0, 0); const d = g.getImageData(0, 0, img.width, img.height).data;
                 let s = ''; const rgb = new Uint8Array(img.width * img.height * 3);
                 for (let i = 0, j = 0; i < d.length; i += 4) { rgb[j++] = d[i]; rgb[j++] = d[i+1]; rgb[j++] = d[i+2]; }
                 for (let i = 0; i < rgb.length; i += 0x8000) s += String.fromCharCode.apply(null, rgb.subarray(i, i + 0x8000));
                 return [img.width, img.height, btoa(s)];
               }""",
            base64.b64encode(png).decode(),
        )
        w, h, data = rgb
        return web.Response(
            body=base64.b64decode(data),
            content_type="application/octet-stream",
            headers={"X-Width": str(w), "X-Height": str(h)},
        )

    async def touch(request: Any) -> Any:
        body = await request.json()
        points = body.get("points") or [[body["x"], body["y"]]]
        await tablet.touch("down", *points[0])
        for p in points[1:]:
            await asyncio.sleep(0.016)
            await tablet.touch("move", *p)
        await tablet.touch("up", *points[-1])
        return web.json_response({"ok": True})

    async def frame(request: Any) -> Any:
        """`/api/frame?after=N&width=W&height=H&wait=S`: the screen's newest frame once newer
        than N, waiting up to S seconds (at most 10), raw RGB with its number in `X-Seq`; 204
        when none came."""
        q = request.query
        try:
            after = int(q.get("after", "0"))
            width = int(q.get("width", str(WIDTH)))
            height = int(q.get("height", str(HEIGHT)))
            wait_s = min(float(q.get("wait", "2")), 10.0)
        except ValueError:
            return web.json_response({"error": "bad frame request"}, status=400)
        if not (0 < width <= WIDTH and 0 < height <= HEIGHT):
            return web.json_response({"error": "bad picture size"}, status=400)
        got = await tablet.picture(after, width, height, wait_s)
        if got is None:
            return web.Response(status=204)
        seq, rgb = got
        return web.Response(
            body=rgb,
            content_type="application/octet-stream",
            headers={"X-Seq": str(seq), "X-Width": str(width), "X-Height": str(height)},
        )

    async def plug(request: Any) -> Any:
        if (await request.json()).get("plugged", True):
            tablet.plug()
        else:
            await tablet.unplug()
        return web.json_response({"ok": True})

    async def type_text(request: Any) -> Any:
        await tablet.page.keyboard.type((await request.json())["text"])
        return web.json_response({"ok": True})

    async def viewer_ws(request: Any) -> Any:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await tablet.screencast.watch()  # its first frame comes as it starts
        tablet.viewers.add(ws)
        try:
            if tablet.last_frame is not None:
                await ws.send_bytes(tablet.last_frame)  # nothing may change for a while
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    m = json.loads(msg.data)
                    if m.get("type") == "touch":
                        await tablet.touch(m["phase"], float(m["x"]), float(m["y"]))
                    elif m.get("type") == "key":
                        await tablet.page.keyboard.press(m["key"])
                    elif m.get("type") == "text":
                        await tablet.page.keyboard.type(m["text"])
                except Exception as e:  # noqa: BLE001  (a key the browser does not know, a bad message)
                    log.debug("viewer message ignored: %s", e)
        finally:
            tablet.viewers.discard(ws)
            await tablet.screencast.unwatch()
        return ws

    access = Access(PUBLIC_PORT, TOKEN)

    @web.middleware
    async def guard(request: Any, handler: Any) -> Any:
        refused = access.refusal(
            request.method,
            request.path,
            request.headers,
            request.query,
            request.cookies,
            request.remote,
        )
        if refused is not None:
            status, reason = refused
            log.info("refused %s %s: %s", request.method, request.path, reason)
            return web.json_response({"error": reason}, status=status)
        response = await handler(request)
        if access.token and request.path == "/":
            # the viewer's page keeps the token for its own requests (its state, its WebSocket)
            response.set_cookie(
                TOKEN_COOKIE, access.token, httponly=True, samesite="Strict"
            )
        return response

    app = web.Application(middlewares=[guard])
    app.add_routes(
        [
            web.get("/", lambda _: web.FileResponse(APP / "viewer.html")),
            web.get("/shell", lambda _: web.FileResponse(APP / "shell.html")),
            web.get("/ws", viewer_ws),
            web.get("/health", health),
            web.get("/api/state", state),
            web.get("/api/screenshot", screenshot),
            web.get("/api/frame", frame),
            web.post("/api/touch", touch),
            web.post("/api/type", type_text),
            web.post("/api/plug", plug),
        ]
    )
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", HTTP_PORT).start()

    pw = await async_playwright().start()
    browser = await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
    log.info("Chromium %s", browser.version)
    context = await browser.new_context(
        viewport={"width": WIDTH, "height": HEIGHT}, has_touch=True
    )
    await context.expose_binding(
        "__naoqiSimReport",
        lambda source, kind, data: tablet.on_binding(source, kind, data),
    )
    await context.add_init_script(INIT_SCRIPT)

    async def framable(route: Any) -> None:
        """A page in the web view loads as in the tablet's, which is no frame: a site's
        refusal to be framed is dropped."""
        request = route.request
        if request.is_navigation_request() and request.frame.parent_frame is not None:
            try:
                response = await route.fetch()
            except Exception:  # noqa: BLE001  (the tablet runs on whatever a page or the browser does)
                await route.continue_()
                return
            headers = {
                k: v
                for k, v in response.headers.items()
                if k.lower() not in ("x-frame-options", "content-security-policy")
            }
            frame = request.frame
            if frame.parent_frame == frame.page.main_frame:
                # the web view's own page: the frame sized as its viewport line asks before the
                # page is parsed, as the tablet's engine lays it out from the start
                html = "html" in headers.get(
                    "content-type", headers.get("Content-Type", "")
                )
                content = viewport_content(await response.body()) if html else None
                try:
                    await frame.page.main_frame.evaluate(
                        "c => window.shell && window.shell.viewport(c)", content
                    )
                except Exception as e:  # noqa: BLE001  (the shell reloading: the page tells it later)
                    log.debug("web view not sized before its page: %s", e)
            await route.fulfill(response=response, headers=headers)
        else:
            await route.continue_()

    await context.route("**/*", framable)
    page = await context.new_page()
    tablet.page = page

    def console(message: Any) -> None:
        # the pages' messages, not the shell's own
        frame = message.location.get("url", "")
        if frame and not frame.startswith(SHELL_URL):
            asyncio.ensure_future(
                tablet.report({"type": "console", "text": message.text})
            )

    page.on("console", console)

    def navigated(frame: Any) -> None:
        """A page's own navigation in the web view (a link followed): started and finished, as
        the tablet's web view reports every page."""
        if frame.parent_frame != page.main_frame or tablet.loading:
            return
        if frame.url.startswith(("chrome-error://", "about:")):
            return  # Chromium's error page after a failed load (reported as onLoadPageError)

        async def follow() -> None:
            await tablet.report({"type": "page", "event": "started"})
            try:
                await frame.wait_for_load_state("load", timeout=30000)
            except Exception:  # noqa: BLE001  (the tablet runs on whatever a page or the browser does)
                return
            await tablet.report({"type": "page", "event": "finished"})

        asyncio.ensure_future(follow())

    page.on("framenavigated", navigated)
    page.on(
        "pageerror",
        lambda error: asyncio.ensure_future(
            tablet.report({"type": "console", "text": f"Uncaught {error}"})
        ),
    )
    await page.goto(SHELL_URL)
    tablet.cdp = await context.new_cdp_session(page)
    tablet.cdp.on(
        "Page.screencastFrame", lambda p: asyncio.ensure_future(tablet.on_frame(p))
    )
    # the screencast runs while someone watches (Screencast): none at boot
    tablet.ready.set()
    log.info(
        "ready: the viewer on %d, DevTools on %d, the head at %s",
        HTTP_PORT,
        CDP_PORT,
        HEAD,
    )
    link = asyncio.ensure_future(tablet.link.run())
    if tablet.sound is not None:
        asyncio.ensure_future(pump_sound(tablet.sound))
    try:
        await stopping.wait()
        log.info("stopping")
    finally:
        link.cancel()
        chromium.terminate()


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(
        level=logging.INFO, format="[tablet] %(message)s", stream=sys.stdout
    )
    asyncio.run(main())
