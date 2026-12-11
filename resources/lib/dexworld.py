# -*- coding: utf-8 -*-
"""DexWorld (v5.10.496): the sections of https://blocks.dexworld.cc in Dex Hub.

The blocks site serves its page as JSON (GET /api/dexhub?lang=ar|en): the
filters, the bundle cards, and every row in the page's order, each with the
titles the page shows (TMDb ids, posters). A block's whole list is
/api/dexhub/row?id=&lang=&page= (40 a page).

The page is kept on disk (addon_data/.../cache/dexworld/<lang>.json, shared
by every profile: it is public) and read again after 30 minutes, with the
ETag; when the site does not answer, the copy on disk is used, however old.
"""
import json
import re
import os
import threading
import time
import uuid

BASE = 'https://blocks.dexworld.cc'
TTL = 1800
TIMEOUT = 12
UA = 'DexHub-Kodi/5.10 (+https://github.com/6ahd/plugin.video.dexhub)'
_lock = threading.RLock()
_mem = {}           # lang -> (read at, data)


def _t(ar, en):
    return en if lang() == 'en' else ar


def lang():
    try:
        from .i18n import is_english
        return 'en' if is_english() else 'ar'
    except Exception:
        return 'ar'


_TZ = []


def tz():
    """The device's time zone as an IANA name ('' when unknown: the site takes Riyadh), for the
    site's "Right Now" collection (NOW_KIT_V1, v5.10.612)."""
    if _TZ:
        return _TZ[0]
    name = ''
    try:
        real = os.path.realpath('/etc/localtime')
        if 'zoneinfo/' in real:
            name = real.split('zoneinfo/', 1)[1]
    except Exception:
        pass
    if not name:
        for path in ('/storage/.cache/timezone', '/etc/timezone'):    # LibreELEC / CoreELEC, Debian
            try:
                with open(path, encoding='utf-8') as handle:
                    text = handle.read().strip()
                name = text.split('=', 1)[1].strip().strip('"') if '=' in text else text
                if name:
                    break
            except Exception:
                continue
    if not name:
        try:
            import xbmc
            answer = json.loads(xbmc.executeJSONRPC(json.dumps({
                'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue',
                'params': {'setting': 'locale.timezone'}})) or '{}')
            name = str((answer.get('result') or {}).get('value') or '')
        except Exception:
            pass
    name = name if '/' in name and ' ' not in name else ''
    _TZ.append(name)
    return name


def _tz_arg():
    zone = tz()
    if not zone:
        return ''
    from urllib.parse import quote
    return '&tz=%s' % quote(zone, safe='/')


def _log(text):
    try:
        import xbmc
        xbmc.log('[DexHub] dexworld: %s' % text, xbmc.LOGINFO)
    except Exception:
        pass


def _cache_path(name):
    try:
        from .profile_scope import root
        base = root()
    except Exception:
        base = os.path.join(os.path.expanduser('~'), '.kodi', 'userdata', 'addon_data', 'plugin.video.dexhub')
    return os.path.join(base, 'cache', 'dexworld', name)


