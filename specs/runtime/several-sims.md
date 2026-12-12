---
code:
  - src/naoqi_sim/config.py
  - src/naoqi_sim/stack.py
  - src/naoqi_sim/sim.py
  - src/naoqi_sim/cli.py
  - src/naoqi_sim/docker_images.py
  - src/naoqi_sim/tablet.py
  - src/naoqi_sim/viewer.py
  - docker/compose.yaml
  - docker/compose.tablet.yaml
  - .github/workflows/e2e-windows.yml
tests:
  - tests/test_config.py
  - tests/test_cli.py
  - tests/test_stack.py
  - tests/test_sim.py
  - tests/test_entrypoint.py
  - tests-e2e/test_several_sims_live.py
---

# Several sims at once

**Status:** Implemented

## Purpose

Several simulated robots run on one machine at the same time, each on its own ports, from the same images: two NAOs for an application where robots talk to each other, a NAO and a Pepper side by side, a test run beside a sim a person is using. One field chooses a sim's ports, `naoqi.port`; everything else follows from it. A config that leaves it out runs exactly as before, on 9559.

Until this is built, the ports, the compose project and the container names are fixed, and one naoqi-sim runs per machine ([api.md](api.md), "One naoqi-sim per machine").

## Decided

### One field: `naoqi.port`

`naoqi.port` (default 9559) is the port NAOqi answers on, `tcp://127.0.0.1:<port>`: what `sim.url` gives and what a qi client, Choregraphe included, connects to. It is also the sim's identity on the machine: two sims run together when their `naoqi.port` differ, and the commands that reach a running sim from another terminal name it by that port ("From another terminal").

Every other port of the sim follows it, at the same distance as on the default sim. With `offset = naoqi.port - 9559`:

| Port | Default sim | A sim on `naoqi.port` | Who listens |
| --- | --- | --- | --- |
| NAOqi | 9559 | `naoqi.port` | the NAOqi container, published on `127.0.0.1` |
| Audio output | 9562 | 9562 + offset | the host ([audio-output.md](../host/audio-output.md)) |
| Host link | 9563 | 9563 + offset | the host ([devices.md](../host/devices.md)) |
| Controls | 9564 | 9564 + offset, unless `controls.port` is set | the host ([controls.md](../host/controls.md)) |
| Tablet viewer | 9565 | 9565 + offset, unless `tablet.port` is set | the `tablet` container, published |
| A Pepper's web server | 9566 | 9566 + offset | the 2.5 container's port 80, published |
| Tablet DevTools | 9567 | 9567 + offset | the `tablet` container, published |
| 2.1's behavior port | 15000 | a port Docker picks (open question 1) | the 2.1 container |

- So a second sim is one option: `naoqi-sim run --naoqi 2.8 --port 9659` runs on 9659, with its audio output on 9662, its host link on 9663, its controls on 9664.
- `controls.port` and `tablet.port` stay settable on their own, as today. Left out, or `null`, they follow `naoqi.port`, and stay `null` in the config: `naoqi-sim config` prints `null`, so a file copied from it for a second sim moves them with its `naoqi.port`. `NaoqiSimConfig.ports` is the table, every port resolved (`Ports`).
- The other ports have no field of their own: a port another program holds is answered by another `naoqi.port`.
- **Checks at load** (`ConfigError` on `naoqi.port`): an integer from 1024 to 65527, so that every port that follows it is one; on 2.8, not 9558 nor 9560, which two processes of that NAOqi hold inside the container ([container.md](../container/container.md), "Network layout"). `controls.port` and `tablet.port`, set and their block on, may not be another port of the same sim (NAOqi's, the audio output's, the host link's, the web server's, the DevTools'), nor each other's.
- **Checks at start**: each port the run uses is free, as today ([api.md](api.md), "Lifecycle"). Nothing is recorded of earlier runs: the ports and Docker's projects are what is current. A port taken by another sim's (a project `naoqi-sim[-<port>]` whose block holds it) is a `PortInUseError` naming that sim's port and how far to move; any other names the port and what this sim uses it for.
- Sims should sit at least ten ports apart. Nothing enforces it: two sims whose ports overlap fail the start's free-port check.

### NAOqi listens on `naoqi.port` inside its container too

A sim's NAOqi listens on `naoqi.port` inside the container, and Docker publishes that port under the same number: `127.0.0.1:<port>:<port>`. Publishing the container's 9559 under another host port is not enough.

- **Why.** Each service advertises the addresses NAOqi listens on, `tcp://<container>:<port>` and `tcp://127.0.0.1:<port>`, with the port NAOqi has inside. libqi reuses the connection it opened only for a service that advertises that very address; for any other it opens a new connection to an advertised address ([container.md](../container/container.md), "Network layout").
- **Measured Dec 11, 2026**, libqi 3.1.8 on the host, on each of 2.1 and 2.8: with NAOqi on 9559 inside and published as `127.0.0.1:9560`, the client opens a second connection, to the container's own address on 9559. That works only where the host routes container addresses (OrbStack, Linux's Docker Engine); where the host reaches published ports alone, the client reaches no service, or the services of the sim that does hold 9559. With the same port inside and outside (2.1, 2.5 and 2.8, on 9560, 9600, 9601 and 9602), the client holds one connection, to `127.0.0.1:<port>`, and calls and ALMemory events through a subscriber work.
- **Measured the same day**: a stock 2.8 on 9559 and a 2.5 on 9600 running together, one client connected to both: each answers its own version and robot, and a key written in one's ALMemory is not in the other's.
- The HTTP ports (a Pepper's web server, the tablet's viewer and DevTools) carry no advertised address: the containers keep their inside ports and Docker publishes them under the sim's.

