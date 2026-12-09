# A Pepper's tablet: who reaches its viewer

**Status:** In progress

Implements [tablet.md](../specs/services/tablet.md) ("The viewer", "The tablet's link", "On the host") and [controls.md](../specs/host/controls.md) ("The page"): the tablet's viewer and API guarded as the controls are, shared on the network when the config asks (`tablet.share`, a token per run), the controls page linking to the viewer, and a clear error when another Docker network takes the tablet's addresses. Open questions 8 and 9 of tablet.md are settled by it. The tablet in the sim window (open question 5), its video's sound and its unplugging are later plans.

## Scope

- `docker/tablet/naoqi_sim_tablet.py` — `Access`, the viewer's and the API's guard (Host, Origin, JSON; a token when shared), as an aiohttp middleware; the page's cookie
- `docker/compose.yaml` — the tablet's published address (`NAOQI_SIM_TABLET_BIND`), its port and token in its environment
- `src/naoqi_sim/config.py` — `tablet.share`
- `src/naoqi_sim/stack.py` — `compose_env` and `up` with the run's token; the "Pool overlaps" error said in a Pepper's words
- `src/naoqi_sim/tablet.py` — `TabletClient(token=)`: its requests carry it, `url` and `network_url(address)` with it; `network_address()`
- `src/naoqi_sim/sim.py` — the token drawn per `NaoqiSim`, `tablet_network_url`, the controls given the viewer's address
- `src/naoqi_sim/controls.py`, `src/naoqi_sim/controls.html` — the state's `tablet.url`, the title line's link
- `src/naoqi_sim/cli.py` — the shared address printed
- `tests/test_tablet_driver.py`, `tests/test_tablet.py`, `tests/test_stack.py`, `tests/test_sim.py`, `tests/test_controls.py`, `tests/fake_docker.py` — the tests below
- `specs/services/tablet.md`, `specs/host/controls.md`, `specs/runtime/config.md`, `specs/runtime/api.md`, `docs/reference/configuration.md`, `docs/reference/troubleshooting.md`

## Steps

1. The guard in the driver, a pure class the fast tier tests: local only (Host one of `127.0.0.1`/`localhost` with the public or the container's own port; a POST or the WebSocket from no page or the viewer's own; a POST in JSON), or shared (the token from the query, the cookie or `X-Naoqi-Sim-Token`, any Host, the same Origin and JSON rules). The container's own requests (peer `127.0.0.1`) pass.
2. Compose and the config: `tablet.share`, the viewer published on `0.0.0.0` with it, the token in the tablet's environment; DevTools stays on `127.0.0.1`.
3. The host: the token drawn per run, `sim.tablet` sending it, `tablet_url` and `tablet_network_url` carrying it, logged and printed.
4. The controls: the viewer's address in their state, a link on the page's title line.
5. The tablet network's overlap: `stack.up` turns Docker's "Pool overlaps" into a `BootError` naming the addresses, `docker network ls` and `--no-tablet`.
6. Specs and docs.

## Verification

- Fast tier: the guard's cases (a site's own name, another site's Origin, a form's `text/plain`, the container's own requests, the token from each place, a guess refused), the client's token and addresses, the compose environment with and without `share`, a new token each run, the controls' link, the overlap error.
- By hand on the 2.5 sim, the tablet image rebuilt: the viewer and `sim.tablet` work from `127.0.0.1`; a request with another Host is refused; with `share`, the viewer opens from another address with the token and not without it; Playwright still connects over `cdp_url`.
- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
