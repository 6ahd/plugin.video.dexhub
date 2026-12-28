# -*- coding: utf-8 -*-
"""v5.10.675: an outside commentator for a live channel (Dex Hub TV's, DexCommentary.kt).

What the viewer picks:
  * Fox FM and Anis FM: radio commentators behind a token from their Telegram bots;
  * my sounds: links the viewer added (M3U, a plain link);
  * the shared list (Dex Hub's own M3U of commentators).

The choice, its delay and on/off are kept per channel (its source and name, as Dex Hub TV does:
two subscriptions can both have a "beIN 1"), the 40 last channels. A channel with a commentator
kept on plays through commentary_mux's server, the commentator woven in as its first audio
track. The channel's own sound stays as a second track (Kodi's audio list).
"""
import hashlib
import json
import os
import re
import threading
import time
from urllib.parse import quote, urlencode

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import commentary_mux as MUX

HOME = xbmcgui.Window(10000)
KEEP = 40
SHARED_LISTS = ('https://blocks.dexworld.cc/dexhub/audio.m3u',
                'https://raw.githubusercontent.com/6ahd/DexHub-TV/main/audio/dexhub-audio.m3u')
# what is playing now (set by the Home's player, homeui/window.py)
P_KEY, P_NAME, P_URL, P_TITLE, P_LOGO, P_SID = ('dhs.live.ckey', 'dhs.live.cname', 'dhs.live.curl',
                                                'dhs.live.ctitle', 'dhs.live.clogo', 'dhs.live.csid')

# Fox and Anis as Dex Hub TV has them (DexCommentaryProviders.kt; the layout of AudioPulse's providers.json)
PROVIDERS = (
    {'id': 'fox', 'name': 'Fox FM', 'template': 'http://vulpfm.cc/{id}?token={token}',
     'bot': 'https://t.me/FoX_FM_Token_bot', 'pattern': r'([A-Z0-9]{8,16})',
     'channels': ['live1', 'live2', 'live3', 'live4'] + [str(n) for n in range(1, 10)] +
                 ['starzplay1', 'starzplay2', 'shasha1', 'shasha2', 'thmanyah1', 'thmanyah2', 'thmanyah3',
                  'shahid1', 'shahid2', 'alkass5', 'alkass6', 'alkass7', 'alkass8', 'xtra1', 'xtra2', 'xtra3',
                  'en1', 'en2', 'fr1', 'fr2']},
    {'id': 'anis', 'name': 'Anis FM', 'template': 'http://radio.anisfm.vip/live/{id}?token={token}',
     'bot': 'https://t.me/AnisFM_Tokens_bot', 'pattern': r'(?:التوكن|token)\s*[:=]?\s*([A-Za-z0-9]{6,})',
     'channels': ['mx/%d' % n for n in range(1, 7)] + ['mx/%dL' % n for n in range(1, 7)] +
                 ['pn/%d' % n for n in range(1, 10)] + ['pn/1EN', 'pn/2EN', 'pn/1FR', 'pn/2FR', 'it/1', 'it/2',
                  'gr/1', 'gr/2', 'sa/1', 'sa/2', 'sa/3', 'sha/1', 'sha/2', 'sha/XR1', 'sha/XR2', 'sha/K1', 'sha/K2']},
)
STEPS = ((-10000, '−10'), (-5000, '−5'), (-1000, '−1'), (-200, '−0.2'), (200, '+0.2'), (1000, '+1'),
         (5000, '+5'), (10000, '+10'))


def _arabic():
    return xbmc.getLanguage(xbmc.ISO_639_1) == 'ar'


def _t(ar, en):
    return ar if _arabic() else en


def _log(text):
    xbmc.log('[DexHub] commentary: %s' % text, xbmc.LOGINFO)


# ------------------------------------------------------------------ files
def _folder():
    path = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/commentary/')
    os.makedirs(path, exist_ok=True)
    return path


