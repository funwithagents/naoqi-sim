# -*- coding: utf-8 -*-
"""For naoqi-sim's live tests only: a service as a robot package writes one (Python 2.7).

Started by ALServiceManager with /usr/bin/python2, it connects to tcp://127.0.0.1:9559, the address
robot software uses for NAOqi, and registers NaoqiSimTestService. `where()` tells the test which
interpreter runs it; `echo(text)` proves a call from outside the robot reaches it; `modules()` uses
the Python modules a robot's packages import from its system (numpy, dateutil, sqlite3), each
answering what it computed or the error it raised; `imports(names)` imports each module named, answering
"" or the error.
"""
import sys
import time

import qi


class NaoqiSimTestService(object):
    def where(self):
        return sys.executable

    def echo(self, text):
        return text

    def modules(self):
        answers = {}
        try:
            import numpy

            answers["numpy"] = float(numpy.linalg.det(numpy.array([[2.0, 0.0], [0.0, 3.0]])))
        except Exception as e:  # noqa: BLE001
            answers["numpy"] = repr(e)
        try:
            from dateutil.parser import parse  # pyright: ignore[reportMissingModuleSource]
            from dateutil.relativedelta import relativedelta  # pyright: ignore[reportMissingModuleSource]

            answers["dateutil"] = (
                parse("2026-12-09T10:00:00") + relativedelta(months=1)
            ).isoformat()
        except Exception as e:  # noqa: BLE001
            answers["dateutil"] = repr(e)
        try:
            import sqlite3

            db = sqlite3.connect(":memory:")
            db.execute("create table t (x)")
            db.execute("insert into t values (41)")
            answers["sqlite3"] = db.execute("select x + 1 from t").fetchone()[0]
        except Exception as e:  # noqa: BLE001
            answers["sqlite3"] = repr(e)
        return answers

    def imports(self, names):
        answers = {}
        for name in names:
            try:
                __import__(name)
                answers[name] = ""
            except Exception as e:  # noqa: BLE001
                answers[name] = repr(e)
        return answers


def main():
    session = qi.Session()
    session.connect("tcp://127.0.0.1:9559")
    session.registerService("NaoqiSimTestService", NaoqiSimTestService())
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
