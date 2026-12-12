"""The session our qi service modules register on (specs/runtime/several-sims.md, "Any Docker, not
one"): on 2.5, NAOqi's own, so a service advertises NAOqi's port, the sim's; on 2.8, a session of
their own connected to NAOqi's port inside the container, which the gateway relays. Both cores the
modules import give it the same way."""

import sys
from types import ModuleType

import naoqi_sim_perception_stubs_core as perception_stubs_core
import naoqi_sim_system_core as system_core
import pytest

pytestmark = pytest.mark.container_code

CORES = [system_core, perception_stubs_core]


class FakeSession:
    def __init__(self):
        self.url = None

    def connect(self, url):
        self.url = url


@pytest.fixture
def naoqi(monkeypatch):
    """Stand-ins for NAOqi's Python modules: `inaoqi` with the process's own session, `qi` whose
    sessions record where they connect."""
    own = FakeSession()
    inaoqi = ModuleType("inaoqi")
    inaoqi._getDefaultSession = lambda: own  # type: ignore[attr-defined]
    qi = ModuleType("qi")
    made: list[FakeSession] = []

    def session():
        made.append(FakeSession())
        return made[-1]

    qi.Session = session  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "inaoqi", inaoqi)
    monkeypatch.setitem(sys.modules, "qi", qi)
    return own, made


@pytest.mark.parametrize("core", CORES, ids=lambda c: c.__name__)
def test_on_2_5_a_module_registers_on_naoqis_own_session(core, naoqi, monkeypatch):
    own, made = naoqi
    monkeypatch.setenv("NAOQI_SIM_NAOQI_VERSION", "2.5.10.7")
    monkeypatch.setenv("NAOQI_SIM_INTERNAL_PORT", "9659")
    assert core.naoqi_session() is own
    assert made == []  # no session of its own, which would listen on a port of its own


@pytest.mark.parametrize("core", CORES, ids=lambda c: c.__name__)
@pytest.mark.parametrize(
    ("port", "url"), [(None, "tcp://127.0.0.1:9559"), ("9659", "tcp://127.0.0.1:9659")]
)
def test_on_2_8_a_module_connects_a_session_of_its_own_to_naoqis_port(
    core, naoqi, monkeypatch, port, url
):
    own, made = naoqi
    monkeypatch.setenv("NAOQI_SIM_NAOQI_VERSION", "2.8.7.4")
    if port is None:
        monkeypatch.delenv("NAOQI_SIM_INTERNAL_PORT", raising=False)
    else:
        monkeypatch.setenv("NAOQI_SIM_INTERNAL_PORT", port)
    session = core.naoqi_session()
    assert session is not own and [session] == made
    assert session.url == url
