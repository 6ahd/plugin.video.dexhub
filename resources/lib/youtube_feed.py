# -*- coding: utf-8 -*-
"""YouTube in Dex Hub (v5.10.497): rows, series and search.

What youtube.com and the YouTube app ask YouTube for (its InnerTube API: no
key, no account), in the device's country (device_region):

- rows are searches YouTube answers for the country: series as their
  playlists (a Shami or Turkish series is a playlist of its episodes), new
  episodes, music, sport;
- a playlist opens as its episodes, in order;
- a video plays through the official YouTube add-on (plugin.video.youtube):
  its own quality and subtitle settings, and it keeps up with YouTube.
"""
import json
import os
import re
import threading
import time
from urllib.request import Request, urlopen

from . import device_region as R

API = 'https://www.youtube.com/youtubei/v1/%s?prettyPrint=false'
WEB_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
WEB_VERSION = '2.20261030.02.00'
TIMEOUT = 12
KEEP = 1800            # s a row is reused
_lock = threading.Lock()
_mem = {}


def _t(ar, en):
    return en if R.language() == 'en' else ar


def _log(text):
    try:
        import xbmc
        xbmc.log('[DexHub] youtube: %s' % text, xbmc.LOGINFO)
    except Exception:
        pass


# ------------------------------------------------------------ search filters
def params(kind='video', date='', length='', views=False):
    """YouTube's search filter (its protobuf, base64): kind video|playlist, date week|month, length long."""
    import base64
    inner = b''
    if date:
        inner += bytes([0x08, {'today': 2, 'week': 3, 'month': 4, 'year': 5}[date]])
    inner += bytes([0x10, {'video': 1, 'channel': 2, 'playlist': 3}[kind]])
    if length:
        inner += bytes([0x18, {'short': 1, 'long': 2, 'medium': 3}[length]])
    out = (bytes([0x08, 3]) if views else b'') + bytes([0x12, len(inner)]) + inner
    return base64.b64encode(out).decode()


# ------------------------------------------------------------ InnerTube
def network_guard():
    """IPv4 first where IPv6 goes nowhere (net_guard.py): a video waited 78 s there."""
    from . import net_guard
    net_guard.install()


def _web_context():
    return {'client': {'clientName': 'WEB', 'clientVersion': R.seen()[1] or WEB_VERSION,
                       'hl': R.language(), 'gl': R.country()}}


def _ask(endpoint, body):
    network_guard()
    context = _web_context()
    headers = {'User-Agent': WEB_UA, 'X-Youtube-Client-Name': '1', 'X-Youtube-Client-Version': context['client']['clientVersion'],
               'Origin': 'https://www.youtube.com'}
    headers['Content-Type'] = 'application/json'
    data = json.dumps(dict(body, context=context)).encode('utf-8')
    with urlopen(Request(API % endpoint, data=data, headers=headers), timeout=TIMEOUT) as answer:
        return json.loads(answer.read().decode('utf-8'))


def _kept(key, make):
    now = time.time()
    with _lock:
        held = _mem.get(key)
        if held and now - held[0] < KEEP:
            return held[1]
    value = make()
    if value:
        with _lock:
            _mem[key] = (now, value)
            if len(_mem) > 80:
                _mem.pop(next(iter(_mem)))
    return value


def _text(node):
    if not node:
        return ''
    if isinstance(node, str):
        return node
    if node.get('simpleText'):
        return node['simpleText']
    if node.get('content'):
        return node['content']
    return ''.join(run.get('text', '') for run in node.get('runs') or [])


def _walk(node, key, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                out.append(v)
            else:
                _walk(v, key, out)
    elif isinstance(node, list):
        for v in node:
            _walk(v, key, out)
    return out


def _first_url(node):
    """The biggest picture in a node's thumbnail sources."""
    found = _walk(node, 'sources', []) + _walk(node, 'thumbnails', [])
    for sources in found:
        if isinstance(sources, list) and sources and isinstance(sources[0], dict) and sources[0].get('url'):
            url = sources[-1]['url']
            return ('https:' + url) if url.startswith('//') else url
    return ''


def _channel_of(node):
    for endpoint in _walk(node, 'browseEndpoint', []):
        cid = (endpoint or {}).get('browseId') or ''
        if cid.startswith('UC'):
            return cid
    return ''


def _avatar_of(node):
    for url in _walk(node, 'url', []):
        if isinstance(url, str) and ('yt3.' in url or 'ggpht' in url):
            return ('https:' + url) if url.startswith('//') else url
    return ''


def _is_live(node):
    blob = json.dumps(node.get('badges') or []) + json.dumps(node.get('thumbnailOverlays') or [])
    return 'LIVE' in blob and 'UPCOMING' not in blob


def _video(v):
    vid = v.get('videoId')
    if not vid:
        return None
    return {'kind': 'video', 'id': vid, 'title': _text(v.get('title')), 'cid': _channel_of(v.get('ownerText') or v.get('shortBylineText') or v),
            'avatar': _avatar_of(v.get('channelThumbnailSupportedRenderers') or v.get('channelThumbnail') or {}), 'live': _is_live(v),
            'length': _text(v.get('lengthText')), 'channel': _text(v.get('ownerText') or v.get('shortBylineText')),
            'when': _text(v.get('publishedTimeText')), 'views': _text(v.get('shortViewCountText') or v.get('viewCountText')),
            'thumb': 'https://i.ytimg.com/vi/%s/hqdefault.jpg' % vid,
            'big': 'https://i.ytimg.com/vi/%s/maxresdefault.jpg' % vid}


def _lockup(l):
    kind = l.get('contentType') or ''
    pid = l.get('contentId') or ''
    meta = (l.get('metadata') or {}).get('lockupMetadataViewModel') or {}
    title = _text(meta.get('title'))
    badge, live = '', False
    for b in _walk(l, 'thumbnailBadgeViewModel', []):
        badge = b.get('text') or badge
        live = live or 'LIVE' in str(b.get('badgeStyle') or '')
    parts = []
    for row in _walk(meta, 'metadataParts', []):
        for part in row or []:
            text = _text((part or {}).get('text'))
            if text:
                parts.append(text)
    channel = parts[0] if parts else ''
    if 'VIDEO' in kind and pid:
        # a playlist's episode (and newer search answers) come as lockups too
        return {'kind': 'video', 'id': pid, 'title': title, 'length': '' if live else badge, 'channel': channel,
                'cid': _channel_of(meta), 'avatar': _avatar_of(meta), 'live': live,
                'when': parts[-1] if len(parts) > 1 else '', 'views': '',
                'thumb': 'https://i.ytimg.com/vi/%s/hqdefault.jpg' % pid, 'big': 'https://i.ytimg.com/vi/%s/maxresdefault.jpg' % pid}
    if 'PLAYLIST' not in kind and 'SHOW' not in kind and 'PODCAST' not in kind:
        return None
    thumb = _first_url(l.get('contentImage') or {})
    return {'kind': 'playlist', 'id': pid, 'title': title, 'count': badge, 'channel': channel, 'thumb': thumb, 'big': thumb}


def items_of(answer):
    out = []
    for v in _walk(answer, 'videoRenderer', []):
        item = _video(v)
        if item:
            out.append(item)
    for l in _walk(answer, 'lockupViewModel', []):
        item = _lockup(l)
        if item and item['id']:
            out.append(item)
    for c in _walk(answer, 'channelRenderer', []):
        if c.get('channelId'):
            out.append({'kind': 'channel', 'id': c['channelId'], 'title': _text(c.get('title')),
                        'thumb': _avatar_of(c.get('thumbnail') or {}), 'channel': _text(c.get('videoCountText') or c.get('subscriberCountText'))})
    for v in _walk(answer, 'playlistVideoRenderer', []):
        item = _video(v)
        if item:
            item['index'] = _text(v.get('index'))
            out.append(item)
    seen, unique = set(), []
    for item in out:
        if item['id'] not in seen:
            seen.add(item['id'])
            unique.append(item)
    return unique


def search(query, filters=''):
    key = 'search:%s:%s:%s' % (R.country(), query, filters)

    def make():
        body = {'query': query}
        if filters:
            body['params'] = filters
        try:
            return items_of(_ask('search', body))
        except Exception as exc:
            _log('search %r: %s' % (query, exc.__class__.__name__))
            return []
    return _kept(key, make)


def _file_at():
    try:
        return os.path.getmtime(__file__)
    except OSError:
        return 0


FILE_AT = _file_at()            # this file as it was when loaded: homeui/youtube_page._newest_feed


def playlist(playlist_id, pages=4):
    """A playlist's videos in order (100 a page)."""
    key = 'playlist:%s' % playlist_id

    def make():
        # v5.10.682: the account's own first where only it can see them (its mixes, liked videos, watch later)
        own = playlist_id.startswith('RDTMAK') or playlist_id in ('LL', 'WL')
        out = _account_playlist(playlist_id) if own else []
        if out:
            return out
        try:
            answer = _ask('browse', {'browseId': 'VL' + playlist_id})
        except Exception as exc:
            _log('playlist %s: %s' % (playlist_id, exc.__class__.__name__))
            answer = {}
        for _page in range(pages):
            out += [i for i in items_of(answer) if i['kind'] == 'video']
            tokens = [c.get('continuationCommand', {}).get('token') for c in _walk(answer, 'continuationEndpoint', [])]
            tokens = [t for t in tokens if t]
            if not tokens:
                break
            try:
                answer = _ask('browse', {'continuation': tokens[-1]})
            except Exception:
                break
        if not out:
            out = _mix_videos(playlist_id) or ([] if own else _account_playlist(playlist_id))
        seen, unique = set(), []
        for item in out:
            if item['id'] not in seen:
                seen.add(item['id'])
                unique.append(item)
        return unique
    return _kept(key, make)


def _account_playlist(playlist_id, pages=7):
    """v5.10.682: a playlist as the linked account sees it, 15 videos a page: its own mixes (RDTMAK…, "My Mix"),
    liked videos, watch later and private lists. Asked without the account they are empty (box 64, 27 Dec 2026)."""
    if not linked():
        return []
    out, seen, token = [], set(), ''
    for _page in range(pages):
        try:
            answer = _tv_ask('VL' + playlist_id, token) or {}
        except Exception as exc:
            _log('playlist (account) %s: %s' % (playlist_id[:6], exc.__class__.__name__))
            break
        fresh = [i for i in (_tile(t) for t in _walk(answer, 'tileRenderer', [])) if i and i['kind'] == 'video' and i['id'] not in seen]
        for item in fresh:
            if item['id'] not in seen:
                seen.add(item['id'])
                out.append(item)
        lists = _walk(answer, 'playlistVideoListRenderer', []) + _walk(answer, 'playlistVideoListContinuation', [])
        token = next((c['nextContinuationData'].get('continuation') or '' for one in lists
                      for c in one.get('continuations') or [] if c.get('nextContinuationData')), '')
        if not token or not fresh:
            break
    return out


def _mix_videos(playlist_id):
    """v5.10.675: a mix (RD…, YouTube's own run of songs after one) has no page to browse: its
    videos come with the player's queue ("Cairokee - Tata Tata" opened on "No episodes found",
    box 64, 23 Dec 2026)."""
    body = {'playlistId': playlist_id}
    if playlist_id.startswith('RD') and len(playlist_id) >= 13:
        body['videoId'] = playlist_id[-11:]
    try:
        answer = _ask('next', body)
    except Exception as exc:
        _log('mix %s: %s' % (playlist_id, exc.__class__.__name__))
        return []
    return [v for v in (_video(p) for p in _walk(answer, 'playlistPanelVideoRenderer', [])) if v]


# ------------------------------------------------------------ topics
# YouTube's own topic pages: their shelves come back in the device's language
# and country (tested for SA, US and DE), so they suit every user.
TOPICS = {'music': 'UC-9-kyTW8ZkZNDHQJ6FgpwQ', 'sport': 'UCEgdi0XIXXZ-qJOFPf4JSKw',
          'news': 'UCYfdidRxbB8Qhf0Nx7ioOYw', 'live': 'UC4R8DWoMoI7CAwX8_LjQHig',
          'gaming': 'UCOpNcN46UbXVtpKMrmU4Abg'}


def topic(name):
    """[(shelf title, items)] of a topic page, the shelves in YouTube's order."""
    key = 'topic:%s:%s:%s' % (R.country(), R.language(), name)

    def make():
        try:
            answer = _ask('browse', {'browseId': TOPICS[name]})
        except Exception as exc:
            _log('topic %s: %s %s' % (name, exc.__class__.__name__, str(exc)[:160]))
            return []
        shelves = []
        for shelf in _walk(answer, 'richShelfRenderer', []) + _walk(answer, 'shelfRenderer', []):
            items = [i for i in items_of(shelf) if i['kind'] in ('video', 'playlist')]
            title = _text(shelf.get('title'))
            if title and len(items) >= 4:
                shelves.append((title, items))
        if not shelves:
            items = [i for i in items_of(answer) if i['kind'] in ('video', 'playlist')]
            if items:
                shelves.append(('', items))
        return shelves
    return _kept(key, make)


def _mix(*lists, limit=40):
    """The lists taken in turn, no repeats."""
    out, seen = [], set()
    for row in range(max([len(x) for x in lists] or [0])):
        for items in lists:
            if row < len(items) and items[row]['id'] not in seen:
                seen.add(items[row]['id'])
                out.append(items[row])
    return out[:limit]


def trending():
    firsts = [shelves[0][1] for shelves in (topic('music'), topic('sport'), topic('news'), topic('gaming')) if shelves]
    return _mix(*firsts)


def live_now():
    """Live now: what the followed channels stream first, then YouTube's live page."""
    mine = []
    for row in _parallel(lambda f: [i for i in channel(f['id'])['live'] if i.get('live')], follows()[:24]):
        mine += row
    shelves = topic('live')
    public = [i for _t_, items in shelves[:3] for i in items if i.get('live')] or (shelves[0][1] if shelves else [])
    return _mix(mine, public, limit=40) if mine else public[:40]


# ------------------------------------------------------------ channels
CHANNEL_TABS = {'videos': 'EgZ2aWRlb3PyBgQKAjoA', 'live': 'EgdzdHJlYW1z8gYECgJ6AA==',
                'playlists': 'EglwbGF5bGlzdHPyBgQKAkIA'}


def channel(cid):
    """A channel: its name and picture, latest videos, streams (live first) and playlists."""
    key = 'channel:%s' % cid

    def make():
        out = {'id': cid, 'title': '', 'thumb': ''}

        def tab(name):
            try:
                return name, _ask('browse', {'browseId': cid, 'params': CHANNEL_TABS[name]})
            except Exception as exc:
                _log('channel %s %s: %s' % (cid, name, exc.__class__.__name__))
                return name, {}
        for name, answer in _parallel(tab, list(CHANNEL_TABS)):
            items = items_of(answer)
            if name == 'playlists':
                out[name] = [i for i in items if i['kind'] == 'playlist']
            else:
                out[name] = [i for i in items if i['kind'] == 'video']
            if name == 'live':
                out[name].sort(key=lambda i: not i.get('live'))
            meta = (answer.get('metadata') or {}).get('channelMetadataRenderer') or {}
            if meta and not out['title']:
                out['title'] = meta.get('title') or ''
                out['thumb'] = _first_url(meta.get('avatar') or {})
        for name in CHANNEL_TABS:
            out.setdefault(name, [])
            for item in out[name]:
                # a channel's own tabs put the views where the channel's name goes
                item['cid'] = item.get('cid') or cid
                item['when'] = item.get('when') or item.get('channel') or ''
                item['channel'] = out['title']
                item['avatar'] = item.get('avatar') or out['thumb']
        return out if (out['title'] or out['videos']) else None
    return _kept(key, make) or {'id': cid, 'title': '', 'thumb': '', 'videos': [], 'live': [], 'playlists': []}


def _parallel(job, things, workers=6):
    if not things:
        return []
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(workers, len(things)), thread_name_prefix='DexHub-youtube-read') as pool:
        return list(pool.map(job, things))


