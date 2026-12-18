"""Fetching, building and verifying the Docker images, and the check a start runs on them, against
the fake `docker` first on PATH (tests/fake_docker.py)."""

import asyncio
import hashlib
import logging
import shutil
import socket
from pathlib import Path

import pytest

from naoqi_sim import docker_images, suite
from naoqi_sim.cli import main
from naoqi_sim.docker_images import (
    ASR_IMAGE,
    IMAGES,
    PERCEPTION_IMAGE,
    TTS_IMAGE,
    check_images,
    fetch_and_build_images,
)
from naoqi_sim.errors import (
    BootError,
    DockerUnavailableError,
    FetchError,
    ImageBuildError,
    ImagesMissingError,
    ImagesOutdatedError,
    PortInUseError,
)
from naoqi_sim.suite import PACKAGE, PinnedFile, Version

SUITE_BODY = b"not really a suite\n"
PKG_BODY = b"not really a package\n"


@pytest.fixture
def image_data(tmp_path, monkeypatch) -> Path:
    """Image data folders already holding pinned (fake) files, so fetching downloads nothing."""
    folder = tmp_path / "image-data"
    pinned = {}
    for name in IMAGES:
        (folder / name).mkdir(parents=True)
        (folder / name / "suite.tar.gz").write_bytes(SUITE_BODY)
        (folder / name / PACKAGE).write_bytes(PKG_BODY)
        pinned[name] = Version(
            name,
            PinnedFile(
                "https://example.invalid/suite.tar.gz",
                hashlib.sha256(SUITE_BODY).hexdigest(),
            ),
            PinnedFile("https://example.invalid/image.opn", "0" * 64),
            "/animations.pkg",
            hashlib.sha256(PKG_BODY).hexdigest(),
        )
    monkeypatch.setattr(suite, "VERSIONS", pinned)
    monkeypatch.setattr(
        docker_images, "RECORDS", folder
    )  # the default folder, for these tests
    return folder


def build(*versions: str, image_data: Path) -> None:
    asyncio.run(fetch_and_build_images(versions, image_data=image_data))


def test_the_build_reads_the_image_data_from_the_folder_it_was_fetched_into(
    docker, image_data
):
    # The image data folder is outside the recipes (as for an installed naoqi-sim): compose gets it
    # as the NAOqi build's `image-data` context.
    assert not image_data.is_relative_to(docker_images.DOCKER)
    build("2.1", image_data=image_data)

    assert docker.read()["image_data_contexts"] == {
        "naoqi21": str(image_data.resolve() / "2.1")
    }
    check_images("2.1", image_data)


def test_images_built_from_another_folder_pass_the_default_check(
    docker, image_data, tmp_path, monkeypatch
):
    # `--image-data DIR`: the downloads go there, the record where `run` reads it.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    for version in IMAGES:
        shutil.copytree(image_data / version, elsewhere / version)
    records = tmp_path / "default"
    monkeypatch.setattr(docker_images, "RECORDS", records)

    build("2.1", image_data=elsewhere)

    check_images("2.1")  # as NaoqiSim.start() does
    assert (records / "images.json").exists()
    assert not (elsewhere / "images.json").exists()


def test_built_and_verified_images_pass_the_check(docker, image_data):
    build("2.1", image_data=image_data)

    check_images("2.1", image_data)
    labels = {tag: image["Labels"] for tag, image in docker.read()["images"].items()}
    built = {
        "io.naoqi-sim.version": docker_images.naoqi_sim_version(),
        "io.naoqi-sim.recipes": docker_images.recipes_digest(),
    }
    assert labels == {
        "naoqi-sim/naoqi:2.1.4.13": built,
        TTS_IMAGE: built,
        PERCEPTION_IMAGE: built,
        ASR_IMAGE: built,
    }
    # The verification boot ran the four containers, and was taken down again.
    [up] = [c for c in docker.calls if " up " in c]
    assert up.endswith("up -d tts perception asr naoqi21")
    assert docker.read()["containers"] == {}
    # 2.8 was not asked for: it is neither built nor verified.
    with pytest.raises(
        ImagesMissingError, match="naoqi-sim fetch-and-build-images --naoqi 2.8"
    ):
        check_images("2.8", image_data)


