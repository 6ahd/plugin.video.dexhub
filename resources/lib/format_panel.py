# -*- coding: utf-8 -*-
"""The format logos: what the film's picture and sound are (v5.10.676).

The looks: dark glass and silver ('silver', drawn by us, the user's wish of 25 Dec 2026), the user's own glass
badges ('line'), both in one row (format_row.py), and Codec Logos' steel frame ('codec', where it can be installed). Off unless chosen.
Setting format_show says where:
  info     the info page's head (skinui/playerinfo.header_logos, dh.ppi.fx.row / dh.ppi.cl.*)
  player   when a film starts: they slide in, stay format_time seconds and leave (skin.dexhub,
           tools/format_panel_xml.py, from Home properties dhs.fx.*). The steel frame is drawn there by Codec
           Logos itself (codec_logos.follow)
  both     the two; off (as it comes): nowhere
format_osd (off as it comes: the menu has its own badges by the seek bar) brings them, whatever the look, with
the player's menu too, under its clock.
format_place, format_size and format_time are for the start of a film: under the clock (as it comes) the time and
when the film ends come with them, where the player's menu has its clock.
"""
import threading
import time

import xbmc
import xbmcgui

PREFIX = 'dhs.fx.'
KEYS = ('format_show', 'format_style', 'format_imax', 'format_osd', 'format_place', 'format_size', 'format_time')
_STATE = {'token': 0, 'file': ''}
_LOCK = threading.Lock()


# ------------------------------------------------------------------ what plays
def layer(labels_of=xbmc.getInfoLabel):
    """Dolby Vision's layer: 'fel', 'mel' or ''. CB1, CoreELEC and Kodi 22 name it each in its own label."""
    text = ' '.join(labels_of(name) or '' for name in (
        'Player.Process(videodvlayers)', 'Player.Process(video.dovi.el.type)', 'Player.Process(amlogic.dv.el)',
        'VideoPlayer.HdrDetail')).upper()
    return 'fel' if 'FEL' in text else 'mel' if 'MEL' in text else ''


def shows(where):
    """Whether the logos are chosen for 'info' or 'player'."""
    from .ui_preferences import value
    return value('format_show') in (where, 'both')


def with_menu():
    """Whether they come with the player's menu too."""
    from .ui_preferences import value
    return value('format_osd') == 'true' and value('format_show') != 'off'


def style():
    """The look in use; Codec Logos only where it is there."""
    from .ui_preferences import value
    chosen = value('format_style')
    if chosen == 'codec':
        from . import codec_logos
        if not codec_logos.enabled():
            return 'silver'
    return chosen


# ------------------------------------------------------------------ the player
def _put(win, name, value):
    if win.getProperty(PREFIX + name) != value:
        if value:
            win.setProperty(PREFIX + name, value)
        else:
            win.clearProperty(PREFIX + name)


def clear():
    win = xbmcgui.Window(10000)
    for name in ('on', 'row'):
        win.clearProperty(PREFIX + name)


def _why_not():
    if xbmc.getSkinDir() not in ('skin.dexhub', 'skin.dexhub.tvos'):
        return 'another skin'
    if not shows('player') and not with_menu():
        return 'off'
    if style() == 'codec':
        return 'drawn by Codec Logos'
    if not xbmc.getCondVisibility('Player.HasVideo'):
        return 'no video'
    from .trailer_mark import playing_is_trailer
    if playing_is_trailer():
        return 'a trailer'
    if 'youtube' in (xbmc.getInfoLabel('Player.FilenameAndPath') or '').lower():
        return 'a YouTube video'
    return ''


def publish():
    """What plays now, for the skin; True when there is something to show."""
    win = xbmcgui.Window(10000)
    if _why_not():
        clear()
        return False
    from . import format_row
    row = format_row.picture(format_row.short(format_row.keys(stereo=bool(xbmc.getCondVisibility('VideoPlayer.IsStereoscopic')))), style())
    if not row:
        return False
    _put(win, 'row', row)
    return True


