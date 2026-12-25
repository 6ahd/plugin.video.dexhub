# -*- coding: utf-8 -*-
"""Ratings with their logos for the Home hero and the title page (v5.10.105).

Sources, cheapest first: TMDb Helper's cache (the MDbList, OMDb, Trakt and
TMDb ratings it already fetched for the title), Dex Hub's own MDbList memory,
and only when asked (the title under the cursor, or an opened title page) and
an MDbList key is set, one MDbList request. Values are display strings in
the same scales as the sources window: IMDb, TMDb, Trakt and MAL out of 10,
Letterboxd out of 5, Rotten Tomatoes, Metacritic and MDbList out of 100.

v5.10.107: each source shows its own logo (resources/media/ratings, drawn by
gen_ratings.py): TMDb's score the way TMDb draws it, a ring around the
percentage; Rotten Tomatoes a fresh tomato or a green splat and a full or a
spilled popcorn bucket, as Rotten Tomatoes does (60% and up is fresh);
Metacritic its score in a green, yellow or red box; Trakt as a percentage.
"""

ORDER = ('imdb', 'tmdb', 'rt_crit', 'rt_aud', 'metacritic', 'trakt', 'letterboxd', 'mdblist', 'mal')
LIMIT = 6
# v5.10.334: the names in the picker of the ratings shown
NAMES = {'imdb': 'IMDb', 'tmdb': 'TMDb', 'rt_crit': 'Rotten Tomatoes', 'rt_aud': 'Popcornmeter',
         'metacritic': 'Metacritic', 'trakt': 'Trakt', 'letterboxd': 'Letterboxd', 'mdblist': 'MDBList',
         'mal': 'MyAnimeList'}
# v5.10.562: the Aura sources page's ratings row (740 px, 10 px apart): each
# chip's width there (tools/make_halo_picker.py draws the same numbers). A chip
# that would not fit whole is left out, not cut in half at the panel's edge.
ROW_CHIPS = {'imdb': 136, 'tmdb': 124, 'rt_crit': 146, 'rt_aud': 146, 'metacritic': 114,
             'trakt': 146, 'letterboxd': 132, 'mdblist': 114, 'mal': 136}
ROW_ROOM, ROW_GAP = 740, 10


def row_fit(values, prefix='dexhub.rating.'):
    """The ratings (of those with a value, in ORDER) whose chips fit the row whole."""
    fit, used = [], 0
    for key in ORDER:
        if not values.get(prefix + key):
            continue
        need = ROW_CHIPS[key] + (ROW_GAP if fit else 0)
        if used + need > ROW_ROOM:
            break
        fit.append(key)
        used += need
    return fit


def chosen(saved=None):
    """v5.10.334: the ratings the user shows, in ORDER (all of them when the
    setting is empty or names none we know)."""
    if saved is None:
        try:
            from ..settings_cache import cached_addon
            saved = cached_addon().getSetting('ratings_shown')
        except Exception:
            saved = ''
    keys = [k for k in ORDER if k in str(saved or '').split(',')]
    return keys or list(ORDER)


# v5.10.481: where each rating comes from. Without a key Dex Hub reaches IMDb,
# TMDb, Trakt and MyAnimeList; the rest come from MDBList (its API key, Dex
# Hub's or TMDb Helper's), Rotten Tomatoes and Metacritic also from OMDb (TMDb
# Helper's key). The picker says so, or every source looks promised.
NEEDS_MDBLIST = ('rt_crit', 'rt_aud', 'metacritic', 'letterboxd', 'mdblist')
OMDB_TOO = ('rt_crit', 'metacritic')


def _needs(key, tr):
    if key == 'mal':
        return '  ·  ' + tr('للأنمي بس')
    if key not in NEEDS_MDBLIST:
        return ''
    try:
        from .. import mdblist
        if mdblist.ratings_key() or (key in OMDB_TOO and _helper_key('omdb_apikey')):
            return ''
    except Exception:
        return ''
    return '  ·  ' + tr('يحتاج مفتاح MDBList')


