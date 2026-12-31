# -*- coding: utf-8 -*-
"""The skin's title page (DialogVideoInfo.xml): its seasons, episodes, cast
and related titles, and the live labels of its buttons.

The page opens at once with the item's own data (Action(Info) on a Dex Hub
item); these listings fill it after. The data is the Python title page's
(homeui/details.py, run here without its window): the episode list from the
title's metadata add-on, TMDb for the cast, the related titles and the text
in the user's language, Dex Hub's playback store for progress. One read of
a title is kept for a few hours (titles/<id>.json); progress is read fresh.

Live labels for the page (Home window properties, tied to dhs.tp.id):
  dhs.tp.play       Play / Resume / Play S1E3 / Resume S1E3
  dhs.tp.status     what is left of the title in progress
  dhs.tp.season     the season to show first (the one being watched)
  dhs.tp.season_idx its place among the seasons; dhs.tp.ep_idx the episode's
  dhs.tp.fav        '1' when the title is a favourite
  dhs.tp.plot       the plot in the user's language
  dhs.tp.meta       the meta line with TMDb's genres and runtime
"""
from collections import deque
import time
from .. import lazy_tb as traceback
from .. import profile_scope
from urllib.parse import parse_qsl, urlencode

import xbmc

from . import common as C
from . import rows as RW
from ..homeui import rows as R

# v5.10.451: the page's live labels a new title must not show from the last
# one: cleared as another title's page opens (common.show_info), so the page
# shows its own facts or nothing until its labels come (publish)
LIVE_KEYS = ('dhs.tp.play', 'dhs.tp.status', 'dhs.tp.fav', 'dhs.tp.track', 'dhs.tp.plot', 'dhs.tp.meta',
             'dhs.tp.seasons', 'dhs.tp.tvstatus', 'dhs.tp.tvstatus_bg', 'dhs.tp.rating', 'dhs.tp.clearlogo',
             'dhs.tp.fanart', 'dhs.tp.poster', 'dhs.tp.studio_logo', 'dhs.tp.studio_chip', 'dhs.tp.director',
             'dhs.tp.released', 'dhs.tp.studio', 'dhs.tp.starring', 'dhs.tp.season', 'dhs.tp.season_idx',
             'dhs.tp.ep_idx', 'dhs.tp.pstep', 'dhs.tp.art.fanart', 'dhs.tp.art.clearlogo', 'dhs.tp.pg',
             'dhs.tp.pg1', 'dhs.tp.pg2', 'dhs.tp.pg3', 'dhs.tp.pg4', 'dhs.tp.pg5')


def clear_page(title_id):
    """Another title's page opens: the last one's labels go at once."""
    home = C.home()
    if not title_id or home.getProperty('dhs.tp.id') == title_id:
        return
    home.clearProperty('dhs.tp.id')
    home.clearProperty('dhs.tp.progress.token')
    for key in LIVE_KEYS:
        home.clearProperty(key)
    try:
        from ..homeui import ratings as RB
        for key in RB.props({}, prefix='dhs.tp.ratings.', limit=len(RB.ORDER)):
            home.clearProperty(key)
        for key in RB.section_keys():               # v5.10.636: the Ratings section
            home.clearProperty(RB.SECTION_PREFIX + key)
    except Exception:
        pass


SERIES_TYPES = ('series', 'episode', 'tv', 'show', 'anime', 'tvshow')
_MEM = {}
# The listing server and skin worker share an interpreter. Keep the latest
# open page waiting while the service is already making a Trakt request.
_PROGRESS_REQUESTS = deque(maxlen=1)
_PROGRESS_TOKEN = 'dhs.tp.progress.token'
# v5.10.670: the titles whose labels wait for their page to be up (publish_when_up)
import threading as _threading
_WAIT_LOCK = _threading.Lock()
_WAITING = set()


_MEM_TITLES = 12             # titles kept in memory (the reused interpreter lives long)
# v5.10.120: a title read without its cast and related titles (TMDb did not
# answer in time, or its id was not found) is read again after a few
# minutes, not kept for TTL_TITLE: on a box such a read kept the page's
# cast and "More like this" away for hours
THIN_TTL = 180.0
# the page's lists ask at the same moment; the ones waiting for the reader
# wait this long (a read took 10 to 11 s on a box, and with 10 s every
# list read the title again, three reads at once making each slower)
READ_WAIT = 45.0


def _fresh(data):
    data = data or {}
    thin = data.get('thin')
    if thin is None:
        # a file written before 5.10.120
        thin = not (data.get('cast') or data.get('related'))
    from ..auto_metadata import enabled, complete
    from ..meta_policy import source_appearance
    # v5.10.286 (GitHub #7/#17): in "Like Nuvio" too, a read whose hero
    # lacks plot or art (one saved while the page dropped TMDb's facts) is
    # read again after THIN_TTL, not kept for hours
    if enabled() or source_appearance():
        thin = thin or not complete(data.get('hero') or {})
    series = str((data.get('hero') or {}).get('media_type') or '').lower() in ('series','tv','tvshow','episode','anime')
    ttl = THIN_TTL if thin else (1800 if series else C.TTL_TITLE)
    return time.time() - float(data.get('t') or 0) < ttl


def _remember(key, data):
    _MEM.pop(key, None)
    _MEM[key] = data
    while len(_MEM) > _MEM_TITLES:
        _MEM.pop(next(iter(_MEM)))


def _int(value, default=0):
    try:
        return int(float(value))
    except Exception:
        return default


TOP_EPISODE = 9.2      # TMDb's scale (Nuvio's 9.7 is IMDb's; Ozymandias: 10 there, 9.4 here)


def _top_rated(rating):
    try:
        return float(rating) >= TOP_EPISODE
    except (TypeError, ValueError):
        return False


TMDB_SEASON_POSTER = 'https://image.tmdb.org/t/p/w500'


def sharp_face(url):
    """v5.10.689: an actor's picture for a 4K Home: TMDb's w185 stood there at 316 pixels and more."""
    return str(url or '').replace('image.tmdb.org/t/p/w185/', 'image.tmdb.org/t/p/h632/')


def page_art(title_id):
    """The art of the title page on show (its own item), while it is this
    title's (v5.10.110): the seasons and the episodes fall back to it.

    Art stays on list items; it never goes into an add-on address.
    """
    out = {}
    try:
        if not title_id or xbmc.getInfoLabel('ListItem.Property(dhs.id)') != title_id:
            return out
        for key in ('poster', 'fanart', 'landscape', 'thumb'):
            value = xbmc.getInfoLabel('ListItem.Art(%s)' % key)
            if value:
                out[key] = value
    except Exception:
        pass
    return out


