# -*- coding: utf-8 -*-
"""Sport on the Live TV page (v5.10.453).

The games and tables come from ESPN's public scoreboards. Where a game is on
comes from the guide of the channels in Dex Hub itself (DexWorld, Stremio's
TV add-ons, M3U, Xtream; never Kodi's PVR): only sport groups and channels are
read, and the result is kept for three hours in homeui/sport_guide.json. A channel is "sure"
when the guide names both teams, "likely" with one team at the right time, and
"maybe" with only the competition at the right time.

Followed teams and leagues and the reminders are in homeui/sport.json.
"""
import datetime
import json
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from . import profile_scope as _scope

ESPN = 'https://site.api.espn.com/apis/site/v2/sports/'
ESPN_TABLE = 'https://site.api.espn.com/apis/v2/sports/'
# v5.10.542: Arab leagues ESPN does not have. v5.10.657: from LiveScore's public app
# feed (FotMob's answers every request with 401 since it signs them). Not an official
# API either: it can change or stop, and a failed read leaves the last games on the page
LIVESCORE = 'https://prod-public-api.livescore.com/v1/api/app/'
LIVESCORE_LOGO = 'https://lsm-static-prod.livescore.com/medium/%s'
GUIDE_TTL = 3 * 3600.0
GUIDE_BUDGET = 45.0
MAX_CHANNELS = 60
LEAD, TAIL = 45 * 60, 150 * 60
REMIND_BEFORE = 5 * 60
SURE, LIKELY, MAYBE = 3, 2, 1

# key, ESPN path, Arabic, English, the words a guide may use
LEAGUES = (
    ('ksa.1', 'soccer/ksa.1', 'دوري روشن السعودي', 'Saudi Pro League', ('دوري روشن', 'الدوري السعودي', 'roshn', 'saudi pro league')),
    ('ksa.kings.cup', 'soccer/ksa.kings.cup', 'كأس الملك', "King's Cup", ('كأس الملك', 'kings cup', "king's cup")),
    ('afc.champions', 'soccer/afc.champions', 'دوري أبطال آسيا', 'AFC Champions League', ('أبطال آسيا', 'afc champions')),
    ('afc.cup', 'soccer/afc.cup', 'دوري أبطال آسيا 2', 'AFC Champions League Two', ('أبطال آسيا 2', 'afc champions league two')),
    ('caf.champions', 'soccer/caf.champions', 'دوري أبطال أفريقيا', 'CAF Champions League', ('أبطال أفريقيا', 'caf champions league')),
    ('caf.confed', 'soccer/caf.confed', 'كأس الكونفدرالية الأفريقية', 'CAF Confederation Cup', ('الكونفدرالية', 'caf confederation')),
    ('fm.ksa2', 'livescore/saudi-arabia/division-1', 'دوري يلو', 'Saudi First Division', ('دوري يلو', 'saudi first division')),
    ('fm.egy', 'livescore/egypt/premier-league', 'الدوري المصري', 'Egyptian Premier League', ('الدوري المصري', 'egyptian premier')),
    ('fm.egycup', 'livescore/egypt/cup', 'كأس مصر', 'Egypt Cup', ('كأس مصر', 'egypt cup')),
    ('fm.uae', 'livescore/united-arab-emirates/uae-league', 'دوري أدنوك الإماراتي', 'UAE Pro League', ('الدوري الإماراتي', 'دوري أدنوك', 'uae pro league')),
    ('fm.qat', 'livescore/qatar/qatar-stars-league', 'دوري نجوم قطر', 'Qatar Stars League', ('دوري نجوم قطر', 'qatar stars')),
    ('fm.kuw', 'livescore/kuwait/premier-league', 'الدوري الكويتي', 'Kuwait Premier League', ('الدوري الكويتي', 'kuwait premier')),
    ('fm.irq', 'livescore/iraq/iraq-stars-league', 'دوري نجوم العراق', 'Iraq Stars League', ('دوري نجوم العراق', 'iraq stars')),
    ('fm.mar', 'livescore/morocco/botola-pro', 'البطولة المغربية', 'Botola Pro', ('البطولة المغربية', 'botola')),
    ('fm.alg', 'livescore/algeria/ligue-1-2025', 'الدوري الجزائري', 'Algerian Ligue 1', ('الدوري الجزائري', 'algerian ligue')),
    ('fm.tun', 'livescore/tunisia/ligue-i', 'الدوري التونسي', 'Tunisian Ligue 1', ('الدوري التونسي', 'tunisian ligue')),
    ('uefa.champions', 'soccer/uefa.champions', 'دوري أبطال أوروبا', 'Champions League', ('أبطال أوروبا', 'champions league')),
    ('uefa.europa', 'soccer/uefa.europa', 'الدوري الأوروبي', 'Europa League', ('الدوري الأوروبي', 'europa league')),
    ('eng.1', 'soccer/eng.1', 'الدوري الإنجليزي', 'Premier League', ('الدوري الإنجليزي', 'premier league')),
    ('esp.1', 'soccer/esp.1', 'الدوري الإسباني', 'LaLiga', ('الدوري الإسباني', 'laliga', 'la liga')),
    ('ita.1', 'soccer/ita.1', 'الدوري الإيطالي', 'Serie A', ('الدوري الإيطالي', 'serie a')),
    ('ger.1', 'soccer/ger.1', 'الدوري الألماني', 'Bundesliga', ('الدوري الألماني', 'bundesliga')),
    ('fra.1', 'soccer/fra.1', 'الدوري الفرنسي', 'Ligue 1', ('الدوري الفرنسي', 'ligue 1')),
    ('eng.fa', 'soccer/eng.fa', 'كأس الاتحاد الإنجليزي', 'FA Cup', ('كأس الاتحاد الإنجليزي', 'fa cup')),
    ('eng.league_cup', 'soccer/eng.league_cup', 'كأس الرابطة الإنجليزية', 'League Cup', ('كأس الرابطة', 'carabao', 'league cup')),
    ('ita.coppa_italia', 'soccer/ita.coppa_italia', 'كأس إيطاليا', 'Coppa Italia', ('كأس إيطاليا', 'coppa italia')),
    ('esp.copa_del_rey', 'soccer/esp.copa_del_rey', 'كأس ملك إسبانيا', 'Copa del Rey', ('كأس ملك إسبانيا', 'copa del rey')),
    ('fifa.world', 'soccer/fifa.world', 'كأس العالم', 'World Cup', ('كأس العالم', 'world cup')),
    ('nba', 'basketball/nba', 'NBA', 'NBA', ('nba',)),
    ('f1', 'racing/f1', 'الفورمولا 1', 'Formula 1', ('فورمولا', 'formula 1', 'f1')),
    ('ufc', 'mma/ufc', 'UFC', 'UFC', ('ufc',)),
)
LEAGUE_BY_KEY = dict((row[0], row) for row in LEAGUES)
DEFAULT_LEAGUES = ('ksa.1', 'ksa.kings.cup', 'afc.champions', 'afc.cup', 'caf.champions', 'fm.ksa2', 'fm.egy', 'fm.egycup',
                   'fm.uae', 'fm.qat', 'fm.kuw', 'fm.irq', 'fm.mar', 'fm.alg', 'fm.tun', 'uefa.champions', 'uefa.europa', 'eng.1', 'esp.1', 'ita.1',
                   'eng.fa', 'esp.copa_del_rey', 'ita.coppa_italia', 'ger.1', 'fra.1')

