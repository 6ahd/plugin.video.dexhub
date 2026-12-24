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

Routes, all under /<token>/:
  GET  ''          the page
  GET  state       {kb, heading, playing, time, total, lang}
  POST key         {k}            up / down / left / right / select / back / home /
                                  menu / info / osd / playpause / stop / rew / ff /
                                  volup / voldown / mute
  POST text        {text, done}
"""
import ipaddress
import json
import os
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

PORTS = range(8770, 8780)
KEYS = {'up': 'Action(Up)', 'down': 'Action(Down)', 'left': 'Action(Left)', 'right': 'Action(Right)',
        'select': 'Action(Select)', 'back': 'Action(Back)', 'home': 'ActivateWindow(Home)',
        'menu': 'Action(ContextMenu)', 'info': 'Action(Info)', 'osd': 'Action(ShowOSD)',
        'playpause': 'Action(PlayPause)', 'stop': 'Action(Stop)', 'rew': 'Action(StepBack)',
        'ff': 'Action(StepForward)', 'volup': 'Action(VolumeUp)', 'voldown': 'Action(VolumeDown)',
        'mute': 'Action(Mute)'}
KEYBOARD = 'Window.IsActive(virtualkeyboard) | Window.IsActive(numericinput)'
_state = {'server': None, 'url': ''}


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] phone remote: %s' % msg, level)


def _arabic():
    return (xbmcgui.Window(10000).getProperty('dhs.s.lang') or '').startswith('arabic')


def _token():
    folder = xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('profile'))
    path = os.path.join(folder, 'phone_remote.json')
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


def url():
    return _state['url']


def _rpc(method, params=None):
    return xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}}))


def _status():
    player = xbmc.Player()
    playing, at, total = '', 0, 0
    try:
        if player.isPlaying():
            playing = xbmc.getInfoLabel('VideoPlayer.TVShowTitle') or xbmc.getInfoLabel('Player.Title') or ''
            episode = xbmc.getInfoLabel('VideoPlayer.Episode')
            if episode and xbmc.getInfoLabel('VideoPlayer.Season'):
                playing += '  S%s:E%s' % (xbmc.getInfoLabel('VideoPlayer.Season'), episode)
            at, total = int(player.getTime()), int(player.getTotalTime())
    except Exception:
        pass
    return {'kb': bool(xbmc.getCondVisibility(KEYBOARD)),
            'heading': xbmc.getInfoLabel('Control.GetLabel(311)') or '',
            'playing': playing, 'time': at, 'total': total, 'lang': 'ar' if _arabic() else 'en'}


class _Handler(BaseHTTPRequestHandler):
    token = ''

    def log_message(self, *args):
        pass

    def _ok(self, body, kind='application/json; charset=utf-8'):
        data = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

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
        return path[len(prefix):]

    def do_GET(self):
        route = self._route()
        if route is None:
            return
        if route == '':
            return self._ok(PAGE, 'text/html; charset=utf-8')
        if route == 'state':
            return self._ok(json.dumps(_status()))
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
        try:
            length = min(int(self.headers.get('Content-Length') or 0), 8192)
            body = json.loads(self.rfile.read(length) or b'{}')
        except Exception:
            body = {}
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
    _Handler.token = _token()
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
    shown = False
    try:
        while not monitor.waitForAbort(0.5):
            open_now = bool(xbmc.getCondVisibility(KEYBOARD))
            if open_now and not shown:
                try:
                    from .plex_qr import qr_png
                    _state['url'] = 'http://%s:%d/%s/' % (_lan_ip(), server.server_address[1], _Handler.token)
                    home.setProperty('dhs.kb.qr', qr_png(_state['url'], box_size=6, border=2, family='kb_qr'))
                    home.setProperty('dhs.kb.caption', 'اكتب من جوالك' if _arabic() else 'Type on your phone')
                except Exception as exc:
                    _log('qr: %s' % exc, xbmc.LOGDEBUG)
                shown = True
            elif shown and not open_now:
                home.clearProperty('dhs.kb.qr')
                shown = False
    finally:
        home.clearProperty('dhs.kb.qr')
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
        if link and page:
            link = link + page
        if not link:
            xbmcgui.Dialog().ok('Dex Hub', 'الريموت من الجوال ما اشتغل بعد' if _arabic() else 'The phone remote is not running yet')
            return False
        image = qr_png(link, box_size=8, border=3, family='remote_qr')
        xbmc.executebuiltin('ShowPicture(%s)' % image)
        xbmcgui.Dialog().notification('Dex Hub', link, image, 20000, False)
    except Exception as exc:
        _log('show: %s' % exc, xbmc.LOGWARNING)
    return False


PAGE = r'''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#0b0d12">
<title>Dex Hub Remote</title>
<style>
:root{--bg:#0b0d12;--card:#161a22;--line:#ffffff14;--text:#f2f2f2;--muted:#a0a6b4;--accent:#8b5cf6}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:radial-gradient(120% 60% at 50% 0%,#1d1630 0%,var(--bg) 60%);color:var(--text);
font:16px/1.4 -apple-system,system-ui,"Segoe UI",Tahoma,sans-serif;min-height:100vh;padding:18px 16px 32px}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}
h1{font-size:20px;margin:0;font-weight:800;letter-spacing:.3px}.dot{width:10px;height:10px;border-radius:50%;background:#34c759;box-shadow:0 0 10px #34c759}
.now{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:12px 14px;margin-bottom:16px;min-height:52px}
.now b{display:block}.now small{color:var(--muted)}
.bar{height:5px;border-radius:3px;background:#ffffff1f;margin-top:8px;overflow:hidden}.bar i{display:block;height:100%;background:var(--accent);width:0}
.type{display:flex;gap:8px;margin-bottom:18px}.type input{flex:1;border-radius:14px;border:1px solid var(--line);background:var(--card);color:var(--text);padding:14px;font-size:17px}
.type button{border:0;border-radius:14px;background:var(--accent);color:#fff;font-weight:700;padding:0 18px;font-size:16px}
.kb{display:none;color:#ffd60a;font-size:14px;margin:-8px 0 12px}.kb.on{display:block}
.pad{position:relative;width:min(78vw,300px);height:min(78vw,300px);margin:6px auto 22px;border-radius:50%;
background:linear-gradient(160deg,#20252f,#12151c);border:1px solid var(--line);box-shadow:0 18px 40px #0008}
.pad button{position:absolute;border:0;background:none;color:var(--text);font-size:28px;width:33%;height:33%}
.pad .u{top:0;left:33.5%}.pad .d{bottom:0;left:33.5%}.pad .l{left:0;top:33.5%}.pad .r{right:0;top:33.5%}
.pad .ok{left:33.5%;top:33.5%;border-radius:50%;background:#ffffff12;border:1px solid var(--line);font-size:18px;font-weight:800}
.row{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:10px}
.row button{border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:16px;padding:14px 4px;font-size:14px}
.row button span{display:block;font-size:22px;line-height:1.1}
.row button i{font-style:normal}
.ltr{direction:ltr}
button:active{transform:scale(.96);filter:brightness(1.3)}
</style></head><body>
<header><h1>Dex Hub</h1><div class="dot" id="dot"></div></header>
<div class="now" id="now"><b id="np">—</b><small id="nt"></small><div class="bar"><i id="nb"></i></div></div>
<div class="kb" id="kb"></div>
<div class="type"><input id="t" autocomplete="off" autocorrect="off" enterkeyhint="send"><button id="send"></button></div>
<div class="pad"><button class="u" data-k="up">&#9650;</button><button class="l" data-k="left">&#9664;</button>
<button class="ok" data-k="select">OK</button><button class="r" data-k="right">&#9654;</button><button class="d" data-k="down">&#9660;</button></div>
<div class="row"><button data-k="back"><span>&#8617;</span><i data-l="back"></i></button><button data-k="home"><span>&#8962;</span><i data-l="home"></i></button>
<button data-k="menu"><span>&#9776;</span><i data-l="menu"></i></button><button data-k="info"><span>&#9432;</span><i data-l="info"></i></button></div>
<div class="row ltr"><button data-k="rew"><span>&#9194;</span></button><button data-k="playpause"><span>&#9199;</span></button>
<button data-k="stop"><span>&#9209;</span></button><button data-k="ff"><span>&#9193;</span></button></div>
<div class="row ltr"><button data-k="voldown"><span>&#128265;</span></button><button data-k="mute"><span>&#128263;</span></button>
<button data-k="volup"><span>&#128266;</span></button><button data-k="osd"><span>&#9881;</span></button></div>
<script>
const W={ar:{back:'رجوع',home:'الرئيسية',menu:'القائمة',info:'معلومات',send:'إرسال',ph:'اكتب هنا…',kb:'التلفزيون ينتظر الكتابة: ',idle:'ما فيه شي شغال'},
en:{back:'Back',home:'Home',menu:'Menu',info:'Info',send:'Send',ph:'Type here…',kb:'The TV waits for typing: ',idle:'Nothing playing'}};
let L=W.ar;const $=i=>document.getElementById(i);
function post(p,b){return fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json()).catch(()=>({}))}
document.querySelectorAll('[data-k]').forEach(b=>b.addEventListener('click',()=>{if(navigator.vibrate)navigator.vibrate(8);post('key',{k:b.dataset.k})}));
let timer=null;$('t').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>post('text',{text:$('t').value,done:false}),250)});
function send(){post('text',{text:$('t').value,done:true}).then(r=>{if(r.ok)$('t').value=''})}
$('send').addEventListener('click',send);$('t').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();send()}});
function fmt(s){s=Math.max(0,s|0);const h=s/3600|0,m=(s%3600)/60|0,x=s%60;return (h?h+':':'')+String(m).padStart(h?2:1,'0')+':'+String(x).padStart(2,'0')}
function lang(l){L=W[l]||W.ar;document.documentElement.dir=l==='ar'?'rtl':'ltr';document.querySelectorAll('[data-l]').forEach(e=>e.textContent=L[e.dataset.l]);$('send').textContent=L.send;$('t').placeholder=L.ph}
function tick(){fetch('state').then(r=>r.json()).then(s=>{lang(s.lang);$('dot').style.background='#34c759';
$('np').textContent=s.playing||L.idle;$('nt').textContent=s.total?fmt(s.time)+' / '+fmt(s.total):'';$('nb').style.width=s.total?(100*s.time/s.total)+'%':'0';
$('kb').className='kb'+(s.kb?' on':'');$('kb').textContent=s.kb?L.kb+(s.heading||''):''}).catch(()=>{$('dot').style.background='#ff453a'})}
lang('ar');tick();setInterval(tick,1500);
</script></body></html>'''
