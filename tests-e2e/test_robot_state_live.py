"""The robot's state when the sim is ready, from the config's setup block (autonomous-life.md,
"The state at boot"). The default, at rest with Life off, is checked by the boot test; these boot
their own sims in the other states, which each version can be in."""

import pytest
from conftest import live_config
from support import connect, nao_only

from naoqi_sim import MemorySink, NaoqiSim
from naoqi_sim.config import EngagementZonesSettings, SetupSettings

STATES = {
    "2.1": [
        SetupSettings(posture="sit"),  # sitting, stiffness off: rest() would crouch it
        SetupSettings(
            posture="sit", stiffness_on=True, life_on=True
        ),  # sitting, Life on
    ],
    "2.5": [  # a Pepper: no Life at boot yet, and it does not sit
        SetupSettings(posture="stand", stiffness_on=True),
        SetupSettings(stiffness_on=True),  # crouched, stiff
    ],
    "2.8": [  # 2.8 cannot sit
        SetupSettings(posture="stand", stiffness_on=True, life_on=True),
        SetupSettings(stiffness_on=True),  # crouched, stiff
    ],
}


@pytest.mark.parametrize("index", [0, 1])
def test_the_sim_is_ready_in_the_configs_state(nao, index):
    states = STATES[nao.version.name]
    if index >= len(states):
        pytest.skip(f"{nao.version.name} has {len(states)} state(s) to check")
    setup = states[index]
    sim = NaoqiSim(live_config(nao.version.name, setup=setup), sink=MemorySink())
    nao.stop()
    try:
        nao.runner.run(sim.start())
        session = connect()
        motion = session.service("ALMotion")
        posture = session.service("ALRobotPosture")
        life = session.service("ALAutonomousLife")
        expected = setup.posture.capitalize()
        if nao.version.robot == "pepper" and expected == "Stand":
            expected = "StandInit"  # what a Pepper's Stand reads as
        assert posture.getPosture() == expected
        assert life.getState() == ("solitary" if setup.life_on else "disabled")
        stiffness = max(motion.getStiffnesses("Body"))
        assert stiffness > 0.9 if setup.stiffness_on else stiffness < 0.1
        session.close()
    finally:
        nao.runner.run(sim.stop())


def test_the_engagement_zones_are_the_configs_when_life_starts(nao):
    """setup.engagement_zones is set before the state at boot (config.md, "The engagement
    zones"): zones that grow need the second distance set first, and Life starts with them."""
    nao_only(nao, "no engagement zones of ours and no Life at boot yet")
    setup = SetupSettings(
        posture="stand",
        stiffness_on=True,
        life_on=True,
        engagement_zones=EngagementZonesSettings(3.0, 4.0, 60.0),
    )
    sim = NaoqiSim(live_config(nao.version.name, setup=setup), sink=MemorySink())
    nao.stop()
    try:
        nao.runner.run(sim.start())
        session = connect()
        zones = session.service("ALEngagementZones")
        assert (
            zones.getFirstLimitDistance(),
            zones.getSecondLimitDistance(),
            zones.getLimitAngle(),
        ) == pytest.approx((3.0, 4.0, 60.0))
        # the rule uses them: 2 m ahead is zone 1, 3.5 m zone 2
        assert zones.computeEngagementZone(2.0, 0.0, 0.0) == 1
        assert zones.computeEngagementZone(3.5, 0.0, 0.0) == 2
        assert session.service("ALAutonomousLife").getState() == "solitary"
        session.close()
    finally:
        nao.runner.run(sim.stop())
