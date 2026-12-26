# -*- coding: utf-8 -*-
"""The phone as the TV's remote and keyboard (v5.10.657), as MegaNexus' RemotePlay.

A small page on the home network, always there while Kodi runs:
  * the remote: the arrows and OK, Back, Home, the menu, Info, play / pause,
    stop, steps back and forward, and the volume
  * the keyboard: what you type on the phone goes into the keyboard open on the
    TV (Input.SendText); Enter finishes it
  * what plays, and whether the TV waits for typing
When the TV's keyboard opens, its QR code shows beside it (skin.dexhub's
DialogKeyboard: Window(Home).Property(dhs.kb.qr)): scan it and type.

Security: one random token in the page's path (kept in the add-on's data, so a
phone's bookmark keeps working), answers only to addresses of the home network
(10/8, 172.16/12, 192.168/16, 127/8, fe80::/10), never a password or a file.
v5.10.680: and a mark for each phone (phone_doors.py): the QR's key or the number on the TV lets a phone in once,
"phones" in the control centre forgets it. Requests from this device itself need none (the system add-on's
remote stands in front of this one and has its own phones).

Routes, all under /<token>/:
  GET  ''          the page
  GET  state       {kb, heading, playing, time, total, lang}
  POST key         {k}            up / down / left / right / select / back / home /
                                  menu / info / osd / playpause / stop / rew / ff /
                                  volup / voldown / mute
  POST text        {text, done}
The page is phone_remote_page.py; with it came:
  GET  art         the artwork of what plays (the TV reads it: no address or token reaches the phone)
  POST seek        {percent}
  POST volume      {level}
  POST track       {kind: subtitle / audio, index}   (subtitle -1: off)
v5.10.676, the library and the page's own letters (phone_library.py):
  GET  library     {rows: [{t, p, items: [{i, t, s, p, art}]}]}, the Home rows as the TV last drew them
  GET  pic?i=      an item's picture, read by the TV; only the marks handed out by library
  GET  font?w=     the skin's Arabic letters (400 / 600 / 700)
  POST open        {i}      opens it on the TV, as OK on its card does
  POST search      {q}      Dex Hub's search on the TV, with these words
v5.10.680:
  GET  picture     what the film has and what reaches the TV (phone_picture.py); {} with nothing playing
  GET  power       [{k, ask}], the power menu's rows that work on this device and suit a phone
  POST power       {k}      one of them, once the page has asked
  GET  ?j=         the QR's key: lets the phone in, then the plain page
  POST join/ask    the number on the TV          POST join/code  {n}
"""
import hashlib
import ipaddress
import json
import os
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

PORTS = range(8770, 8780)
KEYS = {'up': 'Action(Up)', 'down': 'Action(Down)', 'left': 'Action(Left)', 'right': 'Action(Right)',
        'select': 'Action(Select)', 'back': 'Action(Back)', 'home': 'ActivateWindow(Home)',
        'menu': 'Action(ContextMenu)', 'info': 'Action(Info)', 'osd': 'Action(OSD)',
        'playpause': 'Action(PlayPause)', 'stop': 'Action(Stop)', 'rew': 'Action(StepBack)',
        'ff': 'Action(StepForward)', 'volup': 'Action(VolumeUp)', 'voldown': 'Action(VolumeDown)',
        'mute': 'Action(Mute)', 'subminus': 'Action(SubtitleDelayMinus)', 'subplus': 'Action(SubtitleDelayPlus)',
        'audminus': 'Action(AudioDelayMinus)', 'audplus': 'Action(AudioDelayPlus)'}
KEYBOARD = 'Window.IsActive(virtualkeyboard) | Window.IsActive(numericinput)'
ART_MAX = 12 * 1024 * 1024
# the power menu's rows a phone may run (power_menu.CATALOG), True: the page asks first
POWER = (('tv_off', False), ('tv_on', False), ('suspend', True), ('restart_kodi', True), ('reboot', True), ('android', True),
         ('windows', True), ('power_off', True), ('exit_kodi', True))