def new_from_follows():
    """The followed channels' latest videos, newest of each in turn."""
    rows = _parallel(lambda f: channel(f['id'])['videos'][:12], follows()[:30])
    return _mix(*rows, limit=60)


def suggested_channels(items):
    """Channels to follow: the ones behind a page's videos, with their pictures."""
    out, seen = [], set(f['id'] for f in follows())
    for item in items:
        cid = item.get('cid')
        if cid and cid not in seen and item.get('avatar'):
            seen.add(cid)
            out.append({'kind': 'channel', 'id': cid, 'title': item.get('channel') or '', 'thumb': item['avatar'],
                        'channel': ''})
    return out[:24]


# ------------------------------------------------------------ the linked account
# (5.10.499) With YouTube linked, the account's own pages come from YouTube's
# TV client with the add-on's TV sign-in (the one the add-on itself plays
# with): subscriptions' new videos, history (with how far each video got, on
# any device), the account's home, watch later and the subscribed channels.
TV_VERSION = '7.20251029.10.00'
TV_UA = 'Mozilla/5.0 (ChromiumStylePlatform) Cobalt/Version'
ACCOUNT_KEEP = 600
_token = {'value': '', 'until': 0.0}
_token_lock = threading.Lock()


def _tv_token():
    """The add-on's TV access token (renewed by the add-on when it runs out); '' unlinked."""
    if _token['value'] and time.time() < _token['until']:
        return _token['value']
    with _token_lock:       # 5.10.564: the shelves read at once: one renewal, the others wait for it
        if _token['value'] and time.time() < _token['until']:
            return _token['value']
        return _renew_token()


def _renew_token():
    try:
        _addon_code()
        network_guard()
        from youtube_plugin.youtube.provider import Provider
        from youtube_plugin.kodion.context import XbmcContext
        context = XbmcContext()
        Provider().get_client(context=context)          # renews expired tokens
        tokens, _refresh, _expiry, _kinds = _saved_tokens(context.get_access_manager())
        value = tokens[0] if tokens else ''
    except Exception as exc:
        _log('account sign-in: %s' % exc.__class__.__name__)
        value = ''
    _token.update(value=value or '', until=time.time() + (1500 if value else 60))
    return _token['value']


def _tv_ask(browse_id, continuation=''):
    token = _tv_token()
    if not token:
        return None
    network_guard()
    body = {'context': {'client': {'clientName': 'TVHTML5', 'clientVersion': TV_VERSION,
                                   'hl': R.language(), 'gl': R.country()}}}
    if continuation:
        body['continuation'] = continuation
    else:
        body['browseId'] = browse_id
    request = Request(API % 'browse', data=json.dumps(body).encode('utf-8'),
                      headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token,
                               'User-Agent': TV_UA, 'X-Youtube-Client-Name': '7',
                               'X-Youtube-Client-Version': TV_VERSION})
    with urlopen(request, timeout=TIMEOUT) as answer:
        return json.loads(answer.read().decode('utf-8'))


def _tv_post(endpoint, body):
    """v5.10.675: a request in the linked account's name (YouTube's TV app), or None unlinked."""
    token = _tv_token()
    if not token:
        return None
    network_guard()
    body = dict(body, context={'client': {'clientName': 'TVHTML5', 'clientVersion': TV_VERSION,
                                          'hl': R.language(), 'gl': R.country()}})
    request = Request(API % endpoint, data=json.dumps(body).encode('utf-8'),
                      headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token,
                               'User-Agent': TV_UA, 'X-Youtube-Client-Name': '7',
                               'X-Youtube-Client-Version': TV_VERSION})
    with urlopen(request, timeout=TIMEOUT) as answer:
        return json.loads(answer.read().decode('utf-8') or '{}')


def video_state(video_id, answer=None):
    """v5.10.675: what the player's Like and Subscribe buttons show:
    {'likes', 'cid', 'channel', 'subs', 'avatar', 'liked' ('LIKE' / 'DISLIKE' / ''), 'subscribed'
    (True / False / None when not known), 'linked'}. *answer* is the video's "next" answer when
    already asked (the suggestions come from it too)."""
    out = {'likes': '', 'cid': '', 'channel': '', 'subs': '', 'avatar': '', 'liked': '', 'subscribed': None,
           'linked': linked(), 'description': '', 'views': '', 'date': ''}
    try:
        answer = answer if answer is not None else _ask('next', {'videoId': video_id})
        for seg in _walk(answer, 'segmentedLikeDislikeButtonViewModel', [])[:1]:
            for vm in _walk(seg.get('likeButtonViewModel') or {}, 'buttonViewModel', [])[:1]:
                out['likes'] = vm.get('title') or ''
        for sub in _walk(answer, 'subscribeButtonRenderer', [])[:1]:
            out['cid'] = sub.get('channelId') or ''
        for owner in _walk(answer, 'videoOwnerRenderer', [])[:1]:
            out['channel'] = _text(owner.get('title'))
            out['subs'] = _text(owner.get('subscriberCountText'))
            out['avatar'] = _first_url(owner.get('thumbnail') or {})
            if not out['cid']:
                for browse in _walk(owner, 'browseEndpoint', [])[:1]:
                    out['cid'] = browse.get('browseId') or ''
        # v5.10.675: the player's Description button
        for second in _walk(answer, 'videoSecondaryInfoRenderer', [])[:1]:
            described = second.get('attributedDescription') or {}
            out['description'] = described.get('content') or _text(second.get('description')) or ''
        for first in _walk(answer, 'videoPrimaryInfoRenderer', [])[:1]:
            for count in _walk(first, 'videoViewCountRenderer', [])[:1]:
                out['views'] = _text(count.get('viewCount')) or _text(count.get('shortViewCount'))
            out['date'] = _text(first.get('dateText'))
    except Exception as exc:
        _log('video state: %s' % exc.__class__.__name__)
    if out['linked']:
        try:
            mine = _tv_post('next', {'videoId': video_id}) or {}
            for status in _walk(mine, 'likeStatus', [])[:1]:
                out['liked'] = status if status in ('LIKE', 'DISLIKE') else ''
            for sub in _walk(mine, 'subscribeButtonRenderer', [])[:1]:
                out['subscribed'] = bool(sub.get('subscribed'))
                out['cid'] = out['cid'] or sub.get('channelId') or ''
        except Exception as exc:
            _log('video state (account): %s' % exc.__class__.__name__)
    return out


def rate(video_id, how):
    """Like ('like'), dislike ('dislike') or neither ('removelike') in the linked account's name."""
    try:
        return _tv_post('like/%s' % how, {'target': {'videoId': video_id}}) is not None
    except Exception as exc:
        _log('rate %s: %s' % (how, exc.__class__.__name__))
        return False


def subscribe(channel_id, on=True):
    try:
        return _tv_post('subscription/%s' % ('subscribe' if on else 'unsubscribe'), {'channelIds': [channel_id]}) is not None
    except Exception as exc:
        _log('subscribe: %s' % exc.__class__.__name__)
        return False


def account_info():
    """{'name', 'premium'} of the linked account (YouTube's account list: the
    selected account's name, and shouldShowPremiumLogo, which is what YouTube
    itself shows its Premium logo by). {} when not linked."""
    if not linked():
        return {}
    with _lock:
        held = _mem.get('account:info')
        if held and time.time() - held[0] < 3600:
            return held[1]
    info = {}
    try:
        token = _tv_token()
        if token:
            network_guard()
            body = {'context': {'client': {'clientName': 'TVHTML5', 'clientVersion': TV_VERSION,
                                           'hl': R.language(), 'gl': R.country()}}}
            request = Request(API % 'account/accounts_list', data=json.dumps(body).encode('utf-8'),
                              headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token,
                                       'User-Agent': TV_UA, 'X-Youtube-Client-Name': '7',
                                       'X-Youtube-Client-Version': TV_VERSION})
            with urlopen(request, timeout=TIMEOUT) as answer:
                found = json.loads(answer.read().decode('utf-8'))
            accounts = _walk(found, 'accountItem', [])
            chosen = next((a for a in accounts if a.get('isSelected')), accounts[0] if accounts else {})
            info = {'name': _text(chosen.get('accountName')), 'premium': bool(chosen.get('shouldShowPremiumLogo')),
                    'photo': _first_url(chosen.get('accountPhoto') or {})}       # 5.10.564: the rail's picture
    except Exception as exc:
        _log('account info: %s' % exc.__class__.__name__)
    if info:
        with _lock:
            _mem['account:info'] = (time.time(), info)
    return info


def _seconds(length):
    total = 0
    for part in str(length or '').split(':'):
        if not part.strip().isdigit():
            return 0
        total = total * 60 + int(part)
    return total


