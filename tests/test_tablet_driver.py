"""The tablet container's driver, the parts that need no browser (specs/services/tablet.md, "The
tablet's link"): its framing against the host's, Chromium's errors as Android's codes, the
touches it reports, and its link against the real head, ALTabletService's core, in one process."""

import asyncio
import base64
import subprocess
import threading
import time

import naoqi_sim_tablet as driver
import naoqi_sim_tablet_core as core
import numpy as np
import pytest

from naoqi_sim.audio_output import AudioOutput, MemorySink, Server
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


@pytest.mark.parametrize(
    ("html", "content"),
    [
        (
            b'<meta name="viewport" content="width=1280, user-scalable=no">',
            "width=1280, user-scalable=no",
        ),
        (
            b"<META CONTENT='initial-scale=1.335' NAME=Viewport />",
            "initial-scale=1.335",
        ),
        (
            b'<meta charset="utf-8"><meta name="viewport" content=" initial-scale = 1.335 ">',
            " initial-scale = 1.335 ",
        ),
        (b'<!-- <meta name="viewport" content="width=600"> --><title>x</title>', None),
        (b'<meta name="description" content="width=1280">', None),
        (b'<meta name="viewport">', ""),
        (b"<html><body>no line</body></html>", None),
    ],
)
def test_a_pages_viewport_line_is_read_from_its_html(html, content):
    """Read before the page is parsed, so the web view is sized from its first layout."""
    assert driver.viewport_content(b"<!DOCTYPE html><html><head>" + html) == content


def test_touches_are_reported_in_the_screens_pixels_with_their_view():
    # the web view lays pages out on 1707 x 1067 CSS pixels shown on 1280 x 800
    web = driver.touch_report("down", 1000, 600, "web")
    assert (web["x"], web["y"], web["view"]) == (750.0, 450.0, "web")
    # a page whose viewport line asks 1280 lays out on the screen's own pixels
    sized = driver.touch_report("down", 1000, 600, "web", scale=1.0)
    assert (sized["x"], sized["y"]) == (1000.0, 600.0)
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


# --- the tablet's sound (specs/services/tablet.md, "The tablet's sound") ---------------------------


@pytest.fixture
def output():
    """The host's audio output, its streams kept in memory."""
    sink = MemorySink()
    server = Server(("127.0.0.1", 0), AudioOutput(sink))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    yield sink, f"{host}:{port}"
    server.shutdown()
    server.server_close()