def _read_file(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _write_file(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp = '%s.%s.tmp' % (path, uuid.uuid4().hex)
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(temp, path)
    except OSError:
        pass


def _get(path, etag=''):
    """(status, json or None, etag)."""
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
    headers = {'User-Agent': UA, 'Accept': 'application/json', 'Accept-Encoding': 'gzip'}
    if etag:
        headers['If-None-Match'] = etag
    try:
        with urlopen(Request(BASE + path, headers=headers), timeout=TIMEOUT) as answer:
            body = answer.read()
            if (answer.headers.get('Content-Encoding') or '').lower() == 'gzip':
                import gzip
                body = gzip.decompress(body)
            return answer.status, json.loads(body.decode('utf-8')), answer.headers.get('ETag') or ''
    except HTTPError as exc:
        return exc.code, None, ''


def page(language=None, fresh=False):
    """The whole page as the site gives it ({} when it was never read and the site is away),
    with Dex Hub's own collections after its rows (v5.10.612, dexhub_collections)."""
    data = _site_page(language, fresh)
    try:
        from . import dexhub_collections as LC
        rows = LC.merge((data or {}).get('rows') or [])
    except Exception as exc:
        _log('local collections: %s' % exc)
        return data
    out = dict(data or {})
    out['rows'] = rows
    return out


def _site_page(language=None, fresh=False):
    """The site's page alone."""
    language = language or lang()
    now = time.time()
    with _lock:
        held = _mem.get(language)
        if held and not fresh and now - held[0] < TTL:
            return held[1]
        path = _cache_path('%s.json' % language)
        stored = _read_file(path) or {}
        if not fresh and stored.get('data') and now - float(stored.get('at') or 0) < TTL:
            _mem[language] = (float(stored['at']), stored['data'])
            return stored['data']
        try:
            status, data, etag = _get('/api/dexhub?lang=%s%s' % (language, _tz_arg()), stored.get('etag') or '')
        except Exception as exc:
            _log('page: %s' % exc.__class__.__name__)
            status, data, etag = 0, None, ''
        if status == 304 and stored.get('data'):
            stored['at'] = now
            _write_file(path, stored)
            data = stored['data']
        elif status == 200 and isinstance(data, dict) and data.get('rows'):
            _write_file(path, {'at': now, 'etag': etag, 'data': data})
        else:
            data = stored.get('data') or {}
            if data:
                _log('page: the site did not answer (%s); the copy on disk' % status)
        if data:
            _mem[language] = (now, data)
        return data


def row_page(row_id, number=1, language=None):
    """One block's whole list, a page at a time: {'items': [...], 'page', 'pages', 'total', 'title'}."""
    if str(row_id or '').startswith('b:local-'):          # v5.10.612: Dex Hub's own lists
        from . import dexhub_collections as LC
        return LC.row_page(row_id, number)
    language = language or lang()
    from urllib.parse import quote
    key = 'row_%s_%s_%d.json' % (language, row_id.replace(':', '_').replace('/', '_'), int(number))
    path = _cache_path(key)
    stored = _read_file(path) or {}
    if stored.get('data') and time.time() - float(stored.get('at') or 0) < TTL:
        return stored['data']
    try:
        status, data, _etag = _get('/api/dexhub/row?id=%s&lang=%s&page=%d%s' % (quote(row_id, safe=':'), language, int(number),
                                                                               _tz_arg()))
    except Exception as exc:
        _log('row %s: %s' % (row_id, exc.__class__.__name__))
        status, data = 0, None
    if status == 200 and isinstance(data, dict):
        _write_file(path, {'at': time.time(), 'data': data})
        return data
    return stored.get('data') or {}


# ------------------------------------------------------------ the page's parts
def rows_by_id(data):
    return dict((row.get('id'), row) for row in data.get('rows') or [])


def filter_rows(data, key):
    """The rows a filter shows, in the page's order ("all": the main page)."""
    rows = data.get('rows') or []
    if key == 'all':
        return [row for row in rows if row.get('main')]
    return [row for row in rows if key == row.get('cat') or key in (row.get('cats') or [])]


def scope_rows(data, ident):
    """The rows a kit or a bundle opens to (its members)."""
    by_id = rows_by_id(data)
    owner = by_id.get(ident)
    members = []
    if owner:
        members = owner.get('members') or []
    else:
        for bundle in data.get('bundles') or []:
            if bundle.get('id') == ident:
                members = bundle.get('members') or []
    out = []
    for member in members:
        mid = member.get('id') if isinstance(member, dict) else member
        if by_id.get(mid):
            out.append(by_id[mid])
    return out


_WARMING = {}


def _posters(full, limit=8):
    """A list's first posters: from the page, else from its list saved on disk
    (no call here: the Home's rows are being worked out)."""
    items = full.get('items') or []
    if not items:
        language = lang()
        key = 'row_%s_%s_1.json' % (language, str(full.get('id') or '').replace(':', '_').replace('/', '_'))
        items = ((_read_file(_cache_path(key)) or {}).get('data') or {}).get('items') or []
    return [i.get('poster') for i in items if i.get('poster')][:limit]


def _warm(ids):
    """The lists not saved yet are read in the background (once in half an hour),
    so the next publish has their posters."""
    now = time.time()
    todo = [i for i in ids if now - _WARMING.get(i, 0) > 1800]
    if not todo:
        return
    for i in todo:
        _WARMING[i] = now

    def run():
        for ident in todo:
            try:
                row_page(ident, 1)
            except Exception:
                pass
    t = threading.Thread(target=run, name='DexHub-dexworld-warm')
    t.daemon = True
    t.start()


def kit_members(row_id, data=None):
    """A collection's lists: [{id, title, cover, items?, ...}] ([] when it is a list)."""
    by_id = rows_by_id(page() if data is None else data)
    owner = by_id.get(str(row_id or '')) or {}
    out = []
    for member in owner.get('members') or []:
        ident = member.get('id') if isinstance(member, dict) else member
        full = dict(by_id.get(ident) or {})
        if isinstance(member, dict):
            full.update(dict((k, v) for k, v in member.items() if v))
        if full.get('id') and full.get('ready', True):
            out.append(full)
    return out


def fold_url(kit_id, member_id, title=''):
    """The collection page (skinui.folderpage) for a list of a collection."""
    from urllib.parse import urlencode
    return 'plugin://plugin.video.dexhub/?' + urlencode({'action': 'skin_fold', 'dw': kit_id, 'dwm': member_id, 't': title})


NETWORK_ID = re.compile(r'^b:dxk-net-(\d+)$')
NETFLIX_SERIES = 'b:dexworld-netflix-series'
NETFLIX_MOVIES = 'b:dx-m-netflix-top-10-movies'
PLATFORM_COLLECTIONS = {
    NETFLIX_SERIES: ('Streaming Services', 'Netflix', 'movie'),
    'b:dexworld-hbo-series': ('Streaming Services', 'HBO Max', 'movie'),
    'b:dexworld-apple-series': ('Streaming Services', 'Apple TV+', 'movie'),
    'b:dexworld-disney-series': ('Streaming Services', 'Disney+', 'movie'),
    'b:dexworld-prime-series': ('Streaming Services', 'Prime Video', 'movie'),
    'b:dexworld-marvel': ('Studios', 'Marvel Studios', 'series'),
    'b:dexworld-pixar': ('Studios', 'Pixar', 'series'),
    'b:dexworld-a24': ('Studios', 'A24', 'series'),
}
# a network's page (v5.10.507): everything TMDb has on it, its genres after
NETWORK_ROWS = (('popular', '', '', 'الأشهر', 'Most popular'),
                ('rated', '', '', 'الأعلى تقييماً', 'Top rated'),
                ('new', '', '', 'الأحدث', 'Newest'),
                ('', '', 'airing', 'يُعرض الآن', 'On the air now'),
                ('', '18', '', 'دراما', 'Drama'),
                ('', '35', '', 'كوميديا', 'Comedy'),
                ('', '80', '', 'جريمة', 'Crime'),
                ('', '10765', '', 'خيال علمي وفانتازيا', 'Sci-fi and fantasy'),
                ('', '9648', '', 'غموض', 'Mystery'),
                ('', '99', '', 'وثائقي', 'Documentary'),
                ('', '16', '', 'رسوم متحركة', 'Animation'))


def _t(ar, en):
    return en if lang() == 'en' else ar


_LOGOS = {}


def network_logo(tid, fetch=False):
    """A network's clear logo from TMDb ('' unknown). A dark, colourless one
    (HBO, AMC: black on clear) is TMDb's inverted copy, a coloured one as it
    is (png_tone). Kept on disk; without ``fetch`` (the Home's rows being
    worked out) an unknown one is looked up in the background."""
    tid = str(tid or '')
    if not tid.isdigit():
        return ''
    if tid in _LOGOS:
        return _LOGOS[tid]
    path = _cache_path('logos.json')
    stored = _read_file(path) or {}
    if tid in stored and time.time() - float(stored[tid].get('at') or 0) < 30 * 86400:
        _LOGOS[tid] = stored[tid].get('url') or ''
        return _LOGOS[tid]
    if not fetch:
        _warm_logo(tid)
        return ''
    url = ''
    try:
        from . import tmdb_direct as T
        from . import png_tone
        from urllib.request import Request, urlopen
        logos = (T._request('/network/%s/images' % tid, {}, timeout=8, max_attempts=2) or {}).get('logos') or []
        if logos:
            file_path = logos[0].get('file_path') or ''
            with urlopen(Request('https://image.tmdb.org/t/p/w300%s' % file_path, headers={'User-Agent': 'Dex Hub'}),
                         timeout=10) as answer:
                found = png_tone.tone(answer.read())
            dark = bool(found and found[0] < 0.35 and found[1] < 0.25)
            url = 'https://image.tmdb.org/t/p/w500%s%s' % ('_filter(negate,000,666)' if dark else '', file_path)
    except Exception as exc:
        _log('network logo %s: %s' % (tid, exc.__class__.__name__))
        return ''
    _LOGOS[tid] = url
    with _lock:
        stored = _read_file(path) or {}
        stored[tid] = {'url': url, 'at': time.time()}
        _write_file(path, stored)
    return url


def _warm_logo(tid):
    if time.time() - _WARMING.get('logo:' + tid, 0) < 1800:
        return
    _WARMING['logo:' + tid] = time.time()

    def run():
        # the Home's rows again once the logo is in (one ask for several logos:
        # the worker waits a second for more)
        if network_logo(tid, True):
            try:
                from .skinui import common as C
                C.ask_republish('dexworld logos')
            except Exception:
                pass
    t = threading.Thread(target=run, name='DexHub-dexworld-logo')
    t.daemon = True
    t.start()


def network_sources(member):
    """A network (TMDb's number in its id): DexWorld's list of it, then TMDb's rows on it."""
    found = NETWORK_ID.match(str(member.get('id') or ''))
    if not found:
        return []
    tid = found.group(1)
    name = member.get('title') or ''
    out = [('dw:%s' % member['id'], _t('مختارات DexWorld', "DexWorld's picks"), name,
            {'action': 'dexworld_row', 'id': member['id'], 'title': name})]
    # v5.10.657: a streaming service's network opens its whole page (its films too)
    try:
        from . import streaming
        service = streaming.BY_NETWORK.get(tid)
        if service:
            return out + streaming.sources(service)
    except Exception as exc:
        _log('streaming page: %s' % exc)
    for sort, genre, when, ar, en in NETWORK_ROWS:
        route = {'action': 'tmdb_titles', 'mode': 'network', 'id': tid, 'media': 'series', 'name': name}
        for k, v in (('sort', sort), ('genre', genre), ('when', when)):
            if v and v != 'popular':
                route[k] = v
        out.append(('net:%s:%s:%s:%s' % (tid, sort, genre, when), _t(ar, en), name, route))
    return out


def _platform_collection_sources(member_id, skip_top10=False):
    """Use the matching catalog in the active collection for the other media type."""
    target = PLATFORM_COLLECTIONS.get(member_id)
    if not target:
        return []
    from . import collection_sets as C
    group_name, folder_name, media = target
    opposite = 'series' if media == 'movie' else 'movie'
    for collection in C.active_sets():
        for group in collection.get('entries') or []:
            if group.get('kind') != 'nuvioGroup' or (group.get('name') or '').casefold() != group_name.casefold():
                continue
            for folder in (group.get('payload') or {}).get('folders') or []:
                if (folder.get('name') or '').casefold() != folder_name.casefold():
                    continue
                sources = []
                for index, source in enumerate((folder.get('payload') or {}).get('sources') or []):
                    if not C.source_matches_media(source, media) or C.source_matches_media(source, opposite):
                        continue
                    title = source.get('name') or source.get('title') or ''
                    if skip_top10 and 'top 10' in title.casefold():
                        continue
                    route = {'action': 'collection_nuvio_source_open', 'set_id': collection['id'],
                             'group_id': group['id'], 'folder_id': folder['id'],
                             'source_index': str(index), 'page': '1'}
                    sources.append(('platform:%s:%d' % (media, index), title, folder_name, route))
                if sources:
                    return sources
    return []


def fold_media(route, key):
    if key.startswith('fold:platform:'):
        return key.split(':')[2]
    if route.get('action') == 'tmdb_titles':
        return route.get('media') or ''
    ident = route.get('id') or ''
    if ident.endswith(('-series', '-shows')) or NETWORK_ID.match(ident):
        return 'series'
    if ident.endswith('-movies') or ident in ('b:dexworld-marvel', 'b:dexworld-pixar', 'b:dexworld-a24'):
        return 'movie'
    return ''


def fold_sources(kit_id, member_id='', data=None):
    """Return rows for the selected card, or the whole kit when opened directly."""
    data = page() if data is None else data
    members = kit_members(kit_id, data)
    if member_id:
        members = [member for member in members if member['id'] == member_id]
    if member_id and members:
        network = network_sources(members[0])
        if network:
            return network, members
    blocks = members
    movies = None
    if kit_id == 'k:platforms' and member_id == NETFLIX_SERIES and members:
        movies = rows_by_id(data).get(NETFLIX_MOVIES)
        if movies and movies.get('ready', True):
            blocks = members + [movies]
    sources = [('dw:%s' % m['id'], m.get('title') or '', m.get('meta') or '',
                {'action': 'dexworld_row', 'id': m['id'], 'title': m.get('title') or ''}) for m in blocks]
    if kit_id == 'k:platforms' and members and member_id:
        # v5.10.657: a platform's DexWorld lists, then its streaming page's sections
        try:
            from . import streaming
            service = streaming.DEXWORLD_PLATFORMS.get(member_id)
        except Exception:
            service = ''
        if service:
            sources.extend(streaming.sources(service))
        else:
            sources.extend(_platform_collection_sources(member_id, skip_top10=len(blocks) > len(members)))
    return sources, members


_COVER = re.compile(r'/covers/([^/?#"]+)')
_LTR = {}           # 'names' -> (read at, cover file names the English page has too)


def ltr_cover(url):
    """v5.10.626: a cover the site draws the same in both languages (a
    network's, a Top 10's: its logo on the left, posters on the right); the
    skin swaps its halves right to left (tv_look.py patch_rtl_swap). The
    Arabic page's own covers (with their Arabic names) are drawn right to
    left already. English: every cover is drawn left to right."""
    m = _COVER.search(url or '')
    if not m:
        return False
    if lang() == 'en':
        return True
    held = _LTR.get('names')
    if not held or time.time() - held[0] > 6 * 3600:
        try:
            names = set(_COVER.findall(json.dumps(_site_page('en') or {})))
        except Exception as exc:
            _log('covers: %s' % exc)
            names = set()
        held = (time.time(), names)
        _LTR['names'] = held
    return m.group(1) in held[1]


def kit_tiles(row_id):
    """A collection (a kit: TV Networks, Documentaries) as cover cards for a Home
    collection row (v5.10.505), each opening its list; [] when it is a list."""
    owner = rows_by_id(page()).get(str(row_id or '')) or {}
    members = kit_members(row_id)
    if not members:
        return []
    from urllib.parse import urlencode
    tiles = []
    missing = []
    for full in members:
        first = (full.get('items') or [{}])[0] or {}
        wall = _posters(full)
        if not wall:
            missing.append(full['id'])
        network = NETWORK_ID.match(str(full.get('id') or ''))
        # v5.10.612: a list with a logo of its own (Dex Hub's FEL 7, Full Disc) shows it in the hero
        logo = network_logo(network.group(1)) if network else str(full.get('logo') or '')
        cover = full.get('cover') or first.get('backdrop') or first.get('poster') or ''
        path = 'plugin://plugin.video.dexhub/?' + urlencode({'action': 'dexworld_row', 'id': full['id'],
                                                             'title': full.get('title') or ''})
        # catalog_node: OK opens the list as a grid; catalog_banner: drawn as its
        # cover, not as the catalog folders' icon card (blank for these)
        tiles.append({'kind': 'folder', 'catalog_node': True, 'catalog_banner': True, 'folder': True, 'path': path,
                      'label': full.get('title') or '', 'title': full.get('title') or '',
                      'hide_title': bool(full.get('cover')), 'shape': 'landscape',
                      'cover_ltr': ltr_cover(full.get('cover') or ''),
                      'poster': first.get('poster') or cover, 'landscape': cover,
                      'fanart': first.get('backdrop') or cover, 'clearlogo': logo,
                      'group_title': owner.get('title') or '', 'group_fanart': '',
                      # OK opens this card's list with its posters behind the page.
                      'wall': wall, 'fold_url': fold_url(row_id, full['id'], full.get('title') or ''),
                      'plot': full.get('desc') or full.get('meta') or '', 'menu': []})
    if missing:
        _warm(missing)
    return tiles


def spec_of(row):
    """A bar section's catalog for a block (bar_sections spec)."""
    style = 'ranked' if row.get('style') == 'ranked' else ('landscape' if row.get('kind') == 'kit' or row.get('members') else '')
    return {'key': 'dexworld:%s' % row.get('id'), 'title': row.get('title') or '', 'sub': 'DexWorld',
            'shape': 'poster', 'style': style,
            'params': {'action': 'dexworld_row', 'id': row.get('id') or '', 'title': row.get('title') or ''}}


def add_to_section(rows, name=None, slot=None, icon=''):
    """Adds blocks to a section of the bar (an own section, made when slot is None). Returns its name or ''."""
    from . import bar_sections as B
    data = B.read()
    custom = data.get('custom') or []
    if slot is None:
        if len(custom) >= len(B.CUSTOM):
            return ''
        custom.append({'name': name or 'DexWorld', 'icon': icon or 'discover', 'rows': []})
        slot = len(custom) - 1
    section = custom[slot]
    have = set(spec.get('key') for spec in section.get('rows') or [])
    added = 0
    for row in rows:
        spec = spec_of(row)
        if spec['key'] in have:
            continue
        section.setdefault('rows', []).append(spec)
        have.add(spec['key'])
        added += 1
    section['rows'] = (section.get('rows') or [])[:B.MAX_ROWS]
    data['custom'] = custom
    B.write(data)
    B._republish(slot)
    return section.get('name') or ''
