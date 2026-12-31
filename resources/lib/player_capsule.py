# -*- coding: utf-8 -*-
"""The rating card when a film starts (v5.10.421; v5.10.423 the card alone).

As a streaming service shows it: the age rating large (R), what earned it
(IMDb's Parents Guide: the categories rated severe or moderate), and a quiet
line with the video, the audio and the first of the ratings chosen for the
title page (4K HDR10 · DTS 5.1 · IMDb 6.5). It comes once the picture runs,
for a new playback or another source, stays a few seconds and leaves; with
the player's menu too when asked. It takes the Parents Guide corner's place.
When TinyPPI's own logos sit on the same side it goes to the other.

v5.10.423: the pill (badges or words) and Dex Hub's design of TinyPPI's
windows are gone; TinyPPI is its own. The skin (skin.dexhub 3.28.138,
tools/release/skin_capsule.py) draws the card from Home properties
dhs.cap.card.* and shows it while dhs.cap.on is set.

Settings (ui_preferences): player_capsule, player_capsule_when (start, both,
ok), player_capsule_place (top_left, top_center, top_right),
player_capsule_time; parents_guide for the words.
"""
import os
import re
import threading
import time
from urllib.parse import unquote, urlsplit

import xbmc
import xbmcgui

PREFIX = 'dhs.cap.'
TINYPPI = 'script.tinyppi'
_SHOWN = {'key': '', 'token': 0}
_LOCK = threading.Lock()

# ------------------------------------------------------------------ what plays
_HDR = {'dolbyvision': 'DV', 'hdr10plus': 'HDR10+', 'hdr10': 'HDR10', 'hlg': 'HLG'}
# Kodi's audio codec (its first letters) -> its name
_AUDIO = (('truehd_atmos', 'TrueHD'), ('eac3_ddp_atmos', 'DD+'), ('truehd', 'TrueHD'), ('eac3', 'DD+'),
          ('ac3', 'DD'), ('dtshd_ma_x_imax', 'DTS:X IMAX'), ('dtshd_ma_x', 'DTS:X'), ('dtshd_ma', 'DTS-HD MA'),
          ('dtshd_hra', 'DTS-HD HRA'), ('dts_express', 'DTS Express'), ('dts_es', 'DTS-ES'),
          ('dts_96', 'DTS 96/24'), ('dca', 'DTS'), ('dts', 'DTS'), ('aac', 'AAC'), ('flac', 'FLAC'),
          ('alac', 'ALAC'), ('opus', 'Opus'), ('vorbis', 'Vorbis'), ('pcm', 'PCM'), ('lpcm', 'PCM'),
          ('mp3', 'MP3'), ('mp2', 'MP2'), ('mp1', 'MP1'))
# what Kodi names only by its core, told apart by the stream's own words
_AUDIO_WORDS = (('DTS', r'dts[ ._-]?es\b', 'DTS-ES'), ('DTS', r'dts[ ._-]?96[ /._-]?24', 'DTS 96/24'),
                ('DTS', r'dts[ ._-]?express', 'DTS Express'), ('AAC', r'he[ ._-]?aac[ ._-]?v2', 'HE-AAC v2'),
                ('AAC', r'he[ ._-]?aac', 'HE-AAC'))
_CHANNELS = {'1': '1.0', '2': '2.0', '3': '2.1', '4': '4.0', '5': '5.0', '6': '5.1', '7': '6.1', '8': '7.1',
             '10': '7.1.2', '12': '7.1.4'}
_SERVICE_NAMES = {'imdb': 'IMDb', 'tmdb': 'TMDb', 'rt': 'RT', 'metacritic': 'Metacritic', 'trakt': 'Trakt',
                  'letterboxd': 'Letterboxd', 'mdblist': 'MDBList', 'mal': 'MAL'}


def _context():
    """Use the profile-scoped playback session, not the old browsing property."""
    try:
        from .session_store import load_session
        data = load_session()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _text_of(ctx):
    """The stream's own words: its name, title, description and file name."""
    try:
        name = unquote(urlsplit(xbmc.getInfoLabel('Player.FileNameAndPath') or '').path).rsplit('/', 1)[-1]
    except Exception:
        name = ''
    # v5.10.657: the release's own name too (a debrid address names nothing: Dune Part Two's
    # DV remux showed as 4K only, 11 Dec 2026)
    try:
        from .release_hint import hint
        release = hint(ctx)
    except Exception:
        release = ''
    return ' '.join(str(x or '') for x in (ctx.get('stream_name'), ctx.get('stream_title'),
                                           ctx.get('stream_description'), name, release))