_state = {'server': None, 'url': '', 'doors': None}
DOOR = 'dhs.remote.door'                    # Window(Home): the QR's key, for the QRs other parts of Dex Hub draw


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] phone remote: %s' % msg, level)


def _arabic():
    return (xbmcgui.Window(10000).getProperty('dhs.s.lang') or '').startswith('arabic')


def _file():
    folder = xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('profile'))
    return os.path.join(folder, 'phone_remote.json')


def _token():
    path = _file()
    folder = os.path.dirname(path)
    try:
        with open(path, encoding='utf-8') as handle:
            token = json.load(handle).get('token') or ''
        if len(token) >= 20:
            return token
    except Exception:
        pass
    token = secrets.token_urlsafe(18)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'token': token}, handle)
    except Exception:
        pass
    return token


def _home_network(address):
    try:
        ip = ipaddress.ip_address(address.split('%')[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except Exception:
        return False


def _own(address):
    """True for this device itself."""
    try:
        ip = ipaddress.ip_address(address.split('%')[0])
        return bool(ip.is_loopback or (ip.version == 6 and ip.ipv4_mapped and ip.ipv4_mapped.is_loopback))
    except ValueError:
        return False


def _show_number(number):
    """The number a new phone has to write, on the TV."""
    if xbmc.getCondVisibility('System.ScreenSaverActive | System.DPMSActive'):
        _call('Input.ExecuteAction', {'action': 'noop'})        # wakes the screen: the number would stay under it
    # the number on the first line, the larger one
    xbmcgui.Dialog().notification(('رمز الجوال: %s' if _arabic() else "The phone's number: %s") % number,
                                  'اكتبه في الجوال الجديد' if _arabic() else 'Write it on the new phone', xbmcgui.NOTIFICATION_INFO, 25000, True)


def url():
    return _state['url']


def door_url(page=''):
    """The link for a QR on the TV: with the key that lets a phone in ('' when the remote is not running)."""
    home = xbmcgui.Window(10000)
    link, key = _state['url'] or home.getProperty('dhs.remote.url'), home.getProperty(DOOR)
    return link + page + ('?j=' + key if key else '') if link else ''


def _rpc(method, params=None):
    return xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}}))


def _call(method, params=None):
    try:
        return json.loads(_rpc(method, params)).get('result')
    except Exception:
        return None


def _video_player():
    for row in _call('Player.GetActivePlayers') or []:
        if isinstance(row, dict) and row.get('type') == 'video':
            return row.get('playerid')
    return None


def _seconds(value):
    value = value if isinstance(value, dict) else {}
    return int(value.get('hours') or 0) * 3600 + int(value.get('minutes') or 0) * 60 + int(value.get('seconds') or 0)


def _tracks(rows):
    return [{'index': row.get('index'), 'name': str(row.get('name') or '')[:90], 'language': str(row.get('language') or '')[:12]}
            for row in rows or [] if isinstance(row, dict) and isinstance(row.get('index'), int)]


def _art():
    """The playing title's own picture, as Kodi names it."""
    for name in ('Player.Art(fanart)', 'Player.Art(tvshow.fanart)', 'Player.Art(landscape)', 'Player.Art(poster)', 'Player.Art(thumb)'):
        path = xbmc.getInfoLabel(name) or ''
        if path and not path.startswith('Default'):
            return path
    return ''


def _art_bytes():
    return _picture(_art())


def _picture(path):
    """A picture's bytes and kind, read by the TV; anything that is not a picture is nothing."""
    if not path:
        return None, ''
    handle = xbmcvfs.File(path)
    try:
        data = bytes(handle.readBytes(ART_MAX + 1))
    finally:
        handle.close()
    if len(data) > ART_MAX:
        return None, ''
    for magic, kind in ((b'\xff\xd8\xff', 'image/jpeg'), (b'\x89PNG', 'image/png'), (b'GIF8', 'image/gif')):
        if data.startswith(magic):
            return data, kind
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return data, 'image/webp'
    return None, ''


