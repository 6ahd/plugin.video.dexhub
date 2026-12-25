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
'ltr' (Control Centre > the look), in every Home mode (v5.10.678; it was
Dex Hub TV's look only)."""
import threading
import time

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
    'pill': (504, 504, 504, 504), 'tile': (336, 336, 336, 336), 'tvcard': (369, 369, 369, 369),     # drawn 1/0.91 bigger: the Dex Hub TV mode's Home is at 91 %
}


BAR_TABS = tuple(range(9010, 9076))     # the bar's sections (DhOrdTop_*, HzTab_*)


def active():
    """skin.dexhub drawn right to left (the skin's dhs_rtl)."""
    try:
        if xbmc.getSkinDir() != 'skin.dexhub':
            return False
        way = (xbmc.getInfoLabel('Skin.String(dh.direction)') or '').strip().lower()
        if way in ('rtl', 'ltr'):
            return way == 'rtl'
        return (C.prop('dhs.s.lang') or '').startswith('arabic')
    except Exception:
        return False


TITLE_ROWS = (8200, 8300, 8380, 8390, 8400, 8450, 8460, 8500, 8600, 8700)
TITLE_RATINGS = 8395      # a grid of four, its places filled right to left (homeui/ratings._slots)      # the title page's (tools/rtl_kodi.py)
TITLE_PAGE = 12003


def mirrored(items):
    """A title page row's items: last first, right to left (v5.10.678)."""
    return list(reversed(items)) if active() else items


def mirror_index(index, count):
    return max(0, count - 1 - index) if count and active() else index


def count_prop(tab, row_id):
    return 'dhs.rtl.n.%s.%s' % (tab, row_id)


# v5.10.678: with the trailer in the card (dhs.trailer.mode 'card') the skin draws these as posters
# (DhStyle_* + !dhs_cardmode); their own widths put the row off the screen
CARD_AS_POSTER = ('tvcard', 'tile', 'pill', 'poster_large', 'circle')


def drawn(shape):
    """The shape the skin draws for a row's saved shape."""
    shape = shape or 'poster'
    if shape in CARD_AS_POSTER and C.prop('dhs.trailer.mode') == 'card':
        return 'poster'
    if shape == 'tvcard' and (xbmc.getInfoLabel('Skin.String(dh.tvlook)') or '').strip().lower() == 'off':
        return 'tile'           # the same card, 336 px without Dex Hub TV's look
    return shape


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


# v5.10.652: right to left, the card left of a row's leftmost one runs off the
# screen's left edge (skin.dexhub's DHRTLGHOST1 images beside each row list).
# Per shape at 100 %, one Home layout: (corner mask, picture top, width,
# height, extra left, art) as the skin's DhRowT layouts draw the card's
# picture; every picture sits 14 px into its slot
GHOST = {
    'poster': ('poster', 8, 190, 276, 0, 'poster'), 'tall': ('poster', 8, 190, 276, 0, 'poster'),
    'poster_large': ('poster', 14, 216, 324, 0, 'poster'),
    'wide': ('landscape', 14, 480, 270, 0, 'big'), 'feature': ('landscape', 14, 640, 360, 0, 'big'),
    'landscape': ('landscape', 14, 320, 180, 0, 'wide'), 'landscape_info': ('landscape', 14, 352, 198, 0, 'big'),
    'tile': ('landscape', 20, 320, 180, 0, 'tile'), 'circle': ('circle', 14, 200, 200, 20, 'circle'),
    'pill': ('pill', 0, 0, 0, 0, 'big'),     # the capsule's right end, drawn at the skin's own size
}
GHOST_MASKS = ('poster', 'landscape', 'circle', 'pill')
FIXED_RIGHT = 1864       # skin.dexhub's Home rows end here (68 + 1796, 82 + 1782)
SLICE = 0.35             # the share of the card that shows, its right part (the user's pick, 2026-12-10)
ART_ORDER = {
    'poster': ('poster',),
    'big': ('fanart', 'landscape', 'poster'),
    'wide': ('landscape', 'fanart'),
    'circle': ('landscape', 'fanart', 'thumb', 'poster'),
    'tile': ('landscape', 'thumb', 'fanart'),
}


