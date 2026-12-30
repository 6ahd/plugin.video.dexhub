# -*- coding: utf-8 -*-
"""Codec Logos (service.codec.logos, Frodo19) beside Dex Hub (v5.10.675).

A service add-on of its own for LibreELEC x86 (the CB1 and Hades builds): while a video plays it
draws the picture format (SDR, HDR10, HDR10+, HLG, Dolby Vision), the audio codec and Dolby
Vision's layer (FEL, MEL) as logos in a corner, when playback starts and with the player's menu.
It works over any skin: its logos are images added to the fullscreen video window.

It stays its own add-on. Its code is AGPL-3.0-or-later and its logos are another author's, so
nothing of it is copied into Dex Hub: this module only tells whether it is there, opens its
settings from the control centre, and tells the rating card where its logos sit
(player_capsule._place) so the two do not land on each other.

v5.10.676: one of the looks of Dex Hub's format logos (format_panel, setting format_style). Its release 1.0.4 (the
one with IMAX, Phenix007's version) comes inside Dex Hub, every file as it was released, its licence and notice with
them (v5.10.677: laid open, not as a zip: dexworld.cc's repository leaves zips inside an add-on out). Picked on
LibreELEC or CoreELEC without the add-on there, or with an older one, install() copies it beside the other add-ons and
enables it: nothing is downloaded. follow() gives it
Dex Hub's choices (whether, where, how large) while it is the look in use, and rests it while another is.

30 Dec 2026: the copy is 1.0.4.1, ours: 1.0.4 read ListItem.HdrDetail ten times a second during a Dolby Vision film, and
Kodi crashed when a dialog was being cleared at that moment (K12, CB1's Quick Switch). renew() puts it over an older one
that is at work, also over one that came inside the system: Kodi takes the higher version of the two.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile

import xbmc
import xbmcgui

ADDON_ID = 'service.codec.logos'
PAGE = 'github.com/frodo19/service.codec.logos/releases'
RELEASE = '1.0.4.1'         # 1.0.4 with one line of ours changed (its NOTICE.txt says which)
FILES = 'special://home/addons/plugin.video.dexhub/resources/bundled/service.codec.logos'
FILES_SHA256 = '13f1a7b1263b081fbc721dc7756624a0a1037ee4f34643d110d1ed09742ece57'      # over every file, as _carried does


def installed():
    try:
        return bool(xbmc.getCondVisibility('System.HasAddon(%s)' % ADDON_ID))
    except Exception:
        return False


def enabled():
    try:
        return bool(xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % ADDON_ID))
    except Exception:
        return False


def _numbers(text):
    return [int(n) for n in re.findall(r'\d+', str(text or ''))[:4]]


def old():
    """Not there, or older than the one in Dex Hub."""
    if not installed():
        return True
    try:
        have = xbmc.getInfoLabel('System.AddonVersion(%s)' % ADDON_ID)
    except Exception:
        have = ''
    return bool(have) and _numbers(have) < _numbers(RELEASE)


def state(tr=None):
    tr = tr or (lambda s: s)
    if enabled():
        return tr('شغالة')
    return tr('معطلة') if installed() else tr('غير مثبتة')


def sides(when):
    """Where its logos sit at the top of the picture: a set of 'left', 'center', 'right'.

    Its settings: logos_start / logos_osd, and for each how far across and how far down, in
    per cent (ls_x, ls_y at the start; lo_x, lo_y with the menu). The rating card is at the top,
    so logos lower than the top third are no concern."""
    out = set()
    if not enabled():
        return out
    try:
        import xbmcaddon
        addon = xbmcaddon.Addon(ADDON_ID)
        for mode, on, prefix in (('start', 'logos_start', 'ls'), ('osd', 'logos_osd', 'lo')):
            if mode == 'osd' and when not in ('both', 'ok'):
                continue
            if mode == 'start' and when == 'ok':
                continue
            if str(addon.getSetting(on) or 'true').lower() != 'true':
                continue
            try:
                across = float(addon.getSetting(prefix + '_x') or (0 if mode == 'start' else 100))
                down = float(addon.getSetting(prefix + '_y') or (100 if mode == 'start' else 0))
            except ValueError:
                continue
            if down < 34:
                out.add('left' if across < 34 else ('right' if across > 66 else 'center'))
    except Exception as exc:
        xbmc.log('[DexHub] codec logos place: %s' % exc, xbmc.LOGDEBUG)
    return out


# format_place / format_size in its own terms: how far across and down (per cent), and its scale
# (98 and 2: its frame inside the player's own margin, in line with the clock's edge)
PLACES = {'clock': (98, 12), 'top_right': (98, 12), 'top_center': (50, 0), 'top_left': (2, 12), 'bottom_right': (98, 70)}
# its look beside the player of Dex Hub: light glass and white logos, like the menu's round buttons, in place of its
# near-black steel box. Put on once (dress), and only over what stands at its own first value: a choice of the user stays.
DRESS = {'_bg_alpha': ('80', '30'), '_video_color': ('C6CED2', 'FFFFFF'), '_audio_color': ('C6CED2', 'FFFFFF'),
         '_video_alpha': ('85', '95'), '_audio_alpha': ('85', '95')}
SIZES = {'small': 80, 'normal': 100, 'large': 130}


def _cl():
    import xbmcaddon
    return xbmcaddon.Addon(ADDON_ID)


def follow():
    """After a choice in Dex Hub: its own settings follow it (written only when they differ)."""
    if not enabled():
        return
    from .ui_preferences import value
    addon = _cl()
    steel, where = value('format_style') == 'codec', value('format_show')
    shown = steel and where in ('player', 'both')
    menu = steel and where != 'off' and value('format_osd') == 'true'              # with the player's menu: only when asked for
    want = {'logos_start': 'true' if shown else 'false', 'logos_osd': 'true' if menu else 'false'}
    if shown or menu:
        x, y = PLACES.get(value('format_place'), PLACES['top_right'])
        want['logos_seconds'] = value('format_time')
        want['ls_imax'] = want['lo_imax'] = value('format_imax')            # its titles list stays as its own settings have it
        for mode in ('ls', 'lo'):
            want[mode + '_x'], want[mode + '_y'] = str(x), str(y)
            want[mode + '_scale'] = str(SIZES.get(value('format_size'), 100))
    for key, val in want.items():
        if (addon.getSetting(key) or '') != val:
            addon.setSetting(key, val)
    if shown or menu:
        dress()


def dress():
    """Our look on its strip, once: with the first choice of it, or when Kodi starts after the update that brought it
    (the strip reads its settings before a film's first picture)."""
    import xbmcvfs
    done = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/codec_logos_look')
    if os.path.exists(done) or not enabled():
        return
    addon = _cl()
    for mode in ('ls', 'lo'):
        for key, (first, ours) in DRESS.items():
            if (addon.getSetting(mode + key) or first).upper() == first:
                addon.setSetting(mode + key, ours)
        x = {'99': '98', '1': '2'}.get(addon.getSetting(mode + '_x'))        # where Dex Hub put it before
        if x:
            addon.setSetting(mode + '_x', x)
    with open(done, 'w', encoding='utf-8') as handle:
        handle.write('1')


def open_settings(tr=None):
    """From the control centre: its settings when it is there, else what it is and where it is."""
    tr = tr or (lambda s: s)
    if enabled():
        xbmc.executebuiltin('Addon.OpenSettings(%s)' % ADDON_ID)
        return True
    if installed():
        xbmc.executebuiltin('EnableAddon(%s)' % ADDON_ID)       # Kodi asks before it enables
        return True
    xbmcgui.Dialog().ok(
        'Codec Logos',
        tr('إضافة مستقلة من Frodo19 لـLibreELEC x86 (نسخ CB1 وHades): تعرض شعار الصورة والصوت وطبقة Dolby Vision عند بدء التشغيل ومع قائمة المشغل.')
        + '\n\n' + tr('غير مثبتة على هذا الجهاز. نزّل ملفها من صفحة صاحبها وثبّتها من ملف zip:') + '\n[B]%s[/B]' % PAGE)
    return True


def _log(text):
    xbmc.log('[DexHub] codec logos: %s' % text, xbmc.LOGINFO)


def _elec():
    """LibreELEC (CB1, Hades) or CoreELEC: the systems its add-on is for."""
    try:
        with open('/etc/os-release', encoding='utf-8') as handle:
            text = handle.read().lower()
    except OSError:
        return False
    return 'libreelec' in text or 'coreelec' in text


def _rpc(method, params):
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})))
    except Exception:
        return {}


