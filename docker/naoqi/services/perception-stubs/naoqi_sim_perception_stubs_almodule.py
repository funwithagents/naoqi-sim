# -*- coding: utf-8 -*-
"""The perception stubs for NAOqi 2.1 and 2.5: one ALModule per stub of naoqi_sim_perception_stubs_core's
table, on NAOqi's broker, in place of the modules the people-perception library took with it. On 2.5,
also _UserIdentification, the face-recognition user database life's usersession waits for, as on
2.8: a qi service, since its `match` answers a typed struct an ALModule cannot declare. Only NAOqi's
own modules call it, inside the container, so its session's own endpoint is enough."""
import os
import sys

from naoqi import ALModule, ALProxy

import naoqi_sim_perception_stubs_core as core

VERSION = core.almodule_version()
LOG = core.JsonLog("/home/nao/perception_stubs.jsonl", "naoqi_sim_perception_stubs_almodule")


class StubModule(ALModule):
    STUB = None

    def version(self):
        """Returns the version of the module."""
        # NAOqi's own answer (a Python ALModule's is 'PythonModule'), asked of a built-in
        return ALProxy("ALMemory").version()

    def __init__(self, name):
        ALModule.__init__(self, name)
        stub = self.STUB
        self.state = core.Extractor(name, stub.events, stub.keys, stub.settings, processes=False)
        core.bind(self, name, stub.methods)  # subscribe(name), the hidden methods

    def _call(self, method, args):
        return core.call(self.state, self.HANDLERS, method, args, LOG)


# The instances must be globals named like the modules: the broker finds them by that name.
for _stub in core.stubs(VERSION):
    _name = _stub.name(VERSION)
    _cls = type(_name + "Module", (StubModule,), {"STUB": _stub})
    core.install(_cls, _stub.methods)
    globals()[_name] = _cls(_name)
__all__ = core.stub_names(VERSION)

if VERSION != "2.1":
    import qi

    @qi.multiThreaded()
    class UserIdentification(core.UserStore):
        def version(self):
            # NAOqi's own answer, asked of a built-in: a qi service has no version() of its own
            return ALProxy("ALMemory").version()

        def __init__(self):
            core.UserStore.__init__(self)
            for prop, (signature, value) in core.IDENT_PROPERTIES.items():
                p = qi.Property(signature)
                p.setValue(value)
                setattr(self, prop, p)

        # the session manager converts the reply to its struct: declared, a plain list fails
        @qi.bind(returnType=core.RECOGNITION_RESULT, paramsType=["i"])
        def match(self, ppid):
            return core.call(self, {"match": lambda s, p: core.UserStore.match(s, p)}, "match", [ppid], LOG)

        def _call(self, method, args):
            return core.call(self, self.HANDLERS, method, args, LOG)

    core.install(UserIdentification, core.IDENT_METHODS, varargs=True)
    _session = qi.Session()
    # NAOqi's port, the sim's (specs/runtime/several-sims.md): 9559 on the default sim
    _session.connect("tcp://127.0.0.1:%s" % os.environ.get("NAOQI_SIM_INTERNAL_PORT", "9559"))
    _session.registerService(core.IDENT_NAME, UserIdentification())
core.write_stubs_key(ALProxy("ALMemory").insertData, VERSION)
LOG(method="registered", names=__all__)
sys.stderr.write("[naoqi_sim_perception_stubs_almodule] registered %s through the broker\n" % ", ".join(__all__))