TEAMS_AR = {
    # Saudi and the AFC
    'Al Hilal': 'الهلال', 'Al Nassr': 'النصر', 'Al Ittihad': 'الاتحاد', 'Al Ahli': 'الأهلي', 'Al Shabab': 'الشباب',
    'Al Ettifaq': 'الاتفاق', 'Al Taawoun': 'التعاون', 'Al Fateh': 'الفتح', 'Al Fayha': 'الفيحاء', 'Al Raed': 'الرائد',
    'Al Qadsiah': 'القادسية', 'Al Khaleej': 'الخليج', 'Al Riyadh': 'الرياض', 'Al Okhdood': 'الأخدود', 'Al Kholood': 'الخلود',
    'Damac': 'ضمك', 'Al Hazem': 'الحزم', 'Al Najma': 'النجمة', 'Al Faisaly': 'الفيصلي', 'Al Orobah': 'العروبة',
    'Al Wehda': 'الوحدة', 'Al Jabalain': 'الجبلين', 'Abha': 'أبها', 'Al Diriyah': 'الدرعية', 'Neom SC': 'نيوم',
    'Al Sadd': 'السد', 'Al Wasl': 'الوصل', 'Al Ain': 'العين', 'Al-Gharafa': 'الغرافة', 'Pakhtakor': 'باختاكور',
    'Tractor': 'تراكتور', 'Al-Quwa Al-Jawiya': 'القوة الجوية',
    # England
    'AFC Bournemouth': 'بورنموث', 'Arsenal': 'آرسنال', 'Aston Villa': 'أستون فيلا', 'Brentford': 'برينتفورد',
    'Brighton & Hove Albion': 'برايتون', 'Chelsea': 'تشيلسي', 'Coventry City': 'كوفنتري', 'Crystal Palace': 'كريستال بالاس',
    'Everton': 'إيفرتون', 'Fulham': 'فولهام', 'Hull City': 'هال سيتي', 'Ipswich Town': 'إيبسويتش', 'Leeds United': 'ليدز يونايتد',
    'Liverpool': 'ليفربول', 'Manchester City': 'مانشستر سيتي', 'Manchester United': 'مانشستر يونايتد',
    'Newcastle United': 'نيوكاسل', 'Nottingham Forest': 'نوتنغهام فورست', 'Sunderland': 'سندرلاند', 'Tottenham Hotspur': 'توتنهام',
    'Wolverhampton Wanderers': 'وولفرهامبتون', 'West Ham United': 'وست هام', 'Burnley': 'بيرنلي',
    # Spain
    'Alavés': 'ألافيس', 'Athletic Club': 'أتلتيك بيلباو', 'Atlético Madrid': 'أتلتيكو مدريد', 'Barcelona': 'برشلونة',
    'Celta Vigo': 'سيلتا فيغو', 'Deportivo': 'ديبورتيفو', 'Elche': 'إلتشي', 'Espanyol': 'إسبانيول', 'Getafe': 'خيتافي',
    'Levante': 'ليفانتي', 'Málaga': 'مالقة', 'Osasuna': 'أوساسونا', 'Racing Santander': 'راسينغ سانتاندير',
    'Rayo Vallecano': 'رايو فاليكانو', 'Real Betis': 'ريال بيتيس', 'Real Madrid': 'ريال مدريد', 'Real Sociedad': 'ريال سوسيداد',
    'Sevilla': 'إشبيلية', 'Valencia': 'فالنسيا', 'Villarreal': 'فياريال', 'Mallorca': 'مايوركا', 'Girona': 'جيرونا',
    # Italy
    'AC Milan': 'ميلان', 'AS Roma': 'روما', 'Atalanta': 'أتالانتا', 'Bologna': 'بولونيا', 'Cagliari': 'كالياري', 'Como': 'كومو',
    'Fiorentina': 'فيورنتينا', 'Frosinone': 'فروزينوني', 'Genoa': 'جنوى', 'Internazionale': 'إنتر ميلان', 'Juventus': 'يوفنتوس',
    'Lazio': 'لاتسيو', 'Lecce': 'ليتشي', 'Monza': 'مونزا', 'Napoli': 'نابولي', 'Parma': 'بارما', 'Sassuolo': 'ساسولو',
    'Torino': 'تورينو', 'Udinese': 'أودينيزي', 'Venezia': 'فينيسيا', 'Hellas Verona': 'فيرونا', 'Pisa': 'بيزا', 'Cremonese': 'كريمونيزي',
    # Europe
    'Bayern Munich': 'بايرن ميونخ', 'Borussia Dortmund': 'بوروسيا دورتموند', 'Paris Saint-Germain': 'باريس سان جيرمان',
    'Marseille': 'مارسيليا', 'Galatasaray': 'غلطة سراي', 'Benfica': 'بنفيكا', 'Porto': 'بورتو', 'Sporting CP': 'سبورتينغ',
}
SPORT_WORDS = ('sport', 'sports', 'espn', 'bein', 'ssc', 'dazn', 'sky sp', 'eurosport', 'tnt sp', 'fox sports', 'رياض',
               'بي ان', 'بين سبورت', 'ثمانية', 'thmanyah', 'shahid sp', 'شاهد سبورت', 'abu dhabi sp', 'ad sport')
RECAP_WORDS = ('highlights', 'replay', 'repeat', 'review', 'magazine', 'preview', 'studio', 'ملخص', 'إعادة', 'اعادة', 'تحليل',
               'استديو', 'أهداف الأسبوع')
_NOISE = {'fc', 'cf', 'sc', 'afc', 'club', 'al', 'the', 'de', 'ac', 'as', 'cd', 'fk', 'sk', 'ال', 'نادي'}
_LOCK = threading.Lock()
_LIVESCORE_LOCK = threading.Lock()
_LS_SLUGS = {}          # (country, stage without its season) -> the stage's code this season
_guide_lock = threading.Lock()
_memory = {}


def english():
    try:
        from .i18n import is_english
        return bool(is_english())
    except Exception:
        return False


