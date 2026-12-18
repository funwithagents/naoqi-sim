# The `naoqi-sim` command

| Command | Does |
|---|---|
| [`naoqi-sim fetch-and-build-images`](#fetch-and-build-images) | Downloads Aldebaran's software for the NAOqi versions you name, builds the images and verifies them. Once per machine |
| [`naoqi-sim fetch-meshes`](#fetch-meshes) | Installs Aldebaran's robot meshes for the window, after a license prompt. Optional |
| [`naoqi-sim run`](#run) | Runs a simulated NAO or Pepper in the foreground, until Ctrl-C |
| [`naoqi-sim config`](#config) | Prints the config of a robot, to start a config file of your own |
| [`naoqi-sim status`](#status-logs-cleanup) | The containers and the robot's state |
| [`naoqi-sim logs`](#status-logs-cleanup) | The containers' logs |
| [`naoqi-sim cleanup`](#status-logs-cleanup) | Removes what a run that died without stopping left behind |

`naoqi-sim --verbose <command>` adds debug logging, including the container's whole log during a start.

## `fetch-and-build-images`

```
naoqi-sim fetch-and-build-images --naoqi VERSION [VERSION ...] [--image-data DIR]
```

Fetches what each NAOqi version's image is built from (Aldebaran's desktop NAOqi, the robot's animations package extracted from the public robot image, the C++ SDK; all from Aldebaran's public repositories, each checked against a pinned hash), builds the NAOqi image and the three engines' images (speech, face detection, speech recognition), then boots each version once to verify it.

- **`--naoqi` is required**, with one version or several (`--naoqi 2.1 2.5 2.8`). Nothing of a version you do not name is downloaded, built or stored: about 7 GB for 2.1, 7 GB for 2.5 and 11 GB for 2.8, of which 1.5 GB (the engines) is shared.
- It keeps what is already downloaded and rebuilds only what changed.
- Run it again after upgrading naoqi-sim: `run` refuses images built by another version and says so.
- `--image-data DIR` keeps the downloads in `DIR` instead of the default folder ([troubleshooting.md](troubleshooting.md#files-on-disk)). The list of verified images stays in the default folder, where `run` reads it, so `run` needs no option.

## `fetch-meshes`

```
naoqi-sim fetch-meshes [--robot nao|pepper] [--force] [--remove] [--archive PATH]
```

Installs Aldebaran's meshes of each robot the window draws, so it shows the real robot instead of placeholder shapes: a NAO's and a Pepper's. The meshes are under CC BY-NC-ND 4.0 (non-commercial): the command explains what it installs, then shows the license, and installs nothing until you have typed `yes` to both. They are installed once for every project on the machine. It needs the `viewer` extra, and is the same as naoqi-viewer's own `fetch-meshes`.

- `--robot nao` or `--robot pepper` installs that robot's meshes only; without it, every robot's.
- `--archive PATH` installs from a local copy of one robot's archive instead of downloading it, so it needs `--robot`.
- `--remove` deletes the installed meshes; `--force` installs them again.

## `run`

```
naoqi-sim run --naoqi VERSION [--robot TYPE] [--robot-version VERSION] [--robot-name NAME]
              [--port PORT] [--packages-volume VOLUME] [--viewer] [--webcam] [--mic] [--controls]
              [--tablet | --no-tablet]
naoqi-sim run --config FILE
```

Starts the robot, prints `ready at tcp://127.0.0.1:9559` once any qi client can connect, and stays in the foreground. Ctrl-C stops the robot and removes its containers.

| Option | What it does | Needs |
|---|---|---|
| `--naoqi VERSION` | The NAOqi version: `2.1`, `2.5` or `2.8`. Required | |
| `--robot TYPE` | The robot: `nao` or `pepper`. Left out, the NAOqi version's robot | |
| `--robot-version VERSION` | The robot's version: a NAO's `v4`, `v5` or `v6`, a Pepper's `1.8`. Left out, `v5` on NAOqi 2.1, `1.8` on 2.5 and `v6` on 2.8 | |
| `--robot-name NAME` | The robot's name, which it answers to in its dialog. Left out, `nao` | |
| `--port PORT` | The port NAOqi answers on; the robot's other ports follow it. Left out, `9559`. A second robot beside a running one is this option: `--port 9659` ([several robots at once](configuration.md#several-robots-at-once)) | |
| `--packages-volume VOLUME` | Keeps the robot's installed packages in that Docker volume, apart from its usual one; a new volume starts with the robot's own packages only. Left out, the usual one ([`packages_volume`](configuration.md#naoqi-which-naoqi)) | |
| `--viewer` | Opens the 3D window, with the two camera images and the people the robot perceives, and feeds both of the robot's cameras what they see in the scene | The `viewer` extra |
| `--webcam` | Feeds the robot's top camera your default webcam. With `--viewer` the bottom camera still sees the scene; without, it is not fed | The `webcam` extra |
| `--mic` | Lets the robot hear your default microphone | |
| `--controls` | Serves the controls page and opens it in your browser | |
| `--tablet` | Opens a Pepper's tablet in your browser. The tablet runs either way; the address is printed | A Pepper (`--naoqi 2.5`) |
| `--no-tablet` | A Pepper with its tablet unplugged: no tablet, no `ALTabletService` | A Pepper |
| `--config FILE` | Runs the robot a JSON config file describes, instead of every option above | |

- **`--naoqi` is required**: there is no default NAOqi version.
- **With `--naoqi` alone** the robot runs with no window, no camera, no microphone and no controls page, speaking on your loudspeaker. It needs no extra.
- **Which robots each NAOqi runs**: 2.1 a NAO V5 (the default) or V4; 2.5 a Pepper; 2.8 a NAO V6. Another pair is refused: `robot.version: NAOqi 2.8 does not run a nao v5; it runs: nao v6`.
- **A Pepper on NAOqi 2.5 takes every option**: `naoqi-sim run --naoqi 2.5 --viewer --mic --controls` shows it in the window. With `--mic` it recognises speech, and its dialog hears you. With `--webcam`, or the scene's faces, it detects the faces and people in front of it. [versions-and-robots.md](versions-and-robots.md) lists what it has, against a NAO.
- **The options or a file, never both**: with `--config`, any other robot option is an error. A run from a file is described by that file alone.
- **A webcam does not turn with the robot's head.** The robot detects you, but its awareness keeps turning the head while you stay off-centre in the image. To check head tracking, use `--viewer` without `--webcam`.
- A missing extra, a missing image, Docker not running or a taken port stops the start before anything runs, with a message saying what to do.

Exit codes: 0 after Ctrl-C, 2 for a wrong option or config (the message names the config key), 1 for any other failure, 130 when Ctrl-C interrupts the start.

## `config`

```
naoqi-sim config --naoqi VERSION [the same options as run]
naoqi-sim config --config FILE
```

Prints, as JSON, the config `run` would run with the same options: every field of every block, at its value. It starts nothing and needs neither Docker nor the images.

```bash
naoqi-sim config --naoqi 2.8 --viewer --mic > my-nao.json
# edit my-nao.json: more languages, Autonomous Life on, another scene...
naoqi-sim run --config my-nao.json
```

With `--config FILE` it prints that file with every default filled in, which checks the file and shows the fields it left out. The fields are described in [configuration.md](configuration.md).

## `status`, `logs`, `cleanup`

These work from any terminal, while a robot runs in another one or after it died.

Each takes `--port PORT` to name one robot by its NAOqi port, when several run.

- **`naoqi-sim status [--port PORT]`** prints, for each robot found (or the one named), its address, each container's state and health, then the naoqi-sim and NAOqi versions, whether the robot is ready and what feeds its cameras and microphones. It exits 0 when every robot is ready and 1 otherwise, for scripts.
- **`naoqi-sim logs [--port PORT] [--follow] [--tail N]`** shows a robot's containers' logs. Without `--port` it shows the only robot found; with several, it asks for `--port`.
- **`naoqi-sim cleanup [--port PORT]`** removes the containers of runs that died without stopping (a killed terminal, a closed laptop), keeping the installed packages. Without `--port` it removes every such robot and leaves the running ones alone. A robot named with `--port` that is still alive, or no dead robot at all while one runs, changes nothing and says to press Ctrl-C in that run's terminal.
