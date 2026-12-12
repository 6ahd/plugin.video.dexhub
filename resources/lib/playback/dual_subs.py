# -*- coding: utf-8 -*-
"""The second subtitle (Dex Hub 5.10.661), Dex Hub TV's "Subtitle 2" in Kodi.

Kodi shows one subtitle at a time, so the two files are written into one ASS
file: the main subtitle in the viewer's own Kodi look (font, size, colour,
border and margin worked out as Kodi's libass code does for an SRT file), the
second one in a soft yellow at 85 % of the size, above the main line or at the
top of the screen. Each moment where the lines on screen change is one event,
so the two lines never fight over a place.

Both have to be files (Dex Hub's own downloads, the start's subtitles, a file
of the viewer's); a track inside the video cannot be read by an add-on.

State for the playing file in Window(Home) dexhub.dualsub (JSON).
"""
import hashlib
import json
import os
import re
import time

import xbmc
import xbmcgui

PROP = 'dexhub.dualsub'
POS_PROP = 'dexhub.dualsub.pos'         # 'above' or 'top', the viewer's last choice
SOFT_YELLOW = 'F2D27A'                  # Dex Hub TV's SecondSubtitleStyle.SOFT_YELLOW
SIZE_PERCENT = 85
TEXT_EXT = ('srt', 'ass', 'ssa', 'vtt', 'smi', 'txt', 'sub')
_TAG = re.compile(r'<[^>]{1,60}>')
_ASS_POS = re.compile(r'\{[^}]*\\(?:an?\d|pos|move)[^}]*\}')
_ASS_ANY = re.compile(r'\{[^}]*\}')


def _t(ar, en):
    try:
        from ..i18n import is_english
        return en if is_english() else ar
    except Exception:
        return ar


def _home():
    return xbmcgui.Window(10000)


def _playing_file():
    try:
        return xbmc.Player().getPlayingFile() or ''
    except Exception:
        return ''


# ---------------------------------------------------------------- state
def state():
    """{'main', 'second', 'out', 'main_index', 'main_lang', 'second_lang', 'file'} while on, else {}."""
    try:
        data = json.loads(_home().getProperty(PROP) or '{}')
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data.get('out'):
        return {}
    if data.get('file') and data['file'] != _playing_file():
        _home().clearProperty(PROP)
        return {}
    return data


def _save(data):
    if data:
        _home().setProperty(PROP, json.dumps(data, ensure_ascii=False))
    else:
        _home().clearProperty(PROP)


def position():
    value = _home().getProperty(POS_PROP)
    if not value:
        try:
            from .. import ui_preferences
            value = ui_preferences.value('dual_sub_position') or ''
        except Exception:
            value = ''
    return 'top' if value == 'top' else 'above'


def set_position(value):
    value = 'top' if value == 'top' else 'above'
    _home().setProperty(POS_PROP, value)
    try:
        from .. import ui_preferences
        ui_preferences.set_value('dual_sub_position', value)
    except Exception:
        pass
    return value


# ---------------------------------------------------------------- reading files
def _decode(raw):
    for codec in ('utf-8-sig', 'cp1256', 'latin-1'):
        try:
            return raw.decode(codec)
        except Exception:
            continue
    return ''


def read_cues(path):
    """[(start ms, end ms, text with \\n)] of a text subtitle file."""
    import xbmcvfs
    try:
        handle = xbmcvfs.File(path)
        try:
            raw = bytes(handle.readBytes())
        finally:
            handle.close()
    except Exception:
        raw = b''
    if not raw:
        try:
            with open(path, 'rb') as f:
                raw = f.read()
        except Exception:
            return []
    text = _decode(raw)
    from ..subsync import subtrans
    return subtrans.parse(text)


def _ass_text(text):
    """An SRT/ASS cue's text as ASS event text with no position of its own."""
    text = _ASS_POS.sub('', text or '')
    text = re.sub(r'(?i)<\s*i\s*>', '{\\\\i1}', text)
    text = re.sub(r'(?i)<\s*/\s*i\s*>', '{\\\\i0}', text)
    text = re.sub(r'(?i)<\s*b\s*>', '{\\\\b1}', text)
    text = re.sub(r'(?i)<\s*/\s*b\s*>', '{\\\\b0}', text)
    text = _TAG.sub('', text)
    rows = [r.strip() for r in text.replace('\\N', '\n').split('\n')]
    return '\\N'.join(r for r in rows if r and _ASS_ANY.sub('', r).strip())


