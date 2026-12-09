# The Python packages of each robot's system, in each image

**Status:** In progress

Implements [container.md](../specs/container/container.md) ("Robot software in the image"): the third-party Python packages each robot's system has (NAO 2.1, Pepper 2.5, NAO 6 2.8), which robot packages import, in each sim image at the robot's versions. It comes from running a real Pepper's applications on the 2.5 sim (packages kept locally, never committed): their services exited at their first import of a module the robot's system has (numpy, dateutil, `sqlite3`), and each version's robot image has more such packages than the suite's interpreter. The system's plumbing (dbus, gstreamer, systemd, ROS...) stays out.

## Scope

- `docker/naoqi/robot-python-2.1.txt`, `robot-python-2.5.txt`, `robot-python-2.8.txt` — per version: each package, the robot's version and the one taken, SHA-256, URL, what to copy
- `docker/naoqi/robot_python.sh` — lays them out in a build stage (wheels unpacked, source archives' module paths copied)
- `docker/naoqi/robot_python_native.sh` — the C ones without a wheel, from the base's Ubuntu in the `native` stage, and the Ubuntu packages of the libraries they link that the suite lacks
- `docker/naoqi/Dockerfile.naoqi-2.1`, `-2.5`, `-2.8` — the `robotpy` stage, the native step, the final copies and libraries
- `tests-e2e/packages/naoqi_sim_test_service/lib/naoqi_sim_test_service.py` — `modules()` (numpy, dateutil, sqlite3 each used once) and `imports(names)`
- `tests-e2e/test_robot_software_live.py` — on every version, a package's service imports the robot's modules and uses numpy, dateutil and sqlite3
- `specs/container/container.md`, `AGENTS.md`

## Steps

1. Run real Pepper applications on the 2.5 sim, started as Life starts them, and read their package services' error logs: they exit at the first import of a module the robot's system has.
2. List each pinned robot image's Python folders (its root filesystem, read with debugfs) and ask each sim image's interpreter which of their top-level modules it imports.
3. Sort the missing ones: third-party packages a package may import (added), the system's plumbing and ROS (left out).
4. The tables: PyPI's file for the robot's version (a wheel, `cp27mu` for C, or the source archive's module paths), the nearest version where PyPI has none (dnspython 1.9.4 → 1.11.0, netaddr 0.7.6 → 0.7.10, Pillow 3.1.1 → 3.3.0, the first with a wheel).
5. The C ones without a wheel from Ubuntu: numpy, pycrypto, pycurl, OpenCV's module (on the suite's own OpenCV 2.4.9 on 2.1 and 2.5), `_sqlite3`; their libraries the suite lacks installed in the image.
6. Sizes measured; OpenCV 3.4.3's wheel on 2.8 kept: the robot's version, at +67 MB.
7. The live test on every version; the specs.

## Verification

- Each image rebuilt and verified; the listing again: every added module imports in each image.
- `uv run pytest tests-e2e/test_robot_software_live.py` on 2.1, 2.5 and 2.8.
- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest` (the project map's test included).