def _name():
    """The device's name; Kodi's own default is 'Kodi (<host>)'."""
    name = (xbmc.getInfoLabel('System.FriendlyName') or '').strip()
    if name.lower().startswith('kodi'):
        name = name[4:].strip(' ()')
    return (name[:-6] if name.endswith('.local') else name)[:40]


def _status():
    app = _call('Application.GetProperties', {'properties': ['volume', 'muted']}) or {}
    out = {'kb': bool(xbmc.getCondVisibility(KEYBOARD)), 'heading': xbmc.getInfoLabel('Control.GetLabel(311)') or '',
           'playing': '', 'sub': '', 'time': 0, 'total': 0, 'paused': False, 'art': '', 'delay': '',
           'subs': [], 'audio': [], 'subon': False, 'subi': None, 'audi': None,
           'volume': int(app.get('volume') or 0), 'muted': bool(app.get('muted')), 'lang': 'ar' if _arabic() else 'en',
           'name': _name(), 'adelay': ''}
    player = _video_player()
    if player is None:
        return out
    now = _call('Player.GetProperties', {'playerid': player, 'properties': [
        'time', 'totaltime', 'speed', 'audiostreams', 'currentaudiostream', 'subtitles', 'currentsubtitle', 'subtitleenabled']}) or {}
    show, title = xbmc.getInfoLabel('VideoPlayer.TVShowTitle'), xbmc.getInfoLabel('Player.Title')
    season, episode = xbmc.getInfoLabel('VideoPlayer.Season'), xbmc.getInfoLabel('VideoPlayer.Episode')
    out['playing'] = show or title or 'Dex Hub'
    if show:
        out['sub'] = ' · '.join(x for x in ('S%s:E%s' % (season, episode) if season and episode else '', title if title != show else '') if x)
    else:
        out['sub'] = xbmc.getInfoLabel('VideoPlayer.Year') or ''
    art = _art()
    out.update({
        'time': _seconds(now.get('time')), 'total': _seconds(now.get('totaltime')), 'paused': now.get('speed') == 0,
        # a mark that changes with the picture, never its address (it can hold a server's token)
        'art': hashlib.sha256(art.encode('utf-8')).hexdigest()[:12] if art else '',
        'delay': xbmc.getInfoLabel('Player.SubtitleDelay') or '', 'adelay': xbmc.getInfoLabel('Player.AudioDelay') or '',
        'subs': _tracks(now.get('subtitles')), 'audio': _tracks(now.get('audiostreams')), 'subon': bool(now.get('subtitleenabled')),
        'subi': (now.get('currentsubtitle') or {}).get('index'), 'audi': (now.get('currentaudiostream') or {}).get('index')})
    return out


def _picture_facts():
    if _video_player() is None:
        return {}
    from . import phone_picture

    def get(name):
        text = (xbmc.getInfoLabel(name) or '').strip()
        return '' if text == name or text.lower() in ('n/a', 'unknown', 'none') else text
    return phone_picture.read(get)


def _power_rows():
    from . import power_menu
    return [{'k': key, 'ask': ask} for key, ask in POWER if power_menu.works(key)]


def _power(key):
    """True when the row is one a phone may run here; it runs a moment later, once the phone has its answer."""
    from . import power_menu
    if key not in dict(POWER) or not power_menu.works(key):
        return False
    _log('power: %s' % key)
    threading.Timer(.4, power_menu.run, kwargs={'key': key}).start()
    return True


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return min(high, max(low, value))