def _t(ar, en):
    return en if english() else ar


def _log(msg):
    import xbmc
    xbmc.log('[DexHub] sport: %s' % msg, xbmc.LOGINFO)


def league_name(key):
    row = LEAGUE_BY_KEY.get(key)
    return (row[3] if english() else row[2]) if row else key


def team_name(name):
    return name if english() else TEAMS_AR.get(name, name)


# ---------------------------------------------------------------- matching (no Kodi in here)
def norm(text):
    text = unicodedata.normalize('NFKD', str(text or ''))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = text.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ة', 'ه').replace('ى', 'ي')
    return re.sub(r'[^\w]+', ' ', text).strip()


def has_phrase(text, phrase):
    return bool(phrase) and re.search(r'(?<!\w)%s(?!\w)' % re.escape(phrase), text) is not None


def team_words(name):
    """Every way a guide may write a team, normalised."""
    out = []
    for source in (name, TEAMS_AR.get(name, '')):
        full = norm(source)
        if not full:
            continue
        out.append(full)
        words = [w for w in full.split() if w not in _NOISE]
        if words and ' '.join(words) != full:
            out.append(' '.join(words))
        if source == TEAMS_AR.get(name) and full.startswith('ال') and len(full) > 4:
            out.append(full[2:])
    return list(dict.fromkeys(out))


def is_sport_channel(name):
    low = str(name or '').lower()
    return any(word in low for word in SPORT_WORDS)


def score_programme(event, title, plot, start, end):
    """How surely this programme shows the game (SURE, LIKELY, MAYBE, 0)."""
    kick = int(event.get('start') or 0)
    if end <= kick - LEAD or start >= kick + TAIL:
        return 0
    head = norm(title)
    if any(has_phrase(head, norm(word)) for word in RECAP_WORDS):
        return 0
    text = '%s %s' % (head, norm(plot))
    sides = [event.get('home') or {}, event.get('away') or {}]
    named = [any(has_phrase(text, word) for word in team_words(side.get('name'))) for side in sides if side.get('name')]
    if len(named) == 2 and all(named):
        return SURE
    league = LEAGUE_BY_KEY.get(event.get('league'))
    has_league = bool(league) and any(has_phrase(text, norm(word)) for word in league[4])
    near = abs(start - kick) <= LEAD
    if any(named) and (has_league or near):
        return LIKELY
    if has_league and near:
        return MAYBE
    if not sides[0].get('name') and event.get('title') and has_phrase(text, norm(event['title'])):
        return LIKELY
    return 0


def channels_for(event, index):
    """[{tile, name, score, programme}] of the channels showing a game, surest first."""
    found = []
    for channel in index or []:
        best, shown = 0, ''
        for item in channel.get('items') or []:
            score = score_programme(event, item[0], item[1], item[2], item[3])
            if score > best:
                best, shown = score, item[0]
        if best:
            found.append({'tile': channel['tile'], 'name': channel['tile'].get('title') or '', 'score': best,
                          'programme': shown})
    found.sort(key=lambda row: (-row['score'], row['name'].lower()))
    return found[:8]


# ---------------------------------------------------------------- ESPN
def _http(url, timeout=10):
    """ESPN's JSON. v5.10.457: in the service the shared connection pool kept
    failing every read (the island had no games all day) while a fresh request
    worked, so a failed read is asked once more without the pool."""
    from .homeui import live_sources as LS
    try:
        return LS.http_json(url, timeout=timeout)
    except LS.SourceError as exc:
        first = str(exc)
    from urllib.request import Request, urlopen
    try:
        request = Request(url, headers={'User-Agent': LS.UA, 'Accept': 'application/json'})
        with urlopen(request, timeout=timeout) as handle:
            return json.loads(handle.read().decode('utf-8-sig', 'replace') or 'null')
    except Exception as exc:
        raise LS.SourceError('%s / %s' % (first, LS._describe(exc))) from None


def _epoch(value):
    try:
        return int(datetime.datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp())
    except (ValueError, TypeError, OverflowError):
        return 0


def _side(comp):
    team = comp.get('team') or comp.get('athlete') or {}
    logo = team.get('logo') or ''
    if not logo and team.get('logos'):
        logo = (team['logos'][0] or {}).get('href') or ''
    return {'id': str(team.get('id') or comp.get('id') or ''), 'name': team.get('displayName') or team.get('fullName') or '',
            'short': team.get('shortDisplayName') or team.get('abbreviation') or '', 'logo': logo,
            'color': team.get('color') or '', 'alt': team.get('alternateColor') or '', 'score': str(comp.get('score') or ''),
            'winner': bool(comp.get('winner'))}


def game_kind(kind):
    """ESPN's state, with 'off' for a game that will not be played as planned:
    a postponed one is 'post' there with 0 - 0, and showed as a result."""
    name = str((kind or {}).get('name') or '').upper()
    if any(word in name for word in ('POSTPONED', 'CANCELED', 'CANCELLED', 'ABANDONED', 'SUSPENDED')):
        return 'off'
    return (kind or {}).get('state') or 'pre'


def off_word(game):
    text = str(game.get('status') or '').lower()
    if 'cancel' in text or 'abandon' in text:
        return _t('ملغاة', 'Cancelled')
    return _t('مؤجلة', 'Postponed')


def strong_colour(side):
    """A club's colour for the big card: ARGB, deep enough for white text; the
    other colour when the first is white or black."""
    side = side or {}
    for value in (side.get('color'), side.get('alt')):
        try:
            red, green, blue = [int(str(value)[i:i + 2], 16) for i in (0, 2, 4)]
        except (TypeError, ValueError):
            continue
        top, low = max(red, green, blue), min(red, green, blue)
        if top - low < 28 and (top > 200 or top < 40):
            continue
        scale = min(1.0, 150.0 / top) if top else 1.0
        return 'FF%02X%02X%02X' % (int(red * scale), int(green * scale), int(blue * scale))
    return 'FF24344D'


def parse_scoreboard(league, data):
    out = []
    for raw in (data or {}).get('events') or []:
        comps = raw.get('competitions') or [{}]
        comp = comps[0] if isinstance(comps[0], dict) else {}
        status = raw.get('status') or comp.get('status') or {}
        kind = status.get('type') or {}
        rows = comp.get('competitors') or []
        home = next((c for c in rows if c.get('homeAway') == 'home'), None)
        away = next((c for c in rows if c.get('homeAway') == 'away'), None)
        broadcasts = []
        for block in comp.get('broadcasts') or []:
            broadcasts += [str(n) for n in block.get('names') or []]
        start = _epoch(raw.get('date') or comp.get('date'))
        if not start or not raw.get('id'):
            continue
        out.append({'id': '%s:%s' % (league, raw['id']), 'league': league, 'start': start,
                    'state': game_kind(kind), 'status': kind.get('shortDetail') or kind.get('detail') or '',
                    'clock': status.get('displayClock') or '', 'title': raw.get('name') or '',
                    'home': _side(home) if home else {}, 'away': _side(away) if away else {},
                    'venue': (comp.get('venue') or {}).get('fullName') or '', 'broadcasts': broadcasts})
    return out