def start():
    """A film started or its streams changed: once a file for the seconds at the start; a change
    of the sound track only brings what it says up to date."""
    try:
        name = xbmc.getInfoLabel('Player.FilenameAndPath') or ''
        with _LOCK:
            again = bool(name) and name == _STATE['file']
            _STATE['file'] = name
            if not again:
                _STATE['token'] += 1
            token = _STATE['token']
        threading.Thread(target=_run, args=(token, again), name='DexHubFormatPanel', daemon=True).start()
    except Exception as exc:
        xbmc.log('[DexHub] format panel: %s' % exc, xbmc.LOGWARNING)


def _run(token, again):
    monitor, player = xbmc.Monitor(), xbmc.Player()

    def over():
        return token != _STATE['token'] or not player.isPlayingVideo() or monitor.abortRequested()
    try:
        from .ui_preferences import value
        # once the picture runs: its labels fill in then (a display that changes its rate is black before)
        first, deadline = None, time.monotonic() + 40
        while time.monotonic() < deadline:
            if over():
                return
            at = player.getTime()
            first = at if first is None or at < first else first
            if at - first >= (0.5 if again else 1.5):
                break
            if monitor.waitForAbort(0.4):
                return
        shown = publish()
        # Dolby Vision's layer and the sound's Atmos can arrive a little later
        begin = not again and shown and shows('player')
        win = xbmcgui.Window(10000)
        if begin and not over():
            win.setProperty(PREFIX + 'on', '1')
        until = time.monotonic() + (float(value('format_time') or 6) if begin else 6.0)
        while time.monotonic() < until and not over():
            if monitor.waitForAbort(1):
                return
            if not over():
                publish()
        if begin and token == _STATE['token']:
            win.clearProperty(PREFIX + 'on')
    except Exception as exc:
        xbmc.log('[DexHub] format panel: %s' % exc, xbmc.LOGDEBUG)


def stopped():
    with _LOCK:
        _STATE['token'] += 1
        _STATE['file'] = ''
    clear()


def sides(when):
    """The top side the panel takes, for the rating card to step aside (player_capsule._place)."""
    try:
        from .ui_preferences import value
        if _why_not():
            return set()
        if when == 'ok':                 # the card comes with the menu: the logos stand under its clock
            return {'right'} if with_menu() else set()
        if not shows('player'):
            return {'right'} if with_menu() and when == 'both' else set()
        # the row is long: from a corner it reaches the middle
        return {'clock': {'right'}, 'top_right': {'right', 'center'}, 'top_left': {'left', 'center'}, 'top_center': {'center'}}.get(value('format_place'), set())
    except Exception:
        return set()


# ------------------------------------------------------------------ the setting
def after_write(key, value):
    """A choice was written (the control centre, the phone page): the look and Codec Logos follow it."""
    if key not in KEYS:
        return
    try:
        from . import codec_logos
        from .ui_preferences import value as now
        if key in ('format_show', 'format_style') and now('format_style') == 'codec' and now('format_show') != 'off' and codec_logos.old():
            threading.Thread(target=_fetch_codec, name='DexHubCodecLogos', daemon=True).start()
        # v5.10.681: while our logos are off, only turning them off rests Codec Logos: any other choice here silenced
        # one that the viewer had at work by itself
        if key == 'format_show' or now('format_show') != 'off':
            codec_logos.follow()
    except Exception as exc:
        xbmc.log('[DexHub] format panel: %s' % exc, xbmc.LOGWARNING)
    if xbmc.getCondVisibility('Player.HasVideo'):
        publish()
    else:
        clear()


def _fetch_codec():
    """Codec Logos chosen and not there, or an older one: installed from the copy in Dex Hub, on the systems it is for."""
    from . import codec_logos
    from .i18n import is_english
    english = is_english()
    say = lambda text: xbmcgui.Dialog().notification('Codec Logos', text, time=5000, sound=False)
    if not codec_logos._elec():
        say('For LibreELEC and CoreELEC only: the glass row stays' if english else 'لـLibreELEC وCoreELEC بس، ويظل صف الشعارات الزجاجي')
        return
    say('Installing…' if english else 'جاري التثبيت…')
    if codec_logos.install():
        codec_logos.follow()
        say('Installed' if english else 'تثبتت')
    else:
        say('Could not install: the glass row stays' if english else 'ما تثبتت، ويظل صف الشعارات الزجاجي')
