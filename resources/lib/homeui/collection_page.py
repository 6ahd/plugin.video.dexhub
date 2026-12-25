# -*- coding: utf-8 -*-
"""A collection with a consistent poster row for each real catalog."""
import re
import threading
from queue import Empty, Queue

import xbmc
import xbmcgui

from .. import lazy_tb as traceback
from .discover_page import A_BACK, A_LEFT, A_RIGHT, A_UP, A_DOWN, A_CONTEXT, A_MENU, A_PLAY, _t, _item
from .sport_page import take_focus

SLOTS = 12
MORE = SLOTS + 1
KINDS = {102: 'movie', 103: 'series'}
TOP = re.compile(r'\btop\s*\d*\b|الأعلى|الأفضل', re.I)
PER_ROW = 12


def _row_of(item):
    """A cached row item (skinui/rows) as a section's row."""
    info, art, ids = item.get('info') or {}, item.get('art') or {}, item.get('ids') or {}
    props = item.get('props') or {}
    kind = 'series' if (info.get('mediatype') or '') in ('tvshow', 'season', 'episode') else 'movie'
    tmdb = str(ids.get('tmdb') or '')
    year = str(info.get('year') or '')
    try:
        rating = round(float(info.get('rating') or 0), 1)
    except (TypeError, ValueError):
        rating = 0
    try:
        runtime = int(float(info.get('duration') or 0)) // 60
    except (TypeError, ValueError):
        runtime = 0     # v5.10.524: 'N/A' and the like took the whole section with it
    return {'kind': kind, 'tmdb': tmdb, 'imdb': ids.get('imdb') or '', 'title': item.get('label') or info.get('title') or '',
            'poster': art.get('poster') or art.get('thumb') or '', 'fanart': art.get('fanart') or art.get('landscape') or '',
            'year': year if year not in ('0', '-1') else '', 'rating': rating or '', 'plot': info.get('plot') or '',
            'runtime': runtime, 'genres': list(info.get('genres') or []), 'logo': art.get('clearlogo') or '',
            'key': '%s|%s' % (kind, tmdb or ids.get('imdb') or item.get('path') or item.get('label') or ''), 'path': item.get('path') or '',
            'rank': props.get('dexhub.rank') or props.get('rank') or '',
            'work': props.get('kind') in ('work', None, '') and bool(tmdb or ids.get('imdb'))}


def _preview_row(entry):
    from .dexworld_page import _title_row
    row = _title_row(entry)
    row['year'] = str(row['year'] or '')
    row['key'] = '%s|%s' % (row['kind'], row['tmdb'] or row['imdb'] or row['title'])
    row['work'] = bool(row['tmdb'] or row['imdb'])
    return row


