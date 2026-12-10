"""`sim.tablet` (specs/services/tablet.md, "On the host"): the client of the tablet container's
HTTP API, against a fake of that API: what it shows, its screenshot as an RGB array, touches,
drags and typed text sent as the container takes them, and waits."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from naoqi_sim.tablet import TabletClient, TabletError


class FakeTablet:
    """The tablet container's API: `/api/state`, `/api/screenshot` (raw RGB, its size in
    headers), `/api/touch` and `/api/type`, recording what it was sent."""

    def __init__(self):
        self.posted: list[tuple[str, dict]] = []
        self.state = {
            "head": True,
            "state": {"view": "idle", "gl_state": -1},
            "web_url": "",
        }
        self.pixels = np.zeros((800, 1280, 3), np.uint8)
        self.pixels[100:200, 300:400] = (255, 0, 0)
        fake = self

        self.tokens: list[str | None] = []
        self.frame_seq = 0
        self.frame_queries: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                fake.tokens.append(self.headers.get("X-Naoqi-Sim-Token"))
                if self.path == "/api/state":
                    self.reply(json.dumps(fake.state).encode(), {})
                elif self.path.startswith("/api/frame"):
                    fake.frame_queries.append(self.path)
                    if fake.frame_seq == 0:
                        self.send_response(204)
                        self.end_headers()
                    else:
                        self.reply(
                            fake.pixels[::2, ::2].tobytes(),
                            {
                                "X-Seq": str(fake.frame_seq),
                                "X-Width": "640",
                                "X-Height": "400",
                            },
                        )
                elif self.path == "/api/screenshot":
                    self.reply(
                        fake.pixels.tobytes(), {"X-Width": "1280", "X-Height": "800"}
                    )
                else:
                    self.send_error(404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.posted.append((self.path, body))
                self.reply(b'{"ok": true}', {})

            def reply(self, body: bytes, headers: dict):
                self.send_response(200)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake():
    f = FakeTablet()
    yield f
    f.close()


def test_its_addresses(fake):
    tablet = TabletClient(fake.port, devtools_port=9999)
    assert tablet.url == f"http://127.0.0.1:{fake.port}/"
    assert tablet.cdp_url == "http://127.0.0.1:9999"


def test_a_shared_viewers_addresses_and_requests_carry_its_token(fake):
    """A viewer shared on the network (tablet.share) needs the run's token: the viewer's
    addresses carry it for a browser, and every request of the client sends it."""
    tablet = TabletClient(fake.port, token="s3cret")
    assert tablet.url == f"http://127.0.0.1:{fake.port}/?token=s3cret"
    assert tablet.network_url("192.168.1.20") == (
        f"http://192.168.1.20:{fake.port}/?token=s3cret"
    )
    tablet.state()
    TabletClient(fake.port).state()
    assert fake.tokens == ["s3cret", None]


def test_what_it_shows(fake):
    fake.state = {
        "head": True,
        "state": {"view": "web", "url": "http://198.18.0.1/apps/a/"},
        "web_url": "http://198.18.0.1/apps/a/",
    }
    state = TabletClient(fake.port).state()
    assert state["view"] == "web" and state["connected"] is True
    assert state["web_url"] == "http://198.18.0.1/apps/a/"


def test_its_screenshot_is_an_rgb_array(fake):
    shot = TabletClient(fake.port).screenshot()
    assert shot.shape == (800, 1280, 3) and shot.dtype == np.uint8
    assert tuple(shot[150, 350]) == (255, 0, 0) and tuple(shot[0, 0]) == (0, 0, 0)


def test_touches_drags_and_text_go_to_the_tablet(fake):
    tablet = TabletClient(fake.port)
    tablet.touch(640, 400)
    tablet.drag([(100, 100), (200, 120), (300, 140)])
    tablet.type("Pepper")
    assert fake.posted == [
        ("/api/touch", {"x": 640, "y": 400}),
        ("/api/touch", {"points": [[100, 100], [200, 120], [300, 140]]}),
        ("/api/type", {"text": "Pepper"}),
    ]


@pytest.mark.parametrize(("x", "y"), [(-1, 10), (1280, 10), (10, 800)])
def test_a_touch_off_the_screen_is_refused(fake, x, y):
    with pytest.raises(ValueError, match="off the tablet"):
        TabletClient(fake.port).touch(x, y)
    assert fake.posted == []


def test_a_drag_needs_two_points(fake):
    with pytest.raises(ValueError, match="two points"):
        TabletClient(fake.port).drag([(1, 1)])


def test_waiting_for_a_view_or_a_condition(fake):
    tablet = TabletClient(fake.port)
    threading.Timer(
        0.3, lambda: fake.state.update(state={"view": "image", "image": "x.png"})
    ).start()
    assert tablet.wait_for("image", timeout=3)["image"] == "x.png"
    assert (
        tablet.wait_for(lambda s: s["image"] == "x.png", timeout=1)["view"] == "image"
    )
    with pytest.raises(TabletError, match="did not show 'video'"):
        tablet.wait_for("video", timeout=0.3)


def test_waiting_for_the_robot_to_connect(fake):
    fake.state = {"head": False, "state": {}}
    tablet = TabletClient(fake.port)
    with pytest.raises(TabletError):
        tablet.wait_connected(timeout=0.3)
    fake.state = {"head": True, "state": {}}
    tablet.wait_connected(timeout=1)


def test_a_tablet_that_is_not_there(fake):
    port = fake.port
    fake.close()
    with pytest.raises(TabletError, match="did not answer"):
        TabletClient(port, timeout=1).state()


def test_its_cable_pulled_and_put_back(fake):
    """`unplug()` and `plug()` go to the tablet's API; `plug()` returns once the robot is
    connected to the tablet again, and `state()` says whether its cable is in."""
    tablet = TabletClient(fake.port)
    fake.state = {**fake.state, "plugged": False, "head": False}
    tablet.unplug()
    assert tablet.state()["plugged"] is False and not tablet.state()["connected"]
    fake.state = {**fake.state, "plugged": True, "head": True}
    tablet.plug(timeout=2)
    assert [p for p in fake.posted if p[0] == "/api/plug"] == [
        ("/api/plug", {"plugged": False}),
        ("/api/plug", {"plugged": True}),
    ]
    assert tablet.state()["plugged"] is True


def test_the_screens_frames_each_once_newer(fake):
    """`frame(after)`: the screen's newest frame, its number, at the size asked; None while
    the screen has not changed."""
    tablet = TabletClient(fake.port)
    assert tablet.frame(0, 640, 400, wait=0.1) is None
    fake.frame_seq = 7
    seq, picture = tablet.frame(3, 640, 400, wait=0.1) or (0, None)
    assert seq == 7 and picture is not None and picture.shape == (400, 640, 3)
    assert picture[60, 160].tolist() == [255, 0, 0]  # the red square, at half size
    assert "after=3" in fake.frame_queries[-1] and "width=640" in fake.frame_queries[-1]
