# -*- coding: utf-8 -*-
"""The Sport page of Live TV (v5.10.453).

WindowXMLDialog on dexhub_sport*.xml (gen_calendar_sport_xml.py):

  101-104  Today, My games, Tables, Follow
  110      the days around today (Today)
  120      the leagues; on Today the first chip is All
  130      the games; OK opens the game's channels and reminder
  400      a league's table
  500      a league's teams; OK follows one

Games and tables come from ESPN, the channels from the guide of the user's own
sources (sport_feed). While a game is live the page reads again every minute.
"""
import datetime
import threading
import time

import xbmc
import xbmcgui

from .. import sport_feed as F
from .. import lazy_tb as traceback
from .rtl_lists import RtlWindow

VIEWS = {101: 'today', 102: 'mine', 103: 'tables', 104: 'follow'}
DAYS, LEAGUES, GAMES, TABLE, TEAMS = 110, 120, 130, 400, 500
HERO, MY_GAMES = 140, 131        # v5.10.541: My games: the big card, the rest under it
# v5.10.624: the Games view as Dex Hub TV (Android) draws it (tools/sport_android.py): a row
# of game cards per league (301..310 in the grouplist 300), the focused game large beside them
ROW_LIST, ROW_FIRST, ROW_MAX, PV_TABLE = 300, 301, 10, 610
A_MENU = (117, 101)
HERO_MAX = 1
DAY_BACK, DAY_AHEAD = 2, 6
A_LEFT, A_RIGHT = 1, 2
A_BACK = {9, 10, 92, 216, 247, 257, 275, 61448, 61467}
LIVE_EVERY = 60.0


def _t(ar, en):
    return F._t(ar, en)


def _item(label, label2='', art=None, **props):
    item = xbmcgui.ListItem(label, label2, offscreen=True)
    if art:
        item.setArt(art)
    for key, value in props.items():
        item.setProperty(key, '' if value is None else str(value))
    return item


def _clock(epoch):
    return time.strftime('%H:%M', time.localtime(int(epoch)))


def _day_word(epoch):
    from .. import calendar_feed as C
    return C.day_title(datetime.date.fromtimestamp(int(epoch)))


def game_state(game):
    """(the line on the card, its kind: live, done, soon)."""
    if game.get('state') == 'in':
        return game.get('clock') or game.get('status') or _t('مباشر', 'Live'), 'live'
    if game.get('state') == 'post':
        return _t('انتهت', 'Full time'), 'done'
    if game.get('state') == 'off':
        return F.off_word(game), 'soon'
    return _clock(game['start']), 'soon'


def take_focus(window, target):
    """A view's group shows some frames after its property: a hidden control takes no focus."""
    for _attempt in range(12):
        xbmc.sleep(50)
        window.setFocusId(target)
        if window.getFocusId() == target:
            return


def stay_in_view(window, frames=3):
    """A section came in above the cursor's: Kodi's list of sections keeps its place, and the row the
    cursor is on slides off the screen. The cursor put again where it is scrolls the page to it."""
    try:
        xbmc.sleep(20 * frames)             # its group shows first
        cid = window.getFocusId()
        if cid:
            window.setFocusId(cid)
    except Exception:
        pass                                # no focus yet, or the page is closing