def _tile(t):
    """A TV card: a video (with how far it was watched) or a channel."""
    kind = t.get('contentType') or ''
    cid = t.get('contentId') or ''
    meta = (t.get('metadata') or {}).get('tileMetadataRenderer') or {}
    title = _text(meta.get('title'))
    lines = []
    for line in meta.get('lines') or []:
        parts = [_text((i.get('lineItemRenderer') or {}).get('text')) for i in (line.get('lineRenderer') or {}).get('items') or []]
        text = ' '.join(p for p in parts if p and p.strip() not in ('•', '·')).strip()
        if text:
            lines.append(text)
    header = (t.get('header') or {}).get('tileHeaderRenderer') or {}
    thumb = _first_url(header.get('thumbnail') or {})
    if 'CHANNEL' in kind and cid:
        return {'kind': 'channel', 'id': cid, 'title': title, 'thumb': thumb, 'channel': lines[0] if lines else ''}
    if 'PLAYLIST' in kind and cid:
        return {'kind': 'playlist', 'id': cid, 'title': title, 'thumb': thumb, 'big': thumb,
                'channel': lines[0] if lines else '', 'count': ''}
    if 'SHORTS' in kind:
        # 5.10.564: a Short (the TV app's own shelf of them): its portrait picture
        reel = (t.get('onSelectCommand') or {}).get('reelWatchEndpoint') or {}
        vid = reel.get('videoId') or cid
        if not vid:
            return None
        return {'kind': 'short', 'id': vid, 'title': title, 'channel': lines[0] if lines else '',
                'when': lines[1] if len(lines) > 1 else '', 'cid': '', 'avatar': '', 'live': False, 'length': '',
                'thumb': thumb or 'https://i.ytimg.com/vi/%s/oar2.jpg' % vid,
                'big': 'https://i.ytimg.com/vi/%s/frame0.jpg' % vid}
    if 'VIDEO' not in kind or not cid:
        return None
    length, live, pct = '', False, 0
    for overlay in header.get('thumbnailOverlays') or []:
        status = overlay.get('thumbnailOverlayTimeStatusRenderer')
        if status:
            if 'LIVE' in str(status.get('style') or ''):
                live = True
            else:
                length = _text(status.get('text'))
        resume = overlay.get('thumbnailOverlayResumePlaybackRenderer')
        if resume:
            pct = int(resume.get('percentDurationWatched') or 0)
    item = {'kind': 'video', 'id': cid, 'title': title, 'length': length, 'live': live,
            'channel': lines[0] if lines else '', 'when': lines[1] if len(lines) > 1 else '',
            'cid': _channel_of(t.get('onLongPressCommand') or {}), 'avatar': '',
            'thumb': 'https://i.ytimg.com/vi/%s/hqdefault.jpg' % cid,
            'big': 'https://i.ytimg.com/vi/%s/maxresdefault.jpg' % cid}
    total = _seconds(length)
    if pct and total and not live:
        item.update(total=total, pos=int(total * pct / 100.0))
    return item


ACCOUNT_PAGES = {'subscriptions': 'FEsubscriptions', 'history': 'FEhistory', 'home': 'FEwhat_to_watch',
                 'later': 'VLWL', 'channels': 'FEchannels'}


def account(page):
    """A page of the linked account as cards ([] when not linked or it fails)."""
    if not linked():
        return []
    key = 'account:%s' % page
    now = time.time()
    with _lock:
        held = _mem.get(key)
        if held and now - held[0] < ACCOUNT_KEEP:
            return held[1]
    try:
        answer = _tv_ask(ACCOUNT_PAGES[page]) or {}
    except Exception as exc:
        _log('account %s: %s' % (page, exc.__class__.__name__))
        answer = {}
    items, seen = [], set()
    for t in _walk(answer, 'tileRenderer', []):
        item = _tile(t)
        if item and item['kind'] == 'short':
            continue                    # a landscape row: the Shorts have their own shelf
        if item and item['id'] not in seen:
            seen.add(item['id'])
            items.append(item)
    if items:
        with _lock:
            _mem[key] = (now, items)
    return items


def _shelf_title(shelf):
    header = shelf.get('headerRenderer') or {}
    for node in _walk(header, 'title', []):
        text = _text(node) if isinstance(node, dict) else ''
        if text:
            return text
    return _text(shelf.get('title'))


def _section_next(answer):
    """The next page of a TV page's sections (not a shelf's own next cards)."""
    for section in _walk(answer, 'sectionListRenderer', []) + _walk(answer, 'sectionListContinuation', []):
        for more in (section or {}).get('continuations') or []:
            token = ((more or {}).get('nextContinuationData') or {}).get('continuation')
            if token:
                return token
    return ''


def tv_page(browse_id, pages=3):
    """5.10.564: a page of the YouTube TV app (its Home, Subscriptions, Music,
    Live, Gaming, Sports, News) as the app shows it: its shelves in order,
    each [title, items, shape] (tall: Shorts; round: channels; wide: the
    rest), the next pages of shelves read on. [] when not linked or it fails."""
    if not linked():
        return []
    key = 'tv:%s:%d' % (browse_id, pages)
    now = time.time()
    with _lock:
        held = _mem.get(key)
        if held and now - held[0] < ACCOUNT_KEEP:
            return held[1]
    shelves, seen, token = [], set(), ''
    for page in range(pages):
        try:
            answer = _tv_ask(browse_id, token) or {}
        except Exception as exc:
            _log('tv page %s: %s' % (browse_id, exc.__class__.__name__))
            break
        for shelf in _walk(answer, 'shelfRenderer', []):
            items = []
            for t in _walk(shelf, 'tileRenderer', []):
                item = _tile(t)
                if item and item['id'] not in seen:
                    seen.add(item['id'])
                    items.append(item)
            if not items:
                continue
            kinds = set(i['kind'] for i in items)
            shape = 'tall' if kinds == {'short'} else ('round' if kinds == {'channel'} else 'wide')
            if shape == 'wide':
                items = [i for i in items if i['kind'] != 'short']
            title = _shelf_title(shelf) or ('Shorts' if shape == 'tall' else '')
            shelves.append([title, items, shape])
        token = _section_next(answer)
        if not token:
            break
    if shelves:
        with _lock:
            _mem[key] = (now, shelves)
    return shelves


def tv_shorts():
    """The Shorts the TV app offers, a shelf for each place it offers them (its
    Home, Subscriptions and topics), the places read at once (first page only)."""
    places = (('FEtopics', _t('من صفحتك الرئيسية', 'From your Home')),
              ('FEsubscriptions', _t('من اشتراكاتك', 'From your subscriptions')),
              ('FEtopics_music', _t('موسيقى', 'Music')), ('FEtopics_gaming', _t('ألعاب', 'Gaming')),
              ('FEtopics_sports', _t('رياضة', 'Sports')))
    pages = _parallel(lambda place: tv_page(place[0], pages=1), places, workers=5)
    out, seen = [], set()
    for (browse_id, where), shelves in zip(places, pages):
        for title, items, shape in shelves or []:
            if shape != 'tall':
                continue
            fresh = [i for i in items if i['id'] not in seen]
            seen.update(i['id'] for i in fresh)
            if fresh:
                out.append([where, fresh, 'tall'])
    return out


def account_continue():
    """Started on any device and not finished (YouTube's own record), then this device's."""
    mine = [i for i in account('history') if i.get('total') and 0.03 < float(i.get('pos') or 0) / i['total'] < 0.95]
    seen = set(i['id'] for i in mine)
    return mine + [h for h in continuing() if h['id'] not in seen]


# ------------------------------------------------------------ what this device keeps
# Follows, watch history and my list live in Dex Hub's profile (the official
# add-on's link carries no YouTube Data API key, so YouTube's own lists are not
# readable through it).
STORE = 'youtube_library.json'
_store_lock = threading.Lock()


def _library():
    from . import profile_scope
    data = profile_scope._read(profile_scope.path(STORE), {})
    return data if isinstance(data, dict) else {}


def _save(change):
    from . import profile_scope
    with _store_lock:
        data = _library()
        change(data)
        profile_scope._write(profile_scope.path(STORE), data)


def follows():
    return [f for f in _library().get('follows') or [] if f.get('id')]


def is_followed(cid):
    return any(f['id'] == cid for f in follows())


def follow(cid, title='', thumb=''):
    if not cid or not (title and thumb):
        info = channel(cid) if cid else {}
        title, thumb = title or info.get('title', ''), thumb or info.get('thumb', '')

    def change(data):
        rows = [f for f in data.get('follows') or [] if f.get('id') != cid]
        data['follows'] = [{'id': cid, 'title': title, 'thumb': thumb}] + rows
    _save(change)


def unfollow(cid):
    _save(lambda data: data.__setitem__('follows', [f for f in data.get('follows') or [] if f.get('id') != cid]))


def _slim(item):
    return dict((k, item.get(k)) for k in ('kind', 'id', 'title', 'channel', 'cid', 'avatar', 'length', 'count', 'thumb', 'big')
                if item.get(k))


# v5.10.675: Search as YouTube's: the past searches before the keyboard, its suggestions after it
def searches():
    return [q for q in _library().get('searches') or [] if q][:15]


def remember_search(query):
    query = (query or '').strip()
    if query:
        _save(lambda d: d.__setitem__('searches', [query] + [q for q in d.get('searches') or [] if q != query][:29]))


def clear_searches():
    _save(lambda d: d.pop('searches', None))


def suggestions(query):
    """YouTube's suggestions for what was typed (its search box's own list)."""
    from urllib.parse import quote
    url = ('https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=%s&gl=%s&q=%s'
           % (R.language(), R.country(), quote(query)))
    try:
        network_guard()
        with urlopen(Request(url, headers={'User-Agent': WEB_UA}), timeout=5) as answer:
            data = json.loads(answer.read().decode('utf-8', 'replace'))
        return [s for s in data[1] if isinstance(s, str) and s.strip()][:10]
    except Exception as exc:
        _log('suggestions: %s' % exc)
        return []


def history():
    return [h for h in _library().get('history') or [] if h.get('id')]


def remember(item, position=0, total=0):
    """A video watched: first in the history, with how far it got."""
    def change(data):
        rows = [h for h in data.get('history') or [] if h.get('id') != item['id']]
        entry = _slim(item)
        entry.update(kind='video', pos=int(position), total=int(total), at=int(time.time()))
        data['history'] = ([entry] + rows)[:200]
    _save(change)


def forget(video_id=None):
    _save(lambda data: data.__setitem__('history', [h for h in data.get('history') or [] if video_id and h.get('id') != video_id]))


def continuing():
    """Started and not finished (5 % to 92 %)."""
    return [h for h in history() if h.get('total') and 0.05 < float(h.get('pos') or 0) / h['total'] < 0.92]


def my_list():
    return [m for m in _library().get('list') or [] if m.get('id')]


def in_list(item_id):
    return any(m['id'] == item_id for m in my_list())


def toggle_list(item):
    """Add a video or a playlist to my list, or take it off; True when it is on now."""
    on = not in_list(item['id'])

    def change(data):
        rows = [m for m in data.get('list') or [] if m.get('id') != item['id']]
        data['list'] = ([_slim(item)] + rows) if on else rows
    _save(change)
    return on


# ------------------------------------------------------------ the pages' rows
# A row is {'title', 'kind', ...}: kind search (query, filters), topic (name:
# one section a shelf, up to 'slots'), or one of the page's own: continue,
# history, list, follows, new, live, trending, suggest.
def _rows(*specs):
    return [{'title': _t(ar, en), 'kind': 'search', 'query': q, 'filters': f} for ar, en, q, f in specs]


def _own(kind, ar, en, **more):
    return dict({'title': _t(ar, en), 'kind': kind}, **more)


ARAB = ('SA', 'AE', 'KW', 'QA', 'BH', 'OM', 'YE', 'IQ', 'SY', 'JO', 'LB', 'PS', 'EG', 'SD', 'LY', 'TN', 'DZ', 'MA', 'MR')


def arabic():
    """The Arabic pages (Syrian, Turkish, Gulf, Kids) for Arabic, or anyone in an Arab country."""
    return R.language() == 'ar' or R.country() in ARAB


def chips():
    out = [('home', _t('الرئيسية', 'Home')), ('library', _t('مكتبتي', 'Library')), ('live', _t('مباشر', 'Live')),
           ('trending', _t('الرائج', 'Trending')), ('music', _t('موسيقى', 'Music')), ('sport', _t('رياضة', 'Sport')),
           ('news', _t('أخبار', 'News'))]
    if arabic():
        out += [('shami', 'شامي'), ('turkish', 'تركي'), ('gulf', 'خليجي'), ('kids', 'أطفال')]
    else:
        out += [('gaming', _t('ألعاب', 'Gaming'))]
    return out


# 5.10.564: the side rail, in the YouTube TV app's order (its own Search,
# Home, Shorts, Music, Subscriptions, Library, Live, Gaming, Sports, News,
# Settings), then what Dex Hub adds: Trending, and the Arabic pages.
# (key, label, icon, a line above it)
TV_PAGES = {'home': 'FEtopics', 'subscriptions': 'FEsubscriptions', 'music': 'FEtopics_music',
            'live': 'FEtopics_live', 'gaming': 'FEtopics_gaming', 'sport': 'FEtopics_sports', 'news': 'FEtopics_news'}


