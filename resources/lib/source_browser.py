from resources.lib.tvos_assets import resolve_assets as _tvos_assets
# -*- coding: utf-8 -*-
import html
import json
import os
import re
import threading
import time
import unicodedata
try:
    from urllib.request import Request, urlopen
except Exception:  # pragma: no cover - Kodi runtime fallback
    Request = None
    urlopen = None
from .log import log

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import cache_store, source_session, source_details
from . import tmdbhelper as _tmdb_art_db
from .i18n import tr
from .homeui.rtl_lists import RtlWindow


def _provider_color_index(name):
    """v4.6.0: stable 1..8 identity-colour slot for a provider name.
    Shared with the loading dashboard and the chips strip so one provider
    is one colour everywhere. Falls back to slot 1 in stub environments."""
    try:
        from . import skin_theme
        return skin_theme.provider_color_index(name)
    except Exception:  # pragma: no cover
        return 1

# --- dexhub-401-patch ---
try:
    from .settings_cache import cached_addon as _dh_cached_addon
except Exception:
    try:
        from settings_cache import cached_addon as _dh_cached_addon
    except Exception:
        _dh_cached_addon = None
ADDON = _dh_cached_addon() if _dh_cached_addon else xbmcaddon.Addon()
ADDON_PATH = ADDON.getAddonInfo('path')

ACTION_SELECT = {7, 100}
ACTION_INFO = {11}
ACTION_BACK = {9, 10, 18, 92, 216, 247, 257, 275, 61467, 61448}
ACTION_CONTEXT = {117}
ACTION_LEFT = {1}
ACTION_RIGHT = {2}
ACTION_MOVE = {3, 4, 5, 6}  # up/down + page up/down

MODE_ASK = 'ask'
MODE_PLAY = 'play'
MODE_PLAY_SUBS = 'play_with_subtitles'

QUALITY_FILTERS = [
    ('Q:2160P', 'الجودة • 4K / 2160P', ('2160P', '2160', '4K', 'UHD')),
    ('Q:1080P', 'الجودة • 1080P', ('1080P', '1080', 'FHD')),
    ('Q:720P',  'الجودة • 720P',  ('720P', '720', 'HD')),
    ('Q:480P',  'الجودة • 480P / SD', ('480P', '480', '360', '320', '240', 'SD')),
    ('Q:HDR',   'الجودة • HDR', ('HDR', 'HDR10', 'HDR10+')),
    ('Q:DV',    'الجودة • Dolby Vision', ('DV', 'DOVI', 'DOLBY VISION')),
    ('Q:REMUX', 'الجودة • REMUX', ('REMUX', 'BDREMUX')),
    # v5.10.543: whole Blu-ray discs (ISO, BDMV): CoreELEC plays them with menus
    ('Q:DISC', 'الجودة • قرص كامل ISO', ()),
    # v5.10.612: Dolby Vision Profile 7: the full enhancement layer, or the minimal one (fel.py)
    ('Q:FEL', 'الجودة • Dolby Vision P7 FEL', ()),
    ('Q:MEL', 'الجودة • Dolby Vision MEL', ()),
]
_FEL_TITLE = [False]      # the open title is on the confirmed FEL list (open_sources_window)
_LINE = [0.0, 0]          # v5.10.612: the line's speed (Mbit/s, samples), read when the page opens
_LINE_LOCAL = ('T:PLEX', 'T:EMBY', 'T:JELLYFIN', 'T:SILO', 'T:NAS', 'T:LOCAL', 'T:LIBRARY')
_FIT_COLOURS = {'ok': 'FF5BD68A', 'tight': 'FFF5C451', 'heavy': 'FFFF6B6B'}


def _need_mbps(row, minutes):
    """What a copy needs from the line: its size over the running time (0 when unknown or a
    season pack, whose size is not one episode's)."""
    size = _sort_size_bytes(row)
    if size <= 0 or not minutes:
        return 0.0
    mbps = size * 8.0 / (minutes * 60.0) / 1000000.0
    return mbps if 0.2 <= mbps < 200 else 0.0


def _line_fit(row, mbps):
    """'ok', 'tight', 'heavy' for a copy fetched over the internet; '' for a server at home or
    before the line was measured (line_speed)."""
    if not mbps or not _LINE[0] or _row_type_filter(row) in _LINE_LOCAL:
        return ''
    from . import line_speed
    return line_speed.fit(mbps, _LINE[0])


def _row_fel(row):
    """'FEL', 'MEL' or '' for a copy (fel.layer), kept on the row."""
    if not isinstance(row, dict):
        return ''
    known = row.get('_ui_fel')
    if known is None:
        try:
            from . import fel
            text = ' '.join(str(row.get(k) or '') for k in (
                'name', 'title', 'filename', 'stream_title', 'stream_name_raw', 'stream_desc_raw', 'description'))
            known = fel.layer(text + ' ' + _row_quality_blob(row), _FEL_TITLE[0])
        except Exception:
            known = ''
        row['_ui_fel'] = known
    return known

_DISC_RE = re.compile(r'(?<![a-z0-9])(?:iso|bdmv|br[ ._-]?disk|full[ ._-]?disc|bd(?:25|50|66|100)|'
                      r'complete[ ._-]?(?:uhd[ ._-]?)?blu[ ._-]?ray)(?![a-z0-9])|\.iso(?:$|[?|])|/index\.bdmv', re.I)


def _row_is_disc(row):
    """A whole Blu-ray disc (an .iso or a BDMV folder), by its name or address."""
    if not isinstance(row, dict):
        return False
    known = row.get('_ui_is_disc')
    if known is not None:
        return known
    # v5.10.546: AIOStreams writes the disc tag (BR-DISK, "ISO boost") only in
    # the stream's description, so the filter never appeared before
    text = ' '.join(str(row.get(key) or '') for key in (
        'title', 'name', 'label', 'label2', 'filename', 'release', 'releaseTitle', 'description',
        'stream_title', 'stream_name', 'stream_description', 'formatter_tags', 'formatter_summary',
        'stream_desc_raw', 'stream_name_raw', 'upstream_formatter_text', 'tags',
        'extraInfo', 'url', 'stream_url'))
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    text += ' ' + str(hints.get('filename') or '')
    found = bool(_DISC_RE.search(text))
    row['_ui_is_disc'] = found
    return found

# Built once per interpreter, not once per rendered source row.  The picker can
# receive hundreds of AIOStreams results and v5.2 rebuilt this palette list for
# every ListItem crossing Kodi's Python/C++ bridge.
_NATIVE_TAGS = (
    ('2160P', 'FF1A1E2A', 'FF8AC5DC'), ('4K', 'FF1A1E2A', 'FF8AC5DC'),
    ('1080P', 'FF1A1B2A', 'FF9AAEDC'), ('720P', 'FF18201E', 'FF8AC8B4'),
    ('DV', 'FF1E1A2A', 'FFBBA6D6'),
    ('HDR10+', 'FF221C14', 'FFD8B488'), ('HDR10', 'FF221C14', 'FFD8B488'),
    ('HDR', 'FF221C14', 'FFD8B488'),
    ('HEVC', 'FF181F1A', 'FF96C2A6'), ('AV1', 'FF181F1C', 'FF8CC0AE'),
    ('H264', 'FF1B1E18', 'FFAEC596'),
    ('ATMOS', 'FF1C1828', 'FFC2AEDA'),
    ('TRUEHD', 'FF1C1828', 'FFB6A8D6'),
    ('DTS-HD', 'FF181C26', 'FF9CB4D6'), ('DTS-X', 'FF181C26', 'FF9CB4D6'),
    ('DTS', 'FF181C26', 'FF9CB4D6'), ('DD+', 'FF1A1B24', 'FFA6AECE'),
    ('DD-EX', 'FF1A1B24', 'FFA6AECE'), ('7.1', 'FF1A1B22', 'FFAEB2C6'),
    ('5.1', 'FF1A1B22', 'FFAEB2C6'),
    ('REMUX', 'FF231819', 'FFD69C9C'),
    ('BLURAY', 'FF181C26', 'FF9CB0D6'),
    ('WEB-DL', 'FF181F1C', 'FF9EC2A8'), ('WEBDL', 'FF181F1C', 'FF9EC2A8'),
    ('WEBRIP', 'FF1A1F18', 'FFAEC596'),
    ('DUBBED', 'FF211F16', 'FFD4CC9A'),
    ('MULTI', 'FF182022', 'FF9AC6C6'), ('SUBS', 'FF182022', 'FF9AC6C6'),
    # v5.10.676: Arabic sound and Arabic subtitles (stream_facts.arabic_tracks)
    ('AR-AUDIO', 'FF15281C', 'FF7FD6A0'), ('AR-SUBS', 'FF14232A', 'FF86CBE6'),
)

# Kodi on Android/TV skins commonly ships with fonts that cover Latin/Arabic
# but not CJK/Hangul/emoji/private-use glyphs. When Stremio/Plexio metadata
# returns original Korean/Japanese/Chinese text, Kodi renders it as empty
# square boxes. Keep Arabic/Latin intact, but strip scripts that are very
# likely to render as boxes in the bundled source-picker skin.
_UNSUPPORTED_KODI_FONT_RE = re.compile(
    r'[\u1100-\u11FF\u2E80-\u2EFF\u2F00-\u2FDF\u3040-\u30FF'
    r'\u3100-\u312F\u31A0-\u31BF\u3400-\u4DBF\u4E00-\u9FFF'
    r'\uA960-\uA97F\uAC00-\uD7AF\uF900-\uFAFF\U0001F300-\U0001FAFF\uE000-\uF8FF]'
)
# what an emoji leaves behind once removed (variation selectors, joiners,
# keycaps) is invisible but still takes a gap between two words
_EMOJI_REMAINS_RE = re.compile('[\u200b\u200c\u200d\u2060\u20e3\ufe00-\ufe0f]')
_VISIBLE_RE = re.compile(r'\S')
_MARKUP_RE = re.compile(r'\[/?(?:COLOR|B|I|UPPERCASE|LOWERCASE|LIGHT)\b[^\]]*\]', re.I)


def _kodi_safe_text(value, fallback=''):
    """Return text that the bundled Kodi skin is likely able to render.

    This is intentionally UI-only; it never changes the playable stream URL or
    cached metadata. It removes unsupported CJK/Hangul/emoji glyphs that show
    up as □□□ boxes in Kodi fonts, then falls back to a clean title when the
    remaining text would be mostly empty.
    """
    raw = html.unescape(str(value or ''))
    raw = _MARKUP_RE.sub(' ', raw)
    raw = _EMOJI_REMAINS_RE.sub('', raw)
    raw = raw.replace('\u200f', ' ').replace('\u200e', ' ').replace('\xa0', ' ')
    raw = ''.join(ch for ch in unicodedata.normalize('NFKC', raw) if ch == '\n' or ch == '\t' or ord(ch) >= 32)
    visible = len(_VISIBLE_RE.findall(raw))
    if not raw or not visible:
        return str(fallback or '')
    unsupported = len(_UNSUPPORTED_KODI_FONT_RE.findall(raw)) + raw.count('□') + raw.count('�')
    cleaned = _UNSUPPORTED_KODI_FONT_RE.sub(' ', raw)
    cleaned = cleaned.replace('□', ' ').replace('�', ' ')
    cleaned = re.sub(r'[\u25A0-\u25FF]+', ' ', cleaned)
    cleaned = re.sub(r'[ \t]+', ' ', cleaned)
    cleaned = re.sub(r'\n\s*\n+', '\n', cleaned).strip(' -|_/\\\n\t')
    if unsupported and (not cleaned or len(_VISIBLE_RE.findall(cleaned)) < max(4, int(visible * 0.35))):
        return str(fallback or '')
    return cleaned



_PLOT_NAN_RE = re.compile(r'(?:^|[\s•|·])(?:NaN|null|undefined|0(?:\.0)?)\s*(?:Mbps|Kbps|fps|bps)\b', re.I)
_PLOT_CH_RE = re.compile(r'\b([1-9])\s+1\b')
_PLOT_SEP_RE = re.compile(r'(?:\s*[•|·]\s*){2,}')
_PLOT_RELEASE_RE = re.compile(
    r'\b(?:2160p|1440p|1080p|720p|480p|WEB-?DL|WEB-?RIP|BLU-?RAY|BDRIP|HDTV|'
    r'REMUX|HEVC|AVC|X26[45]|H\.?26[45]|AAC|EAC-?3|DDP?[57]|ATMOS|TRUEHD|'
    r'\bMKV\b|\bMP4\b|\bSCOPE\b|HDR10?\+?|\bDV\b|FRAMESTOR|\d+(?:\.\d+)?\s*[GM]B)\b', re.I)
_PLOT_SENTENCE_RE = re.compile(r'[.!؟?…،]\s')


def _clean_header_plot(text):
    """v4.3.0: the hero 'plot' slot only ever shows a real overview.

    Search rows built from provider streams used to carry the release
    filename ('… [WEBDL-2160p HEVC 8-bit EAC3 Atmos 5 1]-SCOPE') or the
    aggregator tech line ('EAC3 • 5 1 • NaN Mbps • NaN fps') in their
    description — that junk rendered where the movie overview belongs.
    Real overviews pass through untouched (minus NaN-token cleanup).
    """
    text = str(text or '').strip()
    if not text:
        return ''
    text = _PLOT_NAN_RE.sub('', text)
    text = _PLOT_CH_RE.sub(r'\1.1', text)
    text = _PLOT_SEP_RE.sub('  •  ', text).strip(' •|·-\t')
    if not text:
        return ''
    tech_hits = len(_PLOT_RELEASE_RE.findall(text))
    looks_like_sentence = bool(_PLOT_SENTENCE_RE.search(text)) and len(text) > 80
    if tech_hits >= 2 and not looks_like_sentence:
        return ''
    return text


_RTL_STRONG_RE = re.compile(r'[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]')
_LTR_STRONG_RE = re.compile(r'[A-Za-z]')


def _bidi_anchor(text):
    """v4.3.1: pin LTR strings to LTR base direction under the Arabic UI.

    Kodi picks the paragraph direction from the first strong character; a
    release name like '3840X2160_ALQ…' starts with digits (direction-weak),
    so the Arabic UI rendered it RTL-based — visually clipping the START of
    long names ('3840' → '340'). One leading LRM fixes the base direction.
    Arabic-leading text is left untouched so Arabic labels still ellipsize
    on their natural side.
    """
    text = str(text or '')
    if not text:
        return text
    ltr = _LTR_STRONG_RE.search(text)
    rtl = _RTL_STRONG_RE.search(text)
    if ltr and (not rtl or ltr.start() < rtl.start()):
        return '\u200e' + text
    return text


_NUVIO_EMOJI = None


# ── v5.10.670: a source's languages as flag pictures (tools/src_flags.py draws the strip) ──
_FLAG_TOKEN = None
_FLAG_RUN = None
# a country whose own flag the skin carries (af3/flags/color/language/<name>.png): never a
# neighbour's, so 🇺🇸 and 🇲🇽 stay as their codes rather than show Britain's and Spain's
_FLAG_FILE = {'BG': 'bg', 'CZ': 'cs', 'DK': 'da', 'DE': 'de', 'GR': 'el', 'GB': 'en', 'ES': 'es',
              'EE': 'et', 'IR': 'fa', 'FI': 'fi', 'FO': 'fo', 'FR': 'fr', 'IL': 'he', 'IN': 'hi', 'HR': 'hr',
              'HU': 'hu', 'AM': 'hy', 'ID': 'id', 'IS': 'is', 'IT': 'it', 'JP': 'ja', 'KZ': 'kk', 'KR': 'ko',
              'LU': 'lb', 'LT': 'lt', 'LV': 'lv', 'MK': 'mk', 'MY': 'ms', 'NL': 'nl', 'NO': 'no', 'BR': 'pb',
              'PL': 'pl', 'PT': 'pt', 'RO': 'ro', 'RU': 'ru', 'SK': 'sk', 'SI': 'sl', 'AL': 'sq', 'RS': 'sr',
              'SE': 'sv', 'TH': 'th', 'TR': 'tr', 'UA': 'uk', 'VN': 'vi', 'CN': 'zh'}
# Arabic first (the user, 2026-12-14: «السعودية اهم», «هي للعربي وشيل الامارات»): Saudi Arabia's flag
# is the flag of Arabic. Every Arab country's flag in a description shows it, once (the Emirates'
# too: no flag of their own here), it leads its group and is never among what "+N" hides.
_FLAG_ARABIC = ('SA', 'AE', 'EG', 'KW', 'QA', 'BH', 'OM', 'JO', 'LB', 'SY', 'IQ', 'MA', 'DZ', 'TN', 'LY', 'YE',
                'SD', 'PS')
_FLAG_BASE = 'special://home/addons/skin.dexhub/media/'
_FLAG_SEEN = {}
FLAG_SLOTS = 12
_FLAG_AUDIO_MAX = 6
_FLAG_SUB_MAX = 5


def _flag_image(code):
    """The picture of a country's flag, '' when the skin has none (or is not installed)."""
    if code in _FLAG_ARABIC:
        rel = 'dexhub/flags/ar.png'
    elif code in _FLAG_FILE:
        rel = 'af3/flags/color/language/%s.png' % _FLAG_FILE[code]
    else:
        return ''
    path = _FLAG_BASE + rel
    if path not in _FLAG_SEEN:
        try:
            _FLAG_SEEN[path] = bool(xbmcvfs.exists(path))
        except Exception:
            _FLAG_SEEN[path] = False
    return path if _FLAG_SEEN[path] else ''


def _row_flags(raw):
    """([country codes of the sound], [of the subtitles]) a description writes as flags, in its
    order. A line's flags are the sound's until a subtitle mark (📝 💬, "Sub", "ترجمة") comes."""
    global _FLAG_TOKEN
    import re as _re
    if _FLAG_TOKEN is None:
        _FLAG_TOKEN = _re.compile(
            u'(?P<flag>[\U0001F1E6-\U0001F1FF]{2})|(?P<sub>[\U0001F4DD\U0001F4AC\U0001F524\U0001F521]'
            u'|(?i:\\bsubs?\\b|\\bsubtitles?\\b|\\bsubbed\\b)|\u062a\u0631\u062c\u0645)'
            u'|(?P<audio>[\U0001F5E3\U0001F50A\U0001F509\U0001F508\U0001F3A7\U0001F310]'
            u'|(?i:\\baudio\\b|\\bdub(?:bed)?\\b|\\bmulti\\b))')
    audio, subs = [], []
    for line in str(raw or '').replace('\r', '').split('\n'):
        into = audio
        for m in _FLAG_TOKEN.finditer(line):
            if m.group('sub'):
                into = subs
            elif m.group('audio'):
                into = audio
            else:
                pair = m.group('flag')
                code = chr(ord(pair[0]) - 0x1F1E6 + 65) + chr(ord(pair[1]) - 0x1F1E6 + 65)
                if code not in into:
                    into.append(code)
    return audio, subs


def _flag_slots(audio, subs):
    """[(picture, text)...] for the row's strip: the sound's flags, then "CC" and the subtitles'.
    A country with no picture is its code; what does not fit is "+N"."""
    def group(codes, most):
        # Arabic, then the rest as the add-on wrote them
        codes = sorted(codes, key=lambda c: 0 if c in _FLAG_ARABIC else 1)
        cells, seen = [], set()
        for code in codes:
            img = _flag_image(code)
            if img and img in seen:
                continue                             # two Arab countries, one Arabic flag
            seen.add(img)
            cells.append((img, '') if img else ('', code))
        if len(cells) <= most:
            return cells
        return cells[:most - 1] + [('', '+%d' % (len(cells) - (most - 1)))]
    slots = group(audio, _FLAG_AUDIO_MAX if subs else FLAG_SLOTS)
    if subs:
        slots.append(('', 'CC'))
        slots += group(subs, max(2, min(_FLAG_SUB_MAX if audio else FLAG_SLOTS - 1, FLAG_SLOTS - len(slots))))
    return slots[:FLAG_SLOTS]


def _nuvio_text(text, lines=3, flags='codes'):
    """v5.10.301: a stream's own name or description, clean for Kodi's fonts:
    the pictographs dropped (the TV fonts have none), each line kept.
    flags (v5.10.670): 'codes' writes a flag as its country code; 'drop' leaves the flags
    out with what separates them (the row draws them as pictures)."""
    global _NUVIO_EMOJI
    import re as _re
    if _NUVIO_EMOJI is None:
        _NUVIO_EMOJI = _re.compile(
            '[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3\u2190-\u21FF\u2300-\u23FF\u25A0-\u25FF]')
    out = []
    for line in str(text or '').replace('\r', '').split('\n'):
        if flags == 'drop':
            global _FLAG_RUN
            if _FLAG_RUN is None:
                _FLAG_RUN = _re.compile(u'(?:[ \t]*[/|,\u00B7\u2022+&-]?[ \t]*[\U0001F1E6-\U0001F1FF]{2})+')
            line = _FLAG_RUN.sub(' ', line)
        # v5.10.669: a flag is two letters to a font (🇬🇧 = G B): written as its code, so a
        # languages line reads "GB / ES / FR" instead of the "/ / /" the dropped flags left
        line = _re.sub(u'([\U0001F1E6-\U0001F1FF])([\U0001F1E6-\U0001F1FF])',
                       lambda m: chr(ord(m.group(1)) - 0x1F1E6 + 65) + chr(ord(m.group(2)) - 0x1F1E6 + 65), line)
        line = _NUVIO_EMOJI.sub('', line)
        # v5.10.434: an add-on's empty numbers ('NaN Mbps • NaN fps') leave the line
        line = _PLOT_SEP_RE.sub('  •  ', _PLOT_NAN_RE.sub('', line))
        line = _re.sub(r'\s{2,}', ' ', line).strip(' \t|·•-')
        if line:
            out.append(_kodi_safe_text(line))
        if len(out) >= lines:
            break
    return '\n'.join(out)


def _nuvio_size(value):
    """v5.10.302: Nuvio's SIZE chip text from the add-on's videoSize (bytes):
    GB with one decimal from 1 GiB, whole MB under it."""
    try:
        size = float(value or 0)
    except (TypeError, ValueError):
        return ''
    if size <= 0:
        return ''
    gib = size / (1024.0 ** 3)
    if gib >= 1:
        return ('%.1f GB' % gib).replace('.0 GB', ' GB')
    return '%d MB' % int(round(size / (1024.0 ** 2)))


def _nuvio_line_count(text, per_line):
    """How many lines Kodi will wrap this text into (v5.10.303, an estimate
    from the characters a card line holds). v5.10.449: Kodi wraps at spaces,
    so a long word ('Anywhere][WEBDL-2160p][DV') starts a line of its own;
    counted word by word, as Kodi lays it out (the plain character count
    gave the focused card a line or two too few and cut its last lines)."""
    per_line = max(1, per_line)
    count = 0
    for line in str(text or '').split('\n'):
        words = line.split()
        if not words:
            continue
        lines, used = 1, 0
        for word in words:
            size = len(word)
            if used and used + 1 + size > per_line:
                lines, used = lines + 1, 0
            if used:
                used += 1
            used += size
            while used > per_line:              # a word wider than the line
                lines, used = lines + 1, used - per_line
        count += lines
    return count


def _nuvio_lines(text):
    return '[CR]'.join(_bidi_anchor(x) for x in str(text or '').split('\n') if x)


def _fit_label(text, max_chars=52):
    """v4.3.2: pre-truncate long UI strings in code, keeping the START.

    Kodi clips overflowing label text on the paragraph-start side under the
    Arabic UI — long release names lost their beginning ('MULTI' → 'IULTI',
    'WEB' → 'B') with no ellipsis. Direction marks did not change the clip
    side in practice, so the row property itself is now guaranteed to fit:
    the unfocused layout binds this fitted value, while the focused layout
    keeps the full name and scrolls it.
    """
    text = str(text or '')
    if len(text) <= max_chars:
        return text
    return text[:max_chars - 1].rstrip() + '…'

def _kodi_safe_meta_text(value, fallback=''):
    text = _kodi_safe_text(value, fallback='')
    if text:
        return text
    return _kodi_safe_text(fallback, fallback='')



def _row_quality_blob(row):
    if isinstance(row, dict) and row.get('_ui_quality_blob') is not None:
        return row.get('_ui_quality_blob') or ''
    bits = []
    for key in ('quality', 'highlight', 'badges', 'video_bits', 'audio_bits',
                'extraInfo', 'extraInfo2', 'name', 'label2'):
        value = (row or {}).get(key)
        if isinstance(value, (list, tuple)):
            bits.extend([str(v) for v in value if v])
        elif value:
            bits.append(str(value))
    result = ' '.join(bits).upper()
    if isinstance(row, dict):
        row['_ui_quality_blob'] = result
    return result


# Elite-style image badges for the custom Dex Hub source results XML.
# These are lightweight URL properties only; Kodi's texture cache handles
# fetching/caching them and the text-chip fallback remains active if a badge
# image cannot be resolved.
# v4.8.0: community badge sets the user asked to be supported, offered as
# one-tap presets so nobody has to type a long URL on a TV remote. They are
# plain URLs — the loader treats them exactly like any pasted link.
# Each preset is (name, url, preview) — the preview is one representative
# badge from that set, so the picker can show what the set LOOKS like
# under its name instead of asking the user to guess from a URL.
ELITE_BADGE_PRESETS = (
    ('Sterzeck — Colorful & Concise',
     'https://raw.githubusercontent.com/danielsdian/ColorfulAndConcise/refs/heads/main/Sterzeck_badge.json',
     'https://raw.githubusercontent.com/kingsizew/badges/main/badge-images/resolution/4k.png'),
    ('Nosvasedis — Transparent',
     'https://gist.githubusercontent.com/nosvasedis/63b769d205bddbbef79faf8beef53c28/raw/transparent-nosvasedis-badges-nuvio',
     ''),
    ('Nosvasedis — Mono',
     'https://gist.githubusercontent.com/nosvasedis/1858e332fef11d136f76c697ea6c7439/raw/mono-nosvasedis-badges-nuvio',
     ''),
    ('Nosvasedis — Solid',
     'https://gist.githubusercontent.com/nosvasedis/7abd79424bb8981b511838524c52f097/raw/solid-nosvasedis-badges-nuvio',
     ''),
    ('Nosvasedis — Classic',
     'https://gist.githubusercontent.com/nosvasedis/7abd79424bb8981b511838524c52f097/raw/76c519d05f6518f0ed186ba802847c625ba730fa/nosvasedis-badges-nuvio',
     ''),
    ('BetterFormatter — Mono BGB',
     'https://raw.githubusercontent.com/9mousaa/BetterFormatter/main/presets/mono-bgb-sep-nodv.json',
     'https://raw.githubusercontent.com/9mousaa/BetterFormatter/main/images/mono-best-remux.png'),
)

