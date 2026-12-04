# The tablet, the head's side: the robot's web server and ALTabletService

**Status:** In progress

Implements steps 1 and 2 of `specs/services/tablet.md`:
- "The robot's web server, in the 2.5 image";
- "`ALTabletService` and `_NaoqiSimTablet`, added on 2.5";
- the `ALTabletService` side of "The tablet's link".

What it delivers:
- The 2.5 image serves `/apps/<package>/` and the robot's QiMessaging bridge on 9566.
- `ALTabletService` is a C++ front over a Python core, with the tablet app's whole API. It waits on the link port for a tablet.

It deliberately leaves out:
- The tablet itself (the `tablet` container, its network and the viewer).
- The `tablet` config block, `sim.tablet`, `_ALAutonomousTablet` and the robot's Life configuration. These belong to the next plan.

Until then the service loads only when the image is started with `NAOQI_SIM_TABLET=1`, which `NaoqiSim` does not set yet. So a 2.5 sim behaves as today. The web server is on from this plan, as the spec has it with or without a tablet.

## Scope

**Image data, from the robot image:**
- `src/naoqi_sim/suite.py`: fetches four kinds of robot-image files into `image-data/2.5/`, each pinned by SHA-256 like the 2.8 Life configuration:
  - `qimessaging-json`;
  - the JavaScript libraries (`/opt/aldebaran/var/www/libs/`);
  - the robot's `autonomy.cfg`, fetched now and used by the next plan;
  - the robot's nginx configuration, as a reference only.
- `tests/test_suite.py`: the new files fetched, verified and not fetched twice.

**The 2.5 image:**
- `docker/naoqi/Dockerfile.naoqi-2.5`:
  - nginx (Ubuntu 14.04's), with `cap_net_bind_service` so `nao` binds port 80;
  - `qimessaging-json` and its three dependencies at the robot's versions (tornado 3.1.1, TornadIO2 0.0.3, simplejson 3.3.0), hash-pinned;
  - the libraries under `/opt/naoqi/var/www/libs/`;
  - our nginx configuration.
- `docker/naoqi/web/nginx-2.5.conf` (new): the robot's locations (`/apps/<id>/x` → the package's `html/x`, the libraries, the socket.io proxy to 8002), without the login.
- `docker/naoqi/entrypoint-2.5.sh`:
  - starts nginx and the bridge once NAOqi is ready, and checks both answer;
  - with `NAOQI_SIM_TABLET=1`: adds `naoqi_sim_tablet_almodule` to the modules and `naoqi_sim_tablet_front` to the autoload copy, and adds `ALTabletService` and `_NaoqiSimTablet` to the `ADDED` check.
- `docker/compose.yaml`: `naoqi25` publishes `127.0.0.1:9566:80`.
- `src/naoqi_sim/stack.py`: 9566 among the ports checked free on a 2.5 start.

**The service** (`docker/naoqi/services/tablet/`, all new):
- `naoqi_sim_tablet_api.txt`: the tablet app 3.3.24's members and signatures, one per line. This is the contract the front declares and the core is tested against.
- `naoqi_sim_tablet_front.cpp`: the `ALTabletService` C++ `ALModule`.
  - It reads the table at construction.
  - It declares each method and signal with `getBuilder().xAdvertiseMethod` and `xAdvertiseSignal`.
  - It passes each call to the core as `call(name, args)` and converts the answer to the declared type.
  - A hidden `_naoqiSimFire(name, args)` fires a signal on `asObject()`.
- `naoqi_sim_tablet_core.py`: the tablet's state, every member's answer, and the link server for the tablet.
  - The link server uses the host link's framing, as a server on `0.0.0.0:9568`, and sends the whole state on each connection; the newest connection wins.
  - It turns the tablet's reports into signals and ALMemory events.
  - It writes `NaoqiSim/Tablet`.
- `naoqi_sim_tablet_almodule.py`: the hidden `_NaoqiSimTablet` shell (`call`, plus the front's handle for firing).
- `tests/test_tablet_core.py`:
  - every table member answered by the core with a value of its declared type;
  - the state after each call, and the messages the fake tablet receives;
  - the tablet's reports becoming the right signals and events;
  - a reconnect resending the state, and the newest connection winning;
  - no tablet connected;
  - the framing against `host_link.py`'s.
- `tests/test_entrypoint.py`: the gated module and autoload entries; nginx and the bridge started on 2.5.

**Specs and indexes:**
- `specs/services/tablet.md`: its frontmatter `code:` and `tests:`.
- `specs/container/container.md`: the web server, the robot files and the 2.5 compose port.
- `specs/runtime/api.md`: 9566.
- `specs/_versions.md` and `docs/reference/versions-and-robots.md`: the web server on 2.5.

## Steps

1. **The API table.** Build `naoqi_sim_tablet_api.txt` from the tablet app's declared signatures, keeping the service's members only. Leave out the classes' names, the session's own `onServiceAdded`, and `onRebootRequested` and `onShutdownRequested` until open question 2 says whether the service has them. Cross-check it against the spec's lists.
2. **The core and its fast tests**, before any image work. The core is Python 2.7 kept importable under Python 3, like the other cores. Its tests drive it as the front and a fake tablet would.
3. **The front.** Compile it in the 2.5 image's `native` stage, with no Dockerfile change, since every `services/*/*.cpp` is built. Check its members with `qicli info --hidden ALTabletService` from inside a container started with `NAOQI_SIM_TABLET=1`, and from the host over 9559 with a signal connected. This needs the machine's Docker: ask the other sessions first.
4. **The robot files** in `suite.py`, with their hashes taken from the pinned image's root filesystem.
5. **The web server** in the image and the entrypoint. Then check by hand: a test package's `html/index.html` opened at `http://127.0.0.1:9566/apps/<package>/` from a desktop browser, whose `QiSession` calls `ALTextToSpeech.say`.
6. **The specs, docs and matrix**, in the same change as each piece.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- The 2.5 image rebuilt (`naoqi-sim fetch-and-build-images --naoqi 2.5`), boot verified.
- By hand on a 2.5 sim:
  - the web server's page and its `QiSession`;
  - with `NAOQI_SIM_TABLET=1`, `ALTabletService` listed with the table's members and signatures;
  - a host script connecting `onJSEvent` and receiving it when a fake tablet on the link reports an event.
- `NAOQI_SIM_E2E_VERSION=2.5 uv run pytest tests-e2e/test_absent_live.py tests-e2e/test_status_live.py`, unchanged since the service is off by default.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
