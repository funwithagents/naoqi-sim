"""A Pepper's tablet, from the host (specs/services/tablet.md, "On the host"): `sim.tablet`, a
client of the HTTP API the `tablet` container serves on the viewer's port, and the address of its
Chromium's DevTools for a test's own Playwright.

Nothing here needs a browser on the host: what the tablet shows, its screenshot, a touch, typed
text and waits go over plain HTTP. Playwright, when a test brings it, connects to `cdp_url`.
"""

import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from naoqi_sim.config import DEFAULT_NAOQI_PORT, Ports
from naoqi_sim.errors import NaoqiSimError

WIDTH, HEIGHT = 1280, 800  # the tablet's screen, in pixels
TOKEN_HEADER = "X-Naoqi-Sim-Token"  # a shared viewer's token (tablet.share)
SERVICE_BACK_S = (
    0.5  # how long ALTabletService takes to come back after the tablet connects
)


def network_address() -> str:
    """This machine's address on its network, where another machine reaches a shared viewer:
    the one its default route leaves from (no packet is sent); its name when it has none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(
                ("192.0.2.1", 9)
            )  # TEST-NET-1: a route is looked up, nothing is sent
            return s.getsockname()[0]
        except OSError:
            return socket.gethostname()


class TabletError(NaoqiSimError):
    """The tablet did not answer, or not in time."""


class TabletClient:
    """The tablet of a running Pepper sim: `sim.tablet`."""

    def __init__(
        self,
        port: int = Ports.following(DEFAULT_NAOQI_PORT).tablet,
        *,
        devtools_port: int = Ports.following(DEFAULT_NAOQI_PORT).devtools,
        host: str = "127.0.0.1",
        timeout: float = 10.0,
        token: str = "",
    ):
        self.base = f"http://{host}:{port}"
        self.port = port
        self.devtools_port = devtools_port
        self.host = host
        self.timeout = timeout
        self.token = (
            token  # a shared viewer's (tablet.share), which every request carries
        )

    @property
    def url(self) -> str:
        """The viewer: the tablet's screen, to watch and touch in a browser (with its token,
        when it is shared on the network)."""
        return self.base + "/" + (f"?token={self.token}" if self.token else "")

    def network_url(self, address: str) -> str:
        """The shared viewer at this machine's `address` on the network, with its token."""
        return f"http://{address}:{self.port}/?token={self.token}"

    @property
    def cdp_url(self) -> str:
        """The tablet's Chromium, for `playwright.chromium.connect_over_cdp(cdp_url)`."""
        return f"http://{self.host}:{self.devtools_port}"

    # --- HTTP ---------------------------------------------------------------------------

    def _request(self, path: str, body: dict | None = None) -> tuple[bytes, Any]:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"} if data else {}
        if self.token:
            headers[TOKEN_HEADER] = self.token
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read(), response.headers
        except (urllib.error.URLError, OSError) as e:
            raise TabletError(f"the tablet at {self.base} did not answer: {e}") from e

    def _json(self, path: str, body: dict | None = None) -> Any:
        return json.loads(self._request(path, body)[0])

    # --- what it shows ------------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        """What the tablet shows: `view` (`idle`, `web`, `image`, `video`), `url`, `image`,
        `video`, `dialog`, `gl_state` (the idle screen's) and the rest of ALTabletService's
        state, plus `web_url`, the page the web view has, `connected`, whether the robot
        is connected to it, and `plugged`, whether its cable is in (`unplug()`)."""
        answer = self._json("/api/state")
        return {
            **answer.get("state", {}),
            "web_url": answer.get("web_url", ""),
            "connected": bool(answer.get("head")),
            "plugged": bool(answer.get("plugged", True)),
        }

    def screenshot(self) -> np.ndarray:
        """The screen, 800 x 1280 x 3, RGB."""
        body, headers = self._request("/api/screenshot")
        width, height = int(headers["X-Width"]), int(headers["X-Height"])
        return np.frombuffer(body, dtype=np.uint8).reshape(height, width, 3)

    def frame(
        self, after: int = 0, width: int = 640, height: int = 400, wait: float = 2.0
    ) -> tuple[int, np.ndarray] | None:
        """The screen's newest frame once it is newer than frame `after`, waiting up to `wait`
        seconds: its number and an RGB array, `height` x `width` x 3; None when the screen did
        not change. The screen sends a frame each time it changes, none while it is still."""
        query = urllib.parse.urlencode(
            {"after": after, "width": width, "height": height, "wait": wait}
        )
        timeout, self.timeout = self.timeout, max(self.timeout, wait + 5)
        try:
            body, headers = self._request("/api/frame?" + query)
        finally:
            self.timeout = timeout
        if not body:
            return None
        seq = int(headers["X-Seq"])
        shape = (int(headers["X-Height"]), int(headers["X-Width"]), 3)
        return seq, np.frombuffer(body, dtype=np.uint8).reshape(shape)

    # --- touching it --------------------------------------------------------------------

    def touch(self, x: float, y: float) -> None:
        """A tap at (x, y), in the screen's 1280 x 800 pixels: the page gets touch events and
        the robot `onTouchDown`, `onTouchUp`, as from a finger."""
        self._check_point(x, y)
        self._json("/api/touch", {"x": x, "y": y})

    def drag(self, points: Sequence[tuple[float, float]]) -> None:
        """A finger down on the first point, moved through the others, up on the last."""
        if len(points) < 2:
            raise ValueError("a drag needs two points or more")
        for x, y in points:
            self._check_point(x, y)
        self._json("/api/touch", {"points": [list(p) for p in points]})

    def type(self, text: str) -> None:
        """Typed on the tablet's keyboard: into the focused field of the page or the dialog."""
        self._json("/api/type", {"text": text})

    # --- its cable ----------------------------------------------------------------------

    def unplug(self) -> None:
        """Pull the tablet's cable, as a Pepper's tablet drops: the robot loses it and with it
        `ALTabletService`, which callers no longer find, and the screen goes dark. `plug()`
        puts it back."""
        self._json("/api/plug", {"plugged": False})

    def plug(self, timeout: float = 30.0) -> None:
        """The cable back: the tablet boots, the robot connects to it and `ALTabletService` is
        back, starting over from the idle screen with its settings kept. Returns once the
        robot is connected to it again and serves `ALTabletService`."""
        self._json("/api/plug", {"plugged": True})
        self.wait_connected(timeout)
        # the robot registers the service again at its next look at the tablet, within 0.2 s of
        # the connection (specs/services/tablet.md, "Unplugging the tablet")
        time.sleep(SERVICE_BACK_S)

    @staticmethod
    def _check_point(x: float, y: float) -> None:
        if not (0 <= x < WIDTH and 0 <= y < HEIGHT):
            raise ValueError(
                f"({x}, {y}) is off the tablet's {WIDTH} x {HEIGHT} screen"
            )

    # --- waiting ------------------------------------------------------------------------

    def wait_for(
        self,
        what: str | Callable[[dict[str, Any]], bool],
        timeout: float = 10.0,
    ) -> dict[str, Any]:
        """Until the tablet shows `what`, a view (`"web"`, `"image"`, `"video"`, `"idle"`) or a
        condition on `state()`; returns that state. `TabletError` after `timeout`."""
        test = (lambda s: s.get("view") == what) if isinstance(what, str) else what
        end = time.monotonic() + timeout
        state: dict[str, Any] = {}
        while time.monotonic() < end:
            try:
                state = self.state()
            except TabletError:
                state = {}
            if state and test(state):
                return state
            time.sleep(0.1)
        raise TabletError(
            f"the tablet did not show {what!r} in {timeout:.0f} s; it shows {state.get('view')!r}"
        )

    def wait_connected(self, timeout: float = 30.0) -> None:
        """Until the robot is connected to the tablet (ALTabletService answers with it)."""
        self.wait_for(lambda s: s["connected"], timeout)

    # --- a test's own Playwright --------------------------------------------------------

    @staticmethod
    def page(browser: Any) -> Any:
        """The tablet's page in a Playwright `browser` connected to `cdp_url`."""
        for context in browser.contexts:
            for page in context.pages:
                if page.url.endswith("/shell"):
                    return page
        raise TabletError("no tablet page in this browser: is it connected to cdp_url?")

    @classmethod
    def web_frame(cls, browser: Any) -> Any:
        """The web view's frame, where applications' pages are: its locators, `click`,
        `evaluate`, as a page's."""
        page = cls.page(browser)
        for frame in page.frames:
            if frame.parent_frame == page.main_frame:
                return frame
        raise TabletError("the tablet's page has no web view")
