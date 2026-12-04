# What works on each NAOqi version, in one place

**Status:** Done

Gives the per-version, per-robot picture one page per audience, kept true by a test: `docs/reference/versions-and-robots.md` for users (features × 2.1 / 2.5 / 2.8), `specs/_versions.md` for contributors (each version's layout, the specs that govern it, what is not built yet). The concept specs keep their per-version passages and measurements; the user pages stop restating the list of what 2.5 lacks and link to the matrix. Leaves out a Pepper's section of `specs/container/naoqi-fidelity.md`, which waits for a real Pepper's measurements.

## Scope

- `docs/reference/versions-and-robots.md` — new: the versions and their robots, the matrix, what a config is refused at load, each robot's sensors, postures, cameras and colours
- `docs/reference/differences-from-a-real-robot.md` — renamed from `differences-from-a-nao.md`, grouped into every robot, a NAO, a Pepper; the "not yet" items now in the matrix go
- `docs/features.md` — the Pepper section down to its commands and what is a Pepper's own; the rest links to the matrix
- `docs/reference/configuration.md` — "On NAOqi 2.5" links to the matrix's refused-fields table
- `README.md`, `docs/index.md`, `docs/getting-started.md`, `docs/reference/cli.md`, `docs/guides/python.md`, `docs/reference/troubleshooting.md` — link to the matrix and the renamed page
- `specs/_versions.md` — new: the overview's version table, extended; each version's specs; not built yet, per version, each with the open question that owns it
- `specs/_overview.md` — its version section a summary and a link; `specs/_index.md` — a line for `_versions.md`
- `AGENTS.md` — the pointer to `_versions.md`, the frontmatter convention for a version's entrypoint
- `tests/test_versions_matrix.py` — new: the matrix and `_versions.md` checked against `config.py`, the touch input and the specs' frontmatter

## Steps

1. **`specs/_versions.md`.** Move the overview's version table, add the rows (robot and model, entrypoint, our modules, Life at boot, the stop gesture, the posture library), list each version's specs (those whose frontmatter names the version's entrypoint), and the not-built-yet index.
2. **The matrix page.** Write it from the code and the specs; README and `docs/index.md` link to it.
3. **The test.** The 2.5 column's "not yet" cells are those of `WITHOUT_YET`; robots per version are `ROBOTS`; postures are `ROBOT_POSTURES` (plus what the config does not choose); sensor counts are `ROBOT_SENSORS`; the refused-fields table is what a config with each `WITHOUT_YET` feature raises; `_versions.md`'s spec lists equal the frontmatter.
4. **Slim the docs.** Features, configuration, CLI, Python guide, getting started, troubleshooting: one sentence and a link where they listed what 2.5 lacks; the field- and option-level notes stay.
5. **Rename and regroup the differences page**, and fix every link to it.

## Verification

- `uv run ruff check .`, `uv run ruff format .`, `uv run pyright`, `uv run pytest`.
- The test fails on a matrix cell changed against `WITHOUT_YET`, and on a spec that drops a version's entrypoint from its frontmatter (tried by hand once).
- Every relative link in `docs/`, `README.md` and `specs/_versions.md` resolves.

Mark this plan `Done` (here and in [_index.md](_index.md)) only once all pass.
