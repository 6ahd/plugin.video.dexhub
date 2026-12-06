# -*- coding: utf-8 -*-
"""Direct IMDb trailers for the Dex Hub Home hero.

No YouTube, no extra addon and no account: IMDb's public GraphQL endpoint
lists a title's trailers together with signed MP4/HLS playback URLs that
Kodi's own player opens directly. The request shape follows the one used by
Kodi trailer addons in production (title -> trailer video id -> playback
URLs). A single combined query is tried first; if the service rejects it the
proven two-step form is used.

Caching:
  * trailer video ids per title live on disk for a week (one small JSON),
    so a repeat visit costs one request instead of two;
  * titles without a trailer are remembered for a day;
  * signed playback URLs are kept in memory only, until shortly before the
    expiry they carry (20 minutes when they carry none, 6 hours at most),
    for every Home opened in this Kodi session.

A title is looked up once at a time (v5.10.103): the Home looks a focused
title's trailer up while it waits to start it, and a start that comes while
that lookup still runs waits for its answer instead of asking again.
"""
import json
import os
import re
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ENDPOINT = 'https://api.graphql.imdb.com/'
_HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'),
    'Referer': 'https://www.imdb.com/',
    'Origin': 'https://www.imdb.com',
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    'x-imdb-client-name': 'imdb-web-next',
}
_IMDB_RE = re.compile(r'^tt\d{5,10}$')
_VIDEO_RE = re.compile(r'^vi\d{5,12}$')
_HEIGHTS = {'DEF_2160p': 2160, 'DEF_1080p': 1080, 'DEF_720p': 720,
            'DEF_480p': 480, 'DEF_360p': 360, 'DEF_SD': 272}

_URL_TTL = 20 * 60
# v5.10.621 (issue #30): IMDb answers some networks with 403 for every title (a Mac on Kodi 21,
# Nov 2026): the trailer comes from TMDb's YouTube list then, and IMDb is not asked again for a while
_REFUSED_FOR = 6 * 3600
_CLIENT_REV = 1
_YT_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')
_PLEX_RES = {'4k': 2160, '2160': 2160, '1080': 1080, '720': 720, '576': 576, '480': 480, 'sd': 360}
_REGIONAL = re.compile(r'\((?:[^)]*\b)?(?:uk|australia|international|canada|india|in|nz|ireland)\b')
_YT_TYPES = {'Trailer': 3, 'Teaser': 2, 'Clip': 1, 'Featurette': 1}
_VIDEO_TTL = 7 * 24 * 3600
_MISS_TTL = 24 * 3600
_CANDIDATES = 3       # videos tried before a title counts as "no trailer"
_RETRY_WAIT = 0.6

_Q_COMBINED = ('query($id: ID!){title(id:$id){latestTrailer{id name{value} '
               'playbackURLs{videoDefinition videoMimeType url}}}}')
_Q_STRIP = ('query($id: ID!){title(id:$id){'
            'videoStrip(first:40,filter:{types:[TRAILER]},sort:{by:DATE,order:DESC}){'
            'edges{node{id name{value}}}} latestTrailer{id name{value}}}}')
_Q_VIDEO = ('query($id: ID!){video(id:$id){id name{value} '
            'playbackURLs{videoDefinition videoMimeType url}}}')


def clean_imdb(value):
    text = str(value or '').strip().lower()
    if text.startswith('imdb:'):
        text = text.split(':', 1)[1]
    text = text.split(':', 1)[0]
    return text if _IMDB_RE.match(text) else ''


def choose_stream(streams, max_height=720):
    """Best MP4 at or under ``max_height``; the smallest MP4 otherwise; HLS last."""
    valid = [s for s in (streams or []) if isinstance(s, dict)
             and str(s.get('url') or '').startswith('https://')]
    mp4 = [s for s in valid if str(s.get('videoMimeType') or '').upper() == 'MP4']
    under = [s for s in mp4 if 0 < _HEIGHTS.get(s.get('videoDefinition'), 0) <= max_height]
    if under:
        return max(under, key=lambda s: _HEIGHTS.get(s.get('videoDefinition'), 0))
    if mp4:
        return min(mp4, key=lambda s: _HEIGHTS.get(s.get('videoDefinition'), 9999))
    for s in valid:
        if str(s.get('videoMimeType') or '').upper() in ('M3U8', 'HLS'):
            return s
    return None


