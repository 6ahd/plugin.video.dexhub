# -*- coding: utf-8 -*-
"""5.10.302: what is playing, kept for the Home while the video runs behind.

The source window clears its dexhub.source.* artwork when it closes, and the
player's own item often carries no clear logo, so the Home had nothing to
show for the title playing behind it. These three Home properties belong to
the playback alone: written when it starts, cleared when it stops, and the
logo is looked up on TMDb (cached) when the add-on had none.
"""
import re
import threading

import xbmcgui

LOGO = 'dexhub.np.logo'
TITLE = 'dexhub.np.title'
KEY = 'dexhub.np.key'
EPISODE = 'dexhub.np.episode'     # v5.10.539: Kodi 22's minimal item has no season or episode
PLOT = 'dexhub.np.plot'           # v5.10.662: nor a story (the player's story box reads this then)
# v5.10.669: Kodi's own item carries a source's description as its plot (a title with no story,
# played from a source row: «🎬 … WEB-DL 📺 HDR10 | 10bit … 🇬🇧 / 🇪🇸 … 114 GB … Usenet»). The
# player's story box then shows nothing rather than that, until the story is found.
NOPLOT = 'dexhub.np.noplot'

# what a release is described by, never a story: three of these in a text, or the pictures
# add-ons put before them
_RELEASE_WORD = re.compile(
    r'(?i)(?<![a-z0-9])(web-?dl|web-?rip|blu-?ray|bd-?rip|bd-?remux|remux|hdtv|hd-?rip|hevc|avc|[xh]\.?26[45]|av1|'
    r'hdr10\+?|hdr|dolby\s?vision|10-?bit|atmos|true-?hd|dts(?:-hd|-x)?|dd\+|ddp?\s?[257]\.1|e-?ac-?3|aac|'
    r'2160p|1080p|720p|480p|4k|imax|\d+(?:[.,]\d+)?\s?(?:gb|gib|mb|mib|mbps|kbps)|usenet|torrent|debrid|prowlarr|'
    r'nzb|seed(?:er)?s?|cached|aiostreams|torrentio|comet|mediafusion|[257]\.1)(?![a-z0-9])')
_RELEASE_MARK = re.compile(u'[\U0001F1E6-\U0001F1FF\U0001F3AC\U0001F4F9\U0001F4FA\U0001F39E\u23F1\U0001F3C6'
                           u'\U0001F3A7\U0001F50A\U0001F5E3\U0001F4E6\U0001F4CA\U0001F4C5\U0001F4E1\U0001F3AD'
                           u'\u26A1\U0001F50D\U0001F4DD\U0001F4BE\U0001F464\u2699\U0001F310\U0001F39E]')
_SOURCE_KEYS = ('stream_description', 'stream_desc_raw', 'stream_title', 'stream_name', 'stream_name_raw',
                'upstream_formatter_text', 'filename')


def is_source_text(text, ctx=None):
    """A source's own description (release name, quality, size, indexer), not a title's story."""
    text = ' '.join(str(text or '').split())
    if not text:
        return False
    for key in _SOURCE_KEYS:
        other = ' '.join(str((ctx or {}).get(key) or '').split())
        if other and (text == other or (len(other) >= 24 and (other[:60] in text or text[:60] in other))):
            return True
    words = set(m.group(1).lower() for m in _RELEASE_WORD.finditer(text))
    marks = len(_RELEASE_MARK.findall(text))
    bars = len(re.findall(u'[|\u2022\u00B7]', text))        # a story has sentences, a release has separators
    return (len(words) >= 4 or (len(words) >= 3 and (marks >= 1 or bars >= 2))
            or (len(words) >= 2 and marks >= 2) or marks >= 4)

_LOCK = threading.Lock()


def _home():
    return xbmcgui.Window(10000)


def _key(ctx):
    ctx = ctx or {}
    parts = [str(ctx.get(k) or '').strip() for k in
             ('media_type', 'canonical_id', 'tmdb_id', 'imdb_id', 'season', 'episode')]
    return '|'.join(parts)


def _series(ctx):
    ctx = ctx or {}
    return bool(ctx.get('season') or ctx.get('episode') or
                str(ctx.get('media_type') or '').lower() in ('series', 'tv', 'episode', 'anime'))


def _show(ctx):
    """The series' own name. An id stands in for it on some rows: no name."""
    ctx = ctx or {}
    name = str(ctx.get('show_title') or ctx.get('tvshowtitle') or '').strip()
    if name in (str(ctx.get('canonical_id') or ''), str(ctx.get('imdb_id') or '')):
        return ''
    if name.lower().startswith('tmdb:') or (name.startswith('tt') and name[2:3].isdigit() and ' ' not in name):
        return ''
    return name


def _title(ctx):
    """v5.10.540: a series' name, never its episode's: an episode's ctx can
    come with show_title empty and title the episode (Kodi 22's minimal item
    has no name of its own to fall back on). Looked up when missing."""
    ctx = ctx or {}
    if _series(ctx):
        return _show(ctx)
    return str(ctx.get('title') or '').strip()


def _episode(ctx):
    ctx = ctx or {}
    try:
        return 'S%dE%d' % (int(ctx.get('season')), int(ctx.get('episode')))
    except (TypeError, ValueError):
        return ''


def _logo_from(ctx):
    ctx = ctx or {}
    for key in ('clearlogo', 'logo', 'tvshow.clearlogo'):
        value = str(ctx.get(key) or '').strip()
        if value.startswith(('http', 'special:', '/', 'image:')):
            return value
    return ''