def _read(name, default):
    try:
        with open(os.path.join(_folder(), name), 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def _write(path, data):
    temp = path + '.new'
    with open(temp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(temp, path)


def _save(name, data):
    _write(os.path.join(_folder(), name), data)


# ------------------------------------------------------------------ per channel
def channel_key(src, name):
    return '%s|%s' % (src or '', (name or '').strip().lower())


def remembered(key):
    return (_read('channels.json', {}) or {}).get(key) or None


def remember(key, record):
    data = _read('channels.json', {}) or {}
    record = dict(record, at=int(time.time()))
    data[key] = record
    if len(data) > KEEP:
        for old in sorted(data, key=lambda k: data[k].get('at') or 0)[:len(data) - KEEP]:
            data.pop(old, None)
    _save('channels.json', data)


# ------------------------------------------------------------------ sources of commentators
def tokens():
    return _read('tokens.json', {}) or {}


def token_from(provider, text):
    """The token in whatever was pasted: the bot's message, a link with ?token=, or the token."""
    text = str(text or '').strip()
    found = re.search(r'[?&]token=([A-Za-z0-9]+)', text)
    if found:
        return found.group(1)
    found = re.search(provider['pattern'], text, re.I)
    if found:
        return found.group(1)
    return text if re.fullmatch(r'[A-Za-z0-9]{6,}', text) else ''


def provider_sounds(provider, token):
    return [{'name': '%s · %s' % (provider['name'], cid), 'url': provider['template'].format(id=cid, token=token),
             'origin': provider['id']} for cid in provider['channels']]


def parse_m3u(text):
    out, name, group, headers = [], '', '', {}
    for line in str(text or '').splitlines():
        line = line.strip()
        if line.startswith('#EXTINF'):
            name = line.rsplit(',', 1)[-1].strip()
            found = re.search(r'group-title="([^"]*)"', line)
            group = found.group(1) if found else ''
            headers = {}
        elif line.startswith('#EXTVLCOPT:http-user-agent='):
            headers['User-Agent'] = line.split('=', 1)[1]
        elif line.startswith('#EXTVLCOPT:http-referrer='):
            headers['Referer'] = line.split('=', 1)[1]
        elif line and not line.startswith('#') and re.match(r'(?i)(https?|rtmp|rtsp)://', line):
            url = line + ('|' + urlencode(headers) if headers and '|' not in line else '')
            out.append({'name': name or line.rsplit('/', 1)[-1], 'url': url, 'group': group, 'origin': 'list'})
            name, group, headers = '', '', {}
    return out


def shared_sounds(refresh=False):
    path = os.path.join(_folder(), 'shared.m3u')
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < 6 * 3600
    if refresh or not fresh:
        from urllib.request import Request, urlopen
        for url in SHARED_LISTS:
            try:
                with urlopen(Request(url, headers={'User-Agent': 'DexHub'}), timeout=8) as answer:
                    text = answer.read().decode('utf-8', 'replace')
                if '#EXTM3U' in text[:200] or '#EXTINF' in text:
                    with open(path + '.new', 'w', encoding='utf-8') as handle:
                        handle.write(text)
                    os.replace(path + '.new', path)
                    break
            except Exception as exc:
                _log('shared list %s: %s' % (url, exc))
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return parse_m3u(handle.read())
    except OSError:
        return []


def mine():
    return _read('mine.json', []) or []


def add_mine(text):
    """A link or an M3U list's address the viewer typed: its sounds go to "my sounds"."""
    text = str(text or '').strip()
    if not re.match(r'(?i)(https?|rtmp|rtsp)://', text):
        return 0
    found = []
    if re.search(r'(?i)\.m3u8?($|\?)', text.split('|', 1)[0]):
        try:
            from urllib.request import Request, urlopen
            with urlopen(Request(text.split('|', 1)[0], headers={'User-Agent': 'DexHub'}), timeout=8) as answer:
                body = answer.read(400000).decode('utf-8', 'replace')
            if '#EXTINF' in body:
                found = parse_m3u(body)
        except Exception:
            found = []
    if not found:
        found = [{'name': text.split('|', 1)[0].rstrip('/').rsplit('/', 1)[-1] or text, 'url': text, 'origin': 'mine'}]
    have = mine()
    urls = set(s['url'] for s in have)
    added = [dict(s, origin='mine') for s in found if s['url'] not in urls]
    _save('mine.json', have + added)
    return len(added)


# ------------------------------------------------------------------ playing
def _sid(key):
    return 'c' + hashlib.sha1(key.encode('utf-8')).hexdigest()[:14]


def address(sid):
    port = HOME.getProperty(MUX.PROP_PORT)
    return 'http://127.0.0.1:%s/comm/%s.ts' % (port, sid) if port.isdigit() else ''


def probe_kind(url, wait=6.0):
    """aac / mp3 / mp3lsf of a commentator, read from its first frames ('' when none came)."""
    plain, headers = MUX.split_url(url)
    cutter, ts = MUX.FrameCutter(), MUX.TsAudio()
    end = time.monotonic() + wait
    state = {'n': 0, 'ts': None}

    def sink(data):
        if state['ts'] is None:
            state['ts'] = data[:1] == b'\x47' and len(data) > MUX.TS and data[MUX.TS:MUX.TS + 1] == b'\x47'
        cutter.feed(ts.feed(data) if state['ts'] else data)
        state['n'] += len(data)
    try:
        MUX.read_stream(plain, headers, sink, lambda: not cutter.kind and time.monotonic() < end, sound=True)
    except Exception as exc:
        _log('probe %s: %s' % (plain, exc))
    return cutter.kind


def session(key, channel_url, record):
    """Writes the session file the server reads; returns its address ('' without the server)."""
    sid = _sid(key)
    folder = xbmcvfs.translatePath(MUX.FOLDER)
    os.makedirs(folder, exist_ok=True)
    _write(os.path.join(folder, sid + '.json'),
           {'channel': channel_url, 'audio': record.get('url') or '', 'delay': int(record.get('delay') or 0),
            'kind': record.get('kind') or '', 'name': record.get('name') or ''})
    return address(sid), sid


def plain_playing():
    try:
        return (xbmc.Player().getPlayingFile() or '').split('|', 1)[0]
    except Exception:
        return ''


def through_us():
    sid = HOME.getProperty(P_SID)
    return bool(sid) and plain_playing() == address(sid)


def wrap(src, name, stream):
    """The stream a channel plays from: through the server when its commentator is kept on."""
    key = channel_key(src, name)
    HOME.setProperty(P_KEY, key)
    HOME.setProperty(P_NAME, name or '')
    HOME.setProperty(P_URL, stream.get('url') or '')
    HOME.clearProperty(P_SID)
    record = remembered(key)
    url = stream.get('url') or ''
    if not record or not record.get('on') or not record.get('url') or not url.startswith('http'):
        return stream
    if stream.get('props', {}).get('inputstream') or (stream.get('mime') or '').endswith('dash+xml'):
        return stream                       # a DASH or adaptive stream: no TS to weave into
    proxied, sid = session(key, url, record)
    if not proxied:
        return stream
    HOME.setProperty(P_SID, sid)
    out = dict(stream, url=proxied, mime='video/mp2t', props={})
    return out


def as_channel(url):
    """The channel's own address for the server's one (the live panel compares what plays with it)."""
    if str(url or '').startswith('http://127.0.0.1:') and '/comm/' in url:
        return (HOME.getProperty(P_URL) or '').split('|', 1)[0] or url
    return url


def live_now():
    """True while the channel that wrap() saw plays (directly or through the server)."""
    playing = plain_playing()
    return bool(playing) and bool(HOME.getProperty(P_KEY)) and \
        as_channel(playing) == (HOME.getProperty(P_URL) or '').split('|', 1)[0]


def prepare(tile, stream):
    """wrap() for a tile of the Home's: its title and logo kept for a replay; (stream, through us)."""
    HOME.setProperty(P_TITLE, tile.get('title') or '')
    HOME.setProperty(P_LOGO, tile.get('logo') or '')
    try:
        out = wrap(tile.get('src') or '', tile.get('title') or '', stream)
    except Exception as exc:
        _log('wrap failed: %s' % exc)
        return stream, False
    return out, out is not stream


def handover(tile, playing):
    """A channel previewed on the Home went full screen: with its commentator kept on, it plays
    again through the server."""
    if not playing or not tile.get('src'):
        return
    stream, through = prepare(tile, {'url': playing})
    if through:
        _replay(stream['url'], tile.get('title') or '', tile.get('logo') or '')
        pick_track()


def pick_track(wait=15.0):
    """Kodi plays the commentator's track (the first) once the channel shows."""
    player = xbmc.Player()
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            if player.isPlayingVideo() and player.getAvailableAudioStreams():
                player.setAudioStream(0)
                return True
        except Exception:
            pass
        xbmc.sleep(200)
    return False


def _replay(url, title, logo):
    item = xbmcgui.ListItem(label=title or '', path=url)
    if '/comm/' in url and url.startswith('http://127.0.0.1:'):
        item.setMimeType('video/mp2t')       # the server's stream; the channel's own keeps its own kind
        item.setContentLookup(False)
    if logo:
        item.setArt({'icon': logo, 'thumb': logo})
    item.getVideoInfoTag().setTitle(title or '')
    # v5.10.683: as every channel plays; Player().play(url) crashed Kodi 22 when the commentator was stopped
    # (a playlist place left from the start before)
    from .homeui.player_handoff import play_video
    play_video(url, item)


def apply(record):
    """Plays the channel now with this commentator (or changes it while it plays)."""
    key = HOME.getProperty(P_KEY)
    direct = HOME.getProperty(P_URL)
    if not key or not direct:
        return False
    if not record.get('kind'):
        record['kind'] = probe_kind(record['url'])
        if not record['kind']:
            xbmcgui.Dialog().notification(_t('المعلق', 'Commentator'), _t('ما وصل صوت من هذا المعلق', 'No sound came from it'),
                                          xbmcgui.NOTIFICATION_WARNING, 4000)
            return False
    record['on'] = True
    old = remembered(key) or {}
    if old.get('url') != record.get('url'):
        record.setdefault('delay', 0)
    else:
        record.setdefault('delay', old.get('delay') or 0)
    remember(key, record)
    if through_us() and (old.get('kind') or record['kind']) == record['kind']:
        session(key, direct, record)        # the server reads it again: no new start
        pick_track(3.0)
        return True
    proxied, sid = session(key, direct, record)
    if not proxied:
        xbmcgui.Dialog().notification(_t('المعلق', 'Commentator'), _t('خدمة Dex Hub ما اشتغلت بعد', 'Dex Hub service not running'),
                                      xbmcgui.NOTIFICATION_WARNING, 4000)
        return False
    HOME.setProperty(P_SID, sid)
    _replay(proxied, HOME.getProperty(P_TITLE) or HOME.getProperty(P_NAME), HOME.getProperty(P_LOGO))
    pick_track()
    return True


def stop_commentary():
    key = HOME.getProperty(P_KEY)
    record = remembered(key) or {}
    if record:
        record['on'] = False
        remember(key, record)
    if through_us():
        HOME.clearProperty(P_SID)
        _replay(HOME.getProperty(P_URL), HOME.getProperty(P_TITLE) or HOME.getProperty(P_NAME), HOME.getProperty(P_LOGO))


def set_delay(ms):
    key = HOME.getProperty(P_KEY)
    record = remembered(key)
    if not record:
        return
    record['delay'] = max(-MUX.MAX_HOLD_MS, min(MUX.MAX_DELAY_MS, int(ms)))
    remember(key, record)
    if through_us():
        session(key, HOME.getProperty(P_URL), record)


# ------------------------------------------------------------------ auto match (commentary_mux._match)
def _session_path():
    sid = HOME.getProperty(P_SID)
    return os.path.join(xbmcvfs.translatePath(MUX.FOLDER), sid + '.json') if sid else ''


def start_match():
    """Asks the server to match the commentator with the picture (three looks, about 15-60 s)."""
    path = _session_path()
    if not path or not through_us():
        return False
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            conf = json.load(handle)
    except (OSError, ValueError):
        return False
    conf['match'] = '%d' % int(time.time() * 1000)
    _write(path, conf)
    return True


def match_state():
    """{state: listening / found / failed / unsupported, got, delay} of the last match, or {}."""
    path = _session_path()
    if not path:
        return {}
    try:
        with open(path[:-5] + '.match.json', 'r', encoding='utf-8') as handle:
            state = json.load(handle)
        with open(path, 'r', encoding='utf-8') as handle:
            asked = str(json.load(handle).get('match') or '')
    except (OSError, ValueError):
        return {}
    return state if asked and state.get('nonce') == asked else ({'state': 'listening', 'got': 0} if asked else {})


def clear_match():
    path = _session_path()
    try:
        os.remove(path[:-5] + '.match.json')
    except OSError:
        pass


def match_text(state):
    kind = state.get('state')
    if kind == 'listening':
        return _t('يسمع… %d/3', 'Listening… %d/3') % int(state.get('got') or 0)
    if kind == 'found':
        return _t('لقى %s — اضغط للتطبيق', 'Found %s — press to apply') % _seconds(int(state.get('delay') or 0))
    if kind == 'failed':
        return _t('ما لقى تطابق — جرّب مرة ثانية', 'No match — try again')
    if kind == 'unsupported':
        return _t('صوت القناة ما يدعم المطابقة', "The channel's sound can't be matched")
    return _t('يسمع القناة والمعلق ويضبط التأخير', 'Listens to both and sets the delay')


# ------------------------------------------------------------------ the menu
def _seconds(ms):
    return ('%+.1f' % (ms / 1000.0)).replace('+0.0', '0') + _t(' ث', ' s')


def _pick(heading, labels):
    return xbmcgui.Dialog().select(heading, labels)


def _choose_sound(heading, sounds, grouped=False):
    if grouped:
        groups = []
        for s in sounds:
            if (s.get('group') or '') not in groups:
                groups.append(s.get('group') or '')
        if len(groups) > 1:
            at = _pick(heading, [g or _t('بدون مجموعة', 'Ungrouped') for g in groups])
            if at < 0:
                return None
            sounds = [s for s in sounds if (s.get('group') or '') == groups[at]]
    if not sounds:
        xbmcgui.Dialog().notification(heading, _t('فاضية', 'Empty'), xbmcgui.NOTIFICATION_INFO, 2500)
        return None
    at = _pick(heading, [s['name'] for s in sounds])
    return sounds[at] if at >= 0 else None


def delay_menu():
    while True:
        record = remembered(HOME.getProperty(P_KEY)) or {}
        now = int(record.get('delay') or 0)
        labels = ['%s %s' % (label, _t('ث', 's')) for _ms, label in STEPS]
        labels += [_t('اكتب التأخير بالثواني', 'Type the delay in seconds'), _t('بدون تأخير', 'No delay')]
        at = _pick('%s: %s' % (_t('تأخير المعلق', 'Commentator delay'), _seconds(now)), labels)
        if at < 0:
            return
        if at < len(STEPS):
            set_delay(now + STEPS[at][0])
        elif at == len(STEPS):
            typed = xbmcgui.Dialog().input(_t('ثواني (سالب = المعلق متأخر عن الصورة)', 'Seconds (negative: commentator behind the picture)'),
                                           '%g' % (now / 1000.0))
            try:
                set_delay(int(round(float(typed.replace(',', '.')) * 1000)))
            except ValueError:
                pass
        else:
            set_delay(0)


def _provider_menu(provider):
    saved = tokens().get(provider['id'])
    if saved:
        choice = _pick(provider['name'], [_t('اختر المعلق', 'Pick a commentator'), _t('غيّر التوكن', 'Change the token')])
        if choice < 0:
            return None
        if choice == 0:
            return _choose_sound(provider['name'], provider_sounds(provider, saved))
    text = xbmcgui.Dialog().input('%s — %s %s' % (_t('الصق التوكن', 'Paste the token'), _t('من', 'from'), provider['bot']))
    token = token_from(provider, text)
    if not token:
        return None
    data = tokens()
    data[provider['id']] = token
    _save('tokens.json', data)
    return _choose_sound(provider['name'], provider_sounds(provider, token))


def menu():
    """v5.10.675: the commentator lives in the player's audio panel, as in Dex Hub TV (no window of its own)."""
    xbmc.executebuiltin('RunPlugin(plugin://plugin.video.dexhub/?action=skin_osd_subtitles&kind=audio&section=comm)')


def menu_dialogs():
    """The commentator menu of the channel playing now (Kodi's select dialogs; kept for a skin without the panel)."""
    key = HOME.getProperty(P_KEY)
    if not key or not HOME.getProperty(P_URL):
        xbmcgui.Dialog().notification(_t('المعلق', 'Commentator'), _t('شغّل قناة أول', 'Play a channel first'),
                                      xbmcgui.NOTIFICATION_INFO, 3000)
        return
    while True:
        record = remembered(key) or {}
        on = through_us() and record.get('on')
        rows, acts = [], []
        if on:
            rows.append('%s: %s' % (_t('المعلق', 'Commentator'), record.get('name') or ''))
            acts.append('none')
            rows.append('%s   ·   %s' % (_t('التأخير', 'Delay'), _seconds(int(record.get('delay') or 0))))
            acts.append('delay')
            rows.append(_t('صوت القناة الأصلي', "The channel's own sound"))
            acts.append('stop')
        elif record.get('url'):
            rows.append('%s: %s' % (_t('شغّل مرة ثانية', 'Play again'), record.get('name') or ''))
            acts.append('again')
        for provider in PROVIDERS:
            rows.append(provider['name'] + ('' if tokens().get(provider['id']) else '   ·   ' + _t('يحتاج توكن', 'token needed')))
            acts.append('p:' + provider['id'])
        rows.append(_t('أصواتي', 'My sounds'))
        acts.append('mine')
        rows.append(_t('القائمة المشتركة', 'Shared list'))
        acts.append('shared')
        rows.append(_t('أضف رابط صوت أو قائمة M3U', 'Add a sound link or an M3U list'))
        acts.append('add')
        at = _pick(_t('المعلق الخارجي', 'Outside commentator'), rows)
        if at < 0:
            return
        act = acts[at]
        chosen = None
        if act == 'delay':
            delay_menu()
            continue
        if act == 'stop':
            stop_commentary()
            return
        if act == 'again':
            chosen = record
        elif act.startswith('p:'):
            chosen = _provider_menu(next(p for p in PROVIDERS if p['id'] == act[2:]))
        elif act == 'mine':
            chosen = _choose_sound(_t('أصواتي', 'My sounds'), mine())
        elif act == 'shared':
            chosen = _choose_sound(_t('القائمة المشتركة', 'Shared list'), shared_sounds(), grouped=True)
        elif act == 'add':
            added = add_mine(xbmcgui.Dialog().input(_t('رابط الصوت أو القائمة', 'Sound or list link')))
            xbmcgui.Dialog().notification(_t('أصواتي', 'My sounds'), '%s %d' % (_t('انضاف', 'Added'), added),
                                          xbmcgui.NOTIFICATION_INFO, 2500)
            continue
        if chosen:
            record = {'url': chosen['url'], 'name': chosen.get('name') or '', 'kind': chosen.get('kind') or '',
                      'delay': chosen.get('delay', record.get('delay') if record.get('url') == chosen['url'] else 0)}
            if apply(record):
                return
