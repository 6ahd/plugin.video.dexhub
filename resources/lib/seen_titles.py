# -*- coding: utf-8 -*-
"""v5.10.660: the titles you have seen, for the actor page's "Seen in" row and its ticks (the
user, 12 Dec 2026: "where have I seen this face" without any face engine).

From every place that keeps it, each one optional:
  * Trakt: the watched shows (trakt_snapshot.json, kept already) and films
    (trakt_movies_snapshot.json), read again only when Trakt's watched stamp changes;
  * MDBList: its watched history, when an MDBList key is set;
  * Floppy: the titles Completed, In progress, Paused or Dropped;
  * Kodi's library: films with a play count, shows with a watched episode;
  * Dex Hub's own history (the films and episodes finished here).

index() -> {(media, tmdb id): {'eps': episodes seen (series), 'src': [sources]}}, media
'movie' or 'series'. Worked out in the background, at most every ten minutes per profile, and
kept in the profile's seen_titles.json too (the actor page opens in a call of its own).
"""
import json
import threading
import time

import xbmc

TTL = 600.0
_MEMO = {}              # profile -> (at, index)
_LOCK = threading.Lock()
_BUILDING = {}          # profile -> Event
_NOTED = set()


def _log(text, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] seen titles: %s' % text, level)


def _add(out, media, tmdb, source, eps=0):
    tmdb = str(tmdb or '').strip()
    if media not in ('movie', 'series') or not tmdb.isdigit():
        return
    entry = out.setdefault((media, tmdb), {'eps': 0, 'src': []})
    if source not in entry['src']:
        entry['src'].append(source)
    if eps and eps > entry['eps']:
        entry['eps'] = eps


def _trakt(out):
    from . import trakt
    if not trakt.authorized():
        return
    shows = trakt.watched_snapshot() or {}
    for row in shows.get('shows') or []:
        ids = (row.get('show') or {}).get('ids') or {}
        try:
            eps = len(trakt._snapshot_episodes(row))
        except Exception:
            eps = 0
        _add(out, 'series', ids.get('tmdb'), 'trakt', eps)
    films = trakt.watched_movies_snapshot() or {}
    for row in films.get('movies') or []:
        _add(out, 'movie', (row.get('ids') or {}).get('tmdb'), 'trakt')


def _mdblist(out):
    from . import mdblist
    if not mdblist.api_key():
        return
    try:
        data, _more = mdblist._request('/sync/watched', {'limit': 5000}, timeout=15)
    except Exception as exc:
        if 'mdblist' not in _NOTED:
            _NOTED.add('mdblist')
            _log('MDBList watched history not read: %s' % str(exc)[:120])
        return
    found = 0
    if isinstance(data, dict):
        for key, media in (('movies', 'movie'), ('shows', 'series'), ('episodes', 'series')):
            for row in data.get(key) or []:
                if not isinstance(row, dict):
                    continue
                inner = row.get('movie') or row.get('show') or row
                ids = inner.get('ids') if isinstance(inner.get('ids'), dict) else inner
                tmdb = ids.get('tmdb') or ids.get('tmdbid') or ids.get('tmdb_id')
                if key == 'episodes' and isinstance(row.get('show'), dict):
                    show_ids = row['show'].get('ids') or {}
                    tmdb = show_ids.get('tmdb') or tmdb
                _add(out, media, tmdb, 'mdblist')
                found += 1
    if not found and 'mdblist-shape' not in _NOTED:
        _NOTED.add('mdblist-shape')
        shape = sorted(data)[:8] if isinstance(data, dict) else type(data).__name__
        _log('MDBList watched history: no titles in its answer (%s)' % (shape,))


def _floppy(out):
    from . import floppy_api
    if not floppy_api.configured():
        return
    for status in ('Completed', 'In progress', 'Paused', 'Dropped'):
        for entry in floppy_api.by_status(status, limit=500):
            parts = floppy_api.parts(entry)
            _add(out, parts.get('media'), parts.get('tmdb'), 'floppy')


def _rpc(method, params):
    raw = xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}))
    return (json.loads(raw or '{}') or {}).get('result') or {}


