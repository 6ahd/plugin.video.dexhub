# -*- coding: utf-8 -*-
"""A subtitle that arrives packed (Dex Hub 5.10.669): one reader for every place that fetches one.

Some subtitle add-ons answer a subtitle link with a ZIP, and a ZIP may hold a whole season.
The player's own download took the archive's bytes for subtitle text (it was refused: no
subtitle), and the Sync button's reader took the first file when the episode's name was not
written as S01E02 (another episode's lines, which AutoSync then timed to the film).

  * A ZIP is known by its signature, never by the link's ending or the server's type.
  * Only subtitle files count (.srt .ass .ssa .vtt); folders, macOS' own files (__MACOSX,
    ._name) and anything else are skipped.
  * A season pack: the playing episode is found by the names' own tags (S01E02, S01E01E02,
    S01E01-03, 1x02, E02, Ep 2, Episode 2, الحلقة 2), and when the names carry no tag, by the
    one number that changes from name to name (Show - 02.srt, 02.srt, Show.102.srt). When the
    names tell episodes apart and none is the playing one, there is no subtitle, rather than
    another episode's.
  * Several files of the same episode: the asked language first (by the name's own mark: ar,
    ara, arabic, عربي...), a full subtitle before a forced one, then the largest.
  * Bounded: 256 entries, and no file larger than the caller's limit is opened (a file's
    size is read from the archive's index before it is unpacked).
  * gzip is unpacked; RAR and 7z are known and refused (nothing here can open them), so
    their bytes never reach the player as text.

Pure Python, nothing from Kodi: it runs in Dex Hub and in DexSubtitles as it is.
"""
import gzip
import io
import os
import re
import zipfile

SUB_EXTS = ('.srt', '.ass', '.ssa', '.vtt')
MAX_ENTRIES = 256
MAX_BYTES = 8 * 1024 * 1024

_LANG_MARKS = {
    'ar': ('ar', 'ara', 'arabic', 'arab', 'عربي', 'عربى', 'العربية'),
    'en': ('en', 'eng', 'english'),
    'fr': ('fr', 'fre', 'fra', 'french'),
    'es': ('es', 'spa', 'spanish', 'espanol'),
    'de': ('de', 'ger', 'deu', 'german'),
    'it': ('it', 'ita', 'italian'),
    'tr': ('tr', 'tur', 'turkish'),
    'fa': ('fa', 'per', 'fas', 'persian', 'farsi'),
    'ur': ('ur', 'urd', 'urdu'),
    'hi': ('hi', 'hin', 'hindi'),
    'ru': ('ru', 'rus', 'russian'),
    'pt': ('pt', 'por', 'portuguese', 'pob', 'ptbr'),
    'nl': ('nl', 'dut', 'nld', 'dutch'),
    'id': ('id', 'ind', 'indonesian'),
}
_ALIASES = dict((mark, code) for code, marks in _LANG_MARKS.items() for mark in marks)

# S01E02, S1.E2, S01E01E02, S01E01-E03, S01E01-03
_SXE = re.compile(r'(?<![a-z0-9])s(\d{1,2})[ ._-]?e(\d{1,3})((?:[ ._-]?(?:e|-)\d{1,3})*)(?!\d)', re.I)
_MORE = re.compile(r'(e|-)(\d{1,3})', re.I)
_NXN = re.compile(r'(?<![a-z0-9])(\d{1,2})x(\d{1,3})(?!\d)', re.I)                    # 1x02
_EP = re.compile(r'(?<![a-z0-9])(?:episode|ep|e)[ ._-]?(\d{1,3})(?![0-9a-z])', re.I)    # E02, Ep 2, Episode 2
_AR = re.compile(u'(?:ال)?حلق[ةه][ ._-]*(\\d{1,3})')  # الحلقة 2
_DIGITS = re.compile(r'\d+')
_QUALITY = re.compile(r'(?<![a-z0-9])(?:2160|1080|720|576|480|360)[pi]?(?![a-z0-9])|x26[45]|h\.?26[45]|\b(?:19|20)\d\d\b',
                      re.I)