def rail():
    out = [('search', _t('بحث', 'Search'), 'search', False), ('home', _t('الرئيسية', 'Home'), 'home', False),
           ('shorts', 'Shorts', 'shorts', False), ('music', _t('موسيقى', 'Music'), 'music', True),
           ('subscriptions', _t('الاشتراكات', 'Subscriptions'), 'subscriptions', False),
           ('library', _t('المكتبة', 'Library'), 'library', False), ('live', _t('مباشر', 'Live'), 'live', True),
           ('gaming', _t('ألعاب فيديو', 'Gaming'), 'gaming', False), ('sport', _t('رياضة', 'Sports'), 'sports', False),
           ('news', _t('أخبار', 'News'), 'news', False), ('trending', _t('الرائج', 'Trending'), 'trending', True)]
    if arabic():
        # the Syrian, Turkish and Gulf pages as one: the rail stays the app's length
        out += [('arabic', _t('مسلسلات عربية', 'Arabic series'), 'tv', False), ('kids', _t('أطفال', 'Kids'), 'kids', False)]
    return out + [('settings', _t('الإعدادات', 'Settings'), 'settings', True)]


def rows_of(chip):
    if linked() and chip in TV_PAGES:
        # the TV app's own page, shelf by shelf; Dex Hub's continue watching first
        rows = [{'title': '', 'kind': 'tv', 'browse': TV_PAGES[chip], 'slots': 18}]
        if chip == 'home':
            rows.insert(0, _own('a_continue', 'متابعة المشاهدة', 'Continue watching'))
            rows.append(_own('list', 'قائمتي', 'My list'))
        elif chip == 'subscriptions':
            rows.append(_own('a_channels', 'اشتراكاتك', 'Your subscriptions'))
        elif chip == 'music' and arabic():
            rows += _arabic_rows('music')[:3]
        return rows
    if chip == 'shorts':
        if linked():
            return [{'title': '', 'kind': 'shorts', 'slots': 12}]
        return _rows(('فيديوهات قصيرة', 'Short videos', '#shorts', params('video', length='short')),
                     ('قصيرة رائجة هذا الأسبوع', 'Short and trending this week', '#shorts',
                      params('video', date='week', length='short')))
    if chip == 'subscriptions':
        return [_own('new', 'جديد قنواتك', 'New from your channels'),
                _own('follows', 'قنواتك', 'Your channels'),
                _own('channels', '', '', slots=16)]
    if linked() and chip in ('home', 'library'):
        return _account_rows(chip)
    if chip == 'library':
        return [_own('continue', 'متابعة المشاهدة', 'Continue watching'),
                _own('follows', 'قنواتك', 'Your channels'),
                _own('list', 'قائمتي', 'My list'),
                _own('history', 'سجل المشاهدة', 'Watch history'),
                _own('channels', '', '', slots=16)]
    if chip == 'live':
        return [_own('live', 'بث مباشر الآن', 'Live now'), {'title': '', 'kind': 'topic', 'name': 'live', 'slots': 8, 'skip': 1}]
    if chip == 'trending':
        return [_own('trending', 'رائج الآن', 'Trending now')] + [
            {'title': '', 'kind': 'topic', 'name': n, 'slots': 2} for n in ('music', 'sport', 'news', 'gaming')]
    if chip in ('music', 'sport', 'news', 'gaming'):
        extra = []
        if chip == 'music' and arabic():
            extra = _arabic_rows('music')[:3]
        return [{'title': '', 'kind': 'topic', 'name': chip, 'slots': 10}] + extra
    if chip == 'arabic':
        return _arabic_rows('turkish') + _arabic_rows('shami') + _arabic_rows('gulf')
    if chip in ('shami', 'turkish', 'gulf', 'kids'):
        return _arabic_rows(chip)
    # home: what is mine first, then live and trending, then the rest
    mine = [_own('continue', 'متابعة المشاهدة', 'Continue watching'),
            _own('follows', 'قنواتك', 'Your channels'),
            _own('new', 'جديد قنواتك', 'New from your channels'),
            _own('live', 'بث مباشر الآن', 'Live now'),
            _own('trending', 'رائج الآن', 'Trending now'),
            _own('list', 'قائمتي', 'My list')]
    if not follows():
        mine.insert(2, _own('suggest', 'قنوات قد تعجبك', 'Channels to follow'))
    if arabic():
        return mine + _arabic_rows('home')
    return mine + [{'title': '', 'kind': 'topic', 'name': 'music', 'slots': 2},
                   {'title': '', 'kind': 'topic', 'name': 'sport', 'slots': 2}]


def _account_rows(chip):
    """Linked: the account's own sections, as the YouTube app has them."""
    if chip == 'library':
        return [_own('a_continue', 'متابعة المشاهدة', 'Continue watching'),
                _own('a_history', 'سجل المشاهدة', 'History'),
                _own('a_later', 'المشاهدة لاحقاً', 'Watch later'),
                _own('list', 'قائمتي', 'My list'),
                _own('a_channels', 'اشتراكاتك', 'Your subscriptions')]
    rows = [_own('a_continue', 'متابعة المشاهدة', 'Continue watching'),
            _own('a_channels', 'اشتراكاتك', 'Your subscriptions'),
            _own('a_new', 'جديد اشتراكاتك', 'New from your subscriptions'),
            _own('a_home', 'مقترح لك', 'Recommended for you'),
            _own('live', 'بث مباشر الآن', 'Live now'),
            _own('trending', 'رائج الآن', 'Trending now'),
            _own('a_later', 'المشاهدة لاحقاً', 'Watch later'),
            _own('list', 'قائمتي', 'My list')]
    if arabic():
        return rows + _arabic_rows('home')
    return rows + [{'title': '', 'kind': 'topic', 'name': 'music', 'slots': 2}]


def fill(row):
    """[(title, items, shape)] a row answers: shape wide (videos) or round (channels).
    v5.10.675: the videos' titles (and pictures) as DeArrow has them, when that is on."""
    sections = _fill(row)
    try:
        from . import youtube_extras
        if youtube_extras.settings().get('dearrow', 'off') != 'off':
            youtube_extras.dearrow([i for _t, items, shape in sections if shape == 'wide' for i in items])
    except Exception as exc:
        _log('DeArrow: %s' % exc)
    return sections


def _fill(row):
    kind = row['kind']
    if kind == 'tv':
        return [tuple(s) for s in tv_page(row['browse'])[:row.get('slots', 1)]]
    if kind == 'shorts':
        return [tuple(s) for s in tv_shorts()[:row.get('slots', 1)]]
    if kind == 'a_continue':
        found = account_continue()
        return [(row['title'], found, 'wide')] if found else []
    if kind in ('a_history', 'a_later', 'a_new', 'a_home'):
        page = {'a_history': 'history', 'a_later': 'later', 'a_new': 'subscriptions', 'a_home': 'home'}[kind]
        found = account(page)
        return [(row['title'], found[:60], 'wide')] if found else []
    if kind == 'a_channels':
        found = account('channels')
        return [(row['title'], found[:80], 'round')] if found else []
    if kind == 'search':
        found = search(row['query'], row['filters'])
        return [(row['title'], found, 'round' if found and found[0]['kind'] == 'channel' else 'wide')]
    if kind == 'topic':
        shelves = topic(row['name'])[row.get('skip', 0):row.get('skip', 0) + row.get('slots', 1)]
        return [(title or row['title'], items, 'wide') for title, items in shelves]
    if kind == 'continue':
        return [(row['title'], continuing(), 'wide')]
    if kind == 'history':
        return [(row['title'], history()[:60], 'wide')]
    if kind == 'list':
        return [(row['title'], my_list(), 'wide')]
    if kind == 'follows':
        rows = [dict(kind='channel', **f) for f in follows()]
        return [(row['title'], rows, 'round')] if rows else []
    if kind == 'channels':
        out = []
        for f in follows()[:row.get('slots', 1)]:
            videos = channel(f['id'])['videos'][:20]
            if videos:
                out.append((f.get('title') or videos[0].get('channel') or '', videos, 'wide'))
        return out
    if kind == 'new':
        return [(row['title'], new_from_follows(), 'wide')] if follows() else []
    if kind == 'live':
        return [(row['title'], live_now(), 'wide')]
    if kind == 'trending':
        return [(row['title'], trending(), 'wide')]
    if kind == 'suggest':
        found = suggested_channels(trending() + live_now())
        return [(row['title'], found, 'round')] if found else []
    return []


# ------------------------------------------------------------ a YouTube row on the Home
# (5.10.501) Any of these, as a Home row or a bar section's catalog (action
# youtube_row: plugin.youtube_row_browse).
def row_items(kind, ident='', name=''):
    """The cards of a YouTube row: kind account (ident = a page of the account),
    live, trending, topic (ident = music|sport|news|gaming|live, name = a shelf's
    title or ''), search (ident = the words), channel (ident = its id),
    playlist (ident = its id)."""
    if kind == 'account':
        return account_continue() if ident == 'continue' else account(ident)
    if kind == 'live':
        return live_now()
    if kind == 'trending':
        return trending()
    if kind == 'topic':
        shelves = topic(ident)
        for title, items in shelves:
            if not name or title == name:
                return items
        return shelves[0][1] if shelves else []
    if kind == 'search':
        return search(ident, params('video'))
    if kind == 'channel':
        return channel(ident)['videos']
    if kind == 'playlist':
        return playlist(ident)
    return []


def row_spec(kind, ident='', name='', title=''):
    """A bar section's catalog (bar_sections spec) for a YouTube row."""
    return {'key': 'youtube:%s:%s:%s' % (kind, ident, name), 'title': title or name or ident or 'YouTube',
            'sub': 'YouTube', 'shape': 'landscape', 'style': '',
            'params': {'action': 'youtube_row', 'kind': kind, 'id': ident, 'name': name, 'title': title}}


def row_choices():
    """[(spec, where)]: the YouTube rows the Home's editor offers."""
    out = []
    if linked():
        for page, ar, en in (('continue', 'متابعة المشاهدة على YouTube', 'YouTube: continue watching'),
                             ('subscriptions', 'جديد اشتراكاتك', 'New from your subscriptions'),
                             ('home', 'مقترح لك على YouTube', 'Recommended on YouTube'),
                             ('later', 'المشاهدة لاحقاً', 'Watch later'), ('history', 'سجل YouTube', 'YouTube history')):
            out.append((row_spec('account', page, title=_t(ar, en)), _t('حسابك', 'Your account')))
    out.append((row_spec('live', title=_t('بث مباشر الآن', 'Live now')), 'YouTube'))
    out.append((row_spec('trending', title=_t('رائج على YouTube', 'Trending on YouTube')), 'YouTube'))
    for name in ('music', 'sport', 'news', 'gaming'):
        for title, _items in topic(name)[:4]:
            out.append((row_spec('topic', name, title, title=title), dict(chips()).get(name) or name))
    channels = account('channels') if linked() else []
    channels = channels or [dict(kind='channel', **f) for f in follows()]
    for c in channels[:60]:
        out.append((row_spec('channel', c['id'], title=c.get('title') or ''), _t('قناة', 'Channel')))
    return out


def channel_rows(cid):
    info = channel(cid)
    out = []
    if any(i.get('live') for i in info['live']):
        out.append((_t('بث مباشر الآن', 'Live now'), [i for i in info['live'] if i.get('live')], 'wide'))
    out.append((_t('أحدث الفيديوهات', 'Latest videos'), info['videos'], 'wide'))
    if info['playlists']:
        out.append((_t('قوائم التشغيل', 'Playlists'), info['playlists'], 'wide'))
    past = [i for i in info['live'] if not i.get('live')]
    if past:
        out.append((_t('بثوث سابقة', 'Past streams'), past, 'wide'))
    return info, out