STATS = (('possessionPct', 'الاستحواذ', 'Possession', '%'), ('totalShots', 'التسديدات', 'Shots', ''),
         ('shotsOnTarget', 'على المرمى', 'On target', ''), ('wonCorners', 'الركنيات', 'Corners', ''),
         ('accuratePasses', 'تمريرات صحيحة', 'Accurate passes', ''), ('saves', 'التصديات', 'Saves', ''),
         ('foulsCommitted', 'الأخطاء', 'Fouls', ''), ('offsides', 'التسلل', 'Offsides', ''),
         ('yellowCards', 'بطاقات صفراء', 'Yellow cards', ''), ('redCards', 'بطاقات حمراء', 'Red cards', ''))


def _event_kind(code):
    code = str(code or '').lower()
    if 'own' in code and 'goal' in code:
        return 'own'
    if 'penalty' in code and 'scored' in code:
        return 'penalty'
    if 'goal' in code:
        return 'goal'
    if 'yellow' in code:
        return 'yellow'
    if 'red' in code:
        return 'red'
    if 'substitution' in code:
        return 'sub'
    return ''


def parse_game(data):
    """ESPN's summary of one game: the two sides, the statistics side by side
    and what happened, in order. Parts ESPN has not got yet stay empty."""
    data = data or {}
    comp = (((data.get('header') or {}).get('competitions')) or [{}])[0]
    rows = comp.get('competitors') or []
    home = next((c for c in rows if c.get('homeAway') == 'home'), None)
    away = next((c for c in rows if c.get('homeAway') == 'away'), None)
    sides = {'home': _side(home) if home else {}, 'away': _side(away) if away else {}}
    kind = (comp.get('status') or {}).get('type') or {}
    numbers = {}
    for team in (data.get('boxscore') or {}).get('teams') or []:
        tid = str((team.get('team') or {}).get('id') or '')
        side = 'home' if tid == sides['home'].get('id') else 'away'
        numbers[side] = dict((row.get('name'), str(row.get('displayValue') or '')) for row in team.get('statistics') or [])
    stats = []
    for key, ar, en, unit in STATS:
        left, right = (numbers.get('home') or {}).get(key), (numbers.get('away') or {}).get(key)
        if left is None and right is None:
            continue
        try:
            a, b = float(left or 0), float(right or 0)
        except ValueError:
            a = b = 0.0
        whole = (a + b) or 1.0
        stats.append({'name': _t(ar, en), 'home': (left or '0') + unit, 'away': (right or '0') + unit,
                      'home_step': int(round(a / whole * 20)), 'away_step': int(round(b / whole * 20))})
    events = []
    for row in data.get('keyEvents') or []:
        what = _event_kind((row.get('type') or {}).get('type'))
        if not what:
            continue
        people = [((p.get('athlete') or {}).get('displayName') or '') for p in row.get('participants') or []]
        people = [name for name in people if name]
        tid = str((row.get('team') or {}).get('id') or '')
        events.append({'minute': (row.get('clock') or {}).get('displayValue') or '', 'kind': what,
                       'side': 'home' if tid == sides['home'].get('id') else 'away',
                       'text': ' ← '.join(people) if what == 'sub' else (people[0] if people else row.get('shortText') or '')})
    return {'home': sides['home'], 'away': sides['away'], 'state': game_kind(kind),
            'status': kind.get('shortDetail') or kind.get('detail') or '',
            'venue': ((data.get('gameInfo') or {}).get('venue') or {}).get('fullName') or '',
            'stats': stats, 'events': events, 'lineups': parse_lineups(data, sides)}


def parse_lineups(data, sides):
    """v5.10.657: each club's line-up from ESPN's summary: {'home'|'away': {'formation',
    'starters': [player], 'bench': [player]}}, a player {'number', 'name', 'pos', 'off', 'on'}
    (off: taken off, on: came on). {} before ESPN has them."""
    out = {}
    for team in (data or {}).get('rosters') or []:
        tid = str((team.get('team') or {}).get('id') or '')
        side = team.get('homeAway') or ('home' if tid == sides['home'].get('id') else 'away')
        starters, bench = [], []
        for row in team.get('roster') or []:
            athlete = row.get('athlete') or {}
            player = {'number': str(row.get('jersey') or ''),
                      'name': athlete.get('displayName') or athlete.get('shortName') or '',
                      'pos': str((row.get('position') or {}).get('abbreviation') or ''),
                      'off': bool(row.get('subbedOut')), 'on': bool(row.get('subbedIn')),
                      'place': int(row.get('formationPlace') or 99) if str(row.get('formationPlace') or '').isdigit() else 99}
            if not player['name']:
                continue
            (starters if row.get('starter') else bench).append(player)
        if not starters and not bench:
            continue
        starters.sort(key=lambda p: p['place'])
        bench.sort(key=lambda p: (not p['on'], p['place']))
        out[side] = {'formation': str(team.get('formation') or ''), 'starters': starters, 'bench': bench}
    return out


def _ls_ref(key):
    """(country, stage) of a LiveScore league; None for an ESPN one."""
    path = (LEAGUE_BY_KEY.get(key) or (None, ''))[1]
    if not path.startswith('livescore/'):
        return None
    _l, country, stage = path.split('/', 2)
    return country, stage


def _ls_base(stage):
    """A stage's code without its season (ligue-1-2025 -> ligue-1)."""
    return re.sub(r'-(19|20)\d\d$', '', str(stage or ''))


def _ls_offset():
    """The device's offset from UTC in whole hours (LiveScore's days and times use it)."""
    return int(round(time.localtime().tm_gmtoff / 3600.0))


def _ls_epoch(stamp, offset):
    try:
        text = str(stamp)
        moment = datetime.datetime(int(text[0:4]), int(text[4:6]), int(text[6:8]), int(text[8:10]), int(text[10:12]))
    except (ValueError, TypeError):
        return 0
    import calendar
    return calendar.timegm(moment.timetuple()) - offset * 3600


def _ls_state(code):
    code = str(code or '').strip()
    low = code.lower()
    if not code or low in ('ns', 'tba'):
        return 'pre'
    if low in ('ft', 'aet', 'ap', 'pen.', 'aw', 'awarded', 'fin'):
        return 'post'
    if low.startswith(('postp', 'canc', 'abd', 'susp', 'int', 'del')):
        return 'off'
    return 'in'


