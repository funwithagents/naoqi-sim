"""Ports for the tests that name one before something binds it (naoqi-sim's fixed ports, moved).

Binding port 0, reading it and closing the socket leaves a gap before the real bind, in which the
OS may hand that port to any client connection, another worker's included (macOS picks ephemeral
ports at random). These ports come from below every OS's ephemeral range (Linux 32768 and up,
macOS and Windows 49152 and up), where no client connection lands, in a block of 500 per xdist
worker, so two workers never take the same one.
"""

import itertools
import os
import socket

_WORKER = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw") or 0)
_PORTS = itertools.count(20000 + 500 * _WORKER)


def free_port() -> int:
    """A port nothing listens on, this worker's alone (a port something else holds is skipped)."""
    for port in _PORTS:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise AssertionError("unreachable: the count is endless")


def free_block(size: int = 9) -> int:
    """The first of `size` consecutive ports nothing listens on, this worker's alone: a sim's
    NAOqi port, the sim's other ports following it (specs/runtime/several-sims.md)."""
    while True:
        first = free_port()
        rest = [free_port() for _ in range(size - 1)]
        if rest == list(range(first + 1, first + size)):
            return first


def other_address() -> str | None:
    """An IPv4 address of this machine other than 127.0.0.1, for the tests of what listens
    where: 127.0.0.2 where the whole of 127/8 is the machine's (Linux, Windows), else the
    address its traffic leaves from (macOS on a network); None on a machine with neither."""
    candidates = ["127.0.0.2"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # no packet is sent: the route's own address
            candidates.append(s.getsockname()[0])
        except OSError:
            pass
    for address in candidates:
        with socket.socket() as s:
            try:
                s.bind((address, 0))
            except OSError:
                continue
            return address
    return None
