# -*- coding: utf-8 -*-
"""v5.10.694: what DexWorld's page is made of, after Dex Hub for Apple TV (DexHub/DexWorld): its parts, each a
large door with a scene of its own, and what a list is about (a face, a brand, a country, a decade), read from
its id. Nothing of Kodi here but the pictures asked of TMDb (`picture`)."""
import re

COUNTRIES = {'french-movies': 'FR', 'korean-movies': 'KR', 'indian-movies': 'IN', 'italy': 'IT', 'spain': 'ES', 'germany': 'DE', 'japan': 'JP',
             'iran': 'IR', 'mexico': 'MX', 'brazil': 'BR', 'china': 'CN', 'turkey': 'TR', 'korean-series': 'KR', 'chinese-dramas': 'CN',
             'japanese-dramas': 'JP', 'turkish-series': 'TR', 'egyptian-series': 'EG'}
MARKS = (('dxk-actor-', 'person'), ('dxk-director-', 'person'), ('dxk-studio-', 'company'), ('dxk-kids-company-', 'company'),
         ('dxk-net-', 'network'), ('dxk-kids-network-', 'network'))
# id, sign, light, scene, name, line
HALLS = (
    ('now', 'time', 'B45309', 'titles', ('حسب وقتك', 'Right now'), ('يتغير مع الساعة واليوم والجو عندك.', 'Changes with your hour, day and weather.')),
    ('arabic', 'arab', '9C8256', 'titles', ('العربي', 'Arabic'), ('خليجي ومصري وشامي وتركي، وأفلامنا.', 'Gulf, Egyptian, Levantine and Turkish series, and Arabic films.')),
    ('platforms', 'tv', '7C2D12', 'brands', ('المنصات', 'Platforms'), ('كل منصة واستوديو بشعاره: شاهد ونتفليكس ومارفل وغيرها.', 'Every platform and studio by its logo: Netflix, HBO, Shahid and more.')),
    ('top10', 'cup', '9F1239', 'top', ('توب 10', 'Top 10'), ('الأكثر مشاهدة الحين في كل منصة.', 'What each platform watches most now.')),
    ('world', 'world', '0F766E', 'titles', ('هوليوود والعالم', 'Hollywood and the world'), ('رائج الأسبوع والأعلى تقييمًا، وسينما كل بلد.', "This week's most watched, the best rated, and each country's cinema.")),
    ('asia', 'asia', 'BE185D', 'titles', ('آسيا والأنمي', 'Asia and anime'), ('الكوري والياباني والصيني والهندي، وأقوى الأنمي.', 'Korean, Japanese, Chinese and Indian, and the best of anime.')),
    ('stars', 'people', '6D28D9', 'faces', ('النجوم', 'Stars'), ('اختر ممثلك أو مخرجك، وتجيك أعماله كلها.', 'Pick a face and get all they made.')),
    ('moods', 'mood', '8A4B2A', 'tiles', ('على مزاجك', 'By mood'), ('مزاج ونوع وعقد، من الخمسينات لليوم.', 'Mood, genre and decade, from the fifties to today.')),
    ('lists', 'toprated', '57534E', 'wall', ('القوائم المشهورة', 'Famous lists'), ('قوائم IMDb وTrakt والنقاد، والأوسكار.', 'IMDb, Rotten Tomatoes, Trakt, MDBList and the Oscars.')),
    ('discs', 'disc', '334E4A', 'titles', ('الأقراص وFEL', 'Discs and FEL'), ('أفضل صورة ممكنة: دولبي فيجن بالطبقة الكاملة، وأقراص كاملة.', 'The best picture there is: Dolby Vision with its full layer, and whole discs.')),
    ('family', 'family', '15803D', 'titles', ('العائلة', 'Family'), ('ديزني ودريم ووركس، والطبيعة والتاريخ، وبرامج الواقع.', 'Disney and DreamWorks, nature and history, and reality shows.')),
)
# the rows under the doors: a taste of each part
FIRST = ('b:dexworld-trending-movies', 'k:platforms', 'b:dexworld-trending-series', 'k:top10', 'k:actors', 'b:dexworld-gulf-series', 'k:moods',
         'k:decades', 'k:world-cinema', 'k:trakt-famous')
OWN = ('k:dexhub-now', 'k:arabic', 'k:asia-anime', 'k:dexhub-av')       # a door's very self


