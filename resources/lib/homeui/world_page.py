# -*- coding: utf-8 -*-
"""The world map (the user, 1 Jan 2027: as in Dex Hub for Apple TV, DexHub/World).

The countries stand on a line over a flat map that flies along as the line moves; a move down
opens what the chosen country makes (TMDb, by country of origin), a move up the parts of the
world. WindowXMLDialog on dexhub_worldmap*.xml; the pictures are resources/media/world (tools/world,
borders by Natural Earth, public domain). The map is one group of tiles: it moves by an animation
given here, from where it stands at that moment, so quick steps run into each other.
"""
import json
import math
import os
import random
import threading
import time

import xbmc
import xbmcgui

from .. import discover_feed as D
from .. import world_feed as F
from .rtl_lists import RtlWindow

MAP, LIT, LINE, WORKS, NAMES = 50, (61, 62), 300, 400, tuple(range(700, 724))
PIN, PIN_X = 63, 560
REGIONS = ('arab', 'asia', 'europe', 'africa', 'america', 'oceania')
DOORS = {'arab': 'EG', 'asia': 'KR', 'europe': 'GB', 'africa': 'NG', 'america': 'US', 'oceania': 'AU'}
ORDERS = ('popular', 'best', 'fresh')
MEDIA = ('all', 'movie', 'series')
A_BACK = (9, 10, 92, 216, 247, 257, 275, 61467, 61448)
WIDE, HIGH, MID_X, MID_Y = 1920.0, 1080.0, 960.0, 459.0
FLY = 0.46
MEDIA_PATH = 'special://home/addons/plugin.video.dexhub/resources/media/world/'


def _log(text, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] world map: %s' % text, level)


def _t(ar, en):
    return en if F.english() else ar


def flag(code):
    """Its flag (flagcdn.com, public domain pictures); only the country's two letters are sent."""
    return 'https://flagcdn.com/w160/%s.png' % code.lower()


class World(object):
    """The countries, where they stand, and the way from one to the next."""
    def __init__(self, folder):
        with open(os.path.join(folder, 'countries.json'), encoding='utf-8') as handle:
            data = json.load(handle)
        self.base = float(data['base'])
        self.all = data['countries']
        self.by = dict((c['c'], c) for c in self.all)

    def walk(self, region, start):
        """A part of the world from one neighbour to the next, so the map glides; small islands last."""
        there = [c for c in self.all if c['g'] == region]
        at = next((c for c in there if c['c'] == start), there[0])
        x, y, out = at['x'], at['y'], []
        for rest in ([c for c in there if not c['d']], [c for c in there if c['d']]):
            while rest:
                near = min(rest, key=lambda c: math.hypot(c['x'] - x, c['y'] - y))
                x, y = near['x'], near['y']
                rest.remove(near)
                out.append(near['c'])
        return out

    def line(self, home):
        out = []
        for region in REGIONS:
            own = (self.by.get(home) or {}).get('g') == region
            out += self.walk(region, home if own else DOORS[region])
        return out


class Flight(object):
    """Where the map stands, and where it is going: size and place, eased out."""
    def __init__(self):
        self.old = self.new = None
        self.began = 0.0

    def now(self, at=None):
        if self.new is None:
            return None
        part = min(1.0, max(0.0, ((time.time() if at is None else at) - self.began) / FLY))
        part = 1 - (1 - part) ** 3
        return tuple(a + (b - a) * part for a, b in zip(self.old, self.new))

    def go(self, target, still=False):
        self.old = target if still or self.new is None else self.now()
        self.new, self.began = target, time.time()
        return self.old


def size_for(country, standing):
    """How large the map stands for a country. Between neighbours it keeps its size, so it does not
    breathe at every step."""
    want = float(country['s'])
    return standing if standing and 0.62 < want / standing < 1.6 else want


