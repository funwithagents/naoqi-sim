# -*- coding: utf-8 -*-
"""The posture library's trim on NAOqi 2.8: a hidden qi service in naoqi-service, whose one method
the entrypoint calls once NAOqi has booted (naoqi_sim_posture_library_core)."""
import os
import sys

import qi

import naoqi_sim_posture_library_core as core


FOLDER = core.folder(os.environ.get("NAOQI_HOME", "/opt/naoqi"))


def _write(name, text):
    with open(os.path.join(FOLDER, name), "w") as f:
        f.write(text)


class PostureLibraryService(object):
    def __init__(self, session):
        self.session = session

    def version(self):
        # NAOqi's own answer, asked of a built-in: a qi service has no version() of its own
        return self.session.service("ALMemory").version()

    def trim(self):
        """naoqi-sim: has ALRobotPosture load its library without the lying entries. Returns [erased, kept]."""
        with open(os.path.join(FOLDER, core.SUITE_FILE)) as f:
            result = core.install(self.session.service("ALRobotPosture"), f.read(), _write)
        self.session.service("ALMemory").insertData(core.STATUS_KEY, core.status(*result))
        return result


_url = "tcp://127.0.0.1:%s" % os.environ.get("NAOQI_SIM_INTERNAL_PORT", "9559")
_session = qi.Session()
_session.connect(_url)
_service = PostureLibraryService(_session)
_sid = _session.registerService(core.NAME, _service)
sys.stderr.write("[naoqi_sim_posture_library_qiservice] registered %s (id %s)\n" % (core.NAME, _sid))
