# The Python packages robot packages import, in each image

**Status:** Done

Implements [container.md](../specs/container/container.md) ("Robot software in the image"): the Python packages of a robot's system that robot packages import, in each sim image, so their services run. It comes from running a real Pepper's applications on the 2.5 sim (packages kept locally, never committed): their services exited at the first import of a module the robot's system has. Only what real robot packages import is added; a robot's other system packages are left out until one is found importing them.

## Scope

- `docker/naoqi/robot_python.sh` — in the `native` stage: the Ubuntu packages installed, their modules copied out, a pinned wheel unpacked where Ubuntu's version is too far, Pillow's old top-level names written, the libraries they link that the suite lacks listed
- `docker/naoqi/Dockerfile.naoqi-2.1`, `-2.5`, `-2.8` — the native step with each version's packages, the final copies and libraries
- `tests-e2e/packages/naoqi_sim_test_service/lib/naoqi_sim_test_service.py` — `modules()` (numpy, dateutil, sqlite3 each used once) and `imports(names)`
- `tests-e2e/test_robot_software_live.py` — on every version, a package's service imports the five and uses numpy, dateutil and sqlite3
- `specs/container/container.md`, `AGENTS.md`

## Steps

1. Run real Pepper applications on the 2.5 sim, started as Life starts them, and read their package services' error logs: they exit at the first import of a module the robot's system has.
2. List each pinned robot image's Python folders (its root filesystem, read with debugfs) and what each sim image's interpreter imports of them: many are missing.
3. Scan the real robot packages at hand (about 250, for the three robots) for what they import of those: numpy, `sqlite3`, dateutil, Pillow through its old top-level names, OpenCV's `cv2`; nothing else but copies a package brings itself.
4. Those five on every version (what packages import on one robot, they may on another), from the base's Ubuntu: numpy 1.8.2, dateutil 1.5, Pillow 2.3, OpenCV 2.4.8's module on the suite's own OpenCV 2.4.9 (Ubuntu 14.04: 2.1, 2.5); dateutil 2.4.2 with six, Pillow 3.1.2 (Ubuntu 16.04: 2.8), and there numpy 1.14.5 and OpenCV's module 3.4.3 at the robot's versions from PyPI (two pinned wheels: Ubuntu's numpy needs its interpreter's `fpectl`, its OpenCV is 2.4); Ubuntu 16.04's C modules renamed from their Debian suffix; `_sqlite3` everywhere. Only the libraries the suite lacks are installed.
5. The live test on every version; the specs.

## Verification

- Each image rebuilt and verified; in each, the five import and work with the suite's interpreter (2.1 and 2.5: numpy 1.8.2, Pillow 2.3.0, OpenCV 2.4.8; 2.8: numpy 1.14.5, Pillow 3.1.2, OpenCV 3.4.3).
- `uv run pytest tests-e2e/test_robot_software_live.py` passes on 2.1, 2.5 and 2.8 (the four 2.8-only tests skipped elsewhere); `tests-e2e/test_tablet_live.py` passes on 2.5 with these images (17).
- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest` (the project map's test included).