def ghost_id(cid, mask):
    return 300000 + cid * 10 + GHOST_MASKS.index(mask)


def ghost_art(cid, index, kind):
    """The picture of item `index` (0-based) of list cid, as the card shows it."""
    item = 'Container(%d).ListItemAbsolute(%d).' % (cid, index)
    info = xbmc.getInfoLabel
    if kind == 'big' and info(item + 'Property(dhs.cover)') == '1':
        art = info(item + 'Art(landscape)')
        if art:
            return art
    for name in ART_ORDER.get(kind, ('poster',)):
        art = info(item + 'Art(%s)' % name)
        if art:
            return art
    return ''


class RtlRows(threading.Thread):
    """Service thread (skinui/worker.py, skin.dexhub)."""

    def __init__(self, monitor):
        super(RtlRows, self).__init__(name='dexhub-skin-rtl')
        self.daemon = True
        self.monitor = monitor
        self._halt = threading.Event()
        self.applied = {}       # list id -> what was placed there
        self.base = {}          # list id -> its own (x, y, width) as the skin placed it
        self.touched = set()    # rows the viewer moved through since they were placed
        self.set_x = {}         # list id -> where it was put last
        self.shape_key = None   # the Home's layout and card size the bases were read for
        self._bar_reload = -1e9 # when the bar's order last reloaded the skin
        self.ghosts = {}        # list id -> what its card off the left edge shows (art, mask, x)
        self.cur = {}           # list id -> its selected item when last looked at
        self.fpos = {}          # list id -> its fixedlist focus slot
        self._title_end = {}    # ... and whether the viewer left it at its far end
        self._title = {}        # the title page's list id -> what was placed there
        self._strips = set()    # the strips put at their first item since the Home was built
        self._bar_first = False # the cursor's first place in the bar was looked at

    def stop(self):
        self._halt.set()

    def done(self):
        return self._halt.is_set() or self.monitor.abortRequested()

    def run(self):
        # v5.10.626: a tenth of a second only on the Home right to left; a
        # second elsewhere (left to right, another window, a video), where
        # nothing is read but the direction and the window
        beat = 0
        while not self.done():
            busy = False
            try:
                busy = self.tick(only_focused=beat % 5 != 0)
            except Exception as exc:
                C.log('right to left rows: %s' % exc, xbmc.LOGDEBUG)
            beat += 1
            if self.monitor.waitForAbort(0.15 if busy else 1.0):
                break

    def forget(self):
        self._bar_first = False
        self._strips.clear()
        self.clear_ghosts()
        self.cur.clear()
        self.fpos.clear()
        self.base.clear()
        self.applied.clear()
        self.touched.clear()
        self.set_x.clear()

    def restore(self):
        self.clear_ghosts()
        self.cur.clear()
        self.fpos.clear()
        window = xbmcgui.Window(guistate.HOME)
        for cid, (x, y, _w) in self.base.items():
            try:
                window.getControl(cid).setPosition(int(x), int(y))
            except Exception:
                pass
        self.base.clear()
        self.applied.clear()
        self.touched.clear()
        self.set_x.clear()

    def clear_ghosts(self):
        for cid in list(self.ghosts):
            C.set_prop('dhs.rtl.gm.%d' % cid, '')
            C.set_prop('dhs.rtl.ghost.%d' % cid, '')
        self.ghosts.clear()

    def ghost(self, window, cid, shape, x, y, count, focused):
        """v5.10.652: the card left of the row's leftmost one, so the row runs
        off the screen's left edge as a row left to right runs off the right."""
        spec = GHOST.get(shape or 'poster')
        info = xbmc.getInfoLabel
        index = -1
        if spec and count > 1:
            try:
                current = int(info('Container(%d).CurrentItem' % cid) or 0)
                place = int(info('Container(%d).Position' % cid) or 0)
            except ValueError:
                current = place = 0
            index = current - place - 2          # 0-based: the item before the leftmost one shown
        if index < 0:
            if cid in self.ghosts:
                C.set_prop('dhs.rtl.gm.%d' % cid, '')
                C.set_prop('dhs.rtl.ghost.%d' % cid, '')
                del self.ghosts[cid]
            return
        mask, top, w, h, extra, kind = spec
        card, _grown = widths(shape)
        one = (WIDTHS.get(shape) or WIDTHS['poster'])[0]
        k = card / float(one)                    # the size option and the two-rows layout
        art = ghost_art(cid, index, kind)
        if not art:
            return
        if mask == 'pill':
            gx, gy, w, h = int(x - card), int(y), 0, 0     # the card's own layout places its parts
            title = sub = ''
        else:
            full = int(w * k)
            w = int(full * SLICE + 0.5)            # only the card's right slice shows (DHRTLGHOST1)
            gx, gy, h = int(x - card + 14 + extra * k) + full - w, int(y + top * k), int(h * k)
            title = sub = ''
        state = (art, mask, gx, gy, w, h, title, sub)
        if self.ghosts.get(cid) == state:
            return
        try:
            img = window.getControl(ghost_id(cid, mask))
        except Exception:
            return                               # a skin without the cards
        img.setPosition(gx, gy)
        if w:
            img.setWidth(w)
            img.setHeight(h)
        C.set_prop('dhs.rtl.ghost.%d' % cid, art)
        C.set_prop('dhs.rtl.gt.%d' % cid, title)
        C.set_prop('dhs.rtl.gs.%d' % cid, sub)
        C.set_prop('dhs.rtl.gm.%d' % cid, mask)
        self.ghosts[cid] = state

    @staticmethod
    def _skin_stays():
        """v5.10.671: Dex Hub's skin is the one in use and Kodi is not changing it. Leaving it for
        the user's own skin, the order was read while the skin went: the saved order was reset and
        the user's skin loaded a second time (Mac, 15 Dec 2026)."""
        try:
            from . import switch
            from .. import theme_sync
            # v5.10.671: nor under a page or a dialog of Dex Hub (home_layouts._reload_unsafe)
            return C.skin_active() and not switch.changing() and not theme_sync.busy()
        except Exception:
            return False

    def bar_order(self):
        """v5.10.626: the bar's sections run from the right in Arabic (Home
        next to the badge). Kodi cannot turn a row of buttons round, so the
        skin builds its row one way or the other when it loads, as the saved
        Skin.String(dh.rtlbar) says; it is set here and the skin reloaded once
        when the direction changes (never on a plain start: the setting stays)."""
        if not C.prop('dhs.s.lang'):
            return False            # the language is not known yet
        if not self._skin_stays():
            return False
        want = active()
        have = (xbmc.getInfoLabel('Skin.String(dh.rtlbar)') or '') == 'on'
        if want == have or xbmc.getCondVisibility('Player.HasVideo'):
            return False
        now = time.monotonic()
        if now - self._bar_reload < 30.0:
            return False
        if not self._skin_stays():
            return False
        self._bar_reload = now
        xbmc.executebuiltin('Skin.SetString(dh.rtlbar,on)' if want else 'Skin.Reset(dh.rtlbar)', True)
        # v5.10.626: the Home is built anew, each row at its own place: the
        # rows held here are forgotten untouched (moving a control of the Home
        # being unloaded crashed Kodi)
        self.forget()
        C.log('bar order %s: skin reloaded' % ('right to left' if want else 'left to right'))
        xbmc.executebuiltin('ReloadSkin()')
        return True

    @staticmethod
    def _skin_here():
        """As _skin_stays, with a dialog open (the title page is one)."""
        try:
            from . import switch
            return C.skin_active() and not switch.changing()
        except Exception:
            return False

    def title_page(self):
        """v5.10.678: the title page's rows begin at their first item, the last of the list. True while it is open."""
        if not xbmc.getCondVisibility('Window.IsVisible(movieinformation)'):
            self._title.clear()
            self._title_end.clear()
            return False
        try:
            asked = float(C.prop('dhs.scale.reload_at') or 0)
        except ValueError:
            asked = 0.0
        if time.monotonic() - self._bar_reload < 6.0 or time.time() - asked < 8.0 or not self._skin_here():
            return False            # the skin is loading again: its controls are not to be touched
        if not active():
            return False
        info = xbmc.getInfoLabel
        rows = TITLE_ROWS + (TITLE_RATINGS,)
        labels = ['Container(%d).NumItems' % cid for cid in rows]
        page, window = C.prop('dhs.tp.id'), None
        for cid, label in zip(rows, labels):
            try:
                n = int(info(label) or 0)
            except ValueError:
                n = 0
            if n < 2:
                if not n:
                    self._title.pop(cid, None)
                continue
            season = info('Container(8300).ListItem.Property(season)') if cid == 8300 else ''
            owner = info('Container(%d).ListItem.Property(dhs.tp.owner)' % cid)
            now, was = (page, owner, season, n), self._title.get(cid)
            at_end = info('Container(%d).CurrentItem' % cid) == '1'
            if xbmc.getCondVisibility('Control.HasFocus(%d)' % cid):
                if cid == TITLE_RATINGS and not info('Container(%d).ListItem.Label' % cid):
                    cur = int(info('Container(%d).CurrentItem' % cid) or 0)     # an empty place: on to the line's last card
                    while 0 < cur < n and not info('Container(%d).ListItemAbsolute(%d).Label' % (cid, cur - 1)):
                        cur += 1
                    xbmcgui.Window(TITLE_PAGE).getControl(cid).selectItem(max(0, cur - 1))
                self._title_end[cid] = at_end       # the viewer's own place in it
                if was and was[:3] == now[:3]:
                    self._title[cid] = now
                    continue            # the same row read again under the cursor: it stays where the viewer is
            # a row read again starts at its first item, the far end here: placed again, unless the viewer left it there
            if now == was and (not at_end or self._title_end.get(cid)):
                continue
            if now != was:
                self._title_end.pop(cid, None)
            self._title[cid] = now
            at = n - 1
            if cid == TITLE_RATINGS:
                at = min(n, 4) - 1
            if cid == 8200:
                try:
                    at = int(C.prop('dhs.tp.season_idx') or at)
                except ValueError:
                    pass
            try:
                window = window or xbmcgui.Window(TITLE_PAGE)
                window.getControl(cid).selectItem(min(max(0, at), n - 1))
            except Exception as exc:
                C.log('right to left title row %d: %s' % (cid, exc), xbmc.LOGDEBUG)
        return True

    def tick(self, only_focused=False):
        """True while it has work: the Home shown right to left."""
        if self.title_page():
            return True
        if guistate.active() != guistate.HOME:
            return False
        if self.bar_order() or time.monotonic() - self._bar_reload < 6.0:
            return False        # the skin is loading again: its controls are not to be touched
        # v5.10.627: a reload asked elsewhere (a new card size: a Home mode,
        # the size option): the rows held here are forgotten untouched, as for
        # the bar's (a Home mode leaving the look restored them on the Home
        # being unloaded, and Kodi crashed)
        try:
            asked = float(C.prop('dhs.scale.reload_at') or 0)
        except ValueError:
            asked = 0.0
        if asked and time.time() - asked < 8.0:
            if self.base:
                self.forget()
            return False
        if not active():
            if self.base:
                self.restore()
            return False
        tab = C.prop('dhs.tab') or 'all'
        # another layout or card size: each row back to its own place, read again
        shape_key = (C.prop('dhs.home.layout'), C.prop('dhs.home.poster_scale'))
        if shape_key != self.shape_key:
            if self.base:
                self.restore()
            self.shape_key = shape_key
        layout = C.layout()
        window = xbmcgui.Window(guistate.HOME)
        info = xbmc.getInfoLabel
        try:
            focus = int(info('System.CurrentControlId') or 0)
        except ValueError:
            focus = 0
        # v5.10.678: a Home just built gives the cursor to the first button it finds in the bar, which is its
        # last section now: it goes to the Home's own, once
        if not self._bar_first:
            self._bar_first = True
            if tab == 'all' and focus in BAR_TABS and focus not in (9010, 9020):
                for home in (9010, 9020):
                    if xbmc.getCondVisibility('Control.IsVisible(%d)' % home):
                        xbmc.executebuiltin('SetFocus(%d)' % home)
                        break
        # the spotlight's buttons (Play, More info, Trailer) are right to left too: Play is the last
        # and so are the servers' and the add-ons' strips and rows
        for strip in (4010, 4900, 4901, 5101, 5102, 9001):
            if focus == strip and strip in self._strips:
                continue                # the viewer's own place in it
            try:
                n = int(info('Container(%d).NumItems' % strip) or 0)
            except ValueError:
                n = 0
            if n > 1:
                if info('Container(%d).CurrentItem' % strip) == '1':
                    try:
                        window.getControl(strip).selectItem(n - 1)
                    except Exception:
                        pass
                self._strips.add(strip)
        if tab not in C.TABS:
            return True
        # v5.10.652: skin.dexhub's Home rows are fixedlists (DHROWFIXED1): the skin
        # places them; here only their first title is selected
        fixed = C.prop('dhs.rows.fixed') == '1'
        horizon = C.prop('dhs.home.layout') == 'horizon'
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
            if cid not in self.base:
                self.base[cid] = (ctrl.getX(), ctrl.getY(), ctrl.getWidth())
            x, y, width = self.base[cid]
            count = int(n)
            shape = drawn(C.prop('dhs.%s.%d.shape' % (tab, slot)))
            if fixed:
                # v5.10.652: a fixedlist (DHROWFIXED1): its focus slot ends at the right
                # margin; the slot is Kodi's own (Container.Position while the first
                # title, its last item, is selected), the card width the row's shape
                try:
                    cur_now = int(info('Container(%d).CurrentItem' % cid) or 0)
                    pos_now = int(info('Container(%d).Position' % cid) or 0)
                except ValueError:
                    cur_now = pos_now = 0
                if cur_now == count and pos_now > 0:
                    self.fpos[cid] = pos_now
                card, grown = widths(shape)
                slot = self.fpos.get(cid)
                if horizon:
                    slot = None         # Horizon's rows are built in place (tools/rtl_modes.py): only the title is chosen
                want = int(x) if slot is None else FIXED_RIGHT - (slot * card + (grown if cid == focus else card))
                # at the row's far (left) end the focus walks on past its slot
                # (startmovement): the row comes right so the focused card, the
                # last title, stays on the screen, at the row's own margin at most
                if slot is not None and cid == focus and pos_now < slot:
                    at = want + pos_now * card
                    if at < int(x):
                        want += int(x) - at
            else:
                want = int(x) + right_shift(int(width), count, shape, focused=cid == focus)
            placed = '%s|%s|%s|%s' % (tab, key, C.prop('dhs.sv.%s.%s' % (tab, key)), n)
            now_x = ctrl.getX()
            # not where it was put: Kodi built the row again (its own place and
            # its first item back); new titles in it: the same
            fresh = (self.applied.get(cid) != placed
                     or (cid in self.set_x and now_x != self.set_x[cid]))
            # v5.10.652: Kodi filled the row again with the same titles (a
            # refresh): its selection went back to item 1, the row's far left
            # end, while nobody moved there (an unfocused row, or a jump of
            # three places or more between two looks 0.15 s apart): it starts
            # at its first title again
            try:
                cur = int(info('Container(%d).CurrentItem' % cid) or 0)
            except ValueError:
                cur = 0
            last = self.cur.get(cid)
            if fixed:
                # a fixedlist starts on its focus slot, not item 1: any move nobody made is Kodi's
                if last and cur != last and (cid != focus or abs(cur - last) > 3):
                    fresh = True
            elif cur == 1 and last and last > 1 and (cid != focus or last > 3):
                fresh = True
            self.cur[cid] = cur
            if fresh:
                self.touched.discard(cid)
                self.ghosts.pop(cid, None)      # built again: its card off the edge too
            if now_x != want:
                ctrl.setPosition(want, int(y))
            self.set_x[cid] = want
            # v5.10.626: placed once at its first title (its right end), also
            # when it has the focus as it loads; then the viewer's: left at its
            # last title (the left end, item 1) it stays there, as a row left to
            # right does
            if fixed:
                if count > 1 and cid not in self.touched and cur != count:
                    ctrl.selectItem(count - 1)
                    self.cur[cid] = count
            elif (count > 1 and cid not in self.touched and (cid != focus or fresh)
                    and info('Container(%d).CurrentItem' % cid) == '1'):
                ctrl.selectItem(count - 1)
            if cid == focus:
                self.touched.add(cid)
            self.applied[cid] = placed
            if not fixed:
                self.ghost(window, cid, shape, want, int(y), count, cid == focus)
        return True
