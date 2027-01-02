# -*- coding: utf-8 -*-
"""The Discover page (v5.10.454; large doors over wide rows since v5.10.693).

After the user's own app for Apple TV (DexHub/Scout). WindowXMLDialog on dexhub_scout*.xml
(tools/discover/page_xml.py). Its ways in stand one beside another across the screen (300), alive
while the viewer is at one: the world map, picks, a title by chance, mood, time, the best rated,
collections, the calendar. Under them come the rows (401-410, each in its group 501-510); the title
the cursor is on has the whole screen behind them. 101-103: all, films, series.

Two workers read the rows (Trakt's first), each shows as it comes; one that came back empty is
hidden and the up/down links skip it. OK opens the title, the context key plays a film.
"""
import datetime
import random
import threading
import time

import xbmc
import xbmcgui

from .. import discover_feed as F
from .. import lazy_tb as traceback
from .sport_page import take_focus
from .rtl_lists import RtlWindow

KINDS = {101: 'all', 102: 'movie', 103: 'series'}
# the rows down the page, as tools/discover/page_xml.py drew them
SECTIONS = ((1, 'foryou', 'wide'), (2, 'trending', 'tall'), (3, 'top10', 'rank'), (4, 'time', 'wide'), (5, 'mood', 'wide'),
            (6, 'toprated', 'wide'), (7, 'weekend', 'day'), (8, 'anticipated', 'tall'), (9, 'collections', 'folder'), (10, 'calendar', 'day'))
DOORS, ROWS, DRAW = 300, 500, 330
HIGH = {'tall': 453, 'rank': 453}       # a row and the room under it; the wide ones:
WIDE_ROW = 386
ROW_Y, PEEK_Y, GLIDE = 540, 950, 0.34   # the row the cursor is in; the first one under the doors; seconds
# the doors: (key, its light, what it shows)
WAYS = (('world', '663F6FB0', 'picture'), ('foryou', '66B7791F', 'picture'), ('surprise', '80E98A1E', 'strip'), ('mood', '667C3AED', 'picture'),
        ('time', '66158060', 'picture'), ('toprated', '66BE185D', 'picture'), ('collections', '66576A8E', 'picture'), ('calendar', '669F1239', 'picture'))
LANDS = ('SA', 'EG', 'KR', 'US', 'JP', 'TR', 'FR', 'IN', 'ES', 'GB')      # media/discover/land_<code>.jpg
NUMBER = dict((key, n) for n, key, _shape in SECTIONS)
CHIPS = {451: 'time', 452: 'mood'}
CHIPS_OF = {'time': 451, 'mood': 452}
A_LEFT, A_RIGHT, A_UP, A_DOWN = 1, 2, 3, 4
A_CONTEXT, A_MENU, A_PLAY = 117, 163, 79
A_BACK = {9, 10, 92, 216, 247, 257, 275, 61448, 61467}
MONTHS_AR = ('يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر')
MONTHS_EN = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
DAYS_AR = ('الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد')
DAYS_EN = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def _t(ar, en):
    return en if F.english() else ar


def _item(label, label2='', art=None, **props):
    item = xbmcgui.ListItem(label, label2, offscreen=True)
    if art:
        item.setArt(art)
    for key, value in props.items():
        item.setProperty(key, '' if value is None else str(value))
    return item


def _date_words(day, weekday=True):
    english = F.english()
    text = '%d %s' % (day.day, (MONTHS_EN if english else MONTHS_AR)[day.month - 1])
    if weekday:
        text = '%s · %s' % ((DAYS_EN if english else DAYS_AR)[day.weekday()], text)
    return text


def _length(minutes):
    minutes = int(minutes or 0)
    if not minutes:
        return ''
    hours, rest = divmod(minutes, 60)
    if not hours:
        return _t('%d د', '%dm') % rest
    return (_t('%dس %dد', '%dh %dm') % (hours, rest)) if rest else (_t('%d ساعة', '%dh') % hours)


def _meta(row):
    parts = [row.get('year') or '', _t('مسلسل', 'Series') if row.get('kind') == 'series' else _t('فيلم', 'Movie')]
    if row.get('genres'):
        parts.append(row['genres'][0] or '')
    if row.get('rating'):
        parts.append('★ %s' % row['rating'])
    if row.get('kind') == 'movie':
        parts.append(_length(row.get('runtime')))
    return '  ·  '.join(part for part in parts if part)


