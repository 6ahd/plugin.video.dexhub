# -*- coding: utf-8 -*-
"""Release-name analysis — the pure, Kodi-free core.

v4.8.5: extracted from plugin.py by AST span. Scope was chosen by
measuring what is genuinely leaf-pure rather than by theme: these
functions read a stream row and a formatter block and return facts —
resolution, HDR, audio, the labelled fields — with no Kodi imports and no
reach back into the renderer. `_stream_facts` itself deliberately STAYS in
plugin.py: it orchestrates thirteen other helpers, and dragging those
along would have turned a safe move into a rewrite.

This is the code that once hid a real bug: the AIO fast path trusted the
formatter with no fallback, so when a preset omitted the labelled fields
every quality badge disappeared and stayed gone for several releases. As a
standalone module it is exercised directly against real release names.
"""
import functools
import html
import re
import unicodedata

from .context import (
    BRACKET_RE, COLOR_TAG_RE, HEX_ENTITIES, MULTI_WS_RE,
    REGIONAL_FLAG_RE, SPECIAL_BLANKS, STREAM_ICON_RE,
)


_GROUP_PATTERNS = {}


def _group_pattern(patt):
    compiled = _GROUP_PATTERNS.get(patt)
    if compiled is None:
        compiled = _GROUP_PATTERNS[patt] = re.compile(patt, re.I)
    return compiled


def _extract_group(values, patterns):
    # v5.10.547: compiled once, and one search instead of findall (only
    # whether a pattern occurs matters): the same list, in the same order
    seen = []
    for value in values:
        text = _normalize_ascii(value).lower()
        for patt, repl in patterns:
            if repl not in seen and _group_pattern(patt).search(text):
                seen.append(repl)
    return seen
def _iter_stream_values(value):
    if value is None:
        return
    if isinstance(value, (list, tuple, set)):
        for entry in value:
            for sub in _iter_stream_values(entry):
                yield sub
        return
    if isinstance(value, dict):
        for entry in value.values():
            for sub in _iter_stream_values(entry):
                yield sub
        return
    sval = str(value).strip()
    if sval:
        yield sval
_STREAM_TEXT_FIELDS = (
    'name', 'title', 'description', 'filename', 'fileName', 'folderName',
    'url', 'externalUrl', 'site', 'host', 'tracker', 'sourceSite',
    'indexer', 'indexerName', 'sourceIndexer', 'source', 'sourceType',
    'transport', 'type', 'addon', 'addonName', 'sourceAddon', 'provider',
    'streamName', 'releaseTitle', 'release', 'bingeGroup', 'resolution',
    'quality', 'encode', 'codec', 'releaseGroup', 'network', 'service',
    'serviceName', 'debridService', 'visualTags', 'audioTags',
    'audioChannels', 'languages', 'size', 'videoSize', 'sizeLabel',
)
_STREAM_HINT_TEXT_FIELDS = (
    'filename', 'fileName', 'name', 'title', 'description', 'bingeGroup',
    'videoSize', 'quality', 'source', 'sourceType', 'transport', 'type',
    'provider', 'site', 'indexer', 'indexerName', 'service', 'serviceName',
    'resolution', 'codec', 'audioTags', 'audioChannels', 'visualTags',
    'languages', 'size',
)
def _collect_stream_texts(row):
    """Collect one bounded fact set for a stream row.

    AIOStreams can return hundreds of rows and some rows carry large subtitle or
    behaviour-hint payloads.  The old implementation flattened those payloads,
    JSON-encoded the hints, and then repeated the same work in five different
    extractors.  Keep only fields that can affect source identity/quality and
    cap the scan so one unusual row cannot stall the picker.
    """
    row = row or {}
    hints = row.get('behaviorHints') or {}
    texts = []
    seen = set()

    def _append(value):
        for sval in _iter_stream_values(value):
            text = str(sval or '').strip()
            if not text:
                continue
            # Enough for filenames and formatter descriptions while avoiding
            # embedded manifests/tokens turning into multi-kilobyte regex input.
            if len(text) > 768:
                text = text[:768]
            if text in seen:
                continue
            seen.add(text)
            texts.append(text)
            if len(texts) >= 48:
                return True
        return False

    for key in _STREAM_TEXT_FIELDS:
        if _append(row.get(key)):
            return texts
    if isinstance(hints, dict):
        for key in _STREAM_HINT_TEXT_FIELDS:
            if _append(hints.get(key)):
                break
    return texts
