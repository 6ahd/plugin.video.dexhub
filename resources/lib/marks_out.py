# -*- coding: utf-8 -*-
"""A mark made by hand (watched, or not) on its way to the linked trackers.

Trakt, Simkl, MDBList and Nuvio heard of a title only when it played; choosing "watched" stayed
in Dex Hub. A mark is now one small file in the profile's 'marks' folder, written by whichever
page made it. Dex Hub's service sends it a moment later, so the page can close at once and a mark
made with no network goes when it is back. Only the last mark of a title counts. Each tracker that
took it is crossed off; one that failed is tried again, for three days at most.
"""
import json
import os
import re
import time
import uuid

import xbmc

from . import profile_scope as _scope

PROP = 'dexhub.marks.new'
AGAIN = (10, 30, 120, 600, 1800, 3600)
KEEP = 3 * 86400
SERVICES = ('trakt', 'simkl', 'mdblist', 'nuvio')


class Refused(Exception):
    """The tracker answered and will not take it (a title it does not know): not sent again."""


def _log(text, level=None):
    xbmc.log('[DexHub] marks: %s' % text, xbmc.LOGINFO if level is None else level)


def _folder():
    return _scope.path('marks')


def add(watched, series, ids, title='', season=0, episode=0, duration=0, video_id='', canonical=''):
    """Keep the mark for the service. ids: imdb_id / tmdb_id / tvdb_id (an episode's: the show's)."""
    if not ids:
        return False
    at = time.time()
    job = {'watched': bool(watched), 'series': bool(series), 'ids': dict(ids), 'title': title or '',
           'season': int(season or 0), 'episode': int(episode or 0), 'duration': float(duration or 0),
           'video_id': video_id or '', 'canonical': canonical or '', 'at': at, 'left': None, 'tries': 0, 'next': 0}
    folder = _folder()
    os.makedirs(folder, exist_ok=True)
    _save(os.path.join(folder, '%017.0f-%s.json' % (at * 1000, uuid.uuid4().hex[:8])), job)
    try:
        import xbmcgui
        xbmcgui.Window(10000).setProperty(PROP, uuid.uuid4().hex)
    except Exception:
        pass
    return True


def _save(path, job):
    with open(path + '.tmp', 'w', encoding='utf-8') as handle:
        json.dump(job, handle, ensure_ascii=False)
    os.replace(path + '.tmp', path)


def _drop(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _names(job):
    """What a title goes by: two marks that share one are the same title."""
    return set('%s:%s:%s:%s' % (k, v, job.get('season'), job.get('episode'))
               for k, v in (job.get('ids') or {}).items() if v)


def waiting():
    """[(path, job)] oldest first, a title's earlier marks dropped."""
    folder = _folder()
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith('.json'))
    except OSError:
        return []
    out, later = [], []
    for name in reversed(names):
        path = os.path.join(folder, name)
        try:
            with open(path, encoding='utf-8') as handle:
                job = json.load(handle)
            keys = _names(job)
            stale = not keys or time.time() - float(job.get('at') or 0) > KEEP
        except (OSError, ValueError, AttributeError, TypeError):
            _drop(path)
            continue
        if stale or any(series == job.get('series') and keys & seen for series, seen in later):
            _drop(path)
            continue
        later.append((job.get('series'), keys))
        out.append((path, job))
    return out[::-1]


# ------------------------------------------------------------ the trackers
def ready(service):
    """Linked, and allowed to hear what is watched."""
    from . import tracking
    try:
        if service == 'trakt':
            from . import trakt
            return tracking._trakt_ready() and trakt.scrobble_enabled()
        if service == 'simkl':
            from . import simkl
            return tracking._simkl_ready() and simkl.mark_watched_enabled()
        if service == 'mdblist':
            return tracking._mdblist_ready()
        if service == 'nuvio':
            from . import progress_push
            return progress_push.nuvio_ready()
    except Exception:
        pass
    return False


def stamp(at):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(at))


def short_ids(job):
    ids = job.get('ids') or {}
    out = {}
    if re.fullmatch(r'tt\d+', str(ids.get('imdb_id') or '')):
        out['imdb'] = ids['imdb_id']
    for name in ('tmdb', 'tvdb'):
        if str(ids.get(name + '_id') or '').isdigit():
            out[name] = int(ids[name + '_id'])
    return out


def body(job, title=True):
    """The body Trakt, Simkl and MDBList share."""
    ids = short_ids(job)
    at = {'watched_at': stamp(job['at'])} if job['watched'] else {}
    named = {'title': job['title']} if title and job.get('title') else {}
    if not job['series']:
        return {'movies': [dict(named, ids=ids, **at)]}
    return {'shows': [dict(named, ids=ids, seasons=[
        {'number': job['season'], 'episodes': [dict(number=job['episode'], **at)]}])]}


def check(answer):
    """Raises Refused when the tracker did not find the title."""
    missing = (answer or {}).get('not_found') if isinstance(answer, dict) else None
    counts = missing.values() if isinstance(missing, dict) else ()
    if any((len(v) if isinstance(v, (list, dict)) else int(v or 0)) for v in counts):
        raise Refused('not found there')


def send(service, job):
    if not short_ids(job):
        raise Refused('no id')
    if service == 'trakt':
        from . import trakt
        return trakt.mark(job)
    if service == 'simkl':
        from . import simkl
        return simkl.mark(job)
    if service == 'mdblist':
        from . import mdblist
        return mdblist.mark(job)
    from .dexhub import nuvio_stremio_sync
    return nuvio_stremio_sync.Nuvio.mark(job)


def _final(exc):
    code = int(getattr(exc, 'code', 0) or getattr(exc, 'status', 0) or 0)
    return isinstance(exc, Refused) or (400 <= code < 500 and code not in (401, 403, 408, 409, 420, 423, 425, 429))


def process(now=None):
    """Send what is due. Returns when the next one is due (None: nothing waits)."""
    now = now or time.time()
    due = None
    for path, job in waiting():
        if float(job.get('next') or 0) > now:
            due = min(due or job['next'], job['next'])
            continue
        left = [s for s in (SERVICES if job.get('left') is None else job['left']) if ready(s)]
        what = '%s%s' % ('watched' if job['watched'] else 'not watched',
                         ' S%dE%d' % (job['season'], job['episode']) if job['series'] else '')
        for service in list(left):
            try:
                send(service, job)
                left.remove(service)
                _log('%s told: %s' % (service, what))
            except Exception as exc:
                why = '%s %s' % (exc.__class__.__name__, getattr(exc, 'code', '') or '')
                if _final(exc):
                    left.remove(service)
                _log('%s %s: %s' % (service, 'refused' if _final(exc) else 'not reached', why.strip()))
        if not os.path.exists(path):
            continue
        if not left:
            _drop(path)
            continue
        job['left'] = left
        job['next'] = time.time() + AGAIN[min(job['tries'], len(AGAIN) - 1)]
        job['tries'] += 1
        _save(path, job)
        due = min(due or job['next'], job['next'])
    return due


def run(monitor):
    """The service's loop: a new mark at once, a failed one when it is due."""
    import xbmcgui
    window, seen, due, scope = xbmcgui.Window(10000), None, 0, None
    while not monitor.waitForAbort(1):
        mark, now_scope = window.getProperty(PROP), _scope.active_key()
        if mark == seen and now_scope == scope and (due is None or time.time() < due):
            continue
        seen, scope = mark, now_scope
        try:
            with _scope.bind(now_scope):
                due = process()
        except Exception as exc:
            _log('stopped: %s' % exc.__class__.__name__, xbmc.LOGWARNING)
            due = time.time() + 60