def test_several_versions_are_built_in_turn_and_none_is_refused(docker, image_data):
    build("2.1", "2.8", image_data=image_data)
    check_images("2.1", image_data)
    check_images("2.8", image_data)
    assert any(
        "--profile 2.1 build tts perception asr naoqi21" in c for c in docker.calls
    )
    assert any(
        "--profile 2.8 build tts perception asr naoqi28" in c for c in docker.calls
    )
    # a version is gigabytes: no version named builds nothing, rather than all of them
    before = len(docker.calls)
    with pytest.raises(ValueError, match=r"name the NAOqi version\(s\)"):
        build(image_data=image_data)
    assert len(docker.calls) == before


def test_an_image_that_does_not_boot_is_not_verified(docker, image_data):
    docker.set(boot="exited")
    with pytest.raises(BootError, match="fake log line"):
        build("2.1", image_data=image_data)

    # Built, but never recorded: a start refuses it, and nothing is left running.
    assert "naoqi-sim/naoqi:2.1.4.13" in docker.read()["images"]
    with pytest.raises(ImagesMissingError, match="not verified"):
        check_images("2.1", image_data)
    assert docker.read()["containers"] == {}


def test_a_container_that_never_turns_healthy_times_out(
    docker, image_data, monkeypatch
):
    monkeypatch.setattr(docker_images, "READY_TIMEOUT", 0.05)
    docker.set(boot="starting")
    with pytest.raises(BootError, match="not healthy after"):
        build("2.1", image_data=image_data)
    assert docker.read()["containers"] == {}


def info_and_debug(caplog) -> tuple[list[str], list[str]]:
    return (
        [r.getMessage() for r in caplog.records if r.levelno == logging.INFO],
        [r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG],
    )


def test_the_boot_wait_relays_what_a_slow_boot_waits_for(docker, caplog):
    docker.set(
        containers={docker_images.container("naoqi28"): "healthy"},
        boot_log=[
            "[entrypoint] still waiting for: ALDialog (poll 10)",
            "[W] qitype.signal: NAOqi's own output",
            "[entrypoint] still waiting: the service list is still changing (poll 20)",
            "[entrypoint] NAOqi ready after 24 polls, 80 services",
            "[entrypoint] naoqi-sim ready",
        ],
    )
    with caplog.at_level(logging.DEBUG, logger="naoqi_sim"):
        docker_images.wait_healthy(IMAGES["2.8"], timeout=5)

    info, debug = info_and_debug(caplog)
    # Each line once, in order, as the log grew poll after poll; the rest for --verbose.
    assert info == [
        "NAOqi 2.8 (sim): containers up, waiting for NAOqi to start (up to 5 s)",
        "NAOqi 2.8 (sim): still waiting for: ALDialog (poll 10)",
        "NAOqi 2.8 (sim): still waiting: the service list is still changing (poll 20)",
        "NAOqi 2.8 (sim): NAOqi started",
    ]
    assert debug == [
        "NAOqi 2.8 (sim) | [W] qitype.signal: NAOqi's own output",
        "NAOqi 2.8 (sim) | [entrypoint] NAOqi ready after 24 polls, 80 services",
        "NAOqi 2.8 (sim) | [entrypoint] naoqi-sim ready",
    ]


def test_a_boot_slower_than_the_start_period_is_waited_for_not_failed(docker, caplog):
    # Past the image's start period Docker calls a boot still going `unhealthy`; the
    # entrypoint, which exits when the boot fails, is the judge, and the timeout the limit.
    docker.set(
        containers={docker_images.container("naoqi28"): "healthy"},
        boot_meanwhile="unhealthy",
        boot_log=[
            "[entrypoint] still waiting for: ALDialog (poll 130)",
            "[entrypoint] naoqi-sim ready",
        ],
    )
    with caplog.at_level(logging.INFO, logger="naoqi_sim"):
        docker_images.wait_healthy(IMAGES["2.8"], timeout=10)
    assert "NAOqi 2.8 (sim): NAOqi started" in caplog.messages


def test_an_unhealthy_boot_fails_at_the_timeout(docker):
    docker.set(containers={docker_images.container("naoqi28"): "unhealthy"})
    with pytest.raises(BootError, match="not healthy after 0 s"):
        docker_images.wait_healthy(IMAGES["2.8"], timeout=0.2)


def test_a_tts_engine_that_cannot_load_its_voices_fails_the_verification(
    docker, image_data, monkeypatch
):
    docker.set(tts_health="unhealthy")
    with pytest.raises(BootError, match="tts engine did not start"):
        build("2.1", image_data=image_data)
    assert any(c.endswith(" down") for c in docker.calls)  # taken down all the same