How each version's NAOqi takes the port is the container's ([container.md](../container/container.md), "Network layout" and "Entrypoint"): an argument on 2.1 and 2.5, the gateway's manifest on 2.8, all at start, from the same images.

### What a sim owns

Each sim is its own compose project, `naoqi-sim` on 9559 and `naoqi-sim-<naoqi.port>` otherwise, from the one `docker/compose.yaml`. The project owns:

- **Its containers**, named `<project>-<service>`: `naoqi-sim-naoqi28` as today, `naoqi-sim-9659-naoqi28` for the sim on 9659.
- **Its engines.** Each sim runs its own `tts`, `perception` and `asr` containers. They hold one robot's state (the speech engine streams to one audio output and stops one speech; the recognition engine holds one listening session), and a sim's languages are its own. The cost is memory: each engine loads its models once per sim. Sharing engines between sims is open question 3.
- **Its network**: the services reach each other by name on the project's own network, so `http://tts:8080` is each sim's own engine.
- **Its package store**: the volume is the project's (`naoqi-sim-9659_packages-2.8`), so each sim is its own robot with its own installed packages, and two sims of the same NAOqi version never write the same `pm.db`. A new sim starts with the image's factory packages. `naoqi.packages_volume` gives a sim another volume, used as named ([container.md](../container/container.md), "Package store"); two sims never share one, as two robots never share a `pm.db`. A store belongs to one port: on 2.8, the gateway's port written in it at its first boot is the right one at every later boot.
- **Its host devices**: the audio output, the host link, the audio, video and touch inputs and the controls run in the sim's own `NaoqiSim`, on its ports. The containers get the two addresses they connect out to from their environment (`NAOQI_SIM_SOUNDCARD`, `NAOQI_SIM_HOST_LINK`).
- **Its window and world**: one naoqi-viewer per sim, given that sim's URL. Two robots in one world is another feature (open question 4).

What sims share:

- **The images.** Built and verified once; nothing in an image names a port.
- **The language packs volume**, `naoqi-sim_language-packs` whatever the project: a voice or a model fetched for one sim is there for the others. An engine fetches a pack under a temporary name and renames it when its hash is checked, so two sims fetching the same pack at once leave one good copy.
- **The host's real devices.** Two sims playing on the loudspeakers mix, and two sims on `mic` both hear the microphone. A webcam is opened by one sim; the second fails its start with the webcam's own `DeviceUnavailableError`.

### One tablet at a time

A Pepper's tablet link is the Docker network `198.18.0.0/24`, with the head at `198.18.0.1`, the address applications hard-code ([tablet.md](../services/tablet.md), "The tablet's link"). Docker refuses two networks on one range, so one sim with a tablet runs at a time. A second Pepper runs with its tablet unplugged (`--no-tablet`); started with a tablet, it fails with a `BootError` that says a running sim's tablet holds the link, names that sim's port, and names `--no-tablet`. Two tablets is open question 2.

Only a Pepper with its tablet joins the link: its head is on it through `docker/compose.tablet.yaml`, which `NaoqiSim` adds to the compose files when `tablet.enabled`. A Pepper with its tablet unplugged, and a NAO, take none of its addresses, so they run beside the sim that has the tablet, before or after it starts. Found by the live tier (Dec 11, 2026): with the head always on the link, an unplugged second Pepper kept the first from booting its tablet.

### From another terminal

The commands and functions that reach a running sim without its `NaoqiSim` object name it by its NAOqi port ([api.md](api.md), "Without a `NaoqiSim` object"; [cli.md](cli.md)).

- **`list_sims() -> list[int]`**: the NAOqi ports of the sims found on the machine, running or left behind, from the compose projects named `naoqi-sim` and `naoqi-sim-<port>`, in increasing order.
- **`read_status(port=9559)`**: one sim's `StackStatus`, as today for the default sim.
- **`cleanup(port=None)`**: removes what dead sims left behind. A sim is alive when its audio output's port is taken. With a port, that sim's leftovers, or a `NaoqiSimError` when it is alive, as today. Without, those of every sim that is not alive, leaving the live ones alone (logged); when sims are found and every one is alive, nothing is left behind and it is the `NaoqiSimError` of old, naming them.
- **`naoqi-sim status [--port P]`**: without a port, every sim found, one after the other, each headed by its URL; exit code 0 when at least one sim is found and every one found is ready. With a port, that sim alone.
- **`naoqi-sim logs [--port P]`**: one sim's logs. Without a port, the only sim found; with several found, it exits 2 naming their ports.
- **`naoqi-sim cleanup [--port P]`**: `cleanup(port)`, printing what it removed per sim.
- **`naoqi-sim run --port P`** and **`naoqi-sim config --port P`**: the robot option that sets `naoqi.port`.