def _ls_side(team, score, state):
    team = (team or [{}])[0] if isinstance(team, list) else (team or {})
    image = team.get('Img') or ''
    return {'id': 'ls%s' % (team.get('ID') or ''), 'name': team.get('Nm') or '', 'short': team.get('Abr') or '',
            'logo': LIVESCORE_LOGO % image if image else '', 'color': team.get('Fc') or '', 'alt': team.get('Sc') or '',
            'score': '' if state == 'pre' else str(score if score not in (None, '') else ''), 'winner': False}


def _ls_game_row(key, raw, offset, venue=''):
    state = _ls_state(raw.get('Eps'))
    home = _ls_side(raw.get('T1'), raw.get('Tr1'), state)
    away = _ls_side(raw.get('T2'), raw.get('Tr2'), state)
    code = str(raw.get('Eps') or '')
    return {'id': '%s:%s' % (key, raw.get('Eid')), 'league': key, 'start': _ls_epoch(raw.get('Esd'), offset),
            'state': state, 'status': '' if state == 'pre' else code, 'clock': code if state == 'in' else '',
            'title': '%s at %s' % (away['name'], home['name']), 'home': home, 'away': away, 'venue': venue,
            'broadcasts': []}


def parse_livescore(key, data, offset):
    """One league's games in a day of LiveScore, in the shape of parse_scoreboard."""
    ref, out = _ls_ref(key), []
    if not ref:
        return out
    for stage in (data or {}).get('Stages') or []:
        if stage.get('Ccd') != ref[0] or _ls_base(stage.get('Scd')) != _ls_base(ref[1]):
            continue
        _LS_SLUGS[(ref[0], _ls_base(ref[1]))] = stage.get('Scd')
        for raw in stage.get('Events') or []:
            if raw.get('Eid') and raw.get('Esd'):
                out.append(_ls_game_row(key, raw, offset))
    return [game for game in out if game['start']]


def _ls_day(day):
    """Every league of a day comes in one answer: asked once, not per league."""
    offset = _ls_offset()
    ident = ('livescore', day.isoformat(), offset)
    with _LOCK:
        known = _memory.get(ident)
    now = time.time()
    if known and now - known[0] < known[1]:
        return known[2], offset
    with _LIVESCORE_LOCK:
        with _LOCK:
            known = _memory.get(ident)
        if known and now - known[0] < known[1]:
            return known[2], offset
        data = _http('%sdate/soccer/%s/%d' % (LIVESCORE, day.strftime('%Y%m%d'), offset), timeout=12)
        with _LOCK:
            _memory[ident] = (time.time(), 40.0, data)
    return data, offset


def _ls_table(key):
    country, stage = _ls_ref(key)
    stage = _LS_SLUGS.get((country, _ls_base(stage))) or stage
    data = _http('%sstage/soccer/%s/%s/%d' % (LIVESCORE, country, stage, _ls_offset()))
    rows = []
    for block in (((data or {}).get('Stages') or [{}])[0].get('LeagueTable') or {}).get('L') or []:
        tables = block.get('Tables') or []
        for table_ in tables:
            if table_.get('LTT', 1) != 1:          # 2 and 3: at home, away; 4: form
                continue
            for row in table_.get('team') or []:
                image = row.get('Img') or ''
                gd = row.get('gd')
                rows.append({'id': 'ls%s' % (row.get('Tid') or ''), 'name': row.get('Tnm') or '',
                             'logo': LIVESCORE_LOGO % image if image else '', 'rank': str(row.get('rnk') or len(rows) + 1),
                             'played': str(row.get('pld') or 0), 'won': str(row.get('win') or 0),
                             'drawn': str(row.get('drw') or 0), 'lost': str(row.get('lst') or 0),
                             'diff': ('+%s' % gd) if isinstance(gd, int) and gd > 0 else str(gd or 0),
                             'points': str(row.get('pts') or 0), 'group': block.get('name') or ''})
    return rows


_LS_KINDS = {36: 'goal', 37: 'goal', 38: 'goal', 39: 'own', 43: 'yellow', 44: 'red', 45: 'red'}
_LS_POS = {'goalkeeper': 'G', 'defender': 'D', 'midfielder': 'M', 'forward': 'F'}
_LS_STATS = (('possession', lambda s: s.get('Pss')), ('totalShots', lambda s: (s.get('Shon') or 0) + (s.get('Shof') or 0) + (s.get('Shbl') or 0)),
             ('shotsOnTarget', lambda s: s.get('Shon')), ('wonCorners', lambda s: s.get('Cos')),
             ('foulsCommitted', lambda s: s.get('Fls')), ('offsides', lambda s: s.get('Ofs')),
             ('yellowCards', lambda s: s.get('Ycs')), ('redCards', lambda s: s.get('Rcs')))


def _ls_name(player):
    return player.get('Snm') or ('%s %s' % (player.get('Fn') or '', player.get('Ln') or '')).strip() or player.get('Pn') or ''


