# -*- coding: utf-8 -*-
"""The film's formats as one row of glass badges (v5.10.676): 4K UHD, Dolby Vision | FEL 7, HEVC H.265,
Dolby Atmos | TrueHD, 7.1.4 IMMERSIVE.

The user drew it on a picture of the info page (24 Dec 2026) and made the badges: their Premium Glass pack
(tools/badges_dex/premium_glass). The look 'line' of the setting format_style, on the info page only.

The badges are in dhppi/line, their rows stored without a PNG filter (tools/line_assets.py). A film's badges are joined here into one picture, kept in Kodi's temp folder
under a name made of what is in it: Kodi cannot give a control a width at run time, and a row of separate
controls would need a slot for every width.
"""
import os
import struct
import zlib

import xbmc

ART = 'special://home/addons/plugin.video.dexhub/resources/skins/Default/media/dhppi/%s/'       # line, silver: the same names
KEEP = 'special://temp/dexhub_formats/'
REVISION = '4'                  # changed with the drawings: the kept rows are made again
HEIGHT, GAP = 120, 19           # twice the size on screen; the badges have a clear edge of their own
CARRIED = {'truehd_atmos': 'audio_truehd_atmos', 'eac3_ddp_atmos': 'audio_ddplus_atmos'}

# what the pack has a badge for and player_badges.detect() does not name
MORE = {'vp9': 'codec_vp9', 'vp8': 'codec_vp8', 'vvc': 'codec_vvc', 'h266': 'codec_vvc', 'vvc1': 'codec_vvc', 'mpeg4': 'codec_mpeg4',
        'xvid': 'codec_mpeg4', 'divx': 'codec_mpeg4', 'dx50': 'codec_mpeg4', 'alac': 'audio_alac'}


def _have(key, folder=None):
    return os.path.isfile(os.path.join(folder or _folder(), key + '.png'))


def _folder(look='line'):
    import xbmcvfs
    return xbmcvfs.translatePath(ART % look)


def _source_name():
    """The file's name as its source gave it: a server's or a link's address has none in it."""
    try:
        from . import native_playback
        found = native_playback.context(xbmc.Player())
        hints = (found[1] if found else {}).get('behaviorHints')
        return str(hints.get('filename') or '') if isinstance(hints, dict) else ''
    except Exception:
        return ''


def imax(info=xbmc.getInfoLabel, source=_source_name):
    """'imax_enhanced', 'imax' or '': what the file's own name says (Kodi has no label for it). A name can be wrong."""
    import re
    from urllib.parse import unquote
    names = [re.sub(r'[\W_]+', ' ', source()).lower()]
    for label in ('Player.Filenameandpath', 'VideoPlayer.Title', 'Player.Title'):
        text = info(label) or ''
        if 'path' in label:
            text = '/'.join([p for p in unquote(unquote(re.split(r'[?#|]', text)[0])).split('/') if p][-2:])
        names.append(re.sub(r'[\W_]+', ' ', text).lower())
    text = ' | '.join(names)
    if 'imax' not in text or re.search(r'\b(?:non|no|not) ?imax\b', text):
        return ''
    return 'imax_enhanced' if re.search(r'\bimax ?enhanced\b', text) else 'imax' if re.search(r'\bimax\b', text) else ''


def dolby_vision(layer, profile, have=_have):
    """The Dolby Vision badge that says the most of what is known: the layer and profile, the profile, the name."""
    number = ''.join(ch for ch in str(profile or '').strip().split('.')[0] if ch.isdigit())[:2].lstrip('0')
    for key in ('hdr_dv_%s_%s' % (layer, number) if layer and number else '', 'hdr_dv_%s_7' % layer if layer and not number else '',
                'hdr_dv_p_%s' % number if number else ''):
        if key and have(key):
            return key
    return 'hdr_dv'


def keys(info=xbmc.getInfoLabel, stereo=False, have=_have):
    """The badges of what plays, in reading order: its size, IMAX, picture format, codec, sound, channels."""
    from . import format_panel, player_badges
    labels = dict((name, info(name) or '') for name in player_badges._LABELS)
    found = player_badges.detect(labels, stereo)
    if labels.get('VideoPlayer.VideoResolution') == '1440':
        found.append('res_1440')
    for label in ('VideoPlayer.VideoCodec', 'VideoPlayer.AudioCodec'):
        found.append(MORE.get(str(labels.get(label) or '').lower(), ''))
    if any(k.startswith('res_') for k in found) and not any(k.startswith('hdr_') for k in found):
        found.append('hdr_sdr')
    from .ui_preferences import value
    edition = imax(info) if value('format_imax') == 'true' else ''
    if edition:
        found.append('other_' + edition)
    out = []
    for head in ('res_', 'other_imax', 'other_3d', 'hdr_', 'codec_', 'audio_', 'ch_'):
        key = next((k for k in found if k.startswith(head)), '')
        if key == 'hdr_dv':
            key = dolby_vision(format_panel.layer(info), info('Player.Process(videodvprofile)'), have)
        elif key == 'audio_atmos':
            key = CARRIED.get(str(labels.get('VideoPlayer.AudioCodec') or '').lower(), key)
        if key and have(key):
            out.append(key)
    return out


def short(names):
    """At the start of a film four at most: its size, the picture format, the sound, IMAX. The rest is on the info page."""
    kinds = ('res_', 'hdr_', 'audio_', 'other_')
    return [n for n in (next((k for k in names if k.startswith(kind)), '') for kind in kinds) if n]


def _rows(path):
    """(width, rows of RGBA) of one of our badges."""
    with open(path, 'rb') as handle:
        data = handle.read()
    at, body, width, height = 8, b'', 0, 0
    while at < len(data):
        size, kind = struct.unpack('>I4s', data[at:at + 8])
        if kind == b'IHDR':
            width, height = struct.unpack('>II', data[at + 8:at + 16])
        elif kind == b'IDAT':
            body += data[at + 8:at + 8 + size]
        at += size + 12
    raw, line = zlib.decompress(body), width * 4 + 1
    if height != HEIGHT or len(raw) != line * height or any(raw[y * line] for y in range(height)):
        raise ValueError('not one of ours: %s' % os.path.basename(path))
    return width, [raw[y * line + 1:(y + 1) * line] for y in range(height)]


def join(names, folder):
    """The badges side by side as one PNG."""
    parts = [_rows(os.path.join(folder, name + '.png')) for name in names]
    width, gap = sum(p[0] for p in parts) + GAP * (len(parts) - 1), bytes(GAP * 4)

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    raw = b''.join(b'\0' + gap.join(p[1][y] for p in parts) for y in range(HEIGHT))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, HEIGHT, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def picture(names, look='line'):
    """The path of the row for these badges, made once; '' when there is nothing to show."""
    if not names:
        return ''
    import xbmcvfs
    keep = xbmcvfs.translatePath(KEEP)
    path = os.path.join(keep, '%s%s-%s.png' % (look, REVISION, '-'.join(n.replace('_', '') for n in names)))
    if not os.path.isfile(path):
        os.makedirs(keep, exist_ok=True)
        with open(path + '.new', 'wb') as handle:
            handle.write(join(names, _folder(look)))
        os.replace(path + '.new', path)
    return path