def _plot_from(ctx):
    ctx = ctx or {}
    info = ctx.get('kodi_info') if isinstance(ctx.get('kodi_info'), dict) else {}
    for value in (info.get('plot'), ctx.get('plot'), ctx.get('overview'), ctx.get('description')):
        text = ' '.join(str(value or '').split())
        if text and not is_source_text(text, ctx):       # v5.10.669: a source's description is no story
            return text
    return ''


def _source_as_plot(ctx):
    """v5.10.669: the context carries a source's description where the story goes."""
    ctx = ctx or {}
    info = ctx.get('kodi_info') if isinstance(ctx.get('kodi_info'), dict) else {}
    return any(is_source_text(v, ctx) for v in (info.get('plot'), ctx.get('plot'), ctx.get('overview'),
                                                ctx.get('description')) if v)


def publish(ctx, lookup=True):
    """Remember the playing title; look its logo up when it came without."""
    try:
        home = _home()
        key = _key(ctx)
        logo = _logo_from(ctx)
        if not logo and key and home.getProperty(KEY) == key:
            logo = home.getProperty(LOGO)
        same, kept = home.getProperty(KEY) == key, home.getProperty(TITLE)
        home.setProperty(KEY, key)
        home.setProperty(EPISODE, _episode(ctx))
        home.setProperty(LOGO, logo)
        title = _title(ctx)
        if not title and key and same:
            title = kept
        home.setProperty(TITLE, title)
        plot = _plot_from(ctx)
        if not plot and key and same:
            plot = home.getProperty(PLOT)
        home.setProperty(PLOT, plot)
        if _source_as_plot(ctx):
            home.setProperty(NOPLOT, '1')            # Kodi's item has it too: not shown as the story
        elif not same:
            home.clearProperty(NOPLOT)
        if (not logo or not title or not plot) and lookup:
            _lookup_async(dict(ctx or {}), key)
    except Exception:
        pass


def clear():
    try:
        home = _home()
        for prop in (LOGO, TITLE, KEY, EPISODE, PLOT, NOPLOT):
            home.clearProperty(prop)
    except Exception:
        pass


def from_session(ctx):
    """Called by the service once the video is on screen."""
    ctx = dict(ctx or {})
    if not (ctx.get('tmdb_id') or ctx.get('imdb_id') or ctx.get('title')):
        return
    if not _logo_from(ctx):
        try:
            home = _home()
            for prop in ('dexhub.source.clearlogo', 'ArcticFuse.NowPlaying.Logo'):
                value = home.getProperty(prop)
                if value:
                    ctx['clearlogo'] = value
                    break
        except Exception:
            pass
    publish(ctx)
    try:
        # v5.10.669: the video is on screen: what Kodi's own item has for a plot is known now
        import xbmc
        if is_source_text(xbmc.getInfoLabel('VideoPlayer.Plot'), ctx):
            _home().setProperty(NOPLOT, '1')
    except Exception:
        pass


def _lookup_async(ctx, key):
    if not (ctx.get('tmdb_id') or ctx.get('imdb_id')):
        return
    worker = threading.Thread(target=_lookup, args=(ctx, key), name='dexhub-np-logo')
    worker.daemon = True
    worker.start()


def _lookup(ctx, key):
    with _LOCK:
        try:
            from . import tmdb_direct
            media = 'tv' if (ctx.get('season') or ctx.get('episode') or
                             str(ctx.get('media_type') or '').lower() in ('series', 'tv', 'episode', 'anime')) else 'movie'
            imdb = str(ctx.get('show_imdb_id') or ctx.get('imdb_id') or '')
            if media == 'tv' and ':' in imdb:
                imdb = imdb.split(':', 1)[0]
            art = tmdb_direct.art_for(tmdb_id=str(ctx.get('show_tmdb_id') or ctx.get('tmdb_id') or ''),
                                      imdb_id=imdb, media_type=media) or {}
            logo = art.get('clearlogo') or ''
            home = _home()
            if logo and home.getProperty(KEY) == key and not home.getProperty(LOGO):
                home.setProperty(LOGO, logo)
            if media == 'tv' and not home.getProperty(TITLE):
                meta = tmdb_direct.meta_for(tmdb_id=str(ctx.get('show_tmdb_id') or ctx.get('tmdb_id') or ''),
                                            imdb_id=imdb, media_type=media) or {}
                name = str(meta.get('name') or meta.get('title') or '').strip()
                if name and home.getProperty(KEY) == key:
                    home.setProperty(TITLE, name)
            if not home.getProperty(PLOT) and home.getProperty(KEY) == key:
                _plot_lookup(ctx, key, media, imdb)
        except Exception:
            pass


def _plot_lookup(ctx, key, media, imdb):
    """v5.10.662: the story of what is playing from TMDb: the episode's own (in the
    cards' language, else English), else the film's or the series'."""
    from . import tmdb_direct
    tmdb = str(ctx.get('show_tmdb_id') or ctx.get('tmdb_id') or '')
    text = ''
    if media == 'tv' and ctx.get('season') not in (None, '') and ctx.get('episode') not in (None, ''):
        try:
            language = tmdb_direct._card_language()
        except Exception:
            language = ''
        for lang in ([language] if language else []) + ['en-US']:
            rows = tmdb_direct.season_episodes(tmdb, imdb, ctx.get('season'), False, lang) or {}
            text = ((rows.get(str(int(ctx.get('episode')))) or {}).get('overview') or '').strip()
            if text:
                break
    if not text:
        meta = tmdb_direct.meta_for(tmdb_id=tmdb, imdb_id=imdb, media_type=media) or {}
        text = str(meta.get('plot') or meta.get('overview') or '').strip()
    home = _home()
    if text and home.getProperty(KEY) == key and not home.getProperty(PLOT):
        home.setProperty(PLOT, ' '.join(text.split()))