class SportWindow(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(SportWindow, self).__init__(*args)
        self.app = kwargs.get('app')
        self.view = 'today'
        self.days = [datetime.date.today() + datetime.timedelta(days=n) for n in range(-DAY_BACK, DAY_AHEAD + 1)]
        self.day = datetime.date.today()
        self.league = ''
        self.games = []
        self.hero = []
        self.table_rows = []
        self.team_rows = []
        self.guide = []
        self.next_tile = None
        self._days_pos = DAY_BACK
        self._league_pos = -1
        self._leagues = []
        self._gen = 0
        self._lock = threading.Lock()
        self._inited = False
        self._closing = False
        self._live_at = 0.0
        self._threads = []
        self._hero_shown = None
        self._rows = []             # [(league, [games])] of the Games view
        self._tables = {}           # league -> its table rows
        self._pv_id = None

    # ---------------------------------------------------------- lifecycle
    def onInit(self):
        if self._inited:
            return
        self._inited = True
        for key, text in (('title', _t('رياضة', 'Sport')), ('today', _t('المباريات', 'Games')),
                          ('mine', _t('مبارياتي', 'My games')), ('tables', _t('الترتيب', 'Tables')),
                          ('follow', _t('المتابعة', 'Follow')), ('rank', '#'), ('team', _t('الفريق', 'Team')),
                          ('played', _t('لعب', 'P')), ('won', _t('فاز', 'W')), ('drawn', _t('تعادل', 'D')),
                          ('lost', _t('خسر', 'L')), ('diff', _t('الفارق', 'GD')), ('points', _t('نقاط', 'Pts')),
                          ('channels', _t('القنوات', 'Channels')), ('table', _t('الترتيب', 'Table')),
                          ('loading', _t('يجيب مباريات اليوم…', 'Loading the games…')),
                          ('hold', _t('اضغط مطولاً للقنوات كلها وتفاصيل المباراة', 'Hold OK for every channel and the game details')),
                          ('source', _t('النتائج من ESPN وLiveScore · القنوات من دليل قنواتك', 'Scores from ESPN and LiveScore · channels from your own guide'))):
            self.setProperty('sw.t.%s' % key, text)
        self.setProperty('tone', '402F6DE0')
        self._fill_days()
        self._show_view('today', focus=True)
        self.guide = F.guide_read().get('channels') or []
        self._later(self._read_guide)
        self._later(self._ticker)

    def _later(self, job):
        from .. import profile_scope
        thread = threading.Thread(target=profile_scope.capture(job), name='DexHub-sport')
        thread.daemon = True
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()

    def _read_guide(self):
        if not F.guide_stale():
            return

        def progress(done, total):
            self.setProperty('sw.busy', _t('يقرأ دليل القنوات %d/%d', 'Reading the guide %d/%d') % (done, total))
        try:
            data = F.guide_refresh(self.app, progress=progress) or {}
            self.guide = data.get('channels') or []
        except Exception:
            xbmc.log('[DexHub] sport guide: %s' % traceback.format_exc(), xbmc.LOGWARNING)
        self.setProperty('sw.busy', '')
        if not self._closing and self.view in ('today', 'mine'):
            self._paint_games()

    def _ticker(self):
        monitor = xbmc.Monitor()
        while not self._closing and not monitor.abortRequested():
            if monitor.waitForAbort(0.5):
                return
            if self._closing:
                return
            if self.view in ('today', 'mine') and time.monotonic() - self._live_at > LIVE_EVERY \
                    and any(game.get('state') == 'in' for game in self.games + self.hero):
                self._live_at = time.monotonic()
                self._load_games(keep=True)

    def close_window(self):
        self._closing = True
        self.close()

    def on_cover(self):
        pass

    def on_uncover(self):
        pass

    def on_close(self):
        self._closing = True
        # no thread of this page outlives it: Python ends with the script
        for thread in self._threads:
            thread.join(3.0)

    # ---------------------------------------------------------- filling
    def _show_view(self, view, focus):
        self.view = view
        self.setProperty('sw.view', view)
        self._fill_leagues()
        if view in ('today', 'mine'):
            self._load_games()
            target = DAYS if view == 'today' else MY_GAMES
        elif view == 'tables':
            self._load_table()
            target = LEAGUES
        else:
            self._load_teams()
            target = LEAGUES
        if focus:
            take_focus(self, target)

    def _fill_days(self):
        from .. import calendar_feed as C
        today = datetime.date.today()
        items = [_item(C.day_short(day), str(day.day), today='1' if day == today else '', sel='1' if day == self.day else '')
                 for day in self.days]
        control = self.getControl(DAYS)
        control.reset()
        control.addItems(items)
        control.selectItem(self._days_pos)

    def _fill_leagues(self):
        data = F.load()
        if self.view == 'today':
            keys = [''] + list(data['leagues'])
        elif self.view == 'mine':
            keys = []
        else:
            keys = [row[0] for row in F.LEAGUES if row[0] not in ('f1', 'ufc')]
            if self.league not in keys:
                self.league = keys[0]
        if self.view == 'today' and self.league not in keys:
            self.league = ''
        self._leagues = keys
        items = []
        for key in keys:
            name = F.league_name(key) if key else _t('الكل', 'All')
            items.append(_item(name, sel='1' if key == self.league else '',
                               on='1' if self.view == 'follow' and key in data['leagues'] else ''))
        control = self.getControl(LEAGUES)
        control.reset()
        control.addItems(items)
        self._league_pos = keys.index(self.league) if self.league in keys else 0
        if items:
            control.selectItem(self._league_pos)

    def _load_games(self, keep=False):
        self._gen += 1
        gen = self._gen
        if not keep:
            self.setProperty('sw.loading', '1')
            self.setProperty('sw.empty', '')

        def job():
            data = F.load()
            if self.view == 'mine':
                games = F.mine()
            else:
                keys = [self.league] if self.league else (data['leagues'] or list(F.DEFAULT_LEAGUES))
                games = F.games_between(self.day, self.day, keys)
            if gen != self._gen or self._closing:
                return
            hero = [game for game in games if game.get('state') in ('in', 'pre')][:HERO_MAX] if self.view == 'mine' else []
            self.hero = hero
            self.games = [game for game in games if game not in hero]
            self.setProperty('sw.loading', '')
            self._paint_games()
        self._later(job)

    def _games_id(self):
        return MY_GAMES if self.view == 'mine' else GAMES

    def _paint_hero(self):
        """The next games of your teams in both clubs' colours. Same titles: the
        values change in place, a list rebuilt under the focus loses its spot."""
        rows = []
        for index, game in enumerate(self.hero):
            line, kind = game_state(game)
            home, away = game.get('home') or {}, game.get('away') or {}
            when = line if kind == 'live' else _day_word(game['start'])
            rows.append({'label': F.league_name(game['league']), 'when': when, 'statekind': kind, 'place': game.get('venue') or '',
                         'clock': _clock(game['start']), 'home': F.team_name(home.get('name') or ''),
                         'away': F.team_name(away.get('name') or ''), 'homelogo': home.get('logo') or '',
                         'awaylogo': away.get('logo') or '', 'homescore': home.get('score') or '0',
                         'awayscore': away.get('score') or '0', 'homecolor': F.strong_colour(home),
                         'awaycolor': F.strong_colour(away),
                         'count': '%d / %d' % (index + 1, len(self.hero)) if len(self.hero) > 1 else ''})
        try:
            control = self.getControl(HERO)
        except RuntimeError:
            return
        names = [game['id'] for game in self.hero]
        if names == self._hero_shown:
            for index, row in enumerate(rows):
                item = control.getListItem(index)
                for key, value in row.items():
                    if key != 'label':
                        item.setProperty(key, str(value))
            return
        self._hero_shown = names
        control.reset()
        control.addItems([_item(row['label'], '', None, **dict((k, v) for k, v in row.items() if k != 'label')) for row in rows])
        if rows and self.view == 'mine' and self.getFocusId() in (MY_GAMES, 102):
            take_focus(self, HERO)

    def _card(self, game, data):
        line, kind = game_state(game)
        home, away = game.get('home') or {}, game.get('away') or {}
        channels = F.channels_for(game, self.guide)
        if channels:
            first = channels[0]
            more = len(channels) - 1
            channelline = first['name'] + (('  +%d' % more) if more > 0 else '')
        else:
            channelline = ''
        return _item(F.league_name(game['league']), game.get('venue') or '', None, when=line, statekind=kind,
                     home=F.team_name(home.get('name') or '') or game.get('title') or '',
                     away=F.team_name(away.get('name') or ''), homelogo=home.get('logo') or '',
                     awaylogo=away.get('logo') or '', homescore=(home.get('score') or '0') if kind != 'soon' else '',
                     awayscore=(away.get('score') or '0') if kind != 'soon' else '', channelline=channelline,
                     channel=channels[0]['name'] if channels else '',
                     sure='1' if channels and channels[0]['score'] == F.SURE else '',
                     bell='1' if game['id'] in data['reminders'] else '', mine='1' if F.is_mine(game, data) else '')

    def _paint_rows(self, data):
        """v5.10.624: the Games view: a row per league, in the order of the leagues shown."""
        order = list(data['leagues'] or F.DEFAULT_LEAGUES)
        groups = {}
        for game in self.games:
            groups.setdefault(game['league'], []).append(game)
        keys = sorted(groups, key=lambda k: (order.index(k) if k in order else len(order),
                                             0 if any(g.get('state') == 'in' for g in groups[k]) else 1))
        self._rows = [(k, groups[k]) for k in keys][:ROW_MAX]
        for n in range(ROW_MAX):
            cid = ROW_FIRST + n
            try:
                control = self.getControl(cid)
            except RuntimeError:
                continue
            if n < len(self._rows):
                key, games = self._rows[n]
                live = sum(1 for g in games if g.get('state') == 'in')
                name = F.league_name(key) + (('   ·   ' + _t('%d مباشر', '%d live') % live) if live else '')
                self.setProperty('sw.row.%d' % (n + 1), name)
                self.setProperty('sw.row.%d.logo' % (n + 1), F.league_logo(key) if hasattr(F, 'league_logo') else '')
                pos = control.getSelectedPosition()
                control.reset()
                control.addItems([self._card(g, data) for g in games])
                if 0 <= pos < len(games):
                    control.selectItem(pos)
            else:
                self.setProperty('sw.row.%d' % (n + 1), '')
                control.reset()
        if not self._rows:
            self._clear_preview()
        elif self.getFocusId() not in range(ROW_FIRST, ROW_FIRST + ROW_MAX):
            self._preview(self._rows[0][1][0])

    def _focused_game(self):
        cid = self.getFocusId()
        n = cid - ROW_FIRST
        if not 0 <= n < len(self._rows):
            return None
        pos = self.getControl(cid).getSelectedPosition()
        games = self._rows[n][1]
        return games[pos] if 0 <= pos < len(games) else None

    def _clear_preview(self):
        self.setProperty('sw.pv.title', '')
        self._pv_id = None

    def _preview(self, game):
        """The game large beside the rows (Android's GamePreview): its league, the two
        sides, the score or the kick-off, its channels and the league's table."""
        if not game:
            return
        line, kind = game_state(game)
        home, away = game.get('home') or {}, game.get('away') or {}
        values = {'title': F.game_line(game) or ' ', 'league': F.league_name(game['league']),
                  'leaguelogo': F.league_logo(game['league']) if hasattr(F, 'league_logo') else '',
                  'kind': kind, 'when': line,
                  'home': F.team_name(home.get('name') or '') or game.get('title') or '',
                  'away': F.team_name(away.get('name') or ''), 'homelogo': home.get('logo') or '',
                  'awaylogo': away.get('logo') or '', 'homescore': home.get('score') or '0',
                  'awayscore': away.get('score') or '0'}
        channels = F.channels_for(game, self.guide)
        words = {F.SURE: '', F.LIKELY: _t('  ·  غالبًا', '  ·  likely'), F.MAYBE: _t('  ·  ممكن', '  ·  maybe')}
        for i in range(3):
            if i < len(channels):
                row = channels[i]
                text = row['name'] + words.get(row['score'], '')
                if row['score'] == F.SURE:
                    text = '[COLOR FFFFD66B]★[/COLOR]  ' + text
            elif i == 0:
                text = _t('ما لقينا قناة لها في دليلك — اضغط للقنوات الرياضية', 'No channel found in your guide — press OK for the sports channels')
            else:
                text = ''
            if i == 2 and len(channels) > 3:
                text += '   +%d' % (len(channels) - 3)
            values['ch%d' % (i + 1)] = text
        for key, value in values.items():
            self.setProperty('sw.pv.%s' % key, str(value))
        same = self._pv_id == game['id']
        self._pv_id = game['id']
        if not same:
            self._paint_table(game)

    def _paint_table(self, game):
        key = game['league']
        ids = set(str((game.get(side) or {}).get('id') or '') for side in ('home', 'away')) - {''}
        names = set((game.get(side) or {}).get('name') or '' for side in ('home', 'away')) - {''}

        def fill(rows):
            if self._closing or self._pv_id != game['id']:
                return
            mine = [i for i, row in enumerate(rows) if str(row.get('id') or '') in ids or row.get('name') in names]
            at = max(0, (mine[0] if mine else 0) - 2)
            last = mine[-1] if mine else 0
            span = max(8, last - at + 3)
            window = rows[at:at + span][:8]
            items = [_item(F.team_name(row['name']), row['rank'], {'thumb': row.get('logo') or ''}, played=row['played'],
                           diff=row['diff'], points=row['points'],
                           lit='1' if (str(row.get('id') or '') in ids or row.get('name') in names) else '')
                     for row in window]
            try:
                control = self.getControl(PV_TABLE)
            except RuntimeError:
                return
            control.reset()
            control.addItems(items)

        if key in self._tables:
            fill(self._tables[key])
            return
        try:
            self.getControl(PV_TABLE).reset()
        except RuntimeError:
            pass

        def job():
            try:
                rows = F.table(key) or []
            except Exception:
                rows = []
            self._tables[key] = rows
            fill(rows)
        self._later(job)

    def _paint_games(self):
        with self._lock:
            data = F.load()
            items = []
            for game in self.games:
                line, kind = game_state(game)
                home, away = game.get('home') or {}, game.get('away') or {}
                channels = F.channels_for(game, self.guide)
                channel = channels[0]['name'] if channels else ''
                when = line if self.view == 'today' else ('%s  ·  %s' % (_day_word(game['start']), line) if kind == 'soon' else line)
                items.append(_item(F.league_name(game['league']), game.get('venue') or '', None, when=when, statekind=kind,
                                   home=F.team_name(home.get('name') or '') or game.get('title') or '',
                                   away=F.team_name(away.get('name') or ''), homelogo=home.get('logo') or '',
                                   awaylogo=away.get('logo') or '', homescore=home.get('score') if kind != 'soon' else '',
                                   awayscore=away.get('score') if kind != 'soon' else '', channel=channel,
                                   sure='1' if channels and channels[0]['score'] == F.SURE else '',
                                   bell='1' if game['id'] in data['reminders'] else '',
                                   mine='1' if F.is_mine(game, data) else ''))
            self._paint_hero()
            if self.view == 'today':
                self._paint_rows(data)
                self.setProperty('sw.empty', '' if self.games else _t('ما فيه مباريات في هذا اليوم', 'No games on this day'))
                live = sum(1 for game in self.games if game.get('state') == 'in')
                self.setProperty('sw.count', _t('%d مباشر', '%d live') % live if live else '')
                return
            try:
                control = self.getControl(self._games_id())
            except RuntimeError:
                return
            pos = control.getSelectedPosition()
            control.reset()
            control.addItems(items)
            if 0 <= pos < len(items):
                control.selectItem(pos)
            if self.view == 'mine' and not data['teams']:
                empty = _t('تابع فريقك من «المتابعة» وتطلع مبارياته هنا', 'Follow a team under Follow and its games show here')
            elif self.view == 'mine':
                empty = _t('ما فيه مباريات لفرقك في الأسبوعين الجايين', 'No games for your teams in the next two weeks')
            else:
                empty = _t('ما فيه مباريات في هذا اليوم', 'No games on this day')
            self.setProperty('sw.empty', '' if items or self.hero else empty)
            live = sum(1 for game in self.games + self.hero if game.get('state') == 'in')
            self.setProperty('sw.count', _t('%d مباشر', '%d live') % live if live else '')

    def _load_table(self):
        self._gen += 1
        gen = self._gen
        key = self.league
        self.setProperty('sw.loading', '1')
        self.setProperty('sw.empty', '')

        def job():
            rows = F.table(key)
            if gen != self._gen or self._closing:
                return
            self.table_rows = rows
            items = []
            for row in rows:
                items.append(_item(F.team_name(row['name']), row['rank'], {'thumb': row['logo']}, played=row['played'],
                                   won=row['won'], drawn=row['drawn'], lost=row['lost'], diff=row['diff'], points=row['points']))
            control = self.getControl(TABLE)
            control.reset()
            control.addItems(items)
            self.setProperty('sw.loading', '')
            self.setProperty('sw.empty', '' if items else _t('ما فيه جدول لهذه البطولة', 'No table for this competition'))
        self._later(job)

    def _load_teams(self):
        self._gen += 1
        gen = self._gen
        key = self.league
        self.setProperty('sw.loading', '1')
        self.setProperty('sw.empty', '')

        def job():
            rows = F.teams(key)
            if gen != self._gen or self._closing:
                return
            self.team_rows = rows
            self._paint_teams()
            self.setProperty('sw.loading', '')
            self.setProperty('sw.empty', '' if rows else _t('ما فيه فرق لهذه البطولة', 'No teams for this competition'))
        self._later(job)

    def _paint_teams(self):
        data = F.load()
        items = [_item(F.team_name(row['name']), '', {'thumb': row['logo']}, on='1' if row['id'] in data['teams'] else '')
                 for row in self.team_rows]
        control = self.getControl(TEAMS)
        pos = control.getSelectedPosition()
        control.reset()
        control.addItems(items)
        if 0 <= pos < len(items):
            control.selectItem(pos)

    # ---------------------------------------------------------- moving
    def _days_moved(self):
        control = self.getControl(DAYS)
        pos = control.getSelectedPosition()
        if pos == self._days_pos or not 0 <= pos < len(self.days):
            return
        self._days_pos = pos
        self.day = self.days[pos]
        for index in range(control.size()):
            control.getListItem(index).setProperty('sel', '1' if index == pos else '')
        self._load_games()

    def _leagues_moved(self):
        control = self.getControl(LEAGUES)
        pos = control.getSelectedPosition()
        if pos == self._league_pos or not 0 <= pos < len(self._leagues):
            return
        self._league_pos = pos
        self.league = self._leagues[pos]
        for index in range(control.size()):
            control.getListItem(index).setProperty('sel', '1' if index == pos else '')
        if self.view == 'today':
            self._load_games()
        elif self.view == 'tables':
            self._load_table()
        elif self.view == 'follow':
            self._load_teams()

    def onAction(self, action):
        aid = action.getId()
        if aid in A_BACK:
            self.close_window()
            return
        if self.view == 'today' and ROW_FIRST <= self.getFocusId() < ROW_FIRST + ROW_MAX:
            if aid in A_MENU:
                game = self._focused_game()
                if game:
                    self._game_menu(game=game)
                return
            self._preview(self._focused_game())
        if aid in (A_LEFT, A_RIGHT):
            focus = self.getFocusId()
            if VIEWS.get(focus) not in (None, self.view):
                self._show_view(VIEWS[focus], focus=False)
            elif focus == DAYS:
                self._days_moved()
            elif focus == LEAGUES:
                self._leagues_moved()

    def onFocus(self, cid):
        if self.view == 'today' and ROW_FIRST <= cid < ROW_FIRST + ROW_MAX:
            self._preview(self._focused_game())

    def onClick(self, cid):
        if cid in VIEWS:
            self._show_view(VIEWS[cid], focus=True)
        elif cid == DAYS:
            self.setFocusId(ROW_LIST if self._rows else DAYS)
        elif ROW_FIRST <= cid < ROW_FIRST + ROW_MAX:
            self._card_click()
        elif cid == LEAGUES:
            if self.view == 'follow':
                self._toggle_league()
            elif self.view == 'today':
                self.setFocusId(GAMES)
        elif cid in (GAMES, MY_GAMES, HERO):
            self._game_menu(cid)
        elif cid == TEAMS:
            self._toggle_team()

    # ---------------------------------------------------------- doing
    def _card_click(self):
        """Android's OK on a game: its channel at once when exactly one was found for
        it before or during the game; else its channels to pick from."""
        game = self._focused_game()
        if not game:
            return
        channels = F.channels_for(game, self.guide)
        sure = [row for row in channels if row['score'] == F.SURE]
        if game.get('state') in ('pre', 'in') and len(channels) == 1 or len(sure) == 1 and game.get('state') in ('pre', 'in'):
            self.next_tile = (sure or channels)[0]['tile']
            self.close_window()
            return
        self._game_menu(game=game)

    def _toggle_league(self):
        key = self.league
        state = F.toggle_league(key)
        xbmcgui.Dialog().notification('Dex Hub', (_t('تظهر مبارياتها في «المباريات»', 'Shown under Games') if state
                                                  else _t('ما عادت تظهر في «الكل»', 'No longer under All')),
                                      time=2000, sound=False)
        self._fill_leagues()
        self.setFocusId(LEAGUES)

    def _toggle_team(self):
        pos = self.getControl(TEAMS).getSelectedPosition()
        if 0 <= pos < len(self.team_rows):
            F.toggle_team(self.team_rows[pos], self.league)
            self._paint_teams()

    def _game_menu(self, cid=GAMES, game=None):
        from .options import choose
        if game is None:
            pos = self.getControl(cid).getSelectedPosition()
            games = self.hero if cid == HERO else self.games
            if not 0 <= pos < len(games):
                return
            game = games[pos]
        data = F.load()
        channels = F.channels_for(game, self.guide)
        words = {F.SURE: _t('مؤكد', 'Sure'), F.LIKELY: _t('غالبًا', 'Likely'), F.MAYBE: _t('ممكن', 'Maybe')}
        choices = [('tile', row['tile'], (row['name'], '%s  ·  %s' % (words[row['score']], row['programme'])))
                   for row in channels]
        if game.get('state') != 'post':
            shown = set(row['name'] for row in channels)
            for row in self.guide[:30]:
                name = row['tile'].get('title') or ''
                if name not in shown:
                    choices.append(('tile', row['tile'], (name, _t('قناة رياضية', 'Sport channel'))))
        if game.get('state') == 'pre':
            text = _t('ألغِ التذكير', 'Cancel the reminder') if game['id'] in data['reminders'] else _t('ذكّرني قبلها بخمس دقايق', 'Remind me 5 minutes before')
            choices.insert(0, ('bell', None, (text, '')))
        # v5.10.535: the game's own page: statistics and what happened
        choices.insert(0, ('game', None, (_t('تفاصيل المباراة', 'Game details'), _t('الإحصائيات والتشكيلة والأحداث والترتيب', 'Statistics, line-ups, events and table'))))
        subtitle = '%s  ·  %s' % (F.league_name(game['league']), _day_word(game['start']))
        pick = choose(F.game_line(game), [row[2] for row in choices], subtitle=subtitle)
        if pick < 0:
            return
        kind, tile = choices[pick][0], choices[pick][1]
        if kind == 'game':
            from .sport_game import open_game
            open_game(self.app, game)
        elif kind == 'bell':
            F.toggle_reminder(game)
            self._paint_games()
        else:
            self.next_tile = tile
            self.close_window()


def _play_tile(app, tile):
    """Start a channel of any source, full screen."""
    from . import live_sources
    stream = live_sources.resolve(tile, app)
    if not stream:
        return False
    from .. import commentary
    direct = stream['url']
    stream, commented = commentary.prepare(tile, stream)
    item = xbmcgui.ListItem(label=tile.get('title') or '', path=stream['url'])
    if stream.get('mime'):
        item.setMimeType(stream['mime'])
        item.setContentLookup(False)
    for name, value in (stream.get('props') or {}).items():
        item.setProperty(name, value)
    if tile.get('logo'):
        item.setArt({'icon': tile['logo'], 'thumb': tile['logo']})
    item.getVideoInfoTag().setTitle(tile.get('title') or '')
    from .player_handoff import play_video
    play_video(stream['url'], item)
    live_sources.remember(app.profile, tile)
    app.live_player.began(None, tile, direct)       # v5.10.683: starts it again when it drops
    if commented:
        commentary.pick_track()
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if xbmc.Player().isPlayingVideo():
            xbmc.executebuiltin('ActivateWindow(fullscreenvideo)')
            return True
        xbmc.sleep(150)
    return False


def open_sport(app):
    from . import ui_size
    window = SportWindow(ui_size.xml('dexhub_sport.xml'), app.addon_path, 'Default', '1080i', app=app)
    app._show(window)
    tile = window.next_tile
    del window
    if tile and not _play_tile(app, tile):
        xbmcgui.Dialog().notification('Dex Hub', _t('تعذر تشغيل القناة', 'Could not start the channel'), time=3000, sound=False)
