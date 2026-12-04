# People leave as on a NAO: out of view at once, forgotten on the place's delay

**Status:** Done

Implements the departure rule of [people-perception.md](../specs/services/people-perception.md) ("A person no face matched leaves the view at once…", measured on a real NAO 2.1 in "A real NAO's departures"): a person no detection matches is out of `VisiblePeopleList` at that detection, and is forgotten after `TimeBeforeVisiblePersonDisappears` (2 s) when the camera sees their last place empty, after `TimeBeforePersonDisappears` (10 s) otherwise. Until now both delays applied to everyone: a person stayed "visible" 2 s after their face, and a despawned face prop was forgotten after 10 s where a NAO takes 2 s. The spec stays `Updated` for the Pepper's perception plan still in progress.

## Scope

- `docker/naoqi/services/face-detection/naoqi_sim_face_detection_core.py` — a `Detection` carries its camera's field of view (`fov`, from the camera's `AngleMap`; a NAO's 60.97° by 47.64° by default)
- `docker/naoqi/services/people-perception/naoqi_sim_people_perception_core.py` — `in_view(point, transform, fov)`; each detection makes the people it missed invisible and records whether their place is in view (`Person.spot_empty`); `_age` picks the delay from it; paused, visibility still ages on the timer
- `tests/test_people_perception_core.py` — out of view at the first missed detection; in view, forgotten at 2 s; out of view, at 10 s, and at once when the head turns back to an empty place past 2 s; the detection's field of view applied; the settings and paused tests follow the rule
- `tests-e2e/test_perception_live.py` — a despawned prop is invisible within 1.5 s and forgotten within 5 s (not before 1 s); the zones' lists empty within 6 s
- `specs/services/people-perception.md` — the rule, the paused module, the live expectation, the NAO's measurements, an open question for what is not measured

## Steps

1. `Detection(fov=...)`, filled by `Detector.capture` from `AngleMap.fov_x`/`fov_y`.
2. `in_view`: the point minus the transform's translation, through the rotation's transpose, into the camera's frame; in view when in front and its yaw and pitch within half the field of view each.
3. `Population.on_detection`: after the matching, every person not in `seen` gets `visible = False` and `spot_empty = in_view(world, transforms[FRAME_WORLD], fov)`; a matched person `spot_empty = False`. `_age` forgets past `TimeBeforeVisiblePersonDisappears` when `spot_empty`, past `TimeBeforePersonDisappears` otherwise; its visibility rule stays for `on_idle`.
4. The unit tests, then the live test's expectations.

## Verification

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`; the Python 2.7 check of the container code. Live, `uv run pytest tests-e2e/test_perception_live.py` on 2.1, 2.5 and 2.8 with the images rebuilt: 39 passed, the portrait test skipped on each (the cameras rendered), Dec 4, 2026.
