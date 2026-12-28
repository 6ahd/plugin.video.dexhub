# -*- coding: utf-8 -*-
"""v5.10.683: a live channel in the player, after Dex Hub TV's (LiveZap.kt, LiveChannelList.kt, LiveWindowRecovery.kt).

While a channel of the user's own sources plays full screen:
- Up / Down (and the remote's channel keys): the next and the previous channel of the group it was picked from.
  Quick presses only move the bar; the channel itself starts once they stop (SETTLE).
- Left or Right: the group's channels over the picture, which plays on, on that side of the screen; the same way again
  (or the key held): the source's groups, its films and series at their head. The other way, or Back, goes back a step.
  Resting on a group shows its channels, OK plays one.
- the bar: the channel, its number and logo, the programme on now with its progress, what comes next, and the
  channels above and below.
A channel that does not start is asked for once more (an Xtream address in its other form), then the viewer is told.
One that ends or stands still by itself starts again, three times at most; two good minutes give the three back.

The keys come through a keymap of their own (keymap.live), held only while such a channel plays: it writes
Window(Home).Property(dhl.key). One thread (loop) owns the window and the player's callbacks: Kodi delivers both
only to the thread that made them. Channels of Kodi's own PVR stay with Kodi's keys.
"""
import re
import threading
import time

import xbmc
import xbmcgui

from .. import lazy_tb as traceback
from .live_osd import _t, _clock, _left

KEY = 'dhl.key'
SETTLE = 0.35
SHOW = 6.0
START_WAIT = 15.0
STILL = 15.0
RETRIES = 3
HEALTHY = 120.0
DELAYS = (0.3, 2.0, 5.0)
LIST, GROUPS = 500, 501
STEPS = 20                   # the widths of a row's progress (lp_p1.png to lp_p20.png)
REST = 0.4                   # the cursor rests on a channel: its programmes are asked for
BAR_W = 640                  # tools/live_player_xml.py draws the progress with the same
A_LEFT, A_RIGHT, A_UP, A_DOWN, A_SELECT = 1, 2, 3, 4, 7
A_NEXT, A_PREV = (5, 184), (6, 185)      # page up / down, channel up / down
A_STOP = 13
# over the player Dex Hub's own map gives Back as FullScreen (18)
BACKS = (9, 10, 18, 92, 216, 247, 257, 275, 61467, 61448)


def _log(text, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] live player: %s' % text, level)


def other_form(url):
    """An Xtream address in its other form ('…/live/u/p/7.ts' and '….m3u8'), else ''."""
    plain, bar, headers = str(url or '').partition('|')
    found = re.match(r'^(https?://[^/]+/(?:live/)?[^/]+/[^/]+/\d+)\.(ts|m3u8)$', plain)
    if not found:
        return ''
    return '%s.%s%s%s' % (found.group(1), 'm3u8' if found.group(2) == 'ts' else 'ts', bar, headers)


def initials(title):
    """Two letters for a channel without a logo; Arabic names mostly begin with the article."""
    title = str(title or '').strip()
    return (title[2:] if title.startswith('ال') and len(title) > 3 else title)[:2]


class Recovery(object):
    """How often a channel that fell away may start again: RETRIES, given back after HEALTHY seconds of picture."""

    def __init__(self):
        self.used, self.good_since = 0, 0.0

    def playing(self, now):
        if not self.good_since:
            self.good_since = now
        elif now - self.good_since >= HEALTHY:
            self.used = 0

    def again(self):
        """Seconds to wait before the next start, or None when the allowance is used up."""
        self.good_since = 0.0
        if self.used >= RETRIES:
            return None
        self.used += 1
        return DELAYS[self.used - 1]


class _Callbacks(xbmc.Player):
    def __init__(self):
        xbmc.Player.__init__(self)
        self.reset()

    def reset(self):
        self.started = self.stopped = self.ended = self.error = False

    def onAVStarted(self):
        self.started = True

    def onPlayBackStopped(self):
        self.stopped = True

    def onPlayBackEnded(self):
        self.ended = True

    def onPlayBackError(self):
        self.error = True


class _Window(xbmcgui.WindowXMLDialog):
    owner = None

    def onInit(self):
        if self.owner is not None:
            self.owner.filled(self)

    def onAction(self, action):
        if self.owner is not None:
            self.owner.action(action.getId())

    def onClick(self, control_id):
        if self.owner is not None:
            self.owner.click(control_id)


