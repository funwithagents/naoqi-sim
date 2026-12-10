"""The whole of Life and its main dialog on both versions, as on a robot (autonomous-life.md,
"Tests"): a person walks up to the robot, Life goes to them and starts the main dialog, the person
speaks and the robot answers, a sentence starts an application, the person leaves and Life goes
back to watching. In English, and in French on a sim whose first language is French.

With our own packages only (tests-e2e/packages/, written for these tests: no Aldebaran package can
be committed): a dialog package, whose topic starts our test application by voice, the
application, and on 2.1 and 2.5 an interactive activity that starts the main dialog when the person
comes close, which a NAO 2.1 or Pepper 2.5 user installs (neither image has one). 2.8 needs none:
Life starts the dialog itself."""

import stat
import time
import zipfile
from pathlib import Path

from conftest import live_config
from support import recorded_sentences, say_to_the_robot, wait_until

from naoqi_sim import NaoqiSim
from naoqi_sim.config import SetupSettings

PACKAGES = Path(__file__).parent / "packages"
DIALOG = "naoqi_sim_test_dialog"
APP = "naoqi_sim_test_app"
LAUNCHER = "naoqi_sim_test_launcher"  # 2.1 and 2.5


def build(name: str, dest: Path) -> Path:
    """The package folder zipped as a .pkg, each entry with the regular-file mode bits (2.8's
    PackageManager cannot read an entry without them)."""
    pkg = dest / f"{name}.pkg"
    with zipfile.ZipFile(pkg, "w") as z:
        for path in sorted((PACKAGES / name).rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo(
                    str(path.relative_to(PACKAGES / name)), (2026, 11, 25, 0, 0, 0)
                )
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, path.read_bytes())
    return pkg


def remove(nao, names: list[str]) -> None:
    pm = nao.service("PackageManager")
    for name in names:
        if pm.hasPackage(name):
            pm.removePkg(name)


def install(nao, tmp_path: Path) -> list[str]:
    """Installs our packages, after removing any left by a run that was cut short (the package
    store is a volume, which outlives the robot); an install that fails removes them again."""
    names = [DIALOG, APP] + ([LAUNCHER] if nao.version.name in ("2.1", "2.5") else [])
    pm = nao.service("PackageManager")
    remove(nao, names)
    try:
        for name in names:
            nao.container.copy_in(build(name, tmp_path), f"/tmp/{name}.pkg")
            assert pm.install(f"/tmp/{name}.pkg"), name
    except BaseException:
        remove(nao, names)
        raise
    return names


def scenario(nao, tmp_path: Path, said: str, answer: str, starts_app: bool) -> None:
    names = install(nao, tmp_path)
    memory = nao.service("ALMemory")
    life = nao.service("ALAutonomousLife")
    posture = nao.service("ALRobotPosture")
    sentences = recorded_sentences()
    life.setState("solitary")
    try:
        assert posture.getPostureFamily() == "Standing"
        camera_z = nao.service("ALMotion").getPosition("CameraTop", 2, True)[2]
        # a person at 2 m: seen and tracked, not close enough
        face = nao.sim.props.spawn("face", (2.0, 0.0, camera_z), frame="robot")
        wait_until(
            lambda: memory.getData("Launchpad/ZoneOfTrackedHuman") == 2,
            15.0,
            "the person tracked in zone 2",
        )
        time.sleep(1.0)
        assert life.getState() == "solitary"
        # at 1 m: Life goes to them and the main dialog starts, with our topic in it
        approached = time.monotonic()
        nao.sim.props.place(
            face.name, (1.0, 0.0, camera_z), duration=1.0, frame="robot"
        )
        wait_until(lambda: life.getState() == "interactive", 15.0, "Life interactive")
        wait_until(
            lambda: memory.getData("Dialog/IsStarted") in (1, "1", True),
            20.0,
            "the main dialog started",
        )
        dialog = nao.service("ALDialog")
        wait_until(
            lambda: "naoqi_sim_test" in dialog.getActivatedTopics(),
            20.0,
            "our topic activated in the main dialog",
        )
        if nao.version.name == "2.8":
            # a NAO 6's feedback gives the begin bip as the main dialog listens: waited for, the
            # dialog starting to listen as late as the runner's load makes it
            wait_until(
                lambda: any(
                    p.started_at >= approached
                    and p.stream != "speech"
                    and 0.08 < p.duration_s < 0.2
                    for p in nao.sink.playbacks
                ),
                15.0,
                "the begin bip as the main dialog listens",
            )
        time.sleep(2.0)  # the recognition listening for the dialog's phrases
        say_to_the_robot(nao, sentences, said)
        wait_until(
            lambda: memory.getData("Dialog/Answered") == answer,
            15.0,
            "the robot's answer",
        )
        assert memory.getData("Dialog/LastInput") == said
        if starts_app:
            # a sentence of our topic starts our application (^switchFocus)
            started = memory.subscriber("NaoqiSimTest/AppStarted")
            seen: list = []
            started.signal.connect(seen.append)
            time.sleep(2.0)  # listening again after the answer
            say_to_the_robot(nao, sentences, "the weather is nice today")
            deadline = time.monotonic() + 20.0
            while not seen and time.monotonic() < deadline:
                time.sleep(0.1)
            assert seen, (
                "our application started by voice: heard "
                f"{memory.getData('Dialog/LastInput')!r}, answered "
                f"{memory.getData('Dialog/Answered')!r}, focus {life.focusedActivity()!r}, "
                f"state {life.getState()!r}"
            )
        # the person leaves: Life goes back to watching
        nao.sim.props.despawn(face.name)
        wait_until(lambda: life.getState() == "solitary", 45.0, "Life solitary again")
    finally:
        nao.sim.props.clear()
        life.setState("disabled")
        remove(nao, names)
    # at rest again: not awake, the stiffness off, crouched (Life crouches a robot
    # whose posture family reads Standing: autonomous-life.md, "Tests"; posture-library.md)
    motion = nao.service("ALMotion")
    wait_until(
        lambda: not motion.robotIsWakeUp() and max(motion.getStiffnesses("Body")) < 0.1,
        10.0,
        "the robot at rest",
    )
    assert nao.service("ALRobotPosture").getPosture() == "Crouch"


def test_a_person_walks_up_talks_starts_an_app_and_leaves(nao, tmp_path):
    scenario(nao, tmp_path, "hello robot", "hello human", starts_app=True)


def test_the_same_in_french_on_a_sim_that_boots_in_french(nao, tmp_path):
    """robot.language is the robot's language at boot: its speech, its recognition and its
    dialog (config.md, speech-recognition.md)."""
    default = nao.sim
    nao.stop()
    nao.sim = NaoqiSim(
        live_config(nao.version.name, setup=SetupSettings(language="French")),
        sink=nao.sink,
    )
    try:
        nao.start()
        assert nao.service("ALTextToSpeech").getLanguage() == "French"
        scenario(
            nao, tmp_path, "je veux une pomme", "tu veux une pomme", starts_app=False
        )
    finally:
        nao.stop()
        nao.sim = default  # the next test starts the default robot again
