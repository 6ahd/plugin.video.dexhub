# -*- coding: utf-8 -*-
"""The screen after a film or an episode (v5.10.657), as MegaNexus' "after the film".

When a Dex Hub title stops (half way or at its end) a page of its own comes up:
its picture and logo, where you stopped ("You stopped at 23 min · 27 min to go",
or "You finished the episode") with a bar, the services the watch went to - each
ticked once it said it took it - a row of 1 to 10 stars that rates it on the
linked services, and for a series the next episode in the corner. Exit (where
the cursor waits) and Back leave it.

Pieces:
  * capture()   - while a video plays (credits_panel.watch, once per video): what
                  it is, its art and its next episode, read while the player has them
  * note()      - companion.MultiReporter at stop / end: the services told, and
                  what each answered at once
  * done()      - progress_push's worker: a queued push (Nuvio...) went through or gave up
  * maybe_show()- the watcher, a moment after the video stopped: the page, unless
                  another video plays, the next episode is on its way, or it is off
"""
import json
import threading
import time

import xbmc
import xbmcgui
from .homeui.rtl_lists import RtlWindow

SETTING = 'after_play_screen'
SERVICES = {'TraktReporter': 'Trakt', 'SimklReporter': 'Simkl', 'NuvioReporter': 'Nuvio',
            'PlexReporter': 'Plex', 'EmbyReporter': 'Emby / Jellyfin', 'SiloReporter': 'Silo',
            'UrlCompanionReporter': 'Server', 'MdblistReporter': 'MDBList'}
# progress_push job names -> the service they confirm
JOBS = {'nuvio': 'Nuvio', 'simkl': 'Simkl', 'simkl scrobble': 'Simkl', 'mdblist': 'MDBList', 'trakt': 'Trakt'}
STARS, SERVICE_LIST, NEXT, EXIT, BAR = 400, 300, 500, 510, 200

_lock = threading.RLock()
_now = {'path': '', 'info': {}}          # what plays (capture)
_last = {}                                # the title that stopped (note)
_status = {}                              # service -> 'wait' / 'ok' / 'fail'


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] after play: %s' % msg, level)


def _t(ar, en):
    try:
        from .i18n import tr
        return tr(ar) if tr(ar) != ar else (ar if _arabic() else en)
    except Exception:
        return ar if _arabic() else en


def _arabic():
    try:
        return (xbmcgui.Window(10000).getProperty('dhs.s.lang') or '').startswith('arabic')
    except Exception:
        return True


def mode():
    """When the page comes: 'always', 'finished' (after the end only), 'stopped' (only
    when stopped before the end) or 'off' (Control Centre > Player)."""
    try:
        from . import ui_preferences
        value = str(ui_preferences.value(SETTING) or 'always').lower()
    except Exception:
        value = 'always'
    return {'true': 'always', 'false': 'off'}.get(value, value if value in ('always', 'finished', 'stopped', 'off') else 'always')


def enabled():
    return mode() != 'off'


def timeout():
    """Seconds before the page closes by itself (0: it stays until closed)."""
    try:
        from . import ui_preferences
        return max(0, int(ui_preferences.value('after_play_timeout') or 0))
    except Exception:
        return 0


def _info(label):
    try:
        return xbmc.getInfoLabel(label) or ''
    except Exception:
        return ''


# ------------------------------------------------------------------ while it plays
def capture(path):
    """Once per video, while it plays: its names, art and next episode."""
    with _lock:
        if _now['path'] == path:
            return
        _now['path'] = path
        _now['info'] = {}

    def read():
        info = {'fanart': _info('Player.Art(fanart)') or _info('Player.Art(landscape)'),
                'logo': _info('Player.Art(clearlogo)') or _info('Player.Art(tvshow.clearlogo)'),
                'thumb': _info('Player.Art(thumb)')}
        try:
            from .skinui import osd
            playing = osd._playing() or {}
            q = playing.get('q') or {}
            info.update({'title': q.get('title') or _info('VideoPlayer.TVShowTitle') or _info('Player.Title'),
                         'series': bool(playing.get('series')), 'season': playing.get('season', -1),
                         'episode': playing.get('episode', -1), 'q': q})
            if playing.get('series'):
                nxt = osd._next_item() or {}
                if nxt.get('path'):
                    art = nxt.get('art') or {}
                    info['next'] = {'path': nxt['path'], 'title': nxt.get('title') or '',
                                    'season': nxt.get('season') or 0, 'episode': nxt.get('episode') or 0,
                                    'thumb': art.get('thumb') or art.get('landscape') or art.get('fanart') or ''}
        except Exception as exc:
            _log('capture: %s' % exc, xbmc.LOGDEBUG)
        with _lock:
            if _now['path'] == path:
                _now['info'] = info
    threading.Thread(target=read, name='dexhub-after-capture', daemon=True).start()


