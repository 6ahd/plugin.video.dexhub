# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Frodo19
import xbmc

import lib
import logos


class Ply(xbmc.Player):
    def onAVStarted(self):
        try:
            if self.isPlayingVideo():
                logos.start(self)
        except Exception as e:
            lib.log('logos start error: %s' % e, xbmc.LOGWARNING)

    def onPlayBackStopped(self):
        logos.stop()

    def onPlayBackEnded(self):
        logos.stop()

    def onPlayBackError(self):
        logos.stop()


def main():
    ply = Ply()  # noqa: F841 (must be kept alive)
    mon = xbmc.Monitor()
    # started in the middle of a playback (addon enabled / updated while a film runs)
    if ply.isPlayingVideo():
        logos.start(ply)
    while not mon.waitForAbort(2.0):
        pass
    logos.stop()


main()
