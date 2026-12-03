# -*- coding: utf-8 -*-
"""The posture library's trim on NAOqi 2.1: a hidden ALModule on naoqi-bin's broker, whose one
method the entrypoint calls once NAOqi has booted (naoqi_sim_posture_library_core)."""
import os
import sys

from naoqi import ALModule, ALProxy

import naoqi_sim_posture_library_core as core


FOLDER = core.folder(os.environ.get("NAOQI_HOME", "/opt/naoqi"))


def _write(name, text):
    with open(os.path.join(FOLDER, name), "w") as f:
        f.write(text)


class PostureLibraryModule(ALModule):
    def version(self):
        """Returns the version of the module."""
        # NAOqi's own answer (a Python ALModule's is 'PythonModule'), asked of a built-in
        return ALProxy("ALMemory").version()

    def trim(self):
        """naoqi-sim: has ALRobotPosture load its library without the lying entries. Returns [erased, kept]."""
        with open(os.path.join(FOLDER, core.SUITE_FILE)) as f:
            result = core.install(ALProxy("ALRobotPosture"), f.read(), _write)
        ALProxy("ALMemory").insertData(core.STATUS_KEY, core.status(*result))
        return result


# The instance must be a global named like the module: the broker finds it by that name, and a
# hidden name is only exported through __all__.
_NaoqiSimPostureLibrary = PostureLibraryModule(core.NAME)
__all__ = [core.NAME]
sys.stderr.write("[naoqi_sim_posture_library_almodule] registered %s through the broker\n" % core.NAME)
