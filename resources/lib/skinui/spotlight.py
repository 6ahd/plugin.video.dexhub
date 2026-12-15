# -*- coding: utf-8 -*-
"""Trailers behind the Dex Hub hubs of skin.dexhub 2 (Arctic Fuse 3 inside).

The add-on's own Home plays the trailer of the title in its hero once the
cursor has rested on it for a few seconds. On the skin's Dex Hub hubs the
service does the same for the title the hub shows: the spotlight's pick while
the spotlight leads, the focused title of a row while a row has the focus.
homeui's TrailerDirector plays it (windowed, silenced or not, parked between
titles so the player stays open) and the skin draws it inside the artwork's
frame while dexhub.trailer.active is set; the spotlight stops moving on while
a trailer plays and carries on once it ends.

It follows the add-on's Home settings: homeui_trailers, homeui_trailer_delay,
homeui_trailer_sound and homeui_trailer_quality.
"""
import os
import threading
import time
from .. import lazy_tb as traceback

import xbmc

from .. import guistate
from . import common as C

_POLL = 0.25
# v5.10.239: no new trailer after ten minutes without a key press (a Home
# left on all night played 29 trailers an hour, reloaded the lists after
# each and kept the screensaver away); the next key press brings them back
_IDLE_STOP = 600
# v5.10.361: a preview opens only once the keys have rested this long (whole
# seconds, Kodi's idle clock). Opening a stream puts up Kodi's busy dialog for
# a moment, and a key pressed then was swallowed (11 times in one log)
_START_REST = 1
# v5.10.584: how long a playing trailer waits for its card to come back after the card left
# Kodi's focus with no key pressed (a row published again), before it counts as left
_REFRESH_GRACE = 3.0


def _immersive_after(value):
    """v5.10.364: seconds before a trailer fills the screen (4 to 60, 16)."""
    try:
        return max(4.0, min(60.0, float(value or 16)))
    except ValueError:
        return 16.0
_SETTINGS_EVERY = 2.0
_SPOTLIGHT = 301
_FOLD_WINDOW = 1190     # a collection folder's page of rows (folderpage.py)
_FOLD_BASE = 7000       # its row n is list 7000 + n


# v5.10.140: what stops a trailer, asked of Kodi in one call per look (each
# getCondVisibility is a pause in Kodi's frame, see guistate.py; this look
# runs every 0.25 s and asked eight of them)
_COVERED = ('System.ScreenSaverActive | Window.IsVisible(DialogVideoInfo.xml) | '
            'Window.IsVisible(DialogContextMenu.xml) | Window.IsVisible(DialogSelect.xml) | '
            'Window.IsVisible(1170) | Window.IsVisible(1181) | Window.IsVisible(fullscreenvideo)')
_COVERED_AF3 = ('System.ScreenSaverActive | System.HasActiveModalDialog | '
                'Window.IsVisible(DialogVideoInfo.xml) | Window.IsVisible(fullscreenvideo)')
_COVER_DIALOGS = (12003, 10106, 12000)    # title page, context menu, select
_COVER_CACHE = {}
_PLAYER = []


def _covered(expr):
    """Something stops the trailer: the dialogs that do, by id at once; the
    screensaver and the skin's own dialogs by the condition, asked at most
    once a second."""
    if guistate.top_dialog() in _COVER_DIALOGS or guistate.active() == guistate.FULLSCREEN_VIDEO:
        return True
    now = time.monotonic()
    seen = _COVER_CACHE.get(expr)
    if seen is None or now - seen[0] >= 1.0:
        seen = _COVER_CACHE[expr] = (now, bool(xbmc.getCondVisibility(expr)))
    return seen[1]


def _video_plays():
    """Player.HasVideo without the GUI lock."""
    if not _PLAYER:
        _PLAYER.append(xbmc.Player())
    try:
        return _PLAYER[0].isPlayingVideo()
    except Exception:
        return False


def _focused(container):
    """Control.HasFocus(container) without the GUI lock."""
    try:
        return int(xbmc.getInfoLabel('System.CurrentControlId') or 0) == container
    except ValueError:
        return False


def _busy_now():
    """Kodi's busy spinner is up now (the dialog id asked afresh)."""
    try:
        import xbmcgui
        return (xbmcgui.getCurrentWindowDialogId() & 0xffff) in guistate.BUSY
    except Exception:
        return False


def _has_items(container):
    try:
        return int(xbmc.getInfoLabel('Container(%d).NumItems' % container) or 0) > 0
    except ValueError:
        return False



def _skin_changing():
    """v5.10.671: Kodi is about to change skin (the switch, or leaving Dex Hub's skin for the
    user's own): no trailer starts. One asked for in that moment reached Kodi's player after
    the skin had changed, when this engine was already stopped: it played on in the user's
    skin with nothing left to stop it (Mac, 15 Dec 2026)."""
    try:
        from . import switch
        return switch.changing()
    except Exception:
        return False