def _arabic_rows(chip):
    """The Arabic pages' searches (Syrian, Turkish and Gulf series, Arabic music, sport, kids)."""
    P, V = params('playlist'), params('video')
    NEW_EPISODES = params('video', date='month', length='long')
    WEEK = params('video', date='week')
    if chip == 'shami':
        return _rows(('مسلسلات شامية كاملة', 'Complete Syrian series', 'مسلسل شامي كامل', P),
                     ('حلقات شامية جديدة', 'New Syrian episodes', 'مسلسل شامي الحلقة', NEW_EPISODES),
                     ('مسلسلات البيئة الشامية', 'Damascus period dramas', 'مسلسلات البيئة الشامية كاملة', P),
                     ('مسلسلات سورية', 'Syrian dramas', 'مسلسل سوري كامل', P),
                     ('كوميديا سورية', 'Syrian comedy', 'مسلسل كوميدي سوري كامل', P),
                     ('أفلام سورية', 'Syrian films', 'فيلم سوري كامل', params('video', length='long')))
    if chip == 'turkish':
        return _rows(('حلقات تركية جديدة مترجمة', 'New Turkish episodes, subtitled', 'مسلسل تركي الحلقة مترجمة', NEW_EPISODES),
                     ('حلقات تركية جديدة مدبلجة', 'New Turkish episodes, dubbed', 'مسلسل تركي الحلقة مدبلج', NEW_EPISODES),
                     ('مسلسلات تركية مترجمة', 'Turkish series, subtitled', 'مسلسل تركي مترجم كامل', P),
                     ('مسلسلات تركية مدبلجة', 'Turkish series, dubbed', 'مسلسل تركي مدبلج كامل', P),
                     ('مسلسلات تركية تاريخية', 'Turkish historical series', 'مسلسل تركي تاريخي مترجم', P),
                     ('أفلام تركية مترجمة', 'Turkish films, subtitled', 'فيلم تركي مترجم كامل', params('video', length='long')))
    if chip == 'gulf':
        return _rows(('مسلسلات خليجية كاملة', 'Complete Gulf series', 'مسلسل خليجي كامل', P),
                     ('حلقات خليجية جديدة', 'New Gulf episodes', 'مسلسل خليجي الحلقة', NEW_EPISODES),
                     ('مسلسلات سعودية', 'Saudi series', 'مسلسل سعودي كامل', P),
                     ('مسلسلات كويتية', 'Kuwaiti series', 'مسلسل كويتي كامل', P),
                     ('مسرحيات خليجية', 'Gulf plays', 'مسرحية خليجية كاملة', params('video', length='long')))
    if chip == 'music':
        return _rows(('أغاني عربية جديدة', 'New Arabic songs', 'أغنية جديدة 2026', WEEK),
                     ('أغاني خليجية', 'Gulf songs', 'أغاني خليجية', V),
                     ('شيلات', 'Sheilat', 'شيلات جديدة', V),
                     ('أناشيد', 'Nasheeds', 'أناشيد', V),
                     ('أغاني تركية', 'Turkish songs', 'Türkçe pop şarkılar', V),
                     ('قوائم أغاني', 'Song playlists', 'أغاني عربية', P))
    if chip == 'sport':
        return _rows(('ملخصات هذا الأسبوع', "This week's highlights", 'ملخص مباراة', WEEK),
                     ('دوري روشن', 'Saudi Pro League', 'ملخص مباراة دوري روشن', WEEK),
                     ('الدوري الإنجليزي', 'Premier League', 'ملخص الدوري الإنجليزي', WEEK),
                     ('الدوري الإسباني', 'La Liga', 'ملخص الدوري الإسباني', WEEK),
                     ('أهداف', 'Goals', 'أجمل الأهداف', V))
    if chip == 'kids':
        return _rows(('رسوم متحركة عربية', 'Arabic cartoons', 'رسوم متحركة عربية كاملة', P),
                     ('أناشيد أطفال', 'Kids songs', 'أناشيد أطفال', V),
                     ('كرتون مدبلج', 'Dubbed cartoons', 'كرتون مدبلج عربي الحلقة', V))
    # home: a little of each, the series first
    return _rows(('حلقات تركية جديدة', 'New Turkish episodes', 'مسلسل تركي الحلقة مترجمة', NEW_EPISODES),
                 ('مسلسلات شامية كاملة', 'Complete Syrian series', 'مسلسل شامي كامل', P),
                 ('مسلسلات تركية مترجمة', 'Turkish series, subtitled', 'مسلسل تركي مترجم كامل', P),
                 ('مسلسلات تركية مدبلجة', 'Turkish series, dubbed', 'مسلسل تركي مدبلج كامل', P),
                 ('مسلسلات خليجية', 'Gulf series', 'مسلسل خليجي كامل', P),
                 ('أغاني جديدة', 'New songs', 'أغنية جديدة 2026', WEEK),
                 ('ملخصات المباريات', 'Match highlights', 'ملخص مباراة', WEEK))


# ------------------------------------------------------------ playback
ENGINE = 'script.dexhub.youtube'
ORIGINAL = 'plugin.video.youtube'


def _which_addon():
    """v5.10.616: Dex Hub's own YouTube engine (script.dexhub.youtube: the official add-on under
    an id of its own) when it is installed and on, else the official add-on. A build had put an
    unofficial YouTube "7.7" on a CoreELEC box with its service switched off: its local server never
    ran and no video played; the engine is Dex Hub's, nothing replaces it."""
    try:
        import xbmc
        if xbmc.getCondVisibility('System.HasAddon(%s)' % ENGINE) \
                and xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % ENGINE):
            return ENGINE
    except Exception:
        pass
    return ORIGINAL


ADDON = _which_addon()


def addon_installable():
    """v5.10.515: False on Apple TV. The add-on needs inputstream.adaptive,
    which no repository has for Kodi on tvOS ("The dependency on
    inputstream.adaptive version 19.0.0 could not be satisfied"); there the
    YouTube app plays the videos and holds the account."""
    import xbmc
    return not xbmc.getCondVisibility('System.Platform.TVOS')


def addon_ready(install=True):
    """True when the official YouTube add-on is installed and on. With ``install``
    (only from a page, never while Kodi waits on a plugin call: that would
    deadlock it) Kodi is asked to install it, and the answer is waited for."""
    import xbmc
    if xbmc.getCondVisibility('System.HasAddon(%s)' % ADDON) and xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % ADDON):
        return True
    if not install or not addon_installable():
        return False
    xbmc.executebuiltin('InstallAddon(%s)' % ADDON, True)
    return bool(xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % ADDON))


def app_link():
    """Where the official YouTube app takes the video, by device: Apple TV and
    Android open YouTube's own app (4K, its subtitles, the person's account);
    elsewhere (Mac, Windows, Xbox) the official Kodi add-on plays it.
    Returns the Kodi builtin with %s for the video id, or '' for the add-on."""
    import xbmc
    if xbmc.getCondVisibility('System.Platform.TVOS'):
        return 'System.OpenURL("youtube://www.youtube.com/watch?v=%s")'
    if xbmc.getCondVisibility('System.Platform.Android'):
        return 'StartAndroidActivity("",android.intent.action.VIEW,"",https://www.youtube.com/watch?v=%s)'
    return ''


def open_in_app(video_id):
    """True when the device's YouTube app was asked to play ``video_id``."""
    import xbmc
    link = app_link()
    if not link or not re.match(r'^[A-Za-z0-9_-]{6,20}$', video_id or ''):
        return False
    xbmc.executebuiltin(link % video_id)
    return True


def play_url(video_id):
    return 'plugin://%s/play/?video_id=%s' % (ADDON, video_id)


# ------------------------------------------------------------ the add-on, out of sight
# (5.10.497) Dex Hub sets the official add-on up itself, so its setup wizard and
# settings never show: the person only sees Dex Hub's page, a quality choice and
# "Link YouTube". The add-on keeps doing the signing in and the playing.
QUALITIES = ((3, '720p'), (4, '1080p'), (5, '1440p'), (6, '4K'))


def _addon():
    import xbmcaddon
    fix_settings_version()          # before any of its settings is read or written
    return xbmcaddon.Addon(ADDON)


_SETTINGS_FIXED = []


def fix_settings_version():
    """v5.10.513: the add-on's saved settings readable again. A settings.xml
    written as <settings version="4"> (by a newer Kodi or an older add-on) is
    refused whole by Kodi 22's beta ("unable to read setting values from
    version 4"): every YouTube setting fell back to its default, the quality
    chosen in Dex Hub never held and playback failed (a CoreELEC box; a Mac
    the same, mended by hand). The values are the same in version 2."""
    if _SETTINGS_FIXED:
        return
    _SETTINGS_FIXED.append(True)
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath('special://profile/addon_data/%s/settings.xml' % ADDON)
        with open(path, encoding='utf-8') as handle:
            text = handle.read()
        head = text[:200]
        if '<settings version="4">' not in head:
            return
        with open(path + '.v4', 'w', encoding='utf-8') as handle:
            handle.write(text)              # kept once, as found
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            handle.write(text.replace('<settings version="4">', '<settings version="2">', 1))
        os.replace(tmp, path)
        _log('settings.xml was version 4 (unreadable by this Kodi): now version 2')
    except Exception:
        return
    try:
        # its service read the settings when it started: off and on again,
        # so it serves videos with them (no Kodi restart)
        import xbmc
        for on in (False, True):
            xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled',
                                            'params': {'addonid': ADDON, 'enabled': on}}))
            xbmc.sleep(500)
    except Exception:
        pass


def quiet_setup():
    """No first-run wizard, subtitles in the person's language (else the video's own,
    else English), the device's country. Cheap: only what differs is written."""
    if not addon_ready(install=False):
        return False
    fix_settings_version()
    try:
        addon = _addon()
        mode, language = subtitle_choice()
        wanted = {'kodion.setup_wizard': 'false',
                  'kodion.video.quality.ask': 'false',
                  # 0 none, 2 the language (YouTube translates when the video has none), 5 every language
                  'kodion.subtitle.languages.num': {'off': '0', 'all': '5'}.get(mode, '2'),
                  'youtube.language': language,
                  'youtube.region': R.country(),
                  # its local server (the video's quality list) answers at once
                  # instead of sleeping between videos
                  'youtube.http.idle_sleep': 'false',
                  # the player fetches the video from YouTube itself (Kodi's own
                  # downloader) instead of through the add-on's Python server,
                  # which waited on IPv6 for every piece where IPv6 goes nowhere
                  'youtube.http.stream_redirect': 'true',
                  # subtitles downloaded while the video is looked up (in Dex Hub's
                  # process, IPv4 first) instead of through that server: the
                  # player waited 20 s on each subtitle track there
                  'kodion.subtitle.download': 'true'}
        import xbmc
        if xbmc.getCondVisibility('System.Platform.OSX'):
            # On macOS the add-on finds its own address by connecting a UDP socket
            # to port 0 of its listen address, which macOS refuses (errno 49); it
            # then hands out the network address while its server only listens on
            # 127.0.0.1, so every video fails. Listening on all addresses (its
            # server still only answers this network) makes the two agree.
            wanted['kodion.http.listen'] = '0.0.0.0'
        # v5.10.675: no frame rate written in the video list. It said 29.97 for a video YouTube
        # calls 30, the player's own reading said 30.000 a moment later, and a box set to match
        # the TV to the video switched the TV twice in the first seconds (the picture stood
        # still, box 64): the player's own reading alone, one switch
        features = [f for f in (addon.getSetting('kodion.mpd.stream.features') or '').split(',') if f]
        if features and 'no_fr_hint' not in features:
            wanted['kodion.mpd.stream.features'] = ','.join(features + ['no_fr_hint'])
        for key, value in wanted.items():
            if addon.getSetting(key) != value:
                addon.setSetting(key, value)
        return True
    except Exception as exc:
        _log('quiet setup: %s' % exc)
        return False


# ------------------------------------------------------------ subtitles
# (5.10.499) The add-on picks the subtitle of its language and, when the video
# has none, asks YouTube to translate one (auto-translate, as on YouTube).
SUB_LANGS = (('ar', 'العربية', 'Arabic'), ('en', 'الإنجليزية', 'English'), ('tr', 'التركية', 'Turkish'),
             ('fr', 'الفرنسية', 'French'), ('ur', 'الأوردية', 'Urdu'), ('fa', 'الفارسية', 'Persian'),
             ('id', 'الإندونيسية', 'Indonesian'), ('hi', 'الهندية', 'Hindi'), ('es', 'الإسبانية', 'Spanish'),
             ('de', 'الألمانية', 'German'), ('ru', 'الروسية', 'Russian'), ('it', 'الإيطالية', 'Italian'),
             ('pt', 'البرتغالية', 'Portuguese'), ('ja', 'اليابانية', 'Japanese'), ('ko', 'الكورية', 'Korean'),
             ('zh-Hans', 'الصينية', 'Chinese'))


def subtitle_choices():
    """[(key, label)]: off, the device's language, each language, every language."""
    out = [('off', _t('بدون ترجمة', 'Off')),
           ('auto', _t('لغة الجهاز (ترجمة تلقائية)', "Device language (auto-translated)"))]
    out += [(code, _t('%s (ترجمة تلقائية لو ما فيه)', '%s (auto-translated if missing)') % _t(ar, en)) for code, ar, en in SUB_LANGS]
    return out + [('all', _t('كل اللغات (تختار من المشغّل)', 'Every language (pick in the player)'))]


def subtitle_choice():
    """(mode, the add-on's language): mode off, all, or the language chosen."""
    key = (_library().get('subtitles') or 'auto')
    ui = 'en-US' if R.language() == 'en' else 'ar'
    if key in ('off', 'all', 'auto'):
        return key, ui
    return key, key


def set_subtitles(key):
    _save(lambda data: data.__setitem__('subtitles', key))
    quiet_setup()