def _carried():
    """{name: bytes} of the release in Dex Hub, or {} when a file is missing or not as it was released."""
    import xbmcvfs
    root = xbmcvfs.translatePath(FILES)
    files = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != '__pycache__']
        for name in names:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, root).replace(os.sep, '/')
            if rel.endswith('.pyc') or rel == '.DS_Store':
                continue
            with open(path, 'rb') as handle:
                files['addon.xml' if rel == 'addon.txt' else rel] = handle.read()
    total = hashlib.sha256()
    for rel in sorted(files):
        total.update(('%s %s\n' % (rel, hashlib.sha256(files[rel]).hexdigest())).encode())
    if total.hexdigest() != FILES_SHA256:
        _log('the copy in Dex Hub is not release %s (%d files): not installed' % (RELEASE, len(files)))
        return {}
    return files


def install():
    """The release in Dex Hub, checked, copied into the add-ons folder and enabled. True when it is there."""
    try:
        return _install()
    except Exception as exc:
        _log('not installed: %s' % exc)
        return False


def _install():
    import xbmcvfs
    files = _carried()
    if not files:
        return False
    addons = xbmcvfs.translatePath('special://home/addons/')
    work = tempfile.mkdtemp(prefix='dexhub-cl-', dir=xbmcvfs.translatePath('special://temp/'))
    try:
        for rel, data in files.items():
            path = os.path.join(work, ADDON_ID, *rel.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as handle:
                handle.write(data)
        dest = os.path.join(addons, ADDON_ID)
        staged = dest + '.new'
        if os.path.exists(staged):
            shutil.rmtree(staged, ignore_errors=True)
        shutil.move(os.path.join(work, ADDON_ID), staged)
        was = enabled()
        if was:                             # an older one at work: rested while its files change
            _rpc('Addons.SetAddonEnabled', {'addonid': ADDON_ID, 'enabled': False})
            xbmc.Monitor().waitForAbort(1)
        if os.path.exists(dest):
            shutil.rmtree(dest, ignore_errors=True)
        os.replace(staged, dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    xbmc.executebuiltin('UpdateLocalAddons')
    monitor = xbmc.Monitor()
    for _ in range(30):
        if not old() or monitor.waitForAbort(1):       # one inside the system is listed all along: the version tells
            break
    if old():
        _log('Kodi did not list it after unpacking')
        if was:                             # the one that was at work goes on as before
            _rpc('Addons.SetAddonEnabled', {'addonid': ADDON_ID, 'enabled': True})
        return False
    _rpc('Addons.SetAddonEnabled', {'addonid': ADDON_ID, 'enabled': True})
    _log('release %s installed and enabled' % RELEASE)
    return True


def renew():
    """Kodi has started: an older one at work gives way to the copy in Dex Hub, once, while nothing plays."""
    if not (_elec() and enabled() and old()):
        return False
    monitor = xbmc.Monitor()
    while xbmc.getCondVisibility('Player.HasMedia') or not xbmc.getCondVisibility('Window.IsVisible(home)'):
        if monitor.waitForAbort(5):
            return False
    return bool(enabled() and old() and install())


def renew_later():
    import threading
    if _elec() and enabled() and old():
        threading.Thread(target=renew, name='DexHub-codec-logos', daemon=True).start()
