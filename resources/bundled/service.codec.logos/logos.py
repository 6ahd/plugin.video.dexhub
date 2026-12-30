# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 U3knOwn (TinyPPI codec-logo splash: layout, sizes, DV layer logic)
# Copyright (c) 2026 Frodo19 (this add-on: steel frame, settings, adaptation)
#
# Derived from the codec-logo splash of the TinyPPI add-on
# (https://github.com/CE-Repo/script.tinyppi, ui/splash_panel.py and ui/splash_logos.py),
# modified: reimplemented as a standalone add-on (own name and artwork), plain ControlImage
# panel for every skin, steel-frame look, own settings. Last changed 2026-12-19.
# Changed for Dex Hub, 2026-12-30 (1.0.4.1): dv_layer no longer reads ListItem.HdrDetail.
"""Codec-logo overlay: video + audio format logos with a Dolby Vision layer badge.

Shown on the fullscreen video window for a few seconds when playback starts and/or while the video OSD
is open. Logos are plain ControlImages added to window 12005, so it works with every skin and needs no
skin edits. Wiring comes from Kodi's own info labels (output HDR type, source HDR type, audio codec) and
the DV.* window properties of the PlayerProcessInfo panel (FEL / MEL), when the build fills them.
"""
import os
import threading
import time

import xbmc
import xbmcaddon
import xbmcgui

import lib
import imax_badge
import xbmcvfs

FULLSCREEN = 12005
HOME = 10000
PROP = 'phenix.codec.active'
VISIBLE = 'String.IsEqual(Window(Home).Property(%s),%%s)' % PROP
CHECK = 'hades.check.running'  # the Hades core publishes hades.* (DV layers) only while this is set

LOGO_DIR = os.path.join(lib.ROOT, 'logos')

VIDEO_LOGO = {
    'dolbyvision': 'Dolby_Vision.png',
    'hdr10plus': 'HDR10Plus.png',
    'hlg': 'HLG.png',
    'hdr10': 'HDR10.png',
    'sdr': 'SDR.png',
}

AUDIO_LOGO = {
    'aac': 'AAC.png', 'aac_latm': 'AAC_LATM.png', 'aac_lc': 'AAC-LC.png', 'he_aac': 'HE-AAC.png',
    'he_aac_v2': 'HE_AAC_v2.png', 'aac_ssr': 'AAC_SSR.png', 'aac_ltp': 'AAC_LTP.png',
    'ac3': 'Dolby_Digital.png', 'dolbydigital': 'Dolby_Digital.png',
    'eac3': 'Dolby_Digital_Plus.png', 'eac3_ddp_atmos': 'Dolby_Digital_Plus_Atmos.png',
    'truehd': 'Dolby_TrueHD.png', 'truehd_atmos': 'Dolby_TrueHD_Atmos.png',
    'dca': 'DTS.png', 'dts': 'DTS.png', 'dts_96_24': 'DTS-96-24.png', 'dts_es': 'DTS-ES.png',
    'dts_express': 'DTS-Express.png', 'dtshd': 'DTS-HD-MA.png', 'dtshd_ma': 'DTS-HD-MA.png',
    'dtshd_hra': 'DTS-HD-HRA.png', 'dtshd_ma_x': 'DTSX.png', 'dtshd_ma_x_imax': 'IMAX.png',
    'flac': 'FLAC.png', 'pcm': 'PCM.png', 'pcm_bluray': 'PCM.png', 'pcm_s16le': 'PCM.png',
    'pcm_s24le': 'PCM.png', 'mp1': 'MP1.png', 'mp2': 'MP2.png', 'mp3': 'MP3.png',
    'mp3float': 'MP3.png', 'ogg': 'OGG.png', 'opus': 'OPUS.png', 'vorbis': 'VORBIS.png',
}

POLL = 0.1
SETTLE = 0.3          # the output must be unchanged this long before anything is drawn
SETTLE_SDR_LIMIT = 1.5  # HDR/DV source shown as SDR output gets this long to change

_lock = threading.Lock()
_token = 0
_thread = None
_controls = []
_owner = None


def _log(msg, level=xbmc.LOGINFO):
    lib.log('logos: ' + msg, level)


def _info(label):
    return (xbmc.getInfoLabel(label) or '').strip()



def _stream_video():
    """Video stream details of the playing item (Kodi's own library data), {} when there are none."""
    try:
        import json
        r = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Player.GetItem',
            'params': {'playerid': 1, 'properties': ['streamdetails']}})))
        v = (((r.get('result') or {}).get('item') or {}).get('streamdetails') or {}).get('video') or []
        return v[0] if v else {}
    except Exception as e:  # noqa: BLE001
        _log('stream details error: %s' % e, xbmc.LOGWARNING)
        return {}