def _ls_game(game, event):
    """The game page from LiveScore: the score and state, goals and cards, statistics, line-ups."""
    offset = _ls_offset()
    board = _http('%sscoreboard/soccer/%s' % (LIVESCORE, event)) or {}
    venue = (board.get('Venue') or {}).get('Vnm') or ''
    head = _ls_game_row(game.get('league'), board, offset, venue) if board.get('Eid') else dict(game)
    events = []
    try:
        incidents = _http('%sincidents/soccer/%s' % (LIVESCORE, event)) or {}
    except Exception:
        incidents = {}
    for _half, rows in sorted((incidents.get('Incs') or {}).items()):
        for row in rows:
            parts = [row] + list(row.get('Incs') or [])
            main = next((p for p in parts if p.get('IT') in _LS_KINDS), None)
            if not main:
                continue
            minute = '%s%s\'' % (row.get('Min') or main.get('Min') or '',
                                  ('+%s' % row['MinEx']) if row.get('MinEx') else '')
            events.append({'minute': minute, 'kind': _LS_KINDS[main['IT']],
                           'side': 'home' if (row.get('Nm') or main.get('Nm')) == 1 else 'away',
                           'text': main.get('Pn') or _ls_name(main)})
    stats = []
    try:
        numbers = dict((s.get('Tnb'), s) for s in (_http('%sstatistics/soccer/%s' % (LIVESCORE, event)) or {}).get('Stat') or [])
    except Exception:
        numbers = {}
    if numbers.get(1) and numbers.get(2):
        names = dict((key, (ar, en, unit)) for key, ar, en, unit in STATS)
        names['possession'] = names.get('possessionPct')
        for key, read in _LS_STATS:
            left, right = read(numbers[1]), read(numbers[2])
            if left is None and right is None:
                continue
            ar, en, unit = names[key]
            a, b = float(left or 0), float(right or 0)
            whole = (a + b) or 1.0
            stats.append({'name': _t(ar, en), 'home': '%s%s' % (left or 0, unit), 'away': '%s%s' % (right or 0, unit),
                          'home_step': int(round(a / whole * 20)), 'away_step': int(round(b / whole * 20))})
    lineups = {}
    try:
        teams_ = (_http('%slineups/soccer/%s' % (LIVESCORE, event)) or {}).get('Lu') or []
    except Exception:
        teams_ = []
    for team in teams_:
        side = 'home' if team.get('Tnb') == 1 else 'away'
        starters, bench = [], []
        for player in team.get('Ps') or []:
            role = str(player.get('Pon') or '')
            if role.upper() == 'COACH' or not _ls_name(player):
                continue
            place = str(player.get('Fp') or '')
            row = {'number': str(player.get('Snu') or ''), 'name': _ls_name(player),
                   'pos': _LS_POS.get(role.lower(), role[:1]), 'off': False, 'on': False, 'minute': '',
                   'place': tuple(int(x) for x in place.split(':') if x.isdigit()) or (99,)}
            if player.get('Mo'):
                row['minute'] = "%s'" % player['Mo']
            if place:
                row['off'] = bool(player.get('Mo'))
                starters.append(row)
            else:
                row['on'] = bool(player.get('Mo'))
                bench.append(row)
        if starters or bench:
            starters.sort(key=lambda p: p['place'])
            bench.sort(key=lambda p: (not p['on'], p['place']))
            formation = '-'.join(str(n) for n in team.get('Fo') or [])
            lineups[side] = {'formation': formation, 'starters': starters, 'bench': bench}
    return {'home': head.get('home') or game.get('home') or {}, 'away': head.get('away') or game.get('away') or {},
            'state': head.get('state') or game.get('state') or 'pre', 'status': head.get('status') or '',
            'venue': venue, 'stats': stats, 'events': events, 'lineups': lineups}


def game_detail(game):
    """One game's page, read each time: it is open only for a moment."""
    league, _sep, event = str(game.get('id') or '').partition(':')
    path = (LEAGUE_BY_KEY.get(league) or (None, None))[1]
    if not path or not event:
        return {}
    if path.startswith('livescore/'):
        return _ls_game(game, event)
    return parse_game(_http('%s%s/summary?event=%s' % (ESPN, path, event)))


def _fetch_day(key, day):
    if _ls_ref(key):
        data, offset = _ls_day(day)
        return parse_livescore(key, data, offset)
    return parse_scoreboard(key, _http('%s%s/scoreboard?dates=%s&limit=200' % (ESPN, LEAGUE_BY_KEY[key][1], day.strftime('%Y%m%d'))))


def _games_cached(key, day):
    ident = (key, day.isoformat())
    with _LOCK:
        known = _memory.get(ident)
    now = time.time()
    if known and now - known[0] < known[1]:
        return known[2]
    try:
        games = _fetch_day(key, day)
    except Exception as exc:
        _log('%s: %s %s' % (key, exc.__class__.__name__, exc))
        return known[2] if known else []
    today = datetime.date.today()
    if any(game['state'] == 'in' for game in games):
        ttl = 45.0
    elif abs((day - today).days) <= 1:
        ttl = 300.0
    else:
        ttl = 1800.0
    with _LOCK:
        _memory[ident] = (now, ttl, games)
    return games


def games_between(first, last, keys, wide=True):
    """The games of these leagues between two local days, by kick-off.

    ESPN's days are not ours (a late game is on its next day here), and it
    takes one day per request: a day more on each side, a request per league
    and day, each kept a while."""
    span = (last - first).days + (3 if wide else 1)
    jobs = [(key, first + datetime.timedelta(days=n - (1 if wide else 0))) for key in keys for n in range(span)]
    with ThreadPoolExecutor(max_workers=6, thread_name_prefix='DexHubSport') as pool:
        parts = list(pool.map(lambda job: _games_cached(job[0], job[1]), jobs))
    out, seen = [], set()
    for part in parts:
        for game in part:
            day = datetime.date.fromtimestamp(game['start'])
            if first <= day <= last and game['id'] not in seen:
                seen.add(game['id'])
                out.append(game)
    out.sort(key=lambda g: (0 if g['state'] == 'in' else 1, g['start'], g['league']))
    return out


def parse_table(data):
    block = data or {}
    children = block.get('children') or [block]
    rows = []
    for child in children:
        for entry in ((child.get('standings') or {}).get('entries') or []):
            team = entry.get('team') or {}
            stats = dict((s.get('name'), s.get('displayValue')) for s in entry.get('stats') or [] if isinstance(s, dict))
            logos = team.get('logos') or [{}]
            rows.append({'id': str(team.get('id') or ''), 'name': team.get('displayName') or '',
                         'logo': (logos[0] or {}).get('href') or '', 'rank': stats.get('rank') or str(len(rows) + 1),
                         'played': stats.get('gamesPlayed') or '', 'won': stats.get('wins') or '',
                         'drawn': stats.get('ties') or '', 'lost': stats.get('losses') or '',
                         'diff': stats.get('pointDifferential') or '', 'points': stats.get('points') or '',
                         'group': child.get('name') or ''})
        if rows and len(children) > 1 and child is children[-1]:
            break
    return rows


def table(key):
    ident = ('table', key)
    with _LOCK:
        known = _memory.get(ident)
    if known and time.time() - known[0] < 1800:
        return known[2]
    try:
        rows = _ls_table(key) if _ls_ref(key) else parse_table(_http('%s%s/standings' % (ESPN_TABLE, LEAGUE_BY_KEY[key][1])))
    except Exception as exc:
        _log('table %s: %s %s' % (key, exc.__class__.__name__, exc))
        return known[2] if known else []
    with _LOCK:
        _memory[ident] = (time.time(), 1800, rows)
    return rows


def teams(key):
    """A league's teams for the follow page: its table's order, else ESPN's list."""
    rows = [{'id': r['id'], 'name': r['name'], 'logo': r['logo']} for r in table(key) if r['id']]
    if rows or _ls_ref(key):
        return rows
    try:
        data = _http('%s%s/teams?limit=200' % (ESPN, LEAGUE_BY_KEY[key][1]))
        leagues = (data.get('sports') or [{}])[0].get('leagues') or [{}]
        for row in leagues[0].get('teams') or []:
            team = row.get('team') or {}
            logos = team.get('logos') or [{}]
            rows.append({'id': str(team.get('id') or ''), 'name': team.get('displayName') or '',
                         'logo': (logos[0] or {}).get('href') or ''})
    except Exception as exc:
        _log('teams %s: %s' % (key, exc.__class__.__name__))
    return rows


