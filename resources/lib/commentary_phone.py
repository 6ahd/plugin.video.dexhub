# -*- coding: utf-8 -*-
"""v5.10.675: the outside commentator from the phone (Dex Hub TV's DexCommentaryPhone.kt), on the
phone remote's page server (phone_remote.py: its token, the home network only), at <token>/audio.

GET  audio            the page
GET  audio/state      what plays, its commentator and delay, the match, the sources
POST audio/do  {cmd}  play {group, n} / again / stop / delay {by | set} / match / apply /
                      add {text} / token {provider, text}
"""
import json

import xbmcgui

from . import commentary as CM


def _sounds(group):
    if group == 'mine':
        return CM.mine()
    if group == 'shared':
        return CM.shared_sounds()
    provider = next((p for p in CM.PROVIDERS if p['id'] == group), None)
    token = CM.tokens().get(group) if provider else ''
    return CM.provider_sounds(provider, token) if token else []


def state():
    home = xbmcgui.Window(10000)
    live = CM.live_now()
    record = CM.remembered(home.getProperty(CM.P_KEY)) or {} if live else {}
    on = bool(live and CM.through_us() and record.get('on'))
    match = CM.match_state() if on else {}
    tokens = CM.tokens()
    groups = [{'id': p['id'], 'name': p['name'], 'token': bool(tokens.get(p['id'])), 'bot': p['bot'],
               'sounds': [s['name'].split(' · ', 1)[-1] for s in _sounds(p['id'])]} for p in CM.PROVIDERS]
    groups.append({'id': 'mine', 'name': CM._t('أصواتي', 'My sounds'), 'token': True,
                   'sounds': [s['name'] for s in CM.mine()]})
    groups.append({'id': 'shared', 'name': CM._t('القائمة المشتركة', 'Shared list'), 'token': True,
                   'sounds': [s['name'] for s in CM.shared_sounds()]})
    return {'live': live, 'channel': home.getProperty(CM.P_TITLE) or home.getProperty(CM.P_NAME) if live else '',
            'on': on, 'name': record.get('name') or '', 'again': bool(record.get('url')) and not on,
            'delay': int(record.get('delay') or 0), 'match': match, 'match_text': CM.match_text(match) if on else '',
            'groups': groups, 'lang': 'ar' if CM._arabic() else 'en'}


def do(body):
    cmd = str(body.get('cmd') or '')
    home = xbmcgui.Window(10000)
    record = CM.remembered(home.getProperty(CM.P_KEY)) or {}
    if not CM.live_now():
        return {'ok': False, 'why': CM._t('شغّل قناة على التلفزيون أول', 'Play a channel on the TV first')}
    if cmd == 'play':
        sounds = _sounds(str(body.get('group') or ''))
        try:
            sound = sounds[int(body.get('n'))]
        except (ValueError, TypeError, IndexError):
            return {'ok': False}
        chosen = {'url': sound['url'], 'name': sound.get('name') or '', 'kind': '',
                  'delay': (record.get('delay') or 0) if record.get('url') == sound['url'] else 0}
        return {'ok': CM.apply(chosen)}
    if cmd == 'again' and record.get('url'):
        return {'ok': CM.apply(dict(record))}
    if cmd == 'stop':
        CM.stop_commentary()
        return {'ok': True}
    if cmd == 'delay':
        if 'set' in body:
            CM.set_delay(int(round(float(body.get('set') or 0) * 1000)))
        else:
            CM.set_delay(int(record.get('delay') or 0) + int(body.get('by') or 0))
        return {'ok': True}
    if cmd == 'match':
        return {'ok': CM.start_match()}
    if cmd == 'apply':
        found = CM.match_state()
        if found.get('state') == 'found':
            CM.set_delay(int(found.get('delay') or 0))
            CM.clear_match()
            return {'ok': True}
        return {'ok': False}
    if cmd == 'add':
        return {'ok': True, 'added': CM.add_mine(str(body.get('text') or '')[:2000])}
    if cmd == 'token':
        provider = next((p for p in CM.PROVIDERS if p['id'] == body.get('provider')), None)
        token = CM.token_from(provider, body.get('text')) if provider else ''
        if token:
            data = CM.tokens()
            data[provider['id']] = token
            CM._save('tokens.json', data)
        return {'ok': bool(token)}
    return {'ok': False}


