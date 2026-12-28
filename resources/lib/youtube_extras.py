# -*- coding: utf-8 -*-
"""YouTube extras (v5.10.675): what TizenTube adds to YouTube's TV app, made Dex Hub's way.

The user (20 Dec 2026), after AB Tools' TizenTube layout for the official add-on: «كلها ...
بطريقة افضل واحلى». Nothing of AB Tools' files is used (all rights reserved); the ideas are
TizenTube's and YouTube's own.

- SponsorBlock (sponsor.ajay.app, the public database the YouTube community keeps): the parts of
  a video that are an ad read, a self-promotion, a "subscribe" request, an intro, an end card, a
  preview, filler or a music video's non-music part. Per kind: off, ask (Dex Hub's own skip
  button, the one for intros, says what it skips) or skip (jumped over, a notice says so). The
  video's id is sent as the first four letters of its SHA-256 only, as SponsorBlock asks of
  privacy-minded clients. The kinds that are on are marked on the seek bar in their colours.
- Chapters: YouTube's own (its "next" answer: chapterRenderer / macroMarkers), else the
  community's (SponsorBlock "chapter" segments). Their starts are marks on the seek bar, the one
  playing is named beside the time, and the player's Chapters button lists them to jump.
- DeArrow (the same people's): a video's title and picture as the community wrote them, without
  the bait (CAPITALS, "you won't believe"), on the rows. Titles only, or titles and pictures.
- Sound: when a video has more than one audio track (dubbed ones), the Arabic one, else the
  original, else as the player chose.

The settings are one file in the profile (youtube_extras.json); the YouTube page's settings menu
changes them.
"""
import hashlib
import json
import threading
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

SB_API = 'https://sponsor.ajay.app/api/skipSegments/%s?categories=%s&actionTypes=%s'
BRAND_API = 'https://sponsor.ajay.app/api/branding/%s'
THUMB_API = 'https://dearrow-thumb.ajay.app/api/v1/getThumbnail?videoID=%s&time=%s'
UA = 'DexHub/5.10 (Kodi)'
TIMEOUT = 6
STORE = 'youtube_extras.json'

# kind, Arabic, English, colour on the seek bar (SponsorBlock's own), default
KINDS = (
    ('sponsor', 'إعلان مدفوع', 'Sponsor', 'FF00D400', 'skip'),
    ('selfpromo', 'ترويج ذاتي', 'Self-promotion', 'FFFFFF00', 'ask'),
    ('interaction', 'طلب اشتراك أو لايك', 'Subscribe reminder', 'FFCC00FF', 'ask'),
    ('intro', 'مقدمة', 'Intro', 'FF00FFFF', 'ask'),
    ('outro', 'خاتمة وشاشة نهاية', 'End cards', 'FF0202ED', 'ask'),
    ('preview', 'ملخص أو لمحة', 'Preview / recap', 'FF008FD6', 'off'),
    ('filler', 'حشو خارج الموضوع', 'Filler tangent', 'FF7300FF', 'off'),
    ('music_offtopic', 'جزء بلا موسيقى (في الأغاني)', 'Non-music part', 'FFFF9900', 'ask'),
)
MODES = ('off', 'ask', 'skip')
DEFAULTS = {'sb': dict((k, d) for k, _a, _e, _c, d in KINDS), 'chapters': True, 'dearrow': 'titles',
            'audio': 'arabic', 'rtl': True, 'previews': True, 'player': True}
SKIP_WORDS = {
    'sponsor': ('تخطّي الإعلان', 'Skip sponsor'), 'selfpromo': ('تخطّي الترويج', 'Skip promotion'),
    'interaction': ('تخطّي الطلب', 'Skip reminder'), 'intro': ('تخطّي المقدمة', 'Skip intro'),
    'outro': ('تخطّي الخاتمة', 'Skip end cards'), 'preview': ('تخطّي الملخص', 'Skip preview'),
    'filler': ('تخطّي الحشو', 'Skip filler'), 'music_offtopic': ('تخطّي للأغنية', 'Skip to the music'),
}

import re
_ARABIC = re.compile('[\u0600-\u06ff]')
_lock = threading.Lock()
_mem = {}
KEEP = 6 * 3600


def _t(ar, en):
    try:
        from . import youtube_feed
        return youtube_feed._t(ar, en)
    except Exception:
        return en


def _log(text):
    try:
        import xbmc
        xbmc.log('[DexHub] youtube extras: %s' % text, xbmc.LOGINFO)
    except Exception:
        pass


# ── settings ─────────────────────────────────────────────────────────────

