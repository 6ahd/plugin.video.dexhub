# -*- coding: utf-8 -*-
"""A page the Home's bar opened because its cursor rested on the tab (v5.10.676).

As Movies and Series do: the bar stays, with its cursor on the tab, and the page is laid out under
it. Left and Right go on along the bar, Back closes the page, Down or OK goes into it (the page
takes the whole screen), and Up from its first row comes back to the bar.

The bar one sees is the Home's own: the pages are dialogs, laid DROP lower while Window(Home)'s
dhs.under is set (tools/under_bar.py wrote that into their window files), so it shows above them.
With the side rail nothing moves; a pill at the top says where one is.
"""
import os
import time

import xbmc
import xbmcgui

LEFT, RIGHT, UP, DOWN, PGDN = 1, 2, 3, 4, 6
BACK = frozenset((9, 10, 92, 216, 247, 257, 275, 61448, 61467))
# the keys that enter the page: Down, the page keys, OK, Info, the context menu, Menu, play, a click or a touch.
# Kodi sends other actions of its own while a page opens; they are the page's and enter nothing
ENTER = frozenset((4, 5, 6, 7, 11, 68, 79, 100, 101, 117, 163, 229, 401))

# the bar's buttons per page: icons, names, side rail
BUTTONS = {'home_discover': (9017, 9027, 9127), 'home_live': (9014, 9024, 9124), 'home_my': (9015, 9025, 9125),
           'home_dexworld': (9018, 9028, 9128), 'home_youtube': (9061, 9062, 9160), 'home_sport': (9019, 9029, 9129)}
NAMES = {'home_discover': ('اكتشف', 'Discover'), 'home_live': ('IPTV', 'IPTV'), 'home_my': ('مكتبتي', 'My'),
         'home_dexworld': ('DexWorld', 'DexWorld'), 'home_youtube': ('YouTube', 'YouTube'), 'home_sport': ('الرياضة', 'Sport')}
WIDTH, HEIGHT = 620, 72
# each page's top controls, for one entered before its rows are in
FIRST = {'home_discover': (300, 101), 'home_my': (453, 406), 'home_dexworld': (300, 120), 'home_youtube': (120,), 'home_sport': (101,)}
SINK = 9990             # holds the cursor while the bar has it
HOME = 10000


def cursor_on(action):
    """The Home's bar still has its cursor on this page's tab."""
    return any(xbmc.getCondVisibility('Control.HasFocus(%d)' % cid) for cid in BUTTONS.get(action, ()))


def under_bar(action):
    """The page can lie under the bar: skin.dexhub with its bar at the top."""
    return xbmc.getSkinDir() == 'skin.dexhub' and any(
        xbmc.getCondVisibility('Control.HasFocus(%d)' % cid) for cid in BUTTONS.get(action, ())[:2])


def _lower(on, back=''):
    home = xbmcgui.Window(HOME)
    if on:
        home.setProperty('dhs.underbg', back)
        home.setProperty('dhs.under', '1')
    else:
        home.clearProperty('dhs.under')


def let_go():
    _lower(False)


def _own(mark):
    """The page now under the bar is this one."""
    xbmcgui.Window(HOME).setProperty('dhs.under.by', mark)


def _raise_mine(mark):
    """Clears the lowered state, unless the next section (a process of its own) has already taken it: while its
    window opens no tab of the Home's bar says it has the cursor."""
    if xbmcgui.Window(HOME).getProperty('dhs.under.by') == mark:
        _lower(False)


def _back_colour(action):
    if xbmc.getInfoLabel('Skin.String(dh.homelayout)') == 'horizon':
        return 'FF080A0E' if xbmc.getInfoLabel('Skin.String(dh.hzlook)') == 'abyss' else 'FF08080A'
    return {'home_youtube': 'FF0F0F0F', 'home_live': 'FF0B0D12'}.get(action, 'FF0A0F16')