def test_a_tts_engine_still_loading_its_voices_times_out(
    docker, image_data, monkeypatch
):
    monkeypatch.setattr(docker_images, "TTS_TIMEOUT", 0.05)
    docker.set(tts_health="starting")
    with pytest.raises(BootError, match="tts engine not healthy after"):
        build("2.1", image_data=image_data)


def test_a_perception_engine_that_cannot_load_its_model_fails_the_verification(
    docker, image_data
):
    docker.set(perception_health="exited")
    with pytest.raises(BootError, match="perception engine did not start") as info:
        build("2.1", image_data=image_data)
    assert "fake log line" in str(info.value)  # the end of its log
    assert any(c.endswith(" down") for c in docker.calls)  # taken down all the same
    with pytest.raises(ImagesMissingError, match="not verified"):
        check_images("2.1", image_data)


def test_a_perception_engine_still_loading_times_out(docker, image_data, monkeypatch):
    monkeypatch.setattr(docker_images, "PERCEPTION_TIMEOUT", 0.05)
    docker.set(perception_health="starting")
    with pytest.raises(BootError, match="perception engine not healthy after"):
        build("2.1", image_data=image_data)


def test_a_speech_recognition_engine_that_cannot_load_its_models_fails_the_verification(
    docker, image_data, monkeypatch
):
    docker.set(asr_health="exited")
    with pytest.raises(BootError, match="speech recognition engine did not start"):
        build("2.1", image_data=image_data)
    assert any(c.endswith(" down") for c in docker.calls)
    with pytest.raises(ImagesMissingError, match="not verified"):
        check_images("2.1", image_data)
    monkeypatch.setattr(docker_images, "ASR_TIMEOUT", 0.05)
    docker.set(asr_health="starting")
    with pytest.raises(BootError, match="speech recognition engine not healthy after"):
        build("2.1", image_data=image_data)


def test_the_speech_recognition_image_is_required_whatever_the_config(
    docker, image_data
):
    build("2.1", image_data=image_data)
    state = docker.read()
    del state["images"][ASR_IMAGE]
    docker.write(state)
    with pytest.raises(ImagesMissingError, match=f"{ASR_IMAGE} is not built"):
        check_images("2.1", image_data)


def test_the_perception_image_is_required_even_when_a_config_runs_no_engine(
    docker, image_data
):
    # A start checks the four images whatever the config says (api.md, "Images").
    build("2.1", image_data=image_data)
    state = docker.read()
    del state["images"][PERCEPTION_IMAGE]
    docker.write(state)
    with pytest.raises(ImagesMissingError, match=f"{PERCEPTION_IMAGE} is not built"):
        check_images("2.1", image_data)

    build("2.1", image_data=image_data)
    state = docker.read()
    state["images"][PERCEPTION_IMAGE]["Labels"]["io.naoqi-sim.version"] = "0.0.0"
    docker.write(state)
    with pytest.raises(ImagesOutdatedError, match=f"{PERCEPTION_IMAGE} was built by"):
        check_images("2.1", image_data)


def test_a_failed_build_says_why(docker, image_data):
    docker.set(build_fails=True)
    with pytest.raises(ImageBuildError, match="boom"):
        build("2.1", image_data=image_data)
    assert not any(" up " in c for c in docker.calls)


def test_images_rebuilt_from_changed_sources_need_a_new_verification(
    docker, image_data
):
    build("2.1", image_data=image_data)
    # Rebuilt by hand after changing docker/naoqi/services: same tag, another image.
    docker.set(source="changed modules")
    state = docker.read()
    tag = "naoqi-sim/naoqi:2.1.4.13"
    state["images"][tag]["Id"] = "sha256:" + "f" * 64
    docker.write(state)
    with pytest.raises(ImagesMissingError, match="not verified"):
        check_images("2.1", image_data)

    build("2.1", image_data=image_data)
    check_images("2.1", image_data)


