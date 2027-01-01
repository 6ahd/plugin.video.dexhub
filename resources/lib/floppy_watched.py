"""Floppy hears what is marked by hand in Dex Hub, watched (v5.10.171) or not.

Playback reaches Floppy through the Dex Hub Floppy service add-on, which
scrobbles what Kodi plays. A film or an episode marked watched on the title
page never played, so Floppy never heard of it. This sends the same event
the service sends at the end of a playback: a "stop" scrobble with
completed=true (POST /api/v1/scrobble/, the token the service keeps).

An unmark is the scrobble action "unwatch"; a Floppy too old to know it
refuses it and changes nothing. Called from watch_marks, on its thread.
"""
import time
import uuid

import xbmc


def _iso(at=None):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(at or time.time()))


def _imdb(value):
    value = str(value or '').strip().lower()
    return value if value.startswith('tt') and value[2:].isdigit() else ''


def body(watched, series, ids, title='', episode_title='', season=0, episode=0, duration=0):
    """The scrobble for a mark, None without an id Floppy matches by."""
    found = {}
    if _imdb(ids.get('imdb_id')):
        found['imdb'] = _imdb(ids['imdb_id'])
    for name in ('tmdb', 'tvdb'):
        if str(ids.get(name + '_id') or '').isdigit():
            found[name] = str(ids[name + '_id'])
    if not found:
        return None
    # a new event id each time: Floppy answers a repeated one from its first result
    out = {'action': 'stop' if watched else 'unwatch', 'media_type': 'episode' if series else 'movie', 'ids': found,
           'title': (episode_title if series else title) or None, 'client_event_id': uuid.uuid4().hex}
    if watched:
        out.update({'completed': True, 'played_at': _iso()})
        if duration and float(duration) > 0:
            out['duration_seconds'] = out['position_seconds'] = int(float(duration))
    if series:
        out.update({'series_title': title or None, 'season_number': int(season), 'episode_number': int(episode)})
    return out


def send(watched, series, ids, title='', episode_title='', season=0, episode=0, duration=0):
    from . import floppy_api
    if not floppy_api.configured():
        return False
    scrobble = body(watched, series, ids, title, episode_title, season, episode, duration)
    if not scrobble:
        return False
    status, _ = floppy_api.request('POST', 'scrobble/', body=scrobble)
    what = ('S%02dE%02d' % (int(season), int(episode))) if series else 'movie'
    xbmc.log('[DexHub] Floppy: marked %s (%s %s): HTTP %s' % (
        'watched' if watched else 'not watched', what, sorted(scrobble['ids']), status), xbmc.LOGINFO)
    return 200 <= status < 300
