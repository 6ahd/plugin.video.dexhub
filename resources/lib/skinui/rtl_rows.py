# -*- coding: utf-8 -*-
"""Dex Hub TV's look right to left (v5.10.625), as Nuvio is in Arabic.

Android lays a whole app out from the right when its language is Arabic;
Kodi's lists always run from the left. skin.dexhub mirrors the bar, the hero
and the cards itself (work-general/tools/tv_look.py); the rows are mirrored
here and in serve.row:

  * the skin adds rtl=1 to each Home row's path while it is right to left
    (DhsRtlTag), so the rows load again when the direction changes, and
    serve.row hands their items over last first
  * this service thread then selects each row's last item (its first title)
    once the row has loaded, so the row starts at its right end, and moves a
    row shorter than the screen to the right, so it ends at the right edge

The direction: Skin.String(dh.direction) '' (Dex Hub's language), 'rtl' or
'ltr' (Control Centre > the look), with Dex Hub TV's look only."""
import threading

import xbmc
import xbmcgui

from .. import guistate
from . import common as C

# a row's card by its shape at 100 % (skin.dexhub's DhRowT layouts): its width
# and the focused card's, one Home layout then the two-rows layout. A focused
# poster grows (507): Kodi scrolls by that, and the skin moves the focused row
# left by the difference (tv_look.py), so its right edge stays put
WIDTHS = {
    'poster': (206, 507, 165, 406), 'tall': (206, 507, 165, 406), 'square': (206, 507, 165, 406),
    'tall_ranked': (318, 619, 254, 495), 'landscape': (342, 342, 274, 274), 'wide': (504, 504, 403, 403),
    'ranked': (310, 310, 248, 248), 'wide_ranked': (636, 636, 509, 509), 'collage': (1120, 1120, 896, 896),
    'mosaic': (1120, 1120, 896, 896), 'stack': (1120, 1120, 896, 896), 'shelf': (664, 664, 531, 531),
    'poster_large': (240, 240, 192, 192), 'circle': (240, 240, 192, 192), 'feature': (664, 664, 531, 531),
    'landscape_info': (376, 376, 301, 301), 'collection_spotlight': (1124, 1124, 899, 899),
    'collection_compact': (664, 664, 531, 531), 'collection_ranking': (664, 664, 531, 531),
    'pill': (504, 504, 504, 504), 'tile': (336, 336, 336, 336), 'tvcard': (336, 336, 336, 336),
}


def active():
    """skin.dexhub drawn right to left (the skin's dhs_rtl)."""
    try:
        if xbmc.getSkinDir() != 'skin.dexhub':
            return False
        if (xbmc.getInfoLabel('Skin.String(dh.tvlook)') or '').strip().lower() == 'off':
            return False
        way = (xbmc.getInfoLabel('Skin.String(dh.direction)') or '').strip().lower()
        if way in ('rtl', 'ltr'):
            return way == 'rtl'
        return (C.prop('dhs.s.lang') or '').startswith('arabic')
    except Exception:
        return False


def count_prop(tab, row_id):
    return 'dhs.rtl.n.%s.%s' % (tab, row_id)


def widths(shape):
    """(card, focused card) in pixels for the Home's layout and size."""
    one, one_f, two, two_f = WIDTHS.get(shape or 'poster') or WIDTHS['poster']
    w, f = (two, two_f) if C.prop('dhs.home.layout') == 'two_rows' else (one, one_f)
    try:
        pct = int(C.prop('dhs.home.poster_scale') or 100)
    except ValueError:
        pct = 100
    return int(w * pct / 100.0 + 0.5), int(f * pct / 100.0 + 0.5)