# ---------------------------------------------------------------- what is followed
def _store_path():
    return _scope.path('homeui/sport.json')


def load():
    try:
        with open(_store_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    leagues = [key for key in data.get('leagues') or [] if key in LEAGUE_BY_KEY]
    data['leagues'] = leagues if 'leagues' in data else list(DEFAULT_LEAGUES)
    data.setdefault('teams', {})
    data.setdefault('reminders', {})
    return data


def save(data):
    _scope.require_current()
    path = _store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(tmp, path)


def toggle_team(team, league):
    data = load()
    if team['id'] in data['teams']:
        del data['teams'][team['id']]
        state = False
    else:
        data['teams'][team['id']] = {'name': team.get('name') or '', 'logo': team.get('logo') or '', 'league': league}
        state = True
    save(data)
    import xbmcgui
    xbmcgui.Window(10000).setProperty(REFRESH_PROP, '1')
    return state


def toggle_league(key):
    data = load()
    if key in data['leagues']:
        data['leagues'].remove(key)
        state = False
    else:
        data['leagues'].append(key)
        state = True
    save(data)
    return state


def is_mine(game, data):
    sides = (game.get('home') or {}, game.get('away') or {})
    if any(side.get('id') and side['id'] in data['teams'] for side in sides):
        return True
    # v5.10.657: a club followed while the Arab leagues came from FotMob (its id 'fm...'): by its name
    old = set(norm(row.get('name') or '') for tid, row in data['teams'].items() if str(tid).startswith('fm'))
    return bool(old) and any(norm(side.get('name') or '') in old for side in sides if side.get('name'))


def mine(days=14):
    """The next games of the followed teams (and their live ones)."""
    data = load()
    keys = list(dict.fromkeys(row.get('league') for row in data['teams'].values() if row.get('league') in LEAGUE_BY_KEY))
    if not keys:
        return []
    today = datetime.date.today()
    games = games_between(today, today + datetime.timedelta(days=days), keys)
    return [game for game in games if is_mine(game, data)]


def toggle_reminder(game):
    data = load()
    if game['id'] in data['reminders']:
        del data['reminders'][game['id']]
        state = False
    else:
        data['reminders'][game['id']] = {'start': game['start'], 'line': game_line(game)}
        state = True
    save(data)
    return state


def game_line(game):
    home, away = game.get('home') or {}, game.get('away') or {}
    if home.get('name') and away.get('name'):
        return '%s × %s' % (team_name(home['name']), team_name(away['name']))
    return game.get('title') or ''


# ---------------------------------------------------------------- the channels' guide
def _guide_path():
    return _scope.path('homeui/sport_guide.json')


def guide_read():
    from .homeui import live_sources as LS
    data = LS.read_json(_guide_path(), {})
    return data if isinstance(data, dict) else {}


def guide_stale(data=None):
    data = guide_read() if data is None else data
    return not data or time.time() - float(data.get('t') or 0) > GUIDE_TTL


def _dexworld_channels(app, source):
    """The sport groups of a DexWorld or Stremio source; only when it has none, the channels by name."""
    from .homeui import live_stremio as ST
    from .homeui import live_sources as LS
    card = app.media_path('channel_card.jpg')
    specs = ST.rows(source, app)
    sport = [spec for spec in specs if is_sport_channel(spec.get('title'))]
    out, seen = [], set()
    for spec in sport or specs[-1:]:
        tiles = ST.catalog_tiles(spec['params'], card, count=MAX_CHANNELS * 4)[0]
        for tile in tiles or []:
            if tile['path'] in seen or not (sport or is_sport_channel(tile.get('title'))):
                continue
            seen.add(tile['path'])
            out.append((tile, lambda t=tile: LS.guide(t, app)))
    return out


def _m3u_channels(app, source):
    from .homeui import live_iptv as I
    conf = source['conf']
    data = I.playlist(app.profile, conf)
    guide_data = I._epg_data(app.profile, conf)
    groups = data.get('groups') or []
    card = app.media_path('channel_card.jpg')
    out = []
    for raw in data.get('channels') or []:
        channel = (list(raw) + [''] * 11)[:11]
        group = groups[channel[2]] if isinstance(channel[2], int) and channel[2] < len(groups) else ''
        if is_sport_channel(channel[0]) or is_sport_channel(group):
            tile = I._m3u_tile(source['key'], channel, card, group, guide_data)
            out.append((tile, lambda t=tile: I._m3u_guide_items(guide_data, t.get('epg') or {})))
    return out


def _xtream_channels(app, source):
    from .homeui import live_iptv as I
    conf = source['conf']
    card = app.media_path('channel_card.jpg')
    out = []
    for cat in I.categories(app.profile, conf):
        name = str(cat.get('name') or '')
        whole = is_sport_channel(name)
        for item in I.streams(app.profile, conf, cat['id']):
            title, icon, sid, number, _epg = (list(item) + [''] * 5)[:5]
            if whole or is_sport_channel(title):
                params = {'live_src': source['key'], 'category': cat['id']}
                tile = I.LS.channel_tile(source['key'], sid, title, card, logo=icon, group=name, number=number,
                                         stream={'id': sid}, epg={'xt': sid})
                tile['params'] = params
                out.append((tile, lambda s=sid: I.xt_short_epg(conf, s, limit=40)))
    return out


@_scope.bound
def guide_refresh(app, force=False, progress=None):
    """Read the sport channels' guide of every source. Keeps the last one on failure."""
    from .homeui import live_sources as LS
    if not _guide_lock.acquire(False):
        return guide_read()
    try:
        old = guide_read()
        if not force and not guide_stale(old):
            return old
        jobs = []
        for source in LS.sources(app):
            kind = source.get('kind')
            try:
                if kind == 'stremio':
                    jobs += _dexworld_channels(app, source)
                elif kind == 'm3u':
                    jobs += _m3u_channels(app, source)
                elif kind == 'xtream':
                    jobs += _xtream_channels(app, source)
            except Exception as exc:
                _log('%s channels: %s' % (kind, LS.safe(exc)))
        jobs = jobs[:MAX_CHANNELS]
        deadline = time.monotonic() + GUIDE_BUDGET
        now = time.time()
        done = [0]

        def one(job):
            tile, reader = job
            items = []
            if time.monotonic() < deadline:
                try:
                    for prog in reader() or []:
                        if prog.get('end', 0) > now:
                            items.append([prog.get('title') or '', prog.get('plot') or '', int(prog.get('start') or 0),
                                          int(prog.get('end') or 0)])
                except Exception:
                    pass
            done[0] += 1
            if progress:
                progress(done[0], len(jobs))
            return {'tile': dict((k, v) for k, v in tile.items() if k not in ('now', 'next')), 'items': items[:60]}
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix='DexHubSportGuide') as pool:
            channels = list(pool.map(_scope.capture(one), jobs))
        channels = [row for row in channels if row]
        if not channels and old.get('channels'):
            return old
        data = {'t': time.time(), 'channels': channels}
        LS.write_json(_guide_path(), data)
        return data
    except Exception as exc:
        _log('guide: %s' % exc.__class__.__name__)
        return guide_read()
    finally:
        _guide_lock.release()


