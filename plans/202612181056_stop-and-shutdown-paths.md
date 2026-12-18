# Stop and shutdown paths

**Status:** Done

Implements the stop behaviour of [api.md](../specs/runtime/api.md) ("A cancelled `start()`", `stop()`, "A Docker that does not answer"), [devices.md](../specs/host/devices.md) ("The host link": closing never waits for a send), [touch-input.md](../specs/host/touch-input.md) (a best-effort stop), [container.md](../specs/container/container.md) (the entrypoint's step 5) and [tablet.md](../specs/services/tablet.md) ("It stops when asked"). Five places where stopping the sim could hang, leave containers behind, raise, or kill NAOqi mid-shutdown. It changes no timeout and no grace period: NAOqi 2.8 measured about 2 s from the signal to its last process, well within compose's 10 s.

## Scope

- `src/naoqi_sim/sim.py`: `_to_its_end`, a thread awaited to its end through any number of cancels; used by each step of `start()`, its teardown, and `stop()`'s
- `src/naoqi_sim/docker_images.py`: `run` turns `subprocess.TimeoutExpired` into `DockerUnavailableError`; `docker info` limited to `INFO_TIMEOUT_S` (30 s)
- `src/naoqi_sim/host_link.py`: `Connection.close` shuts the socket without taking the send lock
- `src/naoqi_sim/touch_input.py`: `stop()` best effort (writes and session close); `release` writes 0.0 before forgetting the holder
- `docker/naoqi/entrypoint-lib.sh`: `mark_ready` waits on NAOqi until it has ended, waits for the helpers, logs and exits with NAOqi's status
- `docker/tablet/naoqi_sim_tablet.py`: SIGTERM and SIGINT handlers ending the driver's wait, so its `finally` runs
- `tests/fake_docker.py`: `hang_s`, a Docker that hangs
- `tests/test_sim.py`, `tests/test_cli.py`, `tests/test_host_link.py`, `tests/test_touch_input.py`, `tests/test_entrypoint.py`: one test per fix (below)
- The specs named above

## Steps

1. `sim.py`: `_to_its_end(fn, *args, on_cancel)` runs `fn` with `asyncio.to_thread` and loops on `asyncio.wait` while it runs, swallowing each `CancelledError` (calling `on_cancel` at the first), then raises the first cancel once `fn` has returned. `_step` passes `abort.set` as `on_cancel`; the teardown after a failed or cancelled start and `stop()` use it too.
2. `docker_images.run`: catch `TimeoutExpired`, raise `DockerUnavailableError` naming the command (`docker info`, `docker compose`) and its limit, saying to restart Docker. `require_docker` passes `INFO_TIMEOUT_S`.
3. `host_link.Connection.close`: set `closed` and shut the socket down without the lock; a send blocked in `sendall` gets `OSError` and returns False (on Linux and macOS at the shutdown; on Windows only once the peer is gone, which `compose down` sees to before the link closes: measured on CI's Windows runner). A send waiting for the lock behind the blocked one checks `closed` every `CLOSED_POLL_S` (0.1 s) and gives up at the close, so it is not held until the peer goes.
4. `touch_input`: in `stop()`, each release write and `session.close()` in their own `try`, logged at debug level. In `release`, write 0.0 when the holder is the last one, then discard it.
5. `entrypoint-lib.sh` `mark_ready`: `while :; do wait "$NAOQI_PID"; status=$?; kill -0 "$NAOQI_PID" || break; done` (a zombie still answers `kill -0`, so the next `wait` reaps it), then `crash_trace`, TERM and `wait` the helpers, `log "NAOqi ended (status $status)"`, `exit "$status"`.
6. The tablet's `main`: `loop.add_signal_handler` for SIGTERM and SIGINT setting an event the driver awaits in place of its never-set one.

## Verification

- Each new test fails without its fix and passes with it:
  - `test_a_start_cancelled_again_and_again_still_waits_for_the_step_in_flight`: before, four containers were left once `down` had raced `up`;
  - `test_a_docker_that_hangs_is_an_error_not_a_traceback` (`status`, `cleanup`, `logs`);
  - `test_closing_a_connection_does_not_wait_for_a_send_blocked_on_a_peer_that_stopped_reading`, `test_a_send_behind_a_blocked_one_gives_up_at_the_close_even_if_the_socket_does_not` (a socket that behaves as Windows', on every system);
  - `test_stop_after_naoqi_died_still_closes_the_session`, `test_a_release_that_failed_leaves_the_sensor_pressed`;
  - `test_a_stop_waits_for_naoqis_shutdown_and_exits_with_its_status` (2.1, 2.5, 2.8): the fake `naoqi-bin` takes 1 s to shut down; before, the entrypoint exited 1 at once.
- The tablet's handler is the container's (`main` is not in the fast tier); the live tier stops a Pepper's sim on every run.
- Measured on the 2.8 sim (Dec 18, 2026): SIGTERM to `naoqi-bin` to the container's end, about 2 s.
- `uv run ruff check .`, `uv run ruff format --check src tests tests-e2e`, `uv run pyright`, `uv run pytest`.