def pick(tr=None):
    """The picker (the Control Centre): any of the nine, at least one."""
    import xbmcgui
    tr = tr or (lambda text: text)
    current = chosen()
    picked = xbmcgui.Dialog().multiselect(tr('التقييمات الظاهرة'), [NAMES[k] + _needs(k, tr) for k in ORDER],
                                          preselect=[i for i, k in enumerate(ORDER) if k in current])
    if picked is None:
        return False
    keys = [ORDER[i] for i in picked]
    value = '' if not keys or len(keys) == len(ORDER) else ','.join(keys)
    import xbmcaddon
    from ..settings_cache import invalidate
    xbmcaddon.Addon().setSetting('ratings_shown', value)
    invalidate()
    return True
PERCENT = ('rt_crit', 'rt_aud')
FRESH = 60
# Metacritic's own bands: 61 and up green, 40 to 60 yellow, below 40 red
MC_COLORS = ((61, 'FF66CC33'), (40, 'FFFFCC33'), (0, 'FFFF3B30'))


def collect(tmdb_id='', imdb_id='', media_type='movie', network=False, full=False):
    """{key: value} for the title, in ORDER, from the sources above.
    ``full`` (v5.10.481, the sources page): MDBList is asked even when three
    ratings are known already, for Rotten Tomatoes, Metacritic and the rest."""
    from ..ui_preferences import enabled
    if not enabled('metadata_badges'):
        return {}
    tmdb_id = str(tmdb_id or '').strip()
    imdb_id = str(imdb_id or '').strip()
    if not (tmdb_id or imdb_id):
        return {}
    found = {}
    try:
        from .. import tmdbhelper
        found.update(tmdbhelper.get_ratings_from_db(
            tmdb_id=tmdb_id, imdb_id=imdb_id, media_type=media_type) or {})
    except Exception:
        pass
    try:
        from .. import mdblist
        extra = mdblist.cached_ratings(imdb_id=imdb_id, media_type=media_type, tmdb_id=tmdb_id) or {}
        if not extra and network and (len(found) < 3 or full) and mdblist.ratings_key():
            extra = mdblist.fetch_ratings(imdb_id=imdb_id, media_type=media_type,
                                          tmdb_id=tmdb_id, timeout=6) or {}
        for key, value in extra.items():
            if value and not found.get(key):
                found[key] = value
    except Exception:
        pass
    if network and (len([k for k in ORDER if found.get(k)]) < 4 or not found.get('trakt')):
        try:
            for key, value in free_ratings(tmdb_id=tmdb_id, imdb_id=imdb_id, media_type=media_type,
                                           have=found).items():
                if value and not found.get(key):
                    found[key] = value
        except Exception:
            pass
    return dict((key, str(found[key])) for key in ORDER if found.get(key))


def _number(text):
    try:
        return float(str(text or '').strip().rstrip('%').strip())
    except Exception:
        return None


def props(ratings, prefix='dh.rating.', limit=LIMIT):
    """Window properties: one per rating, the first ``limit`` of ORDER shown,
    and what their logos need (the ring's percentage, fresh or rotten, the
    Metacritic box colour)."""
    ratings = ratings or {}
    # a score the page cannot draw ("N/A") is not shown and takes no place
    allowed = chosen()     # v5.10.334: the ratings the user chose
    shown = [key for key in ORDER if key in allowed and ratings.get(key)
             and _number(ratings[key]) is not None][:limit]
    out = {}
    for key in ORDER:
        value = str(ratings.get(key) or '').strip() if key in shown else ''
        number = _number(value)
        if value and key in PERCENT and not value.endswith('%'):
            value += '%'
        if value and key == 'trakt' and not value.endswith('%'):
            # Trakt shows its score as a percentage
            value = '%d%%' % int(round(number * 10 if number <= 10 else number))
        out[prefix + key] = value
    tmdb = _number(out[prefix + 'tmdb'])
    out[prefix + 'tmdb.pct'] = str(max(0, min(100, int(round(tmdb * 10))))) if tmdb is not None else ''
    for key, fresh_icon, rotten_icon in (('rt_crit', 'rt_fresh.png', 'rt_rotten.png'),
                                         ('rt_aud', 'rt_pop_fresh.png', 'rt_pop_rotten.png')):
        number = _number(out[prefix + key])
        fresh = number is not None and number >= FRESH
        out[prefix + key + '.fresh'] = '1' if fresh else ''
        out[prefix + key + '.icon'] = (fresh_icon if fresh else rotten_icon) if number is not None else ''
    number = _number(out[prefix + 'metacritic'])
    color = ''
    if number is not None:
        color = next((c for floor, c in MC_COLORS if number >= floor), MC_COLORS[-1][1])
        out[prefix + 'metacritic'] = str(int(round(number)))
    out[prefix + 'metacritic.color'] = color
    out[prefix + 'metacritic.dark'] = '1' if color == 'FFFFCC33' else ''
    out[prefix + 'any'] = '1' if shown else ''
    return out


