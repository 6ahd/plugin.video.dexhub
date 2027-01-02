# -*- coding: utf-8 -*-
"""Usenet as a source of its own (v5.10.558).

With an NNTP provider and a Newznab indexer of the viewer's own (Settings > Sources > Usenet),
every title's source search also asks the indexers, and their releases join the same list,
tabs, filter and TRaSH ranking as every other source. A picked release plays straight from the
provider through the engine on this device (usenet_engine): no server in between.

- search: each indexer's Newznab API, by IMDb id (films) or IMDb/TVDB id with season and
  episode (series); by name when an indexer finds nothing by id. Indexers are asked together.
  A Prowlarr (v5.10.583) is one entry for all its Usenet indexers: one search through its
  own API, each release under its indexer's name; the indexers see Prowlarr's address.
- a row's address is the release's NZB link; nothing is fetched until it is picked.
- playing: resolve() hands the NZB link and the providers to the engine and gets the film's
  address on 127.0.0.1.

The providers and the indexer keys are kept in addon_data/plugin.video.dexhub/usenet.json on
this device only. Searches and downloads go from this device with the viewer's own accounts:
the indexer and the provider see this device's address, and every search uses API calls on
each indexer.
"""
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlencode

import xbmc
import xbmcgui
import xbmcvfs

PROVIDER_ID = '__usenet__'
COLOR = 'FF5AC8FA'
NAME = 'Usenet'
_FILE = 'special://profile/addon_data/plugin.video.dexhub/usenet.json'
_AGENT = 'Dex Hub (Kodi)'
_RES = re.compile(r'(?<![a-z0-9])(2160p|4k|uhd|1080p|720p|576p|480p)(?![a-z0-9])', re.I)
_CONFIG = {}
_CACHE = 'special://profile/addon_data/plugin.video.dexhub/usenet/search-cache/'
_CACHE_FOR = 1800           # an indexer's answer is used again for half an hour
_BUDGET = 25                # every indexer's search, the name fallbacks included, ends within this


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] Usenet: %s' % msg, level)


def _t(ar, en):
    try:
        from .i18n import is_english
        return en if is_english() else ar
    except Exception:
        return ar


# ------------------------------------------------------------ what the viewer set up

def config():
    """{'providers': [{host, port, ssl, user, password, connections}], 'indexers': [{name, url, key}]}"""
    if 'value' not in _CONFIG:
        try:
            with open(xbmcvfs.translatePath(_FILE), 'r', encoding='utf-8') as handle:
                data = json.load(handle)
        except Exception:
            data = {}
        _CONFIG['value'] = {'providers': list(data.get('providers') or []),
                            'indexers': list(data.get('indexers') or []),
                            'private': bool(data.get('private')),
                            'precheck': data.get('precheck')}
    return _CONFIG['value']


def precheck_count():
    """How many of the best releases are checked before they are shown (v5.10.607; 0: off)."""
    from .usenet_check import DEFAULT
    value = config().get('precheck')
    try:
        return max(0, min(30, int(DEFAULT if value is None else value)))
    except (TypeError, ValueError):
        return DEFAULT


def _save(data):
    if 'precheck' not in data and config().get('precheck') is not None:
        data = dict(data, precheck=config().get('precheck'))
    path = xbmcvfs.translatePath(_FILE)
    try:
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
    except Exception as exc:
        _log('not saved: %s' % exc, xbmc.LOGWARNING)
    _CONFIG.pop('value', None)


def is_set_up():
    data = config()
    return any(not p.get('off') for p in data['providers']) and any(not i.get('off') for i in data['indexers'])


def servers():
    """The providers as the engine takes them: nntps://user:password@host:port/connections,
    with ?priority=1 on a backup provider: the engine reads from the main ones and turns to a
    backup only for articles the main ones do not have."""
    out = []
    for p in config()['providers']:
        if p.get('off'):
            continue
        login = ''
        if p.get('user'):
            login = '%s:%s@' % (quote(str(p.get('user')), safe=''), quote(str(p.get('password') or ''), safe=''))
        # v5.10.605: sni=0 (engine 1.3.3): the server's name is left out of the TLS request, for
        # networks that cut a connection naming the provider; the certificate is still checked
        query = '&'.join(x for x in ('priority=1' if p.get('backup') else '',
                                     'sni=0' if p.get('hide_name') and p.get('ssl', True) else '') if x)
        out.append('%s://%s%s:%d/%d' % ('nntps' if p.get('ssl', True) else 'nntp', login, p.get('host'),
                                        int(p.get('port') or (563 if p.get('ssl', True) else 119)),
                                        max(1, min(100, int(p.get('connections') or 20))))
                   + ('?' + query if query else ''))
    return out


# ------------------------------------------------------------ the search

# v5.10.657: an indexer's own settings (as Nuvio's per-indexer overrides): its search and
# NZB User-Agents, its film and series categories, its time limit and how many results a
# search asks for. A blank one keeps Dex Hub's: 'Dex Hub (Kodi)', 2000 / 5000, 20 s, 100.
def _opt(indexer, key, default=''):
    value = str((indexer or {}).get(key) or '').strip()
    return value or default


def _seconds(indexer, seconds):
    try:
        own = int(float(_opt(indexer, 'timeout', '0')))
    except ValueError:
        own = 0
    return max(3, min(own, 120)) if own > 0 else seconds


def _limit(indexer):
    try:
        own = int(float(_opt(indexer, 'limit', '0')))
    except ValueError:
        own = 0
    return max(10, min(own, 500)) if own > 0 else 100


def _api(indexer, params, seconds=20):
    base = str(indexer.get('url') or '').rstrip('/')
    if not base.endswith('/api'):
        base += '/api'
    request = urllib.request.Request(base + '?' + urlencode(dict(params, apikey=indexer.get('key') or '')),
                                     headers={'User-Agent': _opt(indexer, 'agent', _AGENT)})
    with urllib.request.urlopen(request, timeout=_seconds(indexer, seconds)) as answer:
        return answer.read()


def _indexer_for(link):
    """The saved indexer a release's NZB link comes from (by its host), else {}."""
    from urllib.parse import urlsplit
    host = urlsplit(str(link or '')).hostname or ''
    try:
        for indexer in config().get('indexers') or []:
            if host and urlsplit(str(indexer.get('url') or '')).hostname == host:
                return indexer
    except Exception:
        pass
    return {}


def _cache_path(indexer, params):
    key = json.dumps([str(indexer.get('url') or ''), str(indexer.get('key') or ''), sorted(params.items())],
                     default=str)
    return os.path.join(xbmcvfs.translatePath(_CACHE), hashlib.sha1(key.encode('utf-8')).hexdigest() + '.xml')


def _empty(raw):
    """v5.10.586: an answer with nothing in it (Newznab with no <item>, Prowlarr's [])."""
    text = (raw or b'').strip()
    return not text or text == b'[]' or (text[:1] == b'<' and b'<item' not in text)


def _cached_api(indexer, params, seconds, fresh=False, fetch=None):
    """(answer, from the cache): v5.10.582, the same search within half an hour is not asked
    again. Most indexers allow about 100 API calls a day, and each title's sources asked every
    indexer up to three times, every time its sources opened. fresh (a source's Retry) asks
    the indexer and keeps its new answer.

    v5.10.586: an empty answer is not kept. A Prowlarr whose indexers were paused (an indexer's
    429) answered every search with [] for a while, and each title then stayed empty for half
    an hour after they came back (Intel PC, 18 Nov 2026). AIOStreams keeps no empty answer."""
    path = _cache_path(indexer, params)
    try:
        if not fresh and time.time() - os.path.getmtime(path) < _CACHE_FOR:
            with open(path, 'rb') as handle:
                return handle.read(), True
    except OSError:
        pass
    raw = (fetch or _api)(indexer, params, seconds)
    if not _refusal(raw) and not _empty(raw):   # a refusal or nothing is asked again next time
        try:
            folder = os.path.dirname(path)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            now = time.time()
            for name in os.listdir(folder):
                old = os.path.join(folder, name)
                if now - os.path.getmtime(old) >= _CACHE_FOR:
                    os.remove(old)
            with open(path, 'wb') as handle:
                handle.write(raw)
        except OSError:
            pass
    return raw, False


