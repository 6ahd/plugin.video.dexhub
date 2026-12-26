# -*- coding: utf-8 -*-
"""v5.10.680: what the film has and what reaches the TV, for the phone remote's Picture sheet.

Facts only, the page puts them in words in the viewer's language. ``get`` reads one of Kodi's labels
('' when Kodi has nothing), so tests run without Kodi. What leaves for the TV is told only by builds of
Kodi that publish Player.Process(videooutputhdrtype); on the others ``out`` and ``verdict`` stay empty,
and the page does not guess."""
import re

SOUNDS = {'truehd_atmos': 'TrueHD Atmos', 'truehd': 'TrueHD', 'eac3_ddp_atmos': 'Dolby Digital Plus Atmos', 'eac3': 'Dolby Digital Plus',
          'ac3': 'Dolby Digital', 'dtshd_ma_x_imax': 'DTS:X IMAX', 'dtshd_ma_x': 'DTS:X', 'dtshd_ma': 'DTS-HD MA', 'dtshd_hra': 'DTS-HD HRA',
          'dts': 'DTS', 'dca': 'DTS', 'flac': 'FLAC', 'aac': 'AAC', 'opus': 'Opus', 'mp3': 'MP3', 'vorbis': 'Vorbis'}
ROOMS = {'1': '1.0', '2': '2.0', '3': '2.1', '6': '5.1', '7': '6.1', '8': '7.1'}
VIDEO = {'hevc': 'HEVC', 'hvc1': 'HEVC', 'dvhe': 'HEVC', 'dvh1': 'HEVC', 'h264': 'H.264', 'avc1': 'H.264', 'av1': 'AV1', 'vp9': 'VP9', 'vc1': 'VC-1', 'mpeg2video': 'MPEG-2'}


def kind(text):
    """dv, hdr10+, hdr10, hlg, sdr, or '' when it is none of them."""
    text = (text or '').lower().replace(' ', '')
    if 'dolby' in text or text.startswith('dv'):
        return 'dv'
    if 'hdr10+' in text or 'hdr10plus' in text:
        return 'hdr10+'
    if 'hlg' in text:
        return 'hlg'
    if 'hdr' in text or 'pq' in text:
        return 'hdr10'
    return 'sdr' if 'sdr' in text or '709' in text else ''


def number(text):
    found = re.search(r'\d+(?:[.,]\d+)?', text or '')
    return float(found.group(0).replace(',', '.')) if found else 0.0


def short(value):
    return ('%.3f' % value).rstrip('0').rstrip('.') if value else ''


def lines(text):
    """'2160' or '4K' -> 4K, '1080' -> 1080p."""
    text = (text or '').strip().upper()
    if text.startswith(('2160', '4K')):
        return '4K'
    if text.startswith(('4320', '8K')):
        return '8K'
    return text + 'p' if text.isdigit() else text


def read(get):
    film, out = kind(get('VideoPlayer.HdrType')) or 'sdr', kind(get('Player.Process(videooutputhdrtype)'))
    layer = ''
    if film == 'dv':
        profile, layers = int(number(get('Player.Process(videodvprofile)'))), get('Player.Process(videodvlayers)').upper()
        layer = ' '.join(x for x in ('P%d' % profile if profile else '', next((x for x in ('FEL', 'MEL') if x in layers), '')) if x)
    screen = get('System.ScreenResolution')
    size, at = re.search(r'(\d+)\s*x\s*(\d+)', screen), re.search(r'@\s*([\d.,]+)', screen)
    hz, fps = number(at.group(1)) if at else 0.0, number(get('Player.Process(videofps)'))
    # the screen at the film's own speed, or at twice it (50 for 25, 59.94 for 29.97)
    speed = any(abs(hz - fps * k) < .015 * k for k in (1, 2)) if hz and fps else None
    codec, video = get('VideoPlayer.AudioCodec').lower(), get('VideoPlayer.VideoCodec').lower()
    codec = 'aac' if codec.startswith('aac') else codec                  # aac_lc, aac_he
    decoder = get('Player.Process(audiodecoder)').lower()
    return {'film': film, 'layer': layer, 'size': lines(get('VideoPlayer.VideoResolution')), 'video': VIDEO.get(video, video.upper()),
            'bits': short(number(get('Player.Process(videosourcebits)'))), 'fps': short(fps),
            'out': out, 'verdict': '' if not out else 'same' if out == film else 'changed',
            'outsize': '' if not size else '4K' if int(size.group(1)) >= 3840 else size.group(2) + 'p' if size.group(2) in ('480', '576', '720', '1080', '1440') else '', 'hz': short(hz), 'speed': speed,
            'sound': SOUNDS.get(codec) or ('PCM' if codec.startswith('pcm') else codec.upper()), 'room': ROOMS.get(get('VideoPlayer.AudioChannels'), ''),
            'objects': 'Atmos' if 'atmos' in codec else 'DTS:X' if codec.startswith('dtshd_ma_x') else '',
            'whole': decoder.startswith('pt-') if decoder else None}