def tone(chunks: int, amplitude: int = 8000) -> list[bytes]:
    """20 ms chunks of a 480 Hz square wave, s16le stereo at 48 kHz."""
    frames = np.where((np.arange(960) // 50) % 2 == 0, amplitude, -amplitude)
    chunk = np.repeat(frames, 2).astype("<i2").tobytes()
    return [chunk] * chunks


SILENCE = bytes(driver.SOUND_CHUNK)


def test_the_tablets_sound_plays_as_its_own_stream_while_it_sounds(output):
    """What Chromium plays reaches the audio output as one `tablet` stream, opened at the
    first sound and ended after a quiet spell, so a silent tablet holds no stream open."""
    sink, address = output

    async def go():
        relay = driver.SoundRelay(address, quiet_s=0.2)
        for chunk in [SILENCE] * 20:  # nothing playing: no stream
            await relay.feed(chunk)
        assert relay.writer is None
        for chunk in tone(25) + [SILENCE] * 5 + tone(25) + [SILENCE] * 12:
            await relay.feed(chunk)
        assert relay.writer is None  # closed after 0.2 s of silence
        # played in real time: the next sound comes once it has (here, faster than real time)
        await asyncio.to_thread(sink.wait_for, lambda p: p.ended_at is not None, 5)
        for chunk in tone(10) + [SILENCE] * 12:  # the next sound: a new stream
            await relay.feed(chunk)

    asyncio.run(go())
    deadline = time.monotonic() + 5
    while len([p for p in sink.playbacks if p.ended_at]) < 2:
        assert time.monotonic() < deadline, sink.playbacks
        time.sleep(0.05)
    first, second = [p for p in sink.playbacks if p.stream == "tablet"]
    assert not first.interrupted
    assert (first.rate, first.channels) == (48000, 2)
    # the first: both tones and the short gap between them, then the quiet spell that closed it
    assert first.pcm == b"".join(tone(25) + [SILENCE] * 5 + tone(25) + [SILENCE] * 10)
    assert second.pcm.startswith(b"".join(tone(10)))


def test_the_tablets_volume_is_its_streams(output):
    """ALTabletService.setVolume (0 to 15) scales the tablet's stream, from its next tick."""
    sink, address = output

    async def go():
        relay = driver.SoundRelay(address, quiet_s=0.1)
        await relay.set_volume(5)  # before any sound: the next stream's
        for chunk in tone(25) + [SILENCE] * 6:
            await relay.feed(chunk)

    asyncio.run(go())
    sink.wait_for(lambda p: p.stream == "tablet" and p.ended_at is not None, 5)
    mix = sink.mixes[-1]
    peak = np.abs(np.frombuffer(mix.pcm, "<i2")).max()
    assert peak == pytest.approx(8000 * 5 / 15, rel=0.02)
    assert driver.sound_volume(15) == 1.0 and driver.sound_volume(0) == 0.0


def test_the_tablets_sound_starts_over_what_a_previous_run_left_and_never_stops_the_tablet(
    tmp_path, monkeypatch
):
    """A tablet container restarted keeps the files its PulseAudio left (a pid file, a runtime
    folder), which stop a new one from starting: they are cleared first; and if it still does
    not start, the tablet runs silent, not dead."""
    socket_dir = tmp_path / "pulse"
    leftover = tmp_path / "pulse-runtime-1"
    for folder in (socket_dir, leftover):
        folder.mkdir()
        (folder / "pid").write_text("17")
    monkeypatch.setattr(driver, "PULSE_SOCKET", str(socket_dir / "native"))
    monkeypatch.setattr(driver, "PULSE_LEFTOVERS", (str(tmp_path / "pulse-runtime-*"),))
    ran: list[list[str]] = []

    def pulseaudio(args, check):
        ran.append(args)
        assert not leftover.exists() and not (socket_dir / "pid").exists()
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(driver.subprocess, "run", pulseaudio)
    assert driver.start_pulse() is False
    assert ran and ran[0][0] == "pulseaudio" and socket_dir.is_dir()


def test_an_unplugged_tablet_leaves_the_head_until_it_is_plugged_back():
    """`sim.tablet.unplug()`: the link closes and stays closed, so the head serves no
    ALTabletService; plugged back, it connects again."""
    head = Head()
    head_link = head.core.link
    assert head_link is not None

    async def go():
        async def on_message(m):
            pass

        link = driver.Link(f"127.0.0.1:{head.port}", on_message, retry_s=0.05)
        task = asyncio.ensure_future(link.run())
        try:
            await asyncio.wait_for(link.connected.wait(), 5)
            await asyncio.to_thread(wait_until, lambda: head_link.connected)
            link.unplug()
            await asyncio.to_thread(wait_until, lambda: not head.core.plugged())
            await asyncio.sleep(0.3)  # several retries' time: it stays out
            assert not head_link.connected
            link.plug()
            await asyncio.to_thread(wait_until, head.core.plugged)
        finally:
            task.cancel()
            if link.writer is not None:
                link.writer.close()

    try:
        asyncio.run(go())
    finally:
        head.core.close()


def test_a_frame_is_given_once_newer_than_the_one_asked(monkeypatch):
    """`/api/frame`'s wait: the screencast started for it, a picture of the screen at once (it
    may have changed while nobody watched), then each newer frame, decoded once for its size;
    nothing while the screen stays still."""
    decoded: list[tuple] = []

    def decode(jpeg, width, height):
        decoded.append((jpeg, width, height))
        return jpeg * 2

    monkeypatch.setattr(driver, "decode_picture", decode)

    class Cdp:
        def __init__(self):
            self.sent: list[str] = []

        async def send(self, method, params=None):
            self.sent.append(method)
            if method == "Page.captureScreenshot":
                return {"data": base64.b64encode(b"shot").decode()}
            return {}

    async def go():
        tablet = driver.Tablet()
        cdp = Cdp()
        tablet.cdp = cdp
        tablet.ready.set()
        # the first asker starts the screencast and gets the screen as it is
        assert await tablet.picture(0, 640, 400, 0.05) == (1, b"shotshot")
        assert cdp.sent[:2] == ["Page.startScreencast", "Page.captureScreenshot"]
        waiting = asyncio.ensure_future(tablet.picture(1, 640, 400, 2.0))
        await asyncio.sleep(0.05)
        frame = base64.b64encode(b"jpeg1").decode()
        await tablet.on_frame({"sessionId": 1, "data": frame})
        assert await waiting == (2, b"jpeg1jpeg1")
        assert await tablet.picture(1, 640, 400, 0.05) == (2, b"jpeg1jpeg1")
        assert await tablet.picture(2, 640, 400, 0.05) is None  # still: nothing newer
        return decoded

    assert asyncio.run(go()) == [(b"shot", 640, 400), (b"jpeg1", 640, 400)]  # once each


def test_the_screencast_runs_only_while_someone_watches():
    """Each frame of Chromium's screencast is captured and encoded: it starts with the first
    watcher (a viewer, the window's request) and stops a while after the last one leaves, not
    when a viewer reloads or the window comes back for its next frame."""
    calls: list[str] = []

    async def start():
        calls.append("start")

    async def stop():
        calls.append("stop")

    async def go():
        cast = driver.Screencast(start, stop, linger_s=0.1)
        await cast.watch()
        await cast.watch()  # a second viewer: nothing more
        await cast.unwatch()
        await cast.unwatch()
        await asyncio.sleep(0.05)
        await cast.watch()  # back within the linger: it never stopped
        await cast.unwatch()
        await asyncio.sleep(0.2)
        assert (cast.on, cast.watchers) == (False, 0)
        await cast.watch()  # a new watcher after it stopped
        return list(calls)

    assert asyncio.run(go()) == ["start", "stop", "start"]


def test_a_screencast_that_fails_to_start_is_started_by_the_next_watcher():
    """A start that raises leaves the screencast off and its watcher gone: the next watcher
    starts it, where a screencast left marked on would never be started and the screen stay
    black for every viewer until the container restarts."""
    calls: list[str] = []

    async def start():
        calls.append("start")
        if len(calls) == 1:
            raise RuntimeError("no browser yet")

    async def stop():
        calls.append("stop")

    async def go():
        cast = driver.Screencast(start, stop, linger_s=0.05)
        with pytest.raises(RuntimeError):
            await cast.watch()
        assert (cast.on, cast.watchers) == (False, 0)
        await cast.watch()
        return (cast.on, cast.watchers, list(calls))

    assert asyncio.run(go()) == (True, 1, ["start", "start"])


def test_a_viewer_before_the_browser_waits_for_it():
    """A viewer left open across a restart reconnects before Chromium is driven: its watch
    waits for the tablet to be ready, then starts the screencast."""

    class Cdp:
        def __init__(self):
            self.sent: list[str] = []

        async def send(self, method, params=None):
            self.sent.append(method)
            if method == "Page.captureScreenshot":
                return {"data": base64.b64encode(b"shot").decode()}
            return {}

    async def go():
        tablet = driver.Tablet()
        watching = asyncio.ensure_future(tablet.screencast.watch())
        await asyncio.sleep(0.05)
        assert not watching.done()  # no browser yet: it waits, it does not fail
        cdp = Cdp()
        tablet.cdp = cdp
        tablet.ready.set()
        await asyncio.wait_for(watching, 2.0)
        return cdp.sent, tablet.last_frame

    assert asyncio.run(go()) == (
        ["Page.startScreencast", "Page.captureScreenshot"],
        b"shot",
    )