def _video(text):
    """'4K HDR10' (SDR is not said)."""
    res = (xbmc.getInfoLabel('VideoPlayer.VideoResolution') or '').lower()
    size = {'4k': '4K', '2160': '4K', '8k': '8K', '4320': '8K'}.get(res, (res.upper() + 'P') if res.isdigit() else res.upper())
    hdr = (xbmc.getInfoLabel('VideoPlayer.HdrType') or '').lower()
    if not hdr and re.search(r'(?:^|[ ._-])(?:dv|dovi|dolby[ ._-]?vision)(?:[ ._-]|$)', text, re.I):
        hdr = 'dolbyvision'
    return ' '.join(x for x in (size, _HDR.get(hdr, '')) if x)


def _audio(text):
    """'DTS 5.1', 'TrueHD Atmos 7.1.4'."""
    codec = (xbmc.getInfoLabel('VideoPlayer.AudioCodec') or '').lower()
    family = next((name for key, name in _AUDIO if codec.startswith(key)), codec.upper()[:10])
    for core, words, name in _AUDIO_WORDS:
        if family == core and re.search(words, text, re.I):
            family = name
            break
    atmos = 'atmos' in codec or (family in ('TrueHD', 'DD+') and bool(re.search(r'atmos', text, re.I)))
    channels = _CHANNELS.get(xbmc.getInfoLabel('VideoPlayer.AudioChannels') or '', '')
    heights = re.search(r'(?<!\d)([57])[ ._]1[ ._]([24])(?!\d)', text) if (atmos or 'DTS:X' in family) else None
    if heights:
        channels = '%s.1.%s' % heights.groups()
    return ' '.join(x for x in (family, 'Atmos' if atmos else '', channels) if x)


def _cert(ctx):
    info = ctx.get('kodi_info') if isinstance(ctx.get('kodi_info'), dict) else {}
    cert = str(info.get('mpaa') or ctx.get('certification') or ctx.get('mpaa') or xbmc.getInfoLabel('VideoPlayer.mpaa')
               or _SHOWN.get('cert') or '').strip()
    return re.sub(r'^(?:Rated\s+|US:\s*)', '', cert, flags=re.I)[:32]


def _first_rating(ctx):
    """'IMDb 6.5': the first of the ratings chosen for the title page."""
    try:
        from .homeui import ratings
        ids = ctx.get('external_ids') or {}
        kind = str(ctx.get('media_type') or '').lower()
        series = kind in ('series', 'tv', 'episode') or (kind not in ('movie', 'movies') and bool(ctx.get('season')))
        imdb = str(ctx.get('imdb_id') or ids.get('imdb_id') or ids.get('imdb') or '')
        tmdb = str(ctx.get('show_tmdb_id') or ctx.get('tmdb_id') or ids.get('tmdb_id') or ids.get('tmdb') or '')
        values = ratings.collect(imdb_id=imdb, tmdb_id=tmdb, media_type='series' if series else 'movie',
                                 network=True)
        shown = ratings.props(values, prefix='x.', limit=1)
        for key in ratings.ORDER:
            value = shown.get('x.' + key) or ''
            if value:
                return '%s %s' % (_SERVICE_NAMES.get(key.split('_')[0], key.upper()), value)
    except Exception as exc:
        xbmc.log('[DexHub] rating card ratings: %s' % exc, xbmc.LOGDEBUG)
    return ''


def _tmdb_cert(ctx):
    """v5.10.657: the age rating from TMDb when the play has none (PG-13, TV-MA): the title's
    details, cached already by its page as a rule."""
    from . import tmdb_direct
    ids = ctx.get('external_ids') if isinstance(ctx.get('external_ids'), dict) else {}
    kind = str(ctx.get('media_type') or '').lower()
    series = kind in ('series', 'tv', 'episode', 'show') or bool(ctx.get('season'))
    tmdb = str(ctx.get('show_tmdb_id') if series and ctx.get('show_tmdb_id') else
               ctx.get('tmdb_id') or ids.get('tmdb_id') or ids.get('tmdb') or '')
    imdb = _imdb(ctx)
    if not (tmdb or imdb):
        return ''
    media = 'tv' if series else 'movie'
    meta = tmdb_direct.meta_for_cached_only(tmdb_id=tmdb, imdb_id=imdb, media_type=media) or \
        tmdb_direct.meta_for(tmdb_id=tmdb, imdb_id=imdb, media_type=media, timeout=5, max_attempts=1) or {}
    return str(meta.get('certification') or '').strip()