def library_hdrdetail():
    """Dolby Vision detail from the library data of the playing film, e.g. '7FEL', '7MEL', '8.1', '5'."""
    return str(_stream_video().get('hdrdetail') or '').strip()


def panel_layer():
    """fel / mel / '' from the DV.* properties of the PlayerProcessInfo panel (valid only while it is open)."""
    text = ' '.join([
        _info('Window(playerprocessinfo).Property(DV.ProfileDetail)'),
        _info('Window(playerprocessinfo).Property(DV.Layers)'),
        _info('Window(playerprocessinfo).Property(DV.Enhanced)'),
    ])
    return _layer_of(text)


def _layer_of(text):
    text = (text or '').upper()
    if 'FEL' in text:
        return 'fel'
    if 'MEL' in text:
        return 'mel'
    return ''


def _norm_hdr(value):
    v = (value or '').lower().replace('+', 'plus').replace(' ', '')
    if v in ('dolbyvision', 'hdr10plus', 'hlg', 'hdr10', 'sdr'):
        return v
    return ''


def output_token():
    """HDR type of the video output; falls back to the source while Kodi has not reported one."""
    out = _norm_hdr(_info('Player.Process(videooutputhdrtype)'))
    if out:
        return out
    return _norm_hdr(_info('VideoPlayer.HdrType')) or 'sdr'


def source_token():
    return _norm_hdr(_info('VideoPlayer.HdrType'))


def audio_logo():
    """Audio logo of the stream that is playing, from Kodi's own codec label (the same one the skin uses).
    The file name is deliberately not consulted: release names often claim Atmos / DTS:X that is not in the stream."""
    codec = _info('VideoPlayer.AudioCodec').lower()
    return codec, AUDIO_LOGO.get(codec, '')


def dv_layer(out, src, detail='', latched=''):
    """fel / mel / other for a Dolby Vision output, '' otherwise.
    Sources in order: Hades core property, the library data of the film (*detail*), Kodi's own labels, and the
    CB1 panel data (*latched*: read while the panel was open during this playback, never stale from an earlier film)."""
    if out != 'dolbyvision':
        return ''
    if src != 'dolbyvision':
        return 'other'
    layers = _info('Window(Home).Property(hades.dv.layers)').upper()   # Hades core: FEL, FELGAP, MEL, MELSKIP, BL
    if layers:
        return _layer_of(layers) or 'other'
    # Not ListItem.*: it asks the window in front for its focused control ten times a second, and Kodi crashed when a
    # dialog was being cleared at that moment (30 Dec 2026). It was the item under the cursor, not the film, anyway.
    for text in (detail, _info('VideoPlayer.HdrDetail')):
        found = _layer_of(text)
        if found:
            return found
    return latched or 'other'


class Cfg:
    """One mode's settings: prefix 'ls_' (playback start) or 'lo_' (video OSD)."""

    def __init__(self, addon, pre):
        def b(k, d):
            v = addon.getSetting(pre + k)
            return d if v == '' else v == 'true'

        def i(k, d):
            try:
                return int(float(addon.getSetting(pre + k)))
            except ValueError:
                return d

        def c(k, d, alpha=None):
            v = lib._hex(addon.getSetting(pre + k + '_color')) or d
            if len(v) == 8:
                return v
            a = 100 if alpha is None else i(alpha, 100)
            return '%02X%s' % (round(min(100, max(0, a)) * 255 / 100), v)

        self.compact = b("compact", True)
        self.osd = pre == "lo_"
        self.video = b('video', True)
        self.imax = b('imax', True)
        self.audio = b('audio', True)
        self.badge = b('badge', True)
        self.audio_first = i('order', 0) == 1
        dx, dy = (3, 96) if pre == 'ls_' else (97, 6)
        self.x = min(100, max(0, i('x', dx)))
        self.y = min(100, max(0, i('y', dy)))
        self.pad = min(200, max(0, i('pad', 60))) / 100.0
        self.steel = i('bgstyle', 0) == 1
        self.scale = min(200, max(50, i('scale', 100))) / 100.0
        self.bg = c('bg', '101518', 'bg_alpha')
        self.video_c = c('video', 'EEF2F3', 'video_alpha')
        self.audio_c = c('audio', 'EEF2F3', 'audio_alpha')
        self.pill = {'fel': c('fel', '65E18D'), 'mel': c('mel', 'FF9F43'), 'other': c('other', 'EEF2F3')}


