"""The host link: framing, the hello, one connection per service, and the handler's calls."""

import io
import socket
import sys
import threading
import time

import pytest
from ports import free_port, other_address

from naoqi_sim.host_link import Connection, HostLink, LinkError, encode, read_message


class Recorder:
    """A device on the link: records its calls, answers a `ping` with a `pong`."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.changed = threading.Condition()

    def _add(self, *call):
        with self.changed:
            self.calls.append(call)
            self.changed.notify_all()

    def connected(self, conn: Connection) -> None:
        self._add("connected", conn)

    def message(self, conn: Connection, header: dict, payload: bytes) -> None:
        self._add("message", conn, header, payload)
        if header["type"] == "ping":
            conn.send({"type": "pong", "n": header["n"]}, payload[::-1])

    def disconnected(self, conn: Connection) -> None:
        self._add("disconnected", conn)

    def wait(self, n: int, timeout: float = 2.0) -> list[tuple]:
        with self.changed:
            assert self.changed.wait_for(lambda: len(self.calls) >= n, timeout), (
                self.calls
            )
            return list(self.calls)


@pytest.fixture
def link():
    link = HostLink(0)
    yield link
    link.close()


class Client:
    """A container-side service's end of the link."""

    def __init__(
        self, port: int, service: str | None = "ALAudioDevice", host: str = "127.0.0.1"
    ):
        self.sock = socket.create_connection((host, port))
        self.rfile = self.sock.makefile("rb")
        if service is not None:
            self.send({"type": "hello", "service": service})

    def send(self, header: dict, payload: bytes = b"") -> None:
        self.sock.sendall(encode(header, payload))

    def read(self):
        return read_message(self.rfile)

    def closed_by_host(self, timeout: float = 2.0) -> bool:
        self.sock.settimeout(timeout)
        try:
            return self.sock.recv(1) == b""
        except OSError:
            return True

    def close(self):
        self.rfile.close()
        self.sock.close()


def test_framing_round_trips_headers_and_payloads():
    stream = io.BytesIO(
        encode({"type": "pcm", "samples": 4}, b"\x00\x01" * 4)
        + encode({"type": "need", "formats": []})
    )
    assert read_message(stream) == ({"type": "pcm", "samples": 4}, b"\x00\x01" * 4)
    assert read_message(stream) == ({"type": "need", "formats": []}, b"")
    assert read_message(stream) is None  # a clean end


def test_framing_is_big_endian_lengths_then_json_then_payload():
    data = encode({"type": "x"}, b"ab")
    assert data[:8] == (len(b'{"type":"x"}')).to_bytes(4, "big") + (2).to_bytes(
        4, "big"
    )
    assert data[8:] == b'{"type":"x"}ab'


@pytest.mark.parametrize(
    "data",
    [
        encode({"type": "x"}, b"abcd")[:-2],  # cut inside the payload
        (3).to_bytes(4, "big") + (0).to_bytes(4, "big") + b"{x}",  # not JSON
        encode({"no": "type"}),
        (2**30).to_bytes(4, "big") + (0).to_bytes(4, "big"),  # absurd length
    ],
)
def test_malformed_messages_are_errors(data):
    with pytest.raises(LinkError):
        read_message(io.BytesIO(data))


def test_a_service_talks_to_its_handler_both_ways(link):
    device = Recorder()
    link.register("ALAudioDevice", device)
    client = Client(link.port)
    client.send({"type": "ping", "n": 1}, b"abc")
    assert client.read() == ({"type": "pong", "n": 1}, b"cba")
    calls = device.wait(2)
    assert [c[0] for c in calls] == ["connected", "message"]
    assert calls[1][2:] == ({"type": "ping", "n": 1}, b"abc")

    client.close()
    assert device.wait(3)[2][0] == "disconnected"


def test_a_connection_that_does_not_say_hello_first_is_dropped(link):
    device = Recorder()
    link.register("ALAudioDevice", device)
    client = Client(link.port, service=None)
    client.send({"type": "ping", "n": 1})
    assert client.closed_by_host()
    time.sleep(0.1)
    assert device.calls == []


def test_a_second_hello_replaces_the_older_connection(link):
    device = Recorder()
    link.register("ALAudioDevice", device)
    first = Client(link.port)
    device.wait(1)
    second = Client(link.port)

    calls = device.wait(3)
    assert [c[0] for c in calls] == ["connected", "disconnected", "connected"]
    assert calls[0][1] is calls[1][1] and calls[2][1] is not calls[0][1]
    assert first.closed_by_host()
    second.send({"type": "ping", "n": 2})
    assert second.read() == ({"type": "pong", "n": 2}, b"")


def test_a_connection_that_came_before_the_handler_is_handed_over(link):
    client = Client(link.port)
    time.sleep(0.2)  # connected, nobody serving it yet
    device = Recorder()
    link.register("ALAudioDevice", device)
    assert device.wait(1)[0][0] == "connected"
    client.send({"type": "ping", "n": 3})
    assert client.read() == ({"type": "pong", "n": 3}, b"")


