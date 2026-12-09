# -*- coding: utf-8 -*-
"""ALSystem for NAOqi 2.5 and 2.8: a qi service from a session of its own, so systemInfo and
diskFree declare the robot's structs (a Pepper's settings page reads systemInfo's fields by name);
the answers in naoqi_sim_system_core (specs/services/system.md)."""
import os
import sys

import qi

import naoqi_sim_system_core as core

LOG = core.JsonLog(core.LOG_PATH, "naoqi_sim_system_qiservice")


@qi.multiThreaded()
class SystemService(object):
    def version(self):
        # NAOqi's own answer, asked of a built-in: a qi service has no version() of its own
        return _session.service("ALMemory").version()

    def __init__(self, system):
        self.system = system
        for name in core.SIGNALS:
            setattr(self, name, qi.Signal())

    @qi.bind(returnType=core.SYSTEM_INFO, paramsType=[])
    def systemInfo(self):
        return self.system.call("systemInfo", [])

    @qi.bind(returnType=core.PARTITIONS, paramsType=["b"])
    def diskFree(self, all):
        return self.system.call("diskFree", [all])


_system = core.System(log=LOG)
core.install(SystemService, _system.version, skip=("systemInfo", "diskFree"))
_url = "tcp://127.0.0.1:%s" % os.environ.get("NAOQI_SIM_INTERNAL_PORT", "9559")
_session = qi.Session()
_session.connect(_url)
_sid = _session.registerService(core.NAME, SystemService(_system))
_session.service("ALMemory").insertData(core.SOURCE_KEY, core.SOURCE)
LOG(method="registered", name=core.NAME, id=_sid, version=_system.naoqi_version)
sys.stderr.write("[naoqi_sim_system_qiservice] registered %s (id %s; NAOqi %s, %s)\n"
                 % (core.NAME, _sid, _system.naoqi_version, _system.name))
