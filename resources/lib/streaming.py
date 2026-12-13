# -*- coding: utf-8 -*-
"""v5.10.657: a page for each streaming service (Netflix, Prime Video, Disney+...).

Its films and series on that service in the viewer's region (TMDb's "where to
watch", JustWatch's data), its own productions (TMDb's network), the newest, the
best rated and its genres, as sections of the collection page (with its Films /
Series switch). A service TMDb does not list in the region is read from the US.

A section is the route ``{'action': 'tmdb_titles', 'mode': 'provider', 'id': key,
'media': 'movie'|'series', 'sort', 'genre', 'when'}`` (plugin.tmdb_titles_view)
or, for its own productions, the network route DexWorld already uses."""

import json
import os
import time

# key: (name, TMDb provider ids ('|': any of them), TMDb network (its own series), its colour)
SERVICES = (
    ('netflix', 'Netflix', '8', '213', 'E50914'),
    ('prime', 'Prime Video', '9|119', '1024', '00A8E1'),
    ('disney', 'Disney+', '337', '2739', '113CCF'),
    ('apple', 'Apple TV+', '350', '2552', 'A2AAAD'),
    ('max', 'HBO Max', '1899|384', '3186', '5822B4'),
    ('shahid', 'Shahid', '1715', '', '22B573'),
    ('osn', 'OSN+', '629', '', 'D4AF37'),
    ('paramount', 'Paramount+', '531|582', '4330', '0064FF'),
    ('starzplay', 'STARZPLAY', '630', '', '1E90FF'),
    ('crunchyroll', 'Crunchyroll', '283', '1112', 'F47521'),
)
BY_KEY = dict((s[0], s) for s in SERVICES)
# DexWorld's cards: its networks (b:dxk-net-<network>) and its platform lists
BY_NETWORK = dict((s[3], s[0]) for s in SERVICES if s[3])
BY_NETWORK['49'] = 'max'                    # HBO's own series: the HBO Max page
# v5.10.663: the networks of a service's own series ('|': any of them; HBO's own are HBO Max's)
OWN_NETWORKS = {'max': '3186|49'}
# a service whose new episodes are other networks' (anime simulcasts): on the air by where to watch
AIRING_BY_PROVIDER = ('crunchyroll',)
DEXWORLD_PLATFORMS = {'b:dexworld-netflix-series': 'netflix', 'b:dexworld-hbo-series': 'max',
                      'b:dexworld-apple-series': 'apple', 'b:dexworld-disney-series': 'disney',
                      'b:dexworld-prime-series': 'prime', 'b:dexworld-shahid-series': 'shahid'}

# (media, sort, genre, when, Arabic, English): the page's sections in order; the
# first twelve are on the page, the rest under "More catalogs"
SECTIONS = (
    ('movie', 'popular', '', '', 'الأفلام الأشهر', 'Popular films'),
    ('series', 'popular', '', '', 'المسلسلات الأشهر', 'Popular series'),
    ('movie', 'new', '', '', 'أفلام جديدة', 'New films'),
    ('series', 'new', '', '', 'مسلسلات جديدة', 'New series'),
    ('series', '', '', 'airing', 'مسلسلات تُعرض الآن', 'Series on the air'),
    ('movie', 'rated', '', '', 'أعلى الأفلام تقييماً', 'Top rated films'),
    ('series', 'rated', '', '', 'أعلى المسلسلات تقييماً', 'Top rated series'),
    ('movie', '', '28', '', 'أفلام أكشن', 'Action films'),
    ('movie', '', '35', '', 'أفلام كوميدي', 'Comedy films'),
    ('series', '', '18', '', 'مسلسلات دراما', 'Drama series'),
    ('series', '', '80', '', 'مسلسلات جريمة', 'Crime series'),
    ('movie', '', '27', '', 'أفلام رعب', 'Horror films'),
    ('movie', '', '878', '', 'أفلام خيال علمي', 'Sci-fi films'),
    ('series', '', '10765', '', 'مسلسلات خيال علمي وفانتازيا', 'Sci-fi and fantasy series'),
    ('movie', '', '16', '', 'أفلام رسوم متحركة', 'Animated films'),
    ('series', '', '16', '', 'مسلسلات رسوم متحركة', 'Animated series'),
    ('series', '', '99', '', 'مسلسلات وثائقية', 'Documentary series'),
    ('series', '', '10762', '', 'للأطفال', 'For kids'),
)
LISTS_TTL = 7 * 86400
ARABIC_NAMES = {'shahid': 'شاهد'}


def name_of(key):
    service = BY_KEY.get(key)
    if not service:
        return key
    return service[1] if _english() else ARABIC_NAMES.get(key, service[1])


def _english():
    try:
        from . import dexworld
        return dexworld.lang() == 'en'
    except Exception:
        return False


def _t(ar, en):
    return en if _english() else ar


def _log(text):
    try:
        import xbmc
        xbmc.log('[DexHub] streaming: %s' % text, xbmc.LOGINFO)
    except Exception:
        pass


def _folder():
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/streaming/')
    except Exception:
        path = os.path.join(os.path.expanduser('~'), '.dexhub-streaming')
    os.makedirs(path, exist_ok=True)
    return path


def home_region():
    """The viewer's two-letter region (the screensaver's setting, else Kodi's
    region, else SA in Arabic and US in English)."""
    try:
        import xbmcaddon
        value = (xbmcaddon.Addon('plugin.video.dexhub').getSetting('screensaver_region') or '').strip().upper()
    except Exception:
        value = ''
    if len(value) == 2:
        return value
    try:
        import xbmc
        code = (xbmc.getRegion('locale') or '').split('_')[-1].upper()
        if len(code) == 2 and code.isalpha():
            return code
    except Exception:
        pass
    return 'US' if _english() else 'SA'