PAGE = r'''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<meta name="theme-color" content="#0b0d12"><title>Dex Hub · المعلق</title>
<style>
:root{--bg:#0b0d12;--card:#151922;--line:#232a36;--ink:#f3f2ef;--dim:#9aa3b2;--acc:#7c5cff}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.4 -apple-system,system-ui,"Segoe UI",Tahoma,sans-serif;padding:16px 14px 40px}
h1{font-size:13px;letter-spacing:.08em;color:var(--dim);margin:4px 2px 12px;text-transform:uppercase}
.card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px;margin-bottom:12px}
.big{font-size:20px;font-weight:700}.dim{color:var(--dim);font-size:14px}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
button{flex:1;min-width:58px;border:0;border-radius:12px;padding:12px 8px;background:#222838;color:var(--ink);font:600 15px system-ui}
button.acc{background:var(--acc)}button:active{transform:scale(.97)}
.delay{font-size:34px;font-weight:800;text-align:center;margin:6px 0}
input{width:100%;border:1px solid var(--line);background:#0f131a;color:var(--ink);border-radius:12px;padding:12px;font-size:16px}
details{border-top:1px solid var(--line);padding:10px 0}details:first-of-type{border-top:0}
summary{font-weight:700;list-style:none;cursor:pointer}summary span{float:inline-end;color:var(--dim);font-weight:500}
.item{padding:10px 8px;border-radius:10px;margin-top:4px;background:#1b2130}.item.on{background:var(--acc)}
.toast{position:fixed;inset-inline:14px;bottom:14px;background:#2b3245;padding:12px;border-radius:12px;display:none}
</style></head><body>
<h1 id="h"></h1>
<div class="card"><div class="dim" id="ch"></div><div class="big" id="now"></div>
 <div class="row"><button id="again" class="acc" onclick="go({cmd:'again'})"></button><button id="stop" onclick="go({cmd:'stop'})"></button></div></div>
<div class="card" id="dcard"><div class="dim" id="dl"></div><div class="delay" id="delay"></div>
 <div class="row"><button onclick="by(-1000)">−1</button><button onclick="by(-200)">−0.2</button><button onclick="by(200)">+0.2</button><button onclick="by(1000)">+1</button></div>
 <div class="row"><button onclick="by(-10000)">−10</button><button onclick="by(-5000)">−5</button><button onclick="go({cmd:'delay',set:0})">0</button><button onclick="by(5000)">+5</button><button onclick="by(10000)">+10</button></div>
 <div class="row"><input id="sec" inputmode="decimal" placeholder=""><button onclick="go({cmd:'delay',set:document.getElementById('sec').value.replace(',','.')})" id="setb"></button></div>
 <div class="row"><button class="acc" id="match" onclick="match()"></button></div><div class="dim" id="mt" style="margin-top:8px"></div></div>
<div class="card"><div id="groups"></div>
 <div class="row"><input id="link" placeholder="http://… · M3U"><button onclick="add()" id="addb"></button></div></div>
<div class="toast" id="toast"></div>
<script>
var S={},AR=true,T=function(a,e){return AR?a:e};
function api(p,b){return fetch(p,b?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}:{}).then(function(r){if(r.status===403)location.reload();return r.json()})}
function toast(t){var x=document.getElementById('toast');x.textContent=t;x.style.display='block';setTimeout(function(){x.style.display='none'},2200)}
function go(b){api('audio/do',b).then(function(r){if(r&&r.why)toast(r.why);load()})}
function by(ms){go({cmd:'delay',by:ms})}
function match(){if(S.match&&S.match.state=='found')go({cmd:'apply'});else go({cmd:'match'})}
function add(){var v=document.getElementById('link').value;go({cmd:'add',text:v});document.getElementById('link').value=''}
function tok(id){var v=prompt(T('الصق رسالة البوت أو التوكن','Paste the bot message or the token'));if(v)go({cmd:'token',provider:id,text:v})}
function sec(ms){var s=(ms/1000).toFixed(1);return (ms>0?'+':'')+s+T(' ث',' s')}
function draw(){AR=S.lang=='ar';document.documentElement.dir=AR?'rtl':'ltr';
 document.getElementById('h').textContent=T('المعلق الخارجي','Outside commentator');
 document.getElementById('ch').textContent=S.live?S.channel:T('شغّل قناة على التلفزيون','Play a channel on the TV');
 document.getElementById('now').textContent=S.on?S.name:(S.again?T('موقف','Off'):'—');
 var ag=document.getElementById('again');ag.style.display=S.again?'':'none';ag.textContent=T('شغّل مرة ثانية','Play again');
 var st=document.getElementById('stop');st.style.display=S.on?'':'none';st.textContent=T('صوت القناة','Channel sound');
 document.getElementById('dcard').style.display=S.on?'':'none';
 document.getElementById('dl').textContent=T('التأخير','Delay');document.getElementById('delay').textContent=sec(S.delay);
 document.getElementById('sec').placeholder=T('ثواني (سالب = المعلق متأخر)','seconds (negative: behind the picture)');
 document.getElementById('setb').textContent=T('اضبط','Set');document.getElementById('addb').textContent=T('أضف','Add');
 document.getElementById('match').textContent=S.match&&S.match.state=='found'?T('طبّق','Apply'):T('مطابقة تلقائية','Auto match');
 document.getElementById('mt').textContent=S.match_text||'';
 var g=document.getElementById('groups'),open={};[].forEach.call(g.querySelectorAll('details'),function(d){if(d.open)open[d.dataset.id]=1});g.innerHTML='';
 S.groups.forEach(function(gr){var d=document.createElement('details');d.dataset.id=gr.id;if(open[gr.id])d.open=true;
  var s=document.createElement('summary');s.textContent=gr.name;var c=document.createElement('span');c.textContent=gr.token?gr.sounds.length:T('يحتاج توكن','token needed');s.appendChild(c);d.appendChild(s);
  if(!gr.token){var b=document.createElement('button');b.textContent=T('أدخل التوكن','Enter the token');b.onclick=function(){tok(gr.id)};d.appendChild(b);
   var a=document.createElement('div');a.className='dim';a.textContent=gr.bot||'';d.appendChild(a)}
  gr.sounds.forEach(function(n,i){var it=document.createElement('div');it.className='item'+(S.on&&n==S.name?' on':'');it.textContent=n;it.onclick=function(){toast(n);go({cmd:'play',group:gr.id,n:i})};d.appendChild(it)});
  g.appendChild(d)})}
function load(){api('audio/state').then(function(s){S=s;draw()})}
load();setInterval(load,2500);
</script></body></html>'''