def _do(route, body):
    """seek, volume, track: True when Kodi took it."""
    if route == 'volume':
        level = _number(body.get('level'), 0, 100)
        return level is not None and _call('Application.SetVolume', {'volume': int(level)}) is not None
    player = _video_player()
    if player is None:
        return False
    if route == 'seek':
        percent = _number(body.get('percent'), 0, 100)
        return percent is not None and _call('Player.Seek', {'playerid': player, 'value': {'percentage': float(percent)}}) is not None
    kind, index = body.get('kind'), body.get('index')
    if isinstance(index, bool) or not isinstance(index, int):
        return False
    if kind == 'audio' and index >= 0:
        return _call('Player.SetAudioStream', {'playerid': player, 'stream': index}) == 'OK'
    if kind == 'subtitle':
        params = {'playerid': player, 'subtitle': index, 'enable': True} if index >= 0 else {'playerid': player, 'subtitle': 'off'}
        return _call('Player.SetSubtitle', params) == 'OK'
    return False


class _Handler(BaseHTTPRequestHandler):
    token = ''

    def log_message(self, *args):
        pass

    def _ok(self, body, kind='application/json; charset=utf-8', keep=0, mark=''):
        data = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'private, max-age=%d' % keep if keep else 'no-store')
        if mark:
            self._mark(mark)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _mark(self, mark):
        from .phone_doors import COOKIE
        self.send_header('Set-Cookie', '%s=%s; Path=/%s/; Max-Age=34000000; HttpOnly; SameSite=Lax' % (COOKIE, mark, self.token))

    def _agent(self):
        return self.headers.get('User-Agent') or ''

    def _go(self, route, mark=''):
        self.send_response(302)
        self.send_header('Location', '/%s/%s' % (self.token, route))
        self.send_header('Cache-Control', 'no-store')
        if mark:
            self._mark(mark)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def _inside(self, route):
        """True when this phone may have the route; else it has its answer here."""
        from . import phone_doors
        doors, page = _state['doors'], self.command == 'GET' and route in ('', 'audio')
        key = dict(parse_qsl(self.path.partition('?')[2])).get('j') if page else None
        mark = phone_doors.cookie(self.headers.get('Cookie'))
        if _own(self.client_address[0]) or doors.known(mark):
            if key is None:
                return True
            self._go(route)                     # the plain link in the phone's bar: a copy of it lets nobody in
        elif key and doors.good_key(key):
            _log('a phone came in by the QR: %s' % phone_doors.kind(self._agent()))
            self._go(route, doors.let_in(self._agent()))
        elif page:
            self._ok(phone_doors.JOIN.replace('%LANG%', 'ar' if _arabic() else 'en'), 'text/html; charset=utf-8')
        elif self.command == 'GET' and route == 'font':
            return True
        elif self.command == 'POST' and route == 'join/ask':
            self._ok(json.dumps({'ok': doors.ask(_show_number)}))
        elif self.command == 'POST' and route == 'join/code':
            mark = doors.answer(str(self._body().get('n') or ''), self._agent())
            if mark:
                _log('a phone came in by its number: %s' % phone_doors.kind(self._agent()))
            self._ok(json.dumps({'ok': bool(mark)}), mark=mark or '')
        else:
            self.send_error(403)
        return False

    def _body(self):
        try:
            length = min(int(self.headers.get('Content-Length') or 0), 8192)
            body = json.loads(self.rfile.read(length) or b'{}')
        except Exception:
            body = {}
        return body if isinstance(body, dict) else {}

    def _route(self):
        if not _home_network(self.client_address[0]):
            self.send_error(403)
            return None
        prefix = '/%s/' % self.token
        path = self.path.split('?', 1)[0]
        if path == prefix[:-1]:
            path = prefix
        if not path.startswith(prefix):
            self.send_error(404)
            return None
        route = path[len(prefix):]
        return route if self._inside(route) else None

    def do_GET(self):
        route = self._route()
        if route is None:
            return
        if route == '':
            from .phone_remote_page import PAGE
            from . import phone_doors           # the mark again: a phone in use keeps it past the browser's limit
            return self._ok(PAGE, 'text/html; charset=utf-8', mark='' if _own(self.client_address[0]) else phone_doors.cookie(self.headers.get('Cookie')))
        if route == 'art':
            try:
                data, kind = _art_bytes()
            except Exception as exc:
                _log('art: %s' % exc, xbmc.LOGDEBUG)
                data, kind = None, ''
            return self._ok(data, kind) if data else self.send_error(404)
        if route in ('library', 'pic', 'font'):
            from . import phone_library as library
            query = dict(parse_qsl(self.path.partition('?')[2]))
            try:
                if route == 'library':
                    return self._ok(json.dumps({'rows': library.rows()}))
                if route == 'font':
                    data, kind = library.font(query.get('w'))
                else:
                    data, kind = _picture(library.picture(query.get('i')))
            except Exception as exc:
                _log('%s: %s' % (route, exc), xbmc.LOGDEBUG)
                data, kind = None, ''
            if route == 'library':
                return self._ok(json.dumps({'rows': []}))
            return self._ok(data, kind, keep=86400) if data else self.send_error(404)
        if route == 'state':
            return self._ok(json.dumps(_status()))
        if route in ('picture', 'power'):
            try:
                return self._ok(json.dumps(_picture_facts() if route == 'picture' else _power_rows()))
            except Exception as exc:
                _log('%s: %s' % (route, exc), xbmc.LOGWARNING)
                return self._ok('{}' if route == 'picture' else '[]')
        # v5.10.675: the outside commentator's page (commentary_phone.py)
        if route == 'audio':
            from .commentary_phone import PAGE as AUDIO
            return self._ok(AUDIO, 'text/html; charset=utf-8')
        if route == 'audio/state':
            from . import commentary_phone
            return self._ok(json.dumps(commentary_phone.state()))
        self.send_error(404)

    def do_POST(self):
        route = self._route()
        if route is None:
            return
        body = self._body()
        if route in ('seek', 'volume', 'track'):
            return self._ok(json.dumps({'ok': bool(_do(route, body))}))
        if route == 'power':
            return self._ok(json.dumps({'ok': _power(str(body.get('k') or ''))}))
        if route in ('open', 'search'):
            from . import phone_library as library
            builtin = library.builtin(body.get('i')) if route == 'open' else library.search(body.get('q'))
            if builtin:
                xbmc.executebuiltin(builtin)
            return self._ok(json.dumps({'ok': bool(builtin)}))
        if route == 'key':
            builtin = KEYS.get(str(body.get('k') or ''))
            if builtin:
                xbmc.executebuiltin(builtin)
            return self._ok(json.dumps({'ok': bool(builtin)}))
        if route == 'audio/do':
            from . import commentary_phone
            try:
                answer = commentary_phone.do(body)
            except Exception as exc:
                _log('commentary: %s' % exc, xbmc.LOGWARNING)
                answer = {'ok': False}
            return self._ok(json.dumps(answer))
        if route == 'text':
            text = str(body.get('text') or '')[:500]
            done = bool(body.get('done'))
            if xbmc.getCondVisibility(KEYBOARD):
                _rpc('Input.SendText', {'text': text, 'done': done})
                return self._ok(json.dumps({'ok': True}))
            return self._ok(json.dumps({'ok': False, 'why': 'no keyboard'}))
        self.send_error(404)