def apply_subtitles(player):
    """Once a video plays: the chosen language's subtitle on (its translation
    when the video has none), or subtitles off. 'Every language' leaves the
    player's own choice. True when done; False while the player has not
    listed its subtitles yet (the caller asks again)."""
    import xbmc
    mode, language = subtitle_choice()
    try:
        if mode == 'off':
            player.showSubtitles(False)
            return True
        if mode == 'all':
            return True
        streams = [str(s or '').lower() for s in player.getAvailableSubtitleStreams()]
        if not streams:
            return False
        base = language.split('-')[0].lower()
        wanted = (xbmc.convertLanguage(base, xbmc.ISO_639_2) or base).lower()
        # downloaded files carry the language in their name ("<id> ar (External)"),
        # and the player reports odd codes for them (asr): the names are read too
        try:
            names = [str(t.get('name') or '').lower() for t in
                     (_rpc('Player.GetProperties', {'playerid': 1, 'properties': ['subtitles']}).get('subtitles') or [])]
        except Exception:
            names = []
        for index, stream in enumerate(streams):
            name = names[index] if index < len(names) else ''
            if stream.startswith(wanted) or stream.startswith(base) or (' %s ' % base) in (' %s ' % re.sub(r'[^a-z]+', ' ', name)):
                player.setSubtitleStream(index)
                player.showSubtitles(True)
                return True
        return True
    except Exception as exc:
        _log('subtitles: %s' % exc.__class__.__name__)
        return True


def subtitle_label():
    return dict(subtitle_choices()).get(_library().get('subtitles') or 'auto', '')


def quality():
    """The height the add-on plays at, as one of QUALITIES' labels."""
    try:
        return dict(QUALITIES).get(int(_addon().getSetting('kodion.mpd.quality.selection') or 4), '1080p')
    except Exception:
        return '1080p'


def set_quality(index):
    try:
        _addon().setSetting('kodion.mpd.quality.selection', str(QUALITIES[index][0]))
    except Exception as exc:
        _log('quality: %s' % exc)


def linked():
    """True when the add-on holds a YouTube sign-in (its saved refresh token)."""
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath('special://profile/addon_data/%s/access_manager.json' % ADDON)
        with open(path, encoding='utf-8') as handle:
            manager = json.load(handle).get('access_manager') or {}
        user = (manager.get('users') or {}).get(str(manager.get('current_user', 0))) or {}
        # one token per kind (tv, user, vr, dev), joined with '|': '|||' is none
        return any(part.strip() for part in str(user.get('refresh_token') or '').split('|'))
    except Exception:
        return False


ACTIVATE = 'https://www.youtube.com/activate'


def _module_paths(addon_id, seen):
    """The library folders of *addon_id*'s script.module dependencies, and of
    theirs (requests needs urllib3, idna, certifi, chardet)."""
    import xml.etree.ElementTree as ET
    import xbmcvfs
    out = []
    for base in ('special://home/addons/', 'special://xbmc/addons/'):
        root = xbmcvfs.translatePath(base + addon_id)
        if os.path.isfile(os.path.join(root, 'addon.xml')):
            break
    else:
        return out
    try:
        tree = ET.parse(os.path.join(root, 'addon.xml')).getroot()
    except Exception:
        return out
    if addon_id.startswith('script.module.'):
        for ext in tree.iter('extension'):
            if ext.get('point') == 'xbmc.python.module':
                out.append(os.path.join(root, ext.get('library') or 'lib'))
    for imp in tree.iter('import'):
        dep = imp.get('addon') or ''
        if dep.startswith('script.module.') and dep not in seen:
            seen.add(dep)
            out += _module_paths(dep, seen)
    return out


def _addon_code():
    """The official add-on's own modules (youtube_plugin, youtube_resolver) importable.

    v5.10.513: with the modules it needs. Kodi puts only Dex Hub's own
    dependencies on Dex Hub's path, so on a CoreELEC box the add-on's code
    stopped at 'No module named requests' (Link YouTube showed no code); a
    Mac had requests on the path by chance."""
    import sys
    import xbmcvfs
    fix_settings_version()
    path = xbmcvfs.translatePath('special://home/addons/%s/resources/lib' % ADDON)
    # v5.10.616: the chosen add-on's own code first: the engine and the official add-on both
    # hold youtube_plugin, and a path that already had the other one answered in its place
    if os.path.isdir(path):
        if path in sys.path:
            sys.path.remove(path)
        sys.path.insert(0, path)
    for folder in _module_paths(ADDON, set()):
        if folder not in sys.path and os.path.isdir(folder):
            sys.path.append(folder)


# v5.10.513: why the last link gave no code, for the page to show (a CoreELEC
# box failed within a second with nothing on screen and no way to see why)
LINK_ERROR = ['']


def _link_failed(kind, exc):
    import traceback
    text = str(getattr(exc, 'json_data', '') or exc or '')
    LINK_ERROR[0] = ('%s: %s' % (exc.__class__.__name__, text))[:160]
    _log('link %s: %s\n%s' % (kind, LINK_ERROR[0], traceback.format_exc()))