def _imdb(ctx):
    ids = ctx.get('external_ids') if isinstance(ctx.get('external_ids'), dict) else {}
    for raw in (ctx.get('show_imdb_id'), ctx.get('imdb_id'), ids.get('imdb_id'), ids.get('imdb'), ctx.get('canonical_id')):
        raw = str(raw or '')
        if raw.startswith('tt'):
            return raw.split(':')[0]
    return ''


def _guide(ctx):
    imdb = _imdb(ctx)
    if not imdb:
        return []
    try:
        from . import parents_guide
        return parents_guide.guide(imdb, timeout=5) or []
    except Exception as exc:
        xbmc.log('[DexHub] rating card parents guide: %s' % exc, xbmc.LOGINFO)
        return []


def _words(rows):
    """What earned the rating: the categories rated severe, then moderate."""
    try:
        from . import parents_guide as PG
        en = 1 if PG._english() else 0
    except Exception:
        return ''
    rank = {'SEVERE': 0, 'MODERATE': 1}
    picked = sorted((rank[sid], i, cid) for i, (cid, sid) in enumerate(rows or []) if sid in rank and cid in PG.SHORT)
    return ' · '.join(PG.SHORT[cid][en] for _r, _i, cid in picked)


# v5.10.552: Apple's card: each reason on its own line with a letter in a square
_LETTERS = {'PROFANITY': ('L', 'اللغة', 'Language'), 'VIOLENCE': ('V', 'العنف', 'Violence'),
            'NUDITY': ('N', 'العري', 'Nudity'), 'ALCOHOL': ('D', 'المخدرات', 'Drugs'),
            'FRIGHTENING': ('I', 'مشاهد مخيفة', 'Intense')}


def _reasons(rows):
    """[(letter, word)] for the categories rated severe, then moderate (four at most)."""
    try:
        from . import parents_guide as PG
        en = 2 if PG._english() else 1
    except Exception:
        return []
    rank = {'SEVERE': 0, 'MODERATE': 1}
    picked = sorted((rank[sid], i, cid) for i, (cid, sid) in enumerate(rows or []) if sid in rank and cid in _LETTERS)
    return [(_LETTERS[cid][0], _LETTERS[cid][en]) for _r, _i, cid in picked][:4]


def _stacked(cert):
    """'TV-MA' as Apple draws it: TV over MA."""
    if re.match(r'^TV-[A-Z0-9]+$', cert or '', re.I):
        return cert[:2] + '[CR]' + cert[3:]
    return cert


def card(ctx, text, rating='', guide=None, place='top_left'):
    """The Home properties the skin draws the card from ({} for nothing to say)."""
    info = '  ·  '.join(x for x in (_video(text), _audio(text), rating) if x)
    props = {'place': place, 'card.cert': _cert(ctx), 'card.words': _words(guide), 'card.info': info}
    props['card.stack'] = _stacked(props['card.cert'])
    props['card.tall'] = '1' if '[CR]' in props['card.stack'] else ''
    reasons = _reasons(guide)
    for n in range(1, 5):
        letter, word = reasons[n - 1] if n <= len(reasons) else ('', '')
        props['card.l%d' % n] = letter
        props['card.w%d' % n] = word
    props['card.n'] = str(len(reasons))
    if not any(props[k] for k in ('card.cert', 'card.words', 'card.info')):
        return {}
    # the bar beside it is as tall as the lines (tools/release/skin_capsule.py CARD_LINES)
    # v5.10.657: the card no longer says the picture and the sound (the player's badges do)
    props['card.h'] = str(72 * bool(props['card.cert']) + 40 * bool(props['card.words']))
    return props