def _extract_audio_bits(*values):
    patterns = [
        (r'\batmos\b', 'ATMOS'),
        (r'\btruehd\b|\btrue-hd\b', 'TRUEHD'),
        (r'\bdolby\s*digital\s*plus\b|\bddp(?:\+|\b)|\beac-?3\b|\bdd\+\b', 'DD+'),
        (r'\bdolby\s*digital\s*ex\b|\bdd-?ex\b', 'DD-EX'),
        (r'\bdolby\s*digital\b|\bdd\b', 'DD'),
        (r'\bac-?3\b', 'AC3'),
        (r'\bdts\s*x\b|\bdtsx\b', 'DTS-X'),
        (r'\bdts[- ]?hd\s*master\s*audio\b|\bdts[- ]?hd\s*ma\b', 'DTS-HD MA'),
        (r'\bdts[- ]?hd\b', 'DTS-HD'),
        (r'\bdts\b', 'DTS'),
        (r'\bflac\b', 'FLAC'),
        (r'\baac\b', 'AAC'),
        (r'\bopus\b', 'OPUS'),
        (r'\bmp3\b', 'MP3'),
        (r'\bpcm\b', 'PCM'),
        (r'\b8ch(?:\s*audio)?\b', '8CH'),
        (r'\b7\.1\b|\b7ch(?:\s*audio)?\b', '7.1'),
        (r'\b6ch(?:\s*audio)?\b|\b5\.1\b', '5.1'),
        (r'\b2ch(?:\s*audio)?\b|\b2\.0\b', '2.0'),
        (r'\bmulti(?:[- ]?audio|[- ]?lang(?:uages?)?)?\b', 'MULTI'),
        (r'\bdual(?:[- ]?audio)?\b', 'DUAL'),
        (r'\bdubbed?\b|\bdub\b', 'DUBBED'),
        (r'\bsubs?\b|\bsubbed\b|\bsubtitles\b', 'SUBS'),
        (r'\barabic\b', 'ARABIC'),
        (r'\benglish\b', 'ENGLISH'),
        (r'\brussian\b', 'RUSSIAN'),
    ]
    return _extract_group(values, patterns)
def _extract_video_bits(*values):
    patterns = [
        (r'\b2160p\b|\b4k\b|\buhd\b', '2160P'),
        (r'\b1080p\b|\bfhd\b', '1080P'),
        (r'\b720p\b', '720P'),
        (r'\b480p\b|\bsd\b', '480P'),
        (r'\b360p\b', '360P'),
        (r'\b320p\b', '320P'),
        (r'\b240p\b', '240P'),
        (r'\bremux\b', 'REMUX'),
        (r'\bblu[ -]?ray\b', 'BLURAY'),
        (r'\bweb[ -]?dl\b', 'WEB-DL'),
        (r'\bweb[ -]?rip\b', 'WEBRIP'),
        (r'\bhdr10\+\b', 'HDR10+'),
        (r'\bhdr10\b', 'HDR10'),
        (r'\bhigh\s+dynamic\s+range\s*\(hdr\)\b|\bhdr\b', 'HDR'),
        (r'\bdolby\s*vision\b|\bdovi\b|\bdv\b', 'DV'),
        (r'\bhevc\b|\bx265\b|\bh265\b', 'HEVC'),
        (r'\bx264\b|\bh264\b', 'H264'),
        (r'\bav1\b', 'AV1'),
        (r'\b10bit\b|\b10-bit\b', '10BIT'),
        (r'\bhybrid\b', 'HYBRID'),
        (r'\bsdr\b', 'SDR'),
        (r'\b3d\b', '3D'),
        (r'\bnf\b|\bnetflix\b', 'NF'),
        (r'\bamzn\b|\bamazon\b', 'AMZN'),
        (r'\bdsnp\b|\bdisney\+?\b', 'DSNP'),
        (r'\bhulu\b', 'HULU'),
        (r'\batvp\b|\bapple\s?tv\b', 'ATVP'),
        (r'\bdvd\s*source\b|\bdvd\b', 'DVD'),
        (r'\bweb\s*source\b', 'WEB'),
        (r'\bpack\b', 'PACK'),
    ]
    return _extract_group(values, patterns)
_FORMATTER_LINE_RE = re.compile(
    r'^(FILE|TITLE|VIDEO|AUDIO|SIZE|LANG|SUBS|SOURCE)\s+(.+)$', re.I)
_FORMATTER_SOURCE_PART_RE = re.compile(
    r'^(SOURCE|ADDON|SERVICE|INDEXER|TYPE|URL)\s+(.+)$', re.I)