# v5.10.301: ratings without an MDBList key of Dex Hub's own. The Home hero
# showed none for most titles: its only sources were TMDb Helper's local DB
# (titles TMDb Helper had looked up) and MDBList (a key few set). Now, in this
# order, until the row is full: TMDb's own score, IMDb's from Cinemeta (no
# key), and Rotten Tomatoes and Metacritic from OMDb or MDBList with the key
# TMDb Helper already has.
_FREE_CACHE = {}
_FREE_MAX = 500


def _json(url, timeout=4):
    import json as _j
    import urllib.request
    req = urllib.request.Request(url, headers={'User-Agent': 'DexHub (Kodi)', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return _j.loads(response.read(512 * 1024).decode('utf-8', 'replace'))


def _trakt_rating(imdb_id, series):
    """v5.10.448: Trakt's own score, with Dex Hub's app id (no account)."""
    import json as _j
    import urllib.request
    from .. import trakt
    req = urllib.request.Request('https://api.trakt.tv/%s/%s/ratings' % ('shows' if series else 'movies', imdb_id),
                                 headers={'User-Agent': 'DexHub (Kodi)', 'Content-Type': 'application/json',
                                          'trakt-api-version': '2', 'trakt-api-key': trakt.client_id()})
    with urllib.request.urlopen(req, timeout=4) as response:
        data = _j.loads(response.read(64 * 1024).decode('utf-8', 'replace'))
    score, votes = float(data.get('rating') or 0), int(data.get('votes') or 0)
    return '%.1f' % score if score > 0 and votes >= 10 else ''


_JIKAN = {'down': 0.0}


def _mal_rating(details, series):
    """v5.10.448: MyAnimeList's score for Japanese animation, from Jikan (MAL's
    free API), the same title and year (a year apart at most)."""
    import urllib.parse
    genres = [g.get('id') for g in details.get('genres') or []]
    japanese = details.get('original_language') == 'ja' or 'JP' in (details.get('origin_country') or [])
    if 16 not in genres or not japanese:
        return ''
    name = details.get('original_name') or details.get('original_title') or details.get('name') or details.get('title') or ''
    year = str(details.get('first_air_date') or details.get('release_date') or '')[:4]
    if not name or not year.isdigit():
        return ''
    import time
    if time.time() - _JIKAN['down'] < 600:
        return ''                         # it did not answer lately: not asked for 10 minutes
    try:
        data = _json('https://api.jikan.moe/v4/anime?' + urllib.parse.urlencode(
            {'q': name, 'limit': 8, 'type': 'tv' if series else 'movie'}), timeout=5) or {}
    except Exception:
        _JIKAN['down'] = time.time()
        return ''
    for row in data.get('data') or []:
        aired = ((row.get('aired') or {}).get('prop') or {}).get('from') or {}
        first = row.get('year') or aired.get('year')
        if first and abs(int(first) - int(year)) <= 1 and row.get('score'):
            return '%.1f' % float(row['score'])
    return ''


def _helper_key(name):
    try:
        import xbmc
        if not xbmc.getCondVisibility('System.HasAddon(plugin.video.themoviedb.helper)'):
            return ''
        import xbmcaddon
        return (xbmcaddon.Addon('plugin.video.themoviedb.helper').getSetting(name) or '').strip()
    except Exception:
        return ''


def free_ratings(tmdb_id='', imdb_id='', media_type='movie', have=None):
    """{key: value} from the keyless sources (and TMDb Helper's own keys)."""
    have = dict(have or {})
    series = str(media_type or '').lower() in ('series', 'tv', 'tvshow', 'show')
    key = '%s|%s|%s' % ('tv' if series else 'movie', tmdb_id, imdb_id)
    if key in _FREE_CACHE:
        return dict(_FREE_CACHE[key])
    out = {}
    if not imdb_id and tmdb_id:
        try:
            from .. import tmdb_direct
            imdb_id = tmdb_direct.imdb_id_for(tmdb_id, 'tv' if series else 'movie', timeout=4) or ''
        except Exception:
            imdb_id = ''
    details = {}
    if (not have.get('tmdb') or not have.get('mal')) and tmdb_id:
        try:
            from .. import tmdb_direct
            details = tmdb_direct._request('/%s/%s' % ('tv' if series else 'movie', tmdb_id), timeout=4,
                                           max_attempts=1) or {}
            score = float(details.get('vote_average') or 0)
            if not have.get('tmdb') and score > 0 and int(details.get('vote_count') or 0) >= 5:
                out['tmdb'] = '%.1f' % score
        except Exception:
            details = {}
    if not have.get('trakt') and str(imdb_id).startswith('tt'):
        try:
            value = _trakt_rating(imdb_id, series)
            if value:
                out['trakt'] = value
        except Exception:
            pass
    if not have.get('mal') and details:
        try:
            value = _mal_rating(details, series)
            if value:
                out['mal'] = value
        except Exception:
            pass
    if not have.get('imdb') and str(imdb_id).startswith('tt'):
        try:
            meta = (_json('https://v3-cinemeta.strem.io/meta/%s/%s.json'
                          % ('series' if series else 'movie', imdb_id)) or {}).get('meta') or {}
            score = float(str(meta.get('imdbRating') or 0).replace(',', '.') or 0)
            if score > 0:
                out['imdb'] = '%.1f' % score
        except Exception:
            pass
    wants = [k for k in ('rt_crit', 'metacritic', 'imdb') if not have.get(k) and not out.get(k)]
    omdb = _helper_key('omdb_apikey') if wants and str(imdb_id).startswith('tt') else ''
    if omdb:
        try:
            import urllib.parse
            data = _json('https://www.omdbapi.com/?' + urllib.parse.urlencode({'i': imdb_id, 'apikey': omdb})) or {}
            for row in data.get('Ratings') or []:
                source, value = str(row.get('Source') or ''), str(row.get('Value') or '')
                if source == 'Rotten Tomatoes' and value.endswith('%'):
                    out.setdefault('rt_crit', value.rstrip('%'))
                elif source == 'Metacritic' and '/' in value:
                    out.setdefault('metacritic', value.split('/')[0])
            imdb_score = str(data.get('imdbRating') or '')
            if imdb_score and imdb_score != 'N/A':
                out.setdefault('imdb', imdb_score)
        except Exception:
            pass
    if len(_FREE_CACHE) > _FREE_MAX:
        _FREE_CACHE.clear()
    _FREE_CACHE[key] = dict(out)
    return out


# v5.10.636: the title page's Ratings section (one page only), the way Nuvio
# Legacy 2.1 shows it (notasfontes.c, notasui.c): every source's score on one
# 0..100 scale, their average, critics against audience, and a card per
# source with its score as the site writes it, how far it is from the
# average and a bar in the source's colour (a white mark at the average).
# MDBList's own score is an average of the others: shown, never counted.
SECTION_PREFIX = 'dhs.tp.rv.'
SCALE = {'imdb': 10, 'tmdb': 10, 'trakt': 10, 'mal': 10, 'letterboxd': 5,
         'rt_crit': 100, 'rt_aud': 100, 'metacritic': 100, 'mdblist': 100}
CRITICS = ('rt_crit', 'metacritic')
AGGREGATE = ('mdblist',)
# the brand colours (Legacy's table), for the card's corner light and bar
BRAND = {'imdb': 'FFF5C518', 'tmdb': 'FF01B4E4', 'rt_crit': 'FFFA320A', 'rt_aud': 'FFFA320A',
         'metacritic': 'FFFFCC34', 'trakt': 'FFED1C24', 'letterboxd': 'FF40BCF4', 'mdblist': 'FF1FB5A8',
         'mal': 'FF2E51A2'}
# Rotten Tomatoes' own names for its two scores (the full name runs into the value on a card)
CARD_NAMES = dict(NAMES, rt_crit='Tomatometer', rt_aud='Popcornmeter')


def norm100(key, value):
    """A score on 0..100 (0: none). A value above its own scale (5 % slack)
    came as a percentage: read as one (Legacy's nf_norm100)."""
    number = _number(value)
    if number is None or number <= 0:
        return 0
    scale = SCALE.get(key, 100)
    if scale != 100 and number > scale * 1.05:
        return int(min(100, round(number)))
    return int(min(100, int(number * 100.0 / scale + 0.5)))


def _shown_value(key, value, score):
    """The score as its site writes it: percentages for Rotten Tomatoes, TMDb
    and Trakt, Metacritic and MDBList bare, Letterboxd out of 5."""
    number = _number(value)
    if number is None:
        return ''
    scale = SCALE.get(key, 100)
    if key in ('rt_crit', 'rt_aud', 'tmdb', 'trakt') or (scale != 100 and number > scale * 1.05):
        return '%d%%' % score
    if key in ('metacritic', 'mdblist'):
        return '%d' % score
    if key == 'letterboxd':
        return '%.1f/5' % number
    return '%.1f' % number


def _half_up(total, count):
    return (total * 2 + count) // (count * 2)


def summary(ratings):
    """Legacy's nf_resumo: {'n', 'avg', 'low', 'high', 'critics', 'audience', 'diff'}
    over the sources that count (not MDBList's own score); None without any."""
    rows = [(key, norm100(key, (ratings or {}).get(key))) for key in ORDER if key not in AGGREGATE]
    rows = [(key, score) for key, score in rows if score > 0]
    if not rows:
        return None
    crit = [s for k, s in rows if k in CRITICS]
    aud = [s for k, s in rows if k not in CRITICS]
    out = {'n': len(rows), 'avg': _half_up(sum(s for _k, s in rows), len(rows)),
           'low': min(rows, key=lambda r: r[1]), 'high': max(rows, key=lambda r: r[1]),
           'critics': _half_up(sum(crit), len(crit)) if crit else -1,
           'audience': _half_up(sum(aud), len(aud)) if aud else -1}
    out['diff'] = out['audience'] - out['critics'] if crit and aud else None
    return out


def _logo(key, score):
    if key == 'rt_crit':
        return 'dexhub/ratings/%s.png' % ('rt_fresh' if score >= FRESH else 'rt_rotten')
    if key == 'rt_aud':
        return 'dexhub/ratings/%s.png' % ('rt_pop_fresh' if score >= FRESH else 'rt_pop_rotten')
    return 'dexhub/ratings/%s.png' % key


def section(ratings, title_id, tr=None):
    """Window properties for the section (prefix dhs.tp.rv.): its title id
    last of all (the skin shows the section while it names the page's title),
    the summary card's lines and, per source, the card's value, name, logo,
    distance from the average, bar and colour."""
    tr = tr or (lambda ar, en: en)
    P = SECTION_PREFIX
    out = dict((P + name, '') for name in section_keys())
    ratings = ratings or {}
    shown = [key for key in ORDER if norm100(key, ratings.get(key)) > 0]
    if not shown or not title_id:
        return out
    sm = summary(ratings)
    avg = sm['avg'] if sm else 0
    many = bool(sm and sm['n'] > 1)
    for key in shown:
        score = norm100(key, ratings.get(key))
        out[P + key] = _shown_value(key, ratings.get(key), score)
        out[P + key + '.name'] = CARD_NAMES.get(key, key)
        out[P + key + '.logo'] = _logo(key, score)
        out[P + key + '.fill'] = str(max(3, score))
        out[P + key + '.color'] = BRAND.get(key, 'FFFFFFFF')
        out[P + key + '.glow'] = '38' + BRAND.get(key, 'FFFFFFFF')[2:]
        if many and key not in AGGREGATE:
            d = score - avg
            out[P + key + '.diff'] = '+%d' % d if d > 0 else ('−%d' % -d if d < 0 else '0')
            out[P + key + '.tone'] = 'up' if d > 0 else ('down' if d < 0 else 'even')
            out[P + key + '.mark'] = str(max(1, min(99, avg)))
    out[P + 'head'] = tr('التقييمات', 'Ratings')
    if sm:
        out[P + 'avg'] = str(avg)
        out[P + 'of'] = tr('من 100', 'out of 100')
        out[P + 'count'] = (tr('متوسط %d مصادر', 'Average of %d sources') % sm['n'] if many
                            else tr('مصدر واحد بس عنده تقييم', 'Only one source has a score'))
        if sm['diff'] is not None:
            out[P + 'critics'] = str(sm['critics'])
            out[P + 'audience'] = str(sm['audience'])
            out[P + 'critics.label'] = tr('النقاد', 'Critics')
            out[P + 'audience.label'] = tr('الجمهور', 'Audience')
            share = sm['critics'] * 100.0 / max(1, sm['critics'] + sm['audience'])
            out[P + 'split'] = str(int(max(5, min(95, round(share)))))
            gap = abs(sm['diff'])
            if gap <= 3:
                out[P + 'verdict'] = tr('النقاد والجمهور متفقين عليه', 'Critics and audience agree')
            elif sm['diff'] > 0:
                out[P + 'verdict'] = tr('الجمهور أعلى من النقاد بـ %d نقطة',
                                        'The audience rates it %d points higher than critics') % gap
            else:
                out[P + 'verdict'] = tr('النقاد أعلى من الجمهور بـ %d نقطة',
                                        'Critics rate it %d points higher than the audience') % gap
        if many:
            (lk, ls), (hk, hs) = sm['low'], sm['high']
            out[P + 'range'] = tr('الأقل: %s %d  ·  الأعلى: %s %d', 'Lowest: %s %d  ·  Highest: %s %d') % (
                CARD_NAMES.get(lk, lk), ls, CARD_NAMES.get(hk, hk), hs)
    else:
        out[P + 'count'] = tr('بس تقييم MDBList المجمّع وصل، ما فيه شي نقارنه',
                              'Only the MDBList aggregate came; nothing to compare')
    try:
        from ..skinui import rtl_rows
        if rtl_rows.active():
            out.update(_slots(out, shown))
    except Exception:
        pass
    out[P + 'id'] = title_id
    return out


SLOTS, SLOT_COLS = 12, 4
SLOT_PARTS = ('', '.name', '.logo', '.fill', '.color', '.glow', '.diff', '.tone', '.mark')


def _slots(out, shown):
    """v5.10.678: right to left the skin's cards are places (dhs.tp.rv.s0, s1…; tools/rtl_kodi.py), each line's
    first card at its right end; a second line's empty places come first."""
    P = SECTION_PREFIX
    places = []
    for at in range(0, len(shown), SLOT_COLS):
        line = shown[at:at + SLOT_COLS][::-1]
        places += ([None] * (SLOT_COLS - len(line)) if at else []) + line
    slots = {}
    for n in range(SLOTS):
        key = places[n] if n < len(places) else None
        for part in SLOT_PARTS:
            slots['%ss%d%s' % (P, n, part)] = out.get(P + key + part, '') if key else ''
        slots['%ss%d.on' % (P, n)] = '1' if n < len(places) else ''
    return slots


def section_keys():
    """Every property name of the section (without the prefix), to clear them."""
    names = ['id', 'head', 'avg', 'of', 'count', 'critics', 'audience', 'critics.label', 'audience.label',
             'split', 'verdict', 'range']
    for key in ORDER:
        names += [key, key + '.name', key + '.logo', key + '.fill', key + '.color', key + '.glow', key + '.diff',
                  key + '.tone', key + '.mark']
    return names