_ELITE_BADGE_DEFAULT_JSON_URL = 'https://raw.githubusercontent.com/9mousaa/BetterFormatter/main/presets/mono-bgb-sep-nodv.json'
# v5.4.25: the builtin badge set ships inside the addon. Before this, every
# badge icon was a raw.githubusercontent.com URL that Kodi's texture cache had
# to download (26 MB of 4x PNGs) and decode per row — any GitHub hiccup left
# empty badge boxes on the Amlogic box, and cold cache paid the full transfer.
# The bundled copies are pre-trimmed and downscaled to display size (~1 MB
# total), so badges render instantly and offline. Custom preset JSONs keep
# their own absolute URLs untouched.
_ELITE_BADGE_REMOTE_BASE = 'https://raw.githubusercontent.com/leonevz/Elite-Badges/main/Badges/'
_ELITE_BADGE_BASE = _tvos_assets('special://home/addons/plugin.video.dexhub/resources/media/badges/')
_ELITE_BADGE_RULE_CACHE = {'url': '', 'ts': 0.0, 'rules': None}
_ELITE_BADGE_REFRESH_LOCK = threading.Lock()
_ELITE_GROUP_LIMITS = {
    'source': 1,
    'resolution': 1,
    'video-tech': 2,
    'video-codec': 1,
    'bit-depth': 1,
    'audio-tech': 2,
    'audio-channels': 1,
}
_ELITE_BADGE_RULES = [
    ('source', r'\bremux\b', 'remux.png'),
    ('source', r'\b(blu[\s._-]?ray|bluray|bdrip|bdremux)\b', 'blu_ray_disc.png'),
    ('source', r'\b(web[\s._-]?dl|webdl)\b', 'WEBDL_transparent_4x.png'),
    ('source', r'\b(web[\s._-]?rip|webrip)\b', 'WEBRip_transparent_4x.png'),
    ('source', r'\bhdtv\b', 'HDTV_transparent_4x.png'),
    ('source', r'\b(dvd[\s._-]?rip|dvdrip)\b', 'DVD_RIP_transparent_4x.png'),
    ('resolution', r'\b(4k|2160p|uhd|ultra\s*hd)\b', '4k_ultra_hd.png'),
    ('resolution', r'\b(1080p|fhd|full\s*hd)\b', '1080p_full_hd.png'),
    ('resolution', r'\b720p\b', '720p_hd.png'),
    ('resolution', r'\b480p\b', '480p_sd.png'),
    ('video-tech', r'\b(imax[\s._-]*enhanced)\b', 'imax_enhanced.png'),
    ('video-tech', r'\b(imax)\b(?![\s._-]*enhanced)', 'imax.png'),
    ('video-tech', r'\b(dolby\s*vision|dovi|dv)\b', 'dolby_vision.png'),
    ('video-tech', r'\b(hdr10\+|hdr10\s*plus\b|hdr\s*10\s*\+)', 'hdr10_plus.png'),
    ('video-tech', r'\b(hdr10|hdr\s*10)\b(?!\s*\+|\s*plus)', 'hdr10.png'),
    ('video-tech', r'\bhdr\b', 'hdr.png'),
    ('video-tech', r'\bsdr\b', 'SDR_transparent_4x.png'),
    ('video-codec', r'\b(hevc|h[\s._-]?265|x265)\b', 'HEVC_transparent_4x.png'),
    ('video-codec', r'\b(avc|h[\s._-]?264|x264)\b', 'AVC_transparent_4x.png'),
    ('bit-depth', r'\b(10[\s._-]?bit|10b|hi10p)\b', '10Bit_transparent_4x.png'),
    ('bit-depth', r'\b(8[\s._-]?bit|8b)\b', '8Bit_transparent_4x.png'),
    ('audio-tech', r'\b(dolby\s*atmos|atmos)\b', 'dolby_atmos.png'),
    ('audio-tech', r'\b(truehd|true\s*hd|dolby\s*truehd)\b', 'truehd.png'),
    ('audio-tech', r'\b(ddp[\s._-]*[0-9][\s._-]*[0-9]|ddp|dd\+|dolby[\s._-]*digital[\s._-]*plus|e-?ac-?3)(?![a-z])', 'dolby_digital_plus.png'),
    ('audio-tech', r'\b(dd[\s._-]*[0-9][\s._-]*[0-9]|dd|dolby[\s._-]*digital|ac-?3)(?![\s._-]*plus|\+|p|[a-z])', 'dolby_digital.png'),
    ('audio-tech', r'\b(dts[:\s._-]*x)\b', 'dts_x.png'),
    ('audio-tech', r'\b(dts[\s._-]*hd[\s._-]*ma|dtshd\s*ma|dts[\s._-]*hd[\s._-]*master)\b', 'dts_hd_master_audio.png'),
    ('audio-tech', r'\b(dts[\s._-]*hd|dtshd)(?![\s._-]*(ma|master)|ma)\b', 'dts_hd.png'),
    ('audio-tech', r'\bdts\b(?![\s._:-]*(x|hd))', 'dts.png'),
    ('audio-channels', r'\b(7\.1|7-1|8ch|8\s*channel)\b', '7_1_audio.png'),
    ('audio-channels', r'\b(5\.1|5-1|6ch|6\s*channel)\b', '5_1_audio.png'),
]
_ELITE_COMPILED_BADGE_RULES = tuple(
    (group, re.compile(pattern, re.I), _ELITE_BADGE_BASE + filename)
    for group, pattern, filename in _ELITE_BADGE_RULES
)


def _elite_badge_blob(row, tags=None):
    bits = []
    # v4.7.3: the raw formatter text FIRST — custom badges.json patterns
    # (\u265b-gated quality rules and friends) target the AIOStreams
    # formatted output, not the cleaned display name.
    for value in (row.get('badge_blob_raw'),
                  row.get('upstream_formatter_text'),
                  row.get('name'), row.get('label2'), row.get('provider'), row.get('addon'), row.get('source_site'),
                  row.get('badges'), row.get('extraInfo'), row.get('extraInfo2')):
        if value:
            bits.append(str(value))
    for seq_key in ('video_bits', 'audio_bits'):
        for item in (row.get(seq_key) or []):
            if item:
                bits.append(str(item))
    for tag in (tags or []):
        if isinstance(tag, dict) and tag.get('text'):
            bits.append(str(tag.get('text')))
    return ' '.join(bits)


def _elite_builtin_badge_rules():
    return _ELITE_COMPILED_BADGE_RULES






def elite_preset_preview(url, fallback=''):
    """First badge image of a set, for the picker's preview.

    Uses the last-good disk copy when there is one so the picker never
    blocks on a network fetch; otherwise the hardcoded fallback.
    """
    try:
        rules = _elite_rules_from_disk(url)
        if rules:
            return rules[0][2]
    except Exception:
        pass
    return fallback


def _elite_url_provenance():
    """Which layer answered — ends the guessing in the next log."""
    if _elite_url_override_read() is not None:
        return 'dexhub-file'
    if _settings_file_value('elite_badges_json_url') is not None:
        return 'settings.xml'
    try:
        if (xbmcgui.Window(10000).getProperty('dexhub.badges.url') or '').strip():
            return 'window-prop'
    except Exception:
        pass
    return 'getSetting'


def _elite_url_override_path():
    try:
        profile = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
        return os.path.join(profile, 'elite_badges_url.txt')
    except Exception:
        return ''


def _elite_url_override_read():
    """The DexHub-owned badges URL, or None when unset.

    v4.7.8: on the reporting device the Kodi settings route kept returning
    the default URL through EVERY layer that was tried — the reused
    interpreter's copy, a published window property, and finally the
    profile settings.xml itself. Rather than keep guessing which layer
    reverts it, DexHub now owns a file it writes and reads directly.
    An empty file means "use the built-in set"; no file means "fall back
    to the Kodi setting".
    """
    try:
        path = _elite_url_override_path()
        if path and os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as handle:
                return handle.read().strip()
    except Exception as exc:
        log.silent('ELITE_BADGES_OVERRIDE', exc)
    return None


def _elite_url_override_write(url):
    """Persist (or clear) the addon-owned badges URL and drop cached rules."""
    path = _elite_url_override_path()
    if not path:
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if url is None:
            if os.path.isfile(path):
                os.remove(path)
        else:
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(str(url).strip())
        _ELITE_BADGE_RULE_CACHE.clear()
        _SETTINGS_FILE_MEMO.update({'sig': None, 'values': {}})
        return True
    except Exception as exc:
        log.silent('ELITE_BADGES_OVERRIDE', exc)
        return False


# ── v5.4.4: live settings reads moved to resources/lib/live_settings.py ──
# One implementation for the whole addon: profile settings.xml first, then
# the value the service publishes, then this interpreter's copy — with a
# single default shared by all three, which is what the badges toggle
# needed. The old names stay as aliases so nothing else had to move.
from . import live_settings as _live   # noqa: E402

_SETTINGS_FILE_MEMO = _live._SETTINGS_FILE_MEMO
_settings_file_value = _live._settings_file_value


def _elite_badge_setting_url():
    """v4.7.5: read the LIVE value, not this interpreter's stale copy.

    With reuselanguageinvoker=true the plugin runs in a long-lived Python
    process whose addon-settings copy is loaded once. The settings dialog
    saves in Kodi's MAIN process, so the reused interpreter keeps handing
    back the value it started with — pasting a new badges URL changed
    nothing and the previously saved set kept rendering ("it reverts to
    the saved link and its images"). The service publishes the live value
    to a window property on every settings change (window properties are
    global and never stale); getSetting stays as the fallback.
    """
    # 0) a URL set from inside DexHub — an addon-owned file that no Kodi
    #    settings layer can revert. This exists because the settings dialog
    #    route kept handing back the default on the user's box no matter
    #    what was pasted into it.
    override = _elite_url_override_read()
    if override is not None:
        return override
    # 1) the file Kodi wrote when the dialog was confirmed
    disk = _settings_file_value('elite_badges_json_url')
    if disk is not None:
        return disk.strip()
    # 2) the value the service published on the last settings change
    try:
        live = (xbmcgui.Window(10000).getProperty('dexhub.badges.url') or '').strip()
    except Exception:
        live = ''
    if live:
        return '' if live == '-' else live
    # 3) this interpreter's own copy
    try:
        return (xbmcaddon.Addon().getSetting('elite_badges_json_url') or '').strip()
    except Exception:
        return ''


def _elite_badges_enabled():
    """Image badges: ON by default, resolved from the freshest source.

    v5.4.3: the toggle is read from the profile's settings.xml first (the
    file Kodi writes when the dialog is confirmed), then the value the
    service publishes, then this interpreter's own copy. Every one of those
    three now defaults to ON — a disagreement between them was exactly why
    ticking the box appeared to do nothing: the service published 'false'
    for an unwritten key and that beat the setting.

    Kodi caches remote textures per URL, so the cost is a one-time warm-up
    on the first big list; the local text chips remain the zero-network
    fallback for anyone who turns this off.
    """
    # v4.7.5: same staleness applies to the toggle — prefer the live value.
    return _live.live_bool('elite_badges_enabled',
                           'dexhub.badges.enabled', default=True)


def _elite_rule_entry(item, inherited_group=''):
    """One rule from a single entry, tolerant of key naming.

    v4.7.4: badge-set authors use different vocabularies — pattern/regex/
    match/expr for the test, and imageURL/imageUrl/image/icon/url/badge for
    the art. Accepting only ('pattern', 'imageURL') meant EVERY set built
    to another convention parsed to nothing and silently fell back to the
    built-in rules, which is exactly the "the first set is forced" report.
    """
    if not isinstance(item, dict):
        return None
    if item.get('isEnabled') is False or item.get('enabled') is False:
        return None
    group = str(item.get('groupId') or item.get('group') or item.get('category')
                or inherited_group or 'other').strip() or 'other'
    pattern = ''
    for key in ('pattern', 'regex', 'match', 'expr', 'expression'):
        if item.get(key):
            pattern = str(item.get(key)).strip()
            break
    image = ''
    for key in ('imageURL', 'imageUrl', 'image_url', 'image', 'icon',
                'iconURL', 'url', 'badge', 'src'):
        if item.get(key):
            image = str(item.get(key)).strip()
            break
    if not pattern or not image:
        return None
    _note_frame(image, item)
    return (group, pattern, image)


# v5.10.322 (issue #19): a badge set's colours. Sets drawn as bordered tags
# (kingsizew badge_v2: a white glyph, the tag's border gold for the best
# quality, then blue, green, orange, red) get that border around the image.
_BADGE_FRAMES = {}


def _note_frame(image, item):
    try:
        style = str(item.get('tagStyle') or item.get('style') or '').lower()
        border = item.get('borderColor') or item.get('border')
        if not border or (style and not any(s in style for s in ('border', 'outline', 'fill'))):
            return
        from .player_badges import kodi_color
        colour = kodi_color(border, '')
        if colour and not colour.startswith('00'):
            _BADGE_FRAMES[image] = colour
    except Exception:
        pass


def badge_frame(image):
    """The border colour of a badge image ('' when its set has none).
    v5.10.323: no frames drawn; the badges look as they did before 5.10.322."""
    return 


def _elite_iter_rule_entries(data, inherited_group=''):
    """Walk any of the shapes badge sets ship in: a top-level list, a
    {'filters': [...]} or {'badges'/'rules'/'items': [...]} object, those
    collections as dicts keyed by rule id, and groups that nest their own
    filters."""
    if isinstance(data, list):
        for item in data:
            for rule in _elite_iter_rule_entries(item, inherited_group):
                yield rule
        return
    if not isinstance(data, dict):
        return
    collections = []
    for key in ('filters', 'badges', 'rules', 'items'):
        if data.get(key) is not None:
            collections.append(data.get(key))
    groups = data.get('groups')
    if isinstance(groups, (list, dict)):
        group_items = groups.values() if isinstance(groups, dict) else groups
        for grp in group_items:
            if not isinstance(grp, dict):
                continue
            gid = str(grp.get('id') or grp.get('groupId') or grp.get('name') or '').strip()
            for key in ('filters', 'badges', 'rules', 'items'):
                if grp.get(key) is not None:
                    for rule in _elite_iter_rule_entries(grp.get(key), gid):
                        yield rule
    if not collections:
        # a bare rule object, or a dict keyed by rule id
        direct = _elite_rule_entry(data, inherited_group)
        if direct:
            yield direct
            return
        for value in data.values():
            if isinstance(value, dict):
                rule = _elite_rule_entry(value, inherited_group)
                if rule:
                    yield rule
        return
    for coll in collections:
        entries = coll.values() if isinstance(coll, dict) else coll
        if not isinstance(entries, (list, tuple)) and not hasattr(entries, '__iter__'):
            continue
        for item in entries:
            rule = _elite_rule_entry(item, inherited_group)
            if rule:
                yield rule


def _strip_variable_lookbehind(pattern):
    """Drop lookbehind groups Python's `re` cannot compile.

    v4.8.0: community badge sets are authored against JavaScript regex,
    which allows VARIABLE-LENGTH lookbehind — `(?<!e[-_. ]?)ac3` and
    friends. Python only accepts fixed-width lookbehind, so those rules
    raised at compile time and were dropped: on the Sterzeck set that
    silently cost the DD/AC3, AAC and Opus audio badges.

    Removing the lookbehind makes a rule slightly more permissive (an
    'eac3' release can now also match the 'ac3' badge). A marginally
    eager badge is a far better outcome than a missing one, and the
    substitution is logged so it is never a mystery.
    """
    out = []
    i = 0
    text = str(pattern or '')
    while i < len(text):
        if text.startswith('(?<!', i) or text.startswith('(?<=', i):
            depth = 0
            j = i
            while j < len(text):
                ch = text[j]
                if ch == '\\':
                    j += 2
                    continue
                if ch == '[':                       # skip character classes
                    j += 1
                    while j < len(text) and text[j] != ']':
                        j += 2 if text[j] == '\\' else 1
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                j += 1
            i = j                                   # skip the whole group
            continue
        out.append(text[i])
        i += 1
    return ''.join(out)


def _elite_compile_rules(rules):
    """v4.7.7: pre-compile every rule pattern once per load.

    A big AIOStreams list is hundreds of rows and a set like the user's is
    63 rules, so matching went through re.search(str, ...) tens of
    thousands of times per screen. Compiling up front turns each of those
    into a direct call, and a pattern that will never compile is dropped
    here instead of raising per row.
    """
    out, salvaged, dropped = [], 0, 0
    for group, pattern, image in rules or []:
        compiled = None
        for attempt, candidate in enumerate((
                pattern,
                str(pattern or '').replace('(?i)', ''),
                _strip_variable_lookbehind(pattern),
                _strip_variable_lookbehind(str(pattern or '').replace('(?i)', '')))):
            try:
                compiled = re.compile(candidate, re.I)
                if attempt >= 2:
                    salvaged += 1
                break
            except Exception:
                continue
        if compiled is None:
            dropped += 1
            continue
        out.append((group, compiled, image))
    if salvaged or dropped:
        xbmc.log('[DexHub] elite badges: %d rule(s) salvaged from JS-only regex, '
                 '%d unusable' % (salvaged, dropped), xbmc.LOGINFO)
    return out


def _elite_rules_from_json_blob(blob):
    try:
        data = json.loads(blob or '{}')
    except Exception:
        return []
    out = []
    seen = set()
    try:
        for rule in _elite_iter_rule_entries(data):
            if rule in seen:
                continue
            seen.add(rule)
            out.append(rule)
    except Exception as exc:
        log.silent('ELITE_BADGES_PARSE', exc)
    return out


def _elite_badge_rules():
    """Rules for image badges.

    The bundled/default Elite rules stay instant and offline. If the user pastes
    a different badges.json URL in settings, fetch it once per Kodi process and
    fall back to the bundled rules if the URL is slow, invalid, or unavailable.
    """
    url = _elite_badge_setting_url()
    if not url:
        return _elite_builtin_badge_rules()
    # v4.7.4: the default URL used to short-circuit to the hardcoded builtin
    # rules and was never actually fetched — so switching AWAY from it and
    # hitting any snag landed on the same built-in art, which is what made
    # the first set look mandatory. Every configured URL is fetched now; the
    # builtin set is the offline safety net only.
    if _ELITE_BADGE_RULE_CACHE.get('url') and _ELITE_BADGE_RULE_CACHE['url'] != url:
        # a real change: let this URL report its own success/failure once
        for key in ('applied_url', 'warned_url', 'fail_url'):
            _ELITE_BADGE_RULE_CACHE.pop(key, None)

    now = time.monotonic()
    cached_url = _ELITE_BADGE_RULE_CACHE.get('url')
    cached_rules = _ELITE_BADGE_RULE_CACHE.get('rules')
    cached_ts = float(_ELITE_BADGE_RULE_CACHE.get('ts') or 0.0)
    if cached_url == url and cached_rules and (now - cached_ts) < 3600:
        return list(cached_rules)
    # v4.7.2: negative memo — after a failed fetch, do not stall EVERY list
    # rebuild retrying the URL for the memo window.
    if (_ELITE_BADGE_RULE_CACHE.get('fail_url') == url
            and (now - float(_ELITE_BADGE_RULE_CACHE.get('fail_ts') or 0.0)) < 180):
        disk = _elite_rules_from_disk(url)
        return disk if disk else _elite_builtin_badge_rules()

    rules = []
    try:
        if Request is None or urlopen is None:
            raise RuntimeError('urllib unavailable')
        req = Request(url, headers={'User-Agent': 'DexHub/%s Kodi' % (ADDON.getAddonInfo('version') or '3')})
        # v4.7.2: 3s + 512KB silently truncated/failed real-world files and
        # fell back to the BUILTIN rules — which read as "I changed the JSON
        # and nothing changed". 8s / 2MB, last-good disk copy, and a one-time
        # visible warning when the custom URL cannot be used.
        with urlopen(req, timeout=8.0) as resp:
            raw = resp.read(1024 * 1024 * 2)
        try:
            text = raw.decode('utf-8')
        except Exception:
            text = raw.decode('utf-8', 'ignore')
        rules = _elite_rules_from_json_blob(text)
        if rules:
            _elite_rules_to_disk(url, text)
    except Exception as exc:
        log.silent('ELITE_BADGES_JSON', exc)
        rules = []

    if rules:
        rules = _elite_compile_rules(rules)
        _ELITE_BADGE_RULE_CACHE.update({'url': url, 'ts': now, 'rules': list(rules)})
        _ELITE_BADGE_RULE_CACHE.pop('fail_url', None)
        xbmc.log('[DexHub] elite badges: source=custom via=%s rules=%d sample=%s url=%s'
                 % (_elite_url_provenance(), len(rules),
                    (rules[0][2] if rules else '-'), url), xbmc.LOGINFO)
        _elite_notify_custom_applied_once(url, len(rules))
        return rules
    _ELITE_BADGE_RULE_CACHE.update({'fail_url': url, 'fail_ts': now})
    disk = _elite_rules_from_disk(url)
    if disk:
        xbmc.log('[DexHub] elite badges: source=disk-lastgood rules=%d url=%s' % (len(disk), url), xbmc.LOGINFO)
        return disk
    xbmc.log('[DexHub] elite badges: source=builtin-after-fail url=%s' % url, xbmc.LOGWARNING)
    _elite_warn_custom_failed_once(url)
    return _elite_builtin_badge_rules()


_ELITE_BADGE_RULES_SYNC = _elite_badge_rules


def _elite_badge_rules_nonblocking():
    """Return cached/disk rules immediately and refresh a stale URL off-UI."""
    if _elite_badge_rules is not _ELITE_BADGE_RULES_SYNC:
        return _elite_badge_rules()
    url = _elite_badge_setting_url()
    if not url:
        return _elite_builtin_badge_rules()
    now = time.monotonic()
    if (_ELITE_BADGE_RULE_CACHE.get('url') == url
            and _ELITE_BADGE_RULE_CACHE.get('rules')
            and now - float(_ELITE_BADGE_RULE_CACHE.get('ts') or 0.0) < 3600):
        return list(_ELITE_BADGE_RULE_CACHE['rules'])
    if (_ELITE_BADGE_RULE_CACHE.get('fallback_url') == url
            and _ELITE_BADGE_RULE_CACHE.get('fallback_rules')):
        fallback = list(_ELITE_BADGE_RULE_CACHE['fallback_rules'])
    else:
        fallback = _elite_rules_from_disk(url) or _elite_builtin_badge_rules()
        _ELITE_BADGE_RULE_CACHE.update({
            'fallback_url': url, 'fallback_rules': list(fallback),
        })
    # v5.10.615: every plugin call is a new Python, so the memory above is empty in each, and
    # each call fetched the rules from the internet again (the player's Sources panel: every
    # opening). A copy saved within the hour is the rules.
    try:
        if time.time() - os.path.getmtime(_elite_rules_disk_path(url)) < 3600:
            return fallback
    except OSError:
        pass
    start = False
    with _ELITE_BADGE_REFRESH_LOCK:
        if _ELITE_BADGE_RULE_CACHE.get('refreshing_url') != url:
            _ELITE_BADGE_RULE_CACHE['refreshing_url'] = url
            start = True
    if start:
        def _refresh():
            try:
                _elite_badge_rules()
            finally:
                with _ELITE_BADGE_REFRESH_LOCK:
                    if _ELITE_BADGE_RULE_CACHE.get('refreshing_url') == url:
                        _ELITE_BADGE_RULE_CACHE.pop('refreshing_url', None)
        try:
            from .runtime_tasks import submit_optional
            accepted = submit_optional(
                _refresh, key='badge-rules:%s' % str(url))
        except Exception:
            accepted = False
        if not accepted:
            with _ELITE_BADGE_REFRESH_LOCK:
                _ELITE_BADGE_RULE_CACHE.pop('refreshing_url', None)
    return fallback


def _elite_notify_custom_applied_once(url, count):
    """v4.7.3: close the feedback loop — 'I changed the JSON and nothing
    changed' was undebuggable because success and silent-fallback looked
    identical on screen."""
    if _ELITE_BADGE_RULE_CACHE.get('applied_url') == url:
        return
    _ELITE_BADGE_RULE_CACHE['applied_url'] = url
    try:
        xbmc.log('[DexHub] custom badge rules applied: %d' % count, xbmc.LOGDEBUG)
    except Exception:
        pass


def _elite_rules_disk_path(url):
    import hashlib
    digest = hashlib.sha1(str(url or '').encode('utf-8', 'replace')).hexdigest()[:10]
    prof = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
    return os.path.join(prof, 'elite_rules_%s.json' % digest)


def _elite_rules_to_disk(url, text):
    try:
        path = _elite_rules_disk_path(url)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(text)
    except Exception as exc:
        log.silent('ELITE_BADGES_DISK', exc)


def _elite_rules_from_disk(url):
    """Last-good copy of the user's custom rules — survives restarts and
    network hiccups so a temporary fetch failure never flips badges back
    to the builtin set."""
    try:
        path = _elite_rules_disk_path(url)
        if os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as handle:
                return _elite_compile_rules(_elite_rules_from_json_blob(handle.read()))
    except Exception as exc:
        log.silent('ELITE_BADGES_DISK', exc)
    return []


def _elite_warn_custom_failed_once(url):
    if _ELITE_BADGE_RULE_CACHE.get('warned_url') == url:
        return
    _ELITE_BADGE_RULE_CACHE['warned_url'] = url
    try:
        xbmc.log('[DexHub] custom badge rules unavailable; using fallback', xbmc.LOGDEBUG)
    except Exception:
        pass


def _elite_pattern_matches(pattern, text):
    try:
        if hasattr(pattern, 'search'):
            return pattern.search(text) is not None
        return re.search(pattern, text) is not None
    except Exception:
        try:
            cleaned = str(pattern or '').replace('(?i)', '')
            return re.search(cleaned, text, re.I) is not None
        except Exception:
            return False


_ELITE_RESULT_CACHE = {}
_ELITE_RESULT_CACHE_MAX = 512
# Noise that never decides a badge: sizes, seed/peer counts, durations,
# bare numbers and separators. Everything ELSE is kept, so a token this
# addon has never heard of still reaches the rules — the cache can only
# ever merge rows that differ by noise, never by a technical fact.
_ELITE_NOISE_RE = re.compile(
    # a number followed by a unit or a countable word — "24.5 GB",
    # "12 seeders", "1h 58min", "45 fps"
    r'(?i)\b\d+(?:[.,]\d+)?\s*'
    r'(?:[kmgt]i?b|bytes?|kbps|mbps|fps|hz|'
    r'min(?:ute)?s?|sec(?:ond)?s?|hrs?|hours?|h|m|s|'
    r'seed(?:er)?s?|peers?|leechers?|files?|parts?)\b'
    # or a labelled field: "size: 24.5GB", "seeders = 12"
    r'|\b(?:seed(?:er)?s?|peers?|leechers?|size|duration|age|files?|parts?)'
    r'\s*[:=]\s*\S+'
    # arrow/bolt counters and bare percentages
    r'|\d+\s*(?:\u2191|\u2193|\u26a1)\s*\d*'
    r'|\b\d{1,3}(?:[.,]\d{1,3})?\s*%')


def _elite_signature(text):
    """Collapse a stream blob to what can actually change its badges.

    v5.4.5: the previous per-row cache keyed on the FULL blob — which
    carries the file size, indexer and release group — so 300 rows of the
    same release produced 300 distinct keys and the cache never hit once.

    This strips only provable noise (sizes, seeds, durations, percentages)
    and lowercases the rest. Unknown tokens are PRESERVED: a set that keys
    on something this addon has never seen still gets its own cache entry,
    so the optimisation can never silently drop a badge.
    """
    cleaned = _ELITE_NOISE_RE.sub(' ', str(text or '').lower())
    return ' '.join(sorted(set(cleaned.split())))


# Fingerprint of the CONTENT of a rule set, cached inside the rules cache
# entry itself. An earlier version memoised on id(rules); CPython recycles
# id values once an object is freed, so a replaced set could inherit the
# previous set's fingerprint — and with it, its cached badge art. Content
# is the only safe key, and it is computed once per set, not once per row.
_ELITE_RULES_FP = {'id': None, 'fp': ''}


def _elite_rules_fingerprint(rules):
    # Memoised on a cheap CONTENT probe — length plus the first and last
    # rule — never on id(), which CPython recycles. Two different sets that
    # agree on all three are hashed in full anyway, because the probe is the
    # cache key, not the answer.
    rules = rules or ()
    probe = (len(rules),
             (rules[0][0], getattr(rules[0][1], 'pattern', ''), rules[0][2]) if rules else (),
             (rules[-1][0], getattr(rules[-1][1], 'pattern', ''), rules[-1][2]) if rules else ())
    if _ELITE_RULES_FP.get('id') == probe:
        return _ELITE_RULES_FP['fp']
    import hashlib
    digest = hashlib.sha1()
    for group, pattern, image in rules:
        digest.update(('%s\x00%s\x00%s\x1f' % (
            group, getattr(pattern, 'pattern', pattern), image)).encode('utf-8', 'replace'))
    fp = digest.hexdigest()[:12]
    _ELITE_RULES_FP.update({'id': probe, 'fp': fp})
    return fp


_PACK_FOLLOW = {'at': 0.0, 'rules': None}
_PACK_LIMITS = {}
_PACK_SHAPES = {}


def _pack_follow_rules():
    """The player's badge pack as the sources page's rules, or None (kept 5 s).

    Elite stays the page's own bundled set; any other pack the player uses
    (repository packs, Gold, Minimalist, a link) is followed while the
    Badges setting "sources page follows the player" is on."""
    now = time.monotonic()
    if now - _PACK_FOLLOW['at'] < 5.0:
        return _PACK_FOLLOW['rules']
    rules = None
    try:
        from . import player_badges as PB
        own = (ADDON.getSetting('sources_badges_json_url') or '').strip()
        follow = (ADDON.getSetting('badges_sources_follow') or 'true').lower() != 'false'
        if own or follow:
            # v5.10.162: a pack chosen for the sources page only comes first
            url = own or ADDON.getSetting('player_badges_json_url') or ''
            preset = PB.preset_of(url)
            if url and (own or (PB.style() == 'custom' and not (preset and preset[0] == 'elite'))):
                found = PB._cached_rules(url)
                rules = tuple((r['group'], r['rx'], r['image']) for r in found if r.get('image')) or None
                for r in found:
                    if r.get('image') and r.get('border') and not str(r['border']).startswith('00'):
                        _BADGE_FRAMES[r['image']] = r['border']
                _PACK_LIMITS.clear()
                _PACK_LIMITS.update((r['group'], r.get('limit', 2)) for r in found)
                _PACK_SHAPES.clear()
                _PACK_SHAPES.update((r['image'], r.get('w') or 'k12')
                                   for r in found if r.get('image'))
    except Exception as exc:
        log.silent('BADGE_PACK_FOLLOW', exc)
        rules = None
    _PACK_FOLLOW.update({'at': now, 'rules': rules})
    return rules


