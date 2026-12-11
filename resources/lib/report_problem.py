# -*- coding: utf-8 -*-
"""Report a problem (v5.10.657), as MegaNexus' "Report a problem".

Kodi's log, its last part, with what is personal taken out, goes to Kodi's own
log paste (paste.kodi.tv) once the viewer agrees; the TV shows the link and its
QR, to send to whoever helps. Taken out: keys and tokens (in addresses, headers
and settings), passwords, user names in addresses, e-mail addresses, the
addresses of the home network and the internet, and the long signed parts of
streaming links. Nothing is sent without the question first.
"""
import json
import os
import re
import urllib.request

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

PASTE = 'https://paste.kodi.tv/'
MAX_BYTES = 900 * 1024            # the paste takes about a megabyte
_RULES = [
    (re.compile(r'(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}'), r'\1 <redacted>'),
    (re.compile(r'eyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-.]+'), '<redacted>'),
    # key=value in addresses and settings: tokens, keys, passwords, user names
    (re.compile(r'(?i)\b((?:x-plex-token|access_token|refresh_token|api_?key|apikey|token|auth|authorization|'
                r'password|passwd|pass|pwd|secret|client_secret|session|sessionid|user(?:name)?|email|pin|code|key)'
                r'["\']?\s*[=:]\s*["\']?)([^&\s"\',;}]{3,})'), r'\1<redacted>'),
    (re.compile(r'(?i)(https?://)[^/\s:@]+:[^/\s@]+@'), r'\1<user>:<redacted>@'),
    (re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'), '<email>'),
    # the long signed parts of streaming links (debrid, AIOStreams, Plex)
    (re.compile(r'(?<=/)[A-Za-z0-9_\-+=%]{40,}'), '<redacted>'),
    (re.compile(r'\b[A-Fa-f0-9]{32,}\b'), '<redacted>'),
    # addresses (the loopback stays: it says nothing)
    (re.compile(r'\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b'), '<ip>'),
]


def _t(ar, en):
    return ar if (xbmcgui.Window(10000).getProperty('dhs.s.lang') or 'arabic').startswith('arabic') else en


def redact(text):
    for pattern, repl in _RULES:
        text = pattern.sub(repl, text)
    return text


def _log_text():
    folder = xbmcvfs.translatePath('special://logpath')
    parts = []
    for name in ('kodi.old.log', 'kodi.log'):
        path = os.path.join(folder, name)
        try:
            with open(path, 'rb') as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - MAX_BYTES))
                parts.append((name, handle.read().decode('utf-8', 'replace')))
        except OSError:
            continue
    # the current log first in what fits; the old one only with room left
    current = parts[-1][1] if parts else ''
    text = current[-MAX_BYTES:]
    if len(parts) == 2 and len(text) < MAX_BYTES // 2:
        text = parts[0][1][-(MAX_BYTES - len(text)):] + '\n\n===== kodi.log =====\n\n' + text
    return text


def _header():
    addon = xbmcaddon.Addon('plugin.video.dexhub')
    skin = xbmc.getSkinDir()
    try:
        skin_version = xbmcaddon.Addon(skin).getAddonInfo('version')
    except Exception:
        skin_version = '?'
    return ('Dex Hub %s · skin %s %s · Kodi %s · %s\n%s\n\n' % (
        addon.getAddonInfo('version'), skin, skin_version, xbmc.getInfoLabel('System.BuildVersion'),
        xbmc.getInfoLabel('System.OSVersionInfo') or xbmc.getInfoLabel('System.FriendlyName'),
        '=' * 60))


def upload(text):
    request = urllib.request.Request(PASTE + 'documents', data=text.encode('utf-8'), method='POST',
                                     headers={'Content-Type': 'text/plain; charset=utf-8',
                                              'User-Agent': 'Kodi log uploader'})
    with urllib.request.urlopen(request, timeout=30) as answer:
        key = json.loads(answer.read().decode('utf-8')).get('key') or ''
    if not key:
        raise ValueError('no key')
    return PASTE + key


def run(tr=None):
    """The control centre's entry: ask, clean, send, and show the link."""
    dialog = xbmcgui.Dialog()
    if not dialog.yesno(_t('بلّغ عن مشكلة', 'Report a problem'),
                        _t('نرسل سجل كودي لخدمة السجلات حقت كودي، بعد ما نشيل منه مفاتيحك وكلمات السر '
                           'والإيميلات والعناوين. بعدها يطلع لك رابط ترسله لنا. نكمل؟',
                           "Kodi's log goes to Kodi's log paste, with your keys, passwords, e-mail and "
                           'addresses taken out first. You then get a link to send us. Go on?')):
        return False
    progress = xbmcgui.DialogProgress()
    progress.create('Dex Hub', _t('نجهز السجل…', 'Preparing the log…'))
    try:
        text = _header() + redact(_log_text())
        progress.update(60, _t('نرسله…', 'Sending it…'))
        link = upload(text)
    except Exception as exc:
        progress.close()
        xbmc.log('[DexHub] report a problem: %s' % exc, xbmc.LOGWARNING)
        dialog.ok('Dex Hub', _t('ما قدرنا نرسل السجل. جرّب بعد شوي.', 'The log could not be sent. Try again in a moment.'))
        return False
    progress.close()
    try:
        from .plex_qr import qr_png
        image = qr_png(link, box_size=8, border=3, family='report_qr')
        dialog.notification('Dex Hub', link, image, 15000, False)
    except Exception:
        pass
    dialog.ok(_t('بلّغ عن مشكلة', 'Report a problem'),
              _t('أرسل لنا هالرابط مع وصف قصير للمشكلة:', 'Send us this link with a few words about the problem:')
              + '\n\n[B]%s[/B]' % link)
    return False
