# The people's memories for Life's user sessions

**Status:** Done

Implements `specs/services/people-perception.md` ("Own methods": the memories). Life's user sessions identify each tracked person through `ALPeoplePerception`'s hidden memory methods; ours answered fixed values, so `_matchInDatabase` refused everyone ("no match"), the person stayed anonymous and the session retried every 3 s with an error in NAOqi's log. The population now keeps a mid-term and a long-term memory and answers as a NAO's: someone new gets a mid-term entry. Leaves out face recognition (a person is their tracking id).

## Scope

- `docker/naoqi/services/people-perception/naoqi_sim_people_perception_core.py` — `Population.mtm`/`ltm`, `match_in_database` (made if missing, or not with `create=False`), `match_in_ltm`, `store_in_ltm`, `remove_from_ltm`, `remove_all_from_ltm`, `ltm_content`; the table's hidden methods call them
- `tests/test_people_perception_core.py` — the user sessions' sequence: long-term miss, mid-term entry made and kept, stored and matched, removed
- `tests-e2e/test_perception_live.py` — the same over qi on both versions
- `specs/services/people-perception.md` — the memories

## Steps

1. The two tables on the population, under its lock.
2. The hidden methods of the table call them.

## Verification

- Fast tier: the sequence above.
- Live tier, both versions: `tests-e2e/test_perception_live.py` (26 passed).
- A 2.1 Life session with a NAO 2.1's applications: "User 1 has been focused", no "NO_MATCH", no retry in NAOqi's log.
- Lint, type check and the fast tier pass.