def _listed(region):
    """{provider id} TMDb lists in ``region`` (films and series, kept a week); None unknown."""
    path = os.path.join(_folder(), 'providers_%s.json' % region)
    try:
        with open(path, encoding='utf-8') as handle:
            held = json.load(handle)
        if time.time() - float(held.get('at') or 0) < LISTS_TTL:
            return set(held.get('ids') or [])
    except Exception:
        pass
    from . import tmdb_direct as T
    ids = set()
    for kind in ('movie', 'tv'):
        data = T._request('/watch/providers/%s' % kind, {'watch_region': region}, timeout=6, max_attempts=2) or {}
        ids.update(str(r.get('provider_id')) for r in data.get('results') or [] if r.get('provider_id'))
    if not ids:
        return None
    try:
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'at': time.time(), 'ids': sorted(ids)}, handle)
    except Exception:
        pass
    return ids


def region_for(key):
    """The region the service's titles are read in: the viewer's when TMDb lists
    the service there, else the US."""
    service = BY_KEY.get(key)
    region = home_region()
    if not service or region == 'US':
        return region
    listed = _listed(region)
    if listed is None or listed & set(service[2].split('|')):
        return region
    return 'US'


def discover_query(key):
    """The part of a /discover query that keeps it to the service ({} unknown)."""
    service = BY_KEY.get(str(key or ''))
    if not service:
        return {}
    return {'with_watch_providers': service[2], 'watch_region': region_for(service[0]),
            'with_watch_monetization_types': 'flatrate|free|ads'}


def logo(key):
    """The service's wide logo (its network's, as DexWorld shows it), else ''."""
    service = BY_KEY.get(key)
    if not service or not service[3]:
        return ''
    try:
        from . import dexworld
        return dexworld.network_logo(service[3], True)
    except Exception:
        return ''


def icon(key):
    """The service's square icon from TMDb ('' unknown; kept a week)."""
    service = BY_KEY.get(key)
    if not service:
        return ''
    path = os.path.join(_folder(), 'icons.json')
    try:
        with open(path, encoding='utf-8') as handle:
            held = json.load(handle)
    except Exception:
        held = {}
    if time.time() - float(held.get('at') or 0) < LISTS_TTL and key in held.get('icons', {}):
        return held['icons'][key]
    from . import tmdb_direct as T
    icons = {}
    for kind in ('tv', 'movie'):
        data = T._request('/watch/providers/%s' % kind, {'watch_region': 'US'}, timeout=6, max_attempts=2) or {}
        for row in data.get('results') or []:
            icons.setdefault(str(row.get('provider_id')), row.get('logo_path') or '')
        for region in ('SA', 'AE'):
            data = T._request('/watch/providers/%s' % kind, {'watch_region': region}, timeout=6, max_attempts=2) or {}
            for row in data.get('results') or []:
                icons.setdefault(str(row.get('provider_id')), row.get('logo_path') or '')
    out = {}
    for s in SERVICES:
        found = next((icons[i] for i in s[2].split('|') if icons.get(i)), '')
        out[s[0]] = ('https://image.tmdb.org/t/p/w300%s' % found) if found else ''
    try:
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'at': time.time(), 'icons': out}, handle)
    except Exception:
        pass
    return out.get(key, '')


def sources(key):
    """[(key, section title, subtitle, route)] of the service's page; [] unknown."""
    service = BY_KEY.get(str(key or ''))
    if not service:
        return []
    key, _ids, network = service[0], service[2], service[3]
    network = OWN_NETWORKS.get(key, network)
    name = name_of(key)
    out = []
    if network:
        out.append(('svc:%s:own' % key, _t('إنتاجات %s', '%s originals') % name, name,
                    {'action': 'tmdb_titles', 'mode': 'network', 'id': network, 'media': 'series', 'name': name}))
    for media, sort, genre, when, ar, en in SECTIONS:
        route = {'action': 'tmdb_titles', 'mode': 'provider', 'id': key, 'media': media, 'name': name}
        if when == 'airing' and network and key not in AIRING_BY_PROVIDER:
            # v5.10.663: "on the air" by where to watch was any series with an episode
            # this week and an old season on the service (NCIS, Law & Order on Netflix);
            # the service's own series are the ones whose new episodes come out on it
            route = {'action': 'tmdb_titles', 'mode': 'network', 'id': network, 'media': 'series', 'name': name}
        for k, v in (('sort', sort), ('genre', genre), ('when', when)):
            if v and v != 'popular':
                route[k] = v
        out.append(('svc:%s:%s:%s:%s:%s' % (key, media, sort, genre, when), _t(ar, en), name, route))
    return out


def media_of(route):
    return route.get('media') or ''


def page_url(key):
    from urllib.parse import urlencode
    service = BY_KEY.get(key)
    return 'plugin://plugin.video.dexhub/?' + urlencode({'action': 'skin_fold', 'svc': key, 't': name_of(key)})


def wall(key, limit=8):
    """Backdrops of the service's most popular titles, for the page's wall."""
    from . import tmdb_direct as T
    query = dict(discover_query(key), sort_by='popularity.desc', page='1')
    if not query.get('with_watch_providers'):
        return []
    cache_key = 'dh-svc-wall1:%s:%s' % (key, query['watch_region'])
    held = T._cache_get(cache_key)
    if held is None:
        found = []
        for kind in ('tv', 'movie'):
            data = T._request('/discover/%s' % kind, query, timeout=6, max_attempts=2) or {}
            found += ['https://image.tmdb.org/t/p/w780%s' % r['backdrop_path']
                      for r in data.get('results') or [] if r.get('backdrop_path')][:limit // 2]
        held = found
        T._cache_set(cache_key, held, 24 * 3600 if held else 600)
    return list(held)[:limit]
