# -*- coding: utf-8 -*-
"""v5.10.624: the "Dex Hub sections" row, as Dex Hub Home (Android TV) has it.

Live TV, Sports, YouTube, DexWorld and the Calendar as tiles drawn in Home's
style (work-general/tools/section_tiles.py: the section's colour fading into
navy, pulse rings around its sign, its name in two words), each opening that
page. An own row (rows.OWN_ROWS 'dex_sections'), shown on the Home tab.
"""
import os

KEY = 'dex_sections'
# section: (page action, Arabic name, English name, Arabic line, English line)
SECTIONS = (
    ('live', 'home_live', 'البث المباشر', 'Live TV', 'القنوات ودليل البرامج', 'Channels and the TV guide'),
    ('sport', 'home_sport', 'الرياضة', 'Sports', 'مباريات اليوم وقنواتها', "Today's games and their channels"),
    ('youtube', 'home_youtube', 'YouTube', 'YouTube', 'فيديو وموسيقى و Shorts', 'Videos, music and Shorts'),
    ('dexworld', 'home_dexworld', 'DexWorld', 'DexWorld', 'الكوليكشن والأقسام', 'Collections and sections'),
    ('calendar', 'home_calendar', 'التقويم', 'Calendar', 'الحلقات القادمة', 'Episodes coming up'),
)
ACTIONS = dict((key, action) for key, action, *_rest in SECTIONS)
REV = 3        # in the pictures' names: Kodi keeps a picture by its path
_ART_TTL = 3 * 3600
_MEMO = {}     # key -> (until, value): the row is built at every Home refresh


def title(english):
    return 'Dex Hub sections' if english else 'أقسام Dex Hub'


def _next_game(english):
    """(title, line) of the game the Sports tile's hero names, as Home does:
    a followed team's live or next game, else today's first in the saved
    leagues (live first); None without one. Kept short: cached by sport_feed."""
    try:
        import datetime
        from .. import sport_feed as SF
        games = SF.mine(days=2)
        if not games:
            today = datetime.date.today()
            games = SF.games_between(today, today, list(SF.load().get('leagues') or SF.DEFAULT_LEAGUES)[:8], wide=False)
        games = [g for g in games if g.get('state') != 'post'] or games
        if not games:
            return None
        g = games[0]
        home, away = g.get('home') or {}, g.get('away') or {}
        title = SF.game_line(g)
        live, done = g.get('state') == 'in', g.get('state') == 'post'
        if (live or done) and home.get('score') not in (None, '') and away.get('score') not in (None, ''):
            centre = '%s - %s' % (home.get('score'), away.get('score'))
        else:
            centre = datetime.datetime.fromtimestamp(g['start']).strftime('%H:%M')
        state = (g.get('clock') or ('LIVE' if english else 'مباشر')) if live else \
            (('Full time' if english else 'انتهت') if done else '')
        parts = [SF.league_name(g.get('league')), centre, state]
        return title, '  ·  '.join(p for p in parts if p)
    except Exception:
        return None


def _cache_path():
    from .. import profile_scope
    return profile_scope.path('homeui/dex_sections_art.json')


def _cached(key, make, ttl=_ART_TTL):
    """A value worked out at most every `ttl` seconds, kept in memory and on disk (the row is
    built at every Home refresh: 1.3 to 3.4 s each time on a CoreELEC box, 4 Dec 2026, from
    the sports, calendar and rows lookups). v5.10.631: an empty answer is kept too, so a day
    without games is not asked again at every refresh."""
    import json
    import time
    now = time.time()
    hit = _MEMO.get(key)
    if hit and now < hit[0]:
        return hit[1]
    path = _cache_path()
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    held = data.get(key) or {}
    if 'v' in held and now - float(held.get('t') or 0) < ttl:
        _MEMO[key] = (float(held.get('t') or 0) + ttl, held.get('v'))
        return held.get('v')
    try:
        value = make()
    except Exception:
        value = None
    _MEMO[key] = (now + (ttl if value else min(ttl, 600)), value if value else held.get('v'))
    if value or 'v' not in held:
        data[key] = {'t': now, 'v': value}
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(path + '.tmp', path)
        except OSError:
            pass
        return value
    return held.get('v')


def _next_episode(english):
    """(picture, line) of the next episode on the Calendar (its own read, no lookup)."""
    import datetime
    from .. import calendar_feed as CF
    today = datetime.date.today().isoformat()
    now = datetime.datetime.now().strftime('%H:%M')
    events = [e for e in (CF.read().get('events') or []) if e.get('kind') == 'ep'
              and (e.get('day') or '') >= today and not (e.get('day') == today and e.get('time') and e['time'] < now)]
    if not events:
        return None
    e = min(events, key=lambda e: (e.get('day') or '', e.get('time') or '99'))
    try:
        when = CF.day_title(datetime.date.fromisoformat(e['day']))
    except Exception:
        when = e.get('day') or ''
    line = '%s %s  ·  %s%s' % (e.get('title') or '', e.get('code') or '', when, ('  ' + e['time']) if e.get('time') else '')
    return e.get('fanart') or e.get('still') or '', (('Next: ' if english else 'الجاي: ') + line)