# ---------------------------------------------------------------- the look
def _kodi_settings():
    keys = ('subtitles.fontname', 'subtitles.fontsize', 'subtitles.style', 'subtitles.colorpick',
            'subtitles.opacity', 'subtitles.bordersize', 'subtitles.bordercolorpick', 'subtitles.backgroundtype',
            'subtitles.bgcolorpick', 'subtitles.bgopacity', 'subtitles.shadowcolor', 'subtitles.shadowopacity',
            'subtitles.shadowsize', 'subtitles.marginvertical', 'subtitles.blur', 'subtitles.align')
    out = {}
    for key in keys:
        try:
            got = json.loads(xbmc.executeJSONRPC(json.dumps(
                {'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue', 'params': {'setting': key}})))
            out[key] = (got.get('result') or {}).get('value')
        except Exception:
            out[key] = None
    return out


def _colour(argb, opacity=100):
    """Kodi's ARGB hex and an opacity % as ASS &HAABBGGRR (AA 00 = solid)."""
    value = str(argb or 'FFFFFFFF').strip().lstrip('#').upper()
    value = value[-6:].rjust(6, 'F')
    try:
        alpha = 255 - int(round(255 * max(0, min(100, float(opacity))) / 100.0))
    except Exception:
        alpha = 0
    return '&H%02X%s%s%s' % (alpha, value[4:6], value[2:4], value[0:2])


def _num(value, default):
    try:
        return float(value)
    except Exception:
        return float(default)


def _styles(pos):
    """The two (three) ASS style lines, as Kodi draws an SRT file at PlayResY 1080."""
    s = _kodi_settings()
    scale = 1080.0 / 720.0
    font = str(s.get('subtitles.fontname') or 'DEFAULT')
    if font.upper() == 'DEFAULT':
        font = 'Arial'
    size = _num(s.get('subtitles.fontsize'), 42) * scale
    style = int(_num(s.get('subtitles.style'), 0))
    bold = -1 if style in (1, 3) else 0
    italic = -1 if style in (2, 3) else 0
    opacity = _num(s.get('subtitles.opacity'), 100)
    primary = _colour(s.get('subtitles.colorpick') or 'FFFFFFFF', opacity)
    border_colour = _colour(s.get('subtitles.bordercolorpick') or 'FF000000', opacity)
    shadow_colour = _colour(s.get('subtitles.shadowcolor') or 'FF000000', _num(s.get('subtitles.shadowopacity'), 100))
    bg_colour = _colour(s.get('subtitles.bgcolorpick') or 'FF000000', _num(s.get('subtitles.bgopacity'), 0))
    background = int(_num(s.get('subtitles.backgroundtype'), 1))
    border = 0.1 * _num(s.get('subtitles.bordersize'), 25) * scale
    shadow = 0.1 * _num(s.get('subtitles.shadowsize'), 0) * scale
    if background == 0:            # outline, no shadow
        kind, outline, back, drop, outline_colour = 1, border, '&HFF000000', 0, border_colour
    elif background == 2:          # box
        kind, outline, back, drop, outline_colour = 3, 4 * scale, shadow_colour, shadow, bg_colour
    elif background == 3:          # square box
        kind, outline, back, drop, outline_colour = 4, border, bg_colour, 4 * scale, border_colour
    else:                          # outline and shadow
        kind, outline, back, drop, outline_colour = 1, border, shadow_colour, shadow, border_colour
    margin_v = int(int(1080 / 100.0 * _num(s.get('subtitles.marginvertical'), 4.95)) * scale)
    margin_lr = int(20 * scale)
    # Kodi's subtitles.align: 0 manual, 1 bottom inside, 2 bottom outside ("Below picture"),
    # 3 top inside, 4 top outside (5.10.661 took 2 for a top one: on box .54 both lines went up)
    top = int(_num(s.get('subtitles.align'), 0)) in (3, 4)
    align = 8 if top else 2
    # Dex Hub TV's soft yellow stands apart from a white subtitle; over a yellow one it is white
    main_rgb = str(s.get('subtitles.colorpick') or 'FFFFFFFF').strip().lstrip('#')[-6:].rjust(6, 'F')
    try:
        r, g, b = int(main_rgb[0:2], 16), int(main_rgb[2:4], 16), int(main_rgb[4:6], 16)
        yellowish = r > 180 and g > 160 and b < 170 and (r + g) / 2 - b > 60
    except ValueError:
        yellowish = False
    second = _colour('FFFFFF' if yellowish else SOFT_YELLOW, opacity)
    small = size * SIZE_PERCENT / 100.0

    def line(name, fsize, colour, alignment):
        return ('Style: %s,%s,%.1f,%s,&H00000000,%s,%s,%d,%d,0,0,100,100,0,0,%d,%.2f,%.2f,%d,%d,%d,%d,1'
                % (name, font, fsize, colour, outline_colour, back, bold, italic, kind, outline, drop,
                   alignment, margin_lr, margin_lr, margin_v))
    rows = [line('Main', size, primary, align), line('Second', small, second, align)]
    if pos == 'top':
        rows.append(line('SecondTop', small, second, 2 if top else 8))
    return rows