class DiscoverWindow(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(DiscoverWindow, self).__init__(*args)
        self.app = kwargs.get('app')
        self.state = kwargs.get('state') if isinstance(kwargs.get('state'), dict) else {}
        self.media = self.state.get('media') or 'all'
        self.chips = self.state.get('chips') or {'time': 'mid', 'mood': 'tense'}
        self.rows, self.places = {}, {}
        self.watched = set()
        self.next_title = None
        self.next_action = None
        self.next_folder = None
        self._gen = 0
        self._threads = []
        self._lock = threading.Lock()
        self._inited = False
        self._closing = False
        self._covered = False
        self._tiles = []
        self.doors = {}                 # key -> its item
        self.scene = {}                 # key -> what it shows in turn, and where that stands
        self.glide = (PEEK_Y, PEEK_Y, 0.0)
        self.at = 0                     # the row the cursor is in; 0: the doors

    # ---------------------------------------------------------- lifecycle
    def onInit(self):
        if self._inited:
            return
        self._inited = True
        for key, text in (('all', _t('الكل', 'All')), ('movie', _t('أفلام', 'Movies')), ('series', _t('مسلسلات', 'Series')),
                          ('enter', _t('ادخل', 'Open'))):
            self.setProperty('dw.t.%s' % key, text)
        try:
            from .. import trakt as K
            linked = K.linked()
        except Exception:
            linked = False
        self.setProperty('dw.t.account', '' if linked else _t('اربط Trakt من الإعدادات لاقتراحات لك', 'Link Trakt in Settings for picks of your own'))
        self.setProperty('dw.media', self.media)
        self._words(personal=linked)
        for chip_id in CHIPS:
            self._fill_chips(chip_id)
        self._fill_doors()
        self._go(PEEK_Y, still=True)
        self.setFocusId(DOORS)          # (it had no doors when the window gave it the cursor)
        self._later(self._read_watched)
        self._load_all()
        self._later(self._live)

    def _later(self, job):
        from .. import profile_scope
        thread = threading.Thread(target=profile_scope.capture(job), name='DexHub-discover')
        thread.daemon = True
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()

    def _read_watched(self):
        from .. import calendar_feed
        self.watched = set(calendar_feed.watched_keys())

    def close_window(self):
        self._closing = True
        self.close()

    def on_cover(self):
        self._covered = True

    def on_uncover(self):
        self._covered = False

    def on_close(self):
        self._closing = True
        # its threads stop on _closing; the call's end waits for any left (default.py)
        from .app import join_briefly
        join_briefly(self._threads)

    # ---------------------------------------------------------- the doors
    def _fill_doors(self):
        names = {
            'world': (_t('خريطة العالم', 'World map'), _t('طِر بين الدول، وشف وش تنتج كل دولة', 'Fly between countries and see what each one makes')),
            'foryou': (_t('لك أنت', 'For you'), _t('من ذوقك واللي شفته', 'From your taste and what you watched')),
            'surprise': (_t('فاجئني', 'Surprise me'), _t('خلّ Dex Hub يختار لك الليلة', 'Let Dex Hub pick tonight')),
            'mood': (_t('وش مزاجك؟', 'Your mood'), _t('يفرّح، يحبس الأنفاس، أو يشغّل العقل', 'Feel-good, edge of your seat or mind-bending')),
            'time': (_t('كم عندك وقت؟', 'How much time?'), _t('أفلام على قد سهرتك', 'Films that fit your evening')),
            'toprated': (_t('روائع السينما', 'The greats'), _t('الأعلى تقييمًا على مر السنين', 'The best rated of all time')),
            'collections': (_t('الكوليكشن', 'Collections'), _t('مجموعاتك كلها في مكان واحد', 'All of yours in one place')),
            'calendar': (_t('الجديد والقادم', 'New and coming'), _t('حلقات مسلسلاتك والأفلام الجاية، كل شيء بيومه', 'Your next episodes and the films to come, each on its day')),
        }
        items = []
        for n, (key, tint, kind) in enumerate(WAYS, 1):
            item = xbmcgui.ListItem(*names[key])
            item.setProperties({'n': str(n), 'key': key, 'sign': key, 'tint': tint, 'kind': kind})
            self.doors[key] = item
            items.append(item)
        # an endless line: mirrored, the second door is the one before the first
        control = self.getControl(DOORS)
        control.addItems(items[:1] + items[:0:-1] if self.rtl_on else items)
        home = self._home()
        self.scene['world'] = {'at': 0, 'all': [home] * (home in LANDS) + [code for code in LANDS if code != home]}
        self._turn('world', 0)
        control.selectItem(self._door_place(self.state.get('door') or 'world'))

    @staticmethod
    def _home():
        from .. import world_feed
        return world_feed.home()

    def _door_place(self, key):
        n = next((n for n, way in enumerate(WAYS) if way[0] == key), 0)
        return (len(WAYS) - n) % len(WAYS) if self.rtl_on else n

    def _door(self):
        """The door the cursor is at."""
        place = self.getControl(DOORS).getSelectedPosition()
        return next((way[0] for way in WAYS if self._door_place(way[0]) == place), 'world')

    def _dress(self, key):
        """A door shows what its row has."""
        rows = [row[1] if isinstance(row, tuple) else row for row in self.rows.get(NUMBER.get(key, 0)) or []]
        if key in ('trending', 'top10'):
            pool, seen = [], set()
            for name in ('trending', 'top10'):
                for row in self.rows.get(NUMBER[name]) or []:
                    if row.get('poster') and row['key'] not in seen:
                        seen.add(row['key'])
                        pool.append(row)
            if len(pool) >= 5:
                self.scene['surprise'] = {'at': 0, 'all': pool}
                self._turn('surprise', 0)
        elif key in self.doors and rows:
            self.scene[key] = {'at': 0, 'all': [row for row in rows if row.get('fanart') or row.get('cover')] or rows, 'posters': rows}
            self._turn(key, 0)

    def _turn(self, key, step=1):
        """The next thing a door has to show."""
        scene, item = self.scene.get(key), self.doors.get(key)
        if not scene or not item or not scene['all']:
            return
        scene['at'] = at = (scene['at'] + step) % len(scene['all'])
        one = scene['all'][at]
        if key == 'world':
            from .. import world_feed
            page = world_feed.kept(one, 'popular', 'all') or {}
            names = self._lands()
            item.setArt(dict([('fanart', '%s/resources/media/discover/land_%s.jpg' % (self.app.addon_path, one))] +
                             [('p%d' % (n + 1), row['poster']) for n, row in enumerate((page.get('rows') or [])[:4])]))
            item.setProperty('note', names.get(one, one))
        elif key == 'surprise':
            item.setArt(dict(('p%d' % (n + 1), scene['all'][(at + n) % len(scene['all'])]['poster']) for n in range(5)))
        else:
            posters = [row.get('poster') or row.get('cover') or (row.get('posters') or [''])[0] for row in scene['posters'][:4]]
            item.setArt(dict([('fanart', one.get('fanart') or one.get('cover') or one.get('poster') or '')] +
                             [('p%d' % (n + 1), url) for n, url in enumerate(posters)]))
            item.setProperty('note', one.get('title') or '')

    def _lands(self):
        if not self.__dict__.get('_land_names'):
            import json
            import os
            with open(os.path.join(self.app.addon_path, 'resources', 'media', 'world', 'countries.json'), encoding='utf-8') as handle:
                self._land_names = dict((c['c'], c['en' if F.english() else 'ar']) for c in json.load(handle)['countries'])
        return self._land_names

    def _live(self):
        """The door in the middle goes on to its next picture every few seconds."""
        from .. import world_feed
        lands, read = self.scene['world']['all'], 0
        since, last = time.time(), ''
        while not self._closing:
            xbmc.sleep(200)
            if self._closing or self._covered or self.at:
                since = time.time()
                continue
            if read < len(lands):
                # the map's posters, a country ahead of it
                if read <= self.scene['world']['at'] + 1:
                    if world_feed.page(lands[read], 'popular', 'all') is not None and read == self.scene['world']['at']:
                        self._turn('world', 0)
                    read += 1
            try:
                key = self._door()
            except Exception:
                continue
            if key != last:
                since, last = time.time(), key
            elif time.time() - since > (3.2 if key == 'surprise' else 5.5):
                since = time.time()
                self._turn(key)

    def _enter_door(self):
        key = self._door()
        self.state['door'] = key
        if key == 'world':
            from .world_page import open_world
            scene = self.scene['world']
            open_world(self.app, {'country': scene['all'][scene['at']]})
        elif key == 'surprise':
            if not self.getProperty('dw.draw'):
                self._later(self._draw_one)
        elif key == 'calendar':
            from .calendar_page import open_calendar
            if not open_calendar(self.app):
                self.close_window()     # a title was opened from it: it shows over the Home
        elif self.rows.get(NUMBER[key]):
            self.setFocusId(CHIPS_OF.get(key) or 400 + NUMBER[key])

    # ---------------------------------------------------------- a title by chance
    def _draw_one(self):
        pool, seen = [], set()
        for key in ('foryou', 'trending', 'toprated', 'mood', 'time', 'top10'):
            for row in self.rows.get(NUMBER[key]) or []:
                if row.get('poster') and row['key'] not in seen and row['key'] not in self.watched:
                    seen.add(row['key'])
                    pool.append(row)
        if len(pool) < 6:
            return
        random.shuffle(pool)
        pool = pool[:26]
        end = len(pool) - 3
        control = self.getControl(DRAW)
        control.reset()
        for name in ('title', 'meta', 'fanart'):
            self.setProperty('dw.draw.%s' % name, '')
        self.setProperty('dw.draw', 'run')
        control.addItems([_item(row['title'], '', {'poster': row['poster']}) for row in pool])
        control.selectItem(2)
        take_focus(self, DRAW)
        for at in range(3, end + 1):
            left = end - at
            xbmc.sleep(95 if left > 7 else 95 + (8 - left) * 38)
            if self._closing or self.getProperty('dw.draw') != 'run':
                return
            control.selectItem(at)
        xbmc.sleep(260)
        row = self.drawn = pool[end]
        self.setProperty('dw.draw.title', row['title'])
        self.setProperty('dw.draw.meta', _meta(row))
        self.setProperty('dw.draw.fanart', row.get('fanart') or '')
        self.setProperty('dw.draw', 'done')
        for _ in range(18):
            xbmc.sleep(100)
            if self._closing or self.getProperty('dw.draw') != 'done':
                return
        self._take_drawn()

    def _take_drawn(self):
        row, self.drawn = self.__dict__.get('drawn'), None
        if row:
            self._open(row)
            xbmc.sleep(500)
        self._stop_draw()

    def _stop_draw(self):
        self.setProperty('dw.draw', '')
        if not self._closing:
            self.setFocusId(DOORS)

    # ---------------------------------------------------------- the rows' places
    def _go(self, y, still=False):
        """The rows glide to y, from where they are at this moment."""
        old, new, began = self.glide
        part = 1 - (1 - min(1.0, max(0.0, (time.time() - began) / GLIDE))) ** 3
        now = y if still else old + (new - old) * part
        self.glide = (now, y, time.time())
        self.getControl(ROWS).setAnimations([('conditional', 'effect=slide start=0,%.1f end=0,%.1f time=%d tween=cubic easing=out condition=true reversible=false'
                                              % (now, y, 0 if still else int(GLIDE * 1000)))])

    def _lay(self):
        """The rows that have titles one under another: {row: its place}."""
        y, places = 0, {}
        for n, _key, shape in SECTIONS:
            if self.rows.get(n):
                places[n] = y
                self.getControl(ROWS + n).setPosition(0, y)
                y += HIGH.get(shape, WIDE_ROW)
        self.places = places

    def _stand(self, n, still=False):
        """The cursor is in row n, or at the doors (0)."""
        self.at = n
        self.setProperty('dw.at', str(n))
        self.setProperty('dw.low', '1' if n else '')
        y = ROW_Y - self.places.get(n, 0) if n else PEEK_Y
        if y != self.glide[1] or still:
            self._go(y, still)

    # ---------------------------------------------------------- words
    def _words(self, personal=False):
        words = {
            'trending': (_t('حديث الناس هالأسبوع', 'What everyone is watching'), _t('رائج الآن', 'Trending now')),
            'foryou': ((_t('مختار لك من Trakt', 'Picked for you on Trakt') if personal else
                        _t('على حسب آخر شي شفته', 'From what you watched last')), _t('مقترح لك', 'Your next obsession')),
            'top10': (_t('الأكثر مشاهدة هالأسبوع', 'Most watched this week'), 'Top 10'),
            'weekend': (_t('على قد سهراتك', 'Fits your evenings'), _t('خطة الويكند', 'Your weekend plan')),
            'time': (_t('مختار على وقتك', 'Picked to fit'), _t('كم عندك وقت الليلة؟', 'How much time tonight?')),
            'toprated': (_t('الأعلى تقييمًا على TMDb', 'Best rated on TMDb'), _t('صُنع للشاشة الكبيرة', 'Made for the big screen')),
            'mood': (_t('على مزاجك', 'Tuned to your taste'), _t('وش مزاجك الليلة؟', 'What is your mood?')),
            'anticipated': (_t('ينتظره الكل على Trakt', 'Everyone is waiting'), _t('المترقَّب', 'Most anticipated')),
            'collections': (_t('مجموعاتك', 'Your collections'), _t('الكوليكشن', 'Collections')),
            'calendar': (_t('من تقويمك', 'From your calendar'), _t('الجديد والقادم', 'New and coming')),
        }
        for n, key, _shape in SECTIONS:
            eyebrow, heading = words[key]
            self.setProperty('dw.s%d.eyebrow' % n, eyebrow)
            self.setProperty('dw.s%d.heading' % n, heading)

    def _chip_list(self, key):
        if key == 'time':
            return (('short', _t('أقل من 90 د', 'Under 90 min')), ('mid', _t('ساعتين تقريبًا', 'About 2 hours')),
                    ('long', _t('سهرة طويلة', 'A long night')))
        return (('feel', _t('يفرّح', 'Feel-good')), ('tense', _t('يحبس الأنفاس', 'Edge of your seat')),
                ('mind', _t('يشغّل العقل', 'Mind-bending')))

    def _fill_chips(self, chip_id):
        key = CHIPS[chip_id]
        control = self.getControl(chip_id)
        pos = control.getSelectedPosition()
        control.reset()
        now = self.chips.get(key)
        control.addItems([_item(text, sel='1' if value == now else '') for value, text in self._chip_list(key)])
        control.selectItem(pos if pos > 0 else next((n for n, one in enumerate(self._chip_list(key)) if one[0] == now), 0))

    # ---------------------------------------------------------- reading
    def _load_all(self):
        self._gen += 1
        gen = self._gen
        with self._lock:
            self.rows = {}
            for n, _key, _shape in SECTIONS:
                # v5.10.525: hidden until its titles are in, as on the collection
                # page (an empty list takes no focus: the first section in was
                # the last focusable one, and Kodi scrolled the page to its end)
                self.setProperty('dw.s%d.off' % n, '1')
                self.getControl(400 + n).reset()
            self._wire()
        media = self.media

        def trakt_side():
            foryou, _personal = self._section(gen, 'foryou', lambda: F.for_you(media), src_of=lambda p: 'Trakt' if p else 'TMDb')
            trending, _src = self._section(gen, 'trending', lambda: F.trending(media))
            self._section(gen, 'top10', lambda: F.most_watched(media))
            top, _src = self._section(gen, 'toprated', lambda: F.top_rated(media))
            self._section(gen, 'weekend', lambda: (F.weekend([foryou, trending, top]), ''))
            self._section(gen, 'anticipated', lambda: F.anticipated(media))
            self._letter(gen)

        def tmdb_side():
            self._section(gen, 'time', lambda: (F.by_time(self.chips['time'], media, 'popular', F.empty_filter(), (),
                                                          limit=F.PAGE), 'TMDb'))
            self._section(gen, 'mood', lambda: (F.by_mood(self.chips['mood'], media, 'popular', F.empty_filter(), (),
                                                          limit=F.PAGE), 'TMDb'))
            self._section(gen, 'calendar', lambda: (F.tickets(media, limit=F.PAGE), ''))
            self._tiles = F.folders()
            self._section(gen, 'collections', lambda: (F.cards(self._tiles), ''))
            gone = lambda: self._closing or gen != self._gen
            if self._tiles and F.read_posters(self._tiles, self.app.api(), cancelled=gone) and not gone():
                self._show(gen, 'collections', F.cards(self._tiles), '')
        self._later(trakt_side)
        self._later(tmdb_side)

    def _section(self, gen, key, read, src_of=None):
        """Read one section (a worker) and show it: (rows, what read returned second)."""
        if self._closing or gen != self._gen:
            return [], ''
        try:
            rows, second = read()
        except Exception:
            xbmc.log('[DexHub] discover %s: %s' % (key, traceback.format_exc()), xbmc.LOGWARNING)
            rows, second = [], ''
        self._show(gen, key, rows or [], src_of(second) if src_of else second)
        return rows or [], second

    def _show(self, gen, key, rows, src):
        n = NUMBER[key]
        items = [self._row_item(key, row, index) for index, row in enumerate(rows)]
        with self._lock:
            if self._closing or gen != self._gen:
                return
            self.rows[n] = rows
            control = self.getControl(400 + n)
            pos = control.getSelectedPosition()
            control.reset()
            control.addItems(items)
            if 0 <= pos < len(items):
                control.selectItem(pos)
            self.setProperty('dw.s%d.off' % n, '' if rows else '1')
            self._lay()
            self._wire()
            back = self.state.get('back_to')
            returned = bool(rows and back and back[0] == 400 + n)
            if returned:
                # v5.10.533: back from a catalog, on the card it was opened from
                control.selectItem(min(back[1], len(items) - 1))
                self.state.pop('back_to', None)
            if self.at:
                self._stand(self.at)    # a row came in above the cursor's
        self._dress(key)
        if returned:
            take_focus(self, 400 + n)
            self._describe(400 + n)

    def _letter(self, gen):
        """The titles' own lettering, row by row down the page."""
        for n, key, _shape in SECTIONS:
            if key == 'collections':
                continue
            rows = self.rows.get(n) or []
            gone = lambda: self._closing or gen != self._gen or self.rows.get(n) is not rows
            for at, url in F.logos([row[1] if key == 'weekend' else row for row in rows], gone):
                with self._lock:
                    if gone():
                        break
                    self.getControl(400 + n).getListItem(at).setArt({'clearlogo': url})
                if self.at == n and self._row_at(400 + n)[1] is (rows[at][1] if key == 'weekend' else rows[at]):
                    self.setProperty('dw.f.logo', url)

    def _row_item(self, key, row, index):
        day = None
        if key == 'weekend':
            day, row = row
        art = {'poster': row.get('poster') or row.get('cover') or '', 'fanart': row.get('fanart') or row.get('cover') or row.get('poster') or '',
               'clearlogo': '' if key == 'collections' else F.kept_logo(row)}
        props = {'watched': '1' if row.get('key') in self.watched else '', 'line': '  ·  '.join(p for p in (
            row.get('year'), '' if key in ('trending', 'top10') else _t('مسلسل', 'Series') if row.get('kind') == 'series' else _t('فيلم', 'Movie'),
            '★ %s' % row['rating'] if row.get('rating') else '') if p)}
        if key == 'collections':
            count = row.get('count') or 0
            props['line'] = (_t('%d كتالوج', '%d catalogs') % count) if count != 1 else _t('كتالوج واحد', '1 catalog')
        elif key == 'weekend':
            props['day'] = _t('ليلة الخميس', 'Thursday night') if day.weekday() == 3 else (DAYS_EN if F.english() else DAYS_AR)[day.weekday()]
        elif key == 'calendar':
            props['day'] = _date_words(datetime.date.fromisoformat(row['date'])) if row.get('date') else ''
            props['line'] = '  ·  '.join(p for p in (row.get('code'), row.get('sub')) if p)
        elif key == 'top10':
            props['rank'] = '%s/resources/media/homeui/rank/rank_side_%d.png' % (self.app.addon_path, index + 1)
        elif key == 'anticipated':
            try:
                props['line'] = '%s %s' % (_date_words(datetime.date.fromisoformat(row['date'][:10]), weekday=False), row['date'][:4])
            except (KeyError, ValueError, TypeError):
                pass
        return _item(row.get('title') or '', '', art, **props)

    # ---------------------------------------------------------- moving
    def _focusables(self):
        """The ids down the page: each shown section (its chips first)."""
        out = []
        for n, key, _shape in SECTIONS:
            if not self.rows.get(n):
                continue
            if key in CHIPS_OF:
                out.append(CHIPS_OF[key])
            out.append(400 + n)
        return out

    def _wire(self):
        """Up and down skip the sections not shown (empty or still reading)."""
        try:
            chain = self._focusables()
            doors = self.getControl(DOORS)
            doors.controlUp(self.getControl([cid for cid, kind in KINDS.items() if kind == self.media][0]))
            doors.controlDown(self.getControl(chain[0] if chain else DOORS))
            previous = DOORS
            for index, cid in enumerate(chain):
                control = self.getControl(cid)
                control.controlUp(self.getControl(previous))
                control.controlDown(self.getControl(chain[index + 1] if index + 1 < len(chain) else cid))
                previous = cid
        except (RuntimeError, IndexError, TypeError):
            pass

    def _row_at(self, cid):
        n = cid - 400
        rows = self.rows.get(n) or []
        try:
            pos = self.getControl(cid).getSelectedPosition()
        except RuntimeError:
            return None, None
        if not 0 <= pos < len(rows):
            return None, None
        row = rows[pos]
        if SECTIONS[n - 1][1] == 'weekend':
            row = row[1]
        return SECTIONS[n - 1][1], row

    def _describe(self, cid):
        """The title the cursor is on has the screen."""
        key, row = self._row_at(cid)
        if not row:
            return
        heading = self.getProperty('dw.s%d.heading' % (cid - 400))
        for name, value in (('fanart', row.get('fanart') or row.get('cover') or row.get('poster') or ''), ('title', row.get('title') or ''),
                            ('logo', '' if key == 'collections' else F.kept_logo(row)), ('plot', F.lines(row.get('plot'))),
                            ('place', _t('اكتشف  ›  %s', 'Discover  ›  %s') % heading),
                            ('meta', row.get('group') or '' if key == 'collections' else
                             '  ·  '.join(p for p in (_date_words(datetime.date.fromisoformat(row['date'])), row.get('code'), row.get('sub')) if p)
                             if key == 'calendar' and row.get('date') else _meta(row))):
            self.setProperty('dw.f.%s' % name, value)

    def onAction(self, action):
        aid = action.getId()
        if self.getProperty('dw.draw'):
            # a title is being drawn: OK takes it, Back leaves it
            if aid in A_BACK:
                self._stop_draw()
            return
        if aid in A_BACK:
            if self.at:
                self.setFocusId(DOORS)
            else:
                self.close_window()
            return
        focus = self.getFocusId()
        if aid in (A_LEFT, A_RIGHT) and KINDS.get(focus) not in (None, self.media):
            self._set_media(KINDS[focus])
        elif aid in (A_LEFT, A_RIGHT) and focus in CHIPS:
            self._pick_chip(focus)
        elif 401 <= focus <= 410:
            if aid in (A_LEFT, A_RIGHT, A_UP, A_DOWN):
                self._describe(focus)
            elif aid in (A_CONTEXT, A_MENU, A_PLAY):
                _key, row = self._row_at(focus)
                if row:
                    self._play(row)

    def onFocus(self, cid):
        if 401 <= cid <= 410:
            self._describe(cid)
            self._stand(cid - 400)
        elif cid in CHIPS:
            self._describe(400 + NUMBER[CHIPS[cid]])
            self._stand(NUMBER[CHIPS[cid]])
        elif cid == DOORS or cid in KINDS:
            self._stand(0)

    def _set_media(self, media):
        self.media = media
        self.state['media'] = media
        self.setProperty('dw.media', media)
        self._load_all()

    def _pick_chip(self, chip_id):
        key = CHIPS[chip_id]
        chips = self._chip_list(key)
        pos = self.getControl(chip_id).getSelectedPosition()
        if not 0 <= pos < len(chips) or chips[pos][0] == self.chips.get(key):
            return
        value = chips[pos][0]
        self.chips[key] = value
        self.state['chips'] = self.chips
        self._fill_chips(chip_id)
        gen, media = self._gen, self.media
        read = F.by_time if key == 'time' else F.by_mood

        def job():
            rows = read(value, media, 'popular', F.empty_filter(), (), limit=F.PAGE)
            if self.chips.get(key) == value:
                self._show(gen, key, rows, 'TMDb')
                self._describe(400 + NUMBER[key])
                self._letter(gen)
        self._later(job)

    def onClick(self, cid):
        if cid in KINDS:
            if KINDS[cid] != self.media:
                self._set_media(KINDS[cid])
        elif cid == DOORS:
            self._enter_door()
        elif cid == DRAW:
            if self.getProperty('dw.draw') == 'done':
                self._take_drawn()
        elif cid in CHIPS:
            self._pick_chip(cid)
        elif 401 <= cid <= 410:
            _key, row = self._row_at(cid)
            if row:
                self._open(row)

    # ---------------------------------------------------------- doing
    def _open(self, row):
        if row.get('kind') == 'folder':
            # v5.10.533: opened from here, so Back comes here, to this card (it
            # was started and forgotten, and Back went to the Home)
            self.next_folder = (row.get('ref') or {}, row.get('title') or '')
            cid = self.getFocusId()
            if 401 <= cid <= 410:
                self.state['back_to'] = (cid, self.getControl(cid).getSelectedPosition())
        else:
            query = {'m': row.get('kind'), 'title': row.get('title') or '', 'tmdb': row.get('tmdb') or '',
                     'imdb': row.get('imdb') or ''}
            # v5.10.519: over this page, which stays (it closed and Back went to the Home)
            from ..skinui.items import title_over_window
            if title_over_window(self, query):
                return
            self.next_title = query
        self.close_window()

    def _play(self, row, open_row=None):
        if open_row is None:
            open_row = self._open
        if row.get('kind') == 'folder' or row.get('kind') != 'movie':
            open_row(row)
            return
        from .. import reminders, tmdb_direct as T
        imdb = row.get('imdb')
        if not imdb:
            try:
                imdb = (T._request('/movie/%s/external_ids' % row['tmdb'], {}, timeout=6, max_attempts=1) or {}).get('imdb_id')
            except Exception:
                imdb = ''
        if not imdb:
            open_row(row)
            return
        self.next_action = reminders._opener({'kind': 'movie', 'imdb': imdb, 'tmdb': row['tmdb'], 'title': row.get('title') or '',
                                              'poster': row.get('poster') or '', 'fanart': row.get('fanart') or ''}, play=True)
        self.close_window()


def _open_folder(app, ref, title):
    """The collection over this page; True when Back brought the user back
    here. Its classic look and other skins keep their own route."""
    from urllib.parse import parse_qsl, urlsplit
    from ..settings_cache import cached_addon
    from ..skinui import folderpage
    url = folderpage.page_url(ref, title)
    if xbmc.getSkinDir() != 'skin.dexhub' or (cached_addon().getSetting('collection_look') or 'sections') == 'classic':
        xbmc.executebuiltin('RunPlugin("%s")' % url)
        return False
    from .collection_page import open_collection
    return bool(open_collection(app, dict(parse_qsl(urlsplit(url).query))))


def page_is_calendar(row):
    return 'code' in row and 'out' in row


def open_discover(app):
    """The page; a title opened from it shows over the Home and the page comes back after it."""
    from . import ui_size
    from .app import _details_tile
    state = {}
    while True:
        window = DiscoverWindow(ui_size.one_size('dexhub_scout.xml'), app.addon_path, 'Default', '1080i', app=app, state=state)
        app._show(window)
        query, action, folder = window.next_title, window.next_action, window.next_folder
        del window
        if folder:
            if _open_folder(app, *folder):
                continue
            return
        if action:
            xbmc.executebuiltin('RunPlugin("%s")' % action)
            return
        if not query:
            return
        try:
            from ..skinui.items import title_here, title_target
            skin_page = title_here()
        except Exception:
            skin_page, title_target = False, None
        if skin_page and title_target is not None:
            xbmc.executebuiltin('RunPlugin("%s")' % title_target(query))
            return
        try:
            app.open_details(_details_tile(query))
        except Exception:
            xbmc.log('[DexHub] discover: title page failed:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
            return
