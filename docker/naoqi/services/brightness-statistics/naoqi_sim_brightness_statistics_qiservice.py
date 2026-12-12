# -*- coding: utf-8 -*-
"""_ALBrightnessStatistics on NAOqi 2.8 and 2.5: a hidden qi service in naoqi-service with the two methods
Autonomous Life calls, _start() and _stop(); the camera and the keys in its core
(specs/services/brightness-statistics.md). 2.8 only: a NAO 2.1 has no such module."""
import sys

import qi

import naoqi_sim_brightness_statistics_core as core
import naoqi_sim_perception_stubs_core as ext

LOG = ext.JsonLog("/home/nao/brightness_statistics.jsonl", "naoqi_sim_brightness_statistics_qiservice")


@qi.multiThreaded()
class BrightnessStatisticsService(object):
    def version(self):
        # NAOqi's own answer, asked of a built-in: a qi service has no version() of its own
        return _service("ALMemory").version()

    def __init__(self):
        memory = _service("ALMemory")
        self.core = core.BrightnessStatistics(lambda: _service("ALVideoDevice"), memory.raiseEvent, log=LOG)

    def _start(self):
        self.core.start()

    def _stop(self):
        self.core.stop()


def _service(name):
    """A service the module calls. On 2.5 through NAOqi's in-process ALProxy, as the 2.5 face
    detection reads the camera: called through NAOqi's own session, getImageRemote's binary image
    fails its conversion ("Type mismatch", measured Dec 12, 2026). On 2.8 through the session."""
    if ext.almodule_version() == "2.5":
        from naoqi import ALProxy

        return ALProxy(name)
    return _session.service(name)


_session = ext.naoqi_session()  # NAOqi's own on 2.5, so the module is on NAOqi's port
_sid = _session.registerService(core.NAME, BrightnessStatisticsService())
LOG(method="registered", name=core.NAME, id=_sid)
sys.stderr.write("[naoqi_sim_brightness_statistics_qiservice] registered %s (id %s)\n" % (core.NAME, _sid))