def _lan_ip():
    try:
        from .qr_pair import _lan_ip as ip
        return ip()
    except Exception:
        return '127.0.0.1'


def run(monitor):
    """The service's thread: the page, and the QR beside the TV's keyboard."""
    from .phone_doors import Doors
    _Handler.token = _token()
    doors = _state['doors'] = Doors(_file())
    server = None
    for port in PORTS:
        try:
            server = ThreadingHTTPServer(('', port), _Handler)
            break
        except OSError:
            continue
    if server is None:
        _log('no free port', xbmc.LOGWARNING)
        return
    server.daemon_threads = True
    _state['server'] = server
    _state['url'] = 'http://%s:%d/%s/' % (_lan_ip(), server.server_address[1], _Handler.token)
    threading.Thread(target=server.serve_forever, name='DexHub-phone-remote-http', daemon=True).start()
    _log('on port %d' % server.server_address[1])
    home = xbmcgui.Window(10000)
    home.setProperty('dhs.remote.url', _state['url'])
    home.setProperty(DOOR, doors.key())
    shown = False
    try:
        while not monitor.waitForAbort(0.5):
            if home.getProperty(DOOR) != doors.key():
                home.setProperty(DOOR, doors.key())
            open_now = bool(xbmc.getCondVisibility(KEYBOARD))
            if open_now and not shown:
                try:
                    from .plex_qr import qr_png
                    _state['url'] = 'http://%s:%d/%s/' % (_lan_ip(), server.server_address[1], _Handler.token)
                    home.setProperty('dhs.kb.qr', qr_png(door_url(), box_size=6, border=2, family='kb_qr'))
                    home.setProperty('dhs.kb.caption', 'اكتب من جوالك' if _arabic() else 'Type on your phone')
                except Exception as exc:
                    _log('qr: %s' % exc, xbmc.LOGDEBUG)
                shown = True
            elif shown and not open_now:
                home.clearProperty('dhs.kb.qr')
                shown = False
    finally:
        home.clearProperty('dhs.kb.qr')
        home.clearProperty(DOOR)
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass


