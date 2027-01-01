# -*- coding: utf-8 -*-
"""A mark made by hand (watched, or not) told to every linked tracker.

Playback reaches both on its own; a mark never played. Every place that marks
by hand calls push(): the title page, the episodes list and Continue Watching.
Trakt, Simkl, MDBList and Nuvio are told by Dex Hub's service (marks_out); Silo
and Floppy from here. The calls run on a thread in the order the marks were made, and a mark undone
before it was sent is not sent. An add-on call that ends at once calls
settle() first, or the thread ends with it.
"""
import re
import threading
import traceback

import xbmc

_LOCK = threading.Lock()        # one mark at a time, oldest first
_GUARD = threading.Lock()
_LAST = {}                      # title -> number of its latest mark
_THREADS = []
_COUNT = [0]


def ids_of(canonical='', imdb='', tmdb='', tvdb=''):
    """The title's (an episode's: the show's) ids, from the fields and the canonical id."""
    canonical = str(canonical or '').strip().lower()
    out = {}
    m = re.match(r'tt\d+', canonical)
    if m:
        out['imdb_id'] = m.group(0)
    elif re.fullmatch(r'tt\d+', str(imdb or '').strip().lower()):
        out['imdb_id'] = str(imdb).strip().lower()
    m = re.match(r'tmdb[:_](?:(?:movie|tv|series)[:_])?(\d+)', canonical)
    if str(tmdb or '').strip().isdigit():
        out['tmdb_id'] = str(tmdb).strip()
    elif m:
        out['tmdb_id'] = m.group(1)
    m = re.match(r'tvdb[:_](\d+)', canonical)
    if str(tvdb or '').strip().isdigit():
        out['tvdb_id'] = str(tvdb).strip()
    elif m:
        out['tvdb_id'] = m.group(1)
    return out


def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def push(watched, media, canonical='', imdb='', tmdb='', tvdb='', title='', titles=(), season=0, episode=0,
         episode_title='', duration=0, video_id=''):
    """media: 'movie', or a series kind (title and ids are the show's)."""
    if str(canonical or '').startswith('iptv|'):
        return None
    series = str(media or '').lower() in ('series', 'anime', 'tv', 'show', 'episode')
    season, episode = _number(season), _number(episode)
    if series and (episode < 1 or season < 0):
        return None
    ids = ids_of(canonical, imdb, tmdb, tvdb)
    if not ids and not str(canonical or '').lower().startswith('silo:'):
        return None
    try:
        from . import marks_out
        marks_out.add(watched, series, ids, title, season, episode, duration, video_id, canonical)
        if series and not watched:
            from . import trakt
            trakt.forget_episode(ids, season, episode)
    except Exception as exc:
        xbmc.log('[DexHub] mark not kept for the trackers: %s' % exc.__class__.__name__, xbmc.LOGWARNING)
    key = (str(canonical or ids), season, episode)
    with _GUARD:
        _COUNT[0] += 1
        number = _LAST[key] = _COUNT[0]

    def run():
        with _LOCK:
            with _GUARD:
                if _LAST.get(key) != number:
                    return                      # changed again before this was sent
            try:
                from . import floppy_watched
                floppy_watched.send(watched, series, ids, title, episode_title, season, episode, duration)
            except Exception as exc:
                xbmc.log('[DexHub] Floppy mark failed: %s' % exc.__class__.__name__, xbmc.LOGINFO)
            try:
                from . import silo_watched
                silo_watched.send(watched, series, canonical, ids, [title] + [t for t in titles if t != title],
                                  season, episode)
            except Exception as exc:
                xbmc.log('[DexHub] Silo mark failed: %s %s' % (exc.__class__.__name__, getattr(exc, 'status', '') or ''),
                         xbmc.LOGINFO)
                xbmc.log(traceback.format_exc(), xbmc.LOGDEBUG)
            with _GUARD:
                if _LAST.get(key) == number:
                    _LAST.pop(key, None)

    thread = threading.Thread(target=run, name='dexhub-watch-mark', daemon=True)
    _THREADS[:] = [t for t in _THREADS if t.is_alive()] + [thread]
    thread.start()
    return thread


def later(job):
    """Run *job* out of sight, waited for by settle() like the marks."""
    def run():
        try:
            job()
        except Exception as exc:
            xbmc.log('[DexHub] after a mark: %s' % exc.__class__.__name__, xbmc.LOGWARNING)
    from . import profile_scope
    thread = threading.Thread(target=profile_scope.capture(run), name='dexhub-after-mark', daemon=True)
    _THREADS[:] = [t for t in _THREADS if t.is_alive()] + [thread]
    thread.start()
    return thread


def settle(seconds=12):
    """Wait for the marks still on their way."""
    import time
    end = time.time() + seconds
    for thread in list(_THREADS):
        thread.join(max(0, end - time.time()))