# ------------------------------------------------------------------ at stop
def _trakt_unsaved():
    """v5.10.673: Trakt gave no answer for this stop. A linked Trakt that refused it or could not
    be reached is shown as not saved (it was left out, so the page looked as if Trakt had never
    been meant); one that had the watch already is saved; an unlinked one stays out."""
    try:
        from . import trakt
        state = trakt.last_scrobble()
    except Exception:
        state = ''
    if state == 'has':
        return 'ok'
    return 'fail' if state == 'failed' or state.startswith('paused') else 'skip'


def note(reporters, results, ctx, position_ms, ended=False):
    """companion.MultiReporter: the services this stop went to, and their answers."""
    try:
        ctx = dict(ctx or {})
        duration = float(ctx.get('duration_ms') or 0)
        with _lock:
            _status.clear()
            for reporter, result in zip(reporters, results):
                name = SERVICES.get(reporter.__class__.__name__)
                if not name:
                    continue
                if name in ('Nuvio', 'Simkl'):
                    # queued pushes: progress_push's worker says how they went
                    _status[name] = 'wait' if result else _status.get(name, 'skip')
                elif name == 'Trakt' and result in (None, False):
                    _status[name] = _trakt_unsaved()
                else:
                    _status[name] = 'ok' if result not in (None, False) else 'skip'
            for name in [n for n, s in _status.items() if s == 'skip']:
                _status.pop(name, None)
            _last.clear()
            _last.update({'at': time.time(), 'ctx': ctx, 'position_ms': float(position_ms or 0),
                          'duration_ms': duration, 'ended': bool(ended), 'info': dict(_now['info'])})
    except Exception as exc:
        _log('note: %s' % exc, xbmc.LOGDEBUG)


def done(job, ok):
    """progress_push: a queued push went through (ok) or gave up."""
    name = JOBS.get(str(job or '').lower())
    if not name:
        return
    with _lock:
        if name in _status or _last:
            _status[name] = 'ok' if ok else 'fail'


# ------------------------------------------------------------------ the page
def maybe_show():
    """The watcher, once the video stopped: the page when it is wanted."""
    with _lock:
        last = dict(_last)
    if not last or time.time() - last.get('at', 0) > 20 or not enabled():
        return False
    ctx = last.get('ctx') or {}
    if ctx.get('iptv') or not any(ctx.get(k) for k in ('canonical_id', 'imdb_id', 'tmdb_id')):
        return False
    duration, position = last.get('duration_ms') or 0, last.get('position_ms') or 0
    if duration < 600000 or (position < 60000 and not last.get('ended')):
        return False
    finished = bool(last.get('ended')) or position >= duration * 0.9
    when = mode()
    if (when == 'finished' and not finished) or (when == 'stopped' and finished):
        return False
    home = xbmcgui.Window(10000)
    # the next episode is on its way (the player's Next, the end panel), or another video plays
    if home.getProperty('dhs.loading.owner') or xbmc.Player().isPlaying():
        return False
    if xbmc.getCondVisibility('System.HasModalDialog | Window.IsActive(fullscreenvideo)'):
        return False
    with _lock:
        _last.clear()
    threading.Thread(target=_show, args=(last,), name='dexhub-after-play', daemon=True).start()
    return True