def _pack_name_tokens(text):
    try:
        from .player_badges import name_tokens
        return name_tokens(text)
    except Exception:
        return ''


_BADGE_RESOLUTION = re.compile(
    r'(?<![a-z0-9])(?:4320[pi]?|8k|2160[pi]?|4k|uhd|ultra[ ._-]*hd|'
    r'1080[pi]?|fhd|full[ ._-]*hd|720[pi]?|576[pi]?|540[pi]?|480[pi]?|360[pi]?|320[pi]?|240[pi]?|sd)(?![a-z0-9])', re.I)


def _badge_quality(row, text=''):
    """One resolution per source; explicit stream facts precede release hints."""
    for value in (row.get('quality'), text):
        matches = [m.group().lower() for m in _BADGE_RESOLUTION.finditer(str(value or ''))]
        for label, hints in (('8K', ('4320', '8k')), ('4K', ('2160', '4k', 'uhd', 'ultra')),
                             ('1080p', ('1080', 'fhd', 'full')), ('720p', ('720',)),
                             ('SD', ('576', '540', '480', '360', '320', '240', 'sd'))):
            if any(any(m.startswith(h) for h in hints) for m in matches):
                return label
    return ''


def _badge_resolution_text(row, text):
    quality = _badge_quality(row, text)
    if not quality:
        return text
    # Keep a formatter's surrounding markers (e.g. crown-gated JSON rules),
    # but prevent a filename and server hint from matching two resolutions.
    def replace(match):
        return match.group() if _badge_quality({}, match.group()) == quality else quality
    result = _BADGE_RESOLUTION.sub(replace, text)
    return result + ' ' + quality


def _resolution_badge_rule(group, pattern, image):
    group = str(group or '').lower()
    if group in ('resolution', 'quality', 'video-resolution'):
        return True
    # Community sets use opaque group ids. Recognise a resolution glyph by
    # its filename or rule without treating WEB/UHD source badges as quality.
    name = str(image or '').rsplit('/', 1)[-1].partition('?')[0]
    expression = str(getattr(pattern, 'pattern', pattern))
    hint = name + ' ' + expression
    if re.search(r'web|blu.?ray|remux|hdtv|source', hint, re.I):
        return False
    return bool(re.search(r'4320|2160|1080|720|576|540|480|360|\b[248]k\b|\bfhd\b|\buhd\b', hint, re.I))


def _elite_badge_images(row, tags=None, max_items=10, skip_resolution=False):
    if not _elite_badges_enabled():
        return []
    text = _badge_resolution_text(row or {}, _elite_badge_blob(row or {}, tags=tags))
    if not text:
        return []
    # v5.4.5: the key identifies the RULE SET BY ITS CONTENT, not by the URL
    # it came from. Keying on url+timestamp looked equivalent but was not:
    # rules can be replaced without either changing (a repair, a disk
    # last-good copy, a set swapped in-process), and the shared cache would
    # then hand back art built from the previous set.
    rules = _elite_badge_rules_nonblocking()
    # v5.10.144: the pack the player uses (from the repository, a link, Gold
    # or Minimalist) on the sources page too, unless switched off in Badges
    follow = _pack_follow_rules()
    if follow:
        rules = follow
        text = '%s %s' % (text, _pack_name_tokens(text))
    rules_id = _elite_rules_fingerprint(rules)
    max_items = min(int(max_items or 10), 10)
    cache_key = '%s|%s|%s|%s' % (rules_id, int(max_items or 10), bool(skip_resolution), _elite_signature(text))
    cached = (row or {}).get('_elite_badge_cache')
    if isinstance(cached, tuple) and len(cached) == 2 and cached[0] == cache_key:
        return list(cached[1])
    shared = _ELITE_RESULT_CACHE.get(cache_key)
    if shared is not None:
        if isinstance(row, dict):
            row['_elite_badge_cache'] = (cache_key, shared)
        return list(shared)
    out = []
    used_images = set()
    group_counts = {}
    used_resolution = False
    # v5.4.5: an early exit on "every group is full" was tried here and
    # REMOVED. It was worth ~11% while the signature cache below is worth
    # ~16x, and getting the saturation test exactly right across arbitrary
    # third-party sets proved fragile — one wrong reading silently drops a
    # badge. Speed that risks correctness is not worth 11%.
    for group, pattern, image_url in rules:
        resolution = _resolution_badge_rule(group, pattern, image_url)
        if resolution and (skip_resolution or used_resolution):
            continue
        if image_url in used_images:
            continue
        # v4.7.4: third-party sets use their own group ids ('gq', 'gr', …);
        # capping unknown groups at 1 truncated them to a few badges and made
        # different sets look interchangeable. Known groups keep their tuned
        # limits, unknown ones get 2.
        if group_counts.get(group, 0) >= _ELITE_GROUP_LIMITS.get(group, _PACK_LIMITS.get(group, 2)):
            continue
        if not _elite_pattern_matches(pattern, text):
            continue
        out.append(image_url)
        used_images.add(image_url)
        used_resolution = used_resolution or resolution
        group_counts[group] = group_counts.get(group, 0) + 1
        if len(out) >= max_items:
            break
    result = tuple(out)
    if len(_ELITE_RESULT_CACHE) >= _ELITE_RESULT_CACHE_MAX:
        _ELITE_RESULT_CACHE.clear()          # cheap bound; sets are small
    _ELITE_RESULT_CACHE[cache_key] = result
    if isinstance(row, dict):
        row['_elite_badge_cache'] = (cache_key, result)
    return out


# --- dexhub-407-patch ---
# Sort modes for the results drawer. Kept separate from QUALITY_FILTERS so a
# filter and a sort can be active at the same time.
SORT_MODES = [
    ('S:TRASH',    'الترتيب \u2022 TRaSH'),
    ('S:TRASHWEB', 'الترتيب \u2022 TRaSH \u00b7 WEB أول'),
    ('S:DEFAULT',  'الترتيب \u2022 المقترح'),
    ('S:SIZE',     'الترتيب \u2022 الحجم'),
    ('S:QUALITY',  'الترتيب \u2022 الجودة'),
    ('S:PROVIDER', 'الترتيب \u2022 الإضافة'),
    ('S:NAME',     'الترتيب \u2022 الاسم'),
]

_SORT_QUALITY_RANK = (
    (('2160', '4K', 'UHD'), 5),
    (('1080', 'FHD'), 4),
    (('720', 'HD'), 3),
    (('480', 'SD'), 2),
    (('360', '320', '240'), 1),
)


def _sort_mode_label(value):
    for key, label in SORT_MODES:
        if key == value:
            return tr(label)
    return tr(SORT_MODES[0][1])


def _quality_group(row):
    """4K, 1080p, 720p, SD or other: the row's quality as a group name."""
    text = str((row or {}).get('quality') or '').upper()
    if any(t in text for t in ('2160', '4K', 'UHD')):
        return '4K'
    if '1080' in text or 'FHD' in text:
        return '1080p'
    if '720' in text:
        return '720p'
    if any(t in text for t in ('480', '576', '360', '320', '240', 'SD')):
        return 'SD'
    return text.strip() or tr('أخرى')


_QUALITY_TONES = {'4K': 'FFF5B428', '1080p': 'FF50C8FF', '720p': 'FF6EE7A8', 'SD': 'FF9AA3B2'}


def _quality_tone(row):
    return _QUALITY_TONES.get(_quality_group(row), 'FF9AA3B2')



def _quality_text(value):
    """v5.10.151: one spelling per quality on the rows (4K, 1080p, 720p...)
    whatever the add-on wrote ('2160P', 'UHD', '720P'), a dash when the copy
    does not say."""
    text = str(value or '').strip()
    if not text:
        return '\u2014'
    upper = text.upper()
    if any(t in upper for t in ('4320', '8K')):
        return '8K'
    if any(t in upper for t in ('2160', '4K', 'UHD')):
        return '4K'
    match = re.match(r'^(\d{3,4})P$', upper)
    if match:
        return match.group(1) + 'p'
    return text


_TYPE_WORDS = {'USENET': 'Usenet', 'DIRECT': 'Direct', 'TORRENT': 'Torrent', 'DEBRID': 'Debrid',
               'CACHED': 'Cached', 'UNCACHED': 'Uncached', 'SILO': 'Silo', 'PLEX': 'Plex',
               'EMBY': 'Emby', 'JELLYFIN': 'Jellyfin', 'LIVE': 'Live', 'LOCAL': 'Local'}


def _nice_type(label):
    """v5.10.151: 'USENET' and 'DIRECT' written like the add-on names beside
    them in the chips (Usenet, Direct)."""
    text = str(label or '').strip()
    return _TYPE_WORDS.get(text.upper(), text) if text.isupper() else text


def _plot_full(text):
    """v5.10.449: the header's whole plot on one paragraph. Its box shows
    three lines and scrolls the rest (autoscroll), so nothing is cut."""
    return ' '.join(str(text or '').split())


_PNG_ASPECT = {}
_BADGE_MODES = {}
_BADGE_STATE = {'mode': ''}
# slot sets of the rows (sources_results.xml): 's' ten 78 wide, '' ten 110,
# 'm' four 270, 'l' three 376, every picture 26 high
_BADGE_SLOTS = {'s': 10, '': 10, 'm': 4, 'l': 3}

# List items support ordinary image/group controls, not a nested grouplist.
# Pack positions once per row; read local headers once, never on focus.
SOURCE_BADGE_HEIGHT = 22
SOURCE_BADGE_QUARTERS = (3, 4, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48)
_SOURCE_BADGE_SHAPES = {}


def _source_badge_shape(path):
    from . import badge_shapes as shapes
    known = _PACK_SHAPES.get(path)
    if known and known in shapes.CROP_CLASSES:
        return known
    cached = _SOURCE_BADGE_SHAPES.get(path)
    if cached:
        return cached
    local = str(path or '')
    if local.startswith('special://'):
        local = xbmcvfs.translatePath(local)
    size = (shapes.image_size(local) if local and
            not local.startswith(('https://', 'http://')) else None)
    trim = shapes.trim_of(local.replace('\\', '/').rsplit('/', 1)[-1], size)
    shape = shapes.width_class(size, trim) if size else 'k12'
    if shape not in shapes.CROP_CLASSES:
        ratio = float(size[0]) / size[1] if size and size[1] else 3.0
        quarters = next((q for q in SOURCE_BADGE_QUARTERS if q >= ratio * 4),
                        SOURCE_BADGE_QUARTERS[-1])
        shape = 'k%d' % quarters
    if len(_SOURCE_BADGE_SHAPES) >= 1000:
        _SOURCE_BADGE_SHAPES.clear()
    _SOURCE_BADGE_SHAPES[path] = shape
    return shape


# v5.10.303: the Nuvio page draws the badge row 1.3 times larger after the
# quality label in an 892 px text column, so it packs to 610 px of its scale
SOURCE_BADGE_LIMIT = [1170]


def _source_badge_layout(images):
    result, used = [], 0
    for image in images[:10]:
        shape = _source_badge_shape(image)
        width = int(shape[1:]) * SOURCE_BADGE_HEIGHT / 4.0
        if used + width > SOURCE_BADGE_LIMIT[0]:
            break
        result.append((image, shape))
        # Round the next origin up to four pixels; gap stays within 8..11 px.
        used += _source_badge_step(shape)
    return result