def kind(data):
    """'zip', 'gzip', 'rar', '7z', or '' for anything else (a subtitle's own text)."""
    head = bytes(data[:8]) if data else b''
    if head[:4] in (b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08'):
        return 'zip'
    if head[:2] == b'\x1f\x8b':
        return 'gzip'
    if head[:7] == b'Rar!\x1a\x07\x00' or head[:8] == b'Rar!\x1a\x07\x01\x00':
        return 'rar'
    if head[:6] == b'7z\xbc\xaf\x27\x1c':
        return '7z'
    return ''


def _stem(name):
    return os.path.splitext(str(name).replace('\\', '/').rsplit('/', 1)[-1])[0]


def episodes_of(name):
    """[(season or None, episode)...] the name's own tags tell of; [] when it carries none."""
    base = _stem(name)
    found = []
    for m in _SXE.finditer(base):
        season, first = int(m.group(1)), int(m.group(2))
        found.append((season, first))
        last = first
        for kind_, num in _MORE.findall(m.group(3) or ''):
            num = int(num)
            if kind_ == '-' and last < num <= last + 30:
                found.extend((season, e) for e in range(last + 1, num + 1))      # S01E01-03
            else:
                found.append((season, num))
            last = num
    if found:
        return found
    for m in _NXN.finditer(base):
        found.append((int(m.group(1)), int(m.group(2))))
    if found:
        return found
    for rx in (_EP, _AR):
        for m in rx.finditer(base):
            found.append((None, int(m.group(1))))
        if found:
            return found
    return []


def _fits(tags, want):
    season, episode = want
    return any(e == episode and (s is None or season is None or s == season) for s, e in tags)


def _changing_number(names):
    """{name: number} of the one number that changes from name to name (Show - 02, 02, Show.102),
    or None when the names are not numbered alike. Resolutions, codecs and years are not numbers."""
    rows = {}
    for name in names:
        rows[name] = [int(x) for x in _DIGITS.findall(_QUALITY.sub(' ', _stem(name)))]
    counts = set(len(v) for v in rows.values())
    if len(counts) != 1 or not counts or counts == {0}:
        return None
    width = counts.pop()
    moving = [i for i in range(width) if len(set(v[i] for v in rows.values())) > 1]
    if len(moving) != 1:
        return None
    return dict((name, v[moving[0]]) for name, v in rows.items())


def _language(name):
    """The language the name marks itself with ('' when it does not)."""
    tokens = [t for t in re.split(r'[\s._\-\[\]()+]+', _stem(name).lower()) if t]
    while tokens and tokens[-1] in ('forced', 'sdh', 'hi', 'cc', 'full', 'default'):
        tokens.pop()
    if tokens and tokens[-1] in _ALIASES:               # the mark sits at the end: name.ar.srt
        return _ALIASES[tokens[-1]]
    for tok in reversed(tokens[:-1]):
        if len(tok) > 2 and tok in _ALIASES:            # "it", "de", "en" inside a title are words
            return _ALIASES[tok]
    return ''


def _norm_lang(lang):
    low = str(lang or '').strip().lower().replace('_', '-').split('-')[0]
    return _ALIASES.get(low, low[:2] if len(low) in (2, 3) else '')


def pick(entries, want=None, lang=''):
    """The entry to open, from [(name, size)...] of the subtitle files; None when the names tell
    episodes apart and none is the playing one. want: (season or None, episode) or None."""
    entries = [(n, int(s or 0)) for n, s in entries]
    if not entries:
        return None
    pool = entries
    if want and want[1] is not None and len(entries) > 1:
        want = (want[0], int(want[1]))
        tagged = dict((n, episodes_of(n)) for n, _s in entries)
        if any(tagged.values()):
            pool = [(n, s) for n, s in entries if _fits(tagged[n], want)]
            if not pool:
                return None
        else:
            numbered = _changing_number([n for n, _s in entries])
            if numbered:
                season, episode = want
                pool = [(n, s) for n, s in entries
                        if numbered[n] == episode or (season and numbered[n] == season * 100 + episode)]
                if not pool:
                    return None
    asked = _norm_lang(lang)

    def order(row):
        name, size = row
        low = _stem(name).lower()
        marked = _language(name)
        return (0 if (asked and marked == asked) else (1 if not marked else 2) if asked else 0,
                1 if re.search(r'(?<![a-z])forced(?![a-z])', low) else 0,
                -size)
    return sorted(pool, key=order)[0][0]


def _zip_entries(z):
    out = []
    for info in z.infolist()[:MAX_ENTRIES]:
        name = info.filename
        if name.endswith('/') or '__MACOSX/' in name:
            continue
        base = name.replace('\\', '/').rsplit('/', 1)[-1]
        if not base or base.startswith('._') or os.path.splitext(base)[1].lower() not in SUB_EXTS:
            continue
        out.append(info)
    return out


def names(data):
    """The subtitle files a ZIP holds, [(name, size)...] ([] for anything else)."""
    if kind(data) != 'zip':
        return []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return [(i.filename, i.file_size) for i in _zip_entries(z)]
    except Exception:
        return []


def unpack(data, want=None, lang='', limit=MAX_BYTES):
    """The subtitle's own bytes. A ZIP: the playing episode's file (see pick); gzip: unpacked;
    RAR, 7z, a ZIP without a subtitle that fits, or one larger than limit: b''. Anything else
    comes back as it is."""
    what = kind(data)
    if not what:
        return data
    if what == 'gzip':
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as g:
                out = g.read(limit + 1)
        except Exception:
            return b''
        if len(out) > limit:
            return b''
        return unpack(out, want, lang, limit) if kind(out) == 'zip' else out
    if what != 'zip':
        return b''
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = [i for i in _zip_entries(z) if 0 < i.file_size <= limit]
            chosen = pick([(i.filename, i.file_size) for i in infos], want, lang)
            if not chosen:
                return b''
            info = next(i for i in infos if i.filename == chosen)
            with z.open(info) as f:
                out = f.read(limit + 1)
    except Exception:
        return b''
    return out if len(out) <= limit else b''