class LivePlayer(object):
    def __init__(self, app):
        self.app = app
        self.home = xbmcgui.Window(10000)
        self._lock = threading.RLock()
        self._thread = None
        self._reset()

    def _reset(self):
        self.on = False
        self.tile = {}
        self.window = None
        self.channels = []
        self.more = None
        self.group = ''              # the group's title
        self.index = 0
        self.url = ''
        self.phase = ''              # 'opening' | 'on' | 'failed' | 'away' (fell away, starts again soon)
        self.since = 0.0             # when the phase began
        self.attempt = 0
        self.token = 0
        self.due = None              # (when, what): 'zap' or 'again'
        self.away_since = 0.0
        self.clock = (0.0, 0.0)      # the player's time, and when it last moved
        self.recovery = Recovery()
        self.then = None             # (what Kodi does once the bar has gone, when it was asked)
        self.win = None
        self.mode = ''               # 'bar' | 'list' | 'groups'
        self.idle = 0.0
        self.note = ''
        self.shown_group = None
        self.shown = []
        self.group_due = None
        self.side = 'left'           # the lists stand on the side of the key that opened them
        self.guide_due = None
        self.guides_asked, self.renew = set(), set()     # channels whose programmes are on their way / have just come
        self.rows = []               # (channel, its row) as the list shows them
        self._more_busy = False
        self._refresh = 0.0

    # ------------------------------------------------------------ a channel begins
    def began(self, window, tile, url):
        """A channel already plays (its preview went full screen, or the Sport page started it)."""
        with self._lock:
            self._take(window, tile)
            self.asked = False
            self.url, self.phase, self.since = str(url or '').split('|', 1)[0], 'opening', time.monotonic()
            self.app.live_watching = {'url': self.url, 'tile': tile}
        self._run()

    def watch(self, window, tile):
        """Play *tile* full screen and stay with it."""
        with self._lock:
            self._take(window, tile)
            self._start()
        self._run()

    def _take(self, window, tile):
        channels = [t for t in (getattr(window, 'channels', None) or []) if t.get('kind') == 'channel' and not t.get('channelid')]
        path = tile.get('path')
        keep = self.on and any(t.get('path') == path for t in self.channels)
        if not keep:
            self.channels = channels if any(t.get('path') == path for t in channels) else [tile]
            self.more = dict(getattr(window, 'more', None) or {}) if len(self.channels) > 1 else None
            self.group = ((getattr(window, 'cat', None) or {}).get('title') or '') if len(self.channels) > 1 else ''
        self.window, self.tile = window, tile
        self.index = next((i for i, t in enumerate(self.channels) if t.get('path') == path), 0)
        self.recovery, self.note, self.attempt, self.due = Recovery(), '', 0, None
        self.on = True

    def _run(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, name='DexHub-live-player', daemon=True)
            self._thread.start()

    # ------------------------------------------------------------ playing
    def _start(self, form=''):
        """Resolve and play self.tile on a thread of its own; the loop follows it."""
        self.token += 1
        self.phase, self.since, self.away_since = 'opening', time.monotonic(), 0.0
        self.clock = (0.0, 0.0)
        self.expected = self.sent = False
        token, tile, window = self.token, self.tile, self.window

        def job():
            from . import live_sources
            stream = None
            try:
                stream = live_sources.resolve(tile, self.app)
            except Exception as exc:
                _log('no address: %s' % live_sources.failure(exc), xbmc.LOGWARNING)
            if token != self.token or not self.on:
                return
            if not stream or not stream.get('url'):
                self._failed(token, final=True)
                return
            if form == 'other' and other_form(stream['url']):
                stream = dict(stream, url=other_form(stream['url']))
                stream['mime'] = 'application/vnd.apple.mpegurl' if '.m3u8' in stream['url'].split('|', 1)[0] else 'video/mp2t'
            try:
                self._play(tile, stream, token)
            except Exception:
                _log('not started:\n%s' % live_sources.clean_trace(traceback.format_exc()), xbmc.LOGWARNING)
                self._failed(token)
                return
            if window is not None and hasattr(window, 'channel_watched') and token == self.token:
                window.channel_watched(tile)
            if window is not None and hasattr(window, 'follow_channel') and token == self.token:
                window.follow_channel(tile)
        threading.Thread(target=job, name='DexHub-live-start', daemon=True).start()

    def _play(self, tile, stream, token):
        # v5.10.675: a channel whose outside commentator is kept on plays through the server
        from .. import commentary
        direct = stream['url'].split('|', 1)[0]
        stream, commented = commentary.prepare(tile, stream)
        item = xbmcgui.ListItem(label=tile.get('title') or '', path=stream['url'])
        try:
            if stream.get('mime'):
                item.setMimeType(stream['mime'])
                item.setContentLookup(False)
            for name, value in (stream.get('props') or {}).items():
                item.setProperty(name, value)
            if tile.get('logo'):
                item.setArt({'icon': tile['logo'], 'thumb': tile['logo']})
            item.getVideoInfoTag().setTitle(tile.get('title') or '')
        except Exception:
            pass
        from .player_handoff import play_video
        with self._lock:
            if token != self.token or not self.on:
                return
            self.url, self.since = direct, time.monotonic()
            self.asked = self.expected = True            # the callbacks so far were the last channel's
            self.app.live_watching = {'url': direct, 'tile': tile}
        play_video(stream['url'], item)
        self.sent = token == self.token
        if commented:
            commentary.pick_track()

    def _failed(self, token, final=False):
        with self._lock:
            if token != self.token or not self.on:
                return
            if self.attempt == 0 and not final:
                self.attempt = 1
                _log('no picture: asked for once more')
                self._forget()
                self._start('other')
                return
            self.phase, self.since = 'failed', time.monotonic()
            self.note = _t('القناة ما ترد الحين', 'This channel does not answer now')
        _log('the channel does not answer', xbmc.LOGWARNING)

    def _failure_box(self):
        """Kodi's own "Playback failed" box stands over the picture and takes the keys: closed as it comes, the bar
        says it instead. True once for each box."""
        there = xbmc.getCondVisibility('Window.IsActive(okdialog)')
        new, self.box = there and not self.box, there
        if there:
            xbmc.executebuiltin('Dialog.Close(okdialog,true)')
        if self.win is not None and self.phase != 'on' and xbmc.getCondVisibility('Window.IsActive(busydialog)'):
            # its spinner (shown while a channel opens) takes Up and Down from the bar; closing it stops nothing
            xbmc.executebuiltin('Dialog.Close(busydialog,true)')
        return new

    def _forget(self):
        """The address kept for the channel: the next start asks its source again."""
        try:
            from . import live_stremio
            live_stremio._streams.pop(self.tile.get('path') or '', None)
        except Exception:
            pass

    def _fell(self, why):
        """It ended or stood still by itself."""
        if not self.front:
            self.on = False                 # it played behind a page: no window opens over what the viewer does
            return
        wait = self.recovery.again()
        if wait is None:
            self.phase, self.since = 'failed', time.monotonic()
            self.note = _t('انقطع البث وما رجع', 'The channel dropped and did not come back')
            _log('dropped (%s): the starts are used up' % why, xbmc.LOGWARNING)
        else:
            self.phase, self.since = 'away', time.monotonic()
            self.note = _t('انقطع البث، نرجّعه الحين…', 'The channel dropped, starting it again…')
            self.due = (time.monotonic() + wait, 'again')
            _log('dropped (%s): starts again (%d of %d)' % (why, self.recovery.used, RETRIES))
        self._show('bar')

    # ------------------------------------------------------------ the loop
    def _playing(self):
        try:
            player = xbmc.Player()
            if not player.isPlayingVideo():
                return ''
            from ..commentary import as_channel
            return as_channel((player.getPlayingFile() or '').split('|', 1)[0])
        except Exception:
            return ''

    def _loop(self):
        from . import keymap
        calls = _Callbacks()
        self.home.clearProperty(KEY)
        held, checked = False, 0.0
        monitor = xbmc.Monitor()
        try:
            while self.on and not self.app.stop_event.is_set() and not monitor.abortRequested():
                want = len(self.channels) > 1 or bool(getattr(self.window, 'cats', None))
                if want and not held:
                    held = True
                    keymap.live(True)
                asked = self.home.getProperty(KEY)
                if asked:
                    self.home.clearProperty(KEY)
                    self.key(asked)
                now = time.monotonic()
                if self.expected:
                    self.expected = False
                    calls.reset()
                if now - checked >= 0.25:
                    checked = now
                    with self._lock:
                        self._check(calls, now)
                self._timers(now)
                xbmc.sleep(40)
        except Exception:
            _log('stopped:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
        finally:
            self._close()
            _log('ended')
            self.home.clearProperty(KEY)
            if held:
                keymap.live(False)
            with self._lock:
                self.token += 1
                self._reset()

    def _check(self, calls, now):
        box = self._failure_box()
        if self.due and self.due[1] == 'zap':
            return
        playing = self._playing()
        ours = bool(playing) and playing == self.url
        if self.phase == 'opening':
            # Kodi names the new file while the last picture still runs: its own word that the new one began counts
            if ours and (calls.started or not self.asked) and self._moving(now):
                _log('%s: on after %.1f s' % ('again' if self.recovery.used else 'channel', now - self.since))
                self.phase, self.since, self.away_since, self.note = 'on', now, 0.0, ''
                calls.reset()
                self._front()
            elif self._refused(now, calls, box) or now - self.since > START_WAIT:
                calls.reset()
                self._failed(self.token)
                if self.phase == 'failed':
                    self._show('bar')
        elif self.phase == 'on':
            if ours:
                self.away_since = 0.0
                self.front = xbmc.getCondVisibility('Window.IsVisible(fullscreenvideo)')
                if self._moving(now) or xbmc.getCondVisibility('Player.Paused'):
                    self.recovery.playing(now)
                elif now - self.clock[1] > STILL:
                    self._fell('stood still')
            elif playing:
                self.on = False             # something else plays now
            elif self._opening() and not (calls.ended or calls.error):
                self.away_since = 0.0       # it opens again by itself (an outside commentator switched on)
            else:
                self.away_since = self.away_since or now
                gone = now - self.away_since
                if (calls.ended or calls.error) and gone > 0.5:
                    calls.reset()
                    self._fell('ended')
                elif gone > 2.5:
                    self.on = False         # the viewer stopped it
        elif playing and not ours:
            self.on = False
        elif self.phase == 'failed' and now - self.since > 12.0 and self.win is None:
            self.on = False

    @staticmethod
    def _opening():
        """True from the moment Kodi begins to open something."""
        try:
            return bool(xbmc.Player().isPlaying())
        except Exception:
            return False

    def _refused(self, now, calls, box):
        """The address did not open: Kodi says so in a box of its own, or nothing plays three seconds after it was asked."""
        if self._opening() or not self.sent:
            self.away_since = 0.0
            return bool(box and self.sent)
        if calls.error or box:
            return True
        self.away_since = self.away_since or now
        return now - self.away_since > 3.0

    def _moving(self, now):
        try:
            at = xbmc.Player().getTime()
        except Exception:
            return False
        if not self.clock[1]:
            self.clock = (at, now)          # the first reading says nothing yet
            return False
        if abs(at - self.clock[0]) > 0.05:
            self.clock = (at, now)
            return True
        return False

    def _front(self):
        """Full screen again: a channel that failed or fell away had left it."""
        if not xbmc.getCondVisibility('Window.IsActive(fullscreenvideo)') and not xbmc.getCondVisibility('Window.IsVisible(fullscreenvideo)'):
            self._close()                   # Kodi opens no window under a dialog
            xbmc.executebuiltin('ActivateWindow(fullscreenvideo)')
            xbmc.sleep(200)
        if self.mode in ('', 'bar'):
            self._show('bar')

    def _timers(self, now):
        if self.then and now - self.then[1] > 0.1 and (now - self.then[1] > 1.5
                                                       or not xbmc.getCondVisibility('System.HasActiveModalDialog')):
            # once the bar is gone: Kodi drops an action sent while it still fades
            builtin, self.then = self.then[0], None
            if self.win is None:
                xbmc.executebuiltin(builtin)
        due = self.due
        if due and now >= due[0]:
            with self._lock:
                self.due = None
                if due[1] == 'again':
                    self._forget()
                self._start()
        if self.group_due and now >= self.group_due[0]:
            group, self.group_due = self.group_due[1] - len(self._sections()), None
            if group >= 0:
                self._open_group(group)
        if self.win is None:
            return
        if self.dirty and self.mode in ('list', 'groups'):
            self._fill_list()
        if self.guide_due and now >= self.guide_due and self.mode in ('list', 'groups'):
            self.guide_due = None
            self._want_guides()
        if self.mode == 'bar' and now - self.idle > SHOW and self.phase == 'on' and not self.due:
            self._close()
        elif self.mode == 'bar' and self.phase == 'failed' and now - self.idle > 12.0:
            self._close()
        elif now - self._refresh > 5.0:
            self._draw()
        if self.renew and self.mode in ('list', 'groups'):
            fresh, self.renew = self.renew, set()
            for tile, li in self.rows:
                if tile.get('path') in fresh:
                    self._programme(li, tile)

    # ------------------------------------------------------------ keys
    def key(self, name):
        """A key in the full screen player (through the keymap)."""
        if name in ('up', 'down'):
            self.zap(1 if name == 'up' else -1)
        elif name in ('left', 'right'):
            self.side = name
            self._show('list')

    def action(self, aid):
        """A key while the bar or the list shows."""
        self.idle = time.monotonic()
        if aid == A_STOP and self.mode != 'bar':
            from . import keymap
            if not keymap._background():
                aid = 92                    # with "Back stops the video" the map gives Back as Stop: it closes the list first
        if aid == A_STOP:
            self.on = False
            xbmc.executebuiltin('PlayerControl(Stop)')
        elif self.mode == 'bar':
            if aid == A_UP or aid in A_NEXT:
                self.zap(1)
            elif aid == A_DOWN or aid in A_PREV:
                self.zap(-1)
            elif aid in (A_LEFT, A_RIGHT):
                self.side = 'left' if aid == A_LEFT else 'right'
                self._show('list')
            elif aid == A_SELECT:
                if self.due and self.due[1] == 'zap':
                    self.due = (0.0, 'zap')
                else:
                    self._close()
                    self.then = ('Action(OSD,fullscreenvideo)', time.monotonic())
            elif aid in BACKS:
                self._close()
                if self.phase != 'on' or self.due:
                    self.token += 1             # not wanted any more
                    self.on = False
                    xbmc.executebuiltin('PlayerControl(Stop)')
                    return
                from . import keymap
                self.then = ('PlayerControl(Stop)' if not keymap._background() else 'Action(FullScreen)', time.monotonic())
        else:
            onward, back = (A_LEFT, A_RIGHT) if self.side == 'left' else (A_RIGHT, A_LEFT)
            moved = aid in (A_UP, A_DOWN) + A_NEXT + A_PREV
            if self.mode == 'list':
                if aid == onward and self._groups():
                    self._mode('groups')
                elif aid in BACKS or aid == back:
                    self._close()
                elif moved:
                    self._near_end()
                    self.guide_due = time.monotonic() + REST
            elif aid == back or aid in BACKS:
                self._mode('list')
            elif moved:
                self.group_due = (time.monotonic() + 0.3, self._selected(GROUPS))

    def click(self, control_id):
        if control_id == GROUPS:
            group = self._selected(GROUPS) - len(self._sections())
            if group < 0:
                self._to_section(self._sections()[self._selected(GROUPS)][0])
                return
            if self.group_due or group != self._group_index():
                self.group_due = None
                self._open_group(group)
            self._mode('list')
            return
        if control_id != LIST:
            return
        index = self._selected(LIST)
        if not 0 <= index < len(self.shown):
            return
        tile = self.shown[index]
        with self._lock:
            if self.shown is not self.channels:
                self.channels, self.more = self.shown, self.shown_more
                self.group = (self._cats()[self.shown_group].get('title') or '') if self.shown_group is not None else self.group
            same = tile.get('path') == self.tile.get('path')
            self.index = index
            if not same or self.phase == 'failed':
                self._aim(tile, 0.0)
        self._show('bar')

    def zap(self, step):
        with self._lock:
            count = len(self.channels)
            if count < 2:
                return
            self.index = (self.index + step) % count
            self._aim(self.channels[self.index], SETTLE)
        if self.more and self.index >= count - 8:
            self._load_more()
        self._show('bar')

    def _aim(self, tile, wait):
        self.token += 1                     # a start under way is no longer wanted
        self.tile, self.note, self.attempt, self.recovery = tile, '', 0, Recovery()
        self.due = (time.monotonic() + wait, 'zap')

    # ------------------------------------------------------------ groups and channels
    def _cats(self):
        return [c for c in (getattr(self.window, 'cats', None) or []) if c.get('key') != 'search']

    def _sections(self):
        """The source's films and series, as the groups list names them: [(section, words, icon)]."""
        try:
            from . import vod
            support = vod.available(getattr(self.window, 'source', None) or {})
        except Exception:
            support = []
        words = {'movie': (_t('الأفلام', 'Movies'), 'nav_movie.png'), 'series': (_t('المسلسلات', 'Series'), 'nav_series.png')}
        return [(s,) + words[s] for s in support if s in words] if hasattr(self.window, 'open_section') else []

    def _groups(self):
        return len(self._cats()) + len(self._sections())

    def _to_section(self, section):
        """Films or Series picked over a channel: out of the player, the source's own page there."""
        self._close()
        self.token += 1
        self.on = False
        window = self.window
        xbmc.executebuiltin('PlayerControl(Stop)')
        self.app.pages.submit(lambda: window.open_section(section), priority=0, key=('live-section', section))

    def _group_index(self):
        if self.shown_group is not None:
            return self.shown_group
        return next((i for i, c in enumerate(self._cats()) if (c.get('title') or '') == self.group), -1)

    def _open_group(self, index):
        cats = self._cats()
        if not 0 <= index < len(cats) or index == self.shown_group and self.shown:
            return
        cat = cats[index]
        self.shown_group = index
        if (cat.get('title') or '') == self.group:
            self.shown, self.shown_more = self.channels, self.more
            self._fill_list()
            return
        self.shown, self.shown_more = [], None
        self._fill_list(_t('جاري تحميل القنوات…', 'Reading the channels…'))

        def job():
            from . import live_sources as LS
            tiles, more = [], None
            try:
                tiles, more = (list(cat['tiles']), cat.get('more')) if cat.get('tiles') is not None else self.window._load_cat(cat)
            except Exception as exc:
                _log('group not read: %s' % LS.failure(exc), xbmc.LOGWARNING)
            if self.shown_group == index and self.on:
                self.shown = [t for t in tiles or [] if t.get('kind') == 'channel' and not t.get('channelid')]
                self.shown_more, self.dirty = more, True
        threading.Thread(target=job, name='DexHub-live-group', daemon=True).start()

    def _near_end(self):
        if self.shown is self.channels and self.more and self._selected(LIST) >= len(self.channels) - 10:
            self._load_more()

    def _load_more(self):
        if self._more_busy or not self.more:
            return
        self._more_busy = True
        channels, params = self.channels, self.more

        def job():
            from . import live_sources as LS
            found, more = [], None
            try:
                found, more = LS.page_tiles(params, self.app)
            except Exception as exc:
                _log('more channels not read: %s' % LS.failure(exc), xbmc.LOGWARNING)
            with self._lock:
                self._more_busy = False
                if channels is self.channels:
                    known = set(t.get('path') for t in channels)
                    channels.extend(t for t in found or [] if t.get('path') not in known and t.get('kind') == 'channel')
                    self.more, self.dirty = more, True
        threading.Thread(target=job, name='DexHub-live-more', daemon=True).start()

    def _want_guides(self):
        """The programmes of the channels round the cursor, as the guide page reads them; a page that was opened on them
        has them already."""
        from .guide import cached_guide, has_guide, _store_guide
        shown, at = self.shown, max(0, self._selected(LIST))
        tiles = [t for t in shown[at:at + 1] + shown[max(0, at - 3):at + 6] if has_guide(t) and cached_guide(t.get('path')) is None]
        for rank, tile in enumerate(tiles):
            path = tile.get('path')
            if path in self.guides_asked:
                continue
            self.guides_asked.add(path)

            def job(tile=tile, path=path):
                from . import live_sources as LS
                try:
                    items = LS.guide(tile, self.app) or []
                except Exception:
                    items = []
                _store_guide(path, sorted((p for p in items if p.get('start') and p.get('end') and p['end'] > p['start']), key=lambda p: p['start']))
                self.guides_asked.discard(path)
                if self.on and shown is self.shown:
                    self.renew.add(path)
            self.app.epg.submit(job, priority=0 if rank == 0 else 1, key=('guide', path))

    # ------------------------------------------------------------ the window
    @staticmethod
    def _rtl():
        return _t('ar', 'en') == 'ar'

    def _show(self, mode):
        self.idle = time.monotonic()
        if self.win is not None:
            self._mode(mode)
            return
        if mode == 'list':
            self.shown, self.shown_more = self.channels, self.more
            self.shown_group = None
        self.mode = mode
        import xbmcaddon
        root = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
        xbmc.executebuiltin('Dialog.Close(videoosd,true)')
        from . import ui_size
        win = _Window(ui_size.look('dexhub_live_player%s.xml' % ('_rtl' if self._rtl() else '')), root, 'Default', '1080i')
        win.owner = self
        self.win = win
        win.show()

    def _close(self):
        win, self.win = self.win, None
        self.mode, self.group_due = '', None
        if win is not None:
            win.owner = None
            try:
                win.close()
            except RuntimeError:
                pass

    def filled(self, win):
        self._mode(self.mode or 'bar', fresh=True)

    def _mode(self, mode, fresh=False):
        win = self.win
        if win is None:
            return
        was, self.mode = self.mode, mode
        self.idle = time.monotonic()
        try:
            win.setProperty('lp.side', self.side)
            win.setProperty('lp.mode', mode)
            if mode in ('list', 'groups'):
                self.guide_due = time.monotonic() + (REST if was in ('list', 'groups') else 0.1)
            if mode == 'list' and (was == 'bar' or fresh):
                self.shown, self.shown_more, self.shown_group = self.channels, self.more, None
                self._fill_list()
            if mode == 'groups':
                self._fill_groups()
            self._draw()
            win.setFocusId({'list': LIST, 'groups': GROUPS}.get(mode, 9))
        except RuntimeError:
            pass

    def _selected(self, control_id):
        try:
            return self.win.getControl(control_id).getSelectedPosition()
        except (RuntimeError, AttributeError):
            return -1

    def _now_next(self, tile):
        now = time.time()
        try:
            programmes = self.app.live_osd._programmes(tile)
        except Exception:
            programmes = []
        return (next((p for p in programmes if p['start'] <= now < p['end']), None),
                next((p for p in programmes if p['start'] >= now), None))

    def _number(self, index, tile):
        return str(tile.get('number') or '') or str(index + 1)

    def _draw(self):
        """The bar's words, and the list once its channels came."""
        win = self.win
        if win is None:
            return
        self._refresh = time.monotonic()
        tile = self.tile
        current, coming = self._now_next(tile)
        mark = _t('\u200f', '\u200e')
        line = _t('قناة %s', 'CH %s') % self._number(self.index, tile)
        about = (tile.get('title') if current else (self.group or tile.get('group'))) or ''
        count = len(self.channels)
        above, below = ((self.index + 1) % count, (self.index - 1) % count) if count > 1 else (0, 0)
        say = {
            'live': _t('مباشر', 'LIVE'), 'logo': tile.get('logo') or '',
            'top': mark + line + ('   ·   ' + mark + about if about else ''),
            'title': (current or {}).get('title') or tile.get('title') or '',
            'initials': '' if tile.get('logo') else initials(tile.get('title')),
            'note': self.note, 'clock': _clock(time.time()),
            'start': _clock(current['start']) if current else '', 'end': _clock(current['end']) if current else '',
            'left': _left(current['end'] - time.time()) if current else '',
            'next': '%s · %s   %s' % (_t('بعده', 'Next'), _clock(coming['start']), coming.get('title') or '') if coming else '',
            'above': (self.channels[above].get('title') or ' ') if count > 1 else '',
            'below': (self.channels[below].get('title') or ' ') if count > 1 else '',
            'abovenum': self._number(above, self.channels[above]) if count > 1 else '',
            'belownum': self._number(below, self.channels[below]) if count > 1 else '',
            'hint': _t('فوق وتحت: القناة التالية والسابقة   ·   يسار أو يمين: القائمة، ومرة ثانية: المجموعات   ·   OK: المعلق',
                       'Up and Down: next and previous   ·   Left or Right: channels, once more: groups   ·   OK: commentator') if count > 1 else '',
            'listhint': _t('استمر بنفس الاتجاه: المجموعات   ·   OK: تشغيل', 'Keep going the same way: groups   ·   OK: play'),
            'groups': _t('المجموعات', 'Groups'), 'source': (getattr(self.window, 'source', None) or {}).get('label') or '',
            'noguide': _t('ما فيه دليل برامج لهذه القناة', 'No programme guide for this channel'),
        }
        try:
            for name, value in say.items():
                win.setProperty('lp.' + name, value)
            if current:
                done = (time.time() - current['start']) / float(max(1, current['end'] - current['start']))
                win.getControl(310).setWidth(max(4, int(BAR_W * min(1.0, max(0.0, done)))))
        except RuntimeError:
            pass

    def _fill_list(self, message=''):
        win = self.win
        if win is None:
            return
        cats = self._cats()
        title = (cats[self.shown_group].get('title') if self.shown_group is not None and self.shown_group < len(cats)
                 else self.group) or _t('القنوات', 'Channels')
        items, here = [], 0
        for i, tile in enumerate(list(self.shown)):
            li = xbmcgui.ListItem(tile.get('title') or '', offscreen=True)
            if tile.get('logo'):
                li.setArt({'thumb': tile['logo']})
            else:
                li.setProperty('initials', initials(tile.get('title')))
            li.setProperty('number', self._number(i, tile))
            self._programme(li, tile)
            if tile.get('path') == self.tile.get('path'):
                li.setProperty('playing', '1')
                here = i
            items.append(li)
        self.rows = [(t, li) for t, li in zip(self.shown, items)]
        try:
            control = win.getControl(LIST)
            keep = control.getSelectedPosition() if self.dirty and self.mode == 'list' and control.size() else here
            control.reset()
            if items:
                control.addItems(items)
                control.selectItem(min(max(0, keep), len(items) - 1))
            win.setProperty('lp.group', title)
            win.setProperty('lp.count', _t('%s قناة', '%s channels') % ('%d%s' % (len(items), '+' if self.shown_more else '')) if items else '')
            win.setProperty('lp.message', message or ('' if items else _t('ما فيه قنوات هنا', 'No channels here')))
        except RuntimeError:
            return
        self.dirty = False

    def _programme(self, li, tile):
        """A row's programme on now, how far it is, and the next one."""
        now, coming = self._now_next(tile)
        say = {'now': (now or {}).get('title') or '', 'bar': '', 'when': '', 'next': ''}
        if now:
            done = (time.time() - now['start']) / float(max(1, now['end'] - now['start']))
            say['bar'] = 'special://home/addons/plugin.video.dexhub/resources/media/homeui/lp_p%d.png' % max(1, min(STEPS, int(round(done * STEPS))))
            say['when'] = '%s - %s   ·   %s' % (_clock(now['start']), _clock(now['end']), _left(now['end'] - time.time()))
        if coming:
            say['next'] = '%s · %s   %s' % (_t('بعده', 'Next'), _clock(coming['start']), coming.get('title') or '')
        for name, value in say.items():
            li.setProperty(name, value)

    def _fill_groups(self):
        cats, sections = self._cats(), self._sections()
        control = self.win.getControl(GROUPS)
        here = self._group_index()
        items = []
        for _section, words, icon in sections:
            li = xbmcgui.ListItem(words, offscreen=True)
            li.setArt({'icon': self.app.media_path(icon)})
            items.append(li)
        for i, cat in enumerate(cats):
            li = xbmcgui.ListItem(cat.get('title') or '', str(cat.get('count') or ''), offscreen=True)
            if (cat.get('title') or '') == self.group:
                li.setProperty('active', '1')
            items.append(li)
        control.reset()
        control.addItems(items)
        control.selectItem(len(sections) + max(0, here))

    # ------------------------------------------------------------ the end
    def end(self):
        """The Home closes, mostly because Kodi quits: a window still open is left to Kodi (app.leave_to_kodi)."""
        win = self.win
        if win is not None:
            from .app import leave_to_kodi
            leave_to_kodi(win)
        self.on = False
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(3.0)

    shown_more = None
    dirty = False                # channels came from a worker: the list is drawn again by the loop
    expected = False
    box = False                  # Kodi's failure box was there at the last look
    sent = False                 # play() was called for the channel that opens
    asked = False                # this player started what plays (not the page's preview)
    front = True                 # the channel was full screen when last seen: only then it comes back there

