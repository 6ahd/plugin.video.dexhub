# -*- coding: utf-8 -*-
"""v5.10.675: stops Kodi's player without Python waiting inside Kodi.

xbmc.Player().stop() waits for Kodi to close the player and keeps every Python add-on waiting
with it. When the stopped video came from a server written in Python (YouTube's video lists and
parts), Kodi looks its address up as it stops, that server could not answer, and Kodi stood
2 minutes (box 64, 21 and 22 Dec 2026). PlayerControl(Stop) asks Kodi and returns at once; the
wait below sleeps outside Kodi, so the servers answer.
"""
import time

import xbmc


def stop(player=None, wait=3.0):
    """Stops the player; with wait, returns once it stopped (or wait seconds passed)."""
    xbmc.executebuiltin('PlayerControl(Stop)')
    if wait <= 0:
        return
    player = player or xbmc.Player()
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            if not player.isPlaying():
                break
        except RuntimeError:
            break
        time.sleep(0.05)