def test_an_edit_under_docker_makes_the_images_outdated(
    docker, image_data, tmp_path, monkeypatch
):
    recipes = tmp_path / "recipes"
    (recipes / "naoqi" / "services" / "speech" / "__pycache__").mkdir(parents=True)
    (recipes / "image-data").mkdir()
    module = recipes / "naoqi" / "services" / "speech" / "naoqi_sim_speech_core.py"
    module.write_text("# version 1\n")
    monkeypatch.setattr(docker_images, "DOCKER", recipes)
    build("2.1", image_data=image_data)

    # Image data, caches and hidden files are not recipes: the images stay current.
    (recipes / "image-data" / "images.json").write_text("{}")
    (recipes / "naoqi" / "services" / "speech" / "__pycache__" / "x.pyc").write_bytes(
        b"cache"
    )
    (recipes / ".DS_Store").write_bytes(b"finder")
    check_images("2.1", image_data)

    module.write_text("# version 2\n")
    with pytest.raises(ImagesOutdatedError, match="docker/ changed since"):
        check_images("2.1", image_data)
    build("2.1", image_data=image_data)
    check_images("2.1", image_data)


def test_images_from_another_naoqi_sim_version_are_outdated(
    docker, image_data, monkeypatch
):
    build("2.1", image_data=image_data)
    monkeypatch.setattr(docker_images, "naoqi_sim_version", lambda: "9.9.9")
    with pytest.raises(
        ImagesOutdatedError, match=r"built by naoqi-sim .* this is naoqi-sim 9\.9\.9"
    ):
        check_images("2.1", image_data)


def test_missing_images_name_the_command_to_run(docker, image_data):
    with pytest.raises(
        ImagesMissingError,
        match=r"is not built: run `naoqi-sim fetch-and-build-images --naoqi 2\.1`",
    ):
        check_images("2.1", image_data)


def test_without_docker_nothing_is_attempted(docker, image_data):
    docker.set(down=True)
    with pytest.raises(DockerUnavailableError):
        build("2.1", image_data=image_data)
    assert docker.calls == ["info"]


def test_a_taken_naoqi_port_stops_the_verification(docker, image_data):
    with socket.socket() as s:
        s.bind(("127.0.0.1", docker_images.NAOQI_PORT))
        s.listen()
        with pytest.raises(PortInUseError, match=str(docker_images.NAOQI_PORT)):
            build("2.1", image_data=image_data)
    assert not any(" up " in c for c in docker.calls)


def test_a_pinned_file_with_the_wrong_hash_stops_before_building(docker, image_data):
    (image_data / "2.1" / "suite.tar.gz").write_bytes(b"a git lfs pointer")
    with pytest.raises(FetchError, match="Delete it"):
        build("2.1", image_data=image_data)
    assert not any(c.startswith("compose") for c in docker.calls)


def test_an_unknown_version_is_refused(docker, image_data):
    with pytest.raises(ValueError, match="3.0"):
        build("3.0", image_data=image_data)


def test_the_command_reports_failures_and_exit_codes(docker, image_data, capsys):
    assert (
        main(
            [
                "fetch-and-build-images",
                "--naoqi",
                "2.1",
                "--image-data",
                str(image_data),
            ]
        )
        == 0
    )
    check_images("2.1", image_data)

    docker.set(build_fails=True)
    assert (
        main(
            [
                "fetch-and-build-images",
                "--naoqi",
                "2.1",
                "--image-data",
                str(image_data),
            ]
        )
        == 1
    )
    assert "error: docker compose build failed" in capsys.readouterr().err

    with pytest.raises(SystemExit) as exit_:
        main(
            [
                "fetch-and-build-images",
                "--naoqi",
                "3.0",
                "--image-data",
                str(image_data),
            ]
        )
    assert exit_.value.code == 2
    with pytest.raises(SystemExit) as no_version:  # the version is required
        main(["fetch-and-build-images", "--image-data", str(image_data)])
    assert no_version.value.code == 2


def test_a_pepper_is_built_and_verified_with_its_tablet(docker, image_data):
    """2.5's images include the tablet's, and its verification boots the robot with its tablet
    (specs/services/tablet.md); a NAO's build has none."""
    build("2.5", image_data=image_data)
    check_images("2.5", image_data)
    assert docker_images.TABLET_IMAGE in docker.read()["images"]
    assert any(
        "--profile 2.5 build tts perception asr tablet naoqi25" in c
        for c in docker.calls
    )
    [up] = [c for c in docker.calls if " up " in c]
    assert up.endswith("up -d tts perception asr tablet naoqi25")
    assert docker.read()["up_tablet"] == "1"
    assert docker.read()["containers"] == {}  # taken down after


def test_a_tablet_that_does_not_start_fails_the_verification(docker, image_data):
    docker.set(tablet_health="exited")
    with pytest.raises(BootError, match="the tablet engine did not start"):
        build("2.5", image_data=image_data)
    with pytest.raises(ImagesMissingError, match="not verified"):
        check_images("2.5", image_data)
