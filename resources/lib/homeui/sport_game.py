# -*- coding: utf-8 -*-
"""One game's page (v5.10.535, drawn again in 5.10.657), over Sport:
dexhub_sportgame*.xml (tools/make_sport_game2.py).

  top     both clubs in their colours, the score, the minute, the ground
  100     the tabs: Statistics, Line-ups, Events, Table
  200     statistics side by side, a bar for each club's share
  220/230 each club's line-up and bench
  210     goals, cards and substitutions, in order, on their club's side
  240     the competition's table, the two clubs lit

A game on now is read again every 30 seconds.
"""
import threading

import xbmc
import xbmcgui

from .. import lazy_tb as traceback
from .. import sport_feed as F
from .discover_page import A_BACK, A_LEFT, A_RIGHT, _item

TABS, STATS, EVENTS, HOME_XI, AWAY_XI, TABLE = 100, 200, 210, 220, 230, 240
VIEWS = ('stats', 'lineups', 'events', 'table')
REFRESH = 30.0
STRIPE = {'goal': 'FFFFFFFF', 'penalty': 'FFFFFFFF', 'own': 'FFB9C3D3', 'yellow': 'FFF4B740', 'red': 'FFF87171',
          'sub': 'FF4ADE80'}


def _t(ar, en):
    return en if F.english() else ar


def _colour(side, fallback, alpha='B3'):
    code = str((side or {}).get('color') or '').strip().lstrip('#')
    return alpha + code.upper() if len(code) == 6 else fallback


def _ink(side):
    """Dark or white numbers on the club's colour."""
    code = str((side or {}).get('color') or '').strip().lstrip('#')
    try:
        r, g, b = int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16)
    except (ValueError, IndexError):
        return 'FFFFFFFF'
    return 'FF0B1119' if (0.299 * r + 0.587 * g + 0.114 * b) > 165 else 'FFFFFFFF'


_POS_AR = {'G': 'حارس', 'GK': 'حارس'}


def _position(code):
    code = str(code or '').upper()
    if F.english() or not code:
        return code
    if code in _POS_AR:
        return _POS_AR[code]
    head = code.split('-')[0]
    if head in ('D', 'CB', 'CD', 'RB', 'LB', 'RWB', 'LWB', 'SW'):
        return 'دفاع'
    if head in ('M', 'CM', 'DM', 'AM', 'LM', 'RM', 'CDM', 'CAM'):
        return 'وسط'
    if head in ('F', 'FW', 'CF', 'ST', 'LW', 'RW', 'SS'):
        return 'هجوم'
    return code


def _ltr(text):
    """Numbers that read left to right (4-2-3-1, +10) inside right to left text."""
    text = str(text or '')
    return '\u202a%s\u202c' % text if text else ''


def _club(side):
    """A club's name over its line-up: its Arabic name when known, else its own (a short
    one only when it is a word: Spurs, not QAT)."""
    name = (side or {}).get('name') or ''
    known = F.team_name(name)
    if known and known != name:
        return known
    short = (side or {}).get('short') or ''
    return short if len(short) > 4 and not short.isupper() else name


def _rtl():
    try:
        from ..skinui import rtl_rows
        return rtl_rows.active()
    except Exception:
        return False


def _word(kind):
    return {'goal': _t('هدف', 'Goal'), 'penalty': _t('ركلة جزاء', 'Penalty'), 'own': _t('هدف عكسي', 'Own goal'),
            'yellow': _t('بطاقة صفراء', 'Yellow card'), 'red': _t('بطاقة حمراء', 'Red card'),
            'sub': _t('تبديل', 'Substitution')}.get(kind, '')


