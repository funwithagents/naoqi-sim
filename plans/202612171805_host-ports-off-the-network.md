# The audio output and the host link off the network

**Status:** Done

Implements [devices.md](../specs/host/devices.md) ("Where the host listens") and the sentence of [audio-output.md](../specs/host/audio-output.md) ("Run by `NaoqiSim`") that points to it: the two host ports the containers connect out to listen on `127.0.0.1` and on the address the machine's containers reach it at, in place of every interface, where anyone on the network could fetch the microphone or play on the loudspeakers. It leaves out any authentication of the peer, and turning a port taken on the bridge's address alone into a `PortInUseError`.

## Scope

- `src/naoqi_sim/stack.py` — `host_addresses()`: loopback, Docker's default bridge when it is the machine's, or `NAOQI_SIM_HOST_LISTEN`
- `src/naoqi_sim/host_link.py` — `HostLink(port, hosts)`: one link on several addresses, loopback by default
- `src/naoqi_sim/sim.py` — the audio output's server on each address, the host link given them, the log line
- `tests/fake_docker.py`, `tests/ports.py` — `network inspect bridge`; a second address of the machine for the tests
- `tests/test_stack.py`, `tests/test_host_link.py`, `tests/test_sim.py`, `tests/test_audio_device_core.py` — the tests below
- `.github/workflows/e2e-windows.yml` — `NAOQI_SIM_HOST_LISTEN` at WSL's gateway
- `specs/host/devices.md`, `specs/host/audio-output.md`, `specs/runtime/api.md`, `specs/testing/ci.md`, `specs/container/container.md`, `docs/reference/troubleshooting.md` — the design and the user's view of it

## Steps

1. `stack.host_addresses()`: `127.0.0.1`; without `NAOQI_SIM_HOST_LISTEN`, the IPv4 gateways of `docker network inspect bridge` a socket binds to; with it, its addresses, each refused unless an IPv4 address of the machine; `0.0.0.0` alone when named.
2. `HostLink` takes its addresses and opens one server per address over the same state; a failed bind closes those already open.
3. `NaoqiSim` step 2 asks once, logs the addresses beside loopback, starts one audio output server per address and stops them all in its undo.
4. The Windows live workflow names WSL's gateway; the specs and the troubleshooting page say where naoqi-sim listens.

## Verification

- Fast tier: the addresses chosen for a bridge elsewhere, a bridge of the machine's and the variable (`tests/test_stack.py`); one link on two addresses (`tests/test_host_link.py`); a started sim not reached on the machine's outward address, and reached on the bridge's with one audio output behind both (`tests/test_sim.py`).
- Measured on OrbStack: a container reaches a listener bound to `127.0.0.1` alone through `host.docker.internal`.
- Live tier on macOS (2.8: speech and the audio input); CI's `e2e-sim` covers Docker Engine on Linux. The Windows workflow, started by hand, is not run by this change.
- Lint, type check and the fast tier pass.