class CollectionWindow(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(CollectionWindow, self).__init__(*args)
        self.app = kwargs.get('app')
        from .rtl_lists import RtlLists
        self.rtl = RtlLists(args[0] if args else '', args[1] if len(args) > 1 else '')
        self.params = dict(kwargs.get('params') or {})
        self.state = kwargs.get('state') if isinstance(kwargs.get('state'), dict) else {}
        self.ref = dict((k, self.params.get(k) or '') for k in ('set_id', 'group_id', 'folder_id'))
        # The originating Home tab sets the initial view, not the folder's contents.
        origin_media = self.params.get('media_filter')
        self.media = self.state.get('media') or (origin_media if origin_media in KINDS.values() else 'all')
        self.available_media = set(KINDS.values())
        self.specs = []
        self.data = {}          # section number -> all its rows (before All/Movies/Series)
        self.shown = {}         # section number -> the rows on screen
        self.ranked = set()
        self.watched = set()
        self.next_title = None
        self.next_action = None
        self.next_grid = None
        self._threads = []
        self._lock = threading.Lock()
        self._inited = False
        self._closing = False
        self._covered = False
        self._row_wake = threading.Event()
        self._moved = False
        self._resolved = set()  # sections read (with titles or empty): the focus waits for the ones above

    # ---------------------------------------------------------- lifecycle
    def onInit(self):
        if self._inited:
            return
        self._inited = True
        for key, text in (('movie', _t('أفلام', 'Movies')), ('series', _t('مسلسلات', 'Series')),
                          ('title', _t('كوليكشن', 'Collection')), ('hello', self.params.get('t') or '')):
            self.setProperty('dw.t.%s' % key, text)
        self.setProperty('dw.media', self.media)
        for n in range(1, MORE + 1):
            self.setProperty('dw.s%d.off' % n, '1')
        from ..art_tone import Tone
        self.tone = Tone(self)
        self._later(self._read_watched)
        self._later(self._load)
        self._later(self._focus_late)

    def _later(self, job):
        from .. import profile_scope
        thread = threading.Thread(target=profile_scope.capture(job), name='DexHub-collection')
        thread.daemon = True
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()

    def _read_watched(self):
        from .. import calendar_feed
        self.watched = set(calendar_feed.watched_keys())

    def close_window(self):
        self._closing = True
        self._row_wake.set()
        self.close()

    def on_cover(self):
        self._covered = True
        self._row_wake.set()

    def on_uncover(self):
        self._covered = False
        self._row_wake.set()

    def on_close(self):
        self._closing = True
        self._row_wake.set()
        try:
            self.tone.stop()
        except Exception:
            pass
        from .app import join_briefly
        join_briefly(self._threads)

    # ---------------------------------------------------------- reading
    def _load(self):
        from ..skinui import folderpage, rows
        by_id = {}
        if self.params.get('dw'):
            # The selected DexWorld card and its posters for the page's wall.
            from .. import dexworld as DW
            self.ref = {'set_id': 'dexworld', 'group_id': self.params['dw'], 'folder_id': self.params.get('dwm') or '',
                        'media_filter': ''}
            try:
                page = DW.page()
                by_id = DW.rows_by_id(page)
                sources, members = DW.fold_sources(self.params['dw'], self.ref['folder_id'], data=page)
            except Exception:
                xbmc.log('[DexHub] collection page: %s' % traceback.format_exc(), xbmc.LOGWARNING)
                sources, members = [], []
            if self._closing:
                return      # v5.10.524: closed while its lists were read (nothing more is written to it)
            first = members[0] if members else {}
            folder = {'name': self.params.get('t') or first.get('title') or ''}
            network = DW.NETWORK_ID.match(str(first.get('id') or ''))
            if network:
                # v5.10.508: a network's clear logo in place of its name
                folder['clearlogo'] = DW.network_logo(network.group(1))
            elif first:
                # v5.10.612: a list with a logo of its own has it in place of its name
                own = (first.get('logo') or
                       (by_id.get(self.params.get('dw') or '') or {}).get('logo') or '')   # else the collection's
                if own:
                    folder['clearlogo'] = own
            wall = DW._posters(first) if first else []
            with self._lock:
                if self._closing:
                    return
                for n in range(8):
                    self.setProperty('dw.wall.p%d' % (n + 1), wall[n % len(wall)] if wall else '')
            owner = by_id.get(self.params['dw']) or {}
            self.params.setdefault('group_name', owner.get('title') or '')
        elif self.params.get('svc'):
            # v5.10.657: a streaming service's page (streaming.py)
            from .. import streaming as SV
            key = self.params['svc']
            self.ref = {'set_id': 'streaming', 'group_id': key, 'folder_id': '', 'media_filter': ''}
            sources = SV.sources(key)
            service = SV.BY_KEY.get(key) or (key, key, '', '', '')
            folder = {'name': SV.name_of(service[0])}
            try:
                folder['clearlogo'] = SV.logo(key)     # a wide logo, else its name (an app icon is too small there)
                wall = SV.wall(key)
            except Exception:
                xbmc.log('[DexHub] collection page: %s' % traceback.format_exc(), xbmc.LOGWARNING)
                wall = []
            if wall:
                folder['background'] = wall[0]
            with self._lock:
                if self._closing:
                    return
                for n in range(8):
                    self.setProperty('dw.wall.p%d' % (n + 1), wall[n % len(wall)] if wall else '')
            self.params.setdefault('group_name', _t('منصات البث', 'Streaming services'))
        else:
            from . import window as W
            try:
                home = rows.HeadlessHome(rows.app(), 'all')
                folder, sources = W.BrowseWindow.__dict__['_folder_sources'](home, self.ref)
            except Exception:
                xbmc.log('[DexHub] collection page: %s' % traceback.format_exc(), xbmc.LOGWARNING)
                folder, sources = None, []
        if self._closing:
            return
        folder = folder or {}
        specs = folderpage._specs(self.ref, sources)
        if self.params.get('dw'):
            for spec in specs:
                spec['media'] = DW.fold_media(spec['params'], spec['key'])
        elif self.params.get('svc'):
            for spec in specs:
                spec['media'] = spec['params'].get('media') or ''
        else:
            from .rows import matching_sources
            movies = set(matching_sources(folder, 'movie'))
            series = set(matching_sources(folder, 'series'))
            media_by_index = {index: 'movie' for index in movies - series}
            media_by_index.update((index, 'series') for index in series - movies)
            for spec in specs:
                spec['media'] = media_by_index.get(int(spec['params']['source_index']), '')
        self._set_specs(specs)
        wrap = getattr(rows.api(), '_wrap_tokenized_url', None) or (lambda u: u)
        title = folder.get('name') or self.params.get('t') or ''
        logo = str(folder.get('clearlogo') or '') or (str(folder.get('poster') or '') if folder.get('hide_title') else '')
        count = len(self.specs)
        self.setProperty('dw.t.hello', title)
        self.setProperty('dw.t.logo', wrap(logo) if logo else '')
        self.setProperty('dw.t.title', self._group_name() or _t('كوليكشن', 'Collection'))
        # the collection's own picture is the backdrop until a title has the focus
        backdrop = str(folder.get('background') or folder.get('poster') or '')
        if backdrop and not self.getProperty('dw.f.fanart'):
            self.setProperty('dw.f.fanart', wrap(backdrop))
        self.setProperty('dw.t.sub', (_t('%d كتالوج', '%d catalogs') % count) if count != 1 else _t('كتالوج واحد', 'One catalog'))
        if not self.specs:
            self.setProperty('dw.t.sub', _t('ما فيه كتالوجات في هالكوليكشن', 'No catalogs in this collection'))
            return
        for n, spec in enumerate(self.specs[:SLOTS], 1):
            block = by_id.get(spec['params'].get('id'), {})
            if block.get('style') == 'ranked' or TOP.search(spec.get('title') or ''):
                self.ranked.add(n)
            self.setProperty('dw.s%d.heading' % n, spec.get('title') or '')
            # v5.10.525: a section shows once its titles are in (_show), not
            # empty before: Kodi gives an empty list no focus, so the first
            # section in was the page's last focusable one, and Kodi scrolls
            # the page to its end for that one (DexWorld's Netflix opened on
            # Pixar and A24, the cursor out of sight at the top)
        if count > SLOTS:
            self.setProperty('dw.s%d.heading' % MORE, _t('كتالوجات إضافية', 'More catalogs'))
            self._show_catalogs()

        pending, rank_maps = {}, {}
        # Draw local rows or the DexWorld page's previews before requesting more.
        for n, spec in enumerate(self.specs[:SLOTS], 1):
            if self._closing:
                return
            route = spec['params']
            block = by_id.get(route.get('id'), {}) if route.get('action') == 'dexworld_row' else {}
            if n in self.ranked and block.get('items'):
                rank_maps[n] = {(field, str(entry[field])): entry['rank']
                                for entry in block['items'] if entry.get('rank')
                                for field in ('tmdb', 'imdb') if entry.get(field)}
            data = rows.C.read_row(rows.C.row_file(folderpage.TAB, spec['id']))
            fresh = rows.C.fresh_copy(data, rows.ttl_of(spec))
            if data and data.get('items'):
                self._take(n, data['items'], ranks=rank_maps.get(n))
            else:
                if block.get('items'):
                    self._take(n, (entry for entry in block['items'] if entry.get('tmdb') or entry.get('imdb')),
                               convert=_preview_row)
                    total = block.get('total')
                    complete = str(total).isdigit() and 0 < int(total) <= len(block['items'])
                    filled = spec.get('media') and len(self.data.get(n, [])) >= PER_ROW
                    if self.data.get(n) and (complete or filled):
                        continue
                if fresh:
                    self._show(n)
            if not fresh:
                pending[n] = spec

        if pending:
            self._read_pending(pending, rank_maps, rows.fetch, folderpage.TAB)
        self._say_empty(sources)

    def _say_empty(self, sources):
        """Every section was read and none has a title: say so under the name (v5.10.676). The logo gives its place to
        the name: that line is hidden with a logo, and the page looked stuck."""
        with self._lock:
            if self._closing or self._covered or not self.specs or any(self.shown.values()) or any(self.data.values()):
                return
            if all('trakt.' in str(source) for source in sources):
                text = _t('ما وصل شيء من Trakt. تأكد إن حسابك مربوط في AIOMetadata', 'Nothing came from Trakt. Check that your account is linked in AIOMetadata')
            else:
                text = _t('ما وصل شيء من هذا الكوليكشن الآن، جرّب بعد قليل', 'Nothing came from this collection now, try again in a while')
            self.setProperty('dw.t.logo', '')
            self.setProperty('dw.t.sub', text)

    def _read_pending(self, pending, rank_maps, fetch, tab):
        from .. import profile_scope

        monitor = xbmc.Monitor()

        def stopped():
            return self._closing or monitor.abortRequested() or not profile_scope.is_current()

        @profile_scope.capture
        def fetch_row(n, spec):
            cancelled = False

            def skip():
                nonlocal cancelled
                cancelled = cancelled or stopped() or self._covered or not self._matches(n)
                return cancelled

            try:
                data = fetch(tab, spec['id'], spec, wait_other=False, stop=skip)
            except Exception as exc:
                xbmc.log('[DexHub] collection row: %s' % exc.__class__.__name__, xbmc.LOGWARNING)
                data = None
            return data, skip()

        completed = Queue()
        working = set()

        def read_one(n, spec):
            try:
                completed.put((n, fetch_row(n, spec)))
            except Exception as exc:
                xbmc.log('[DexHub] collection worker: %s' % exc.__class__.__name__, xbmc.LOGWARNING)
                completed.put((n, (None, False)))
            finally:
                self._row_wake.set()

        while pending and not stopped():
            self._row_wake.clear()
            while working:
                try:
                    n, outcome = completed.get_nowait()
                except Empty:
                    break
                working.remove(n)
                if outcome is None or stopped() or self._covered or not self._matches(n):
                    continue
                data, cancelled = outcome
                if cancelled:
                    continue
                pending.pop(n)
                if data is not None and (data.get('items') or n not in self.data):
                    self._take(n, data.get('items') or [], ranks=rank_maps.get(n))
                elif n not in self.data:
                    self._show(n)

            if not self._covered and not stopped() and len(working) < 2:
                with self._lock:
                    n = self._next_read(pending, self._read_center(), working)
                if n:
                    working.add(n)
                    thread = threading.Thread(target=read_one, args=(n, pending[n]),
                                              name='DexHub-collection-row', daemon=True)
                    try:
                        thread.start()
                    except RuntimeError:
                        # On a thread-limited box the same read can run inline.
                        read_one(n, pending[n])
                    continue
            if pending:
                self._row_wake.wait(1.0)

    def _read_center(self):
        back = self.state.get('back_to')
        if back and not self._moved:
            return back[0]
        try:
            center = self._number_of(self.getFocusId())
        except RuntimeError:
            return 1
        return min(SLOTS, len(self.specs)) if center == MORE else max(1, center)

    def _matches(self, n):
        return self.media == 'all' or self.specs[n - 1].get('media') in (None, '', self.media)

    def _set_specs(self, specs):
        media = set(KINDS.values())
        known = {spec.get('media') for spec in specs}
        self.available_media = media if '' in known or None in known else known.intersection(media)
        # Keep the first catalog of each type among the featured rows even
        # when the provider orders dozens of same-type catalogs first.
        featured = {spec.get('media') for spec in specs[:SLOTS]}
        for kind in (kind for kind in KINDS.values() if kind not in featured):
            for index in range(SLOTS, len(specs)):
                if specs[index].get('media') == kind:
                    specs.insert(1, specs.pop(index))
                    break
        self.specs = specs
        if len(self.available_media) == 1:
            self.media = next(iter(self.available_media))
        self.setProperty('dw.media', self.media)
        for cid, kind in KINDS.items():
            self.setProperty('dw.%s.off' % kind, '' if kind in self.available_media else '1')
        if len(self.available_media) == 1 and not self._closing:
            cid = self.getFocusId()
            if cid in KINDS and KINDS[cid] not in self.available_media:
                target = next(cid for cid, kind in KINDS.items() if kind in self.available_media)
                take_focus(self, target)

    def _next_read(self, pending, center, working=()):
        """Fill two nearby rows, giving empty shelves priority over refreshes."""
        eligible = [n for n in range(1, min(len(self.specs), SLOTS) + 1) if self._matches(n)]
        if not eligible:
            return 0
        if center not in eligible:
            center = eligible[0]
        nearby = [center] if center in pending and center not in working else []
        ready = 0
        for n in eligible[eligible.index(center) + 1:]:
            if self.shown.get(n) or n in pending:
                ready += 1
                if n in pending and n not in working:
                    nearby.append(n)
            if ready >= 2:
                break
        if nearby:
            return next((n for n in nearby if not self.shown.get(n)), nearby[0])
        if not self.shown.get(center):
            return next((n for n in eligible if n < center and n in pending and n not in working), 0)
        return 0

    def _group_name(self):
        """The collection row the card was in ("Streaming Services")."""
        if self.params.get('group_name'):
            return self.params['group_name']
        try:
            from .. import collection_sets
            for sets in collection_sets.active_sets():
                for entry in sets.get('entries') or []:
                    if str(entry.get('id') or '') == self.ref['group_id']:
                        return entry.get('name') or entry.get('title') or ''
        except Exception:
            pass
        return ''

    def _take(self, n, items, convert=_row_of, ranks=None):
        found = []
        counts = {'movie': 0, 'series': 0}
        rank_maps = ranks or {}
        position = 0
        for item in items:
            if (item.get('props') or {}).get('kind') == 'more':
                continue
            position += 1
            row = convert(item)
            kind = row['kind']
            if row['title'] and counts[kind] < PER_ROW:
                if n in self.ranked:
                    rank = row.get('rank') or rank_maps.get(('tmdb', row.get('tmdb'))) or rank_maps.get(('imdb', row.get('imdb')))
                    digits = str(rank or '')
                    row['rank'] = int(digits) if digits.isdecimal() and int(digits) > 0 else position
                found.append(row)
                counts[kind] += 1
                if len(found) == PER_ROW * 2:
                    break
        with self._lock:
            if self.data.get(n) == found:
                return
            self.data[n] = found
        self._show(n)

    def _show(self, n):
        with self._lock:
            if self._closing:
                return
            rows_ = [row for row in self.data.get(n, ())
                     if self.media == 'all' or row['kind'] == self.media][:PER_ROW]
            if rows_:
                spec = self.specs[n - 1]
                rows_.append({'key': 'catalog:' + spec['id'], 'catalog': spec,
                              'title': _t('فتح الكتالوج', 'Open catalog'),
                              'poster': self.app.media_path('more_tile.png')})
            rows_ = self.rtl.order(rows_)
            if rows_ == self.shown.get(n):
                return
            items = []
            for row in rows_:
                catalog = row.get('catalog')
                art = {'thumb': row.get('poster') or row.get('fanart') or '',
                       'fanart': row.get('fanart') or row.get('poster') or ''}
                rank = row.get('rank') if n in self.ranked and not catalog else None
                items.append(_item(row['title'], row.get('year') or '', art,
                                   catalog='1' if catalog else '',
                                   watched='1' if row['key'] in self.watched else '',
                                   rank_text=str(rank or ''), rank_art=str(rank) if rank and rank <= 20 else ''))
            self.shown[n] = rows_
            cid = self._list_of(n)
            control = self.getControl(cid)
            pos = control.getSelectedPosition() if control.size() else -1
            control.reset()
            self.rtl.fill(cid, control, items, keep=pos)
            if 0 <= pos < len(items):
                control.selectItem(pos)
            self.setProperty('dw.s%d.off' % n, '' if rows_ else '1')
            self._resolved.add(n)
            self._wire()
            # v5.10.519: back from a title opened here, the cursor is on it again
            back = self.state.get('back_to')
            again = None
            if back and back[0] == n and not self._moved:
                self.state.pop('back_to', None)
                again = next((i for i, row in enumerate(rows_) if row['key'] == back[1]), None)
                if again is not None:
                    control.selectItem(again)
                    self._moved = True
            target = self._first_ready(waited=getattr(self, '_late', False))
            first = (target and not self._moved and not self.state.get('back_to')
                     and self.getFocusId() in KINDS)
            if first:
                self._moved = True
        if again is not None:
            self._focus_section(self._list_of(n))
            self._describe(self._list_of(n))
        elif first:
            # v5.10.510: the first section in order, not the first to arrive (a
            # network's rows come side by side: a lower one took the focus)
            self._focus_section(self._list_of(target))
            self._describe(self._list_of(target))

    def _focus_section(self, cid):
        """v5.10.523: the focus on a section, the page scrolled to it. Kodi
        scrolls its list of sections to a focused one only when its group
        shows, and the group shows a frame after its property: the focus
        came in while it was hidden, the page stayed where it was (at the
        bottom after a Down, the Netflix page on its last rows). The focus
        is set again once the group shows, and the page scrolls to it."""
        take_focus(self, cid)
        xbmc.sleep(150)
        if not self._closing and self.getFocusId() == cid:
            self.setFocusId(cid)

    def _first_ready(self, waited=False):
        """The first section with titles once every section above it is read
        (``waited``: the first with titles, whatever is still on its way)."""
        for k in range(1, min(len(self.specs), SLOTS) + 1):
            if not self._matches(k):
                continue
            if self.shown.get(k):
                return k
            if k not in self._resolved and not waited:
                return 0
        return 0

    FOCUS_LATE = 2

    def _focus_late(self):
        """A section still on its way after FOCUS_LATE seconds: the focus goes
        to the first one ready, and Down from the media buttons too (_wire)."""
        from .app import page_pause
        if page_pause(self, self.FOCUS_LATE):
            return
        with self._lock:
            self.state.pop('back_to', None)     # its section did not come: the first one ready
            self._late = True
            self._wire()
            target = self._first_ready(waited=True)
            go = target and not self._moved and self.getFocusId() in KINDS
            if go:
                self._moved = True
        if go:
            self._focus_section(self._list_of(target))
            self._describe(self._list_of(target))

    def _show_catalogs(self):
        with self._lock:
            if self._closing:
                return
            overflow = [spec for n, spec in enumerate(self.specs[SLOTS:], SLOTS + 1) if self._matches(n)]
            ordered = self.rtl.order(overflow)
            if ordered == self.shown.get(MORE, []):
                return
            art = {'thumb': self.app.media_path('more_tile.png')}
            cards = [_item(spec.get('title') or '', spec.get('sub') or '', art) for spec in ordered]
            self.shown[MORE] = ordered
            self.setProperty('dw.s%d.off' % MORE, '' if cards else '1')
            control = self.getControl(400 + MORE)
            pos = control.getSelectedPosition() if control.size() else -1
            control.reset()
            self.rtl.fill(400 + MORE, control, cards, keep=pos)
            if 0 <= pos < len(cards):
                control.selectItem(pos)
            self._wire()

    # ---------------------------------------------------------- moving
    def _list_of(self, n):
        return 400 + n

    def _number_of(self, cid):
        if 401 <= cid <= 400 + MORE:
            return cid - 400
        return 0

    def _wire(self):
        try:
            chain = [self._list_of(n) for n in range(1, MORE + 1) if self.shown.get(n)]
            media_btn = next((cid for cid, kind in KINDS.items() if kind == self.media), 102)
            # v5.10.523: Down from the media buttons goes to the first section in
            # order once it is in, and waits there while one above is on its
            # way. It went to the first list that had arrived: a lower section,
            # or the catalogs list at the bottom (in before any section), so a
            # first open's Down landed on the last row.
            first = self._media_down_target() or media_btn
            for cid in KINDS:
                self.getControl(cid).controlDown(self.getControl(first))
            previous = media_btn
            for index, cid in enumerate(chain):
                control = self.getControl(cid)
                control.controlUp(self.getControl(previous))
                control.controlDown(self.getControl(chain[index + 1] if index + 1 < len(chain) else cid))
                previous = cid
        except (RuntimeError, IndexError, TypeError):
            pass

    def _media_down_target(self):
        target = self._first_ready(waited=getattr(self, '_late', False))
        if target:
            return self._list_of(target)
        if self.shown.get(MORE) and all(n in self._resolved or not self._matches(n)
                                       for n in range(1, min(len(self.specs), SLOTS) + 1)):
            return self._list_of(MORE)
        return 0

    def _row_at(self, cid):
        n = self._number_of(cid)
        rows_ = self.shown.get(n) or []
        try:
            pos = self.getControl(cid).getSelectedPosition()
        except RuntimeError:
            return 0, None
        return (n, rows_[pos]) if 0 <= pos < len(rows_) else (n, None)

    def _describe(self, cid):
        n, row = self._row_at(cid)
        if not row or n == MORE or row.get('catalog'):
            self._undescribe()
            return
        key = (cid, row['key'])
        if getattr(self, '_described_row', None) == key:
            return
        self._described_row = key
        from ..image_policy import cap_url
        self.setProperty('dw.f.fanart', cap_url(row.get('fanart') or row.get('poster') or '', 'w1280'))
        self.tone.follow(row.get('poster') or '')
        self._show_title(row)
        if row.get('work') and not row.get('_meta') and not (row.get('logo') and row.get('plot')):
            # a cached row has no clear logo or story: read them once, in the background
            row['_meta'] = True
            self._later(lambda: self._fill_title(key, row))

    def _show_title(self, row):
        """v5.10.653: the page's top as the Home's hero (DHCOLHERO1): the focused
        title's clear logo (or name), the Home's line of facts and its story."""
        facts = [_t('مسلسل', 'Series') if row.get('kind') == 'series' else _t('فيلم', 'Movie')]
        if row.get('year'):
            facts.append(str(row['year']))
        try:
            minutes = int(row.get('runtime') or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes:
            hours, rest = divmod(minutes, 60)
            facts.append((_t('%dس %dد', '%dh %dm') % (hours, rest)) if hours else (_t('%dد', '%dm') % rest))
        genres = [g for g in (row.get('genres') or []) if g][:2]
        if genres:
            facts.append(' / '.join(genres))
        if row.get('rating'):
            facts.append('★ %s' % row['rating'])
        self.setProperty('dw.f.logo', row.get('logo') or '')
        self.setProperty('dw.f.title', row.get('title') or '')
        self.setProperty('dw.f.facts', '  •  '.join(facts))
        self.setProperty('dw.f.plot', row.get('plot') or '')
        self.setProperty('dw.f.on', '1')

    def _fill_title(self, key, row):
        try:
            from .. import tmdb_direct as TD
            from ..meta_policy import nuvio_details_prefs
            # the title page's language (the story and genres as the Home shows them)
            language = str((nuvio_details_prefs() or {}).get('language') or _t('ar-SA', 'en-US'))
            query = dict(tmdb_id=row.get('tmdb') or '', imdb_id=row.get('imdb') or '',
                         media_type='series' if row.get('kind') == 'series' else 'movie',
                         title=row.get('title') or '', year=row.get('year') or '', language_override=language)
            meta = TD.meta_for_cached_only(**query) or TD.meta_for(timeout=6, max_attempts=1, **query) or {}
        except Exception as exc:
            xbmc.log('[DexHub] collection: title facts: %s' % exc, xbmc.LOGDEBUG)
            return
        row['logo'] = row.get('logo') or meta.get('clearlogo') or ''
        row['plot'] = row.get('plot') or meta.get('description') or ''
        if not row.get('genres') and meta.get('genres'):
            row['genres'] = [g if isinstance(g, str) else (g or {}).get('name', '') for g in meta['genres']]
        if not row.get('runtime') and meta.get('runtime'):
            row['runtime'] = meta['runtime']
        if not self._closing and getattr(self, '_described_row', None) == key:
            self._show_title(row)

    def _undescribe(self):
        """No title focused: the page's top shows the collection again."""
        self._described_row = None
        self.clearProperty('dw.f.on')

    def onAction(self, action):
        aid = action.getId()
        if aid in A_BACK:
            self.close_window()
            return
        focus = self.getFocusId()
        if aid == A_DOWN and focus in KINDS:
            with self._lock:
                target = self._media_down_target()
                if target:
                    self._moved = True
            if target:
                self._focus_section(target)
                self._describe(target)
            return
        if aid in (A_LEFT, A_RIGHT, A_UP, A_DOWN):
            self._moved = True
        if self._number_of(focus):
            if aid in (A_LEFT, A_RIGHT, A_UP, A_DOWN):
                self._describe(focus)
            elif aid in (A_CONTEXT, A_MENU, A_PLAY):
                n, row = self._row_at(focus)
                if row and n != MORE and not row.get('catalog'):
                    self._play(n, row)

    def onFocus(self, cid):
        self._row_wake.set()
        if self._number_of(cid):
            self._describe(cid)
        else:
            self._undescribe()

    def _set_media(self, media):
        with self._lock:
            self.media = media
            self.state['media'] = media
            self.setProperty('dw.media', media)
            cached = list(self.data)
        for n in cached:
            self._show(n)
        self._show_catalogs()
        with self._lock:
            self._wire()
        self._row_wake.set()

    def onClick(self, cid):
        if cid in KINDS:
            if len(self.available_media) > 1:
                self._set_media('all' if KINDS[cid] == self.media else KINDS[cid])
            return
        n, row = self._row_at(cid)
        if row is None:
            return
        if n == MORE or row.get('catalog'):
            spec = row if n == MORE else row['catalog']
            self.next_grid = (dict(spec.get('params') or {}), spec.get('title') or '')
            if n != MORE:
                self.state['back_to'] = (n, row['key'])
            self.close_window()
        else:
            self._open_row(n, row)

    def _open_row(self, n, row):
        if row.get('work'):
            query = {'m': row['kind'], 'title': row['title'], 'tmdb': row['tmdb'], 'imdb': row['imdb']}
            # v5.10.519: over this page, which stays (it closed and Back went to the Home)
            from ..skinui.items import title_over_window
            if title_over_window(self, query):
                return
            self.next_title = query
            self.state['back_to'] = (n, row['key'])
            self.close_window()
        elif row.get('path'):
            self.next_action = row['path']
            self.close_window()

    def _play(self, n, row):
        from .discover_page import DiscoverWindow
        DiscoverWindow._play(self, row, open_row=lambda item: self._open_row(n, item))


def open_collection(app, params):
    """The page; a title or a catalog opened from it shows over the Home and the page comes back after it."""
    from . import ui_size
    from .app import _details_tile
    state = {}
    while True:
        window = CollectionWindow(ui_size.xml('dexhub_collection.xml'), app.addon_path, 'Default', '1080i',
                                  app=app, params=params, state=state)
        app._show(window)
        query, action, grid = window.next_title, window.next_action, window.next_grid
        del window
        if grid:
            route, title = grid
            try:
                app.open_grid(route, title=title)
            except Exception:
                xbmc.log('[DexHub] collection: grid failed:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
                return
            continue
        if action:
            xbmc.executebuiltin('RunPlugin("%s")' % action)
            return
        if not query:
            return True         # v5.10.533: Back: a page under this one comes back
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
            xbmc.log('[DexHub] collection: title page failed:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
            return