def settings():
    try:
        from . import profile_scope
        data = profile_scope._read(profile_scope.path(STORE), {})
    except Exception:
        data = {}
    cfg = json.loads(json.dumps(DEFAULTS))
    if isinstance(data, dict):
        for k in DEFAULTS:
            if k in data:
                if k == 'sb' and isinstance(data[k], dict):
                    cfg['sb'].update((c, m) for c, m in data[k].items() if c in cfg['sb'] and m in MODES)
                elif k != 'sb':
                    cfg[k] = data[k]
    return cfg


def save(cfg):
    from . import profile_scope
    profile_scope._write(profile_scope.path(STORE), cfg)


# ── fetching ─────────────────────────────────────────────────────────────

def _get(url):
    try:
        from . import youtube_feed
        youtube_feed.network_guard()
    except Exception:
        pass
    with urlopen(Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'}), timeout=TIMEOUT) as answer:
        return json.loads(answer.read().decode('utf-8'))


def _kept(key, make, keep=KEEP):
    now = time.time()
    with _lock:
        held = _mem.get(key)
        if held and now - held[0] < keep:
            return held[1]
    try:
        value = make()
    except Exception as exc:
        # 404: SponsorBlock has nothing for this prefix; kept too, so it is not asked again
        value = [] if '404' in str(exc) else None
        if value is None:
            _log('%s: %s' % (key, str(exc)[:120]))
            return None
    with _lock:
        _mem[key] = (now, value)
        while len(_mem) > 400:
            _mem.pop(next(iter(_mem)))
    return value


def _prefix(video_id):
    return hashlib.sha256(video_id.encode('utf-8')).hexdigest()[:4]


def _of_video(rows, video_id):
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get('videoID') == video_id:
            return row
    return {}


def segments(video_id):
    """[{'kind', 'a', 'b', 'action'}] for the video, the community's chapters included
    ('action' 'chapter', with 'title'). [] when there are none; None when not reachable."""
    kinds = json.dumps([k for k, _a, _e, _c, _d in KINDS] + ['chapter'])
    actions = json.dumps(['skip', 'chapter'])
    url = SB_API % (_prefix(video_id), quote(kinds), quote(actions))
    rows = _kept('sb:' + _prefix(video_id), lambda: _get(url))
    if rows is None:
        return None
    out = []
    for s in _of_video(rows, video_id).get('segments') or []:
        try:
            a, b = float(s['segment'][0]), float(s['segment'][1])
        except Exception:
            continue
        if b > a:
            out.append({'kind': s.get('category') or '', 'a': a, 'b': b, 'action': s.get('actionType') or 'skip',
                        'title': s.get('description') or ''})
    out.sort(key=lambda s: s['a'])
    return out


def youtube_chapters(video_id):
    """YouTube's own chapters [(start seconds, title)], from its "next" answer."""
    def make():
        from . import youtube_feed as Y
        answer = Y._ask('next', {'videoId': video_id})
        found = []
        for ch in Y._walk(answer, 'chapterRenderer', []):
            try:
                found.append((int(ch.get('timeRangeStartMillis') or 0) / 1000.0, Y._text(ch.get('title'))))
            except Exception:
                pass
        if not found:
            for m in Y._walk(answer, 'macroMarkersListItemRenderer', []):
                start = (((m.get('onTap') or {}).get('watchEndpoint') or {}).get('startTimeSeconds'))
                if start is not None:
                    found.append((float(start), Y._text(m.get('title'))))
        seen, out = set(), []
        for start, title in sorted(found):
            if int(start) not in seen and title:
                seen.add(int(start))
                out.append((start, title))
        return out
    return _kept('ch:' + video_id, make) or []


def chapters(video_id, segs=None):
    own = youtube_chapters(video_id)
    if own:
        return own
    return [(s['a'], s['title']) for s in (segs or []) if s['action'] == 'chapter' and s['title']]


# ── DeArrow ──────────────────────────────────────────────────────────────

def _clean_title(text):
    text = (text or '').strip()
    return text[1:].strip() if text.startswith('>') else text


def branding(video_id):
    """(title, picture) the community gave the video, '' where none is trusted."""
    rows = _kept('br:' + _prefix(video_id), lambda: _get(BRAND_API % _prefix(video_id)))
    data = (rows or {}).get(video_id) if isinstance(rows, dict) else None
    if not isinstance(data, dict):
        return '', ''
    title = ''
    for t in data.get('titles') or []:
        if not t.get('original') and (t.get('locked') or int(t.get('votes') or 0) >= 0) and t.get('title'):
            title = _clean_title(t['title'])
            break
    thumb = ''
    for t in data.get('thumbnails') or []:
        if not t.get('original') and (t.get('locked') or int(t.get('votes') or 0) >= 0) and t.get('timestamp') is not None:
            thumb = THUMB_API % (video_id, t['timestamp'])
            break
    return title, thumb


def dearrow(items, mode=None, budget=4.0):
    """The rows' video items with DeArrow's titles (and pictures, mode 'all'), in place.
    At most `budget` seconds: what is not back by then keeps YouTube's own."""
    mode = mode or settings().get('dearrow') or 'off'
    if mode == 'off':
        return items
    videos = [i for i in items or [] if isinstance(i, dict) and i.get('kind') == 'video' and i.get('id')]
    if not videos:
        return items
    from concurrent.futures import ThreadPoolExecutor, wait
    pool = ThreadPoolExecutor(max_workers=6)
    jobs = dict((pool.submit(branding, v['id']), v) for v in videos)
    done, _late = wait(list(jobs), timeout=budget)
    pool.shutdown(wait=False)
    changed = 0
    for job in done:
        try:
            title, thumb = job.result()
        except Exception:
            continue
        item = jobs[job]
        if title and _ARABIC.search(item.get('title') or '') and not _ARABIC.search(title):
            title = ''        # the community writes in English: an Arabic video keeps its Arabic title
        if title and title != item.get('title'):
            item.setdefault('yt_title', item.get('title') or '')
            item['title'] = title
            changed += 1
        if thumb and mode == 'all':
            item['thumb'] = item['big'] = thumb
    if changed:
        _log('DeArrow: %d of %d titles' % (changed, len(videos)))
    return items


# ── the player ───────────────────────────────────────────────────────────

def _percent(x, total):
    return max(0.0, min(100.0, 100.0 * x / total)) if total else 0.0


def bar_ranges(segs, chaps, total, cfg):
    """The seek bar's two csv strings: SponsorBlock's parts (kinds not off) and the chapters'
    marks (a mark is a range from a point to itself)."""
    parts = []
    for s in segs or []:
        if s['action'] == 'skip' and cfg['sb'].get(s['kind'], 'off') != 'off':
            parts += ['%.3f' % _percent(s['a'], total), '%.3f' % _percent(min(s['b'], total), total)]
    marks = []
    if cfg.get('chapters', True):
        for start, _title in chaps or []:
            if 1 < start < total - 1:
                p = '%.3f' % _percent(start, total)
                marks += [p, p]
    return ','.join(parts), ','.join(marks)


def chapter_at(chaps, position):
    name = ''
    for start, title in chaps or []:
        if start <= position + 0.5:
            name = title
    return name


def segment_at(segs, position, total, cfg, handled):
    for s in segs or []:
        key = (s['kind'], round(s['a'], 1))
        if s['action'] != 'skip' or key in handled:
            continue
        mode = cfg['sb'].get(s['kind'], 'off')
        if mode != 'off' and s['a'] <= position < s['b'] - 1 and (not total or s['a'] < total - 2):
            return s, mode, key
    return None, '', None


def pick_audio(streams, want='arabic'):
    """The index of the audio track to play, or -1 to leave the player's: Arabic first
    (when asked), then the original. `streams` as Player.GetProperties lists them."""
    if want == 'device' or not streams or len(streams) < 2:
        return -1
    def lang(s):
        return str(s.get('language') or '').lower()
    def name(s):
        return str(s.get('name') or '').lower()
    if want == 'arabic':
        for i, s in enumerate(streams):
            if lang(s) in ('ar', 'ara') or lang(s).startswith('ar-') or 'arabic' in name(s) or 'عربي' in name(s):
                return i
    for i, s in enumerate(streams):
        if 'original' in name(s) or 'أصلي' in name(s):
            return i
    return -1


class SkipButton(object):
    """Dex Hub's skip button (dexhub_skip.xml), saying what it skips."""

    def __init__(self, seg):
        import xbmcaddon
        import xbmcgui

        outer = self

        class _Dialog(xbmcgui.WindowXMLDialog):
            def onInit(self):
                ar, en = SKIP_WORDS.get(seg['kind'], ('تخطّي', 'Skip'))
                self.getControl(100).setLabel(_t(ar, en))
                self.setFocusId(100)

            def onClick(self, control_id):
                if control_id == 100:
                    outer.clicked = True
                    self.close()

            def onAction(self, action):
                aid = action.getId()
                if aid in (10, 18, 92, 216):
                    outer.dismissed = True
                    self.close()
                elif aid in (1, 2, 3, 4):
                    import xbmc
                    self.close()
                    xbmc.executebuiltin('Action(%s)' % {1: 'Left', 2: 'Right', 3: 'Up', 4: 'Down'}[aid])
                elif aid == 12:
                    import xbmc
                    xbmc.executebuiltin('Action(Pause)')

        self.seg, self.clicked, self.dismissed = seg, False, False
        path = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
        self.window = _Dialog('dexhub_skip.xml', path, 'Default', '1080i')
        self.window.show()

    def close(self):
        try:
            self.window.close()
        except Exception:
            pass


class Session(object):
    """One video's extras while it plays (youtube_page._watch calls tick() every second)."""
    PROPS = ('dhs.yt.on', 'dhs.yt.b1', 'dhs.yt.b2', 'dhs.yt.sb', 'dhs.yt.chapters', 'dhs.yt.chapter', 'dhs.yt.id', 'dhs.yt.chlist')

    def __init__(self):
        import xbmcgui
        self.home = xbmcgui.Window(10000)
        self.video_id, self.segs, self.chaps, self.total = '', [], [], 0
        self.handled, self.button, self.audio_done, self.drawn = set(), None, False, None
        self.cfg = settings()

    def start(self, video_id):
        self.stop(clear=False)
        self.video_id, self.segs, self.chaps, self.total = video_id, [], [], 0
        self.handled, self.audio_done, self.drawn = set(), False, None
        self.cfg = settings()
        self.home.setProperty('dhs.yt.on', '1')
        self.home.setProperty('dhs.yt.b1', _t('الفصول', 'Chapters'))
        self.home.setProperty('dhs.yt.b2', _t('التعليقات', 'Comments'))
        self.home.setProperty('dhs.yt.id', video_id)

        def fetch(vid=video_id):
            segs = segments(vid) or []
            chaps = chapters(vid, segs) if self.cfg.get('chapters', True) else []
            if vid == self.video_id:
                self.segs, self.chaps = segs, chaps
                self.home.setProperty('dhs.yt.chlist', json.dumps(chaps))
                _log('%s: %d parts, %d chapters' % (vid, len([s for s in segs if s['action'] == 'skip']), len(chaps)))
        threading.Thread(target=fetch, name='dexhub-yt-extras').start()

    def tick(self, player, position, total):
        import xbmc
        if not self.video_id:
            return
        if total and (self.drawn != (len(self.segs), len(self.chaps), int(total))):
            sb, marks = bar_ranges(self.segs, self.chaps, total, self.cfg)
            self.home.setProperty('dhs.yt.sb', sb)
            self.home.setProperty('dhs.yt.chapters', marks)
            self.drawn = (len(self.segs), len(self.chaps), int(total))
        name = chapter_at(self.chaps, position)
        if self.home.getProperty('dhs.yt.chapter') != name:
            self.home.setProperty('dhs.yt.chapter', name)
        if not self.audio_done and position > 1:
            self.audio_done = self._audio(player)
        # SponsorBlock
        if self.button is not None:
            seg = self.button.seg
            if self.button.clicked:
                self._jump(player, seg, total)
                self._close_button()
            elif self.button.dismissed or not (seg['a'] <= position < seg['b']):
                self.handled.add((seg['kind'], round(seg['a'], 1)))
                self._close_button()
            return
        if xbmc.getCondVisibility('Window.IsActive(videoosd) | Player.Seeking | Player.Paused'):
            return
        seg, mode, key = segment_at(self.segs, position, total, self.cfg, self.handled)
        if not seg:
            return
        if mode == 'skip':
            self.handled.add(key)
            self._jump(player, seg, total)
            import xbmcgui
            ar, en = dict((k, (a, e)) for k, a, e, _c, _d in KINDS).get(seg['kind'], ('جزء', 'Part'))
            xbmcgui.Dialog().notification('SponsorBlock', _t('تم تخطّي: %s', 'Skipped: %s') % _t(ar, en),
                                          'special://home/addons/plugin.video.dexhub/resources/media/homeui/yt_logo.png', 2500, False)
        elif mode == 'ask' and xbmc.getCondVisibility('Window.IsActive(fullscreenvideo)'):
            try:
                self.button = SkipButton(seg)
            except Exception as exc:
                _log('skip button: %s' % exc)
                self.handled.add(key)

    def _jump(self, player, seg, total):
        end = seg['b'] if not total else min(seg['b'], total - 1)
        try:
            player.seekTime(float(end))
        except RuntimeError:
            pass

    def _audio(self, player):
        want = self.cfg.get('audio') or 'arabic'
        if want == 'device':
            return True
        try:
            from . import youtube_feed as Y
            streams = (Y._rpc('Player.GetProperties', {'playerid': 1, 'properties': ['audiostreams']}) or {}).get('audiostreams') or []
        except Exception:
            streams = []
        if not streams:
            return False
        index = pick_audio(streams, want)
        if index >= 0:
            try:
                player.setAudioStream(index)
                _log('audio: track %d (%s)' % (index, streams[index].get('language') or streams[index].get('name')))
            except RuntimeError:
                return False
        return True

    def _close_button(self):
        if self.button is not None:
            self.button.close()
            self.button = None

    def stop(self, clear=True):
        self._close_button()
        if clear:
            self.video_id = ''
            for p in self.PROPS:
                self.home.clearProperty(p)


# ── the player's YouTube buttons (plugin actions) ────────────────────────

def chapters_menu():
    """The Chapters button: the video's chapters, the one playing marked; OK jumps there."""
    import xbmc
    import xbmcgui
    home = xbmcgui.Window(10000)
    try:
        chaps = json.loads(home.getProperty('dhs.yt.chlist') or '[]')
    except Exception:
        chaps = []
    if not chaps:
        xbmcgui.Dialog().notification('YouTube', _t('ما فيه فصول لهذا الفيديو', 'This video has no chapters'),
                                      xbmcgui.NOTIFICATION_INFO, 2500)
        return
    player = xbmc.Player()
    try:
        now = player.getTime()
    except RuntimeError:
        now = 0
    current = chapter_at(chaps, now)
    labels = []
    for start, title in chaps:
        stamp = '%d:%02d:%02d' % (start // 3600, start % 3600 // 60, start % 60) if start >= 3600 else '%d:%02d' % (start // 60, start % 60)
        labels.append('%s   [COLOR 80FFFFFF]%s[/COLOR]' % (('[B]%s[/B]' % title) if title == current else title, stamp))
    pick = xbmcgui.Dialog().select(_t('الفصول', 'Chapters'), labels,
                                   preselect=max(0, [t for _s, t in chaps].index(current)) if current in [t for _s, t in chaps] else 0)
    if pick >= 0:
        try:
            player.seekTime(float(chaps[pick][0]) + 0.1)
        except RuntimeError:
            pass


def comments(video_id, limit=40):
    """[(author, text, likes)] of the video's top comments (YouTube's "next" answer, then its
    comments page)."""
    def make():
        from . import youtube_feed as Y
        answer = Y._ask('next', {'videoId': video_id})
        token = ''
        for item in Y._walk(answer, 'itemSectionRenderer', []):
            if 'comment' in json.dumps(item.get('targetId') or item.get('sectionIdentifier') or ''):
                for c in Y._walk(item, 'continuationCommand', []):
                    token = c.get('token') or token
        if not token:
            for panel in Y._walk(answer, 'engagementPanelSectionListRenderer', []):
                if 'comment' in str(panel.get('panelIdentifier') or ''):
                    for c in Y._walk(panel, 'continuationCommand', []):
                        token = c.get('token') or token
        if not token:
            return []
        page = Y._ask('next', {'continuation': token})
        out = []
        for e in Y._walk(page, 'commentEntityPayload', []):
            props = e.get('properties') or {}
            author = ((e.get('author') or {}).get('displayName')) or ''
            text = ((props.get('content') or {}).get('content')) or ''
            likes = ((e.get('toolbar') or {}).get('likeCountNotliked')) or ''
            if text:
                out.append((author, text, likes))
        if not out:
            for c in Y._walk(page, 'commentRenderer', []):
                out.append((Y._text(c.get('authorText')), Y._text(c.get('contentText')), Y._text(c.get('voteCount'))))
        return out[:limit]
    return _kept('cm:' + video_id, make, keep=600) or []


def _comment_token(answer):
    """The comments' first page in a video's "next" answer (and their count), or ('', '')."""
    from . import youtube_feed as Y
    token, count = '', ''
    for panel in Y._walk(answer, 'engagementPanelSectionListRenderer', []):
        if 'comment' in str(panel.get('panelIdentifier') or ''):
            for head in Y._walk(panel, 'engagementPanelTitleHeaderRenderer', []):
                count = Y._text(head.get('contextualInfo')) or count
            for c in Y._walk(panel, 'continuationCommand', []):
                token = token or c.get('token') or ''
    if not token:
        for item in Y._walk(answer, 'itemSectionRenderer', []):
            if 'comment' in json.dumps(item.get('targetId') or item.get('sectionIdentifier') or ''):
                for c in Y._walk(item, 'continuationCommand', []):
                    token = token or c.get('token') or ''
    return token, count


def comment_rows(page):
    """([{'author', 'text', 'time', 'likes', 'replies', 'avatar'}], the next page's token) of one
    comments page; replies (replyLevel above 0) are left out."""
    from . import youtube_feed as Y
    rows = []
    for e in Y._walk(page, 'commentEntityPayload', []):
        props = e.get('properties') or {}
        if int(props.get('replyLevel') or 0):
            continue
        text = ((props.get('content') or {}).get('content')) or ''
        if not text:
            continue
        author = e.get('author') or {}
        toolbar = e.get('toolbar') or {}
        rows.append({'author': author.get('displayName') or '', 'text': text,
                     'time': props.get('publishedTime') or '',
                     'likes': toolbar.get('likeCountNotliked') or '',
                     'replies': toolbar.get('replyCount') or '',
                     'avatar': author.get('avatarThumbnailUrl') or ''})
    if not rows:
        for c in Y._walk(page, 'commentRenderer', []):
            rows.append({'author': Y._text(c.get('authorText')), 'text': Y._text(c.get('contentText')),
                         'time': Y._text(c.get('publishedTimeText')), 'likes': Y._text(c.get('voteCount')),
                         'replies': str(c.get('replyCount') or ''),
                         'avatar': ((c.get('authorThumbnail') or {}).get('thumbnails') or [{}])[-1].get('url') or ''})
    token = ''
    for ep in page.get('onResponseReceivedEndpoints') or []:
        found = (ep.get('reloadContinuationItemsCommand') or ep.get('appendContinuationItemsAction') or {})
        items = found.get('continuationItems') or []
        if items and 'continuationItemRenderer' in items[-1]:
            for c in Y._walk(items[-1], 'continuationCommand', []):
                token = c.get('token') or token
    return rows, token


_NOT_DRAWN = None


def drawable(text):
    """v5.10.675: text without the emoji Kodi's fonts have no picture for (drawn as empty boxes in
    the comments, box 64): pictographs, their joiners, skin tones and keycap marks."""
    global _NOT_DRAWN
    import re
    if _NOT_DRAWN is None:
        _NOT_DRAWN = re.compile('[\U0001F000-\U0001FAFF\U000E0020-\U000E007F\u200d\ufe0e\ufe0f\u20e3]+')
    lines = [re.sub(r'[ \t]{2,}', ' ', _NOT_DRAWN.sub('', line)).strip() for line in str(text or '').split('\n')]
    return '\n'.join(line for line in lines if line) if any(lines) else ''


def wrapped(text, width=42):
    """v5.10.675: a comment broken into lines here: Kodi did not wrap long Arabic text without line
    breaks and showed one cut line where three fit (box 64)."""
    import textwrap
    return '\n'.join(textwrap.fill(par, width, break_long_words=False, break_on_hyphens=False) if par else ''
                     for par in str(text or '').split('\n'))


def comments_page(video_id, token=''):
    """(rows, next token, count) of a video's comments; the first page when no token is given."""
    from . import youtube_feed as Y
    count = ''
    if not token:
        token, count = _comment_token(Y._ask('next', {'videoId': video_id}))
        if not token:
            return [], '', count
    rows, nxt = comment_rows(Y._ask('next', {'continuation': token}))
    return rows, nxt, count


def mostly_arabic(text):
    """v5.10.675: more Arabic letters than Latin ones: the panel reads right to left whatever the interface's
    language (an Arabic description in the English layout read left-aligned and mixed, the user: annoying)."""
    import re
    text = str(text or '')
    arabic = len(re.findall(r'[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]', text))
    latin = len(re.findall(r'[A-Za-z]', text))
    return arabic > latin


COMMENT_LINES = 3          # a comment's lines in the comments list (tools/yt_comments_xml.py)


def is_long(text):
    return len(wrapped(drawable(text)).split('\n')) > COMMENT_LINES


def preview(text):
    """A comment's first lines for the list, the last ending in … when there is more (Kodi drew
    the fourth line over the likes under it, box 64)."""
    lines = wrapped(drawable(text)).split('\n')
    if len(lines) <= COMMENT_LINES:
        return '\n'.join(lines)
    return '\n'.join(lines[:COMMENT_LINES - 1] + [lines[COMMENT_LINES - 1].rstrip() + ' …'])


class InfoPanel(object):
    """v5.10.675: the reading panel beside the playing video (tools/yt_info_xml.py): a video's
    description, or a comment in full. *info*: kind, title, avatar, who, whosub, chips (up to 4),
    text; Up / Down scroll the text, Back closes it, Play / Pause reach the video."""

    def __init__(self, info):
        import xbmcaddon
        import xbmcgui
        text = wrapped(drawable(info.get('text') or ''), 48)
        props = {'kind': info.get('kind') or '', 'title': drawable(info.get('title') or ''),
                 'avatar': info.get('avatar') or '', 'who': drawable(info.get('who') or ''),
                 'whosub': info.get('whosub') or '', 'text': text,
                 'hint': _t('▲ ▼ للتمرير   ·   رجوع للإغلاق', '▲ ▼ to scroll   ·   Back to close')
                 if text.count('\n') > 16 else ''}
        for n, chip in enumerate([c for c in info.get('chips') or [] if c][:4], 1):
            props['chip%d' % n] = chip

        class _Dialog(xbmcgui.WindowXMLDialog):
            def onInit(self):
                for key, value in props.items():
                    self.setProperty('in.' + key, value)
                try:
                    self.setFocusId(61)
                except RuntimeError:
                    pass

            def onAction(self, action):
                aid = action.getId()
                if aid in (10, 18, 92, 216, 247, 257, 275, 61467, 61448):
                    self.close()
                elif aid in (12, 68, 79):                  # pause / play: the video, not the panel
                    import xbmc
                    xbmc.executebuiltin('Action(Pause)' if aid == 12 else 'Action(PlayPause)')

        path = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
        rtl = mostly_arabic((info.get('title') or '') + ' ' + (info.get('text') or '')[:600])
        self.dialog = _Dialog('dexhub_yt_info%s.xml' % ('_rtl' if rtl else ''), path, 'Default', '1080i')

    def show(self):
        self.dialog.doModal()
        del self.dialog


class CommentsPanel(object):
    """v5.10.675: the video's comments in a panel at the side of the playing video (as the YouTube
    app's): picture, name, time, text, likes and replies; more come as the list nears its end."""

    def __init__(self, video_id):
        import threading
        import xbmcaddon
        import xbmcgui
        outer = self
        self.video_id, self.token, self.busy, self.rows = video_id, '', False, []
        self.lock = threading.Lock()

        class _Dialog(xbmcgui.WindowXMLDialog):
            def onInit(self):
                outer.window = self
                self.setProperty('cm.head', _t('التعليقات', 'Comments'))
                self.setProperty('cm.state', _t('جاري جلب التعليقات…', 'Loading comments…'))
                outer.more(first=True)

            def onClick(self, control_id):
                if control_id != 50:
                    return
                pos = self.getControl(50).getSelectedPosition()
                if 0 <= pos < len(outer.rows) and is_long(outer.rows[pos]['text']):
                    # v5.10.675: the whole comment in the reading panel (it was cut at three lines)
                    row = outer.rows[pos]
                    chips = []
                    if row['likes']:
                        chips.append(_t('%s إعجاب', '%s likes') % row['likes'])
                    if row['replies'] and row['replies'] != '0':
                        chips.append(_t('%s رد', '%s replies') % row['replies'])
                    InfoPanel({'kind': _t('تعليق', 'Comment'), 'title': '', 'avatar': row['avatar'],
                               'who': row['author'], 'whosub': row['time'], 'chips': chips,
                               'text': row['text']}).show()

            def onAction(self, action):
                aid = action.getId()
                if aid in (10, 18, 92, 216, 247, 257, 275, 61467, 61448):
                    self.close()
                elif aid in (12, 68, 79):                  # pause / play: the video, not the panel
                    import xbmc
                    xbmc.executebuiltin('Action(Pause)' if aid == 12 else 'Action(PlayPause)')
                elif aid in (3, 4, 5, 6, 104, 105) and self.getFocusId() == 50:
                    try:
                        pos, size = self.getControl(50).getSelectedPosition(), self.getControl(50).size()
                    except RuntimeError:
                        return
                    if size and pos >= size - 4:
                        outer.more()

        path = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
        import xbmc
        # v5.10.675: the comments of an Arabic video read right to left, whatever the interface's language
        rtl = mostly_arabic(xbmc.getInfoLabel('Player.Title')) if xbmc.getInfoLabel('Player.Title') else _t('ar', 'en') == 'ar'
        self.window = None
        self.dialog = _Dialog('dexhub_yt_comments%s.xml' % ('_rtl' if rtl else ''), path, 'Default', '1080i')

    def show(self):
        self.dialog.doModal()
        del self.dialog

    def more(self, first=False):
        import threading
        with self.lock:
            if self.busy or (not first and not self.token):
                return
            self.busy = True
        thread = threading.Thread(target=self._fetch, args=(first,), name='DexHub-yt-comments')
        thread.daemon = True
        thread.start()

    def _fetch(self, first):
        import xbmcgui
        try:
            rows, token, count = comments_page(self.video_id, '' if first else self.token)
        except Exception as exc:
            _log('comments: %s' % exc.__class__.__name__)
            rows, token, count = [], '', ''
        window = self.window
        try:
            if window is None:
                return
            if first and count:
                window.setProperty('cm.head', '%s   [COLOR 99FFFFFF]%s[/COLOR]' % (_t('التعليقات', 'Comments'), count))
            items = []
            for row in rows:
                author = drawable(row['author'])
                li = xbmcgui.ListItem(author, preview(row['text']), offscreen=True)
                li.setArt({'thumb': row['avatar'], 'icon': row['avatar']})
                # a direction mark before each part: an Arabic name next to "8 months ago" turned it
                # into "months ago 8" (box 64)
                mark = _t('\u200f', '\u200e')
                li.setProperty('head', '%s%s   [COLOR 99FFFFFF]%s%s[/COLOR]' % (mark, author, mark, row['time']) if row['time'] else author)
                foot = []
                if row['likes']:
                    foot.append(_t('%s إعجاب', '%s likes') % row['likes'])
                if row['replies'] and row['replies'] != '0':
                    foot.append(_t('%s رد', '%s replies') % row['replies'])
                if is_long(row['text']):
                    foot.append('[COLOR FFFFFFFF]%s[/COLOR]' % _t('اضغط لقراءة الكل', 'Select to read it all'))
                li.setProperty('foot', '   ·   '.join(foot))
                items.append(li)
            if items:
                window.getControl(50).addItems(items)
                self.rows.extend(rows)
            if first:
                window.setProperty('cm.state', '' if items else _t('ما فيه تعليقات، أو أنها مقفلة',
                                                                    'No comments, or they are turned off'))
                if items:
                    window.setFocusId(50)
            self.token = token
        except RuntimeError:
            pass                                           # closed meanwhile
        finally:
            self.busy = False


def comments_view():
    import xbmc
    import xbmcgui
    video_id = xbmcgui.Window(10000).getProperty('dhs.yt.id')
    if not video_id:
        xbmcgui.Dialog().notification('YouTube', _t('ما قدرت أجيب التعليقات', 'No comments could be read'),
                                      xbmcgui.NOTIFICATION_INFO, 2500)
        return
    xbmc.executebuiltin('Dialog.Close(videoosd,true)')
    CommentsPanel(video_id).show()


def settings_menu():
    """YouTube extras' settings (from the YouTube page's settings menu)."""
    import xbmcgui
    cfg = settings()
    words = {'off': _t('مطفي', 'Off'), 'ask': _t('يسأل', 'Ask'), 'skip': _t('يتخطّى', 'Skip')}
    da = {'off': _t('مطفي', 'Off'), 'titles': _t('العناوين', 'Titles'), 'all': _t('العناوين والصور', 'Titles and pictures')}
    au = {'arabic': _t('العربي أولًا', 'Arabic first'), 'original': _t('الأصلي', 'Original'), 'device': _t('حسب المشغل', "Player's choice")}
    on = lambda v: _t('شغّال', 'On') if v else _t('مطفي', 'Off')
    while True:
        rows = ['SponsorBlock: %s' % ', '.join('%s %s' % (_t(a, e), words[cfg['sb'][k]]) for k, a, e, _c, _d in KINDS[:3]) + '…',
                _t('الفصول على شريط التقدم: %s', 'Chapters on the seek bar: %s') % on(cfg.get('chapters')),
                _t('DeArrow (عناوين بلا طُعم): %s', 'DeArrow (no clickbait): %s') % da.get(cfg.get('dearrow'), cfg.get('dearrow')),
                _t('الصوت: %s', 'Audio: %s') % au.get(cfg.get('audio'), cfg.get('audio')),
                _t('الصفوف من اليمين بالعربي: %s', 'Rows right to left in Arabic: %s') % on(cfg.get('rtl')),
                _t('معاينة الفيديو في الكرت: %s', 'Video preview in the tile: %s') % on(cfg.get('previews')),
                _t('مشغّل YouTube الخاص: %s', "YouTube's own player: %s") % on(cfg.get('player', True))]
        pick = xbmcgui.Dialog().select(_t('إضافات YouTube', 'YouTube extras'), rows)
        if pick < 0:
            return
        if pick == 0:
            while True:
                kinds = ['%s: [B]%s[/B]' % (_t(a, e), words[cfg['sb'][k]]) for k, a, e, _c, _d in KINDS]
                n = xbmcgui.Dialog().select('SponsorBlock', kinds)
                if n < 0:
                    break
                k = KINDS[n][0]
                cfg['sb'][k] = MODES[(MODES.index(cfg['sb'][k]) + 1) % len(MODES)]
                save(cfg)
        elif pick == 1:
            cfg['chapters'] = not cfg.get('chapters')
        elif pick == 2:
            keys = ['off', 'titles', 'all']
            n = xbmcgui.Dialog().select('DeArrow', [da[k] for k in keys])
            if n >= 0:
                cfg['dearrow'] = keys[n]
                try:
                    from . import youtube_feed as Y
                    with Y._lock:
                        Y._mem.clear()          # the rows are asked again, with the new titles
                except Exception:
                    pass
        elif pick == 3:
            keys = ['arabic', 'original', 'device']
            n = xbmcgui.Dialog().select(_t('الصوت', 'Audio'), [au[k] for k in keys])
            if n >= 0:
                cfg['audio'] = keys[n]
        elif pick == 4:
            cfg['rtl'] = not cfg.get('rtl')
        elif pick == 5:
            cfg['previews'] = not cfg.get('previews')
        elif pick == 6:
            cfg['player'] = not cfg.get('player', True)
        save(cfg)