def right_shift(width, count, shape, focused=False):
    """How far right of its own place a row goes so its first title (the
    last item, selected) ends at the right edge. Kodi shows the selected item
    on the last of floor((width - selected card) / card) + 1 places; a poster
    row's selected card grows only while the row has the focus."""
    card, grown = widths(shape)
    selected = grown if focused else card
    fits = max(1, int((width - selected) // card) + 1)
    return int(width - ((min(count, fits) - 1) * card + selected))


class RtlRows(threading.Thread):
    """Service thread (skinui/worker.py, skin.dexhub)."""

    def __init__(self, monitor):
        super(RtlRows, self).__init__(name='dexhub-skin-rtl')
        self.daemon = True
        self.monitor = monitor
        self._halt = threading.Event()
        self.applied = {}       # list id -> what was placed there
        self.base = {}          # list id -> its own (x, y, width) as the skin placed it

    def stop(self):
        self._halt.set()

    def done(self):
        return self._halt.is_set() or self.monitor.abortRequested()

    def run(self):
        beat = 0
        while not self.done():
            try:
                self.tick(only_focused=beat % 5 != 0)
            except Exception as exc:
                C.log('right to left rows: %s' % exc, xbmc.LOGDEBUG)
            beat += 1
            if self.monitor.waitForAbort(0.1):
                break

    def restore(self):
        window = xbmcgui.Window(guistate.HOME)
        for cid, (x, y, _w) in self.base.items():
            try:
                window.getControl(cid).setPosition(int(x), int(y))
            except Exception:
                pass
        self.base.clear()
        self.applied.clear()

    def tick(self, only_focused=False):
        if not active():
            if self.base:
                self.restore()
            return
        if guistate.active() != guistate.HOME:
            return
        tab = C.prop('dhs.tab') or 'all'
        if tab not in C.TABS:
            return
        layout = C.layout()
        window = xbmcgui.Window(guistate.HOME)
        info = xbmc.getInfoLabel
        try:
            focus = int(info('System.CurrentControlId') or 0)
        except ValueError:
            focus = 0
        # the spotlight's buttons (Play, More info, Trailer) are right to left too: Play is the last
        spot_buttons = 4010
        if focus != spot_buttons:
            try:
                n = int(info('Container(%d).NumItems' % spot_buttons) or 0)
            except ValueError:
                n = 0
            if n > 1 and info('Container(%d).CurrentItem' % spot_buttons) == '1':
                try:
                    window.getControl(spot_buttons).selectItem(n - 1)
                except Exception:
                    pass
        for slot in range(1, C.ROWS + 1):
            if only_focused and layout.row_list(slot, tab) != focus:
                continue
            key = C.prop('dhs.%s.%d.key' % (tab, slot))
            if not key:
                continue
            key = key.split(':', 1)[-1]         # 'all:<row id>': serve.row knows the row by its id
            n = C.prop(count_prop(tab, key))
            if not n or n == '0':
                continue
            cid = layout.row_list(slot, tab)
            if info('Container(%d).NumItems' % cid) != n:
                continue            # not loaded yet
            try:
                ctrl = window.getControl(cid)
            except Exception:
                continue
            # what the row should look like, checked every pass: Kodi puts a row
            # back at its first item and its own place whenever it loads it again
            if cid not in self.base:
                self.base[cid] = (ctrl.getX(), ctrl.getY(), ctrl.getWidth())
            x, y, width = self.base[cid]
            count = int(n)
            shape = C.prop('dhs.%s.%d.shape' % (tab, slot)) or 'poster'
            want = int(x) + right_shift(int(width), count, shape, focused=cid == focus)
            if ctrl.getX() != want:
                ctrl.setPosition(want, int(y))
            placed = '%s|%s|%s|%s' % (tab, key, C.prop('dhs.sv.%s.%s' % (tab, key)), n)
            if count > 1 and info('Container(%d).CurrentItem' % cid) == '1' and cid != focus:
                if self.applied.get(cid) != placed or self.applied.get(-cid) != '1':
                    ctrl.selectItem(count - 1)      # the row's first title, at its right end
                self.applied[-cid] = '1'
            else:
                self.applied[-cid] = ''
            self.applied[cid] = placed