def _youtube_pick(english):
    """(picture, line) of a video on YouTube's trending, kept a few hours."""
    def make():
        from .. import youtube_feed as Y
        for v in Y.trending() or []:
            if v.get('kind') == 'video' and v.get('id'):
                return {'art': v.get('big') or v.get('thumb') or '', 'title': v.get('title') or ''}
        return None
    found = _cached('youtube', make)
    if not found:
        return None
    return found['art'], (('Trending: ' if english else 'الرائج: ') + found['title'])


def _home_pick():
    """A title's backdrop from the Home's own rows (as Home takes one from the spotlight), a new one each day."""
    import datetime
    try:
        from ..skinui import common as C
        arts = []
        for n in range(1, 21):
            rid = C.prop('dhs.all.%d.id' % n)
            if not rid or rid == '':
                continue
            data = C.read_json(C.row_file('all', rid)) or {}
            for tile in (data.get('tiles') or [])[:12]:
                art = tile.get('fanart') or ''
                if art and tile.get('kind') == 'work':
                    arts.append(art)
            if len(arts) >= 30:
                break
        if arts:
            return arts[datetime.date.today().toordinal() % len(arts)]
    except Exception:
        pass
    return ''


def tiles():
    """The row's cards: action tiles, command 'section:<key>'; the hero shows
    the section's name and line over its own picture (bg_<key>.jpg)."""
    import xbmcaddon
    from ..i18n import is_english
    english = is_english()
    lang = 'en' if english else 'ar'
    folder = os.path.join(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path'),
                          'resources', 'media', 'homeui', 'sections')
    try:
        from ..ui_preferences import iptv_available
        iptv = iptv_available()
    except Exception:
        iptv = True
    out = []
    for key, _action, ar, en, line_ar, line_en in SECTIONS:
        if key == 'live' and not iptv:
            continue        # Live TV is off in the settings: its tile would only say so
        art = os.path.join(folder, '%s_%s_%d.png' % (key, lang, REV))
        if not os.path.exists(art):
            art = os.path.join(folder, '%s_en_%d.png' % (key, REV))
        name = en if english else ar
        line = line_en if english else line_ar
        fanart = os.path.join(folder, 'bg_%s_%d.jpg' % (key, REV)) if key in ('live', 'sport') else ''
        if key == 'sport':
            game = _cached('game_%s' % lang, lambda: _next_game(english), 600)
            if game:
                name, line = game
        elif key == 'calendar':
            found = _cached('episode_%s' % lang, lambda: _next_episode(english), 1800)
            if found:
                fanart, line = found[0] or fanart, found[1]
        elif key == 'youtube':
            found = _youtube_pick(english)
            if found:
                fanart, line = found[0] or fanart, found[1]
        if not fanart:
            fanart = _cached('home_pick', _home_pick, 6 * 3600) or os.path.join(folder, 'bg_%s_%d.jpg' % (key, REV))
        out.append({'kind': 'action', 'command': 'section:' + key, 'title': name, 'label': name,
                    'hint': line, 'plot': line, 'landscape': art, 'thumb': art, 'poster': art,
                    # v5.10.631: the banner carries the section's name: the card writes nothing over
                    # it (skin.dexhub 3.28.247); the hero above still names it
                    'hide_title': True,
                    'fanart': fanart,
                    'clearlogo': '', 'folder': False, 'id': 'dexsection:' + key})
    return out


# v5.10.631: the row is banners, whole: the narrow styles (tile, tvcard, posters...) cut the
# middle out of a banner ("spo tod", "my cale" on a CoreELEC box, 4 Dec 2026)
BANNERS = ('landscape', 'wide', 'feature', 'landscape_info')


def banner_shape(shape):
    """v5.10.659: always the plain banner. The picture carries the section's name; the big
    banner styles (wide, feature, landscape_info) wrote the name and its line over or under
    it again (the user, 12 Dec 2026: the default banner, nothing written on it)."""
    return 'landscape'


def action_of(command):
    """The page action of a 'section:<key>' command, or ''."""
    if not str(command or '').startswith('section:'):
        return ''
    return ACTIONS.get(command[8:], '')


_PLACED = 'dex_sections_v624'       # marker file in the profile's homeui folder


def place_once():
    """The first time, the row goes near the top of the Home tab as Home has it:
    after Continue Watching when the user's order has it, else third. Once
    placed, the user's own order and hiding decide (Arrange Home rows)."""
    try:
        import xbmcaddon
        import xbmcvfs
        from .layout import Layout
        profile = os.path.join(xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('profile')),
                               'homeui')
        marker = os.path.join(profile, _PLACED)
        if os.path.exists(marker):
            return
        layout = Layout(profile)
        with layout._lock:
            page = layout.page('all')
            order = list(page['order'])
            hidden = dict(page['hidden'])
            hidden[KEY] = False
            if order and KEY not in order:
                at = next((order.index(k) + 1 for k in ('continue', 'continue_movies', 'continue_shows') if k in order),
                          min(2, len(order)))
                order.insert(at, KEY)
            layout.save_page('all', order=order if page['order'] else None, hidden=hidden)
        os.makedirs(profile, exist_ok=True)
        with open(marker, 'w') as f:
            f.write('1')
    except Exception:
        pass
