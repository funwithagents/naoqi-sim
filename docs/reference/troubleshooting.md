# Troubleshooting

## Ports

naoqi-sim listens on `127.0.0.1` only, so nothing of the robot (its microphone least of all) is offered to your network; with Docker Engine on Linux, the loudspeakers' and the microphones' ports also listen on Docker's own bridge address (`172.17.0.1`), where the containers reach your machine. A robot's ports all follow its NAOqi port, `naoqi.port` (`--port`), so robots on different NAOqi ports run together ([configuration.md](configuration.md#several-robots-at-once)). The default robot's:

| Port | What | When |
|---|---|---|
| 9559 | NAOqi: what every qi client connects to | Always |
| 9562 | The robot's loudspeakers: the containers send the audio to play | Always |
| 9563 | The robot's microphones: the container fetches what they hear | With a microphone (`--mic`) or the fake audio source |
| 9564 | The controls page | With `--controls`; the port is a config field |
| 9565, 9566, 9567 | A Pepper's tablet viewer, web server and the tablet's DevTools | On NAOqi 2.5 |

`127.0.0.1:9559 (NAOqi) is taken` at the start means another program holds it: a naoqi-sim on that port, one that died without stopping, a real NAOqi or Choregraphe's own virtual robot. When it is a naoqi-sim, the message names its port. `naoqi-sim status` shows every robot that runs, `naoqi-sim cleanup` removes those that died, and `--port` runs this one on other ports.

**The robot boots but stays silent, and hears nothing**, with a Docker set up by hand (a `host-gateway-ip` in the daemon's configuration, Docker Engine inside WSL 2 with naoqi-sim on Windows, a remote Docker): the containers reach your machine at an address naoqi-sim does not listen on. Name it: `NAOQI_SIM_HOST_LISTEN=<address>` (several separated by commas; `0.0.0.0` listens on every interface, which offers the microphone to your network).

`the sim on port 9559's tablet holds it` means a Pepper with its tablet already runs: one robot at a time has a tablet. Run the second with `--no-tablet`.

## Files on disk

| What | Where |
|---|---|
| The downloads (suites, robot images, SDKs) and the list of verified images | `~/Library/Application Support/naoqi-sim/image-data` on macOS, `~/.local/share/naoqi-sim/image-data` on Linux, `%LOCALAPPDATA%\naoqi-sim\image-data` on Windows; `docker/image-data/` in a checkout of the repository |
| The Docker images | Docker's own storage: `docker images "naoqi-sim/*"` |
| The packages you installed on the robot | Docker volumes `naoqi-sim_packages-2.1`, `naoqi-sim_packages-2.5` and `naoqi-sim_packages-2.8`, one per NAOqi version |
| The voices and recognition models of the languages you added | Docker volume `naoqi-sim_language-packs` |
| Aldebaran's NAO and Pepper meshes | naoqi-viewer's own user data folder, shared by every project on the machine: `~/Library/Application Support/naoqi-viewer/meshes` on macOS, `~/.local/share/naoqi-viewer/meshes` on Linux, under `%LOCALAPPDATA%` on Windows; `naoqi-sim fetch-meshes --remove` deletes them |

- `NAOQI_SIM_IMAGE_DATA=<folder>` points naoqi-sim at another download folder, so a checkout and an installed naoqi-sim can share one copy.
- To reset the robot's installed packages: `docker volume rm naoqi-sim_packages-2.8` (or `-2.1`, `-2.5`) while nothing runs.
- To drop a NAOqi version you no longer run: `docker rmi naoqi-sim/naoqi:2.1.4.13` (or `:2.5.10.7`, `:2.8.7.4`), then delete its folder (`2.1`, `2.5` or `2.8`) in the download folder.
- To free everything: remove the volumes, the images and the download folder.

## Common errors

| Message says | What to do |
|---|---|
| Docker is not available | Start Docker Desktop, OrbStack or the Docker daemon; `docker info` must answer |
| The images are missing, or were built by another naoqi-sim | `naoqi-sim fetch-and-build-images --naoqi <version>`, as the message says |
| This config needs the viewer | Install naoqi-sim with the `viewer` extra (`naoqi-sim[viewer]`), or drop `--viewer` |
| A webcam source needs OpenCV | Install naoqi-sim with the `webcam` extra (`naoqi-sim[webcam]`), or drop `--webcam` |
| The webcam or the microphone cannot be opened | On macOS, allow your terminal in *System Settings > Privacy & Security > Camera* (or *Microphone*), then restart the terminal |
| A port is in use | See "Ports" above |
| A Pepper's tablet needs the network 198.18.0.0/24 | Another Docker network uses the addresses of a Pepper's link to its tablet. Find it with `docker network ls` and `docker network inspect <name>`, and remove it if you can; or run without the tablet (`--no-tablet`) |
| The boot failed, with the end of a log | `naoqi-sim logs` has the whole log. A boot on a heavily loaded machine can miss its checks: run it again with less running |
| `which NAOqi?` | Name the version: `--naoqi 2.1`, `--naoqi 2.5` or `--naoqi 2.8` |
| A message with `not on NAOqi 2.5 yet` | The Pepper on 2.5 does not have that yet (the gesture that stops an activity): stop the activity another way, as the message says. [versions-and-robots.md](versions-and-robots.md) lists what each version has |
| A config key, then a reason (`robot.version: ...`) | The option or the config field named is wrong: [configuration.md](configuration.md) |

## Things that surprise

- **The first start with a new language is slow**: its voice and its recognition model are downloaded (tens of seconds; Swedish's model is 290 MB), once.
- **Closing the window does not stop the robot.** Ctrl-C in the terminal does.
- **The robot hears itself**, as a NAO does: with `--mic` and loudspeakers, what it says comes back through your microphone too. Use a headset if the dialog reacts to its own voice.
- **The dialog does not answer what you said.** The speech recognition logs what it heard, as a NAO's does: `naoqi-sim logs -f | grep alspeechrecognition`. Each sentence gives one line:
  - `result: "hello robot", confidence 0.4200, grammar BNFwelcomeEnglish, under ALDialog's threshold 0.50: not understood`: it heard one of the dialog's phrases, but too unsure for the dialog. Say it again more clearly, or closer to the microphone.
  - `no result: heard "hello robots", not one of the 1204 phrases`: what you said is not in any active topic (or was misheard as something that isn't).
  - No line at all: it was not listening. Look for `listening ON` / `listening OFF` and the reason (`paused`, `no subscriber`).

Something else: [open an issue](https://github.com/funwithagents/naoqi-sim/issues) with the command you ran, the message, and the output of `naoqi-sim status` and `naoqi-sim logs --tail 200`.