def _img(x, y, w, h, name, colour, keep=True):
    return xbmcgui.ControlImage(int(x), int(y), max(1, int(w)), max(1, int(h)),
                                os.path.join(LOGO_DIR, name),
                                aspectRatio=2 if keep else 0, colorDiffuse=colour)


def _position(cfg, sw, sh, pw, ph):
    inset, edge = sh * 0.0325, 35
    px = inset + max(0, sw - pw - inset - edge) * cfg.x // 100
    py = inset + max(0, sh - ph - inset - edge) * cfg.y // 100
    if cfg.osd and px + pw > sw * 0.84:
        py = max(py, sh * 0.09)
    return px, py


def _build_plain(rows, layer, cfg, sw, sh, k):
    box_w, box_h = sw * 0.09 * k, sh * 0.055 * k
    gap = sh * 0.02 * k
    pad_x, pad_y = sw * 0.012 * k * cfg.pad, sh * 0.02 * k * cfg.pad
    n = len(rows)
    pw = box_w + 2 * pad_x
    ph = n * box_h + (n - 1) * gap + 2 * pad_y
    if rows[-1][0] == 'video' and cfg.badge and layer in cfg.pill:
        ph += max(0, box_h * .25 - pad_y)
    px, py = _position(cfg, sw, sh, pw, ph)
    out = [_img(px, py, pw, ph, 'panel2.png' if n >= 2 else 'panel1.png', cfg.bg, keep=False)]
    for idx, (kind, logo) in enumerate(rows):
        y = py + pad_y + idx * (box_h + gap)
        out.append(_img(px + pad_x, y, box_w, box_h, logo, cfg.audio_c if kind == 'audio' else cfg.video_c))
        if kind == 'video' and cfg.badge and layer in cfg.pill:
            pill_w, pill_h = box_w * 0.30, max(2, box_h * 0.15)
            out.append(_img(px + (pw - pill_w) / 2, y + box_h + box_h * 0.10, pill_w, pill_h,
                            'pill.png', cfg.pill[layer], keep=False))
    return out


# slots of steel.png (fractions of the square image): x, y, w, h; the divider line is at DIVIDER
STEEL_SLOTS = ((0.112, 0.105, 0.776, 0.355), (0.112, 0.515, 0.776, 0.340))
DIVIDER = 0.498


def _build_steel(rows, layer, cfg, sw, sh, k):
    """Keep the original steel slots and shift them under the IMAX header."""
    side = sw * 0.125 * k
    shift = 196 / 482 if len(rows) == 3 else 0
    height = side * (1 + shift)
    px, py = _position(cfg, sw, sh, side, height)
    frame = 'steel3.png' if shift else 'steel.png'
    out = [_img(px, py, side, height, frame, cfg.bg[:2] + 'FFFFFF', keep=False)]
    mx, my = 0.05 * cfg.pad, 0.08 * cfg.pad
    pill = None
    for idx, (kind, logo) in enumerate(rows):
        fx, fy, fw, fh = STEEL_SLOTS[max(0, idx - 1) if shift else idx]
        if idx:
            fy += shift
        if kind == 'imax':
            fx, fw = .15, .70
        sx, sy, swd, sht = px + fx * side, py + fy * side, fw * side, fh * side
        out.append(_img(sx + swd * mx, sy + sht * my, swd * (1 - 2 * mx), sht * (1 - 2 * my), logo,
                        cfg.audio_c if kind == 'audio' else cfg.video_c))
        if kind == 'video' and cfg.badge and layer in cfg.pill:
            pill = layer
    if pill:
        pill_w, pill_h = side * 0.34, max(6, side * 0.06)
        out.append(_img(px + (side - pill_w) / 2, py + (DIVIDER + shift) * side - pill_h / 2, pill_w, pill_h,
                        'pill.png', cfg.pill[pill], keep=False))
    return out


def _strip(rows, layer, cfg, sw, sh):
    # Each cell has the same width, independent of IMAX and audio availability.
    n = len(rows)
    cell = min(sw, sh * 16 / 9) * 0.053 * cfg.scale
    width, height = n * cell, cell * 116 / 220
    x, y = _position(cfg, sw, sh, width, height)
    opacity = int(cfg.bg[:2], 16)
    controls = [
        _img(x, y, width, height, 'strip-fill-%d.png' % n, cfg.bg, False),
        _img(x, y, width, height, 'strip-edge-%d.png' % n,
             '%02XC6CED2' % round(opacity * .46), False)]
    pad = .055 + .075 * cfg.pad
    for i, (kind, logo) in enumerate(rows):
        mid = x + (i + .5) * cell
        colour = cfg.audio_c if kind == 'audio' else cfg.video_c
        iw = cell * (1 - 2 * pad)
        controls.append(_img(mid - iw / 2, y + height * .12, iw, height * .72,
                             logo, colour))
        if kind == 'video' and cfg.badge and layer in cfg.pill:
            ph = max(2, cell * .055)
            controls.append(_img(mid - cell * .17, y + height - ph,
                                 cell * .34, ph, 'pill.png', cfg.pill[layer], False))
    return controls