def _score_trailer(node, season=None):
    title = str(((node or {}).get('name') or {}).get('value') or '').lower()
    match = re.search(r'(?:season|series|الموسم)\s*(\d+)', title)
    number = int(match.group(1)) if match else None
    if season:
        season_score = 2 if number == int(season) else (0 if number else 1)
    else:
        season_score = 1 if number is None else 0
    return (season_score, 'official' in title, 'trailer' in title,
            'teaser' not in title, 'clip' not in title)


# One cache for every Home opened in this Kodi session (v5.10.103). The
# add-on's Python stays loaded between Home openings (reuselanguageinvoker),
# so a trailer found once plays again at once on the next visit, until its
# signed address expires. Lookups of the same title never run twice at once,
# and the disk copy is written at most every half minute while browsing (and
# when the Home closes) rather than after every lookup.
_LOCK = threading.Lock()
_MEM = {}           # title key|quality -> (monotonic expiry, stream or None)
_INFLIGHT = {}      # title key|quality -> Event of the lookup running now
_DISK = {}          # cache file -> {title key: row}
_DIRTY = set()
_SAVED_AT = {}
_SAVE_EVERY = 30.0
_URL_TTL_MAX = 6 * 3600
_EXPIRES_RE = re.compile(r'[?&]Expires=(\d{9,11})(?:&|$)')


def _url_ttl(url):
    """How long a signed playback address stays usable (10 minutes of margin)."""
    match = _EXPIRES_RE.search(str(url or ''))
    if not match:
        return _URL_TTL
    left = int(match.group(1)) - time.time() - 600
    return max(0.0, min(left, _URL_TTL_MAX))