def _minutes(ms):
    m = int(round(ms / 60000.0))
    if m >= 60:
        return _t('%dس %dد', '%dh %dm') % (m // 60, m % 60)
    return _t('%d د', '%d min') % m


def _show(last):
    import xbmcaddon
    path = xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path')
    try:
        from .homeui import ui_size
        name = ui_size.xml('dexhub_afterplay.xml')
    except Exception:
        name = 'dexhub_afterplay.xml'
    window = AfterPlay(name, path, 'Default', '1080i', last=last)
    window.doModal()
    nxt = window.play_next
    del window
    if nxt:
        try:
            from .skinui import osd
            osd.waiting_page(nxt.get('thumb') or '', (last.get('info') or {}).get('logo') or '',
                             (last.get('info') or {}).get('title') or '')
        except Exception:
            pass
        xbmc.executebuiltin('RunPlugin("%s")' % nxt['path'].replace('"', '%22'))


class AfterPlay(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(AfterPlay, self).__init__(*args)
        self.last = kwargs.get('last') or {}
        self.play_next = None
        self.closed = False
        self.work = None
        self.touched = False

    # -- filling
    def onInit(self):
        last, info = self.last, self.last.get('info') or {}
        ctx = last.get('ctx') or {}
        duration, position = float(last.get('duration_ms') or 0), float(last.get('position_ms') or 0)
        series = bool(info.get('series')) or str(ctx.get('media_type') or '').lower() in ('series', 'episode', 'tv')
        finished = last.get('ended') or (duration and position >= duration * 0.9)
        title = info.get('title') or ctx.get('show_title') or ctx.get('title') or ''
        season, episode = info.get('season', ctx.get('season')), info.get('episode', ctx.get('episode'))
        sub = ''
        try:
            if series and int(season) >= 0 and int(episode) > 0:
                sub = _t('الموسم %d · الحلقة %d', 'Season %d · Episode %d') % (int(season), int(episode))
        except Exception:
            pass
        if finished:
            line = _t('خلصت الحلقة', 'You finished the episode') if series else _t('خلصت الفيلم', 'You finished the film')
            line2 = ''
            pct = 100
        else:
            left = max(0.0, duration - position)
            pct = int(position * 100 / duration) if duration else 0
            line = _t('وقفت عند %s', 'You stopped at %s') % _minutes(position)
            line2 = _t('باقي %s · %d%% منها', '%s to go · %d%% left') % (_minutes(left), 100 - pct)
        for key, value in (('ap.fanart', info.get('fanart') or ''), ('ap.logo', info.get('logo') or ''),
                           ('ap.title', title), ('ap.sub', sub), ('ap.line', line), ('ap.line2', line2),
                           ('ap.saved', _t('انحفظت مشاهدتك في', 'Your watch was saved to')),
                           ('ap.rate', _t('قيّمه', 'Rate it')), ('ap.exit', _t('خروج', 'Exit'))):
            self.setProperty(key, value)
        try:
            self.getControl(BAR).setPercent(pct)
        except Exception:
            pass
        nxt = info.get('next') or {}
        if series and nxt.get('path'):
            self.setProperty('ap.next', '1')
            self.setProperty('ap.next.head', _t('الحلقة التالية', 'Next episode'))
            self.setProperty('ap.next.thumb', nxt.get('thumb') or info.get('fanart') or '')
            code = 'S%d:E%d' % (int(nxt.get('season') or 0), int(nxt.get('episode') or 0))
            self.setProperty('ap.next.title', ('%s  ·  %s' % (code, nxt['title'])) if nxt.get('title') else code)
        self._fill_stars()
        self._fill_services()
        threading.Thread(target=self._follow, name='dexhub-after-follow', daemon=True).start()
        seconds = timeout()
        _log('after-play: on (closes by itself after %ss)' % (seconds or 'no'))
        if seconds:
            threading.Thread(target=self._count, args=(seconds,), name='dexhub-after-count', daemon=True).start()
        try:
            self.setFocusId(EXIT)
        except Exception:
            pass

    def _fill_stars(self):
        try:
            from . import tracking
            services = tracking.linked_services()
        except Exception:
            services = []
        if not services:
            return
        self.setProperty('ap.stars', '1')
        items = []
        for n in range(1, 11):
            li = xbmcgui.ListItem(label=str(n))
            items.append(li)
        try:
            self.getControl(STARS).addItems(items)
        except Exception:
            pass

    def _fill_services(self):
        with _lock:
            status = dict(_status)
        try:
            control = self.getControl(SERVICE_LIST)
        except Exception:
            return
        control.reset()
        words = {'ok': _t('انحفظ', 'Saved'), 'wait': _t('يرسل…', 'Sending…'), 'fail': _t('ما انحفظ', 'Not saved')}
        items = []
        for name in sorted(status, key=lambda n: ('Nuvio', 'Trakt', 'Simkl', 'MDBList').index(n)
                           if n in ('Nuvio', 'Trakt', 'Simkl', 'MDBList') else 9):
            li = xbmcgui.ListItem(label=name, label2=words.get(status[name], ''))
            li.setProperty('status', status[name])
            items.append(li)
        control.addItems(items)
        self.setProperty('ap.services', '1' if items else '')

    def _follow(self):
        """The services' ticks come in one by one."""
        monitor = xbmc.Monitor()
        seen = None
        end = time.time() + 45
        while not self.closed and time.time() < end and not monitor.abortRequested():
            with _lock:
                now = dict(_status)
            if now != seen:
                seen = now
                try:
                    self._fill_services()
                except Exception:
                    pass
            if seen and 'wait' not in seen.values():
                return
            if monitor.waitForAbort(0.4):
                return

    def _count(self, seconds):
        """The page closes by itself after the chosen time; a key pressed on it stops that."""
        monitor = xbmc.Monitor()
        for left in range(seconds, 0, -1):
            if self.closed or self.touched:
                self.setProperty('ap.count', '')
                return
            self.setProperty('ap.count', _t('تختفي خلال %d ث', 'Closes in %d s') % left)
            if monitor.waitForAbort(1.0):
                return
        if not self.closed and not self.touched:
            self._close()

    # -- actions
    def onClick(self, control_id):
        if control_id == EXIT:
            self._close()
        elif control_id == NEXT:
            self.play_next = (self.last.get('info') or {}).get('next')
            self._close()
        elif control_id == STARS:
            try:
                score = self.getControl(STARS).getSelectedPosition() + 1
            except Exception:
                return
            self._rate(score)

    def onAction(self, action):
        if action.getId() in (9, 10, 18, 92, 216, 247, 257, 275, 61448, 61467):
            self._close()
            return
        if action.getId() not in (0, 107, 999):          # a mouse moving over it is not a key pressed
            if not self.touched:
                _log('after-play: a key (%d) stops the countdown' % action.getId())
            self.touched = True

    def _close(self):
        self.closed = True
        self.close()

    def _rate(self, score):
        try:
            from . import tracking
            ctx = self.last.get('ctx') or {}
            info = self.last.get('info') or {}
            series = bool(info.get('series')) or str(ctx.get('media_type') or '').lower() in ('series', 'episode', 'tv')
            if series:
                work = tracking.Work('series', canonical=str(ctx.get('canonical_id') or '').split(':')[0],
                                     tmdb=ctx.get('show_tmdb_id') or '', title=ctx.get('show_title') or info.get('title') or '')
            else:
                work = tracking.Work('movie', canonical=ctx.get('canonical_id') or '', tmdb=ctx.get('tmdb_id') or '',
                                     imdb=ctx.get('imdb_id') or '', title=ctx.get('title') or '',
                                     poster=ctx.get('poster') or '', year=ctx.get('year') or 0)
            done_list, _failed = tracking.set_score(work, score)
        except Exception as exc:
            _log('rate: %s' % exc, xbmc.LOGWARNING)
            done_list = []
        if done_list:
            self.setProperty('ap.rated', _t('قيّمته %d · %s', 'Rated %d · %s') % (score, ' · '.join(done_list)))
        else:
            self.setProperty('ap.rated', _t('ما قدرنا نحفظ التقييم', 'The rating was not saved'))


def last_json():
    """For a probe: the stop noted last."""
    with _lock:
        return json.dumps({'last': {k: v for k, v in _last.items() if k != 'ctx'}, 'status': _status}, default=str)