class Preview(object):
    def __init__(self, window, action, media):
        self.window, self.action, self.media = window, action, media
        self.on, self.step, self.under = True, '', under_bar(action)
        self.guide = action == 'home_live'
        self.mark = '%s %.3f' % (action, time.time())
        self.controls = []
        self.focus = (0, 0, 0.0)            # the control before, the control now, when it changed
        self.want = 0                       # where the page's cursor stands while the bar has the real one
        self.spot = None                    # (control, its item) after the last key
        self._init, self._action, self._focus = window.onInit, window.onAction, window.onFocus
        window.onInit, window.onAction, window.onFocus = self.on_init, self.on_action, self.on_focus
        if self.under:
            self._get, self._set = window.getFocusId, window.setFocusId
            window.getFocusId, window.setFocusId = self.get_focus, self.set_focus
            window.bar_resting = True       # the page neither asks nor plays anything yet
            _own(self.mark)
            _lower(True, _back_colour(action))

    # ---------------------------------------------------------------- the cursor
    def get_focus(self):
        return self.want if self.on else self._get()       # 0: none yet, as in a page just opened

    def set_focus(self, cid):
        if self.on:
            self.want = cid
            return None
        return self._set(cid)

    def _hold(self):
        """The page's cursor out of sight: the bar's is the one in use."""
        try:
            now = self._get()
            if now and now != SINK:
                self.want = now
        except Exception:
            pass
        try:
            self._set(SINK)
        except Exception as exc:
            xbmc.log('[DexHub] bar preview: %s' % exc, xbmc.LOGWARNING)

    def on_focus(self, cid):
        if self.under:
            if cid == SINK:
                return None
            if self.on:
                # the page gave a control the cursor by itself (its first one)
                self.want = cid
                self._focus(cid)
                return self._hold()
        self.focus = (self.focus[1], cid, time.time())
        return self._focus(cid)

    def _spot(self):
        cid = self._get()
        return cid, xbmc.getInfoLabel('Container(%d).CurrentItem' % cid)

    # ---------------------------------------------------------------- the page
    def on_init(self):
        self._init()
        if not self.on:
            return
        if self.under:
            _own(self.mark)
            _lower(True, _back_colour(self.action))        # (the page before may have cleared it meanwhile)
            self._hold()
        elif not self.controls:
            try:
                self._pill()
            except Exception as exc:
                xbmc.log('[DexHub] bar preview: %s' % exc, xbmc.LOGWARNING)

    def _pill(self):
        from ..i18n import is_english
        pick = 1 if is_english() else 0
        scale = (self.window.getWidth() or 1920) / 1920.0
        px = lambda n: int(round(n * scale))
        left, top = (1920 - WIDTH) // 2, 20
        name = NAMES[self.action][pick]
        hint = ('تحت للدخول', 'Down to enter')[pick]
        back = xbmcgui.ControlImage(px(left), px(top), px(WIDTH), px(HEIGHT), os.path.join(self.media, 'homeui', 'bar_pill.png'), 0)
        word = xbmcgui.ControlLabel(px(left), px(top), px(WIDTH), px(HEIGHT),
                                    '[COLOR B3FFFFFF]<[/COLOR]     [B]%s[/B]   [COLOR B3FFFFFF]·  %s[/COLOR]     [COLOR B3FFFFFF]>[/COLOR]' % (name, hint),
                                    'font13', '0xFFFFFFFF', alignment=2 | 4)
        self.controls = [back, word]
        self.window.addControls(self.controls)

    def _close(self):
        close = getattr(self.window, 'close_window', None) or self.window.close
        close()

    def _enter(self):
        self.on = False
        for control in self.controls:
            try:
                control.setVisible(False)
            except Exception:
                pass
        if not self.under:
            return
        self.window.bar_resting = False
        _lower(False)
        # the page's own place; its first control when that one takes no cursor (an empty or hidden list)
        for cid in (self.want,) + FIRST.get(self.action, ()):
            try:
                if cid:
                    self._set(cid)
                    xbmc.sleep(30)
                    if self._get() == cid:
                        break
            except Exception:
                pass
        self.spot = None

    def _rise(self):
        """Up from the first row: the bar has the cursor again."""
        self.on = self.window.bar_resting = True
        _lower(True, _back_colour(self.action))
        self._hold()

    def _leave(self, step=''):
        self.on, self.step = False, step
        self.window.bar_resting = False
        if self.under and not step:
            _lower(False)
        self._close()

    def on_action(self, action):
        aid = action.getId()
        if not self.on:
            if self.under and not self.step:
                return self._inside(action, aid)
            return self._action(action)
        if aid in (LEFT, RIGHT):
            return self._leave('Left' if aid == LEFT else 'Right')
        if aid in BACK:
            return self._leave()
        if aid not in ENTER and (self.under or aid != UP):
            return None if aid == UP else self._action(action)
        xbmc.log('[DexHub] bar preview: %s entered (key %s)' % (self.action, aid), xbmc.LOGINFO)
        if self.under:
            if self.guide:
                return self._leave('enter')         # the guide itself opens (App.open_live)
            return self._enter()                    # the first key only goes in
        self._enter()
        if aid in (DOWN, PGDN):
            # the key that enters stays on the page's first row: Kodi has moved the cursor already
            before, now, changed = self.focus
            if before and before != now and time.time() - changed < 0.4:
                try:
                    self.window.setFocusId(before)
                except Exception:
                    pass
            return None
        return self._action(action)

    def _inside(self, action, aid):
        self._action(action)
        if getattr(self.window, '_closing', False):
            return
        try:
            spot = self._spot()
        except Exception:
            return
        before, self.spot = self.spot, spot
        # Up moved nothing: the page's first row
        if aid == UP and before == spot and time.time() - self.focus[2] > 0.25:
            self._rise()