def _kodi(out):
    films = _rpc('VideoLibrary.GetMovies', {'properties': ['uniqueid', 'playcount'],
                                            'filter': {'field': 'playcount', 'operator': 'greaterthan', 'value': '0'}})
    for row in films.get('movies') or []:
        _add(out, 'movie', (row.get('uniqueid') or {}).get('tmdb'), 'kodi')
    shows = _rpc('VideoLibrary.GetTVShows', {'properties': ['uniqueid', 'watchedepisodes']})
    for row in shows.get('tvshows') or []:
        if int(row.get('watchedepisodes') or 0) > 0:
            _add(out, 'series', (row.get('uniqueid') or {}).get('tmdb'), 'kodi', int(row['watchedepisodes']))


def _dexhub(out):
    from .dexhub import playback_store
    episodes = {}
    for row in playback_store.list_finished_items(limit=5000):
        if (row.get('media_type') or '') == 'movie':
            _add(out, 'movie', row.get('tmdb_id'), 'dexhub')
        else:
            show = str(row.get('show_tmdb_id') or '')
            if show:
                episodes.setdefault(show, set()).add((row.get('season'), row.get('episode')))
    for show, seen in episodes.items():
        _add(out, 'series', show, 'dexhub', len(seen))


SOURCES = (('trakt', _trakt), ('mdblist', _mdblist), ('floppy', _floppy), ('kodi', _kodi), ('dexhub', _dexhub))


def _build(scope):
    """Every source at once, each in a thread of its own (Floppy's four lists took 11.5 s on
    the Mac the first time, Trakt 3.2 s: one after the other the row waited for both)."""
    from . import profile_scope
    parts, spent = {}, {}

    def run(name, read):
        started = time.time()
        found = {}
        try:
            with profile_scope.bind(scope):
                read(found)
        except Exception as exc:
            _log('%s not read: %s' % (name, exc.__class__.__name__), xbmc.LOGDEBUG)
        parts[name] = found
        spent[name] = int((time.time() - started) * 1000)
    workers = [threading.Thread(target=run, args=(name, read), name='DexHub-seen-%s' % name, daemon=True)
               for name, read in SOURCES]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(25)
    out = {}
    for name, _read in SOURCES:
        for key, entry in (parts.get(name) or {}).items():
            have = out.setdefault(key, {'eps': 0, 'src': []})
            for source in entry['src']:
                if source not in have['src']:
                    have['src'].append(source)
            have['eps'] = max(have['eps'], entry['eps'])
    _log('%d titles (%s ms)' % (len(out), ', '.join('%s %s' % (n, spent.get(n, '-')) for n, _r in SOURCES)))
    return out


def _path():
    from . import profile_scope
    return profile_scope.path('seen_titles.json')


def _read_disk():
    try:
        with open(_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        out = {}
        for media, tmdb, eps, src in data.get('items') or []:
            out[(media, str(tmdb))] = {'eps': int(eps or 0), 'src': list(src or [])}
        return float(data.get('at') or 0), out
    except Exception:
        return 0.0, None


def _write_disk(at, built):
    try:
        import os
        path = _path()
        temp = path + '.tmp'
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump({'at': at, 'items': [[m, k, v['eps'], v['src']] for (m, k), v in built.items()]},
                      handle, separators=(',', ':'))
        os.replace(temp, path)
    except Exception as exc:
        _log('not kept: %s' % exc.__class__.__name__, xbmc.LOGDEBUG)


def index(wait=True):
    """The seen titles of the profile in use; {} when nothing is known (wait=False: what is
    known now, the next build started behind)."""
    from . import profile_scope
    scope = profile_scope.key()
    now = time.time()
    with _LOCK:
        hit = _MEMO.get(scope)
        if not hit:
            at, held = _read_disk()
            if held is not None:
                hit = _MEMO[scope] = (at, held)
        if hit and now - hit[0] < TTL:
            return hit[1]
        event = _BUILDING.get(scope)
        mine = event is None
        if mine:
            event = _BUILDING[scope] = threading.Event()
    if mine:
        def work():
            try:
                built = _build(scope)
                at = time.time()
                with profile_scope.bind(scope):
                    _write_disk(at, built)
                with _LOCK:
                    _MEMO[scope] = (at, built)
            finally:
                with _LOCK:
                    _BUILDING.pop(scope, None)
                event.set()
        threading.Thread(target=work, name='DexHub-seen-titles', daemon=True).start()
    if hit or not wait:
        # an older answer at once, the new one built behind it for the next page
        return hit[1] if hit else {}
    event.wait(30)
    with _LOCK:
        hit = _MEMO.get(scope)
    return hit[1] if hit else {}


def forget():
    with _LOCK:
        _MEMO.clear()
    try:
        import os
        os.remove(_path())
    except Exception:
        pass
