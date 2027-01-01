# -*- coding: utf-8 -*-
"""What a country makes (TMDb's Discover by country of origin), for the world map (homeui/world_page.py)."""
import datetime
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from . import profile_scope as _scope
from .discover_feed import english, _row

TTL = 24 * 3600
NOT_SERIES = '10763,10764,10766,10767'          # news, reality, soap, talk
# the countries with the most to watch, for a flight to anywhere
RICH = ('US GB KR JP IN FR ES IT DE TR EG SA MX BR AR CN HK TW TH ID PH AU NZ CA IE DK SE NO FI IS NL BE AT CH PL CZ HU RO GR RU UA IR LB MA TN DZ '
        'JO KW AE SY IQ ZA NG CO CL PE PT VN MY SG PK').split()
_LOCK = threading.Lock()
_PAGES, _COUNTS = {}, {}


def home():
    """The viewer's own country, as the other pages know it."""
    try:
        from . import device_region as R
        return R.chosen() or R.seen()[0] or ('US' if english() else 'SA')
    except Exception:
        return 'US' if english() else 'SA'


def _path():
    return _scope.path('homeui/world.json')


def last():
    try:
        with open(_path(), encoding='utf-8') as handle:
            return str(json.load(handle).get('country') or '')
    except (OSError, ValueError, AttributeError):
        return ''


def keep_last(code):
    if not code:
        return
    try:
        path = _path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w', encoding='utf-8') as handle:
            json.dump({'country': code}, handle)
        os.replace(path + '.tmp', path)
    except OSError:
        pass


def told(count):
    """"12,400", and no more than twenty thousand, where TMDb stops counting."""
    words = format(min(count, 20000), ',')
    return words if count <= 20000 else ('over %s' if english() else 'أكثر من %s') % words


def params(code, order, tv, votes=0, today=None):
    out = {'with_origin_country': code, 'include_adult': 'false', 'sort_by': 'vote_average.desc' if order == 'best' else 'popularity.desc'}
    if tv:
        out['without_genres'] = NOT_SERIES
    if votes:
        out['vote_count.gte'] = votes
    if order == 'fresh':
        today = today or datetime.date.today()
        date = 'first_air_date' if tv else 'primary_release_date'
        out[date + '.gte'] = (today - datetime.timedelta(days=365)).isoformat()
        out[date + '.lte'] = today.isoformat()
    return out


def _ask(code, order, tv):
    """(rows, how many there are); None when TMDb did not answer."""
    from . import tmdb_direct as T
    # a country with few votes has its best ones too
    floors = (200, 30, 5) if order == 'best' else (0,)
    for votes in floors:
        question = dict(params(code, order, tv, votes), language='en-US' if english() else 'ar-SA')
        raw = T._request('/discover/%s' % ('tv' if tv else 'movie'), question, timeout=8, max_attempts=2)
        if not isinstance(raw, dict) or 'results' not in raw:
            return None
        rows = [row for row in (_row(item, 'series' if tv else 'movie') for item in raw['results']) if row]
        if len(rows) >= 8 or votes == floors[-1]:
            return rows, int(raw.get('total_results') or 0)


def _key(code, order, media):
    return 'world1:%s:%s:%s:%s' % (code, order, media, 'en' if english() else 'ar')


def kept(code, order, media):
    """The page as it was read before, or None."""
    key = _key(code, order, media)
    with _LOCK:
        page = _PAGES.get(key)
    if page is None:
        from . import tmdb_direct as T
        page = T._cache_get(key)
        if not isinstance(page, dict) or 'rows' not in page:
            return None
        with _LOCK:
            _PAGES[key] = page
    if page.get('counts'):
        _COUNTS[code] = tuple(page['counts'])
    return page


def page(code, order, media):
    """{'rows', 'counts'}: films and series in turn; None when TMDb did not answer."""
    from . import tmdb_direct as T
    kinds = {'all': (False, True), 'movie': (False,), 'series': (True,)}[media]
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(lambda tv: _ask(code, order, tv), kinds))
    except Exception:
        return None
    if any(answer is None for answer in answers):
        return None
    rows, lists = [], [answer[0] for answer in answers]
    for n in range(max(len(one) for one in lists)):
        rows += [one[n] for one in lists if n < len(one)]
    out = {'rows': rows}
    if order == 'popular' and media == 'all':
        out['counts'] = [answers[0][1], answers[1][1]]
        _COUNTS[code] = tuple(out['counts'])
    key = _key(code, order, media)
    with _LOCK:
        _PAGES[key] = out
    T._cache_set(key, out, TTL if rows else 1800)
    return out


def counts(code):
    return _COUNTS.get(code) or (None, None)