class HeadlessTitle(object):
    """homeui DetailsWindow's data side for one title, without a window."""

    _bound = False

    def __init__(self, q):
        RW.app()
        self._bind()
        self.app = RW.app()
        self.s = self.app.settings
        media = str(q.get('m') or 'movie').lower()
        self.series = media in SERIES_TYPES
        self.media_type = media if media in ('series', 'anime') else ('series' if self.series else 'movie')
        self.source_provider_id = q.get('src') or ''
        # v5.10.194: a server show's route (its episodes play from the server)
        self.server = dict(parse_qsl(q['srv'])) if q.get('srv') else None
        self.q = dict(q)
        canonical = q.get('id') or q.get('imdb') or ''
        if not canonical and q.get('tmdb'):
            canonical = 'tmdb:%s' % q['tmdb']
        self.canonical = canonical
        self.title_id = q.get('i') or C.short_id('%s|%s' % ('series' if self.series else 'movie', canonical))
        self.hero = {'kind': 'work', 'media_type': 'series' if self.series else 'movie',
                     'title': q.get('title') or '', 'year': q.get('year') or '',
                     'imdb_id': q.get('imdb') or '', 'tmdb_id': q.get('tmdb') or '', 'plot': '',
                     'path': ''}
        from .title_seed import seed_hero
        seed_hero(self.hero, q)
        self._seed_source_hero()
        self.want_season = -1
        self.want_episode = 0
        self.tmdb = {}
        self.tmdb_id = str(self.hero.get('tmdb_id') or q.get('tmdb') or '')
        self.seasons = []
        self.episodes = {}
        self.cast = []
        self.related = []
        # v5.10.313: the Collection card and the Studios row (title_extras)
        self.extras = None
        self.progress = {}
        self.favorite = False
        self._tmdb_seasons = {}
        self._closing = False
        self._loaded = False
        self._play_target = None
        self._episodes_ready = False

    def _seed_source_hero(self):
        from ..meta_policy import source_appearance, server_first
        # v5.10.198: a server title shows its server's own text and art (the
        # card's), the chosen source fills the rest (meta_policy.server_first)
        server = bool(self.server) and server_first()
        if server:
            self.hero['_server'] = True
        if not source_appearance() and not server:
            return
        selected = xbmc.getInfoLabel('ListItem.Property(dhs.id)') or xbmc.getInfoLabel('ListItem.Property(dhs.gid)')
        if not selected or selected != self.title_id:
            return
        info = xbmc.getInfoLabel
        if info('ListItem.DBType') == 'episode' or info('ListItem.Episode'):
            # v5.10.140: an episode card (Continue Watching, Next Up) opens
            # its series' page: the episode's title, plot, still and rating
            # are not the series'. Only the series' name, logo and backdrop.
            value = info('ListItem.TVShowTitle')
            if value:
                self.hero['title'] = value
            for field in ('fanart', 'clearlogo'):
                value = info('ListItem.Art(%s)' % field)
                if value:
                    self.hero[field] = value
            return
        for field, label in (('title', 'Title'), ('plot', 'Plot'), ('year', 'Year'), ('tagline', 'Tagline')):
            value = info('ListItem.' + label)
            if value:
                self.hero[field] = value
        for field in ('poster', 'fanart', 'landscape', 'clearlogo'):
            value = info('ListItem.Art(%s)' % field)
            if value:
                self.hero[field] = value
        genre = info('ListItem.Genre')
        if genre:
            self.hero['genres'] = [value.strip() for value in genre.split(' / ') if value.strip()]
        studio = info('ListItem.Studio')
        if studio:
            self.hero['studio'] = [studio]
        for field, label in (('imdb_id', 'UniqueID(imdb)'), ('tmdb_id', 'UniqueID(tmdb)')):
            value = info('ListItem.' + label)
            if value and not self.hero.get(field):
                self.hero[field] = value
        try:
            score = float(info('ListItem.Rating') or 0)
            if score:
                self.hero['rating'] = score
        except ValueError:
            pass

    @classmethod
    def _bind(cls):
        if cls._bound:
            return
        from ..homeui import details as D
        from ..homeui import window as W
        for name in ('_tmdb_lang', '_resolve_tmdb_id', '_apply_helper_cache', '_local_ratings', '_set_studio',
                     '_load_tmdb', '_apply_tmdb', '_tmdb_tile', '_addon_meta', '_load_episodes',
                     '_remember_series', '_ids', '_episode', '_episode_row', '_server_path', '_tmdb_season', '_helper_season',
                     '_load_progress', '_trakt_watched', '_load_favorite', '_percent', '_watched',
                     '_next_episode', '_left_line', '_imdb_for_votes',
                     # v5.10.662: _apply_tmdb calls it (every title page logged "tmdb apply failed")
                     '_nuvio_parity_hero'):
            setattr(cls, name, D.DetailsWindow.__dict__[name])
        for name in ('tmdb_settings', '_tmdb_language', '_supplement_badges', '_studio_badge', '_rating_badges'):
            setattr(cls, name, W._BaseWindow.__dict__[name])
        cls._bound = True

    def tr(self, text):
        return self.app.tr(text)

    def show_hero(self, *_args, **_kwargs):
        pass

    # ------------------------------------------------------------ loading
    def _key(self):
        from .. import meta_source
        # v5.10.448: v4 for the director, release date and studio (details card)
        return 'staged-v4|%s|%s|%s|%s|%s|%s' % (
            self.media_type, self.canonical, self.source_provider_id, self._tmdb_lang(),
            meta_source.get_meta_source_for(self.source_provider_id),
            meta_source.ADDON.getSetting('metadata_generation') or '')

    def load(self, refresh=False):
        """The title's data: from memory, from its file, or read now."""
        key = self._key()
        if not refresh:
            hit = _MEM.get(key)
            if hit and _fresh(hit):
                self._restore(hit)
                return self
            if self._from_file(key):
                return self
        # v5.10.118: the page's lists ask at the same moment; one of them
        # reads the title, the others wait for its file
        asked = time.time()
        with C.file_lock(C.title_file(key), timeout=READ_WAIT):
            if self._from_file(key, since=asked if refresh else 0.0):
                return self
            return self._read(key)

    def _from_file(self, key, since=0.0):
        data = C.read_json(C.title_file(key))
        written = float((data or {}).get('t') or 0)
        if data and _fresh(data) and written >= since:
            _remember(key, data)
            self._restore(data)
            return True
        return False

    def _read(self, key):
        started = time.monotonic()
        steps = []

        def step(name, run):
            began = time.monotonic()
            try:
                run()
            except Exception:
                C.log('title %s failed:\n%s' % (name, traceback.format_exc()), xbmc.LOGWARNING)
            steps.append('%s %.0f' % (name, (time.monotonic() - began) * 1000))

        step('helper cache', self._apply_helper_cache)
        step('tmdb', self._load_tmdb)
        step('tmdb apply', self._apply_tmdb)
        step('extras', self._extras_from_tmdb)
        if self.q.get('ip'):
            step('iptv', self._iptv_fill)
        if self.series:
            # Publish the season index without waiting for metadata providers.
            self._seed_seasons()
            if not self.seasons:
                step('episodes', self._load_episodes)
                self._episodes_ready = True
        self._loaded = True
        data = self._snapshot()
        _remember(key, data)
        C.write_json(C.title_file(key), data)
        C.log('title "%s" read in %.0f ms (%s ms; tmdb %s, cast %d, related %d, seasons %d)%s' % (
            self.hero.get('title') or self.canonical, (time.monotonic() - started) * 1000, ', '.join(steps),
            self.tmdb_id or 'none', len(self.cast), len(self.related), len(self.seasons),
            ', read again in %d min' % (THIN_TTL // 60) if data.get('thin') else ''))
        return self

    def _iptv_fill(self):
        """v5.10.560: an IPTV title (q 'ip'): TMDb first, then what its
        provider says (title_seed.iptv); no backdrop: its poster fills the
        page (the page colour follows it); a series TMDb has no seasons for
        takes its provider's seasons and episodes."""
        from .title_seed import iptv
        seed = iptv(self.title_id)
        for key in ('title', 'plot', 'year', 'poster', 'fanart', 'rating', 'genres'):
            if seed.get(key) and not self.hero.get(key):
                self.hero[key] = seed[key]
        if not self.hero.get('plot') or not self.hero.get('genres'):
            # the provider's own page of the title (get_vod_info / get_series_info)
            from ..homeui import vod
            more = vod.provider_info(seed.get('route') or '', self.q.get('vs') or '')
            for key in ('plot', 'genres', 'year', 'rating', 'poster', 'fanart', 'director'):
                if more.get(key) and not self.hero.get(key):
                    self.hero[key] = more[key]
        if not (self.hero.get('fanart') or self.hero.get('landscape')) and self.hero.get('poster'):
            self.hero['fanart'] = self.hero['poster']
        if self.series and self.q.get('vs') and not (self.tmdb or {}).get('seasons'):
            from ..homeui import vod
            from ..homeui.details import season_label
            numbers, episodes = vod.series_rows(self.q['vs'], self.hero.get('title') or '')
            if numbers:
                self.episodes = dict(episodes)
                self.seasons = [(n, season_label(self.tr, n, '', self.hero.get('title'))) for n in numbers]
                self._episodes_ready = True

    def _snapshot(self):
        return {
            't': time.time(),
            'episodes_ready': self._episodes_ready,
            'hero': dict((k, v) for k, v in self.hero.items() if not str(k).startswith('_')),
            'tmdb_id': self.tmdb_id,
            'tmdb_seasons': list((self.tmdb or {}).get('seasons') or []),
            'seasons': [list(s) for s in self.seasons],
            'episodes': dict((str(k), v) for k, v in self.episodes.items()),
            'tmdb_season_cache': dict((str(k), dict((str(e), r) for e, r in (v or {}).items()))
                                      for k, v in self._tmdb_seasons.items()),
            'cast': self.cast,
            'related': self.related,
            'extras': self.extras,
            # read without TMDb's part: kept a few minutes only (THIN_TTL)
            'thin': not (self.cast or self.related),
        }

    def _restore(self, data):
        cached = {k: v for k, v in (data.get('hero') or {}).items()
                  if v not in (None, '', [], 0) or not self.hero.get(k)}
        if self.hero.get('_server'):
            # v5.10.198: a server title's own text and art, seeded from its
            # card, stay over what an older read of the page kept
            for field in ('title', 'plot', 'tagline', 'genres', 'poster', 'fanart', 'landscape', 'clearlogo'):
                if self.hero.get(field):
                    cached.pop(field, None)
        self.hero.update(cached)
        self.tmdb_id = str(data.get('tmdb_id') or self.tmdb_id or '')
        self.tmdb = {'seasons': list(data.get('tmdb_seasons') or [])}
        self.seasons = [tuple(s) for s in data.get('seasons') or []]
        self.episodes = {}
        from ..homeui.episode_meta import unique_episodes
        for key, value in (data.get('episodes') or {}).items():
            self.episodes[_int(key)] = unique_episodes(value, season=_int(key)) if value is not None else None
        self._tmdb_seasons = {}
        for key, value in (data.get('tmdb_season_cache') or {}).items():
            self._tmdb_seasons[_int(key)] = dict((_int(e), r) for e, r in (value or {}).items())
        self.cast = list(data.get('cast') or [])
        self.related = list(data.get('related') or [])
        self.extras = data.get('extras')
        self._episodes_ready = bool(data.get('episodes_ready'))
        self._loaded = True

    def _seed_seasons(self):
        for season in (self.tmdb or {}).get('seasons') or []:
            number = _int(season.get('season_number'), -1)
            if number < 0 or not _int(season.get('episode_count')):
                continue
            self.episodes[number] = None
        numbers = sorted(n for n in self.episodes if n > 0) + sorted(n for n in self.episodes if n <= 0)
        names = dict((_int(x.get('season_number'), -1), x.get('name') or '') for x in (self.tmdb or {}).get('seasons') or [])
        from ..homeui.details import season_label
        self.seasons = [(n, season_label(self.tr, n, names.get(n), self.hero.get('title'))) for n in numbers]

    def ensure_episodes(self):
        if not self.series or self._episodes_ready:
            return
        key = self._key()
        # A second episode widget can reuse the first reader's provider IDs.
        with C.file_lock(C.title_file(key) + '.episodes', timeout=READ_WAIT):
            self._from_file(key)
            if self._episodes_ready:
                return
            self._load_episodes()
            self._episodes_ready = True
            self.save()

    def _season_rows(self, number):
        # Keep source-specific video IDs: defer the provider read, never guess them.
        self.ensure_episodes()
        from ..homeui.details import DetailsWindow
        return DetailsWindow._season_rows(self, number)

    def _after(self, season, episode, order):
        if self.episodes.get(season) is None:
            for entry in (self.tmdb or {}).get('seasons') or []:
                if _int(entry.get('season_number'), -1) == season:
                    count = _int(entry.get('episode_count'))
                    if 0 < episode < count:
                        return season, {'season': season, 'episode': episode + 1}
        from ..homeui.details import DetailsWindow
        return DetailsWindow._after(self, season, episode, order)

    def _extras_from_tmdb(self):
        from .title_extras import extract
        self.extras = extract(self.tmdb if isinstance(self.tmdb, dict) else {}, self.series)

    def ensure_extras(self):
        """A title read before 5.10.313 has no extras: TMDb's details are
        cached a day, so they come from there (no request in most cases)."""
        if self.extras is not None:
            return self
        try:
            self._load_tmdb()
            self._extras_from_tmdb()
            if self.tmdb:
                self.save()
        except Exception:
            C.log('title extras:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
            self.extras = {}
        return self

    def save(self):
        data = self._snapshot()
        _remember(self._key(), data)
        C.write_json(C.title_file(self._key()), data)

    def fresh_state(self, *, cache_only=False):
        """Progress and favourite: read every time (they change with playback)."""
        try:
            self._load_progress(cache_only=cache_only)
        except Exception:
            self.progress = {}
        try:
            self._load_favorite()
        except Exception:
            self.favorite = False
        return self

    # ------------------------------------------------------------ the page
    def play_choice(self, *, seed=False):
        """(label, status, (season, episode) or None) of the Play button."""
        play_label, status = self.tr('تشغيل'), ''
        target = None
        if self.series:
            season, row = self._next_episode()
            if seed and self.progress:
                # Before the season index arrives, only an actual resume is known.
                key, recent = max(self.progress.items(), key=lambda item: _int(item[1].get('updated_at')))
                if key[1] > 0 and not self._watched(recent) and self._percent(recent) > 0:
                    season, row = key[0], {'episode': key[1]}
            if season is not None and row:
                progress = self.progress.get((season, row.get('episode')))
                code = 'S%dE%d' % (season, _int(row.get('episode')))
                if progress and not self._watched(progress) and self._percent(progress) > 0:
                    play_label = self.tr('استئناف %s') % code
                    status = self._left_line(progress, '')   # v5.10.323: Play names the episode
                else:
                    play_label = self.tr('تشغيل %s') % code
                target = (season, row.get('episode'))
        else:
            progress = self.progress.get((0, 0))
            if progress and not self._watched(progress) and self._percent(progress) > 0:
                play_label = self.tr('استئناف')
                status = self._left_line(progress, '')
        self._play_target = target
        return play_label, status, target

    def _logo_fallback(self):
        """v5.10.552: a page opened from a server card (Silo, Plex) kept the
        server's art, which has no logo, so the name showed as plain text
        while the Home showed the work's logo. TMDb's logo (in the language
        the Home uses) fills it: from the cache, else asked once."""
        if self.hero.get('clearlogo') or self.hero.get('_logo_tried'):
            return
        self.hero['_logo_tried'] = True
        tmdb_id = str(self.tmdb_id or self.hero.get('tmdb_id') or '')
        imdb_id = str(self._imdb() or '')
        if not (tmdb_id or imdb_id):
            return
        try:
            from .. import tmdb_direct as T
            media = 'series' if self.series else 'movie'
            art = T.art_cached_only(tmdb_id, imdb_id, media) or T.art_for(tmdb_id, imdb_id, media) or {}
        except Exception as exc:
            xbmc.log('[DexHub] title page logo: %s' % exc, xbmc.LOGDEBUG)
            return
        logo = str(art.get('clearlogo') or '').strip()
        if logo.lower().endswith('.svg'):
            logo = logo[:-4] + '.png'
        if logo:
            self.hero['clearlogo'] = logo

    def _apply_cached_source(self):
        from .. import meta_policy, meta_source, render_metadata
        source = meta_source.get_meta_source_for(self.source_provider_id)
        if source in ('', 'auto', 'native', 'tmdb') or meta_policy.keep_server_meta(self.hero):
            return
        ids = {'imdb_id': self._imdb(), 'tmdb_id': self.tmdb_id or self.hero.get('tmdb_id'),
               'tvdb_id': self.hero.get('tvdb_id')}
        if not any(ids.values()):
            return
        data = render_metadata.cached(source, ids, self.media_type)
        for field, aliases in (
                ('title', ('name', 'title')), ('plot', ('description', 'plot', 'overview')),
                ('tagline', ('tagline',)), ('genres', ('genres',)),
                ('mpaa', ('certification', 'mpaa')), ('poster', ('poster',)),
                ('fanart', ('background', 'fanart')), ('clearlogo', ('clearlogo', 'logo'))):
            value = next((data[key] for key in aliases if data.get(key)), None)
            if value:
                self.hero[field] = value

    def _page_query(self):
        return urlencode([(k, v) for k, v in sorted(self.q.items()) if k not in ('pid', 'rev')])

    def on_page(self):
        return (xbmc.getCondVisibility('Window.IsVisible(movieinformation)')
                and xbmc.getInfoLabel('ListItem.Property(dhs.id)') == self.title_id)

    def publish_when_up(self):
        """v5.10.670: the page's labels, now when the page is up, else the moment it is.

        Since 5.10.667 the labels were published only while the page was already showing this
        title (publish(page_only=True)). But the request that publishes them is the page's own
        first list filling: until that list has its items the page has nothing in focus, so
        nothing tells which title it shows, and the check failed every time a page opened. The
        labels were dropped and never asked for again: no ratings, no Ratings section, no Play
        label of its own (the user, 14 Dec 2026: «التصميم الجميل للتقيمات اللي ف صفحة العمل
        اختفى»). A page that is not up yet is waited for, four seconds at most, off the request
        (the list is not held back); a page that shows another title ends the wait."""
        if self.on_page():
            return self.publish(page_only=True)
        with _WAIT_LOCK:
            if self.title_id in _WAITING:
                return
            _WAITING.add(self.title_id)

        def later():
            try:
                for _ in range(80):
                    xbmc.sleep(50)
                    if self.on_page():
                        self.publish(page_only=True)
                        C.log('title labels published once the page was up: %s' % self.title_id)
                        return
                    shown = xbmc.getInfoLabel('ListItem.Property(dhs.id)')
                    if shown and shown != self.title_id and xbmc.getCondVisibility('Window.IsVisible(movieinformation)'):
                        return                      # another title's page
                    if xbmc.Monitor().abortRequested():
                        return
            except Exception as exc:
                xbmc.log('[DexHub] title labels: %s' % exc, xbmc.LOGWARNING)
            finally:
                with _WAIT_LOCK:
                    _WAITING.discard(self.title_id)
        import threading
        threading.Thread(target=later, name='DexHubTitleLabels').start()

    def publish_seed(self):
        """Show the card and local resume while the title lists are loading."""
        if not self.on_page() or C.prop('dhs.tp.id') == self.title_id:
            return
        started = time.monotonic()
        self._load_progress(watched=set())
        label, status, target = self.play_choice(seed=True)
        if not self.on_page() or C.prop('dhs.tp.id') == self.title_id:
            return
        clear_page(self.title_id)
        C.set_prop(_PROGRESS_TOKEN, '')
        props = {'dhs.tp.play': label if status else '',
                 'dhs.tp.status': status or xbmc.getInfoLabel('ListItem.Property(dhs.remaining)'),
                 'dhs.tp.pstep': self._progress_step(target),
                 'dhs.tp.plot': self.hero.get('plot'),
                 'dhs.tp.clearlogo': self.hero.get('clearlogo'),
                 'dhs.tp.fanart': self.hero.get('fanart') or self.hero.get('landscape'),
                 'dhs.tp.poster': self.hero.get('poster'),
                 'dhs.tp.iptv': '1' if self.q.get('ip') else '',
                 'dhs.tp.q': self._page_query()}
        for key, value in props.items():
            C.set_prop(key, value)
        C.set_prop('dhs.tp.id', self.title_id)
        C.log('title card and local progress in %.0f ms' % ((time.monotonic() - started) * 1000))

    def queue_progress(self):
        if not self.on_page() or C.prop('dhs.tp.id') != self.title_id or C.prop(_PROGRESS_TOKEN):
            return
        token = str(time.monotonic_ns())
        C.set_prop(_PROGRESS_TOKEN, token)
        _PROGRESS_REQUESTS.append((self, token, profile_scope.key()))

    def publish(self, *, page_only=False):
        """The page's live labels (see the module's doc)."""
        self._apply_cached_source()
        self._logo_fallback()
        label, status, target = self.play_choice()
        try:
            from .. import tracking
            track = tracking.button_label('%s|%s' % ('series' if self.series else 'movie', self.canonical))
        except Exception:
            track = ''
        chips = self._show_chips()
        props = {'dhs.tp.play': label, 'dhs.tp.status': status, 'dhs.tp.fav': '1' if self.favorite else '0',
                 'dhs.tp.track': track,
                 'dhs.tp.plot': self.hero.get('plot') or '', 'dhs.tp.meta': self._meta(),
                 'dhs.tp.seasons': chips[0], 'dhs.tp.tvstatus': chips[1], 'dhs.tp.tvstatus_bg': chips[2],
                 'dhs.tp.rating': RW.Context.rating(dict(self.hero, kind='work')),
                 'dhs.tp.clearlogo': self.hero.get('clearlogo') or '',
                 # v5.10.286 (GitHub #7): the page's backdrop and poster when
                 # the card opened it without any (skin DialogVideoInfo.xml)
                 'dhs.tp.fanart': self.hero.get('fanart') or self.hero.get('landscape') or '',
                 'dhs.tp.poster': self.hero.get('poster') or '',
                 'dhs.tp.studio_logo': self.hero.get('studio_logo') or '',
                 'dhs.tp.studio_chip': '1' if self.hero.get('studio_logo_chip') else '',
                 # v5.10.448: the cinematic layout's details card
                 'dhs.tp.director': self.hero.get('director') or '',
                 'dhs.tp.released': self.hero.get('released') or '',
                 'dhs.tp.studio': self.hero.get('studio') or '',
                 'dhs.tp.starring': ', '.join(c.get('name') for c in (self.cast or [])[:2] if c.get('name')),
                 # v5.10.560: an IPTV title's page: poster layout with tabs (the skin)
                 'dhs.tp.iptv': '1' if self.q.get('ip') else ''}
        numbers = [n for n, _label in self.seasons]
        season_idx, ep_idx, season = 0, 0, ''
        if numbers:
            want = target[0] if target else numbers[0]
            if want in numbers:
                season_idx = numbers.index(want)
            season = str(numbers[season_idx])
            if target and target[0] == numbers[season_idx]:
                rows = self.episodes.get(numbers[season_idx]) or []
                for index, row in enumerate(rows):
                    if _int(row.get('episode')) == _int(target[1]):
                        ep_idx = index
                        break
            from .rtl_rows import mirror_index
            # v5.10.678: right to left the page's rows come last first
            season_idx = mirror_index(season_idx, len(numbers))
            ep_idx = mirror_index(ep_idx, len(self.episodes.get(_int(season)) or []))
        props.update({'dhs.tp.season': season, 'dhs.tp.season_idx': str(season_idx), 'dhs.tp.ep_idx': str(ep_idx)})
        from ..homeui import ratings as RB
        from ..ui_preferences import enabled
        props.update(RB.props(self.hero.get('ratings') if enabled('metadata_badges') else {}, prefix='dhs.tp.ratings.',
                              limit=len(RB.ORDER)))
        props.update(self._ratings_section())
        props.update(self._parents_guide())
        # v5.10.323: the time left as a bar in ten steps beside its line
        props['dhs.tp.pstep'] = self._progress_step(target)
        # v5.10.322: the backdrop and logo chosen with Change artwork
        try:
            from ..art_choice import chosen
            mine = chosen(self.tmdb_id or self.hero.get('tmdb_id') or '', self._imdb(),
                          'series' if self.series else 'movie')
        except Exception:
            mine = {}
        if not mine.get('fanart'):
            # v5.10.595: the backdrop of this period when artwork rotates,
            # the same one as the title's card
            try:
                from ..art_rotate import pick as rotation
                mine = dict(mine, fanart=rotation(self.tmdb_id or self.hero.get('tmdb_id') or '',
                                                  'series' if self.series else 'movie').get('fanart') or '')
            except Exception:
                pass
        props['dhs.tp.art.fanart'] = mine.get('fanart') or ''
        props['dhs.tp.art.clearlogo'] = mine.get('clearlogo') or ''
        # v5.10.612: a film confirmed to carry Dolby Vision Profile 7 FEL (fel.py)
        try:
            from .. import fel
            props['dhs.tp.fel'] = self.title_id if (not self.series and fel.is_fel(self._imdb())) else ''
        except Exception:
            props['dhs.tp.fel'] = ''
        try:                                   # v5.10.612: a whole disc was found for it (disc_library)
            from .. import disc_library
            props['dhs.tp.disc'] = self.title_id if (not self.series and self._imdb() in disc_library.load()) else ''
        except Exception:
            props['dhs.tp.disc'] = ''
        if page_only and not self.on_page():
            return
        if C.prop('dhs.tp.id') != self.title_id:
            C.set_prop('dhs.tp.id', '')
        for key, value in props.items():
            C.set_prop(key, value)
        # v5.10.448: the page's own query, for page_guard to open it again
        C.set_prop('dhs.tp.q', self._page_query())
        # the id last: the page takes the labels together, once they are all this title's
        C.set_prop('dhs.tp.id', self.title_id)
        try:
            from .actions import publish_title_look      # v5.10.652: the look button's name
            publish_title_look()
        except Exception:
            pass
        self._warm_on_open()
        self._ai_plot()
        self._ratings_later()

    def _ratings_section(self):
        """v5.10.636: the Ratings section's labels (homeui/ratings.section): a section of the
        one page, or the Ratings tab's."""
        from ..homeui import ratings as RB
        from ..ui_preferences import enabled
        from ..bar_sections import _t
        on = enabled('metadata_badges')
        if on:
            # what the background asked already (kept on Home: the page is published again
            # on every list it fills, and from a new interpreter)
            kept = self._kept_ratings()
            if kept:
                merged = dict(self.hero.get('ratings') or {})
                for key, value in kept.items():
                    merged.setdefault(key, value)
                self.hero['ratings'] = dict((key, merged[key]) for key in RB.ORDER if merged.get(key))
        return RB.section(self.hero.get('ratings') if on else {}, self.title_id if on else '', tr=_t)

    def _kept_ratings(self):
        import json
        try:
            data = json.loads(C.home().getProperty('dhs.tp.rv.kept') or '{}')
        except ValueError:
            return {}
        return data.get('r') or {} if data.get('id') == self.title_id else {}

    def _ratings_later(self):
        """v5.10.636: the section wants every source, not the few the caches had:
        once per title, MDBList (with its key), Trakt, TMDb, IMDb and MyAnimeList are
        asked in the background and the page's ratings follow a moment later."""
        try:
            from ..ui_preferences import enabled
            home = C.home()
            if not enabled('metadata_badges') or \
                    home.getProperty('dhs.tp.rv.asked') == self.title_id or self._kept_ratings():
                return
            tmdb = str(self.tmdb_id or self.hero.get('tmdb_id') or '')
            imdb = self._imdb() or ''
            if not (tmdb.isdigit() or imdb.startswith('tt')):
                return
            home.setProperty('dhs.tp.rv.asked', self.title_id)
            title_id, media = self.title_id, 'tv' if self.series else 'movie'
            had = dict(self.hero.get('ratings') or {})

            def later():
                from ..homeui import ratings as RB
                from ..bar_sections import _t
                found = RB.collect(tmdb_id=tmdb if tmdb.isdigit() else '', imdb_id=imdb, media_type=media,
                                   network=True, full=True)
                merged = dict(had)
                for key, value in found.items():
                    merged.setdefault(key, value)
                merged = dict((key, merged[key]) for key in RB.ORDER if merged.get(key))
                import json
                C.set_prop('dhs.tp.rv.kept', json.dumps({'id': title_id, 'r': merged}))
                if merged == had or C.home().getProperty('dhs.tp.id') != title_id:
                    return
                self.hero['ratings'] = merged
                for key, value in RB.props(merged, prefix='dhs.tp.ratings.', limit=len(RB.ORDER)).items():
                    C.set_prop(key, value)
                section = RB.section(merged, title_id, tr=_t)
                rv_id = RB.SECTION_PREFIX + 'id'
                C.set_prop(rv_id, '')
                for key, value in section.items():
                    if key != rv_id:
                        C.set_prop(key, value)
                C.set_prop(rv_id, section.get(rv_id) or '')
                C.log('title ratings for %s: %s' % (title_id, ', '.join(sorted(merged))))
            import threading
            # not a daemon: a listing call that ends first still lets it finish (a few requests, 6 s each)
            threading.Thread(target=later, name='DexHubTitleRatings').start()
        except Exception as exc:
            xbmc.log('[DexHub] title ratings: %s' % exc, xbmc.LOGWARNING)

    def _ai_plot(self):
        """v5.10.588: AI metadata translation: a story TMDb has only in another language is put
        in the metadata language (meta_ai), from the kept translation at once or a moment later."""
        try:
            from .. import meta_ai
            if not meta_ai.enabled():
                return
            # the page shows the item's own story when TMDb gave none in the language (Nuvio's
            # way keeps the catalog's text): that one is translated then
            plot = self.hero.get('plot') or xbmc.getInfoLabel('ListItem.Plot') or ''
            code = meta_ai.target()
            if not meta_ai.needs(plot, code):
                xbmc.log('[DexHub] AI metadata: %s: %s' % (
                    self.hero.get('title') or self.title_id,
                    'no language to translate into' if not code else
                    ('no story' if not plot.strip() else 'its story is in the language already')), xbmc.LOGINFO)
                return
            hit = meta_ai.cached(plot, code)
            if hit:
                C.set_prop('dhs.tp.plot', hit)
                return
            title_id, title, year = self.title_id, self.hero.get('title') or '', str(self.hero.get('year') or '')

            def later():
                text = meta_ai.translate(plot, title, year, 'plot', code)
                if text and C.home().getProperty('dhs.tp.id') == title_id:
                    C.set_prop('dhs.tp.plot', text)
            import threading
            # not a daemon: a listing call that ends first still lets it finish (one request, 40 s at most)
            threading.Thread(target=later, name='DexHubAIPlot').start()
        except Exception as exc:
            xbmc.log('[DexHub] AI metadata: %s' % exc, xbmc.LOGWARNING)

    def _warm_on_open(self):
        """v5.10.448: the sources search as the page opens ("Available on").
        The Play button's onfocus starts it too, but Kodi runs no onfocus for
        the control a page opens on, and the page's own onload comes before
        its properties. Once per title, with the skin's dexhub.warm.page."""
        home = C.home()
        if not self.canonical or home.getProperty('dexhub.warm.page') == self.title_id:
            return
        # the classic page has no sources line any more: only the cinematic
        # card shows what the search found (Play still warms it on focus)
        if xbmc.getInfoLabel('Skin.String(dh.titlelayout)') != 'cinematic':
            from .. import title_sources        # v5.10.612: or the page shows Flix's source cards
            if not title_sources.enabled():
                return
        home.setProperty('dexhub.warm.page', self.title_id)
        q = [(k, v) for k, v in sorted(self.q.items()) if k != 'pid'] + [('pid', self.title_id)]
        xbmc.executebuiltin('RunPlugin(%s?%s)' % (C.BASE, urlencode([('action', 'skin_warm_sources')] + q)))

    def _imdb(self):
        for value in (self.hero.get('show_imdb_id'), self.hero.get('imdb_id'), self.canonical):
            value = str(value or '')
            if value.startswith('tt'):
                return value.split(':')[0]
        return ''

    @staticmethod
    def _pg_props(PG, rows):
        labels = PG.pills(rows)
        props = {'dhs.tp.pg': '1' if labels else ''}
        for index in range(5):
            props['dhs.tp.pg%d' % (index + 1)] = labels[index] if index < len(labels) else ''
        return props

    def _parents_guide(self):
        """v5.10.322 (GitHub #21): IMDb's Parents Guide under the plot, as
        pills since 5.10.323; read in the background the first time (the
        page shows it a moment later)."""
        from ..ui_preferences import value
        from .. import parents_guide as PG
        empty = self._pg_props(PG, [])
        if str(value('parents_guide') or 'true').lower() == 'false':
            return empty
        imdb = self._imdb()
        if not imdb:
            return empty
        rows = PG.guide(imdb, network=False)
        if rows is not None:
            return self._pg_props(PG, rows)
        title_id = self.title_id

        def later():
            found = PG.guide(imdb)
            if found and C.home().getProperty('dhs.tp.id') == title_id:
                for key, val in self._pg_props(PG, found).items():
                    C.set_prop(key, val)
        import threading
        threading.Thread(target=later, name='DexHubParentsGuide', daemon=True).start()
        return empty

    def _progress_step(self, target):
        """0 to 10: how far the title (or the episode Play resumes) is."""
        try:
            key = (int(target[0]), int(target[1])) if target else (0, 0)
            progress = self.progress.get(key) or (self.progress.get((target[0], target[1])) if target else None)
            if not progress or self._watched(progress):
                return ''
            percent = self._percent(progress)
            if percent <= 0:
                return ''
            return str(max(1, min(10, int(round(percent / 10.0)))))
        except Exception:
            return ''

    def _meta(self):
        """The page's own meta line, only when it knows more than the card
        (genres or a runtime from TMDb); else the card's line stays."""
        hero = self.hero
        if not (hero.get('genres') or hero.get('duration')):
            return ''
        ctx = RW.Context('all')
        return ctx.meta({'kind': 'work', 'year': hero.get('year') or '', 'rating': hero.get('rating') or 0,
                         'duration': hero.get('duration') or 0, 'genres': hero.get('genres') or [],
                         'mpaa': hero.get('mpaa') or ''})

    def _show_chips(self):
        """v5.10.226: the show's seasons and status as chips beside its badge."""
        if not self.series:
            return '', '', ''
        hero = self.hero
        count = len([n for n, _label in self.seasons if _int(n) > 0]) or _int(hero.get('seasons_count'))
        return RW.show_chips(self.tr, count, hero.get('tv_status'))

    def episodes_label(self, count):
        """'10 episodes' in the user's language (Arabic counts its plurals)."""
        if count <= 0:
            return ''
        if count == 1:
            return self.tr('حلقة واحدة')
        if count == 2:
            return self.tr('حلقتان')
        if count <= 10:
            return self.tr('%d حلقات') % count
        return self.tr('%d حلقة') % count

    def season_items(self):
        """The seasons row: TMDb's season poster, else the title's own (v5.10.110)."""
        page = page_art(self.title_id)
        hero = self.hero
        show_poster = hero.get('poster') or page.get('poster') or ''
        fanart = hero.get('fanart') or page.get('fanart') or ''
        tmdb = {}
        for season in (self.tmdb or {}).get('seasons') or []:
            if isinstance(season, dict):
                tmdb[_int(season.get('season_number'), -1)] = season
        items = []
        for number, label in self.seasons:
            info = tmdb.get(number) or {}
            poster = (TMDB_SEASON_POSTER + info['poster_path']) if info.get('poster_path') else show_poster
            count = len(self.episodes.get(number) or []) or _int(info.get('episode_count'))
            items.append({'label': label, 'label2': self.episodes_label(count), 'path': '', 'folder': False,
                          'art': {'poster': poster, 'thumb': poster, 'fanart': fanart},
                          'info': {'title': label, 'mediatype': 'season', 'season': number,
                                   'tvshowtitle': hero.get('title') or ''},
                          'props': {'season': str(number), 'dhs.id': self.title_id, 'kind': 'season',
                                    'sub': self.episodes_label(count)}})
        return items

    def episode_items(self, number):
        from .. import episode_titles as ET
        rows = self._season_rows(number) or []
        ctx = RW.Context('all')
        hero = self.hero
        page = page_art(self.title_id)
        backdrop = (hero.get('landscape') or hero.get('fanart') or page.get('landscape')
                    or page.get('fanart') or '')
        items = []
        # v5.10.560: an IPTV series' page plays the provider's episodes
        iptv = {}
        if self.q.get('vs'):
            from ..homeui import vod
            iptv = vod.episode_routes(self.q['vs'], number, hero.get('title') or '', self.tmdb_id)
        nas = self.q.get('nas') == '1'
        # v5.10.595: a source that names its episodes "Episode 3" (and gives
        # no story) takes TMDb's names and stories, as the setting says
        # (Episode names: all); one request per season, kept a month
        tmdb_rows = {}
        if ET.mode() != 'off' and any(ET.generic(r.get('title')) or not r.get('plot') for r in rows):
            try:
                from .. import tmdb_direct
                tmdb_rows = tmdb_direct.season_episodes(
                    self.tmdb_id, str(hero.get('imdb_id') or self.q.get('imdb') or ''), number, False,
                    tmdb_direct._card_language()) or {}
            except Exception:
                tmdb_rows = {}
        for row in rows:
            if iptv:
                row = dict(row, path=iptv.get(_int(row.get('episode'))) or row.get('path') or '')
            elif nas:
                # v5.10.561: the NAS section's series: an episode plays its NAS file
                from .actions import _nas_route
                row = dict(row, path=_nas_route(self, number, row.get('episode'), row.get('video_id') or ''))
            progress = self.progress.get((number, _int(row.get('episode'))))
            started = bool(progress and (self._watched(progress) or self._percent(progress) > 0))
            known = tmdb_rows.get(str(_int(row.get('episode')))) or {}
            name = row.get('title')
            if ET.generic(name) and known.get('name') and not ET.generic(known.get('name')):
                name = known['name']
            if not row.get('plot') and known.get('overview') and ET.wanted(started):
                row = dict(row, plot=known['overview'])
            label = ET.list_label(self.tr, _int(row.get('episode')), name, started=started)
            thumb = row.get('thumb') or backdrop
            if not started and thumb != backdrop:
                from .. import spoiler
                if spoiler.on():
                    thumb = spoiler.picture(thumb, backdrop)     # v5.10.657: no spoilers
            sub = []
            if row.get('aired'):
                sub.append(row['aired'])
            if row.get('runtime'):
                sub.append(self.tr('%d دقيقة') % _int(row['runtime']))
            # v5.10.595: TMDb's episode rating is a chip with the TMDB mark on
            # the picture (skin 3.28.233), no longer a star in this line
            rating = ''
            try:
                if row.get('rating') and float(row['rating']) > 0:
                    rating = '%.1f' % float(row['rating'])
            except (TypeError, ValueError):
                rating = ''
            progress = self.progress.get((number, _int(row.get('episode'))))
            watched = self._watched(progress)
            percent = 0 if watched else int(self._percent(progress)) if progress else 0
            path = row.get('path') or ''
            target = ''
            if path:
                tile = dict(hero)
                tile.update({'path': path, 'media_type': 'episode', 'season': str(number),
                             'episode': str(row.get('episode'))})
                action = R.params_of(path).get('action', '')
                target = ctx.home_route(ctx.with_ui_art(path, action, tile))
            # v5.10.224: a long press on an episode plays it or lists its
            # sources. The page is a dialog: the menu's Container.Update
            # (the add-on's lists) did nothing here, RunPlugin opens them.
            menu = []
            if target or path:
                menu.append([self.tr('▶  تشغيل الحلقة'), 'RunPlugin(%s)' % (target or path)])
            # v5.10.236: Show sources second, always the sources page (the
            # remembered source and quick play never take it over), also for
            # rows read before this version
            picker = ''
            try:
                from ..safe_helpers import _source_picker_url
                picker = _source_picker_url(
                    media_type=getattr(self, 'media_type', '') or 'series', canonical_id=getattr(self, 'canonical', ''),
                    title=row.get('title') or hero.get('title') or '', season=number, episode=row.get('episode'),
                    video_id=row.get('video_id') or '',
                    source_provider_id=getattr(self, 'source_provider_id', '') or '')
            except Exception:
                picker = ''
            if picker and 'force_picker' in picker:
                menu.append([self.tr('عرض الروابط'), 'RunPlugin(%s)' % picker])
            for entry in row.get('menu') or []:
                if isinstance(entry, (list, tuple)) and len(entry) > 1:
                    command = str(entry[1])
                    if picker and 'force_picker' in command and 'action=episode_streams' in command \
                            and 'source_mode' not in command:
                        continue        # the same page as Show sources
                    if command.startswith('Container.Update('):
                        command = 'RunPlugin(' + command[len('Container.Update('):]
                    menu.append([entry[0], command])
            items.append({
                'label': label, 'path': target or path, 'folder': False,
                'art': {'thumb': thumb, 'landscape': thumb, 'fanart': hero.get('fanart') or page.get('fanart') or ''},
                'info': {'title': label.split('  ', 1)[-1] if label.startswith('E') else label, 'mediatype': 'episode', 'plot': row.get('plot') or '',
                         'season': number, 'episode': _int(row.get('episode')),
                         'tvshowtitle': hero.get('title') or ''},
                'progress': percent if 0 < percent < 100 else 0,
                'watched': watched,
                'props': {'sub': '  •  '.join(sub), 'watched': '1' if watched else '',
                          'season': str(number), 'episode': str(row.get('episode')),
                          'dhs.ep_code': 'S%d E%d' % (number, _int(row.get('episode'))) if row.get('episode') is not None else '',
                          'dhs.click': 'run' if target else '', 'dhs.target': target,
                          # v5.10.448: an episode rated 9.2 or more (TMDb) stands out (Nuvio)
                          'dhs.top': '1' if _top_rated(row.get('rating')) else '',
                          'dhs.rating': ('%.1f' % float(row['rating'])) if _top_rated(row.get('rating')) else '',
                          'dhs.ep_rating': rating,
                          'dhs.ep_rating_src': (row.get('rating_src') or 'tmdb') if rating else ''},
                'menu': menu,
            })
        return items


def query_of(params):
    return dict((k, v) for k, v in params.items() if k not in ('action', 'season'))


@profile_scope.bound
def listing(action, params, handle):
    from . import items as I
    q = query_of(params)
    title = HeadlessTitle(q)
    primary = action == ('skin_seasons' if title.series else 'skin_cast')
    has_service = handle == I.CAPTURE_HANDLE
    if primary:
        title.publish_seed()
    title.load()
    if primary or action == 'skin_episodes' or action == 'skin_seasons':
        title.fresh_state(cache_only=has_service)
    out, content = [], 'videos'
    if action == 'skin_seasons':
        content = 'seasons'
        out = title.season_items()
        title.publish_when_up()
    elif action == 'skin_episodes':
        content = 'episodes'
        number = _int(params.get('season'), -1)
        if number < 0 and title.seasons:
            number = title.seasons[0][0]
        if number >= 0:
            out = title.episode_items(number)
            title.save()        # a season read from TMDb now is kept
        if not title.seasons:
            title.publish_when_up()
    elif action == 'skin_cast':
        content = 'actors'
        for person in title.cast:
            person_id = person.get('id') or ''
            target = RW.list_url({'action': 'people_filmography', 'person_id': person_id,
                                  'name': person.get('name') or ''}, title=person.get('name') or '') if person_id else ''
            # v5.10.595: the actor's own page over this one (person_page.py)
            page = C.url('home_person', person_id=person_id, name=person.get('name') or '') if person_id else ''
            out.append({'label': person.get('name') or '', 'label2': person.get('role') or '', 'path': target,
                        'folder': bool(target), 'art': {'thumb': sharp_face(person.get('thumb')), 'icon': 'DefaultActor.png'},
                        'props': {'dhs.click': 'run' if page else '', 'dhs.target': page}})
        if not title.series:
            title.publish_when_up()
    elif action == 'skin_related':
        content = 'movies'
        ctx = RW.Context('all')
        for tile in title.related:
            item = ctx.item(dict(tile), {'shape': 'poster'})
            props = item.get('props') or {}
            if props.get('dhs.click') == 'info':
                # another title's page: closing this one first (an info key
                # here would only close it); the page's own query finds the
                # title's data again
                q2 = props.get('dhs.q') or ''
                props['dhs.click'] = 'run'
                props['dhs.target'] = (C.BASE + '?' + urlencode([('action', 'skin_open')]) + '&' + q2 + '&'
                                       + urlencode([('page', urlencode(sorted(q.items())))]))
            item['props'] = props
            out.append(item)
    elif action == 'skin_fel':
        # v5.10.612: the FEL 7 Collection on a FEL film's page: other films of the
        # list, those sharing its genres first, then the best rated (fel.py)
        from .. import fel
        content = 'movies'
        ctx = RW.Context('all')
        mine = title._imdb()
        entries = fel.titles()
        own = next((t for t in entries if t.get('imdb') == mine), {})
        genres = set(own.get('genres') or [])
        others = [t for t in entries if t.get('imdb') and t.get('imdb') != mine]
        others.sort(key=lambda t: (-len(genres & set(t.get('genres') or [])), -(t.get('rating') or 0)))
        for entry in others[:24]:
            imdb = entry['imdb']
            tile = {'kind': 'work', 'media_type': 'movie', 'id': imdb, 'imdb_id': imdb,
                    'title': entry.get('title') or '', 'year': entry.get('year') or '',
                    'rating': entry.get('rating') or 0, 'genres': entry.get('genres') or [],
                    'poster': fel.art(imdb, 'poster'), 'fanart': fel.art(imdb, 'background'),
                    'landscape': fel.art(imdb, 'background'), 'clearlogo': fel.art(imdb, 'logo')}
            item = ctx.item(tile, {'shape': 'landscape'})
            props = item.get('props') or {}
            if props.get('dhs.click') == 'info':
                q2 = props.get('dhs.q') or ''
                props['dhs.click'] = 'run'
                props['dhs.target'] = (C.BASE + '?' + urlencode([('action', 'skin_open')]) + '&' + q2 + '&'
                                       + urlencode([('page', urlencode(sorted(q.items())))]))
            props['fel.logo'] = fel.art(imdb, 'logo')
            props['fel.art'] = fel.art(imdb, 'background')
            item['props'] = props
            out.append(item)
    elif action in ('skin_reviews', 'skin_artwork'):
        # v5.10.406: reviews (and writing one) and pictures on the page itself
        from . import title_social as SO
        out = SO.review_items(title, q) if action == 'skin_reviews' else SO.artwork_items(title, q)
    elif action in ('skin_collection', 'skin_studios'):
        # v5.10.313: the saga's card and the studios' tiles under More like this
        from . import title_extras as X
        title.ensure_extras()
        out = X.collection_items(title) if action == 'skin_collection' else X.studio_items(title)
    name = {'skin_seasons': 'seasons', 'skin_episodes': 'episodes', 'skin_cast': 'cast',
            'skin_related': 'related', 'skin_collection': 'collection', 'skin_studios': 'studios',
            'skin_reviews': 'reviews', 'skin_artwork': 'artwork'}.get(action)
    if name:
        # Keep a section loadable until its request actually finishes empty.
        key = 'dhs.tp.none.%s' % name
        if not out:
            C.set_prop(key, title.title_id)
        elif C.prop(key) == title.title_id:
            C.set_prop(key, '')
    for item in out:
        item.setdefault('props', {})['dhs.tp.owner'] = title.title_id
    from .rtl_rows import mirrored
    I.directory(handle, mirrored(out), content=content)
    if has_service and primary and title.series:
        title.queue_progress()
    return None