def tv_look():
    """skin.dexhub with Dex Hub TV's look (Skin.String(dh.tvlook), on unless 'off')."""
    try:
        return (xbmc.getSkinDir() == 'skin.dexhub'
                and (xbmc.getInfoLabel('Skin.String(dh.tvlook)') or '').strip().lower() != 'off')
    except Exception:
        return False

class _Host(object):
    """What the director needs of an app: a profile folder, a stop event, a
    log, a timer thread and the trailer resolver."""

    def __init__(self, profile):
        from ..homeui.app import Scheduler
        self.profile = profile
        self.stop_event = threading.Event()
        self.scheduler = Scheduler()
        self.resolver = None

    @staticmethod
    def log(msg, level=None):
        C.log('trailer: %s' % msg, xbmc.LOGDEBUG)


class Spotlight(threading.Thread):
    def __init__(self, monitor):
        super(Spotlight, self).__init__(name='dexhub-skin-trailers')
        self.daemon = True
        self.monitor = monitor
        self.halt = threading.Event()
        self.director = None
        self.resolver = None
        self.host = None
        self._settings = None
        self._settings_at = 0.0
        self.key = None             # the title on show (its dhs.id)
        self.since = 0.0            # when it came on show
        self.tried = None           # the title whose trailer was asked for last
        self.visible_since = 0.0
        self.immersive = False
        self.why = ''
        self.last = None            # the title target() found last
        self._resolve_thread = None
        self._prefetched = None     # v5.10.185: the title page read ahead last
        self._prefetch_thread = None
        self._revealed = False      # v5.10.186: the artwork has made way for the picture
        self._playing_title = ''

    # ------------------------------------------------------------- setup
    def _setup(self):
        import xbmcaddon
        import xbmcvfs
        from ..homeui.director import TrailerDirector, restore_mute_marker
        from ..homeui.trailers import TrailerResolver
        addon = xbmcaddon.Addon(C.ADDON_ID)
        profile = os.path.join(xbmcvfs.translatePath(addon.getAddonInfo('profile')), 'homeui')
        os.makedirs(profile, exist_ok=True)
        try:
            restore_mute_marker(profile)
        except Exception:
            pass
        self.host = _Host(profile)
        settings = self.settings()
        self.resolver = TrailerResolver(profile, quality=settings['quality'], log=self.host.log)
        self.host.resolver = self.resolver
        self.director = TrailerDirector(self.host)

    def settings(self):
        now = time.monotonic()
        from .. import profile_scope
        profile = profile_scope.key()
        if (self._settings is None or now - self._settings_at > _SETTINGS_EVERY
                or profile != getattr(self, '_settings_profile', None)):
            try:
                # v5.10.448: the add-on's shared settings cache, not a new
                # Addon each time (crash report 30 Oct 05:39: this thread read a
                # setting while Kodi was still loading them, at start)
                from ..settings_cache import cached_addon
                addon = cached_addon()

                def flag(key, default):
                    value = (addon.getSetting(key) or '').strip().lower()
                    return default if value == '' else value == 'true'

                try:
                    delay = float(addon.getSetting('homeui_trailer_delay') or 3)
                except ValueError:
                    delay = 3.0
                quality = (addon.getSetting('homeui_trailer_quality') or '720p').lower().rstrip('p')
                from ..trailer_preferences import volume_level, display_mode
                self._settings = {
                    'layout': addon.getSetting('homeui_layout_mode'),
                    'volume': volume_level(addon.getSetting('homeui_trailer_volume')),
                    'mode': display_mode(addon.getSetting('homeui_trailer_mode')),
                    'immersive': flag('homeui_immersive', True),
                    # v5.10.364: how long the trailer waits before it fills the screen
                    'immersive_after': _immersive_after(addon.getSetting('homeui_immersive_delay')),
                    'on': flag('homeui_trailers', True),
                    'delay': max(0.6, min(20.0, delay)),
                    'sound': flag('homeui_trailer_sound', True),
                    'quality': int(quality) if quality.isdigit() else 720,
                }
            except Exception:
                self._settings = {'on': True, 'delay': 3.0, 'sound': True, 'quality': 720, 'immersive': True, 'volume': 30, 'mode': 'background', 'immersive_after': 16.0}
            self._settings_at = now
            self._settings_profile = profile
        return self._settings

    # -------------------------------------------------------------- loop
    def run(self):
        from ..trailer_preferences import publish_presentation, publish_status
        # v5.10.448: a few seconds after the service starts, not with the
        # dozen threads that read their settings at that moment (the trailer
        # waits 3 s on a title anyway)
        if self.monitor.waitForAbort(5.0) or self.halt.is_set():
            return
        publish_presentation()
        while not self.halt.is_set() and not self.monitor.abortRequested():
            try:
                self._setup()
                break
            except Exception:
                publish_status('error')
                C.log('trailers setup failed:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
                if self.host is not None:
                    self.host.scheduler.stop()
                if self.monitor.waitForAbort(10.0):
                    return
        else:
            return
        while not self.halt.is_set() and not self.monitor.abortRequested():
            try:
                self.tick()
            except Exception:
                publish_status('error')
                C.log('trailer tick failed:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
                if self.monitor.waitForAbort(2.0):
                    break
            if self.monitor.waitForAbort(C.poll_wait(_POLL)):
                break
        self.stop_trailer(wait=True)
        try:
            self.resolver.flush()
        except Exception:
            pass

    def stop(self):
        self.halt.set()
        if self.director is not None:
            self.director.next_token()
        if self.host is not None:
            self.host.stop_event.set()
            try:
                self.host.scheduler.stop()
            except Exception:
                pass

    def ours(self):
        return self.director is not None and self.director.active and self.director.owner() is self

    _PLAY_PENDING = 60.0

    def _play_pending(self):
        """v5.10.584: a film Dex Hub was asked to play less than a minute ago (the mark playback_engine
        writes first): no trailer starts while it opens. Play pressed on a disc from Dexstreams took 40 s
        to open, and the card's trailer started a second after the press, as if nothing had been
        asked (CoreELEC box, 18 Nov 2026). A real video playing ends the wait (target() has none)."""
        try:
            stamp = float(C.prop('dexhub.play.handoff').rpartition('#')[2])
        except ValueError:
            return False
        return 0 <= time.time() - stamp < self._PLAY_PENDING

    def _sync_parked(self):
        """v5.10.584: dhs.trailer.parked while our preview waits paused for the cursor to come back.
        A card's video window holds Kodi's video picture where it last drew it: on CoreELEC (the
        video a layer of its own) the paused frame stayed on the card the cursor had left, round
        the poster, until the player closed (CoreELEC box, 18 Nov 2026). The skin hides the card's
        video window while this is set and draws a one-point window in the corner instead."""
        try:
            parked = '1' if (self.director is not None and self.director.parked) else ''
        except Exception:
            parked = ''
        if parked != getattr(self, '_parked_prop', None):
            self._parked_prop = parked
            C.set_prop('dhs.trailer.parked', parked)

    def tick(self):
        pending = C.prop('dhs.trailer.takeover')
        if pending:
            try:
                stale = time.time() - float(C.prop('dhs.trailer.takeover_at') or 0) > 15
            except ValueError:
                stale = True
            if stale:
                from ..trailer_playback import finish_takeover
                finish_takeover()
            else:
                if C.prop('dhs.trailer.takeover_ready') != pending:
                    self.director.next_token()
                    self.director.stop(wait=True)
                    self.stop_trailer()
                    self.key, self.tried = None, None
                    C.set_prop('dhs.trailer.takeover_ready', pending)
                return
        # A Trailer button now owns playback. No preview may adopt/stop it.
        if C.prop('dhs.trailer'):
            return
        self.director.tick()
        self._sync_parked()
        settings = self.settings()
        from ..trailer_preferences import publish_presentation, publish_status
        publish_presentation(settings.get('mode', 'background'))
        self.director.update_preview_audio(self, not settings['sound'], settings['volume'])
        target = self.target()
        if target is not None and xbmc.getGlobalIdleTime() >= _IDLE_STOP:
            self.why = 'idle'
            target = None
        if target is not None and not settings['on']:
            # trailers off: the title the cursor rests on is still read ahead
            now = time.monotonic()
            if target['key'] != getattr(self, '_pf_key', None):
                self._pf_key, self._pf_since = target['key'], now
            self._prefetch_title(target, now, self._pf_since)
            target = None
        # v5.10.584: a row Dex Hub publishes again (Continue Watching after a playback) takes
        # the card from Kodi's focus for a moment: the trailer was parked (paused), waited the
        # whole delay and carried on, twice in 3 s, a frozen trailer on a card the cursor never
        # left (CoreELEC box, 17 Nov 2026). No key pressed means the cursor did not move: the
        # trailer plays on while the card comes back, up to _REFRESH_GRACE.
        mono = time.monotonic()
        moved = target is None or target['key'] != self.key
        if (moved and self.key is not None and self.ours() and not self.director.parked
                and (target is not None or self.why.startswith('item ')
                     or self.why in ('container', 'no hub', 'focus away while it opens'))
                and xbmc.getGlobalIdleTime() >= 1):
            if not getattr(self, '_held_at', 0.0):
                self._held_at = mono
                C.log('trailer: the card left the focus with no key pressed (%s): playing on' % self.why,
                      xbmc.LOGINFO)
            if mono - self._held_at < _REFRESH_GRACE:
                return
        self._held_at = 0.0
        if target is None:
            publish_status('disabled' if not settings['on'] else 'unavailable' if self.why.startswith('item ') else 'waiting')
            if self.key is not None:
                self.director.next_token()  # cancel a lookup whose page was left
            if self.ours():
                # v5.10.187: a trailer stopped before it showed says why (INFO)
                # v5.10.584: every park says why (INFO), a box's log shows what took the card
                C.log('trailer: no target (%s)' % self.why,
                      xbmc.LOGINFO if (self.key is not None or self.director.opening) else xbmc.LOGDEBUG)
                if (self.why.startswith('item ') or self.why == 'container'
                        or (self.why == 'busy' and self.director.parked)):
                    # v5.10.362: Kodi's busy dialog of a trailer parked while it
                    # opened (the cursor left the hero at that moment) closed it
                    # 0.3 s later, a freeze in the middle of the move: it stays parked
                    # v5.10.361: down from the hero to a row (or along the
                    # hub): parked, as between two titles, not stopped. Kodi
                    # froze 0.3 to 0.5 s closing the player right as the
                    # cursor moved; parked, it closes once the keys rest, and
                    # back on the title it carries on without opening again
                    self.leave_trailer()
                else:
                    self.stop_trailer()
            else:
                if self.key is not None:
                    C.log('trailer: title gone (%s)' % self.why, xbmc.LOGDEBUG)
                # v5.10.187: real playback took the player from a card trailer
                # (Play pressed on it): the card flags must not outlive it, or
                # the film showed inside that card back on the Home
                self._drop_flags()
            self.key, self.tried = None, None
            return
        now = time.monotonic()
        if target['key'] != self.key:
            publish_status('waiting')
            # the cursor moved to another title: the preview waits, hidden,
            # for the next one to take the open player over
            self.director.next_token()
            self.key, self.since, self.tried = target['key'], now, None
            if self.immersive:          # v5.10.334: written only when it was set
                C.set_prop('dhs.immersive', '')
            self.immersive = False
            if self.ours():
                self.visible_since = 0.0
                self._revealed = False
                C.set_prop('dhs.trailer.visible', '')
                self.director.park(max(3.0, settings['delay'] + 3.0))
                self._sync_parked()
            return
        self.update_immersive(settings)
        self._prefetch_title(target, now, self.since)
        if self.tried == target['key']:
            return              # asked for already (it plays, ended, or has none)
        if now - self.since < settings['delay']:
            return
        if self.director.foreign_playback():
            return
        if xbmc.getGlobalIdleTime() < _START_REST:
            return              # v5.10.361: not while the keys are moving
        if self._play_pending():
            return              # v5.10.584: a film asked for is opening (see _play_pending)
        self.begin(target, settings)

    def target(self):
        """The title the hub on show presents now, or None (no hub, a dialog,
        a real video, the screensaver...)."""
        self.why = 'skin'
        target, self.last = self.last, None      # the title before this look
        layout = C.layout()
        if not layout.trailers or not C.skin_active() or _skin_changing():
            return None
        self.why = 'no hub'
        # a collection folder's page of rows (skin.dexhub 3.2, folderpage.py)
        fold = layout.major >= 3 and guistate.is_active(_FOLD_WINDOW)
        grid = bool(guistate.active() == guistate.VIDEOS and xbmc.getInfoLabel('Container.Property(dhs.grid)'))
        tab = None if fold or grid else layout.tab_on_show()
        if tab is None and not fold and not grid:
            return None
        self.why = 'dialog'

        info = xbmc.getInfoLabel
        if guistate.busy_dialog():
            # Kodi's busy dialog opens with every playback start (the
            # preview's own too) and hides the hub's lists from info labels
            # meanwhile: the title stays what it was
            self.why = 'busy'
            self.last = target
            return target
        if _covered(_COVERED):
            return None
        self.why = 'video'
        if _video_plays() and not self.ours():
            return None         # real playback (or a paused film behind the hub)
        self.why = 'container'

        if grid:
            try:
                container = int(info('System.CurrentControlId') or 0)
            except ValueError:
                container = 0
            if container not in (600, 601):
                if target is not None and self.ours() and (self.director.opening or _busy_now()):
                    self.why = 'grid focus away while it opens'
                    self.last = target
                    return target
                return None
        elif fold:
            try:
                container = _FOLD_BASE + int(C.prop('dhs.ffr') or 1)
            except ValueError:
                container = _FOLD_BASE + 1
            if not _focused(container):
                # Kodi's opening dialog can briefly take the row's focus
                # before the cached busy-dialog state catches up. Home had
                # this grace path; collection rows did not, so they stopped
                # and reopened their own trailer.
                if target is not None and self.ours() and (self.director.opening or _busy_now()):
                    self.why = 'collection focus away while it opens'
                    self.last = target
                    return target
                return None
        elif layout.hubs:
            _name, window_id = layout.tab_window(tab)
            try:
                container = int(info('Window(%d).Property(TMDbHelper.WidgetContainer)' % window_id) or 0)
            except ValueError:
                container = 0
        else:
            # skin.dexhub 3: dhs.fr is 0 while the spotlight leads (the nav or
            # the hero's buttons have the focus), else the row with the focus
            fr = C.prop('dhs.fr') or '0'
            try:
                container = layout.spotlight if fr == '0' else layout.row_list(int(fr))
            except ValueError:
                container = layout.spotlight
        if fold or grid:
            pass
        elif container == layout.spotlight:
            if not _has_items(container):
                return None
        elif not (layout.is_row_list(container) and _focused(container)):
            # v5.10.187: Kodi's busy spinner opens with a trailer and takes
            # the focus before the cached dialog id knows it: a box stopped
            # three trailers 0.2 s after they began (two blinks, then it played)
            if target is not None and self.ours() and (self.director.opening or _busy_now()):
                self.why = 'focus away while it opens'
                self.last = target
                return target
            return None
        self.why = 'item %d' % container
        prefix = 'Container(%d).ListItem.' % container
        # v5.10.334: the same card as the last look (the cursor rests, or a
        # trailer plays) is not read again: six labels four times a second,
        # each a wait on Kodi's graphics lock, while the remote moves
        seen_id = info(prefix + 'Property(dhs.id)')
        cached = getattr(self, '_target_cache', None)
        if (seen_id and cached is not None and cached[0] == (container, seen_id)
                and time.monotonic() - cached[2] < 3.0):
            self.last = cached[1]
            return self.last
        self._target_cache = None
        video = info(prefix + 'Property(dhs.hero_video)')
        if info(prefix + 'Property(kind)') == 'folder':
            self._note_fold(info(prefix + 'Property(dhs.fold)'), info(prefix + 'Label'))
        if info(prefix + 'Property(kind)') == 'folder' and video:
            if not C.prop('dhs.opt.kenburns'):
                return None
            self.last = {'key': 'banner:' + C.short_id(video + info(prefix + 'Label')),
                         'video': video, 'imdb': '', 'title': info(prefix + 'Label')}
            return self.last
        title_id = seen_id
        imdb = info(prefix + 'UniqueID(imdb)')
        if not title_id or not imdb.startswith('tt'):
            if title_id:
                self._target_cache = ((container, title_id), None, time.monotonic())
            return None
        self.last = {'key': title_id, 'imdb': imdb, 'title': info(prefix + 'Label'),
                     'q': info(prefix + 'Property(dhs.q)')}
        self._target_cache = ((container, title_id), self.last, time.monotonic())
        return self.last

    FOLD_DWELL = 0.7

    def _note_fold(self, fold, title):
        """v5.10.476: a collection card the cursor rests on FOLD_DWELL seconds
        has its catalogs read ahead in the service (worker.take_fold), so its
        page opens full the first time (each catalog took 1 to 8 s from Trakt
        when the page opened). Once per card a session; read rows are kept."""
        if not fold:
            return
        now = time.monotonic()
        if fold != getattr(self, '_fold_key', None):
            self._fold_key, self._fold_since = fold, now
            return
        warmed = getattr(self, '_folds_warmed', None)
        if warmed is None:
            warmed = self._folds_warmed = set()
        if fold in warmed or now - self._fold_since < self.FOLD_DWELL:
            return
        warmed.add(fold)
        try:
            import json
            from .. import profile_scope
            C.set_prop('dhs.fold.warm', json.dumps({'u': fold, 'scope': profile_scope.key(), 't': time.time()}))
            C.log('collection read ahead: "%s" (the cursor rests on its card)' % (title or ''))
        except Exception as exc:
            C.log('collection read ahead failed: %s' % exc, xbmc.LOGDEBUG)

    PREFETCH_DWELL = 0.6         # v5.10.448: half the wait (1.2 s): a quick OK found it unread
    WARM_DWELL = 2.5

    def _warm_ahead(self, target, now, since):
        """v5.10.448: a card the cursor rests on WARM_DWELL seconds gets its
        sources searched (skin_warm_sources, in this service's own thread,
        worker.take_warm), so Play opens a full list; Nuvio Arc's "search
        sources before Play". Once per card; warm_sources keeps its own four
        minutes per title and the sources_warm setting."""
        q = target.get('q') or ''
        dwell = self.WARM_DWELL
        if C.prop('dhs.pref.title_sources_rail') == 'true':
            dwell = 1.0       # v5.10.612: the title page's source cards are ready as it opens
        if not q or getattr(self, '_warmed', None) == target['key'] or now - since < dwell:
            return
        self._warmed = target['key']
        try:
            import json
            from urllib.parse import parse_qsl
            from .. import profile_scope
            C.set_prop('dhs.warm.request', json.dumps({'params': dict(parse_qsl(q)), 'scope': profile_scope.key(),
                                                       't': time.time()}))
            C.log('sources searched ahead for "%s" (the cursor rests on its card)' % (target.get('title') or ''))
        except Exception as exc:
            C.log('search ahead failed: %s' % exc, xbmc.LOGDEBUG)

    def _prefetch_title(self, target, now, since):
        """v5.10.185: the title page of the card the cursor rests on is read
        ahead (its seasons, cast, related titles and TMDb text), one title at
        a time, so OK opens a complete page at once (it read TMDb on open:
        0.7 s on a Mac, several seconds on a box)."""
        self._warm_ahead(target, now, since)
        q = target.get('q') or ''
        if not q or self._prefetched == target['key'] or now - since < self.PREFETCH_DWELL:
            return
        if self._prefetch_thread is not None and self._prefetch_thread.is_alive():
            return
        self._prefetched = target['key']

        def job():
            try:
                from urllib.parse import parse_qsl
                from .title import HeadlessTitle
                started = time.monotonic()
                title = HeadlessTitle(dict(parse_qsl(q)))
                title.load()
                spent = (time.monotonic() - started) * 1000
                if spent > 50:
                    C.log('title page of "%s" read ahead in %.0f ms' % (target.get('title') or '', spent))
                # v5.10.413: its Reviews and Pictures rows too (after the page's
                # own data, in this same thread)
                from . import title_social
                title_social.warm(title)
            except Exception as exc:
                C.log('title read ahead failed: %s' % exc, xbmc.LOGDEBUG)
        self._prefetch_thread = threading.Thread(target=job, name='dexhub-skin-title-ahead', daemon=True)
        self._prefetch_thread.start()

    def begin(self, target, settings):
        # v5.10.581: a lookup still running for the title the cursor left no longer holds this
        # one back (its answer is dropped when it comes, by the token): back on 1917 from The
        # Batman, the trailer waited 2.5 s for The Batman's. Three at most while browsing quickly.
        running = [t for t in getattr(self, '_resolvers', []) if t.is_alive()]
        self._resolvers = running
        if any(getattr(t, 'dexhub_key', None) == target['key'] for t in running) or len(running) >= 3:
            return
        C.log('trailer for "%s" (%s)' % (target['title'], target['imdb']), xbmc.LOGDEBUG)
        self.tried = target['key']
        from ..trailer_preferences import publish_status
        publish_status('loading')
        token = self.director.next_token()
        director = self.director

        def job():
            # the test harness's own video (a local file only)
            test = C.prop('dhs.test.trailer')
            if test and not os.path.isfile(test):
                test = ''
            why = ''
            try:
                stream = ({'url': test, 'mime': 'video/mp4', 'title': 'Trailer'} if test
                          else {'url': target['video'], 'mime': 'video/mp4'} if target.get('video')
                          else self._resolver_for(settings).resolve(target['imdb']))
            except Exception as exc:
                stream, why = None, '%s: %s' % (exc.__class__.__name__, exc)
            if not stream and director.is_current(token) and self.key == target['key'] and not self.halt.is_set():
                # v5.10.374: said in a normal log (it was DEBUG only and an
                # error was swallowed): no trailer, and why (no network, none found)
                why = why or getattr(self._resolver_for(settings), 'last_error', '') or 'no trailer found'
                C.log('trailer: none for "%s" (%s)' % (target['title'], why), xbmc.LOGINFO)
            if (not stream or self.halt.is_set() or self.monitor.abortRequested()
                    or not director.is_current(token) or self.key != target['key']):
                C.log('trailer for "%s" dropped (stream %s, current %s, key %s)' % (
                    target['title'], bool(stream), director.is_current(token), self.key == target['key']),
                    xbmc.LOGDEBUG)
                if director.is_current(token) and self.key == target['key'] and not self.halt.is_set():
                    publish_status('unavailable')
                return
            # v5.10.581: a trailer that does not answer is left out quietly (no "Playback failed",
            # the poster stays).
            # v5.10.584: Kodi plays the trailer's own link again, not through Dex Hub's server.
            # Closing a trailer, Kodi's main thread waits for its reader, which waited for Dex Hub's
            # Python server, which waited for the main thread: Kodi stood still 3 to 4 minutes
            # after a trailer (CoreELEC box, 17 Nov 2026, no add-on logged a line meanwhile).
            url = str(stream.get('url') or '')
            if not test and not stream.get('live') and url.lower().startswith(('http://', 'https://')):
                from ..debrid import discserver
                if not discserver.link_answers(url):
                    C.log('trailer for "%s" did not answer: left out quietly' % target['title'], xbmc.LOGINFO)
                    if director.is_current(token) and self.key == target['key'] and not self.halt.is_set():
                        publish_status('unavailable')
                    return
                if not director.is_current(token) or self.key != target['key'] or self.halt.is_set():
                    return
            self._playing_title = target['title']
            ok = director.play(self, token, stream, title=target['title'], muted=not settings['sound'], volume=settings['volume'])
            if not ok and director.is_current(token):
                publish_status('unavailable')
            C.log('trailer for "%s" started: %s' % (target['title'], ok), xbmc.LOGDEBUG if ok else xbmc.LOGINFO)
        self._resolve_thread = threading.Thread(target=job, name='dexhub-skin-trailer', daemon=True)
        self._resolve_thread.dexhub_key = target['key']
        self._resolvers = running + [self._resolve_thread]
        self._resolve_thread.start()

    def _resolver_for(self, settings):
        return self.resolver

    def update_immersive(self, settings):
        """After a few seconds of a trailer with no key pressed the trailer
        fills the screen and the rows step aside (the add-on's immersive
        view); a key brings them back."""
        showing = bool(self.ours() and self.director.visible and self.visible_since)
        idle = xbmc.getGlobalIdleTime()
        compact = settings.get('layout') == 'two_rows' and guistate.is_active(10000)
        # v5.10.326: a trailer inside a row's card neither grows nor moves the page
        if settings.get('mode') == 'card' and (guistate.is_active(_FOLD_WINDOW)
                or guistate.active() == guistate.VIDEOS or (C.prop('dhs.fr') or '0') != '0'):
            compact = True
        after = float(settings.get('immersive_after') or 16.0)
        # v5.10.625: with Dex Hub TV's look the trailer plays behind a page that stays put
        still = tv_look()
        want = bool(not compact and not still and settings.get('immersive') and showing
                    and time.monotonic() - self.visible_since > after and idle >= int(after))
        if want != self.immersive:
            self.immersive = want
            C.set_prop('dhs.immersive', '1' if want else '')
        # v5.10.176: first the big stage (the hero's text and the rows slide
        # down, the trailer takes most of the screen), as Apple TV does
        stage = bool(not compact and not still and showing and not want and time.monotonic() - self.visible_since > 1.5 and idle >= 3)
        if stage != getattr(self, '_stage', False):
            self._stage = stage
            C.set_prop('dhs.stage', '1' if stage else '')

    def _place_line(self, settings):
        """Where the trailer shows, for the log (one line per trailer)."""
        fr = C.prop('dhs.fr') or '0'
        return 'stage (the hero)' if fr == '0' else 'stage (row %s)' % fr

    def _drop_flags(self):
        if self._revealed or getattr(self, '_stage', False) or self.immersive:
            self._revealed = False
            self.visible_since = 0.0
            C.set_prop('dhs.trailer.visible', '')
            self.immersive = False
            C.set_prop('dhs.immersive', '')
            self._stage = False
            C.set_prop('dhs.stage', '')

    def leave_trailer(self):
        """v5.10.361: the cursor left the title for another place in the hub:
        the preview is hidden and parked (paused at once; Kodi's player closes
        when the keys rest, or carries on if the cursor comes back)."""
        if self.ours():
            C.log('trailer parked (the hub left the title)', xbmc.LOGDEBUG)
            self.director.park(8.0)
            self._sync_parked()
        self._revealed = False
        self.visible_since = 0.0
        C.set_prop('dhs.trailer.visible', '')
        self.immersive = False
        C.set_prop('dhs.immersive', '')
        self._stage = False
        C.set_prop('dhs.stage', '')

    def stop_trailer(self, wait=False):
        if self.ours():
            C.log('trailer stopped (the hub left the title)', xbmc.LOGDEBUG)
            self.director.stop(wait=wait)
        self._revealed = False
        self.visible_since = 0.0
        C.set_prop('dhs.trailer.visible', '')
        self.immersive = False
        C.set_prop('dhs.immersive', '')
        self._stage = False
        C.set_prop('dhs.stage', '')

    # --------------------------------------------------- director owner
    def on_trailer_visible(self):
        if self.ours():
            self.visible_since = time.monotonic()
            self._revealed = False
            # AVStarted can precede the first rendered video frame.
            # Keep the artwork covering it for one short renderer settle.
            key, stamp, token = self.key, self.visible_since, self.director.current_token()
            title = getattr(self, '_playing_title', '') or ''
            def reveal():
                if (self.key != key or self.visible_since != stamp or not self.ours()
                        or not self.director.is_current(token) or not self.director.visible):
                    return
                if not self.director.ready_to_reveal(settled=time.monotonic() - stamp >= 1.5):
                    self.host.scheduler.call_later('skin:trailer-reveal', 0.1, reveal)
                    return
                self._revealed = True
                settings = self.settings()
                C.set_prop('dhs.trailer.visible', '1')
                from ..trailer_preferences import publish_status
                publish_status('playing')
                # v5.10.186: one line per trailer, so a log shows where it went
                try:
                    C.log('trailer of "%s" on screen %.1f s after it started: %s' % (
                        title, time.monotonic() - stamp, self._place_line(settings)))
                except Exception:
                    pass
            self.host.scheduler.call_later('skin:trailer-reveal', 0.25, reveal)

    def on_trailer_finished(self, natural):
        C.log('trailer finished (natural %s)' % natural, xbmc.LOGDEBUG)
        self.visible_since = 0.0
        self._revealed = False
        self.host.scheduler.cancel('skin:trailer-reveal')
        C.set_prop('dhs.trailer.visible', '')
        self.immersive = False
        C.set_prop('dhs.immersive', '')
        self._stage = False
        C.set_prop('dhs.stage', '')


# Arctic Fuse 3's hub windows: (name in conditions, Python window id)
_AF3_HUBS = (('Home', 10000), ('1101', 11101), ('1102', 11102), ('1103', 11103), ('1104', 11104),
             # Dex Hub's own sections (af3hubs.py, v5.10.120)
             ('1982', 11982), ('1983', 11983), ('1984', 11984))


class AF3Spotlight(Spotlight):
    """Trailers behind Dex Hub's titles in the regular Arctic Fuse 3, once
    its trailer patch is in (af3patch.py, v5.10.112): the spotlight's Dex
    Hub pick, or the focused Dex Hub title of a row, on the Home or a hub.
    The skin draws it in its artwork's video frame; there is no immersive
    view there (the skin's rows stay as they are).

    v5.10.119: with Dex Hub's pages in (af3pages.py) a collection folder's
    page plays the focused title's trailer behind its rows, as skin.dexhub's
    does, immersive view included. ``hubs``: the trailer patch is in;
    ``fold``: the pages are in (af3.Service keeps both up to date)."""

    def __init__(self, monitor, hubs=True, fold=False):
        super(AF3Spotlight, self).__init__(monitor)
        self.name = 'dexhub-af3-trailers'
        self.hubs = hubs
        self.fold = fold
        self.fold_window = 0

    def on_fold(self):
        if not self.fold:
            return False
        if not self.fold_window:
            from . import af3pages
            self.fold_window = af3pages.fold_window()
        return guistate.is_active(self.fold_window)

    def settings(self):
        values = dict(super(AF3Spotlight, self).settings())
        values['immersive'] = bool(values.get('immersive')) and self.on_fold()
        return values

    def _place_line(self, settings):
        return "the skin's artwork frame"

    def target(self):
        self.why = 'skin'
        target, self.last = self.last, None
        if C.served() != 'af3' or _skin_changing():
            return None
        info = xbmc.getInfoLabel
        if guistate.busy_dialog():
            self.why = 'busy'
            self.last = target
            return target
        self.why = 'dialog'
        if guistate.dialog_up() or _covered(_COVERED_AF3):
            return None
        self.why = 'video'
        if _video_plays() and not self.ours():
            return None
        if self.on_fold():
            # a collection folder's page of rows: the focused row's title
            try:
                container = _FOLD_BASE + int(C.prop('dhs.ffr') or 1)
            except ValueError:
                container = _FOLD_BASE + 1
            self.why = 'folder page'
            if not _focused(container):
                return None
            return self._item(container)
        self.why = 'no hub'
        if not self.hubs:
            return None
        name = ''
        active = guistate.active()
        for hub, wid in _AF3_HUBS:
            if active == guistate.window_id(wid):
                name = hub
                break
        if not name:
            return None
        self.why = 'container'
        try:
            container = int(info('Window(%s).Property(TMDbHelper.WidgetContainer)' % name) or 0)
        except ValueError:
            container = 0
        if container == _SPOTLIGHT:
            if not _has_items(_SPOTLIGHT):
                return None
        elif container <= 0 or not _focused(container):
            return None
        return self._item(container)

    def _item(self, container):
        info = xbmc.getInfoLabel
        prefix = 'Container(%d).ListItem.' % container
        video = info(prefix + 'Property(dhs.hero_video)')
        if info(prefix + 'Property(kind)') == 'folder':
            self._note_fold(info(prefix + 'Property(dhs.fold)'), info(prefix + 'Label'))
        if info(prefix + 'Property(kind)') == 'folder' and video:
            if not C.prop('dhs.opt.kenburns'):
                return None
            self.last = {'key': 'banner:' + C.short_id(video + info(prefix + 'Label')),
                         'video': video, 'imdb': '', 'title': info(prefix + 'Label')}
            return self.last
        title_id = info(prefix + 'Property(dhs.id)')
        if not title_id:
            return None             # not a Dex Hub title: the skin's own
        imdb = info(prefix + 'UniqueID(imdb)')
        if not imdb.startswith('tt'):
            return None
        self.last = {'key': title_id, 'imdb': imdb, 'title': info(prefix + 'Label')}
        return self.last