def link(show_code, show_state, stopped):
    """Link YouTube the way the add-on's own sign-in does (yt_login._do_login),
    with Dex Hub's page showing each code instead of the add-on's dialog.

    For every kind of sign-in the add-on keeps (tv, user, vr, dev) that it can
    ask for and does not hold yet: ask YouTube for a code, ``show_code(url,
    code, n)``, then wait for the person to allow it (10 minutes at most).
    The new sign-ins are saved where and how the add-on saves them.
    Returns 'linked', 'stopped' or 'failed'."""
    import xbmc
    LINK_ERROR[0] = ''
    try:
        _addon_code()
        network_guard()
        from youtube_plugin.youtube.provider import Provider
        from youtube_plugin.kodion.context import XbmcContext
        context = XbmcContext()
        provider = Provider()
        client = provider.get_client(context)
        manager = context.get_access_manager()
        addon_id = context.get_param('addon_id', None)
        access_tokens, refresh_tokens, expiry_timestamp, kinds = _saved_tokens(manager, addon_id)
    except Exception as exc:
        _link_failed('setup', exc)
        return 'failed'
    new_api = not hasattr(manager, 'get_access_tokens')
    if new_api:
        # v5.10.615: YouTube 7.7 counts the expiry in seconds from now (it adds the time itself)
        left = int(expiry_timestamp - time.time()) if expiry_timestamp and expiry_timestamp > 0 else 0
        expiry_timestamp = left if left > 0 else 0
    new_access = dict.fromkeys(kinds, None)
    tokens = list(kinds)
    shown = 0
    monitor = xbmc.Monitor()
    for index, kind in enumerate(kinds):
        try:
            if access_tokens[index] and refresh_tokens[index]:
                new_access[kind] = access_tokens[index]
                tokens[index] = (access_tokens[index], expiry_timestamp, refresh_tokens[index])
                continue
        except IndexError:
            pass
        token = ('', expiry_timestamp, '')
        try:
            answer = client.request_device_and_user_code(index)
            if not answer:
                continue
            interval = int(answer.get('interval', 5))
            interval = interval if 0 < interval <= 60 else 5
            url = answer.get('verification_url') or 'https://www.youtube.com/activate'
            shown += 1
            show_code(url, answer['user_code'], shown)
            for _step in range((10 * 60) // interval):
                if stopped() or monitor.waitForAbort(interval):
                    return 'stopped'
                answer2 = client.request_access_token(index, answer['device_code'])
                if not answer2:
                    break
                if 'error' not in answer2:
                    access, refresh = answer2.get('access_token', ''), answer2.get('refresh_token', '')
                    token = (access, int(answer2.get('expires_in', 3600)) if (access or refresh) else 0, refresh)
                    show_state('ok', shown)
                    break
                if answer2['error'] != 'authorization_pending':
                    _log('link: %s' % answer2['error'])
                    show_state(answer2['error'], shown)
                    break
        except Exception as exc:
            # v5.10.513: the next kind is still asked (one refused kind
            # left the page with no code), and the reason is shown
            _link_failed(kind, exc)
            continue
        finally:
            new_access[kind] = token[0]
            tokens[index] = token
    if not shown and not any(new_access.values()):
        return 'failed'
    try:
        provider.reset_client(context=context, access_tokens=new_access)
    except TypeError:
        provider.reset_client()             # YouTube 7.7: no arguments
    manager.update_access_token(addon_id, *zip(*tokens))
    return 'linked' if any(new_access.values()) else 'failed'


def _saved_tokens(manager, addon_id=None):
    """(access tokens, refresh tokens, expiry time, kinds) as the YouTube add-on keeps them.

    v5.10.615: YouTube 7.7 (Nov 2026) keeps two kinds, tv and personal, read with
    get_access_token / get_refresh_token (lists) and the expiry in the user's details; the
    add-on before it had four kinds and get_access_tokens / get_refresh_tokens. Dex Hub asked
    the old names and 7.7 answered AttributeError: the sign-in page showed no code."""
    if hasattr(manager, 'get_access_tokens'):
        access, _n, expiry = manager.get_access_tokens()
        refresh, _n = manager.get_refresh_tokens()
        return list(access), list(refresh), expiry, ['tv', 'user', 'vr', 'dev']
    access = list(manager.get_access_token(addon_id) or [])
    refresh = list(manager.get_refresh_token(addon_id) or [])
    try:
        expiry = float((manager.get_current_user_details(addon_id) or {}).get('token_expires', -1))
    except (TypeError, ValueError):
        expiry = -1
    return access, refresh, expiry, ['tv', 'personal']


def sign_in():
    """The add-on's own sign-in: it shows the code to type at youtube.com/activate."""
    import xbmc
    xbmc.executebuiltin('RunPlugin(plugin://%s/sign/in/)' % ADDON)


def sign_out():
    import xbmc
    xbmc.executebuiltin('RunPlugin(plugin://%s/sign/out/)' % ADDON)


# ------------------------------------------------------------ quality in the player
# (5.10.497) Dex Hub asks the add-on's public resolver (youtube_resolver, its
# xbmc.python.module for other add-ons) for the video's stream and gives it to
# the player itself, with every quality as its own video stream
# (inputstream.adaptive's manual-osd), so the player's Sources button lists the
# qualities and switches between them in place, as YouTube's own does.
ISA = 'inputstream.adaptive'


def dexhub_url(video_id, title='', trailer=False):
    from urllib.parse import urlencode
    query = {'action': 'youtube_play', 'v': video_id}
    if title:
        query['title'] = title
    if trailer:
        query['trailer'] = '1'
    return 'plugin://plugin.video.dexhub/?' + urlencode(query)


MUSIC_QUEUE = 'dexhub.yt.music.q'      # 5.10.564: the music player's songs {id: [title, artist, picture]}


def music_notice(video_id):
    """A song of the music player's queue starts while the player is not on the
    screen: Kodi's notice at the top says which, with its picture."""
    try:
        import xbmcgui
        home = xbmcgui.Window(10000)
        if home.getProperty('dexhub.yt.music') != '1' or home.getProperty('dexhub.yt.music.open') == '1':
            return
        info = (json.loads(home.getProperty(MUSIC_QUEUE) or '{}') or {}).get(video_id)
        if info:
            _log('music: now playing %s' % video_id)
            xbmcgui.Dialog().notification(info[0] or 'YouTube', ('\u266a  ' + info[1]) if info[1] else '\u266a',
                                          info[2] or '', 5000, False)
    except Exception as exc:
        _log('music notice: %s' % exc.__class__.__name__)


SHORT_LIVED = ('android_vr',)
_STEADY = []


def _steady_clients():
    """v5.10.675: the engine's player asks YouTube as several apps and keeps the last answer's
    link for each format; the last app asked is the Quest's (ANDROID_VR), whose links YouTube
    stops serving some 30 s in (HTTP 403 in inputstream.adaptive: the picture froze, Kodi took
    it for the end and played the next episode; box 64, 21 Dec 2026). The same video's iPhone
    and Android links were read whole from the same network. So the Quest is asked only when
    no other app gave the video."""
    if _STEADY:
        return
    _STEADY.append(True)
    try:
        from youtube_plugin.youtube.client.player_client import YouTubePlayerClient as Client
    except Exception as exc:
        _log('steady clients: %s' % exc.__class__.__name__)
        return
    if getattr(Client, '_dexhub_steady', False):
        return
    original = Client.load_stream_info

    def load_stream_info(self, *args, **kwargs):
        groups = getattr(self, '_client_groups', None)
        if not groups:
            return original(self, *args, **kwargs)
        steady = tuple((name, tuple(c for c in clients if c not in SHORT_LIVED)) for name, clients in groups)
        if steady == groups:
            return original(self, *args, **kwargs)
        self._client_groups = steady
        try:
            result = original(self, *args, **kwargs)
            if result and result[0]:
                return result
        except Exception as exc:
            _log('steady clients: none of them gave the video (%s): the Quest too' % exc.__class__.__name__)
        finally:
            self._client_groups = groups
        return original(self, *args, **kwargs)

    Client.load_stream_info = load_stream_info
    Client._dexhub_steady = True


def player_item(video_id, title='', notice=True):
    """A ListItem for ``video_id`` with all its qualities, or None (then the add-on plays it)."""
    if notice:
        music_notice(video_id)
    import sys
    import xbmcaddon
    import xbmcgui
    try:
        _addon_code()
        network_guard()
        import youtube_resolver
        try:
            # its local server (which serves the video list) sleeps when idle;
            # the add-on wakes it the same way before it plays
            from youtube_plugin.kodion.context import XbmcContext
            from youtube_plugin.kodion.constants import SERVER_WAKEUP
            context = XbmcContext()
            # v5.10.616: YouTube 7.7 named it wakeup (ipc_exec before): with the old name the
            # server stayed asleep and the player was handed a video list nobody served
            # (inputstream.adaptive: "Permanent failure", CoreELEC box, 25 Nov 2026)
            wake = getattr(context, 'wakeup', None) or getattr(context, 'ipc_exec')
            wake(SERVER_WAKEUP, timeout=5)
        except Exception as exc:
            _log('wake: %s' % exc)
        _steady_clients()
        streams = youtube_resolver.resolve(video_id) or []
    except Exception as exc:
        _log('resolver: %s' % exc)
        return None
    stream = next((s for s in streams if s.get('container') == 'mpd' and s.get('url')), None)
    if stream and not isa_usable():
        _log('inputstream.adaptive cannot start on this Kodi: HLS in Kodi\'s own player')
        return _direct_item(video_id, title)
    if stream and not _served(stream['url']):
        # v5.10.616: the video list is served by the add-on's own server, and nothing answers
        # there (a YouTube 7.7 build with its service switched off, CoreELEC box, 25 Nov 2026):
        # the video's direct streams instead, as the add-on itself plays when its server sleeps
        _log('its local server does not answer: direct streams')
        return _direct_item(video_id, title)
    if not stream:
        return None
    meta = stream.get('meta') or {}
    thumbs = meta.get('thumbnails') or {}
    thumb = ((thumbs.get('maxres') or thumbs.get('720') or thumbs.get('high') or {}).get('url')) or ''
    subtitles = [path for path in (meta.get('subtitles') or []) if path]
    headers = stream.get('headers')
    if isinstance(headers, dict) and headers:
        from urllib.parse import urlencode
        headers = urlencode(headers)
    entry = {'url': stream['url'], 'title': title or meta.get('title') or '', 'thumb': thumb,
             'subtitles': subtitles, 'headers': headers or ''}
    _keep_prepared(video_id, entry)
    return _isa_item(video_id, entry)


# its path holds youtube/manifest: Dex Hub's tests for a YouTube video playing know it as before
LOCAL_LISTS = 'special://temp/dexhub_youtube/manifest/'


def _local_list(video_id, url):
    """v5.10.675: the video list copied into Kodi's temp folder, its address on Dex Hub's own
    list server (None when the copy or that server is missing). Kodi looks the played address up
    when a video stops; a list on the YouTube add-on's server was looked up there while Kodi's
    screen waited, and that server waited on Kodi's screen: both stood 2 minutes (box 64, 21 Dec
    2026). Kodi's player reads no file path, so youtube_lists serves the copy and answers at once;
    the video's parts still come from the add-on's server (the list names them in full)."""
    import xbmcvfs
    try:
        import urllib.request
        with urllib.request.urlopen(str(url).split('|', 1)[0], timeout=3) as response:
            body = response.read() if response.status == 200 else b''
    except Exception as exc:
        _log('%s: video list not copied: %s' % (video_id, exc.__class__.__name__))
        return None
    if b'<MPD' not in body[:4096] or b'<BaseURL>http' not in body:
        return None
    folder = xbmcvfs.translatePath(LOCAL_LISTS)
    try:
        os.makedirs(folder, exist_ok=True)
        now = time.time()
        for name in os.listdir(folder):
            old = os.path.join(folder, name)
            if now - os.path.getmtime(old) > 86400:
                os.remove(old)
        path = os.path.join(folder, '%s.mpd' % video_id)
        with open(path + '.tmp', 'wb') as handle:
            handle.write(body)
        os.replace(path + '.tmp', path)
    except Exception as exc:
        _log('%s: video list not copied: %s' % (video_id, exc))
        return None
    from . import youtube_lists
    return youtube_lists.address(video_id) or None


def _kept_list(video_id, entry):
    """v5.10.678: the address of the copy made after this look-up, or None. Copying it again asks the YouTube
    add-on's server, which waits on Kodi's screen while that screen waits for this answer: 3 s and more of no
    remote (seen when a card's preview started right after the mini player was closed)."""
    import xbmcvfs
    try:
        path = os.path.join(xbmcvfs.translatePath(LOCAL_LISTS), '%s.mpd' % video_id)
        if os.path.getmtime(path) < float(entry.get('at') or 0) - 30:
            return None
    except (OSError, TypeError, ValueError):
        return None
    from . import youtube_lists
    return youtube_lists.address(video_id) or None


def _isa_item(video_id, entry, local=None):
    """The player's ListItem for a looked-up video ({'url', 'title', 'thumb', 'subtitles', 'headers'})."""
    import xbmcgui
    item = xbmcgui.ListItem(entry.get('title') or video_id, offscreen=True)
    item.setPath(local or _local_list(video_id, entry['url']) or entry['url'])
    item.setMimeType('application/dash+xml')
    item.setContentLookup(False)
    if entry.get('thumb'):
        item.setArt({'thumb': entry['thumb'], 'fanart': entry['thumb']})
    if entry.get('subtitles'):
        item.setSubtitles(list(entry['subtitles']))
    item.setProperty('inputstream', ISA)
    item.setProperty('%s.stream_selection_type' % ISA, 'manual-osd')
    if entry.get('headers'):
        item.setProperty('%s.manifest_headers' % ISA, entry['headers'])
        item.setProperty('%s.stream_headers' % ISA, entry['headers'])
    try:
        tag = item.getVideoInfoTag()
        tag.setTitle(entry.get('title') or '')
        tag.setMediaType('video')
    except Exception:
        pass
    return item


# ------------------------------------------------------------ v5.10.675: looked up ahead
# Pressing a video waited ~3 s on YouTube's answer (the add-on's code loaded, three or four apps
# asked) before the player opened (box 64). The page asks while the remote rests on a card, and
# the player asks for the next video before this one ends; the answer is kept a while in Kodi's
# temp folder, so pressing it hands the player the video list at once.
PREPARED_FOR = 1200               # s: YouTube's links last hours; the add-on's list file a while
_PREP_LOCK = threading.Lock()


def _prepared_path():
    import xbmcvfs
    return xbmcvfs.translatePath('special://temp/dexhub_youtube_prepared.json')


def _read_prepared():
    try:
        with open(_prepared_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _keep_prepared(video_id, entry):
    if not video_id or not entry.get('url'):
        return
    with _PREP_LOCK:
        now = time.time()
        data = {k: v for k, v in _read_prepared().items()
                if isinstance(v, dict) and now - float(v.get('at') or 0) < PREPARED_FOR}
        data[video_id] = dict(entry, at=now)
        for old in sorted(data, key=lambda k: data[k].get('at') or 0)[:-8]:
            data.pop(old, None)
        try:
            path = _prepared_path()
            with open(path + '.tmp', 'w', encoding='utf-8') as handle:
                json.dump(data, handle)
            os.replace(path + '.tmp', path)
        except Exception as exc:
            _log('prepared: %s' % exc.__class__.__name__)


def prepared_entry(video_id):
    entry = _read_prepared().get(video_id or '')
    if not isinstance(entry, dict) or not entry.get('url'):
        return None
    if time.time() - float(entry.get('at') or 0) >= PREPARED_FOR:
        return None
    return entry


def prepared_item(video_id, title='', notice=True):
    """The player's ListItem from a look-up made ahead, or None (then it is looked up now)."""
    entry = prepared_entry(video_id)
    if entry is None:
        return None
    # the add-on's server still hands out the kept video list (its file can go): copied now, unless it was
    local = _kept_list(video_id, entry) or _local_list(video_id, entry['url'])
    if not local:
        return None
    if title:
        entry = dict(entry, title=title)
    if notice:
        music_notice(video_id)
    _log('%s: looked up ahead (%d s ago)' % (video_id, time.time() - float(entry.get('at') or 0)))
    return _isa_item(video_id, entry, local)


def prepare(video_id, title=''):
    """Looks the video up now (out of sight), for the player to start at once later."""
    if not re.match(r'^[A-Za-z0-9_-]{6,20}$', str(video_id or '')) or prepared_entry(video_id):
        return
    if not addon_ready(install=False) or not isa_usable():
        return
    with _TRAILER_LOCK:
        if prepared_entry(video_id):
            return
        if time.time() - _TRAILER_SETUP[0] > 600:
            _TRAILER_SETUP[0] = time.time()
            try:
                quiet_setup()
            except Exception:
                pass
        started = time.time()
        item = player_item(video_id, title, notice=False)
    _log('%s: looked up ahead in %.1f s%s' % (video_id, time.time() - started, '' if item else ' (nothing)'))


_TRAILER_LOCK = threading.Lock()
_TRAILER_SETUP = [0.0]


def trailer_stream(video_id, title=''):
    """v5.10.621 (issue #30): a film's YouTube trailer as a stream for Dex Hub's trailer player
    ({'url', 'mime', 'props', 'title', 'video_id'}), or None. Used when IMDb refuses the network
    (403) or has no trailer; it needs the YouTube add-on, as TMDb Helper's trailers do."""
    if not re.match(r'^[A-Za-z0-9_-]{6,20}$', str(video_id or '')) or not addon_ready(install=False):
        return None
    # one at a time: the add-on's client is not made for several threads, and the Home looks up
    # up to three titles at once while the cursor moves
    with _TRAILER_LOCK:
        if time.time() - _TRAILER_SETUP[0] > 600:
            _TRAILER_SETUP[0] = time.time()
            try:
                quiet_setup()
            except Exception:
                pass
        item = prepared_item(video_id, title, notice=False) or player_item(video_id, title)
    if item is None:
        return None
    url = item.getPath()
    if not url:
        return None
    props = {}
    for name in ('inputstream', '%s.stream_selection_type' % ISA, '%s.manifest_headers' % ISA,
                 '%s.stream_headers' % ISA):
        value = item.getProperty(name)
        if value:
            props[name] = value
    mime = 'application/dash+xml' if props.get('inputstream') and '.m3u8' not in url else (
        'application/vnd.apple.mpegurl' if '.m3u8' in url or 'hls' in url.lower() else 'video/mp4')
    if url.startswith('http://127.0.0.1:') and prepared_entry(video_id):
        # v5.10.675: played through Dex Hub's route (its look-up kept): Kodi looks a stopped
        # video's address up, and one on a server written in Python stood Kodi 2 minutes when
        # a preview stopped (box 64, 22 Dec 2026); a plugin address is not looked up
        url = dexhub_url(video_id, title, trailer=True)
    return {'url': url, 'mime': mime, 'props': props, 'title': title or 'Trailer',
            'video_id': 'yt:%s' % video_id}


_ISA_OK = []


def isa_usable():
    """v5.10.616: False when Kodi refuses this inputstream.adaptive's interface: another major
    version, or an add-on asking for a newer interface than this Kodi's (Kodi takes an older minor
    one: Kodi 22 RC2 has 3.5.0 and takes 3.4.x). A failure Kodi gives with no reason (CoreELEC's
    canary 20261119) is remembered after the first video (_isa_marked)."""
    if _ISA_OK:
        return _ISA_OK[0]
    usable = True
    try:
        import xbmc
        import xbmcaddon
        import xml.etree.ElementTree as ET
        kodi = xbmc.getInfoLabel('System.AddonVersion(kodi.binary.instance.inputstream)') or ''
        root = ET.parse(os.path.join(xbmcaddon.Addon(ISA).getAddonInfo('path'), 'addon.xml')).getroot()
        node = next((n for n in root.iter('import') if n.get('addon') == 'kodi.binary.instance.inputstream'), None)
        built = (node.get('version') or '') if node is not None else ''
        least = (node.get('minversion') or built) if node is not None else ''

        def parts(text):
            return tuple(int(p) for p in text.split('.')[:3] if p.isdigit())
        if kodi and built and (parts(kodi)[:1] != parts(built)[:1] or parts(least) > parts(kodi)):
            usable = False
            _log('inputstream.adaptive was built for inputstream %s, this Kodi has %s' % (built, kodi))
    except Exception:
        usable = True
    if usable and _isa_marked():
        usable = False
    _ISA_OK.append(usable)
    return usable


# v5.10.616: a failure remembered. CoreELEC's canary (20261119) has an inputstream.adaptive built
# for this Kodi's interface that still fails to start (no line of its own): the first YouTube video
# that fails through it marks this Kodi and this inputstream.adaptive, and plays again at once in
# Kodi's own player (HLS); a CoreELEC or inputstream.adaptive update clears the mark.
ISA_TRY = 'dexhub.yt.isa_try'
_ISA_FILE = 'youtube_isa.json'


def _isa_key():
    import xbmc
    # the build carries Kodi's git hash (a CoreELEC update changes it); System.OSVersionInfo
    # answers "Busy" at first, so it is not part of it
    return '|'.join((xbmc.getInfoLabel('System.BuildVersion'), xbmc.getInfoLabel('System.AddonVersion(%s)' % ISA)))


def _isa_path():
    import xbmcaddon
    import xbmcvfs
    return os.path.join(xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('profile')),
                        _ISA_FILE)


_ISA_MARK_KEEP = 12 * 3600


def _isa_marked():
    """v5.10.619: the mark holds 12 hours, then inputstream.adaptive is tried again: Kodi's own
    player plays YouTube's lists without sound (every variant is picture only, the sound a list of
    its own that Kodi's player leaves out), so a mark kept for good left every video silent."""
    try:
        with open(_isa_path(), encoding='utf-8') as handle:
            state = json.load(handle)
        return state.get('broken') == _isa_key() and time.time() - float(state.get('at') or 0) < _ISA_MARK_KEEP
    except Exception:
        return False


def isa_tried(video_id, title=''):
    """A YouTube video handed to inputstream.adaptive (the plugin call, before the player opens it)."""
    try:
        import xbmcgui
        xbmcgui.Window(10000).setProperty(ISA_TRY, json.dumps({'v': video_id, 't': title, 'at': time.time()}))
    except Exception:
        pass


def _isa_state():
    try:
        with open(_isa_path(), encoding='utf-8') as handle:
            state = json.load(handle)
        return state if isinstance(state, dict) else {}
    except Exception:
        return {}


def isa_try_ok():
    """The player opened it (the service, onAVStarted): failures counted so far are forgotten."""
    try:
        import xbmcgui
        xbmcgui.Window(10000).clearProperty(ISA_TRY)
    except Exception:
        pass
    try:
        if _isa_state().get('fails') and not _isa_marked():
            os.remove(_isa_path())
    except Exception:
        pass


def isa_try_failed():
    """The player stopped before it opened the video handed to inputstream.adaptive (the service):
    the mark is written and the video's Dex Hub address returned, to play again; else ''."""
    try:
        import xbmcgui
        home = xbmcgui.Window(10000)
        raw = home.getProperty(ISA_TRY)
        if not raw:
            return ''
        home.clearProperty(ISA_TRY)
        tried = json.loads(raw)
        if time.time() - float(tried.get('at') or 0) > 45:
            return ''
        # v5.10.619: marked only after two failures in a row. One "Permanent failure" came when a
        # video was started just after another was stopped (CoreELEC box, 28 Nov 2026), and the
        # mark then held every video to one HLS stream, with no quality choice and three times as
        # slow to start, on a Kodi whose inputstream.adaptive played them a minute before.
        key = _isa_key()
        state = _isa_state()
        fails = (int(state.get('fails') or 0) if state.get('key') == key else 0) + 1
        state = {'key': key, 'fails': fails, 'at': int(time.time())}
        if fails >= 2:
            state['broken'] = key
        with open(_isa_path(), 'w', encoding='utf-8') as handle:
            json.dump(state, handle)
        if fails >= 2:
            _ISA_OK[:] = [False]
            _log('inputstream.adaptive did not start on this Kodi twice: YouTube plays in Kodi\'s own player from now on')
        else:
            _log('inputstream.adaptive did not start (once): the video plays again')
        return dexhub_url(tried.get('v') or '', tried.get('t') or '')
    except Exception as exc:
        _log('inputstream.adaptive mark: %s' % exc)
        return ''


def _hdr_screen():
    """True when the screen shows HDR (Kodi lists the HDR kinds it can send)."""
    try:
        import xbmc
        return bool(xbmc.getInfoLabel('System.SupportedHDRTypes').strip())
    except Exception:
        return False


def _line_mbps():
    """The line's measured speed (Mbit/s, line_speed.py), 0 when not measured yet."""
    try:
        from . import line_speed
        return float(line_speed.estimate()[0] or 0)
    except Exception:
        return 0.0


def _hls_variant(url, headers=None, max_height=2160):
    """The best variant of an HLS master list, '' when none.

    v5.10.616: up to 4K (YouTube's lists carry VP9 2160p60, SDR and HDR); HDR only on a screen
    that shows it; and none heavier than 70 % of the line once its speed is known (the lightest
    one left when every one is heavier)."""
    hdr_ok, line = _hdr_screen(), _line_mbps()
    try:
        import urllib.request
        from urllib.parse import urljoin
        sent = dict((k, v) for k, v in (headers or {}).items() if k.lower() != 'accept-encoding')
        sent.setdefault('User-Agent', 'Mozilla/5.0')
        request = urllib.request.Request(url, headers=sent)
        with urllib.request.urlopen(request, timeout=8) as answer:
            raw = answer.read(2000000)
            if (answer.headers.get('Content-Encoding') or '').lower() == 'gzip' or raw[:2] == b'\x1f\x8b':
                import gzip
                raw = gzip.decompress(raw)
            text = raw.decode('utf-8', 'replace')
        found_all, lines = [], text.splitlines()
        for index, entry in enumerate(lines):
            if not entry.startswith('#EXT-X-STREAM-INF:'):
                continue
            target = next((l.strip() for l in lines[index + 1:index + 3] if l.strip() and not l.startswith('#')), '')
            found = re.search(r'RESOLUTION=\d+x(\d+)', entry)
            height = int(found.group(1)) if found else 0
            rate = re.search(r'(?<![-A-Z])BANDWIDTH=(\d+)', entry)
            rate = int(rate.group(1)) if rate else 0
            codecs = (re.search(r'CODECS="([^"]*)"', entry) or [None, ''])[1]
            hdr = 'vp09.02' in codecs or 'av01.0.' in codecs and '.10.' in codecs
            if not target or (height and height > max_height) or (hdr and not hdr_ok):
                continue
            found_all.append(((height, hdr, rate), urljoin(url, target)))
        if not found_all:
            return ''
        fitting = [v for v in found_all if not line or v[0][2] <= line * 0.7 * 1000000]
        best = max(fitting) if fitting else min(found_all, key=lambda v: v[0][2])
        _log('HLS variant %dp%s %.1f Mbit/s (line %s)' % (best[0][0], ' HDR' if best[0][1] else '',
                                                          best[0][2] / 1e6, '%.0f Mbit/s' % line if line else 'not measured'))
        return best[1]
    except Exception as exc:
        _log('HLS variants: %s' % exc)
    return ''


def _served(url):
    """False when *url* is on this device's own server (the add-on's, 127.0.0.1) and nothing
    answers there."""
    try:
        from urllib.parse import urlsplit
        parts = urlsplit(str(url).split('|', 1)[0])
        if parts.hostname not in ('127.0.0.1', 'localhost'):
            return True
        import socket
        with socket.create_connection((parts.hostname, parts.port or 80), timeout=1.5):
            return True
    except Exception:
        return False


def _direct_item(video_id, title=''):
    """A ListItem of the video's best direct stream (no MPD list), or None."""
    import xbmcgui
    try:
        _addon_code()
        _steady_clients()
        from youtube_plugin.youtube.provider import Provider
        from youtube_plugin.kodion.context import XbmcContext
        context = XbmcContext()
        client = Provider().get_client(context=context)
        if hasattr(client, 'load_stream_info'):         # the engine (YouTube 7.4.x)
            streams, _item = client.load_stream_info(video_id=video_id, use_mpd=False)
        else:                                           # YouTube 7.7
            streams, _item = client.get_streams(context=context, video_id=video_id, use_mpd=False)
    except Exception as exc:
        _log('direct streams: %s' % exc)
        return None
    streams = sorted([s for s in list(streams or []) if s.get('url') and s.get('container') != 'mpd'],
                     key=lambda s: s.get('sort', (0, 0)))
    # v5.10.616: HLS first (Kodi plays it itself), the one with sound and picture together before
    # the adaptive one (separate renditions)
    streams.sort(key=lambda s: (0 if s.get('container') == 'hls' and not s.get('adaptive') else
                                1 if s.get('container') == 'hls' else 2))
    if not streams:
        return None
    stream = streams[0]
    meta = stream.get('meta') or {}
    thumbs = meta.get('thumbnails') or {}
    thumb = ((thumbs.get('maxres') or thumbs.get('720') or thumbs.get('high') or {}).get('url')) or ''
    url = stream['url']
    headers = dict(stream.get('headers')) if isinstance(stream.get('headers'), dict) else {}
    if not isa_usable():
        # v5.10.616: Kodi's own player reads the lists as sent; asked compressed, it could not
        # read them (20 s, "could not find codec parameters")
        headers = dict((k, v) for k, v in headers.items() if k.lower() != 'accept-encoding')
    if (stream.get('container') == 'hls' or '.m3u8' in url) and not isa_usable():
        # v5.10.616: Kodi's own player read every variant of the master list first (20 s and
        # more on a CoreELEC box): it is given the one variant chosen here
        url = _hls_variant(url, headers) or url
    if headers:
        from urllib.parse import urlencode
        url = '%s|%s' % (url, urlencode(headers))
    item = xbmcgui.ListItem(title or meta.get('title') or video_id, offscreen=True)
    item.setPath(url)
    item.setContentLookup(False)
    if stream.get('container') == 'hls' or '.m3u8' in url:
        item.setMimeType('application/vnd.apple.mpegurl')
        if isa_usable():
            item.setProperty('inputstream', ISA)
    if thumb:
        item.setArt({'thumb': thumb, 'fanart': thumb})
    subtitles = [path for path in (meta.get('subtitles') or []) if path]
    if subtitles:
        item.setSubtitles(subtitles)
    try:
        tag = item.getVideoInfoTag()
        tag.setTitle(title or meta.get('title') or '')
        tag.setMediaType('video')
    except Exception:
        pass
    _log('direct stream: %s' % (stream.get('title') or stream.get('container') or '?'))
    return item


def playing():
    """True while the player plays a YouTube video (Dex Hub's or the add-on's)."""
    import xbmc
    path = xbmc.getInfoLabel('Player.FilenameAndPath') or ''
    # v5.10.675: dexhub_youtube/manifest/ID.mpd, the list copied into Kodi's temp folder, holds it too
    return 'action=youtube_play' in path or 'youtube/manifest' in path


def _rpc(method, params):
    import xbmc
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})))
    return answer.get('result') or {}


