# -*- coding: utf-8 -*-
"""ALSystem for NAOqi 2.1: an ALModule on naoqi-bin's broker, so a behavior's ALProxy("ALSystem")
finds it; the answers in naoqi_sim_system_core (specs/services/system.md)."""
import sys

from naoqi import ALModule, ALProxy

import naoqi_sim_system_core as core

LOG = core.JsonLog(core.LOG_PATH, "naoqi_sim_system_almodule")


class SystemModule(ALModule):
    def version(self):
        """Returns the version of the module."""
        # NAOqi's own answer (a Python ALModule's is 'PythonModule'), asked of a built-in
        return ALProxy("ALMemory").version()

    def __init__(self, name, system):
        ALModule.__init__(self, name)
        self.system = system
        # An ALModule binds no method whose name starts with "_": the hidden ones by hand.
        for method, arity in core.methods(system.version):
            if method.startswith("_"):
                self.functionName(method, name, "")
                for i in range(arity):
                    self.addParam("a%d" % i)
                self._bindWithParam(name, method, arity)


_system = core.System(log=LOG)
core.install(SystemModule, _system.version)
# The instance must be a global named like the module: the broker finds it by that name.
ALSystem = SystemModule(core.NAME, _system)
ALProxy("ALMemory").insertData(core.SOURCE_KEY, core.SOURCE)
LOG(method="registered", name=core.NAME, version=_system.naoqi_version)
sys.stderr.write("[naoqi_sim_system_almodule] registered %s through the broker (NAOqi %s, %s)\n"
                 % (core.NAME, _system.naoqi_version, _system.name))