def _parse_formatter_fields(row):
    """Read labelled AIOStreams formatter output without re-analysing it.

    AIOStreams has already parsed filename, quality, codecs, service, stream
    type and indexer.  Dex Hub's preset emits those values on labelled lines;
    this reader only splits the final text that the Stremio endpoint returns.
    It also accepts the v4.2.1 preset so existing configurations keep working.
    """
    out = {}
    description = str((row or {}).get('description') or '')
    if not description:
        return out
    for raw_line in description.splitlines()[:16]:
        line = MULTI_WS_RE.sub(' ', str(raw_line or '')).strip()
        match = _FORMATTER_LINE_RE.match(line)
        if not match:
            continue
        key = match.group(1).lower()
        value = match.group(2).strip()
        if not value:
            continue
        if key != 'source':
            out[key] = value
            continue
        # SOURCE Addon | SERVICE RD | INDEXER NZBGeek | TYPE usenet
        for idx, raw_part in enumerate(re.split(r'\s*[|\u2022]\s*', value)):
            part = str(raw_part or '').strip()
            if not part:
                continue
            labelled = _FORMATTER_SOURCE_PART_RE.match(part)
            if labelled:
                out[labelled.group(1).lower()] = labelled.group(2).strip()
            elif idx == 0:
                out['source'] = part
    return out
def _formatter_fact_list(value, prefix=''):
    text = str(value or '').strip()
    if prefix and text.upper().startswith(prefix.upper() + ' '):
        text = text[len(prefix) + 1:].strip()
    out = []
    for part in re.split(r'\s*(?:\||\u2022|\u00b7)\s*', text):
        clean = MULTI_WS_RE.sub(' ', str(part or '')).strip(' -_.')
        if clean and clean != '--':
            upper = clean.upper()
            if upper not in out:
                out.append(upper)
    return out


def _batch_replace(text, replacements):
    for old, new in replacements:
        text = text.replace(old, new)
    return text
def _regional_flag_to_code(match):
    chars = match.group(0)
    try:
        return '[%s%s]' % (chr(ord(chars[0]) - 127397), chr(ord(chars[1]) - 127397))
    except Exception:
        return ' '
_NON_ASCII_RUN = re.compile(r'[^\x00-\x7f]+')
_CONTROL_CHARS = re.compile(r'[\x00-\x08\x0b-\x1f]+')


def _drop_combining(match):
    return ''.join(ch for ch in match.group(0) if not unicodedata.combining(ch))


def _clean_stream_text(value):
    """v5.10.547: one row asks for the same text ~32 times (facts, badges,
    source type); 434 AIOStreams rows took 4.7 s to build on a CoreELEC box,
    mostly here. The answer depends on the text alone, so it is kept."""
    return _clean_stream_text_cached(str(value or ''))


@functools.lru_cache(maxsize=4096)
def _clean_stream_text_cached(value):
    text = html.unescape(value)
    text = _batch_replace(text, HEX_ENTITIES)
    text = COLOR_TAG_RE.sub(' ', text)
    text = REGIONAL_FLAG_RE.sub(_regional_flag_to_code, text)
    text = STREAM_ICON_RE.sub(' ', text)
    text = text.replace('\u200f', ' ').replace('\u200e', ' ').replace('\xa0', ' ')
    text = unicodedata.normalize('NFKD', text)
    # only non-ASCII characters can be combining marks; only ASCII ones can
    # be the control characters dropped here (\n and \t stay)
    text = _NON_ASCII_RUN.sub(_drop_combining, text)
    text = _CONTROL_CHARS.sub('', text)
    text = _batch_replace(text, SPECIAL_BLANKS)
    text = text.replace('•', ' | ').replace('·', ' | ').replace('—', '-').replace('–', '-')
    text = BRACKET_RE.sub(' ', text)
    text = MULTI_WS_RE.sub(' ', text).strip(' -|_')
    return text.strip()
def _normalize_ascii(text):
    return _normalize_ascii_cached(str(text or ''))


@functools.lru_cache(maxsize=4096)
def _normalize_ascii_cached(text):
    text = _clean_stream_text_cached(text)
    text = re.sub(r'[^\x00-\x7F]', '', text)
    text = MULTI_WS_RE.sub(' ', text).strip(' -|_')
    return text