# ---------------------------------------------------------------- writing
def _stamp(ms):
    ms = max(0, int(ms))
    cs = (ms // 10) % 100
    sec = ms // 1000
    return '%d:%02d:%02d.%02d' % (sec // 3600, (sec // 60) % 60, sec % 60, cs)


def _segments(main, second):
    """[(start, end, main text, second text)]: every stretch of time where the lines on screen stay the same."""
    edges = sorted(set([c[0] for c in main] + [c[1] for c in main] + [c[0] for c in second] + [c[1] for c in second]))
    out = []
    mi = si = 0
    for a, b in zip(edges, edges[1:]):
        if b <= a:
            continue
        while mi < len(main) and main[mi][1] <= a:
            mi += 1
        while si < len(second) and second[si][1] <= a:
            si += 1
        m_text = [c[2] for c in main[mi:mi + 6] if c[0] <= a and c[1] >= b]
        s_text = [c[2] for c in second[si:si + 6] if c[0] <= a and c[1] >= b]
        m_join = '\\N'.join(t for t in m_text if t)
        s_join = '\\N'.join(t for t in s_text if t)
        if not (m_join or s_join):
            continue
        if out and out[-1][1] == a and out[-1][2] == m_join and out[-1][3] == s_join:
            out[-1] = (out[-1][0], b, m_join, s_join)
        else:
            out.append((a, b, m_join, s_join))
    return out


def build(main_path, second_path, pos='above', target=''):
    """Write the merged ASS file and give its path ('' when a file has no lines)."""
    main = [(a, b, _ass_text(t)) for a, b, t in read_cues(main_path)]
    second = [(a, b, _ass_text(t)) for a, b, t in read_cues(second_path)]
    main = sorted([c for c in main if c[2]], key=lambda c: c[0])
    second = sorted([c for c in second if c[2]], key=lambda c: c[0])
    if not main or not second:
        xbmc.log('[DexHub] second subtitle: no lines (main %d, second %d)' % (len(main), len(second)), xbmc.LOGWARNING)
        return ''
    head = ['[Script Info]', '; Dex Hub: two subtitles at once', 'ScriptType: v4.00+', 'PlayResX: 1920',
            'PlayResY: 1080', 'WrapStyle: 0', 'ScaledBorderAndShadow: yes', 'YCbCr Matrix: None', '',
            '[V4+ Styles]',
            'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, '
            'Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, '
            'MarginL, MarginR, MarginV, Encoding'] + _styles(pos) + [
            '', '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    events = []
    if pos == 'top':
        for a, b, text in main:
            events.append('Dialogue: 0,%s,%s,Main,,0,0,0,,%s' % (_stamp(a), _stamp(b), text))
        for a, b, text in second:
            events.append('Dialogue: 1,%s,%s,SecondTop,,0,0,0,,%s' % (_stamp(a), _stamp(b), text))
    else:
        for a, b, m_text, s_text in _segments(main, second):
            if s_text and m_text:
                text = '{\\rSecond}%s\\N{\\rMain}%s' % (s_text, m_text)
            elif s_text:
                text = '{\\rSecond}%s' % s_text
            else:
                text = m_text
            events.append('Dialogue: 0,%s,%s,Main,,0,0,0,,%s' % (_stamp(a), _stamp(b), text))
    if not target:
        import xbmcvfs
        folder = xbmcvfs.translatePath('special://temp/dexhub_subs/')     # subtitle_files' folder
        os.makedirs(folder, exist_ok=True)
        key = hashlib.md5(('%s|%s|%s|%s' % (main_path, second_path, pos, time.time())).encode('utf-8')).hexdigest()[:6]
        target = os.path.join(folder, 'dexhub.dual.%s.ass' % key)
    with open(target, 'w', encoding='utf-8-sig') as f:
        f.write('\n'.join(head + events) + '\n')
    xbmc.log('[DexHub] second subtitle: %d events in %s' % (len(events), os.path.basename(target)), xbmc.LOGINFO)
    return target


# ---------------------------------------------------------------- the player
def _rpc(method, params=None):
    try:
        got = json.loads(xbmc.executeJSONRPC(json.dumps(
            {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})))
        return got.get('result') or {}
    except Exception:
        return {}


def _player_id():
    for player in _rpc('Player.GetActivePlayers') or []:
        if player.get('type') == 'video':
            return player.get('playerid', 1)
    return 1


def current():
    """(stream index, stream name, the file Dex Hub knows for it or '') of the subtitle on screen."""
    got = _rpc('Player.GetProperties', {'playerid': _player_id(),
                                        'properties': ['currentsubtitle', 'subtitleenabled']})
    if not got.get('subtitleenabled'):
        return None, '', ''
    stream = got.get('currentsubtitle') or {}
    name = str(stream.get('name') or '')
    path = ''
    try:
        from . import subtitle_names
        known = subtitle_names.lookup(name) or {}
        path = known.get('p') or ''
        if path and not os.path.exists(path):
            path = ''
    except Exception:
        path = ''
    return stream.get('index'), name, path


def files(exclude=()):
    """The text subtitle files of this play Dex Hub can merge: [{'p','n','s','l'}], newest first."""
    from . import subtitle_names
    seen = set(os.path.normcase(p) for p in exclude if p)
    out = []
    for info in subtitle_names.files():
        path = info['p']
        base = os.path.basename(path).lower()
        if base.startswith('dexhub.dual.') or path.rsplit('.', 1)[-1].lower() not in TEXT_EXT:
            continue
        if os.path.normcase(path) in seen:
            continue
        seen.add(os.path.normcase(path))
        out.append(info)
    return out


def _wait_stream(name_part, before, budget=2.5):
    """The index of the subtitle Kodi added for our file (it lands a moment after setSubtitles)."""
    end = time.time() + budget
    while time.time() < end:
        got = _rpc('Player.GetProperties', {'playerid': _player_id(), 'properties': ['subtitles']})
        streams = got.get('subtitles') or []
        if len(streams) > before:
            return streams[-1].get('index')
        xbmc.sleep(150)
    return None


def enable(main_path, second_path, main_index=None, main_lang='', second_lang='', pos=None):
    """Merge, show, remember. True when the merged file is on screen."""
    pos = pos or position()
    out = build(main_path, second_path, pos)
    if not out:
        return False
    try:
        from . import subtitle_names
        from ..skinui import subwindow as W
        label = '%s + %s' % (W._lang_label(main_lang or 'und'), W._lang_label(second_lang or 'und'))
        subtitle_names.remember(out, label, _t('ترجمتين', 'Two subtitles'), main_lang or '')
    except Exception:
        pass
    old = state()
    player = xbmc.Player()
    try:
        player.setSubtitles(out)
        player.showSubtitles(True)
    except Exception as exc:
        xbmc.log('[DexHub] second subtitle: could not show %s: %s' % (out, exc), xbmc.LOGWARNING)
        return False
    _save({'file': _playing_file(), 'main': main_path, 'second': second_path, 'out': out, 'pos': pos,
           'main_index': main_index if main_index is not None else old.get('main_index'),
           'main_lang': main_lang, 'second_lang': second_lang})
    if old.get('out') and old['out'] != out:
        try:
            os.remove(old['out'])
        except Exception:
            pass
    return True


def disable():
    """Back to the main subtitle alone."""
    data = state()
    _save({})
    if not data:
        return
    index = data.get('main_index')
    done = False
    if index is not None:
        got = _rpc('Player.GetProperties', {'playerid': _player_id(), 'properties': ['subtitles']})
        if any(s.get('index') == index for s in got.get('subtitles') or []):
            _rpc('Player.SetSubtitle', {'playerid': _player_id(), 'subtitle': index, 'enable': True})
            done = True
    if not done and data.get('main') and os.path.exists(data['main']):
        try:
            xbmc.Player().setSubtitles(data['main'])
            xbmc.Player().showSubtitles(True)
        except Exception:
            pass


def label():
    """The second subtitle row's value."""
    data = state()
    if not data:
        return _t('مطفية', 'Off')
    try:
        from ..skinui import subwindow as W
        return W._lang_label(data.get('second_lang') or 'und')
    except Exception:
        return _t('شغالة', 'On')
