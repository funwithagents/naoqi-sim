"""The tablet container's driver, the parts that need no browser (specs/services/tablet.md, "The
tablet's link"): its framing against the host's, Chromium's errors as Android's codes, the
touches it reports, and its link against the real head, ALTabletService's core, in one process."""

import asyncio
import threading
import time

import naoqi_sim_tablet as driver
import naoqi_sim_tablet_core as core
import pytest

from naoqi_sim.host_link import encode, read_message

pytestmark = pytest.mark.container_code


def test_its_framing_is_the_host_links():
    async def go():
        reader = asyncio.StreamReader()
        reader.feed_data(encode({"type": "state", "state": {"view": "web"}}, b"xyz"))
        reader.feed_eof()
        return await driver.read_message(reader)

    assert asyncio.run(go()) == {"type": "state", "state": {"view": "web"}}

    class Bytes:
        def __init__(self, b: bytes):
            self.b = b

        def read(self, n: int) -> bytes:
            out, self.b = self.b[:n], self.b[n:]
            return out

    sent = driver.encode({"type": "touch", "x": 1.5})
    assert read_message(Bytes(sent)) == ({"type": "touch", "x": 1.5}, b"")


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("net::ERR_NAME_NOT_RESOLVED at http://no.such.host/", -2),
        ("net::ERR_CONNECTION_REFUSED at http://198.18.0.1:81/", -6),
        ("net::ERR_TIMED_OUT", -8),
        ("Navigation failed because page crashed!", -1),
    ],
)
def test_a_navigations_error_is_androids_code(message, code):
    assert driver.error_code(message)[0] == code


def test_touches_are_reported_in_the_screens_pixels_with_their_view():
    # the web view lays pages out on 1707 x 1067 CSS pixels shown on 1280 x 800
    web = driver.touch_report("down", 1000, 600, "web")
    assert (web["x"], web["y"], web["view"]) == (750.0, 450.0, "web")
    idle = driver.touch_report("up", 640, 400, "idle")
    assert (idle["phase"], idle["x"], idle["y"], idle["view"]) == (
        "up",
        640,
        400,
        "idle",
    )


class Head:
    """ALTabletService's core, as the 2.5 container runs it, with the signals it fires."""

    def __init__(self):
        self.signals: list[tuple[str, list]] = []
        self.data: dict = {}
        self.lock = threading.Lock()
        self.core = core.Tablet(
            self.fire,
            lambda key, value: None,
            self.data.__setitem__,
            app_exists=lambda package: True,
            port=0,
            reply_timeout=2.0,
        )
        assert self.core.link is not None
        self.port: int = self.core.link.port

    def fire(self, name, args):
        with self.lock:
            self.signals.append((name, list(args)))

    def fired(self, name):
        with self.lock:
            return [a for n, a in self.signals if n == name]


def run_tablet(port: int, answer, stop: threading.Event, received: list):
    """The driver's link in a thread of its own: what the head sends is recorded, a request is
    answered with `answer(message)`, a touch is reported once the state came."""

    async def go():
        link: driver.Link

        async def on_message(m):
            received.append(m)
            if "id" in m:
                await link.send({"type": "reply", "id": m["id"], "value": answer(m)})
            if m["type"] == "state" and len(received) == 1:
                await link.send(driver.touch_report("down", 1000, 600, "web"))
                await link.send({"type": "js_event", "name": "ready"})

        link = driver.Link(f"127.0.0.1:{port}", on_message, retry_s=0.05)
        task = asyncio.ensure_future(link.run())
        while not stop.is_set():
            await asyncio.sleep(0.02)
        task.cancel()
        if link.writer is not None:
            link.writer.close()

    asyncio.run(go())


def wait_until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)


def test_the_tablet_and_the_head_talk_over_the_link():
    head = Head()
    stop, received = threading.Event(), []
    t = threading.Thread(
        target=run_tablet,
        args=(head.port, lambda m: m["type"] == "load", stop, received),
        daemon=True,
    )
    t.start()
    try:
        # the head's whole state first, then the tablet's reports as the robot's signals
        wait_until(lambda: head.fired("onJSEvent") == [["ready"]])
        assert received[0]["type"] == "state"
        assert received[0]["state"]["view"] == "idle"
        assert head.data[core.CONNECTED_KEY] is True
        down = head.fired("onTouchDown")
        assert down == [
            [pytest.approx(1005.0), pytest.approx(603.0)]
        ]  # 750 x 1.34: the page's
        # a request the tablet answers
        assert head.core.call("showWebview", ["http://198.18.0.1/apps/x/"]) is True
        load = [m for m in received if m["type"] == "load"][-1]
        assert load["url"] == "http://198.18.0.1/apps/x/" and load["show"] is True
        # the screen's new state came before the page
        kinds = [m["type"] for m in received]
        assert kinds.index("load") > kinds.index("state", 1)
        assert received[kinds.index("load") - 1]["state"]["view"] == "web"
    finally:
        stop.set()
        t.join(5)
        head.core.close()


