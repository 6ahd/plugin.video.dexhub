# -*- coding: utf-8 -*-
"""v5.10.675: YouTube's own player (dexhub_yt_player.xml), in place of the films' player menu.

The films' menu had grown a YouTube row of its own (Chapters, Comments) that Right did not reach
and that crowded it; the user asked for a player of YouTube's own, as SmartTube's. While a video
from Dex Hub's YouTube page plays (youtube_page._watch), the skin's player menu hands over to this
one (DHYTOSD1: VideoOSD.xml sets Window(Home).Property(dhs.yt.osdask) and closes itself):
- the title and channel at the top;
- a thin bar in YouTube red with SponsorBlock's parts in green and the chapters' starts marked,
  the time and the chapter above it; Left / Right on the bar move 10 s, quicker while held, and
  the video jumps once the remote rests;
- one row of round buttons: back 10 s, play / pause, forward 10 s, chapters, comments, quality,
  subtitles, next;
- Down: the videos up next (the queue's, then YouTube's own suggestions).
It hides itself after a few seconds without a key (not while paused). It is shown with show() and
driven from _watch's loop (tick() ten times a second), so SponsorBlock keeps skipping meanwhile.
"""
import json
import re
import threading
import time

import xbmc
import xbmcgui

from .. import youtube_feed as Y
from .. import lazy_tb as traceback
from . import quiet_stop
from . import long_back

ICONS = 'special://home/addons/plugin.video.dexhub/resources/media/ytplayer/'
ASK = 'dhs.yt.osdask'          # set by the skin's player menu when it hands over
READY = 'dhs.yt.player'        # this player is there to take it (the skin hands over only then)
BX, BW, BAR_TOP, ROW_TOP = 96, 1728, 714, 753     # tools/yt_player_xml.py draws with the same
STEPS = (10, 10, 15, 30, 30, 60, 60, 120)
HIDE_AFTER, HIDE_ROW_AFTER = 6.0, 15.0
PILL_W, MID_W, CAP_W = 212, 112, 64    # a button's slot in each group (tools/yt_player_xml.py)
LISTS = (401, 400, 402, 403)     # Description, Subscribe | playing | the video's | the player's settings

A_LEFT, A_RIGHT, A_UP, A_DOWN = 1, 2, 3, 4
BACKS = (10, 18, 92, 216, 247, 257, 275, 61467, 61448)
_t = Y._t


def _clock(seconds):
    seconds = max(0, int(seconds or 0))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)


def _id_of(path):
    found = re.search(r'[?&]v=([\w-]{11})', path or '') or re.search(r'(?:file=|youtube[/\\]manifest[/\\])([\w-]{11})\.mpd', path or '')
    return found.group(1) if found else ''


class _Window(xbmcgui.WindowXMLDialog):
    owner = None

    def onInit(self):
        if self.owner is not None:
            self.owner.filled(self)

    def onAction(self, action):
        if self.owner is not None:
            self.owner.action(self, action)

    def onClick(self, control_id):
        if self.owner is not None:
            self.owner.click(self, control_id)

    def onFocus(self, control_id):
        if self.owner is not None:
            self.owner.focus(self, control_id)