# ---------------------------------------------------------------- reminders
def due_reminders(data, now):
    """(game ids to remind now, game ids long past)."""
    due, gone = [], []
    for ident, row in (data.get('reminders') or {}).items():
        start = int(row.get('start') or 0)
        if now > start + 3 * 3600:
            gone.append(ident)
        elif now >= start - REMIND_BEFORE:
            due.append(ident)
    return due, gone


# ---------------------------------------------------------------- the island
TOP_LEAGUES = ('ksa.1', 'eng.1', 'esp.1', 'ita.1')    # the island's results when no team is followed
TOP_ROWS = 8
ISLAND_PROP = 'dhs.sport.list'
REFRESH_PROP = 'dhs.sport.refresh'
RESULT_HOURS = 48
NOTICE_HOURS = 3


def island_rows(games, now):
    """The followed teams' games for the island: live, then coming today or tomorrow, then results."""
    live, coming, done = [], [], []
    for game in games:
        home, away = game.get('home') or {}, game.get('away') or {}
        row = {'id': game['id'], 'state': game.get('state') or 'pre', 'start': game['start'], 'league': game['league'],
               'clock': game.get('clock') or game.get('status') or '', 'home': home.get('name') or '',
               'away': away.get('name') or '', 'homelogo': home.get('logo') or '', 'awaylogo': away.get('logo') or '',
               'homescore': home.get('score') or '', 'awayscore': away.get('score') or ''}
        if row['state'] == 'off':
            continue
        if row['state'] == 'in':
            live.append(row)
        elif row['state'] == 'post':
            if now - row['start'] <= RESULT_HOURS * 3600:
                done.append(row)
        else:
            coming.append(row)
    done.sort(key=lambda r: -r['start'])
    return live + coming + done


def score_line(row):
    if row.get('state') == 'pre':
        return '%s × %s' % (team_name(row['home']), team_name(row['away']))
    return '%s  %s - %s  %s' % (team_name(row['home']), row.get('homescore') or '0', row.get('awayscore') or '0',
                                team_name(row['away']))


def island_notices(rows, now):
    """What the bell says: a game of yours live, or ended in the last hours."""
    out = []
    for row in rows or []:
        over = row.get('state') == 'post'
        if not row.get('mine') or (not over and row.get('state') != 'in'):
            continue
        if over and now - int(row.get('start') or 0) > NOTICE_HOURS * 3600 + 2 * 3600:
            continue
        kicker = _t('انتهت المباراة', 'Full time') if over else _t('مباراتك مباشرة', 'Your game is live')
        sub = league_name(row.get('league')) + ('' if over else '  ·  %s' % (row.get('clock') or ''))
        out.append({'kind': 'sport', 'key': 'sport|%s|%s' % (row.get('id'), row.get('state')), 'kicker': kicker,
                    'title': score_line(row), 'sub': sub, 'poster': row.get('homelogo') or '',
                    # the banner draws a game as the app does: both badges and the score
                    'match': {'headline': kicker, 'league': league_name(row.get('league')), 'home': team_name(row.get('home') or ''),
                              'away': team_name(row.get('away') or ''), 'homelogo': row.get('homelogo') or '',
                              'awaylogo': row.get('awaylogo') or '', 'homescore': str(row.get('homescore') or '0'),
                              'awayscore': str(row.get('awayscore') or '0'), 'minute': '' if over else str(row.get('clock') or '')},
                    'action': 'plugin://plugin.video.dexhub/?action=home_sport'})
    return out


def _island_tick(home, last):
    """Read the followed teams' games. Returns seconds to the next read; nothing is asked without a team."""
    data = load()
    keys = list(dict.fromkeys(row.get('league') for row in data['teams'].values() if row.get('league') in LEAGUE_BY_KEY))
    today = datetime.date.today()
    if keys:
        games = games_between(today - datetime.timedelta(days=2), today + datetime.timedelta(days=1), keys)
        rows = [dict(row, mine=True) for row in island_rows([game for game in games if is_mine(game, data)], time.time())]
    else:
        # nobody followed yet: today's games of the big leagues, one request each
        rows = island_rows(games_between(today, today, TOP_LEAGUES, wide=False), time.time())[:TOP_ROWS]
    text = json.dumps(rows, ensure_ascii=False) if rows else ''
    if text != last[0]:
        last[0] = text
        home.setProperty(ISLAND_PROP, text)
        home.setProperty('dhs.panel.rev', str(int(time.time())))
        try:
            from . import island
            island.changed()
        except Exception:
            pass
    now = time.time()
    if any(row['state'] == 'in' or (row['state'] == 'pre' and row['start'] - now < 900) for row in rows):
        return 60.0
    return 600.0


def run(monitor):
    """The service's thread: the reminders of the games the user asked for, and the island's results."""
    import xbmc
    import xbmcgui
    if monitor.waitForAbort(60.0):
        return
    home = xbmcgui.Window(10000)
    last, next_read = [''], 0.0
    while not monitor.abortRequested():
        try:
            from . import profile_scope
            asked = home.getProperty(REFRESH_PROP)
            if asked or time.monotonic() >= next_read:
                home.clearProperty(REFRESH_PROP)
                with profile_scope.bind():
                    next_read = time.monotonic() + _island_tick(home, last)
        except Exception as exc:
            next_read = time.monotonic() + 300.0
            _log('island: %s' % exc.__class__.__name__)
        try:
            from . import profile_scope
            with profile_scope.bind():
                data = load()
                due, gone = due_reminders(data, time.time())
                for ident in due:
                    row = data['reminders'].pop(ident)
                    if not xbmc.getCondVisibility('Player.HasVideo'):
                        xbmcgui.Dialog().notification(_t('🔔 مباراتك بدأت', '🔔 Your game is starting'), row.get('line') or '',
                                                      time=10000, sound=True)
                for ident in gone:
                    data['reminders'].pop(ident, None)
                if due or gone:
                    save(data)
        except Exception as exc:
            _log('reminders: %s' % exc.__class__.__name__)
        if monitor.waitForAbort(30.0):
            return