class Rising(object):
    """The guide opened from under the bar: it comes up from there, and Up from its top row goes back."""
    def __init__(self, window):
        from . import guide_layout as GL
        self.window, self.back, self.spot, self.grid = window, False, None, GL.GRID
        self._init, self._action = window.onInit, window.onAction
        window.onInit, window.onAction = self.on_init, self.on_action

    def on_init(self):
        self._init()
        _lower(False)

    def done(self):
        if not self.back:
            _lower(False)

    def on_action(self, action):
        self._action(action)
        window = self.window
        if getattr(window, '_closing', False):
            return
        try:
            cid = window.getFocusId()
            spot = (cid, xbmc.getInfoLabel('Container(%d).CurrentItem' % cid))
        except Exception:
            return
        before, self.spot = self.spot, spot
        if action.getId() == UP and before == spot and cid != self.grid and not window.full:
            self.back = True
            _lower(True, _back_colour('home_live'))
            window.close_window()


def go_on(preview):
    """After the page: the step the key asked for, taken by the Home's own bar."""
    if preview is None:
        return
    if preview.step in ('Left', 'Right'):
        monitor = xbmc.Monitor()
        for _ in range(30):
            if cursor_on(preview.action):
                xbmc.executebuiltin('Action(%s)' % preview.step)
                break
            if monitor.waitForAbort(0.05):
                break
        if preview.under:
            # the plain back stays while the cursor goes on to another section (it shows on their tabs only)
            monitor.waitForAbort(0.4)
            there = next((name for name in BUTTONS if under_bar(name)), '')
            if not there:
                _raise_mine(preview.mark)
            elif there != preview.action:
                # it rests there: no need for the rest of the bar's own second
                xbmc.executebuiltin('CancelAlarm(dhsnav,true)')
                xbmc.executebuiltin('RunPlugin(plugin://plugin.video.dexhub/?action=%s&auto=1)' % there)
                for _ in range(24):
                    # passed by quickly: the plain back goes with the cursor
                    if monitor.waitForAbort(0.05) or xbmcgui.getCurrentWindowDialogId() not in (0, 9999):
                        break
                    if not any(under_bar(name) for name in BUTTONS):
                        _raise_mine(preview.mark)
                        break
    elif preview.under and preview.step != 'enter':
        _raise_mine(preview.mark)