def subject(row_id, logo=''):
    """('person'|'company'|'network', number), ('brand', logo), ('country', code), ('decade', year) or ('list', '')."""
    name = str(row_id or '')
    name = name[2:] if name.startswith('b:') else name
    for start, kind in MARKS:
        if name.startswith(start) and name[len(start):].isdigit():
            return kind, name[len(start):]
    if 'image.tmdb.org' in str(logo or ''):         # the site's own marks are words of its making
        return 'brand', logo
    if name == 'dexworld-90s-movies':
        return 'decade', '1990'
    found = re.match(r'dxk-decade-(\d{4})', name)
    if found:
        return 'decade', found.group(1)
    code = COUNTRIES.get(re.sub(r'^(dxk-world-|dexworld-)', '', name))
    return ('country', code) if code else ('list', '')


def light(logo):
    """TMDb draws a logo in light greys for a dark ground, so that all of them stand together."""
    logo = str(logo or '')
    if 'image.tmdb.org' not in logo or logo.endswith('.svg'):
        return '' if logo.endswith('.svg') else logo
    return 'https://image.tmdb.org/t/p/w300_filter(negate,000,666)/' + logo.rsplit('/', 1)[-1]


def says_more(row_id):
    """A platform's Top 10, which its logo alone does not name."""
    return 'top-10' in str(row_id or '')


def one_of(row_id, pictures):
    """Lists share their best known titles, so each takes one of its first four by its own name."""
    pictures = [one for one in pictures if one][:4]
    total = 0
    for letter in str(row_id or ''):
        total = (total * 31 + ord(letter)) & 0xFFFF
    return pictures[total % len(pictures)] if pictures else ''


def halls(data):
    """[{'id', 'sign', 'tint', 'scene', 'title', 'about', 'rows'}], its name and line as (Arabic, English): the parts the page has rows for."""
    rows = data.get('rows') or []
    known = dict((row.get('id'), row) for row in rows)
    blocks = [row for row in rows if row.get('kind') != 'kit']

    def kits(*ids):
        return [known['k:' + one] for one in ids if known.get('k:' + one)]

    def lists(*filters):
        return [row for row in blocks if any(one in (row.get('cats') or []) for one in filters)]

    ranked = [row for row in lists('streaming') if row.get('style') == 'ranked']
    discs = [known[one] for one in ('b:dexhub-fel7', 'b:dexhub-fulldisc', 'b:local-fulldisc', 'b:local-fel7') if known.get(one)]
    has = {
        'now': [{'id': one.get('id'), 'title': one.get('title')} for one in (known.get('k:dexhub-now') or {}).get('members') or []],
        'arabic': lists('arabic'),
        'platforms': kits('platforms', 'studios', 'networks') + [row for row in lists('streaming') if row not in ranked],
        'top10': ranked,
        'world': [row for row in lists('world') if row.get('main')] + kits('world-cinema', 'true-movies', 'true-series'),
        'asia': lists('anime', 'asia'),
        'stars': kits('actors', 'directors'),
        'moods': kits('moods', 'genres', 'decades'),
        'lists': kits('trakt-famous', 'mdblist-picks') + lists('lists'),
        'discs': discs + kits('dexhub-fel7', 'dexhub-fulldisc'),
        'family': kits('kids', 'documentaries', 'reality') + [row for row in lists('collection') if 'dexhub-' not in str(row.get('id'))],
    }
    return [{'id': hid, 'sign': sign, 'tint': tint, 'scene': scene, 'title': title, 'about': about, 'rows': has[hid]}
            for hid, sign, tint, scene, title, about in HALLS if has[hid]]


def under(data, parts=None):
    """The rows under the doors: a taste of each part, then, in the site's order, what no part holds."""
    rows = data.get('rows') or []
    known = dict((row.get('id'), row) for row in rows)
    held = set(row.get('id') for part in (halls(data) if parts is None else parts) for row in part['rows'])
    return [known[one] for one in FIRST if known.get(one)] + [
        row for row in rows if row.get('main') and row.get('id') not in held and row.get('id') not in FIRST and row.get('id') not in OWN]


def picture(kind, number):
    """A face or a brand's logo, asked of TMDb once and kept a month ('' when there is none)."""
    from .. import tmdb_direct as T
    key = 'dh_dexworld_%s_%s' % (kind, number)
    known = T._cache_get(key)
    if known is None:
        try:
            raw = T._request('/%s/%s' % (kind, number), {}, timeout=8, max_attempts=1) or {}
        except Exception:
            return ''
        if 'id' not in raw:
            return ''
        known = {'p': raw.get('profile_path') or raw.get('logo_path') or ''}
        T._cache_set(key, known, 30 * 86400 if known['p'] else 3 * 86400)
    path = known.get('p') or ''
    if not path:
        return ''
    return 'https://image.tmdb.org/t/p/h632' + path if kind == 'person' else light('https://image.tmdb.org/t/p/w300' + path)