def test_the_tablet_waits_for_the_head_and_comes_back_after_it():
    head = Head()
    port = head.port
    head.core.close()  # no head yet: the tablet retries
    stop, received = threading.Event(), []
    t = threading.Thread(
        target=run_tablet, args=(port, lambda m: True, stop, received), daemon=True
    )
    t.start()
    try:
        time.sleep(0.3)
        assert received == []
        head2 = core.Tablet(
            lambda n, a: None, lambda k, v: None, head.data.__setitem__, port=port
        )
        try:
            wait_until(lambda: received and received[0]["type"] == "state")
            wait_until(lambda: head.data[core.CONNECTED_KEY] is True)
        finally:
            head2.close()  # NAOqi restarted: the tablet connects to the new one
        head3 = core.Tablet(
            lambda n, a: None, lambda k, v: None, lambda k, v: None, port=port
        )
        try:
            wait_until(lambda: [m["type"] for m in received].count("state") == 2)
        finally:
            head3.close()
    finally:
        stop.set()
        t.join(5)


# --- who may use the viewer and the API (specs/services/tablet.md, "The viewer") ---------------


def refusal(
    access,
    method="GET",
    path="/api/state",
    peer="172.17.0.1",
    query=None,
    cookies=None,
    **headers,
) -> tuple[int, str]:
    """The refusal of a request from `peer` (by default, the host through Docker's port), or
    (0, "") when it is served."""
    sent = {
        "Host": "127.0.0.1:9600",
        **{k.replace("_", "-"): v for k, v in headers.items()},
    }
    return access.refusal(method, path, sent, query or {}, cookies or {}, peer) or (
        0,
        "",
    )


def test_a_local_viewer_serves_this_machine_and_its_own_pages_only():
    local = driver.Access(public_port=9600)
    # the viewer, its API and its WebSocket from its own page, by either local name
    assert refusal(local)[0] == 0
    assert refusal(local, Host="localhost:9600")[0] == 0
    assert refusal(local, "GET", "/ws", Origin="http://127.0.0.1:9600")[0] == 0
    assert refusal(local, "POST", "/api/touch", Content_Type="application/json")[0] == 0
    assert refusal(
        local,
        "POST",
        "/api/touch",
        Origin="http://localhost:9600",
        Host="localhost:9600",
        Content_Type="application/json",
    ) == (0, "")
    # a site's own name pointing at 127.0.0.1 (DNS rebinding) is refused, even to read
    assert refusal(local, Host="evil.example:9600")[0] == 403
    # another site's page may not touch the tablet, nor open the viewer's WebSocket
    assert (
        refusal(
            local,
            "POST",
            "/api/touch",
            Origin="http://evil.example",
            Content_Type="application/json",
        )[0]
        == 403
    )
    assert refusal(local, "GET", "/ws", Origin="http://evil.example")[0] == 403
    # nor post a form, which needs no permission from the browser
    assert refusal(local, "POST", "/api/type", Content_Type="text/plain")[0] == 415
    # the container's own requests (Chromium's shell, the healthcheck) on its own port
    assert refusal(local, Host="127.0.0.1:9565")[0] == 0
    assert refusal(local, Host="anything", peer="127.0.0.1")[0] == 0


def test_a_shared_viewer_needs_its_token_from_any_address():
    shared = driver.Access(public_port=9600, token="s3cret")
    lan = {"Host": "192.168.1.20:9600"}
    # the viewer's address carries the token, its page keeps it in a cookie, sim.tablet a header
    assert refusal(shared, path="/", query={"token": "s3cret"}, **lan)[0] == 0
    assert refusal(shared, cookies={driver.TOKEN_COOKIE: "s3cret"}, **lan)[0] == 0
    assert refusal(
        shared, **{driver.TOKEN_HEADER.replace("-", "_"): "s3cret"}, **lan
    ) == (0, "")
    # without it, or with another, nothing: from the network or this machine
    assert refusal(shared, **lan)[0] == 403
    assert refusal(shared, query={"token": "guess"}, **lan)[0] == 403
    assert refusal(shared)[0] == 403
    # with it, another site's page still may not use it
    assert (
        refusal(
            shared,
            "GET",
            "/ws",
            Origin="http://evil.example",
            cookies={driver.TOKEN_COOKIE: "s3cret"},
            **lan,
        )[0]
        == 403
    )
    assert refusal(
        shared,
        "GET",
        "/ws",
        Origin="http://192.168.1.20:9600",
        cookies={driver.TOKEN_COOKIE: "s3cret"},
        **lan,
    ) == (0, "")