# v5.10.676: Arabic sound and Arabic subtitles are two facts, each its own
# badge on a source (the user, 24 Dec 2026). From the release's name
# (Arabic.Dubbed, AR.Sub, مدبلج, مترجم), the source's language list (the
# languages AIOStreams or EasyNews name: the sound) and its subtitle files.
AR_AUDIO = 'AR-AUDIO'
AR_SUBS = 'AR-SUBS'
_AR_SEP = re.compile(r'[._\-\[\]()+/,|]+')
_AR_SUBS_RE = re.compile(
    r'\b(?:ar|ara|arab|arabic)\s?(?:sub|subs|subbed|subtitles?|srt|softsub|hardsub|hc)\b'
    r'|\b(?:sub|subs|subbed|subtitles?|softsub|hardsub)\s?(?:ar|ara|arabic)\b'
    r'|\barsubs?\b|مترجم|ترجمة|ترجمه', re.I)
_AR_AUDIO_RE = re.compile(
    r'\b(?:ar|ara|arab|arabic)\s?(?:dub|dubbed|dubs|audio|dual)\b'
    r'|\b(?:dub|dubbed)\s?(?:ar|ara|arabic)\b|مدبلج|دبلجة|دبلجه|صوت\s?عربي', re.I)
_AR_PLAIN_RE = re.compile(r'\b(?:arabic|ara)\b|\bعربي\b|العربية', re.I)
_AR_LANGS = frozenset(('ar', 'ara', 'arabic', 'arab', 'عربي', 'العربية', 'عربية'))
# the flags AIOStreams writes for a language (as _clean_stream_text turns them: [SA])
_AR_FLAGS = frozenset(('SA', 'EG', 'AE', 'IQ', 'SY', 'LB', 'JO', 'KW', 'QA', 'BH', 'OM', 'YE', 'MA', 'DZ', 'TN', 'LY', 'SD', 'PS'))


def _ar_lang(value):
    text = str(value or '').strip()
    if not text:
        return False
    if len(text) == 2 and all(0x1F1E6 <= ord(ch) <= 0x1F1FF for ch in text):
        return ''.join(chr(ord(ch) - 127397) for ch in text) in _AR_FLAGS
    low = text.lower().strip(' []')
    return low in _AR_LANGS or low.upper() in _AR_FLAGS and text.startswith('[') or low.startswith('arabic')


# a formatter's flags after its sound and subtitle signs: "🔊 🇬🇧 🇸🇦 • 💬 🇸🇦"
_FLAG_RUN = r'((?:[\U0001F1E6-\U0001F1FF]{2}[\s\u2022|/,+]*)+)'
_SOUND_FLAGS = re.compile(r'(?:\U0001F50A|\U0001F509|\U0001F508|\U0001F3A7|\U0001F5E3)\ufe0f?\s*' + _FLAG_RUN)
_SUBS_FLAGS = re.compile(r'(?:\U0001F4AC|\U0001F4DD|\U0001F5E8|\U0001F524|CC)\ufe0f?\s*' + _FLAG_RUN)
_ONE_FLAG = re.compile(r'[\U0001F1E6-\U0001F1FF]{2}')


def _flags_arabic(pattern, text):
    for run in pattern.findall(text):
        if any(_ar_lang(flag) for flag in _ONE_FLAG.findall(run)):
            return True
    return False


def arabic_tracks(texts=(), languages=(), subtitle_langs=(), formatter_lang='', formatter_subs=''):
    """[AR_AUDIO, AR_SUBS] as far as this source has them (either, both or none)."""
    audio = subs = False
    for value in texts or ():
        raw = str(value or '')
        if _flags_arabic(_SOUND_FLAGS, raw):
            audio = True
        if _flags_arabic(_SUBS_FLAGS, raw):
            subs = True
        text = _AR_SEP.sub(' ', raw)
        if not text.strip():
            continue
        if _AR_SUBS_RE.search(text):
            subs = True
        if _AR_AUDIO_RE.search(text):
            audio = True
        elif _AR_PLAIN_RE.search(_AR_SUBS_RE.sub(' ', text)):
            audio = True                     # "Arabic" by itself: the sound
    for value in languages or ():
        if _ar_lang(value):
            audio = True
    for part in re.split(r'\s*(?:/|\||,|\u2022|\u00b7|\s)\s*', str(formatter_lang or '')):
        if _ar_lang(part):
            audio = True
    for part in re.split(r'\s*(?:/|\||,|\u2022|\u00b7|\s)\s*', str(formatter_subs or '')):
        if _ar_lang(part):
            subs = True
    for value in subtitle_langs or ():
        if _ar_lang(value):
            subs = True
    return [tag for tag, on in ((AR_AUDIO, audio), (AR_SUBS, subs)) if on]