def show_qr(tr=None, page=''):
    """The control centre's entry: the page's QR on the TV, to scan (page: 'audio', the commentator's)."""
    try:
        from .plex_qr import qr_png
        link = _state['url'] or xbmcgui.Window(10000).getProperty('dhs.remote.url')
        if not link:
            xbmcgui.Dialog().ok('Dex Hub', 'الريموت من الجوال ما اشتغل بعد' if _arabic() else 'The phone remote is not running yet')
            return False
        image = qr_png(door_url(page), box_size=8, border=3, family='remote_qr')
        xbmc.executebuiltin('ShowPicture(%s)' % image)
        xbmcgui.Dialog().notification('Dex Hub', link, image, 8000, False)
    except Exception as exc:
        _log('show: %s' % exc, xbmc.LOGWARNING)
    return False


def show_phones():
    """The control centre's entry: the phones that came in, one of them or all to forget."""
    from .phone_doors import Doors
    import time
    doors, dialog = Doors(_file()), xbmcgui.Dialog()
    ar = _arabic()

    def when(row):
        # two phones of one kind are told apart by the time each came in
        came, seen = (time.strftime('%Y-%m-%d %H:%M', time.localtime(row.get(k) or 0)) for k in ('came', 'seen'))
        return ('دخل: \u2066%s\u2069  ·  آخر استخدام: \u2066%s\u2069' if ar else 'Came in: %s  ·  Last used: %s') % (came, seen[:10])
    while True:
        rows = doors.phones()
        if not rows:
            dialog.ok('جوالاتك' if ar else 'Your phones', 'ما فيه جوال مسجّل. امسح الباركود من «الجوال كريموت».' if ar
                      else 'No phone has come in yet. Scan the QR in "Phone as a remote".')
            return False
        items = [xbmcgui.ListItem(row.get('name') or 'Phone', when(row)) for row in rows]
        if len(rows) > 1:
            items.append(xbmcgui.ListItem('انسَ كل الجوالات' if ar else 'Forget every phone', ''))
        at = dialog.select('جوالاتك: اختر جوال تنساه' if ar else 'Your phones: pick one to forget', items, useDetails=True)
        if at < 0:
            return False
        row = rows[at] if at < len(rows) else None
        name = (row.get('name') or 'Phone') if row else ('كل الجوالات' if ar else 'every phone')
        if dialog.yesno('Dex Hub', ('تنسى %s؟ ما يقدر يتحكم إلا إذا دخل برمز جديد.' if ar
                                    else 'Forget %s? It needs a new number to come back.') % name):
            doors.forget(row['h'] if row else None)