def names_around(world, code, size, x, y, name):
    """[(text, centre x, centre y)] of the countries with room for their name on the screen."""
    taken = [(MID_X - 250, MID_Y - 90, MID_X + 250, MID_Y + 10)]
    out = []
    for c in sorted(world.all, key=lambda c: -c['w']):
        if c['c'] == code:
            continue
        cx, cy = c['x'] * size + x, c['y'] * size + y + (24 if c['d'] else 0)
        if not (60 < cx < WIDE - 60 and 205 < cy < 600):
            continue
        text = name(c)
        width = len(text) * 10.0 + 8
        if not c['d'] and c['w'] * size < width * 0.72:
            continue
        box = (cx - width / 2 - 8, cy - 16, cx + width / 2 + 8, cy + 16)
        if any(box[0] < t[2] and box[2] > t[0] and box[1] < t[3] and box[3] > t[1] for t in taken):
            continue
        taken.append(box)
        out.append((text, cx, cy))
        if len(out) == len(NAMES):
            break
    return out


class WorldWindow(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(WorldWindow, self).__init__(*args)
        self.app = kwargs.get('app')
        self.world = kwargs.get('world')
        self.home = kwargs.get('home') or 'SA'
        self.code = ''
        self.start = kwargs.get('start') or self.home
        self.order, self.media = 'popular', 'all'
        self.stops, self.rows, self.seen = [], [], {}
        self.flight = Flight()
        self.lit = 0
        self.shown = None           # what the row of works shows: (code, order, media)
        self.next = None
        self._inited = self._closing = False
        self._moved = threading.Event()
        self._lock, self._works = threading.RLock(), threading.Lock()

    def _name(self, country):
        return country['en'] if F.english() else country['ar']

    # ---------------------------------------------------------- opening
    def onInit(self):
        if self._inited:
            return
        self._inited = True
        words = [_t('دولتي', 'My country'), _t('أي مكان', 'Anywhere'), _t('العالم العربي', 'Arab world'), _t('آسيا', 'Asia'), _t('أوروبا', 'Europe'),
                 _t('أفريقيا', 'Africa'), _t('الأمريكتان', 'Americas'), _t('أوقيانوسيا', 'Oceania')]
        for n, text in enumerate(words):
            self.setProperty('t.r%d' % (n + 1), text)
        for n, text in enumerate((_t('الرائج', 'Popular'), _t('الأعلى تقييمًا', 'Top rated'), _t('الجديد', 'New'))):
            self.setProperty('t.o%d' % (n + 1), text)
        self.setProperty('credit', _t('الحدود: Natural Earth', 'Borders: Natural Earth'))
        self._choice()
        self.stops = self.world.line(self.home)
        items = []
        for code in self.stops:
            item = xbmcgui.ListItem(self._name(self.world.by[code]), offscreen=True)
            item.setArt({'flag': flag(code)})
            items.append(item)
        self.getControl(LINE).addItems(items)
        self._visit(self.start if self.start in self.world.by else self.home, still=True, line=True)
        self.setFocusId(LINE)
        for target, name in ((self._follow, 'move'), (self._read, 'works'), (self._ticks, 'seen')):
            threading.Thread(target=target, name='DexHub-world-%s' % name, daemon=True).start()

    def _choice(self):
        self.setProperty('order', str(ORDERS.index(self.order) + 1))
        self.setProperty('media', '' if self.media == 'all' else self.media)
        self.setProperty('t.o4', {'all': _t('الكل', 'All'), 'movie': _t('أفلام', 'Films'), 'series': _t('مسلسلات', 'Series')}[self.media])

    # ---------------------------------------------------------- the map
    def _visit(self, code, still=False, line=False):
        """The map goes to a country; line: the line over it goes too."""
        country = self.world.by.get(code)
        if not country or (code == self.code and not still):
            return
        with self._lock:
            self.code = code
            standing = self.flight.new[0] if self.flight.new else 0
            size = float(country['s']) if still else size_for(country, standing)
            target = (size, MID_X - country['x'] * size, MID_Y - country['y'] * size)
            self.setProperty('moving', '1')
            size0, x0, y0 = self.flight.go(target, still)
            self._move((size0, x0, y0), target, 0 if still else int(FLY * 1000))
            self._light(country)
            self.setProperty('name', self._name(country))
            self.setProperty('flag', flag(code))
            self.setProperty('counts', '')
            self.setProperty('stage', _t('خريطة العالم  ›  %s', 'World map  ›  %s') % self._name(country))
            self.setProperty('region', '1' if code == self.home else str(REGIONS.index(country['g']) + 3))
            if line and code in self.stops:
                control, at = self.getControl(LINE), self.stops.index(code)
                # by way of its neighbours: it comes to the middle of the line, not to its edge
                for near in (at - 6, at + 6):
                    control.selectItem(max(0, min(len(self.stops) - 1, near)))
                    xbmc.sleep(30)
                control.selectItem(at)
        self._moved.set()

    def _move(self, old, new, ms):
        base = self.world.base
        how = 'time=%d tween=cubic easing=out condition=true reversible=false' % ms
        # the last one is the first the map goes through: it grows about its corner, then it is put in place
        self.getControl(MAP).setAnimations([
            ('conditional', 'effect=slide start=%.1f,%.1f end=%.1f,%.1f %s' % (old[1], old[2], new[1], new[2], how)),
            ('conditional', 'effect=zoom start=%.3f end=%.3f center=0,0 %s' % (old[0] / base * 100, new[0] / base * 100, how))])

    def _light(self, country):
        base, (x, y, w, h) = self.world.base, country['b']
        old, self.lit = self.getControl(LIT[self.lit]), 1 - self.lit
        new = self.getControl(LIT[self.lit])
        new.setVisible(False)
        new.setImage(MEDIA_PATH + 'lit_%s.png' % country['c'], True)
        new.setPosition(int(round(x * base)), int(round(y * base)))
        new.setWidth(max(1, int(round(w * base))))
        new.setHeight(max(1, int(round(h * base))))
        new.setVisible(True)
        old.setVisible(False)

    def _put_names(self):
        size, x, y = self.flight.new
        # a country no larger than its name carries it above
        country = self.world.by[self.code]
        top = (country['b'][1] + 36 / country['s']) * size + y
        self.getControl(PIN).setPosition(PIN_X, int(max(206, top - 58)) if MID_Y - top < 95 else int(MID_Y - 79))
        found = names_around(self.world, self.code, size, x, y, self._name)
        for n, cid in enumerate(NAMES):
            control = self.getControl(cid)
            if n < len(found):
                text, cx, cy = found[n]
                control.setLabel(text)
                control.setPosition(int(cx - 140), int(cy - 16))
            else:
                control.setPosition(0, -100)
        self.setProperty('moving', '')

    def _follow(self):
        """The line's own moves are seen here (a list tells nobody where it went); the names come when the map rests."""
        placed = ''
        while not self._closing:
            try:
                if self.getFocusId() == LINE:
                    with self._lock:
                        at = self.getControl(LINE).getSelectedPosition()
                        if 0 <= at < len(self.stops) and self.stops[at] != self.code:
                            self._visit(self.stops[at])
                if placed != self.code and time.time() - self.flight.began > FLY:
                    code = self.code
                    with self._lock:
                        if code == self.code:
                            self._put_names()
                            placed = code
            except Exception as exc:
                if not self._closing:
                    _log('move: %s' % exc, xbmc.LOGWARNING)
            xbmc.sleep(40)

    # ---------------------------------------------------------- its works
    def _read(self):
        while not self._closing:
            self._moved.wait(1.0)
            self._moved.clear()
            key = (self.code, self.order, self.media)
            if self._closing or key == self.shown:
                continue
            page = F.kept(*key)
            if page is None:
                # a country only passed by is not asked for
                xbmc.sleep(380)
                if key != (self.code, self.order, self.media):
                    self._moved.set()
                    continue
                self.setProperty('busy', _t('جاري التحميل…', 'Loading…'))
                page = F.page(*key)
            if self._closing or key != (self.code, self.order, self.media):
                self._moved.set()
                continue
            try:
                with self._works:
                    self._show(key, page)
                self._logos(key)
            except Exception as exc:
                _log('works: %s' % exc, xbmc.LOGWARNING)

    def _show(self, key, page):
        self.shown = key
        self.rows = (page or {}).get('rows') or []
        control = self.getControl(WORKS)
        control.reset()
        items = []
        for row in self.rows:
            bits = [row['year'], _t('مسلسل', 'Series') if row['kind'] == 'series' else _t('فيلم', 'Film'), '★ %s' % row['rating'] if row['rating'] else '']
            item = xbmcgui.ListItem(row['title'], '  ·  '.join(b for b in bits if b), offscreen=True)
            item.setArt({'poster': row['poster'], 'thumb': row['poster'], 'fanart': row['fanart'] or row['poster'], 'clearlogo': D.kept_logo(row)})
            item.setProperty('story', row.get('plot') or '')
            if (row['kind'], row['tmdb']) in self.seen:
                item.setProperty('seen', '1')
            items.append(item)
        if items:
            control.addItems(items)
        elif self.getFocusId() == WORKS:
            self.setFocusId(501)
        self.setProperty('busy', '' if items else _t('ما فيه عناوين هنا', 'Nothing here') if page is not None else
                         _t('TMDb ما رد. جرّب مرة ثانية.', 'TMDb did not answer. Try again.'))
        if page is None:
            self.shown = None
        films, series = F.counts(key[0])
        if films is not None:
            self.setProperty('counts', _t('%s فيلم  ·  %s مسلسل', '%s films  ·  %s series') % (F.told(films), F.told(series)))

    def _logos(self, key):
        """The titles' own lettering, for the one that takes the screen; left where the viewer has gone on."""
        rows = list(self.rows)
        gone = lambda: self._closing or key != (self.code, self.order, self.media)
        for n, url in D.logos(rows, gone):
            with self._works:
                if gone() or self.rows != rows:
                    return
                self.getControl(WORKS).getListItem(n).setArt({'clearlogo': url})

    def _ticks(self):
        try:
            from .. import seen_titles
            self.seen = seen_titles.index() or {}
            with self._works:
                if self.seen and self.rows and not self._closing:
                    control = self.getControl(WORKS)
                    for n, row in enumerate(self.rows):
                        if (row['kind'], row['tmdb']) in self.seen:
                            control.getListItem(n).setProperty('seen', '1')
        except Exception as exc:
            _log('seen titles: %s' % exc, xbmc.LOGWARNING)

    # ---------------------------------------------------------- the remote
    def onClick(self, cid):
        if cid == LINE:
            if self.rows:
                self.setFocusId(WORKS)
        elif 201 <= cid <= 208:
            n = cid - 201
            if n == 0:
                code = self.home
            elif n == 1:
                code = random.choice([c for c in F.RICH if c in self.world.by and c != self.code])
            else:
                code = DOORS[REGIONS[n - 2]]
            self._visit(code, line=True)
            self.setFocusId(LINE)
        elif 501 <= cid <= 504:
            if cid == 504:
                self.media = MEDIA[(MEDIA.index(self.media) + 1) % 3]
            else:
                self.order = ORDERS[cid - 501]
            self._choice()
            self._moved.set()
        elif cid == WORKS:
            at = self.getControl(WORKS).getSelectedPosition()
            if 0 <= at < len(self.rows):
                self._open(self.rows[at])

    def _open(self, row):
        q = {'m': row['kind'], 'title': row['title'], 'tmdb': row['tmdb'], 'imdb': ''}
        try:
            from ..skinui.items import title_over_window
            if title_over_window(self, q):
                return
        except Exception as exc:
            _log('title page: %s' % exc, xbmc.LOGWARNING)
        self.next = {'kind': 'work', 'media_type': row['kind'], 'tmdb_id': row['tmdb'], 'title': row['title'],
                     'poster': row['poster'], 'fanart': row['fanart'], 'year': row['year']}
        self._shut()

    def _shut(self):
        self._closing = True
        self._moved.set()
        self.close()

    def onAction(self, action):
        if action.getId() in A_BACK:
            if self.getFocusId() in (WORKS, 501, 502, 503, 504):
                self.setFocusId(LINE)       # out of the works, back to the map
            else:
                self._shut()


def open_world(app, params=None):
    """The page; it opens on the country it was left on."""
    from . import ui_size
    params = params or {}
    world = World(os.path.join(app.addon_path, 'resources', 'media', 'world'))
    home = F.home()
    if home not in world.by:
        home = 'SA'
    start = str(params.get('country') or F.last() or home).upper()
    window = WorldWindow(ui_size.one_size('dexhub_worldmap.xml'), app.addon_path, 'Default', '1080i', app=app, world=world, home=home, start=start)
    try:
        app._show(window)
    finally:
        window._closing = True
        window._moved.set()
        F.keep_last(window.code)
    tile = window.next
    del window
    if tile:
        app.open_details(tile)