# ------------------------------------------------------------------ the start capsule
# v5.10.657: at the start Dex Hub's capsule (its mark drawn in a glass circle, which opens on
# the picture and the sound, then on the age rating and what earned it, and closes); the card
# above stays for OK. The skin (tools/start_capsule.py) draws it from dhs.cap.s.* and the
# phase in dhs.cap.phase (ident, q, r, end); widths and the second column's place come in steps.
_HDR_NAME = {'dolbyvision': 'Dolby Vision', 'hdr10plus': 'HDR10+', 'hdr10': 'HDR10', 'hlg': 'HLG'}
_CODEC = {'hevc': 'HEVC', 'h265': 'HEVC', 'h264': 'H.264', 'avc1': 'H.264', 'av1': 'AV1', 'vp9': 'VP9',
          'mpeg2video': 'MPEG-2', 'vc1': 'VC-1', 'wvc1': 'VC-1'}
STEP, MIN_W, MAX_W = 40, 320, 1040


def _text_width(text, size=28):
    """About how wide the skin's InterArabic draws text (pixels at 1080p)."""
    width = 0.0
    for ch in str(text or ''):
        if ch == ' ':
            width += 7
        elif ch in '·.,:;-+/|()':
            width += 9
        elif ch.isdigit() or 'A' <= ch <= 'Z':
            width += 19.5
        elif ch.isascii():
            width += 15.8
        else:
            width += 16.6
    return width * size / 28.0