def build(state, cfg, sw, sh, key="preview"):
    """Controls for a state: (video logo, audio logo, layer); returns the control list."""
    video, audio, layer = state[0], state[1], state[2]
    rows = []
    if cfg.video and video:
        rows.append(('video', video))
    if cfg.audio and audio:
        rows.append(('audio', audio))
    if not rows:
        return []
    if cfg.audio_first:
        rows.reverse()

    badge = state[3] if len(state)>3 and cfg.imax and cfg.video and not (cfg.audio and audio=='IMAX.png') else ''
    if badge:
        rows.insert(0, ('imax', badge))
    k = 0.95 * cfg.scale
    if cfg.compact:
        out = _strip(rows, layer, cfg, sw, sh)
    elif cfg.steel and len(rows) >= 2:
        ratio = 678 / 482 if len(rows) == 3 else 1
        k = min(k, (sh * .91 - 35) / (sw * .125 * ratio))
        out = _build_steel(rows, layer, cfg, sw, sh, k)
    else:
        out = _build_plain(rows, layer, cfg, sw, sh, k)
    for c in out:
        if not cfg.osd:
            c.setAnimations([
                ('Visible', 'effect=fade start=0 end=100 time=350 tween=cubic easing=inout'),
                ('Hidden', 'effect=fade start=100 end=0 time=150'),
            ])
        c.setVisibleCondition((VISIBLE % key) + (' + Window.IsVisible(videoosd)' if cfg.osd
                                         else ' + !Window.IsVisible(videoosd)'), False)
    return out


def _remove(win):
    global _controls, _owner
    if _controls:
        if _owner is not None:
            win = _owner
        try:
            win.removeControls(_controls)
        except Exception as e:
            _log('remove error: %s (removing one by one)' % e, xbmc.LOGWARNING)
            for c in _controls:   # a leftover image would stay on the video and stack with the next one
                try:
                    win.removeControl(c)
                except Exception:  # noqa: BLE001
                    pass
        _controls = []
        _owner = None


def _hide(home, win, fade=True):
    """Take the panel off the window (after a short fade unless *fade* is False)."""
    home.clearProperty(PROP)
    if _controls:
        if fade:
            xbmc.sleep(150)
        with _lock:
            _remove(win)


def _release_check(home):
    # the window add-on of Hades keeps the property itself while it is installed
    if not xbmc.getCondVisibility('System.AddonIsEnabled(script.hades.ppi.window)'):
        home.clearProperty(CHECK)


def _attach(win, mode, state, cfg, key):
    global _owner
    targets = [win]
    if mode == 'osd' and xbmc.getCondVisibility('Window.IsActive(videoosd)'):
        # A video skin may dim everything drawn on the underlying video window.
        try:
            dialog = xbmcgui.getCurrentWindowDialogId()
            if dialog > 0 and xbmc.getCondVisibility('Window.IsActive(%d)' % dialog):
                targets.insert(0, xbmcgui.Window(dialog))
        except Exception:
            pass
    for target in targets:
        try:
            sw, sh = target.getWidth(), target.getHeight()
            if sw < 640 or sh < 480:
                sw, sh = xbmcgui.getScreenWidth(), xbmcgui.getScreenHeight()
            visible_key = key + ('d' if target is not win else 'v')
            ctrls = build(state, cfg, sw, sh, visible_key)
            if ctrls:
                _owner = target
                _controls.extend(ctrls)
                target.addControls(ctrls)
            return visible_key
        except Exception:
            _remove(target)
            if target is win:
                raise
            _log('OSD unavailable, using video window', xbmc.LOGWARNING)