def _prowlarr(indexer, params, seconds=20):
    """Prowlarr's own API (v5.10.583): params['path'] is the call, the rest its query."""
    params = dict(params)
    path = params.pop('path')
    url = str(indexer.get('url') or '').rstrip('/') + path
    if params:
        url += '?' + urlencode(params, doseq=True)
    request = urllib.request.Request(url, headers={'User-Agent': _AGENT, 'X-Api-Key': str(indexer.get('key') or ''),
                                                   'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=seconds) as answer:
        return answer.read()


def _prowlarr_usenet(indexer, seconds, fresh=False):
    """The ids and names of the Prowlarr's Usenet indexers that are switched on."""
    raw, _cached = _cached_api(indexer, {'path': '/api/v1/indexer'}, seconds, fresh, _prowlarr)
    return [(int(row['id']), str(row.get('name') or '')) for row in json.loads(raw.decode('utf-8', 'replace'))
            if isinstance(row, dict) and row.get('protocol') == 'usenet' and row.get('enable', True) and 'id' in row]


def _prowlarr_releases(raw):
    """Prowlarr's search answer as {indexer name: [{title, link, size, age, password}]}."""
    out = {}
    try:
        rows = json.loads(raw.decode('utf-8', 'replace'))
    except ValueError:
        return out
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get('protocol') != 'usenet':
            continue
        title, link = str(row.get('title') or '').strip(), str(row.get('downloadUrl') or '').strip()
        if not title or not link.startswith('http'):
            continue
        try:
            days = int(row.get('age') or 0)
        except (TypeError, ValueError):
            days = 0
        age = ('%dd' % days if days < 365 else '%dy' % (days // 365)) if row.get('publishDate') else ''
        posted = (time.time() - days * 86400) if (row.get('publishDate') and days) else 0     # v5.10.670
        try:
            size = int(row.get('size') or 0)
        except (TypeError, ValueError):
            size = 0
        out.setdefault(str(row.get('indexer') or 'Prowlarr'), []).append(
            {'title': title, 'link': link, 'size': size, 'age': age, 'password': False, 'posted': posted})
    return out


class _Refused(Exception):
    pass


def _norm_release(text):
    text = re.sub(r'[^a-z0-9]+', ' ', str(text or '').lower()).strip()
    return re.sub(r'^the ', '', text)


def _film_check(provider):
    """v5.10.586: a name search's release is kept when it is the film: its name, then its year
    ("The.Batman.2022.2160p…"). Without it a name search brought other films and extras
    ("Batman.and.Superman…2022", "The.Odyssey.Special.Features.2026", althub, 18 Nov 2026)."""
    year = str(provider.get('_year') or '')[:4]
    names = [_norm_release(n) for n in (provider.get('_titles') or []) + [provider.get('_title') or '']]
    names = [n for n in dict.fromkeys(names) if n]
    if not year.isdigit() or not names:
        return None
    pattern = re.compile(r'^(?:%s) %s\b' % ('|'.join(re.escape(n) for n in names), year))
    return lambda title: bool(pattern.match(_norm_release(title)))


def _recent(provider):
    """A film of this year or the last: its new releases are often not tied to its IMDb id yet
    (The Odyssey on althub: 78 by id, 14 more by name, 18 Nov 2026)."""
    try:
        return int(str(provider.get('_year') or '')[:4]) >= time.localtime().tm_year - 1
    except ValueError:
        return False


def _merge(into, found, keep=None, by_name=False):
    added = 0
    for indexer_name, rows in found.items():
        have = into.setdefault(indexer_name, [])
        seen = set((r['title'], r['size']) for r in have)
        for row in rows:
            if keep is not None and not keep(row['title']):
                continue
            key = (row['title'], row['size'])
            if key not in seen:
                seen.add(key)
                if by_name:
                    row['by_name'] = True           # v5.10.670: an episode found by name is checked (usenet_names)
                have.append(row)
                added += 1
    return added


def _run_plan(name, plan, ask, parse, deadline):
    """v5.10.586: an indexer's (or a Prowlarr's) searches in turn. plan: [(params, keep, always)];
    a step that is not 'always' runs only when nothing was found yet. An answer of 100 releases
    for an indexer (the most one page holds) is followed by its second page: The Batman has 136
    on althub, and 36 were left out. Returns {indexer name: releases}; None when it refused or
    did not answer before anything was found."""
    got = {}
    started = time.time()
    for params, keep, always in plan:
        if not always and any(got.values()):
            continue
        kind = params.get('t') or params.get('type') or 'search'
        left = deadline - time.time()
        if left < 2:
            _log('%s: out of time before its %s search' % (name, kind), xbmc.LOGWARNING)
            break
        try:
            raw, cached = ask(params, min(20, left))
        except _Refused as exc:
            _log('%s refused the search: %s' % (name, exc), xbmc.LOGWARNING)
            _tell_once(name, str(exc))
            return got if any(got.values()) else None
        except Exception as exc:
            _log('%s did not answer: %s' % (name, exc), xbmc.LOGWARNING)
            return got if any(got.values()) else None
        found = parse(raw)
        named = kind == 'search'
        added = _merge(got, found, keep, named)
        pages = ''
        if any(len(rows) >= 100 for rows in found.values()) and deadline - time.time() > 2:
            try:
                more, _more_cached = ask(dict(params, offset=100), min(20, deadline - time.time()))
                extra = _merge(got, parse(more), keep, named)
                added += extra
                pages = ', +%d on page 2' % extra
            except Exception as exc:
                pages = ', page 2: %s' % exc
        query = params.get('q') or params.get('query') or ''
        what = '%s%s' % (kind, (' "%s"' % query) if kind == 'search' and query else '')
        if found:
            _log('%s: %d releases%s (%s%s%s), %.1fs' % (
                name, added, ' from %d indexers' % len(found) if len(found) > 1 else '', what,
                ', kept' if cached else '', pages, time.time() - started))
        else:
            _log('%s: nothing for its %s search, %.1fs' % (name, what, time.time() - started))
    return got


def _search_prowlarr(indexer, provider, out, deadline):
    """All the Prowlarr's Usenet indexers in one search: by id, then by name (both for a recent
    film, v5.10.586)."""
    ids = provider.get('_ids') or {}
    imdb = re.sub(r'\D', '', str(ids.get('imdb_id') or ''))
    season, episode = provider.get('_season'), provider.get('_episode')
    title = str(provider.get('_title') or '')
    fresh = bool(provider.get('_force_stream_refresh'))
    name = str(indexer.get('name') or 'Prowlarr')
    started = time.time()
    try:
        usenet = _prowlarr_usenet(indexer, min(10, max(2, deadline - time.time())), fresh)
    except Exception as exc:
        _log('%s did not answer: %s' % (name, exc), xbmc.LOGWARNING)
        _tell_once(name, str(exc)[:120])
        return
    if not usenet:
        _log('%s has no Usenet indexer switched on' % name, xbmc.LOGWARNING)
        return
    plan = []
    if season is not None:
        tokens = '{Season:%d}{Episode:%d}' % (int(season), int(episode))
        if imdb:
            plan.append(({'type': 'tvsearch', 'query': '{ImdbId:tt%s}%s' % (imdb, tokens), 'categories': 5000}, None, True))
        if ids.get('tvdb_id'):
            plan.append(({'type': 'tvsearch', 'query': '{TvdbId:%s}%s' % (ids.get('tvdb_id'), tokens),
                          'categories': 5000}, None, False))
        if title:
            plan.append(({'type': 'search', 'query': '%s S%02dE%02d' % (title, int(season), int(episode)),
                          'categories': 5000}, None, False))
    else:
        if imdb:
            plan.append(({'type': 'movie', 'query': '{ImdbId:tt%s}' % imdb, 'categories': 2000}, None, True))
        if title:
            plan.append(({'type': 'search', 'query': ('%s %s' % (title, provider.get('_year') or '')).strip(),
                          'categories': 2000}, _film_check(provider), _recent(provider)))

    def ask(params, seconds):
        try:
            return _cached_api(indexer, dict(params, path='/api/v1/search', limit=100,
                                             indexerIds=[n for n, _x in usenet]), seconds, fresh, _prowlarr)
        except urllib.error.HTTPError as exc:
            raise _Refused('HTTP %s' % exc.code)

    got = _run_plan(name, plan, ask, _prowlarr_releases, deadline)
    if got and any(got.values()):
        out.extend((k, v) for k, v in got.items() if v)
        return
    if got is not None:
        _log('%s: nothing found, %.1fs' % (name, time.time() - started))
        _prowlarr_paused(indexer, usenet, name)


def _prowlarr_paused(indexer, usenet, name):
    """v5.10.586: Prowlarr answers [] when it has paused its indexers (after a failure or an
    indexer's 429), and says nothing more: Dex Hub asks which ones, and until when."""
    try:
        raw = _prowlarr(indexer, {'path': '/api/v1/indexerstatus'}, 5)
        rows = json.loads(raw.decode('utf-8', 'replace'))
    except Exception:
        return
    names = dict(usenet)
    paused = []
    for row in rows if isinstance(rows, list) else []:
        until = str((row or {}).get('disabledTill') or '')
        if row.get('indexerId') in names and until:
            try:
                from datetime import datetime
                stamp = datetime.fromisoformat(until.replace('Z', '+00:00')).timestamp()
            except Exception:
                continue
            if stamp > time.time():
                paused.append('%s %s' % (names[row['indexerId']], time.strftime('%H:%M', time.localtime(stamp))))
    if paused:
        why = _t('موقّفة مؤقتاً لين: %s', 'paused until: %s') % ', '.join(paused[:6])
        _log('%s: its Usenet indexers are paused: %s' % (name, ', '.join(paused)), xbmc.LOGWARNING)
        _tell_once(name, why)


def _refusal(raw):
    """The indexer's own words when it refused (Newznab <error description=...>), else ''."""
    try:
        root = ET.fromstring(raw)
    except Exception:
        return ''
    if root.tag == 'error':
        return str(root.get('description') or root.get('code') or 'error')
    return ''


def _tell_once(name, why):
    """An indexer that refuses says why, once per Kodi session (a daily limit, an IP limit, a key)."""
    try:
        home = xbmcgui.Window(10000)
        mark = 'dexhub.usenet.refused.%s' % re.sub(r'\W', '', name.lower())
        if home.getProperty(mark):
            return
        home.setProperty(mark, '1')
        xbmcgui.Dialog().notification('Usenet: %s' % name, why[:120], xbmcgui.NOTIFICATION_WARNING, 6000)
    except Exception:
        pass


def _releases(raw):
    """A Newznab answer as [{title, link, size, age, password}]."""
    out = []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return out
    for item in root.iter('item'):
        title = (item.findtext('title') or '').strip()
        enclosure = item.find('enclosure')
        link = (enclosure.get('url') if enclosure is not None else '') or (item.findtext('link') or '')
        attrs = {}
        for child in item:
            if child.tag.endswith('attr') and child.get('name'):
                attrs[child.get('name')] = child.get('value') or ''
        try:
            size = int((enclosure.get('length') if enclosure is not None else 0) or attrs.get('size') or 0)
        except (TypeError, ValueError):
            size = 0
        if not title or not link.startswith('http'):
            continue
        age, posted = '', 0
        stamp = attrs.get('usenetdate') or item.findtext('pubDate') or ''
        try:
            from email.utils import parsedate_to_datetime
            posted = parsedate_to_datetime(stamp).timestamp()          # v5.10.670 (usenet_names)
            days = int((time.time() - posted) / 86400)
            age = '%dd' % days if days < 365 else '%dy' % (days // 365)
        except Exception:
            pass
        out.append({'title': title, 'link': link.strip(), 'size': size, 'age': age, 'posted': posted,
                    'password': attrs.get('password') not in (None, '', '0')})
    return out


def _quality(title):
    found = _RES.search(re.sub(r'[._]', ' ', title or ''))
    if not found:
        return 'SD'
    text = found.group(1).upper()
    return '2160p' if text in ('4K', 'UHD', '2160P') else text.lower()


_RES_RANK = {'2160p': 4, '1080p': 3, '720p': 2}


def _size_label(size):
    return '%.2f GB' % (size / 1073741824.0) if size >= 1073741824 else '%d MB' % (size // 1048576) if size else ''


def _search_one(indexer, provider, out, deadline):
    if indexer.get('kind') == 'prowlarr':
        return _search_prowlarr(indexer, provider, out, deadline)
    ids = provider.get('_ids') or {}
    imdb = re.sub(r'\D', '', str(ids.get('imdb_id') or ''))
    season, episode = provider.get('_season'), provider.get('_episode')
    title = str(provider.get('_title') or '')
    tv_cat, movie_cat = _opt(indexer, 'tv_cat'), _opt(indexer, 'movie_cat')
    own_tv = {'cat': tv_cat} if tv_cat else {}           # an id search narrowed only when asked to
    own_movie = {'cat': movie_cat} if movie_cat else {}
    plan = []
    if season is not None:
        if ids.get('tvdb_id'):
            plan.append((dict({'t': 'tvsearch', 'tvdbid': str(ids.get('tvdb_id')), 'season': season, 'ep': episode}, **own_tv),
                         None, True))
        if imdb:
            plan.append((dict({'t': 'tvsearch', 'imdbid': imdb, 'season': season, 'ep': episode}, **own_tv), None, not plan))
        if title:
            plan.append(({'t': 'search', 'cat': tv_cat or '5000', 'q': '%s S%02dE%02d' % (title, int(season), int(episode))},
                         None, False))
    else:
        if imdb:
            plan.append((dict({'t': 'movie', 'imdbid': imdb}, **own_movie), None, True))
        if title:
            plan.append(({'t': 'search', 'cat': movie_cat or '2000', 'q': ('%s %s' % (title, provider.get('_year') or '')).strip()},
                         _film_check(provider), _recent(provider) or not plan))
    name = str(indexer.get('name') or indexer.get('url') or 'indexer')
    started = time.time()
    fresh = bool(provider.get('_force_stream_refresh'))

    def ask(params, seconds):
        try:
            raw, cached = _cached_api(indexer, dict(params, limit=_limit(indexer)), seconds, fresh=fresh)
        except urllib.error.HTTPError as exc:
            try:
                why = _refusal(exc.read()) or 'HTTP %s' % exc.code
            except Exception:
                why = 'HTTP %s' % exc.code
            raise _Refused(why)
        why = _refusal(raw)               # some indexers refuse with a 200 and an <error>
        if why:
            raise _Refused(why)
        return raw, cached

    got = _run_plan(name, plan, ask, lambda raw: {name: _releases(raw)} if _releases(raw) else {}, deadline)
    if got and got.get(name):
        out.append((name, got[name]))
    elif got is not None:
        _log('%s: nothing found, %.1fs' % (name, time.time() - started))


def targets(meta, canonical_id, media_type, ids=None, season=None, episode=None):
    """One search target when a provider, an indexer and the engine are all here."""
    if not is_set_up():
        return []
    try:
        from . import usenet_engine
        if not usenet_engine.available():
            return []
        from .source_addons import skipped
        if PROVIDER_ID in skipped():
            return []
    except Exception:
        return []
    from .search.native_titles import candidates
    meta = meta or {}
    # v5.10.587: the year from any of a film's date fields (a Stremio meta has "released")
    year = ''
    for key in ('year', 'releaseInfo', 'release_date', 'released', 'first_air_date', 'premiered', 'aired'):
        found_year = re.search(r'\b(19|20)\d\d\b', str(meta.get(key) or ''))
        if found_year:
            year = found_year.group(0)
            break
    episodic = season not in (None, '', 0, '0') and episode not in (None, '', 0, '0')
    names = [n for n in candidates(meta, media_type) if re.search(r'[A-Za-z0-9]', str(n))]
    return [({'id': PROVIDER_ID, 'name': NAME, '_title': (names[0] if names else meta.get('name') or meta.get('title') or ''),
              '_titles': names, '_year': year, '_ids': dict(ids or {}), '_media_type': media_type,
              '_enrich_titles': True, '_season': int(season) if episodic else None,
              '_episode': int(episode) if episodic else None}, str(canonical_id))]


def _series_facts(provider, box):
    """v5.10.670: what tells a series from another of its name (usenet_names.check): its first year,
    the searched season's, its country, the day the episode aired, and whether an older series of
    the name is far better known. From TMDb, kept answers mostly; whatever is not known in time
    simply is not judged by."""
    # names in Latin letters only: an Arabic title leaves nothing but its digits to compare by
    facts = {'names': [n for n in dict.fromkeys((provider.get('_titles') or []) + [provider.get('_title') or ''])
                       if n and re.search(r'[A-Za-z]{2}', str(n))],
             'season': provider.get('_season'), 'episode': provider.get('_episode'),
             'first_year': str(provider.get('_year') or '')[:4]}
    box['facts'] = facts
    try:
        from . import tmdb_direct, usenet_names
        ids = provider.get('_ids') or {}
        tmdb, imdb = str(ids.get('tmdb_id') or ''), str(ids.get('imdb_id') or '').split(':')[0]
        meta = tmdb_direct.meta_for(tmdb_id=tmdb, imdb_id=imdb, media_type='series', timeout=5, max_attempts=1) or {}
        if str(meta.get('year') or '')[:4].isdigit():
            facts['first_year'] = str(meta['year'])[:4]
        facts['origin'] = meta.get('country') or ''
        air = tmdb_direct.season_air_dates(meta.get('tmdb_id') or tmdb, imdb, provider.get('_season'))
        day = air.get(str(provider.get('_episode'))) or ''
        if air.get('season') or day:
            facts['season_year'] = (air.get('season') or day)[:4]
        import calendar
        stamp = lambda text: calendar.timegm(time.strptime(text, '%Y-%m-%d'))
        if day:
            facts['aired'] = stamp(day)
        facts['episode_name'] = air.get('name:%s' % provider.get('_episode')) or ''
        own_name = meta.get('name') or provider.get('_title') or ''
        namesakes = tmdb_direct.tv_namesakes(own_name, meta.get('tmdb_id') or tmdb)
        facts['older_dominant'] = usenet_names.older_dominant(
            facts.get('first_year'), meta.get('vote_count'), [(y, v) for y, v, _i in namesakes])
        # the two best known other series of the name: their own episode of this number
        own_votes = float(meta.get('vote_count') or 0)
        others = []
        for _year, votes, other_id in namesakes[:2]:
            theirs = tmdb_direct.season_air_dates(other_id, '', provider.get('_season'))
            their_day = theirs.get(str(provider.get('_episode'))) or ''
            if their_day or theirs.get('name:%s' % provider.get('_episode')):
                others.append({'episode_name': theirs.get('name:%s' % provider.get('_episode')) or '',
                               'aired': stamp(their_day) if their_day else 0,
                               'votes_share': (votes / own_votes) if own_votes > 0 else 99.0})
        facts['others'] = others
    except Exception as exc:
        _log('series facts: %s' % exc, xbmc.LOGWARNING)


def _series_only(found, provider, facts_thread, box, deadline):
    """v5.10.670: the releases that are the series asked for (usenet_names.py)."""
    try:
        from . import usenet_names
        facts_thread.join(max(0.0, min(3.0, deadline + 1 - time.time())))
        facts = dict(box.get('facts') or {})
        total, kept_total, why, examples = 0, 0, {}, {}
        out = []
        for name, releases in list(found):
            kept, gone = usenet_names.check(releases, facts, examples)
            total += len(releases)
            kept_total += len(kept)
            for reason, count in gone.items():
                why[reason] = why.get(reason, 0) + count
            if kept:
                out.append((name, kept))
        if total != kept_total:
            _log('series check: %d of %d releases are %r S%sE%s (%s)%s' % (
                kept_total, total, provider.get('_title') or '', provider.get('_season'), provider.get('_episode'),
                ', '.join('%d %s [%s]' % (c, r, examples.get(r, '')) for r, c in sorted(why.items(), key=lambda x: -x[1])),
                '' if facts_thread.is_alive() is False else '; TMDb had not answered'))
        return out
    except Exception as exc:
        _log('series check failed, nothing left out: %s' % exc, xbmc.LOGWARNING)
        return found


def payload(provider):
    found, workers = [], []
    deadline = time.time() + _BUDGET
    facts_box, facts_thread = {}, None
    if provider.get('_season') is not None:
        facts_thread = threading.Thread(target=_series_facts, args=(provider, facts_box), name='DexHubUsenetFacts')
        facts_thread.daemon = True
        facts_thread.start()
    # v5.10.587: the meta a source scan starts with has no date in it, so a recent film was never
    # searched by name: its year from TMDb (one cached call)
    if not provider.get('_year') and provider.get('_season') is None:
        try:
            from . import tmdb_direct
            provider['_year'] = tmdb_direct.year_for_imdb((provider.get('_ids') or {}).get('imdb_id'), 'movie')
        except Exception:
            pass
    _log('searching for %r, year %s%s' % (provider.get('_title') or '', provider.get('_year') or '-',
                                         (' (%s)' % (provider.get('_ids') or {}).get('imdb_id')) if provider.get('_season') is not None else ''))
    for indexer in config()['indexers']:
        if indexer.get('off'):
            continue
        worker = threading.Thread(target=_search_one, args=(indexer, provider, found, deadline),
                                  name='DexHubUsenetIndexer')
        workers.append(worker)
        worker.start()
    for worker in workers:
        worker.join(max(0.0, deadline - time.time()) + 1)
    if facts_thread is not None and found:
        found = _series_only(found, provider, facts_thread, facts_box, deadline)
    streams, seen = [], set()
    protected = _t('بكلمة سر', 'password')
    # v5.10.584: the releases of every indexer together, best first: resolution, then size. They
    # came indexer by indexer (all of NZBgeek's, then all of althub's...), and with a Prowlarr
    # of eight indexers the list read as sorted by indexer, not by quality (CoreELEC box, 18 Nov
    # 2026). The sources list keeps an add-on's own order, so the order is set here.
    ranked = sorted(((name, release) for name, releases in list(found) for release in releases),
                    key=lambda pair: (_RES_RANK.get(_quality(pair[1]['title']), 1), pair[1]['size'] or 0),
                    reverse=True)
    # v5.10.607: the best releases checked before they are shown (usenet_check): the complete ones
    # first with a check mark, the incomplete ones (a part no provider has) left out
    verdicts, hidden = {}, 0
    try:
        from . import usenet_check
        count = precheck_count()
        if count:
            verdicts = usenet_check.check([r for _n, r in ranked], min(9.0, max(3.0, deadline - time.time())), count)
            # releases checked before (by this device) keep their verdict, checked now or not
            for k, v in usenet_check.known([r for _n, r in ranked]).items():
                verdicts.setdefault(k, v)
            ranked = sorted(ranked, key=lambda pair: 0 if verdicts.get(usenet_check.key(pair[1])) == 'ok' else 1)
    except Exception as exc:
        _log('the check before showing failed: %s' % exc, xbmc.LOGWARNING)
    for name, release in ranked:                # an indexer still answering adds to found no more here
        # v5.10.582: a release marked as passworded stays. Its password is often in the NZB,
        # which the engine reads (1.3.0 opens COMPLETE.BLURAY discs that way); left out,
        # those discs never showed. One that does not open says so when it is picked.
        key = (release['title'].lower(), release['size'] // 10485760)
        if key in seen:
            continue
        seen.add(key)
        verdict = verdicts.get(usenet_check.key(release)) if verdicts else ''
        if verdict == 'dead':
            hidden += 1
            continue
        mark = u' \u2705' if verdict == 'ok' else ''
        facts = u' \u00b7 '.join(x for x in ((_t('سليمة', 'complete') if verdict == 'ok' else ''),
                                             _size_label(release['size']), release['age'], name,
                                             protected if release['password'] else '') if x)
        stream = {'name': '[COLOR %s]%s[/COLOR] %s\n%s%s' % (COLOR, NAME, name, _quality(release['title']), mark),
                  'title': '%s\n%s' % (release['title'], facts),
                  'url': release['link'],
                  'behaviorHints': {'bingeGroup': 'dexhub-usenet', 'filename': release['title'],
                                    'usenetHealth': verdict or 'unknown'}}
        if release['size']:
            stream['behaviorHints']['videoSize'] = release['size']
        streams.append(stream)
    if hidden:
        _log('%d incomplete release(s) left out of the list' % hidden)
    if streams:
        try:
            from . import usenet_engine
            usenet_engine.warm()                # ready by the time one is picked (v5.10.583)
        except Exception:
            pass
    return {'streams': streams}


# ------------------------------------------------------------ playing

def is_row(ctx):
    return str((ctx or {}).get('source_provider_id') or '') == PROVIDER_ID


def resolve(ctx):
    """The film's address on this device for a picked release ('' when it did not open; what
    went wrong is said in a notification and in the log)."""
    from . import usenet_engine
    link = str((ctx or {}).get('stream_url') or '').split('|', 1)[0]
    if re.match(r'^http://127\.0\.0\.1:\d+/stream/', link):
        return link                             # the engine's own address already
    if not link.startswith('http'):
        return ''
    season, episode = (ctx or {}).get('season'), (ctx or {}).get('episode')
    try:
        season = int(season) if season not in (None, '') else None
        episode = int(episode) if episode not in (None, '') else None
    except (TypeError, ValueError):
        season = episode = None
    asked = time.time()
    try:
        # v5.10.657: the indexer's own User-Agent for its NZB, when it has one
        agent = _opt(_indexer_for(link), 'nzb_agent')
        opened = usenet_engine.open_release(link, servers(), season, episode, private=config().get('private'),
                                            headers={'User-Agent': agent} if agent else None)
    except Exception as exc:
        kind = getattr(exc, 'kind', '') or ''
        _log('the release did not open (%s): %s' % (kind or '-', exc), xbmc.LOGWARNING)
        # v5.10.605: which release and which indexer (the log said neither: three Ripper Street
        # releases failed on the CoreELEC box, 23 Nov 2026, and nothing told them apart)
        _log('  release: %s  indexer: %s' % (str((ctx or {}).get('filename') or (ctx or {}).get('title') or '?')[:90],
                                             _indexer_of(link)), xbmc.LOGWARNING)
        reason = {'provider': _t('المزود رفض الدخول أو خلصت الحصة', 'The provider refused the sign-in or its quota is used up'),
                  'engine': _t('محرك Usenet مو مركّب على هذا الجهاز', 'The Usenet engine is not on this device'),
                  'timeout': _t('محرك Usenet ما رد في الوقت', 'The Usenet engine did not answer in time'),
                  }.get(kind) or _t('هذي النسخة ما انفتحت (ناقصة أو محمية)', 'This release did not open (incomplete or protected)')
        if kind not in ('provider', 'engine', 'missing-article', 'invalid-article', 'hole-limit', 'blank-content'):
            # v5.10.587: the engine's own words, in the log and as a plain reason (not one release
            # opened on the Intel PC and nothing said why)
            said = usenet_engine.engine_said(asked)
            if said:
                _log('the engine said: %s' % said, xbmc.LOGWARNING)
            reason = _plain_reason('%s %s' % (exc, said)) or reason
        try:
            xbmcgui.Dialog().notification('Usenet', reason, xbmcgui.NOTIFICATION_WARNING, 6000)
        except Exception:
            pass
        return ''
    # v5.10.572: a whole Blu-ray release plays in its menus (or its main title when its menu is Java)
    return usenet_engine.disc_menu(opened['url']) or opened['url']


def open_for_download(info):
    """v5.10.661: a picked release opened for the Downloads page: (engine address, file name).
    Raises the engine's UsenetError."""
    from . import usenet_engine
    link = str((info or {}).get('nzb') or '')
    season, episode = info.get('season'), info.get('episode')
    try:
        season = int(season) if season not in (None, '') else None
        episode = int(episode) if episode not in (None, '') else None
    except (TypeError, ValueError):
        season = episode = None
    agent = _opt(_indexer_for(link), 'nzb_agent')
    opened = usenet_engine.open_release(link, servers(), season, episode, private=config().get('private'),
                                        headers={'User-Agent': agent} if agent else None, download=True)
    return opened['url'], opened.get('filename') or ''


_TEST_HINT = ('الإعدادات ← Usenet ← المزود ← فحص الاتصال', 'Settings › Usenet › provider › Test the sign-in')


def _indexer_of(link):
    """The indexer a release's link belongs to: a Prowlarr link names its indexer by id
    (<prowlarr>/<id>/download), read back from the indexer list Dex Hub keeps; else the host."""
    from urllib.parse import urlsplit
    parts = urlsplit(str(link or ''))
    m = re.search(r'/(\d+)/download', parts.path or '')
    if m:
        try:
            for indexer in config()['indexers']:
                if indexer.get('kind') != 'prowlarr':
                    continue
                if urlsplit(str(indexer.get('url') or '')).hostname != parts.hostname:
                    continue
                for ident, name in _prowlarr_usenet(indexer, 5) or []:
                    if str(ident) == m.group(1):
                        return '%s (Prowlarr)' % name
        except Exception:
            pass
        return 'Prowlarr #%s' % m.group(1)
    return parts.hostname or '?'


def _plain_reason(text):
    """What went wrong, in words a viewer can act on, from the engine's answer and its log line
    ('' when it names nothing known)."""
    low = str(text or '').lower()
    hint = _t(*_TEST_HINT)
    if any(k in low for k in ('too many connections', ' 481', ' 502 ', 'connection limit', 'max connections')):
        return _t('اتصالات المزود مكتملة، يمكن جهاز ثاني يستخدم الحساب', 'The provider\'s connections are all in use, maybe by another device')
    if any(k in low for k in ('authentication', ' 452', 'sign-in', 'password rejected', 'authinfo')):
        return _t('المزود رفض الدخول، تأكد من الاسم وكلمة السر', 'The provider refused the sign-in: check the user name and password')
    if any(k in low for k in ('providers exhausted', 'awaiting dispatch', 'dial tcp', 'tls', 'certificate',
                              'connection refused', 'no route', 'i/o timeout', 'nntp')):
        return _t('ما قدر يوصل لمزود Usenet من هذا الجهاز (%s)' % hint,
                  'Could not reach the Usenet provider from this device (%s)' % hint)
    if 'local usenet addresses' in low:
        return _t('رابط المفهرس على الشبكة المحلية: فعّل «السيرفرات الذاتية» في إعدادات Usenet',
                  'The indexer\'s link is on the local network: turn on self-hosted servers in Usenet settings')
    if 'http 429' in low:
        return _t('المفهرس وصل حد التحميل، جرّب بعدين', 'The indexer\'s download limit is reached, try later')
    if 'nzb download returned http 403' in low:
        # v5.10.605: Prowlarr with "Redirect" on sends the device to the indexer itself, and an
        # indexer that refuses this address answers 403 (altHUB did, for a home in Saudi Arabia,
        # while Prowlarr's own server reached it)
        return _t('المفهرس رفض يعطي الملف لهذا الجهاز (403). لو هو داخل Prowlarr: طفّ Redirect له، ويحمّله Prowlarr بنفسه',
                  'The indexer refused this device (403). In Prowlarr, turn its Redirect off so Prowlarr fetches it')
    if 'could not download nzb' in low or 'nzb download returned' in low:
        return _t('المفهرس ما عطى ملف النسخة (NZB)', 'The indexer did not give the release\'s NZB file')
    if 'did not answer in time' in low:
        return _t('محرك Usenet ما رد في الوقت', 'The Usenet engine did not answer in time')
    if 'session busy' in low:
        return _t('نسخة ثانية لسا تنفتح، جرّب بعد شوي', 'Another release is still opening, try again shortly')
    return ''


# ------------------------------------------------------------ setting up

def _ask(heading, default='', hidden=False):
    return xbmcgui.Dialog().input(heading, default, type=xbmcgui.INPUT_ALPHANUM,
                                  option=xbmcgui.ALPHANUM_HIDE_INPUT if hidden else 0)


def _number(heading, default):
    text = xbmcgui.Dialog().input(heading, str(default), type=xbmcgui.INPUT_NUMERIC)
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def _tls():
    """v5.10.582: the test trusts what the engine trusts, Kodi's own roots (a CoreELEC box may
    have none of its own, so a right sign-in was reported as failed)."""
    import ssl as _ssl
    context = _ssl.create_default_context()
    try:
        context.load_verify_locations(xbmcvfs.translatePath('special://xbmc/system/certs/cacert.pem'))
    except Exception:
        pass
    return context


def _test_provider(p, seconds=12):
    """'' when the provider lets this sign-in in, else what it said."""
    import socket
    secure = p.get('ssl', True)
    try:
        raw = socket.create_connection((p.get('host'), int(p.get('port') or (563 if secure else 119))), seconds)
        if secure and p.get('hide_name'):
            sock = _hidden_name(raw, p.get('host'))
        else:
            sock = _tls().wrap_socket(raw, server_hostname=p.get('host')) if secure else raw
        sock.settimeout(seconds)
        reader = sock.makefile('rb')

        def line():
            return reader.readline().decode('utf-8', 'replace').strip()

        greeting = line()
        if not greeting.startswith(('200', '201')):
            return greeting[:120] or 'no greeting'
        if p.get('user'):
            sock.sendall(('AUTHINFO USER %s\r\n' % p.get('user')).encode('utf-8'))
            answer = line()
            if answer.startswith('381'):
                sock.sendall(('AUTHINFO PASS %s\r\n' % (p.get('password') or '')).encode('utf-8'))
                answer = line()
            if not answer.startswith('281'):
                return answer[:120] or 'sign-in refused'
        try:
            sock.sendall(b'QUIT\r\n')
            sock.close()
        except Exception:
            pass
        return ''
    except Exception as exc:
        return str(exc)[:120]


def _hidden_name(raw, host):
    """v5.10.605: TLS without the server's name in the request (as the engine's sni=0); the
    certificate's chain is checked by ssl, its names here against the host."""
    import ssl as _ssl
    context = _tls()
    context.check_hostname = False
    context.verify_mode = _ssl.CERT_REQUIRED
    sock = context.wrap_socket(raw, server_hostname=None)
    names = [v for k, v in (sock.getpeercert() or {}).get('subjectAltName', ()) if k == 'DNS']
    host = str(host or '').lower().rstrip('.')
    for name in names:
        name = name.lower().rstrip('.')
        if name == host or (name.startswith('*.') and host.endswith(name[1:]) and host.count('.') == name.count('.')):
            return sock
    sock.close()
    raise _ssl.SSLError('the certificate is not for %s' % host)


_CUT = ('reset by peer', 'errno 104', 'errno 54', 'connection refused', 'timed out', 'eof occurred',
        'unexpected eof', 'connection aborted', 'no route')


def _port_443(p, wrong, dialog):
    """v5.10.605: a home network that cuts NNTP's SSL port (563) while 443 passes. Newshosting
    from a home in Saudi Arabia, 23 Nov 2026: 563 reset at once ([Errno 104]), 443 and the
    plain ports answered. Most providers serve SSL on 443 too: tried, and offered when it works.
    Returns what is still wrong ('' when 443 was taken)."""
    if not wrong or not p.get('ssl', True) or not any(k in str(wrong).lower() for k in _CUT):
        return wrong
    # v5.10.605: the same home cut every TLS request that NAMED news.newshosting.com, on 563
    # and 443 alike (443 worked for a while: not every server address was watched); left
    # unnamed, both ports answered. The name hidden is tried first, on the port as it is.
    if not p.get('hide_name') and not _test_provider(dict(p, hide_name=True)):
        if dialog.yesno('Usenet', _t('شبكتك تقطع الاتصال لما يظهر فيه اسم المزود (%s).\nأخفي الاسم؟ الاتصال يبقى مشفّر وشهادة السيرفر تنفحص مثل قبل.',
                                     'Your network cuts the connection when it names the provider (%s).\nHide the name? The connection stays encrypted and the server\'s certificate is checked as before.')
                         % p.get('host')):
            p['hide_name'] = True
            _log('provider %s: its name hidden in the TLS request (the network cut it)' % p.get('host'))
            return ''
        return wrong
    if int(p.get('port') or 563) == 443:
        return wrong
    trial = dict(p, port=443)
    if _test_provider(trial):
        return wrong
    if dialog.yesno('Usenet', _t('شبكتك تقطع منفذ %s، والمنفذ 443 (مشفّر بعد) شغال مع هذا المزود.\nأغيّر المنفذ إلى 443؟',
                                 'Your network cuts port %s, and port 443 (also SSL) works with this provider.\nSwitch to port 443?')
                     % p.get('port')):
        p['port'] = 443
        _log('provider %s: port 443 (the network cut the one before)' % p.get('host'))
        return ''
    return wrong


def _is_prowlarr(indexer):
    """True when the address is a Prowlarr's and the key opens it (its own API answers)."""
    try:
        raw = _prowlarr(indexer, {'path': '/api/v1/system/status'}, seconds=10)
        return str(json.loads(raw.decode('utf-8', 'replace')).get('appName') or '').lower() == 'prowlarr'
    except Exception:
        return False


def _test_indexer(indexer):
    """'' when the indexer answers this key, else what went wrong."""
    if indexer.get('kind') == 'prowlarr':
        try:
            if not _prowlarr_usenet(indexer, 15, fresh=True):
                return _t('ما فيه مفهرس Usenet شغال في Prowlarr', 'Prowlarr has no Usenet indexer switched on')
            return ''
        except Exception as exc:
            return str(exc)[:120]
    try:
        raw = _api(indexer, {'t': 'caps'}, seconds=15)
        if b'<error' in raw and b'<caps' not in raw:
            return re.sub(r'\s+', ' ', raw.decode('utf-8', 'replace'))[:120]
        raw = _api(indexer, {'t': 'movie', 'imdbid': '0133093', 'limit': 5}, seconds=20)
        if b'<error' in raw:
            return re.sub(r'\s+', ' ', raw.decode('utf-8', 'replace'))[:120]
        return ''
    except Exception as exc:
        return str(exc)[:120]


def _indexer_name(url):
    host = url.split('://', 1)[-1].split('/', 1)[0]
    parts = [x for x in host.split('.') if x not in ('api', 'www')]
    return (parts[0] if parts else host) or 'indexer'


# v5.10.605: ready addresses (the user: "the links ready, we only pick them"). Only addresses:
# every key, user and password is the viewer's own and typed by them.
PROVIDER_PRESETS = (
    ('Newshosting', 'news.newshosting.com'),
    ('Eweka', 'news.eweka.nl'),
    ('Easynews', 'news.easynews.com'),
    ('UsenetServer', 'news.usenetserver.com'),
    ('Giganews', 'news.giganews.com'),
    ('Tweaknews', 'news.tweaknews.eu'),
    ('Frugal Usenet', 'news.frugalusenet.com'),
    ('UsenetExpress', 'news.usenetexpress.com'),
    ('Newsgroup Ninja', 'news.newsgroup.ninja'),
    ('NewsDemon', 'news.newsdemon.com'),
)
# the Newznab addresses as Prowlarr's own definitions have them (DexWorld's Prowlarr, 23 Nov 2026)
INDEXER_PRESETS = (
    ('DexWorld Prowlarr', 'https://prowlarr.dexworld.cc'),
    ('NZBgeek', 'https://api.nzbgeek.info/api'),
    ('DrunkenSlug', 'https://drunkenslug.com/api'),
    ('NZBFinder', 'https://nzbfinder.ws/api'),
    ('altHUB', 'https://api.althub.co.za/api'),
    ('abNZB', 'https://abnzb.com/api'),
    ('Tabula Rasa', 'https://www.tabula-rasa.pw/api/v1/api'),
    ('usenet-crawler', 'https://www.usenet-crawler.com/api'),
    ('SearchNZB', 'https://api.searchnzb.com/api'),
    ('NinjaCentral', 'https://ninjacentral.co.za/api'),
    ('omgwtfnzbs', 'https://api.omgwtfnzbs.org/api'),
    ('AnimeTosho', 'https://feed.animetosho.org/api'),
)


def _pick(heading, presets, other):
    """A ready address, '' to type one, None when nothing was chosen."""
    choice = xbmcgui.Dialog().select(heading, ['%s  ·  %s' % (n, a.replace('https://', '')) for n, a in presets] + [other])
    if choice < 0:
        return None
    return presets[choice] if choice < len(presets) else ''


def _edit_provider(p, new=False, others=False):
    """Change a provider field by field; True when something changed. new: asks every field
    (and, when there are other providers already, whether this one is a backup)."""
    dialog = xbmcgui.Dialog()
    if new:
        preset = _pick(_t('المزود', 'The provider'), PROVIDER_PRESETS, _t('مزود ثاني: أكتب عنوانه', 'Another provider: type its address'))
        if preset is None:
            return False
        if preset:
            # SSL on 563, the standard; the test below moves to 443 or hides the name if the network needs it
            p['host'], p['ssl'], p['port'] = preset[1], True, 563
        else:
            host = _ask(_t('عنوان سيرفر المزود (مثل news.example.com)', 'The provider\'s server (like news.example.com)')).strip()
            if not host:
                return False
            p['host'] = host
            p['ssl'] = bool(dialog.yesno('Usenet', _t('اتصال مشفّر SSL؟ (الأفضل نعم، منفذ 563 أو 443)', 'Use SSL? (yes is better, port 563 or 443)')))
            p['port'] = _number(_t('المنفذ', 'Port'), 563 if p['ssl'] else 119) or (563 if p['ssl'] else 119)
        p['user'] = _ask(_t('اسم المستخدم', 'User name')).strip()
        p['password'] = _ask(_t('كلمة المرور', 'Password'), hidden=True) if p['user'] else ''
        p['connections'] = max(1, min(100, _number(_t('عدد الاتصالات (20 مناسب)', 'Connections (20 suits most)'), 20) or 20))
        if others:
            # yes = backup: used only for what the main providers do not have
            p['backup'] = bool(dialog.yesno('Usenet', _t(
                'هذا المزود احتياطي؟\nالاحتياطي ينستخدم فقط للأجزاء الناقصة عند المزود الأساسي. «لا» يخليه أساسي مع الباقين.',
                'Is this provider a backup?\nA backup is used only for the parts the main provider lacks. "No" makes it a main one beside the others.')))
        wrong = _port_443(p, _test_provider(p), dialog)
        if wrong and not dialog.yesno('Usenet', _t('المزود ما قبل الدخول: %s\nأحفظه على أي حال؟',
                                                   'The provider did not accept the sign-in: %s\nKeep it anyway?') % wrong):
            return False
        return True
    changed = False
    while True:
        rows = [(_t('السيرفر: %s', 'Server: %s') % p.get('host'), 'host'),
                (_t('المنفذ: %s', 'Port: %s') % p.get('port'), 'port'),
                (_t('SSL: %s', 'SSL: %s') % (_t('نعم', 'yes') if p.get('ssl', True) else _t('لا', 'no')), 'ssl'),
                (_t('إخفاء اسم السيرفر: %s', 'Hide the server\'s name: %s') % (_t('نعم', 'yes') if p.get('hide_name') else _t('لا', 'no')), 'hide'),
                (_t('اسم المستخدم: %s', 'User name: %s') % (p.get('user') or '-'), 'user'),
                (_t('كلمة المرور: %s', 'Password: %s') % ('••••••' if p.get('password') else '-'), 'password'),
                (_t('عدد الاتصالات: %s', 'Connections: %s') % p.get('connections', 20), 'connections'),
                (_t('الدور: %s', 'Role: %s') % (_t('احتياطي (للأجزاء الناقصة فقط)', 'backup (only for missing parts)')
                                                 if p.get('backup') else _t('أساسي', 'main')), 'backup'),
                (_t('الحالة: %s', 'State: %s') % (_t('موقّف', 'switched off') if p.get('off') else _t('شغال', 'on')), 'off'),
                (_t('فحص الاتصال', 'Test the sign-in'), 'test'),
                (_t('حذف هذا المزود', 'Remove this provider'), 'remove')]
        choice = dialog.select(_t('مزود: %s', 'Provider: %s') % p.get('host'), [r[0] for r in rows])
        if choice < 0:
            return changed
        what = rows[choice][1]
        if what == 'host':
            value = _ask(_t('عنوان السيرفر', 'Server'), str(p.get('host') or '')).strip()
            if value and value != p.get('host'):
                p['host'], changed = value, True
        elif what == 'port':
            value = _number(_t('المنفذ', 'Port'), p.get('port') or 563)
            if value and value != p.get('port'):
                p['port'], changed = value, True
        elif what == 'ssl':
            p['ssl'], changed = not p.get('ssl', True), True
            if p.get('port') in (563, 119):
                p['port'] = 563 if p['ssl'] else 119
        elif what == 'user':
            value = _ask(_t('اسم المستخدم', 'User name'), str(p.get('user') or '')).strip()
            if value != (p.get('user') or ''):
                p['user'], changed = value, True
        elif what == 'password':
            value = _ask(_t('كلمة المرور الجديدة', 'The new password'), hidden=True)
            if value:
                p['password'], changed = value, True
        elif what == 'connections':
            value = _number(_t('عدد الاتصالات (1 إلى 100)', 'Connections (1 to 100)'), p.get('connections') or 20)
            if value:
                p['connections'], changed = max(1, min(100, value)), True
        elif what == 'backup':
            p['backup'], changed = not p.get('backup'), True
        elif what == 'hide':
            p['hide_name'], changed = not p.get('hide_name'), True
        elif what == 'off':
            p['off'], changed = not p.get('off'), True
        elif what == 'test':
            before = p.get('port')
            wrong = _port_443(p, _test_provider(p), dialog)
            changed = changed or p.get('port') != before
            dialog.ok('Usenet', _t('المزود شغال والدخول صحيح.', 'The provider answers and the sign-in is right.') if not wrong
                      else _t('ما نجح الفحص: %s', 'The test failed: %s') % wrong)
        elif what == 'remove' and dialog.yesno('Usenet', _t('أحذف المزود %s؟', 'Remove the provider %s?') % p.get('host')):
            p['_remove'] = True
            return True


def _edit_indexer(i, new=False):
    dialog = xbmcgui.Dialog()
    if new:
        preset = _pick(_t('المفهرس', 'The indexer'), INDEXER_PRESETS, _t('عنوان ثاني: أكتبه', 'Another address: type it'))
        if preset is None:
            return False
        url = preset[1] if preset else _ask(_t('عنوان المفهرس أو Prowlarr (مثل https://api.example.com)',
                                               'The indexer\'s or Prowlarr\'s address (like https://api.example.com)')).strip()
        if not url:
            return False
        i['url'] = url if url.startswith('http') else 'https://' + url
        i['key'] = _ask(_t('مفتاح API', 'API key'), hidden=True).strip()
        if not i['key']:
            return False
        i['name'] = _indexer_name(i['url'])
        if _is_prowlarr(i):
            # v5.10.583: a Prowlarr is one entry for all its Usenet indexers
            i['kind'], i['name'] = 'prowlarr', 'Prowlarr'
            i['url'] = i['url'].rstrip('/')
        wrong = _test_indexer(i)
        if wrong and not dialog.yesno('Usenet', _t('المفهرس ما رد صح: %s\nأحفظه على أي حال؟',
                                                   'The indexer did not answer right: %s\nKeep it anyway?') % wrong):
            return False
        return True
    changed = False
    while True:
        rows = [(_t('الاسم: %s', 'Name: %s') % i.get('name'), 'name'),
                (_t('العنوان: %s', 'Address: %s') % i.get('url'), 'url'),
                (_t('مفتاح API: %s', 'API key: %s') % ('••••••' if i.get('key') else '-'), 'key'),
                (_t('الحالة: %s', 'State: %s') % (_t('موقّف', 'switched off') if i.get('off') else _t('شغال', 'on')), 'off'),
                (_t('إعدادات متقدمة: %s', 'Advanced: %s') % _advanced_line(i), 'advanced'),
                (_t('فحص المفهرس', 'Test the indexer'), 'test'),
                (_t('حذف هذا المفهرس', 'Remove this indexer'), 'remove')]
        choice = dialog.select(_t('مفهرس: %s', 'Indexer: %s') % i.get('name'), [r[0] for r in rows])
        if choice < 0:
            return changed
        what = rows[choice][1]
        if what == 'name':
            value = _ask(_t('اسم المفهرس (يظهر على المصدر)', 'The indexer\'s name (shown on the source)'), str(i.get('name') or '')).strip()
            if value and value != i.get('name'):
                i['name'], changed = value, True
        elif what == 'url':
            value = _ask(_t('عنوان المفهرس', 'Address'), str(i.get('url') or '')).strip()
            if value and value != i.get('url'):
                i['url'], changed = (value if value.startswith('http') else 'https://' + value), True
        elif what == 'key':
            value = _ask(_t('مفتاح API الجديد', 'The new API key'), hidden=True).strip()
            if value:
                i['key'], changed = value, True
        elif what == 'off':
            i['off'], changed = not i.get('off'), True
        elif what == 'advanced':
            changed = _edit_advanced(i) or changed
        elif what == 'test':
            wrong = _test_indexer(i)
            dialog.ok('Usenet', _t('المفهرس شغال والمفتاح صحيح.', 'The indexer answers and the key is right.') if not wrong
                      else _t('ما نجح الفحص: %s', 'The test failed: %s') % wrong)
        elif what == 'remove' and dialog.yesno('Usenet', _t('أحذف المفهرس %s؟', 'Remove the indexer %s?') % i.get('name')):
            i['_remove'] = True
            return True


ADVANCED = (('agent', 'User-Agent البحث', 'Search User-Agent', 'Dex Hub (Kodi)'),
            ('nzb_agent', 'User-Agent تحميل NZB', 'NZB download User-Agent', _t('محرك Usenet', 'the Usenet engine')),
            ('movie_cat', 'فئات الأفلام', 'Film categories', '2000'),
            ('tv_cat', 'فئات المسلسلات', 'Series categories', '5000'),
            ('timeout', 'المهلة (ثواني)', 'Time limit (seconds)', '20'),
            ('limit', 'عدد النتائج لكل بحث', 'Results per search', '100'))


def _advanced_line(i):
    own = [key for key, _a, _e, _d in ADVANCED if _opt(i, key)]
    return _t('%d مخصّص', '%d set') % len(own) if own else _t('الافتراضي', 'default')


def _edit_advanced(i):
    """v5.10.657: the indexer's own settings; blank keeps Dex Hub's."""
    dialog = xbmcgui.Dialog()
    changed = False
    while True:
        rows = []
        for key, ar, en, default in ADVANCED:
            value = _opt(i, key)
            rows.append('%s: %s' % (_t(ar, en), value if value else _t('الافتراضي (%s)', 'default (%s)') % default))
        choice = dialog.select(_t('إعدادات متقدمة: %s', 'Advanced: %s') % i.get('name'), rows)
        if choice < 0:
            return changed
        key, ar, en, default = ADVANCED[choice]
        hint = {'movie_cat': _t(' (أرقام بفواصل، مثل 2000,2040)', ' (numbers with commas, like 2000,2040)'),
                'tv_cat': _t(' (أرقام بفواصل، مثل 5000,5040)', ' (numbers with commas, like 5000,5040)')}.get(key, '')
        value = _ask(_t(ar, en) + hint + _t(' — فاضي للافتراضي', ' (blank for the default)'), _opt(i, key)).strip()
        if key in ('movie_cat', 'tv_cat'):
            value = ','.join(x for x in re.split(r'[\s,]+', value) if x.isdigit())
        elif key in ('timeout', 'limit'):
            value = value if value.isdigit() and int(value) > 0 else ''
        if value != _opt(i, key):
            if value:
                i[key] = value
            else:
                i.pop(key, None)
            changed = True


def _engine_menu():
    """v5.10.607: the engine bar's choices: the check before showing, and what the engine is.
    True when the check changed."""
    from .usenet_check import CHOICES
    n = precheck_count()
    dialog = xbmcgui.Dialog()
    pick = dialog.select('Usenet', [
        _t('الفحص قبل العرض: %s', 'Check before showing: %s') % (
            (_t('أحسن %d نسخ', 'the best %d') % n) if n else _t('موقّف', 'off')),
        _t('عن المحرك', 'About the engine')])
    if pick == 1:
        _engine_note()
        return False
    if pick != 0:
        return False
    labels = [(_t('أحسن %d نسخ', 'The best %d') % c) if c else _t('موقّف', 'Off') for c in CHOICES]
    choice = dialog.select(_t('كم نسخة يفحص قبل ما يعرضها؟', 'How many releases to check before showing?'),
                           labels, preselect=CHOICES.index(n) if n in CHOICES else -1)
    if choice < 0 or CHOICES[choice] == n:
        return False
    if CHOICES[choice]:
        dialog.ok('Usenet', _t(
            'كل نسخة تنفحص تنزّل ملف NZB من المفهرس (تنحسب عليك مثل التشغيل، وبعض المفهرسات تحدّ العدد باليوم)، '
            'وتسأل مزودك عن 5 أجزاء منها. الناقصة تنخفي، والسليمة تطلع أول وعليها ✅. النتيجة تنحفظ: السليمة 12 ساعة والناقصة 3 أيام.',
            'Each release checked downloads its NZB from the indexer (counted like a play; some indexers allow only a few a day) '
            'and asks your provider about 5 of its parts. Incomplete ones are hidden, complete ones come first with ✅. '
            'Results are kept: complete for 12 hours, incomplete for 3 days.'))
    data = {'providers': [dict(p) for p in config()['providers']], 'indexers': [dict(i) for i in config()['indexers']],
            'private': config().get('private'), 'precheck': CHOICES[choice]}
    _save(data)
    return True


def _engine_note():
    from . import usenet_engine
    if usenet_engine.in_app() and not usenet_engine.binary():
        # the engine is inside the app: start it now and say what happened
        busy = xbmcgui.DialogProgressBG()
        busy.create('Usenet', _t('يشغّل المحرك…', 'Starting the engine…'))
        try:
            where = usenet_engine.ensure()
        finally:
            busy.close()
        if where:
            xbmcgui.Dialog().ok('Usenet', _t('المحرك داخل التطبيق واشتغل. (من NuvioTV، رخصة GPL-3.0، إضافة مستقلة عن Dex Hub)',
                                             'The engine is inside the app and it started. (From NuvioTV, GPL-3.0, an add-on apart from Dex Hub)'))
        else:
            xbmcgui.Dialog().ok('Usenet', _t('المحرك داخل التطبيق لكنه ما اشتغل:\n%s', 'The engine is inside the app but it did not start:\n%s')
                                % (usenet_engine.state_note() or _t('ما رد', 'no answer')))
        return
    xbmcgui.Dialog().ok('Usenet', _t(
        'المحرك إضافة مستقلة اسمها «Usenet engine (for Dex Hub)» (من NuvioTV، رخصة GPL-3.0) ومو جزء من Dex Hub. ثبّتها من ملف zip أو من المستودع.\nأو حط البرنامج بيدك في:\n%s\nباسم: %s',
        'The engine is an add-on of its own, "Usenet engine (for Dex Hub)" (from NuvioTV, GPL-3.0), not part of Dex Hub. Install it from a zip or the repository.\nOr put the program by hand in:\n%s\nnamed: %s')
        % (xbmcvfs.translatePath(usenet_engine.FOLDER), usenet_engine.binary_name() or '-'))


class SetupWindow(xbmcgui.WindowXMLDialog):
    """Usenet's setup as a card window (dexhub_usenet.xml, tools/s558/make_usenet_window.py): the
    engine's state on top, the providers on the left, the indexers on the right. OK on an entry
    opens its choices; the last row of a column adds one."""
    PROVIDERS, INDEXERS, ENGINE = 100, 110, 120
    BACK = {9, 10, 92, 216, 247, 257, 275, 61448, 61467}

    def setProperty(self, name, value):
        from .dialog_direction import aright
        super(SetupWindow, self).setProperty(name, aright(value))

    def __init__(self, *args, **kwargs):
        super(SetupWindow, self).__init__(*args)
        self._inited = False

    def onInit(self):
        if self._inited:
            return
        self._inited = True
        for key, text in (('title', 'Usenet'),
                          ('desc', _t('النسخ تجي من مفهرساتك وتشتغل من مزودك مباشرة على هذا الجهاز',
                                      'Releases from your indexers, played straight from your provider')),
                          ('h.providers', _t('المزودين (NNTP)', 'Providers (NNTP)')),
                          ('h.indexers', _t('المفهرسات (Newznab)', 'Indexers (Newznab)')),
                          ('on', _t('شغال', 'On')), ('off', _t('موقّف', 'Off')),
                          ('hint', _t('OK: تعديل، فحص، إيقاف أو حذف    ·    رجوع: إغلاق',
                                      'OK: change, test, switch off or remove    ·    Back: close'))):
            self.setProperty('un.' + key, text)
        self.fill()
        self.setFocusId(self.PROVIDERS)

    def fill(self, keep=None):
        from . import usenet_engine
        data = config()
        ready = usenet_engine.available()
        self.setProperty('un.engine.ok', '1' if ready else '')
        self.setProperty('un.engine', (_t('المحرك داخل التطبيق', 'The engine is inside the app')
                                       if usenet_engine.in_app() and not usenet_engine.binary()
                                       else _t('المحرك مركّب وجاهز', 'The engine is on this device')) if ready
                         else _t('المحرك مو مركّب على هذا الجهاز', 'The engine is not on this device'))
        if ready:
            # v5.10.607: the check before showing, said on the engine's bar (OK on it changes it)
            n = precheck_count()
            self.setProperty('un.engine', self.getProperty('un.engine') + u'  \u00b7  ' + (
                _t('يفحص أحسن %d نسخ', 'checks the best %d') % n if n else _t('الفحص قبل العرض موقّف', 'no check before showing')))
        for cid, rows, key, add in ((self.PROVIDERS, data['providers'], 'providers', _t('إضافة مزود', 'Add a provider')),
                                    (self.INDEXERS, data['indexers'], 'indexers', _t('إضافة مفهرس', 'Add an indexer'))):
            items = []
            for row in rows:
                if key == 'providers':
                    name = str(row.get('host') or '')
                    facts = u' \u00b7 '.join(x for x in (
                        _t('منفذ %s', 'port %s') % row.get('port'), 'SSL' if row.get('ssl', True) else '',
                        _t('%d اتصال', '%d connections') % int(row.get('connections') or 20),
                        _t('احتياطي', 'backup') if row.get('backup') else '') if x)
                else:
                    name = str(row.get('name') or '')
                    facts = str(row.get('url') or '').split('://', 1)[-1]
                    if row.get('kind') == 'prowlarr':
                        facts = _t('كل مفهرسات Usenet فيه', 'all its Usenet indexers') + u' \u00b7 ' + facts
                item = xbmcgui.ListItem(name, facts, offscreen=True)
                item.setProperty('kind', 'entry')
                item.setProperty('off', '1' if row.get('off') else '')
                item.setProperty('state', _t('موقّف', 'Off') if row.get('off') else _t('شغال', 'On'))
                items.append(item)
            last = xbmcgui.ListItem(add, offscreen=True)
            last.setProperty('kind', 'add')
            items.append(last)
            on = sum(1 for row in rows if not row.get('off'))
            self.setProperty('un.n.%s' % key, _t('%d شغال من %d', '%d on of %d') % (on, len(rows)) if rows
                             else _t('ما فيه شي بعد', 'none yet'))
            try:
                control = self.getControl(cid)
                at = control.getSelectedPosition()
                control.reset()
                control.addItems(items)
                control.selectItem(max(0, min(at if at >= 0 else 0, len(items) - 1)))
            except Exception as exc:
                _log('setup window: %s' % exc, xbmc.LOGWARNING)

    def onClick(self, cid):
        if cid == self.ENGINE:
            if _engine_menu():
                self.fill()
            return
        if cid not in (self.PROVIDERS, self.INDEXERS):
            return
        key = 'providers' if cid == self.PROVIDERS else 'indexers'
        edit = _edit_provider if cid == self.PROVIDERS else _edit_indexer
        data = {'providers': [dict(p) for p in config()['providers']], 'indexers': [dict(i) for i in config()['indexers']],
                'private': config().get('private')}
        try:
            at = self.getControl(cid).getSelectedPosition()
        except Exception:
            return
        if at >= len(data[key]):
            entry = {}
            changed = (_edit_provider(entry, new=True, others=bool(data[key])) if key == 'providers'
                       else edit(entry, new=True))
            if changed:
                data[key].append(entry)
        else:
            changed = edit(data[key][at])
        if changed:
            data[key] = [row for row in data[key] if not row.pop('_remove', False)]
            _save(data)
            self.fill()

    def onAction(self, action):
        if action.getId() in self.BACK:
            self.close()


def setup():
    """Usenet's setup: the card window; the plain list when the window cannot open."""
    try:
        import xbmcaddon
        path = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
        from .homeui import ui_size
        window = SetupWindow(ui_size.one_size('dexhub_usenet.xml'), path, 'Default', '1080i')
        try:
            window.doModal()
        finally:
            del window
        return True
    except Exception as exc:
        _log('setup window failed, the list opens instead: %s' % exc, xbmc.LOGWARNING)
        return _setup_list()


def _setup_list():
    """Usenet's settings: the engine's state, the providers and the indexers. Any number of
    each; an entry opens to be changed field by field, tested, switched off or removed."""
    from . import usenet_engine
    dialog = xbmcgui.Dialog()
    while True:
        data = {'providers': [dict(p) for p in config()['providers']], 'indexers': [dict(i) for i in config()['indexers']],
                'private': config().get('private')}
        engine = usenet_engine.available()
        off = _t(' · موقّف', ' · off')
        rows = [(_t('المحرك: مركّب على هذا الجهاز', 'Engine: on this device') if engine
                 else _t('المحرك: مو مركّب (%s)', 'Engine: not on this device (%s)')
                 % (usenet_engine.binary_name() or _t('هذا النظام ما يدعمه', 'this system cannot run it')), 'engine')]
        for index, p in enumerate(data['providers']):
            rows.append((_t('مزود: %s · %d اتصال%s', 'Provider: %s · %d connections%s')
                         % (p.get('host'), int(p.get('connections') or 20), off if p.get('off') else ''), 'p%d' % index))
        rows.append((_t('+ إضافة مزود NNTP', '+ Add an NNTP provider'), 'add_p'))
        for index, i in enumerate(data['indexers']):
            rows.append((_t('مفهرس: %s%s', 'Indexer: %s%s') % (i.get('name'), off if i.get('off') else ''), 'i%d' % index))
        rows.append((_t('+ إضافة مفهرس Newznab', '+ Add a Newznab indexer'), 'add_i'))
        choice = dialog.select(_t('Usenet: المزودين والمفهرسات', 'Usenet: providers and indexers'), [r[0] for r in rows])
        if choice < 0:
            return True
        what = rows[choice][1]
        changed = False
        if what == 'engine' and usenet_engine.in_app() and not usenet_engine.binary():
            _engine_note()
        elif what == 'engine':
            dialog.ok('Usenet', _t(
                'المحرك إضافة مستقلة اسمها «Usenet engine (for Dex Hub)» (من NuvioTV، رخصة GPL-3.0) ومو جزء من Dex Hub. ثبّتها من ملف zip أو من المستودع.\nأو حط البرنامج بيدك في:\n%s\nباسم: %s',
                'The engine is an add-on of its own, "Usenet engine (for Dex Hub)" (from NuvioTV, GPL-3.0), not part of Dex Hub. Install it from a zip or the repository.\nOr put the program by hand in:\n%s\nnamed: %s')
                      % (xbmcvfs.translatePath(usenet_engine.FOLDER), usenet_engine.binary_name() or '-'))
        elif what == 'add_p':
            entry = {}
            if _edit_provider(entry, new=True):
                data['providers'].append(entry)
                changed = True
        elif what == 'add_i':
            entry = {}
            if _edit_indexer(entry, new=True):
                data['indexers'].append(entry)
                changed = True
        elif what[0] == 'p':
            changed = _edit_provider(data['providers'][int(what[1:])])
        elif what[0] == 'i':
            changed = _edit_indexer(data['indexers'][int(what[1:])])
        if changed:
            data['providers'] = [p for p in data['providers'] if not p.pop('_remove', False)]
            data['indexers'] = [i for i in data['indexers'] if not i.pop('_remove', False)]
            _save(data)
