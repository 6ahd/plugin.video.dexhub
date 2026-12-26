# -*- coding: utf-8 -*-
"""v5.10.680: which phones may use the phone remote (phone_remote.py), one mark for each.

The link alone lets nobody in. A phone comes in once, by one of two ways, both need the TV in sight:
  * it scans the QR on the TV: its link carries a key that changes every ten minutes
  * it opens the link and writes the number the TV shows
It then holds a mark of its own in a cookie; the TV keeps the mark's hash, with the phone's kind and the days it came,
beside the link's token in phone_remote.json. Forgetting a phone removes its line: its next request finds the door shut.
No Kodi module here (tests/test_phone_doors.py)."""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

COOKIE = 'dexphone'
KEY_SECONDS, CODE_SECONDS, SHOW_AGAIN = 600, 300, 25
TRIES, REST_SECONDS, MOST = 5, 600, 24


def hashed(mark):
    return hashlib.sha256(mark.encode('utf-8', 'replace')).hexdigest()


def same(one, other):
    return bool(one) and hmac.compare_digest(str(one).encode('utf-8', 'replace'), str(other).encode('utf-8', 'replace'))


def kind(agent):
    agent = agent or ''
    for word, name in (('iPhone', 'iPhone'), ('iPad', 'iPad')):
        if word in agent:
            return name
    if 'Android' in agent:
        found = re.search(r'Android [\d.]+; ([^;)]{2,40}?)(?: Build/[^;)]*)?[;)]', agent)
        return 'Android' if not found or found.group(1).strip() == 'K' else found.group(1).strip()
    return next((name for word, name in (('Macintosh', 'Mac'), ('Windows', 'Windows'), ('Linux', 'Linux')) if word in agent), 'Phone')


def cookie(header):
    for part in (header or '').split(';'):
        name, _, value = part.strip().partition('=')
        if name == COOKIE:
            return value
    return ''