def test_messages_sent_before_the_handler_reach_it_newest_of_each_type(link):
    """The container's service says hello and its need at boot, before NaoqiSim registers the
    device: the handler gets the connection, then what was sent meanwhile, the newest of each
    type (a need replaces the one before), in arrival order."""
    client = Client(link.port)
    client.send({"type": "need", "n": 1})
    client.send({"type": "ping", "n": 2}, b"x")
    client.send({"type": "need", "n": 3})
    time.sleep(0.2)  # all received, nobody serving them yet
    device = Recorder()
    link.register("ALAudioDevice", device)

    calls = device.wait(3)
    assert [c[0] for c in calls] == ["connected", "message", "message"]
    assert [c[2:] for c in calls[1:]] == [
        ({"type": "ping", "n": 2}, b"x"),
        ({"type": "need", "n": 3}, b""),  # the newest need, at its arrival's place
    ]
    assert client.read() == ({"type": "pong", "n": 2}, b"x")  # answered at the replay


def test_close_ends_every_connection(link):
    device = Recorder()
    link.register("ALAudioDevice", device)
    client = Client(link.port)
    device.wait(1)
    link.close()
    assert client.closed_by_host()
    assert [c[0] for c in device.wait(2)] == ["connected", "disconnected"]
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", link.port), timeout=1).recv(1)


def test_closing_a_connection_does_not_wait_for_a_send_blocked_on_a_peer_that_stopped_reading():
    # A paused container: it reads nothing, its buffer fills, `sendall` blocks holding the
    # connection's lock. Closing must not wait for that lock, or `HostLink.close()` hangs. The
    # shutdown ends the blocked send on Linux and macOS; on Windows it does not, and the send
    # ends when the peer goes, as the container does at `compose down`, before the link closes.
    ours, theirs = socket.socketpair()
    conn = Connection(ours, "ALAudioDevice")
    results: list[bool] = []
    blocked = threading.Event()

    def flood():
        while True:
            blocked.set()
            ok = conn.send({"type": "pcm"}, b"\0" * 1_000_000)
            if not ok:
                results.append(ok)
                return

    sender = threading.Thread(target=flood, daemon=True)
    sender.start()
    blocked.wait(2)
    time.sleep(0.3)  # long enough to fill both buffers
    closer = threading.Thread(target=conn.close, daemon=True)
    closer.start()
    closer.join(2)
    assert not closer.is_alive()
    # Another send, behind the blocked one: it gives up at the close instead of waiting for it.
    late = threading.Thread(target=lambda: results.append(conn.send({"type": "pcm"})))
    late.start()
    late.join(2)
    assert not late.is_alive()
    if sys.platform != "win32":
        sender.join(2)
        assert sorted(results) == [False, False]
    theirs.close()
    sender.join(2)
    assert not sender.is_alive()
    assert results == [False, False]
    ours.close()


class StuckSocket:
    """A socket as on Windows: `sendall` blocks until `unblock`, and a shutdown does not end it."""

    def __init__(self):
        self.unblock = threading.Event()
        self.sending = threading.Event()

    def sendall(self, data):
        self.sending.set()
        self.unblock.wait(5)
        raise OSError("the peer is gone")

    def shutdown(self, how):
        pass


def test_a_send_behind_a_blocked_one_gives_up_at_the_close_even_if_the_socket_does_not():
    sock = StuckSocket()
    conn = Connection(sock, "ALAudioDevice")  # type: ignore[arg-type]
    first = threading.Thread(target=conn.send, args=({"type": "pcm"},), daemon=True)
    first.start()
    assert sock.sending.wait(2)
    late: list[bool] = []
    behind = threading.Thread(target=lambda: late.append(conn.send({"type": "pcm"})))
    behind.start()
    time.sleep(0.3)
    assert behind.is_alive()  # waits its turn while the connection is open
    started = time.monotonic()
    conn.close()
    behind.join(2)
    assert late == [False]
    assert time.monotonic() - started < 1  # not held until the peer goes
    sock.unblock.set()
    first.join(2)


def test_one_link_listens_on_several_addresses():
    """specs/host/devices.md, "Where the host listens": the same link on each address, so a
    service's newer connection replaces its older one whichever address each came to."""
    other = other_address()
    if other is None:
        pytest.skip("this machine has no address but 127.0.0.1")
    link = HostLink(free_port(), ("127.0.0.1", other))
    try:
        device = Recorder()
        link.register("ALAudioDevice", device)
        first = Client(link.port)
        ((_, old),) = device.wait(1)
        second = Client(link.port, host=other)
        calls = device.wait(3)
        assert [c[0] for c in calls] == ["connected", "disconnected", "connected"]
        assert calls[1][1] is old and first.closed_by_host()
        second.send({"type": "ping", "n": 1}, b"abc")
        assert second.read() == ({"type": "pong", "n": 1}, b"cba")
    finally:
        link.close()
    for address in ("127.0.0.1", other):
        with socket.socket() as s:
            s.settimeout(0.5)
            assert s.connect_ex((address, link.port)) != 0


def test_a_link_that_cannot_take_every_address_takes_none():
    port = free_port()
    with pytest.raises(OSError):
        HostLink(port, ("127.0.0.1", "192.0.2.1"))  # the second is no address of ours
    with socket.socket() as s:
        s.settimeout(0.5)
        assert s.connect_ex(("127.0.0.1", port)) != 0