def qualities():
    """[(index, label, detail, current)] of the playing video: Automatic first,
    then one row a quality (the add-on lists the better codec first), highest first."""
    try:
        props = _rpc('Player.GetProperties', {'playerid': 1, 'properties': ['videostreams', 'currentvideostream']})
    except Exception:
        return []
    current = props.get('currentvideostream') or {}
    streams = props.get('videostreams') or []

    def name(stream):
        return re.sub(r'\[/?B\]', '', str(stream.get('name') or '')).strip()

    auto = [s for s in streams if name(s).lower().startswith('automatic')]
    fixed = [s for s in streams if s not in auto and int(s.get('height') or 0)]
    on_auto = name(current).lower().startswith('automatic')
    rows = []
    if auto:
        top = max(auto, key=lambda s: int(s.get('height') or 0))
        playing = current if on_auto else top
        label = _t('تلقائي', 'Automatic')
        rows.append((playing.get('index', top['index']), label,
                     _t('أعلى جودة يتحملها اتصالك', 'The best your connection takes'), on_auto))
    chosen = {}
    for stream in sorted(fixed, key=lambda s: -int(s.get('height') or 0)):
        label = re.sub(r'\s*\(.*?\)', '', name(stream)) or '%dp' % int(stream['height'])
        if label not in chosen or (not on_auto and stream.get('index') == current.get('index')):
            chosen[label] = stream
    for label, stream in sorted(chosen.items(), key=lambda kv: -int(kv[1].get('height') or 0)):
        rows.append((stream['index'], label, str(stream.get('codec') or '').upper(),
                     not on_auto and stream.get('index') == current.get('index')))
    return rows


def set_quality_now(index):
    import xbmc
    xbmc.Player().setVideoStream(int(index))