### In one process

Two `NaoqiSim` objects with different `naoqi.port` run in one Python process when both are headless: nothing of a sim is process-global. The live tier does this. Two sim windows in one process is not supported: each window needs a process a person launched ([cli.md](cli.md), "Foreground runs"), so two robots with windows are two `naoqi-sim run`.

### Any Docker, not one

The rule "same port inside and outside" is what makes a sim independent of how the host reaches containers, and a live test holds it on every Docker the tier runs on, including those that route container addresses:

- For a sim started on a port other than 9559, every service in NAOqi's own process (the service directory's, our modules' included; on 2.8 the gateway's, which relays them) advertises `tcp://127.0.0.1:<naoqi.port>` among its endpoints, and no service advertises `tcp://127.0.0.1:9559`. A service that does not is one a published-ports-only host cannot reach. A service a robot package registers from its own process listens on a port of its own on every sim, the default one included ([container.md](../container/container.md), open question 3).
- The live test runs a second sim of the tier's version beside the tier's own on 9559 (`tests-e2e/test_several_sims_live.py`): the two answer as two robots (their versions, their ALMemory, their speech in their own audio output), robot software inside the second finds its NAOqi on `127.0.0.1:9559`, stopping it leaves the first ready, and a second Pepper with a tablet is refused.
- The Windows live workflow, whose client reaches published ports only ([ci.md](../testing/ci.md)), runs the same test; its firewall rule lets the containers reach the second sim's host ports.

#### Our qi services on 2.5: on NAOqi's own session

On 2.5, three of our modules are qi services, not `ALModule`s (`ALSystem`, `_UserIdentification`, `_ALBrightnessStatistics`). Registered from a `qi.Session` of their own, each listened on a random port and advertised only that (`tcp://<container>:<random>`, `tcp://127.0.0.1:<random>`), on the default sim as on any other: a host that reaches published ports alone (Windows' WSL, Docker Desktop) could not reach them, whatever the sim's port (measured Dec 11, 2026, found by this spec's live test on Windows). They register on NAOqi's own session instead, the one the Python bridge in `naoqi-service` holds (`inaoqi._getDefaultSession()`, `naoqi_session()` in their cores), so they advertise NAOqi's port as every built-in does (measured Dec 11, 2026: `ALSystem` on a sim on 9759 advertises `tcp://127.0.0.1:9759`, its typed `systemInfo` and `diskFree` answer). What they call goes through NAOqi's in-process `ALProxy` on 2.5, as our `ALModule`s' calls do: through NAOqi's own session, `ALVideoDevice.getImageRemote`'s binary image fails its conversion to Python ("Type mismatch", measured Dec 12, 2026), which left the brightness statistics without a picture. On 2.8 they keep a session of their own, as all our qi services there: the gateway relays every service through its port.

### Load

Each NAOqi container is an amd64 process, emulated on Apple silicon, and a boot is the heavy moment. Two sims boot one after the other without trouble; started together on a loaded machine, a boot may miss its readiness checks. `ready_timeout_s` is per sim.

## Open questions

1. **2.1's behavior port.** Choregraphe 2.1 pushes the behavior it plays to `naoqi-bin`'s port 15000, not over qi ([container.md](../container/container.md), "Network layout"). Whether `naoqi-bin` can move it and Choregraphe follows is not measured. Until it is, only the default sim publishes it as 15000; another 2.1 sim publishes it on a port Docker picks, so two never collide. Such a sim answers every qi call, and Choregraphe's Play fails on it.
2. **Two tablets.** Needs the tablet to reach its head at `198.18.0.1` without a network of that range per sim: a mapping in the tablet container, which [tablet.md](../services/tablet.md) chose not to build for a range collision. Deferred until two Peppers with tablets are needed.
3. **Shared engines.** One `tts`, `perception` and `asr` for every sim would save the models' memory. It takes a listening session per robot in the recognition engine and a destination per request in the speech engine. Deferred: the first need is two robots, where the cost is small.
4. **Two robots in one world.** Each sim has its own world; a scene where one robot sees the other is naoqi-viewer's to offer first.
5. **Verification on a free port.** `fetch_and_build_images` still verifies on 9559 and needs it free ([api.md](api.md), "Images"), so images are not rebuilt while the default sim runs. Verifying in a project of its own, on a port the system gives, would lift that; it changes which package store the verification fills.