class TrailerResolver(object):
    def __init__(self, cache_dir, quality=720, request=None, log=None):
        self._path = os.path.join(cache_dir, 'trailers.json')
        self._quality = int(quality or 720)
        self._request = request or self._post
        self._log = log or (lambda msg: None)
        self._lock = _LOCK
        self._mem = _MEM
        self._inflight = _INFLIGHT

    # ------------------------------------------------------------------ io
    def _post(self, query, variables, timeout=8.0):
        body = json.dumps({'query': query, 'variables': variables}).encode('utf-8')
        req = Request(ENDPOINT, data=body, headers=_HEADERS)
        with urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode('utf-8', 'replace'))
        if payload.get('errors') and not payload.get('data'):
            raise ValueError('imdb graphql error')
        return payload.get('data') or {}

    def _load(self):
        data = _DISK.get(self._path)
        if data is not None:
            return data
        try:
            with open(self._path, 'r', encoding='utf-8') as handle:
                data = json.load(handle) or {}
        except Exception:
            data = {}
        data = data if isinstance(data, dict) else {}
        if not data.get('_v374'):
            # v5.10.374: titles kept as "no trailer" are asked again once (a
            # throttled IMDb answer could put them there for a day)
            data = dict((k, v) for k, v in data.items() if not (isinstance(v, dict) and v.get('none')))
            data['_v374'] = {'t': 4102444800}     # a dict, kept by the trimming (newest first)
        if not isinstance(data.get('_imdb_client'), dict) or data['_imdb_client'].get('v') != _CLIENT_REV:
            # The old client header was refused for every title. Do not let
            # its persisted six-hour block or negative entries mask recovery.
            data = {k: v for k, v in data.items()
                    if k != '_imdb_refused' and not (isinstance(v, dict) and v.get('none'))}
            data['_imdb_client'] = {'v': _CLIENT_REV, 't': 4102444800}
            _DIRTY.add(self._path)
        _DISK[self._path] = data
        return data

    def _changed_locked(self):
        _DIRTY.add(self._path)
        if time.monotonic() - _SAVED_AT.get(self._path, -_SAVE_EVERY) >= _SAVE_EVERY:
            self._save_locked()

    def flush(self):
        """Write the disk copy if it changed (the app calls this when it closes)."""
        with self._lock:
            if self._path in _DIRTY:
                self._save_locked()

    def _save_locked(self):
        _SAVED_AT[self._path] = time.monotonic()
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            data = self._load()
            if len(data) > 1500:
                newest = sorted(data.items(), key=lambda kv: float((kv[1] or {}).get('t') or 0),
                                reverse=True)[:1000]
                data = dict(newest)
                _DISK[self._path] = data
            tmp = self._path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as handle:
                json.dump(data, handle, separators=(',', ':'))
            os.replace(tmp, self._path)
            _DIRTY.discard(self._path)
        except Exception:
            pass


    @staticmethod
    def _key(imdb_id, season=None):
        return '%s:%s' % (imdb_id, season or '')

    def _mem_key(self, key):
        return '%s|%s|%d' % (os.path.abspath(self._path), key, self._quality)

    def cached(self, imdb_id, season=None):
        """(known, stream): what is already known about the title, no network."""
        imdb_id = clean_imdb(imdb_id)
        if not imdb_id:
            return True, None
        key = self._key(imdb_id, season)
        with self._lock:
            hit = self._mem.get(self._mem_key(key))
            if hit and hit[0] > time.monotonic():
                return True, (dict(hit[1]) if hit[1] else None)
            row = self._load().get(key) or {}
        if row.get('none') and time.time() - float(row.get('t') or 0) < _MISS_TTL:
            return True, None
        return False, None

    def forget_url(self, url):
        """A cached address that failed to play is looked up again next time."""
        if not url:
            return
        with self._lock:
            for mkey, (_expiry, stream) in list(self._mem.items()):
                if stream and stream.get('url') == url:
                    self._mem.pop(mkey, None)

    def resolve(self, imdb_id, season=None, timeout=8.0):
        """Return {'url','mime','title','video_id'} or None. Never raises."""
        imdb_id = clean_imdb(imdb_id)
        if not imdb_id:
            return None
        key = self._key(imdb_id, season)
        mkey = self._mem_key(key)
        with self._lock:
            hit = self._mem.get(mkey)
            if hit and hit[0] > time.monotonic():
                return dict(hit[1]) if hit[1] else None
            running = self._inflight.get(mkey)
            if running is None:
                self._inflight[mkey] = threading.Event()
        if running is not None:
            # the same title is being looked up right now: share its answer
            running.wait(timeout * 2 + 1.0)
            with self._lock:
                hit = self._mem.get(mkey)
                if hit and hit[0] > time.monotonic():
                    return dict(hit[1]) if hit[1] else None
            return None
        try:
            return self._resolve(imdb_id, season, key, mkey, timeout)
        finally:
            with self._lock:
                done = self._inflight.pop(mkey, None)
            if done is not None:
                done.set()

    def _resolve(self, imdb_id, season, key, mkey, timeout):
        now = time.time()
        with self._lock:
            row = dict(self._load().get(key) or {})
        if row.get('none') and now - float(row.get('t') or 0) < _MISS_TTL:
            with self._lock:
                self._mem[mkey] = (time.monotonic() + 600, None)
            return None
        result = None
        self.last_error = ''
        # v5.10.621: Plex's trailers first, for an account linked in Dex Hub (direct MP4, the IMDb
        # way: an answer in under a second, no YouTube add-on)
        result = self._plex(imdb_id, season, row, timeout)
        if not result:
            with self._lock:
                until = float((self._load().get('_imdb_refused') or {}).get('until') or 0)
            refused = time.time() < until
            try:
                if refused:
                    raise ValueError('IMDb refused this network (403), asked again later')
                for attempt in range(2):
                    try:
                        video_id = row.get('vid') if now - float(row.get('t') or 0) < _VIDEO_TTL else ''
                        if video_id and _VIDEO_RE.match(str(video_id)):
                            result = self._from_video(video_id, row.get('name') or '', timeout)
                        if not result:
                            result = self._discover(imdb_id, season, timeout)
                        break
                    except Exception as exc:
                        # v5.10.411: one more try after a network or IMDb hiccup (a refusal is none)
                        if attempt or (isinstance(exc, HTTPError) and exc.code in (401, 403, 429)):
                            raise
                        self._log('trailer lookup for %s, trying again: %s' % (imdb_id, exc))
                        time.sleep(_RETRY_WAIT)
            except Exception as exc:
                if not refused:
                    self._log('trailer lookup failed for %s: %s' % (imdb_id, exc))
                    if isinstance(exc, HTTPError) and exc.code == 403:
                        with self._lock:
                            # kept on disk: a Kodi start does not ask IMDb again first
                            self._load()['_imdb_refused'] = {'until': time.time() + _REFUSED_FOR, 't': 4102444800}
                            self._changed_locked()
                # v5.10.598: why, for the log line of the page (a refusal is not "no trailer")
                self.last_error = 'IMDb refused this network (403)' if refused or (isinstance(exc, HTTPError) and exc.code == 403) else str(exc)[:80]
                result = self._youtube(imdb_id, season, row, timeout)
                if not result:
                    # Network trouble is not "no trailer": keep no negative entry.
                    with self._lock:
                        self._mem[mkey] = (time.monotonic() + 60, None)
                    return None
                self.last_error = ''
            if not result:
                result = self._youtube(imdb_id, season, row, timeout)
        with self._lock:
            disk = self._load()
            if result:
                fresh = {'vid': result.get('video_id') or '', 'name': result.get('title') or ''}
                if result.get('plex'):
                    fresh['plex'] = result['plex']
                old = disk.get(key) or {}
                if (old.get('vid'), old.get('name'), old.get('plex')) != (fresh['vid'], fresh['name'], fresh.get('plex')) or \
                        now - float(old.get('t') or 0) > _VIDEO_TTL / 2:
                    fresh['t'] = now
                    disk[key] = fresh
                    self._changed_locked()
                self._mem[mkey] = (time.monotonic() + _url_ttl(result.get('url')), dict(result))
            else:
                disk[key] = {'none': 1, 't': now}
                self._mem[mkey] = (time.monotonic() + 600, None)
                self._changed_locked()
        return dict(result) if result else None

    # ------------------------------------------------------------ helpers
    def _pack(self, video, fallback_name=''):
        stream = choose_stream((video or {}).get('playbackURLs') or [], self._quality)
        if not stream:
            return None
        mime = str(stream.get('videoMimeType') or '').upper()
        return {
            'url': stream.get('url'),
            'mime': 'video/mp4' if mime == 'MP4' else 'application/vnd.apple.mpegurl',
            'title': ((video or {}).get('name') or {}).get('value') or fallback_name or 'Trailer',
            'video_id': (video or {}).get('id') or '',
        }

    def _from_video(self, video_id, name, timeout):
        data = self._request(_Q_VIDEO, {'id': video_id}, timeout=timeout)
        return self._pack(data.get('video') or {}, name)

    def _discover(self, imdb_id, season, timeout):
        if not season:
            try:
                data = self._request(_Q_COMBINED, {'id': imdb_id}, timeout=timeout)
                trailer = ((data.get('title') or {}).get('latestTrailer') or {})
                packed = self._pack(trailer) if trailer.get('playbackURLs') else None
                if packed:
                    return packed
            except HTTPError as exc:
                if exc.code in (401, 403, 429):
                    raise
            except Exception:
                pass
        data = self._request(_Q_STRIP, {'id': imdb_id}, timeout=timeout)
        title = data.get('title') or {}
        if not title:
            # v5.10.374: IMDb answered without the title (throttled, a partial
            # answer): trouble, not "no trailer" (it was kept as none for a day)
            raise ValueError('imdb gave no title')
        nodes = [edge.get('node') or {} for edge in
                 ((title.get('videoStrip') or {}).get('edges') or []) if isinstance(edge, dict)]
        nodes = [n for n in nodes if _VIDEO_RE.match(str(n.get('id') or ''))]
        nodes.sort(key=lambda n: _score_trailer(n, season), reverse=True)
        latest = title.get('latestTrailer') or {}
        if _VIDEO_RE.match(str(latest.get('id') or '')) and latest.get('id') not in [n.get('id') for n in nodes]:
            nodes.append(latest)
        # v5.10.411: the next videos when the best one has no playable stream
        # (it was kept as "no trailer" for a day after the first one)
        for node in nodes[:_CANDIDATES]:
            packed = self._from_video(node['id'], (node.get('name') or {}).get('value') or '', timeout)
            if packed:
                return packed
        return None

    # ------------------------------------------------------------ Plex
    def _plex(self, imdb_id, season, row, timeout):
        """v5.10.621: the title's trailer from Plex's metadata service (its "extras"), for an
        account linked in Dex Hub, or None. The answer carries each trailer's direct MP4 address
        (Internet Video Archive, no Plex key in it), so Kodi never sees the account's key.
        Never raises."""
        if self._request != self._post:
            return None                     # a test's own IMDb answers: no network here
        try:
            from .. import plex_client as P
            token = (P.account() or {}).get('token') or ''
            if not token:
                return None
            guid = str(row.get('plex') or '')
            if not guid.startswith('plex://'):
                guid = ''
                for kind in (('series', 'movie') if season else ('movie', 'series')):
                    guid = P.plex_guid_for_ids({'imdb_id': imdb_id}, media_type=kind)
                    if guid:
                        break
            if not guid:
                return None
            key = guid.rsplit('/', 1)[-1]
            root = P._xml(P._request('%s/library/metadata/%s/extras' % (P.MATCH_BASE, key),
                                     token=token, timeout=timeout))
            best, best_score = None, None
            for order, video in enumerate(list(root)):
                if str(video.get('subtype') or '') != 'trailer':
                    continue
                medias = [m for m in video.findall('Media') if str(m.get('url') or '').startswith('https://')]
                if not medias:
                    continue

                def height(media):
                    return (_PLEX_RES.get(str(media.get('videoResolution') or '').lower())
                            or int(media.get('height') or 0))
                fitting = [m for m in medias if height(m) <= self._quality]
                media = max(fitting, key=height) if fitting else min(medias, key=height)
                title = str(video.get('title') or '')
                low = title.lower()
                score = (_score_trailer({'name': {'value': title}}, season)[0], min(height(media), self._quality),
                         not _REGIONAL.search(low), 'teaser' not in low, -order)
                if best_score is None or score > best_score:
                    best, best_score = (media, title), score
            if not best:
                self._log('trailer: Plex has no trailer for %s' % imdb_id)
                return None
            media, title = best
            self._log('trailer: Plex trailer "%s" (%s) for %s' % (title, media.get('videoResolution'), imdb_id))
            return {'url': media.get('url'), 'mime': 'video/mp4', 'title': title or 'Trailer',
                    'video_id': 'plex:%s' % key, 'plex': guid}
        except Exception as exc:
            self._log('trailer: Plex trailer of %s failed: %s' % (imdb_id, str(exc)[:120]))
            return None

    # ------------------------------------------------------------ YouTube
    def _youtube(self, imdb_id, season, row, timeout):
        """v5.10.621 (issue #30): the title's YouTube trailer from TMDb's video list, played
        through the YouTube add-on, or None. Never raises."""
        if self._request != self._post:
            return None                     # a test's own IMDb answers: no network here
        try:
            vid = str(row.get('vid') or '')
            known = vid[3:] if vid.startswith('yt:') and time.time() - float(row.get('t') or 0) < _VIDEO_TTL else ''
            videos = [(known, row.get('name') or '')] if _YT_RE.match(known) else []
            if not videos:
                videos = self._tmdb_youtube(imdb_id, season, timeout)
            if not videos:
                self._log('trailer: no YouTube trailer on TMDb for %s' % imdb_id)
                return None
            from .. import youtube_feed
            # the next videos when YouTube will not play one (age-restricted: "Please sign in")
            for key, name in videos[:_CANDIDATES]:
                stream = youtube_feed.trailer_stream(key, name)
                if stream:
                    self._log('trailer: YouTube trailer %s for %s' % (key, imdb_id))
                    return stream
                self._log('trailer: YouTube trailer %s of %s did not play (is the YouTube add-on on?)'
                          % (key, imdb_id))
            if known:
                # the one kept from last time no longer plays: TMDb's list again
                return self._youtube(imdb_id, season, {}, timeout)
            return None
        except Exception as exc:
            self._log('trailer: YouTube trailer of %s failed: %s' % (imdb_id, exc))
            return None

    @staticmethod
    def _tmdb_youtube(imdb_id, season, timeout):
        """[(YouTube key, name)] of the title's trailers on TMDb, the best first; [] when none."""
        from .. import tmdb_direct as T
        found = T._request('/find/%s' % imdb_id, {'external_source': 'imdb_id'},
                           timeout=timeout, max_attempts=1) or {}
        paths = []
        movie = (found.get('movie_results') or [{}])[0] or {}
        show = (found.get('tv_results') or [{}])[0] or {}
        if movie.get('id'):
            paths.append('/movie/%s/videos' % movie['id'])
        elif show.get('id'):
            if season:
                paths.append('/tv/%s/season/%s/videos' % (show['id'], int(season)))
            paths.append('/tv/%s/videos' % show['id'])
        for path in paths:
            data = T._request(path, {'include_video_language': 'en,null'},
                              timeout=timeout, max_attempts=1) or {}
            videos = [v for v in (data.get('results') or []) if isinstance(v, dict)
                      and v.get('site') == 'YouTube' and _YT_RE.match(str(v.get('key') or ''))
                      and v.get('type') in _YT_TYPES]
            if not videos:
                continue

            def score(v):
                return (_YT_TYPES.get(v.get('type'), 0), bool(v.get('official')),
                        (v.get('iso_639_1') or 'en') == 'en', int(v.get('size') or 0),
                        str(v.get('published_at') or ''))
            videos.sort(key=score, reverse=True)
            return [(v['key'], str(v.get('name') or '')) for v in videos]
        return []
