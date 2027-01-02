# -*- coding: utf-8 -*-
"""DexWorld (v5.10.496; its parts as large living doors since v5.10.694): the page of https://blocks.dexworld.cc.

WindowXMLDialog on dexhub_blocks*.xml (tools/discover/blocks_xml.py), after Dex Hub for Apple TV. The skin's bar
opens it (action home_dexworld). From the site's JSON (dexworld.py), its parts from dexworld_look.py:

- 300, the doors: eleven parts, each with a scene of its own (titles with their lettering, brands lit in turn,
  a platform's first three, faces before a film of theirs, moods by pictures, a wall of posters);
- rows 1-24 (group 500+n): titles and lists on wide cards (700+n), faces on tall ones (600+n). A card is drawn
  by what its list is about: a brand's logo, a country's flag, a decade's figures, or three of its posters.
  The title or the list the cursor is on has the whole screen;
- OK on a door opens its part: all its rows, and all, films or series over them (120);
- OK on a list, or on the last card of a row, opens it whole in this window (910), with Pick for me (121);
- Menu on a row: See all, Add to a section of the bar; Play plays a film.

Rows are filled as the cursor nears them, and only those near it are drawn. Back: list, rows, doors, out.
"""
import random
import re
import textwrap
import threading
import time

import xbmc
import xbmcgui

from .. import dexworld as D
from .. import discover_feed as F
from .. import lazy_tb as traceback
from . import dexworld_look as L
from .discover_page import (A_BACK, A_LEFT, A_RIGHT, A_UP, A_DOWN, A_CONTEXT, A_MENU, A_PLAY, ROW_Y, WIDE_ROW, HIGH,
                            DiscoverWindow, _item, _meta)
from .sport_page import take_focus
from .rtl_lists import RtlWindow

SLOTS, FACE_SLOTS = 24, 12
KINDS, CHOICES, DOORS, ROWS, WHOLE = 120, 121, 300, 500, 910
CHIP = {KINDS: 150, CHOICES: 174}       # how wide one of them is
FACE, WIDE = 600, 700
PEEK = 898                      # where the first row waits under the doors
PACE = {'titles': 5.5, 'faces': 5.0, 'top': 5.0}        # seconds a scene stays; the rest 3.2
PLACES = {'titles': 5, 'faces': 5, 'brands': 9, 'tiles': 9, 'wall': 10, 'top': 3}


def _t(ar, en):
    return en if D.lang() == 'en' else ar


def _title_row(entry):
    return {'kind': 'series' if entry.get('type') == 'tv' else 'movie', 'tmdb': str(entry.get('tmdb') or ''), 'imdb': entry.get('imdb') or '',
            'title': entry.get('title') or '', 'poster': entry.get('poster') or '', 'fanart': sharp(entry.get('backdrop') or ''),
            'logo': entry.get('logo') or '', 'year': str(entry.get('year') or ''), 'rating': str(entry.get('rating') or ''), 'rank': entry.get('rank'),
            'key': '%s:%s' % ('series' if entry.get('type') == 'tv' else 'movie', entry.get('tmdb') or '')}


def sharp(url):
    """The site gives pictures 780 wide; one fills the screen here."""
    return re.sub(r'(image\.tmdb\.org/t/p/)w780/', r'\1w1280/', url)


def soft(url):
    """And a card needs no more than that."""
    return re.sub(r'(image\.tmdb\.org/t/p/)(w1280|original)/', r'\1w780/', url or '')


def broken(name, width):
    """A name on a card, in lines of its own."""
    most = 2 if width < 15 else 3
    if re.search('[\u0600-\u06ff]', name):
        return F.lines(name, width=width, most=most)
    out = textwrap.wrap(name, width - 1)
    return '\n'.join(out[:most]) + ('…' if len(out) > most else '')


def plus(text):
    """Disney+ and Apple TV+ keep their sign after them in an Arabic line."""
    return re.sub(r'(?<=[A-Za-z0-9])\+(?![A-Za-z0-9\u200e])', '+\u200e', text) if re.search('[\u0600-\u06ff]', text or '') else text or ''


def about_lines(words):
    """A door's line in two at most."""
    return (F.lines(words, width=44, most=2).split('\n') + ['', ''])[:2] if re.search('[\u0600-\u06ff]', words or '') else _halves(words, 44)


def _halves(words, width):
    out = ['', '']
    for word in str(words or '').split():
        at = 0 if not out[1] and len(out[0]) + len(word) < width else 1
        out[at] = (out[at] + ' ' + word).strip()
    return out