def _run(token, player):
    import uuid
    session = uuid.uuid4().hex
    generation = 0
    home = xbmcgui.Window(HOME)
    win = xbmcgui.Window(FULLSCREEN)
    addon = xbmcaddon.Addon(lib.ID)
    start_on = addon.getSetting('logos_start') == 'true'
    osd_on = addon.getSetting('logos_osd') == 'true'
    if not (start_on or osd_on):
        return
    try:
        seconds = max(1, int(float(addon.getSetting('logos_seconds') or 10)))
    except ValueError:
        seconds = 10
    cfgs = {'start': Cfg(addon, 'ls_'), 'osd': Cfg(addon, 'lo_')}
    with _lock:
        _remove(win)   # leftovers of an earlier run (e.g. a restart during the same playback) would stack with the new ones
    home.clearProperty('codeclogo.show')
    home.clearProperty(PROP)
    home.setProperty(CHECK, '1')   # Hades only: makes its core publish hades.dv.layers
    titles = imax_badge.title_list(lib.ROOT, xbmcvfs.translatePath(addon.getAddonInfo('profile')),
                                   addon.getSetting('imax_titles') == 'true')
    film, next_check = '', 0
    t0 = time.time()
    last = None
    stable = t0
    shown_since = None
    shown_film = False
    shown_video = None
    cur = None  # (mode, state) the controls on the window were built for
    detail, tries, last_try, latched = '', 0, 0.0, ''
    try:
        while token == _token and not xbmc.Monitor().abortRequested():
            if not player.isPlayingVideo():
                break
            out, src = output_token(), source_token()
            try:
                has_audio = bool(_info('VideoPlayer.AudioCodec')) or bool(player.getAvailableAudioStreams())
            except RuntimeError:
                break
            codec, alogo = audio_logo()
            now = time.time()
            if src == 'dolbyvision':
                if not detail and tries < 20 and now - last_try >= 1.0:   # the library data may arrive a moment late
                    detail, tries, last_try = library_hdrdetail(), tries + 1, now
                if xbmc.getCondVisibility('Window.IsActive(playerprocessinfo)'):
                    latched = panel_layer() or latched
            if now >= next_check:
                next_check = now + (0.5 if now-t0 < 10 else 2)
                film = imax_badge.current(player, _info, titles) or film
            # The supplied DTS:X IMAX asset already includes the Enhanced mark.
            badge = film
            state = (VIDEO_LOGO.get(out, 'SDR.png'), alogo if has_audio else '', dv_layer(out, src, detail, latched), badge)
            if (state, codec) != last:
                last = (state, codec)
                stable = now
            settled = now - stable >= SETTLE
            if out == 'sdr' and src in ('hdr10', 'hdr10plus', 'hlg', 'dolbyvision') and now - t0 < SETTLE_SDR_LIMIT:
                settled = False
            fs = xbmc.getCondVisibility('Window.IsActive(fullscreenvideo) | Window.IsVisible(videoosd)')
            in_osd = osd_on and fs and xbmc.getCondVisibility('Window.IsVisible(videoosd)')
            if settled and start_on:
                # first display, and again whenever the picture mode changes during the film
                if shown_since is None or state[0] != shown_video or (state[3] and not shown_film):
                    shown_film = shown_film or bool(state[3])
                    shown_since, shown_video = now, state[0]
            in_start = (settled and start_on and fs and shown_since is not None
                        and now - shown_since < seconds and not xbmc.getCondVisibility('Window.IsVisible(videoosd)'))
            mode = 'osd' if in_osd else ('start' if in_start else '')
            if not mode:
                if cur is not None:
                    _hide(home, win, fade=cur[0] != 'osd')
                    cur = None
            elif mode == 'osd' or settled:
                if cur != (mode, state):
                    if cur is not None:
                        _hide(home, win, fade=False)
                    with _lock:
                        if token != _token:
                            break
                        generation += 1
                        key = _attach(win, mode, state, cfgs[mode], session + str(generation))
                        if _controls:
                            home.setProperty(PROP, key)
                    cur = (mode, state)
            xbmc.sleep(int(POLL * 1000))
    except Exception as e:
        _log('error: %s' % e, xbmc.LOGWARNING)
    finally:
        if token == _token:
            home.clearProperty(PROP)
            _release_check(home)
        with _lock:
            if token == _token or not _controls:
                _remove(win)


def start(player):
    """(Re)start the overlay for the playback that has just started."""
    global _token, _thread
    _token += 1
    token = _token
    a = xbmcaddon.Addon(lib.ID)
    if a.getSetting('logos_start') != 'true' and a.getSetting('logos_osd') != 'true':
        stop()
        return
    old = _thread
    if old is not None and old.is_alive():
        old.join(2.0)
    _thread = threading.Thread(target=_run, args=(token, player), daemon=True)
    _thread.start()


def stop():
    global _token
    _token += 1
    home = xbmcgui.Window(HOME)
    home.clearProperty(PROP)
    _release_check(home)
    with _lock:
        _remove(xbmcgui.Window(FULLSCREEN))