class Player(object):
    """YouTube's player over the video, opened by the skin's hand-over (see the module's notes)."""

    def __init__(self, known):
        self.known = known or {}
        self.win = None
        self.video_id = ''
        self.idle = 0.0
        self.pending = None          # where the bar's cursor is, not yet jumped to
        self.seek_from = 0.0
        self.last_press = 0.0
        self.streak = 0
        self.paused = None
        self.buttons = {}            # what a button does -> (its list, its place)
        self.related = {}            # video id -> suggestions
        self.state = {}              # video id -> likes, channel, liked, subscribed (youtube_feed.video_state)
        self.after = None            # (a panel's window id, when it opened): this player again when it closes
        self.drawn = 0.0
        home = xbmcgui.Window(10000)
        home.clearProperty(ASK)
        home.setProperty(READY, '1')

    # ------------------------------------------------------------ opening and closing
    def wanted(self):
        if self.win is not None:
            return False
        home = xbmcgui.Window(10000)
        if home.getProperty(ASK):
            home.clearProperty(ASK)
            return True
        if self.after is not None:
            window, since = self.after
            if time.time() - since > 0.8 and not xbmc.getCondVisibility('Window.IsVisible(%d)' % window):
                self.after = None
                return True
        return bool(xbmc.getCondVisibility('Window.IsActive(videoosd)'))

    def open(self, player):
        import xbmcaddon
        xbmc.executebuiltin('Dialog.Close(videoosd,true)')
        try:
            path = player.getPlayingFile()
        except RuntimeError:
            path = ''
        self.video_id = _id_of(path) or xbmcgui.Window(10000).getProperty('dhs.yt.id')
        self.pending, self.streak, self.paused = None, 0, None
        self.idle = time.time()
        rtl = _t('ar', 'en') == 'ar'
        root = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
        win = _Window('dexhub_yt_player%s.xml' % ('_rtl' if rtl else ''), root, 'Default', '1080i')
        win.owner = self
        self.win = win
        win.show()

    def close(self):
        win, self.win = self.win, None
        if win is not None:
            win.owner = None
            try:
                win.close()
            except RuntimeError:
                pass
        if self.pending is not None:
            self._jump(xbmc.Player())

    def stop(self):
        self.close()
        home = xbmcgui.Window(10000)
        home.clearProperty(READY)
        home.clearProperty(ASK)

    # ------------------------------------------------------------ what it shows
    def filled(self, win):
        info = self.known.get(self.video_id) or {}
        title = info.get('title') or xbmc.getInfoLabel('Player.Title') or ''
        # a direction mark before each part: an Arabic channel turned "12M" into "M 12" (box 64)
        mark = _t('\u200f', '\u200e')
        sub = '   ·   '.join(mark + p for p in (info.get('channel'), info.get('views'), info.get('when')) if p)
        win.setProperty('osd.title', title)
        win.setProperty('osd.sub', sub)
        win.setProperty('osd.avatar', info.get('avatar') or '')
        win.setProperty('osd.nexthead', _t('التالي', 'Up next'))
        win.setProperty('osd.nexthint', _t('التالي', 'Up next'))
        self._buttons(win)
        self._row(win)
        self.draw(xbmc.Player(), force=True)
        try:
            win.setFocusId(400)
            win.getControl(400).selectItem(1)
        except RuntimeError:
            pass

    def _buttons(self, win):
        """Four groups, as the YouTube app lays them out (22 Dec 2026): Description and Subscribe at
        the left (the channel's picture before them), previous / play / next in the middle (Play
        larger), and two capsules at the right: the video's (like, dislike, comments, chapters) and
        the player's (subtitles, audio, settings)."""
        home = xbmcgui.Window(10000)
        mine = [('description', '', _t('الوصف', 'Description')),
                ('subscribe', '', _t('اشترك', 'Subscribe'))]
        playing = [('previous', 'skip-back', _t('السابق', 'Previous')),
                   ('play', 'pause-f', _t('إيقاف مؤقت', 'Pause')),
                   ('next', 'skip-forward', _t('الفيديو التالي', 'Next video'))]
        video = [('like', 'thumbs-up', _t('أعجبني', 'Like')),
                 ('dislike', 'thumbs-down', _t('لم يعجبني', 'Dislike')),
                 ('comments', 'quote', _t('التعليقات', 'Comments'))]
        if home.getProperty('dhs.yt.chlist'):
            video.append(('chapters', 'bookmark', _t('الفصول', 'Chapters')))
        settings = [('subtitles', 'captions', _t('الترجمة', 'Subtitles')),
                    ('audio', 'audio-lines', _t('الصوت', 'Audio')),
                    ('sources', 'list-video', _t('المصادر والجودة', 'Sources and quality')),
                    ('settings', 'settings-2', _t('الإعدادات', 'Settings')),
                    ('close', 'x', _t('إغلاق الفيديو', 'Close the video'))]
        self.buttons = {}
        groups = {}
        for list_id, rows in zip(LISTS, (mine, playing, video, settings)):
            items = []
            for index, (do, icon, label) in enumerate(rows):
                li = xbmcgui.ListItem(label, offscreen=True)
                if icon:
                    li.setArt({'icon': ICONS + icon + '.png'})
                li.setProperty('do', do)
                if do == 'play':
                    li.setProperty('big', '1')
                items.append(li)
                self.buttons[do] = (list_id, index)
            groups[list_id] = items
        has_avatar = bool(win.getProperty('osd.avatar'))
        slot = {401: PILL_W, 400: MID_W, 402: CAP_W, 403: CAP_W}
        width = dict((i, slot[i] * len(groups[i])) for i in LISTS)
        left = {401: BX + (88 if has_avatar else 0),
                400: (1920 - width[400]) // 2,
                403: BX + BW - 10 - width[403]}
        left[402] = left[403] - 10 - 16 - 10 - width[402]
        for list_id in LISTS:
            try:
                control = win.getControl(list_id)
                control.reset()
                control.addItems(groups[list_id])
                control.setWidth(width[list_id])
                control.setPosition(left[list_id], control.getY())
                if list_id in (402, 403):
                    # the capsule behind it, 10 px wider each side
                    cap = win.getControl(list_id + 30)
                    cap.setWidth(width[list_id] + 20)
                    cap.setPosition(left[list_id] - 10, ROW_TOP)
                if list_id != 401:
                    # the focused button's name, under it: placed under the first, the window slides it
                    # along with the focus (Container.Position)
                    win.getControl(list_id + 20).setPosition(left[list_id] + slot[list_id] // 2 - 200, ROW_TOP + 80)
            except RuntimeError:
                pass
        self._show_state(win)

    def _set_button(self, win, do, icon=None, label=None):
        where = self.buttons.get(do)
        if where is None:
            return
        try:
            item = win.getControl(where[0]).getListItem(where[1])
            if icon:
                item.setArt({'icon': ICONS + icon + '.png'})
            if label is not None:
                item.setLabel(label)
        except (RuntimeError, ValueError):
            pass

    def _show_state(self, win):
        """Like, Dislike and Subscribe as the account has them, the likes counted."""
        st = self.state.get(self.video_id) or {}
        liked = st.get('liked')
        likes = st.get('likes') or ''
        self._set_button(win, 'like', 'thumbs-up-f' if liked == 'LIKE' else 'thumbs-up',
                         (_t('أعجبك', 'You like it') if liked == 'LIKE' else _t('أعجبني', 'Like')) + ('   ·   %s' % likes if likes else ''))
        self._set_button(win, 'dislike', 'thumbs-down-f' if liked == 'DISLIKE' else 'thumbs-down',
                         _t('ما أعجبك', 'You dislike it') if liked == 'DISLIKE' else _t('لم يعجبني', 'Dislike'))
        channel = st.get('channel') or (self.known.get(self.video_id) or {}).get('channel') or ''
        subs = st.get('subs') or ''
        self._set_button(win, 'subscribe', None, _t('مشترك', 'Subscribed') if st.get('subscribed') else _t('اشترك', 'Subscribe'))
        if st.get('avatar') and not win.getProperty('osd.avatar'):
            win.setProperty('osd.avatar', st['avatar'])
            self._buttons_moved(win)
        if channel and not (self.known.get(self.video_id) or {}).get('channel'):
            mark = _t('\u200f', '\u200e')
            win.setProperty('osd.sub', mark + channel + ('   ·   ' + mark + subs if subs else ''))

    def _buttons_moved(self, win):
        """The channel's picture came after the buttons were placed: Description and Subscribe move
        right of it."""
        try:
            control = win.getControl(401)
            control.setPosition(BX + 88, control.getY())
        except RuntimeError:
            pass

    def _queue_ahead(self, most):
        out = []
        try:
            playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
            here = playlist.getposition()
            for pos in range(here + 1, min(playlist.size(), here + 1 + most)):
                entry = playlist[pos]
                vid = _id_of(entry.getPath())
                if vid:
                    out.append((pos, vid, entry.getLabel()))
        except (RuntimeError, IndexError):
            pass
        return out

    def _card(self, vid, item, pos=-1):
        li = xbmcgui.ListItem(item.get('title') or vid,
                              '   ·   '.join(p for p in (item.get('channel'), item.get('views'), item.get('when')) if p),
                              offscreen=True)
        li.setArt({'thumb': item.get('thumb') or 'https://i.ytimg.com/vi/%s/hqdefault.jpg' % vid})
        li.setProperty('length', item.get('length') or '')
        li.setProperty('vid', vid)
        li.setProperty('pos', str(pos))
        return li

    def _row(self, win):
        cards = [self._card(vid, dict(self.known.get(vid) or {}, title=(self.known.get(vid) or {}).get('title') or label), pos)
                 for pos, vid, label in self._queue_ahead(8)]
        try:
            win.getControl(500).reset()
            if cards:
                win.getControl(500).addItems(cards)
        except RuntimeError:
            return
        video_id = self.video_id
        if video_id in self.related:
            self._add_related(win, video_id)
            return

        def job():
            answer = None
            try:
                answer = Y._ask('next', {'videoId': video_id})
                found = [i for i in Y.items_of(answer)
                         if i.get('kind') == 'video' and i.get('id') != video_id and not i.get('live')][:16]
            except Exception as exc:
                xbmc.log('[DexHub] youtube player: suggestions: %s' % exc.__class__.__name__, xbmc.LOGINFO)
                found = []
            self.related[video_id] = found
            if self.win is win and self.video_id == video_id:
                self._add_related(win, video_id)
            if video_id not in self.state:
                self.state[video_id] = Y.video_state(video_id, answer)
                if self.win is win and self.video_id == video_id:
                    self._show_state(win)
        thread = threading.Thread(target=job, name='DexHub-yt-next')
        thread.daemon = True
        thread.start()

    def _add_related(self, win, video_id):
        queued = {vid for _p, vid, _l in self._queue_ahead(8)}
        cards = [self._card(i['id'], i) for i in self.related.get(video_id) or [] if i['id'] not in queued]
        if cards:
            try:
                win.getControl(500).addItems(cards)
            except RuntimeError:
                pass

    def draw(self, player, force=False):
        win = self.win
        if win is None:
            return
        try:
            total = player.getTotalTime()
            now = player.getTime() if self.pending is None else self.pending
        except RuntimeError:
            return
        if not total:
            return
        share = min(1.0, max(0.0, now / total))
        x = BX + int(BW * share)
        try:
            win.getControl(303).setWidth(max(1, x - BX))
            win.getControl(310).setPosition(x - 9, BAR_TOP - 6)
            win.getControl(311).setPosition(x - 15, BAR_TOP - 12)
        except RuntimeError:
            return
        win.setProperty('osd.time', _clock(now))
        win.setProperty('osd.total', _clock(total))
        if self.pending is not None:
            gap = int(self.pending - self.seek_from)
            win.setProperty('osd.seek', '%s%d %s   ' % ('+' if gap >= 0 else '−', abs(gap), _t('ث', 's')))
        else:
            win.setProperty('osd.seek', '')
        paused = bool(xbmc.getCondVisibility('Player.Paused'))
        if paused != self.paused and 'play' in self.buttons:
            self.paused = paused
            self._set_button(win, 'play', 'play-f' if paused else 'pause-f',
                             _t('تشغيل', 'Play') if paused else _t('إيقاف مؤقت', 'Pause'))

    def tick(self, player):
        if self.win is None:
            return
        now = time.time()
        if self.pending is not None and now - self.last_press > 0.6:
            self._jump(player)
        if now - self.drawn > 0.25:
            self.drawn = now
            if _id_of(xbmc.getInfoLabel('Player.FilenameAndPath')) not in ('', self.video_id):
                self.close()                 # the next video: shown afresh when asked again
                return
            self.draw(player)
        row = bool(self.win.getProperty('osd.row'))
        if not xbmc.getCondVisibility('Player.Paused') and now - self.idle > (HIDE_ROW_AFTER if row else HIDE_AFTER):
            self.close()

    # ------------------------------------------------------------ moving along the video
    def _move(self, player, sign, step=None):
        now = time.time()
        self.streak = self.streak + 1 if now - self.last_press < 0.9 else 0
        if step is None:
            step = STEPS[min(self.streak, len(STEPS) - 1)]
        try:
            here, total = player.getTime(), player.getTotalTime()
        except RuntimeError:
            return
        if self.pending is None:
            self.seek_from = here
        base = here if self.pending is None else self.pending
        self.pending = min(max(0.0, base + sign * step), max(0.0, total - 2))
        self.last_press = now
        self.draw(player)

    def _jump(self, player):
        target, self.pending = self.pending, None
        if target is None:
            return
        try:
            player.seekTime(float(target))
        except RuntimeError:
            pass
        if self.win is not None:
            self.win.setProperty('osd.seek', '')

    # ------------------------------------------------------------ keys
    def action(self, win, action):
        aid = action.getId()
        self.idle = time.time()
        player = xbmc.Player()
        focus = win.getFocusId()
        if aid in BACKS and long_back.held(action):
            self.close()
            long_back.leave()            # v5.10.675: Back held: _watch stops the video, YouTube is left
            return
        if aid in BACKS:
            if win.getProperty('osd.row'):
                win.setFocusId(400)
            else:
                self.close()
        elif focus == 300 and aid in (A_LEFT, A_RIGHT):
            self._move(player, 1 if aid == A_RIGHT else -1)
        elif aid in (20, 77):                         # step / fast forward keys
            self._move(player, 1)
        elif aid in (21, 78):
            self._move(player, -1)
        elif aid == 12:                               # pause
            player.pause()
        elif aid == 79 and xbmc.getCondVisibility('Player.Paused'):
            player.pause()
        elif aid == 13:                               # stop
            self.close()
            quiet_stop.stop(player, wait=0)

    def focus(self, win, control_id):
        self.idle = time.time()
        if control_id == 500:
            win.setProperty('osd.row', '1')
        elif control_id in (300, 331) or control_id in LISTS:
            win.clearProperty('osd.row')

    def click(self, win, control_id):
        self.idle = time.time()
        player = xbmc.Player()
        if control_id == 300:
            player.pause()
            return
        if control_id == 500:
            self._play_card(win)
            return
        if control_id == 331:
            self._open_channel()
            return
        if control_id not in LISTS:
            return
        try:
            do = win.getControl(control_id).getSelectedItem().getProperty('do')
        except (RuntimeError, AttributeError):
            return
        try:
            self._do(win, player, do)
        except Exception:
            xbmc.log('[DexHub] youtube player %s:\n%s' % (do, traceback.format_exc()), xbmc.LOGWARNING)

    def _do(self, win, player, do):
        from .. import youtube_extras as X
        if do == 'back':
            self._move(player, -1, 10)
            self._jump(player)
        elif do == 'forward':
            self._move(player, 1, 10)
            self._jump(player)
        elif do == 'play':
            player.pause()
        elif do == 'chapters':
            X.chapters_menu()
        elif do == 'comments':
            self.close()
            X.CommentsPanel(self.video_id).show()
        elif do == 'speed':
            self._speed(win)
        elif do in ('like', 'dislike'):
            self._rate(win, do)
        elif do == 'subscribe':
            self._subscribe(win)
        # v5.10.675: YouTube's own short lists, not the films' player panels (the user: "the old page")
        elif do == 'details':
            # Dex Hub's player information (its CB1 tab on a CB1 build), not a list of labels
            self.close()
            xbmc.executebuiltin('RunPlugin(plugin://plugin.video.dexhub/?action=skin_osd_playerinfo)')
        elif do == 'audio':
            names = player.getAvailableAudioStreams() or []
            if len(names) > 1:
                pick = xbmcgui.Dialog().select(_t('الصوت', 'Audio'), names)
                if pick >= 0:
                    player.setAudioStream(pick)
            else:
                xbmcgui.Dialog().notification('YouTube', _t('للفيديو صوت واحد', 'The video has one audio track'),
                                              xbmcgui.NOTIFICATION_INFO, 2500)
        elif do == 'quality':
            rows = Y.qualities()
            if not rows:
                return
            labels = ['%s%s' % (label, ('   [COLOR 80FFFFFF]%s[/COLOR]' % detail) if detail else '') for _i, label, detail, _c in rows]
            current = next((n for n, r in enumerate(rows) if r[3]), -1)
            pick = xbmcgui.Dialog().select(_t('الجودة', 'Quality'), labels, preselect=current)
            if pick >= 0:
                Y.set_quality_now(rows[pick][0])
        elif do == 'subtitles':
            names = player.getAvailableSubtitleStreams() or []
            on = bool(xbmc.getCondVisibility('VideoPlayer.SubtitlesEnabled'))
            labels = [_t('بدون ترجمة', 'Off')] + [n or _t('ترجمة %d', 'Subtitle %d') % (i + 1) for i, n in enumerate(names)]
            current = 0
            if on:
                try:
                    current = 1 + int(xbmc.getInfoLabel('VideoPlayer.SubtitlesStreamIndex') or -1)
                except ValueError:
                    current = 0
            pick = xbmcgui.Dialog().select(_t('الترجمة', 'Subtitles'), labels, preselect=max(0, current))
            if pick == 0:
                player.showSubtitles(False)
            elif pick > 0:
                player.setSubtitleStream(pick - 1)
                player.showSubtitles(True)
        elif do == 'next':
            ahead = self._queue_ahead(1)
            if ahead:
                self.close()
                player.playselected(ahead[0][0])
            else:
                # nothing queued: YouTube's first suggestion, as its app does
                try:
                    if win.getControl(500).size():
                        win.getControl(500).selectItem(0)
                        self._play_card(win)
                except RuntimeError:
                    pass
        elif do == 'previous':
            self._previous(player)
        elif do == 'sources':
            self._do(win, player, 'quality')
        elif do == 'close':
            self.close()
            quiet_stop.stop(player, wait=0)
        elif do == 'description':
            self._description()
        elif do == 'settings':
            self._settings(win, player)

    def _open_channel(self):
        """The channel's picture: its page on the YouTube page, the video playing on in the mini
        player (youtube_page reads dhs.yt.goto once the player is left)."""
        st = self.state.get(self.video_id) or {}
        info = self.known.get(self.video_id) or {}
        cid = st.get('cid') or info.get('cid')
        if not cid:
            return
        xbmcgui.Window(10000).setProperty('dhs.yt.goto', json.dumps(
            {'channel': [cid, st.get('channel') or info.get('channel') or '', st.get('avatar') or info.get('avatar') or '']}))
        self.close()
        xbmc.executebuiltin('Action(FullScreen)')

    def _previous(self, player):
        """Back to the start; at the start already, the video before it in the queue."""
        try:
            here = player.getTime()
        except RuntimeError:
            return
        try:
            at = xbmc.PlayList(xbmc.PLAYLIST_VIDEO).getposition()
        except RuntimeError:
            at = -1
        if here < 5 and at > 0:
            self.close()
            player.playselected(at - 1)
        else:
            player.seekTime(0.0)

    def _description(self):
        """The video's description in the reading panel (youtube_extras.InfoPanel): the title, the
        channel with its picture and subscribers, views / date / likes, and the text to scroll."""
        from ..youtube_extras import InfoPanel
        st = self.state.get(self.video_id) or {}
        info = self.known.get(self.video_id) or {}
        chips = [st.get('views') or info.get('views'), st.get('date') or info.get('when'),
                 (_t('%s إعجاب', '%s likes') % st['likes']) if st.get('likes') else '']
        text = st.get('description') or _t('ما فيه وصف لهذا الفيديو.', 'This video has no description.')
        self.close()
        InfoPanel({'kind': _t('الوصف', 'Description'),
                   'title': info.get('title') or xbmc.getInfoLabel('Player.Title') or '',
                   'avatar': st.get('avatar') or info.get('avatar') or '',
                   'who': st.get('channel') or info.get('channel') or '',
                   'whosub': st.get('subs') or '', 'chips': chips, 'text': text}).show()

    def _settings(self, win, player):
        """The player's settings as YouTube's gear has them: quality, speed, stream details."""
        tempo = self._tempo()
        rows = [('quality', _t('الجودة', 'Quality')),
                ('speed', _t('السرعة', 'Speed') + ('' if abs(tempo - 1.0) < 0.01 else '   [COLOR 99FFFFFF]%gx[/COLOR]' % tempo)),
                ('details', _t('تفاصيل البث', 'Stream details'))]
        pick = xbmcgui.Dialog().select(_t('الإعدادات', 'Settings'), [label for _d, label in rows])
        if pick >= 0:
            self._do(win, player, rows[pick][0])

    SPEEDS = (0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.5)

    @staticmethod
    def _tempo():
        try:
            value = Y._rpc('Player.GetProperties', {'playerid': 1, 'properties': ['tempo']}).get('tempo')
            return float(value) if value else 1.0
        except Exception:
            return 1.0

    def _speed_label(self):
        tempo = self._tempo()
        return _t('السرعة', 'Speed') + ('' if abs(tempo - 1.0) < 0.01 else '   ·   %gx' % tempo)

    def _speed(self, win):
        """The video's speed (Kodi's tempo: 0.8 to 1.5, the sound kept at its pitch)."""
        tempo = self._tempo()
        labels = [(_t('عادية', 'Normal') if v == 1.0 else '%gx' % v) for v in self.SPEEDS]
        current = min(range(len(self.SPEEDS)), key=lambda n: abs(self.SPEEDS[n] - tempo))
        pick = xbmcgui.Dialog().select(_t('السرعة', 'Speed'), labels, preselect=current)
        if pick < 0:
            return
        answer = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Player.SetTempo',
                                                            'params': {'playerid': 1, 'tempo': self.SPEEDS[pick]}})))
        if 'error' in answer:
            xbmcgui.Dialog().notification('YouTube', _t('هذا الجهاز ما يغيّر السرعة', 'This device cannot change the speed'),
                                          xbmcgui.NOTIFICATION_WARNING, 3000)
        self._set_button(win, 'speed', None, self._speed_label())

    def _panel(self, window):
        """Dex Hub's own player panels (its skin's): Sources (the qualities), Audio, Subtitles,
        Details. This player comes back when the panel closes."""
        if xbmc.getSkinDir() != 'skin.dexhub':
            return False
        self.close()
        stamp = '%d' % (time.time() * 1000)
        xbmc.executebuiltin('SetProperty(UID,%s,%d)' % (stamp, window))
        xbmc.executebuiltin('ActivateWindow(%d)' % window)
        self.after = (window, time.time())
        return True

    def _linked_or_ask(self):
        if Y.linked():
            return True
        if xbmcgui.Dialog().yesno('YouTube', _t('الإعجاب والاشتراك يحتاجان ربط حسابك في YouTube. تربطه الحين؟',
                                                'Liking and subscribing need your YouTube account linked. Link it now?')):
            try:
                import xbmcaddon
                from . import ui_size
                from .youtube_page import LinkWindow
                root = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
                window = LinkWindow(ui_size.xml('dexhub_youtube_link.xml'), root, 'Default', '1080i')
                window.doModal()
                done = window.result == 'linked'
                del window
                if done:
                    self.state.pop(self.video_id, None)
                return done
            except Exception:
                xbmc.log('[DexHub] youtube player link:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
        return False

    def _rate(self, win, do):
        if not self._linked_or_ask():
            return
        st = self.state.setdefault(self.video_id, {})
        want = 'LIKE' if do == 'like' else 'DISLIKE'
        how = 'removelike' if st.get('liked') == want else do
        if Y.rate(self.video_id, how):
            st['liked'] = '' if how == 'removelike' else want
            self._show_state(win)
        else:
            xbmcgui.Dialog().notification('YouTube', _t('ما وصل لـ YouTube، جرّب بعد شوي', 'YouTube did not take it; try again'),
                                          xbmcgui.NOTIFICATION_WARNING, 3000)

    def _subscribe(self, win):
        if not self._linked_or_ask():
            return
        st = self.state.setdefault(self.video_id, {})
        cid = st.get('cid') or (self.known.get(self.video_id) or {}).get('cid')
        if not cid:
            return
        on = not st.get('subscribed')
        if not on and not xbmcgui.Dialog().yesno('YouTube', _t('تلغي اشتراكك في %s؟', 'Unsubscribe from %s?')
                                                 % (st.get('channel') or _t('القناة', 'the channel'))):
            return
        if Y.subscribe(cid, on):
            st['subscribed'] = on
            with Y._lock:
                Y._mem.clear()                  # the subscriptions' shelves asked again
            self._show_state(win)
            xbmcgui.Dialog().notification('YouTube', _t('اشتركت', 'Subscribed') if on else _t('ألغيت الاشتراك', 'Unsubscribed'),
                                          xbmcgui.NOTIFICATION_INFO, 2000)
        else:
            xbmcgui.Dialog().notification('YouTube', _t('ما وصل لـ YouTube، جرّب بعد شوي', 'YouTube did not take it; try again'),
                                          xbmcgui.NOTIFICATION_WARNING, 3000)

    def _play_card(self, win):
        try:
            item = win.getControl(500).getSelectedItem()
            vid, pos = item.getProperty('vid'), int(item.getProperty('pos') or -1)
            title = item.getLabel()
        except (RuntimeError, AttributeError, ValueError):
            return
        if not vid:
            return
        self.close()
        player = xbmc.Player()
        if pos >= 0:
            player.playselected(pos)
            return
        # one of YouTube's suggestions: put next in the queue and played now, the rest kept
        playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        url = Y.dexhub_url(vid, title)
        li = xbmcgui.ListItem(title, offscreen=True)
        li.setProperty('IsPlayable', 'true')
        li.setPath(url)
        found = next((i for i in self.related.get(self.video_id) or [] if i.get('id') == vid), None)
        self.known.setdefault(vid, found or {'title': title})
        try:
            at = playlist.getposition() + 1
            playlist.add(url, li, at)
            player.playselected(at)
        except RuntimeError:
            player.play(url, li)