def _source_badge_step(shape):
    return ((int(shape[1:]) * SOURCE_BADGE_HEIGHT + 47) // 16) * 4


def _source_badge_moves(layout, start=0):
    """Nine additive slide bits encode each fixed image's packed origin.

    The delimiter also makes x=0 nonempty. v5.10.161: '_', not '|' (Kodi
    read the '|' inside String.Contains as an OR: every slide condition
    failed to parse and the row's badges were not drawn). Ordinary list-item controls can
    use these instant conditional animations without a nested container.
    """
    result, offset = [], max(0, int(start))
    for image, shape in layout:
        units = offset // 4
        result.append('_' + ''.join('b%d_' % (1 << bit)
                                   for bit in range(9) if units & (1 << bit)))
        offset += _source_badge_step(shape)
    return result


def _recommendation_reason(factor):
    return tr({
        'provider': 'أولوية المصدر في إعداداتك',
        'resolution': 'دقة أعلى',
        'hdr': 'تفضيل HDR في إعداداتك',
        'trash': 'أعلى درجة في TRaSH Guides',
        'access': 'نوع الوصول المباشر أو المخزن',
        'release': 'نوع الإصدار',
        'debrid': 'تفضيل Debrid في إعداداتك',
        'remembered': 'المصدر الذي اخترته سابقًا',
        'audio': 'تفضيل الصوت في إعداداتك',
        'size': 'حجم ملف أكبر عند تساوي بقية المعايير',
    }.get(factor, ''))



def _sort_size_bytes(row):
    """Parse the human size label ("12.4 GB") into bytes for ordering."""
    if isinstance(row, dict) and row.get('_ui_size_bytes') is not None:
        return float(row.get('_ui_size_bytes'))
    text = str((row or {}).get('size_label') or '').upper().replace(',', '')
    m = re.search(r'(\d+(?:\.\d+)?)\s*(TB|GB|MB|KB|B)\b', text)
    if not m:
        if isinstance(row, dict):
            row['_ui_size_bytes'] = -1.0
        return -1.0
    try:
        value = float(m.group(1))
    except (TypeError, ValueError):
        return -1.0
    result = value * {'TB': 1024.0 ** 4, 'GB': 1024.0 ** 3,
                      'MB': 1024.0 ** 2, 'KB': 1024.0, 'B': 1.0}[m.group(2)]
    if isinstance(row, dict):
        row['_ui_size_bytes'] = result
    return result


def _sort_quality_rank(row):
    blob = _row_quality_blob(row)
    for tokens, rank in _SORT_QUALITY_RANK:
        if any(t in blob for t in tokens):
            return rank
    return 0


def _sorted_rows(rows, mode, anime=False):
    """Reorder rows for the chosen mode. S:DEFAULT preserves the source/add-on order."""
    rows = list(rows or [])
    mode = str(mode or 'S:DEFAULT')
    if mode == 'S:SIZE':
        # Rows with no size go last rather than sorting as zero.
        return sorted(rows, key=lambda r: (_sort_size_bytes(r) < 0, -_sort_size_bytes(r)))
    if mode == 'S:QUALITY':
        return sorted(rows, key=lambda r: (-_sort_quality_rank(r), -_sort_size_bytes(r)))
    if mode == 'S:PROVIDER':
        return sorted(rows, key=lambda r: (str(r.get('addon') or r.get('provider') or '').upper(),
                                           -_sort_size_bytes(r)))
    if mode == 'S:NAME':
        return sorted(rows, key=lambda r: str(r.get('name') or '').upper())
    if mode in ('S:TRASH', 'S:TRASHWEB'):
        # v5.10.447: as Radarr and Sonarr choose: the resolution, then the
        # TRaSH Guides score (trash_guides; its anime scores for an anime
        # title; WEB first drops Remux and Blu-ray below WEB), then the size
        from .trash_guides import entry_score
        prefer = 'web' if mode == 'S:TRASHWEB' else ''
        return sorted(rows, key=lambda r: (-_sort_quality_rank(r), -entry_score(r, anime=anime, prefer=prefer),
                                           -_sort_size_bytes(r)))
    return rows


def _quality_filter_label(value):
    for key, label, _tokens in QUALITY_FILTERS:
        if key == value:
            return tr(label)
    return tr(value or '')


def _filter_label(value):
    value = str(value or 'ALL')
    # v5.10.105: Arabic source strings (tr maps Arabic to English only), so
    # the header reads in the viewer's language while groups are switched.
    if value == 'ALL':
        return tr('كل النتائج')
    if value.startswith('Q:'):
        return _quality_filter_label(value)
    if value.startswith('P:'):
        return tr('المزود • %s') % value[2:]
    if value.startswith('V:'):
        return tr('إضافة • %s') % value[2:]
    if value.startswith('T:'):
        return tr('النوع • %s') % value[2:]
    if value.startswith('I:'):
        return tr('المفهرس • %s') % value[2:]
    return tr(value)


def _row_matches_quality(row, filter_value):
    if filter_value == 'Q:DISC':
        return _row_is_disc(row)
    if filter_value in ('Q:FEL', 'Q:MEL'):
        return _row_fel(row) == filter_value[2:]
    blob = _row_quality_blob(row)
    return _blob_matches_quality(blob, filter_value)


def _blob_matches_quality(blob, filter_value):
    for key, _label, tokens in QUALITY_FILTERS:
        if key != filter_value:
            continue
        if key == 'Q:720P':
            return any(t in blob for t in tokens) and '1080' not in blob and '2160' not in blob and '4K' not in blob
        if key == 'Q:480P':
            return any(t in blob for t in tokens) and '720' not in blob and '1080' not in blob and '2160' not in blob and '4K' not in blob
        return any(t in blob for t in tokens)
    return False


def _row_provider_filter(row):
    provider = str((row or {}).get('addon') or (row or {}).get('source_site') or (row or {}).get('provider') or '').strip().upper()
    return ('P:%s' % provider) if provider else ''


def _row_group_name(row):
    """v4.6.1: TOP-LEVEL provider (the addon the user installed — Dexstreams,
    Arabmedia, Plex…), as opposed to _row_provider_filter's inner scraper
    (EASYNEWS SEARCH 1080P, MEDIAFUSION…). The chips strip groups on this."""
    return str((row or {}).get('provider_name_raw')
               or (row or {}).get('provider') or '').strip()


def _row_group_filter(row):
    name = _row_group_name(row).upper()
    return ('V:%s' % name) if name else ''


def _row_indexer_name(row):
    return str((row or {}).get('source_indexer') or
               (row or {}).get('indexer') or '').strip()


def _row_indexer_filter(row):
    name = _row_indexer_name(row).upper()
    return ('I:%s' % name) if name else ''



# v4.6.6: the regex-badge identity colours are BACK. The 4.6.0 rewrite
# flattened every format badge to one grey chip because the original
# per-tag fg/bg came through $INFO[ListItem…] colour attributes — the
# Kodi 22 no-per-item-resolution bug. The tag vocabulary is the closed
# _NATIVE_TAGS set, so each tag maps to one of nine colour CLASSES and the
# skin switches static-coloured label variants on the raw fmt{n}_cls key.
# Six visible slots keep the row light on ARM without changing parsed data.
_TAG_CLASS = {
    '2160P': 'res', '4K': 'res', '1080P': 'res', '720P': 'res',
    'HDR10+': 'hdr', 'HDR10': 'hdr', 'HDR': 'hdr',
    'DV': 'dv',
    'HEVC': 'codec', 'AV1': 'codec', 'H264': 'codec',
    'ATMOS': 'aud', 'TRUEHD': 'aud',
    'DTS-HD': 'aud', 'DTS-X': 'aud', 'DTS': 'aud',
    'DD+': 'aud', 'DD-EX': 'aud',
    '7.1': 'ch', '5.1': 'ch',
    'REMUX': 'remux',
    'BLURAY': 'src', 'WEB-DL': 'src', 'WEBDL': 'src', 'WEBRIP': 'src',
    'DUBBED': 'lang', 'MULTI': 'lang', 'SUBS': 'lang',
    'AR-AUDIO': 'ar_audio', 'AR-SUBS': 'ar_subs',
}


# The nine identity colours the skin used to hold as static variants.
# Keeping them here means one place to change a colour, and no per-frame
# condition in the row layout.
_TAG_CLASS_COLORS = {
    'res': 'FF8FBEDC',      # resolution — cool blue
    'hdr': 'FFD8B488',      # HDR10 / HDR10+ — muted amber
    'dv': 'FFBBA6D6',       # Dolby Vision — mauve
    'codec': 'FF9AC4A6',    # HEVC / AV1 / H264 — sage
    'aud': 'FFB4A8D8',      # Atmos / TrueHD / DTS / DD+ — lavender
    'ch': 'FFAEB2C6',       # 7.1 / 5.1 — steel
    'remux': 'FFD69C9C',    # REMUX — coral
    'src': 'FF9CB6CE',      # BluRay / WEB — soft blue
    'lang': 'FFC2C4A0',     # DUBBED / MULTI / SUBS — soft gold-green
    'ar_audio': 'FF7FD6A0', # v5.10.676: Arabic sound — green
    'ar_subs': 'FF86CBE6',  # v5.10.676: Arabic subtitles — sky blue
    'oth': 'FFDDE3EC',      # fallback — light
}


def _tag_class(text):
    return _TAG_CLASS.get(str(text or '').strip().upper(), 'oth')


def _row_type_filter(row):
    # v4.1.0: the source-type chip doubles as a filter group so users can
    # narrow to just their USENET / DEBRID / TORRENT / DIRECT / server rows.
    stype = str((row or {}).get('source_type_label') or (row or {}).get('source_type') or '').strip().upper()
    return ('T:%s' % stype) if stype else ''


def _result_identity(row):
    """Stable UI identity without reparsing or mutating the playable URL."""
    row = row if isinstance(row, dict) else {}
    key = str(row.get('stream_key') or '').strip()
    if key:
        return key
    return '|'.join(str(row.get(name) or '') for name in (
        'provider_name_raw', 'provider', 'addon', 'name', 'size_label'))


def _looks_arabic_text(value):
    text = str(value or '').strip()
    if not text:
        return False
    for ch in text:
        o = ord(ch)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0x08A0 <= o <= 0x08FF:
            return True
    return False


def _source_art_identity_key(payload=None):
    data = payload or {}
    try:
        media_type = str(data.get('media_type') or data.get('type') or '').strip().lower()
        canonical = str(data.get('canonical_id') or data.get('id') or '').strip()
        video_id = str(data.get('video_id') or '').strip()
        tmdb_id = str(data.get('tmdb_id') or '').strip()
        imdb_id = str(data.get('imdb_id') or '').strip()
        tvdb_id = str(data.get('tvdb_id') or '').strip()
        season = str(data.get('season') or '').strip()
        episode = str(data.get('episode') or '').strip()
        title = str(data.get('show_title') or data.get('originaltitle') or data.get('title') or data.get('name') or '').strip().lower()
        return '|'.join([media_type, canonical, video_id, tmdb_id, imdb_id, tvdb_id, season, episode, title])
    except Exception:
        return ''


def _source_meta_backfill(meta):
    """Fast-path metadata enrichment for the source picker window.

    NEVER hits the network. It consults TMDb Helper's local SQLite database,
    which is already populated and cached by Kodi, and prefers that artwork to
    a provider's generic backdrop.
    """
    meta = dict(meta or {})
    tmdb_id = str(meta.get('tmdb_id') or '').strip()
    imdb_id = str(meta.get('imdb_id') or '').strip()
    media_type = str(meta.get('media_type') or meta.get('type') or 'movie').strip().lower()
    if media_type in ('show', 'tv', 'anime', 'series', 'tvshow'):
        media_type = 'series'
    title = str(meta.get('originaltitle') or meta.get('title') or meta.get('name') or '').strip()
    year = str(meta.get('year') or '').strip()
    if not (tmdb_id or imdb_id or title):
        return meta

    source_poster = meta.get('poster') or ''
    source_fanart = meta.get('fanart') or meta.get('background') or source_poster or ''
    source_clearlogo = meta.get('clearlogo') or meta.get('logo') or ''

    bundle = {}
    try:
        bundle = _tmdb_art_db.get_meta_bundle_from_db(
            tmdb_id=tmdb_id,
            media_type=media_type,
            imdb_id=imdb_id,
            title=title,
            year=year,
        ) or {}
    except Exception:
        bundle = {}

    tmdb_poster = bundle.get('poster') or ''
    tmdb_clearlogo = bundle.get('clearlogo') or ''
    tmdb_fanart = bundle.get('fanart') or bundle.get('landscape') or ''

    if tmdb_poster:
        meta['poster'] = tmdb_poster
    elif source_poster:
        meta['poster'] = source_poster

    # TMDb Helper is the canonical local artwork source. Its cached backdrop is
    # already richer and usually present in Kodi's texture cache, so it should
    # win over a provider's generic poster/background without any network call.
    if tmdb_fanart:
        meta['fanart'] = tmdb_fanart
        meta['background'] = tmdb_fanart
    elif source_fanart:
        meta['fanart'] = source_fanart
        meta['background'] = source_fanart

    if tmdb_clearlogo:
        meta['clearlogo'] = tmdb_clearlogo
        meta['logo'] = tmdb_clearlogo
    elif source_clearlogo:
        meta['clearlogo'] = source_clearlogo
        meta['logo'] = source_clearlogo

    db_title = bundle.get('title') or bundle.get('name') or ''
    current_title = str(meta.get('title') or '').strip()
    if db_title and (not current_title or _looks_arabic_text(current_title)):
        meta['title'] = db_title

    # Fill the hero text from the same local TMDb Helper row. Lists and tuples
    # are preserved here; onInit normalises them for Kodi labels below.
    for target, candidates in (
            ('plot', ('plot', 'overview', 'description')),
            ('year', ('year',)), ('rating', ('rating', 'imdbRating')),
            ('genre', ('genre', 'genres')), ('studio', ('studio', 'studios')),
            ('cast', ('cast',))):
        if meta.get(target) not in (None, '', [], {}):
            continue
        for source_key in candidates:
            value = bundle.get(source_key)
            if value not in (None, '', [], {}):
                meta[target] = value
                break

    if not meta.get('fanart') and meta.get('poster'):
        meta['fanart'] = meta.get('poster')
        meta['background'] = meta.get('poster')
    return meta


def _normalize_mode(value):
    raw = str(value or '').strip().lower()
    if raw in (MODE_PLAY_SUBS, 'play_with_subtitles', 'with_subtitles', 'with-subs', 'تشغيل مع ترجمة', 'play with subtitles'):
        return MODE_PLAY_SUBS
    # Legacy/empty/ask values all become normal playback. Playback mode is now
    # controlled from settings only; no per-click prompt.
    return MODE_PLAY


class _PropRecorder(object):
    """Collects a row's ListItem properties (v5.10.165, _make_result_item)."""
    __slots__ = ('props',)

    def __init__(self):
        self.props = {}

    def setProperty(self, key, value):
        self.props[key] = value


def _offscreen_item(label, props):
    """A new ListItem for one row: offscreen (no GUI lock while it is filled),
    its properties set before the list gets it."""
    try:
        li = xbmcgui.ListItem(label=label, label2='', offscreen=True)
    except TypeError:
        li = xbmcgui.ListItem(label=label, label2='')
    for key, value in props.items():
        li.setProperty(key, value)
    return li


class SourcesWindow(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args)
        self.results = kwargs.get('results') or []
        from .stream_ranking import source_settings
        self._ranking_settings = source_settings(ADDON)
        self.meta = kwargs.get('meta') or {}
        self.retry_source = kwargs.get('retry_source')
        self.selected = None
        self.active_filter = 'ALL'
        self._open_all = False      # v5.10.612: Dex Glass's "All sources" (the theme's page takes over)
        self._handover = False      # ... and the search goes on for it
        # v5.10.612: a source card on the title page opens the page on its add-on
        try:
            from .title_sources import take_group
            _want = take_group()
            self._card_group = _want or ''       # v5.10.612: Dex Glass shows this add-on alone
            if _want:
                _group = 'V:%s' % _want.strip().upper()
                from .title_sources import take_single
                if take_single():
                    self._autoplay_group = _group     # v5.10.612: a card of one copy plays it
                    self.setProperty('flix_autoplay', tr('يبدأ التشغيل…'))
                if any(_row_group_filter(r) == _group for r in (kwargs.get('results') or []) if isinstance(r, dict)):
                    self.active_filter = _group
                else:
                    self._want_group = _group       # its rows come with the live updates
        except Exception:
            pass
        # v5.10.557: the filter panel's choice; one saved with "Keep it" starts on
        try:
            from . import source_filter
            self.smart = source_filter.remembered()
        except Exception:
            self.smart = {}
        self._smart_keep = self._smart_kept = bool(self.smart)
        # v5.10.557: the sources that failed for this title a moment ago (auto_next brought
        # the page back): moved to the end and marked
        self._failed_keys, self._failed_marks = set(), set()
        try:
            from . import auto_next
            from .skinui.osd_sources import _item_key
            _meta = self.meta if isinstance(self.meta, dict) else {}
            if not _meta.get('canonical_id'):           # the page's details may not carry the ids
                _meta = next((row for row in (kwargs.get('results') or []) if isinstance(row, dict)), {})
            self._failed_keys, self._failed_marks = auto_next.failed_marks(
                _item_key(_meta.get('canonical_id'), _meta.get('season'), _meta.get('episode')))
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        # --- dexhub-407-patch ---
        # v5.10.447: TRaSH Guides' order unless the user picked another
        try:
            self.active_sort = str(ADDON.getSetting('source_sort_mode') or 'S:TRASH') or 'S:TRASH'
        except Exception:
            self.active_sort = 'S:TRASH'
        if self.active_sort not in [k for k, _l in SORT_MODES]:
            self.active_sort = 'S:TRASH'
        self.filters = []
        self.play_mode = _normalize_mode(kwargs.get('play_mode') or MODE_ASK)
        self.play_with_subtitles = False
        self.session_key = kwargs.get('session_key') or ''
        self._session_version = 0
        self._poll_stop = threading.Event()
        self._poll_thread = None
        self._pending_lock = threading.Lock()
        self._pending_payload = None
        self._pending_art = None
        # v5.10.21: worker threads never mutate Kodi controls.  A provider
        # update posts one SendClick to an off-screen control; Kodi dispatches
        # that click on the GUI thread, where the queued snapshot is drained.
        # The Event coalesces bursts so ten providers finishing together still
        # cause only one UI wake-up.
        self._gui_wake_pending = threading.Event()
        self._meta_enrich_started = False
        # v5.4.10: onInit re-entrancy flag — True after the first full build.
        self._inited = False
        # Double-dialog guard. Once a stream is chosen and the play-mode
        # picker has been shown, ALL further input is ignored. This kills the
        # symptom where a single OK press fired both onAction(SELECT) AND
        # onClick(2000) — the second event used to re-open the picker after
        # the first had already finalized the selection.
        self._closing = False
        self._mode_dialog_open = False
        self._action_guard = {}
        # v3.9.143: timestamp of the user's last input. The session poll
        # thread auto-applies queued live results only when the user has
        # been idle, so the list fills itself without keypresses while
        # still never mutating controls mid-navigation.
        self._last_input_ts = time.monotonic()
        self._last_focus_id = None
        self._last_busy_touch = 0.0
        # Build long AIOStreams/Plex result sets in TV-friendly chunks. Kodi's
        # Python bridge is far more expensive than normal Python: creating 300
        # ListItems with dozens of properties can freeze remote navigation for
        # seconds even though only ~12 rows are visible. The remaining rows are
        # appended as the cursor approaches the end, without resetting focus.
        self._visible_rows = []
        self._rendered_count = 0
        # v5.4.13: keep initial open bounded, then append in small batches so
        # a Down press never has to construct another 30 rich ListItems at once.
        self._render_chunk = 20
        self._append_chunk = 8
        self._render_limit = self._render_chunk
        try:
            self._lite_results = str(ADDON.getSetting('lightweight_mode') or 'true').strip().lower() in ('true', '1', 'yes', 'on')
        except Exception:
            self._lite_results = True
        self._results_signature = tuple(_result_identity(r) for r in self.results if isinstance(r, dict))
        self._rendered_row_keys = []
        self._filter_signature = None
        self._chip_signature = None
        self._facet_rows = {}
        self._filters_dirty = False
        self._subtitle_status_checked_at = 0.0
        self._subtitle_status_signature = None
        # v5.10.20: live-result draining is cheap only when it is bounded.
        # Keep a small monotonic throttle so remote Up/Down can expose newly
        # arrived providers (notably Silo) without rebuilding on every Kodi
        # key callback or waiting for focus to leave the list.
        self._last_live_drain_ts = 0.0

    def _touch_interactive(self):
        now = time.monotonic()
        if (now - self._last_busy_touch) < 2.0:
            return
        self._last_busy_touch = now
        try:
            xbmcgui.Window(10000).setProperty(
                'dexhub.interactive_busy', '%.3f' % time.time())
        except Exception:
            pass

    def close(self):
        try:
            from . import page_guard
            page_guard.unwatch(self)
        except Exception:
            pass
        super().close()

    def onInit(self):
        self._touch_interactive()
        try:
            from . import page_guard        # v5.10.448: closed by something else
            page_guard.watch(self)
        except Exception:
            pass
        try:
            xbmc.log('[DexHub] scan-ui results window: onInit (inited=%s)' % bool(getattr(self, '_inited', False)), xbmc.LOGINFO)
        except Exception:
            pass
        if getattr(self, '_inited', False):
            # v5.4.10: Kodi fires onInit on EVERY window activation —
            # including the return from fullscreen playback. The controls,
            # results, properties and poll thread from the first init are
            # all still alive on this same instance, so redoing the full
            # first-time build here pushes hundreds of ListItems through
            # Kodi's Python bridge ON THE GUI THREAD at the exact moment
            # AML resets the display after playback stops. On CoreELEC
            # that stall freezes the whole box (log: GLES re-init at
            # 15:25:11.9, silence at :13.9). It also spawned a duplicate
            # DexHubSourcePoll thread per round-trip. Re-activation only
            # needs the queued live updates drained on this (GUI) thread.
            self._drain_pending_updates()
            self._update_loading_state()
            return
        self._inited = True
        if not getattr(self, '_prism', False):
            self._finish_loading_window()
        # v4.5.1: classic composition only — the search stopwatch stays for
        # the live summary strip.
        if not hasattr(self, '_search_t0'):
            self._search_t0 = time.time()
        try:
            from . import skin_theme
            skin_theme.publish_theme(self)
        except Exception:
            pass
        # XML chrome is translated through runtime properties because Kodi's
        # custom WindowXML files do not pass arbitrary labels through i18n.py.
        self.setProperty('results_label', tr('نتائج البحث'))
        self.setProperty('play_mode_prefix', tr('وضع التشغيل'))
        self.setProperty('filters_label', tr('الفلاتر'))
        self.setProperty('nav_hint_title', tr('اختصارات الريموت'))
        # v5.10.149: the best pick card and the group headers
        self.setProperty('best_label', tr('مقترح'))
        self.setProperty('nv_ready', tr('جاهز'))   # v5.10.302: the Nuvio page's Ready chip
        self.setProperty('play_label', tr('OK للتشغيل'))
        self.setProperty('nav_hint_updown', tr('أعلى / أسفل: اختيار النسخة'))
        # v5.10.105: Right and Left switch the group in place; Left on "All"
        # still opens the filters and sort drawer.
        if self.getProperty('glass_one'):
            # v5.10.612: Dex Glass on one add-on: no groups to switch; Left opens the filters
            self.setProperty('nav_hint_group', self.side(tr('يسار: الفلاتر والترتيب')))
            self.setProperty('nav_hint_filters', tr('فوق: كل المصادر'))
        else:
            self.setProperty('nav_hint_group', tr('يمين / يسار: تبديل المجموعة'))
            self.setProperty('nav_hint_filters', self.side(tr('يسار عند الكل: الفلاتر والترتيب')))
        self.setProperty('nav_hint_info', tr('معلومات: تفاصيل المصدر'))
        self.setProperty('nav_hint_menu', tr('القائمة: خيارات النتائج'))
        try:
            self.meta = _source_meta_backfill(self.meta)
        except Exception:
            self.meta = dict(self.meta or {})
        # Unify with TMDb Helper's live context: back-fill any missing art and
        # publish the aggregate ratings row (IMDb/TMDb/Trakt/RT) so DexHub shows
        # the same numbers the skin's info screen just showed.
        try:
            from . import tmdbh_context
            self.meta = tmdbh_context.enrich(self, self.meta)
        except Exception:
            pass
        # Push every visual property up-front so the XML can use $INFO
        # bindings (poster/fanart/clearlogo/title/plot). Imperative setImage
        # gets clobbered by static <texture> tags in the skin so we don't
        # rely on it as the primary path.
        _fanart = self.meta.get('fanart') or self.meta.get('background') or ''
        _clearlogo = self.meta.get('clearlogo') or ''
        # v3.9.89: route poster selection through art.clean_poster so the
        # results window uses the same TMDb-first policy as the player
        # overlay. Order: (1) MetaHub/TMDb URL when an IMDb id is known —
        # this is what TMDb Helper, the player overlay, and Cinemeta
        # all use; (2) the addon-provided URL when it's clearly not a
        # logo/icon; (3) the local portrait placeholder. The placeholder
        # is correctly proportioned 2:3 so it never renders as a banner
        # stuck at the top of an empty card.
        try:
            from .art import clean_poster
            _media_type = self.meta.get('media_type') or self.meta.get('type') or 'movie'
            _poster = clean_poster(self.meta, media_type=_media_type)
        except Exception:
            _poster = self.meta.get('poster') or ''
        _title_raw = self.meta.get('title') or self.meta.get('name') or ''
        _fallback_title = self.meta.get('originaltitle') or self.meta.get('english_title') or self.meta.get('name') or _title_raw or ''
        _title = _kodi_safe_meta_text(_title_raw, _fallback_title)
        plot_raw = self.meta.get('plot') or self.meta.get('description') or self.meta.get('overview') or ''
        _plot = _kodi_safe_meta_text(str(plot_raw)[:600], '') if plot_raw else ''
        _year = _kodi_safe_meta_text(self.meta.get('year') or '', '')
        _rating = _kodi_safe_meta_text(self.meta.get('rating') or '', '')
        _genre_raw = self.meta.get('genre') or ''
        _studio_raw = self.meta.get('studio') or ''
        if isinstance(_genre_raw, (list, tuple)):
            _genre_raw = ' / '.join(str(x) for x in _genre_raw[:3] if x)
        if isinstance(_studio_raw, (list, tuple)):
            _studio_raw = ' / '.join(str(x) for x in _studio_raw[:2] if x)
        _genre = _kodi_safe_meta_text(_genre_raw, '')
        _studio = _kodi_safe_meta_text(_studio_raw, '')
        # v5.10.105: the studios' logos replace their names when found
        if not getattr(self, '_prism', False) and self._show_studio_logos():
            _studio = ''
        # v3.9.55: namespaced art property names. Always set, even
        # to empty, so we explicitly clear any leftover from a previous
        # session of the results window — this is the fix for the
        # "previous item's poster appears briefly" issue.
        try:
            from .loading_art import page_art
            page_art()
        except Exception:
            pass
        self._set_results_backdrop(_fanart)
        self._flix_backdrop(_fanart)
        self.setProperty('dexhub.results.clearlogo', _clearlogo or '')
        self._aura_tint(_fanart)
        # v3.9.89: _poster is always either a TMDb URL, a vetted addon
        # URL, or the local portrait placeholder — never empty, never
        # landscape — so no extra fallback is needed here.
        self.setProperty('dexhub.results.poster', _poster or '')
        self.setProperty('title', _title)
        # v5.10.449: the whole plot; the box scrolls it (sources_*.xml autoscroll)
        self.setProperty('plot', _plot_full(_clean_header_plot(_plot)))
        self.setProperty('year', _year)
        self.setProperty('rating', _rating)
        self.setProperty('genre', _genre)
        self.setProperty('studio', _studio)
        try:
            home = xbmcgui.Window(10000)
            home.setProperty('dexhub.source.fanart', _fanart)
            home.setProperty('dexhub.source.clearlogo', _clearlogo)
            home.setProperty('dexhub.source.poster', _poster or _fanart or '')
            home.setProperty('dexhub.source.thumb', _poster or _fanart or '')
            home.setProperty('dexhub.source.title', _title)
            home.setProperty('dexhub.source.plot', _plot)
            home.setProperty('dexhub.source.year', _year)
            home.setProperty('dexhub.source.rating', _rating)
            home.setProperty('dexhub.source.genre', _genre)
            home.setProperty('dexhub.source.studio', _studio)
            home.setProperty('dexhub.source.key', _source_art_identity_key(self.meta))
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        try:
            self._nuvio_header(_title)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        self.setProperty('filters_visible', 'false')
        # Belt-and-braces: also push the poster image directly. Harmless
        # if the XML uses $INFO; covers skins that only honor setImage.
        try:
            self.getControl(200).setImage(_poster or _fanart or _tvos_assets('special://home/addons/plugin.video.dexhub/resources/media/default_video.png'))
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        self._build_filters()
        self._apply_filter(self.active_filter)
        self.setProperty('loading_more', 'true' if self.session_key else 'false')
        self._update_loading_state()
        if getattr(self, '_prism', False):
            self._finish_loading_window()
        self._update_play_mode_label()
        self._update_subtitle_status(force=True)
        self._start_session_poll()
        # v5.4.18: if the selected item is missing studio/clearlogo, enrich ONE
        # item asynchronously from TMDb Direct. This never blocks opening or
        # navigation and runs in parallel with the source/subtitle search.
        self._start_remote_meta_enrich()
        try:
            self.setFocusId(2000 if self._rendered_row_keys else 2200)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    @staticmethod
    def _finish_loading_window():
        try:
            from .sources_loading import results_shown
            results_shown()
        except Exception:
            pass

    def _nuvio_header(self, title):
        """v5.10.302: the left side of Nuvio TV's sources page: the show's
        name, then "S1 E3", the episode's name and its length, or for a film
        its genres and year joined with a dot."""
        meta = self.meta or {}
        show = _kodi_safe_meta_text(meta.get('show_title') or meta.get('tvshowtitle') or '', '')
        self.setProperty('nv_title', show or title or '')
        season = str(meta.get('season', '')).strip()
        episode = str(meta.get('episode', '')).strip()
        has_episode = season.isdecimal() and episode.isdecimal()
        l1 = l2 = l3 = ''
        if has_episode:
            l1 = 'S%s E%s' % (season.lstrip('0') or '0', episode.lstrip('0') or '0')
            name = (meta.get('episode_title') or meta.get('episode_name') or
                    (meta.get('title') if show and meta.get('title') != show else ''))
            l2 = _kodi_safe_meta_text(name or '', '')
            mins = 0
            for key in ('runtime', 'duration', 'episode_runtime'):
                try:
                    value = float(meta.get(key) or 0)
                except (TypeError, ValueError):
                    value = 0
                if value:
                    mins = int(value / 60) if value > 600 else int(value)
                    break
            if mins:
                l3 = ('%dh %dm' % (mins // 60, mins % 60)) if mins >= 60 else '%dm' % mins
        else:
            genre = meta.get('genre') or ''
            if isinstance(genre, (list, tuple)):
                genres = [str(g).strip() for g in genre if str(g).strip()]
            else:
                genres = [g.strip() for g in str(genre).replace(' / ', ',').replace('/', ',').split(',') if g.strip()]
            parts = genres[:4]
            year = str(meta.get('year') or '').strip()
            if year:
                parts.append(year[:4])
            l1 = '  •  '.join(_kodi_safe_meta_text(x, '') for x in parts if x)
        self.setProperty('nv_l1', l1)
        self.setProperty('nv_l2', l2)
        self.setProperty('nv_l3', l3)
        self.setProperty('nv_episode', '1' if has_episode else '')

    def _show_studio_logos(self, rows=None):
        """Up to two studio logos in the header (v5.10.105).

        A series shows its network first. Sources: TMDb Helper's cache, the
        logos a TMDb answer carried (rows), Kodi's studio packs by name. A
        pack logo is drawn as it is, a TMDb logo on a light chip. Returns
        True when at least one logo is shown.
        """
        meta = self.meta or {}
        media_type = str(meta.get('media_type') or meta.get('type') or 'movie').strip().lower()
        found = list(rows or [])
        try:
            from . import tmdbhelper
            found = (tmdbhelper.get_studio_logos_from_db(
                tmdb_id=str(meta.get('tmdb_id') or '').strip(), media_type=media_type,
                imdb_id=str(meta.get('imdb_id') or '').strip(), limit=3) or []) + found
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        names = meta.get('studio') or meta.get('studios') or []
        if isinstance(names, str):
            names = [x.strip() for x in re.split(r'\s*(?:,|/|\|)\s*', names) if x.strip()]
        try:
            from . import studio_art
            picked = studio_art.pick(found, names, limit=2)
        except Exception:
            picked = []
        if not picked:
            return False
        for index in (1, 2):
            texture, chip = picked[index - 1] if len(picked) >= index else ('', False)
            self.setProperty('studio_logo%d' % index, texture)
            self.setProperty('studio_logo%d_chip' % index, '1' if texture and chip else '')
        self._studio_logos_shown = True
        return True

    def _start_remote_meta_enrich(self):
        # v5.10.565: a title whose metadata source the user chose (Nuvio's
        # TMDb, a catalog's own) keeps its pictures, but its plot in the
        # metadata language and its ratings are still read: the catalogs of a
        # Nuvio profile carry that mark, and their plots stayed in English
        strict = self.meta.get('_dexhub_meta_source_id') not in (None, '', 'auto')
        if self.meta.get('_dexhub_helper_cache_only') and not getattr(self, '_want_ratings', False):
            # v5.10.479: Compact's ratings under the picture are read even then, in the background
            return
        if self._meta_enrich_started:
            return
        self._meta_enrich_started = True
        try:
            tmdb_id = str(self.meta.get('tmdb_id') or '').strip()
            imdb_id = str(self.meta.get('imdb_id') or '').strip()
            title = str(self.meta.get('title') or self.meta.get('name') or '').strip()
            year = str(self.meta.get('year') or '').strip()
            media_type = str(self.meta.get('media_type') or self.meta.get('type') or 'movie').strip().lower()
            needs = not (self.meta.get('studio') or self.meta.get('studios')) or not (self.meta.get('clearlogo') or self.meta.get('logo'))
            # v5.10.479: the ratings of Compact (under the picture) and
            # Classic (on top) are looked up for a title that came without
            # them; v5.10.481: or with only a few (TMDb's own score alone
            # left Classic's row with one chip): every source is asked
            want_ratings = False
            if getattr(self, '_want_ratings', False):
                from .homeui import ratings as _ratings
                home = xbmcgui.Window(10000)
                shown = [k for k in _ratings.ORDER if home.getProperty('dexhub.rating.%s' % k)]
                # v5.10.482: of the ratings the user shows (three chosen: three is all)
                picked = _ratings.chosen()
                want_ratings = len(shown) < min(4, len(picked)) or ('imdb' in picked and 'imdb' not in shown)
            # v5.10.562: the plot in the metadata language: an Arabic user saw
            # Cinemeta's English overview (TMDb was asked in English first, for its logos)
            want_arabic = False
            try:
                from .meta_source import meta_language
                plot_now = str(self.meta.get('plot') or self.meta.get('description') or self.meta.get('overview') or '')
                want_arabic = meta_language() == 'ar' and not re.search(u'[؀-ۿ]', plot_now)
            except Exception:
                want_arabic = False
            if strict:
                needs = want_ratings or want_arabic
            else:
                needs = needs or not self.meta.get('year') or want_ratings or want_arabic
            if not needs or not (tmdb_id or imdb_id or title):
                return
        except Exception:
            return
        # v5.10.165: the worker holds the window weakly. On Kodi 22 every
        # Python dialog that still exists is processed each frame, closed or
        # not (CGUIWindowManager::Process runs all dialogs; only Kodi's own
        # check whether they are open): a TMDb call slower than the user kept
        # the closed page alive, and its scrolling row name redrew the whole
        # screen meanwhile.
        import weakref
        window_ref = weakref.ref(self)

        def _worker():
            try:
                from . import tmdb_direct
                remote = tmdb_direct.meta_for(
                    tmdb_id=tmdb_id, imdb_id=imdb_id, media_type=media_type,
                    title=title, year=year) or {}
                if not isinstance(remote, dict) or not remote:
                    return
                if want_arabic:
                    local = tmdb_direct.meta_for(
                        tmdb_id=tmdb_id or str(remote.get('tmdb_id') or ''), imdb_id=imdb_id,
                        media_type=media_type, title=title, year=year, language_override='ar-SA') or {}
                    text = local.get('plot') or local.get('overview') or local.get('description')
                    if text:
                        remote = dict(remote, plot=text)
                update = {}
                if strict:
                    # the chosen source's pictures and text stay: the plot only, when it is Arabic now
                    if want_arabic and re.search(u'[\u0600-\u06FF]', str(remote.get('plot') or '')):
                        update['plot'] = remote['plot']
                    remote_keys = ()
                else:
                    remote_keys = ('poster', 'fanart', 'clearlogo', 'plot', 'year', 'rating', 'studio')
                if remote.get('studio_logos') and not strict:
                    update['studio_logos'] = list(remote.get('studio_logos') or [])
                for key in remote_keys:
                    value = remote.get(key)
                    if key == 'plot' and not value:
                        value = remote.get('overview') or remote.get('description')
                    if value not in (None, '', [], {}):
                        update[key] = value
                genres = remote.get('genre') or remote.get('genres') or ''
                if isinstance(genres, (list, tuple)):
                    genres = ' / '.join(str(g) for g in genres[:3] if g)       # v5.10.479: not ['Family', ...]
                if genres and not strict:
                    update['genre'] = genres
                window = window_ref()
                if update and window is not None:
                    window._queue_art_update(update)
                if want_ratings and window is not None:
                    from .homeui import ratings as _ratings
                    from . import tmdbh_context
                    found = _ratings.collect(tmdb_id=tmdb_id or str(remote.get('tmdb_id') or ''),
                                             imdb_id=imdb_id or str(remote.get('imdb_id') or ''),
                                             media_type='series' if media_type in ('series', 'tv', 'show', 'episode') else 'movie',
                                             network=True, full=True)
                    window = window_ref()
                    if found and window is not None:
                        tmdbh_context.publish_ratings(window, {'ratings': found})
            except Exception as exc:
                try:
                    xbmc.log('[DexHub] async TMDb header enrich skipped: %s' % exc, xbmc.LOGDEBUG)
                except Exception:
                    pass
        try:
            from .runtime_tasks import submit_optional
            submit_optional(
                _worker,
                key='source-header-meta:%s:%s:%s' % (
                    media_type, tmdb_id or imdb_id or title, year))
        except Exception:
            pass

    def _update_loading_state(self):
        from .search.status_view import search_status
        done = self.getProperty('loading_more') != 'true'
        if not done and hasattr(self, '_search_finished_at'):
            del self._search_finished_at
        status = search_status(done, len(self._scoped(self.results)),
                               getattr(self, '_search_pending', None),
                               getattr(self, '_search_failed', 0), tr=tr)
        if status != getattr(self, '_search_status_signature', None):
            self._search_status_signature = status
            for key, value in zip(('title', 'detail', 'color', 'state'), status):
                self.setProperty('dexhub.search.' + key, value)
        # Completion can arrive without a new row; remove the old '+' without
        # rebuilding ListItems or changing selection.
        if hasattr(self, '_visible_rows'):
            self.setProperty('total_results', str(len(self._visible_rows or [])) + ('' if done else ' +'))
        label = tr('جار جلب نتائج إضافية...') if self.getProperty('loading_more') == 'true' else ''
        self.setProperty('loading_label', label)
        # v4.4.0: live search summary for the header strip.
        try:
            rows = self.results if isinstance(self.results, list) else []
            providers = len({str(r.get('provider_name') or r.get('provider') or '?')
                             for r in rows if isinstance(r, dict)})
            if done and not hasattr(self, '_search_finished_at'):
                self._search_finished_at = time.time()
            elapsed = getattr(self, '_search_finished_at', time.time()) - getattr(self, '_search_t0', time.time())
            done = not str(label or '').strip()
            parts = []
            if providers:
                parts.append('%d %s' % (providers, tr('مصادر')))
            total = len(rows)
            if total:
                parts.append(tr('%d نتيجة') % total if total != 1 else '1 %s' % tr('نتيجة'))
            parts.append('%.1f%s' % (elapsed, tr('ث')))
            summary = '  •  '.join(parts)
            # v4.6.1: no check-mark glyph (U+2713) prefix here — it renders
            # as a tofu box in the active skin font on CoreELEC.

            self.setProperty('dexhub.search.summary', summary)
            self.setProperty('dexhub.search.done', '1' if done else '')
        except Exception:
            pass
        if getattr(self, '_halo', False):
            self._update_halo_search(done)

    _HALO_BAR = 560

    def _update_halo_search(self, done):
        """v5.10.439: the Halo page's search card: add-ons answered of all,
        seconds, the add-on that answered last and the progress line."""
        try:
            home = xbmcgui.Window(10000)
            try:
                total = int(home.getProperty('dexhub.search.total') or 0)
            except ValueError:
                total = 0
            try:
                t0 = float(home.getProperty('dexhub.search.t0') or 0) or getattr(self, '_search_t0', time.time())
            except ValueError:
                t0 = getattr(self, '_search_t0', time.time())
            pending = getattr(self, '_search_pending', None)
            pending = max(0, int(pending or 0)) if pending is not None else 0
            total = max(total, pending)
            answered = total - pending if total else 0
            if done:
                answered = total
            pct = int(round(100.0 * answered / total)) if total else (100 if done else 0)
            end = getattr(self, '_search_finished_at', None) if done else None
            props = {
                'halo_searching': '' if done else '1',
                'halo_pct': '%d%%' % pct,
                'halo_addons': ('%d / %d %s' % (answered, total, tr('إضافات'))) if total else '',
                'halo_elapsed': '%.1f %s' % (max(0.0, (end or time.time()) - t0), tr('ث')),
                'halo_checking': ('%s  %s' % (tr('يفحص الآن:'), self._search_last))
                                 if (not done and getattr(self, '_search_last', '')) else '',
                'halo_found': str(len(getattr(self, '_visible_rows', None) or self.results or [])),
            }
            for key, value in props.items():
                if self.getProperty(key) != value:
                    self.setProperty(key, value)
            try:
                self.bar(2450, max(8, int(self._HALO_BAR * pct / 100.0)))
            except Exception:
                pass
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    _PRISM_BAR = 660

    def _prism_bar(self, counts):
        """v5.10.447: Prism's share bar: one part each for 4K, 1080p, 720p
        and SD as wide as its share of the results (controls 2461-2464,
        only on the Prism page)."""
        if not getattr(self, '_prism', False):
            return
        parts = [(2461 + i, counts.get(k, 0)) for i, k in enumerate(('4k', '1080', '720', 'sd'))]
        total = sum(c for _cid, c in parts)
        shown = [(cid, c) for cid, c in parts if c]
        room = self._PRISM_BAR - 4 * max(0, len(shown) - 1)
        x = 24
        try:
            for cid, count in parts:
                ctl = self.getControl(cid)
                if not count:
                    ctl.setVisible(False)
                    continue
                width = max(6, int(round(room * count / float(total))))
                if (cid, count) == shown[-1]:
                    width = max(6, 24 + self._PRISM_BAR - x)
                if self.rtl_on:         # v5.10.678: 4K at the right end
                    self.bar((2461, cid), width, x - 24)
                else:
                    ctl.setPosition(x, 120)
                    ctl.setWidth(width)
                ctl.setVisible(True)
                x += width + 4
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _set_results_backdrop(self, url):
        if getattr(self, '_prism', False):
            from .image_policy import cap_url
            url = cap_url(url, 'w1280')
        value = _kodi_safe_text(url or '')
        if self.getProperty('dexhub.results.fanart') != value:
            self.setProperty('dexhub.results.fanart', value)

    def _aura_tint(self, url):
        """v5.10.560: the Aura page's colour bloom: the backdrop's own colour (art_colour), read in
        the background; Lucent's pale glow until then, and for a picture with no colour of its own.
        v5.10.574: every theme but Classic has it (they all take Aura's colours)."""
        if getattr(self, '_prism', False):
            return  # Prism uses a fixed, dim accent in both windows.
        if not (getattr(self, '_aura', False) or getattr(self, '_bloom', False)):
            return
        # on Home: the page's XML reads it there, so the filter panel open over the page (the active
        # window then) does not turn the glows white
        home = xbmcgui.Window(10000)
        if not getattr(self, '_aura_tint_set', False):
            self._aura_tint_set = True
            home.setProperty('dexhub.aura.tint', '40D6F0FF')
            home.setProperty('dexhub.aura.tint2', '26D6F0FF')
        url = str(url or '').strip()
        if not url or url == getattr(self, '_aura_tint_url', ''):
            return
        self._aura_tint_url = url

        def read():
            try:
                from . import art_colour
                found = art_colour.colour(url) or {}
                accent = str(found.get('accent') or '')
                if len(accent) == 8 and getattr(self, '_aura_tint_url', '') == url:
                    home.setProperty('dexhub.aura.tint', '73' + accent[2:])
                    home.setProperty('dexhub.aura.tint2', '40' + accent[2:])
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        threading.Thread(target=read, name='DexHub-aura-tint').start()

    def _halo_stop_search(self):
        """Keep what was found and stop asking the add-ons still searching."""
        if self.session_key:
            try:
                source_session.close(self.session_key)
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        self.setProperty('loading_more', 'false')
        self._update_loading_state()
        try:
            self.setFocusId(2000)
        except Exception:
            pass

    def _halo_quality_tile(self, control_id):
        value = {2411: 'Q:2160P', 2412: 'Q:1080P', 2413: 'Q:720P', 2414: 'Q:480P', 2415: 'Q:FEL'}.get(control_id)
        if not value:
            return
        if self.active_filter == value:
            value = 'ALL'
        self._apply_filter(value)

    def _halo_settings(self):
        """The gear: the search and sources theme, from the page itself."""
        from .ui_preferences import OPTIONS, value as pref_value, set_value
        try:
            from .i18n import is_english
            en = is_english()
        except Exception:
            en = False
        choices = OPTIONS['sources_row_style'][1]
        # v5.10.574: all but Classic in Aura's colours, each its own layout
        names = {'full': (('Prism', 'Prism'), ('البيانات كاملة: سطور الإضافة نفسها مثل Nuvio TV، وإحصاء المصادر، وشاراتك الخاصة',
                                               "Full details: the add-on's own lines like Nuvio TV, the sources' count, your own badges")),
                 'compact': (('بوستر', 'Poster'), ('البوستر والقصة والتقييمات يسار، والمصادر مختصرة بشاراتك الخاصة',
                                                    'The poster, plot and ratings on the left, short rows with your own badges')),
                 'halo': (('Halo', 'Halo'), ('شاراته ملونة بالكلام، والمصدر المحدد يكبر سطر سطر ويبين سطور الإضافة',
                                             'Coloured badges in words; the selected source grows a line at a time with the add-on\'s lines')),
                 'aura': (('Aura', 'Aura'), ('الخلفية واضحة والألواح زجاج: كل مصدر بالكلام مع شاراته الملونة، وتفاصيل الملف المحدد كمربعات',
                                             'Clear artwork under glass panels: each source in words with coloured badges, and the selected file\'s details as tiles')),
                 'classic': (('كلاسيكي', 'Classic'), ('التصميم السابق: البوستر يسار، وكل التقييمات فوق بكبسولات زجاج',
                                                      'The earlier page: the poster on the left, every rating on top as glass chips')),
                 # v5.10.612: Flix's source cards
                 'flix': (('Flix', 'Flix'), ('بطاقات مثل Flix: الجودة بخط عريض، والصورة والصوت كبسولات خفيفة، وتحديد أبيض',
                                             'Cards like Flix: the quality in heavy type, picture and sound as soft pills, white focus')),
                 'glass': (('Dex Glass', 'Dex Glass'), ('لوح زجاجي فوق صفحة العمل: الإضافات والجودة والفلاتر فوق، والنسخ بطاقات عريضة',
                                                        'A glass sheet over the title page: add-ons, quality and filters on top, the copies as wide cards'))}
        current = pref_value('sources_row_style')
        pick = -2
        try:
            # v5.10.612: the themes as pictures, as the Control Centre shows them
            from .homeui.control import preview_cards
            from .homeui.options import choose
            options = [(c, names.get(c, ((c, c),))[0][1 if en else 0]) for c in choices]
            at = choices.index(current) if current in choices else 0
            cards = preview_cards('sources_style', options, at, tr)
            if cards:
                pick = choose(OPTIONS['sources_row_style'][3 if en else 2], cards, preselect=at, layout='gallery')
        except Exception as exc:
            xbmc.log('[DexHub] theme gallery: %s' % exc, xbmc.LOGWARNING)
        if pick == -2:
            items = []
            for c in choices:
                (ar, enl), (ard, end) = names.get(c, ((c, c), ('', '')))
                item = xbmcgui.ListItem(label=(enl if en else ar) + ('  ✓' if c == current else ''), label2=end if en else ard)
                items.append(item)
            pick = xbmcgui.Dialog().select(OPTIONS['sources_row_style'][3 if en else 2], items, useDetails=True,
                                           preselect=choices.index(current) if current in choices else 0)
        if pick < 0 or choices[pick] == current:
            return
        set_value('sources_row_style', choices[pick])
        xbmcgui.Dialog().notification('Dex Hub', 'Next time you open the sources' if en else 'يتغيّر من المرة الجاية',
                                      time=3000, sound=False)

    def _update_subtitle_status(self, force=False):
        """Publish the shared source-scan subtitle job without blocking UI."""
        now = time.monotonic()
        # Kodi may call both onAction and onFocus for one Up/Down press.  The
        # old implementation crossed the Python/C++ boundary four times per
        # keypress just to rewrite an unchanged countdown.  A 500ms sample is
        # still visually live while keeping navigation free of that work.
        if (not force and
                now - float(self._subtitle_status_checked_at or 0.0) < 0.50):
            return
        self._subtitle_status_checked_at = now
        try:
            from .playback.subtitle_files import subtitle_prefetch_status
            status = subtitle_prefetch_status(
                self.meta.get('media_type') or 'movie',
                self.meta.get('canonical_id') or '',
                self.meta.get('season'), self.meta.get('episode'))
        except Exception:
            status = {'exists': False, 'budget': 15.0}
        budget = int(round(float(status.get('budget') or 15.0)))
        if status.get('running'):
            remaining = max(0, int(__import__('math').ceil(
                float(status.get('remaining') or 0.0))))
            label = tr('الترجمة: جار البحث — متبقٍ %s ث من %s') % (
                remaining, budget)
            ready = ''
        elif status.get('ready') and int(status.get('count') or 0) > 0:
            label = tr('الترجمة: %s جاهزة') % int(status.get('count') or 0)
            ready = '1'
        elif status.get('ready'):
            label = tr('الترجمة: اكتمل البحث دون نتيجة خلال %s ث') % budget
            ready = ''
        else:
            label = tr('الترجمة: عند الطلب')
            ready = ''
        signature = (label, ready)
        if signature == self._subtitle_status_signature:
            return
        self._subtitle_status_signature = signature
        self.setProperty('dexhub.subtitle.status', label)
        self.setProperty('dexhub.subtitle.ready', ready)

    def _apply_session_payload(self, payload):
        if not isinstance(payload, dict):
            return
        rows = payload.get('entries') or []
        rows_changed = False
        if isinstance(rows, list):
            # v5.4.13: source_session often hands the picker the exact same
            # rows it already received at construction. Rebuilding filters and
            # crossing Kodi's ListItem bridge for an identical snapshot creates
            # a visible hitch for no UI change. Compare stable row identities
            # first and only rebuild when the result set actually changed.
            signature = tuple(_result_identity(r) for r in rows if isinstance(r, dict))
            rows_changed = signature != getattr(self, '_results_signature', ())
            if rows_changed:
                self.results = rows
                self._results_signature = signature
                self._flix_autoplay(done=bool(payload.get('done')))
                _want = getattr(self, '_want_group', '')
                if _want and str(self.active_filter or 'ALL') == 'ALL' and \
                        any(_row_group_filter(r) == _want for r in rows if isinstance(r, dict)):
                    self._want_group = ''           # v5.10.612: the card's add-on answered
                    self.active_filter = _want
                    self.setProperty('halo_qf', _want)
                    try:
                        self._build_filters()       # the new rows' groups, so the choice is kept below
                        self._build_provider_chips()   # and its chip lit, not All
                    except Exception as _silent_exc:
                        log.silent('RESULTS_WIN', _silent_exc)
        done = bool(payload.get('done'))
        self._search_pending = payload.get('search_pending')
        self._search_failed = payload.get('search_failed', 0)
        self._search_last = payload.get('search_last') or getattr(self, '_search_last', '')
        self.setProperty('loading_more', 'false' if done else 'true')
        # v3.9.263: live provider tally (Fen Light-style) — "AIOStreams: 12 |
        # Torrentio: 8". Updates as each provider's results stream in, so a
        # silent provider is visible at a glance.
        try:
            from .search.source_summary import provider_stats_line
            stats = provider_stats_line(self._scoped(self.results))
            self.setProperty('dexhub.results.provider_stats', stats)
            self.setProperty('provider_stats', stats)
        except Exception:
            pass
        self._update_loading_state()
        if rows_changed:
            old_active = self.active_filter or 'ALL'
            self._build_filters()
            active = old_active if old_active in set(self.filters or ['ALL']) else 'ALL'
            self._apply_filter(active)

    def _queue_session_payload(self, payload):
        if not isinstance(payload, dict):
            return
        try:
            with self._pending_lock:
                self._pending_payload = payload
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
    def _queue_art_update(self, art):
        if not isinstance(art, dict):
            return
        try:
            with self._pending_lock:
                self._pending_art = art
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _request_gui_drain(self):
        """Post a single lightweight wake-up to Kodi's GUI thread.

        WindowXML controls are not thread-safe, so the source-session poller
        only queues data.  SendClick is a Kodi GUI built-in and targets the
        active window when the window id is omitted.  Control 2999 is an
        off-screen button in sources_results.xml; its onClick callback drains
        the latest coalesced payload without moving focus or synthesising a
        remote-navigation action.
        """
        if self._closing or self._poll_stop.is_set():
            return
        try:
            if self._gui_wake_pending.is_set():
                return
            self._gui_wake_pending.set()
            xbmc.executebuiltin('SendClick(2999)')
        except Exception as exc:
            try:
                self._gui_wake_pending.clear()
            except Exception:
                pass
            log.silent('RESULTS_WIN', exc)

    def _drain_pending_updates(self):
        payload = None
        art = None
        try:
            with self._pending_lock:
                payload = self._pending_payload
                art = self._pending_art
                self._pending_payload = None
                self._pending_art = None
        except Exception:
            payload = None
            art = None
        if art:
            try:
                # Only overwrite when the async fetch actually produced art —
                # never clobber the carried-over backdrop/logo with empty.
                if art.get('poster'):
                    self.setProperty('dexhub.results.poster', _kodi_safe_text(art.get('poster') or ''))
                if art.get('fanart'):
                    self._set_results_backdrop(art['fanart'])
                    self._flix_backdrop(art.get('fanart'))
                    self._aura_tint(art.get('fanart'))
                if art.get('clearlogo'):
                    self.setProperty('dexhub.results.clearlogo', _kodi_safe_text(art.get('clearlogo') or ''))
                # v3.9.144: hero TEXT filled from the same TMDb meta_for call.
                if art.get('plot'):
                    _cleaned_plot = _clean_header_plot(art.get('plot'))
                    if _cleaned_plot:
                        self.setProperty('plot', _plot_full(_cleaned_plot))
                if art.get('year'):
                    self.setProperty('year', _kodi_safe_text(art.get('year') or ''))
                if art.get('genre'):
                    self.setProperty('genre', _kodi_safe_text(art.get('genre') or ''))
                if art.get('rating'):
                    self.setProperty('rating', _kodi_safe_text(art.get('rating') or ''))
                if art.get('studio') and not getattr(self, '_studio_logos_shown', False):
                    self.meta['studio'] = art.get('studio')
                    if self._show_studio_logos(art.get('studio_logos')):
                        self.setProperty('studio', '')
                if art.get('studio') and not getattr(self, '_studio_logos_shown', False):
                    _studio_update = art.get('studio')
                    if isinstance(_studio_update, (list, tuple)):
                        _studio_update = ' / '.join(str(x) for x in _studio_update[:2] if x)
                    _studio_update = str(_studio_update or '').strip()
                    if _studio_update:
                        self.setProperty('studio', _studio_update)
                        try:
                            xbmcgui.Window(10000).setProperty('dexhub.source.studio', _studio_update)
                        except Exception:
                            pass
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        if payload:
            try:
                self._apply_session_payload(payload)
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)

    def _poll_session(self):
        while not self._poll_stop.is_set():
            try:
                # Condition-backed wait: wake on a real provider update rather
                # than opening/checking the session cache every 400ms.
                payload = source_session.wait_for_update(
                    self.session_key, self._session_version,
                    timeout=0.5, default=None) or {}
                version = int(payload.get('version') or 0)
                if payload and version != self._session_version:
                    self._session_version = version
                    # Do not mutate Kodi controls from this worker thread
                    # WHILE the user is navigating. Queue the payload; it is
                    # applied either by onAction/onClick on the dialog thread
                    # or by the idle auto-apply below.
                    self._queue_session_payload(payload)
                    # v5.10.21: make late Silo/Plex/Emby rows visible
                    # automatically, but debounce until remote movement has
                    # been idle briefly. Rebuilding/appending ListItems during
                    # repeated Up/Down presses is the main source of cursor
                    # hitching on slower Kodi devices.
                    while (not self._poll_stop.is_set() and
                           (time.monotonic() - self._last_input_ts) < 0.30):
                        self._poll_stop.wait(0.05)
                    self._request_gui_drain()
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
            # Kodi controls are not thread-safe. The worker only queues data;
            # onFocus/onAction/onClick drain it on Kodi's dialog thread.

    def _start_session_poll(self):
        if not self.session_key:
            self.setProperty('loading_more', 'false')
            return
        if self._poll_thread is not None and self._poll_thread.is_alive():
            # v5.4.10: guard against duplicate pollers. Before the onInit
            # re-entry fix, every fullscreen round-trip leaked one thread.
            return
        try:
            payload = source_session.get(self.session_key) or {}
        except Exception:
            payload = {}
        if payload:
            self._session_version = int(payload.get('version') or 0)
            self._apply_session_payload(payload)
        else:
            self.setProperty('loading_more', 'true')
            self._update_loading_state()
        try:
            self._poll_thread = threading.Thread(target=self._poll_session, name='DexHubSourcePoll', daemon=True)
            self._poll_thread.start()
        except RuntimeError as exc:
            # Thread quota exhausted. Do not crash the picker; show the initial
            # results and mark the live background refresh as finished.
            self._poll_thread = None
            self.setProperty('loading_more', 'false')
            self._update_loading_state()
            try:
                xbmc.log('[DexHub] source picker live poll disabled: %s' % exc, xbmc.LOGWARNING)
            except Exception:
                pass

    def _scoped(self, rows):
        """v5.10.612: Dex Glass opened from a source card: the page is that add-on's alone, so
        every filter, count and choice works inside it (another add-on's copy never shows)."""
        scope = getattr(self, '_scope', '')
        rows = rows or []
        if not scope:
            return rows
        return [row for row in rows if isinstance(row, dict) and _row_group_filter(row) == scope]

    def _build_filters(self):
        # One pass builds every section and its row membership. Older builds
        # rescanned a 300-row list once per quality/type/provider, which made
        # opening the drawer or choosing a section visibly pause on TV boxes.
        rows = [row for row in self._scoped(self.results) if isinstance(row, dict)]
        facets = {'ALL': rows}
        order = {'Q': [], 'T': [], 'V': [], 'P': []}
        seen = {'ALL'}
        quality_order = [key for key, _label, _tokens in QUALITY_FILTERS]
        for row in rows:
            candidates = []
            quality_blob = _row_quality_blob(row)
            for quality in quality_order:
                if _blob_matches_quality(quality_blob, quality):
                    candidates.append(quality)
            if _row_is_disc(row):
                candidates.append('Q:DISC')
            if _row_fel(row):
                candidates.append('Q:' + _row_fel(row))
            candidates.extend((
                _row_type_filter(row), _row_group_filter(row),
                _row_provider_filter(row),
            ))
            for value in candidates:
                if not value:
                    continue
                facets.setdefault(value, []).append(row)
                if value not in seen:
                    seen.add(value)
                    order.setdefault(value[:1], []).append(value)
        values = (['ALL'] +
                  [key for key in quality_order if key in facets] +
                  order['T'] + order['V'] + order['P'])
        self._facet_rows = facets
        self.filters = values
        _discs = len(facets.get('Q:DISC') or ())
        if _discs:
            try:                                      # v5.10.612: the Full Disc collection learns the title
                _m = self.meta if isinstance(self.meta, dict) else {}
                if str(_m.get('mediatype') or _m.get('media_type') or 'movie') in ('movie', ''):
                    from . import disc_library
                    disc_library.add(_m.get('imdb_id') or _m.get('imdbnumber') or '', _m.get('title') or '',
                                     _m.get('year') or '')
            except Exception:
                pass
        if _discs != getattr(self, '_logged_discs', -1):
            self._logged_discs = _discs
            # v5.10.548: says in kodi.log why the Full disc filter is or is not there
            xbmc.log('[DexHub] source filters: %d rows, %d full disc' % (len(rows), _discs), xbmc.LOGINFO)
        try:
            control = self.getControl(2100)
        except Exception:
            control = None
        previous_value = ''
        previous_pos = 0
        if control is not None:
            try:
                previous_pos = int(control.getSelectedPosition())
                previous_item = control.getSelectedItem()
                previous_value = (previous_item.getProperty('filter_value')
                                  if previous_item else '')
            except Exception:
                pass
        items = []
        item_specs = []
        # --- dexhub-407-patch --- sort entries head the drawer
        for sort_key, _sort_label in SORT_MODES:
            marker = '> ' if sort_key == self.active_sort else '   '
            label = '%s%s' % (marker, _sort_mode_label(sort_key))
            item_specs.append((sort_key, label))
        for name in values:
            item_specs.append((name, _filter_label(name)))
        signature = tuple(item_specs) + (getattr(self, 'active_filter', 'ALL'),)
        # Live providers frequently publish a new payload with the same filter
        # vocabulary. Do not reset the Kodi control (and its cursor) then.
        if signature == getattr(self, '_filter_signature', None):
            return
        self._filter_signature = signature
        restore_idx = -1
        # v5.10.438: the Halo drawer shows sections, the chosen entry and counts
        try:
            from .i18n import is_english
            _en = is_english()
        except Exception:
            _en = False
        _sections = {'S': ('الترتيب', 'Sort'), 'A': ('عرض', 'Show'), 'Q': ('الجودة', 'Quality'),
                     'T': ('النوع', 'Type'), 'V': ('الإضافة', 'Add-on'), 'P': ('المزود', 'Provider'),
                     'I': ('المفهرس', 'Indexer')}
        _last_section = None
        item_values = []
        for idx, (filter_value, label) in enumerate(item_specs):
            # v5.10.165: fresh items, filled before the list gets them: offscreen
            _v = str(filter_value or '')
            if idx < len(SORT_MODES):
                _sec, _active, _plain = 'S', _v == self.active_sort, _sort_mode_label(_v)
            else:
                _sec = 'A' if _v == 'ALL' else (_v[:1] if _v[1:2] == ':' and _v[:1] in 'TVPI' else 'Q')
                _active = _v == getattr(self, 'active_filter', 'ALL')
                _plain = _v[2:] if _sec in ('T', 'V', 'P', 'I') else label
            _count = len(facets.get(_v) or ()) if _sec != 'S' else 0
            _props = {'label': label, 'filter_value': filter_value,
                      'halo_label': _plain, 'halo_active': '1' if _active else '',
                      'halo_count': str(_count) if _count else '',
                      'halo_section': (_sections[_sec][1 if _en else 0]
                                       if _sec != _last_section else '')}
            if getattr(self, '_halo', False):
                # Halo: the section is a row of its own (Kodi lays a list row
                # out by the focused row's properties, so a heading inside an
                # entry could not show); the plain name drops "Sort •"
                if _props['halo_section']:
                    items.append(_offscreen_item(_props['halo_section'], {
                        'label': '', 'filter_value': '', 'halo_header': '1',
                        'halo_label': _props['halo_section']}))
                    item_values.append(None)
                if _sec in ('S', 'Q') and u' \u2022 ' in _plain:
                    _props['halo_label'] = _plain.split(u' \u2022 ', 1)[1]
            _last_section = _sec
            li = _offscreen_item(label, _props)
            items.append(li)
            item_values.append(filter_value)
            if previous_value and filter_value == previous_value:
                restore_idx = len(items) - 1
        self._drawer_values = list(item_values)     # v5.10.447: _open_filters starts on what is on
        try:
            control = control or self.getControl(2100)
            control.reset()
            control.addItems(items)
            if items:
                if restore_idx < 0:
                    restore_idx = min(max(previous_pos, 0), len(items) - 1)
                while restore_idx < len(items) - 1 and item_values[restore_idx] is None:
                    restore_idx += 1
                control.selectItem(restore_idx)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
    def _results_for_filter(self, filter_value):
        # --- dexhub-407-patch --- filter first, then apply the active sort
        rows = self._filtered_rows(filter_value)
        # v5.10.557: the filter panel's choice (several groups at once) narrows what the tab shows
        smart = getattr(self, 'smart', None)
        if smart:
            from . import source_filter
            kept = source_filter.apply(rows, smart, self._smart_minutes(), getattr(self, '_anime', False))
            if not kept and rows and getattr(self, '_smart_kept', False) and str(filter_value or 'ALL') == 'ALL':
                # a kept filter that leaves this title with nothing steps aside for it
                self._smart_kept = False
                self.smart = {}
                try:
                    xbmcgui.Dialog().notification('Dex Hub', tr('الفلتر المثبّت ما طابق أي مصدر هنا، عرضنا الكل'),
                                                  xbmcgui.NOTIFICATION_INFO, 4000)
                except Exception as _silent_exc:
                    log.silent('RESULTS_WIN', _silent_exc)
            else:
                rows = kept
        rows = _sorted_rows(rows, getattr(self, 'active_sort', 'S:DEFAULT'),
                            anime=getattr(self, '_anime', False))
        if _FEL_TITLE[0]:
            # v5.10.612: a FEL title: its FEL copies first, then MEL, in the chosen order
            rank = {'FEL': 0, 'MEL': 1}
            rows = sorted(rows, key=lambda r: rank.get(_row_fel(r), 2))
        if self._failed_keys or self._failed_marks:
            rows = ([row for row in rows if not self._row_failed(row)] +
                    [row for row in rows if self._row_failed(row)])
        return rows

    def _row_failed(self, row):
        """This source did not play a moment ago."""
        if str(row.get('stream_key') or '') in self._failed_keys:
            return True
        return (str(row.get('name') or row.get('stream_title') or '?'),
                str(row.get('provider') or row.get('provider_name_raw') or '')) in self._failed_marks

    def _smart_minutes(self, lookup=False):
        # the running time turns a size into a bitrate; asked of TMDb once, only when the
        # panel opens or a kept bitrate choice needs it
        from . import source_filter
        meta = self.meta if isinstance(self.meta, dict) else {}
        minutes = getattr(self, '_smart_min', 0) or source_filter.minutes_of(meta)
        if not minutes and (lookup or (getattr(self, 'smart', None) or {}).get('rate')) \
                and not getattr(self, '_smart_min_asked', False):
            self._smart_min_asked = True
            minutes = source_filter.minutes_lookup(meta)
        self._smart_min = minutes
        return minutes

    def _smart_text(self):
        smart = getattr(self, 'smart', None)
        if not smart:
            return ''
        from . import source_filter
        return source_filter.summary(smart)

    def _filtered_rows(self, filter_value):
        cached = getattr(self, '_facet_rows', {}).get(str(filter_value or 'ALL'))
        if cached is not None:
            return list(cached)
        base = self._scoped(self.results)      # v5.10.612: Dex Glass on one add-on: its copies alone
        if not filter_value or filter_value == 'ALL':
            return list(base)
        if str(filter_value).startswith('Q:'):
            return [row for row in base if _row_matches_quality(row, filter_value)]
        if str(filter_value).startswith('T:'):
            wanted = str(filter_value)
            return [row for row in base if _row_type_filter(row) == wanted]
        if str(filter_value).startswith('V:'):
            wanted = str(filter_value)
            return [row for row in base if _row_group_filter(row) == wanted]
        if str(filter_value).startswith('I:'):
            wanted = str(filter_value)
            return [row for row in base if _row_indexer_filter(row) == wanted]
        if str(filter_value).startswith('P:'):
            wanted = str(filter_value)[2:]
            return [row for row in base if _row_provider_filter(row) == ('P:%s' % wanted)]
        return [row for row in base if _row_provider_filter(row) == ('P:%s' % str(filter_value).strip().upper())]

    _CHIP_LIST_ID = 2300

    def _build_provider_chips(self):
        """v4.6.1: interactive provider chips (list 2300) above the results.

        One chip per TOP-LEVEL addon (Dexstreams, Arabmedia, …) — not the
        inner scrapers, which produced six near-identical "EASYNEWS SEARCH"
        chips — plus a leading "All". Selecting a chip applies/clears the V:
        filter (see onClick). Colours are the same stable identity slots as
        the loading dashboard and the row bars. Counts always come from the
        FULL result set so the strip stays a map of what the search found.
        """
        try:
            rows = self.results if isinstance(self.results, list) else []
            if getattr(self, '_card_group', ''):
                self.setProperty('glass_all_n', str(len(rows)))     # v5.10.612: Dex Glass's All button
            counts = {}
            order = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                for value, label, kind in (
                        (_row_type_filter(row),
                         _nice_type(row.get('source_type_label')), 'type'),
                        (_row_group_filter(row), _row_group_name(row), 'provider')):
                    if not value or not label:
                        continue
                    key = (value, label, kind)
                    if key not in counts:
                        counts[key] = 0
                        order.append(key)
                    counts[key] += 1
            type_priority = {
                'T:USENET': 0, 'T:DEBRID': 1, 'T:TORRENT': 2,
                'T:DIRECT': 3, 'T:SILO': 4, 'T:PLEX': 5, 'T:EMBY': 6,
            }
            types = sorted(
                [key for key in order if key[2] == 'type'],
                key=lambda key: (type_priority.get(key[0], 99), order.index(key)))
            if getattr(self, '_halo', False):
                types = []   # v5.10.439: Halo's tabs are add-ons; kinds are in the filters
            providers = sorted(
                [key for key in order if key[2] == 'provider'],
                key=lambda key: (-counts[key], order.index(key)))
            active = str(self.active_filter or 'ALL')
            entries = [(tr('الكل'), len(rows), 'ALL', 0,
                        active == 'ALL')]
            for value, label, kind in types + providers:
                entries.append((label, counts[(value, label, kind)], value,
                                _provider_color_index(label), active == value))
            try:
                control = self.getControl(self._CHIP_LIST_ID)
            except Exception:
                return
            previous_value = ''
            try:
                prev = int(control.getSelectedPosition())
                previous_item = control.getSelectedItem()
                previous_value = (previous_item.getProperty('vfilter')
                                  if previous_item else '')
            except Exception:
                prev = 0
            # v5.10.105: Right and Left on a copy walk this same order.
            self._chip_order = [entry[2] for entry in entries]
            signature = tuple(
                (label, int(count), filter_value, int(coloridx), bool(is_active))
                for label, count, filter_value, coloridx, is_active in entries)
            if signature == getattr(self, '_chip_signature', None):
                return
            self._chip_signature = signature
            items = []
            restore_idx = -1
            for idx, (label, count, filter_value, coloridx, is_active) in enumerate(entries):
                # v5.10.165: fresh items, filled before the list gets them: offscreen
                _parts = [p.strip() for p in str(label).split('\u2022')]
                _short = _parts[0] if len(_parts) == 2 and _parts[0].casefold() == _parts[1].casefold() else label
                li = _offscreen_item(label, {
                    'label': '%s  %d' % (_kodi_safe_text(label), count),
                    'halo_name': _kodi_safe_text(_short), 'halo_count': str(count),
                    'filter_value': filter_value,
                    'vfilter': filter_value,  # compatibility with old skins
                    'coloridx': str(coloridx) if coloridx else '',
                    'active': '1' if is_active else ''})
                items.append(li)
                if filter_value == previous_value:
                    restore_idx = idx
            control.reset()
            control.addItems(items)
            if items:
                if restore_idx < 0:
                    restore_idx = min(max(prev, 0), len(items) - 1)
                control.selectItem(restore_idx)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _apply_chip_filter(self):
        """OK on a chip: All clears the group filter, a provider applies it,
        and re-selecting the active provider toggles back to All."""
        try:
            item = self.getControl(self._CHIP_LIST_ID).getSelectedItem()
        except Exception:
            item = None
        if not item:
            return
        target = str(item.getProperty('filter_value') or
                     item.getProperty('vfilter') or 'ALL').strip() or 'ALL'
        if target != 'ALL' and target == str(self.active_filter or ''):
            target = 'ALL'
        self._apply_filter(target, keep_cursor=False)
        # v5.10.105: the chosen group's copies are what the viewer wants next,
        # so the cursor lands on its first copy instead of staying on the bar.
        self._focus_first_copy()

    def _hold_choose(self):
        """The OK that moved the focus to the list (on a group or a filter)
        reaches onAction too, after onClick: it must not choose the copy that
        is now under the cursor (v5.10.105)."""
        try:
            self._action_guard['choose'] = time.monotonic()
        except Exception:
            pass

    def _focus_first_copy(self):
        try:
            control = self.getControl(2000)
            if control.size() > 0:
                control.selectItem(0)
                self._hold_choose()
                self.setFocusId(2000)
                return
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        try:
            self.setFocusId(self._CHIP_LIST_ID)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _step_group(self, step):
        """v5.10.105: Right and Left on a copy switch the group in place.

        The groups are the chips above the list (All, the source types, the
        add-ons) in their own order: Right goes to the next one and wraps
        to All after the last, Left to the previous one. Returns False on
        Left from All (or from a drawer-only filter) so the caller opens the
        filters and sort drawer, as Left always did.
        """
        order = [value for value in (getattr(self, '_chip_order', None) or []) if value]
        active = str(self.active_filter or 'ALL')
        try:
            index = order.index(active)
        except ValueError:
            index = 0
        target = index + int(step)
        if target < 0:
            return False
        if len(order) <= 1:
            return True
        value = order[target % len(order)]
        if value == active:
            return True
        self._apply_filter(value, keep_cursor=False)
        try:
            control = self.getControl(2000)
            if control.size() > 0:
                control.selectItem(0)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        # keep the active chip in view; a live update may have reordered them
        try:
            chips = self.getControl(self._CHIP_LIST_ID)
            chips.selectItem(list(self._chip_order or []).index(value))
        except Exception:
            pass
        return True

    def _results_menu(self):
        """v5.10.105: the results menu in Dex Hub's own design; each option
        names the remote key that reaches it directly."""
        try:
            control = self.getControl(2000)
            item = control.getSelectedItem()
            position = int(control.getSelectedPosition())
        except Exception:
            item, position = None, 0
        order = list(getattr(self, '_chip_order', None) or [])
        at_all = str(self.active_filter or 'ALL') not in order[1:]
        actions, options = [], []
        if item is not None:
            actions.append('info')
            options.append((tr('تفاصيل المصدر'), tr('معلومات')))
            # v5.10.661: the copy downloaded in the background (downloads.py)
            actions.append('download')
            options.append((tr('تحميل هذي النسخة'), tr('تتابعها في التحميلات')))
        if len(self.filters or []) > 1:
            actions.append('filters')
            options.append((tr('الفلاتر والترتيب'), self.side(tr('يسار')) if at_all else ''))
        if len(order) > 1:
            actions.append('next_group')
            options.append((tr('المجموعة التالية'), self.side(tr('يمين'))))
        if position > 0:
            actions.append('top')
            options.append((tr('العودة إلى أول نسخة'), ''))
        actions.append('status')
        options.append((tr('حالة المصادر وإعادة المحاولة'), ''))
        subtitle = ''
        if item is not None:
            subtitle = _kodi_safe_text(item.getProperty('name') or '')[:90]
        try:
            from .homeui.options import choose
            choice = choose(tr('خيارات النتائج'), options, subtitle=subtitle)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
            return
        if choice < 0 or choice >= len(actions) or self._closing:
            return
        action = actions[choice]
        if action == 'info':
            self._show_info()
        elif action == 'download':
            try:
                from . import downloads
                downloads.start_from_row(item.getProperty('stream_key'), meta=dict(self.meta or {}),
                                         label=_kodi_safe_text(item.getProperty('name') or ''))
            except Exception as exc:
                log.silent('RESULTS_WIN', exc)
        elif action == 'filters':
            self._open_filters()
        elif action == 'next_group':
            self._step_group(1)
            try:
                self.setFocusId(2000)
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        elif action == 'top':
            try:
                self.getControl(2000).selectItem(0)
                self.setFocusId(2000)
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        elif action == 'status':
            self._source_status_menu()

    def _make_result_item(self, row):
        """A fresh row ListItem (v5.10.165).

        Each row's label and properties are worked out once and kept; the
        ListItem itself is made new every time, offscreen: Kodi then takes no
        GUI lock for its sixty or so setProperty calls. A ListItem made
        without offscreen=True takes Kodi's frame move guard on every setter
        (each one held the next frame back by 2 to 80 ms while the page
        filled), and the earlier cache handed the same ListItem back, so an
        offscreen one could have been changed while the list drew it. A
        fresh one is only touched before addItems (_decorate), and later
        only through control.getListItem (locked)."""
        cache = getattr(self, '_native_item_cache', None)
        if cache is None:
            cache = self._native_item_cache = {}
        key = _result_identity(row)
        old = cache.get(key)
        if old is None or old[0] != row:
            from .source_diagnostics import trace
            started = time.monotonic()
            trace('listitem-start')
            label, props = self._make_result_item_uncached(row)
            if len(cache) >= max(128, len(self.results) * 2):
                cache.clear()
            cache[key] = old = (dict(row), label, props)
            trace('listitem-ready', started=started)
        return _offscreen_item(old[1], old[2])

    def _make_result_item_uncached(self, row):
        """Build one source ListItem with a deliberately small Kodi bridge footprint.

        v5.4.12 copied ~40 properties and calculated ten remote badge images for
        every row even though most fields were never read by the result skin. On
        CoreELEC/Android the Python/C++ property bridge is much more expensive
        than ordinary Python. v5.4.13 only publishes what the skin or selection
        code consumes; elite remote images are skipped entirely in Lightweight
        Mode while the six local text badges remain.
        """
        row = row if isinstance(row, dict) else {}
        prism = getattr(self, '_prism', False)
        name = _kodi_safe_text(row.get('name') or '')
        if (self._failed_keys or self._failed_marks) and self._row_failed(row):
            name = u'%s  \u00b7  %s' % (tr('ما اشتغل'), name)
        # v5.10.165: the properties are gathered here and put on a fresh
        # offscreen ListItem for each display (_make_result_item)
        li = _PropRecorder()

        # Selection/navigation essentials.
        li.setProperty('stream_key', str(row.get('stream_key') or ''))
        li.setProperty('result_identity', _result_identity(row))
        li.setProperty('name', _bidi_anchor(name))
        li.setProperty('name_fit', _fit_label(_bidi_anchor(name)))

        # Visible row fields only.
        visible_keys = (
            'quality', 'provider', 'provider_icon', 'origin_line',
            'size_label', 'source_type_label', 'source_identity_line',
        )
        for key in visible_keys:
            value = str(row.get(key) or '')
            li.setProperty(
                key,
                value if key == 'provider_icon' else _bidi_anchor(_kodi_safe_text(value)),
            )
        li.setProperty('quality', _bidi_anchor(_kodi_safe_text(_quality_text(row.get('quality')))))
        # v5.10.203: a debrid or usenet row says whether it plays at once
        # (cached) or has to be fetched first, under its size.
        _ready = row.get('cached')
        if row.get('in_library'):
            # v5.10.204: already in the user's debrid or usenet library
            li.setProperty('in_library', 'true')
            li.setProperty('source_type_label', '[COLOR FF60A5FA]%s[/COLOR]' % tr('في حسابك'))
        elif _ready is True or _ready is False:
            li.setProperty('cached', 'true' if _ready else 'false')
            li.setProperty('source_type_label', '[COLOR %s]%s[/COLOR]' % (
                ('FF4ADE80', tr('جاهز')) if _ready else ('FFFBBF24', tr('غير جاهز'))))
        if not str(row.get('source_identity_line') or '').strip():
            li.setProperty(
                'source_identity_line',
                _bidi_anchor(_kodi_safe_text(
                    row.get('origin_line') or row.get('provider') or '')),
            )
        # v5.10.301: the add-on's own lines, as Nuvio shows them (the rows'
        # full style, Window(Home).Property(dhs.pref.sources_row_style) full)
        raw_name = _nuvio_text(row.get('stream_name_raw') or row.get('name') or '')
        raw_desc = _nuvio_text(row.get('stream_desc_raw') or '', lines=6)
        if not raw_desc:
            raw_desc = _nuvio_text(row.get('source_identity_line') or row.get('origin_line') or '')
        li.setProperty('raw_name', _bidi_anchor(raw_name.replace('\n', '  ·  ')))
        li.setProperty('raw_desc', raw_desc)
        # v5.10.302: Nuvio TV's card: the add-on's name (two lines at most),
        # every line of its description, the SIZE chip from its videoSize
        try:
            _nv_name = _nuvio_text(str(row.get('stream_name_raw') or '').strip() or
                                   row.get('name') or '', lines=2)
            # v5.10.670: the languages as flag pictures on the pages that draw the strip
            _flag_slots_now = []
            if getattr(self, '_flag_strip', False):
                try:
                    _fa, _fs = _row_flags(row.get('stream_desc_raw') or '')
                    _flag_slots_now = _flag_slots(_fa, _fs) if (_fa or _fs) else []
                except Exception:
                    _flag_slots_now = []
            _nv_desc = _nuvio_text(row.get('stream_desc_raw') or '', lines=8,
                                   flags='drop' if _flag_slots_now else 'codes')
            if _nv_desc.replace('\n', ' ').strip() == _nv_name.replace('\n', ' ').strip():
                _nv_desc = ''
            if not prism:
                li.setProperty('nv_name', _nuvio_lines(_nv_name))
                _nv_name_lines = _nuvio_line_count(_nv_name, 55)
                li.setProperty('nv_two', '1' if _nv_name_lines > 1 else '')
            # v5.10.303: the focused card grows to its text: the height step
            # (a focused layout per step of 58 px from 140, chosen by the
            # container from the focused row's nv_fh; sources_nuvio.xml)
            # v5.10.449: the card's text box is 610 px of af3_font_mini, about
            # 46 characters a line (measured on the Mac: 'Inception (2010) -
            # [Movies' then 'Anywhere][WEBDL-2160p][DV HDR10][EAC3 5'); its
            # name is one scrolling line, so only the description adds lines.
            # v5.10.450: the Apple TV draws the same font 31 px a line (its
            # photo of 30 Oct: the fifth line cut under 'EAC3 • 5.1'), the
            # layouts' steps are 29 px: sized for 32 px lines and 44
            # characters, a little room to spare on the Mac.
            # Prism's text box is 29 + 58n px, Halo's 29 + 29n.
            # v5.10.670: the strip of flags stands on the box's last line: one line more
            _nv_desc_px = 32 * (_nuvio_line_count(_nv_desc, 44) + (1 if _flag_slots_now else 0))
            if getattr(self, '_flag_strip', False):
                # one by one (a row is built on a recorder that knows setProperty alone), and only
                # what there is: a row's item is made new each time with these properties, so a
                # row without flags gets none and one with three gets four
                if _flag_slots_now:
                    li.setProperty('nv_flags', '1')
                for _n, (_img, _txt) in enumerate(_flag_slots_now):
                    li.setProperty('nv_fi%d' % (_n + 1) if _img else 'nv_ft%d' % (_n + 1), _img or _txt)
            li.setProperty('nv_fh', str(max(0, min(7, -(-(_nv_desc_px - 29) // 58)))))
            li.setProperty('nv_desc', _nuvio_lines(_nv_desc))
            # v5.10.438: Halo's focused card grows one line (29 px) at a time
            if not prism:
                li.setProperty('halo_fh', str(max(0, min(13, -(-(_nv_desc_px - 29) // 29)))))
            # single line forms for the resting card (v5.10.303)
            li.setProperty('nv_name1', _bidi_anchor('  ·  '.join(x for x in _nv_name.split('\n') if x)))
            li.setProperty('nv_desc1', _bidi_anchor((_nv_desc.split('\n') or [''])[0]))
            _nv_size = _nuvio_size(row.get('stream_video_size'))
            if not _nv_size:
                _sl = str(row.get('size_label') or '').strip()
                _nv_size = '' if _sl in ('', '--', '0', '0 B') else _sl
            li.setProperty('nv_gb', _nv_size)       # the card's size column (v5.10.303)
            if not prism:
                _nv_chip = ('%s %s' % (tr('الحجم').upper(), _nv_size)) if _nv_size else ''
                li.setProperty('nv_size', _nv_chip)
                li.setProperty('nv_szw', 's' if len(_nv_chip) <= 11 else ('m' if len(_nv_chip) <= 14 else 'l'))
            li.setProperty('nv_addon', _kodi_safe_text(row.get('addon') or row.get('provider_name_raw') or
                                                         row.get('provider') or ''))
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        li.setProperty('video_bits', ' | '.join(row.get('video_bits') or []))
        li.setProperty('audio_bits', ' | '.join(row.get('audio_bits') or []))

        # v5.4.14 Balanced badges: every row gets six LOCAL text badges, but
        # never six remote images. Pick the useful playback facts first so DV /
        # HDR / Atmos cannot be pushed off-screen by generic formatter tags.
        # Everything is derived once while the ListItem is built; Up/Down only
        # moves Kodi's cursor and performs zero new stream parsing.
        formatter_tags = [t for t in list(row.get('formatter_tags') or []) if isinstance(t, dict)]
        all_bits_up = [str(bit).strip().upper() for bit in (
            list(row.get('video_bits') or []) + list(row.get('audio_bits') or [])) if str(bit).strip()]
        native_style = {key: (bg, fg) for key, bg, fg in _NATIVE_TAGS}
        tags = []
        seen = set()

        def _add_native(options):
            for key in options:
                if key in all_bits_up and key not in seen:
                    bg, fg = native_style.get(key, ('FF1A1E2A', 'FFDDE3EC'))
                    tags.append({'text': key, 'bg': bg, 'fg': fg})
                    seen.add(key)
                    return True
            return False

        # One badge from each useful category gives much better scanability than
        # simply taking the first six tokens from a release name.
        _add_native(('2160P', '4K', '1080P', '720P'))
        if _row_is_disc(row) and 'ISO' not in seen:
            tags.append({'text': 'ISO', 'bg': 'FF2A2112', 'fg': 'FFF2C879'})
            seen.add('ISO')
        # v5.10.676: Arabic sound and Arabic subtitles right after the quality
        _add_native(('AR-AUDIO',))
        _add_native(('AR-SUBS',))
        _add_native(('DV',))
        _add_native(('HDR10+', 'HDR10', 'HDR'))
        _add_native(('REMUX', 'BLURAY', 'WEB-DL', 'WEBDL', 'WEBRIP'))
        _add_native(('ATMOS', 'TRUEHD', 'DTS-X', 'DTS-HD', 'DD+', 'DTS'))
        _add_native(('HEVC', 'AV1', 'H264', '7.1', '5.1'))

        # v5.4.23: some provider paths already return a prebuilt badge line but
        # not video_bits/audio_bits. Do not let those rows lose all badges after
        # normalization; reuse the cheap pre-parsed text as a fallback.
        if len(tags) < 6:
            raw_badges = str(row.get('badges') or row.get('badge_line') or '').strip()
            if raw_badges:
                for txt in re.split(r'\s*(?:\||•|·|,)\s*', raw_badges):
                    txt = str(txt or '').strip()
                    key = txt.upper()
                    if txt and key not in seen:
                        bg, fg = native_style.get(key, ('FF1A1E2A', 'FFDDE3EC'))
                        tags.append({'text': txt, 'bg': bg, 'fg': fg})
                        seen.add(key)
                    if len(tags) >= 6:
                        break

        # Fill any empty slots with formatter-specific facts (cached/debrid/etc.)
        # while keeping exact duplicates out.
        for tag in formatter_tags:
            txt = str(tag.get('text') or '').strip()
            key = txt.upper()
            if txt and key not in seen:
                tags.append(tag)
                seen.add(key)
            if len(tags) >= 6:
                break
        if not prism:
            compact_labels = []
            for tag_idx in range(6):
                tag = (tags[tag_idx] if tag_idx < len(tags) and
                       isinstance(tags[tag_idx], dict) else {})
                n = tag_idx + 1
                _key = _kodi_safe_text(tag.get('text') or '')
                _txt = badge_name(_key)
                li.setProperty('fmt%d_text' % n, _txt)
                _cls = _tag_class(_key) if _key else ''
                _label = (('[B][COLOR %s]%s[/COLOR][/B]'
                           % (_TAG_CLASS_COLORS.get(_cls, 'FFDDE3EC'), _txt))
                          if _txt else '')
                li.setProperty('fmt%d_label' % n, _label)
                if _label:
                    compact_labels.append(_label)
        # v5.10.438: the Halo theme's row: one quality pill on every row and
        # up to five calm badges without the resolution the pill already shows
        # (the add-on's own lines, size and add-on are the nv_ properties)
        try:
            _hq = _halo_quality(row, all_bits_up)
            li.setProperty('halo_q', {'4k': '4K', '1080': '1080p', '720': '720p', 'sd': 'SD'}.get(_hq, '–'))
            li.setProperty('halo_qk', _hq)
            li.setProperty('halo_tint', {'4k': '26F2C26B', '1080': '268AB4FF', '720': '265FD4C4'}.get(_hq, '1AFFFFFF'))      # Prism's plate
            # v5.10.447: why TRaSH ranks it where it is
            try:
                from .trash_guides import reason as _trash_reason
                li.setProperty('trash_line', _kodi_safe_text(_trash_reason(row, anime=getattr(self, '_anime', False))))
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
            # v5.10.447: Prism's line under the quality: the picture (DV,
            # HDR10+), else the kind of copy (Remux, WEB, Blu-ray)
            _up = [str(tag.get('text') or '').strip().upper() for tag in tags]
            _dr = []
            for _u in _up:
                _n = 'DV' if _u in ('DV', 'DOLBY VISION', 'DOVI') else (_u if (_u.startswith('HDR') or _u == 'HLG') else '')
                if _n and _n not in _dr:
                    _dr.append(_n)
            if 'HDR' in _dr and any(x.startswith('HDR') and x != 'HDR' for x in _dr):
                _dr.remove('HDR')
            if not _dr:
                for _u in _up:
                    if _halo_tone(_u) == 'remux' or _u in ('WEB', 'WEB-DL', 'WEBDL', 'WEBRIP', 'BLURAY', 'BLU-RAY', 'BDRIP', 'HDTV', 'DVD', 'DVDRIP'):
                        _dr.append(_HALO_NAMES.get(_u, _u))
                        break
            li.setProperty('prism_dr', _kodi_safe_text(' · '.join(_dr[:2])))
            # v5.10.439: no badge for what the add-on's own name line says already
            _said = ' %s ' % re.sub(r'[^A-Z0-9+.]+', ' ', str(row.get('stream_name_raw') or '').upper())
            _hb = []
            for tag in tags:
                _t = str(tag.get('text') or '').strip()
                _u = _t.upper()
                if not _t or _u in ('2160P', '4K', '1080P', '720P', '480P', 'UHD', 'SD') or _u in _hb:
                    continue
                if (' %s ' % _u) in _said or (_u == 'DV' and ' DOLBY VISION ' in _said):
                    continue
                # one HDR badge (HDR, HDR10, HDR10+), none when the name says HDR
                if _u.startswith('HDR') and (' HDR' in _said or any(x.startswith('HDR') for x in _hb)):
                    continue
                _hb.append(_u)
            if prism:
                li.setProperty('prism_facts', _kodi_safe_text('  •  '.join(
                    badge_name(fact) for fact in _hb[:5])))
            for _i in range(5):
                _t = _hb[_i] if _i < len(_hb) else ''
                text = _kodi_safe_text(badge_name(_t))
                tone = _halo_tone(_t)
                slot = _i + 1
                li.setProperty('halo_b%d' % slot, text)
                if prism and text:
                    image, tint, ink = _PRISM_BADGE_COLOURS.get(tone, ('round8.png', '2EFFFFFF', 'FFFFFFFF'))
                    li.setProperty('prism_badge_image%d' % slot, image)
                    li.setProperty('prism_badge_tint%d' % slot, tint)
                    li.setProperty('prism_badge_label%d' % slot, '[B][COLOR %s]%s[/COLOR][/B]' % (ink, text))
                elif not prism:
                    li.setProperty('halo_t%d' % slot, tone)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        # v5.4.24: the Quality Badges setting owns badge visibility. Earlier
        # builds tied image badges to Lightweight Mode, so a user could enable
        # badges and select a BetterFormatter/Sterzeck JSON set yet NEVER see
        # it: Lightweight Mode skipped badge matching and the XML image group
        # was hard-hidden. Keep normal rows cheap (one precomputed text label),
        # but always resolve the selected image set for the focused row when
        # badges are enabled. Lightweight Mode now affects navigation cost, not
        # whether the user's badge setting is respected.
        # AIOStreams' formatter preview is useful text, but it must not disable
        # the same image-badge engine used by native/direct sources.  The raw
        # AIO name/description is already part of the badge blob, so WEB-DL,
        # HEVC, DV, HDR, Atmos, audio and resolution badges can be matched once
        # while this ListItem is built, with zero work on focus movement.
        badges_enabled = _elite_badges_enabled()
        if not prism:
            upstream_preview = _kodi_safe_text(source_details.plain(row.get('upstream_formatter_preview') or ''))
            compact_badges = upstream_preview or ('   •   '.join(compact_labels) if badges_enabled else '')
            li.setProperty('fmt_compact_label', compact_badges)
            li.setProperty('fmt_focus_label', compact_badges)
            li.setProperty('badges_enabled', 'true' if badges_enabled else 'false')

        elite_images = []
        if badges_enabled:
            # v5.10.434: the row already writes its quality ("4K"), so no second 4K badge
            layout = _source_badge_layout(_elite_badge_images(row, tags=tags, max_items=10, skip_resolution=True))
            elite_images = [image for image, shape in layout]
            moves = _source_badge_moves(layout)
            for badge_idx, (image, shape) in enumerate(layout, 1):
                li.setProperty('elite_badge%d' % badge_idx, image)
                li.setProperty('elite_frame%d' % badge_idx, badge_frame(image))
                li.setProperty('elite_fw%d' % badge_idx,
                               str(int(int(shape[1:]) * SOURCE_BADGE_HEIGHT / 4.0) + 8))
                li.setProperty('elite_shape%d' % badge_idx, shape)
                li.setProperty('elite_move%d' % badge_idx, moves[badge_idx - 1])
            li.setProperty('elite_layout', 'flat')
        if not prism:
            li.setProperty('elite_badge_count', str(len(elite_images)))
        # If images matched, the focused row uses the selected badge artwork;
        # if a custom rule set has no match, fall back to the local text line.
        if elite_images and not prism:
            li.setProperty('fmt_focus_label', '')

        if getattr(self, '_aura', False):     # v5.10.560: the Aura theme's words
            try:
                _m = self.meta if isinstance(self.meta, dict) else {}
                _work = [_m.get(k) for k in ('originaltitle', 'original_title', 'title_en', 'en_title', 'title',
                                             'tvshowtitle', 'showname') if _m.get(k)]
                for _key, _value in _aura_props(row, getattr(self, '_smart_min', 0) or self._smart_minutes(lookup=True),
                                                getattr(self, '_anime', False), _work).items():
                    li.setProperty(_key, _value)
                li.setProperty('fel', _row_fel(row))     # v5.10.612: FEL / MEL on the card
                if getattr(self, '_grid', False):       # v5.10.612: Flix's cards: the add-on's logo and name
                    li.setProperty('flix_logo', self._flix_logo(row))
                    li.setProperty('flix_name', _kodi_safe_text(str(row.get('provider_name_raw') or row.get('provider')
                                                                    or row.get('addon') or '')))
                if (self._failed_keys or self._failed_marks) and self._row_failed(row):
                    li.setProperty('aura_head', u'%s  \u00b7  %s' % (tr('ما اشتغل'), li.props.get('aura_head', '')))
                # its coloured badges: every fact but the resolution (the pill says it); unlike
                # Halo's, none is dropped for being in the add-on's name, which this row does not show
                _ab = []
                for tag in tags:
                    _u = str(tag.get('text') or '').strip().upper()
                    if not _u or _u in ('2160P', '4K', '1080P', '720P', '480P', 'UHD', 'SD') or _u in _ab:
                        continue
                    if _u.startswith('HDR') and any(x.startswith('HDR') for x in _ab):
                        continue
                    _ab.append(_u)      # every fact as a badge, as Lucent's results page (12 Nov)
                for _i in range(8):
                    _t = _ab[_i] if _i < len(_ab) else ''
                    li.setProperty('aura_b%d' % (_i + 1), _kodi_safe_text(badge_name(_t)))
                    li.setProperty('aura_t%d' % (_i + 1), _halo_tone(_t))
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        li.setProperty('source_info', _kodi_safe_text(row.get('source_info') or ''))
        li.setProperty('qtone', _quality_tone(row))
        return name, {key: value for key, value in li.props.items() if value} if prism else li.props

    def _apply_filter(self, filter_value, keep_cursor=True):
        # keep_cursor=False (v5.10.105, a group switch): the list starts at the
        # group's first copy, so only the first chunk of rows is built.
        # --- dexhub-407-patch --- a sort pick changes the order, never the filter
        requested_filter = str(filter_value or 'ALL')
        filter_changed = (not requested_filter.startswith('S:') and
                          requested_filter != str(self.active_filter or 'ALL'))
        if filter_changed:
            self._render_limit = self._render_chunk
        if str(filter_value or '').startswith('S:'):
            self.active_sort = filter_value
            try:
                ADDON.setSetting('source_sort_mode', filter_value)
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
            try:
                self._build_filters()
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
            filter_value = self.active_filter or 'ALL'
        _filter_changed = self.active_filter != (filter_value or 'ALL')
        self.active_filter = filter_value or 'ALL'
        if _filter_changed:
            self.setProperty('halo_qf', self.active_filter)
            try:
                self._build_filters()   # v5.10.438: the drawer marks the chosen filter
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        visible_all = self._results_for_filter(self.active_filter)
        # v5.10.442: an empty list says it is the filter, not the search
        _empty = (tr('لا توجد نتائج بهذا الفلتر') if not visible_all and
                  (self.active_filter != 'ALL' or getattr(self, 'smart', None)) else '')
        if self.getProperty('halo_empty') != _empty:
            self.setProperty('halo_empty', _empty)
        from .stream_ranking import recommendation
        if self.active_sort in ('S:TRASH', 'S:TRASHWEB') and (getattr(self, '_anime', False) or self.active_sort == 'S:TRASHWEB'):
            from .trash_guides import entry_score
            for _row in visible_all:
                _rank = _row.get('_dh_rank')
                if isinstance(_rank, list) and len(_rank) == 9:
                    _rank[2] = entry_score(_row, anime=getattr(self, '_anime', False),
                                           prefer='web' if self.active_sort == 'S:TRASHWEB' else '')
        winner, factor = (recommendation(visible_all, self._ranking_settings)
                          if self.active_sort in ('S:DEFAULT', 'S:TRASH', 'S:TRASHWEB') else (None, ''))
        self._best_identity = _result_identity(visible_all[winner]) if winner is not None else ''
        self._best_reason = _recommendation_reason(factor) if winner is not None else ''
        # v5.10.165: the rows mark the suggestion by comparing their own
        # result_identity with this (the rows on show are never changed
        # afterwards: they are offscreen ListItems, _make_result_item)
        if self.getProperty('best_identity') != self._best_identity:
            self.setProperty('best_identity', self._best_identity)
        self._visible_rows = visible_all
        # v5.10.438: how many 4K, 1080p, 720p and SD rows (Halo theme)
        try:
            _q = {'4k': 0, '1080': 0, '720': 0, 'sd': 0, '': 0}
            # v5.10.443: every result, so the tiles keep their counts while
            # one of them (or any filter) is on
            _all = getattr(self, '_facet_rows', {}).get('ALL')
            for _row in (_all if _all is not None else (self.results or [])):
                if isinstance(_row, dict):
                    _q[_halo_quality(_row)] += 1
            _q.pop('')
            for _key, _count in _q.items():
                _value = str(_count) if _count else ''
                if self.getProperty('halo_q_' + _key) != _value:
                    self.setProperty('halo_q_' + _key, _value)
            self._prism_bar(_q)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        loading = self.getProperty('loading_more') == 'true'
        total_label = str(len(visible_all))
        if loading:
            total_label = '%s +' % total_label
        self.setProperty('total_results', total_label)
        # --- dexhub-407-patch --- show filter and sort side by side
        _info_bits = []
        if self.active_filter != 'ALL':
            _info_bits.append(_filter_label(self.active_filter))
        _smart_text = self._smart_text()
        if _smart_text:
            _info_bits.append(_smart_text)
        if getattr(self, 'active_sort', 'S:DEFAULT') != 'S:DEFAULT':
            _info_bits.append(_sort_mode_label(self.active_sort))
        self.setProperty('filter_info', (u'| %s' % u'  \u00b7  '.join(_info_bits)) if _info_bits else '')
        # v5.10.447: the tab track's end names the filter that is on, or
        # says Left opens the filters; the drawer says what is on
        _on = str(self.active_filter or 'ALL') != 'ALL' or bool(_smart_text)
        # the value alone fits the track's end ("4K / 2160P", not "Quality • 4K / 2160P")
        _hint = (_smart_text or _filter_label(self.active_filter).split(u' \u2022 ')[-1]) if _on else tr('\u25c0  الفلاتر')
        for _key, _value in (('halo_filter_hint', _hint), ('halo_filter_on', '1' if _on else ''),
                             ('halo_drawer_on', u'  \u00b7  '.join(
                                 [_sort_mode_label(getattr(self, 'active_sort', 'S:DEFAULT'))] +
                                 ([_smart_text or _filter_label(self.active_filter)] if _on else [])))):
            if self.getProperty(_key) != _value:
                self.setProperty(_key, _value)
        self._build_provider_chips()
        previous_key = ''
        previous_pos = 0
        try:
            control = self.getControl(2000)
            if keep_cursor:
                previous_pos = int(control.getSelectedPosition())
                current_item = control.getSelectedItem()
                # v5.10.560: on the first row the cursor stays on the first row when late sources
                # come in (it followed that source, which the new order could put last: the page
                # then opened on its worst row); further down it keeps to the source it is on
                previous_key = (current_item.getProperty('result_identity')
                                if current_item and previous_pos > 0 else '')
        except Exception:
            control = None
        # Only materialize the first chunk through Kodi's Python/C++ bridge.
        # Preserve enough rows to keep the old cursor valid after a live
        # update, then append another chunk as the user nears the end.
        render_limit = min(
            len(visible_all),
            max(int(self._render_limit or self._render_chunk),
                int(previous_pos or 0) + 1),
        )
        # A quality/size sort may place the selected source beyond the first
        # chunk when new results arrive. Keep that exact source rendered.
        if previous_key:
            for selected_idx, row in enumerate(visible_all):
                if _result_identity(row) == previous_key:
                    render_limit = max(render_limit, selected_idx + 1)
                    break
        visible = visible_all[:render_limit]
        visible_keys = [_result_identity(row) for row in visible]
        rendered_keys = list(getattr(self, '_rendered_row_keys', []) or [])
        # Default live scans append providers/results in a stable order. When
        # the already-rendered prefix is unchanged, cross the Python/C++ bridge
        # only for genuinely new rows instead of resetting the whole list.
        append_only = bool(
            control is not None and rendered_keys and
            len(visible_keys) >= len(rendered_keys) and
            visible_keys[:len(rendered_keys)] == rendered_keys)
        if append_only:
            try:
                # A late provider can change the suggestion without resetting
                # the list or moving the cursor: the window's best_identity
                # moves the mark (v5.10.165; the rows on show stay untouched)
                start = len(rendered_keys)
                if start < len(visible):
                    fresh = [self._make_result_item(row) for row in visible[start:]]
                    self._decorate(visible_all, fresh, start)
                    control.addItems(fresh)
                self._rendered_count = len(visible)
                self._rendered_row_keys = visible_keys
                return
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        items = []
        restore_idx = -1
        for idx, row in enumerate(visible):
            li = self._make_result_item(row)
            items.append(li)
            if previous_key and _result_identity(row) == previous_key:
                restore_idx = idx
        self._decorate(visible_all, items, 0)
        try:
            control = control or self.getControl(2000)
            if _filter_changed and getattr(self, '_prism', False):
                # v5.10.689: another tab or filter: its sources rise in (tools/sources_look.py)
                self.setProperty('src_turn', 'b' if self.getProperty('src_turn') == 'a' else 'a')
            control.reset()
            control.addItems(items)
            self._rendered_count = len(items)
            self._rendered_row_keys = visible_keys
            if items:
                if restore_idx < 0:
                    restore_idx = min(max(previous_pos, 0), len(items) - 1)
                control.selectItem(restore_idx)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _decorate(self, rows, items, start):
        """Decorate cached items without conflating arrival order with rank."""
        rows = list(rows or [])
        for offset, li in enumerate(items):
            idx = start + offset
            row = rows[idx] if idx < len(rows) else {}
            best_key = getattr(self, '_best_identity', '')
            best = bool(best_key and _result_identity(row) == best_key)
            # v5.10.150: the page went back to the plain rows; no group headers.
            head = count = ''
            for name, value in (('best', 'true' if best else ''),
                                ('best_reason', self._best_reason if best else ''),
                                ('grp', head), ('grp_count', count),
                                ('qtone', _quality_tone(row))):
                if li.getProperty(name) != value:
                    li.setProperty(name, value)

    def _maybe_extend_results(self):
        """Expose the next result chunk without ever losing the chosen row."""
        total = len(self._visible_rows or [])
        start = int(self._rendered_count or 0)
        if total <= start:
            return False
        try:
            control = self.getControl(2000)
            pos = int(control.getSelectedPosition())
        except Exception:
            return False
        if pos < max(0, start - (5 if getattr(self, '_prism', False) else 16)):
            return False
        end = min(total, start + int(getattr(self, '_append_chunk', 12)))
        try:
            # Kodi's list control supports appending a batch.  v5.2 rebuilt
            # every already-visible rich row whenever the cursor approached
            # the bottom, creating a noticeable hitch and sometimes moving
            # focus on slower boxes.  Build only the new range and leave the
            # selected item untouched.
            fresh = [self._make_result_item(row) for row in self._visible_rows[start:end]]
            self._decorate(self._visible_rows, fresh, start)
            control.addItems(fresh)
            self._rendered_count = end
            self._render_limit = end
            row_keys = list(getattr(self, '_rendered_row_keys', []) or [])
            row_keys.extend(
                _result_identity(row)
                for row in self._visible_rows[start:end])
            self._rendered_row_keys = row_keys
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
            return False
        return True
    def _guard_action(self, name, interval=0.25):
        # A quarter second still suppresses Kodi's onAction/onClick duplicate
        # for one OK press, without making quick remote input feel ignored.
        now = time.monotonic()
        prev = float(self._action_guard.get(name) or 0.0)
        if (now - prev) < interval:
            return True
        self._action_guard[name] = now
        return False

    def _play_mode_label(self):
        if self.play_mode == MODE_PLAY_SUBS:
            return tr('تشغيل مع ترجمة')
        return tr('تشغيل')

    def _update_play_mode_label(self):
        self.setProperty('play_mode_label', self._play_mode_label())

    def _pick_play_mode(self):
        if self._closing or self._mode_dialog_open:
            return
        self._mode_dialog_open = True
        try:
            options = [
                (tr('تشغيل فقط'), MODE_PLAY),
                (tr('تشغيل مع ترجمة'), MODE_PLAY_SUBS),
            ]
            idx = xbmcgui.Dialog().select(tr('وضع التشغيل'), [label for label, _ in options])
            if idx >= 0:
                self.play_mode = options[idx][1]
                self._update_play_mode_label()
        finally:
            self._mode_dialog_open = False
            # v3.9.33: re-stamp the 'mode' action guard with NOW so any
            # pending Kodi event for the original OK press (which fired
            # both onAction AND onClick for the same physical button
            # press) is suppressed for the next 0.6s. Without this, if
            # the user spent >0.6s deciding inside the picker, the
            # tail-end onClick(2200) would slip past the guard and
            # reopen the picker immediately. Fixes the "Playmode opens
            # twice" report.
            self._action_guard['mode'] = time.monotonic()
        try:
            self.setFocusId(2000)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
    def _resolve_choice_mode(self):
        return self.play_mode

    _FLIX_MEDIA = 'special://home/addons/plugin.video.dexhub/resources/media/'

    def _flix_backdrop(self, url):
        """v5.10.612: Flix's soft backdrop: a small copy of the artwork, stretched (Kodi has no blur)."""
        url = str(url or '')
        small = re.sub(r'(image\.tmdb\.org/t/p/)(original|w\d+)/', r'\1w300/', url)
        self.setProperty('flix_blur', _kodi_safe_text(small))

    def _flix_logo(self, row):
        """v5.10.612: the add-on's logo for Flix's cards (from the installed add-ons, else a server's own)."""
        logos = getattr(self, '_flix_logos', None)
        if logos is None:
            logos = {}
            try:
                from .dexhub import store
                from .art import provider_art
                for provider in store.list_providers() or []:
                    name = str(provider.get('name') or provider.get('id') or '').strip()
                    if not name:
                        continue
                    manifest = provider.get('manifest') or {}
                    try:
                        icon = provider_art(name, manifest, base_url=provider.get('base_url') or '').get('icon') or ''
                    except Exception:
                        icon = ''
                    icon = icon or str(manifest.get('logo') or manifest.get('icon') or '')
                    if icon:
                        logos[name.upper()] = icon
            except Exception as exc:
                xbmc.log('[DexHub] Flix logos: %s' % exc, xbmc.LOGDEBUG)
            self._flix_logos = logos
        name = str(row.get('provider_name_raw') or row.get('provider') or '').strip().upper()
        if name in logos:
            return logos[name]
        for word, image in (('PLEX', 'provider_plex.png'), ('EMBY', 'provider_emby.png'),
                            ('JELLYFIN', 'provider_jellyfin.png'), ('SILO', 'provider_silo.png'),
                            ('AIOSTREAMS', 'provider_aiostreams.png')):
            if word in name:
                return self._FLIX_MEDIA + image
        return self._FLIX_MEDIA + 'provider.png'

    def _flix_autoplay(self, done=False):
        """v5.10.612: a source card of one copy on the title page plays it as
        soon as its add-on's row is here; else the page shows."""
        want = getattr(self, '_autoplay_group', '')
        if not want or self._closing or self.selected:
            return
        rows = [r for r in (self.results or []) if isinstance(r, dict) and _row_group_filter(r) == want]
        if not rows:
            if done:
                self._autoplay_group = ''
                self.setProperty('flix_autoplay', '')
            return
        self._autoplay_group = ''
        key = str(rows[0].get('stream_key') or '') if len(rows) == 1 else ''
        mode = self._resolve_choice_mode() if key else None
        if not key or not mode:
            self.setProperty('flix_autoplay', '')
            return
        xbmc.log('[DexHub] Dex Glass: the card\'s one copy plays at once', xbmc.LOGINFO)
        self.selected = key
        self.play_with_subtitles = (mode == MODE_PLAY_SUBS)
        self._closing = True
        self._shutdown()
        self.close()

    def _choose(self):
        # Hard guards against the OK-press double-event:
        #   1. window is already closing → drop
        #   2. play-mode dialog is currently up → drop (the in-flight call owns it)
        #   3. selection was already finalized → drop
        if self._closing or self._mode_dialog_open or self.selected:
            return
        try:
            item = self.getControl(2000).getSelectedItem()
        except Exception:
            item = None
        stream_key = item.getProperty('stream_key') if item else None
        if not stream_key:
            return
        if not self._line_ok(stream_key):
            return
        chosen_mode = self._resolve_choice_mode()
        if not chosen_mode:
            return
        # Re-check after the modal returns — if something else finalized a
        # selection in the meantime, do not double-fire.
        if self._closing or self.selected:
            return
        self.selected = stream_key
        self.play_with_subtitles = (chosen_mode == MODE_PLAY_SUBS)
        self._closing = True
        self._to_waiting(item)
        self._shutdown()
        self.close()

    def _to_waiting(self, item):
        """v5.10.689: the waiting page comes over this one, the logo going to the middle (loading_art.chosen)."""
        try:
            from .loading_art import chosen
            facts = [item.getProperty(key) for key in ('halo_q', 'prism_dr', 'nv_gb', 'nv_addon')]
            chosen(self.getProperty('dexhub.results.fanart'), self.getProperty('dexhub.results.clearlogo'),
                   self.getProperty('nv_title') or self.getProperty('title'),
                   '   ·   '.join(x for x in (self.getProperty('nv_l1'), self.getProperty('nv_l2')) if x),
                   '   ·   '.join(x for x in facts if x and x != '–'), glide=bool(getattr(self, '_prism', False)))
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _line_ok(self, stream_key):
        """v5.10.612: a copy heavier than the line asks first (once for each copy): it would likely
        stop and buffer. Only when the line was measured twice or more."""
        if _LINE[1] < 2 or stream_key in getattr(self, '_line_asked', set()):
            return True
        row = next((r for r in (self.results or []) if isinstance(r, dict) and
                    str(r.get('stream_key') or '') == str(stream_key)), None)
        if not row:
            return True
        need = _need_mbps(row, self._smart_minutes())
        if _line_fit(row, need) != 'heavy':
            return True
        self._line_asked = getattr(self, '_line_asked', set()) | {stream_key}
        self._mode_dialog_open = True
        try:
            play = xbmcgui.Dialog().yesno(
                tr('النسخة أثقل من خطك'),
                tr('هالنسخة تحتاج تقريباً %d Mbps، وخطك يجيب تقريباً %d Mbps، فغالباً بتوقف وتحمّل.') % (
                    round(need), round(_LINE[0])) + '\n' + tr('تشغلها كذا، أو ترجع تختار نسخة أخف؟'),
                nolabel=tr('أختار أخف'), yeslabel=tr('شغّلها'))
        except Exception:
            play = True
        finally:
            self._mode_dialog_open = False
        xbmc.log('[DexHub] line speed: a copy of ~%.0f Mbit/s on a line of ~%.0f: %s' % (
            need, _LINE[0], 'played anyway' if play else 'back to the list'), xbmc.LOGINFO)
        return bool(play)

    def _show_info(self):
        try:
            focus_id = self.getFocusId()
        except Exception:
            focus_id = 2000
        if focus_id == 2100:
            text = tr('الفلتر: %s') % _filter_label(self.active_filter)
            xbmcgui.Dialog().textviewer('Dex Hub', tr(text))
            return
        try:
            item = self.getControl(2000).getSelectedItem()
        except Exception:
            item = None
        if not item:
            return
        text = self._source_details(item.getProperty('stream_key'))
        if not text:
            text = item.getProperty('source_info') or item.getProperty('name') or ''
        xbmcgui.Dialog().textviewer(tr('تفاصيل المصدر'), tr(text))

    def _source_details(self, stream_key):
        """The focused copy described for people (v5.10.104).

        Composed only when Info is pressed, from the row's parsed facts and
        the provider's own texts kept in the stream cache: a source scan pays
        nothing for it.
        """
        if not stream_key:
            return ''
        row = None
        for candidate in (self.results or []):
            if isinstance(candidate, dict) and _result_identity(candidate) == stream_key:
                row = candidate
                break
        if row is None:
            return ''
        try:
            payload = cache_store.get('stream', stream_key)
        except Exception:
            payload = None
        try:
            text = source_details.for_entry(row, payload)
        except Exception as exc:
            log.silent('RESULTS_WIN', exc)
            return ''
        from .stream_ranking import recommendation
        visible = getattr(self, '_visible_rows', None) or self.results or []
        best_index, factor = recommendation(visible, self._ranking_settings)
        if best_index is not None and _result_identity(visible[best_index]) == stream_key:
            explanation = tr('مقترح حسب إعداداتك') + ': ' + _recommendation_reason(factor)
            text = explanation + '\n' + tr('الترشيح من بيانات المصدر، وليس قياسًا لسرعة الرابط.') + '\n\n' + text
        # scripts the skin's fonts cannot draw (CJK, Hangul) would show as boxes
        text = _UNSUPPORTED_KODI_FONT_RE.sub(' ', text)
        return '\n'.join(re.sub(r'[ \t]{3,}', '  ', line).rstrip() for line in text.split('\n'))

    def _selected_filter_value(self):
        try:
            item = self.getControl(2100).getSelectedItem()
        except Exception:
            item = None
        if item and item.getProperty('halo_header'):
            return None
        return item.getProperty('filter_value') if item else 'ALL'

    def _skip_drawer_heading(self, action_id):
        """v5.10.438: the Halo drawer's headings are rows the cursor steps over."""
        try:
            control = self.getControl(2100)
            pos = int(control.getSelectedPosition())
            size = int(control.size())
            step = -1 if action_id in (3, 5) else 1
            nxt = pos
            while 0 <= nxt < size and control.getListItem(nxt).getProperty('halo_header'):
                nxt += step
            if not 0 <= nxt < size:
                nxt = pos
                while 0 <= nxt < size and control.getListItem(nxt).getProperty('halo_header'):
                    nxt -= step
            if nxt != pos and 0 <= nxt < size:
                control.selectItem(nxt)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _filters_open(self):
        try:
            return self.getProperty('filters_visible') == 'true'
        except Exception:
            return False

    def _open_filters(self):
        # v5.10.557: the filters are a panel of their own (source_filter): several groups at
        # once, counts on every chip, smart picks. The old drawer stays as the fallback.
        if self._closing or self._mode_dialog_open:
            return False
        if self._open_filter_panel():
            return True
        if len(self.filters or []) <= 1:
            return False
        self.setProperty('filters_visible', 'true')
        try:
            self.setFocusId(2100)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        # v5.10.447: the cursor starts on the filter that is on (else the order)
        try:
            want = (self.active_filter if str(self.active_filter or 'ALL') != 'ALL'
                    else getattr(self, 'active_sort', ''))
            values = getattr(self, '_drawer_values', None) or []
            if want in values:
                self.getControl(2100).selectItem(values.index(want))
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        return True

    def _open_filter_panel(self):
        rows = [row for row in self._scoped(self.results) if isinstance(row, dict)]   # v5.10.612
        if not rows:
            return False
        from . import source_filter
        before = dict((g, set(v)) for g, v in (getattr(self, 'smart', None) or {}).items() if v)
        state = {'changed': False}

        def follow(chosen, sort):
            """The list shows the choice at once, while the panel is still open."""
            chosen = dict((g, set(v)) for g, v in chosen.items() if v)
            changed = chosen != (getattr(self, 'smart', None) or {})
            if changed:
                self._smart_kept = False        # the user's own choice never steps aside
                self.smart = chosen
                self._render_limit = self._render_chunk
                state['changed'] = True
            if sort and sort != self.active_sort:
                self._apply_filter(sort)        # stores the order and draws the list again
            elif changed:
                self._apply_filter(self.active_filter, keep_cursor=False)

        self._mode_dialog_open = True
        self.setProperty('sf_open', '1')        # v5.10.560: Aura's glass panel: the page's left column steps aside
        try:
            sorts = [(key, _sort_mode_label(key).split(u' \u2022 ')[-1]) for key, _label in SORT_MODES]
            chosen, sort, keep = source_filter.run(rows, self._smart_minutes(lookup=True), before, self.active_sort,
                                                   sorts, getattr(self, '_smart_keep', False), on_change=follow,
                                                   edge=not getattr(self, '_halo', True),
                                                   anime=getattr(self, '_anime', False))
        except Exception as exc:
            xbmc.log('[DexHub] filter panel failed, the drawer opens instead: %s' % exc, xbmc.LOGWARNING)
            self._mode_dialog_open = False
            self.clearProperty('sf_open')
            return False
        self._mode_dialog_open = False
        self.clearProperty('sf_open')
        self._action_guard['filter'] = time.monotonic()
        follow(chosen, sort)
        chosen = dict((g, set(v)) for g, v in chosen.items() if v)
        if keep != getattr(self, '_smart_keep', False) or (keep and chosen != before):
            source_filter.remember(chosen if keep else {})
        self._smart_keep = bool(keep and chosen)
        if state['changed']:
            xbmc.log('[DexHub] source filter: %s' % (source_filter.summary(chosen) or 'cleared'), xbmc.LOGINFO)
        try:
            self.setFocusId(2000)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        self._drain_pending_updates()
        return True

    def _close_filters(self):
        self.setProperty('filters_visible', 'false')
        self._hold_choose()
        try:
            self.setFocusId(2000)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)

    def _apply_selected_filter(self, filter_value=None):
        # Capture before draining a live provider update. The old order reset
        # list 2100 to its first row, so OK visibly selected one filter but
        # silently applied another.
        filter_value = filter_value or self._selected_filter_value()
        if filter_value is None:
            return
        self._apply_filter(filter_value)
        self._close_filters()
        self._drain_pending_updates()

    def onFocus(self, controlId):
        self._last_input_ts = time.monotonic()
        previous_focus = self._last_focus_id
        self._last_focus_id = controlId
        # Some Kodi builds fire onFocus for every movement inside a list.
        # Rebuilding the source, filter or provider list there makes its
        # cursor hitch or jump. Apply queued rows only when focus actually
        # crosses between controls (or enters a non-list control).
        same_interactive_list = (
            controlId == previous_focus and controlId in (2000, 2100, 2300))
        if not same_interactive_list:
            self._update_subtitle_status()
            self._drain_pending_updates()

    def onClick(self, controlId):
        self._last_input_ts = time.monotonic()
        # v5.10.21 GUI wake-up.  Handle before normal click guards so a late
        # provider snapshot is painted even while the cursor remains still.
        if controlId == 2999:
            try:
                self._gui_wake_pending.clear()
            except Exception:
                pass
            if not self._closing:
                self._drain_pending_updates()
            return
        self._touch_interactive()
        if controlId in (2000, 2200):
            self._update_subtitle_status()
        if self._closing or self._mode_dialog_open:
            return
        if controlId == 2000:
            # Keep the row under the cursor stable. A queued live refresh is
            # intentionally not applied until after this selection.
            if not self._guard_action('choose'):
                self._choose()
        elif controlId == 2100:
            filter_value = self._selected_filter_value()
            if filter_value is None:
                return
            if not self._guard_action('filter'):
                self._apply_selected_filter(filter_value)
        elif controlId == 2200:
            if not self._guard_action('mode'):
                self._pick_play_mode()
        elif controlId == 2201:
            self._open_filters()               # v5.10.439: Halo's Filters button
        elif controlId == 2202:
            self._halo_settings()
        elif controlId == 2420:
            # v5.10.612: Dex Glass on one add-on: every source, in the chosen theme's page
            self._open_all = True
            self._handover = True
            self.selected = None
            self._closing = True
            self.close()
        elif controlId == 2401:
            self._halo_stop_search()
        elif controlId == 2402:
            self.selected = None
            self._closing = True
            self._shutdown()
            self.close()
        elif controlId in (2411, 2412, 2413, 2414, 2415):
            self._halo_quality_tile(controlId)
        elif controlId == 2300:
            # v4.6.1: provider chip — apply / toggle the top-level V: filter.
            if not self._guard_action('chip'):
                self._apply_chip_filter()
                self._drain_pending_updates()

    def _source_status_menu(self):
        from . import source_diagnostics as diagnostics
        states = diagnostics.snapshot()
        if not states:
            xbmcgui.Dialog().notification('Dex Hub', tr('لا توجد حالة مسجلة لهذا البحث'))
            return
        labels = ['%s / %s / %.1fs' % (s['name'], diagnostics.LABELS.get(s['status'], s['status']),
                   s.get('elapsed', time.monotonic()-s['started'])) for s in states]
        idx = xbmcgui.Dialog().select(tr('حالة المصادر — اختر لإعادة المحاولة'), labels)
        if idx < 0:
            return
        if self.getProperty('loading_more') == 'true':
            xbmcgui.Dialog().notification('Dex Hub', tr('البحث مستمر؛ انتظر اكتماله قبل إعادة المحاولة'))
            return
        state = states[idx]
        # Retry only after the live scan is done: its snapshots must not
        # overwrite a manually refreshed source list.
        if not callable(self.retry_source):
            xbmcgui.Dialog().notification('Dex Hub', tr('إعادة المحاولة غير متاحة من هذا المدخل'))
            return
        fresh = self.retry_source(state, self.meta)
        if fresh:
            self.results = [r for r in self.results if (r.get('provider_name_raw') or r.get('provider')) != state['name']] + fresh
            self._build_filters()
            self._apply_filter(self.active_filter)

    def onAction(self, action):
        self._last_input_ts = time.monotonic()
        if self._closing or self._mode_dialog_open:
            # While the play-mode picker is up (or after a successful pick),
            # ignore every action to prevent stacked dialogs.
            return
        action_id = self.way(action.getId())      # v5.10.678: Left and Right as the page means them
        # Cursor movement must stay pure: no subtitle cache query, Home-window
        # property writes or live-result rebuild in the Up/Down hot path.
        if action_id in (ACTION_SELECT | ACTION_INFO | ACTION_CONTEXT):
            self._touch_interactive()
            self._update_subtitle_status()
        # Cursor movement is intentionally free of live-session rebuilds.
        # The poller coalesces provider updates and wakes the GUI after a short
        # idle debounce, so late rows still appear without tying work to focus.
        if action_id not in (ACTION_MOVE | ACTION_LEFT | ACTION_RIGHT |
                             ACTION_SELECT | ACTION_BACK):
            self._drain_pending_updates()
        try:
            focus_id = self.getFocusId()
        except Exception:
            focus_id = 2000
        drawer_open = self._filters_open()
        if focus_id == 2000 and action_id in (4, 6):
            self._maybe_extend_results()
        if action_id in ACTION_BACK:
            if drawer_open:
                self._close_filters()
                return
            self.selected = None
            self._closing = True
            self._shutdown()
            self.close()
            return
        if action_id in ACTION_CONTEXT:
            self._results_menu()
            return
        if action_id in ACTION_INFO:
            self._show_info()
            return
        if drawer_open and action_id in ACTION_RIGHT:
            # RIGHT closes without changing the selected filter; OK applies.
            self._close_filters()
            return
        if drawer_open and focus_id == 2100 and action_id in ACTION_MOVE and getattr(self, '_halo', False):
            self._skip_drawer_heading(action_id)
        if drawer_open and focus_id == 2100 and action_id in ACTION_SELECT:
            filter_value = self._selected_filter_value()
            if filter_value is None:
                return
            if not self._guard_action('filter'):
                self._apply_selected_filter(filter_value)
            return
        if focus_id == 2200 and action_id in ACTION_SELECT:
            if not self._guard_action('mode'):
                self._pick_play_mode()
            return
        if focus_id == 2000 and action_id in ACTION_SELECT:
            if not self._guard_action('choose'):
                self._choose()
            return
        if focus_id == 2300 and action_id in ACTION_SELECT:
            if not self._guard_action('chip'):
                self._apply_chip_filter()
                self._drain_pending_updates()
            return
        if focus_id == 2000 and getattr(self, '_grid', False) and action_id in (ACTION_RIGHT | ACTION_LEFT):
            return          # v5.10.612: Flix's grid: Left / Right move between its two columns
        if focus_id == 2000 and self.getProperty('glass_one') and action_id in (ACTION_RIGHT | ACTION_LEFT):
            # v5.10.612: Dex Glass on one add-on: no other group to step to; Left opens the filters
            if action_id in ACTION_LEFT and not drawer_open:
                self._open_filters()
            return
        if focus_id == 2000 and action_id in ACTION_RIGHT:
            # v5.10.105: RIGHT switches to the next group (chip) in place; the
            # bar above stays reachable with UP from the first copy.
            if not self._guard_action('group', 0.12):
                self._step_group(1)
            return
        if not drawer_open and action_id in ACTION_LEFT and focus_id == 2000:
            # LEFT goes back one group; from All it opens the filters and
            # sort drawer, as before.
            if not self._guard_action('group', 0.12):
                if not self._step_group(-1):
                    # v5.10.447: the far left opens the filters (no button);
                    # the quality tiles are Left from the first tab
                    self._open_filters()
            return
        if not drawer_open and action_id in ACTION_LEFT and focus_id == 2100:
            # an older skin variant whose onleft still moves the focus to the
            # hidden drawer list before Python receives the action
            self._open_filters()
            return

    def _shutdown(self):
        # Close the shared session before waiting for our lightweight poller.
        # This synchronously fires the registered race-cancel callback, rejects
        # every later session update and makes Back a real cancellation path
        # rather than merely hiding the dialog while providers keep parsing.
        try:
            if self.session_key and not getattr(self, '_handover', False):
                source_session.close(self.session_key)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        try:
            self._poll_stop.set()
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        try:
            with self._pending_lock:
                self._pending_payload = None
                self._pending_art = None
            self._gui_wake_pending.clear()
        except Exception:
            pass
        # Subtitle prefetch belongs to this picker too.  Stop its remaining
        # provider/id work when the user leaves without choosing a stream.
        if not self.selected:
            try:
                from .playback.subtitle_files import cancel_subtitle_prefetch
                cancel_subtitle_prefetch(
                    self.meta.get('media_type') or 'movie',
                    self.meta.get('canonical_id') or '',
                    season=self.meta.get('season'), episode=self.meta.get('episode'))
            except Exception as _silent_exc:
                log.silent('RESULTS_WIN', _silent_exc)
        try:
            if self._poll_thread and self._poll_thread.is_alive():
                self._poll_thread.join(0.2)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
        # v3.9.34: clear stale art properties from the home window so the
        # next SourcesWindow opening for a DIFFERENT item doesn't briefly
        # show the previous item's poster/clearlogo/fanart before the
        # new onInit() can populate them. The bug: home window keeps
        # `dexhub.source.poster` etc set between window opens, and the
        # skin reads them as $INFO bindings; if the user picked item A,
        # closed the picker, then opened item B, the half-second between
        # the new picker's open and its onInit setting fresh values
        # showed A's art.
        try:
            home = xbmcgui.Window(10000)
            for key in (
                'dexhub.source.fanart', 'dexhub.source.clearlogo',
                'dexhub.source.poster', 'dexhub.source.thumb',
                'dexhub.source.title',  'dexhub.source.plot',
                'dexhub.source.year',   'dexhub.source.rating',
                'dexhub.source.genre',  'dexhub.source.studio',
            ):
                try:
                    home.clearProperty(key)
                except Exception as _silent_exc:
                    log.silent('RESULTS_WIN', _silent_exc)
        except Exception as _silent_exc:
            log.silent('RESULTS_WIN', _silent_exc)
    def run(self):
        # v5.10.612: a source card of one copy: when its row is here already,
        # it plays without the page showing at all
        want = getattr(self, '_autoplay_group', '')
        if want:
            rows = [r for r in (self.results or []) if isinstance(r, dict) and _row_group_filter(r) == want]
            if len(rows) == 1 and rows[0].get('stream_key') and self.play_mode:
                xbmc.log('[DexHub] Dex Glass: the card\'s one copy plays at once', xbmc.LOGINFO)
                self.selected = str(rows[0].get('stream_key'))
                self.play_with_subtitles = (self.play_mode == MODE_PLAY_SUBS)
                self._shutdown()
                return {'stream_key': self.selected, 'play_with_subtitles': self.play_with_subtitles,
                        'play_mode': self.play_mode}
            if rows:
                self._autoplay_group = ''
                self.setProperty('flix_autoplay', '')
        self.doModal()
        self._shutdown()
        return {
            'stream_key': self.selected,
            'play_with_subtitles': self.play_with_subtitles,
            'play_mode': self.play_mode,
            'open_all': bool(getattr(self, '_open_all', False)),
        }


def _halo_quality(row, bits=()):
    """v5.10.438: '4k', '1080', '720', 'sd' or '' (unknown) from the row's
    quality, else its name, file and lines; SD only when something says so."""
    from .sources_loading import _quality_bucket
    blob = ' '.join(str(x or '') for x in (
        row.get('quality'), ' '.join(bits or ()), ' '.join(row.get('video_bits') or ()),
        row.get('filename'), row.get('stream_name_raw'), row.get('stream_desc_raw'))).lower()
    bucket = _quality_bucket(blob)
    if bucket == 'sd' and not _HALO_SD_RE.search(blob):
        return ''
    return bucket


_HALO_SD_RE = re.compile(r'\b(480p?|576p?|sd|dvd(rip)?|xvid|cam|ts|hdtv)\b')


def _halo_tone(text):
    """v5.10.443: the Halo badge style for a badge word. Gradients for what
    makes a copy special (Dolby Vision, HDR, Atmos, DTS:X, Hybrid), light for
    lossless (Remux, TrueHD, DTS-HD MA), red for low quality, an outline for
    where it comes from and plain audio, grey for the rest."""
    t = str(text or '').upper().replace(' ', '')
    if t in ('DV', 'DOLBYVISION', 'DOVI'):
        return 'dv'
    if t.startswith('HDR') or t == 'HLG':
        return 'hdr'
    if t == 'ATMOS':
        return 'atmos'
    if t in ('DTS-X', 'DTS:X', 'DTSX'):
        return 'dtsx'
    if t == 'HYBRID':
        return 'hybrid'
    if t in ('AR-AUDIO', 'AR-SUBS'):                 # v5.10.676
        return 'ar_audio' if t == 'AR-AUDIO' else 'ar_subs'
    if t == 'REMUX':
        return 'remux'
    if t in ('TRUEHD', 'DTS-HDMA', 'DTS-HD.MA', 'DTS-HDMA'):
        return 'lossless'
    if t in ('CAM', 'TS', 'TC', 'SCR', 'HDCAM', 'TELESYNC', 'HC', 'HCSUBS'):
        return 'low'
    if t in ('WEB', 'WEB-DL', 'WEBDL', 'WEBRIP', 'BLURAY', 'BLU-RAY', 'BDRIP', 'HDTV', 'DVD', 'DVDRIP',
             'DD', 'DD+', 'DDP', 'AC3', 'EAC3', 'DTS', 'DTS-HD', 'SDR', '3D', 'IMAX'):
        return 'outline'
    return ''


_PRISM_BADGE_COLOURS = {
    'dv': ('badge_dv.png', 'FFFFFFFF', 'FFFFFFFF'),
    'hdr': ('badge_hdr.png', 'FFFFFFFF', 'FF2A1A05'),
    'atmos': ('badge_atmos.png', 'FFFFFFFF', 'FFFFFFFF'),
    'dtsx': ('badge_dtsx.png', 'FFFFFFFF', 'FFFFFFFF'),
    'hybrid': ('badge_hybrid.png', 'FFFFFFFF', 'FFFFFFFF'),
    'remux': ('round8.png', 'FFEDEEF0', 'FF0B0D12'),
    'lossless': ('round8.png', 'FFDCDDE0', 'FF0B0D12'),
    'low': ('round8.png', 'FFC83C3C', 'FFFFFFFF'),
    'outline': ('badge_outline.png', 'FFFFFFFF', 'FFFFFFFF'),
    'ar_audio': ('round8.png', 'FF1F8A54', 'FFFFFFFF'),     # v5.10.676: Arabic sound
    'ar_subs': ('round8.png', 'FF1F6E94', 'FFFFFFFF'),      # v5.10.676: Arabic subtitles
}


def badge_name(key):
    """A badge's word as the row shows it (v5.10.676: the Arabic badges in the UI's language)."""
    key = str(key or '')
    if key in ('AR-AUDIO', 'AR-SUBS'):
        try:
            from .i18n import is_english
            english = is_english()
        except Exception:
            english = False
        if key == 'AR-AUDIO':
            return 'Arabic audio' if english else 'صوت عربي'
        return 'Arabic subs' if english else 'ترجمة عربي'
    return _HALO_NAMES.get(key, key)


_HALO_NAMES = {'DTS-X': 'DTS:X', 'DTSX': 'DTS:X', 'BLURAY': 'BLU-RAY', 'TRUEHD': 'TrueHD', 'H264': 'H.264',
               'H265': 'H.265', 'WEB-DL': 'WEB', 'WEBDL': 'WEB', 'DTS-HDMA': 'DTS-HD MA', 'DDP': 'DD+'}

_AURA_CH = re.compile(r'(?<![0-9.])(?:([57])[ .](1)|(2)[ .](0))(?![0-9])')
_AURA_SOUND = (('FLAC', r'(?<![A-Z0-9])FLAC'), ('PCM', r'(?<![A-Z0-9])L?PCM'), ('Dolby Digital', r'(?<![A-Z0-9])(?:AC[ ._-]?3|DD)(?![A-Z+])'),
               ('AAC', r'(?<![A-Z0-9])AAC'), ('Opus', r'(?<![A-Z0-9])OPUS'), ('MP3', r'(?<![A-Z0-9])MP3'))
_AURA_FILE = re.compile(r'[^\s/\\|]+\.(?:mkv|mp4|m2ts|ts|avi|iso|m4v|wmv|mov)\b', re.I)


_AURA_EXT = re.compile(r'\.(mkv|mp4|m2ts|ts|avi|iso|m4v|wmv|mov)$', re.I)


def _aura_release_name(name, work=''):
    """v5.10.560: a release's name without the title's own words and year (the page shows the title
    in large already) and without dots: 'John.Wick.Chapter.3.Parabellum.2019.PROPER.UHD.BluRay.2160p
    .TrueHD.Atmos.7.1.DV.HEVC.HYBRID.REMUX-FraMeSToR' -> 'PROPER UHD BluRay 2160p TrueHD Atmos 7.1 DV
    HEVC HYBRID REMUX-FraMeSToR' (the user, 12 Nov 2026: the name came cut off)."""
    text = _AURA_EXT.sub('', str(name or '').strip())
    for one in (work if isinstance(work, (list, tuple)) else [work]):
        words = [w for w in re.split(r'[^0-9a-z]+', str(one or '').lower()) if w]
        if not words:
            continue
        # the title's words in order at the start, whatever separates them, then a year
        # (up to two of them: '1917 / 1917 (2019) UHD...', where the title itself reads as a year)
        pattern = r'^\W*' + r'[\W_]+'.join(re.escape(w) for w in words) + r'[\W_]*(?:\(?(?:19|20)\d\d\)?[\W_]*){0,2}'
        cut = re.sub(pattern, '', text, count=1, flags=re.I)
        if len(cut) >= 6 and cut != text:
            text = cut
            break
    text = re.sub(r'(?<=\D)\.|\.(?=\D)|_', ' ', text)        # dots between words, not in 7.1 or 5.1
    text = re.sub(r'[\[\]{}]', ' ', text)
    text = re.sub(r'\s*-\s*(?=[A-Za-z0-9]+$)', '-', text.strip())
    text = re.sub(r'\b([HhXx]) (26[45])\b', r'\1.\2', text)       # H.265, x264
    return re.sub(r'\s{2,}', ' ', text).strip(' -.')


def _aura_props(row, minutes=0, anime=False, work=''):
    """v5.10.560: the Aura theme's row and its file details, as words instead of badges.
    Row: aura_kind (Remux, WEB...), aura_head ('Dolby Vision · TrueHD Atmos 7.1'), aura_sub
    ('FraMeSToR · 80.3 GB · ~82 Mbps'), aura_tier, aura_ready. Details of the selected row:
    aura_big, aura_video, aura_audio, aura_size, aura_release, aura_file."""
    from . import source_filter as F
    from .i18n import is_english
    en = is_english()
    fact = F.facts(row, minutes, anime)
    name = lambda key: F.NAMES.get(key, (key, key))[1 if en else 0]
    blob = _row_quality_blob(row)
    pics = [name(k) for k in ('DV', 'HDR10+', 'HDR') if k in fact.get('pic', ())]
    aud = fact.get('aud', ())
    codec = next((k for k in ('TRUEHD', 'DTSX', 'DTSHD', 'DDP', 'DTS') if k in aud), '')
    sound = name(codec) if codec else ''
    if codec == 'DDP':
        sound = 'DD+'
    if 'ATMOS' in aud:
        sound = (sound + ' Atmos').strip()
    if not sound:
        sound = next((label for label, pattern in _AURA_SOUND if re.search(pattern, blob)), '')
    # the channels: from the release's own name, after its sound format ('TrueHD.7.1', 'DDP5.1')
    names = ' '.join(str(row.get(k) or '') for k in ('stream_desc_raw', 'stream_title', 'filename', 'name'))
    channels = _AURA_CH.search(' '.join(str(b) for b in (row.get('audio_bits') or ()))) or \
        _AURA_CH.search(names.upper().split('P ', 1)[-1])
    if channels and sound:
        sound = '%s %s.%s' % (sound, channels.group(1) or channels.group(3), channels.group(2) or channels.group(4))
    video = ('AV1' if re.search(r'(?<![A-Z0-9])AV1(?![A-Z0-9])', blob) else
             'HEVC' if re.search(r'HEVC|[HX][ .]?265', blob) else
             'H.264' if re.search(r'[HX][ .]?264|(?<![A-Z0-9])AVC(?![A-Z0-9])', blob + ' ' + names.upper()) else
             'XviD' if re.search(r'XVID|DIVX', blob) else '')
    res = {'4K': '4K', '1080': '1080p', '720': '720p', 'SD': 'SD'}.get(fact.get('res'), '')
    kind = name(fact['rel']) if fact.get('rel') else ''
    group = ''
    try:
        from . import trash_guides
        group = str(trash_guides._kept(row, anime)[3] or '')
    except Exception:
        pass
    size = _sort_size_bytes(row)
    size_text = _nuvio_size(row.get('stream_video_size')) or str(row.get('size_label') or '').strip()
    if size_text in ('--', '0', '0 B'):
        size_text = ''
    rate = ''
    mbps = _need_mbps(row, minutes)
    fit = ''
    if mbps:
        rate = ('~%d Mbps' % round(mbps)) if mbps >= 10 else ('~%.1f Mbps' % mbps)
        # v5.10.612: against the line: green plays easily, yellow is close, red will likely buffer
        fit = _line_fit(row, mbps)
    tier = fact.get('tier') or ''
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    filename = str(row.get('filename') or hints.get('filename') or '').strip()
    if not filename:
        for text in (row.get('stream_title'), row.get('stream_desc_raw'), row.get('stream_name_raw'), row.get('name')):
            found = _AURA_FILE.search(str(text or ''))
            if found:
                filename = found.group(0)
                break
    if not filename:
        filename = _nuvio_text(row.get('stream_title') or row.get('stream_desc_raw') or row.get('name') or '',
                               lines=1).replace('\n', ' ')
    # the row's line says which copy it is (its kind and its release group): the picture and the
    # sound are its badges, the resolution its pill, so nothing is said twice (the user, 12 Nov
    # 2026: "the data is repeated")
    head = '  ·  '.join(x for x in (kind, group) if x)
    if not head:
        head = _nuvio_text(row.get('stream_desc_raw') or row.get('stream_title') or
                           row.get('stream_name_raw') or row.get('name') or '', lines=1).replace('\n', ' ')
    chan = ('%s.%s' % (channels.group(1) or channels.group(3), channels.group(2) or channels.group(4))) if channels else ''
    ready = row.get('cached')
    if row.get('in_library'):
        ready_text, ready_kind = tr('في حسابك'), 'lib'
    elif ready is True or ready is False:
        ready_text, ready_kind = (tr('جاهز'), 'ok') if ready else (tr('غير جاهز'), 'no')
    else:
        # neither: how it is served (Direct, Usenet...), as the other themes write it
        ready_text = re.sub(r'\[/?(?:COLOR|B|I)[^\]]*\]', '', str(row.get('source_type_label') or '')).strip()
        ready_text, ready_kind = (ready_text[:1].upper() + ready_text[1:].lower() if ready_text.isupper() else ready_text), ''
    score = ''
    try:
        kept = trash_guides._kept(row, anime)
        score = str(int(kept[0])) if kept[1] else ''
    except Exception:
        pass
    dash = lambda text: text or u'\u2013'
    codec_name = name(codec) if codec else re.sub(r'\s+\d\.\d$', '', sound).replace(' Atmos', '').strip()
    if codec == 'DDP':
        codec_name = 'DD+'
    extra = '  ·  '.join(x for x in ('Atmos' if 'ATMOS' in aud else '',
                                     ('%s.%s' % (channels.group(1) or channels.group(3), channels.group(2) or channels.group(4)))
                                     if channels and sound else '') if x)
    if 'ATMOS' in aud and not codec:
        codec_name, extra = 'Atmos', extra.replace('Atmos', '').strip(' ·')
    flags = []
    for label, pattern in (('Hybrid', r'HYBRID'), ('Proper', r'(?<![A-Z])PROPER'), ('Repack', r'(?<![A-Z])REPACK'),
                           ('IMAX', r'(?<![A-Z])IMAX'), ('Extended', r'(?<![A-Z])EXTENDED'),
                           ('Remastered', r'REMASTERED'), ("Director's cut", r'DIRECTOR.?S[ ._-]?CUT'),
                           ('Unrated', r'(?<![A-Z])UNRATED'), ('Criterion', r'(?<![A-Z])CRITERION')):
        if re.search(pattern, blob) or re.search(pattern, names.upper()):
            flags.append(label)
    bits = re.search(r'(?<![0-9])(8|10|12)[ ._-]?BIT', blob) or re.search(r'(?<![0-9])(8|10|12)[ ._-]?BIT', names.upper())
    title = _aura_release_name(filename, work)
    meta = '  ·  '.join(x for x in (size_text, str(row.get('addon') or row.get('provider_name_raw') or row.get('provider') or '').upper(),
                                    rate) if x)
    ready_tone = {'ok': 'FF4CC38A', 'no': 'FFF2B84B', 'lib': 'FF7FD1FF'}.get(ready_kind, '')
    meta2 = ('[COLOR %s][B]%s[/B][/COLOR]  ·  %s' % (ready_tone, ready_text, meta) if ready_tone and meta else
             '[COLOR %s][B]%s[/B][/COLOR]' % (ready_tone, ready_text) if ready_tone else meta)
    out = {'aura_title': title, 'aura_meta': meta, 'aura_meta2': meta2, 'aura_res2': {'4K': '2160p', '1080p': 'Full HD', '720p': 'HD'}.get(res, ''),
           'aura_bits': ('%s-bit' % bits.group(1)) if bits else '', 'aura_kind2': dash(kind),
           'aura_flags': '  ·  '.join(flags[:2]),
           'aura_pic': dash(pics[0] if pics else ('SDR' if res else '')), 'aura_pic2': pics[1] if len(pics) > 1 else '',
           'aura_snd': dash(codec_name), 'aura_snd2': extra, 'aura_codec': dash(video), 'aura_group': dash(group),
           'aura_gb': dash(size_text), 'aura_rate': rate, 'aura_score': dash(score), 'aura_fit': fit,
           # the line under the copy's name: its channels and edition (the bitrate is under its size)
           'aura_sub2': '  ·  '.join(x for x in [chan] + flags[:2] if x),
           'aura_q': res, 'aura_kind': kind, 'aura_head': head,
           'aura_sub': '  ·  '.join(x for x in (group, size_text, rate) if x),
           'aura_tier': ('Tier %s' % tier[1:]) if tier else '', 'aura_ready': ready_text, 'aura_rk': ready_kind,
           'aura_big': ' '.join(x for x in (res, pics[0] if pics else kind) if x),
           'aura_video': '  ·  '.join(x for x in [video, res] + pics if x),
           'aura_audio': sound, 'aura_size': '  ·  '.join(x for x in (size_text, rate) if x),
           'aura_release': '  ·  '.join(x for x in (kind, group) if x), 'aura_file': filename}
    # aura_rk and aura_q are compared by the page: kept bare (the anchor is a character)
    out = dict((key, value if key in ('aura_rk', 'aura_q', 'aura_meta2', 'aura_fit') or value == u'\u2013'
                else _bidi_anchor(_kodi_safe_text(value))) for key, value in out.items())
    if fit and rate:
        # v5.10.612: the bitrate in the line's colour (after the cleaning, which drops colour tags)
        shown = '[COLOR %s]%s[/COLOR]' % (_FIT_COLOURS[fit], rate)
        for key in ('aura_rate', 'aura_sub', 'aura_size'):
            if rate in out.get(key, ''):
                out[key] = out[key].replace(rate, shown, 1)
    return out


def _is_anime_title(meta):
    """An anime title: in the anime id mapping (anime_ids), or Anime among
    its genres."""
    meta = meta or {}
    if 'anime' in str(meta.get('genre') or '').lower():
        return True
    try:
        from . import anime_ids
        return bool(anime_ids.lookup({'tmdb_id': meta.get('tmdb_id'), 'imdb_id': meta.get('imdb_id'),
                                      'tvdb_id': meta.get('tvdb_id')}))
    except Exception:
        return False


def _theme_page():
    """The sources page of the chosen theme, for Dex Glass's "All sources" (v5.10.612)."""
    try:
        from .ui_preferences import value as _pref
        return {'halo': 'sources_halo.xml', 'full': 'sources_nuvio.xml', 'aura': 'sources_aura.xml',
                'classic': 'sources_classic.xml', 'flix': 'sources_flix.xml',
                'glass': 'sources_aura.xml'}.get(_pref('sources_row_style'), 'sources_results.xml')
    except Exception:
        return 'sources_aura.xml'


def open_sources_window(results, meta, play_mode=MODE_ASK, session_key='', retry_source=None):
    # v5.10.442: three themes: Prism (sources_nuvio.xml, the add-on's own
    # lines like Nuvio TV, key "full"), Compact (sources_results.xml) and
    # Halo (sources_halo.xml, ready-made)
    skin_xml = 'sources_results.xml'
    try:
        from .ui_preferences import value as _pref
        # v5.10.481: and Classic (sources_classic.xml, 5.10.441's page: the
        # poster on the left, the logo and every rating on top, the groups as tabs)
        # v5.10.560: and Aura (sources_aura.xml: rows as words, the selected file's details)
        skin_xml = {'halo': 'sources_halo.xml', 'full': 'sources_nuvio.xml', 'aura': 'sources_aura.xml',
                    'classic': 'sources_classic.xml', 'flix': 'sources_flix.xml',
                    'glass': 'sources_glass.xml'}.get(_pref('sources_row_style'), 'sources_results.xml')
    except Exception:
        pass
    try:
        from .title_sources import take_sheet       # v5.10.612: a card on the title page: Dex Glass over it
        if take_sheet():
            skin_xml = 'sources_glass.xml'
    except Exception:
        pass
    # v5.10.444: the three pages share one layout; your badges fit the text
    # column (1.3 times larger, so 470 px is about 610 on screen)
    SOURCE_BADGE_LIMIT[0] = 1170 if skin_xml == 'sources_classic.xml' else 470
    try:
        from . import fel
        _m = meta if isinstance(meta, dict) else {}
        _imdb = str(_m.get('imdb_id') or _m.get('imdbnumber') or _m.get('imdb') or '')
        _FEL_TITLE[0] = fel.is_fel(_imdb)
    except Exception:
        _FEL_TITLE[0] = False
    try:
        from . import line_speed              # v5.10.612: each copy against the line
        _LINE[0], _LINE[1] = line_speed.estimate()
    except Exception:
        _LINE[0], _LINE[1] = 0.0, 0
    try:
        xbmc.log('[DexHub] scan-ui results window: opening with %d row(s)' % len(results or []), xbmc.LOGINFO)
    except Exception:
        pass
    def _build(skin_xml, rows):
        # v5.10.612: one page made ready; Dex Glass's "All sources" builds a second one
        from .homeui.ui_size import rtl      # v5.10.678: from the right with an Arabic viewer
        win = SourcesWindow(rtl(skin_xml), ADDON_PATH, 'Default', '1080i', results=rows, meta=meta, play_mode=play_mode, session_key=session_key, retry_source=retry_source)
        # v5.10.444: every theme has Halo's layout and behaviour; v5.10.481: but
        # the Classic theme, the page of 5.10.441 with its own
        win._halo = skin_xml != 'sources_classic.xml'
        win._prism = skin_xml == 'sources_nuvio.xml'
        win._flag_strip = skin_xml in ('sources_nuvio.xml', 'sources_halo.xml')      # v5.10.670 (tools/src_flags.py)
        if win._prism:
            win._render_chunk = win._render_limit = 8
            win._append_chunk = 6
        # v5.10.479: Compact shows them under the picture; v5.10.481: Classic on top
        win._want_ratings = skin_xml in ('sources_results.xml', 'sources_classic.xml', 'sources_aura.xml', 'sources_flix.xml', 'sources_glass.xml')   # v5.10.560: Aura
        win._anime = _is_anime_title(meta)                # v5.10.447: TRaSH's anime scores
        # v5.10.560: Aura; v5.10.574: every theme but Classic takes Aura's colours: the backdrop's
        # colour bloom and the gold highlight
        win._aura = skin_xml in ('sources_aura.xml', 'sources_flix.xml', 'sources_glass.xml')   # v5.10.612: Flix, Glass: Aura's data
        win._grid = skin_xml == 'sources_flix.xml'      # v5.10.612: Flix's copies in two columns
        if skin_xml == 'sources_glass.xml' and getattr(win, '_card_group', ''):
            # v5.10.612: opened from a source card: that add-on alone, its logo and name on top,
            # and "All sources" in place of the add-on row (the user: only the card's own copies)
            _name = win._card_group
            win.setProperty('glass_one', _name)
            # the card's add-on is the page itself, not one filter of it: a quality or the
            # filter panel narrows its copies (it used to swap the add-on for 4K of every one)
            win._scope = 'V:%s' % _name.strip().upper()
            win._want_group = ''
            if str(win.active_filter or '').startswith('V:'):
                win.active_filter = 'ALL'
            try:
                win.setProperty('glass_one_logo', win._flix_logo({'provider_name_raw': _name}))
            except Exception:
                pass
            from .i18n import is_english as _is_en
            win.setProperty('glass_all', 'All sources' if _is_en() else 'كل المصادر')
            win.setProperty('glass_all_n', str(len(rows or [])))
        win._bloom = skin_xml != 'sources_classic.xml'
        if win._bloom:
            from .i18n import is_english
            # Aura's highlight (the 4K pill, the tab under the cursor, what is on in its filter) and the
            # text colour on it: gold, as its gradient badges (the user did not want white)
            try:
                _home = xbmcgui.Window(10000)
                _home.setProperty('dexhub.aura.rec', '★ RECOMMENDED' if is_english() else '★ موصى به')
                _flix = skin_xml in ('sources_flix.xml', 'sources_glass.xml')   # v5.10.612: Flix's white focus, dark text
                _home.setProperty('dexhub.aura.hi', 'FFFFFFFF' if _flix else 'FFE8C35A')   # Lucent's Gold focus colour
                _home.setProperty('dexhub.aura.ht', 'FF0B0D12' if _flix else 'FF0B1119')   # and its on-focus navy
            except Exception:
                pass
        try:
            from .i18n import is_english
            _en = is_english()
            for _key, _ar, _enw in (('halo_streams', 'المصادر', 'Streams'),        # v5.10.438
                                    ('halo_stop', 'وقّف البحث', 'Stop searching'),  # v5.10.439
                                    ('halo_cancel', 'إلغاء', 'Cancel'),
                                    ('aura_l_sel', 'المصدر المحدد', 'Selected source'),      # v5.10.560
                                    ('aura_l_res', 'الدقة', 'Resolution'), ('aura_l_pic', 'الصورة', 'Picture'),
                                    ('aura_l_video', 'الفيديو', 'Video'), ('aura_l_audio', 'الصوت', 'Sound'),
                                    ('aura_l_size', 'الحجم', 'Size'), ('aura_l_group', 'الفريق', 'Group'),
                                    ('aura_l_rel', 'الإصدار', 'Release'), ('aura_l_ratings', 'التقييمات', 'Ratings'),
                                    ('aura_l_dist', 'المصادر حسب الجودة', 'Sources by quality'),
                                    ('aura_l_rec', '★ موصى به', '★ RECOMMENDED'),
                                    ('aura_l_score', 'تقييم TRaSH', 'TRaSH score'),
                                    ('aura_l_src', 'المصدر', 'Source'), ('aura_l_file', 'اسم الملف', 'File name'),
                                    ('halo_filters', 'الفلتر', 'Filters')):
                win.setProperty(_key, _enw if _en else _ar)
        except Exception:
            pass
        return win

    win = _build(skin_xml, results)
    try:
        result = win.run()
        if isinstance(result, dict) and result.get('open_all'):
            # v5.10.612: Dex Glass opened on one add-on; "All sources" shows every copy in the
            # page of the chosen theme (the search goes on: the first page left the session open)
            rows = list(getattr(win, 'results', None) or results or [])
            theme = _theme_page()
            xbmc.log('[DexHub] Dex Glass: all sources in %s (%d rows)' % (theme, len(rows)), xbmc.LOGINFO)
            del win
            win = _build(theme, rows)
            result = win.run()
        return result
    finally:
        # v5.10.15: the window is gone, so nothing is left to receive results.
        # Closing the session is what lets the live-refresh worker exit its
        # loop instead of running to its 25s ceiling against a destroyed
        # window — the cause of the stuck invoker on the following click.
        try:
            if session_key:
                from . import source_session as _sess
                _sess.close(session_key)
        except Exception:
            pass
        del win
