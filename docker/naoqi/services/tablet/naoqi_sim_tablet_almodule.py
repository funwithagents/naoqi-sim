# -*- coding: utf-8 -*-
"""_NaoqiSimTablet on NAOqi 2.5, a hidden ALModule on the broker: the core of ALTabletService, whose
C++ front (naoqi_sim_tablet_front) passes every call here as call(name, args) and fires the signals
the core asks for (specs/services/tablet.md, "`ALTabletService` and `_NaoqiSimTablet`")."""
import os
import sys
import threading

try:
    import Queue as queue  # Python 2.7, inside NAOqi
except ImportError:  # pragma: no cover
    import queue

from naoqi import ALModule, ALProxy

import naoqi_sim_tablet_core as core

FRONT = "ALTabletService"
APPS = "/home/nao/.local/share/PackageManager/apps"


def _app_exists(package):
    return os.path.isfile(os.path.join(APPS, package, "html", "index.html"))


class Signals(object):
    """The front's signals, fired in order from a thread of their own: the core fires while the
    front may be waiting on it, so a synchronous call back would wait on itself."""

    def __init__(self):
        self.queue = queue.Queue()
        self.front = None
        t = threading.Thread(target=self._run, name="tablet-signals")
        t.daemon = True
        t.start()

    def __call__(self, name, args):
        self.queue.put((name, core.plain(list(args))))

    def _run(self):
        while True:
            name, args = self.queue.get()
            try:
                if self.front is None:
                    self.front = ALProxy(FRONT)
                self.front._naoqiSimFire(name, args)
            except Exception as e:
                self.front = None
                sys.stderr.write("[naoqi_sim_tablet_almodule] %s%r not fired: %s\n" % (name, tuple(args), e))


class NaoqiSimTabletModule(ALModule):
    def version(self):
        """Returns the version of the module."""
        return ALProxy("ALMemory").version()

    def __init__(self, name):
        ALModule.__init__(self, name)
        memory = ALProxy("ALMemory")

        def focused():
            return ALProxy("ALAutonomousLife").focusedActivity()

        self.tablet = core.Tablet(Signals(), memory.raiseEvent, memory.insertData, app_exists=_app_exists,
                                  focused_activity=focused)

    def call(self, name, args):
        """One call of ALTabletService: its name and its arguments."""
        return core.plain(self.tablet.call(name, args))

    def plugged(self):
        """Whether ALTabletService is to be served (its tablet connected, or not seen yet)."""
        return self.tablet.plugged()


# The instance must be a global named like the module: the broker finds it by that name, in the
# namespace the loader's `from <module> import *` fills, which skips a leading underscore without
# __all__ (specs/container/service-replacement.md).
__all__ = ["_NaoqiSimTablet"]
_NaoqiSimTablet = NaoqiSimTabletModule(core.NAME)
sys.stderr.write("[naoqi_sim_tablet_almodule] registered %s; the tablet's link on %d\n"
                 % (core.NAME, _NaoqiSimTablet.tablet.link.port))
