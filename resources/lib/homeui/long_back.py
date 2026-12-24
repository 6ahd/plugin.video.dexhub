# -*- coding: utf-8 -*-
"""v5.10.675: Back held (homeui/keymap.py maps it here).

In YouTube (its page, or a video it plays): out of YouTube to the Home at once, the video stopped,
however deep the page was (the user, 23 Dec 2026). Elsewhere: what Back did before the hold was
mapped: Back, and in the full-screen player the choice of Settings > Player (the Home, or stop).
"""
import xbmc
import xbmcgui

HOLD_MS = 650                  # a Back held this long (Kodi's hold time of the repeated key) leaves YouTube
ACTIVE = 'dhs.yt.active'       # set by youtube_page.open_youtube while YouTube is open
LEAVE = 'dexhub.yt.leave'      # read by the page and its player loop: leave YouTube now


def run():
    home = xbmcgui.Window(10000)
    if home.getProperty(ACTIVE):
        home.setProperty(LEAVE, '1')
        return
    if xbmc.getCondVisibility('Window.IsActive(fullscreenvideo)'):
        from . import keymap
        xbmc.executebuiltin('Action(FullScreen)' if keymap._background() else 'PlayerControl(Stop)')
        return
    xbmc.executebuiltin('Action(Back)')


def held(action):
    """A Back action that comes from the key held down: the remote's keyboard repeats it while it is held, and
    Kodi counts how long (a Bluetooth remote on box 64 gave no long press to the keymap)."""
    try:
        return action.getHoldTime() >= HOLD_MS
    except Exception:  # noqa: BLE001
        return False


def leave():
    xbmcgui.Window(10000).setProperty(LEAVE, '1')