class Doors:
    def __init__(self, path, now=time.time):
        self.path, self.now, self.lock = path, now, threading.RLock()
        self.keys, self.code, self.wrong, self.rest = [], {}, 0, 0

    # ---------------------------------------------------------- the phones
    def _read(self):
        try:
            with open(self.path, encoding='utf-8') as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, phones):
        data = dict(self._read(), phones=phones)
        with open(self.path + '.new', 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
        os.replace(self.path + '.new', self.path)

    def phones(self):
        """[{h, name, came, seen}], the last seen first."""
        rows = [row for row in self._read().get('phones') or [] if isinstance(row, dict) and row.get('h')]
        return sorted(rows, key=lambda row: -(row.get('seen') or 0))

    def known(self, mark):
        if not mark:
            return False
        with self.lock:
            rows, mine = self.phones(), hashed(mark)
            row = next((r for r in rows if same(r['h'], mine)), None)
            if row is None:
                return False
            if self.now() - (row.get('seen') or 0) > 6 * 3600:
                row['seen'] = int(self.now())
                try:
                    self._write(rows)
                except OSError:
                    pass
            return True

    def let_in(self, agent):
        with self.lock:
            mark, at = secrets.token_urlsafe(24), int(self.now())
            self._write([{'h': hashed(mark), 'name': kind(agent), 'came': at, 'seen': at}] + self.phones()[:MOST - 1])
            return mark

    def forget(self, h=None):
        """One phone, or all of them."""
        with self.lock:
            self._write([] if h is None else [row for row in self.phones() if row['h'] != h])

    # ---------------------------------------------------------- the QR's key
    def key(self):
        """The key of the QR shown now; the one before it is good too, so a QR on the TV lasts ten minutes at least."""
        with self.lock:
            if not self.keys or self.now() - self.keys[0][1] >= KEY_SECONDS:
                self.keys = [(secrets.token_urlsafe(6), self.now())] + self.keys[:1]
            return self.keys[0][0]

    def good_key(self, key):
        with self.lock:
            return any([same(k, key or '') for k, at in self.keys if 0 <= self.now() - at < 2 * KEY_SECONDS])

    # ---------------------------------------------------------- the number on the TV
    def ask(self, show):
        """Put the number on the TV: show(number). False while the door rests after too many wrong ones."""
        with self.lock:
            now = self.now()
            if now < self.rest:
                return False
            if not self.code or now >= self.code['until']:
                self.code = {'n': '%04d' % secrets.randbelow(10000), 'until': now + CODE_SECONDS, 'shown': 0}
            if now - self.code['shown'] < SHOW_AGAIN:
                return True
            self.code.update(shown=now, until=now + CODE_SECONDS)       # its time counts from when it was last seen
            number = self.code['n']
        show(number)
        return True

    def answer(self, number, agent):
        """The phone's mark for the right number, or None."""
        with self.lock:
            now = self.now()
            if now < self.rest or not self.code or now >= self.code['until']:
                return None
            if same(self.code['n'], number):
                self.code, self.wrong = {}, 0
                return self.let_in(agent)
            self.wrong += 1
            if self.wrong >= TRIES:
                self.code, self.wrong, self.rest = {}, 0, now + REST_SECONDS
            return None


JOIN = r'''<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#08090b"><title>Dex Remote</title>
<style>
@font-face{font-family:Dex;font-weight:400;src:url(font?w=400);font-display:swap}@font-face{font-family:Dex;font-weight:700;src:url(font?w=700);font-display:swap}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}html,body{margin:0;background:#08090b;color:#f7f5f0;font:400 17px/1.6 Dex,-apple-system,system-ui,"Segoe UI",Tahoma,sans-serif}
body{min-height:100vh;min-height:100dvh;max-width:460px;margin:auto;padding:28px 24px;display:flex;flex-direction:column;justify-content:center;text-align:center}
svg{width:96px;height:96px;margin:0 auto 14px;fill:none;overflow:visible;filter:drop-shadow(0 0 22px rgba(143,123,255,.45))}h1{font-size:29px;line-height:1.3;margin:0 0 8px}p{color:#a3a5ad;margin:0 0 26px}
button{font:inherit;font-weight:700;border:0;border-radius:30px;padding:16px;width:100%;background:#f7f5f0;color:#08090b;cursor:pointer}button:disabled{opacity:.4}button.q{background:none;color:#a3a5ad;font-weight:400;margin-top:8px}
input{width:100%;direction:ltr;text-align:center;font:700 44px/1 Dex,system-ui;letter-spacing:.35em;padding:20px 0 20px .35em;border-radius:26px;border:2px solid rgba(255,255,255,.1);background:#18191d;color:#ffd98a;margin-bottom:14px;outline:0}input:focus{border-color:#8f7bff}
#bad{color:#ffb4ab;min-height:1.6em;margin:0 0 10px}[hidden]{display:none!important}
</style></head><body>
<svg viewBox="0 0 42 42"><defs><linearGradient id="g" x1="0" x2="1"><stop stop-color="#8f7bff"/><stop offset=".55" stop-color="#c3b6ff"/><stop offset="1" stop-color="#ffc24d"/></linearGradient></defs><path stroke="url(#g)" stroke-width="2.600" stroke-linecap="round" d="M21 21c-3.600-5-6-7.600-9.600-7.600a7.600 7.600 0 0 0 0 15.200c3.600 0 6-2.600 9.600-7.600s6-7.600 9.600-7.600a7.600 7.600 0 0 1 0 15.200c-3.600 0-6-2.600-9.600-7.600"/></svg>
<h1 id="h"></h1><p id="p"></p>
<form id="f" hidden><input id="n" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="off"><div id="bad" role="alert"></div><button id="go"></button></form>
<button id="ask"></button>
<script>
const AR='%LANG%'==='ar',T=(a,e)=>AR?a:e,$=i=>document.getElementById(i);document.documentElement.lang=AR?'ar':'en';document.documentElement.dir=AR?'rtl':'ltr';
$('h').textContent=T('جوال جديد؟','A new phone?');$('p').textContent=T('اكتب الرمز اللي يطلع على التلفزيون، مرة وحدة بس. أو امسح الباركود من التلفزيون.','Write the number the TV shows, just once. Or scan the QR on the TV.');
$('ask').textContent=T('أظهر الرمز على التلفزيون','Show the number on the TV');$('go').textContent=T('دخول','Come in');$('n').setAttribute('aria-label',T('الرمز','The number'));
const post=(p,b)=>fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json()).catch(()=>({off:1}));
const latin=t=>t.replace(/[٠-٩]/g,d=>'٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/\D/g,'').slice(0,4);
$('ask').onclick=()=>post('join/ask',{}).then(a=>{if(a.ok){$('f').hidden=false;$('bad').textContent='';$('ask').className='q';$('ask').textContent=T('ما طلع؟ أظهره مرة ثانية','Not there? Show it again');$('n').focus()}
else{$('p').textContent=a.off?T('التلفزيون ما يرد','The TV does not answer'):T('محاولات غلط كثيرة. جرّب بعد عشر دقايق، أو امسح الباركود.','Too many wrong tries. Try again in ten minutes, or scan the QR.')}});
$('n').oninput=()=>{$('n').value=latin($('n').value);if($('n').value.length===4)send()};let busy=0;
function send(){const n=$('n').value;if(busy||n.length!==4)return;busy=1;$('go').disabled=true;post('join/code',{n}).then(a=>{busy=0;$('go').disabled=false;if(a.ok)return location.reload();$('n').value='';$('bad').textContent=a.off?T('التلفزيون ما يرد','The TV does not answer'):T('الرمز غلط أو انتهى','Wrong number, or it has ended')})}
$('f').onsubmit=e=>{e.preventDefault();send()};
</script></body></html>'''