class GameWindow(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(GameWindow, self).__init__(*args)
        self.game = kwargs.get('game') or {}
        self.tab = 'stats'
        self.data = {}
        self.table_rows = None
        # a sideways list runs from the left in a right to left window too: the tabs reversed there
        self.order = tuple(reversed(VIEWS)) if _rtl() else VIEWS
        self.closing = False
        self._inited = False
        self._threads = []
        self._lock = threading.Lock()

    def onInit(self):
        if self._inited:
            return
        self._inited = True
        self.setProperty('sg.view', 'stats')
        self.setProperty('sg.league', F.league_name(self.game.get('league')))
        for key, ar, en in (('team', 'الفريق', 'Club'), ('p', 'لعب', 'P'), ('w', 'فاز', 'W'), ('d', 'تعادل', 'D'),
                            ('l', 'خسر', 'L'), ('gd', 'الفارق', 'GD'), ('pts', 'النقاط', 'Pts')):
            self.setProperty('sg.th.' + key, _t(ar, en))
        self._top({'home': self.game.get('home'), 'away': self.game.get('away'), 'status': self.game.get('status'),
                   'venue': self.game.get('venue'), 'state': self.game.get('state')})
        self._tabs()
        self._empty()
        self.setFocusId(TABS)
        try:
            self.getControl(TABS).selectItem(self.order.index(self.tab))
        except (RuntimeError, ValueError):
            pass
        thread = threading.Thread(target=self._loop, name='DexHub-sport-game')
        thread.daemon = True
        self._threads.append(thread)
        thread.start()

    def _loop(self):
        monitor = xbmc.Monitor()
        while not self.closing:
            try:
                state = self._read()
            except Exception:
                xbmc.log('[DexHub] sport game: %s' % traceback.format_exc(), xbmc.LOGWARNING)
                return
            if state != 'in':
                return
            for _tick in range(int(REFRESH * 4)):
                if self.closing or monitor.waitForAbort(0.25):
                    return

    def _read(self):
        import time as _time
        started = _time.time()
        try:
            data = F.game_detail(self.game)
        except Exception:
            xbmc.log('[DexHub] sport game: %s' % traceback.format_exc(), xbmc.LOGWARNING)
            return ''
        if not data:
            return ''
        read_at = _time.time()
        with self._lock:
            if self.closing:
                return ''
            self.data = data
            self._top(data)
            self._fill(data)
        xbmc.log('[DexHub] sport game: read %.1fs, drawn %.1fs' % (read_at - started, _time.time() - read_at), xbmc.LOGINFO)
        if self.table_rows is None:         # the table after the game (it opens sooner)
            try:
                self.table_rows = F.table(self.game.get('league')) or []
            except Exception:
                self.table_rows = []
            with self._lock:
                if not self.closing:
                    self._fill(data)
        return data.get('state')

    def _top(self, data):
        home, away = data.get('home') or {}, data.get('away') or {}
        self.setProperty('sg.home', F.team_name(home.get('name') or ''))
        self.setProperty('sg.away', F.team_name(away.get('name') or ''))
        self.setProperty('sg.home.logo', home.get('logo') or '')
        self.setProperty('sg.away.logo', away.get('logo') or '')
        self.setProperty('sg.home.tint', _colour(home, 'B31E3A5F'))
        self.setProperty('sg.away.tint', _colour(away, 'B34A2B20'))
        self.setProperty('sg.home.glow', _colour(home, '661E3A5F', '73'))
        self.setProperty('sg.away.glow', _colour(away, '664A2B20', '73'))
        self.setProperty('sg.home.solid', _colour(home, 'FF2B4A75', 'FF'))
        self.setProperty('sg.away.solid', _colour(away, 'FF7A3B2B', 'FF'))
        self.setProperty('sg.home.ink', _ink(home))
        self.setProperty('sg.away.ink', _ink(away))
        self.setProperty('sg.home.short', _club(home))
        self.setProperty('sg.away.short', _club(away))
        self.setProperty('sg.live', '1' if data.get('state') == 'in' else '')
        score = '%s - %s' % (home.get('score'), away.get('score')) if home.get('score') not in (None, '') else '-'
        self.setProperty('sg.score', score)
        self.setProperty('sg.status', data.get('status') or '')
        self.setProperty('sg.venue', data.get('venue') or '')

    def _tabs(self):
        names = {'stats': _t('الإحصائيات', 'Statistics'), 'lineups': _t('التشكيلة', 'Line-ups'),
                 'events': _t('الأحداث', 'Events'), 'table': _t('الترتيب', 'Table')}
        items = [_item(names[key], sel='1' if key == self.tab else '') for key in self.order]
        control = self.getControl(TABS)
        pos = control.getSelectedPosition()
        control.reset()
        control.addItems(items)
        if pos > 0:
            control.selectItem(pos)

    def _lineup(self, side, minutes):
        block = (self.data.get('lineups') or {}).get(side) or {}
        self.setProperty('sg.%s.formation' % side, _ltr(block.get('formation')))
        items = []

        def row(player):
            note = _position(player.get('pos'))
            when = minutes.get(player.get('name') or '') or player.get('minute') or ''
            if player.get('off'):
                note = '▼ %s  %s' % (when or '', note) if when else '▼  %s' % note
            elif player.get('on'):
                note = '▲ %s  %s' % (when or '', note) if when else '▲  %s' % note
            return _item(player.get('name') or '', note.strip(), None, num=player.get('number') or '')
        items += [row(p) for p in block.get('starters') or []]
        if block.get('bench'):
            items.append(_item(_t('البدلاء', 'Substitutes'), '', None, head='1'))
            items += [row(p) for p in block.get('bench') or []]
        return items

    def _table(self):
        ids = {str((self.data.get(s) or self.game.get(s) or {}).get('id') or '') for s in ('home', 'away')}
        names = {F.norm((self.data.get(s) or self.game.get(s) or {}).get('name') or '') for s in ('home', 'away')}
        items = []
        for row in self.table_rows or []:
            mine = (row.get('id') and row['id'] in ids) or F.norm(row.get('name') or '') in names
            items.append(_item(F.team_name(row.get('name') or ''), '', {'icon': row.get('logo') or ''},
                               rank=row.get('rank') or '', p=row.get('played') or '', w=row.get('won') or '',
                               d=row.get('drawn') or '', l=row.get('lost') or '', gd=_ltr(row.get('diff')),
                               pts=row.get('points') or '', mine='1' if mine else ''))
        return items

    def _fill(self, data):
        home_c = _colour(data.get('home'), 'FFFFFFFF', 'FF')
        away_c = _colour(data.get('away'), 'FFFFFFFF', 'FF')
        stats = [_item(row['name'], '', None, a=row['home'], b=row['away'], sa=max(row['home_step'], 1),
                       sb=max(row['away_step'], 1), ca=home_c, cb=away_c)
                 for row in data.get('stats') or []]
        events = [_item(row['text'], _word(row['kind']), None, minute=row['minute'], stripe=STRIPE.get(row['kind'], 'FFFFFFFF'),
                        side=row['side']) for row in data.get('events') or []]
        minutes = {}
        for row in data.get('events') or []:
            if row.get('kind') == 'sub':
                came, _sep, went = str(row.get('text') or '').partition(' ← ')
                for name in (came, went):
                    if name:
                        minutes[name.strip()] = row.get('minute') or ''
        home_xi, away_xi = self._lineup('home', minutes), self._lineup('away', minutes)
        for cid, items in ((STATS, stats), (EVENTS, events), (HOME_XI, home_xi), (AWAY_XI, away_xi),
                           (TABLE, self._table())):
            control = self.getControl(cid)
            pos = control.getSelectedPosition()
            control.reset()
            control.addItems(items)
            if 0 < pos < len(items):
                control.selectItem(pos)
        self.counts = {'stats': len(stats), 'events': len(events), 'lineups': len(home_xi) + len(away_xi),
                       'table': len(self.table_rows or [])}
        self._empty()
        self._wire()

    def _empty(self):
        counts = getattr(self, 'counts', None)
        if counts is None:
            self.setProperty('sg.none', _t('أجيب بيانات المباراة…', 'Reading the game…'))
            return
        words = {'stats': _t('ما فيه إحصائيات للحين', 'No statistics yet'),
                 'lineups': _t('التشكيلة ما نزلت للحين', 'No line-ups yet'),
                 'events': _t('ما صار شي للحين', 'Nothing has happened yet'),
                 'table': _t('ما فيه جدول لهالبطولة', 'No table for this competition')}
        self.setProperty('sg.none', '' if counts.get(self.tab) else words[self.tab])

    def _wire(self):
        try:
            tabs = self.getControl(TABS)
            if self.tab == 'lineups':
                home, away = self.getControl(HOME_XI), self.getControl(AWAY_XI)
                # the home club first: on the reading side either way (the window is mirrored)
                target = home if home.size() else away
            else:
                target = self.getControl({'stats': STATS, 'events': EVENTS, 'table': TABLE}[self.tab])
            tabs.controlDown(target if target.size() else tabs)
        except (RuntimeError, TypeError):
            pass

    def _pick(self):
        position = self.getControl(TABS).getSelectedPosition()
        tab = self.order[min(len(self.order) - 1, max(0, position))]
        if tab == self.tab:
            return
        self.tab = tab
        with self._lock:
            self.setProperty('sg.view', tab)
            self._tabs()
            self._empty()
            self._wire()

    def onAction(self, action):
        aid = action.getId()
        if aid in A_BACK:
            self.close_window()
        elif aid in (A_LEFT, A_RIGHT) and self.getFocusId() == TABS:
            self._pick()

    def onClick(self, cid):
        if cid == TABS:
            self._pick()

    def close_window(self):
        self.closing = True
        self.close()

    def on_cover(self):
        pass

    def on_uncover(self):
        pass

    def on_close(self):
        self.closing = True
        from .app import join_briefly
        join_briefly(self._threads)


def open_game(app, game):
    from . import ui_size
    window = GameWindow(ui_size.xml('dexhub_sportgame.xml'), app.addon_path, 'Default', '1080i', game=game)
    app._show(window)
    del window
