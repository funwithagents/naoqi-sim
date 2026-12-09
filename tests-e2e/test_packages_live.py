"""Robot packages on a running naoqi-sim stack, on each NAOqi version: the `animations` package built
into the image, and the package store volume that keeps what a user installs over qi."""

import stat
import zipfile

GESTURE = "animations/Stand/Gestures/Hey_1"
UUID = "naoqi-sim-e2e"
MANIFEST = f"""<?xml version='1.0' encoding='UTF-8'?>
<package version="1.0.0" uuid="{UUID}">
  <names><name lang="en_US">naoqi-sim e2e</name></names>
</package>
"""


def make_package(path):
    """A package as `zip` on Linux writes it: 2.8's PackageManager cannot read back an entry
    without the regular-file mode bits (what `ZipFile.writestr(name, ...)` produces)."""
    info = zipfile.ZipInfo("manifest.xml", (2026, 10, 8, 0, 0, 0))
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(info, MANIFEST)


def test_animations_is_installed_at_boot(nao):
    behaviors = nao.service("ALBehaviorManager")
    assert nao.service("PackageManager").hasPackage("animations")
    assert behaviors.isBehaviorInstalled(GESTURE)
    gestures = [b for b in behaviors.getInstalledBehaviors() if "/Stand/Gestures/" in b]
    # a NAO's package has 224 standing gestures and more, a Pepper's 208
    assert len(gestures) >= (208 if nao.version.robot == "pepper" else 224)


def test_packages_survive_a_restart(nao, tmp_path):
    pkg = tmp_path / f"{UUID}.pkg"
    make_package(pkg)
    nao.container.copy_in(pkg, f"/tmp/{UUID}.pkg")
    pm = nao.service("PackageManager")
    if pm.hasPackage(UUID):  # left by an interrupted run: the volume keeps it
        pm.removePkg(UUID)
    assert pm.install(f"/tmp/{UUID}.pkg")
    # A system package missing from the store comes back from the image at the next boot.
    pm.removePkg("animations")
    assert not pm.hasPackage("animations")

    nao.restart()

    pm = nao.service("PackageManager")
    try:
        assert pm.hasPackage(UUID)
        assert pm.hasPackage("animations")
        assert nao.service("ALBehaviorManager").isBehaviorInstalled(GESTURE)
    finally:
        pm.removePkg(UUID)
