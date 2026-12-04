# -*- coding: utf-8 -*-
"""For naoqi-sim's live tests only: a launcher of one's own, as a robot package writes one
(Python 2.7, started by ALServiceManager).

A touch on the tablet's idle screen shows the package's menu page. The page asks `apps()`, through
its QiSession, for the installed applications that support the robot's language, and starts the
one touched with ALAutonomousLife.switchFocus.
"""
import time

import qi

PACKAGE = "naoqi_sim_test_menu"
# ALTextToSpeech's language names, as a package's manifest writes them
LOCALES = {
    "English": "en_US", "French": "fr_FR", "German": "de_DE", "Italian": "it_IT",
    "Spanish": "es_ES", "Japanese": "ja_JP", "Chinese": "zh_CN", "Dutch": "nl_NL",
}


class NaoqiSimTestMenu(object):
    def __init__(self, session):
        self.session = session
        self.tablet = session.service("ALTabletService")
        self.tablet.onTouchDownRatio.connect(self.on_touch)

    def on_touch(self, x, y, view):
        if view == "OpenGLActivity":  # the idle screen
            self.show()

    def show(self):
        return bool(self.tablet.loadApplication(PACKAGE) and self.tablet.showWebview())

    def language(self):
        name = self.session.service("ALTextToSpeech").getLanguage()
        return LOCALES.get(name, name)

    def _applications(self):
        """(package, its interactive behavior) of each installed package that has one."""
        for package in self.session.service("PackageManager").packages():
            if package["uuid"] == PACKAGE:
                continue
            for behavior in package["behaviors"]:
                if behavior["nature"] == "interactive":
                    yield package, behavior
                    break

    def apps(self):
        """[uuid, name] of each installed application that supports the robot's language."""
        locale = self.language()
        apps = []
        for package, _ in self._applications():
            if locale in package["supportedLanguages"]:
                names = package["langToName"]
                apps.append([package["uuid"], names.get(locale) or names.get("en_US") or package["uuid"]])
        return sorted(apps)

    def start(self, uuid):
        """Starts the application's behavior through Life, as a launcher does."""
        for package, behavior in self._applications():
            if package["uuid"] == uuid:
                # Life names an activity <package>/<behavior path>, "." for the package's root
                self.session.service("ALAutonomousLife").switchFocus(uuid + "/" + behavior["path"])
                return True
        return False


def main():
    session = qi.Session()
    session.connect("tcp://127.0.0.1:9559")
    session.registerService("NaoqiSimTestMenu", NaoqiSimTestMenu(session))
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