def _step(value, low=MIN_W, high=MAX_W, step=STEP):
    return int(min(high, max(low, -(-int(value) // step) * step)))


def _quality(text):
    """(video, its detail, sound, its detail): ('4K Dolby Vision', 'HEVC 10bit · 24 fps',
    'Dolby Atmos', 'TrueHD 7.1')."""
    res = (xbmc.getInfoLabel('VideoPlayer.VideoResolution') or '').lower()
    size = {'4k': '4K', '2160': '4K', '8k': '8K', '4320': '8K', '1080': 'Full HD', '720': 'HD'}.get(res, 'SD' if res else '')
    hdr = (xbmc.getInfoLabel('VideoPlayer.HdrType') or '').lower()
    if not hdr and re.search(r'(?:^|[ ._-])(?:dv|dovi|dolby[ ._-]?vision)(?:[ ._-]|$)', text, re.I):
        hdr = 'dolbyvision'
    video = ' '.join(x for x in (size, _HDR_NAME.get(hdr, '')) if x)
    codec = (xbmc.getInfoLabel('VideoPlayer.VideoCodec') or '').lower()
    pix = (xbmc.getInfoLabel('Player.Process(pixformat)') or '').lower()
    depth = '10bit' if re.search(r'p010|10le|10be|p10', pix) else ('12bit' if '12' in pix else '')
    fps = xbmc.getInfoLabel('Player.Process(videofps)') or ''
    try:
        fps = '%d fps' % round(float(fps)) if float(fps) > 0 else ''
    except ValueError:
        fps = ''
    detail = ' · '.join(x for x in (' '.join(x for x in (_CODEC.get(codec, codec.upper()[:8]), depth) if x), fps) if x)
    audio = _audio(text)
    if not audio:
        return video, detail, '', ''
    channels = audio.split()[-1] if re.match(r'^\d\.\d', audio.split()[-1]) else ''
    family = audio.replace(' Atmos', '').replace(' ' + channels, '').strip() if channels else audio.replace(' Atmos', '')
    if 'Atmos' in audio:
        sound = 'Dolby Atmos'
    elif family.startswith('DTS:X'):
        sound = family
    elif channels in ('1.0',):
        sound = 'Mono'
    elif channels in ('2.0', '2.1'):
        sound = 'Stereo'
    elif channels:
        sound = 'Surround %s' % channels
    else:
        sound = family
    return video, detail, sound, ' '.join(x for x in (family, channels) if x)


def capsule(ctx, text, cert='', words='', rating=''):
    """The start capsule's Home properties (cap.s.*)."""
    q1, q2, a1, a2 = _quality(text)
    first = max(_text_width(q1, 28), _text_width(q2, 22))
    second = max(_text_width(a1, 28), _text_width(a2, 22))
    left = 72 + 10                                   # the circle, then a gap
    props = {'s.q1': q1, 's.q2': q2, 's.a1': a1, 's.a2': a2}
    if a1:
        audio_x = _step(left + first + 22, 160, 640, 20)                  # the line between, then the sound
        props['s.ax'] = str(audio_x)
        props['s.wq'] = str(_step(audio_x + 22 + second + 34))
    else:
        props['s.ax'] = ''
        props['s.wq'] = str(_step(left + first + 34))
    # the first two reasons on the line, the rest under it by the rating (a long line made the
    # capsule very wide, 11 Dec 2026)
    reasons = [w.strip() for w in str(words or '').split('·') if w.strip()]
    r2 = ' · '.join(reasons[:2])
    r3 = ' · '.join(reasons[2:] + ([rating] if rating else []))
    props.update({'s.r1': cert, 's.r2': r2, 's.r3': r3})
    if cert or r2:
        badge = _step(_text_width(cert, 28) + 30, 60, 220, 10) if cert else 0
        props['s.bw'] = str(badge)
        text_x = left + (badge + 18 if badge else 0)
        props['s.wr'] = str(_step(text_x + max(_text_width(r2, 28), _text_width(r3, 22)) + 34))
        # one width for both when they are close: the capsule stays, only its words change;
        # farther apart each keeps its own (the quality alone was far too wide)
        wq, wr = int(props['s.wq']), int(props['s.wr'])
        if wr <= wq + 80:
            props['s.wq'] = props['s.wr'] = str(max(wq, wr))
    else:
        props['s.bw'] = props['s.wr'] = ''
    return props


def _tinyppi():
    try:
        return bool(xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % TINYPPI))
    except Exception:
        return False


def _place(place, when):
    """Away from TinyPPI's own logos when they sit on that side (its settings:
    on at the start or in the player's menu, and how far across, 0 % at the
    left)."""
    try:
        # v5.10.675: Codec Logos (service.codec.logos) draws its logos the same way
        sides = set()
        try:
            from . import codec_logos
            sides |= codec_logos.sides(when)
        except Exception as exc:
            xbmc.log('[DexHub] rating card place (codec logos): %s' % exc, xbmc.LOGDEBUG)
        from . import format_panel             # v5.10.676
        sides |= format_panel.sides(when)
        if not _tinyppi() and not sides:
            return place
        import xbmcaddon
        addon = xbmcaddon.Addon(TINYPPI) if _tinyppi() else None
        for mode, on in ((('start', 'splash_enabled'), ('osd', 'splash_show_on_osd')) if addon else ()):
            if mode == 'osd' and when not in ('both', 'ok'):
                continue
            if mode == 'start' and when == 'ok':
                continue
            if str(addon.getSetting(on)).lower() != 'true':
                continue
            try:
                across = float(addon.getSetting('splash_%s_offset_x' % mode) or 0)
            except ValueError:
                across = 0.0
            sides.add('left' if across < 34 else ('right' if across > 66 else 'center'))
        side = {'top_left': 'left', 'top_right': 'right', 'top_center': 'center'}.get(place, 'left')
        if side in sides:
            for other in ('top_right', 'top_left', 'top_center'):
                if other.split('_')[1] not in sides:
                    return other
    except Exception as exc:
        xbmc.log('[DexHub] rating card place: %s' % exc, xbmc.LOGDEBUG)
    return place


# ------------------------------------------------------------------ showing
def _key():
    """One showing per playback and source (a new file is another key)."""
    try:
        return xbmc.Player().getPlayingFile() or ''
    except Exception:
        return ''


def clear(win=None):
    win = win or xbmcgui.Window(10000)
    for name in _SHOWN.pop('names', ()):
        win.clearProperty(PREFIX + name)
    for name in ('on', 'osd', 'ready', 'phase'):
        win.clearProperty(PREFIX + name)


def busy():
    return bool(xbmcgui.Window(10000).getProperty(PREFIX + 'on'))


def starting():
    """A showing is waiting for the picture."""
    return _SHOWN.get('running', 0) == _SHOWN['token'] and _SHOWN['token'] > 0


def _why_not():
    """Why the card stays away for this video ('' when it comes)."""
    from .ui_preferences import value
    if value('player_capsule') == 'false':
        return 'turned off in the player options'
    path = re.sub(r'/+', '/', unquote(urlsplit(_key()).path)).lower()
    if 'plugin.video.themoviedb.helper' in path and '/resources/dummy.' in path:
        return 'TMDb Helper handoff dummy, not the selected video'
    from .trailer_mark import playing_is_trailer
    if playing_is_trailer():
        return 'a trailer'
    # v5.10.560: a live channel has no age rating; the card read the last
    # film's play context (a beIN channel showed '4K · DD+ Atmos 5.1')
    if '/live/' in path or path.startswith('pvr:') or xbmc.getCondVisibility(
            'Player.IsLive | VideoPlayer.HasEpg | String.StartsWith(Player.FilenameAndPath,pvr://)'):
        return 'a live channel'
    return ''


def _wanted():
    return not _why_not()


def takes_guide():
    """The card shows IMDb's Parents Guide; its own corner stays away."""
    try:
        return _wanted()
    except Exception:
        return False


def _note(key, text):
    """Said once per video, in the normal log."""
    if _SHOWN.get('noted') != (key, text):
        _SHOWN['noted'] = (key, text)
        xbmc.log('[DexHub] rating card: %s' % text, xbmc.LOGINFO)


def start(foreign=False):
    """Player.OnAVStarted / OnAVChange: once for this file; the same file
    again (another audio track) only brings what it says up to date.
    foreign: a video Dex Hub did not start (its play context is another's)."""
    try:
        key = _key()
        if foreign and xbmc.getSkinDir() not in ('skin.dexhub', 'skin.dexhub.tvos'):
            return
        why = _why_not()
        if why:
            _note(key, 'not shown (%s)' % why)
            return
        with _LOCK:
            if not key:
                return
            if key == _SHOWN['key']:
                token = _SHOWN['token']
                target = _refresh
            else:
                _SHOWN.update(key=key, token=_SHOWN['token'] + 1, rating='', guide=None, foreign=foreign, cert='')
                token = _SHOWN['token']
                target = _run
    except Exception as exc:
        xbmc.log('[DexHub] rating card: %s' % exc, xbmc.LOGWARNING)
        return
    threading.Thread(target=target, args=(token,), name='DexHubRatingCard', daemon=True).start()


def _run(token):
    _SHOWN['running'] = token
    try:
        _show(token)
    finally:
        if _SHOWN.get('running') == token:
            _SHOWN['running'] = 0


def _publish(token, ctx):
    from .ui_preferences import value
    win = xbmcgui.Window(10000)
    text = _text_of(ctx)
    props = card(ctx, text, rating=_SHOWN.get('rating') or '', guide=_SHOWN.get('guide') or [],
                 place=_place(value('player_capsule_place') or 'top_left', value('player_capsule_when')))
    if token != _SHOWN['token'] or not props:
        return False
    try:
        props.update(capsule(ctx, text, props.get('card.cert') or '', props.get('card.words') or '',
                             _SHOWN.get('rating') or ''))
    except Exception as exc:
        xbmc.log('[DexHub] start capsule: %s' % exc, xbmc.LOGWARNING)
    for name, val in props.items():
        if win.getProperty(PREFIX + name) != val:
            if val:
                win.setProperty(PREFIX + name, val)
            else:
                win.clearProperty(PREFIX + name)
    _SHOWN['names'] = set(_SHOWN.get('names') or ()) | set(props)
    if value('player_capsule_when') in ('both', 'ok'):
        win.setProperty(PREFIX + 'osd', '1')
    else:
        win.clearProperty(PREFIX + 'osd')
    win.setProperty(PREFIX + 'ready', '1')
    if xbmc.getSkinDir() not in ('skin.dexhub', 'skin.dexhub.tvos'):
        from . import rating_notification
        rating_notification.ensure(token, lambda: token == _SHOWN['token'])
    return True


def _ctx():
    return {} if _SHOWN.get('foreign') else _context()


def _refresh(token):
    try:
        if xbmcgui.Window(10000).getProperty(PREFIX + 'ready'):
            _publish(token, _ctx())
    except Exception as exc:
        xbmc.log('[DexHub] rating card: %s' % exc, xbmc.LOGDEBUG)


def _fetch(token, ctx, want_guide):
    """Enrichment stays off the playback callback and never delays the card."""
    def fetch(field, lookup):
        try:
            found = lookup(ctx)
            with _LOCK:
                if token != _SHOWN['token']:
                    return
                _SHOWN[field] = found
            _refresh(token)
        except Exception as exc:
            xbmc.log('[DexHub] rating card data: %s' % exc, xbmc.LOGDEBUG)
    jobs = ([('guide', _guide)] if want_guide else []) + [('rating', _first_rating)]
    info = ctx.get('kodi_info') if isinstance(ctx.get('kodi_info'), dict) else {}
    if not (info.get('mpaa') or ctx.get('certification') or ctx.get('mpaa')):
        jobs.append(('cert', _tmdb_cert))
    for field, lookup in jobs:
        threading.Thread(target=fetch, args=(field, lookup), name='DexHubRatingCardData', daemon=True).start()


def _screen_ready():
    """Startup logos/seekbar are overlays, not a reason to lose this card.

    TinyPPI can keep its window open for the entire video. The card already
    chooses a different corner. Both fullscreen and VideoOSD draw the start
    card, so opening OK no longer consumes time with the card hidden.
    """
    return (xbmc.getCondVisibility('Window.IsActive(fullscreenvideo)') and
            not xbmc.getCondVisibility('Window.IsVisible(busydialog) | Window.IsVisible(busydialognocancel)') and
            not xbmc.getCondVisibility('Player.Paused'))


def _blank_after_switch():
    """v5.10.671 (issue #21): the seconds Kodi keeps the screen black after it changed the
    refresh rate for this video (Settings > System > Display > Delay after change of refresh
    rate), 0 when it does not change the rate. The film runs under that black: the card's own
    seconds went by there on a TV that needs the delay."""
    try:
        import json

        def get(setting):
            answer = json.loads(xbmc.executeJSONRPC(json.dumps({
                'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue', 'params': {'setting': setting}})))
            return (answer.get('result') or {}).get('value')
        if not int(get('videoplayer.adjustrefreshrate') or 0):
            return 0.0
        return max(0.0, min(20.0, float(get('videoscreen.delayrefreshchange') or 0) / 10.0))
    except Exception:
        return 0.0


def _show(token):
    from .ui_preferences import value
    win = xbmcgui.Window(10000)
    player = xbmc.Player()
    monitor = xbmc.Monitor()
    shown = False
    try:
        began = time.time()
        blank = _blank_after_switch()
        ctx = _ctx()
        if _SHOWN.get('foreign') and monitor.waitForAbort(3):
            return
        if ctx:
            _fetch(token, ctx, str(value('parents_guide') or 'true').lower() != 'false')
        # once the picture runs: with refresh rate matching the screen is
        # black for the first seconds
        first, waited = None, time.time()
        while time.time() - waited < 25 + blank:
            if token != _SHOWN['token'] or not player.isPlayingVideo() or monitor.abortRequested():
                return
            try:
                at = player.getTime()
            except Exception:
                at = 0.0
            first = at if first is None or at < first else first
            if (at - first >= 1.5 and time.time() - began >= blank + 1.0
                    and not xbmc.getCondVisibility('Player.Paused')):
                break
            if monitor.waitForAbort(0.4):
                return
        else:
            _note(_SHOWN['key'], 'not shown (the playing time did not move for %d s)' % (25 + blank))
            return
        # Metadata and the fullscreen window may become ready after AVStarted.
        deadline = time.monotonic() + 30.0
        while token == _SHOWN['token'] and player.isPlayingVideo() and not monitor.abortRequested():
            if (value('player_capsule_when') == 'ok' or _screen_ready()) and _publish(token, _ctx()):
                break
            if time.monotonic() >= deadline or monitor.waitForAbort(0.2):
                _note(_SHOWN['key'], 'not shown (fullscreen or rating details not ready)')
                return
        else:
            return
        _note(_SHOWN['key'], 'shown (%r, %r, %r, %s, %s)' % (
            win.getProperty(PREFIX + 'card.cert'), win.getProperty(PREFIX + 'card.words'),
            win.getProperty(PREFIX + 'card.info'), win.getProperty(PREFIX + 'place'),
            value('player_capsule_when') or 'start'))
        if value('player_capsule_when') == 'ok':
            return
        win.setProperty(PREFIX + 'phase', 'ident')
        win.setProperty(PREFIX + 'on', '1')         # last: the skin shows it whole
        shown = True
        try:
            seconds = float(value('player_capsule_time') or 6)
        except ValueError:
            seconds = 6.0
        _animate(token, win, player, monitor, seconds)
        return
        # A start overlay or OSD must not use up the card's visible seconds.
        remaining = max(1.0, min(seconds, 30.0))
        deadline = time.monotonic() + remaining + 30.0
        while remaining > 0 and time.monotonic() < deadline:
            if token != _SHOWN['token'] or not player.isPlayingVideo() or monitor.abortRequested():
                break
            visible = _screen_ready()
            if visible:
                win.setProperty(PREFIX + 'on', '1')
            else:
                win.clearProperty(PREFIX + 'on')
            before = time.monotonic()
            if monitor.waitForAbort(0.2):
                break
            now = time.monotonic()
            if visible and _screen_ready():
                remaining -= now - before
    except Exception as exc:
        xbmc.log('[DexHub] rating card: %s' % exc, xbmc.LOGWARNING)
    finally:
        if shown and token == _SHOWN['token']:
            win.clearProperty(PREFIX + 'on')        # the skin fades it out; the rest stays for OK


def _animate(token, win, player, monitor, seconds):
    """v5.10.657: the start's phases (v5.10.689: Dex Hub's ident, tools/ident.py): the mark drawn and the name, the picture and
    the sound, the age rating and what earned it (when known), back to the mark, gone. Only the
    time the film is on the screen counts (the player's menu or a pause holds it)."""
    hold_q = max(2.2, min(seconds, 30.0) * 0.4)
    hold_r = max(2.6, min(seconds, 30.0) * 0.45)
    # the rating comes from IMDb's Parents Guide while the mark draws: asked when its turn comes
    steps = [('ident', 2.6), ('q', hold_q + 0.35), ('r', hold_r + 0.35), ('end', 0.6)]
    deadline = time.monotonic() + 90.0
    try:
        for phase, length in steps:
            if phase == 'r' and not (win.getProperty(PREFIX + 's.r1') or win.getProperty(PREFIX + 's.r2')):
                continue
            win.setProperty(PREFIX + 'phase', phase)
            left = length
            while left > 0 and time.monotonic() < deadline:
                if token != _SHOWN['token'] or not player.isPlayingVideo() or monitor.abortRequested():
                    return
                before = time.monotonic()
                if monitor.waitForAbort(0.1):
                    return
                if _screen_ready() and not xbmc.getCondVisibility('Window.IsVisible(videoosd)'):
                    left -= time.monotonic() - before
    except Exception as exc:
        xbmc.log('[DexHub] start capsule: %s' % exc, xbmc.LOGWARNING)
    finally:
        if token == _SHOWN['token']:
            win.clearProperty(PREFIX + 'on')          # the skin fades it out; the rest stays for OK
            win.clearProperty(PREFIX + 'phase')


def stopped():
    """Playback ended: the next one shows it again, the same file too."""
    with _LOCK:
        _SHOWN['key'] = ''
        _SHOWN['token'] += 1
    clear()


# ------------------------------------------------------------------ leftovers
_OLD_MARK = '<!-- dhs.tinyppi (skin_tinyppi.py) -->'
_OLD_TINYPPI = ('script-tinyppi-main.xml', 'script-tinyppi-dialog.xml', 'script-tinyppi-dialog-bar.xml',
                'script-tinyppi-dialog-single.xml')


def leftovers():
    """v5.10.423: TinyPPI is its own again. Skins 3.28.135-3.28.137 put Dex
    Hub's design of its windows in xml/ (and a copy in extras/tinyppi/); a
    skin update that keeps old files would keep them, so the ones that carry
    the old tool's mark are taken out. Nothing else is touched."""
    if xbmc.getSkinDir() not in ('skin.dexhub', 'skin.dexhub.tvos'):
        return
    try:
        import xbmcvfs
        skin = xbmcvfs.translatePath('special://skin/')
    except Exception:
        return
    for folder in ('xml', os.path.join('extras', 'tinyppi')):
        for name in _OLD_TINYPPI:
            path = os.path.join(skin, folder, name)
            try:
                if not os.path.exists(path):
                    continue
                with open(path, encoding='utf-8') as fh:
                    ours = _OLD_MARK in fh.read(512)
                if ours:
                    os.remove(path)
                    xbmc.log('[DexHub] TinyPPI is its own again: %s taken out' % os.path.join(folder, name),
                             xbmc.LOGINFO)
            except Exception as exc:
                xbmc.log('[DexHub] TinyPPI leftovers: %s: %s' % (name, exc), xbmc.LOGWARNING)