class DexWorldWindow(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(DexWorldWindow, self).__init__(*args)
        self.app = kwargs.get('app')
        self.rtl_on = bool(args) and '_rtl' in str(args[0])
        self.state = kwargs.get('state') if isinstance(kwargs.get('state'), dict) else {}
        self.state.setdefault('stack', [{'what': 'home'}])
        self.data, self.by_id, self.parts = {}, {}, []
        self.rows = {}            # n -> the site's row
        self.cards = {}           # n -> what its cards stand for, once filled
        self.more = {}            # a list's id -> its titles, read on their own
        self.places = {}
        self.scene = {}           # a door's place -> what it shows
        self.whole = None         # the list open whole
        self.watched = set()
        self.next_title = None
        self.next_action = None
        self.at = 0
        self.glide = (PEEK, PEEK, 0.0)
        self._gen = 0
        self._lock = threading.RLock()
        self._threads = []
        self._inited = False
        self._closing = False
        self._covered = False

    # ---------------------------------------------------------- lifecycle
    def onInit(self):
        if self._inited:
            return
        self._inited = True
        self.setProperty('dw.t.account', _t('جاري التحميل…', 'Loading…'))
        self.setProperty('dw.t.enter', _t('ادخل', 'Open'))
        self.setProperty('dw.at', '0')
        for n in range(1, SLOTS + 1):
            self.setProperty('dw.s%d.off' % n, '1')
        self._go(PEEK, still=True)
        self._later(self._load)
        self._later(self._read_watched)
        self._later(self._live)
        self._later(self._tell)

    _later = DiscoverWindow._later
    _go = DiscoverWindow._go
    _play_title = DiscoverWindow._play
    close_window = DiscoverWindow.close_window
    on_cover = DiscoverWindow.on_cover
    on_uncover = DiscoverWindow.on_uncover
    on_close = DiscoverWindow.on_close

    def _read_watched(self):
        from .. import calendar_feed
        self.watched = set(calendar_feed.watched_keys())

    def _load(self):
        try:
            self.data = D.page()
        except Exception:
            xbmc.log('[DexHub] dexworld page: %s' % traceback.format_exc(), xbmc.LOGWARNING)
            self.data = {}
        if self._closing:
            return
        if not self.data.get('rows'):
            self.setProperty('dw.t.account', _t('تعذر الوصول إلى DexWorld الآن', "DexWorld can't be reached now"))
            return
        self.data['rows'] = [dict(row, title=plus(row.get('title')), desc=plus(row.get('desc')),
                                  members=[dict(one, title=plus(one.get('title'))) if isinstance(one, dict) else one for one in row.get('members') or []])
                             for row in self.data['rows']]
        self.by_id = D.rows_by_id(self.data)
        self.parts = L.halls(self.data)
        self.setProperty('dw.t.account', '')
        self._render()

    # ---------------------------------------------------------- what a view has
    def _view(self):
        return self.state['stack'][-1]

    def _row_of(self, one):
        """A list as the page carries it, or by its name only."""
        known = self.by_id.get(one.get('id'))
        if known is None:
            known = self.by_id[one.get('id')] = {'id': one.get('id'), 'kind': 'block', 'title': one.get('title') or '', 'meta': '', 'items': [],
                                                 'style': 'ranked' if L.says_more(one.get('id')) else 'posters'}
        return known

    def _members(self, owner):
        """The lists of a collection, those the page carries and those it only names."""
        return [self._row_of(one if isinstance(one, dict) else {'id': one}) for one in owner.get('members') or []]

    def _titles(self, row, limit=40):
        """A list's titles at hand: on the page, or read before."""
        items = row.get('items') or self.more.get(row.get('id')) or []
        return [_title_row(one) for one in items[:limit] if one.get('tmdb') or one.get('imdb')]

    def _read(self, row):
        """A list the page only names, read from the site (kept half an hour on the disk)."""
        if row.get('items') or row.get('kind') == 'kit' or row.get('id') in self.more:
            return False
        found = (D.row_page(row.get('id') or '') or {})
        self.more[row.get('id')] = found.get('items') or []
        if found.get('total'):
            row['total'] = found['total']
            row['meta'] = row.get('meta') or self._count(found['total'])
        return True

    @staticmethod
    def _count(total):
        return _t('%s عنوان', '%s titles') % '{:,}'.format(int(total))

    # ---------------------------------------------------------- drawing
    def _render(self):
        view = self._view()
        if view['what'] == 'list':
            self._show_whole(view)
            return
        self.whole = None
        self.setProperty('dw.whole', '')
        if view['what'] == 'hall':
            part = next((one for one in self.parts if one['id'] == view['key']), None) or {'rows': [], 'title': ('', '')}
            rows, self.place = [self._row_of(row) for row in part['rows']], _t(*part['title'])
            kinds = set(one.get('type') == 'tv' for row in rows for one in row.get('items') or [])
            kind = view.get('kind') or ''
            if kind:
                rows = [row for row in rows if row.get('kind') == 'kit' or self._kept(row, kind)]
        else:
            rows, self.place, kinds, kind = L.under(self.data, self.parts), '', (), ''
        with self._lock:
            if self._closing:
                return
            self._gen += 1
            self.cards = {}
            self.rows = dict(enumerate(rows[:SLOTS], 1))
            for n in range(1, SLOTS + 1):
                row = self.rows.get(n)
                self.setProperty('dw.s%d.near' % n, '')
                self.setProperty('dw.s%d.off' % n, '' if row else '1')
                if row:
                    self.setProperty('dw.s%d.kind' % n, 'face' if self._is_faces(n) else 'wide')
                    self.setProperty('dw.s%d.heading' % n, row.get('title') or '')
                    self.setProperty('dw.s%d.eyebrow' % n, self._aside(row))
            self.setProperty('dw.kinds', '1' if len(kinds) > 1 else '')
            if len(kinds) > 1:
                self._fill_choices(KINDS, [(key, name) for key, name in (('', _t('الكل', 'All')), ('movie', _t('أفلام', 'Films')), ('series', _t('مسلسلات', 'Series')))], kind)
            if view['what'] == 'home':
                self._fill_doors()
            self._lay()
        if not self.rows:
            return
        n = min(view.get('row') or 0, len(self.rows)) or (0 if view['what'] == 'home' else 1)
        self._near(max(n, 1))
        self._wire()
        self._stand(n, still=True)
        if not n:
            take_focus(self, DOORS)
            return
        if view.pop('chips', None):
            take_focus(self, KINDS)
        else:
            if view.get('card'):
                self.getControl(self._list(n)).selectItem(view['card'])
            take_focus(self, self._list(n))
        self._describe(n)

    def _kept(self, row, kind):
        """The titles of a list of the kind asked for."""
        return [one for one in row.get('items') or self.more.get(row.get('id')) or [] if (one.get('type') == 'tv') == (kind == 'series')]

    def _shown(self, row, limit=40):
        kind = self._view().get('kind')
        if not kind:
            return self._titles(row, limit)
        return [_title_row(one) for one in self._kept(row, kind)[:limit] if one.get('tmdb') or one.get('imdb')]

    def _fill_choices(self, cid, choices, chosen):
        self.choices = getattr(self, 'choices', {})
        self.choices[cid] = [key for key, _name in choices]
        control = self.getControl(cid)
        control.reset()
        control.addItems([_item(name, sel='1' if key == chosen else '') for key, name in choices])
        width = CHIP[cid]           # they end at the page's far edge, however many
        control.setPosition(68 if self.rtl_on else 1920 - 68 - width * len(choices), control.getY())
        if chosen in self.choices[cid]:
            control.selectItem(self.choices[cid].index(chosen))

    def _is_faces(self, n):
        row = self.rows.get(n) or {}
        first = (row.get('members') or [{}])[0]
        return n <= FACE_SLOTS and row.get('kind') == 'kit' and L.subject(first.get('id') if isinstance(first, dict) else first)[0] == 'person'

    @staticmethod
    def _aside(row):
        """What stands beside a row's name: a collection's own line, a list's count."""
        if row.get('kind') == 'kit':
            return row.get('desc') or ''
        meta = [part.strip() for part in re.split(r'[·•]', row.get('meta') or '') if re.search(r'\d', part)]
        return meta[0] if meta else ''

    # ---------------------------------------------------------- the doors
    def _fill_doors(self):
        self.scene, items = {}, []
        for n, part in enumerate(self.parts, 1):
            lines = about_lines(_t(*part['about']))
            item = xbmcgui.ListItem(_t(*part['title']))
            item.setProperties({'n': str(n), 'sign': part['sign'], 'tint': '66' + part['tint'], 'kind': part['scene'], 'a1': lines[0], 'a2': lines[1]})
            if part['id'] == 'discs':
                item.setProperties({'m1': 'Blu-ray ISO', 'm2': 'Dolby Vision FEL', 'm3': '4K UHD'})
            elif part['id'] == 'now':
                item.setProperty('m0', (self.by_id.get('k:dexhub-now') or {}).get('desc') or '')
            items.append(item)
            self.scene[n - 1] = {'item': item, 'part': part, 'what': part['scene'], 'at': 0, 'all': None}
        control = self.getControl(DOORS)
        control.reset()
        control.addItems(items[:1] + items[:0:-1] if self.rtl_on else items)
        control.selectItem(self._door_place(min(self._view().get('door') or 0, len(items) - 1)))

    def _door_place(self, n):
        count = len(self.scene)
        return (count - n) % count if self.rtl_on else n

    def _door(self):
        place = self.getControl(DOORS).getSelectedPosition()
        return next((n for n in self.scene if self._door_place(n) == place), 0)

    def _dress(self, n, gen):
        """What a door shows, read once: a list of {'fanart', 'logo', 'note', 'pics'}, each in light in its turn."""
        scene = self.scene[n]
        part, what, many = scene['part'], scene['what'], PLACES[scene['what']]
        rows = [self._row_of(row) for row in part['rows']]
        shown, pictures, names = [], [], []
        if what == 'titles':
            lists, each, seen = [row for row in rows if row.get('kind') != 'kit'], {'arabic': 1, 'asia': 1, 'discs': 3}.get(part['id'], 2), set()
            for row in lists:
                self._read(row)
                good = [one for one in self._titles(row, 14) if one['fanart'] and one['poster'] and one['key'] not in seen][:each]
                seen.update(one['key'] for one in good)
                shown += [{'fanart': one['fanart'], 'logo': one['logo'] or F.kept_logo(one), 'note': one['title'], 'title': one} for one in good]
                if len(shown) >= many:
                    break
            shown = shown[:many]
            pictures = [one['title']['poster'] for one in shown]
        elif what == 'top':
            for row in rows:
                titles = self._titles(row, 3)
                if len(titles) == 3:
                    shown.append({'fanart': titles[0]['fanart'], 'logo': L.light(row.get('logo')), 'pics': [one['poster'] for one in titles]})
        elif what == 'wall':
            lists = [[one for one in self._titles(row, 6) if one['fanart'] and one['poster']] for row in rows if row.get('kind') != 'kit']
            seen = set()
            for deep in range(4):
                for titles in lists:
                    if deep < len(titles) and titles[deep]['key'] not in seen and len(shown) < many:
                        seen.add(titles[deep]['key'])
                        shown.append({'fanart': titles[deep]['fanart'], 'note': titles[deep]['title']})
                        pictures.append(titles[deep]['poster'])
        else:
            kits = [self._members(row) for row in rows if row.get('kind') == 'kit']
            if what == 'faces':
                lists = kits[0][:4] + [one for kit in kits[1:2] for one in kit[:1]]
            elif what == 'tiles':
                lists = [one for kit, count in zip(kits, (5, 2, 2)) for one in kit[:count]]
            else:
                lists = [one for one in kits[0] if one.get('logo')][:many]
            used = set()
            for row in lists:
                if self._closing or gen != self._gen:
                    return
                self._read(row)
                titles = [one for one in self._titles(row, 12) if one['fanart']]
                one = next((one for one in titles if one['key'] not in used), titles[0] if titles else None)
                kind, value = L.subject(row.get('id'), row.get('logo'))
                art = L.picture(kind, value) if what == 'faces' else L.light(row.get('logo')) if what == 'brands' else soft(one['fanart']) if one else ''
                if not one or not art:
                    continue
                used.add(one['key'])
                shown.append({'fanart': one['fanart'], 'note': row.get('title') or ''})
                pictures.append(art)
                names.append(row.get('title') or '')
        with self._lock:
            if self._closing or gen != self._gen:
                return
            scene['all'] = shown
            scene['item'].setArt(dict(('p%d' % k, url) for k, url in enumerate(pictures[:many], 1)))
            if what == 'tiles':
                scene['item'].setProperties(dict(('n%d' % k, F.short(name, 20)) for k, name in enumerate(names, 1)))
            self._turn(n, 0)

    def _turn(self, n, step=1):
        scene = self.scene.get(n)
        if not scene or not scene['all']:
            return
        scene['at'] = at = (scene['at'] + step) % len(scene['all'])
        one, item = scene['all'][at], scene['item']
        art = {'fanart': one.get('fanart') or ''}
        if scene['what'] in ('titles', 'top'):
            art['logo'] = one.get('logo') or ''
        if one.get('pics'):
            art.update(('p%d' % k, url) for k, url in enumerate(one['pics'], 1))
        item.setArt(art)
        item.setProperties({'lit': str(at + 1), 'note': F.readable(one.get('note') or '')})

    def _letter(self, n, gen):
        """The lettering of a door's titles, those kept from before already on it."""
        scene = self.scene[n]
        for at, one in enumerate(scene['all'] if scene['what'] == 'titles' else []):
            if self._closing or gen != self._gen:
                return
            if not one['logo'] and one['title']['tmdb']:
                one['logo'] = F._logo(one['title'])
                with self._lock:
                    if one['logo'] and scene['at'] == at and gen == self._gen and not self._closing:
                        scene['item'].setArt({'logo': one['logo']})

    def _live(self):
        """The door in the middle goes on to what it shows next; it and its neighbours are read when they come near."""
        since, last = time.time(), None
        while not self._closing:
            xbmc.sleep(150)
            if self._closing or self._covered or self.at or self.whole or not self.scene:
                since = time.time()
                continue
            try:
                n, gen = self._door(), self._gen
                count = len(self.scene)
                for near in (n, (n + 1) % count, (n - 1) % count):
                    scene = self.scene[near]
                    if scene['all'] is None:
                        scene['all'] = []
                        self._dress(near, gen)
                        self._later(lambda near=near: self._letter(near, gen))
                        break
                if (gen, n) != last:
                    since, last = time.time(), (gen, n)
                elif time.time() - since > PACE.get(self.scene[n]['what'], 3.2):
                    since = time.time()
                    with self._lock:
                        if gen == self._gen:
                            self._turn(n)
            except Exception:
                if not self._closing:
                    xbmc.log('[DexHub] dexworld doors: %s' % traceback.format_exc(), xbmc.LOGWARNING)
                    xbmc.sleep(1000)

    # ---------------------------------------------------------- rows
    def _list(self, n):
        return (FACE if self._is_faces(n) else WIDE) + n

    @staticmethod
    def _number_of(cid):
        return cid - FACE if FACE < cid <= FACE + SLOTS else cid - WIDE if WIDE < cid <= WIDE + SLOTS else 0

    def _near(self, at):
        """The rows by the cursor are drawn, and filled when they were not."""
        fresh = []
        for n in self.rows:
            on = at - 1 <= n <= at + 2
            if on and n not in self.cards:
                self._fill(n)
                fresh.append(n)
            self.setProperty('dw.s%d.near' % n, '1' if on else '')
        if fresh:
            gen = self._gen
            self._later(lambda: self._complete(gen, fresh))

    def _complete(self, gen, numbers):
        """What the page does not carry, for the rows the cursor is near: lists it only names, then lettering, logos and faces."""
        gone = lambda: self._closing or gen != self._gen
        for n in numbers:
            if not gone():
                self._marks(n, gone)
        for n in numbers:
            row = self.rows.get(n) or {}
            for one in self._members(row) if row.get('kind') == 'kit' else [row]:
                if gone():
                    return
                try:
                    read = self._read(one)
                except Exception:
                    read = bool(self.more.setdefault(one.get('id'), []))
                with self._lock:
                    if gone():
                        return
                    if read and row.get('kind') != 'kit':
                        self.setProperty('dw.s%d.eyebrow' % n, self._aside(row))
                        self._fill(n)
                        self._wire()
                    elif read:
                        self._paint_kit(n)
                if read and self.at == n:
                    self._describe(n)
        for n in numbers:
            row, cards = self.rows.get(n) or {}, self.cards.get(n) or []
            if gone():
                return
            if row.get('kind') == 'kit':
                continue
            for at, url in F.logos([card if card.get('tmdb') else {} for card in cards], lambda: gone() or self.cards.get(n) is not cards):
                with self._lock:
                    if gone() or self.cards.get(n) is not cards:
                        break
                    cards[at]['logo'] = url
                    self.getControl(self._list(n)).getListItem(at).setArt({'clearlogo': url})
                if self.at == n and self._card_at(self._list(n))[1] is cards[at]:
                    self.setProperty('dw.f.logo', url)

    def _marks(self, n, gone):
        """The faces and the logos of a collection's cards."""
        from concurrent.futures import ThreadPoolExecutor
        want = [(at, card['about']) for at, card in enumerate(self.cards.get(n) or []) if card.get('about') and card['about'][0] in ('person', 'company', 'network')]
        for start in range(0, len(want), 8):
            if gone():
                return
            with ThreadPoolExecutor(max_workers=4, thread_name_prefix='DexHub-marks') as pool:
                found = list(pool.map(lambda one: L.picture(*one[1]), want[start:start + 8]))
            with self._lock:
                if gone():
                    return
                control = self.getControl(self._list(n))
                for (at, about), url in zip(want[start:start + 8], found):
                    if url:
                        control.getListItem(at).setArt({'poster' if about[0] == 'person' else 'clearlogo': url})

    def _rank(self, title, index):
        rank = int(title['rank'] or 0)
        return '%s/resources/media/homeui/rank/rank_side_%d.png' % (self.app.addon_path, rank if 0 < rank <= 20 else index + 1)

    def _line(self, title):
        return '  ·  '.join(part for part in (title['year'], '★ %s' % title['rating'] if title['rating'] else '') if part)

    def _fill(self, n):
        row, cards, items = self.rows[n], [], []
        if row.get('kind') == 'kit':
            for member in self._members(row):
                kind, value = L.subject(member.get('id'), member.get('logo'))
                name = member.get('title') or ''
                look = {'company': 'brand', 'network': 'brand', 'person': 'face'}.get(kind, kind)
                item = _item(name, look=look, name=broken(name, 13 if kind == 'person' else 16), line='')
                if kind == 'decade':
                    item.setProperty('big', '%ss' % value)
                elif kind == 'country':
                    from .world_page import flag
                    item.setArt({'flag': flag(value)})
                elif kind == 'brand':
                    item.setArt({'clearlogo': L.light(value)})
                    item.setProperty('more', name if L.says_more(member.get('id')) else '')
                cards.append({'member': member, 'about': (kind, value)})
                items.append(item)
        else:
            for index, title in enumerate(self._shown(row)):
                cards.append(title)
                props = {'watched': '1' if title['key'] in self.watched else '', 'line': self._line(title), 'look': 'title'}
                if row.get('style') == 'ranked' and index < 20:
                    props['rank'] = self._rank(title, index)
                title['logo'] = title['logo'] or F.kept_logo(title)
                items.append(_item(F.short(title['title'], 32), '', {'poster': title['poster'], 'fanart': soft(title['fanart']) or title['poster'], 'clearlogo': title['logo']}, **props))
            if int(row.get('total') or 0) > len(cards) > 0:
                cards.append({'all': True})
                items.append(_item(_t('عرض الكل', 'See all'), look='all', line=self._count(row['total'])))
            elif not cards and row.get('id') not in self.more:
                items = [_item('') for _ in range(4)]       # its places, until it is read
        self.cards[n] = cards
        control = self.getControl(self._list(n))
        pos = control.getSelectedPosition() if control.size() else 0
        control.reset()
        control.addItems(items)
        if 0 < pos < len(items):
            control.selectItem(pos)
        if row.get('kind') == 'kit':
            self._paint_kit(n)

    def _paint_kit(self, n):
        """A collection's cards, each with a picture of its own from its list."""
        control, seen = self.getControl(self._list(n)), set()
        for at, card in enumerate(self.cards.get(n) or []):
            titles = [one for one in self._titles(card['member'], 14) if one['fanart']]
            one = next((t for t in titles if t['key'] not in seen), titles[0] if titles else None)
            if not one:
                continue
            seen.add(one['key'])
            card['one'] = one
            item = control.getListItem(at)
            art = {'fanart': soft(one['fanart'])}
            if card['about'][0] == 'list':
                art.update(('q%d' % k, title['poster']) for k, title in enumerate([t for t in titles if t['poster']][:3], 1))
            item.setArt(art)
            item.setProperty('line', self._aside(card['member']))

    def _lay(self):
        y, self.places = 0, {}
        for n in self.rows:
            self.places[n] = y
            self.getControl(ROWS + n).setPosition(0, y)
            y += HIGH['rank'] if self._is_faces(n) else WIDE_ROW

    def _stand(self, n, still=False):
        self.at = n
        self._view()['row'] = n
        self._near(max(n, 1))
        self.setProperty('dw.at', str(n))
        self.setProperty('dw.low', '1' if n else '')
        y = ROW_Y - self.places.get(n, 0) if n else PEEK
        if y != self.glide[1] or still:
            self._go(y, still)

    def _wire(self):
        try:
            chain = [self._list(n) for n in sorted(self.rows)]
            over = DOORS if self._view()['what'] == 'home' else KINDS if self.getProperty('dw.kinds') else chain[0]
            if over != chain[0]:
                self.getControl(over).controlDown(self.getControl(chain[0]))
            for index, cid in enumerate(chain):
                control = self.getControl(cid)
                control.controlUp(self.getControl(chain[index - 1] if index else over))
                control.controlDown(self.getControl(chain[index + 1] if index + 1 < len(chain) else cid))
        except (RuntimeError, IndexError, TypeError):
            pass

    # ---------------------------------------------------------- the stage
    def _card_at(self, cid):
        n = self._number_of(cid)
        cards = self.cards.get(n) or []
        try:
            pos = self.getControl(cid).getSelectedPosition() if n else -1
        except RuntimeError:
            pos = -1
        return n, (cards[pos] if 0 <= pos < len(cards) else None)

    def _describe(self, n):
        cid = self._list(n)
        _n, card = self._card_at(cid)
        row = self.rows.get(n) or {}
        said = {'place': F.toward('  ›  '.join(p for p in ('DexWorld', self.place, '' if row.get('title') == self.place else row.get('title') or '') if p))}
        self.telling = None
        if not card or card.get('all'):
            first = next((c for c in self.cards.get(n) or [] if c.get('fanart')), {})
            said.update(fanart=first.get('fanart') or '', logo='', title=row.get('title') or '', plot='',
                        meta=self._aside(row) if card else _t('جاري التحميل…', 'Loading…') if row.get('id') not in self.more else _t('ما فيه أعمال الآن', 'Nothing here now'))
        elif card.get('member'):
            titles = self._titles(card['member'], 14)
            said.update(fanart=(card.get('one') or {}).get('fanart') or '', logo='', title=card['member'].get('title') or '', meta=self._aside(card['member']),
                        plot=F.lines('  ·  '.join(F.readable(one['title']) for one in titles[:8] if F.readable(one['title'])), most=2))
        else:
            said.update(fanart=card['fanart'] or card['poster'], logo=card['logo'] or F.kept_logo(card), title=card['title'], meta=_meta(card), plot=F.lines(card.get('plot')))
            self.telling = (n, card)
        for name, value in said.items():
            self.setProperty('dw.f.%s' % name, value)

    telling = None
    place = ''

    def _tell(self):
        """The words of the title the cursor has rested on (the lists bring names only)."""
        since, last = 0, None
        while not self._closing:
            xbmc.sleep(120)
            now = self.telling
            if now is not last:
                since, last = time.time(), now
                continue
            if not now or time.time() - since < 0.35 or now[1].get('told') or self._closing:
                continue
            card = now[1]
            card['told'] = True
            try:
                card.update((k, v) for k, v in F.story(card).items() if v)
                if not card['logo']:
                    card['logo'] = F._logo(card)
            except Exception:
                continue
            if self.telling is now and not self._closing:
                for name, value in (('plot', F.lines(card.get('plot'))), ('meta', _meta(card)), ('logo', card['logo'])):
                    self.setProperty('dw.f.%s' % name, value)

    # ---------------------------------------------------------- a list, whole
    def _open_whole(self, row):
        self.state['stack'].append({'what': 'list', 'key': row.get('id'), 'title': row.get('title') or '', 'logo': row.get('logo') or ''})
        self._render()

    def _show_whole(self, view):
        """The list stands over the page: who or what it is about, large, and all its titles."""
        row = self._row_of({'id': view['key'], 'title': view.get('title')})
        kind, value = L.subject(view['key'], view.get('logo') or row.get('logo'))
        with self._lock:
            self._gen += 1
            self.telling = None
            self.whole = whole = {'row': row, 'titles': [], 'shown': [], 'page': 0, 'on': True, 'busy': False, 'gen': self._gen}
            named = kind != 'brand' or L.says_more(view['key'])
            for name, text in (('face', ''), ('logo', L.light(value) if kind == 'brand' else ''), ('flag', ''), ('name', view.get('title') or '' if named else ''),
                               ('count', self._aside(row)), ('said', _t('جاري التحميل…', 'Loading…'))):
                self.setProperty('dw.e.%s' % name, text)
            if kind == 'country':
                from .world_page import flag
                self.setProperty('dw.e.flag', flag(value))
            self.setProperty('dw.f.fanart', next((one['fanart'] for one in self._titles(row, 14) if one['fanart']), ''))
            self.getControl(WHOLE).reset()
            self.getControl(CHOICES).reset()
            self.setProperty('dw.whole', '1')
        gen = self._gen
        if kind in ('person', 'company', 'network'):
            self._later(lambda: self._emblem(gen, kind, value))
        self._later(lambda: self._read_whole(whole, view.get('card') or 0))

    def _emblem(self, gen, kind, value):
        found = L.picture(kind, value)
        if found and gen == self._gen and not self._closing:
            self.setProperty('dw.e.face' if kind == 'person' else 'dw.e.logo', found)
            if kind != 'person':
                self.setProperty('dw.e.name', '')

    def _read_whole(self, whole, card=0):
        """The next page of the list (40 titles), as the viewer nears the end of what is here."""
        gone = lambda: self._closing or self.whole is not whole
        if whole['busy'] or not whole['on'] or gone():
            return
        whole['busy'] = True
        try:
            while not gone():
                found = D.row_page(whole['row'].get('id') or '', whole['page'] + 1) or {}
                seen = set(one['key'] for one in whole['titles'])
                fresh = [one for one in (_title_row(raw) for raw in found.get('items') or [] if raw.get('tmdb') or raw.get('imdb')) if one['key'] not in seen]
                with self._lock:
                    if gone():
                        return
                    first = not whole['titles']
                    whole['titles'] += fresh
                    whole['page'] += 1
                    whole['on'] = bool(found) and whole['page'] < int(found.get('pages') or 1)
                    whole['total'] = found.get('total') or whole.get('total') or len(whole['titles'])
                    self._put_whole(whole, fresh, first, card)
                if len(whole['shown']) > card or not whole['on']:
                    return
        except Exception:
            xbmc.log('[DexHub] dexworld list: %s' % traceback.format_exc(), xbmc.LOGWARNING)
            whole['on'] = False
            if not gone() and not whole['titles']:
                self.setProperty('dw.e.said', _t('تعذر الوصول إلى DexWorld الآن', "DexWorld can't be reached now"))
        finally:
            whole['busy'] = False

    def _put_whole(self, whole, fresh, first, card=0):
        view = self._view()
        kind, control = view.get('kind') or '', self.getControl(WHOLE)
        kinds = set(one['kind'] for one in whole['titles'])
        ranked = whole['row'].get('style') == 'ranked'
        if first:
            whole['shown'] = []
            control.reset()
        add = [one for one in fresh if not kind or one['kind'] == kind]
        start = len(whole['shown'])
        whole['shown'] += add
        control.addItems([_item(F.short(one['title'], 21), '', {'poster': one['poster']}, line=self._line(one), watched='1' if one['key'] in self.watched else '',
                                rank=self._rank(one, start + k) if ranked and start + k < 20 else '') for k, one in enumerate(add)])
        self.setProperty('dw.e.count', self._count(whole['total']))
        self.setProperty('dw.e.said', '' if whole['shown'] else _t('ما فيه أعمال الآن', 'Nothing here now'))
        choices = [('pick', _t('اختر لي', 'Pick for me'))] if len(whole['titles']) > 5 else []
        if len(kinds) > 1 or kind:
            choices += [('', _t('الكل', 'All')), ('movie', _t('أفلام', 'Films')), ('series', _t('مسلسلات', 'Series'))]
        if choices != whole.get('choices'):
            whole['choices'] = choices
            self._fill_choices(CHOICES, choices, kind)
        if first or card and start <= card < len(whole['shown']):
            if 0 < card < len(whole['shown']):
                control.selectItem(card)
            take_focus(self, CHOICES if view.pop('chips', None) else WHOLE)
            self._behind()

    def _behind(self):
        """The picture of the title in hand, behind them all; and the list's next page in time."""
        whole = self.whole
        try:
            at = self.getControl(WHOLE).getSelectedPosition()
        except RuntimeError:
            return
        if not whole or not 0 <= at < len(whole['shown']):
            return
        self._view()['card'] = at
        picture = whole['shown'][at]['fanart']
        if picture:
            self.setProperty('dw.f.fanart', picture)
        if at > len(whole['shown']) - 20 and whole['on'] and not whole['busy']:
            self._later(lambda: self._read_whole(whole, 0))

    # ---------------------------------------------------------- keys
    def onAction(self, action):
        aid = action.getId()
        focus = self.getFocusId()
        if aid in A_BACK:
            if self.at and self._view()['what'] == 'home':
                self._view()['row'] = 0
                self.setFocusId(DOORS)
            elif len(self.state['stack']) > 1:
                self.state['stack'].pop()
                self._render()
            else:
                self.close_window()
            return
        if focus == WHOLE and self.whole:
            if aid in (A_LEFT, A_RIGHT, A_UP, A_DOWN):
                self._behind()
            elif aid in (A_CONTEXT, A_MENU):
                self._add(self.whole['row'], [self.whole['row']])
            elif aid == A_PLAY:
                at = self.getControl(WHOLE).getSelectedPosition()
                if 0 <= at < len(self.whole['shown']):
                    self._play_title(self.whole['shown'][at])
            return
        n = self._number_of(focus)
        if n:
            if aid in (A_LEFT, A_RIGHT, A_UP, A_DOWN):
                self._describe(n)
            elif aid in (A_CONTEXT, A_MENU):
                self._menu(focus)
            elif aid == A_PLAY:
                _n, card = self._card_at(focus)
                if card and card.get('tmdb'):
                    self._play_title(card)

    def onFocus(self, cid):
        n = self._number_of(cid)
        if n:
            self._stand(n)
            self._describe(n)
        elif cid == DOORS and self.rows:
            self._stand(0)

    def onClick(self, cid):
        if cid == DOORS and self.scene:
            n = self._door()
            self._view()['door'] = n
            self.state['stack'].append({'what': 'hall', 'key': self.scene[n]['part']['id'], 'row': 1})
            self._render()
        elif cid in (KINDS, CHOICES):
            self._choose(cid)
        elif cid == WHOLE and self.whole:
            at = self.getControl(WHOLE).getSelectedPosition()
            if 0 <= at < len(self.whole['shown']):
                self._view()['card'] = at
                self._open(self.whole['shown'][at])
        else:
            n, card = self._card_at(cid)
            if not card:
                return
            self._view()['card'] = self.getControl(cid).getSelectedPosition()
            if card.get('member') or card.get('all'):
                self._open_whole(card.get('member') or self.rows[n])
            else:
                self._open(card)

    def _choose(self, cid):
        """All, films or series; or one title by chance."""
        try:
            key = self.choices[cid][self.getControl(cid).getSelectedPosition()]
        except (RuntimeError, IndexError, KeyError):
            return
        view = self._view()
        if key == 'pick':
            if self.whole and self.whole['shown']:
                self._open(random.choice(self.whole['shown']))
            return
        if key == (view.get('kind') or ''):
            return
        view.update(kind=key, chips=True, card=0)
        if cid == KINDS:
            view['row'] = 1
            self._render()
            return
        whole = self.whole
        with self._lock:
            self._fill_choices(CHOICES, whole['choices'], key)
            self._put_whole(whole, whole['titles'], True)
        if not whole['shown'] and whole['on']:
            self._later(lambda: self._read_whole(whole, 0))

    def _open(self, row):
        # DiscoverWindow._play's way to a title page
        query = {'m': row.get('kind'), 'title': row.get('title') or '', 'tmdb': row.get('tmdb') or '',
                 'imdb': row.get('imdb') or ''}
        from ..skinui.items import title_over_window
        if title_over_window(self, query):
            return
        self.next_title = query
        self.close_window()

    # ---------------------------------------------------------- menu
    def _menu(self, cid):
        n, card = self._card_at(cid)
        if not self.rows.get(n):
            return
        row = (card or {}).get('member') or self.rows[n]
        choices = [('all', _t('عرض الكل', 'See all')), ('add', _t('أضف إلى قسم في الشريط…', 'Add to a bar section…'))]
        if row is not self.rows[n]:
            choices.append(('every', _t('أضف المجموعة كلها (%d)', 'Add the whole collection (%d)') % len(self._members(self.rows[n]))))
        pick = xbmcgui.Dialog().select(row.get('title') or 'DexWorld', [label for _key, label in choices])
        if pick < 0:
            return
        key = choices[pick][0]
        if key == 'all':
            self._view()['card'] = self.getControl(cid).getSelectedPosition()
            self._open_whole(row)
        elif key == 'add':
            self._add(row, [row])
        else:
            self._add(self.rows[n], self._members(self.rows[n]))

    def _add(self, row, blocks):
        """v5.10.501: into Home, Movies, TV Shows or a bar section (home_add)."""
        from .. import home_add
        home_add.add([D.spec_of(b) for b in blocks], name_hint=row.get('title') or 'DexWorld', icon='discover')


def open_dexworld(app):
    """The page; a title's page shows over the Home."""
    from . import ui_size
    from .app import _details_tile
    state = {}
    while True:
        window = DexWorldWindow(ui_size.one_size('dexhub_blocks.xml'), app.addon_path, 'Default', '1080i', app=app, state=state)
        app._show(window)
        query, action = window.next_title, window.next_action
        del window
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
            xbmc.log('[DexHub] dexworld: title page failed:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
            return
