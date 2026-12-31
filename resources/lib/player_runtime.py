# Playback-only copy of plugin.py's playback functions, kept by hand (there is
# no generator). Make every change in BOTH files: tools/runtime_drift.py lists
# shared functions that differ, and tools/pack.py refuses to pack until they agree.
"""Static playback runtime: no catalog/account dispatcher or plugin import.
There is no runtime source parsing, exec, or compatibility fallback.
"""

import base64

import html

import json

import math

import os

import re

import sys

import threading

import time

import unicodedata

from urllib.parse import parse_qsl, parse_qs, urlencode, urlparse, urljoin, quote_plus

import xbmc

import xbmcaddon

import xbmcgui

import xbmcplugin

import xbmcvfs

from . import cache_store

from .search import source_cache as source_session

from .playback import resume as playback_store

from . import sort_prefs, store

from .art import addon_fanart, catalog_art, enrich_meta_art, hybrid_meta_art, composite_style_meta_art, posters_prefer_local, poster_source_mode, native_meta_art, extract_ids, media_path, provider_art, root_art, section_art, collection_banner_art, stream_art, neutral_fanart, _wrap_tokenized_url

from . import better_posters as _better_posters

from .i18n import tr

from .log import log

class _LazyMod(object):
    __slots__ = ('_name', '_mod')
    def __init__(self, name):
        self._name = name
        self._mod = None
    def _load(self):
        if self._mod is None:
            from importlib import import_module
            self._mod = import_module(self._name, package=_PKG)
        return self._mod
    def __getattr__(self, attr):
        # Note: __getattr__ is only called for attrs not found normally,
        # so self._name / self._mod access through __slots__ works as
        # expected without recursion.
        return getattr(self._load(), attr)

class _LazyAttr(object):
    """Same idea but for `from .mod import single_func` patterns. Acts
    as a callable that resolves the underlying function on first call."""
    __slots__ = ('_module', '_attr', '_fn')
    def __init__(self, module, attr):
        self._module = module
        self._attr = attr
        self._fn = None
    def __call__(self, *args, **kwargs):
        if self._fn is None:
            from importlib import import_module
            mod = import_module(self._module, package=_PKG)
            self._fn = getattr(mod, self._attr)
        return self._fn(*args, **kwargs)

_PKG = __package__ or 'resources.lib'

fetch_catalog       = _LazyAttr('.client', 'fetch_catalog')

fetch_meta          = _LazyAttr('.client', 'fetch_meta')

fetch_streams       = _LazyAttr('.client', 'fetch_streams')

run_parallel        = _LazyAttr('.client', 'run_parallel')
_run_parallel_settle = _LazyAttr('.client', 'run_parallel_settle')

iter_parallel       = _LazyAttr('.client', 'iter_parallel')

start_parallel_race = _LazyAttr('.client', 'start_parallel_race')

supports_resource   = _LazyAttr('.client', 'supports_resource')

validate_manifest   = _LazyAttr('.client', 'validate_manifest')

fast_timeout        = _LazyAttr('.client', 'fast_timeout')

meta_ttl            = _LazyAttr('.client', 'meta_ttl')

parallel_workers    = _LazyAttr('.client', 'parallel_workers')

_stremio_provider   = _LazyMod('.providers.stremio_provider')

_provider_stats     = _LazyMod('.search.provider_stats')

_server_health      = _LazyMod('.servers.health')

_fair_search_job_order = _LazyAttr('.performance_race', 'fair_job_order')

_iter_search_race   = _LazyAttr('.performance_race', 'iter_search_results')

_iter_source_race   = _LazyAttr('.performance_race', 'iter_source_results')

MediaIdentity       = _LazyAttr('.identity.media', 'MediaIdentity')

_normalize_media_ids = _LazyAttr('.identity.media', 'normalize_ids')

trakt              = _LazyMod('.trakt')

mdblist            = _LazyMod('.mdblist')

simkl              = _LazyMod('.simkl')

plex_client        = _LazyMod('.providers.plex_provider')

plex_qr            = _LazyMod('.plex_qr')

anime_ids          = _LazyMod('.anime_ids')

emby_client        = _LazyMod('.providers.emby_provider')

jellyfin_client    = _LazyMod('.providers.jellyfin_provider')

silo_client        = _LazyMod('.providers.silo_provider')

tmdbh_player       = _LazyMod('.tmdbh_player')

_tmdb_art_db       = _LazyMod('.tmdbhelper')

_tmdb_direct       = _LazyMod('.tmdb_direct')

_collections_mod   = _LazyMod('.collection_sets')

_nuvio_sync_mod     = _LazyMod('.integrations.nuvio_sync')

_setup_route_mod     = _LazyMod('.routes.setup')

_setup_center_mod    = _LazyMod('.routes.setup_center')

_accounts_route_mod  = _LazyMod('.routes.accounts')

_fast_dispatch_mod    = _LazyMod('.routes.fast_dispatch')

favorites_store    = _LazyMod('.favorites_store')

tmdbh_context      = _LazyMod('.tmdbh_context')

_meta_source       = _LazyMod('.meta_source')

_source_formatter  = _LazyMod('.source_formatter')

open_sources_window      = _LazyAttr('.source_browser',  'open_sources_window')

broker_search_subtitles  = _LazyAttr('.subtitle_broker', 'search_subtitles')

_rank_finalize_stream_entries = _LazyAttr('.search.ranking', 'finalize_stream_entries')

_nextup_invalidate_cache = _LazyAttr('.nextup_logic',    'invalidate_nextup_cache')

_nextup_series_videos_cached = _LazyAttr('.nextup_logic', 'series_videos_cached')

_nextup_items_cached_logic   = _LazyAttr('.nextup_logic', 'nextup_items_cached')

save_session             = _LazyAttr('.playback.session', 'save_session')

clear_session            = _LazyAttr('.playback.session', 'clear_session')

load_session             = _LazyAttr('.playback.session', 'load_session')

_submit_optional         = _LazyAttr('.runtime_tasks', 'submit_optional')

_filename_basename = _LazyAttr('.playback.subtitle_files', '_filename_basename')

_capture_external_subtitle_for_switch = _LazyAttr(
    '.playback.subtitle_files', '_capture_external_subtitle_for_switch')

_collect_playback_subtitles = _LazyAttr(
    '.playback.subtitle_files', '_collect_playback_subtitles')

_force_preferred_subtitle_on_player = _LazyAttr(
    '.playback.subtitle_files', '_force_preferred_subtitle_on_player')

_pick_default_subtitle_index = _LazyAttr(
    '.playback.subtitle_files', '_pick_default_subtitle_index')

_prepare_subtitle_files = _LazyAttr(
    '.playback.subtitle_files', '_prepare_subtitle_files')

_prepare_subtitle_files_bounded = _LazyAttr(
    '.playback.subtitle_files', '_prepare_subtitle_files_bounded')

_publish_post_start_job = _LazyAttr(
    '.playback.post_start', 'publish_job')

_publish_subtitle_bridge_properties = _LazyAttr(
    '.playback.subtitle_files', '_publish_subtitle_bridge_properties')

_subtitle_pick_mode_setting = _LazyAttr(
    '.playback.subtitle_files', '_subtitle_pick_mode_setting')

_subtitles_summary = _LazyAttr('.playback.subtitle_files', '_subtitles_summary')

start_subtitle_prefetch = _LazyAttr(
    '.playback.subtitle_files', 'start_subtitle_prefetch')

subtitle_addon_search = _LazyAttr(
    '.playback.subtitle_files', 'subtitle_addon_search')

def SourcesLoadingDialog(*args, **kwargs):
    """Open the Dex Hub XML source-search dashboard whenever possible."""
    try:
        from .sources_loading import SourcesLoadingDialog as _Cinematic
        return _Cinematic(*args, **kwargs)
    except Exception as exc:
        log.warn('SEARCH_UI', 'sources_loading.xml unavailable; using native fallback: %s' % exc)
        from .native_loading import SourcesLoadingDialog as _Dialog
        return _Dialog(*args, **kwargs)

from .context import *  # noqa: F401,F403

from .context import (
    ADDON, HANDLE, BASE_URL, WINDOW_ID, PROP, SERIES_PROP_PREFIX, SUBS_DIR,
    LANG_MAP, FILTER_NAMES, HEX_ENTITIES, SPECIAL_BLANKS,
    COLOR_TAG_RE, STREAM_ICON_RE, REGIONAL_FLAG_RE, BRACKET_RE, MULTI_WS_RE,
    QUALITY_RE, SIZE_RE, YEAR_RE,
    build_url, notify, error, _get_int_setting, _get_bool_setting,
    _pagination_hidden, apply_clean_defaults_once,
)

apply_clean_defaults_once()

ADDON_ID = ADDON.getAddonInfo('id') or 'plugin.video.dexhub'

from .safe_helpers import (  # noqa: E402
    _is_series_media, _source_picker_url, _source_picker_url_from_ctx,
)

from . import binge_source as _binge_source  # noqa: E402

_partition_subtitle_rows = _LazyAttr('.subtitle_logic', '_partition_subtitle_rows')

_elect_default_subtitle = _LazyAttr('.subtitle_logic', '_elect_default_subtitle')

is_ai_subtitle = _LazyAttr('.playback.subtitles', 'is_ai_subtitle')

allow_automatic = _LazyAttr('.playback.subtitles', 'allow_automatic')

automatic_rows = _LazyAttr('.playback.subtitles', 'automatic_rows')

from .ui_core import (  # noqa: E402,F401
    end_dir,
    add_item,
    _merge_seed_ids,
    _profile_path,
    _prompt_text,
    _derive_name_from_slug,
    _listing_page_size,
    _get_tmdbh_seed_ids,
)

def _source_pref_path():
    return os.path.join(_profile_path(), 'last_source_map.json')

def _load_source_pref_map():
    path = _source_pref_path()
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _save_source_pref_map(data):
    path = _source_pref_path()
    try:
        # v3.9.17: atomic write so crash mid-save doesn't lose the user's
        # "remember last source" preferences for every movie/episode.
        from .dexhub.safe_io import write_json as _safe_write_json
        _safe_write_json(path, data or {})
    except Exception:
        pass

def _source_scope_key(media_type='', canonical_id='', video_id=''):
    mt = (media_type or '').lower() or 'movie'
    cid = str(canonical_id or '').strip()
    vid = str(video_id or '').strip()
    if mt in ('series', 'anime', 'show', 'tv') and vid:
        return '%s|%s|%s' % (mt, cid, vid)
    return '%s|%s' % (mt, cid)

def _playback_monitor_path():
    try:
        path = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/playback_monitor.log')
    except Exception:
        path = os.path.join(_profile_path(), 'playback_monitor.log')
    return path

def _monitor_playback(event, level=xbmc.LOGINFO, **payload):
    record = {'event': str(event or ''), 'ts': int(time.time())}
    for key, value in dict(payload or {}).items():
        if value in (None, '', [], {}, ()): 
            continue
        try:
            if isinstance(value, (dict, list, tuple)):
                record[key] = value
            else:
                record[key] = str(value)
        except Exception:
            continue
    try:
        # v5.10.321: tokens in a played URL (X-Plex-Token, api_key) stay out of the log
        from .log import _redact as _hide
        xbmc.log('[DexHubMonitor] %s' % _hide(json.dumps(record, ensure_ascii=False, sort_keys=True)), level)
    except Exception:
        pass
    try:
        path = _playback_monitor_path()
        folder = os.path.dirname(path)
        if folder and not os.path.exists(folder):
            os.makedirs(folder, exist_ok=True)
        try:
            if path and os.path.exists(path) and os.path.getsize(path) > 262144:
                with open(path, 'rb') as fh:
                    data = fh.read()[-131072:]
                with open(path, 'wb') as fh:
                    fh.write(data)
        except Exception:
            pass
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n')
    except Exception:
        pass

def _is_internal_navigation_path(path):
    value = str(path or '').strip()
    if not value.startswith('plugin://plugin.video.dexhub/'):
        return False
    markers = (
        'action=streams', 'action=episode_streams', 'action=item_open',
        'action=series_meta', 'action=play_item', 'action=cw_resume',
        'action=cw_play_from_start', 'action=play', 'action=tmdb_player',
        'action=kodi_route_browse',
    )
    return any(marker in value for marker in markers)

def _player_has_real_media(player=None):
    player = player or xbmc.Player()
    has_video = False
    try:
        has_video = bool(player.isPlayingVideo())
    except Exception:
        has_video = False
    try:
        has_video = has_video or bool(xbmc.getCondVisibility('Player.HasVideo'))
    except Exception:
        pass
    if not has_video:
        return False
    playing_file = ''
    try:
        # getPlayingFile() logs a noisy Kodi exception when nothing is playing;
        # only call it after Player.HasVideo/isPlayingVideo is already true.
        playing_file = player.getPlayingFile() or ''
    except Exception:
        playing_file = ''
    if playing_file and _is_internal_navigation_path(playing_file):
        return False
    return True

_DISPATCH_PROP = 'dexhub.dispatch.in_flight'

def _dispatch_in_flight(key, window_seconds=2.5):
    """Return True if another plugin invocation just claimed `key`.

    Stamps `key` with the current timestamp on a miss, so a second
    invocation within `window_seconds` is suppressed.

    v3.9.17: window dropped from 6s to 2.5s. The original 6-second clamp made
    legitimate retries (user picked the wrong source, backed out, clicked the
    same item again) silently fail. 2.5s is long enough to catch double-tap
    bouncing but short enough that a deliberate retry feels responsive.
    """
    if not key:
        return False
    now = time.time()
    try:
        win = xbmcgui.Window(WINDOW_ID)
        raw = win.getProperty(_DISPATCH_PROP) or ''
        if raw and '|' in raw:
            prev_key, prev_ts = raw.split('|', 1)
            try:
                prev_ts_f = float(prev_ts)
            except Exception:
                prev_ts_f = 0.0
            if prev_key == key and (now - prev_ts_f) < window_seconds:
                return True
        win.setProperty(_DISPATCH_PROP, '%s|%.3f' % (key, now))
    except Exception:
        return False
    return False

_TMDBH_HANDOFF_UNTIL_PROP = 'dexhub.tmdbh_handoff_until'

_TMDBH_TRANSIENT_PROPS = ('dexhub.invoked_by_tmdbh', 'dexhub.tmdbh_seed_ids', 'dexhub.tmdbh_seed_for', _TMDBH_HANDOFF_UNTIL_PROP)

_SOURCE_TRANSIENT_PROPS = (
    'dexhub.source.clearlogo', 'dexhub.source.logo', 'dexhub.source.poster', 'dexhub.source.thumb',
    'dexhub.source.fanart', 'dexhub.source.title', 'dexhub.source.plot', 'dexhub.source.year',
    'dexhub.source.rating', 'dexhub.source.genre', 'dexhub.source.studio', 'dexhub.source.key'
)

_GLOBAL_ART_TRANSIENT_PROPS = (
    'clearlogo', 'logo', 'tvshow.clearlogo', 'poster', 'thumb', 'fanart', 'fanart_image',
    'dexhub.clearlogo', 'dexhub.poster', 'dexhub.fanart',
    'ArcticFuse.NowPlaying.Logo', 'ArcticFuse.NowPlaying.Thumb', 'ArcticFuse.NowPlaying.Fanart',
    'ArcticFuse.NowPlaying.Title', 'ArcticFuse.NowPlaying.Plot', 'ArcticFuse.NowPlaying.Year',
    'ArcticFuse.NowPlaying.Studio', 'ArcticFuse.NowPlaying.Genre', 'ArcticFuse.NowPlaying.Rating',
    'ArcticFuse.NowPlaying.Episode', 'ArcticFuse.NowPlaying.ShowTitle',
    'ArcticFuse.Player.Logo', 'ArcticFuse.Player.Thumb', 'ArcticFuse.Player.Fanart',
    'ArcticFuse.Player.Studio', 'ArcticFuse.Player.Genre', 'ArcticFuse.Player.Rating',
    'ArcticFuse.Player.Episode', 'ArcticFuse.Player.ShowTitle', 'ArcticFuse.CurrentlyPlaying',
)

def _mark_tmdbh_handoff(seconds=45):
    """Mark a TMDb Helper -> Dex Hub handoff across plugin invocations.

    TMDb Helper can immediately re-open its player route if Kodi receives a
    second click/resolve event while our source dialog is still active. A short
    scoped cooldown keeps every internal Dex Hub click on the Dex path until
    playback starts, cancel/no-source occurs, or the cooldown expires.
    """
    try:
        until = time.time() + max(8, int(seconds or 45))
        for win_id in (WINDOW_ID, 10000):  # v5.10.321: 12005 exists only in full screen (Kodi logged "Window id does not exist")
            try:
                xbmcgui.Window(win_id).setProperty(_TMDBH_HANDOFF_UNTIL_PROP, '%.3f' % until)
            except Exception:
                pass
    except Exception:
        pass

def _tmdbh_handoff_active():
    try:
        now = time.time()
        for win_id in (WINDOW_ID, 10000):  # v5.10.321: 12005 exists only in full screen (Kodi logged "Window id does not exist")
            try:
                win = xbmcgui.Window(win_id)
                if (win.getProperty('dexhub.invoked_by_tmdbh') or '').strip() == '1':
                    return True
                raw_until = win.getProperty(_TMDBH_HANDOFF_UNTIL_PROP) or ''
                if raw_until:
                    try:
                        if float(raw_until) > now:
                            return True
                    except Exception:
                        pass
            except Exception:
                continue
    except Exception:
        pass
    return False

def _clear_tmdbh_transient():
    """Clear TMDb Helper handoff flags/seeds after cancel/error/no-source paths."""
    for win_id in (WINDOW_ID, 10000):  # v5.10.321: 12005 exists only in full screen (Kodi logged "Window id does not exist")
        try:
            win = xbmcgui.Window(win_id)
        except Exception:
            continue
        for key in _TMDBH_TRANSIENT_PROPS:
            try:
                win.clearProperty(key)
            except Exception:
                pass

def _clear_source_transient_props(clear_global=False):
    """Clear source/window artwork that can leak from the previous item."""
    if clear_global:
        try:
            if _player_has_real_media():
                clear_global = False
        except Exception:
            clear_global = False
    for win_id in (WINDOW_ID, 10000):
        try:
            win = xbmcgui.Window(win_id)
        except Exception:
            continue
        for key in _SOURCE_TRANSIENT_PROPS:
            try:
                win.clearProperty(key)
            except Exception:
                pass
        if clear_global:
            for key in _GLOBAL_ART_TRANSIENT_PROPS:
                try:
                    win.clearProperty(key)
                except Exception:
                    pass

def _mark_interactive_busy():
    """Give source/search/playback work priority over account maintenance."""
    try:
        xbmcgui.Window(10000).setProperty('dexhub.interactive_busy', '%.3f' % time.time())
    except Exception:
        pass

def _source_art_identity_key(payload=None):
    """Best-effort identity for source/search artwork.

    Kodi/skins keep Window(10000) properties alive longer than the plugin
    invocation. Never reuse those properties unless they belong to the same
    title/id; otherwise the previous playback poster/clearlogo leaks into the
    next source picker or search page.
    """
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

def _home_source_props_match(meta, home=None):
    try:
        home = home or xbmcgui.Window(10000)
        current = home.getProperty('dexhub.source.key') or ''
    except Exception:
        return False
    wanted = _source_art_identity_key(meta)
    return bool(current and wanted and current == wanted)

def play_item(media_type='', canonical_id='', title='', video_id='', season='', episode='', resume_seconds='0', resume_percent='', preferred_provider_name='', tmdb_id='', imdb_id='', tvdb_id='', source_provider_id='', source_mode='', ui_poster='', ui_fanart='', ui_clearlogo='', ui_seed_key=''):
    media_type = str(media_type or 'movie').strip().lower()
    _dispatch_key = 'play_item|%s|%s|%s|%s|%s' % (
        media_type, canonical_id or '', video_id or '',
        str(season or ''), str(episode or ''),
    )
    if _dispatch_in_flight(_dispatch_key):
        # v3.9.17: surface a brief toast so the user knows the click registered.
        # Before, a duplicate dispatch returned silently and looked like a
        # broken UI ("I press OK and nothing happens").
        try:
            xbmc.log('[DexHub] play_item: duplicate dispatch suppressed (%s)' % _dispatch_key, xbmc.LOGINFO)
            xbmcgui.Dialog().notification(
                'Dex Hub',
                tr('جاري التحميل…'),
                xbmcgui.NOTIFICATION_INFO, 1500, sound=False
            )
        except Exception:
            pass
        return
    if not _quick_same_source_enabled(source_provider_id, preferred_provider_name) and _maybe_redirect_default_player(media_type=media_type, canonical_id=canonical_id, title=title or canonical_id, season=season, episode=episode, tmdb_id=tmdb_id, imdb_id=imdb_id, tvdb_id=tvdb_id):
        return
    return _dispatch_dexhub_play(
        media_type=media_type,
        canonical_id=canonical_id,
        title=title or canonical_id,
        video_id=video_id,
        season=season,
        episode=episode,
        resume_seconds=resume_seconds,
        resume_percent=resume_percent,
        preferred_provider_name=preferred_provider_name,
        tmdb_id=tmdb_id,
        imdb_id=imdb_id,
        tvdb_id=tvdb_id,
        source_provider_id=source_provider_id,
        source_mode=source_mode,
        ui_seed=_ui_seed_from_route(ui_poster=ui_poster, ui_fanart=ui_fanart, ui_clearlogo=ui_clearlogo, ui_seed_key=ui_seed_key),
    )

def _remember_source_choice(ctx):
    if not _get_bool_setting('remember_last_source', False):
        return
    if not isinstance(ctx, dict):
        return
    scope = _source_scope_key(ctx.get('media_type'), ctx.get('canonical_id'), ctx.get('video_id'))
    if not scope.strip('|'):
        return
    payload = {
        'provider_name': str(ctx.get('provider_name') or '').strip(),
        'provider_id': str(ctx.get('provider_id') or '').strip(),
        'stream_url_host': (urlparse(str(ctx.get('stream_url') or '')).netloc or '').lower(),
        'saved_at': int(time.time()),
    }
    data = _load_source_pref_map()
    data[scope] = payload
    items = sorted(data.items(), key=lambda kv: int(((kv[1] or {}).get('saved_at') or 0)), reverse=True)[:600]
    _save_source_pref_map(dict(items))

def _last_source_choice(media_type='', canonical_id='', video_id=''):
    if not _get_bool_setting('remember_last_source', False):
        return {}
    return _load_source_pref_map().get(_source_scope_key(media_type, canonical_id, video_id), {}) or {}

def _invalidate_nextup_cache():
    try:
        _nextup_invalidate_cache(xbmcgui.Window(WINDOW_ID))
    except Exception:
        pass

_SEARCH_RESULT_CACHE = {}

_SEARCH_RESULT_CACHE_ORDER = []

_SEARCH_RESULT_CACHE_MAX = 32

_SEARCH_RESULT_TTL = 600

_SEARCH_RESULT_CACHE_LOCK = threading.Lock()

def _playback_provider_signature(ctx=None):
    ctx = ctx or {}
    bits = []
    for key in ('server_type', 'provider_id', 'provider_name', 'provider_base_url', 'stream_url'):
        value = str((ctx or {}).get(key) or '').strip().lower()
        if value:
            bits.append(value)
    return ' '.join(bits)

def _is_plex_like_playback(ctx=None):
    sig = _playback_provider_signature(ctx)
    if not sig:
        return False
    return any(marker in sig for marker in ('plex', 'plexio', 'emby', 'jellyfin',
                                            'silo', 'streambridge', 'dexbridge'))

def _is_cancellable_plex_selector(ctx=None, stream_url=''):
    """True for PlexBridge/Plexio plugin URLs that open a second picker.

    Kodi treats cancelling a plugin URL that was handed to Player.play as a
    failed media resolve and shows a scary playback-error dialog.  The bridge
    did not fail in that case; the user simply backed out of its nested list.
    """
    sig = '%s %s' % (_playback_provider_signature(ctx), str(stream_url or '').lower())
    return (str(stream_url or '').lower().startswith('plugin://') and
            any(marker in sig for marker in ('plexbridge', 'plexio')))

def _guard_cancellable_selector_failure(ctx, stream_url):
    """Close only the false Kodi error created after cancelling a nested picker.

    The guard arms only after a select dialog was actually observed, so normal
    playback failures and direct Plex/Emby errors remain visible and logged.
    """
    if not _is_cancellable_plex_selector(ctx, stream_url):
        return

    def _worker():
        saw_selector = False
        selector_closed_at = 0.0
        for _ in range(900):  # at most 90 seconds while the picker is open
            xbmc.sleep(100)
            try:
                player = xbmc.Player()
                if _player_has_real_media(player):
                    return
                active = bool(
                    xbmc.getCondVisibility('Window.IsActive(selectdialog)') or
                    xbmc.getCondVisibility('Dialog.IsActive(selectdialog)'))
                if active:
                    saw_selector = True
                    selector_closed_at = 0.0
                    continue
                if saw_selector and not selector_closed_at:
                    selector_closed_at = time.monotonic()
                if saw_selector and selector_closed_at and time.monotonic() - selector_closed_at >= 0.8:
                    if (xbmc.getCondVisibility('Window.IsActive(okdialog)') or
                            xbmc.getCondVisibility('Dialog.IsActive(okdialog)')):
                        xbmc.executebuiltin('Dialog.Close(okdialog,true)')
                        xbmc.log('[DexHub] suppressed false playback failure after Plex selector cancel',
                                 xbmc.LOGINFO)
                        return
                    # Give Kodi a short window to create the error dialog.
                    if time.monotonic() - selector_closed_at > 4.0:
                        return
            except Exception:
                return

    # This is optional error-dialog polish. Keep it in the shared bounded lane
    # so repeated selector opens cannot accumulate 90-second native threads.
    _submit_optional(
        _worker,
        key='selector-cancel:%s' % abs(hash(str(stream_url or ''))),
    )

def _apply_unique_ids(item, ids, info=None):
    ids = ids or {}
    imdb_id = ids.get('imdb_id') or ''
    tmdb_id = ids.get('tmdb_id') or ''
    tvdb_id = ids.get('tvdb_id') or ''
    if info is not None and imdb_id and not info.get('imdbnumber'):
        info['imdbnumber'] = imdb_id
    try:
        if imdb_id:
            item.setProperty('imdb_id', imdb_id)
            item.setProperty('IMDBNumber', imdb_id)
        if tmdb_id:
            item.setProperty('tmdb_id', tmdb_id)
        if tvdb_id:
            item.setProperty('tvdb_id', tvdb_id)
        unique_ids = {}
        if imdb_id:
            unique_ids['imdb'] = imdb_id
        if tmdb_id:
            unique_ids['tmdb'] = tmdb_id
        if tvdb_id:
            unique_ids['tvdb'] = tvdb_id
        if unique_ids:
            # v3.9.71: prefer the modern InfoTag.setUniqueIDs on Kodi 20+;
            # the legacy ListItem.setUniqueIDs is removed in Kodi 22 and
            # appears to native-crash instead of raising on some alpha
            # builds — same root cause as the deprecated setInfo path.
            _applied_via_tag = False
            try:
                _km = _KODI_MAJOR
            except Exception:
                _km = 19
            if _km >= 20:
                try:
                    _tag = item.getVideoInfoTag()
                    _tag.setUniqueIDs(unique_ids, 'imdb' if imdb_id else ('tmdb' if tmdb_id else 'tvdb'))
                    _applied_via_tag = True
                except Exception:
                    _applied_via_tag = False
            if (not _applied_via_tag) and hasattr(item, 'setUniqueIDs'):
                item.setUniqueIDs(unique_ids, 'imdb' if imdb_id else ('tmdb' if tmdb_id else 'tvdb'))
    except Exception:
        pass

_PENDING_ITEMS = []

_META_MEM = {}

_META_MEM_ORDER = []

_META_MEM_MAX = 384

_META_MEM_LOCK = threading.Lock()

def _meta_mem_key(media_type, canonical_id, source_provider_id=''):
    return '%s:%s:%s' % (media_type or '', canonical_id or '', _meta_cache_discriminator(source_provider_id))

def _meta_mem_get(media_type, canonical_id, source_provider_id=''):
    key = _meta_mem_key(media_type, canonical_id, source_provider_id)
    ttl = max(60, int(meta_ttl() or 3600))
    with _META_MEM_LOCK:
        row = _META_MEM.get(key)
        if not row:
            return None
        saved_at, payload = row
        if (time.time() - saved_at) > ttl:
            _META_MEM.pop(key, None)
            try:
                _META_MEM_ORDER.remove(key)
            except ValueError:
                pass
            return None
        return dict(payload or {})

def _meta_mem_put(media_type, canonical_id, payload, source_provider_id=''):
    if not payload:
        return
    key = _meta_mem_key(media_type, canonical_id, source_provider_id)
    with _META_MEM_LOCK:
        if key not in _META_MEM:
            _META_MEM_ORDER.append(key)
        _META_MEM[key] = (time.time(), dict(payload))
        while len(_META_MEM_ORDER) > _META_MEM_MAX:
            old = _META_MEM_ORDER.pop(0)
            _META_MEM.pop(old, None)

def _favorite_properties(is_favorite=None):
    # Skin quirk fix: some skins draw a heart overlay if the standard
    # IsFavorite/IsFavourite property EXISTS at all, even when its value is
    # 'false'. Only publish the standard properties for real favorites.
    if not bool(is_favorite):
        return {}
    return {
        'IsFavorite': 'true',
        'IsFavourite': 'true',
        'DexHub.IsFavorite': 'true',
        'DexHub.IsFavourite': 'true',
    }

def _art_value_looks_rating_proxy(value):
    text = str(value or '').lower()
    return any(token in text for token in (
        'easyratingsdb.com', 'easyratingsdb', 'erdb',
        'ratingposterdb.com', 'rating-poster', 'ratingposter', 'rpdb',
        'poster-ratings', 'ratings-poster',
        # v3.9.21: modern poster-decoration services
        'btttr.cc', 'betterposters',
        'top-streaming.stream', 'top-posters', 'topposters',
        'aiometadata', 'aioratings',
        'mdblist.com/poster',
    ))

def _art_value_looks_overlay_proxy(value):
    text = str(value or '').lower()
    return _art_value_looks_rating_proxy(text) or any(token in text for token in (
        'plexio', 'plexbridge', 'plex.dexworld', 'plexio.dexworld',
        'sb.dexworld', 'dexbridge',
        '/:/transcode', 'composite', 'overlay', 'photo/:/transcode',
        '/photo/', '/composite/',
        '/items/', '/emby/', '/jellyfin/',
    ))

def _normalize_kodi_item_art(art):
    """Mirror fragile overlay posters to the art keys Kodi skins commonly read.

    Important: do not mirror poster into fanart. ERDB/Plexio may provide a
    separate backdrop, and copying the vertical poster there changes the
    background. Only fill poster-like slots.
    """
    if not art:
        return art

    # Kodi callers historically pass either an art mapping or a single image
    # path.  The providers/accounts menus use media_path(...), which returns a
    # string.  Calling dict(string) raises ValueError and crashes the directory.
    # Normalize scalar paths to Kodi's standard art mapping first.
    if isinstance(art, (str, bytes)):
        value = art.decode('utf-8', 'replace') if isinstance(art, bytes) else art
        value = str(value or '').strip()
        if not value:
            return {}
        art = {
            'icon': value,
            'thumb': value,
            'poster': value,
        }
    elif not isinstance(art, dict):
        try:
            art = dict(art)
        except (TypeError, ValueError):
            value = str(art or '').strip()
            if not value:
                return {}
            art = {'icon': value, 'thumb': value, 'poster': value}

    out = dict(art)
    poster = out.get('poster') or out.get('tvshow.poster') or out.get('season.poster') or out.get('thumb') or out.get('icon')
    if poster:
        out.setdefault('poster', poster)
        out.setdefault('tvshow.poster', poster)
        out.setdefault('season.poster', poster)
        out.setdefault('thumbnail', poster)
        out.setdefault('cover', poster)
        out.setdefault('image', poster)
        out.setdefault('tvshow.thumb', poster)
        if _art_value_looks_overlay_proxy(poster):
            out['thumb'] = poster
            out['icon'] = poster
            out['thumbnail'] = poster
            out['cover'] = poster
            out['image'] = poster
            out['tvshow.thumb'] = poster
        else:
            out.setdefault('thumb', poster)
            out.setdefault('icon', poster)
    return out

_METAHUB_POSTER = 'https://images.metahub.space/poster/large/%s/img'

_METAHUB_BG     = 'https://images.metahub.space/background/large/%s/img'

_METAHUB_LOGO   = 'https://images.metahub.space/logo/medium/%s/img'

_PROXY_HEALTH = {}                # domain → (is_healthy: bool, expires_at: float)

_PROXY_HEALTH_LOCK = threading.Lock()

_PROXY_HEALTH_TTL = 300.0         # 5 minutes — short enough to recover quickly

_PROXY_PROBE_TIMEOUT = 1.5        # 1.5s budget per probe; cheap

def _proxy_url_domain(url):
    try:
        return (urlparse(url).netloc or '').lower()
    except Exception:
        return ''

def _probe_proxy_health(url):
    """Single HEAD probe with a tight timeout. Returns True if the server
    answered with a non-error status; False on any failure."""
    try:
        from urllib.request import Request, urlopen
        req = Request(url, method='HEAD',
                      headers={'User-Agent': 'DexHub-poster-probe/1.0'})
        with urlopen(req, timeout=_PROXY_PROBE_TIMEOUT) as resp:
            code = getattr(resp, 'status', None) or resp.getcode()
            return 200 <= int(code) < 400
    except Exception:
        return False

def _is_proxy_healthy(url):
    """Decide if a poster proxy domain is currently usable.

    Looks the domain up in the TTL cache; on miss, probes once and
    caches the result. Subsequent items from the same domain pay zero
    probe cost.
    """
    domain = _proxy_url_domain(url)
    if not domain:
        return True
    now = time.time()
    with _PROXY_HEALTH_LOCK:
        cached = _PROXY_HEALTH.get(domain)
        if cached and now < cached[1]:
            return cached[0]
    # v3.9.154: mirror the verdict in a Window property so every warm
    # reuselanguageinvoker interpreter shares ONE probe per TTL instead of
    # each paying the 1.5s HEAD on its first catalog — badges show with the
    # results instead of after them.
    _prop_key = 'dexhub.proxyhealth.%s' % domain
    try:
        _raw = xbmcgui.Window(WINDOW_ID).getProperty(_prop_key) or ''
        if _raw:
            _verdict, _expiry = _raw.split('|', 1)
            if now < float(_expiry):
                _h = (_verdict == '1')
                with _PROXY_HEALTH_LOCK:
                    _PROXY_HEALTH[domain] = (_h, float(_expiry))
                return _h
    except Exception:
        pass
    healthy = _probe_proxy_health(url)
    _until = now + _PROXY_HEALTH_TTL
    with _PROXY_HEALTH_LOCK:
        _PROXY_HEALTH[domain] = (healthy, _until)
    try:
        xbmcgui.Window(WINDOW_ID).setProperty(_prop_key, '%s|%s' % ('1' if healthy else '0', _until))
    except Exception:
        pass
    xbmc.log(
        '[DexHub] poster-proxy %s probed: %s' %
        (domain, 'healthy' if healthy else 'UNREACHABLE — falling back to clean'),
        xbmc.LOGINFO,
    )
    return healthy

def _extract_imdb_id(meta):
    """Return the imdb id (tt1234567) for a meta dict, if derivable."""
    raw = meta or {}
    for key in ('imdb_id', 'imdb', 'id'):
        candidate = str(raw.get(key) or '').strip()
        if candidate.startswith('tt'):
            # For series episodes the id is "tt0123:season:episode" — strip
            # to the bare series id; the poster is the series poster anyway.
            return candidate.split(':')[0]
    return ''

def _clean_meta_art(meta):
    """Return a dict of clean (no-overlay) art URLs derived from metahub.space.

    Only fills slots where we can compute a reliable URL — the caller
    decides whether to use these as primary or fallback.
    """
    imdb = _extract_imdb_id(meta)
    if not imdb:
        return {}
    return {
        'poster':    _METAHUB_POSTER % imdb,
        'thumb':     _METAHUB_POSTER % imdb,
        'fanart':    _METAHUB_BG     % imdb,
        'landscape': _METAHUB_BG     % imdb,
        'clearlogo': _METAHUB_LOGO   % imdb,
    }

def _poster_reliability_mode():
    """Return the user's choice for handling decorated/overlay poster URLs.

    Values:
      'auto'      — default: detect decoration proxies and substitute
                    metahub.space clean URLs for any poster that looks
                    overlay-wrapped. Trades rating badges for reliability.
      'clean'     — force clean URLs everywhere, even when the proxy is
                    healthy. Disables all rating overlays.
      'decorated' — preserve current behavior; use whatever the catalog
                    provided, even if it's an overlay-decorated URL. Best
                    when the user really wants badges and accepts that
                    some posters won't load.
    """
    try:
        raw = (ADDON.getSetting('poster_reliability_mode') or 'Always clean (no badges)').strip()
    except Exception:
        raw = 'Smart fallback (recommended)'
    # Map the human-readable Kodi label to an internal mode constant.
    # Done with substring matches so future label rewording (e.g. minor
    # translation tweaks) doesn't break the routing.
    low = raw.lower()
    if ('clean' in low and 'no badges' in low) or 'نظيف' in low:
        return 'clean'
    if ('decorated' in low and 'keep' in low) or 'مزي' in low or 'مزخرف' in low:
        return 'decorated'
    return 'auto'

def _apply_poster_reliability(art, meta):
    """Final poster pass — decorated URL stays primary, clean URL goes in
    fallback slots only.

    The default mode is "Auto (badges + fallback)" — we keep the catalog's
    decorated URL on the `poster` key (so RPDB ratings, BetterPosters badges,
    4K/HDR pills all render when the proxy is healthy) and put a clean
    metahub.space URL on `thumb`/`icon`/`thumbnail`/`cover`/`image`. Most
    Kodi skins (Aura, Estuary MOD V2, Arctic Fuse, Estouchy) walk this
    fallback chain when the primary `poster` 404s or times out, so the
    user still sees a usable poster even if the proxy is down.

    Modes:
      'auto'      — decorated stays primary; clean fills thumb-family
                    slots as a safety net. (default)
      'clean'     — strip every decoration even when proxy works. No
                    badges anywhere. For users who explicitly don't want
                    ratings overlays.
      'decorated' — preserve current behavior exactly; no fallback. Badge
                    URLs are mirrored to every slot (matches v3.9.20 and
                    earlier). Use only if a skin has explicit issues with
                    differing poster/thumb URLs.
    """
    if not art:
        return art
    mode = _poster_reliability_mode()
    poster = (art.get('poster') or '').strip()
    if not poster:
        return art

    looks_decorated = _art_value_looks_overlay_proxy(poster)

    # 'clean' mode: always strip if a clean URL is derivable.
    if mode == 'clean':
        clean = _clean_meta_art(meta or {})
        if not clean.get('poster'):
            return art
        out = dict(art)
        for key in ('poster', 'thumb', 'thumbnail', 'cover', 'image',
                    'tvshow.poster', 'season.poster', 'tvshow.thumb', 'icon'):
            if out.get(key):
                out[key] = clean['poster']
            else:
                out.setdefault(key, clean['poster'])
        if not out.get('fanart') and clean.get('fanart'):
            out['fanart'] = clean['fanart']
            out.setdefault('landscape', clean['fanart'])
        return out

    # 'decorated' mode: legacy — leave everything as-is.
    if mode == 'decorated':
        return art

    # 'auto' mode (default): build a local-proxy URL when the poster
    # proxy server (service.py) is up. The proxy hands Kodi a single URL
    # that transparently falls back decorated → clean upstream, so even
    # skins that don't honour Kodi's poster→thumb fallback chain
    # (Estuary, Confluence, etc.) get a working poster in every case.
    #
    # When the proxy is unavailable (port couldn't bind, service not yet
    # up), we degrade to the v3.9.23 HEAD-probe heuristic: probe the
    # proxy domain once, cache for 5 min, decide decorated-vs-clean for
    # this and subsequent items from the same domain.
    if not looks_decorated:
        return art
    clean = _clean_meta_art(meta or {})
    if not clean.get('poster'):
        return art

    out = dict(art)

    # Path A: local image proxy is alive — use it.
    try:
        from . import poster_proxy as _proxy
        proxy_url = _proxy.build_url(poster, clean['poster'])
    except Exception:
        proxy_url = ''

    if proxy_url:
        # All poster-family slots point at the proxy URL. Kodi loads a
        # single endpoint that always responds; the proxy decides
        # decorated-vs-clean internally with a 3s upstream budget.
        out['poster']        = proxy_url
        out['tvshow.poster'] = proxy_url
        out['season.poster'] = proxy_url
        # Thumb stays clean so the artwork cache for thumb is separately
        # warm — and any code path that explicitly reads `thumb` (like
        # picture-in-picture overlays) still gets a usable image even
        # if the proxy is briefly slow.
        out['thumb']         = clean['poster']
        out['thumbnail']     = clean['poster']
        out['cover']         = clean['poster']
        out['image']         = clean['poster']
        out['icon']          = clean['poster']
        out['tvshow.thumb']  = clean['poster']
        if not out.get('fanart') and clean.get('fanart'):
            out['fanart'] = clean['fanart']
            out.setdefault('landscape', clean['fanart'])
        return out

    # Path B: no proxy available — fall back to HEAD-probe heuristic.
    proxy_alive = _is_proxy_healthy(poster)
    if proxy_alive:
        out['poster']        = poster
        out['tvshow.poster'] = poster
        out['season.poster'] = poster
        out['thumb']         = clean['poster']
        out['thumbnail']     = clean['poster']
        out['cover']         = clean['poster']
        out['image']         = clean['poster']
        out['icon']          = clean['poster']
        out['tvshow.thumb']  = clean['poster']
    else:
        for key in ('poster', 'thumb', 'thumbnail', 'cover', 'image',
                    'tvshow.poster', 'season.poster', 'tvshow.thumb', 'icon'):
            out[key] = clean['poster']
    if not out.get('fanart') and clean.get('fanart'):
        out['fanart'] = clean['fanart']
        out.setdefault('landscape', clean['fanart'])
    return out

def _kodi_major_version():
    try:
        ver = xbmc.getInfoLabel('System.BuildVersion') or ''
        return int(str(ver).split('.', 1)[0])
    except Exception:
        return 19

_KODI_MAJOR = _kodi_major_version()

def _safe_playback_handoff_enabled():
    """Kodi 22/CoreELEC safe playback mode.

    Piers alpha builds can native-crash during the transition from a custom
    source dialog into fullscreen playback when the handoff ListItem carries
    too many skin-specific/global artwork aliases. Keep the source picker rich,
    but make the actual player item closer to TMDb Helper/Kodi defaults.
    """
    try:
        raw = (ADDON.getSetting('safe_playback_handoff') or 'true').strip().lower()
        enabled = raw in ('true', '1', 'yes', 'on')
    except Exception:
        enabled = True
    return bool(_KODI_MAJOR >= 22 and enabled)

def _kodi22_playlist_handoff_enabled():
    """Use an EmbyCon-style playlist handoff on Kodi 22/CoreELEC.

    Kodi 22 alpha/CoreELEC has shown native crashes with direct URL
    Player.play(url, listitem) and with large playback ListItems. EmbyCon is
    stable on the same systems because it builds a one-item PlayList and calls
    Player.play(playlist). Keep this behind the existing safe handoff setting
    so older Kodi versions and advanced users are unaffected.
    """
    try:
        return _KODI_MAJOR >= 22 and _safe_playback_handoff_enabled()
    except Exception:
        return False

def _kodi22_minimal_item_enabled():
    """Strip EVERY VideoInfoTag mutation from the playback handoff on Kodi 22.

    v3.9.192 — the crash that restarts the box on play.

    The existing safe mode only skipped InfoTag.setArtwork(). Two other native
    InfoTag mutations still ran on the exact same handoff:

        _videoinfotag_apply(...)      full tag: title, plot, genres, CAST...
        getVideoInfoTag().setUniqueIDs(...)   the "re-assert" pass

    Kodi 22 BETA on CoreELEC can die inside those native calls before the first
    frame is drawn — Kodi is then restarted by the system, which is exactly the
    "device restarts when I press play" report. ListItem.setArt() and the
    ListItem properties are NOT part of that native path and stay in place, so
    skins keep their artwork and Dex Hub's own subtitle bridge keeps the IDs.

    Turn this off to get the rich InfoTag back on builds that tolerate it.
    """
    try:
        # v5.10.94: default OFF. DPlex proved the full ListItem/InfoTag path
        # safe on the Kodi 22 devices this addon targets, and the minimal item
        # hides title and ids from Kodi's own subtitle dialog and every
        # subtitle addon. The setting stays as an opt-in crash guard.
        raw = (ADDON.getSetting('kodi22_minimal_item') or 'false').strip().lower()
        enabled = raw in ('true', '1', 'yes', 'on')
    except Exception:
        enabled = False
    return bool(_kodi22_playlist_handoff_enabled() and enabled)

def _native_resume_hint_allowed():
    """Whether Kodi may receive a native ResumeTime/InfoTag resume point.

    Kodi 22 alpha can crash in its native resume-dialog path when a playlist
    resolves back into a plugin URL (see CVideoPlayActionProcessor::
    OnResumeSelected in the crash report).  Dex Hub already applies the same
    position after real media starts, so suppress only the redundant native
    hint on the safe Kodi 22 playlist route.
    """
    return not _kodi22_playlist_handoff_enabled()

def _videoinfotag_apply(item, info, ids=None, cast=None):
    """Map a flat info dict + ids + cast list onto the modern VideoInfoTag API.

    Skins on Kodi 20+ render rich items (cast posters, ratings, votes, premiere
    dates, MPAA chips, IMDB number) only when this API is used. Old setInfo
    drops or hides several of those fields. Falls back gracefully on any
    individual setter that raises.

    cast format: [{'name': 'Actor', 'role': 'Character', 'thumbnail': 'url'},...]
    """
    try:
        tag = item.getVideoInfoTag(offscreen=True)
    except Exception:
        return False

    def _try(fn, *args):
        try:
            fn(*args)
        except Exception:
            pass

    # Media type sets the icons & rendering mode in the skin. Always set first.
    mt = (info or {}).get('mediatype') or ''
    if mt:
        _try(tag.setMediaType, mt)

    if (info or {}).get('title') is not None:
        _try(tag.setTitle, str(info['title']))
    if (info or {}).get('originaltitle') is not None:
        _try(tag.setOriginalTitle, str(info['originaltitle']))
    if (info or {}).get('plot') is not None:
        _try(tag.setPlot, str(info['plot']))
    if (info or {}).get('plotoutline') is not None:
        _try(tag.setPlotOutline, str(info['plotoutline']))
    if (info or {}).get('tagline') is not None:
        _try(tag.setTagLine, str(info['tagline']))
    if (info or {}).get('mpaa') is not None:
        _try(tag.setMpaa, str(info['mpaa']))
    if (info or {}).get('studio') is not None:
        s = info['studio']
        _try(tag.setStudios, s if isinstance(s, (list, tuple)) else (str(s),))
    if (info or {}).get('country') is not None:
        c = info['country']
        _try(tag.setCountries, c if isinstance(c, (list, tuple)) else [str(c)])
    if (info or {}).get('director') is not None:
        d = info['director']
        if isinstance(d, str):
            d = [x.strip() for x in d.split(',') if x.strip()]
        _try(tag.setDirectors, list(d) if d else [])
    if (info or {}).get('writer') is not None:
        w = info['writer']
        if isinstance(w, str):
            w = [x.strip() for x in w.split(',') if x.strip()]
        _try(tag.setWriters, list(w) if w else [])
    if (info or {}).get('genre') is not None:
        g = info['genre']
        if isinstance(g, str):
            g = [x.strip() for x in re.split(r'[,/]', g) if x.strip()]
        _try(tag.setGenres, list(g) if g else [])
    if (info or {}).get('year') is not None:
        try:
            _try(tag.setYear, int(info['year']))
        except (ValueError, TypeError):
            pass
    if (info or {}).get('premiered') is not None:
        _try(tag.setPremiered, str(info['premiered']))
    if (info or {}).get('rating') is not None:
        try:
            _try(tag.setRating, float(info['rating']))
        except (ValueError, TypeError):
            pass
    if (info or {}).get('votes') is not None:
        try:
            _try(tag.setVotes, int(info['votes']))
        except (ValueError, TypeError):
            pass
    if (info or {}).get('duration') is not None:
        try:
            _try(tag.setDuration, int(info['duration']))
        except (ValueError, TypeError):
            pass
    # POV-style resume support for Kodi 20+: put the resume point on
    # the VideoInfoTag, not only on ListItem properties, so home widgets
    # and skins render/play continued items correctly.
    if (info or {}).get('resumetime') is not None or (info or {}).get('totaltime') is not None:
        try:
            _rt = float((info or {}).get('resumetime') or 0.0)
            _tt = float((info or {}).get('totaltime') or (info or {}).get('duration') or 0.0)
            if _rt > 0 and _tt > 0:
                _try(tag.setResumePoint, _rt, _tt)
        except Exception:
            pass
    if (info or {}).get('trailer') is not None:
        _try(tag.setTrailer, str(info['trailer']))
    if (info or {}).get('imdbnumber') is not None:
        _try(tag.setIMDBNumber, str(info['imdbnumber']))
    if (info or {}).get('playcount') is not None:
        try:
            _try(tag.setPlaycount, int(info['playcount']))
        except (ValueError, TypeError):
            pass
    if (info or {}).get('tvshowtitle') is not None:
        _try(tag.setTvShowTitle, str(info['tvshowtitle']))
    if (info or {}).get('season') is not None:
        try:
            _try(tag.setSeason, int(info['season']))
        except (ValueError, TypeError):
            pass
    if (info or {}).get('episode') is not None:
        try:
            _try(tag.setEpisode, int(info['episode']))
        except (ValueError, TypeError):
            pass

    # Unique IDs — modern keys (no _id suffix), default IMDb when present
    if ids:
        clean_ids = {}
        if ids.get('imdb_id'):
            clean_ids['imdb'] = str(ids['imdb_id'])
        if ids.get('tmdb_id'):
            clean_ids['tmdb'] = str(ids['tmdb_id'])
        if ids.get('tvdb_id'):
            clean_ids['tvdb'] = str(ids['tvdb_id'])
        if clean_ids:
            mt_key = str((info or {}).get('mediatype') or '').strip().lower()
            if mt_key in ('episode', 'tvshow', 'season'):
                # TMDb Helper's playerstring reads tvshow.* unique IDs for
                # episodes; keep the plain keys too for a4k/OpenSubtitles.
                if 'imdb' in clean_ids:
                    clean_ids.setdefault('tvshow.imdb', clean_ids['imdb'])
                if 'tmdb' in clean_ids:
                    clean_ids.setdefault('tvshow.tmdb', clean_ids['tmdb'])
                if 'tvdb' in clean_ids:
                    clean_ids.setdefault('tvshow.tvdb', clean_ids['tvdb'])
            default_key = 'imdb' if 'imdb' in clean_ids else ('tmdb' if 'tmdb' in clean_ids else 'tvdb')
            _try(tag.setUniqueIDs, clean_ids, default_key)

    # Stream details — many skins show codec/runtime chips from InfoTag.
    stream_details = (info or {}).get('streamdetails') or {}
    if isinstance(stream_details, dict):
        try:
            if hasattr(tag, 'addVideoStream') and isinstance(stream_details.get('video'), dict):
                v = stream_details.get('video') or {}
                _try(tag.addVideoStream, int(v.get('width') or 0), int(v.get('height') or 0), float(v.get('aspect') or 0), int(v.get('duration') or 0), str(v.get('codec') or ''), str(v.get('stereomode') or ''))
        except Exception:
            pass

    # Cast with thumbnails — this is what makes the right-side panel
    # in modern skins look "TMDb Helper-grade" instead of an empty list.
    if cast:
        try:
            actor_objects = []
            for entry in cast:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get('name') or '').strip()
                if not name:
                    continue
                role = str(entry.get('role') or entry.get('character') or '').strip()
                thumb = str(entry.get('thumbnail') or entry.get('photo') or entry.get('profile_path') or '').strip()
                order = entry.get('order')
                try:
                    order_int = int(order) if order is not None else len(actor_objects)
                except (ValueError, TypeError):
                    order_int = len(actor_objects)
                try:
                    actor_objects.append(xbmc.Actor(name, role, order_int, thumb))
                except Exception:
                    # Older Kodi 20 builds had Actor signature variants.
                    try:
                        actor_objects.append(xbmc.Actor(name=name, role=role, order=order_int, thumbnail=thumb))
                    except Exception:
                        pass
            if actor_objects:
                _try(tag.setCast, actor_objects)
        except Exception:
            pass
    return True

def _apply_sort_methods(content=None, sortable=True):
    # Issue #8 fix: Kodi remembers the user's last sort choice for a path. If
    # they accidentally tap "Sort by name" once, every catalog page in the
    # addon opens alphabetical from then on. Solution: don't register the
    # alphabetical sort at all on listing pages — Kodi can only fall back to
    # one of OUR registered methods. UNSORTED is first → it becomes the
    # default and the addon's natural order (newest-first for almost every
    # Stremio catalog) is preserved as "last release" feel.
    methods = [xbmcplugin.SORT_METHOD_UNSORTED]
    # v4.6.9: recency listings (search history) must register UNSORTED ONLY.
    # content=None used to append the alphabetical method, and Kodi's
    # per-path sort memory then showed the history "from letter A" instead
    # of most-recent-first — burying the word the user just searched.
    if not sortable:
        try:
            xbmcplugin.addSortMethod(HANDLE, xbmcplugin.SORT_METHOD_UNSORTED)
        except Exception:
            pass
        return
    if content in ('movies', 'tvshows', 'episodes', 'seasons'):
        methods.extend([
            xbmcplugin.SORT_METHOD_VIDEO_YEAR,
            xbmcplugin.SORT_METHOD_VIDEO_RATING,
            xbmcplugin.SORT_METHOD_DATE,
            xbmcplugin.SORT_METHOD_DURATION,
        ])
    # Allow alphabetical only on non-media listings (provider/category menus).
    if content in (None, 'files', 'addons'):
        methods.append(xbmcplugin.SORT_METHOD_LABEL_IGNORE_THE)
    seen = set()
    for method in methods:
        if method in seen:
            continue
        seen.add(method)
        try:
            xbmcplugin.addSortMethod(HANDLE, method)
        except Exception:
            pass

def _flush_pending_items():
    """Push all buffered items to Kodi in ONE IPC call."""
    global _PENDING_ITEMS
    if not _PENDING_ITEMS:
        return
    # v5.10.120: a widget of Arctic Fuse 3 opens a series on Dex Hub's
    # title page in the skin, not in the add-on's seasons listing
    try:
        from .skinui import widgetclick as _widgetclick
        _PENDING_ITEMS = _widgetclick.adapt(_PENDING_ITEMS)
    except Exception:
        pass
    try:
        xbmcplugin.addDirectoryItems(HANDLE, _PENDING_ITEMS, len(_PENDING_ITEMS))
    except Exception:
        # Fall back to per-item add if the batch path fails (very rare).
        for path, item, is_folder in _PENDING_ITEMS:
            try:
                xbmcplugin.addDirectoryItem(HANDLE, path, item, isFolder=is_folder)
            except Exception:
                pass
    _PENDING_ITEMS = []

def _provider_is_rating_proxy(provider):
    provider = provider or {}
    manifest = provider.get('manifest') or {}
    haystack = ' '.join([
        str(provider.get('name') or ''),
        str(provider.get('id') or ''),
        str(provider.get('base_url') or ''),
        str(provider.get('manifest_url') or ''),
        str(manifest.get('name') or ''),
        str(manifest.get('id') or ''),
        str(manifest.get('description') or ''),
    ]).lower()
    return any(h in haystack for h in (
        'easyratingsdb.com', 'easyratingsdb', 'erdb proxy', 'erdb',
        'ratingposterdb.com', 'rating poster', 'ratingposter', 'rpdb'
    ))

def _provider_is_plexio(provider):
    provider = provider or {}
    manifest = provider.get('manifest') or {}
    haystack = ' '.join([
        str(provider.get('name') or ''),
        str(provider.get('id') or ''),
        str(provider.get('base_url') or ''),
        str(provider.get('manifest_url') or ''),
        str(manifest.get('name') or ''),
        str(manifest.get('id') or ''),
        str(manifest.get('description') or ''),
    ]).lower()
    return any(h in haystack for h in ('plexio', 'plexbridge', 'com.stremio.plexio', 'com.stremio.plexbridge', 'sb.dexworld', 'dexbridge'))

def _provider_prefers_native_art(provider):
    provider = provider or {}
    manifest = provider.get('manifest') or {}
    haystack = ' '.join([
        str(provider.get('name') or ''),
        str(provider.get('id') or ''),
        str(provider.get('base_url') or ''),
        str(provider.get('manifest_url') or ''),
        str(manifest.get('name') or ''),
        str(manifest.get('id') or ''),
        str(manifest.get('description') or ''),
    ]).lower()
    # Plex / Emby / Plexio / DexBridge all build poster URLs that include
    # auth tokens or session-bound paths. Kodi's image loader strips query
    # strings, expires the cache aggressively, and chokes on long URLs —
    # so for ANY of these providers we prefer remote (TMDb-based) art.
    return any(h in haystack for h in ('plex', 'plexio', 'emby', 'jellyfin', 'silo', 'dexbridge'))

_ART_URL_KEYS = (
    'poster', 'thumbnail', 'thumb', 'image', 'posterUrl', 'posterURL',
    'imageUrl', 'imageURL', 'thumbUrl', 'thumbURL', 'background', 'fanart',
    'landscape', 'banner', 'backdrop', 'clearlogo', 'logo', 'clearart',
    'parentThumb', 'grandparentThumb', 'art', 'key'
)

def _safe_http_origin(raw):
    """Keep only scheme + host so configured manifest tokens never reach UI."""
    try:
        parsed = urlparse(str(raw or '').strip())
        host = (parsed.netloc or '').split('@')[-1]
        if parsed.scheme.lower() in ('http', 'https') and host:
            return '%s://%s' % (parsed.scheme.lower(), host)
    except Exception:
        pass
    return ''

def _provider_origin(provider):
    provider = provider or {}
    for raw in (provider.get('base_url'), provider.get('manifest_url')):
        origin = _safe_http_origin(raw)
        if origin:
            return origin
    return ''

def _provider_meta_source_id(provider):
    try:
        provider_id = (provider or {}).get('id') or ''
        source_id = (_meta_source.get_meta_source_for(provider_id) if provider_id else 'auto') or 'auto'
        # Plexio auto must mean Plexio/native artwork, not a hidden TMDb/Cinemeta
        # swap. Explicit picks (TMDb Helper / another metadata addon / native)
        # are still honored below by meta_source.override_* and _resolve_meta_art.
        if source_id == 'auto' and _provider_is_plexio(provider):
            return 'native'
        return source_id
    except Exception:
        return 'auto'

def _provider_uses_explicit_meta_art(provider):
    source_id = _provider_meta_source_id(provider)
    return source_id not in ('', 'auto')

def _meta_art_is_strict(meta):
    return str((meta or {}).get('_dexhub_art_strict') or '').strip().lower() in ('1', 'true', 'yes', 'on')

def _meta_source_id_from_meta(meta):
    return str((meta or {}).get('_dexhub_meta_source_id') or '').strip()

def _target_meta_source_id(target_key):
    try:
        return (_meta_source.get_meta_source_for(target_key) if target_key else 'auto') or 'auto'
    except Exception:
        return 'auto'

def _target_meta_source_is_explicit(target_key):
    return _target_meta_source_id(target_key) not in ('', 'auto')

def _is_virtual_meta_target(target_key):
    return str(target_key or '').strip().startswith('virtual.')

def _source_context_requires_exact_meta(source_provider_id):
    sid = str(source_provider_id or '').strip()
    if not sid:
        return False
    if _is_virtual_meta_target(sid):
        return _target_meta_source_is_explicit(sid)
    try:
        provider = store.get_provider(sid)
    except Exception:
        provider = None
    return _provider_uses_explicit_meta_art(provider or {'id': sid})

def _meta_cache_discriminator(source_provider_id=''):
    try:
        source_map = ADDON.getSetting('provider_meta_map') or '{}'
    except Exception:
        source_map = '{}'
    return '|'.join([
        str(source_provider_id or ''),
        str(source_map or '{}'),
        str(ADDON.getSetting('global_meta_source_id') or ''),
        str(ADDON.getSetting('global_meta_source_all') or ''),
        str(ADDON.getSetting('global_poster_source_id') or ''),
        str(ADDON.getSetting('metadata_generation') or ''),
        str(_tmdb_art_db.helper_language() or ''),
        str(poster_source_mode() or ''),
    ])

def _meta_provider_first(providers, source_provider_id=''):
    providers = [p for p in (providers or []) if p]
    sid = str(source_provider_id or '').strip()
    if not sid:
        return providers
    head = []
    tail = []
    seen = set()
    for p in providers:
        pid = str((p or {}).get('id') or '')
        if not pid or pid in seen:
            continue
        seen.add(pid)
        if pid == sid:
            head.append(p)
        else:
            tail.append(p)
    if not head:
        try:
            p = store.get_provider(sid)
        except Exception:
            p = None
        if p:
            head.append(p)
    return head + tail

def _provider_order_for_id_with_context(media_type, canonical_id, source_provider_id=''):
    return _meta_provider_first(_provider_order_for_id(media_type, canonical_id), source_provider_id=source_provider_id)

def _resolve_meta_art(provider, media_type, meta, fallback_art=None, force_remote=False, lazy=False):
    # v3.9.21 wrapper — runs the existing resolver, then applies the user's
    # poster reliability filter (auto/clean/decorated) so decorated overlay
    # URLs from RPDB/BetterPosters/TOP Posters get swapped for direct
    # metahub.space CDN URLs when needed. The wrapper preserves every
    # existing source-priority code path below; it only post-processes
    # the final art dict.
    #
    # v3.9.31 — lazy mode: when `lazy=True`, skip the heavy enrichment
    # passes (TMDB/Fanart cross-lookup, meta_cache deep reads, bucket
    # art priority HTTP-free fallback). Used for items past the visible
    # threshold (#13+) in folder renders. They still get correct
    # poster/fanart from the meta dict itself, just not the cross-source
    # enrichment that costs 5-15ms per item.
    if lazy:
        return _resolve_meta_art_fast(provider, media_type, meta, fallback_art)
    art = _resolve_meta_art_inner(provider, media_type, meta,
                                    fallback_art=fallback_art,
                                    force_remote=force_remote)
    if _meta_art_is_strict(meta):
        return art
    try:
        art = _apply_poster_reliability(art, meta)
    except Exception as exc:
        xbmc.log('[DexHub] poster reliability filter failed: %s' % exc, xbmc.LOGDEBUG)
    # Global artwork policy applies everywhere. A folder-specific policy is
    # applied afterwards and therefore acts as an intentional exception.
    try:
        art = _apply_global_art_priority(art, media_type, meta, provider)
    except Exception as exc:
        xbmc.log('[DexHub] global art priority failed: %s' % exc, xbmc.LOGDEBUG)
    try:
        art = _apply_bucket_art_priority(art, media_type, meta, provider)
    except Exception as exc:
        xbmc.log('[DexHub] bucket art priority failed: %s' % exc, xbmc.LOGDEBUG)
    try:
        art = _better_posters.apply(
            art, (extract_ids(meta or {}) or {}).get('imdb_id') or '',
            media_type, ADDON)
    except Exception as exc:
        xbmc.log('[DexHub] BetterPosters URL pass failed: %s' % exc, xbmc.LOGDEBUG)
    return art

def _resolve_meta_art_fast(provider, media_type, meta, fallback_art=None):
    """v3.9.31 — minimal art resolution for items past the visible
    threshold in a folder render.

    Skipped vs full path:
      - TMDB enrichment (HTTP)
      - Fanart.tv enrichment (HTTP)
      - meta_cache cross-provider lookups
      - bucket art priority resolution
      - meta_source override negotiation

    Kept:
      - poster reliability filter (cheap regex, prevents decorated URL leaks)
      - poster_proxy wrapping (preserves the local CDN handle)

    The trade-off is calibrated: most catalog responses already carry a
    poster URL in meta.poster. Skipping enrichment loses the "promoted"
    Fanart.tv hi-res poster, but for the 60+ items past the visible
    fold the user will scroll past most without ever seeing them.
    Items that DO come into view via scroll keep this lazy art (no
    container refresh trigger), which is an explicit trade-off — the
    speed gain is large enough to justify it.
    """
    fb = fallback_art or {}
    poster = (meta or {}).get('poster') or fb.get('poster') or fb.get('thumb') or ''
    fanart = ((meta or {}).get('background')
              or (meta or {}).get('fanart')
              or fb.get('fanart') or '')
    # v5.10.97: never the provider's logo (see _without_title_logo)
    logo   = (meta or {}).get('clearlogo') or (meta or {}).get('logo') or ''
    if not logo and _meta_art_is_strict(meta):
        # v5.10.302: Like Nuvio: no logo where Nuvio has none (its title text)
        try:
            from .meta_policy import nuvio_parity as _nv_parity
            if _nv_parity():
                logo = None
        except Exception:
            pass
    if logo is None:
        logo = ''
    elif not logo:
        # v5.10.297: collections and Nuvio rows take this path; the title's
        # logo from TMDb Helper's local art database (no network)
        try:
            _ids = extract_ids(meta or {})
            if _ids.get('tmdb_id') or _ids.get('imdb_id'):
                logo = (_tmdb_art_db.get_art_bundle_from_db(
                    tmdb_id=_ids.get('tmdb_id') or '',
                    media_type='tv' if str(media_type or '').lower() in ('series', 'tv', 'show', 'anime') else 'movie',
                    imdb_id=_ids.get('imdb_id') or '') or {}).get('clearlogo') or ''
        except Exception:
            logo = ''
    art = {
        'poster':   poster,
        'fanart':   fanart,
        'thumb':    poster,
        'icon':     poster,
        'banner':   fanart,
        # v5.10.302: the Nuvio profile's landscape pattern when it has one
        'landscape': ((meta or {}).get('landscape') if ((meta or {}).get('_nuvio_custom_poster') and (meta or {}).get('landscape')) else fanart),
        'clearlogo': logo,
    }
    if logo:
        art['logo'] = logo
        art['tvshow.clearlogo'] = logo
    if not _meta_art_is_strict(meta):
        try:
            art = _apply_poster_reliability(art, meta)
        except Exception:
            pass
    if _meta_art_is_strict(meta):
        return art
    try:
        art = _better_posters.apply(
            art, (extract_ids(meta or {}) or {}).get('imdb_id') or '',
            media_type, ADDON)
    except Exception:
        pass
    return art

def _art_slot_targets():
    return {
        'poster': ['poster', 'thumb', 'icon', 'tvshow.poster', 'season.poster'],
        'background': ['fanart'],
        'landscape': ['landscape'],
        'banner': ['banner'],
        'clearlogo': ['clearlogo', 'logo', 'tvshow.clearlogo'],
        'clearart': ['clearart', 'tvshow.clearart'],
    }

def _apply_global_art_priority(art, media_type, meta, current_provider):
    if _meta_art_is_strict(meta):
        return art
    try:
        from . import meta_source as _ms
    except Exception:
        return art
    if _ms.art_configuration_mode() != 'unified':
        return art
    out = None
    meta_id = (meta or {}).get('id') or (meta or {}).get('imdb_id') or ''
    for art_type, slot_keys in _art_slot_targets().items():
        priority = _ms.get_global_art_priority(art_type)
        if not priority:
            continue
        chosen_url = _pick_art_by_priority(
            art_type, priority, media_type, meta_id, meta, current_provider,
        )
        if not chosen_url:
            continue
        if out is None:
            out = dict(art)
        for key in slot_keys:
            out[key] = chosen_url
    return out if out is not None else art

def _apply_bucket_art_priority(art, media_type, meta, current_provider):
    """Walk the configured per-bucket priority list for each art type
    (poster, background, clearlogo) and replace the slot if a higher-
    priority provider has the art available.

    Reads the active bucket from the Window property
    ``dexhub.render_bucket`` set by _hub_render_media_rows().
    """
    if _meta_art_is_strict(meta):
        return art
    try:
        bucket = xbmcgui.Window(WINDOW_ID).getProperty('dexhub.render_bucket') or ''
    except Exception:
        bucket = ''
    if not bucket:
        return art       # no bucket context = not in a folder render → no-op
    try:
        from . import meta_source as _ms
    except Exception:
        return art
    if _ms.art_configuration_mode() != 'custom':
        return art

    # Map our internal art-type names to the keys we set on Kodi ListItems.
    # Multiple keys may correspond to one art type (poster has 5-6 mirrors).
    art_slot_targets = _art_slot_targets()
    # For each art type with a configured priority list, walk it.
    out = None
    meta_id = (meta or {}).get('id') or (meta or {}).get('imdb_id') or ''

    for art_type, slot_keys in art_slot_targets.items():
        priority = _ms.get_bucket_art_priority(bucket, art_type)
        if not priority:
            continue
        chosen_url = _pick_art_by_priority(
            art_type, priority, media_type, meta_id, meta, current_provider,
        )
        if not chosen_url:
            continue
        # Lazy-init the output dict the first time we actually change something
        # — keeps the no-config no-op case allocation-free.
        if out is None:
            out = dict(art)
        for k in slot_keys:
            out[k] = chosen_url
    return out if out is not None else art

def _pick_art_by_priority(art_type, priority_pids, media_type, meta_id, meta, current_provider):
    """For the given art_type, try each provider in priority order until
    one yields a usable URL. Returns '' when nothing matches.

    Resolution order per provider:
      1) The meta we already have on hand (cheapest — zero HTTP cost)
         IF it came from this provider.
      2) The meta_cache for this provider — single SQLite lookup.
      3) Skipped if neither has art (no synchronous HTTP fetch on
         render — we'd be introducing 5-10 round trips per row).

    We accept the trade-off that a provider higher in priority that
    hasn't been fetched yet will silently miss. The bucket prefetch +
    catalog sync paths warm the cache for pinned providers, so for the
    user's actually-configured priority list this is rarely a miss.
    """
    # Map our art_type to the field name in a Stremio meta dict.
    field_map = {
        'poster': 'poster',
        'background': 'background',
        'landscape': 'landscape',
        'banner': 'banner',
        'clearlogo': 'logo',
        'clearart': 'clearart',
    }
    field = field_map.get(art_type)
    if not field:
        return ''

    current_pid = (current_provider or {}).get('id') or ''

    for pid in priority_pids:
        if not pid:
            continue

        # Built-in sources are valid artwork providers too.
        if pid == 'native':
            native_field = {
                'poster': 'poster', 'background': 'background',
                'landscape': 'landscape', 'banner': 'banner',
                'clearlogo': 'clearlogo', 'clearart': 'clearart',
            }.get(art_type, field)
            value = str((meta or {}).get(native_field) or '').strip()
            if not value and art_type == 'background':
                value = str((meta or {}).get('fanart') or '').strip()
            if not value and art_type == 'clearlogo':
                value = str((meta or {}).get('logo') or '').strip()
            if value:
                return value
            continue
        if pid == 'tmdb_helper':
            try:
                from . import meta_source as _ms
                ids = _ms.extract_ids(meta or {})
                helper_meta = _ms._fetch_from_tmdb_helper(ids, meta or {}, media_type) or {}
                aliases = {
                    'poster': ('poster', 'thumbnail', 'thumb'),
                    'background': ('background', 'fanart'),
                    'landscape': ('landscape', 'background', 'fanart'),
                    'banner': ('banner', 'landscape', 'background'),
                    'clearlogo': ('clearlogo', 'logo'),
                    'clearart': ('clearart',),
                }.get(art_type, (field,))
                for alias in aliases:
                    value = str(helper_meta.get(alias) or '').strip()
                    if value:
                        return value
            except Exception:
                pass
            continue

        # ─── Tier 1: meta we already have, if it's from this provider ───
        if pid == current_pid and isinstance(meta, dict):
            url = str(meta.get(field) or '').strip()
            if url:
                return url

        # ─── Tier 2: meta_cache lookup for this provider ───
        try:
            from . import meta_cache as _mc
            cached = _mc.get_one(media_type, pid, meta_id) if meta_id else None
            if cached and isinstance(cached, dict):
                url = str(cached.get(field) or '').strip()
                if url:
                    return url
        except Exception:
            pass

    return ''

def _resolve_meta_art_inner(provider, media_type, meta, fallback_art=None, force_remote=False):
    # If the user explicitly selected a metadata source, the artwork resolver
    # must NOT re-enrich from TMDb/direct afterwards. The meta object reaching
    # this function has already been replaced by meta_source.override_*; render
    # its own artwork exactly as-is. This is what makes "Plexio → Cinemeta",
    # "Plexio → Trakt", or "Plexio → TMDb Helper" affect posters 100%.
    meta_source_id = _meta_source_id_from_meta(meta)
    if _meta_art_is_strict(meta) or (meta_source_id and meta_source_id not in ('auto', 'native')):
        # Strict explicit source: the poster/thumb/icon must come only from the
        # selected metadata payload, including its own background and logo.
        return native_meta_art(meta, media_type, fallback_art={})
    source_id = _provider_meta_source_id(provider)
    if source_id == 'native':
        if _provider_is_plexio(provider):
            return composite_style_meta_art(meta, media_type, fallback_art=fallback_art)
        return native_meta_art(meta, media_type, fallback_art=fallback_art)
    if source_id not in ('', 'auto'):
        return native_meta_art(meta, media_type, fallback_art={})

    if _provider_is_rating_proxy(provider):
        native = native_meta_art(meta, media_type, fallback_art=fallback_art)
        enriched = enrich_meta_art(meta, media_type, fallback_art=fallback_art)
        # ERDB/RPDB must own the vertical poster, while the backdrop should not
        # be replaced by the vertical overlay poster when a better fanart exists.
        for key in ('poster', 'thumb', 'icon', 'thumbnail', 'cover', 'image', 'tvshow.poster', 'season.poster', 'tvshow.thumb'):
            if native.get(key):
                enriched[key] = native.get(key)
        if native.get('clearlogo'):
            for key in ('clearlogo', 'logo', 'tvshow.clearlogo', 'clearart'):
                if native.get(key):
                    enriched[key] = native.get(key)
        has_native_backdrop = any((meta or {}).get(k) for k in ('background', 'fanart', 'backdrop', 'landscape'))
        if has_native_backdrop:
            for key in ('fanart', 'landscape', 'banner'):
                if native.get(key):
                    enriched[key] = native.get(key)
        return enriched

    if force_remote:
        return enrich_meta_art(meta, media_type, fallback_art=fallback_art)
    # Plexio already returns Stremio-ready poster/background URLs from the
    # configured manifest/catalog/meta route. Treat it like Stremio does and
    # render the addon's native artwork in auto mode; otherwise Kodi may swap
    # to TMDb/Helper or leave the tokenized Plex image unwrapped.
    # However, when the poster is NOT an overlay/composite URL (e.g. plain
    # TMDb poster from catalog), use hybrid art so fanart/clearlogo can still
    # be enriched from remote sources.
    if _provider_is_plexio(provider):
        # DPlex/Composite visual behavior: keep the active metadata poster,
        # but fill clearlogo/background from item-native/TMDb Helper artwork.
        return composite_style_meta_art(meta, media_type, fallback_art=fallback_art)
    # Preserve native Plex/Plexio/Emby posters when the user selected
    # "محلي فقط". Their local posters often carry collection/status overlays
    # that disappear when we swap to TMDb art. Tokenized URLs are already
    # wrapped with image:// in native_meta_art(), so they can load reliably.
    if _provider_prefers_native_art(provider):
        if posters_prefer_local():
            return native_meta_art(meta, media_type, fallback_art=fallback_art)
        return enrich_meta_art(meta, media_type, fallback_art=fallback_art)
    if posters_prefer_local():
        return hybrid_meta_art(meta, media_type, fallback_art=fallback_art)
    return enrich_meta_art(meta, media_type, fallback_art=fallback_art)

def _prefer_item_art(art, meta, media_type='movie', fallback_art=None):
    """Merge item-native artwork without breaking the selected art source.

    Remote/TMDb/Trakt art wins when local posters are not preferred; native
    provider art then only fills missing fields. When local posters are enabled,
    native Plex/Emby/Plexio art may override.
    """
    if _meta_art_is_strict(meta):
        merged = dict(art or {})
        if merged.get('clearlogo'):
            merged['logo'] = merged.get('clearlogo')
            merged['tvshow.clearlogo'] = merged.get('clearlogo')
            merged['clearart'] = merged.get('clearlogo')
        return merged
    merged = dict(art or {})
    try:
        native = native_meta_art(meta or {}, media_type, fallback_art=fallback_art or {}) or {}
    except Exception:
        native = {}
    prefer_native = posters_prefer_local()
    for key in ('poster', 'thumb', 'icon', 'fanart', 'landscape', 'banner', 'clearlogo', 'logo', 'tvshow.clearlogo', 'clearart'):
        value = native.get(key)
        if not value:
            continue
        if prefer_native or not merged.get(key):
            merged[key] = value
    if merged.get('clearlogo'):
        merged['logo'] = merged.get('clearlogo')
        merged['tvshow.clearlogo'] = merged.get('clearlogo')
        merged['clearart'] = merged.get('clearlogo')
    if merged.get('poster') and not merged.get('fanart'):
        merged['fanart'] = merged.get('poster')
    if merged.get('fanart') and not merged.get('landscape'):
        merged['landscape'] = merged.get('fanart')
    return merged

def _item_fallback_art(provider=None, media_type='movie', catalog=None, name=''):
    provider = provider or {}
    manifest = provider.get('manifest') or {}
    pname = provider.get('name') or manifest.get('name') or 'Provider'
    base_art = provider_art(pname, manifest, base_url=provider.get('base_url') or '')
    # Use the addon/provider poster for catalog items when item art is missing.
    # Category icons like 4K/search are fine for catalog folders, but not for movie/series posters.
    if catalog:
        cat_art = catalog_art(name or catalog.get('name') or catalog.get('id') or media_type, media_type, manifest, catalog)
        merged = dict(base_art)
        # Keep fanart/background hints from the catalog when available, but poster/icon from provider.
        for key in ('fanart', 'landscape', 'banner'):
            if cat_art.get(key):
                merged[key] = cat_art.get(key)
        return _without_title_logo(merged)
    return _without_title_logo(base_art)


def _without_title_logo(art):
    """v5.10.97: an item never inherits its add-on's logo as its title logo.

    Fallback art stands in for a movie or show that has none of its own; the
    provider's logo in the clearlogo slot made every such title (and the
    source search screen opened for it) show the add-on's logo instead of
    the title's own logo or name.
    """
    art = dict(art or {})
    for key in ('clearlogo', 'tvshow.clearlogo', 'logo', 'clearart'):
        art.pop(key, None)
    return art

def _content_background(art=None, fallback=None):
    art = art or {}
    fallback = fallback or {}
    return (
        art.get('fanart') or art.get('landscape') or art.get('banner') or art.get('poster') or art.get('thumb') or
        fallback.get('fanart') or fallback.get('landscape') or fallback.get('poster') or fallback.get('thumb') or
        addon_fanart()
    )

def _bucket_meta_map_path():
    return os.path.join(_profile_path(), 'bucket_meta_map.json')

def _load_bucket_meta_map():
    try:
        with xbmcvfs.File(_bucket_meta_map_path(), 'r') as fh:
            data = fh.read()
        return json.loads(data) if data else {}
    except Exception:
        return {}

def get_bucket_meta_source(bucket):
    """Return the meta source override for a bucket, or empty string
    if no override is set (caller should fall back to provider-level
    or global default)."""
    if not bucket:
        return ''
    return (_load_bucket_meta_map() or {}).get(bucket, '')

_ACTIVE_BUCKET_TLS = threading.local()

def _get_active_bucket():
    return getattr(_ACTIVE_BUCKET_TLS, 'bucket', '') or ''

_AR_DIACRITICS = re.compile('[\u064B-\u065F\u0670\u0640]')

_AR_DIGITS = {}

for _i in range(10):
    _AR_DIGITS[chr(0x0660 + _i)] = str(_i)   # Arabic-Indic
    _AR_DIGITS[chr(0x06F0 + _i)] = str(_i)   # Extended Arabic-Indic

def _meta_rating_value(meta):
    meta = meta or {}
    for key in ('imdbRating', 'rating', 'voteAverage', 'score'):
        value = meta.get(key)
        try:
            if value not in (None, ''):
                return float(str(value).replace(',', '.'))
        except Exception:
            continue
    return 0.0

_PLEX_SERVERS_MEMO = {'at': 0.0, 'servers': None}

_PLEX_SERVERS_MEMO_TTL = 300.0

def _plex_servers_budgeted(budget_seconds=2.5, down_memo_seconds=90.0):
    """plex_client.servers() under a hard wall-clock budget, with a down-memo.

    v3.9.241 (kodi.log 2026-07-14): with the Plex box unreachable,
    servers() + servers(force=True) burned ~60s EACH against dead endpoints —
    121s ON THE DISPATCH THREAD before the source picker could appear. The
    user kept pressing resume while waiting, and every press paid the same
    121s and then opened ITS OWN picker: the stacked-dialogs symptom.

    The fetch now runs in a worker joined for `budget_seconds`; on timeout or
    error the server is memoised as down for `down_memo_seconds`, so the NEXT
    press skips Plex instantly instead of re-paying. The worker communicates
    through a private dict — it never touches shared lists after the join, so
    a late finisher cannot race the picker build. Success clears the memo.

    v5.10.15: a SUCCESSFUL discovery is now memoised too. The kodi.log for
    5.10.14 shows this call costing 3.19s on the first search after boot and
    ~0.19s afterwards — it runs before the loading screen is drawn, so the
    user stares at a black screen for its whole duration. The server list is
    stable for minutes at a time, so a 5-minute positive memo removes that
    cost from every search but the first. The budget also drops from 6s to
    2.5s: a LAN Plex server that has not answered in 2.5s is not going to make
    this search useful, and its own target still gets a full try inside the
    scan where it belongs.
    """
    now = time.time()
    memo_at = float(_PLEX_SERVERS_MEMO.get('at') or 0.0)
    memo_servers = _PLEX_SERVERS_MEMO.get('servers')
    if memo_servers is not None and (now - memo_at) < _PLEX_SERVERS_MEMO_TTL:
        # v5.10.198: an account linked or removed in another invocation
        # since this memo (server_accounts) is not answered from it
        from . import server_accounts as _accounts
        if _accounts.stamp() <= memo_at:
            return list(memo_servers)

    try:
        down_until = float(xbmcgui.Window(10000).getProperty('dexhub.plex.down_until') or 0.0)
    except Exception:
        down_until = 0.0
    if now < down_until:
        xbmc.log('[DexHub] Plex Native targets skipped: marked down for %.0fs more'
                 % (down_until - now), xbmc.LOGINFO)
        return []

    out = {}

    def _worker():
        try:
            # v5.10.104: the caller stops waiting after the budget; the worker
            # itself ends within a few seconds too, so it never outlives the
            # invocation by more than that (Kodi waits for every thread)
            with plex_client.deadline(max(6.0, budget_seconds * 2)):
                srv = plex_client.servers()
                if not srv:
                    srv = plex_client.servers(force=True)
            out['servers'] = srv or []
        except Exception as exc:
            out['exc'] = exc

    try:
        t = threading.Thread(
            target=_worker, name='DexHubPlexServers', daemon=True)
        t.start()
    except RuntimeError as exc:
        xbmc.log('[DexHub] Plex discovery worker unavailable: %s' % exc,
                 xbmc.LOGWARNING)
        try:
            xbmcgui.Window(10000).setProperty(
                'dexhub.plex.down_until',
                str(time.time() + down_memo_seconds),
            )
        except Exception:
            pass
        return []
    t.join(budget_seconds)
    if t.is_alive() or out.get('exc'):
        reason = out.get('exc') or ('no reply within %.0fs' % budget_seconds)
        xbmc.log('[DexHub] Plex Native target discovery failed: %s' % reason,
                 xbmc.LOGWARNING)
        try:
            xbmcgui.Window(10000).setProperty(
                'dexhub.plex.down_until', str(time.time() + down_memo_seconds))
        except Exception:
            pass
        return []
    try:
        xbmcgui.Window(10000).setProperty('dexhub.plex.down_until', '')
    except Exception:
        pass
    _servers = out.get('servers') or []
    # Positive memo: only a successful discovery is cached, so a transient
    # failure still retries on the next search instead of being remembered.
    _PLEX_SERVERS_MEMO['servers'] = list(_servers)
    _PLEX_SERVERS_MEMO['at'] = time.time()
    return _servers

SERVER_BACKENDS = ('plex', 'emby', 'silo', 'jellyfin')

_ID_NAMESPACES = ('imdb', 'tmdb', 'tvdb', 'kitsu', 'mal', 'anilist', 'anidb', 'tvmaze')

_ID_FIELD_MAP = {
    'imdb': 'imdb', 'imdbid': 'imdb', 'imdb_id': 'imdb',
    'tmdb': 'tmdb', 'tmdbid': 'tmdb', 'tmdb_id': 'tmdb',
    'moviedb_id': 'tmdb', 'themoviedb_id': 'tmdb',
    'tvdb': 'tvdb', 'tvdbid': 'tvdb', 'tvdb_id': 'tvdb', 'thetvdb_id': 'tvdb',
    'kitsu': 'kitsu', 'kitsuid': 'kitsu', 'kitsu_id': 'kitsu',
    'mal': 'mal', 'malid': 'mal', 'mal_id': 'mal', 'myanimelist_id': 'mal',
    'anilist': 'anilist', 'anilistid': 'anilist', 'anilist_id': 'anilist',
    'anidb': 'anidb', 'anidbid': 'anidb', 'anidb_id': 'anidb',
    'tvmaze': 'tvmaze', 'tvmazeid': 'tvmaze', 'tvmaze_id': 'tvmaze',
}

def _setting(key, default=''):
    """Read one addon setting as text.

    v4.8.6: this helper was USED in two places and never defined —
    `sync_options_action` (added in 4.8.3) and the cinematic-search hand-off
    in the TMDb search renderer. The first crashed the whole dispatcher with
    "name '_setting' is not defined" the moment the Sync mode and timing
    entry was opened, which is why that screen would not open at all; the
    second sat inside a broad `except`, so the cinematic search window had
    been silently failing to open ever since.
    """
    try:
        return ADDON.getSetting(key) or default
    except Exception:
        return default

from . import stream_facts as _sf   # noqa: E402

_STREAM_TEXT_FIELDS = _sf._STREAM_TEXT_FIELDS

_STREAM_HINT_TEXT_FIELDS = _sf._STREAM_HINT_TEXT_FIELDS

_FORMATTER_LINE_RE = _sf._FORMATTER_LINE_RE

_FORMATTER_SOURCE_PART_RE = _sf._FORMATTER_SOURCE_PART_RE

_iter_stream_values = _sf._iter_stream_values

_collect_stream_texts = _sf._collect_stream_texts

_extract_group = _sf._extract_group

_extract_video_bits = _sf._extract_video_bits

_extract_audio_bits = _sf._extract_audio_bits

_parse_formatter_fields = _sf._parse_formatter_fields

_formatter_fact_list = _sf._formatter_fact_list

_batch_replace = _sf._batch_replace

_regional_flag_to_code = _sf._regional_flag_to_code

_clean_stream_text = _sf._clean_stream_text

_normalize_ascii = _sf._normalize_ascii

from . import search_match as _search_match   # noqa: E402

_search_norm = _search_match.norm

_edit_distance_le = _search_match.edit_distance_le

_fuzzy_token_eq = _search_match.fuzzy_token_eq

_search_match_score = _search_match.match_score

_HOME_PREFETCH_COOLDOWN = 600.0   # 10 minutes — matches catalog_cache_ttl

_RECOMMENDED_SOURCES = [
    {
        'name': 'Cinemeta (الميتاداتا الأساسية)',
        'manifest': 'https://v3-cinemeta.strem.io/manifest.json',
        'why': 'يلزم لكل تنزيل آخر — يوفّر بيانات الأفلام والمسلسلات (poster, plot, IMDb)',
        'configure_url': '',
    },
    {
        'name': 'AIOMetadata (ميتاداتا متقدمة)',
        'manifest': '',  # per-user manifest — must be configured first
        'why': 'ميتاداتا غنية من TMDB/TVDB/MAL/Fanart مع كتالوجات قابلة للتخصيص',
        'configure_url': 'https://aiometadata.elfhosted.com/configure',
    },
    {
        'name': 'OpenSubtitles v3',
        'manifest': 'https://opensubtitles-v3.strem.io/manifest.json',
        'why': 'إضافة ترجمات مفتوحة بآلاف اللغات',
        'configure_url': '',
    },
    {
        'name': 'DexWorld Plexio',
        'manifest': '',
        'why': 'Plex server catalogs, Continue Watching, Next Up, streams and external subtitles — السيرفر الخاص بك عبر Plexio',
        'configure_url': 'https://plexio.dexworld.cc/',
    },
    {
        'name': 'DexWorld StreamBridge / Emby',
        'manifest': '',
        'why': 'Emby server catalogs, Continue Watching, Next Up, streams and external subtitles — السيرفر الخاص بك عبر StreamBridge',
        'configure_url': 'https://sb.dexworld.cc/',
    },
    {
        'name': 'DexWorld IPTV',
        'manifest': '',
        'why': 'IPTV for Stremio and Kodi — قوائم بث مباشر عبر DexWorld',
        'configure_url': 'https://dexworld.cc/',
    },
    {
        'name': 'DexWorld Subtitles',
        'manifest': '',
        'why': 'External subtitles for Kodi and Stremio — ترجمات خارجية عبر DexWorld',
        'configure_url': 'https://dexworld.cc/subtitles/stremio/configure',
    },
    {
        'name': 'WatchHub (روابط مجانية ومدفوعة)',
        'manifest': 'https://watchhub.strem.io/manifest.json',
        'why': 'يجمع روابط من Netflix/Hulu/Prime وغيرها',
        'configure_url': '',
    },
]

PERFORMANCE_PRESET = (
    ('lightweight_mode',   'true'),
    ('catalog_cache_ttl',  '1800'),
    ('meta_cache_ttl',     '14400'),
)

RECOMMENDED_PRESET = (
    ('quality_profile',    'Balanced (recommended)'),
    ('lightweight_mode',   'true'),
    ('catalog_cache_ttl',  '1800'),
    ('meta_cache_ttl',     '14400'),
    ('bypass_all_filters', 'false'),  # ensure the new bypass is OFF in Recommended
)

_DEXWORLD_MANIFEST_IDS = ('org.dexsubtitles.aggregator', 'org.dexworld.v50.alpha')

def _plex_error(exc):
    """Show a safe Plex error without ever exposing its auth token."""
    try:
        xbmc.log('[DexHub] Plex: %s' % exc, xbmc.LOGWARNING)
    except Exception:
        pass
    error(str(exc) or 'تعذر الاتصال بـ Plex')

def _plex_server(server_id):
    server = plex_client.server_by_id(server_id)
    if not server:
        raise plex_client.PlexError('لم يعد هذا السيرفر متاحاً. حدّث قائمة Plex ثم أعد المحاولة.')
    return server

_ART_WARM_SEEN = set()

_ART_WARM_LOCK = threading.Lock()

def _warm_server_art(tmdb_id, imdb_id, media_type, title, year):
    """Resolve TMDb art in the background so the NEXT render is a cache hit."""
    key = '%s|%s|%s' % (media_type, tmdb_id, imdb_id)
    with _ART_WARM_LOCK:
        if key in _ART_WARM_SEEN or len(_ART_WARM_SEEN) > 400:
            return
        _ART_WARM_SEEN.add(key)

    def _run():
        try:
            _tmdb_direct.art_for(tmdb_id=tmdb_id, imdb_id=imdb_id,
                                 media_type=media_type, title=title, year=year)
        except Exception:
            pass

    _submit_optional(_run, key='art:%s' % key)

def _server_meta_source(backend):
    """Resolve the meta-source policy for a Plex/Emby server row.

    The server backends are treated as first-class meta targets ('plex_server' /
    'emby_server'), so they obey the SAME policy as everything else:

        per-server override  ->  global `default_meta_source`

    'native' means "keep the server's own artwork" — which is what you want when
    a library has custom posters, overlays (4K/HDR/Atmos badges), or bespoke art
    that TMDb simply does not have.
    """
    target = 'emby_server' if backend in ('emby', 'jellyfin') else 'plex_server'
    try:
        return (_meta_source.get_meta_source_for(target) or 'auto')
    except Exception:
        return 'auto'

def _server_tmdb_art(item, fallback, backend='plex'):
    """Resolve Plex/Emby row art according to the meta-source policy.

    Why (v3.9.232): server art means one AUTHENTICATED request per tile against
    the user's own — often remote — box. That is slow, and nothing else in Kodi
    can reuse it. TMDb art is a canonical image.tmdb.org URL, byte-identical to
    what TMDb Helper requests, so Kodi's TEXTURE CACHE is shared: titles TMDb
    Helper has already drawn paint instantly here, and posters are w500 (~70 KB)
    instead of a full-size server transcode.

    v3.9.234: this now honours `default_meta_source` (and a per-server override)
    instead of a separate boolean, so picking "TMDb Helper" once applies to the
    WHOLE addon — Stremio catalogs and Plex/Emby libraries alike. Choose
    'native' for a server whose posters carry overlays you want to keep.

    This never blocks the listing: only CACHED art is used on the render path;
    on a miss the server art is kept for this pass and TMDb is warmed in the
    background so the next visit is instant.
    """
    source_id = _server_meta_source(backend)
    # 'native' = the server's own art wins (custom posters / overlays / badges).
    if source_id == 'native':
        return fallback
    # Legacy escape hatch: the old boolean still force-disables the TMDb path.
    if not _setting_bool('server_art_from_tmdb', True):
        return fallback

    ids = item.get('ids') or {}
    tmdb_id = str(ids.get('tmdb_id') or '').strip()
    imdb_id = str(ids.get('imdb_id') or '').strip()
    if not tmdb_id and not imdb_id:
        return fallback

    media = item.get('media_type') or 'movie'
    if media in ('season', 'episode'):
        # v5.10.107: a season's or an episode's own ids (Plex and Emby give
        # them their own) name no show on TMDb: looked up as a show they
        # brought another show's art. They keep the server's own art.
        return fallback
    # Seasons/episodes inherit the SHOW poster: TMDb per-episode stills are not
    # what these rows want, and the show poster is what the user recognises.
    mt = 'tv' if media in ('show', 'season', 'episode') else 'movie'
    _title = item.get('raw_title') or item.get('title') or ''
    _year = item.get('year') or ''
    # v5.10.198: the server first (Settings, Metadata: Servers' metadata):
    # its own poster, backdrop and logo stay, TMDb fills only what it lacks;
    # a title with all three is not looked up at all
    from .meta_policy import server_first as _server_first
    keep = _server_first()
    if keep and all((fallback or {}).get(key) for key in ('poster', 'fanart', 'clearlogo')):
        return fallback

    # TIER 1 — TMDb Helper's OWN SQLite cache (ItemDetails.db), opened read-only.
    # This is the lightest possible source: no network, no API key, no second
    # copy of the data. Anything TMDb Helper has already browsed is served from
    # its own DB, and because the URLs it stores rebuild to the exact same
    # image.tmdb.org/t/p/w500 paths, Kodi's texture cache is shared too — those
    # posters are usually ALREADY on disk and paint with no download at all.
    bundle = {}
    try:
        bundle = _tmdb_art_db.get_art_bundle_from_db(
            tmdb_id=tmdb_id, media_type=mt, imdb_id=imdb_id,
            title=_title, year=_year) or {}
    except Exception:
        bundle = {}

    # TIER 2 — Dex Hub's own TMDb cache, cached-only (never blocks the listing).
    # This is a GAP-FILLER, not a contradiction of a 'tmdb_helper' choice: both
    # tiers resolve to identical image.tmdb.org URLs, so a title TMDb Helper has
    # not browsed yet still gets TMDb art instead of falling back to a heavy
    # server transcode. Only 'native' keeps the server's own artwork.
    if not bundle.get('poster'):
        try:
            bundle = _tmdb_direct.art_cached_only(
                tmdb_id=tmdb_id, imdb_id=imdb_id, media_type=mt,
                title=_title, year=_year) or {}
        except Exception:
            bundle = {}

    if keep and (bundle.get('poster') or bundle.get('fanart') or bundle.get('clearlogo')):
        out = dict(fallback or {})
        if bundle.get('poster') and not out.get('poster'):
            out['poster'] = out['thumb'] = out['icon'] = bundle['poster']
        if bundle.get('fanart') and not out.get('fanart'):
            out['fanart'] = bundle['fanart']
            if not out.get('landscape') or out.get('landscape') in (out.get('poster'), out.get('thumb')):
                out['landscape'] = bundle['fanart']
        if bundle.get('clearlogo') and not out.get('clearlogo'):
            out['clearlogo'] = bundle['clearlogo']
        if not all(out.get(key) for key in ('poster', 'fanart', 'clearlogo')):
            _warm_server_art(tmdb_id, imdb_id, mt, _title, _year)
        return out
    if bundle.get('poster') and not keep:
        out = dict(fallback or {})
        out['poster'] = bundle['poster']
        out['thumb'] = bundle['poster']
        out['icon'] = bundle['poster']
        if bundle.get('fanart'):
            out['fanart'] = bundle['fanart']
            out['landscape'] = bundle['fanart']
        if bundle.get('clearlogo'):
            out['clearlogo'] = bundle['clearlogo']
        return out

    # Both cached tiers missed: keep the server art for THIS render (never
    # block a listing) and warm Dex Hub's TMDb cache off-thread so the next
    # visit is instant. TMDb Helper's DB fills itself as the user browses it.
    _warm_server_art(tmdb_id, imdb_id, mt, _title, _year)
    return fallback

def _plex_item_art(item):
    # v5.10.82, after DPlex: posters fitted by the server (720 box, JPEG),
    # backdrops capped at 1080p, and Plex's own clearLogo, with
    # tvshow.clearlogo for episodes so Arctic Fuse 3 shows the show's logo.
    poster = plex_client.poster_url(item, item.get('thumb') or item.get('parent_thumb') or '', 720, 720)
    fanart = plex_client.poster_url(item, item.get('art') or item.get('thumb') or '', 1920, 1080)
    clearlogo = plex_client.artwork_url(item, item.get('clear_logo') or '')
    fallback = {'poster': poster, 'thumb': poster, 'fanart': fanart, 'landscape': fanart}
    if clearlogo:
        fallback['clearlogo'] = clearlogo
    art = _server_tmdb_art(item, fallback, backend='plex')
    if clearlogo and isinstance(art, dict):
        if not art.get('clearlogo'):
            art = dict(art, clearlogo=clearlogo)
        if item.get('media_type') == 'episode' and not art.get('tvshow.clearlogo'):
            art = dict(art, **{'tvshow.clearlogo': art.get('clearlogo') or clearlogo})
    inherit = item.get('_show_art') if isinstance(item.get('_show_art'), dict) else None
    if inherit and isinstance(art, dict) and item.get('media_type') in ('season', 'episode'):
        # v5.10.107: a show's seasons and episodes carry its logo, poster and
        # backdrop, so a skin's season and episode views show them
        art = dict(art)
        logo = inherit.get('clearlogo') or ''
        if logo:
            art.setdefault('tvshow.clearlogo', logo)
            if not art.get('clearlogo'):
                art['clearlogo'] = logo
        if inherit.get('poster'):
            art.setdefault('tvshow.poster', inherit['poster'])
        if inherit.get('fanart'):
            art.setdefault('tvshow.fanart', inherit['fanart'])
            if not art.get('fanart'):
                art['fanart'] = inherit['fanart']
    return art

def _fill_art(art, more):
    """``art`` with the keys it lacks taken from ``more``."""
    out = dict(more or {})
    out.update(dict((k, v) for k, v in (art or {}).items() if v))
    return out


def _server_open_art(item, backend, server, ui_seed_key='', show_ids=None, show_item=None,
                     network=True):
    """(poster, fanart, clearlogo) of a server title being opened (v5.10.107).

    The Home's own art first (what its page showed, handed over by a cache
    key, so no server address or token travels in the plugin URL), then the
    server's (the same as the title's library row: its poster, backdrop and
    clear logo, or TMDb's cached art where the meta-source policy prefers
    it), then TMDb's for what is still missing: a logo or a poster the server
    lacks, looked up by the title's ids, cached first and, with ``network``
    (the sources window, not a direct play that would wait for it), one short
    request at most. A season or an episode is looked up by its show's ids
    only: Plex gives them ids of their own, which name no show on TMDb.
    v5.10.108: ``network='async'`` asks TMDb without waiting for the answer
    (it is cached for the next time): the sources window opens at once.
    """
    seed = _ui_seed_from_route(ui_seed_key=ui_seed_key) if ui_seed_key else {}
    poster = str(seed.get('ui_poster') or '')
    fanart = str(seed.get('ui_fanart') or '')
    logo = str(seed.get('ui_clearlogo') or '')
    episode = item.get('media_type') in ('episode', 'season')
    try:
        if backend == 'plex':
            art = _plex_item_art(item) or {}
        elif backend == 'silo':
            art = {'poster': item.get('thumb') or '', 'fanart': item.get('art') or '',
                   'clearlogo': item.get('logo') or ''}
        else:
            art = dict(item.get('artwork') or {})
    except Exception:
        art = {}
    if show_item:
        # an episode: its show's logo, poster and backdrop
        try:
            if backend == 'plex':
                show_art = _plex_item_art(show_item) or {}
            elif backend == 'silo':
                show_art = {'poster': show_item.get('thumb') or '', 'fanart': show_item.get('art') or '',
                            'clearlogo': show_item.get('logo') or ''}
            else:
                show_art = dict(show_item.get('artwork') or {})
        except Exception:
            show_art = {}
        art.setdefault('tvshow.clearlogo', show_art.get('clearlogo') or '')
        art.setdefault('tvshow.poster', show_art.get('poster') or '')
        if not art.get('fanart'):
            art['fanart'] = show_art.get('fanart') or ''
    poster = poster or (art.get('tvshow.poster') if episode else '') or art.get('poster') or ''
    fanart = fanart or art.get('fanart') or ''
    # an episode's own logo would be one from its own (non-show) ids: the
    # show's logo only
    logo = logo or (art.get('tvshow.clearlogo') if episode else art.get('clearlogo')) or ''
    if logo and poster and fanart:
        return poster, fanart, logo
    ids = dict(show_ids or {}) if episode else dict(item.get('ids') or {})
    tmdb_id = str(ids.get('tmdb_id') or '').strip()
    imdb_id = str(ids.get('imdb_id') or '').strip()
    if not (tmdb_id or imdb_id):
        return poster, fanart, logo
    mt = 'tv' if (episode or item.get('media_type') == 'show') else 'movie'
    title = (item.get('show_title') if episode else item.get('raw_title') or item.get('title')) or ''
    year = '' if episode else str(item.get('year') or '')
    found = {}
    try:
        found = _tmdb_art_db.get_art_bundle_from_db(tmdb_id=tmdb_id, media_type=mt, imdb_id=imdb_id,
                                                    title=title, year=year) or {}
    except Exception:
        found = {}
    if not found.get('clearlogo') or not found.get('poster'):
        try:
            cached = _tmdb_direct.art_cached_only(tmdb_id=tmdb_id, imdb_id=imdb_id, media_type=mt,
                                                  title=title, year=year) or {}
        except Exception:
            cached = {}
        found = _fill_art(found, cached)
    if network and (not found.get('clearlogo') or not found.get('poster')):
        box = {}

        def _fetch():
            try:
                box['art'] = _tmdb_direct.art_for(tmdb_id=tmdb_id, imdb_id=imdb_id, media_type=mt,
                                                  title=title, year=year) or {}
            except Exception:
                box['art'] = {}
        worker = threading.Thread(target=_fetch, name='dexhub-open-art')
        worker.daemon = True
        worker.start()
        if network != 'async':
            worker.join(2.5)    # the request stays cached for the next time if it is late
            found = _fill_art(found, box.get('art') or {})
    poster = poster or str(found.get('poster') or '')
    fanart = fanart or str(found.get('fanart') or '')
    logo = logo or str(found.get('clearlogo') or '')
    return poster, fanart, logo


def _library_dexhub_play(item, backend, server, ui_seed_key=''):
    """Explicit library route: do not let same-source autoplay override it."""
    ids = dict(item.get('ids') or {})
    episode = item.get('media_type') == 'episode'
    show_item = None
    if episode:
        parent = item.get('series_id') or item.get('show_rating_key')
        if parent:
            try:
                show_item = _server_client(backend).metadata(server, parent)
                ids = show_item.get('ids') or ids
            except Exception:
                pass
    canonical = ids.get('imdb_id') or ('tmdb:%s' % ids['tmdb_id'] if ids.get('tmdb_id') else '')
    if not canonical:
        return error(tr('لا يوجد معرّف للعمل للبحث في Dex Hub'))
    # v5.10.107: the sources window opens with the title's own logo and art
    # (the Home's, the server's or TMDb's), not whatever its meta lookup finds
    try:
        poster, fanart, logo = _server_open_art(item, backend, server, ui_seed_key=ui_seed_key,
                                                show_ids=ids if (episode and show_item) else None,
                                                show_item=show_item, network='async')
    except Exception:
        poster, fanart, logo = '', '', ''
    seed = {'ui_fanart': fanart, 'ui_clearlogo': logo}
    if not episode:
        seed['ui_poster'] = poster      # an episode keeps its show's poster from the show's meta
    seed = dict((k, v) for k, v in seed.items() if v)
    common = dict(title=item.get('show_title') if episode else item.get('raw_title') or item.get('title'),
                  seed_ids=ids, resume_seconds=float(item.get('resume_ms' if backend == 'silo' else 'view_offset_ms') or 0) / 1000,
                  ui_seed=seed or None)
    if episode:
        return episode_streams(canonical, '%s:%s:%s' % (canonical, item.get('season'), item.get('index')),
                               item.get('season'), item.get('index'), **common)
    return streams('movie', canonical, **common)

def plex_play(server_id, rating_key, force_native=False, ui_seed_key='', preferred_version='', resume_seconds=None):
    """Resolve fresh Plex metadata, then Direct Play with companion progress.

    v5.10.107: ``ui_seed_key`` hands over the art the Home showed for the
    title; the player (and the sources window) get its clear logo too.
    """
    try:
        server = _plex_server(server_id)
        item = plex_client.metadata(server, rating_key)
    except Exception as exc:
        return _plex_error(exc)
    from .library_mode import library_direct as _library_direct
    if not force_native and not _library_direct(ADDON):
        return _library_dexhub_play(item, 'plex', server, ui_seed_key=ui_seed_key)
    part_key = ''
    selected_version = {}
    versions = [v for v in (item.get('versions') or []) if v.get('part_key')]
    from .playback_choices import saved_version
    selected_version = saved_version(versions, preferred_version, ('part_key',))
    if selected_version:
        part_key = selected_version.get('part_key') or ''
    elif len(versions) > 1:
        # DPlex-style version picker: poster + resolution/HDR/size per row.
        poster = plex_client.artwork_url(item, item.get('thumb') or '')
        try:
            rows = []
            for i, v in enumerate(versions):
                li = xbmcgui.ListItem(item.get('raw_title') or item.get('title') or 'Plex')
                try:
                    li.setLabel2(v.get('version_label') or 'Version %d' % (i + 1))
                    if poster:
                        li.setArt({'icon': poster, 'thumb': poster, 'poster': poster})
                except Exception:
                    pass
                rows.append(li)
            choice = xbmcgui.Dialog().select(tr('اختر النسخة'), rows, useDetails=True)
        except Exception:
            choice = xbmcgui.Dialog().select(
                tr('اختر النسخة'), [v.get('version_label') or '?' for v in versions])
        if choice < 0:
            return
        selected_version = versions[choice]
        part_key = selected_version.get('part_key') or ''
    elif versions:
        selected_version = versions[0]
        part_key = selected_version.get('part_key') or ''
    try:
        stream_url = plex_client.playback_url(item, part_key=part_key)
    except Exception as exc:
        return _plex_error(exc)
    ids = item.get('ids') or {}
    media_type = item.get('media_type') or 'movie'
    show_ids = {}
    show_item = None
    if media_type == 'episode' and item.get('show_rating_key'):
        try:
            show_item = plex_client.metadata(server, item.get('show_rating_key'))
            show_ids = show_item.get('ids') or {}
        except Exception as exc:
            xbmc.log('[DexHub][TheIntroDB] Plex show identity unavailable: %s' % exc,
                     xbmc.LOGWARNING)
    try:
        _open_poster, _open_fanart, _open_logo = _server_open_art(
            item, 'plex', server, ui_seed_key=ui_seed_key,
            show_ids=show_ids if media_type == 'episode' else None, show_item=show_item, network=False)
    except Exception:
        _open_poster, _open_fanart, _open_logo = '', '', ''
    # v3.9.206: content that exists ONLY on the user's server — a Turkish
    # series with no IMDb/TMDb entry, a home recording, a rare release — used
    # to end up with an EMPTY canonical_id here. Everything downstream keys on
    # it: the playback session, the resume point, the switch-source index. So
    # the item played once and could never be resumed. A stable, namespaced
    # fallback fixes all of that without touching identified content.
    canonical_id = (ids.get('imdb_id')
                    or ('tmdb:%s' % ids.get('tmdb_id') if ids.get('tmdb_id') else '')
                    or 'plex:%s:%s' % (server_id, rating_key))
    if not canonical_id:
        canonical_id = 'plex:%s:%s' % (server_id, rating_key)
    ctx = {
        'stream_url': stream_url,
        'stream_key': 'plex:%s:%s' % (server_id, rating_key),
        'server_id': str(server_id), 'part_key': part_key,
        'provider_id': 'plex_native', 'provider_name': 'Plex Native • %s' % (server.get('name') or 'Server'),
        'server_type': 'plex', 'server_url': item.get('server_url') or '',
        'token': item.get('token') or server.get('token') or '',
        'rating_key': str(rating_key), 'client_id': plex_client.client_identifier(),
        'product': 'Dex Hub', 'product_version': ADDON.getAddonInfo('version') or '3.9.202', 'device_name': 'Kodi',
        'canonical_id': canonical_id, 'video_id': str(rating_key),
        'media_type': 'series' if media_type in ('show', 'season', 'episode') else 'movie',
        'title': item.get('raw_title') or item.get('title') or 'Plex',
        'show_title': item.get('show_title') or '',
        'year': item.get('year') or 0, 'plot': item.get('summary') or '',
        'duration_ms': item.get('duration_ms') or 0,
        'duration': int((item.get('duration_ms') or 0) / 1000),
        'resume_seconds': float(resume_seconds) if resume_seconds is not None else __import__('resources.lib.resume_policy', fromlist=['newest_seconds']).newest_seconds(item, 'plex'),
        'season': item.get('season') or 0, 'episode': item.get('index') or 0,
        'poster': _open_poster or plex_client.artwork_url(item, item.get('thumb') or ''),
        'background': _open_fanart or plex_client.artwork_url(item, item.get('art') or item.get('thumb') or ''),
        'clearlogo': _open_logo,
        'imdb_id': _normalize_imdb_id(ids.get('imdb_id')) or '', 'tmdb_id': ids.get('tmdb_id') or '',
        'tvdb_id': ids.get('tvdb_id') or '',
        'show_imdb_id': _normalize_imdb_id(show_ids.get('imdb_id')) or '',
        'show_tmdb_id': show_ids.get('tmdb_id') or '',
        'show_tvdb_id': show_ids.get('tvdb_id') or '',
        'subtitles': list(selected_version.get('subtitles') or []),
    }
    return _play_with_context(ctx, stream_key=ctx['stream_key'], use_resolved_url=False)

def _emby_error(exc):
    notify('Emby: %s' % exc)

def _silo_error(exc):
    notify('Silo: %s' % exc)

def _silo_server():
    rows = silo_client.servers()
    if not rows:
        raise Exception('لم يتم ربط Silo بعد')
    return rows[0]

_SILO_SECTION_ART = {}

_SILO_ART_BUDGET = 4.0

def _silo_art(item):
    poster = str(item.get('thumb') or '')
    fanart = str(item.get('art') or poster)
    logo = str(item.get('logo') or '')
    art = {'poster': poster, 'thumb': poster, 'icon': poster,
           'fanart': fanart, 'landscape': fanart}
    if logo:
        art['clearlogo'] = logo
        art['logo'] = logo
    return art

def silo_play(item_id, server=None, force_native=False, resume_seconds=None, ui_seed_key='', preferred_version=''):
    try:
        server = server or _silo_server()
        item = silo_client.metadata(server, item_id)
        from .library_mode import library_direct as _library_direct
        if not force_native and not _library_direct(ADDON):
            return _library_dexhub_play(item, 'silo', server, ui_seed_key=ui_seed_key)
        versions = list(item.get('versions') or [])
        from .playback_choices import saved_version
        selected = saved_version(versions, preferred_version, ('media_source_id','file_id'))
        if not selected and len(versions) > 1:
            labels = [v.get('info_line') or v.get('file') or ('Version %d' % (i + 1))
                      for i, v in enumerate(versions)]
            choice = xbmcgui.Dialog().select(tr('اختر النسخة'), labels)
            if choice < 0:
                return
            selected = versions[choice]
        elif not selected:
            selected = versions[0] if versions else {}
        resolved = silo_client.resolve_playback(
            server, item_id, selected.get('media_source_id') or selected.get('file_id') or '',
            start_position=(resume_seconds if resume_seconds is not None else (item.get('resume_ms') or 0) / 1000))
    except Exception as exc:
        return _silo_error(exc)
    ids = item.get('ids') or {}
    show_ids = {}
    show_item = None
    if item.get('media_type') == 'episode' and item.get('series_id'):
        try:
            show_item = silo_client.metadata(server, item.get('series_id'))
            show_ids = (show_item.get('ids') or {})
        except Exception:
            pass
    try:
        _open_poster, _open_fanart, _open_logo = _server_open_art(
            item, 'silo', server, ui_seed_key=ui_seed_key,
            show_ids=show_ids if item.get('media_type') == 'episode' else None, show_item=show_item,
            network=False)
    except Exception:
        _open_poster, _open_fanart, _open_logo = '', '', ''
    # v5.10.170: an episode is keyed on its SERIES. Silo gives episodes ids of
    # their own; used as the work id they sent subtitle searches (DexSubtitles,
    # Stremio subtitle add-ons) "tt<episode>:S:E", which matches nothing.
    _is_ep = item.get('media_type') == 'episode'
    _work = ({'imdb_id': show_ids.get('imdb_id') or '', 'tmdb_id': show_ids.get('tmdb_id') or '',
              'tvdb_id': show_ids.get('tvdb_id') or ''} if _is_ep else ids)
    ctx = {
        'media_type': 'series' if _is_ep else 'movie',
        'canonical_id': (_normalize_imdb_id(_work.get('imdb_id')) or
                         ('tmdb:%s' % _work.get('tmdb_id') if _work.get('tmdb_id') else 'silo:%s' % item_id)),
        'video_id': str(item_id), 'item_id': str(item_id),
        'title': item.get('title') or 'Silo', 'show_title': item.get('show_title') or '',
        'stream_url': resolved.get('url') or '', 'provider_id': 'silo_native',
        'provider_name': 'Silo Native • %s' % (server.get('name') or 'Server'),
        'server_type': 'silo', 'server_url': server.get('url') or '',
        'server_id': str(server.get('id') or ''),
        'resume_seconds': float(resume_seconds if resume_seconds is not None else
                                (item.get('resume_ms') or 0) / 1000),
        'token': server.get('token') or '', 'session_id': resolved.get('play_session_id') or '',
        'media_source_id': resolved.get('media_source_id') or '',
        'native_playback_resolved': True, 'poster': _open_poster or item.get('thumb') or '',
        'background': _open_fanart or item.get('art') or item.get('thumb') or '', 'logo': item.get('logo') or '',
        'clearlogo': _open_logo or item.get('logo') or '',
        'duration_ms': item.get('duration_ms') or 0,
        'duration': int((item.get('duration_ms') or 0) / 1000),
        'season': item.get('season') or None, 'episode': item.get('index') or None,
        'imdb_id': _normalize_imdb_id(_work.get('imdb_id')) or '',
        'tmdb_id': _work.get('tmdb_id') or '', 'tvdb_id': _work.get('tvdb_id') or '',
        'show_imdb_id': _normalize_imdb_id(show_ids.get('imdb_id')) or '',
        'show_tmdb_id': show_ids.get('tmdb_id') or '',
        'show_tvdb_id': show_ids.get('tvdb_id') or '',
        'subtitles': list((resolved.get('version') or selected).get('subtitles') or []),
        'silo_session': resolved.get('silo_session') or {},
    }
    ctx['stream_key'] = cache_store.put('stream', {
        'stream_url': ctx['stream_url'], 'name': ctx['title'],
        'provider_name_raw': ctx['provider_name'],
        'size_label': (resolved.get('version') or selected).get('size_label') or '',
        'subtitles': ctx['subtitles'],
    })
    return _play_with_context(ctx, stream_key=ctx['stream_key'], use_resolved_url=False)

def _emby_server():
    servers = emby_client.servers()
    if not servers:
        raise Exception('لم يتم ربط Emby بعد')
    return servers[0]

def _emby_art(item, server):
    thumb = emby_client.artwork_url(server, item.get('thumb') or '')
    fan = emby_client.artwork_url(server, item.get('art') or '', kind='Backdrop')
    fallback = {'poster': thumb, 'thumb': thumb, 'icon': thumb, 'fanart': fan}
    fallback.update(item.get('artwork') or {})
    return _server_tmdb_art(item, fallback, backend=server.get('backend') or 'emby')

_EMBY_SORTS = [
    ('SortName', 'الاسم'),
    ('DateCreated:desc', 'الأحدث إضافة'),
    ('PremiereDate:desc', 'الأحدث إصدارًا'),
    ('ProductionYear:desc', 'السنة'),
    ('CommunityRating:desc', 'التقييم'),
]

def emby_play(item_id, server=None, backend='emby', force_native=False, ui_seed_key='', preferred_version='', resume_seconds=None):
    try:
        server = server or _emby_server()
        item = emby_client.metadata(server, item_id)
    except Exception as exc:
        return _emby_error(exc)
    from .library_mode import library_direct as _library_direct
    if not force_native and not _library_direct(ADDON):
        return _library_dexhub_play(item, backend, server, ui_seed_key=ui_seed_key)
    versions = list(item.get('versions') or [])
    source_id = ''
    selected_version = {}
    from .playback_choices import saved_version
    selected_version = saved_version(versions, preferred_version, ('media_source_id',))
    if selected_version:
        source_id = selected_version.get('media_source_id') or ''
    elif len(versions) > 1:
        poster = emby_client.artwork_url(server, item.get('thumb') or '')
        try:
            rows = []
            for i, version in enumerate(versions):
                li = xbmcgui.ListItem(item.get('raw_title') or item.get('title') or 'Emby')
                try:
                    li.setLabel2(version.get('version_label') or 'Version %d' % (i + 1))
                    if poster:
                        li.setArt({'icon': poster, 'thumb': poster, 'poster': poster})
                except Exception:
                    pass
                rows.append(li)
            choice = xbmcgui.Dialog().select(tr('اختر النسخة'), rows, useDetails=True)
        except Exception:
            choice = xbmcgui.Dialog().select(
                tr('اختر النسخة'), [v.get('version_label') or '?' for v in versions])
        if choice < 0:
            return
        selected_version = versions[choice]
        source_id = selected_version.get('media_source_id') or ''
    elif versions:
        selected_version = versions[0]
        source_id = selected_version.get('media_source_id') or ''
    try:
        resolved = emby_client.resolve_playback(server, item_id, source_id)
        stream_url = resolved.get('url') or ''
        selected_version = resolved.get('version') or selected_version
        source_id = resolved.get('media_source_id') or source_id
    except Exception as exc:
        return _emby_error(exc)
    _ids = item.get('ids') or {}
    _show_ids = {}
    _show_item = None
    if item.get('media_type') == 'episode' and item.get('series_id'):
        try:
            _show_item = emby_client.metadata(server, item.get('series_id'))
            _show_ids = _show_item.get('ids') or {}
        except Exception as exc:
            xbmc.log('[DexHub][TheIntroDB] Emby show identity unavailable: %s' % exc,
                     xbmc.LOGWARNING)
    try:
        _open_poster, _open_fanart, _open_logo = _server_open_art(
            item, backend, server, ui_seed_key=ui_seed_key,
            show_ids=_show_ids if item.get('media_type') == 'episode' else None, show_item=_show_item,
            network=False)
    except Exception:
        _open_poster, _open_fanart, _open_logo = '', '', ''
    ctx = {
        'media_type': 'series' if item.get('media_type') == 'episode' else 'movie',
        'canonical_id': _ids.get('imdb_id') or ('tmdb:%s' % _ids.get('tmdb_id') if _ids.get('tmdb_id') else '%s:%s' % (backend, item_id)),
        'video_id': str(item_id),
        'title': item.get('raw_title') or item.get('title') or 'Emby',
        'show_title': item.get('show_title') or '',
        'stream_url': stream_url,
        'provider_id': '%s_native' % backend,
        'server_id': str(server.get('id') or ''),
        'provider_name': '%s • %s' % (backend.title(), server.get('name') or 'Server'),
        'server_type': backend,
        'server_url': server.get('url') or '',
        'token': server.get('token') or '',
        'item_id': str(item_id),
        'device_id': emby_client._device_id(backend),
        'session_id': resolved.get('play_session_id') or '',
        'play_session_id': resolved.get('play_session_id') or '',
        'media_source_id': source_id,
        'native_playback_resolved': True,
        'poster': _open_poster or (item.get('artwork') or {}).get('poster') or emby_client.artwork_url(server, item.get('thumb') or ''),
        'background': _open_fanart or (item.get('artwork') or {}).get('fanart') or emby_client.artwork_url(server, item.get('art') or item.get('thumb') or '', kind='Backdrop'),
        'clearlogo': _open_logo,
        'duration_ms': item.get('duration_ms') or 0,
        'duration': int((item.get('duration_ms') or 0) / 1000),
        'season': item.get('season') or None,
        'episode': item.get('index') or None,
        'imdb_id': _normalize_imdb_id(_ids.get('imdb_id')) or '',
        'tmdb_id': _ids.get('tmdb_id') or '',
        'tvdb_id': _ids.get('tvdb_id') or '',
        'show_imdb_id': _normalize_imdb_id(_show_ids.get('imdb_id')) or '',
        'show_tmdb_id': _show_ids.get('tmdb_id') or '',
        'show_tvdb_id': _show_ids.get('tvdb_id') or '',
        'subtitles': list(selected_version.get('subtitles') or []),
    }
    if resume_seconds is not None:
        ctx['resume_seconds'] = float(resume_seconds)
    elif backend == 'jellyfin' or force_native:
        ctx['resume_seconds'] = float(item.get('view_offset_ms') or 0) / 1000
    ctx['stream_key'] = cache_store.put('stream', {
        'stream_url': stream_url,
        'name': item.get('title') or 'Emby',
        'provider_name_raw': '%s • %s' % (backend.title(), server.get('name') or ''),
        'size_label': item.get('size_label') or '',
        'subtitles': list(selected_version.get('subtitles') or []),
    })
    return _play_with_context(ctx, stream_key=ctx['stream_key'], use_resolved_url=False)

def _meta_info(meta):
    year = None
    release = meta.get('releaseInfo') or meta.get('year') or ''
    premiered = ''
    if release:
        release_str = str(release)
        m = YEAR_RE.search(release_str)
        if m:
            try:
                year = int(m.group(1))
            except Exception:
                year = None
        m2 = re.search(r'(\d{4}-\d{2}-\d{2})', release_str)
        if m2:
            premiered = m2.group(1)
    title = meta.get('name') or 'Unknown'
    info = {
        'title': title,
        'sorttitle': title,
        'plot': meta.get('description') or meta.get('overview') or '',
        'year': year or 0,
        'genre': ' / '.join(meta.get('genres') or []),
        'rating': _meta_rating_value(meta),
        'premiered': premiered,
        'date': premiered,
        'mediatype': 'tvshow' if meta.get('type') == 'series' else 'movie',
    }
    # Promote richer fields when the meta source provides them. These are what
    # makes Kodi 20+ skins render full info panels (the "TMDb Helper look").
    if meta.get('runtime'):
        # Cinemeta returns "120 min" string sometimes, so be tolerant.
        try:
            rt = str(meta.get('runtime') or '').strip()
            mins = int(re.match(r'\s*(\d+)', rt).group(1)) if re.match(r'\s*(\d+)', rt) else 0
            if mins:
                info['duration'] = mins * 60
        except Exception:
            pass
    if meta.get('director'):
        info['director'] = meta.get('director') if isinstance(meta.get('director'), list) else [str(meta.get('director'))]
    if meta.get('writer'):
        info['writer'] = meta.get('writer') if isinstance(meta.get('writer'), list) else [str(meta.get('writer'))]
    if meta.get('country'):
        info['country'] = meta.get('country') if isinstance(meta.get('country'), list) else [str(meta.get('country'))]
    if meta.get('tagline'):
        info['tagline'] = str(meta.get('tagline'))
    if meta.get('trailer') or meta.get('trailers'):
        # Cinemeta puts trailers as YouTube IDs in 'trailers' (list)
        trailer = meta.get('trailer') or ''
        if not trailer and isinstance(meta.get('trailers'), list) and meta.get('trailers'):
            t = meta['trailers'][0]
            if isinstance(t, dict) and t.get('source'):
                trailer = 'plugin://plugin.video.youtube/play/?video_id=%s' % t['source']
            elif isinstance(t, str):
                trailer = 'plugin://plugin.video.youtube/play/?video_id=%s' % t
        if trailer:
            info['trailer'] = trailer
    if meta.get('certification'):
        info['mpaa'] = str(meta.get('certification'))
    if meta.get('imdbRating') and meta.get('imdb_votes'):
        try:
            info['votes'] = int(meta.get('imdb_votes'))
        except Exception:
            pass
    # Cast — the single biggest visual upgrade. Cinemeta returns it as a list
    # of strings (just names) OR as a list of dicts (with profile photos).
    cast_raw = meta.get('cast') or meta.get('credits_cast') or []
    if cast_raw:
        cast_list = []
        for entry in cast_raw[:25]:
            if isinstance(entry, dict):
                cast_list.append({
                    'name': str(entry.get('name') or '').strip(),
                    'role': str(entry.get('character') or entry.get('role') or '').strip(),
                    'thumbnail': str(entry.get('photo') or entry.get('thumbnail') or entry.get('profile_path') or '').strip(),
                })
            elif isinstance(entry, str) and entry.strip():
                cast_list.append({'name': entry.strip(), 'role': '', 'thumbnail': ''})
        if cast_list:
            info['cast'] = cast_list
    # v3.9.54: studio / production company extraction. The user noted that
    # other Kodi addons (Composite for Plex, TMDb Helper) show this field
    # in catalog listings while DexHub omitted it. Stremio metas use
    # several field names depending on the addon: 'studios' (Cinemeta),
    # 'production_companies' (TMDb-shaped), 'network' (TV shows), or just
    # 'studio'. We collect all of them and emit a clean string list to
    # match what Kodi skins expect.
    studio_sources = []
    for key in ('studios', 'production_companies', 'productionCompanies',
                'studio', 'network', 'networks'):
        raw = meta.get(key)
        if not raw:
            continue
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, dict) and entry.get('name'):
                    studio_sources.append(str(entry['name']).strip())
                elif isinstance(entry, str) and entry.strip():
                    studio_sources.append(entry.strip())
        elif isinstance(raw, str) and raw.strip():
            studio_sources.append(raw.strip())
    if studio_sources:
        # Deduplicate while preserving order.
        seen = set()
        deduped = []
        for s in studio_sources:
            key = s.lower()
            if key not in seen:
                seen.add(key)
                deduped.append(s)
        info['studio'] = deduped if len(deduped) > 1 else deduped[0]
    ids = extract_ids(meta)
    if ids.get('imdb_id'):
        info['imdbnumber'] = ids['imdb_id']
    return info

def _as_clean_list(value):
    if value in (None, ''):
        return []
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            if isinstance(item, dict):
                name = str(item.get('name') or item.get('title') or '').strip()
                if name:
                    out.append(name)
            else:
                text = str(item or '').strip()
                if text:
                    # Split only common comma-separated metadata strings.
                    out.extend([x.strip() for x in re.split(r'[,/]', text) if x.strip()] if ',' in text or '/' in text else [text])
    else:
        text = str(value or '').strip()
        out = [x.strip() for x in re.split(r'[,/]', text) if x.strip()] if text else []
    seen = set()
    deduped = []
    for x in out:
        key = x.lower()
        if key and key not in seen:
            seen.add(key)
            deduped.append(x)
    return deduped

def _stream_meta_info_payload(best_meta, media_type='', title='', show_title='', season=None, episode=None):
    """Return JSON-safe rich metadata for playback/ListItem InfoTag.

    DexHub source rows are cached before playback, so the player handoff can
    lose the rich fields that skins expect unless we persist them here. This is
    intentionally shaped like Kodi/TMDb Helper metadata: InfoTag fields, cast,
    unique ids, and common media properties all travel with the selected stream.
    """
    meta = best_meta or {}
    try:
        info = dict(_meta_info(meta) or {})
    except Exception:
        info = {}
    is_ep = season not in (None, '', 0, '0') or episode not in (None, '', 0, '0')
    if title:
        info['title'] = title
    if is_ep:
        info['mediatype'] = 'episode'
        try:
            info['season'] = int(season or 0)
        except Exception:
            info['season'] = 0
        try:
            info['episode'] = int(episode or 0)
        except Exception:
            info['episode'] = 0
        if show_title or meta.get('name') or meta.get('title'):
            info['tvshowtitle'] = show_title or meta.get('name') or meta.get('title') or ''
    else:
        mt = str(media_type or meta.get('type') or '').lower()
        if mt in ('series', 'show', 'tv', 'anime', 'tvshow'):
            info['mediatype'] = 'tvshow'
        else:
            info['mediatype'] = 'movie'
    # Normalize list-like fields because Kodi skins read them consistently from
    # the VideoInfoTag when they are true lists.
    for key in ('studio', 'country', 'director', 'writer', 'genre'):
        if key in info and info.get(key) not in (None, ''):
            vals = _as_clean_list(info.get(key))
            if vals:
                info[key] = vals
    if not info.get('studio'):
        studios = []
        for key in ('studios', 'production_companies', 'productionCompanies', 'network', 'networks', 'studio'):
            studios.extend(_as_clean_list(meta.get(key)))
        if studios:
            info['studio'] = studios
    if not info.get('genre'):
        genres = _as_clean_list(meta.get('genres') or meta.get('genre'))
        if genres:
            info['genre'] = genres
    # Runtime can be minutes, seconds, or a string like '120 min'. Store seconds.
    if not info.get('duration'):
        # v5.10.286: 'runtime' is minutes, 'duration' seconds (9000 s was read as
        # 9000 minutes: a 2h 30m film showed 150h 0m)
        try:
            from .durations import to_seconds
            secs = to_seconds(meta.get('runtime') or '', meta.get('duration') or '')
            if secs:
                info['duration'] = secs
        except Exception:
            pass
    return {k: v for k, v in info.items() if v not in (None, '', [], {})}

def _tmdb_type_from_ctx(ctx):
    ctx = ctx or {}
    if ctx.get('season') not in (None, '', 0, '0') or ctx.get('episode') not in (None, '', 0, '0'):
        return 'tv'
    mt = str(ctx.get('media_type') or '').strip().lower()
    if mt in ('series', 'show', 'tv', 'anime', 'tvshow'):
        return 'tv'
    return 'movie'

def _playback_art_from_ctx(ctx):
    from .playback_context import playback_art_from_ctx
    return playback_art_from_ctx(sys.modules[__name__], ctx=ctx)

def _lookup_local_clearlogo_for_playback(ctx):
    from .playback_context import lookup_local_clearlogo_for_playback
    return lookup_local_clearlogo_for_playback(sys.modules[__name__], ctx=ctx)

def _ensure_playback_art_context(ctx):
    from .playback_context import ensure_playback_art_context
    return ensure_playback_art_context(sys.modules[__name__], ctx=ctx)

def _safe_int_value(value, default=0):
    try:
        return int(float(str(value).strip()))
    except Exception:
        try:
            m = YEAR_RE.search(str(value or ''))
            return int(m.group(1)) if m else default
        except Exception:
            return default

def _playback_info_from_ctx(ctx):
    ctx = ctx or {}
    info = dict(ctx.get('kodi_info') or {})
    is_ep = bool(ctx.get('season') not in (None, '', 0, '0') or ctx.get('episode') not in (None, '', 0, '0'))
    if ctx.get('title'):
        info['title'] = ctx.get('title')
    info['year'] = _safe_int_value(ctx.get('year') or info.get('year') or 0, 0)
    info['mediatype'] = 'episode' if is_ep else ('tvshow' if _tmdb_type_from_ctx(ctx) == 'tv' else 'movie')
    if is_ep:
        info['season'] = _safe_int_value(ctx.get('season') or info.get('season') or 0, 0)
        info['episode'] = _safe_int_value(ctx.get('episode') or info.get('episode') or 0, 0)
        info['tvshowtitle'] = ctx.get('show_title') or info.get('tvshowtitle') or ctx.get('title') or ''
    if ctx.get('plot') and not info.get('plot'):
        info['plot'] = ctx.get('plot')
    if ctx.get('genre') and not info.get('genre'):
        info['genre'] = ctx.get('genre')
    if ctx.get('rating') not in (None, '') and not info.get('rating'):
        try:
            info['rating'] = float(ctx.get('rating'))
        except Exception:
            pass
    if ctx.get('studio') and not info.get('studio'):
        info['studio'] = ctx.get('studio')
    if ctx.get('duration_ms') and not info.get('duration'):
        try:
            info['duration'] = int(float(ctx.get('duration_ms')) / 1000.0)
        except Exception:
            pass
    if ctx.get('imdb_id'):
        info['imdbnumber'] = ctx.get('imdb_id')
    for key in ('studio', 'country', 'director', 'writer', 'genre'):
        if key in info and info.get(key) not in (None, ''):
            vals = _as_clean_list(info.get(key))
            if vals:
                info[key] = vals
    return {k: v for k, v in info.items() if v not in (None, '', [], {})}

def _playback_skin_properties(ctx, art, info):
    ctx = ctx or {}
    art = art or {}
    info = info or {}
    props = {}
    tmdb_type = _tmdb_type_from_ctx(ctx)

    # Kodi 22 safe mode: publish the IDs a4k/skins need, but avoid fake
    # VideoPlayer.* infolabel properties and tvshow.* art aliases on the
    # playback ListItem. Kodi itself will create real VideoPlayer labels after
    # start from the InfoTag/UniqueIDs.
    if _safe_playback_handoff_enabled():
        for k, v in (
            ('tmdb_type', tmdb_type),
            ('tmdb_id', ctx.get('tmdb_id') or ''),
            ('imdb_id', ctx.get('imdb_id') or ''),
            ('tvdb_id', ctx.get('tvdb_id') or ''),
            ('imdb', ctx.get('imdb_id') or ''),
            ('imdbnumber', ctx.get('imdb_id') or ''),
            ('IMDBNumber', ctx.get('imdb_id') or ''),
            ('season', ctx.get('season') if ctx.get('season') not in (None, '') else ''),
            ('episode', ctx.get('episode') if ctx.get('episode') not in (None, '') else ''),
            ('title', info.get('title') or ctx.get('title') or ''),
            ('tvshowtitle', info.get('tvshowtitle') or ctx.get('show_title') or ''),
            ('year', info.get('year') or ctx.get('year') or ''),
            ('studio', ' / '.join(info.get('studio') if isinstance(info.get('studio'), (list, tuple)) else _as_clean_list(info.get('studio')))),
            ('genre', ' / '.join(info.get('genre') if isinstance(info.get('genre'), (list, tuple)) else _as_clean_list(info.get('genre')))),
            ('rating', info.get('rating') or ctx.get('rating') or ''),
            ('plot', info.get('plot') or ctx.get('plot') or ''),
        ):
            if v not in (None, ''):
                props[k] = str(v)
        for k in ('poster', 'thumb', 'icon', 'thumbnail', 'fanart', 'fanart_image', 'landscape', 'clearlogo', 'logo', 'clearart', 'banner'):
            v = art.get(k)
            if v:
                props[k] = str(v)
        return props

    for k, v in (
        ('tmdb_type', tmdb_type),
        ('tmdb_id', ctx.get('tmdb_id') or ''),
        ('imdb_id', ctx.get('imdb_id') or ''),
        ('tvdb_id', ctx.get('tvdb_id') or ''),
        ('imdb', ctx.get('imdb_id') or ''),
        ('imdbnumber', ctx.get('imdb_id') or ''),
        ('IMDBNumber', ctx.get('imdb_id') or ''),
        ('VideoPlayer.IMDBNumber', ctx.get('imdb_id') or ''),
        ('VideoPlayer.UniqueID(imdb)', ctx.get('imdb_id') or ''),
        ('VideoPlayer.UniqueID(tmdb)', ctx.get('tmdb_id') or ''),
        ('VideoPlayer.UniqueID(tvdb)', ctx.get('tvdb_id') or ''),
        ('season', ctx.get('season') if ctx.get('season') not in (None, '') else ''),
        ('episode', ctx.get('episode') if ctx.get('episode') not in (None, '') else ''),
        ('title', info.get('title') or ctx.get('title') or ''),
        ('tvshowtitle', info.get('tvshowtitle') or ctx.get('show_title') or ''),
        ('year', info.get('year') or ctx.get('year') or ''),
        ('genre', ' / '.join(info.get('genre') if isinstance(info.get('genre'), (list, tuple)) else _as_clean_list(info.get('genre')))),
        ('studio', ' / '.join(info.get('studio') if isinstance(info.get('studio'), (list, tuple)) else _as_clean_list(info.get('studio')))),
        ('rating', info.get('rating') or ctx.get('rating') or ''),
        ('plot', info.get('plot') or ctx.get('plot') or ''),
        ('premiered', info.get('premiered') or ''),
        ('duration', info.get('duration') or ''),
    ):
        if v not in (None, ''):
            props[k] = str(v)
    for k, v in art.items():
        if v:
            props[k] = str(v)
    return props

_SORT_LIKE_EXTRAS = {'sort', 'sortby', 'orderby', 'order', 'limit', 'search', 'skip'}

_CATEGORY_LIKE_EXTRAS = {'genre', 'year', 'category', 'language', 'country',
                         'network', 'studio', 'contentrating', 'collection', 'type'}

def _provider_order_for_id(media_type, canonical_id):
    rows = []
    for provider in store.enabled_providers():
        if supports_resource(provider, 'stream', media_type=media_type, item_id=canonical_id) or supports_resource(provider, 'meta', media_type=media_type, item_id=canonical_id):
            rows.append(provider)
    # Bug fix: previously, if the strict idPrefix filter matched 0 providers
    # (e.g. Continue Watching has a `tmdb:` ID but the user's stream addons
    # only declare `tt`), the source list came back empty and Continue
    # Watching items appeared "broken" with no streams. Fall back to ALL
    # stream-capable providers and let each provider decide whether it can
    # actually resolve the ID — this matches Stremio's own behavior.
    if not rows:
        for provider in store.enabled_providers():
            if supports_resource(provider, 'stream', media_type=media_type) or supports_resource(provider, 'meta', media_type=media_type):
                rows.append(provider)
    return rows

def _normalize_imdb_id(value):
    """Return a full IMDb title id without truncating modern 8+ digit ids."""
    raw = str(value or '').strip()
    if not raw:
        return ''
    m = re.search(r'(?i)\btt(\d{5,12})\b', raw)
    if m:
        return 'tt' + m.group(1)
    if raw.isdigit() and 5 <= len(raw) <= 12:
        return 'tt' + raw
    return ''

def _unique(values):
    seen = set()
    out = []
    for value in values:
        sval = str(value or '').strip()
        if not sval or sval in seen:
            continue
        seen.add(sval)
        out.append(sval)
    return out

_CINEMETA_IMDB_CACHE = {}

_STREAM_ID_CACHE = {}

_STREAM_ID_CACHE_ORDER = []

_STREAM_ID_CACHE_LOCK = threading.Lock()

_STREAM_ID_CACHE_MAX = 256

_STREAM_ID_CACHE_TTL = 1800.0

_TMDB_ADDON_BASES = (
    'https://tmdb.elfhosted.com',
)

def _http_json(url, timeout=3):
    import json as _json
    from urllib.request import Request as _Req, urlopen as _open
    req = _Req(url, headers={'Accept': 'application/json',
                             'User-Agent': 'Mozilla/5.0 (compatible; DexHub)'})
    with _open(req, timeout=timeout) as resp:
        return _json.loads(resp.read().decode('utf-8', 'replace') or '{}')

def _cinemeta_imdb_for_tmdb(tmdb_id, media_type):
    tmdb_id = str(tmdb_id or '').strip()
    if not tmdb_id.isdigit():
        return ''
    mt = 'series' if media_type in ('series', 'tv', 'show', 'anime') else 'movie'
    ck = '%s:%s' % (mt, tmdb_id)
    if ck in _CINEMETA_IMDB_CACHE:
        return _CINEMETA_IMDB_CACHE[ck]

    imdb = ''
    for base in _TMDB_ADDON_BASES:
        try:
            data = _http_json('%s/meta/%s/tmdb:%s.json' % (base, mt, tmdb_id))
            meta = data.get('meta') or {}
            cand = str(meta.get('imdb_id') or '').strip()
            # Some deployments return the imdb id as the meta id when it's a tt.
            if not cand.startswith('tt'):
                mid = str(meta.get('id') or '').strip()
                cand = mid if mid.startswith('tt') else ''
            if cand.startswith('tt'):
                imdb = cand
                break
        except Exception:
            continue

    try:
        xbmc.log('[DexHub] tmdb->imdb (keyless) tmdb:%s -> %s' % (tmdb_id, imdb or 'MISS'),
                 xbmc.LOGINFO)
    except Exception:
        pass
    _CINEMETA_IMDB_CACHE[ck] = imdb
    return imdb

def _enrich_stream_ids(ids, media_type, meta=None, canonical_id='', title='', network=True):
    """Fill IMDb/TMDb/TVDb ids before asking Stremio stream addons.

    Stremio apps normally call stream addons with catalogue ids such as `tt...`.
    When Dex Hub starts from TMDb Helper or TMDb-based catalogues we may only
    have `tmdb:123`; Stremio aggregators then miss Debrid results.  Resolve
    ids locally first, using TMDb Helper's DB (no API) and then TMDb Direct if
    the user has configured an API key.
    """
    out = dict(ids or {})
    meta = meta or {}
    parsed = extract_ids(meta)
    for key in ('tmdb_id', 'imdb_id', 'tvdb_id'):
        if parsed.get(key) and not out.get(key):
            out[key] = parsed.get(key)
    cid = str(canonical_id or meta.get('id') or '').strip()
    if cid.startswith('tmdb:') and not out.get('tmdb_id'):
        tail = cid.split(':')[-1]
        if tail.isdigit():
            out['tmdb_id'] = tail
    elif cid.startswith('tvdb:') and not out.get('tvdb_id'):
        tail = cid.split(':')[-1]
        if tail.isdigit():
            out['tvdb_id'] = tail
    elif re.match(r'^tt\d{5,10}$', cid, re.I) and not out.get('imdb_id'):
        out['imdb_id'] = cid

    # Enrichment only fills these three fields. Complete identity must not pay
    # for another metadata build, database lookup or network request.
    if all(out.get(key) for key in ('tmdb_id', 'imdb_id', 'tvdb_id')):
        return out
    year = (_meta_info(meta).get('year') or meta.get('year') or meta.get('releaseInfo') or '')
    lookup_title = title or meta.get('name') or meta.get('title') or ''
    _cache_key = (
        str(media_type or ''), cid.lower(),
        str(out.get('tmdb_id') or ''), str(out.get('imdb_id') or '').lower(),
        str(out.get('tvdb_id') or ''), str(lookup_title or '').casefold(),
        str(year or '')[:4],
    )
    with _STREAM_ID_CACHE_LOCK:
        _cached = _STREAM_ID_CACHE.get(_cache_key)
        if _cached and _cached[0] > time.monotonic():
            for _key, _value in (_cached[1] or {}).items():
                if _value and not out.get(_key):
                    out[_key] = _value
            return out
    try:
        db_ids = _tmdb_art_db.get_external_ids_from_db(
            tmdb_id=out.get('tmdb_id') or '', imdb_id=out.get('imdb_id') or '', tvdb_id=out.get('tvdb_id') or '',
            media_type=media_type, title=lookup_title, year=year,
        ) or {}
        for key in ('tmdb_id', 'imdb_id', 'tvdb_id'):
            if db_ids.get(key) and not out.get(key):
                out[key] = db_ids.get(key)
    except Exception:
        pass
    if not network:
        # v5.10.27: the pre-play guard only reads local sources. The source
        # scan already ran (and cached) the network race for this item; a
        # miss here must not cost a 3s stall right before Player.play.
        return out
    if not out.get('imdb_id') and (out.get('tmdb_id') or lookup_title):
        # TMDb Direct and the keyless Stremio metadata route are independent.
        # They used to run sequentially (up to two full network timeouts)
        # before source discovery could even begin. Race both under one short
        # identity budget and accept the first valid IMDb answer.
        _identity_jobs = ['tmdb']
        if out.get('tmdb_id'):
            _identity_jobs.append('keyless')

        def _identity_lookup(kind):
            if kind == 'keyless':
                return {'imdb_id': _cinemeta_imdb_for_tmdb(
                    out.get('tmdb_id'), media_type)}
            return _tmdb_direct.art_for(
                tmdb_id=out.get('tmdb_id') or '', imdb_id='',
                media_type=media_type, title=lookup_title, year=year,
            ) or {}

        _id_race = start_parallel_race(
            _identity_lookup, _identity_jobs,
            workers=min(2, len(_identity_jobs)), timeout=3.0, lane='identity')
        try:
            for _kind, _bundle in _id_race.iter_completed(
                    timeout=3.0, poll_interval=0.05):
                if isinstance(_bundle, Exception) or not isinstance(_bundle, dict):
                    continue
                if _bundle.get('imdb_id'):
                    out['imdb_id'] = _bundle.get('imdb_id')
                if _bundle.get('tmdb_id') and not out.get('tmdb_id'):
                    out['tmdb_id'] = str(_bundle.get('tmdb_id'))
                if out.get('imdb_id'):
                    break
        finally:
            _id_race.cancel()
    if out.get('imdb_id'):
        out['imdb_id'] = _normalize_imdb_id(out.get('imdb_id')) or str(out.get('imdb_id')).strip()
    with _STREAM_ID_CACHE_LOCK:
        _STREAM_ID_CACHE[_cache_key] = (
            time.monotonic() + _STREAM_ID_CACHE_TTL, dict(out))
        if _cache_key not in _STREAM_ID_CACHE_ORDER:
            _STREAM_ID_CACHE_ORDER.append(_cache_key)
        while len(_STREAM_ID_CACHE_ORDER) > _STREAM_ID_CACHE_MAX:
            _old = _STREAM_ID_CACHE_ORDER.pop(0)
            _STREAM_ID_CACHE.pop(_old, None)
    return out

def _candidate_ids_from_meta(canonical_id, meta=None, season=None, episode=None, include_episode_variants=False):
    meta = meta or {}
    ids = extract_ids(meta)
    candidates = [canonical_id]
    if ids.get('imdb_id'):
        imdb = ids['imdb_id']
        candidates.extend([imdb, 'imdb:%s' % imdb])
    if ids.get('tmdb_id'):
        candidates.append('tmdb:%s' % ids['tmdb_id'])
    if ids.get('tvdb_id'):
        candidates.append('tvdb:%s' % ids['tvdb_id'])
    for key in ('kitsu_id', 'anilist_id', 'anidb_id', 'mal_id'):
        val = meta.get(key)
        if val:
            prefix = key.replace('_id', '')
            candidates.append('%s:%s' % (prefix, val))
    external = meta.get('externalIds') or {}
    if isinstance(external, dict):
        for key, value in external.items():
            if not value:
                continue
            skey = str(key).lower()
            sval = str(value)
            if skey.startswith('imdb'):
                candidates.extend([sval if sval.startswith('tt') else 'tt%s' % sval, 'imdb:%s' % (sval if sval.startswith('tt') else 'tt%s' % sval)])
            elif skey.startswith('tmdb'):
                candidates.append('tmdb:%s' % sval)
            elif skey.startswith('tvdb'):
                candidates.append('tvdb:%s' % sval)
            elif skey.startswith('anidb'):
                candidates.append('anidb:%s' % sval)
            elif skey.startswith('kitsu'):
                candidates.append('kitsu:%s' % sval)
            elif skey.startswith('anilist'):
                candidates.append('anilist:%s' % sval)
    if include_episode_variants and season and episode:
        episode_ids = []
        for cid in list(candidates):
            lower = cid.lower()
            if ':' in cid and not lower.startswith('tt'):
                episode_ids.append('%s:%s:%s' % (cid, int(season), int(episode)))
            elif lower.startswith('tt'):
                episode_ids.append('%s:%s:%s' % (cid, int(season), int(episode)))
        candidates = episode_ids + candidates
    return _unique(candidates)

def _stream_resource_id_prefixes(provider, media_type=None):
    """Return idPrefixes advertised by a provider's stream resource.

    Some Stremio aggregators such as Stremio aggregators advertise only `tt`
    but can still resolve episode ids like `tt123:1:2`. Dex Hub must not hide
    those providers just because the current catalog id is tmdb/tvdb.
    """
    manifest = (provider or {}).get('manifest') or {}
    for resource in manifest.get('resources', []) or []:
        if resource == 'stream':
            return []
        if isinstance(resource, dict) and resource.get('name') == 'stream':
            types = resource.get('types') or []
            if media_type and types and media_type not in types:
                continue
            return [str(x).lower() for x in (resource.get('idPrefixes') or []) if str(x or '').strip()]
    return []

def _candidate_ids_matching_prefixes(candidate_ids, prefixes):
    prefixes = [str(p or '').lower() for p in (prefixes or []) if str(p or '').strip()]
    if not prefixes:
        return list(candidate_ids or [])
    out = []
    for cid in candidate_ids or []:
        lower = str(cid or '').lower()
        if any(lower.startswith(prefix) for prefix in prefixes):
            out.append(cid)
    return out

def _ordered_stream_candidate_ids(provider_ids, season=None, episode=None):
    """Prefer the id shapes stream aggregators resolve best.

    Stremio aggregators-like addons usually resolve IMDb tt ids first. For
    episodes, the canonical Stremio form is tt1234567:season:episode. Keep
    tmdb/tvdb as fallback candidates, but do not let them run before tt ids.
    """
    ep_suffix = ''
    if season and episode:
        try:
            ep_suffix = ':%s:%s' % (int(season), int(episode))
        except Exception:
            ep_suffix = ''

    def _rank(value):
        lower = str(value or '').lower()
        is_ep = bool(ep_suffix and lower.endswith(ep_suffix))
        if is_ep and lower.startswith('tt'):
            return (0, lower)
        if lower.startswith('tt'):
            return (1, lower)
        if is_ep and lower.startswith('imdb:tt'):
            return (2, lower)
        if lower.startswith('imdb:tt'):
            return (3, lower)
        if is_ep and lower.startswith('tmdb:'):
            return (4, lower)
        if lower.startswith('tmdb:'):
            return (5, lower)
        if is_ep and lower.startswith('tvdb:'):
            return (6, lower)
        if lower.startswith('tvdb:'):
            return (7, lower)
        return (8, lower)

    return sorted(list(provider_ids or []), key=_rank)

def _anime_prefix_providers():
    """Installed addons whose stream resource only accepts anime ids."""
    out = []
    for provider in store.enabled_providers():
        for prefix in _stream_resource_id_prefixes(provider):
            if str(prefix).split(':')[0] in ('kitsu', 'mal', 'anilist', 'anidb'):
                out.append(provider)
                break
    return out

def _apply_anime_id_policy(ids, media_type):
    """v3.9.200 — the missing half of the stream-request ID policy.

    A stream addon only answers the id SHAPE it declares. Dex Hub translated
    imdb <-> tmdb <-> tvdb, but never produced kitsu/mal/anilist/anidb ids, so
    every anime addon was queried with `tt...` and returned NOTHING — which is
    exactly why anime sources looked empty. The mapping (AIOStreams merges six
    such databases; we use Fribb's, which merges the same systems) is consulted
    ONLY when an anime-prefixed addon is actually installed and the id we need
    is actually missing. Zero cost for everyone else.
    """
    ids = dict(ids or {})
    try:
        if not anime_ids.enabled():
            return ids
        if all(ids.get(k) for k in ('kitsu_id', 'mal_id', 'anilist_id', 'anidb_id')):
            return ids
        if not _anime_prefix_providers():
            return ids
        extra = anime_ids.lookup(ids)
        for key, value in (extra or {}).items():
            if value and not ids.get(key):
                ids[key] = value
        if extra:
            xbmc.log('[DexHub] anime id policy: added %s' % ', '.join(sorted(extra)),
                     xbmc.LOGINFO)
    except Exception:
        pass
    return ids

def _stream_provider_targets(media_type, canonical_id, meta=None, season=None, episode=None):
    from .source_targets import build_targets
    return build_targets(sys.modules[__name__], media_type=media_type, canonical_id=canonical_id, meta=meta, season=season, episode=episode)

def _kodi_sources_lane(targets, media_type):
    """v5.10.447: the Kodi source add-ons leave the shared race and search
    in their own lane (kodi_sources.LateSearch), started now."""
    try:
        from .kodi_sources import split_late
        return split_late(targets, lambda t: _fetch_stream_payload(t, media_type))
    except Exception as exc:
        xbmc.log('[DexHub] Kodi add-on sources lane: %s' % exc, xbmc.LOGWARNING)
        return list(targets or []), None


def _kodi_rows_converter(media_type, canonical_id, best_meta, art, bg, ids, **context):
    """A Kodi add-on's answer as finished source rows, like any provider's."""
    def convert(target, data):
        provider, request_id = target
        rows = []
        _append_stream_entries_from_data(rows, data, provider, request_id, media_type, canonical_id,
                                         best_meta, art, bg, ids, **context)
        return _finalize_stream_entries(rows, media_type=media_type, canonical_id=canonical_id,
                                        video_id=str(context.get('video_id') or ''))
    return convert


def _kodi_collect(late, convert):
    """Nothing else found anything: wait for the Kodi add-ons (busy circle)."""
    xbmc.executebuiltin('ActivateWindow(busydialognocancel)')
    try:
        return late.collect(convert)
    finally:
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')


def _home_owns_click():
    """v5.10.105: the Dex Hub Home decides where its titles open.

    Its rows are captured from these routes, and every route it opens carries
    dh_home=1. Neither follows the classic "open in TMDb Helper" click mode:
    that sent some series (and Next Up episodes) to TMDb Helper on their own,
    through a Container.Update that Back could not return from.
    """
    try:
        from . import capture
        if capture.active():
            return True
    except Exception:
        pass
    try:
        return 'dh_home=1' in (sys.argv[2] if len(sys.argv) > 2 else '')
    except Exception:
        return False


def _default_click_mode():
    if _home_owns_click():
        return 'dexhub'
    raw = str(ADDON.getSetting('catalog_click_mode') or 'Dex Hub').strip().lower()
    compact = raw.replace(' ', '').replace('_', '').replace('-', '')
    if compact in ('tmdbhelper', 'helper', '1') or 'tmdb' in compact:
        return 'tmdbhelper'
    if raw in ('اسأل كل مرة', 'السؤال كل مرة', 'ask') or compact in ('ask', 'askeverytime', '2'):
        return 'ask'
    return 'dexhub'

def _default_playback_mode():
    raw = (ADDON.getSetting('playback_open_mode') or 'Choose from sources').strip().lower()
    if raw in ('1', 'best quality automatically', 'auto', 'autoplay') or ('best' in raw) or ('أفضل' in raw):
        return 'autoplay'
    return 'sources'

def _prefer_source_picker():
    return _default_playback_mode() != 'autoplay'

def _source_resolution_mode():
    raw = (ADDON.getSetting('source_resolution_mode') or 'DexHub picker').strip().lower()
    if 'نفس' in raw or 'same' in raw:
        return 'same'
    if 'tmdb' in raw or 'helper' in raw:
        return 'tmdbh'
    return 'picker'

def _resolve_routing_ids(media_type='movie', canonical_id='', title='', tmdb_id='', imdb_id='', tvdb_id='', season='', episode='', local_only=False):
    probe_type = 'series' if _is_series_media(media_type) or (season not in (None, '', '0', 0) and episode not in (None, '', '0', 0)) else 'movie'
    ids = {
        'tmdb_id': str(tmdb_id or '').strip(),
        'imdb_id': str(imdb_id or '').strip(),
        'tvdb_id': str(tvdb_id or '').strip(),
    }
    ids = _merge_seed_ids(ids, _get_tmdbh_seed_ids(canonical_id or ''))
    ids = _merge_seed_ids(ids, extract_ids({'id': canonical_id or ''}))
    if ids.get('tmdb_id') or ids.get('imdb_id') or ids.get('tvdb_id'):
        return ids
    try:
        cached = _meta_mem_get(probe_type, canonical_id)
    except Exception:
        cached = None
    if cached:
        ids = _merge_seed_ids(ids, extract_ids(cached))
        if ids.get('tmdb_id') or ids.get('imdb_id') or ids.get('tvdb_id'):
            return ids
    if local_only:
        return ids
    providers = _provider_order_for_id(probe_type, canonical_id)
    if providers:
        try:
            meta = _best_meta_for_item(probe_type, canonical_id, providers)
            ids = _merge_seed_ids(ids, extract_ids(meta))
        except Exception as exc:
            xbmc.log('[DexHub] routing id probe failed for %s: %s' % (canonical_id, exc), xbmc.LOGWARNING)
    return ids

def _maybe_redirect_default_player(media_type='movie', canonical_id='', title='', season='', episode='', tmdb_id='', imdb_id='', tvdb_id=''):
    mode = _default_click_mode()
    # When TMDb Helper already handed the item off to Dex Hub, do NOT bounce
    # back into TMDb Helper again from inside Dex Hub. That re-entry opens the
    # TMDb Helper page a second time and often ends with failed playback.
    if _tmdbh_invocation_active():
        return False
    if mode != 'tmdbhelper' or not _has_tmdbhelper():
        return False
    probe_type = 'series' if _is_series_media(media_type) or (season not in (None, '', '0', 0) and episode not in (None, '', '0', 0)) else 'movie'
    meta = {'id': canonical_id, 'type': probe_type, 'name': title or canonical_id}
    ids = _resolve_routing_ids(
        media_type=probe_type,
        canonical_id=canonical_id,
        title=title or canonical_id,
        tmdb_id=tmdb_id,
        imdb_id=imdb_id,
        tvdb_id=tvdb_id,
        season=season,
        episode=episode,
    )
    if not (ids.get('tmdb_id') or ids.get('imdb_id') or ids.get('tvdb_id')):
        providers = _provider_order_for_id(probe_type, canonical_id)
        try:
            meta = _best_meta_for_item(probe_type, canonical_id, providers)
        except Exception as exc:
            xbmc.log('[DexHub] default-player meta probe failed for %s: %s' % (canonical_id, exc), xbmc.LOGWARNING)
            meta = {'id': canonical_id, 'type': probe_type, 'name': title or canonical_id}
        ids = _merge_seed_ids(ids, extract_ids(meta))
    url = _tmdbh_url_from_ids(
        media_type='series' if probe_type == 'series' else 'movie',
        tmdb_id=ids.get('tmdb_id') or '',
        imdb_id=ids.get('imdb_id') or '',
        tvdb_id=ids.get('tvdb_id') or '',
        title=(meta.get('name') or meta.get('title') or title or canonical_id),
        season=season or '',
        episode=episode or '',
    )
    if not url:
        return False
    return _launch_tmdbhelper_url(url)

def _quick_same_source_enabled(source_provider_id='', preferred_provider_name=''):
    sid = str(source_provider_id or '').strip()
    return (ADDON.getSetting('quick_same_source_play') == 'true'
            and bool((sid and not sid.startswith('virtual.')) or preferred_provider_name))

def _quick_same_source_targets(targets, source_provider_id='', preferred_provider_name='', server_id=''):
    sid = str(source_provider_id or '').strip()
    if sid.startswith('virtual.'):
        sid = ''  # Continue-watching metadata target is not a stream provider.
    name = str(preferred_provider_name or '').strip().casefold()
    selected = [(p, rid) for p, rid in targets
                if (str(p.get('id') or '') == sid if sid else
                    bool(name) and str(p.get('name') or '').strip().casefold() == name)]
    if server_id:
        selected = _binge_source.filter_targets(selected, server_id=server_id)
    return selected

def _dispatch_dexhub_play(media_type='', canonical_id='', title='', video_id='', season='', episode='', resume_seconds='0', resume_percent='', preferred_provider_name='', tmdb_id='', imdb_id='', tvdb_id='', source_provider_id='', source_mode='', ui_seed=None):
    media_type = str(media_type or 'movie').strip().lower()
    try:
        resume = float(resume_seconds or 0.0)
    except Exception:
        resume = 0.0

    # v3.9.40: consult source_resolution_mode before the picker-vs-autoplay
    # branch. The user wants explicit control over WHICH source resolves
    # the stream, separate from whether the picker is shown.
    resolution_mode = _source_resolution_mode()
    # v3.9.74: carry explicit IDs from catalogue/TMDb Helper click all the
    # way into the stream context. a4kSubtitles relies on a real IMDb id
    # being present during playback; losing these params here made the player
    # start with only title/TMDb data even though the list item had IMDb.
    seed_ids = _seed_ids_from_values(tmdb_id=tmdb_id, imdb_id=imdb_id, tvdb_id=tvdb_id, canonical_id=canonical_id)

    from . import playback_choices, continue_playback
    if ADDON.getSetting('remember_last_source') == 'true' and source_mode != 'picker':
        limited = source_mode in ('only', 'quick_same') or resolution_mode == 'same'
        wanted = source_provider_id if limited else ''
        wanted_server = str((ui_seed or {}).get('native_server_id') or '') if limited else ''
        wanted_name = preferred_provider_name if limited and not (wanted and not wanted.startswith('virtual.')) else ''
        played, result = playback_choices.try_saved(sys.modules[__name__], media_type,
            canonical_id, video_id, season, episode, resume_seconds=resume,
            resume_percent=resume_percent or '', provider_id=wanted, provider_name=wanted_name,
            server_id=wanted_server)
        if played:
            return result
        record = playback_choices.saved(sys.modules[__name__], media_type, canonical_id, video_id, season, episode)
        previous = record.get('ctx') or _last_source_choice(media_type, canonical_id, video_id)
        if previous and continue_playback.known(previous):
            affinity = _binge_source.affinity_from_context(previous)
            remembered_id = affinity.get('provider_id') or ''
            provider_matches = not wanted or wanted.startswith('virtual.') or remembered_id == wanted
            server_matches = not wanted_server or str(affinity.get('server_id') or '') == wanted_server
            name_matches = not wanted_name or str(affinity.get('provider_name') or '').casefold() == str(wanted_name).casefold()
            if provider_matches and server_matches and name_matches:
                source_provider_id = remembered_id or source_provider_id
                preferred_provider_name = affinity.get('provider_name') or preferred_provider_name
                ui_seed = dict(ui_seed or {})
                if affinity.get('server_id'):
                    ui_seed['native_server_id'] = affinity['server_id']
                source_mode = 'quick_same'

    same_requested = (source_mode == 'quick_same' or
                      _quick_same_source_enabled(source_provider_id, preferred_provider_name) or
                      resolution_mode == 'same')
    known_source = continue_playback.known({'source_provider_id':source_provider_id,
                                           'provider_name':preferred_provider_name})
    if same_requested and known_source:
        played, result = playback_choices.try_saved(sys.modules[__name__], media_type, canonical_id,
            video_id, season, episode, resume_seconds=resume, resume_percent=resume_percent or '',
            provider_id=source_provider_id, server_id=(ui_seed or {}).get('native_server_id') or '')
        if played:
            return result
        played, result = playback_choices.native_origin(sys.modules[__name__], source_provider_id, ui_seed, resume)
        if played:
            return result
        common = dict(title=title or canonical_id, seed_ids=seed_ids,
                      preferred_provider_name=preferred_provider_name,
                      source_provider_id=source_provider_id, source_mode='quick_same',
                      source_server_id=(ui_seed or {}).get('native_server_id') or '',
                      resume_seconds=resume, resume_percent=resume_percent or '', ui_seed=ui_seed)
        if season not in (None, '', '0', 0) and episode not in (None, '', '0', 0):
            return _auto_play_first_episode(canonical_id, video_id or canonical_id,
                                            int(season), int(episode), **common)
        if not _is_series_media(media_type):
            return _auto_play_first_movie(canonical_id, **common)

    # Mode "tmdbh": hand off the playback entirely to TMDb Helper's
    # player chooser. Resume position is preserved on TMDb Helper side
    # via its own progress tracking when the user has linked Trakt; for
    # DexHub-tracked rows the position is best-effort only.
    if resolution_mode == 'tmdbh':
        try:
            if tmdbh_player.has_tmdbhelper():
                ids = _resolve_routing_ids(media_type=media_type,
                                            canonical_id=canonical_id,
                                            title=title or canonical_id,
                                            tmdb_id=seed_ids.get('tmdb_id') or '',
                                            imdb_id=seed_ids.get('imdb_id') or '',
                                            tvdb_id=seed_ids.get('tvdb_id') or '',
                                            season=season, episode=episode)
                tmdbh_url = _tmdbh_url_from_ids(
                    media_type='movie' if not (season and episode) else 'tv',
                    tmdb_id=ids.get('tmdb_id', ''),
                    imdb_id=ids.get('imdb_id', ''),
                    tvdb_id=ids.get('tvdb_id', ''),
                    title=title or canonical_id,
                    season=str(season or ''),
                    episode=str(episode or ''),
                )
                if tmdbh_url:
                    _launch_tmdbhelper_url(tmdbh_url)
                    return
        except Exception as _exc:
            xbmc.log('[DexHub] tmdbh-mode dispatch failed: %s' % _exc, xbmc.LOGWARNING)
        # If TMDb Helper isn't installed or the URL build failed, fall
        # through to the DexHub picker. Safer than silently doing nothing.

    # Mode "picker" (default), or fallback paths from "same"/"tmdbh".
    if season not in (None, '', '0', 0) and episode not in (None, '', '0', 0):
        if _prefer_source_picker():
            return episode_streams(canonical_id, video_id or canonical_id, int(season), int(episode), title=title or canonical_id, media_type='series', resume_seconds=resume, resume_percent=resume_percent or '', preferred_provider_name=preferred_provider_name or '', source_provider_id=source_provider_id or '', source_mode=source_mode or '', seed_ids=seed_ids, ui_seed=ui_seed)
        return _auto_play_first_episode(
            canonical_id,
            video_id or canonical_id,
            int(season),
            int(episode),
            title=title or canonical_id,
            seed_ids=seed_ids,
            preferred_provider_name=preferred_provider_name or '',
            resume_seconds=resume,
            resume_percent=resume_percent or '',
            source_provider_id=source_provider_id or '',
            source_mode=source_mode or '',
        )
    if _is_series_media(media_type):
        return series_meta('series', canonical_id, title=title or canonical_id, source_provider_id=source_provider_id or '')
    if _prefer_source_picker():
        return streams(media_type or 'movie', canonical_id, title=title or canonical_id, resume_seconds=resume, resume_percent=resume_percent or '', preferred_provider_name=preferred_provider_name or '', source_provider_id=source_provider_id or '', source_mode=source_mode or '', seed_ids=seed_ids, ui_seed=ui_seed)
    return _auto_play_first_movie(
        canonical_id,
        title=title or canonical_id,
        seed_ids=seed_ids,
        preferred_provider_name=preferred_provider_name or '',
        resume_seconds=resume,
        resume_percent=resume_percent or '',
        source_provider_id=source_provider_id or '',
        source_mode=source_mode or '',
    )

def _has_tmdbhelper():
    try:
        return xbmc.getCondVisibility('System.AddonIsEnabled(plugin.video.themoviedb.helper)')
    except Exception:
        return False

def _tmdbh_invocation_active():
    return _tmdbh_handoff_active()

def _tmdbh_url_from_ids(media_type='movie', tmdb_id='', imdb_id='', tvdb_id='', title='', season='', episode='', force_dialog=False):
    media_type = str(media_type or 'movie').strip().lower()
    params = {}
    if media_type in ('movie',):
        params = {'info': 'play', 'type': 'movie'}
    elif media_type in ('series', 'anime', 'show', 'tv') and season not in (None, '', 0, '0') and episode not in (None, '', 0, '0'):
        params = {
            'info': 'play',
            'type': 'episode',
            'season': str(season),
            'episode': str(episode),
        }
    elif media_type in ('series', 'anime', 'show', 'tv'):
        params = {'info': 'details', 'type': 'tv'}
    else:
        return ''
    # Do not force TMDb Helper to ignore its default player by default. The
    # addon explicitly tells users to set Dex Hub as the default TMDb Helper
    # player to avoid the chooser on every click; the old hard-coded
    # ignore_default=true made that impossible and caused a double chooser
    # flow (Dex Hub -> TMDb Helper) for many users. Keep an opt-in flag so we
    # can still force TMDb Helper's chooser from a dedicated path in future if
    # needed.
    if force_dialog and params.get('info') == 'play':
        params['ignore_default'] = 'true'
    if tmdb_id:
        params['tmdb_id'] = str(tmdb_id)
    elif imdb_id:
        params['imdb_id'] = str(imdb_id)
    elif tvdb_id:
        params['tvdb_id'] = str(tvdb_id)
    elif title:
        params['query'] = title
    else:
        return ''
    return 'plugin://plugin.video.themoviedb.helper/?' + urlencode(params)

_TMDBH_LAUNCH_LAST = {'at': 0.0, 'url': ''}

_TMDBH_LAUNCH_DEDUP_WINDOW = 5.0   # seconds

def _launch_tmdbhelper_url(url):
    url = str(url or '').strip()
    if not url:
        return False
    # v3.9.32: dedup. Suppress a repeat launch of the same URL within
    # the window. Returns True so the caller treats the suppressed call
    # as success (the first launch IS still in progress / showing).
    now = time.time()
    if (_TMDBH_LAUNCH_LAST.get('url') == url
        and (now - float(_TMDBH_LAUNCH_LAST.get('at') or 0)) < _TMDBH_LAUNCH_DEDUP_WINDOW):
        try:
            xbmc.log('[DexHub] _launch_tmdbhelper_url: dedup suppressed repeat launch of %s' % url,
                     xbmc.LOGINFO)
        except Exception:
            pass
        return True
    _TMDBH_LAUNCH_LAST['url'] = url
    _TMDBH_LAUNCH_LAST['at'] = now
    try:
        # Match the known-good context-menu path used elsewhere in the addon.
        xbmc.executebuiltin('Container.Update(%s)' % url)
        return True
    except Exception as exc:
        xbmc.log('[DexHub] tmdbhelper container update failed: %s' % exc, xbmc.LOGWARNING)
    try:
        xbmc.executebuiltin('ActivateWindow(Videos,%s,return)' % url)
        return True
    except Exception as exc:
        xbmc.log('[DexHub] tmdbhelper activate window failed: %s' % exc, xbmc.LOGWARNING)
    return False

def _ui_seed_from_route(ui_poster='', ui_fanart='', ui_clearlogo='', ui_seed_key=''):
    seed = {}
    if ui_seed_key:
        try:
            cached = cache_store.get('ui_seed', ui_seed_key) or {}
            if isinstance(cached, dict):
                seed.update(cached)
        except Exception:
            pass
    if ui_poster:
        seed['ui_poster'] = ui_poster
    if ui_fanart:
        seed['ui_fanart'] = ui_fanart
    if ui_clearlogo:
        seed['ui_clearlogo'] = ui_clearlogo
    return seed

def _merge_ui_seed_into_meta(meta, ui_seed=None):
    merged = dict(meta or {})
    ui_seed = ui_seed or {}
    poster = ui_seed.get('ui_poster') or ui_seed.get('poster') or ''
    fanart = ui_seed.get('ui_fanart') or ui_seed.get('background') or ui_seed.get('fanart') or ''
    logo = ui_seed.get('ui_clearlogo') or ui_seed.get('clearlogo') or ui_seed.get('logo') or ''
    if poster:
        merged['poster'] = poster
        merged.setdefault('thumb', poster)
    if fanart:
        merged['fanart'] = fanart
        merged['background'] = fanart
    elif poster and not (merged.get('fanart') or merged.get('background')):
        merged['fanart'] = poster
        merged['background'] = poster
    if logo:
        merged['clearlogo'] = logo
        merged['logo'] = logo
    studio = ui_seed.get('studio') or ui_seed.get('ui_studio') or ''
    if studio and not merged.get('studio'):
        merged['studio'] = studio
    for key in ('native_server_id', 'native_item_id'):
        if ui_seed.get(key):
            merged[key] = str(ui_seed.get(key))
    return merged

def _merge_ui_seed_into_art(art, ui_seed=None):
    merged = dict(art or {})
    ui_seed = ui_seed or {}
    poster = ui_seed.get('ui_poster') or ui_seed.get('poster') or ''
    fanart = ui_seed.get('ui_fanart') or ui_seed.get('background') or ui_seed.get('fanart') or ''
    logo = ui_seed.get('ui_clearlogo') or ui_seed.get('clearlogo') or ui_seed.get('logo') or ''
    if poster:
        merged['poster'] = poster
        merged['thumb'] = poster
        merged['icon'] = poster
    if fanart:
        merged['fanart'] = fanart
        merged['background'] = fanart
        merged.setdefault('landscape', fanart)
    if logo:
        merged['clearlogo'] = logo
        merged['logo'] = logo
        merged['tvshow.clearlogo'] = logo
    return merged

def _is_addon_self_art(path):
    """v3.9.108: True when the given art URL/path points to DexHub's own
    packaged fanart / icon / media bundle, not actual content artwork.

    Various upstream call sites (Continue Watching rows, Trakt list seeds,
    plugin-rooted directories) leave a stub `art` dict whose default values
    are the addon's own resources/icon.png or fanart.jpg. When the real
    content has no fanart we used to fall back through that stub and end up
    rendering the addon's own brand image as the full-screen backdrop on
    the loading + results screens. This helper lets every fallback layer
    say 'no thanks, that's our own art' and stay empty instead, which the
    XML now treats as a clean dark backdrop."""
    if not path:
        return False
    try:
        s = str(path).lower()
    except Exception:
        return False
    if 'plugin.video.dexhub' not in s:
        return False
    # Any addon-internal asset path is rejected as content art.
    if '/resources/media/' in s or '/resources/icon' in s or 'fanart.jpg' in s or 'icon.png' in s:
        return True
    return False

def _loading_art_fast(media_type, meta=None, art=None, bg='', ids=None, title=''):
    """Return artwork for the pre-results source-search screen.

    Keep this path local-only and fast: consult TMDb Helper's SQLite cache first,
    then use art already passed from the listing as fallback.  This gives the
    loading sheet the same poster/clearlogo as the final results page without
    waiting on a network call before streams are fetched.

    v3.9.108: any art slot that resolves to DexHub's own bundled fanart/icon
    is rejected — that's brand art, not content art, and it must never leak
    onto the backdrop.
    """
    meta = dict(meta or {})
    art = dict(art or {})
    ids = ids or {}

    def _clean(v):
        return '' if (_is_addon_self_art(v) or
                      _better_posters.is_managed_url(v)) else (v or '')

    carried_poster = (_clean(art.get('poster')) or _clean(art.get('thumb'))
                       or _clean(meta.get('poster')) or _clean(meta.get('thumb')) or '')
    carried_fanart = (_clean(bg) or _clean(art.get('fanart')) or _clean(art.get('background'))
                      or _clean(meta.get('fanart')) or _clean(meta.get('background')) or '')
    carried_clearlogo = (_clean(art.get('clearlogo')) or _clean(art.get('logo'))
                         or _clean(meta.get('clearlogo')) or _clean(meta.get('logo')) or '')

    bundle = {}
    try:
        tmdb_id = str(ids.get('tmdb_id') or meta.get('tmdb_id') or '').strip()
        imdb_id = str(ids.get('imdb_id') or meta.get('imdb_id') or '').strip()
        year = str(meta.get('year') or meta.get('releaseInfo') or '').strip()
        mt = 'tv' if str(media_type or meta.get('type') or '').strip().lower() in ('series','show','tv','tvshow','anime','episode') else 'movie'
        lookup_title = title or meta.get('title') or meta.get('name') or ''
        if tmdb_id or imdb_id or lookup_title:
            from .tmdbhelper import get_art_bundle_from_db
            bundle = get_art_bundle_from_db(
                tmdb_id=tmdb_id, imdb_id=imdb_id, media_type=mt,
                title=lookup_title, year=year) or {}
    except Exception:
        bundle = {}

    poster = _clean(bundle.get('poster')) or carried_poster
    fanart = (_clean(bundle.get('fanart')) or _clean(bundle.get('landscape'))
              or carried_fanart)
    clearlogo = _clean(bundle.get('clearlogo')) or carried_clearlogo

    # v3.9.108: deliberately do NOT promote poster → fanart any more. A
    # squished poster stretched to 1920×1080 was the most obvious "wrong
    # backdrop" — better to show a clean dark backdrop than a distorted
    # poster blown up to fullscreen.
    return {'poster': poster or '', 'fanart': fanart or '',
            'background': fanart or '', 'clearlogo': clearlogo or '',
            'logo': clearlogo or ''}

def _source_ui_art(art, fallback_art=None):
    """Restore native/cached poster art for provider search screens only."""
    out = dict(art or {})
    fallback = dict(fallback_art or {})
    original = str(out.get('dexhub.betterposters.original') or '').strip()
    if _better_posters.is_managed_url(original):
        original = ''
    if not original and _better_posters.is_managed_url(out.get('poster')):
        for key in ('thumb', 'icon'):
            candidate = str(out.get(key) or '').strip()
            if candidate and not _better_posters.is_managed_url(candidate):
                original = candidate
                break
        if not original:
            candidate = str(fallback.get('poster') or fallback.get('thumb') or '').strip()
            if candidate and not _better_posters.is_managed_url(candidate):
                original = candidate
    if original:
        out['poster'] = original
        out['tvshow.poster'] = original
        out['season.poster'] = original
    elif _better_posters.is_managed_url(out.get('poster')):
        # Do not start an uncached image request alongside the first provider
        # requests. A blank poster is preferable to delaying real results.
        out['poster'] = ''
        out['tvshow.poster'] = ''
        out['season.poster'] = ''
    return out

def _source_window_meta_fallback(meta):
    """Final source-window art cleanup without borrowing stale global art.

    Older builds filled missing poster/logo from Window(10000) / ListItem.*.
    Those labels can still point to the last played item, so when the current
    item lacks artwork the sources page showed the previous poster/clearlogo.
    Prefer no logo/default poster over wrong stale artwork.
    """
    meta = dict(meta or {})

    def _first(*values):
        for value in values:
            if value not in (None, ''):
                return value
        return ''

    poster = _first(meta.get('poster'), meta.get('thumb'))
    fanart = _first(meta.get('fanart'), meta.get('background'), poster)
    clearlogo = _first(meta.get('clearlogo'), meta.get('logo'))
    title = _first(meta.get('title'), meta.get('name'))
    plot = _first(meta.get('plot'), meta.get('description'))
    genre = _first(meta.get('genre'))
    year = _first(meta.get('year'))
    rating = _first(meta.get('rating'))

    if poster:
        meta['poster'] = poster
    if fanart:
        meta['fanart'] = fanart
        meta['background'] = fanart
    meta['clearlogo'] = clearlogo or ''
    meta['logo'] = clearlogo or ''
    if title:
        meta['title'] = title
    if plot:
        meta['plot'] = plot
    if genre:
        meta['genre'] = genre
    if year:
        meta['year'] = year
    if rating:
        meta['rating'] = rating
    return meta

def _prioritize_provider_targets(targets, preferred_provider_name=''):
    preferred = str(preferred_provider_name or '').strip().lower()
    if not preferred or not targets:
        return list(targets or [])
    head = []
    tail = []
    for provider, request_id in list(targets or []):
        pid = str((provider or {}).get('id') or '').strip().lower()
        pname = str((provider or {}).get('name') or '').strip().lower()
        if preferred in (pid, pname):
            head.append((provider, request_id))
        else:
            tail.append((provider, request_id))
    return head + tail

def _source_mode_only_enabled(source_mode=''):
    mode = str(source_mode or '').strip().lower()
    return mode in ('only', 'same', 'same_source', 'same-source', 'source_only', 'source-only', 'نفس', 'نفس السورس')

def _split_targets_by_source_mode(targets, source_provider_id='', source_mode=''):
    targets = list(targets or [])
    if not targets or not _source_mode_only_enabled(source_mode) or not source_provider_id:
        return targets, []
    sid = str(source_provider_id or '').strip()
    primary = [(p, rid) for (p, rid) in targets if str((p or {}).get('id') or '').strip() == sid]
    fallback = [(p, rid) for (p, rid) in targets if str((p or {}).get('id') or '').strip() != sid]
    # Same-source means SAME source only. Do not auto-fallback to other
    # providers here; users explicitly asked DexHub not to switch sources
    # behind their back. The caller can still choose DexHub picker manually.
    return primary, []

def _best_meta_for_item(media_type, canonical_id, providers, source_provider_id=''):
    cached = _meta_mem_get(media_type, canonical_id, source_provider_id=source_provider_id)
    if cached:
        return cached
    providers = _meta_provider_first(providers, source_provider_id=source_provider_id)
    if not providers:
        fallback = {'id': canonical_id, 'type': media_type, 'name': canonical_id}
        _meta_mem_put(media_type, canonical_id, fallback, source_provider_id=source_provider_id)
        return fallback

    def _apply_provider_source(provider, meta):
        try:
            if _is_virtual_meta_target(source_provider_id):
                return _meta_source.override_virtual_meta(source_provider_id, media_type, meta) or meta
            return _meta_source.override_meta(provider, media_type, meta) or meta
        except Exception as exc:
            xbmc.log('[DexHub] meta source override failed for %s: %s' % ((provider or {}).get('name') or (provider or {}).get('id') or source_provider_id or '', exc), xbmc.LOGDEBUG)
            return meta

    def _probe(provider):
        data = fetch_meta(provider, media_type, canonical_id, timeout_override=fast_timeout('meta'))
        meta = data.get('meta') or data.get('metas')
        if isinstance(meta, list):
            meta = meta[0] if meta else None
        if not meta:
            return None
        return _apply_provider_source(provider, meta)

    def _score(meta):
        """Rough richness score — prefers metas with poster/fanart/description/year."""
        if not isinstance(meta, dict):
            return -1
        score = 0
        for key in ('poster', 'background', 'fanart', 'logo', 'clearlogo'):
            if meta.get(key):
                score += 2
        for key in ('description', 'overview', 'plot'):
            val = meta.get(key)
            if val and len(str(val)) > 60:
                score += 2
        if meta.get('releaseInfo') or meta.get('year'):
            score += 1
        if meta.get('videos'):
            score += 3  # series with episode list is most useful
        if meta.get('genres'):
            score += 1
        if meta.get('imdbRating') or meta.get('rating'):
            score += 1
        if _meta_art_is_strict(meta):
            score += 50  # explicit picker must win over any other provider
        return score

    # If the item came from a specific catalog/provider, that provider's
    # configured metadata source is authoritative. Do not let a richer unrelated
    # provider win the score race and undo the user's selected source.
    if source_provider_id and not _is_virtual_meta_target(source_provider_id):
        first = providers[0] if providers else None
        if first and str(first.get('id') or '') == str(source_provider_id):
            try:
                meta = _probe(first)
                if meta:
                    _meta_mem_put(media_type, canonical_id, meta, source_provider_id=source_provider_id)
                    return meta
                if _provider_uses_explicit_meta_art(first):
                    seed = {'id': canonical_id, 'type': media_type, 'name': canonical_id, 'title': canonical_id}
                    meta = _meta_source.override_meta(first, media_type, seed) or seed
                    _meta_mem_put(media_type, canonical_id, meta, source_provider_id=source_provider_id)
                    return meta
            except Exception as exc:
                xbmc.log('[DexHub] source-context meta probe failed for %s: %s' % (canonical_id, exc), xbmc.LOGDEBUG)

    best = None
    best_score = -1
    for _prov, result in run_parallel(_probe, list(providers)):
        if isinstance(result, Exception) or not result:
            continue
        sc = _score(result)
        if sc > best_score:
            best = result
            best_score = sc
    if best is not None:
        _meta_mem_put(media_type, canonical_id, best, source_provider_id=source_provider_id)
        return best
    fallback = {'id': canonical_id, 'type': media_type, 'name': canonical_id}
    _meta_mem_put(media_type, canonical_id, fallback, source_provider_id=source_provider_id)
    return fallback

def _fast_meta_for_sources(media_type, canonical_id, providers, title='', source_provider_id='', seed_ids=None):
    cached = _meta_mem_get(media_type, canonical_id, source_provider_id=source_provider_id)
    # A listing already knows the selected identity. Do not synchronously
    # fetch its metadata again just to start the same source search.
    if not cached and seed_ids and any(seed_ids.get(k) for k in ('imdb_id', 'tmdb_id', 'tvdb_id')) and title and not _cw_looks_like_code(title):
        return _meta_with_seed_ids({'id': canonical_id, 'type': media_type,
                                   'name': title, 'title': title}, seed_ids), False
    # Cache-first: consult existing Helper/TMDb data before scheduling provider meta.
    # Exact server identities keep their own metadata path and scoped cache.
    if not cached and not source_provider_id:
        try:
            ids = _merge_seed_ids(extract_ids({'id': canonical_id}), _get_tmdbh_seed_ids(canonical_id))
            kwargs = dict(tmdb_id=ids.get('tmdb_id') or '',
                          imdb_id=ids.get('imdb_id') or '', media_type=media_type)
            if kwargs['tmdb_id'] or kwargs['imdb_id']:
                local = dict(_tmdb_art_db.get_meta_bundle_from_db(**kwargs) or {})
                for key, value in (_tmdb_direct.meta_for_cached_only(**kwargs) or {}).items():
                    if value and not local.get(key):
                        local[key] = value
                if local.get('name') or local.get('title'):
                    local.update({'id': canonical_id, 'type': media_type})
                    cached = _meta_with_seed_ids(local, ids)
                    _meta_mem_put(media_type, canonical_id, cached)
        except Exception:
            pass  # Cache unavailability must not block normal source discovery.
    if str(source_provider_id or '').startswith('virtual.continue'):
        recovered = dict(cached or {})
        ids = extract_ids(dict(recovered, id=canonical_id))
        kwargs = dict(tmdb_id=ids.get('tmdb_id') or '',
                      imdb_id=ids.get('imdb_id') or '', media_type=media_type)
        try:
            bundle = _tmdb_art_db.get_meta_bundle_from_db(**kwargs) or {}
            for key, value in bundle.items():
                if value and (not recovered.get(key) or key in ('name', 'title')):
                    recovered[key] = value
            direct = _tmdb_direct.meta_for_cached_only(**kwargs) or {}
            for key, value in direct.items():
                if value and not recovered.get(key):
                    recovered[key] = value
            name = recovered.get('name') or recovered.get('title') or ''
            # v5.10.79: only look up what can be looked up. A Plex/Emby row
            # whose canonical id is plex:<server>:<key> yields no tmdb/imdb id,
            # and this lookup passes no title either, so TMDb had nothing to
            # resolve and the race simply waited out its 3s timeout. kodi.log
            # (5.10.77, Continue Watching -> Plex movie) measured it at 2.6s of
            # a 4.2s source preparation. The real imdb id is found moments
            # later from the Plex guids by the native target step, so skipping
            # here loses nothing; the fallback meta still carries the title.
            if (not name or _cw_looks_like_code(name)) and (kwargs['tmdb_id'] or kwargs['imdb_id']):
                # One bounded lookup on selection, never on focus. A late
                # response still warms TMDb's cache for the next opening.
                race = start_parallel_race(lambda _: _tmdb_direct.meta_for(**kwargs),
                                           [None], workers=1, timeout=3.0, lane='identity')
                try:
                    for _, result in race.iter_completed():
                        if isinstance(result, dict):
                            recovered.update({k: v for k, v in result.items() if v})
                finally:
                    race.cancel()
            recovered['id'] = canonical_id
            recovered['type'] = media_type
            if recovered.get('name') or recovered.get('title'):
                _meta_mem_put(media_type, canonical_id, recovered, source_provider_id=source_provider_id)
                cached = recovered
        except Exception as exc:
            xbmc.log('[DexHub] continue metadata recovery: %s' % type(exc).__name__, xbmc.LOGDEBUG)
    if cached:
        return cached, True
    if _source_context_requires_exact_meta(source_provider_id):
        # v5.10.80: ask the metadata source with an id it can resolve. A
        # plex:/silo:/emby: id is unknown to every Stremio or TMDb source, so
        # it is translated first, and skipped when no external id is known.
        from .native_ids import external_canonical as _external_canonical
        _lookup_id = _external_canonical(canonical_id, seed_ids)
        try:
            exact = (_best_meta_for_item(media_type, _lookup_id, providers, source_provider_id=source_provider_id)
                     if _lookup_id else None)
            if exact:
                if _lookup_id != canonical_id:
                    # Native routing downstream is keyed by the server id.
                    exact = dict(exact)
                    exact['id'] = canonical_id
                return exact, True
        except Exception as exc:
            xbmc.log('[DexHub] exact meta fetch failed for %s/%s: %s' % (media_type, canonical_id, exc), xbmc.LOGDEBUG)
    label = title or canonical_id
    fallback = {
        'id': canonical_id,
        'type': 'series' if media_type in ('series', 'anime', 'show', 'tv') else 'movie',
        'name': label,
        'title': label,
    }
    return fallback, False

def _prime_best_meta_async(media_type, canonical_id, providers, source_provider_id=''):
    if _meta_mem_get(media_type, canonical_id, source_provider_id=source_provider_id) or not providers:
        return

    def _worker():
        try:
            _best_meta_for_item(media_type, canonical_id, providers, source_provider_id=source_provider_id)
        except Exception:
            pass

    _submit_optional(
        _worker,
        key='meta:%s:%s:%s' % (media_type, canonical_id, source_provider_id),
    )

def _format_size_value(value):
    try:
        if isinstance(value, (int, float)):
            size = float(value)
            if size <= 0:
                return ''
            if size >= 1024 ** 3:
                return '%.2f GB' % (size / float(1024 ** 3))
            if size >= 1024 ** 2:
                return '%.2f MB' % (size / float(1024 ** 2))
            return '%.0f B' % size
    except Exception:
        pass
    return ''

def _extract_size(*values):
    for value in values:
        if isinstance(value, (int, float)):
            formatted = _format_size_value(value)
            if formatted:
                return formatted
        # Parse the raw value before generic filename cleanup: BRACKET_RE turns
        # punctuation (including the decimal dot) into spaces, so "42.5 GB"
        # previously became the incorrect "5 GB".
        raw = html.unescape(str(value or '')).replace(',', '.')
        m = SIZE_RE.search(raw) or SIZE_RE.search(_clean_stream_text(value))
        if m:
            return m.group(1).upper().replace('GIB', 'GB').replace('MIB', 'MB')
    return ''

_GENERIC_SOURCE_NAMES = {
    'direct', 'direct play', 'transcode', 'external', 'torrent', 'stream',
    'usenet', 'nzb', 'nntp', 'newznab', 'http', 'https', 'web', 'download',
    'cached', 'uncached', 'cached torrent', 'uncached torrent', 'unknown',
}

_DEBRID_IDENTITY_NAMES = {
    'rd', 'rd+', 'realdebrid', 'ad', 'ad+', 'alldebrid', 'pm', 'premiumize',
    'tb', 'tb+', 'torbox', 'ed', 'ed+', 'easydebrid',
}

_ADDON_MARKER_RE = re.compile(
    r'(?im)\b(?:source|addon)\s*[:=\-]?\s*'
    r'([a-z0-9][a-z0-9 ._+\-]{1,40}?)(?=\s*(?:[|\u2022\u00b7\n]|$))'
)

_ADDON_PREFIX_RE = re.compile(
    r'(?im)^\s*\[[^\]\n]{1,16}\]\s*'
    r'([a-z0-9][a-z0-9 ._+\-]{1,40}?)(?=\s*(?:[|\u2022\u00b7\n]|$))'
)

def _extract_addon_name(row, provider_name, texts=None):
    hints = row.get('behaviorHints') or {}
    # Structured identity is both more accurate and cheaper than parsing the
    # rendered formatter text. Only run the two marker regexes when the addon
    # did not provide a real identity field.
    structured = [
        row.get('addon'), row.get('addonName'), row.get('sourceAddon'), row.get('source_addon'),
        hints.get('addon') if isinstance(hints, dict) else '', hints.get('addonName') if isinstance(hints, dict) else '',
    ]

    def _usable(value):
        text = _normalize_ascii(value)
        if not text:
            return ''
        lowered = text.lower()
        if lowered in _GENERIC_SOURCE_NAMES or lowered in _DEBRID_IDENTITY_NAMES:
            return ''
        text = MULTI_WS_RE.sub(' ', text.replace('|', ' ').replace('/', ' ')).strip(' -_.')
        return text.upper() if text else ''

    for value in structured:
        clean = _usable(value)
        if clean:
            return clean

    formatted_candidates = []
    for raw in (row.get('description'), row.get('name')):
        text = str(raw or '')[:1536]
        if text:
            formatted_candidates.extend(_ADDON_MARKER_RE.findall(text))
            formatted_candidates.extend(_ADDON_PREFIX_RE.findall(text))
    for value in formatted_candidates:
        clean = _usable(value)
        if clean:
            return clean

    for value in (
            provider_name, row.get('provider'),
            hints.get('provider') if isinstance(hints, dict) else '',
            row.get('source'), hints.get('source') if isinstance(hints, dict) else ''):
        clean = _usable(value)
        if clean:
            return clean
    return (provider_name or 'ADDON').upper()

_INDEXER_PATTERNS = (
    (r'\bnzb\s*geek\b', 'NZBGEEK'),
    (r'\bdrunken\s*slug\b', 'DRUNKENSLUG'),
    (r'\bnzb\s*finder\b', 'NZBFINDER'),
    (r'\balt\s*hub\b', 'ALTHUB'),
    (r'\bdog\s*nzb\b', 'DOGNZB'),
    (r'\bomgwtf(?:nzbs?)?\b', 'OMGWTFNZBS'),
    (r'\bab\s*nzb\b', 'ABNZB'),
    (r'\btabula\s*rasa\b', 'TABULA RASA'),
    (r'\bnzb\s*\.\s*su\b', 'NZB.SU'),
    (r'\bnzbforyou\b', 'NZBFORYOU'),
    (r'\bnewznab\b', 'NEWZNAB'),
)

def _identity_candidates(row, *keys):
    hints = row.get('behaviorHints') or {}
    for key in keys:
        for value in _iter_stream_values(row.get(key)):
            yield value
        if isinstance(hints, dict):
            for value in _iter_stream_values(hints.get(key)):
                yield value

def _extract_indexer_name(row, provider_name='', texts=None, addon_name=''):
    addon_name = addon_name or _extract_addon_name(row, provider_name, texts=texts)
    candidates = list(_identity_candidates(
        row, 'indexer', 'indexerName', 'sourceIndexer', 'tracker',
        'sourceSite', 'site', 'host'))
    candidates.extend(texts if texts is not None else _collect_stream_texts(row))
    blob = ' '.join(_normalize_ascii(v) for v in candidates if v)
    for pattern, label in _INDEXER_PATTERNS:
        if re.search(pattern, blob, re.I):
            return label
    # Structured indexer fields may contain a custom Newznab name/domain.
    for value in _identity_candidates(row, 'indexer', 'indexerName', 'sourceIndexer'):
        text = MULTI_WS_RE.sub(' ', _normalize_ascii(value).replace('|', ' ')).strip(' -_.')
        lowered = text.lower()
        if text and lowered not in ('usenet', 'nzb', 'nntp', 'newznab', 'unknown'):
            if text.upper() not in (addon_name, str(provider_name or '').upper()):
                return text.upper()
    return ''

_SERVICE_PATTERNS = (
    (r'\breal[ -]?debrid\b|\brd\+?\b', 'REAL-DEBRID'),
    (r'\ball[ -]?debrid\b|\bad\+?\b', 'ALLDEBRID'),
    (r'\bpremiumize\b|\bpm\+?\b', 'PREMIUMIZE'),
    (r'\btorbox\b|\btb\+?\b', 'TORBOX'),
    (r'\beasy[ -]?debrid\b|\bed\+?\b', 'EASYDEBRID'),
    (r'\beasynews\b', 'EASYNEWS'),
)

_SERVICE_BADGES = {
    'RD': 'RD+', 'REAL-DEBRID': 'RD+', 'REALDEBRID': 'RD+',
    'AD': 'AD+', 'ALLDEBRID': 'AD+', 'ALL-DEBRID': 'AD+',
    'PM': 'PM', 'PREMIUMIZE': 'PM',
    'TB': 'TB', 'TORBOX': 'TB',
    'ED': 'ED+', 'EASYDEBRID': 'ED+', 'EASY-DEBRID': 'ED+',
}

def _extract_service_name(row, texts=None):
    values = list(_identity_candidates(row, 'service', 'serviceName', 'debridService'))
    for value in values:
        text = _normalize_ascii(value)
        for pattern, label in _SERVICE_PATTERNS:
            if re.search(pattern, text, re.I):
                return label
        cleaned = MULTI_WS_RE.sub(' ', text.replace('|', ' ')).strip(' -_.')
        if cleaned and cleaned.lower() not in ('usenet', 'nzb', 'nntp', 'none', 'unknown'):
            return cleaned.upper()
    # AIOStreams formatter output often contains "SERVICE TorBox" only in
    # name/description. Reuse the already-collected text instead of rescanning.
    blob = ' '.join(texts if texts is not None else _collect_stream_texts(row))[:8192]
    for pattern, label in _SERVICE_PATTERNS:
        if re.search(pattern, blob, re.I):
            return label
    return ''

def _source_origin_line(row, provider_name, addon_name='', indexer_name='',
                        service_name='', provider_domain='', addon_domain=''):
    provider_label = MULTI_WS_RE.sub(' ', str(provider_name or 'Provider')).strip()
    addon_name = addon_name or _extract_addon_name(row, provider_name)
    indexer_name = indexer_name or _extract_indexer_name(
        row, provider_name, addon_name=addon_name)
    service_name = service_name or _extract_service_name(row)
    parts = []
    seen = set()
    for value in (provider_label, provider_domain, addon_name, addon_domain,
                  service_name, indexer_name):
        # v4.3.0: split composite candidates ('Emby • Emby') into tokens and
        # collapse repeated words inside each token ('EMBY EMBY' → 'EMBY') —
        # native servers named after their own product used to triple up.
        for token in re.split(r'[•·|]', str(value or '')):
            words, prev = [], ''
            for word in token.split():
                if word.lower() != prev:
                    words.append(word)
                prev = word.lower()
            token = ' '.join(words).strip()
            key = token.lower()
            if token and key not in seen:
                seen.add(key)
                parts.append(token)
    return '  •  '.join(parts)

def _source_identity_line(source_type, provider_name, addon_name='',
                          indexer_name='', service_name=''):
    """Short, scan-friendly identity with the useful facts first.

    The old origin line started with provider/domain details, pushing the
    indexer beyond the visible part of the row. Keep routing data untouched,
    but present transport -> indexer -> service -> addon so USENET and DEBRID
    are immediately distinguishable on a TV screen.
    """
    try:
        type_label = str((source_type or ('', '', ''))[1] or '').strip()
    except Exception:
        type_label = ''
    parts, seen = [], set()
    for value in (type_label, indexer_name, service_name, addon_name,
                  provider_name):
        value = MULTI_WS_RE.sub(' ', str(value or '')).strip(' •|')
        key = value.casefold()
        if value and key not in seen:
            seen.add(key)
            parts.append(value)
    return '  •  '.join(parts)

def _site_from_url(row):
    for key in ('url', 'externalUrl'):
        value = row.get(key)
        if not value:
            continue
        try:
            host = urlparse(str(value)).netloc.lower()
        except Exception:
            host = ''
        if host:
            host = host.split('@')[-1]
            if host.startswith('www.'):
                host = host[4:]
            return host.upper()
    return ''

def _extract_site(row, provider_name, addon_name=''):
    addon_name = addon_name or _extract_addon_name(row, provider_name)
    url_site = _site_from_url(row)
    candidates = [
        row.get('site'), row.get('host'), row.get('tracker'), row.get('sourceSite'),
        (row.get('behaviorHints') or {}).get('site') if isinstance(row.get('behaviorHints'), dict) else '',
    ]
    for value in candidates:
        text = _normalize_ascii(value)
        if not text:
            continue
        lowered = text.lower()
        if 'direct play' in lowered or 'transcode' in lowered:
            continue
        text = text.replace('|', ' ').replace('/', ' ')
        text = MULTI_WS_RE.sub(' ', text).strip(' -_.')
        if text and text.upper() != addon_name:
            return text.upper()
    if url_site and url_site.upper() != addon_name:
        return url_site.upper()
    return addon_name

def _stream_display_name(row):
    candidates = [
        row.get('folderName'), row.get('filename'), row.get('fileName'),
        (row.get('behaviorHints') or {}).get('filename') if isinstance(row.get('behaviorHints'), dict) else '',
        row.get('releaseTitle'), row.get('release'), row.get('title'), row.get('name'), row.get('description')
    ]
    for value in candidates:
        if value:
            text = _filename_basename(value)
            if text:
                return text.upper()
    return 'STREAM'

_FILENAME_LANG_HINTS = [
    ('arabic',     'ar'), ('عربي',     'ar'), ('عربية',    'ar'), ('ara',  'ar'), ('.ar.', 'ar'), ('-ar-', 'ar'), ('_ar_', 'ar'),
    ('english',    'en'), ('eng',      'en'), ('.en.', 'en'), ('-en-', 'en'), ('_en_', 'en'),
    ('french',     'fr'), ('français', 'fr'), ('francais', 'fr'), ('fre',  'fr'), ('fra',  'fr'), ('.fr.', 'fr'),
    ('spanish',    'es'), ('español',  'es'), ('espanol',  'es'), ('spa',  'es'), ('.es.', 'es'),
    ('german',     'de'), ('deutsch',  'de'), ('ger',  'de'), ('deu',  'de'), ('.de.', 'de'),
    ('italian',    'it'), ('italiano', 'it'), ('ita',  'it'), ('.it.', 'it'),
    ('portuguese', 'pt'), ('portugues','pt'), ('por',  'pt'), ('.pt.', 'pt'),
    ('brazilian',  'pt-br'), ('portuguese-br','pt-br'), ('pob','pt-br'), ('pt-br','pt-br'), ('.pb.', 'pt-br'),
    ('turkish',    'tr'), ('turkce',   'tr'), ('türkçe',   'tr'), ('tur',  'tr'), ('.tr.', 'tr'),
    ('russian',    'ru'), ('russky',   'ru'), ('rus',  'ru'), ('.ru.', 'ru'),
    ('japanese',   'ja'), ('jpn',  'ja'), ('.ja.', 'ja'), ('.jp.', 'ja'),
    ('korean',     'ko'), ('kor',  'ko'), ('.ko.', 'ko'), ('.kr.', 'ko'),
    ('chinese',    'zh'), ('chi',  'zh'), ('zho',  'zh'), ('.zh.', 'zh'), ('.cn.', 'zh'),
    ('hindi',      'hi'), ('hin',  'hi'), ('.hi.', 'hi'),
    ('persian',    'fa'), ('farsi','fa'), ('fas',  'fa'), ('per',  'fa'), ('.fa.', 'fa'),
]

def _stream_badges(video_bits, audio_bits, subtitles):
    wanted = ['2160P', '1080P', '720P', 'DV', 'HDR10+', 'HDR10', 'HDR', 'HEVC', 'AV1', 'ATMOS', 'TRUEHD', 'DTS-HD', 'DTS-X', 'DD+', 'DD', '5.1', '7.1', 'MULTI', 'DUBBED', 'SUBS']
    available = [str(x).upper() for x in (video_bits or []) + (audio_bits or [])]
    tags = []
    for key in wanted:
        if key in available and key not in tags:
            tags.append(key)
    if subtitles and 'SUBS' not in tags:
        tags.append('SUBS')
    return ' • '.join(tags[:8])

def _tags_from_fact_lists(video_bits, audio_bits, row=None):
    """Build the UI tag contract from already parsed values; no regex pass."""
    video = [str(x or '').upper() for x in (video_bits or [])]
    audio = [str(x or '').upper() for x in (audio_bits or [])]
    tags = {}
    source = []
    for marker in ('REMUX', 'BLURAY', 'WEB-DL', 'WEBDL', 'WEBRIP', 'HDTV', 'DVD', 'CAM'):
        if any(marker in value for value in video):
            source.append(marker)
    encode = [x for x in video if x in ('HEVC', 'H264', 'H.264', 'AVC', 'AV1', 'XVID')]
    visual = [x for x in video if x in ('DV', 'HDR10+', 'HDR10', 'HDR', 'HLG', 'IMAX', '10BIT', '3D')]
    audio_codec = [x for x in audio if x in ('ATMOS', 'TRUEHD', 'DTS-X', 'DTS-HD MA', 'DTS-HD', 'DTS', 'DD+', 'DD', 'AC3', 'FLAC', 'AAC', 'OPUS')]
    channels = [x for x in audio if x in ('7.1', '5.1', '2.0', '8CH')]
    if source:
        tags['source'] = source[:1]
    if encode:
        tags['encode'] = encode[:1]
    if visual:
        tags['visual'] = visual[:3]
    if audio_codec:
        tags['audio'] = audio_codec[:2]
    if channels:
        tags['channels'] = channels[:1]

    langs = []
    for value in _iter_stream_values((row or {}).get('languages')):
        clean = MULTI_WS_RE.sub(' ', str(value or '')).strip()
        if clean and clean not in langs:
            langs.append(clean)
    for token, label in (('ARABIC', 'عربي'), ('ENGLISH', 'EN'),
                         ('RUSSIAN', 'RU'), ('MULTI', 'Multi')):
        if token in audio and label not in langs:
            langs.append(label)
    if langs:
        tags['languages'] = langs[:4]
    return tags

def _source_type_from_formatter(value):
    raw = str(value or '').strip().lower()
    if 'usenet' in raw or raw in ('nzb', 'nntp'):
        key = 'usenet'
    elif 'debrid' in raw:
        key = 'debrid'
    elif raw in ('p2p', 'torrent') or 'torrent' in raw:
        key = 'torrent'
    elif raw:
        key = 'direct'
    else:
        return None
    return (key,) + _SOURCE_TYPE_STYLES[key]

def _stream_facts(row, provider_name, provider_origin=''):
    row = row or {}
    hints = row.get('behaviorHints') or {}
    formatted = _parse_formatter_fields(row)
    provider_domain = ''
    safe_provider_origin = ''
    safe_provider_origin = _safe_http_origin(provider_origin)
    try:
        provider_domain = urlparse(safe_provider_origin).netloc
    except Exception:
        provider_domain = ''
    if provider_domain.startswith('www.'):
        provider_domain = provider_domain[4:]
    addon_url = ''
    addon_domain = ''

    if formatted:
        # Fast AIOStreams path: use its parsed formatter values directly.
        display_name = (formatted.get('file') or
                        ((hints.get('filename') if isinstance(hints, dict) else '') or '') or
                        formatted.get('title') or _stream_display_name(row))
        video_bits = _formatter_fact_list(formatted.get('video'))
        audio_bits = _formatter_fact_list(formatted.get('audio'))
        size = (_extract_size(formatted.get('size')) or str(formatted.get('size') or '').strip()
                # v5.10.297: a formatter without a size field still sends the bytes
                or _extract_size(hints.get('videoSize') if isinstance(hints, dict) else None,
                                 row.get('size'), row.get('videoSize')))
        addon_name = _normalize_ascii(formatted.get('source') or formatted.get('addon') or '')
        addon_name = addon_name.upper() if addon_name else _extract_addon_name(row, provider_name, texts=[])
        indexer_name = _normalize_ascii(formatted.get('indexer') or '').upper()
        service_name = _normalize_ascii(formatted.get('service') or '').upper()
        addon_url = _safe_http_origin(formatted.get('url'))
        try:
            addon_domain = urlparse(addon_url).netloc
        except Exception:
            addon_domain = ''
        if addon_domain.startswith('www.'):
            addon_domain = addon_domain[4:]
        site = _extract_site(row, provider_name, addon_name=addon_name)
        # v4.6.9: the raw regex scan is BACK as a fallback on the AIO path.
        # "No raw scan on the AIO path" assumed the formatter always supplies
        # video/audio facts — but when the user's AIOStreams formatter preset
        # omits or renames those labelled fields, the bits came back empty,
        # and since the badge builder only emits a tag when it appears in
        # video_bits/audio_bits, the WHOLE badge row vanished (empty in every
        # device screenshot since 4.5.x). Formatter values stay authoritative
        # whenever present; the name/raw regex pass only fills the gap.
        raw_blob = ''
        if not (video_bits or audio_bits):
            _fallback_blob = ' | '.join(_collect_stream_texts(row))[:8192]
            if not video_bits:
                video_bits = _extract_video_bits(_fallback_blob, display_name)
            if not audio_bits:
                audio_bits = _extract_audio_bits(_fallback_blob, display_name)
        source_type = _source_type_from_formatter(formatted.get('type'))
    else:
        # Lightweight compatibility fallback for ordinary Stremio addons.
        values = _collect_stream_texts(row)
        raw_blob = ' | '.join(values)[:8192]
        display_name = _stream_display_name(row)
        addon_name = _extract_addon_name(row, provider_name, texts=values)
        indexer_name = _extract_indexer_name(
            row, provider_name, texts=values, addon_name=addon_name)
        service_name = _extract_service_name(row, texts=values)
        for candidate in _identity_candidates(
                row, 'manifestUrl', 'manifest_url', 'addonUrl', 'addon_url'):
            addon_url = _safe_http_origin(candidate)
            if addon_url:
                break
        try:
            addon_domain = urlparse(addon_url).netloc
        except Exception:
            addon_domain = ''
        if addon_domain.startswith('www.'):
            addon_domain = addon_domain[4:]
        site = _extract_site(row, provider_name, addon_name=addon_name)
        size = _extract_size(
            row.get('size'), row.get('videoSize'),
            hints.get('videoSize') if isinstance(hints, dict) else None,
            hints.get('size') if isinstance(hints, dict) else None,
        ) or _extract_size(raw_blob)
        # One video and one audio pass over one bounded string. v4.2.1 ran
        # these extractors per field and then invoked a second parser again.
        video_bits = _extract_video_bits(raw_blob, display_name)
        audio_bits = _extract_audio_bits(raw_blob, display_name)
        source_type = None

    # v5.10.204: AIOStreams' own data (streamData, sent to its clients)
    # names the type, the debrid service and the indexer exactly
    _sd = row.get('streamData') if isinstance(row.get('streamData'), dict) else {}
    if _sd:
        _sd_service = _sd.get('service') if isinstance(_sd.get('service'), dict) else {}
        if _sd_service.get('id') and not service_name:
            service_name = _normalize_ascii(str(_sd_service['id'])).upper()
        if _sd.get('indexer') and not indexer_name:
            indexer_name = _normalize_ascii(str(_sd['indexer'])).upper()
        _sd_type = _source_type_from_formatter(_sd.get('type'))
        if _sd_type:
            source_type = _sd_type
    subtitles = row.get('subtitles') or []
    # v5.10.676: Arabic sound and Arabic subtitles, each a fact of its own
    try:
        _pf = _sd.get('parsedFile') if isinstance(_sd.get('parsedFile'), dict) else {}
        _ar = _sf.arabic_tracks(
            texts=(display_name, row.get('name'), row.get('title'), row.get('description'),
                   hints.get('filename') if isinstance(hints, dict) else ''),
            languages=(list(_iter_stream_values(row.get('languages'))) + list(_iter_stream_values(_pf.get('languages')))
                       + list(_iter_stream_values(_sd.get('languages')))),
            subtitle_langs=[s.get('lang') for s in subtitles if isinstance(s, dict)],
            formatter_lang=formatted.get('lang') or '', formatter_subs=formatted.get('subs') or '')
        if _ar:
            audio_bits = list(audio_bits) + [t for t in _ar if t not in audio_bits]
    except Exception:
        pass
    badges = _stream_badges(video_bits, audio_bits, subtitles)
    if formatted or (_sd and service_name):
        provider_badge = _SERVICE_BADGES.get(service_name.upper())
        if not provider_badge:
            provider_badge = (service_name[:12] if service_name else
                              _provider_badge(row, provider_name, text_blob=' '))
    else:
        provider_badge = _provider_badge(
            row, provider_name, text_blob=raw_blob)
    if source_type is None:
        source_type = _stream_source_type(
            row, provider_name, text_blob=raw_blob,
            provider_badge=provider_badge)
    # AIOStreams may expose the delivery service as ``TYPE debrid`` even when
    # the underlying result is an NZB/Usenet row.  The indexer is the stronger
    # transport signal: EASYNEWS, ALTHUB, NZBGEEK, etc. must remain USENET in
    # the chip, count and type filter.  Keep the debrid/cache service visible
    # separately in ``service_name`` instead of letting it overwrite origin.
    source_type = _source_type_with_identity(
        source_type, indexer_name, service_name, addon_name, site)
    source_identity_line = _source_identity_line(
        source_type, provider_name, addon_name=addon_name,
        indexer_name=indexer_name, service_name=service_name)
    tags = _tags_from_fact_lists(video_bits, audio_bits, row=row)
    if formatted.get('lang'):
        formatter_langs = [
            part.strip() for part in
            re.split(r'\s*(?:/|\||\u2022|\u00b7)\s*', formatted.get('lang'))
            if part.strip()
        ]
        if formatter_langs:
            tags['languages'] = formatter_langs[:6]
    origin_line = _source_origin_line(
        row, provider_name, addon_name=addon_name,
        indexer_name=indexer_name, service_name=service_name,
        provider_domain=provider_domain, addon_domain=addon_domain)
    codec = next((x for x in video_bits if x in ('HEVC', 'H264', 'AV1')), '')
    audio = next((x for x in audio_bits if x in (
        'ATMOS', 'TRUEHD', 'DTS-X', 'DTS-HD', 'DTS', 'DD+', 'DD', 'AC3',
        'FLAC', 'AAC', 'OPUS')), '')
    hdr = next((x for x in video_bits if x in ('DV', 'HDR10+', 'HDR10', 'HDR')), '')
    return {
        'display_name': display_name,
        'site': site,
        'addon': addon_name,
        'indexer': indexer_name,
        'service': service_name,
        'origin_line': origin_line,
        'provider_domain': provider_domain,
        'provider_url': safe_provider_origin,
        'addon_domain': addon_domain,
        'addon_url': addon_url,
        'provider_badge': provider_badge,
        'size': size,
        'video_bits': video_bits,
        'audio_bits': audio_bits,
        'subtitles': subtitles,
        'badges': badges,
        'tags': tags,
        'source_type': source_type,
        'source_identity_line': source_identity_line,
        'codec': codec,
        'audio': audio,
        'hdr': hdr,
        '_raw_blob': raw_blob,
        '_formatter': formatted,
    }

def _stream_label(row, provider_name, index=None, facts=None):
    facts = facts or _stream_facts(row, provider_name)
    display_name = facts['display_name']
    site = facts['site']
    size = facts['size']
    video_bits = facts['video_bits']
    audio_bits = facts['audio_bits']
    subtitles = facts['subtitles']
    subs = _subtitles_summary(subtitles)
    badges = facts['badges']
    formatted = facts.get('_formatter') or {}
    description = ('' if formatted else
                   _normalize_ascii(row.get('description') or ''))
    title = _normalize_ascii(
        formatted.get('title') or row.get('title') or '')

    prefix = ('%02d. ' % int(index)) if index else ''
    label = '[B]%s%s[/B]' % (prefix, display_name)

    line2 = []
    if size:
        line2.append('SIZE: %s' % size)
    line2.append('VIDEO: %s' % (' | '.join(video_bits[:6]) if video_bits else '--'))
    line2.append('AUDIO: %s' % (' | '.join(audio_bits[:6]) if audio_bits else '--'))
    if site:
        line2.append('SITE: %s' % site)
    if badges:
        line2.append('TAGS: %s' % badges)
    label2 = '    '.join(line2)

    plot_lines = []
    if title and title.upper() != display_name:
        plot_lines.append(title)
    if description and description.upper() not in [x.upper() for x in plot_lines]:
        plot_lines.append(description)
    if subs:
        plot_lines.append('Subtitles: %s' % subs)
    plot = '\n'.join(plot_lines) or display_name
    return label, label2, plot

def _quality_badge(video_bits):
    bits = [str(x).upper() for x in (video_bits or [])]
    if '2160P' in bits or '4K' in bits:
        return '4K', 'FF0891B2'
    if '1080P' in bits:
        return '1080P', 'FF2563EB'
    if '720P' in bits:
        return '720P', 'FF059669'
    if '480P' in bits:
        return '480P', 'FFD97706'
    # v5.10.482: what a small site's copies come in
    for low in ('360P', '320P', '240P'):
        if low in bits:
            return low, 'FF92400E'
    return '--', 'FF475569'

PLEX_COLOR = 'FFE5A00D'   # Plex brand gold

EMBY_COLOR = 'FF52B54B'   # Emby brand green

_DEDUP_EXT_RE = re.compile(
    r'\.(mkv|mp4|avi|mov|wmv|flv|webm|m4v|mpg|mpeg|3gp|m2ts|ts|vob|ogv|divx|xvid|rmvb|asf|mka)$',
    re.I)

_DEDUP_NONALNUM_RE = re.compile(r'[^0-9a-z\u0600-\u06ff+]', re.I)

def _dedup_geometric_bucket(value, round_pct=10):
    """Bucket a number so near-identical sizes share a key (AIOStreams)."""
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        return ''
    if value <= 0:
        return ''
    step = math.log(1.0 + round_pct / 100.0)
    index = round(math.log(value) / step)
    return str(int(round(math.exp(index * step))))

def _dedup_keys(entry):
    """The set of identity keys this source row is known by."""
    keys = set()

    name = str(entry.get('filename') or entry.get('name') or '').strip()
    if name:
        base = _DEDUP_EXT_RE.sub('', name)
        base = _DEDUP_NONALNUM_RE.sub('', base).lower()
        if len(base) >= 8:      # too short to be a trustworthy identity
            keys.add('f:%s' % base)

    info_hash = str(entry.get('info_hash') or '').strip().lower()
    if len(info_hash) >= 32:
        keys.add('h:%s|%s' % (info_hash, entry.get('file_idx') or 0))

    # The size fingerprint is a FALLBACK ONLY. AIOStreams defaults to
    # ['filename', 'infoHash'] and treats smart-detect as opt-in, for good
    # reason: two DIFFERENT films that happen to share a size and a resolution
    # would otherwise be merged into one. It is used here only when the row
    # carries no filename and no hash — i.e. when there is nothing else to
    # identify it by.
    size_bucket = _dedup_geometric_bucket(entry.get('size_bytes')) if not keys else ''
    if size_bucket:
        keys.add('s:%s|%s|%s|%s|%s' % (
            size_bucket,
            str(entry.get('quality') or '').lower(),
            str(entry.get('video_codec') or '').lower(),
            str(entry.get('audio') or '').lower(),
            str(entry.get('hdr') or '').lower(),
        ))
    return keys

def _dedup_rank(entry, priority):
    """Lower sorts first: the copy the user should keep."""
    provider = str(entry.get('provider_name_raw') or entry.get('addon') or '')
    native = 0 if provider.startswith(('Plex \u2022 ', 'Emby \u2022 ', 'Silo \u2022 ')) else 1
    try:
        order = priority.index(provider.lower())
    except ValueError:
        order = len(priority)
    try:
        size = -int(entry.get('size_bytes') or 0)      # bigger file wins a tie
    except (TypeError, ValueError):
        size = 0
    return (native, order, size)

def dedupe_stream_entries(entries, mode='single', priority=None):
    """Collapse duplicate source rows. Returns (kept, removed_count)."""
    entries = list(entries or [])
    if mode == 'off' or len(entries) < 2:
        return entries, 0
    priority = [str(p).lower() for p in (priority or [])]

    parent = list(range(len(entries)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    seen = {}
    for index, entry in enumerate(entries):
        for key in _dedup_keys(entry):
            if key in seen:
                union(seen[key], index)      # transitive, like AIOStreams' DSU
            else:
                seen[key] = index

    groups = {}
    for index in range(len(entries)):
        groups.setdefault(find(index), []).append(index)

    kept_indexes = set()
    for members in groups.values():
        if len(members) == 1:
            kept_indexes.add(members[0])
            continue
        if mode == 'per_addon':
            by_addon = {}
            for index in members:
                addon = str(entries[index].get('provider_name_raw') or '?')
                current = by_addon.get(addon)
                if current is None or _dedup_rank(entries[index], priority) < _dedup_rank(entries[current], priority):
                    by_addon[addon] = index
            kept_indexes.update(by_addon.values())
        else:
            kept_indexes.add(min(members, key=lambda i: _dedup_rank(entries[i], priority)))

    kept = [entry for index, entry in enumerate(entries) if index in kept_indexes]
    removed = len(entries) - len(kept)
    if removed:
        try:
            xbmc.log('[DexHub] source dedup: %d -> %d (%d duplicates removed, mode=%s)'
                     % (len(entries), len(kept), removed, mode), xbmc.LOGINFO)
        except Exception:
            pass
    return kept, removed

def _dedup_mode():
    """Cross-addon dedupe mode, from settings.

    The source window is an inventory, not a shortlist: two identical
    filenames from DIFFERENT addons can still be different servers, paths,
    encodes, subtitle sets or access routes, so the default stays 'off'.
    Repeated rows from the SAME provider are handled separately and
    unconditionally by _collapse_repeated_provider_rows.
    """
    # --- dexhub-406-patch --- honour the setting instead of ignoring it
    try:
        raw = str(ADDON.getSetting('source_dedup_mode') or '').strip().lower()
        # v5.10.607 (the user: "gather them together and drop the repeated ones"): the same file
        # from several add-ons is one row (Dexstreams/AIOStreams asks Torrentio, Comet, MediaFusion...
        # that are linked here too); switched on once for every install, the setting still rules after
        if ADDON.getSetting('source_dedup_v607') != 'true':
            ADDON.setSetting('source_dedup_v607', 'true')
            if raw in ('', 'off'):
                ADDON.setSetting('source_dedup_mode', 'Single best')
                raw = 'single best'
    except Exception:
        return 'off'
    if raw.startswith('single'):
        return 'single'
    if raw.startswith('one per'):
        return 'per_addon'
    return 'off'

_SEP = r'[ .\-_\[\]()]'

_TAG_PATTERNS = {
    'visual': [
        ('DV', r'do?(lby)?%s?vi?(sion)?|(?<![a-z])dv(?![a-z])' % _SEP),
        ('HDR10+', r'hdr%s?10%s?(\+|p(lus)?)' % (_SEP, _SEP)),
        ('HDR', r'(?<![a-z])hdr(?![a-z+])'),
        ('HLG', r'(?<![a-z])hlg(?![a-z])'),
        ('IMAX', r'(?<![a-z])imax(?![a-z])'),
        ('10bit', r'10%s?bit|hi10p?' % _SEP),
        ('3D', r'(?<![a-z0-9])3%s?d(?![a-z])' % _SEP),
    ],
    'audio': [
        ('Atmos', r'(?<![a-z])atmos(?![a-z])|ddpa\d?'),
        ('DTS-X', r'dts%s?x(?![a-z])' % _SEP),
        ('DTS-HD MA', r'dts%s?hd%s?ma' % (_SEP, _SEP)),
        ('DTS-HD', r'dts%s?hd(?!%s?ma)' % (_SEP, _SEP)),
        ('TrueHD', r'true%s?hd' % _SEP),
        ('DTS', r'(?<![a-z])dts(?![a-z:%s-])' % _SEP),
        ('DD+', r'(?<![a-z])(dd%s?(\+|p)|e%s?ac%s?3)(?![a-z])' % (_SEP, _SEP, _SEP)),
        ('DD', r'(?<![a-z+])(dd|ac%s?3)(?![a-z+])' % _SEP),
        ('FLAC', r'(?<![a-z])flac(?![a-z])'),
        ('AAC', r'(?<![a-z])aac(?![a-z])'),
    ],
    'channels': [
        # The lookbehind matters: without it "720p" yielded a phantom "2.0"
        # channel layout (the "20" inside 720).
        ('7.1', r'(?<![0-9])7%s?1(ch)?(?![0-9])' % _SEP),
        ('5.1', r'(?<![0-9])5%s?1(ch)?(?![0-9])' % _SEP),
        ('2.0', r'(?<![0-9])2%s?0(ch)?(?![0-9])' % _SEP),
    ],
    'encode': [
        ('HEVC', r'hevc|[xh]%s?265' % _SEP),
        ('AV1', r'(?<![a-z])av1(?![a-z])'),
        ('H.264', r'(?<![a-z])avc(?![a-z])|[xh]%s?264' % _SEP),
        ('XviD', r'(?<![a-z])xvid(?![a-z])'),
    ],
    'source': [
        ('REMUX', r'(?<![a-z])remux(?![a-z])'),
        ('BluRay', r'blu%s?ray|(?<![a-z])b[dr]%s?rip(?![a-z])' % (_SEP, _SEP)),
        ('WEB-DL', r'web%s?dl' % _SEP),
        ('WEBRip', r'web%s?rip' % _SEP),
        ('WEB', r'(?<![a-z])web(?![a-z-])'),
        ('HDTV', r'(?<![a-z])hd%s?tv(?![a-z])' % _SEP),
        ('DVDRip', r'dvd%s?rip' % _SEP),
        ('CAM', r'(?<![a-z])(cam|ts|telesync|hdcam)(?![a-z])'),
    ],
}

_LANG_PATTERNS = [
    ('\u0639\u0631\u0628\u064a', r'(?<![a-z])(arabic|arab|ara|\u0639\u0631\u0628\u064a|\u0645\u062f\u0628\u0644\u062c|\u0645\u062a\u0631\u062c\u0645)(?![a-z])'),
    ('Multi', r'(?<![a-z])multi(?![a-z])|dual%s?audio' % _SEP),
    ('EN', r'(?<![a-z])(english|eng)(?![a-z])'),
    ('FR', r'(?<![a-z])(french|fre|vff|vfq)(?![a-z])'),
    ('ES', r'(?<![a-z])(spanish|spa|esp|castellano|latino)(?![a-z])'),
    ('DE', r'(?<![a-z])(german|ger|deu)(?![a-z])'),
    ('IT', r'(?<![a-z])(italian|ita)(?![a-z])'),
    ('RU', r'(?<![a-z])(russian|rus)(?![a-z])'),
    ('TR', r'(?<![a-z])(turkish|tur)(?![a-z])'),
    ('HI', r'(?<![a-z])(hindi|hin)(?![a-z])'),
    ('JP', r'(?<![a-z])(japanese|jap|jpn)(?![a-z])'),
    ('KR', r'(?<![a-z])(korean|kor)(?![a-z])'),
]

_TAG_RES = []           # v5.10.188: compiled at their first use (44 patterns at every import)


def _tag_res():
    """(the tag patterns by kind, the language patterns), compiled once."""
    if not _TAG_RES:
        _TAG_RES.append((
            {kind: [(label, re.compile(pattern, re.I | re.U)) for label, pattern in patterns]
             for kind, patterns in _TAG_PATTERNS.items()},
            [(label, re.compile(pattern, re.I | re.U)) for label, pattern in _LANG_PATTERNS]))
    return _TAG_RES[0]


_GROUP_RE = re.compile(r'(?:^|[-\[])\s*([A-Za-z0-9]{2,20})\s*$')

def stream_tag_line(tags, size_label='', provider=''):
    """The badges a user actually reads, in the order they care about."""
    bits = []
    if provider:
        bits.append(provider)
    for key in ('source', 'encode'):
        if tags.get(key):
            bits.append(tags[key][0])
    for label in (tags.get('visual') or [])[:2]:
        bits.append(label)
    if tags.get('audio'):
        audio = tags['audio'][0]
        if tags.get('channels'):
            audio += ' ' + tags['channels'][0]
        bits.append(audio)
    elif tags.get('channels'):
        bits.append(tags['channels'][0])
    for label in (tags.get('languages') or [])[:3]:
        bits.append(label)
    if size_label and size_label != '--':
        bits.append(size_label)
    return ' \u00b7 '.join(bits)

def _provider_badge(row, provider_name, text_blob=''):
    # v3.9.185: the built-in media servers get their own clean badge. Without
    # this they fell through to the generic branch and rendered as the mangled
    # 'PLEX HOM' / 'EMBY • H' (name truncated at 8 chars).
    # v3.9.198: match the NATIVE server providers only. The old
    # startswith('Plex') also caught the PlexBridge / Plexio *Stremio addons*,
    # which are something else entirely, and mislabelled them as native Plex.
    _name = str(provider_name or '')
    if _name.startswith('Plex \u2022 '):
        return 'PLEX'
    if _name.startswith('Emby \u2022 '):
        return 'EMBY'
    if text_blob:
        text = _normalize_ascii(text_blob).lower()
    else:
        values = _collect_stream_texts(row)
        values.append(provider_name)
        text = ' '.join(_normalize_ascii(v).lower() for v in values if v)[:8192]
    if 'realdebrid' in text or 'rd+' in text or re.search(r'\brd\+?\b', text):
        return 'RD+'
    if 'alldebrid' in text or re.search(r'\bad\+?\b', text):
        return 'AD+'
    if 'premiumize' in text or re.search(r'\bpm\+?\b', text):
        return 'PM'
    if 'torbox' in text or re.search(r'\btb\+?\b', text):
        return 'TB'
    if 'easydebrid' in text or 'ed+' in text:
        return 'ED+'
    cleaned = _normalize_ascii(provider_name or '')
    return (cleaned.upper()[:12] if cleaned else 'SRC')

_SOURCE_TYPE_STYLES = {
    'usenet':  ('USENET',  'FFD97706'),
    'debrid':  ('DEBRID',  'FF059669'),
    'torrent': ('TORRENT', 'FFDC2626'),
    'direct':  ('DIRECT',  'FF2563EB'),
    # v4.6.0: Plex and Emby no longer share one anonymous purple — they use
    # their brand colours (matching PLEX_COLOR / EMBY_COLOR above and the
    # static chip variants in sources_results.xml).
    'plex':    ('PLEX',    'FFE5A00D'),
    'emby':    ('EMBY',    'FF52B54B'),
    'silo':    ('SILO',    'FF7C3AED'),
}

_USENET_RE = re.compile(r'usenet|nzb|sabnzbd|newznab|easynews|eweka|newshosting|tweaknews|drunkenslug|althub|dognzb|omgwtf|binsearch|newsdemon|giganews|supernews|astraweb|usenetserver|newsgroup', re.I)

_TORRENT_HINT_RE = re.compile(r'\btorrent\w*\b|\bmagnet\b|\bseeders?\b|\bpeers?\b|\bp2p\b', re.I)

_DEBRID_BADGES = ('RD+', 'AD+', 'PM', 'TB', 'ED+')

def _source_type_with_identity(source_type, *identity_values):
    """Let a concrete Usenet identity override a generic delivery label."""
    try:
        current_key = str((source_type or ('',))[0] or '').lower()
    except Exception:
        current_key = ''
    # Never reinterpret native-library transports from their display text.
    if current_key in ('plex', 'emby', 'silo'):
        return source_type
    identity_blob = ' '.join(
        _normalize_ascii(value).lower() for value in identity_values if value)
    if identity_blob and _USENET_RE.search(identity_blob):
        return ('usenet',) + _SOURCE_TYPE_STYLES['usenet']
    return source_type

def _stream_source_type(row, provider_name, text_blob='', provider_badge=''):
    """Classify one raw stream row → (key, chip label, chip ARGB colour)."""
    hints = row.get('behaviorHints') or {}
    if isinstance(hints, dict) and hints.get('nativeProvider'):
        native = str(hints.get('nativeProvider') or '').lower()
        key = ('plex' if 'plex' in native else
               ('silo' if 'silo' in native else
                ('emby' if ('emby' in native or 'jellyfin' in native) else 'direct')))
        return (key,) + _SOURCE_TYPE_STYLES[key]
    _pname = str(provider_name or '')
    if _pname.startswith('Plex \u2022 '):
        return ('plex',) + _SOURCE_TYPE_STYLES['plex']
    if _pname.startswith('Emby \u2022 '):
        return ('emby',) + _SOURCE_TYPE_STYLES['emby']
    if _pname.startswith('Silo \u2022 '):
        return ('silo',) + _SOURCE_TYPE_STYLES['silo']
    # Structural marker first: several aggregators (AIOStreams included)
    # expose the transport as a literal field rather than words in the name.
    for _tf in (row.get('type'), row.get('sourceType'), row.get('transport'),
                (hints.get('type') if isinstance(hints, dict) else None),
                (hints.get('sourceType') if isinstance(hints, dict) else None)):
        if 'usenet' in str(_tf or '').lower():
            return ('usenet',) + _SOURCE_TYPE_STYLES['usenet']
    raw_text = str(text_blob or '')[:8192]
    if not raw_text:
        raw_text = ' '.join(_collect_stream_texts(row))[:8192]
    text_l = _normalize_ascii(raw_text).lower()
    if _USENET_RE.search(text_l):
        return ('usenet',) + _SOURCE_TYPE_STYLES['usenet']
    badge = provider_badge or _provider_badge(
        row, provider_name, text_blob=raw_text)
    if badge in _DEBRID_BADGES or 'debrid' in text_l or 'offcloud' in text_l or 'premiumize' in text_l or '\u26a1' in raw_text:
        return ('debrid',) + _SOURCE_TYPE_STYLES['debrid']
    info_hash = str(row.get('infoHash') or row.get('infohash') or (hints.get('infoHash') if isinstance(hints, dict) else '') or '')
    url = str(row.get('url') or row.get('externalUrl') or '')
    if info_hash or url.lower().startswith('magnet:') or _TORRENT_HINT_RE.search(text_l):
        return ('torrent',) + _SOURCE_TYPE_STYLES['torrent']
    return ('direct',) + _SOURCE_TYPE_STYLES['direct']

def _source_info_text(row, provider_name, facts=None, provider_origin=''):
    parts = []
    facts = facts or _stream_facts(
        row, provider_name, provider_origin=provider_origin)
    addon_name = facts.get('addon') or ''
    site_name = facts.get('site') or ''
    indexer_name = facts.get('indexer') or ''
    service_name = facts.get('service') or ''
    parts.append('provider: %s' % (provider_name or 'Provider'))
    safe_provider_url = facts.get('provider_url') or _safe_http_origin(provider_origin)
    if safe_provider_url:
        parts.append('provider URL: %s' % safe_provider_url)
    if addon_name:
        parts.append('addon: %s' % addon_name)
    if facts.get('addon_url'):
        parts.append('addon URL: %s' % facts.get('addon_url'))
    if service_name:
        parts.append('service: %s' % service_name)
    if indexer_name:
        parts.append('indexer: %s' % indexer_name)
    if site_name and site_name != addon_name:
        parts.append('site: %s' % site_name)
    detail_keys = ('name', 'title', 'filename')
    for key in detail_keys:
        val = row.get(key)
        if val:
            parts.append('%s: %s' % (key, _clean_stream_text(val)))
    formatted = facts.get('_formatter') or {}
    if formatted:
        for key in ('file', 'title', 'video', 'audio', 'size', 'lang', 'subs'):
            val = formatted.get(key)
            if val:
                parts.append('%s: %s' % (key, _clean_stream_text(val)))
    elif row.get('description'):
        parts.append('description: %s' % _clean_stream_text(row.get('description')))
    if row.get('subtitles'):
        parts.append('subtitles: %s' % _subtitles_summary(row.get('subtitles') or []))
    hints = row.get('behaviorHints') or {}
    if isinstance(hints, dict) and hints:
        # Keep the useful technical fields but never copy a tokenised manifest,
        # request headers or a huge opaque JSON blob into every ListItem.
        compact_hints = {}
        for key in ('filename', 'videoSize', 'bingeGroup', 'sourceType',
                    'quality', 'resolution', 'codec', 'audioChannels',
                    'nativeProvider', 'serverType'):
            value = hints.get(key)
            if value not in (None, '', [], {}):
                compact_hints[key] = value
        try:
            if compact_hints:
                parts.append('behaviorHints: %s' % json.dumps(
                    compact_hints, ensure_ascii=False, separators=(',', ':')))
        except Exception:
            pass
    return '\n'.join(parts)

_SUBS_TMP_DIRNAME = 'dexhub_subs'

def _companion_context_from_playback(ctx):
    hints = ctx.get('behaviorHints') or {}
    if not isinstance(hints, dict):
        hints = {}
    comp = {}
    for src, dst in (
        ('bootstrapUrl', 'bootstrapUrl'),
        ('companionUrl', 'companionUrl'),
        ('companionScrobbleUrl', 'companionScrobbleUrl'),
        ('companionUnscrobbleUrl', 'companionUnscrobbleUrl'),
        ('sessionIdentifier', 'sessionIdentifier'),
        ('playbackSessionId', 'playbackSessionId'),
        ('clientIdentifier', 'clientIdentifier'),
        ('plexDuration', 'duration_ms'),
        ('serverType', 'server_type'),
        ('serverUrl', 'server_url'),
        ('token', 'token'),
        ('itemId', 'item_id'),
        ('deviceId', 'device_id'),
        ('sessionId', 'session_id'),
        ('durationMs', 'duration_ms'),
    ):
        val = hints.get(src)
        if val not in (None, ''):
            comp[dst] = val
    if comp.get('duration_ms'):
        try:
            comp['duration_ms'] = int(float(comp['duration_ms']))
        except Exception:
            comp['duration_ms'] = int(ctx.get('duration_ms') or 0)
    elif ctx.get('duration_ms'):
        comp['duration_ms'] = int(ctx.get('duration_ms') or 0)
    if not comp.get('clientIdentifier'):
        comp['clientIdentifier'] = hints.get('clientIdentifier') or 'DexHub-Kodi'
    if comp.get('server_type') and isinstance(comp.get('server_type'), str):
        comp['server_type'] = comp['server_type'].lower()
    comp['deviceName'] = 'Kodi'
    comp['product'] = 'Dex Hub'
    if any(comp.get(k) for k in ('companionUrl', 'companionScrobbleUrl', 'companionUnscrobbleUrl')):
        return comp
    if all(ctx.get(k) for k in ('server_type', 'server_url', 'token')):
        direct = {
            'server_type': ctx.get('server_type'),
            'server_url': ctx.get('server_url'),
            'token': ctx.get('token'),
            'duration_ms': int(ctx.get('duration_ms') or 0),
        }
        for key in ('rating_key', 'client_id', 'device_name', 'product', 'product_version', 'item_id', 'device_id', 'session_id'):
            if ctx.get(key):
                direct[key] = ctx.get(key)
        return direct
    return {}

_SESSION_CTX_COPY_KEYS = (
    # The service ownership gate requires this identity on every handoff.
    # Losing it makes our own stream look foreign and disables resume/progress.
    'playback_uid', 'playback_created_at',
    'source_switch_pending', 'source_switch_captured_at', 'source_switch_reuse_subtitle',
    'media_type', 'canonical_id', 'video_id', 'title', 'show_title', 'year',
    'season', 'episode', 'imdb_id', 'tmdb_id', 'tvdb_id', 'provider_id',
    'source_provider_id', 'server_id', 'source_addon', 'source_indexer',
    'source_service', 'source_type', 'binge_group', 'behaviorHints',
    'show_imdb_id', 'show_tmdb_id', 'show_tvdb_id', 'external_ids',
    'introdb_post_start', 'episode_order', 'displayorder',
    'provider_name', 'provider_base_url', 'subtitles', 'stream_url', 'poster',
    'background', 'clearlogo', 'genre', 'rating', 'studio', 'premiered',
    'duration', 'duration_ms', 'kodi_info', 'cast', 'resume_seconds', 'resume_percent',
    'switch_subtitle_path', 'switch_subtitle_enabled', 'switch_subtitle_name',
    # --- direct-server reporting keys (v3.9.232) --------------------------
    # companion.get_reporter() builds its EmbyReporter/PlexReporter from the
    # SAVED SESSION, and needs (server_type, server_url, token) plus item_id
    # for Emby / rating_key for Plex.  None of them were copied here, so
    # get_reporter() returned None on the native-server path: no progress was
    # ever POSTed to /Sessions/Playing, Emby never marked anything as
    # in-progress, /Users/{id}/Items/Resume stayed empty, and Emby's Continue
    # Watching row was permanently blank.  (Plex only looked fine because the
    # Plex apps write their own progress.)
    'server_type', 'server_url', 'token', 'item_id', 'rating_key',
    'media_source_id', 'part_key', 'play_session_id', 'device_id', 'session_id', 'silo_session',
)

def _augment_session_ctx(target, ctx, fallback_keys, include_stream_url=True):
    """Copy live playback fields from ``ctx`` onto a session dict ``target``.

    Shared by both the companion-sync and the minimal (no-companion) branches
    of ``_play_with_context`` — previously duplicated verbatim.  Behaviour is
    identical to the original inline blocks:

      * only non-empty ctx values overwrite target keys,
      * ``include_stream_url=False`` skips the stream_url key so the caller's
        pre-seeded ``{'stream_url': ...}`` precedence is preserved,
      * source picker URL and next-episode hint are attached when available
        (picker-url failures are swallowed exactly as before),
      * automatic stream fallback is explicitly removed.  A failed source must
        never switch to a different source without the user's choice.
    """
    for key in _SESSION_CTX_COPY_KEYS:
        if key == 'stream_url' and not include_stream_url:
            continue
        if ctx.get(key) not in (None, ''):
            target[key] = ctx.get(key)
    target.pop('fallback_stream_keys', None)
    try:
        _picker_url = _source_picker_url_from_ctx(ctx)
        if _picker_url:
            target['source_picker_url'] = _picker_url
    except Exception:
        pass
    next_hint = ctx.get('next_episode') or _compute_next_episode_hint(ctx)
    if next_hint:
        target['next_episode'] = next_hint
    return target

def _publish_playback_art_properties(ctx):
    """Publish playback artwork/skin properties for the current item.

    Extracted verbatim from _play_with_context (v3.9.145). Writes the
    dexhub.* window properties, mirrors artwork onto the always-alive
    home window (Window 10000), and publishes Arctic Fuse / Arctic
    Zephyr skin properties. Property write ORDER is preserved exactly;
    several skins and the Kodi 22 safe-handoff path depend on it.
    Self-contained: reads only ctx, leaks no locals back to the caller.
    """
    # Always write clearlogo — even when empty — so stale art from the
    # previous item doesn't bleed through to the current one.
    _logo = ctx.get('clearlogo') or ''
    xbmcgui.Window(WINDOW_ID).setProperty('dexhub.clearlogo', _logo)
    xbmcgui.Window(WINDOW_ID).setProperty('clearlogo', _logo)
    xbmcgui.Window(WINDOW_ID).setProperty('tvshow.clearlogo', _logo)
    # v3.9.85: scrub the poster URL before propagating. Some Stremio
    # addons (notably the smaller anime/streaming providers) return
    # their own logo in the meta record's poster field when they have
    # no real poster for an item. Without this cleanup, that addon
    # logo would appear in Dex Hub's source-loading dialog, the source
    # picker hero, and the player overlay — looking broken because the
    # SAME logo appears for every item from that addon. See
    # _is_suspect_logo_poster for the detection heuristic.
    _clean_p = _clean_poster(ctx.get('poster') or '',
                              fallback=ctx.get('background') or '',
                              imdb_id=ctx.get('imdb_id') or '')
    _clean_fanart = ctx.get('background') or _clean_p or neutral_fanart()
    if _clean_p:
        xbmcgui.Window(WINDOW_ID).setProperty('dexhub.poster', _clean_p)
    xbmcgui.Window(WINDOW_ID).setProperty('dexhub.fanart', _clean_fanart)
    # Mirror the active playback artwork onto the always-alive home window as
    # well. Several skins/player overlays read artwork from Window(10000) or
    # global properties during fullscreen playback, not from our transient
    # custom source window. Without this mirror the clearlogo can be visible in
    # Dex Hub's source picker yet disappear once the actual player takes over.
    try:
        home = xbmcgui.Window(10000)
        logo_value = ctx.get('clearlogo') or ''
        poster_value = _clean_p   # v3.9.85: same scrubbed value used above
        fanart_value = _clean_fanart
        title_value = ctx.get('title') or ''
        plot_value = ctx.get('plot') or ''
        year_value = str(ctx.get('year') or '')
        genre_value = str(ctx.get('genre') or '')
        studio_value = str(ctx.get('studio') or '')
        rating_value = str(ctx.get('rating') or '')
        home.setProperty('dexhub.source.clearlogo', logo_value)
        home.setProperty('dexhub.source.poster', poster_value)
        home.setProperty('dexhub.source.thumb', poster_value)
        home.setProperty('dexhub.source.fanart', fanart_value)
        home.setProperty('dexhub.source.title', title_value)
        home.setProperty('dexhub.source.plot', plot_value)
        home.setProperty('dexhub.source.year', year_value)
        home.setProperty('dexhub.source.genre', genre_value)
        home.setProperty('dexhub.source.studio', studio_value)
        home.setProperty('dexhub.source.rating', rating_value)
        home.setProperty('dexhub.source.key', _source_art_identity_key(ctx))
        if _safe_playback_handoff_enabled():
            # Kodi 22 safe path: publish ONLY the lightweight logo properties
            # used by Arctic Fuse/skin player overlays.  Do not publish the full
            # poster/fanart/tvshow alias set here; that was the risky part on
            # CoreELEC Piers alpha.
            home.setProperty('clearlogo', logo_value)
            home.setProperty('logo', logo_value)
            home.setProperty('tvshow.clearlogo', logo_value)
            home.setProperty('ArcticFuse.NowPlaying.Logo', logo_value)
            home.setProperty('ArcticFuse.Player.Logo', logo_value)
            home.setProperty('ArcticFuse.CurrentlyPlaying', 'true' if logo_value else '')
        else:
            # Publish common global artwork keys too; many fullscreen skins read
            # these instead of the addon's namespaced properties during playback.
            home.setProperty('clearlogo', logo_value)
            home.setProperty('logo', logo_value)
            home.setProperty('tvshow.clearlogo', logo_value)
            home.setProperty('poster', poster_value)
            home.setProperty('thumb', poster_value)
            home.setProperty('fanart', fanart_value)
            home.setProperty('fanart_image', fanart_value)
            home.setProperty('landscape', fanart_value)
            home.setProperty('tvshow.poster', poster_value)
            home.setProperty('tvshow.fanart', fanart_value)
            home.setProperty('tvshow.landscape', fanart_value)
            home.setProperty('studio', studio_value)
            home.setProperty('genre', genre_value)
            home.setProperty('rating', rating_value)
            home.setProperty('tmdb_type', _tmdb_type_from_ctx(ctx))
            if ctx.get('tmdb_id'):
                home.setProperty('tmdb_id', str(ctx.get('tmdb_id')))
            if ctx.get('imdb_id'):
                home.setProperty('imdb_id', str(ctx.get('imdb_id')))
                home.setProperty('IMDBNumber', str(ctx.get('imdb_id')))
            if ctx.get('tvdb_id'):
                home.setProperty('tvdb_id', str(ctx.get('tvdb_id')))

            # ── Arctic Fuse 3 / Arctic Zephyr 2 skin properties ─────────────
            home.setProperty('ArcticFuse.NowPlaying.Logo',    logo_value)
            home.setProperty('ArcticFuse.NowPlaying.Thumb',   poster_value)
            home.setProperty('ArcticFuse.NowPlaying.Fanart',  fanart_value)
            home.setProperty('ArcticFuse.NowPlaying.Title',   title_value)
            home.setProperty('ArcticFuse.NowPlaying.Plot',    plot_value)
            home.setProperty('ArcticFuse.NowPlaying.Year',    year_value)
            home.setProperty('ArcticFuse.NowPlaying.Studio',  studio_value)
            home.setProperty('ArcticFuse.NowPlaying.Genre',   genre_value)
            home.setProperty('ArcticFuse.NowPlaying.Rating',  rating_value)
            home.setProperty('ArcticFuse.CurrentlyPlaying',   'true')
            home.setProperty('ArcticFuse.Player.Logo',        logo_value)
            home.setProperty('ArcticFuse.Player.Thumb',       poster_value)
            home.setProperty('ArcticFuse.Player.Fanart',      fanart_value)
            home.setProperty('ArcticFuse.Player.Studio',      studio_value)
            home.setProperty('ArcticFuse.Player.Genre',       genre_value)
            home.setProperty('ArcticFuse.Player.Rating',      rating_value)
            if ctx.get('season') and ctx.get('episode'):
                _ep_label = 'S%02dE%02d' % (int(ctx.get('season') or 0), int(ctx.get('episode') or 0))
                home.setProperty('ArcticFuse.NowPlaying.Episode', _ep_label)
                home.setProperty('ArcticFuse.Player.Episode',     _ep_label)
                _show = ctx.get('show_title') or title_value
                home.setProperty('ArcticFuse.NowPlaying.ShowTitle', _show)
                home.setProperty('ArcticFuse.Player.ShowTitle',     _show)
            else:
                home.clearProperty('ArcticFuse.NowPlaying.Episode')
                home.clearProperty('ArcticFuse.Player.Episode')
                home.clearProperty('ArcticFuse.NowPlaying.ShowTitle')
                home.clearProperty('ArcticFuse.Player.ShowTitle')
    except Exception:
        pass
    # 5.10.302: the Home's now-playing logo (kept until playback stops)
    try:
        from . import nowplaying as _np
        _np.publish(ctx, lookup=False)
    except Exception:
        pass

def _refresh_native_playback_context(ctx):
    """Refresh server-owned playback URLs immediately before handoff.

    Source results can stay open for minutes and Emby PlaybackInfo is session
    scoped. Refreshing here prevents stale MediaSource/PlaySession data from
    crashing direct play after the user spends time in the source picker.
    """
    ctx = dict(ctx or {})
    backend = str(ctx.get('server_type') or '').lower()
    if backend not in ('emby', 'silo', 'jellyfin'):
        return ctx
    if ctx.get('native_playback_resolved'):
        return ctx
    # `video_id` is the CANONICAL id (e.g. tt43595399 on the source-picker
    # path), NOT an Emby ItemId. Feeding an IMDb id to Emby's API makes every
    # PlaybackInfo/progress call fail. Only fall back to video_id when it does
    # not look like an external (imdb/tmdb/tvdb/anime) id.
    item_id = str(ctx.get('item_id') or '')
    if not item_id:
        _candidate = str(ctx.get('video_id') or '')
        if _candidate and not _candidate.lower().startswith(
                ('tt', 'tmdb:', 'tvdb:', 'kitsu:', 'mal:', 'anilist:')):
            item_id = _candidate

    server_url = str(ctx.get('server_url') or '')
    token = str(ctx.get('token') or '')
    if not (item_id and server_url and token):
        return ctx
    try:
        client = _server_client(backend)
        # v5.10.605: the account the source came from (an extra account's, by its token)
        from .account_slots import use as _slot_use, find as _slot_find
        _slot = _slot_find(backend, {'url': server_url, 'token': token})
        with _slot_use(backend, _slot):
            auth = client.account() or {}
        server = {
            'id': auth.get('user_id') or backend,
            'name': auth.get('server_name') or ('Silo' if backend == 'silo' else 'Emby'),
            'url': server_url,
            'token': token,
            'user_id': auth.get('user_id') or '',
            'backend': backend,
            'slot': _slot,
        }
        # v5.10.27: bound the refresh. It runs synchronously right before
        # Player.play, and the direct URL below is already a valid fallback.
        with emby_client.bounded_timeout(6):
            args = (server, item_id, str(ctx.get('media_source_id') or ''))
            resolved = (client.resolve_playback(*args, start_position=ctx.get('resume_seconds'))
                        if backend == 'silo' else client.resolve_playback(*args))
        if resolved.get('url'):
            ctx['stream_url'] = resolved.get('url')
        if resolved.get('media_source_id'):
            ctx['media_source_id'] = resolved.get('media_source_id')
        if resolved.get('play_session_id'):
            ctx['session_id'] = resolved.get('play_session_id')
        if resolved.get('silo_session'):
            ctx['silo_session'] = resolved['silo_session']
        version = resolved.get('version') or {}
        if version.get('subtitles'):
            ctx['subtitles'] = list(version.get('subtitles') or [])
        ctx['native_playback_resolved'] = True
    except Exception as exc:
        if backend == 'silo':
            raise
        # Keep the already-built direct URL as a compatibility fallback.
        try:
            xbmc.log('[DexHub] %s PlaybackInfo refresh failed; using direct fallback: %s' % (
                         backend.capitalize(), exc),
                     xbmc.LOGWARNING)
        except Exception:
            pass
    return ctx

def _play_with_context(ctx, stream_key='', fallback_keys=None, entries_meta=None, use_resolved_url=None):
    from .playback_engine import play_with_context
    return play_with_context(sys.modules[__name__], ctx=ctx, stream_key=stream_key, fallback_keys=fallback_keys, entries_meta=entries_meta, use_resolved_url=use_resolved_url)

def _compute_next_episode_hint(ctx):
    """Return next-episode playback URL info if current playback is an episode
    and a next episode exists."""
    try:
        season = int(ctx.get('season') or 0)
        episode = int(ctx.get('episode') or 0)
    except Exception:
        return None
    canonical = ctx.get('canonical_id') or ''
    media_type = (ctx.get('media_type') or '').lower()
    if not canonical or season <= 0 or episode <= 0 or media_type not in ('series', 'anime', 'show', 'tv'):
        return None
    # Look up the show's video list from the window prop set by series_meta().
    try:
        raw = xbmcgui.Window(WINDOW_ID).getProperty(SERIES_PROP_PREFIX + canonical) or ''
        videos = json.loads(raw) if raw else []
    except Exception:
        videos = []
    if not videos:
        return None
    # Find next episode — same season & ep+1, else season+1 & ep1.
    candidates = [
        (season, episode + 1),
        (season + 1, 1),
    ]
    affinity = _binge_source.affinity_from_context(ctx)
    for s, e in candidates:
        for v in videos:
            try:
                if int(v.get('season') or 0) == s and int(v.get('episode') or 0) == e:
                    hint = {
                        'canonical_id': canonical,
                        'video_id': v.get('id') or canonical,
                        'season': s,
                        'episode': e,
                        'title': ctx.get('show_title') or ctx.get('title') or canonical,
                    }
                    for key, value in affinity.items():
                        if value:
                            # Route code historically consumes
                            # source_provider_id, while affinity helpers use
                            # provider_id. Keep one canonical key in the hint.
                            hint['source_provider_id' if key == 'provider_id' else key] = value
                    return hint
            except Exception:
                continue
    return None

def _source_window_meta_from_entries(entries, meta=None):
    merged = dict(meta or {})
    try:
        home = xbmcgui.Window(10000)
    except Exception:
        home = None
    for entry in list(entries or []):
        try:
            ctx = cache_store.get('stream', entry.get('stream_key') or '') or {}
        except Exception:
            ctx = {}
        if not isinstance(ctx, dict) or not ctx:
            continue
        if not merged.get('poster'):
            merged['poster'] = ctx.get('poster') or ''
        if not merged.get('fanart'):
            merged['fanart'] = ctx.get('background') or ctx.get('poster') or ''
        if not merged.get('clearlogo'):
            merged['clearlogo'] = ctx.get('clearlogo') or ''
        if not merged.get('title'):
            merged['title'] = ctx.get('show_title') or ctx.get('originaltitle') or ctx.get('title') or ''
        if not merged.get('originaltitle'):
            merged['originaltitle'] = ctx.get('originaltitle') or ctx.get('show_title') or ''
        if not merged.get('plot'):
            # v5.10.669: never the source's own description: it showed as the title's story,
            # in the sources window and then in the player (a title with no story of its own)
            merged['plot'] = ctx.get('plot') or ''
        if not merged.get('tmdb_id'):
            merged['tmdb_id'] = ctx.get('tmdb_id') or ''
        if not merged.get('imdb_id'):
            merged['imdb_id'] = ctx.get('imdb_id') or ''
        if not merged.get('tvdb_id'):
            merged['tvdb_id'] = ctx.get('tvdb_id') or ''
        if not merged.get('media_type'):
            merged['media_type'] = ctx.get('media_type') or ''
        if not merged.get('year'):
            merged['year'] = ctx.get('year') or ''
        if not merged.get('genre'):
            merged['genre'] = ctx.get('genre') or ''
        if not merged.get('rating'):
            merged['rating'] = ctx.get('rating') or ''
        if not merged.get('studio'):
            merged['studio'] = ctx.get('studio') or ((ctx.get('kodi_info') or {}).get('studio') if isinstance(ctx.get('kodi_info'), dict) else '') or ''
        if merged.get('poster') and merged.get('fanart') and merged.get('title'):
            break
    try:
        if home and _home_source_props_match(merged, home):
            if not merged.get('poster'):
                merged['poster'] = home.getProperty('dexhub.source.poster') or ''
            if not merged.get('fanart'):
                merged['fanart'] = home.getProperty('dexhub.source.fanart') or ''
            if not merged.get('clearlogo'):
                merged['clearlogo'] = home.getProperty('dexhub.source.clearlogo') or ''
            if not merged.get('title'):
                merged['title'] = home.getProperty('dexhub.source.title') or ''
            if not merged.get('plot'):
                merged['plot'] = home.getProperty('dexhub.source.plot') or ''
            if not merged.get('year'):
                merged['year'] = home.getProperty('dexhub.source.year') or ''
            if not merged.get('studio'):
                merged['studio'] = home.getProperty('dexhub.source.studio') or ''
    except Exception:
        pass
    if not merged.get('poster'):
        merged['poster'] = merged.get('fanart') or ''
    return merged

def _current_source_ui_meta(meta=None):
    """Artwork currently shown in the source window, without stale bleed.

    For playback handoff we should preserve the artwork selected for this
    source window, but not pull poster/logo from previous playback globals.
    """
    merged = dict(meta or {})
    try:
        home = xbmcgui.Window(10000)
    except Exception:
        home = None

    def _first(*values):
        for value in values:
            if value not in (None, ''):
                return value
        return ''

    poster = _first(merged.get('poster'), merged.get('thumb'))
    fanart = _first(merged.get('background'), merged.get('fanart'), poster)
    clearlogo = _first(merged.get('clearlogo'), merged.get('logo'))
    title = _first(merged.get('title'), merged.get('name'))
    plot = _first(merged.get('plot'), merged.get('description'))
    year = _first(merged.get('year'))
    genre = _first(merged.get('genre'))
    rating = _first(merged.get('rating'))
    studio = _first(merged.get('studio'))

    try:
        if home and _home_source_props_match(merged, home):
            poster = _first(poster, home.getProperty('dexhub.source.poster'), home.getProperty('dexhub.source.thumb'))
            fanart = _first(fanart, home.getProperty('dexhub.source.fanart'), poster)
            clearlogo = _first(clearlogo, home.getProperty('dexhub.source.clearlogo'))
            title = _first(title, home.getProperty('dexhub.source.title'))
            plot = _first(plot, home.getProperty('dexhub.source.plot'))
            year = _first(year, home.getProperty('dexhub.source.year'))
            genre = _first(genre, home.getProperty('dexhub.source.genre'))
            rating = _first(rating, home.getProperty('dexhub.source.rating'))
            studio = _first(studio, home.getProperty('dexhub.source.studio'))
    except Exception:
        pass

    if poster:
        merged['poster'] = poster
    if fanart:
        merged['fanart'] = fanart
        merged['background'] = fanart
    elif poster:
        merged['fanart'] = poster
        merged['background'] = poster
    merged['clearlogo'] = clearlogo or ''
    merged['logo'] = clearlogo or ''
    if title and not merged.get('title'):
        merged['title'] = title
    if plot and not merged.get('plot'):
        merged['plot'] = plot
    if year and not merged.get('year'):
        merged['year'] = year
    if genre and not merged.get('genre'):
        merged['genre'] = genre
    if rating and not merged.get('rating'):
        merged['rating'] = rating
    if studio and not merged.get('studio'):
        merged['studio'] = studio
    return merged

def _show_stream_window(entries, meta, session_key=''):
    meta = _source_window_meta_from_entries(entries, meta)
    meta = _source_window_meta_fallback(meta)
    chosen_key = None
    play_with_subtitles = False
    play_mode = _subtitle_pick_mode_setting()
    try:
        for _dlg in ('busydialog', 'busydialognocancel'):
            try:
                xbmc.executebuiltin('Dialog.Close(%s,true)' % _dlg)
            except Exception:
                pass
        def retry_source(state, source_meta):
            from .source_retry import fetch
            return fetch(state, source_meta, api=sys.modules[__name__])
        result = open_sources_window(entries, meta, play_mode=play_mode, session_key=session_key,
                                     retry_source=retry_source)
        if isinstance(result, dict):
            chosen_key = result.get('stream_key')
            play_with_subtitles = bool(result.get('play_with_subtitles'))
        else:
            chosen_key = result
    except Exception as exc:
        xbmc.log('[DexHub] source window failed, using dialog fallback: %s' % exc, xbmc.LOGWARNING)
        labels = [e.get('name') or e.get('label2') or e.get('stream_key') or 'Stream' for e in entries]
        idx = xbmcgui.Dialog().select(tr(meta.get('title') or tr('اختر المصدر')), [tr(x) for x in labels])
        if idx >= 0 and idx < len(entries):
            chosen_key = entries[idx].get('stream_key')
            if play_mode == 'ask':
                play_choice = xbmcgui.Dialog().select(tr('اختر طريقة التشغيل'), [tr('تشغيل'), tr('تشغيل مع ترجمة')])
                if play_choice < 0:
                    chosen_key = None
                else:
                    play_with_subtitles = (play_choice == 1)
            else:
                play_with_subtitles = (play_mode == 'play_with_subtitles')
    if chosen_key:
        ctx = cache_store.get('stream', chosen_key)
        if ctx:
            ctx = dict(ctx or {})
            # Preserve exactly the artwork currently shown in the source UI and
            # forward it to the wait window + player overlay. This prevents TMDb
            # fallback art from replacing the correct XML/source artwork.
            meta = _current_source_ui_meta(meta)
            for _art_key in ('clearlogo', 'poster', 'background'):
                _meta_val = meta.get(_art_key) or meta.get('fanart' if _art_key == 'background' else _art_key)
                if _meta_val:
                    ctx[_art_key] = _meta_val
            # Propagate plot/year/title/media_type so the wait window can
            # render the full right panel without a TMDb DB round-trip.
            for _txt_key in ('plot', 'title', 'year', 'media_type', 'genre', 'rating', 'studio', 'premiered', 'duration'):
                _txt_val = meta.get(_txt_key)
                if _txt_val and not ctx.get(_txt_key):
                    ctx[_txt_key] = _txt_val
            ctx['play_with_subtitles'] = bool(play_with_subtitles)
            # The selected source is authoritative. A failed handoff returns
            # control to the user instead of trying a different URL.
            # Pre-emptively close any spinner so it doesn't sit on top of the
            # video player after playback starts. Symptom this fixes:
            # "loading spinner stays even when the movie plays".
            for _dlg in ('busydialog', 'busydialognocancel'):
                try:
                    xbmc.executebuiltin('Dialog.Close(%s,true)' % _dlg)
                except Exception:
                    pass
            _remember_source_choice(ctx)
            try:
                current_action = dict(parse_qsl(sys.argv[2].lstrip('?'))).get('action', '')
            except Exception:
                current_action = ''
            # dialog:false in dexhub.json → no open HANDLE for tmdb_player.
            use_resolved = (HANDLE >= 0 and current_action in (
                'play_item', 'cw_resume', 'cw_play_from_start', 'play',
                # TMDb Helper invokes its player URL through ResolvePath on
                # current Kodi builds even when the player JSON advertises
                # is_resolvable=false. Resolving the selected stream here
                # prevents the parent TMDb Helper route from ending with
                # "is not playable" after the source picker closes.
                'tmdb_player',
            ))
            try:
                _needs_resume_seek = float(ctx.get('resume_seconds') or 0.0) > 1.0 or (1.0 < float(ctx.get('resume_percent') or 0.0) < 95.0)
            except Exception:
                _needs_resume_seek = False
            if _needs_resume_seek and current_action != 'tmdb_player':
                # Normal internal routes keep the known-good Player.play seek
                # path. TMDb Helper must remain resolved through its open
                # handle, otherwise its parent ResolvePath reports the item as
                # unplayable after Dex Hub already opened the source picker.
                use_resolved = False
            # v3.9.80: DPlex-style fast handoff. Keep setResolvedUrl for
            # normal raw media when Kodi gave us a plugin handle; reserve
            # Player.play for resume/plugin/magnet paths.  This usually starts
            # the native player faster and closer to DPlex/TMDb Helper.
            # v3.9.71: full diagnostic wrap around the play handoff. If
            # anything inside _play_with_context raises, the user gets a
            # textviewer dialog with the full traceback instead of a
            # silent crash before playback. Same pattern that exposed
            # the v3.9.62 "ADDON not defined" bug in collection import.
            # v4.7.8: reverted the 4.7.5 resolve-abort here for the same
            # reason as the play-dispatch site — declaring the item unplayable
            # made Kodi's Playlist Player skip it.
            try:
                # Fast DPlex-style handoff: do not add an artificial delay
                # between closing the source picker and resolving the item.
                _play_with_context(ctx, chosen_key, fallback_keys=[], use_resolved_url=use_resolved)
            except Exception as _play_exc:
                import traceback as _tb
                _trace = _tb.format_exc()
                try:
                    xbmc.log('[DexHub] _play_with_context CRASHED before playback:\n%s' % _trace, xbmc.LOGERROR)
                except Exception:
                    pass
                try:
                    xbmcgui.Dialog().textviewer(
                        tr('Dex Hub — تعذّر بدء التشغيل'),
                        ('Crashed before playback could start.\n\n'
                         'Stream key: %s\nProvider: %s\nMedia: %s\n\n'
                         'Error:\n%s\n\n%s') % (
                            chosen_key or '?',
                            ctx.get('provider_name') or ctx.get('provider_id') or '?',
                            ctx.get('media_type') or '?',
                            str(_play_exc),
                            _trace,
                        ),
                    )
                except Exception:
                    pass
                # Still clear handoff flags so we don't bounce through TMDb Helper.
                _clear_tmdbh_transient()
                return
            # v3.9.32: skip endOfDirectory after ANY successful playback
            # start, not just the setResolvedUrl path. When invoked via
            # TMDb Helper handoff, calling endOfDirectory triggers Kodi
            # to re-render the directory we came from (TMDb Helper's
            # player route) — manifesting as a second TMDb Helper page
            # appearing the moment playback starts. Even when not from
            # TMDb Helper, after Player.play() has been called the
            # HANDLE no longer needs an endOfDirectory — Kodi's playback
            # flow doesn't depend on it. Previously only `use_resolved`
            # path returned early; now both paths do.
            # Clear the handoff flag pre-emptively so any later container
            # refresh from playback start doesn't bounce us back through
            # TMDb Helper either.
            _clear_tmdbh_transient()
            return
    else:
        _clear_tmdbh_transient()
        try:
            from . import page_guard            # v5.10.448: Back with no pick
            page_guard.no_choice()
        except Exception:
            pass
        # TMDb Helper invokes this route through ResolvePath. Closing the
        # source picker without choosing a stream must complete that resolver
        # explicitly; otherwise Kodi waits for the Python invoker and reports
        # the parent TMDb Helper item as "is not playable".
        if HANDLE >= 0:
            try:
                xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
            except Exception:
                pass
    try:
        from .loading_art import give_up               # v5.10.689: the source is gone from the store
        give_up()
    except Exception:
        pass
    try:
        xbmcplugin.endOfDirectory(HANDLE, succeeded=True, updateListing=False, cacheToDisc=False)
    except Exception:
        pass

def _collapse_repeated_provider_rows(entries):
    """Drop rows the SAME provider returned more than once.

    A provider is queried with up to four candidate ids (imdb/tmdb/tvdb/
    kitsu). Bridge addons resolve every one of them to the same item and
    answer with the same streams, so each version arrives once per matched
    id. Two identical urls from the same addon are the same file by
    definition — there is no server, encode or access route in which they
    differ.

    Rows from DIFFERENT providers are deliberately left alone: the source
    window is an inventory, and two addons offering the same filename can
    still be genuinely different routes.

    Returns (kept, removed_count).
    """
    entries = list(entries or [])
    if len(entries) < 2:
        return entries, 0
    seen = set()
    kept = []
    removed = 0
    for entry in entries:
        provider = str(entry.get('provider_name_raw') or entry.get('addon') or '')
        url = str(entry.get('stream_url') or '').strip()
        info_hash = str(entry.get('info_hash') or '').strip().lower()
        key = None
        if url:
            key = ('u', provider, url)
        elif len(info_hash) >= 32:
            key = ('h', provider, info_hash, str(entry.get('file_idx') or 0))
        if key is not None and key in seen:
            removed += 1
            continue
        if key is not None:
            seen.add(key)
        kept.append(entry)
    return kept, removed

def _finalize_stream_entries(entries, resort=True, media_type='', canonical_id='', video_id=''):
    # --- dexhub-406-patch --- same provider, same url -> one row
    try:
        entries, _repeat_removed = _collapse_repeated_provider_rows(entries)
        if _repeat_removed:
            xbmc.log('[DexHub] collapsed %d repeated rows from the same provider '
                     '(multi-id scan)' % _repeat_removed, xbmc.LOGINFO)
    except Exception:
        pass
    # v3.9.198: collapse the same physical file arriving from several addons
    # (AIOStreams' union-find over filename / infoHash / size fingerprint).
    try:
        _mode = _dedup_mode()
        if _mode != 'off':
            _order = (ADDON.getSetting('source_priority_order') or '')
            entries, _removed = dedupe_stream_entries(
                entries, mode=_mode,
                priority=[p.strip().lower() for p in _order.split(',') if p.strip()])
    except Exception:
        pass
    preferred_source = _last_source_choice(media_type, canonical_id, video_id)
    from .search.ranking import source_settings
    return _rank_finalize_stream_entries(entries, source_settings(ADDON), preferred_source=preferred_source, resort=resort)

def _kodi_header_string(headers):
    """Return Kodi's URL header suffix from a dict/list of HTTP headers."""
    if not headers:
        return ''
    pairs = []
    try:
        if isinstance(headers, dict):
            iterable = headers.items()
        elif isinstance(headers, (list, tuple)):
            iterable = headers
        else:
            iterable = []
        for key, value in iterable:
            key = str(key or '').strip()
            if not key or value in (None, ''):
                continue
            pairs.append((key, str(value)))
    except Exception:
        pairs = []
    if not pairs:
        return ''
    try:
        return urlencode(pairs)
    except Exception:
        return '&'.join('%s=%s' % (quote_plus(k), quote_plus(v)) for k, v in pairs)

def _stream_row_request_headers(row):
    """Extract request headers from Stremio stream rows.

    Stremio aggregators-style addons can attach headers either at the top
    level (`requestHeaders`) or under `behaviorHints.proxyHeaders.request`.
    Kodi needs those encoded after a `|` suffix on the playable URL.
    """
    if not isinstance(row, dict):
        return {}
    out = {}

    def _merge(value):
        if not value:
            return
        try:
            if isinstance(value, dict):
                iterator = value.items()
            elif isinstance(value, (list, tuple)):
                iterator = value
            else:
                return
            for k, v in iterator:
                k = str(k or '').strip()
                if k and v not in (None, ''):
                    out[k] = str(v)
        except Exception:
            pass

    _merge(row.get('requestHeaders'))
    _merge(row.get('headers'))
    hints = row.get('behaviorHints') or {}
    if isinstance(hints, dict):
        _merge(hints.get('requestHeaders'))
        proxy_headers = hints.get('proxyHeaders') or {}
        if isinstance(proxy_headers, dict):
            _merge(proxy_headers.get('request'))
            # Some implementations put the request headers directly under
            # proxyHeaders instead of nesting them under "request".
            if not any(k in proxy_headers for k in ('request', 'response')):
                _merge(proxy_headers)
    return out

def _apply_kodi_request_headers(url, row):
    url = str(url or '').strip()
    if not url:
        return ''
    # Plugin URLs should receive their own query params, not Kodi pipe headers.
    if url.lower().startswith('plugin://'):
        return url
    headers = _stream_row_request_headers(row)
    suffix = _kodi_header_string(headers)
    if not suffix:
        return url
    if '|' in url:
        base, existing = url.split('|', 1)
        if existing:
            return base + '|' + existing + '&' + suffix
        return base + '|' + suffix
    return url + '|' + suffix

def _torrent_handoff_url(magnet):
    """Return a Kodi plugin handoff URL for a magnet when a torrent player exists."""
    magnet = str(magnet or '').strip()
    if not magnet:
        return ''
    # Elementum is the most common Kodi torrent player and understands the
    # Stremio-style magnet handoff reliably. Quasar uses a compatible route.
    for addon_id, template in (
        ('plugin.video.elementum', 'plugin://plugin.video.elementum/play?uri=%s'),
        ('plugin.video.quasar', 'plugin://plugin.video.quasar/play?uri=%s'),
        # Torrest route support varies by build, but this is harmless when
        # installed and gives users another local torrent player option.
        ('plugin.video.torrest', 'plugin://plugin.video.torrest/play_magnet?magnet=%s'),
    ):
        try:
            # the skin condition first: Addon() on a missing add-on logs an
            # EXCEPTION line in kodi.log
            if not xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % addon_id):
                continue
            xbmcaddon.Addon(addon_id)
            return template % quote_plus(magnet)
        except Exception:
            continue
    # Kodi cannot natively resolve magnets, but returning the magnet keeps the
    # source visible and lets any external/magnet handler attempt playback.
    return magnet

def _magnet_from_stream_row(row):
    if not isinstance(row, dict):
        return ''
    raw_url = str(row.get('url') or '').strip()
    if raw_url.lower().startswith('magnet:'):
        return raw_url
    hints = row.get('behaviorHints') or {}
    if not isinstance(hints, dict):
        hints = {}
    info_hash = (
        row.get('infoHash') or row.get('infohash') or row.get('btih') or
        hints.get('infoHash') or hints.get('infohash') or hints.get('btih') or ''
    )
    info_hash = re.sub(r'[^A-Fa-f0-9]', '', str(info_hash or '')).strip()
    if len(info_hash) not in (32, 40):
        return ''
    name = (
        row.get('title') or row.get('name') or row.get('filename') or
        hints.get('filename') or hints.get('title') or hints.get('name') or
        'DexHub torrent'
    )
    trackers = []
    for value in (row.get('sources') or hints.get('sources') or []):
        text = str(value or '').strip()
        if not text:
            continue
        if text.lower().startswith(('tracker:', 'dht:', 'udp://', 'http://', 'https://')):
            text = re.sub(r'^(tracker:|dht:)', '', text, flags=re.I).strip()
            if text.lower().startswith(('udp://', 'http://', 'https://')):
                trackers.append(text)
    magnet = 'magnet:?xt=urn:btih:%s&dn=%s' % (info_hash, quote_plus(str(name or 'DexHub torrent')))
    for tr_url in trackers[:30]:
        magnet += '&tr=%s' % quote_plus(tr_url)
    try:
        file_idx = row.get('fileIdx') if row.get('fileIdx') not in (None, '') else row.get('fileIndex')
        if file_idx in (None, ''):
            file_idx = hints.get('fileIdx') if hints.get('fileIdx') not in (None, '') else hints.get('fileIndex')
        if file_idx not in (None, ''):
            # Stremio/Torrentio fileIdx is 0-based. Elementum accepts `so` as
            # the selected file index in the magnet query.
            magnet += '&so=%s' % quote_plus(str(file_idx))
    except Exception:
        pass
    return magnet

def _stream_play_url_from_row(row):
    """Normalize a Stremio stream row into something Kodi can play.

    Important: do NOT use `externalUrl` as a fallback playable URL. In the
    Stremio stream schema it is usually an external webpage/intent, while
    `url` is the direct playable stream and `infoHash`/`fileIdx` is the torrent
    stream shape. Treating externalUrl as video is why Torrentio/AIOStreams
    rows could appear in Dex Hub but fail at playback.
    """
    if not isinstance(row, dict):
        return ''
    url = str(row.get('url') or '').strip()
    if url.lower().startswith('magnet:'):
        return _torrent_handoff_url(url)
    if url:
        return _apply_kodi_request_headers(url, row)
    magnet = _magnet_from_stream_row(row)
    if magnet:
        return _torrent_handoff_url(magnet)
    # Some Stremio/Nuvio-compatible addons return playable resolver links only
    # in externalUrl. Keep direct media, plugin, and manifest-resolver URLs;
    # reject ordinary webpages/configuration links.
    external = str(row.get('externalUrl') or '').strip()
    low = external.lower()
    if low.startswith(('plugin://', 'magnet:')):
        return _torrent_handoff_url(external) if low.startswith('magnet:') else external
    if low.startswith(('http://', 'https://')):
        path = low.split('?', 1)[0]
        media_exts = ('.m3u8', '.mp4', '.mkv', '.webm', '.ts', '.avi', '.mov', '.mpd')
        resolver_markers = ('/stream/', '/play/', '/resolve/', '/redirect/', 'video=', 'url=')
        blocked = ('/configure', '/settings', '/install', '/manifest.json')
        if not any(x in low for x in blocked) and (path.endswith(media_exts) or any(x in low for x in resolver_markers)):
            return _apply_kodi_request_headers(external, row)
    return ''

_APPEND_LEDGER = {}

_APPEND_LEDGER_LOCK = threading.Lock()

def _prune_append_ledger():
    """Keep the dedupe ledger bounded under reuselanguageinvoker.

    Keyed by id(entries), so a list that has been garbage-collected leaves a
    stale entry behind. The scan holds at most a couple of live lists, so
    trimming to the newest few is both safe and enough.
    """
    with _APPEND_LEDGER_LOCK:
        if len(_APPEND_LEDGER) <= 8:
            return
        for key in list(_APPEND_LEDGER)[:-4]:
            _APPEND_LEDGER.pop(key, None)

def _is_aiostreams_provider(provider):
    """Identify an AIOStreams manifest without depending on its display name."""
    provider = provider or {}
    manifest = provider.get('manifest') or {}
    values = (
        manifest.get('id'), manifest.get('name'), manifest.get('logo'),
        provider.get('name'), provider.get('manifest_url'), provider.get('base_url'),
    )
    blob = ' '.join(str(value or '') for value in values).lower()
    return ('com.aiostreams.' in blob or 'viren070/aiostreams' in blob or
            'aiostreams.' in blob)


def _aio_info_lines(text):
    """v5.10.203: the lines of an AIOStreams description worth a row: not the
    title line (the page already names the title), the file path or a
    message, which a formatter often puts first or last."""
    lines = [line for line in str(text or '').splitlines() if line.strip()]
    keep = [line for line in lines
            if not line.lstrip().startswith(('\U0001f3ac', '\U0001f4c1', '\U0001f4c2', '\u2139'))]
    return keep or lines


def _source_left_out(provider):
    """v5.10.203: an add-on the user left out of the source search."""
    try:
        from .source_addons import skipped, key
        return key(provider) in skipped()
    except Exception:
        return False


def _library_state(row):
    """v5.10.204: the source is already in the user's library."""
    try:
        from .source_details import library_state
        return library_state(row)
    except Exception:
        return False


def _ready_state(row, facts):
    """v5.10.203: cached (True), not cached (False) or unknown (None)."""
    try:
        from .source_details import ready_state
        return ready_state(row, facts)
    except Exception:
        return None


def _upstream_formatter_text(value, max_lines=8, max_chars=1600):
    """Keep AIO's line structure/emojis while bounding Kodi ListItem payloads."""
    lines = []
    for raw in str(value or '').replace('\r', '').split('\n')[:max_lines]:
        line = MULTI_WS_RE.sub(' ', raw).strip()
        if line:
            lines.append(line)
    return '\n'.join(lines)[:max_chars]

def _append_stream_entries_from_data(entries, data, provider, request_id, media_type, canonical_id, best_meta, art, bg, ids, title='', video_id=None, season=None, episode=None, show_title='', resume_seconds=0.0, resume_percent=0.0):
    provider_name = provider.get('name') or 'Provider'
    _provider_is_aiostreams = _is_aiostreams_provider(provider)
    _provider_safe_origin = _provider_origin(provider)
    _provider_identity_art = provider_art(
        provider_name,
        provider.get('manifest') or {},
        provider.get('base_url') or provider.get('manifest_url') or '',
    )
    _provider_icon = (_provider_identity_art.get('icon') or
                      _provider_identity_art.get('thumb') or media_path('provider.png'))
    # Self-hosted/rebranded AIOStreams manifests can omit their logo.  Use a
    # bundled official mark in that case so a custom name such as Dexstreams
    # does not fall back to Dex Hub's anonymous provider glyph.
    if (_provider_is_aiostreams and
            _provider_icon == media_path('provider.png')):
        _provider_icon = media_path('provider_aiostreams.png')
    raw_streams = (data or {}).get('streams') or []
    # Be liberal with non-standard addons that return a single stream object
    # instead of a list. More importantly, never turn a multi-version response
    # into a provider-level singleton.
    if isinstance(raw_streams, dict):
        raw_streams = [raw_streams]
    elif not isinstance(raw_streams, (list, tuple)):
        raw_streams = []
    # v5.10.15: idempotency guard. The 5.10.14 kodi.log shows every provider
    # appended TWICE with an identical request id ("collapsed 1/2/4/6/8
    # repeated rows from the same provider"), because the foreground scan and
    # the live-refresh worker can both process the same completion. Collapsing
    # afterwards still paid the full cost: JSON walk, ranking, artwork, UI.
    # `entries` is the one object both phases share, so the ledger lives on it
    # and a payload can be appended at most once per scan.
    _dedupe_key = '%s|%s|%s' % (
        str(provider.get('id') or provider.get('base_url')
            or provider.get('manifest_url') or provider_name or ''),
        str(request_id or ''), str(len(raw_streams)))
    try:
        _seen = _APPEND_LEDGER.setdefault(id(entries), set())
        if _dedupe_key in _seen:
            xbmc.log('[DexHub] duplicate append suppressed: provider=%s request=%s rows=%d'
                     % (provider_name, request_id, len(raw_streams)), xbmc.LOGINFO)
            return
        _seen.add(_dedupe_key)
        if len(_APPEND_LEDGER) > 8:
            _prune_append_ledger()
    except Exception:
        pass
    try:
        xbmc.log('[DexHub] Stremio raw streams: provider=%s request=%s rows=%d' % (
            provider_name, request_id, len(raw_streams)), xbmc.LOGINFO)
    except Exception:
        pass
    _before_provider_rows = len(entries)
    _dropped_no_url = 0
    _addon_pos = _provider_position(provider)
    # Read the user template once per provider response, never on focus or
    # selection changes. The formatter itself caches the parsed template.
    try:
        _formatter_enabled = str(_setting(
            'enable_source_formatter', 'true')).strip().lower() in (
                '1', 'true', 'yes', 'on')
        _follow_aio_formatter = str(_setting(
            'follow_aiostreams_formatter', 'true')).strip().lower() in (
                '1', 'true', 'yes', 'on')
        _formatter_template = (_setting('source_formatter_template', '') or
                               _source_formatter.DEFAULT_TEMPLATE)
    except Exception:
        _formatter_enabled = False
        _follow_aio_formatter = False
        _formatter_template = ''
    from . import source_diagnostics as _diag
    _batch_kodi_info = None
    _batch_year = None
    for _row_index, row in enumerate(raw_streams):
        _row_started = time.monotonic()
        _diag.trace('row-start', _row_index)
        stream_url = _stream_play_url_from_row(row)
        if not stream_url:
            # v3.9.262: a row with no url/magnet/infoHash is unplayable and is
            # skipped — but count and LOG it, so "addon returned 3, Dex shows 1"
            # can be diagnosed from kodi.log instead of guessed at.
            _dropped_no_url += 1
            # v4.7.5: this fired 486 times in ONE session of the user's log.
            # Per-row detail is a DEBUG concern and the per-provider summary
            # below keeps the diagnostic value at INFO; on ARM boxes the write
            # volume itself costs frame time during a source scan.
            try:
                if _dropped_no_url <= 3:
                    xbmc.log('[DexHub] Stremio row dropped (no playable url): provider=%s name=%r external=%r keys=%s' % (
                        provider_name, (row.get('name') or row.get('title') or '')[:60],
                        bool(row.get('externalUrl')), sorted(list(row.keys()))[:12]), xbmc.LOGINFO)
            except Exception:
                pass
            continue
        facts = _stream_facts(
            row, provider_name, provider_origin=_provider_safe_origin)
        _diag.trace('facts-ready', _row_index, _row_started)
        _aio_name = ''
        _aio_description = ''
        _aio_preview = ''
        if (_formatter_enabled and _follow_aio_formatter and
                _provider_is_aiostreams):
            # AIOStreams has already applied the formatter selected in its
            # configuration page. Consume that output instead of trying to
            # retrieve private user configuration or evaluate it a second
            # time. The next stream request therefore follows every saved AIO
            # formatter change automatically and adds zero network calls.
            _aio_name = _upstream_formatter_text(row.get('name'), max_lines=2,
                                                  max_chars=240)
            _aio_description = _upstream_formatter_text(row.get('description'))
            if _aio_name:
                facts['display_name'] = '  '.join(_aio_name.splitlines())
            if _aio_description:
                _aio_preview = '  •  '.join(
                    _aio_info_lines(_aio_description)[:2])[:420]
        elif _formatter_enabled and _formatter_template:
            try:
                _formatted_identity = _source_formatter.render(
                    _formatter_template, row, facts)
                if _formatted_identity:
                    facts['source_identity_line'] = _formatted_identity
            except Exception:
                # A malformed custom preset must never hide or drop a stream.
                pass
        label, label2, plot = _stream_label(
            row, provider_name, facts=facts)
        _diag.trace('formatter-ready', _row_index, _row_started)
        display_name = facts['display_name']
        size = facts['size']
        video_bits = facts['video_bits']
        audio_bits = facts['audio_bits']
        quality, highlight = _quality_badge(video_bits)
        # Do not collapse exact URLs or matching name/size fingerprints.
        # The user explicitly wants every row from every addon/server.
        if _batch_kodi_info is None:
            _batch_kodi_info = _stream_meta_info_payload(
                best_meta, media_type=media_type,
                title=(title or best_meta.get('name') or canonical_id),
                show_title=(show_title or best_meta.get('name') or canonical_id),
                season=season, episode=episode,
            )
            _batch_year = _meta_info(best_meta).get('year') or 0
        _kodi_info = dict(_batch_kodi_info)
        _studio_prop = _kodi_info.get('studio') or ''
        _genre_prop = _kodi_info.get('genre') or ''
        if isinstance(_studio_prop, (list, tuple)):
            _studio_prop = ' / '.join([str(x) for x in _studio_prop if x])
        if isinstance(_genre_prop, (list, tuple)):
            _genre_prop = ' / '.join([str(x) for x in _genre_prop if x])
        payload = {
            'media_type': media_type,
            'canonical_id': canonical_id,
            'video_id': video_id or request_id,
            'provider_name': provider_name,
            'provider_id': provider.get('id') or '',
            # Stable scan target used by same-source next episode. Native
            # playback rewrites provider_id to plex_native/emby_native below,
            # while this field deliberately keeps __plex__/__emby__.
            'source_provider_id': provider.get('id') or '',
            'source_addon': facts.get('addon') or provider_name,
            'source_indexer': facts.get('indexer') or '',
            'source_service': facts.get('service') or '',
            'source_origin': facts.get('origin_line') or provider_name,
            'provider_origin': _provider_safe_origin,
            'provider_domain': facts.get('provider_domain') or '',
            'addon_url': facts.get('addon_url') or '',
            'addon_domain': facts.get('addon_domain') or '',
            'title': title or best_meta.get('name') or canonical_id,
            'show_title': show_title or best_meta.get('name') or canonical_id,
            'year': _batch_year,
            'stream_url': stream_url,
            'poster': art.get('poster') or '',
            'background': bg,
            'clearlogo': art.get('clearlogo') or '',
            'tmdb_id': ids.get('tmdb_id') or '',
            'imdb_id': ids.get('imdb_id') or '',
            'tvdb_id': ids.get('tvdb_id') or '',
            'external_ids': ids,
            'kodi_info': _kodi_info,
            'plot': _kodi_info.get('plot') or best_meta.get('description') or best_meta.get('overview') or '',
            'genre': _genre_prop,
            'studio': _studio_prop,
            'rating': _kodi_info.get('rating') or best_meta.get('imdbRating') or '',
            'premiered': _kodi_info.get('premiered') or '',
            'duration': _kodi_info.get('duration') or '',
            'cast': _kodi_info.get('cast') or [],
            'subtitles': row.get('subtitles') or [],
            'behaviorHints': row.get('behaviorHints') or {},
            'binge_group': ((row.get('behaviorHints') or {}).get('bingeGroup')
                            if isinstance(row.get('behaviorHints') or {}, dict)
                            else '') or '',
            'source_type': (facts.get('source_type') or ('', '', ''))[0],
            'provider_base_url': provider.get('base_url') or '',
            'duration_ms': int((((row.get('behaviorHints') or {}).get('plexDuration') or (row.get('behaviorHints') or {}).get('durationMs') or 0)) or 0),
            'stream_name': row.get('name') or '',
            'stream_title': row.get('title') or '',
            'stream_description': row.get('description') or '',
            'formatter_tags': [],
            # v4.7.3: RAW stream text (AIOStreams formatter output with its
            # \u265b/emoji markers intact). User badges.json presets are
            # written against THIS text; the cleaned display name strips
            # the markers, so crown-gated rules could never match.
            'badge_blob_raw': ' | '.join(_collect_stream_texts(row))[:4096],
            # AIOStreams already formatted the description. source_info keeps
            # it for the details panel; duplicating it as another list property
            # only makes every row heavier and triggers a second badge scan.
            'formatter_summary': '',
            'video_bits': facts.get('video_bits') or [],
            'audio_bits': facts.get('audio_bits') or [],
            'request_headers': _stream_row_request_headers(row),
            'external_url': row.get('externalUrl') or '',
            'info_hash': (row.get('infoHash') or row.get('infohash') or ((row.get('behaviorHints') or {}) if isinstance(row.get('behaviorHints') or {}, dict) else {}).get('infoHash') or ''),
            # v5.10.568: the torrent's file the add-on named (debrid_source picks it)
            'file_idx': (row.get('fileIdx') if row.get('fileIdx') not in (None, '')
                         else ((row.get('behaviorHints') or {}) if isinstance(row.get('behaviorHints') or {}, dict) else {}).get('fileIdx')),
        }
        # A Stremio episode request is made with the series identity, so keep
        # that identity explicit before any native source row replaces the
        # item's generic ids with episode-level ids.
        if season not in (None, '', 0, '0') and episode not in (None, '', 0, '0'):
            payload['show_imdb_id'] = _normalize_imdb_id(ids.get('imdb_id')) or ''
            payload['show_tmdb_id'] = str(ids.get('tmdb_id') or '')
            payload['show_tvdb_id'] = str(ids.get('tvdb_id') or '')
        # Native Plex/Emby rows carry their direct progress and identity
        # context in behaviorHints. Copy it to the playback session so external
        # subtitle addons receive the full IDs and companion reporting does not
        # fall back to a generic Stremio row.
        _hints = row.get('behaviorHints') or {}
        if isinstance(_hints, dict) and _hints.get('nativeProvider'):
            payload['provider_id'] = '%s_native' % str(_hints.get('nativeProvider'))
            payload['server_type'] = str(_hints.get('serverType') or _hints.get('nativeProvider') or '')
            payload['server_url'] = str(_hints.get('serverUrl') or '')
            payload['server_id'] = str(_hints.get('serverId') or '')
            payload['token'] = str(_hints.get('token') or '')
            payload['rating_key'] = str(_hints.get('ratingKey') or '')
            payload['item_id'] = str(_hints.get('itemId') or '')
            payload['media_source_id'] = str(_hints.get('mediaSourceId') or '')
            payload['part_key'] = str(_hints.get('partKey') or '')
            payload['duration_ms'] = int(_hints.get('durationMs') or payload.get('duration_ms') or 0)
            payload['imdb_id'] = _normalize_imdb_id(_hints.get('imdbId') or payload.get('imdb_id')) or payload.get('imdb_id') or ''
            payload['tmdb_id'] = str(_hints.get('tmdbId') or payload.get('tmdb_id') or '')
            payload['tvdb_id'] = str(_hints.get('tvdbId') or payload.get('tvdb_id') or '')
            payload['show_imdb_id'] = _normalize_imdb_id(
                _hints.get('showImdbId') or payload.get('show_imdb_id')) or payload.get('show_imdb_id') or ''
            payload['show_tmdb_id'] = str(
                _hints.get('showTmdbId') or payload.get('show_tmdb_id') or '')
            payload['show_tvdb_id'] = str(
                _hints.get('showTvdbId') or payload.get('show_tvdb_id') or '')
            payload['external_ids'] = {
                'imdb_id': payload.get('imdb_id') or '',
                'tmdb_id': payload.get('tmdb_id') or '',
                'tvdb_id': payload.get('tvdb_id') or '',
                'show_imdb_id': payload.get('show_imdb_id') or '',
                'show_tmdb_id': payload.get('show_tmdb_id') or '',
                'show_tvdb_id': payload.get('show_tvdb_id') or '',
            }

        if season is not None:
            payload['season'] = int(season)
        if episode is not None:
            payload['episode'] = int(episode)
        try:
            rs = float(resume_seconds or 0.0)
        except Exception:
            rs = 0.0
        if rs > 1.0:
            payload['resume_seconds'] = rs
        try:
            rp = float(resume_percent or 0.0)
        except Exception:
            rp = 0.0
        if rp > 1.0 and rp < 95.0:
            payload['resume_percent'] = rp
        cache_key = cache_store.put_later('stream', payload)  # v5.10.547: one commit per answer, flush() below
        _diag.trace('cache-written', _row_index, _row_started)
        _row_tags = facts.get('tags') or {}
        _stype, _stype_label, _stype_color = facts.get('source_type') or (
            ('direct',) + _SOURCE_TYPE_STYLES['direct'])
        _source_details = _source_info_text(
            row, provider_name, facts=facts,
            provider_origin=_provider_safe_origin)
        if _aio_description:
            _source_details = '%s\n\n%s' % (_aio_description, _source_details)
        entries.append({
            'stream_key': cache_key,
            # v5.10.292: where the add-on put it (Like Nuvio order)
            '_addon_pos': _addon_pos,
            '_addon_row': _row_index,
            # --- dexhub-406-patch --- identity for same-provider collapsing
            'stream_url': stream_url,
            # v4.1.0: source-type chip (usenet/debrid/torrent/direct/server)
            'source_type': _stype,
            'source_type_label': _stype_label,
            'source_type_color': _stype_color,
            'name': display_name,
            'label2': label2,
            'count': '00.',
            'quality': quality,
            'highlight': highlight,
            'provider': facts.get('provider_badge') or _provider_badge(
                row, provider_name, text_blob=facts.get('_raw_blob') or ''),
            'provider_name_raw': provider_name,
            'binge_group': ((_hints.get('bingeGroup') if isinstance(_hints, dict)
                             else '') or ''),
            'source_addon': facts.get('addon') or provider_name,
            'source_indexer': facts.get('indexer') or '',
            'source_service': facts.get('service') or '',
            'provider_icon': _provider_icon,
            'addon': facts.get('addon') or provider_name,
            'provider_domain': facts.get('provider_domain') or '',
            'provider_url': _provider_safe_origin,
            'addon_url': facts.get('addon_url') or '',
            'addon_domain': facts.get('addon_domain') or '',
            'source_site': facts['site'],
            'indexer': facts.get('indexer') or '',
            'service_name': facts.get('service') or '',
            'origin_line': facts.get('origin_line') or provider_name,
            'source_identity_line': (facts.get('source_identity_line') or
                                     facts.get('origin_line') or provider_name),
            'upstream_formatter_preview': _aio_preview,
            'upstream_formatter_text': _aio_description,
            # v5.10.302: the add-on's own row text, shown as Nuvio shows it
            # (5.10.297 put it in plugin.py only; this is the builder in use)
            'stream_name_raw': str(row.get('name') or '')[:400],
            'stream_desc_raw': str(row.get('description') or row.get('title') or '')[:900],
            'stream_video_size': ((row.get('behaviorHints') or {}).get('videoSize') if isinstance(row.get('behaviorHints'), dict) else '') or '',
            'cached': _ready_state(row, facts),
            'in_library': _library_state(row),
            'size_label': size or '--',
            'extraInfo': ' | '.join(video_bits[:8]) if video_bits else '--',
            'extraInfo2': ' | '.join(audio_bits[:8]) if audio_bits else '--',
            'badges': _stream_badges(video_bits, audio_bits, row.get('subtitles') or []),
            'source_info': _source_details + '\n\n' + plot,
            # v3.9.198: identity fields for the AIOStreams-style deduplicator.
            'filename': str((row.get('behaviorHints') or {}).get('filename') or ''),
            'info_hash': str(row.get('infoHash') or row.get('infohash') or
                             (row.get('behaviorHints') or {}).get('infoHash') or ''),
            'file_idx': (row.get('fileIdx') if row.get('fileIdx') is not None
                         else (row.get('behaviorHints') or {}).get('fileIdx')) or 0,
            'size_bytes': _extract_size(
                (row.get('behaviorHints') or {}).get('videoSize'),
                row.get('size'), row.get('sizebytes')) or 0,
            'video_codec': facts.get('codec') or '',
            'audio': facts.get('audio') or '',
            'hdr': facts.get('hdr') or '',
            # v3.9.199: the AIOStreams-grade fact set, parsed from the raw title.
            'tags': _row_tags,
            'languages': _row_tags.get('languages') or [],
            'tag_line': stream_tag_line(_row_tags,
                                        size_label=facts.get('size') or '',
                                        provider=facts.get('addon') or provider_name),
        })
        _diag.trace('row-ready', _row_index, _row_started)
    try:
        cache_store.flush()
    except Exception:
        pass
    # Publish the growing index once per provider, not once per result.
    try:
        _publish_last_streams_index(canonical_id, season, episode, entries, poster=art.get('poster') or '')
    except Exception:
        pass
    try:
        xbmc.log('[DexHub] Stremio appended streams: provider=%s raw=%d kept=%d dropped_no_url=%d' % (
            provider_name, len(raw_streams), len(entries) - _before_provider_rows, _dropped_no_url), xbmc.LOGINFO)
    except Exception:
        pass

def _provider_signature_text(provider):
    manifest = (provider or {}).get('manifest') or {}
    return ' '.join([
        str((provider or {}).get('name') or ''),
        str((provider or {}).get('base_url') or ''),
        str((provider or {}).get('manifest_url') or ''),
        str((provider or {}).get('id') or ''),
        str(manifest.get('name') or ''),
        str(manifest.get('id') or ''),
        str(manifest.get('description') or ''),
    ]).lower()

def _stream_timeout_for_provider(provider):
    """Return a bounded timeout for a normal Stremio addon.

    Every installed manifest follows the same provider path. Aggregators such
    as AIOStreams are no longer called through a private/direct API. Their
    configured manifest URL is queried exactly like any other Stremio addon.
    """
    sig = _provider_signature_text(provider)
    try:
        base = int(float(ADDON.getSetting('timeout') or '20'))
    except Exception:
        base = 20
    if any(token in sig for token in ('torrentio', 'comet', 'mediafusion', 'stremthru', 'aiostream')):
        # v5.10.26: 10-25s let one slow aggregator pin a streams-lane worker
        # for the whole scan. 8-12s still covers Torrentio/Comet cold hits.
        return max(8, min(max(base, 8), 12))
    return fast_timeout('stream')

def _setting_bool(name, default=False):
    try:
        raw = (ADDON.getSetting(name) or ('true' if default else 'false')).strip().lower()
    except Exception:
        raw = 'true' if default else 'false'
    return raw in ('true', '1', 'yes', 'on')

def _server_client(backend):
    if backend == 'jellyfin':
        return jellyfin_client
    if backend == 'plex':
        return plex_client
    if backend == 'silo':
        return silo_client
    return emby_client

def _server_stream_rows(backend, server, ids, media_type, titles,
                        season=None, episode=None, titles_loader=None, year=''):
    """ONE lookup for both servers: ID first, titles only as a fallback.

    v3.9.218 — the unified path the user asked for.

    Emby worked because it was asked by ID (AnyProviderIdEquals). Plex was
    asked by TITLE — and an Arabic title can never match an English library,
    let alone the literal string "الحلقة 16". Both servers now take the same
    route through the same code:

        1. every ID we hold (imdb / tmdb / tvdb) -> find_all_by_ids
        2. only if that finds nothing, the title variants
        3. every hit is verified against the IDs before it is trusted

    Whatever comes back is a normal Dex Hub source row, so the servers ARE
    sources — ranked, badged, switchable and resumable like any other.
    """
    client = _server_client(backend)
    identity = MediaIdentity(media_type=media_type, ids=ids, title=(titles or [''])[0],
                             titles=titles, season=season, episode=episode)
    ids = identity.ids
    series = identity.is_episode
    kind = identity.media_type

    # v3.9.225: the server step gets its OWN budget. It used to run inside the
    # shared source scan with no ceiling of its own, so a slow Plex server
    # starved the Stremio addons until they timed out and were blacklisted.
    # Failure accounting is suspended for the duration: a provider must only
    # ever be penalised for its own failures.
    _budget = _get_int_setting('server_lookup_seconds', 7, minimum=4, maximum=60)
    _deadline = time.time() + float(_budget)
    try:
        from .dexhub.client import provider_health_pause
        provider_health_pause(_budget + 2)
    except Exception:
        pass

    matches, seen = [], set()

    def _take(rows):
        for row in (rows or []):
            key = str(row.get('rating_key') or '')
            if key and key not in seen:
                seen.add(key)
                matches.append(row)

    # v5.10.27: every request inside this step is capped at the step budget,
    # so a single hung request can no longer outlive it.
    _bounded = (plex_client.bounded_timeout if backend == 'plex'
                else emby_client.bounded_timeout)
    _per_request = max(3, min(int(_budget), 6))

    # 1) BY ID — the only lookup that survives a translated library
    try:
        with _bounded(_per_request):
            options = {'year': year} if backend == 'jellyfin' else {}
            _take(client.find_all_by_ids(server, ids, media_type=kind, title='', limit=24, **options))
    except Exception as exc:
        xbmc.log('[DexHub] %s id lookup failed: %s' % (backend, exc), xbmc.LOGWARNING)
        # v5.10.91: a timed-out id lookup is a slow server, not an empty one.
        if isinstance(exc, TimeoutError) or 'timed out' in str(exc).lower():
            try:
                if not server.get('_stop_reason'):
                    server['_stop_reason'] = 'deadline'
            except Exception:
                pass

    # v5.10.91: the stop signal installed by the source scan (cancelled when
    # the user picks a source, or past the server's time limit). Emby,
    # Jellyfin and Silo lookups never polled it, so a show with many copies
    # kept resolving episodes after playback had started.
    _stop_signal = (server or {}).get('_should_stop') if isinstance(server, dict) else None

    def _stopped(where):
        if _stop_signal is None:
            return False
        try:
            if _stop_signal():
                if not server.get('_stop_logged'):
                    server['_stop_logged'] = True
                    xbmc.log('[DexHub] %s lookup stopped at %s: search cancelled or over budget (%s)'
                             % (backend, where, server.get('name') or '?'), xbmc.LOGINFO)
                return True
        except Exception:
            pass
        return False

    # 2) BY TITLE. Jellyfin tries local names first: remote enrichment only
    # follows an actual miss, inside this worker's existing time budget.
    def _title_candidates():
        nonlocal titles
        if backend != 'jellyfin' and titles_loader is not None:
            try:
                titles = titles_loader() or titles
            except Exception:
                pass
        used = set()
        # v5.10.554: ids are no titles for any server (a silo: id was sent
        # to Plex as the search text); this only covered Jellyfin before
        from .search.native_titles import is_id_like as _id_like
        for candidate in (titles or []):
            value = str(candidate or '').strip()
            if _id_like(value):
                continue
            if value and value.casefold() not in used:
                used.add(value.casefold())
                yield value
        if backend == 'jellyfin' and not matches and titles_loader is not None and time.time() < _deadline and not _stopped('title-enrichment'):
            try:
                loaded = titles_loader() or []
            except Exception:
                loaded = []
            for candidate in loaded:
                value = str(candidate or '').strip()
                if value and value.casefold() not in used and not _id_like(value):
                    used.add(value.casefold())
                    titles = list(titles or []) + [value]
                    yield value

    if not matches and time.time() < _deadline:
        for title in _title_candidates():
            if not str(title or '').strip():
                continue
            if time.time() >= _deadline:
                xbmc.log('[DexHub] %s lookup: budget spent — stopping so the '
                         'Stremio providers keep their time' % backend, xbmc.LOGINFO)
                break
            if _stopped('title-search'):
                break
            try:
                with _bounded(_per_request):
                    options = {'year': year} if backend == 'jellyfin' else {}
                    _take(client.find_all_by_ids(server, ids, media_type=kind,
                                                 title=title, limit=24, **options))
            except Exception:
                continue
            # v3.9.222: do NOT stop at the first title that hits. A library
            # routinely holds the same film twice — once under its Arabic name
            # and once under its English one — and each copy is a real source.

    xbmc.log('[DexHub] %s lookup: server=%s ids=%s titles=%d -> %d item(s)'
             % (backend, server.get('name') or '?',
                ','.join('%s=%s' % (k, v) for k, v in sorted((ids or {}).items()) if v) or 'none',
                len(titles or []), len(matches)), xbmc.LOGINFO)
    if not matches:
        return []

    # 3) walk to the exact episode when needed
    items = []
    for index, match in enumerate(matches):
        if series and _stopped('episode-walk %d/%d' % (index, len(matches))):
            break
        if series:
            try:
                # v5.10.241: bounded like the title searches, so a scan the
                # user ended (a source chosen) stops here quickly
                with _bounded(_per_request):
                    row = client.episode_item(server, match, season, episode)
            except Exception:
                row = None
            if not row:
                continue
            if _stopped('episode-walk %d/%d' % (index, len(matches))):
                break
            # v5.10.91: Emby/Jellyfin return the episode WITH its MediaSources
            # and their MediaStreams (DETAIL_FIELDS), so the second request per
            # copy only re-read the same record. Plex and Silo keep the full
            # fetch: their episode listings omit the stream details.
            if backend in ('emby', 'jellyfin') and row.get('versions'):
                items.append(row)
                continue
            try:
                items.append(client.metadata(server, row.get('rating_key')))
            except Exception:
                items.append(row)
        else:
            items.append(match)
    return items

def _emby_stream_payload(provider, media_type):
    """Emby/Silo versions as normal Dex Hub source rows.

    Every MediaSource becomes a stream carrying its real file size, so ranking,
    badges, the switch-source index and resume all work with no special cases.
    """
    server = provider.get('_server') or {}
    backend = {'__silo__': 'silo', '__jellyfin__': 'jellyfin'}.get((provider or {}).get('id'), 'emby')
    client = _server_client(backend)
    brand = backend.upper()
    colour = 'FF7C3AED' if backend == 'silo' else EMBY_COLOR
    title = provider.get('_title') or ''
    from .search.native_titles import resolve as _native_titles
    titles = list(provider.get('_titles') or [])
    if title and title.casefold() not in [str(x).casefold() for x in titles]:
        titles.insert(0, title)
    if not titles and title:
        titles = [title]
    ids = provider.get('_ids') or {}
    season, episode = provider.get('_season'), provider.get('_episode')
    if not (ids.get('imdb_id') or ids.get('tmdb_id') or title):
        return {}
    series = _is_series_media(media_type) and season and episode
    items = _server_stream_rows(
        backend, server, ids, media_type, titles,
        season=season, episode=episode, year=provider.get('_year') or '',
        titles_loader=lambda: _native_titles(provider, media_type, _tmdb_direct))
    if not items:
        return {}
    server_name = server.get('name') or ('Silo' if backend == 'silo' else 'Emby')
    streams = []
    for item in items:
      for version in (item.get('versions') or []):
        url = client.playback_url(server, item.get('rating_key'),
                                       version.get('media_source_id') or '')
        fname = os.path.basename(version.get('file') or '') or (item.get('raw_title') or title)
        facts = ' '.join(x for x in (version.get('resolution'), version.get('hdr'),
                                     version.get('video_codec'), version.get('audio'),
                                     version.get('size_label')) if x)
        streams.append({
            'name': '[COLOR %s]%s NATIVE[/COLOR]\n%s' % (colour, brand, ' • '.join(x for x in (server_name, item.get('library_name')) if x)),
            'title': '%s\n%s' % (fname, facts),
            'url': url,
            'subtitles': list(version.get('subtitles') or []),
            'behaviorHints': {
                'filename': fname,
                'videoSize': version.get('size_bytes') or 0,
                'nativeProvider': backend,
                'serverType': backend,
                'serverUrl': server.get('url') or '',
                'serverId': str(server.get('id') or ''),
                'token': server.get('token') or '',
                'itemId': str(item.get('rating_key') or ''),
                'mediaSourceId': str(version.get('media_source_id') or ''),
                'imdbId': _normalize_imdb_id((item.get('ids') or {}).get('imdb_id')) or '',
                'tmdbId': str((item.get('ids') or {}).get('tmdb_id') or ''),
                'tvdbId': str((item.get('ids') or {}).get('tvdb_id') or ''),
                'showImdbId': _normalize_imdb_id(ids.get('imdb_id')) or '',
                'showTmdbId': str(ids.get('tmdb_id') or ''),
                'showTvdbId': str(ids.get('tvdb_id') or ''),
                'durationMs': int(item.get('duration_ms') or 0),
            },
        })
    return {'streams': streams}

def _plex_stream_payload(provider, media_type):
    """Built-in Plex source step (DPlex trakttokodi-style, v3.9.172).

    GUID-matches the current item on ONE server and returns every file
    version as a Stremio-shaped stream, so Plex copies flow through the
    normal source pipeline — ranking, badges, size parsing, the switch
    index and companion progress all apply with zero special cases.
    """
    server = provider.get('_server') or {}
    title = provider.get('_title') or ''
    from .search.native_titles import resolve as _native_titles
    titles = list(provider.get('_titles') or [])
    if title and title.casefold() not in [str(x).casefold() for x in titles]:
        titles.insert(0, title)
    if not titles and title:
        titles = [title]
    ids = provider.get('_ids') or {}
    wanted_year = str(provider.get('_year') or '').strip()
    season, episode = provider.get('_season'), provider.get('_episode')
    want_imdb = str(ids.get('imdb_id') or '').lower()
    want_tmdb = str(ids.get('tmdb_id') or '')
    want_tvdb = str(ids.get('tvdb_id') or '')
    if not title and not (want_imdb or want_tmdb or want_tvdb):
        return {}

    def _ids_match(it):
        iid = it.get('ids') or {}
        return ((want_imdb and str(iid.get('imdb_id') or '').lower() == want_imdb) or
                (want_tmdb and str(iid.get('tmdb_id') or '') == want_tmdb) or
                (want_tvdb and str(iid.get('tvdb_id') or '') == want_tvdb))

    # v3.9.218: the SAME lookup Emby uses — ID first, titles only as a
    # fallback. The 90 lines this replaces searched Plex by TITLE, which is
    # why an Arabic query never matched an English library and every server
    # answered 'no match' after 14 seconds.
    target_items = _server_stream_rows(
        'plex', server, ids, media_type, titles,
        season=season, episode=episode,
        titles_loader=lambda: _native_titles(provider, media_type, _tmdb_direct))

    if not target_items:
        xbmc.log('[DexHub] Plex Native no match: server=%s title=%s ids=%s' % (
            server.get('name') or '?', title,
            ','.join('%s=%s' % (key, ids.get(key))
                     for key in ('imdb_id', 'tmdb_id', 'tvdb_id') if ids.get(key)) or 'none'),
            xbmc.LOGWARNING)
        return {}
    server_name = server.get('name') or 'Plex'
    streams = []
    for target_item in target_items:
        try:
            item = plex_client.metadata(server, target_item.get('rating_key'))
        except Exception as exc:
            xbmc.log('[DexHub] Plex Native metadata failed: server=%s key=%s error=%s' % (
                server_name, target_item.get('rating_key') or '?', exc), xbmc.LOGWARNING)
            continue
        for version in (item.get('versions') or []):
            if not version.get('part_key'):
                continue
            try:
                url = plex_client.playback_url(item, part_key=version['part_key'])
            except Exception:
                continue
            fname = os.path.basename(version.get('file') or '') or (item.get('raw_title') or title)
            facts = ' '.join(x for x in (version.get('resolution'), version.get('hdr'),
                                         version.get('video_codec'), version.get('audio'),
                                         version.get('size_label')) if x)
            streams.append({
                'name': '[COLOR %s]PLEX NATIVE[/COLOR]\n%s' % (PLEX_COLOR, ' • '.join(x for x in (server_name, item.get('library_name')) if x)),
                'title': '%s\n%s' % (fname, facts),
                'url': url,
                'subtitles': list(version.get('subtitles') or []),
                'behaviorHints': {
                    'filename': fname,
                    'videoSize': version.get('size_bytes') or 0,
                    'nativeProvider': 'plex',
                    'serverType': 'plex',
                    'serverUrl': item.get('server_url') or server.get('url') or '',
                    'serverId': str(server.get('id') or ''),
                    'token': item.get('token') or server.get('token') or '',
                    'ratingKey': str(item.get('rating_key') or target_item.get('rating_key') or ''),
                    'partKey': str(version.get('part_key') or ''),
                    'imdbId': _normalize_imdb_id((item.get('ids') or {}).get('imdb_id')) or '',
                    'tmdbId': str((item.get('ids') or {}).get('tmdb_id') or ''),
                    'tvdbId': str((item.get('ids') or {}).get('tvdb_id') or ''),
                    'showImdbId': _normalize_imdb_id(ids.get('imdb_id')) or '',
                    'showTmdbId': str(ids.get('tmdb_id') or ''),
                    'showTvdbId': str(ids.get('tvdb_id') or ''),
                    'durationMs': int(item.get('duration_ms') or 0),
                },
            })
    return {'streams': streams}

def _fetch_stream_payload(target, media_type):
    from . import source_diagnostics as diagnostics
    handle = diagnostics.begin(target, media_type)
    result = None
    try:
        result = _fetch_stream_payload_inner(target, media_type)
        return result
    except Exception as exc:
        result = exc
        raise
    finally:
        diagnostics.finish(handle, result)

def _fetch_stream_payload_inner(target, media_type):
    from .search.source_engine import fetch
    return fetch(target, media_type, sys.modules[__name__])

_ALT_ID_MAX_PARALLEL = 3

def _fetch_alternate_ids_parallel(provider, media_type, alt_ids, timeout):
    """Try the remaining candidate ids at once; return the first with rows.

    Returns ``(payload, winning_id, last_exception)``. ``payload`` is None when
    no alternate produced any playable row. Threads are daemons and are joined
    only for the provider timeout, so a hung addon cannot extend the scan.
    """
    alt_ids = list(alt_ids or [])[:_ALT_ID_MAX_PARALLEL]
    if not alt_ids:
        return None, '', None
    results = {}
    lock = threading.Lock()

    def _one(index, rid):
        try:
            payload = _stremio_provider.fetch(
                provider, media_type, rid, timeout_override=timeout)
            rows = ((payload or {}).get('streams') or []) if isinstance(payload, dict) else []
            if isinstance(rows, dict):
                rows = [rows]
            if rows:
                with lock:
                    results[index] = (payload, rid)
        except Exception as exc:
            with lock:
                results.setdefault('exc', exc)

    threads = []
    for index, rid in enumerate(alt_ids):
        try:
            thread = threading.Thread(
                target=_one, args=(index, rid),
                name='DexHubAltId%d' % index, daemon=True)
            thread.start()
            threads.append(thread)
        except RuntimeError:
            # Out of threads: run this one inline rather than skipping the id.
            _one(index, rid)
    deadline = time.monotonic() + max(1.0, float(timeout or 0.0))
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    with lock:
        hits = sorted(k for k in results if isinstance(k, int))
        if hits:
            # Candidate ids arrive pre-ranked, so the earliest index wins.
            payload, rid = results[hits[0]]
            xbmc.log('[DexHub] alternate id resolved: provider=%s id=%s (%d tried in parallel)'
                     % ((provider or {}).get('name') or '?', rid, len(alt_ids)), xbmc.LOGINFO)
            return payload, rid, None
        return None, '', results.get('exc')

def _native_payload_budgeted(provider, media_type, backend, budget_seconds):
    """Run a native Plex/Emby lookup under a wall-clock ceiling.

    Used only for servers the health router has marked cold. The worker is a
    daemon and is never joined past the budget, so a slow title scan cannot
    hold the source scan open; if it finishes late its result is simply
    discarded, exactly like the Plex discovery budget above.
    """
    out = {}

    def _worker():
        try:
            out['payload'] = (_plex_stream_payload(provider, media_type)
                              if backend == 'plex'
                              else _emby_stream_payload(provider, media_type))
        except Exception as exc:
            out['exc'] = exc

    try:
        thread = threading.Thread(
            target=_worker, name='DexHubColdNative', daemon=True)
        thread.start()
    except RuntimeError:
        # Out of threads: run inline rather than losing the server entirely.
        return (_plex_stream_payload(provider, media_type) if backend == 'plex'
                else _emby_stream_payload(provider, media_type))
    thread.join(max(0.5, float(budget_seconds or 0.0)))
    if thread.is_alive():
        xbmc.log('[DexHub] %s cold server exceeded its %.0fs budget — moving on'
                 % (backend, budget_seconds), xbmc.LOGINFO)
        # v5.10.91: tell the caller WHY there is nothing, so a lookup that ran
        # out of time is not recorded as a scan that found nothing. Asking the
        # stop signal once also flags the running worker to stop.
        reason = 'deadline'
        try:
            srv = (provider or {}).get('_server') or {}
            stop = srv.get('_should_stop')
            if stop is not None:
                stop()
            if srv.get('_stop_reason') == 'cancelled':
                reason = 'cancelled'
        except Exception:
            pass
        return {'streams': [], '_source_status': reason}
    if out.get('exc') is not None:
        raise out['exc']
    return out.get('payload') or {'streams': []}

def _source_parallel_workers(target_count=0):
    """Worker budget for stream-source scans.

    v3.9.87: CoreELEC boxes can hit "can't start new thread" when several
    plugin invokers, source refreshes and subtitle workers overlap. Keep source
    discovery parallel, but use a fixed 2-4 worker envelope.  Subtitle lookup
    now runs at the same time, so retaining the old six-stream-worker ceiling
    would recreate the CoreELEC thread spike through a different path.
    """
    try:
        base = int(float(ADDON.getSetting('parallel_workers') or parallel_workers() or 4))
    except Exception:
        try:
            base = int(parallel_workers() or 4)
        except Exception:
            base = 4
    workers = max(2, base)
    if target_count:
        workers = min(workers, max(1, int(target_count)))
    return max(1, min(4, workers))

def _source_quick_open_seconds():
    """How long to keep collecting after the first rows before opening UI.

    It is a short post-first-result grace; late providers continue through the
    live session refresh after the source window opens.
    """
    try:
        raw = float(ADDON.getSetting('streams_quick_open_seconds') or 0.3)
    except Exception:
        raw = 0.3
    # This is a post-first-result grace, not a minimum loading screen. The
    # settings UI allows 0.3s; honour it instead of silently clamping the
    # fast path. Providers keep filling the live source window afterwards.
    return max(0.3, min(raw, 4.0))

def _source_result_goal():
    """Unique-row threshold for the cinematic source-search screen.

    Kodi enum values are stored as zero-based indices.  A goal of ``0`` means
    patient mode: do not early-open; wait for every source (bounded by the
    existing global source timeout).
    """
    try:
        raw = str(ADDON.getSetting('streams_result_goal') or '1').strip()
        idx = int(float(raw))
    except Exception:
        idx = 1
    # The shipped default index used to mean 20 rows. Opening the live picker
    # should not wait for a large aggregator dump: ten distinct rows are
    # already enough to choose, and every pending provider continues filling
    # the same window in the background.
    return {0: 4, 1: 4, 2: 10, 3: 0}.get(idx, 4)

def _source_enough_wait_seconds():
    try:
        raw = float(ADDON.getSetting('streams_enough_wait_seconds') or 5.0)
    except Exception:
        raw = 5.0
    # This is only the foreground wait. The existing race remains alive and
    # slow providers keep publishing into the open source window.
    return max(1.5, min(raw, 4.0))

def _source_progress_unique_count(entries, out=None):
    """Return the post-dedup count without ranking or rebuilding UI rows.

    v5.10.438: ``out`` (a list) receives the rows the count stands for, so
    the search screen can show how many are 4K, 1080p, cached and so on."""
    rows = list(entries or [])
    try:
        rows, _removed = _collapse_repeated_provider_rows(rows)
    except Exception:
        pass
    try:
        mode = _dedup_mode()
        if mode != 'off':
            order = (ADDON.getSetting('source_priority_order') or '')
            rows, _removed = dedupe_stream_entries(
                rows, mode=mode,
                priority=[part.strip().lower() for part in order.split(',') if part.strip()],
            )
    except Exception:
        pass
    if out is not None:
        out[:] = rows
    return len(rows)

def _collect_stream_entries(targets, media_type, canonical_id, best_meta, art, bg, ids, title='',
                            video_id='', season=None, episode=None, show_title='', resume_seconds=0.0,
                            resume_percent=0.0,
                            stop_after_first=False, show_loader=False,
                            processed_targets=None, scan_state=None, progress=None):
    entries = []
    if not targets:
        return entries

    loader_title = title or show_title or best_meta.get('name') or canonical_id or tr('المصادر')
    # v4.6.3: warm the MDBList aggregated-ratings cache in the background
    # while the providers are queried anyway. The picker's tmdbh_context
    # overlay only ever READS the warm cache (no network in its hot path) —
    # and since 4.2.2 nothing had ever warmed it, so the Letterboxd /
    # MDBList / MAL chips never rendered. Keyed by tmdb id first, exactly
    # like TMDb Helper's own MDBList lookups.
    try:
        from . import mdblist as _mdb_warm
        _mdb_warm.warm_ratings_async(
            imdb_id=(ids or {}).get('imdb_id') or '',
            media_type=media_type,
            tmdb_id=(ids or {}).get('tmdb_id') or '')
    except Exception as _silent_exc:
        log.silent('MDBLIST_WARM', _silent_exc)
    def _run(loader=None):
        # v3.9.43: hard global wall-clock ceiling. Per-provider timeouts
        # protect against any single provider hanging, but if many slow
        # providers each take the full per-provider timeout (which can
        # be 15 seconds for AIOStreams), the cumulative wait can feel
        # like a hang to the user. The ceiling forces the loop to exit
        # even if iter_parallel still has outstanding work. Twenty-five
        # seconds is generous for any realistic scan; the cancel and
        # "اكتفي بالموجود" buttons remain available throughout.
        import time as _t
        _started_at = _t.time()
        _hard_deadline = _started_at + 25.0
        _result_goal = _source_result_goal() if stop_after_first else 0
        _enough_wait = _source_enough_wait_seconds() if stop_after_first else 25.0
        _quick_grace = _source_quick_open_seconds() if stop_after_first else 0.0
        _parallel_timeout = (
            25.0 if (not stop_after_first or _result_goal == 0)
            else min(25.0, _enough_wait)
        )
        _unique_count = 0
        _source_race = start_parallel_race(
            lambda t: _fetch_stream_payload(t, media_type), targets,
            workers=_source_parallel_workers(len(targets)),
            # One race lives through both the foreground and live-refresh
            # phases, so slow aggregators are never requested twice.
            timeout=25.0, lane='streams',
        )

        # v5.10.612: a source card opened the page: it opens on that add-on's copies, so the
        # race waits for them (a cache hit is instant) instead of the first add-on to answer
        _card_want = ''
        try:
            _card_home = xbmcgui.Window(10000)
            _card_name = _card_home.getProperty('dexhub.src.group')
            _card_at = float(_card_home.getProperty('dexhub.src.group.at') or 0)
            _card_want = ('V:%s' % _card_name.strip().upper()) if _card_name and \
                0 <= _t.time() - _card_at < 60 else ''
        except Exception:
            _card_want = ''

        _card_seen = [not _card_want]

        def _card_ready():
            if _card_seen[0]:
                return True
            try:
                from .source_browser import _row_group_filter as _grp
                _card_seen[0] = any(_grp(r) == _card_want for r in entries if isinstance(r, dict))
            except Exception:
                _card_seen[0] = True
            return _card_seen[0]

        for idx, (target, data) in enumerate(_iter_source_race(
                _source_race, lambda: (_unique_count if _card_ready() else 0),
                lambda: bool(entries) and _card_ready(),
                _started_at, _parallel_timeout, stop_after_first,
                _result_goal, _quick_grace,
                should_stop=(loader.is_stopped if loader is not None else None),
                consume_continue=(loader.consume_continue_search if loader is not None else None),
                clear_sufficient=(loader.clear_sufficient if loader is not None else None),
                mark_sufficient=(lambda: loader.mark_sufficient(auto_seconds=0)
                                 if loader is not None else None),
            ), start=1):
            _now = _t.time()
            if _now > _hard_deadline:
                try:
                    xbmc.log('[DexHub] source gathering hit 25s hard ceiling — %d targets processed, %d entries gathered' % (idx, len(entries)), xbmc.LOGINFO)
                except Exception:
                    pass
                break
            provider, request_id = target
            request_id = str((provider or {}).get('_resolved_request_id') or request_id)
            if processed_targets is not None:
                try:
                    processed_targets.append(target)
                except Exception:
                    pass
            if loader is not None:
                # v3.9.32: respect either button. The XML now shows two:
                #   "اكتفي بالموجود" → stop scan, keep partial entries
                #   "إلغاء"            → stop scan AND drop entries (true abort)
                # is_stopped() is true for either; we differentiate after
                # the loop so the caller sees the right result list.
                if loader.is_stopped():
                    break
                loader.update(
                    provider_name=provider.get('name') or (provider.get('manifest') or {}).get('name') or '',
                    index=idx,
                    status=tr('جار البحث عن المصادر...'),
                    sub_status='%d %s' % (len(entries), tr('مصدر')) if entries else '',
                )
            if isinstance(data, Exception) or not data:
                if progress is not None:
                    try:
                        progress(idx, len(targets), entries)
                    except Exception:
                        pass
                continue
            before = len(entries)
            _append_stream_entries_from_data(
                entries, data, provider, request_id, media_type, canonical_id, best_meta, art, bg, ids,
                title=title, video_id=video_id, season=season, episode=episode, show_title=show_title,
                resume_seconds=resume_seconds, resume_percent=resume_percent,
            )
            if len(entries) > before:
                _unique_rows = []
                _unique_count = _source_progress_unique_count(entries, _unique_rows)
            else:
                _unique_rows = None
            if progress is not None:
                # v5.10.253: the player's Sources panel fills as each
                # provider answers
                try:
                    progress(idx, len(targets), entries)
                except Exception:
                    pass
            if loader is not None:
                loader.add_results(
                    len(entries) - before,
                    provider_name=provider.get('name') or (provider.get('manifest') or {}).get('name') or '',
                    unique_total=_unique_count,
                    rows=_unique_rows,
                )
        if scan_state is not None:
            scan_state['race'] = _source_race
            scan_state['pending_targets'] = _source_race.pending_items()
        if (scan_state is None or
                (loader is not None and loader.is_cancelled())):
            _source_race.cancel()
        if loader is not None:
            # v3.9.32: if the user pressed the true Cancel button (not
            # "Use what's found"), wipe the partial entries so the
            # caller treats it as an aborted search rather than showing
            # half-scanned sources the user explicitly didn't want.
            if loader.is_cancelled():
                entries[:] = []
            loader.set_finalizing()

    if show_loader:
        # v5.10.15: hold the subtitle broker back while the loading screen is
        # the user's whole world. Released in the finally below, so a cancel,
        # a zero-result scan or an exception all still free it.
        try:
            from .playback.subtitle_files import hold_for_source_scan as _hold_subs
            _hold_subs()
        except Exception:
            pass
        # v3.9.59/v3.9.60: build the subtitle for the bottom-sheet
        # layout's hero area: "2023 • Drama, Sci-Fi • S2E5".
        try:
            sub_parts = []
            _year = best_meta.get('year') or best_meta.get('releaseInfo') or ''
            if _year:
                sub_parts.append(str(_year))
            _genres = best_meta.get('genres') or best_meta.get('genre') or []
            if isinstance(_genres, list) and _genres:
                sub_parts.append(', '.join(str(g) for g in _genres[:2] if g))
            elif isinstance(_genres, str) and _genres:
                sub_parts.append(_genres)
            if season is not None and episode is not None:
                try:
                    sub_parts.append('S%dE%d' % (int(season), int(episode)))
                except Exception:
                    pass
            loader_subtitle = '  •  '.join(sub_parts)
        except Exception:
            loader_subtitle = ''

        # v3.9.89: pass the raw addon poster + IDs to the dialog and let
        # it route through art.clean_poster (same policy as the results
        # window and the player overlay). MetaHub TMDb wins when IMDb is
        # known; addon URL when it's clearly not a logo; local portrait
        # placeholder otherwise. NEVER fanart/thumb — they are landscape
        # and render as a banner stuck at the top of an empty card.
        _media_type_for_loader = (
            (best_meta or {}).get('media_type')
            or (best_meta or {}).get('type')
            or media_type
            or 'movie'
        )
        # v4.6.0: full ordered provider list for the dashboard cards.
        _loader_names = []
        for _tgt in targets:
            try:
                _prov = _tgt[0] or {}
                _nm = str(_prov.get('name')
                          or (_prov.get('manifest') or {}).get('name') or '').strip()
            except Exception:
                _nm = ''
            if _nm and _nm not in _loader_names:
                _loader_names.append(_nm)
        with SourcesLoadingDialog(
            title=loader_title,
            subtitle=loader_subtitle,
            fanart=bg or (art or {}).get('fanart') or '',
            poster=(art or {}).get('poster') or '',
            clearlogo=(art or {}).get('clearlogo') or (art or {}).get('logo') or '',
            media_type=_media_type_for_loader,
            imdb_id=(ids or {}).get('imdb_id') or '',
            tmdb_id=(ids or {}).get('tmdb_id') or '',
            provider_count=len(targets),
            provider_names=_loader_names,
        ) as loader:
            try:
                _run(loader)
            finally:
                try:
                    from .playback.subtitle_files import release_source_scan as _release_subs
                    _release_subs()
                except Exception:
                    pass
    else:
        _run(None)
    return entries

_STREAM_REFRESH_SEM = threading.BoundedSemaphore(2)

def _start_stream_session_refresh(session_key, initial_entries, remaining_targets, media_type, canonical_id,
                                  best_meta, art, bg, ids, title='', video_id='', season=None,
                                  episode=None, show_title='', resume_seconds=0.0,
                                  resume_percent=0.0, scan_race=None):
    if not session_key or not remaining_targets:
        return

    def _worker():
        _acquired = False
        try:
            # Reused foreground futures already own their bounded stream lane;
            # consuming them needs no second network-refresh slot.
            if scan_race is None:
                try:
                    _acquired = _STREAM_REFRESH_SEM.acquire(timeout=1.5)
                except TypeError:
                    _acquired = _STREAM_REFRESH_SEM.acquire(False)
                if not _acquired:
                    xbmc.log('[DexHub] live source refresh slots busy; continuing in low-concurrency mode', xbmc.LOGINFO)
        except Exception:
            _acquired = False
        entries = list(initial_entries or [])
        version = 1
        last_request_id = str(video_id or '')
        refresh_race = scan_race
        pending_count = len(remaining_targets)
        failed_count = 0
        last_name = ''   # v5.10.439: the add-on that answered last (Halo)

        # v5.10.668: what the list shows, duplicates out. A status update sent the rows as they
        # came from the add-ons, so the list jumped to the raw count and back (1011, 482, 1755, 806).
        shown = list(entries)

        def _publish_status(done=False):
            nonlocal version
            version += 1
            return source_session.update(session_key, {
                'entries': list(shown), 'done': done, 'version': version,
                'search_pending': pending_count,
                'search_failed': failed_count,
                'search_last': last_name,
            })

        _publish_status()
        try:
            refresh_workers = (_source_parallel_workers(len(remaining_targets))
                               if _acquired else 1)
            if refresh_race is not None:
                # Reuse the live futures. Never re-submit: the originals are
                # still in flight and a second fetch would double the network,
                # the JSON walk and the UI work for the same rows.
                _continue = getattr(refresh_race, 'continue_in_background', None)
                if _continue is not None:
                    _continue(seconds=25.0)
                _iterator = refresh_race.iter_completed(timeout=25.0)
            else:
                # v5.10.15: no race to inherit (pre-cached entries, or a caller
                # that never ran a foreground scan). Only targets that were
                # genuinely never dispatched may be fetched here.
                xbmc.log('[DexHub] refresh handoff: NO race to reuse — dispatching %d target(s)'
                         % len(remaining_targets), xbmc.LOGINFO)
                refresh_race = start_parallel_race(
                    lambda t: _fetch_stream_payload(t, media_type),
                    remaining_targets, workers=refresh_workers, timeout=25.0,
                    lane='stream_refresh')
                _iterator = refresh_race.iter_completed(timeout=25.0)
            # Back closes the session synchronously. Registering the owned
            # race gives that action a direct cancellation path instead of
            # waiting for the next provider completion to notice the closure.
            source_session.register_cancel(session_key, refresh_race.cancel)
            for target, data in _iterator:
                # v5.10.15: the source window can be closed (or Kodi can move
                # on to another item) while slow providers are still answering.
                # The 5.10.14 log shows exactly that outcome: background work
                # outliving its window, then a stuck invoker on the next click
                # ("waiting on thread" + "Error resolving item") and an
                # "EXCEPTION: Window id does not exist" from a dead window.
                # Check every iteration, not just once before the loop.
                if not source_session.is_active(session_key):
                    xbmc.log('[DexHub] live source refresh stopped: session %s closed'
                             % session_key, xbmc.LOGINFO)
                    if refresh_race is not None:
                        try:
                            refresh_race.cancel()
                        except Exception:
                            pass
                    break
                try:
                    provider, request_id = target
                    request_id = str((provider or {}).get('_resolved_request_id') or request_id)
                except Exception:
                    continue
                last_request_id = str(video_id or request_id or last_request_id or '')
                pending_count = max(0, pending_count - 1)
                last_name = str((provider or {}).get('name') or '')
                if isinstance(data, Exception):
                    failed_count += 1
                if isinstance(data, Exception) or not data:
                    _publish_status()
                    continue
                # Closing can race with a just-completed future. Do not spend
                # CPU parsing/formatting hundreds of rows after the user left.
                if not source_session.is_active(session_key):
                    break
                before = len(entries)
                _append_stream_entries_from_data(
                    entries, data, provider, request_id, media_type, canonical_id, best_meta, art, bg, ids,
                    title=title, video_id=video_id, season=season, episode=episode, show_title=show_title,
                    resume_seconds=resume_seconds, resume_percent=resume_percent,
                )
                if len(entries) == before:
                    _publish_status()
                    continue
                if not source_session.is_active(session_key):
                    break
                fresh = list(entries[before:])
                del entries[before:]
                entries.extend(_finalize_stream_entries(fresh, media_type=media_type, canonical_id=canonical_id, video_id=last_request_id))
                version += 1
                shown = _finalize_stream_entries(list(entries), resort=False, media_type=media_type, canonical_id=canonical_id, video_id=last_request_id)
                if not source_session.update(session_key, {
                    'entries': list(shown),
                    'done': False,
                    'version': version,
                    'search_pending': pending_count,
                    'search_failed': failed_count,
                'search_last': last_name,
                }):
                    break

        finally:
            if refresh_race is not None:
                try:
                    refresh_race.cancel()
                except Exception:
                    pass
            try:
                source_session.update(session_key, {
                    'entries': _finalize_stream_entries(list(entries), resort=False, media_type=media_type, canonical_id=canonical_id, video_id=last_request_id),
                    'done': True,
                    'version': version + 1,
                    'search_pending': pending_count,
                    'search_failed': failed_count,
                'search_last': last_name,
                })
            except Exception:
                pass
            if _acquired:
                try:
                    _STREAM_REFRESH_SEM.release()
                except Exception:
                    pass

    try:
        threading.Thread(target=_worker, name='DexHubStreamRefresh', daemon=True).start()
    except RuntimeError as exc:
        try:
            xbmc.log('[DexHub] skipped background source refresh: %s' % exc, xbmc.LOGWARNING)
        except Exception:
            pass
        try:
            source_session.update(session_key, {
                'entries': _finalize_stream_entries(list(initial_entries or []), resort=False, media_type=media_type, canonical_id=canonical_id, video_id=str(video_id or '')),
                'done': True,
                'version': 2,
                'search_pending': len(remaining_targets),
                'search_failed': 0,
            })
        except Exception:
            pass

def _full_parallel_source_scan_enabled():
    """Optional patient mode: wait for all providers before opening results."""
    try:
        raw = (ADDON.getSetting('streams_full_parallel_scan') or 'false').strip().lower()
    except Exception:
        return False
    return raw in ('true', '1', 'yes', 'on')

def _is_suspect_logo_poster(url):
    """v3.9.85: detect URLs that look like addon icons/logos rather than
    real movie/TV posters. Several Stremio addons (notably some Arabic
    anime addons and small streaming providers) return their OWN logo
    as the poster when their meta record for an item lacks a real one.
    We never want such logos to show in the loading dialog, the source
    picker, or the player overlay — they look broken and identical for
    every item from that addon. The check is two-tier:

      1. Allow-list known reliable poster CDNs (TMDb, MetaHub, Fanart.tv,
         Amazon Images, Imgur). These never get filtered.
      2. Reject URLs matching common addon-icon patterns: paths ending
         in /icon.png, /logo.png, /addon.png, /favicon.*, or containing
         '/logo' or '/icon' segments.

    Returns True if the URL should be treated as a logo (and therefore
    rejected as a poster). False = the URL is fine to use as a poster.
    """
    if not url or not isinstance(url, str):
        return False
    url_low = url.lower()
    safe_hosts = (
        'image.tmdb.org', 'images.metahub.space', 'media-amazon.com',
        'm.media-amazon.com', 'img.youtube.com', 'i.imgur.com',
        'fanart.tv', 'assets.fanart.tv', 'static.metahub.space',
        'image.com', 'imgcdn', 'imageapi',
    )
    for h in safe_hosts:
        if h in url_low:
            return False
    suspect_endings = (
        '/icon.png', '/icon.jpg', '/icon.jpeg', '/icon.webp',
        '/logo.png', '/logo.jpg', '/logo.jpeg', '/logo.webp',
        '/addon.png', '/addon.jpg',
        '/favicon.png', '/favicon.ico', '/favicon.jpg',
        '/poster.png', '/poster.jpg',
        '/banner.png', '/banner.jpg',
    )
    for ending in suspect_endings:
        if url_low.endswith(ending):
            return True
    # Path-segment match — catches /icon/, /logo/, /branding/ subpaths
    for seg in ('/logo/', '/icon/', '/icons/', '/branding/', '/brand/', '/assets/icon'):
        if seg in url_low:
            return True
    return False

def _clean_poster(url, fallback='', imdb_id=''):
    """v3.9.86: poster sourcing with TMDb-first preference.

    Order of preference:
      1. TMDb/MetaHub clean URL if imdb_id is available — most reliable
         source for movie/TV posters, covers ~all titles with an IMDb
         entry, never returns addon logos. MetaHub is the same CDN
         Stremio's official Cinemeta addon uses, keyed by IMDb ID.
      2. The addon-provided URL if it passes the logo-suspect check —
         catches the case where TMDb has no entry but a niche addon
         (anime fan-database, fan-translated content, etc.) does have
         a real poster.
      3. The supplied fallback (typically the fanart/background image
         so the loading dialog and player overlay still show something
         visual even when both sources fail).

    The previous v3.9.85 behaviour was the addon URL first with logo
    filtering. That worked but exposed users to the addon-logo problem
    whenever the addon URL passed the heuristic by luck (e.g. hosted
    on imgur). The user-reported case was an Arabic anime addon
    returning its orange fox icon for the live-action show "FROM";
    moving TMDb to first place fixes that class of issue at the source
    instead of relying on URL pattern detection.
    """
    # Tier 1: TMDb/MetaHub clean URL
    imdb_id = (imdb_id or '').strip()
    if imdb_id.startswith('tt') and len(imdb_id) >= 4:
        return _METAHUB_POSTER % imdb_id
    # Tier 2: addon-provided URL, if not suspect
    if url and not _is_suspect_logo_poster(url):
        return url
    if url:
        try:
            xbmc.log('[DexHub] rejected suspect addon-logo poster: %s' % url[:120], xbmc.LOGINFO)
        except Exception:
            pass
    # Tier 3: caller-supplied fallback
    return fallback or ''

def _quick_to_results_enabled():
    """Default to fast parallel opening with live background completion.

    Full-scan mode is still available for users who prefer waiting up front.
    """
    if _full_parallel_source_scan_enabled():
        return False
    try:
        raw = (ADDON.getSetting('streams_quick_to_results') or 'true').strip().lower()
    except Exception:
        return True

    return raw in ('true', '1', 'yes', 'on')

def _source_scan_cancelled():
    """True when the user backed out of the source scan on purpose.

    v3.9.227: pressing Back mid-scan produced "playback failed" — wrong and
    alarming. The user did not fail; they left. Only a scan that ran to
    completion and genuinely found nothing deserves an error.
    """
    try:
        if xbmc.Monitor().abortRequested():
            return True
    except Exception:
        pass
    for prop in ('dexhub.sources.cancelled', 'dexhub.sources.stopped'):
        try:
            if (xbmcgui.Window(WINDOW_ID).getProperty(prop) or '') == '1':
                return True
        except Exception:
            continue
    return False

def _server_direct_entry(canonical_id, media_type, season=None, episode=None):
    """Play a server item DIRECTLY when the source scan comes back empty.

    v3.9.207 — the honest fix for content that lives ONLY on the user's server.

    A Turkish series with no IMDb/TMDb entry cannot be matched by any Stremio
    addon, and the id-based lookup inside the native Plex/Emby source step has
    nothing to match on either — so the scan ends with zero sources and the
    item simply refuses to play. But we do not NEED to search: the item came
    from the server, we hold its rating key, and the file is right there.

    So when the canonical id IS a server id (`plex:<server>:<key>` /
    `emby:<key>`), resolve the file straight from that server and hand back one
    ready-to-play entry. Identified content is untouched — this only runs after
    everything else has already returned nothing.
    """
    cid = str(canonical_id or '')
    if not cid.startswith(('plex:', 'emby:')):
        return []
    try:
        backend, rest = cid.split(':', 1)
        if backend == 'plex':
            server_id, rating_key = rest.split(':', 1)
            server = _plex_server(server_id)
            item = plex_client.metadata(server, rating_key)
            versions = [v for v in (item.get('versions') or []) if v.get('part_key')]
            make_url = lambda v: plex_client.playback_url(item, part_key=v['part_key'])
            poster = plex_client.artwork_url(item, item.get('thumb') or '')
            label = 'PLEX NATIVE'
            colour = PLEX_COLOR
            server_name = server.get('name') or 'Plex'
        else:
            rating_key = rest
            server = _emby_server()
            item = emby_client.metadata(server, rating_key)
            versions = [v for v in (item.get('versions') or []) if v.get('media_source_id')]
            make_url = lambda v: emby_client.playback_url(
                server, item.get('rating_key'), v.get('media_source_id') or '')
            poster = emby_client.artwork_url(server, item.get('thumb') or '')
            label = 'EMBY NATIVE'
            colour = EMBY_COLOR
            server_name = server.get('name') or 'Emby'
    except Exception as exc:
        xbmc.log('[DexHub] direct server play unavailable: %s' % exc, xbmc.LOGWARNING)
        return []

    if not versions:
        return []

    entries = []
    for version in versions:
        try:
            url = make_url(version)
        except Exception:
            continue
        name = os.path.basename(version.get('file') or '') or (
            item.get('raw_title') or item.get('title') or 'Direct')
        facts = version.get('info_line') or ''
        payload = {
            'stream_url': url,
            'name': name,
            'title': item.get('title') or '',
            'poster': poster,
            'provider_name': '%s \u2022 %s' % (
                'Plex' if label.startswith('PLEX') else 'Emby', server_name),
            'subtitles': list(version.get('subtitles') or []),
            'size_label': version.get('size_label') or '',
        }
        entries.append({
            'stream_key': cache_store.put('stream', payload),
            'name': '[COLOR %s]%s[/COLOR]  %s' % (colour, label, name),
            'quality': version.get('resolution') or '',
            'provider': 'PLEX' if label.startswith('PLEX') else 'EMBY',
            'provider_name_raw': payload['provider_name'],
            'addon': payload['provider_name'],
            'source_site': server_name,
            'size_label': version.get('size_label') or '',
            'size_bytes': version.get('size_bytes') or 0,
            'filename': name,
            'label2': '%s \u2022 %s' % (facts, payload['provider_name']) if facts
                      else payload['provider_name'],
            'source_info': facts,
            'stream_url': url,
        })
    xbmc.log('[DexHub] direct server play: %d version(s) for %s'
             % (len(entries), cid), xbmc.LOGINFO)
    return entries

# v5.10.554: kept the same as plugin.py; only the service warm-up sets it
_WARM_ONLY = False

def _warm_source_targets(targets, media_type):
    from .search import source_engine as _engine
    from .search import results_cache as _results
    targets = list(targets or [])[:12]
    if not targets:
        return 0
    done = []
    lock = threading.Lock()

    found = []

    def _one(target):
        try:
            payload = _engine.fetch(target, media_type, sys.modules[__name__])
        except Exception:
            return
        if isinstance(payload, dict):
            with lock:
                found.append((target[0] or {}, payload.get('streams') or []))
                snapshot = list(found)
            # v5.10.612: the title page's cards fill as each add-on answers
            hook = _WARM_PROGRESS
            if hook is not None:
                try:
                    hook(snapshot)
                except Exception:
                    pass
        try:
            provider, request_id = target
            key = _results.key(provider, media_type, request_id)
            with _results._MEM_LOCK:
                entry = _results._MEM.get(key)
            if entry:
                _results._persist(key, entry)
                with lock:
                    done.append(len(((payload or {}).get('streams') or [])))
        except Exception:
            pass

    threads = []
    for target in targets:
        th = threading.Thread(target=_one, args=(target,), name='DexHubWarm', daemon=True)
        th.start()
        threads.append(th)
    deadline = time.monotonic() + 12.0
    for th in threads:
        th.join(max(0.0, deadline - time.monotonic()))
    xbmc.log('[DexHub] sources warmed: %d of %d providers, %d streams' % (
        len(done), len(targets), sum(done)), xbmc.LOGINFO)
    global _WARM_SUMMARY
    with lock:
        _WARM_SUMMARY = _warm_summary(found)
    return len(done)


# v5.10.554: copied so this file matches plugin.py (the two drifted apart)
def _provider_position(provider):
    """v5.10.292: the add-on's place in the Sources list (Nuvio's order)."""
    try:
        from .dexhub import store as _store_mod
        want = {str((provider or {}).get(k) or '').strip().lower()
                for k in ('id', 'base_url', 'manifest_url', 'transport_url')} - {''}
        for index, row in enumerate(_store_mod.list_providers() or []):
            have = {str((row or {}).get(k) or '').strip().lower()
                    for k in ('id', 'base_url', 'manifest_url', 'transport_url')} - {''}
            if want & have:
                return index
    except Exception:
        pass
    return 9999


_WARM_RAIL = []
_WARM_PROGRESS = None


def _warm_summary(found):
    """v5.10.448: what the title page's "Available on" card shows: each
    provider that answered, its best quality, Dolby Vision or HDR there,
    and how many links; the best first."""
    out = []
    for provider, streams in found:
        if not streams:
            continue
        best, rank, dv, hdr = 'SD', 1, False, False
        for stream in streams:
            text = ' '.join(str((stream or {}).get(k) or '') for k in ('name', 'title', 'description'))
            for pattern, label, value in _WARM_RANKS:
                if value > rank and pattern.search(text):
                    best, rank = label, value
                    break
            dv = dv or bool(_WARM_DV.search(text))
            hdr = hdr or bool(_WARM_HDR.search(text))
        name = str(provider.get('name') or provider.get('id') or '').strip()
        if name:
            out.append({'name': name, 'q': best, 'rank': rank, 'hdr': 'DV' if dv else ('HDR' if hdr else ''),
                        'n': len(streams)})
    out.sort(key=lambda row: (-row['rank'], -row['n']))
    # v5.10.612: and the title page's Flix cards, when they are on (title_sources)
    global _WARM_RAIL
    try:
        from . import title_sources
        _WARM_RAIL = title_sources.groups(found) if title_sources.enabled() else []
    except Exception:
        _WARM_RAIL = []
    return out


def _autopick_active(pick_dialog=False):
    """v5.10.295: the faster autoplay only runs in "Best quality automatically"."""
    return (not pick_dialog) and _default_playback_mode() == 'autoplay'


def _autopick_collect(targets, fetch, append, entries):
    from . import autopick
    return autopick.collect_early(targets, fetch, append, _autopick_pool(), xbmc=xbmc,
                                  has_rows=lambda: bool(entries))


def _autopick_play(entries, resume_seconds, resume_percent, show_key=''):
    """Play the best row that answers; remember a series' stream family."""
    from . import autopick
    index = 0
    try:
        def _headers_for(entry):
            ctx = cache_store.get('stream', entry.get('stream_key')) or {}
            return ctx.get('request_headers')
        index = autopick.verify_pick(entries, _autopick_pool(), headers_for=_headers_for, xbmc=xbmc)
    except Exception as exc:
        xbmc.log('[DexHub] autopick verify skipped: %s' % exc, xbmc.LOGWARNING)
        index = 0
    if show_key:
        try:
            autopick.remember_show(_profile_path(), show_key, entries[index])
        except Exception:
            pass
    return play(entries[index]['stream_key'], resume_seconds=resume_seconds, resume_percent=resume_percent)



# v5.10.554: copied so this file matches plugin.py (the two drifted apart)
_WARM_RANKS = ((re.compile(r'2160|\b4k\b|\buhd\b', re.I), '4K', 4), (re.compile(r'1080', re.I), '1080p', 3),
               (re.compile(r'720', re.I), '720p', 2))


_WARM_DV = re.compile(r'\bdv\b|dolby[ ._-]?vision|\bdovi\b', re.I)


_WARM_HDR = re.compile(r'\bhdr(?:10\+?)?\b', re.I)


def _autopick_pool():
    from .dexhub.client import _get_pool
    return _get_pool(8, 'streams')



def streams(media_type, canonical_id, title='', resume_seconds='0', resume_percent='', preferred_provider_name='', source_provider_id='', source_mode='', seed_ids=None, ui_seed=None):
    _prepare_started = time.monotonic()
    from . import source_diagnostics
    source_diagnostics.reset()
    _clear_source_transient_props(clear_global=False)
    _mark_interactive_busy()
    providers = _provider_order_for_id_with_context(media_type, canonical_id, source_provider_id=source_provider_id)
    best_meta, has_cached_meta = _fast_meta_for_sources(media_type, canonical_id, providers, title=title, source_provider_id=source_provider_id, seed_ids=seed_ids)
    xbmc.log('[DexHub timing] stage=source-meta ms=%.1f' % ((time.monotonic() - _prepare_started) * 1000), xbmc.LOGINFO)
    best_meta = _merge_ui_seed_into_meta(best_meta, ui_seed)
    provider_fb = _item_fallback_art(providers[0] if providers else {}, media_type)
    art = _resolve_meta_art(providers[0] if providers else {}, media_type, best_meta, fallback_art=provider_fb,
                            lazy=bool((best_meta or {}).get('poster'))) if has_cached_meta else dict(provider_fb)
    art = _prefer_item_art(art, best_meta, media_type, fallback_art=provider_fb)
    art = _merge_ui_seed_into_art(art, ui_seed)
    art = _source_ui_art(art, provider_fb)
    ids = _merge_seed_ids(_merge_seed_ids(extract_ids(best_meta), seed_ids or {}), _get_tmdbh_seed_ids(canonical_id))
    ids = _enrich_stream_ids(ids, media_type, meta=best_meta, canonical_id=canonical_id, title=title or best_meta.get('name') or best_meta.get('title') or '')
    stream_meta = _meta_with_seed_ids(best_meta, ids)
    # Subtitle discovery is independent from the chosen release. Start it at
    # the same moment as stream discovery so one fixed five-second budget
    # covers both phases. Source/native sidecars are still merged only after
    # the user picks the exact stream.
    try:
        start_subtitle_prefetch(
            media_type, canonical_id, ids=ids,
            title=title or best_meta.get('name') or best_meta.get('title') or canonical_id,
        )
    except Exception as exc:
        xbmc.log('[DexHub] source-scan subtitle prefetch failed: %s' % exc,
                 xbmc.LOGDEBUG)
    _prime_best_meta_async(media_type, canonical_id, providers, source_provider_id=source_provider_id)
    win = xbmcgui.Window(WINDOW_ID)
    logo = art.get('clearlogo') or ''
    win.setProperty('clearlogo', logo)
    win.setProperty('tvshow.clearlogo', logo)
    bg = _content_background(art, provider_fb)
    win.setProperty('fanart', bg)
    win.setProperty('poster', art.get('poster') or '')
    try:
        resume_seconds = float(resume_seconds or 0.0)
    except Exception:
        resume_seconds = 0.0
    try:
        resume_percent_val = float(resume_percent or 0.0)
    except Exception:
        resume_percent_val = 0.0
    targets_all = _prioritize_provider_targets(list(_stream_provider_targets(media_type, canonical_id, meta=stream_meta)), preferred_provider_name=preferred_provider_name)
    if _WARM_ONLY:
        return _warm_source_targets(targets_all, media_type)
    targets_all, _kodi_late = _kodi_sources_lane(targets_all, media_type)
    targets, fallback_targets = _split_targets_by_source_mode(targets_all, source_provider_id=source_provider_id, source_mode=source_mode)

    xbmc.log('[DexHub timing] stage=source-prepare-total ms=%.1f' % ((time.monotonic() - _prepare_started) * 1000), xbmc.LOGINFO)

    # v3.9.65: race all candidate providers and open the source picker
    # as soon as the FIRST entry arrives (instead of waiting for every
    # provider). Slow providers continue to fill the live results window
    # through the existing stream_session refresh thread, and the user
    # can click any source the moment it appears.
    _quick = _quick_to_results_enabled()
    loading_art = _loading_art_fast(media_type, best_meta, art, bg, ids, title=title or canonical_id)
    art = _merge_ui_seed_into_art(art, loading_art)
    bg = loading_art.get('fanart') or bg
    processed_targets = []
    scan_state = {}
    entries = _collect_stream_entries(
        targets, media_type, canonical_id, best_meta, art, bg, ids,
        title=title, resume_seconds=resume_seconds, resume_percent=resume_percent_val, show_loader=True,
        stop_after_first=_quick, processed_targets=processed_targets,
        scan_state=scan_state,
    )
    _active_race = scan_state.get('race')
    if _active_race is not None:
        remaining_targets = _active_race.pending_items()
    else:
        processed_set = set((id(p), rid) for p, rid in processed_targets)
        remaining_targets = [t for t in targets if (id(t[0]), t[1]) not in processed_set]
    if not entries and fallback_targets:
        processed_targets = []
        try:
            if _active_race is not None:
                _active_race.cancel()
        except Exception:
            pass
        scan_state = {}
        entries = _collect_stream_entries(
            fallback_targets, media_type, canonical_id, best_meta, art, bg, ids,
            title=title, resume_seconds=resume_seconds, resume_percent=resume_percent_val, show_loader=True,
            stop_after_first=_quick, processed_targets=processed_targets,
            scan_state=scan_state,
        )
        _active_race = scan_state.get('race')
        if _active_race is not None:
            remaining_targets = _active_race.pending_items()
        else:
            processed_set = set((id(p), rid) for p, rid in processed_targets)
            remaining_targets = [t for t in fallback_targets if (id(t[0]), t[1]) not in processed_set]
    if not entries and _kodi_late:
        entries = _kodi_collect(_kodi_late, _kodi_rows_converter(
            media_type, canonical_id, best_meta, art, bg, ids, title=title,
            resume_seconds=resume_seconds, resume_percent=resume_percent_val))
        _kodi_late = None
    if not entries:
        # Nothing matched anywhere — but if this item CAME from the user's own
        # server we do not need a match at all: play the file directly.
        entries = _server_direct_entry(canonical_id, media_type)
    if not entries:
        try:
            if _active_race is not None:
                _active_race.cancel()
        except Exception:
            pass
        _clear_tmdbh_transient()
        _clear_source_transient_props(clear_global=True)
        if _source_scan_cancelled():
            xbmc.log('[DexHub] source scan cancelled by the user — no error', xbmc.LOGINFO)
            if HANDLE >= 0:
                try:
                    xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
                except Exception:
                    pass
            return end_dir(cache=False)
        error(tr('لم يتم العثور على روابط تشغيل'))
        if HANDLE >= 0:
            try:
                xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
            except Exception:
                pass
        return end_dir()
    entries = _finalize_stream_entries(entries, media_type=media_type, canonical_id=canonical_id)
    # Pull plot/year/genre/rating from best_meta so the source window can
    # render the redesigned hero panel (Plot textbox, year-genre-rating row).
    _genres = best_meta.get('genres') or []
    if isinstance(_genres, list):
        _genre_str = ' / '.join([str(g) for g in _genres[:3] if g])
    else:
        _genre_str = str(_genres or '')
    _year_val = ''
    _release = best_meta.get('releaseInfo') or best_meta.get('year') or ''
    if _release:
        _ymatch = YEAR_RE.search(str(_release))
        if _ymatch:
            _year_val = _ymatch.group(1)
    _rating = best_meta.get('imdbRating') or ''
    try:
        if _rating:
            _rating = '%.1f' % float(_rating)
    except Exception:
        _rating = str(_rating or '')
    _src_info = _stream_meta_info_payload(best_meta, media_type=media_type, title=title or best_meta.get('name') or canonical_id)
    _src_studio = _src_info.get('studio') or ''
    if isinstance(_src_studio, (list, tuple)):
        _src_studio = ' / '.join([str(x) for x in _src_studio if x])
    meta = {
        'title': title or best_meta.get('name') or canonical_id,
        'poster': art.get('poster') or provider_fb.get('poster') or provider_fb.get('thumb') or '',
        'fanart': _content_background(art, provider_fb),
        'clearlogo': art.get('clearlogo') or '',
        'plot': best_meta.get('description') or best_meta.get('overview') or '',
        'year': _year_val,
        'genre': _genre_str,
        'rating': _rating,
        'studio': _src_studio,
        'imdb_id': ids.get('imdb_id') or '',
        'tmdb_id': ids.get('tmdb_id') or '',
        'tvdb_id': ids.get('tvdb_id') or '',
        'media_type': media_type,
        'canonical_id': canonical_id,
    }
    session_key = ''
    if remaining_targets or _kodi_late:
        session_key = source_session.create(entries, done=False, version=1)
        if remaining_targets:
            _start_stream_session_refresh(
                session_key, entries, remaining_targets, media_type, canonical_id, best_meta, art, bg, ids,
                title=title, resume_seconds=resume_seconds, resume_percent=resume_percent_val,
                scan_race=_active_race,
            )
        if _kodi_late:
            _kodi_late.attach(session_key, _kodi_rows_converter(
                media_type, canonical_id, best_meta, art, bg, ids, title=title,
                resume_seconds=resume_seconds, resume_percent=resume_percent_val),
                base_done=not remaining_targets)
    return _show_stream_window(entries, meta, session_key=session_key)

def _video_season_num(video):
    """Season number of a Stremio video entry, with season 0 kept as 0.

    v3.9.239: both series_meta() and season() parsed this with a bare
    `or 1` fallback. JSON number 0 is falsy, so SPECIALS
    (season 0) were silently merged into Season 1 — polluting its episode list
    and letting a special "S01E01" collide with the real S01E01, which could
    send stream matching after the wrong video id. A string '0' did NOT trigger
    it (non-empty strings are truthy), so the bug was intermittent by provider.
    Missing/None/garbage still defaults to season 1.
    """
    raw = video.get('season')
    if raw is None or raw == '':
        return 1
    try:
        return int(raw)
    except Exception:
        return 1

def series_meta(media_type, canonical_id, title='', source_provider_id=''):
    providers = _provider_order_for_id_with_context(media_type, canonical_id, source_provider_id=source_provider_id)
    meta = None
    meta_provider = None
    for provider in providers:
        try:
            data = fetch_meta(provider, media_type, canonical_id, timeout_override=fast_timeout('meta'))
            meta = data.get('meta') or data.get('metas')
            if isinstance(meta, list):
                meta = meta[0] if meta else None
            if meta and meta.get('videos'):
                meta_provider = provider
                break
        except Exception:
            continue
    if not meta:
        error(tr('تعذر جلب بيانات المسلسل'))
        return end_dir()
    try:
        from . import meta_source as _meta_source
        if _is_virtual_meta_target(source_provider_id):
            meta = _meta_source.override_virtual_meta(source_provider_id, media_type, meta) or meta
        else:
            meta = _meta_source.override_meta(meta_provider or (providers[0] if providers else {}), media_type, meta) or meta
    except Exception:
        pass
    seasons = {}
    videos = meta.get('videos') or []
    xbmcgui.Window(WINDOW_ID).setProperty(SERIES_PROP_PREFIX + canonical_id, json.dumps(videos))
    art_provider = meta_provider or (providers[0] if providers else {})
    provider_fb = _item_fallback_art(art_provider, media_type)
    series_art = _resolve_meta_art(art_provider, media_type, meta, fallback_art=provider_fb)
    xbmcgui.Window(WINDOW_ID).setProperty(SERIES_PROP_PREFIX + canonical_id + '.art', json.dumps(series_art))
    resolved_series_title = meta.get('name') or title or canonical_id
    xbmcgui.Window(WINDOW_ID).setProperty(SERIES_PROP_PREFIX + canonical_id + '.title', resolved_series_title)
    xbmcgui.Window(WINDOW_ID).setProperty(SERIES_PROP_PREFIX + canonical_id + '.media_type', media_type or 'series')
    xbmcgui.Window(WINDOW_ID).setProperty(SERIES_PROP_PREFIX + canonical_id + '.source_provider_id', source_provider_id if _is_virtual_meta_target(source_provider_id) else ((art_provider or {}).get('id') or source_provider_id or ''))
    xbmcgui.Window(WINDOW_ID).setProperty(SERIES_PROP_PREFIX + canonical_id + '.native_art', '1' if (_provider_prefers_native_art(art_provider) or _provider_uses_explicit_meta_art(art_provider)) else '0')
    ids = _merge_seed_ids(extract_ids(meta), _get_tmdbh_seed_ids(canonical_id))
    for video in videos:
        season_num = _video_season_num(video)
        seasons.setdefault(season_num, []).append(video)
    for season_num in sorted(seasons.keys()):
        _season_label = 'حلقات خاصة' if season_num == 0 else (tr('الموسم %s') % season_num)
        add_item(
            _season_label,
            build_url(action='season', media_type=media_type, canonical_id=canonical_id, season=season_num, title=resolved_series_title),
            info={'title': _season_label, 'tvshowtitle': resolved_series_title, 'mediatype': 'season'},
            art=dict(series_art, thumb=series_art.get('poster'), icon=series_art.get('poster')),
            ids=ids,
        )
    end_dir(content='seasons')

def _precache_episode_async(canonical_id, video_id, season, episode, title='', media_type='series', delay_seconds=60):
    try:
        from . import precache_store as _pc
    except Exception:
        return
    try:
        season_i = int(season or 0)
        episode_i = int(episode or 0)
    except Exception:
        return
    if not canonical_id or season_i <= 0 or episode_i <= 0:
        return
    # Reserve the slot so a second trigger for the same episode (rare but
    # possible if the user replays) doesn't spin up a duplicate scrape.
    if not _pc.mark_inflight(canonical_id, season_i, episode_i):
        return

    def _worker():
        try:
            import time as _t
            if delay_seconds > 0:
                _t.sleep(delay_seconds)
            # Abort if Kodi is shutting down or the user already moved on to
            # something else mid-binge — no point scraping a stale next-up.
            try:
                if xbmc.Monitor().abortRequested():
                    return
            except Exception:
                pass
            try:
                xbmc.log('[DexHub] precache worker scraping s%se%s of %s'
                         % (season_i, episode_i, canonical_id), xbmc.LOGINFO)
            except Exception:
                pass
            # Replicate the early setup that episode_streams() does, but never
            # call into UI code (no loader, no picker open, no transient
            # property writes).
            providers = _provider_order_for_id_with_context(media_type, canonical_id, source_provider_id='')
            best_meta, _has = _fast_meta_for_sources(media_type, canonical_id, providers,
                                                     title=title or canonical_id, source_provider_id='')
            ids = _merge_seed_ids(extract_ids(best_meta), _get_tmdbh_seed_ids(canonical_id))
            ids = _enrich_stream_ids(ids, media_type, meta=best_meta, canonical_id=canonical_id,
                                     title=title or best_meta.get('name') or best_meta.get('title') or '')
            stream_meta = _meta_with_seed_ids(best_meta, ids)
            direct_targets = []
            for provider in store.list_providers():
                if not _get_bool_setting('stremio_sources_enabled', True):
                    break
                if provider.get('enabled') is False or _source_left_out(provider):
                    continue
                if supports_resource(provider, 'stream', media_type=media_type, item_id=video_id):
                    direct_targets.append((provider, video_id))
            from .search.episode_route import merge_targets
            targets_all = merge_targets(_stream_provider_targets(
                media_type, canonical_id, meta=stream_meta, season=season_i, episode=episode_i),
                direct_targets)
            targets_all = _prioritize_provider_targets(targets_all, preferred_provider_name='')
            targets, fallback_targets = _split_targets_by_source_mode(targets_all,
                                                                       source_provider_id='', source_mode='')
            if not targets and not fallback_targets:
                return
            # Silent scrape: show_loader=False. stop_after_first=False so the
            # pre-cache has the FULL list (no point cutting short when no user
            # is waiting). Empty art dicts because we don't need to write to UI.
            entries = _collect_stream_entries(
                targets, media_type, canonical_id, best_meta, {}, '', ids,
                title=title or video_id, video_id=video_id, season=season_i, episode=episode_i,
                show_title=best_meta.get('name') or canonical_id,
                resume_seconds=0.0, resume_percent=0.0,
                show_loader=False, stop_after_first=False, processed_targets=None,
            )
            if not entries and fallback_targets:
                entries = _collect_stream_entries(
                    fallback_targets, media_type, canonical_id, best_meta, {}, '', ids,
                    title=title or video_id, video_id=video_id, season=season_i, episode=episode_i,
                    show_title=best_meta.get('name') or canonical_id,
                    resume_seconds=0.0, resume_percent=0.0,
                    show_loader=False, stop_after_first=False, processed_targets=None,
                )
            if entries:
                _pc.put(canonical_id, season_i, episode_i, entries, meta=best_meta)
                try:
                    xbmc.log('[DexHub] precache STORED %d entries for s%se%s'
                             % (len(entries), season_i, episode_i), xbmc.LOGINFO)
                except Exception:
                    pass
            else:
                try:
                    xbmc.log('[DexHub] precache worker found 0 entries for s%se%s'
                             % (season_i, episode_i), xbmc.LOGWARNING)
                except Exception:
                    pass
        except Exception as exc:
            try:
                xbmc.log('[DexHub] precache worker crashed: %s' % exc, xbmc.LOGWARNING)
            except Exception:
                pass
        finally:
            try:
                _pc.release_inflight(canonical_id, season_i, episode_i)
            except Exception:
                pass

    import threading as _th
    try:
        t = _th.Thread(target=_worker, name='DexHubPrecache-s%se%s' % (season_i, episode_i))
        t.daemon = True
        t.start()
    except RuntimeError as exc:
        try:
            xbmc.log('[DexHub] skipped next-episode precache: %s' % exc, xbmc.LOGWARNING)
        except Exception:
            pass

def _show_imdb_for_episode(canonical_id, video_id, ids):
    """(canonical_id, video_id, ids) with the show's IMDb id when the one
    given is not the show's (an episode's own id). Needs the show's TMDb id;
    one cached TMDb call per show."""
    canonical = str(canonical_id or '').strip()
    base = canonical.split(':')[0]
    tmdb = str((ids or {}).get('tmdb_id') or '').strip()
    if not re.match(r'^tt\d+$', base):
        return canonical_id, video_id, ids
    from . import tmdb_direct as _td
    if not tmdb.isdigit():
        # v5.10.229: no TMDb id known: TMDb's find says whether this IMDb id
        # is an episode's, and names its show
        tmdb = _td.show_tmdb_for_episode_imdb(base) or ''
        if not tmdb.isdigit():
            return canonical_id, video_id, ids
        ids = dict(ids or {}, tmdb_id=tmdb)
    show_imdb = str(_td.imdb_id_for(tmdb, 'tv', timeout=4) or '').strip()
    if not show_imdb.startswith('tt') or show_imdb == base:
        return canonical_id, video_id, ids
    xbmc.log('[DexHub] episode named by %s: the show (tmdb %s) is %s' % (base, tmdb, show_imdb), xbmc.LOGINFO)
    vid = str(video_id or '')
    if vid == canonical or vid.startswith(base + ':') or vid == base:
        vid = show_imdb + vid[len(base):]
    ids = dict(ids or {}, imdb_id=show_imdb)
    return show_imdb + canonical[len(base):], vid, ids


def _show_meta_for_targets(meta, show_canonical, ids):
    """stream_meta for an episode first named by its own IMDb id (v5.10.554).

    _show_imdb_for_episode fixed the id the add-ons are asked with, but the
    servers (Plex, Emby, Silo, Jellyfin) read theirs from the meta: its 'id'
    (still the episode's, and extract_ids lets a tt id win over imdb_id) and
    its name, which was the EPISODE's. The 8 Nov log: "the show (tmdb 108978)
    is tt9288030", then Plex was asked with imdb_id=tt33782685 for the title
    "عنوان الحلقة 401" (TMDb's placeholder name). The show's ids and names go
    in; the episode's name is kept aside as episode_name.
    """
    out = dict(meta or {})
    base = str(show_canonical or '').split(':')[0]
    if base:
        out['id'] = base
    external = dict(out.get('externalIds') or {}) if isinstance(out.get('externalIds'), dict) else {}
    for src, ext_key, camel in (('imdb_id', 'imdb', 'imdbId'), ('tmdb_id', 'tmdb', 'tmdbId')):
        val = str((ids or {}).get(src) or '').strip()
        if val:
            out[src] = val
            out[camel] = val
            external[ext_key] = val
    if external:
        out['externalIds'] = external
    old = str(out.get('name') or out.get('title') or '').strip()
    try:
        from . import tmdb_direct as _td
        names = [str(x) for x in (_td.english_titles_for((ids or {}).get('tmdb_id') or '', 'tv') or []) if x]
    except Exception:
        names = []
    if names:
        out['name'] = out['title'] = out['tvShowTitle'] = names[0]
        if old and old.casefold() not in [x.casefold() for x in names]:
            out['episode_name'] = old
    elif old and re.search(r'(?:\u0627\u0644\u062d\u0644\u0642\u0629|episode)\s*\d+\s*$', old, flags=re.I):
        # "Episode 401" / "عنوان الحلقة 401" names no show
        out['episode_name'] = old
        out['name'] = out['title'] = ''
    xbmc.log('[DexHub] episode targets use the show: id=%s name=%s (was %s)'
             % (out.get('id') or '?', out.get('name') or '-', old or '-'), xbmc.LOGINFO)
    return out


def episode_streams(canonical_id, video_id, season, episode, title='', media_type='', resume_seconds='0', resume_percent='', preferred_provider_name='', source_provider_id='', source_mode='', seed_ids=None, ui_seed=None):
    _prep_started = time.monotonic()
    from . import source_diagnostics
    source_diagnostics.reset()
    _clear_source_transient_props(clear_global=False)
    _mark_interactive_busy()
    media_type = media_type or xbmcgui.Window(WINDOW_ID).getProperty(SERIES_PROP_PREFIX + canonical_id + '.media_type') or 'series'
    source_provider_id = source_provider_id or xbmcgui.Window(WINDOW_ID).getProperty(SERIES_PROP_PREFIX + canonical_id + '.source_provider_id') or ''
    providers = _provider_order_for_id_with_context(media_type, canonical_id, source_provider_id=source_provider_id)
    best_meta, has_cached_meta = _fast_meta_for_sources(media_type, canonical_id, providers, title=title or canonical_id, source_provider_id=source_provider_id, seed_ids=seed_ids)
    best_meta = _merge_ui_seed_into_meta(best_meta, ui_seed)
    provider_fb = _item_fallback_art(providers[0] if providers else {}, media_type)
    art = _resolve_meta_art(providers[0] if providers else {}, media_type, best_meta, fallback_art=provider_fb,
                            lazy=bool((best_meta or {}).get('poster'))) if has_cached_meta else dict(provider_fb)
    art = _prefer_item_art(art, best_meta, media_type, fallback_art=provider_fb)
    art = _merge_ui_seed_into_art(art, ui_seed)
    art = _source_ui_art(art, provider_fb)
    ids = _merge_seed_ids(_merge_seed_ids(extract_ids(best_meta), seed_ids or {}), _get_tmdbh_seed_ids(canonical_id))
    ids = _enrich_stream_ids(ids, media_type, meta=best_meta, canonical_id=canonical_id, title=title or best_meta.get('name') or best_meta.get('title') or '')
    # v5.10.224: a row synced from Trakt or Nuvio can name an episode by the
    # EPISODE's IMDb id (MobLand S2E4 came as tt43338257, the show is
    # tt31510819): every add-on was asked for tt43338257:2:4 and found no
    # streams and no subtitles. The show's TMDb id names its real IMDb id.
    _named_by = canonical_id
    try:
        canonical_id, video_id, ids = _show_imdb_for_episode(canonical_id, video_id, ids)
    except Exception as exc:
        xbmc.log('[DexHub] show imdb check failed: %s' % exc, xbmc.LOGDEBUG)
    stream_meta = _meta_with_seed_ids(best_meta, ids)
    if canonical_id != _named_by:
        stream_meta = _show_meta_for_targets(stream_meta, canonical_id, ids)
    try:
        start_subtitle_prefetch(
            media_type, canonical_id, ids=ids,
            title=title or best_meta.get('name') or canonical_id,
            season=season, episode=episode,
        )
    except Exception as exc:
        xbmc.log('[DexHub] episode source-scan subtitle prefetch failed: %s' % exc,
                 xbmc.LOGDEBUG)
    _prime_best_meta_async(media_type, canonical_id, providers, source_provider_id=source_provider_id)
    win = xbmcgui.Window(WINDOW_ID)
    logo = art.get('clearlogo') or ''
    win.setProperty('clearlogo', logo)
    win.setProperty('tvshow.clearlogo', logo)
    bg = _content_background(art, provider_fb)
    win.setProperty('fanart', bg)
    win.setProperty('poster', art.get('poster') or '')
    direct_targets = []
    for provider in store.list_providers():
        if not _get_bool_setting('stremio_sources_enabled', True):
            break
        if provider.get('enabled') is False or _source_left_out(provider):
            continue
        if _stremio_provider.supports_stream(provider, media_type, item_id=video_id):
            direct_targets.append((provider, video_id))
    try:
        resume_seconds = float(resume_seconds or 0.0)
    except Exception:
        resume_seconds = 0.0
    try:
        resume_percent_val = float(resume_percent or 0.0)
    except Exception:
        resume_percent_val = 0.0
    from .search.episode_route import merge_targets
    targets_all = merge_targets(
        _stream_provider_targets(media_type, canonical_id, meta=stream_meta, season=season, episode=episode),
        direct_targets)
    xbmc.log('[DexHub timing] stage=episode-source-preparation ms=%.1f' % (
        (time.monotonic() - _prep_started) * 1000), xbmc.LOGINFO)
    targets_all = _prioritize_provider_targets(targets_all, preferred_provider_name=preferred_provider_name)
    if _WARM_ONLY:
        return _warm_source_targets(targets_all, media_type)
    targets_all, _kodi_late = _kodi_sources_lane(targets_all, media_type)
    targets, fallback_targets = _split_targets_by_source_mode(targets_all, source_provider_id=source_provider_id, source_mode=source_mode)

    # v3.9.65: same race strategy as movies — open the source picker
    # the moment the FIRST entry arrives (instead of waiting for every
    # provider). Especially valuable for NextUp/collection-driven
    # episode playback where the user wants to start watching ASAP.
    _quick = _quick_to_results_enabled()
    loading_art = _loading_art_fast(media_type, best_meta, art, bg, ids, title=title or best_meta.get('name') or canonical_id)
    art = _merge_ui_seed_into_art(art, loading_art)
    bg = loading_art.get('fanart') or bg

    # v3.9.104: pre-cache hit short-circuits the entire scrape. If the previous
    # episode's playback warmed sources for this one, we use them as-is and
    # the picker opens instantly. Cache miss falls through to the normal
    # network scrape unchanged.
    entries = None
    remaining_targets = []
    try:
        from . import precache_store as _pc
        _hit = _pc.consume(canonical_id, season, episode)
        if _hit:
            cached_entries, _cached_meta = _hit
            if cached_entries:
                entries = list(cached_entries)
                try:
                    xbmc.log('[DexHub] precache HIT for s%se%s (%d entries) — skipping live scrape'
                             % (season, episode, len(entries)), xbmc.LOGINFO)
                except Exception:
                    pass
    except Exception as _pc_exc:
        try:
            xbmc.log('[DexHub] precache lookup failed: %s' % _pc_exc, xbmc.LOGDEBUG)
        except Exception:
            pass

    processed_targets = []
    scan_state = {}
    if entries is None:
        entries = _collect_stream_entries(
            targets, media_type, canonical_id, best_meta, art, bg, ids,
            title=title or video_id, video_id=video_id, season=season, episode=episode,
            show_title=best_meta.get('name') or canonical_id, resume_seconds=resume_seconds, resume_percent=resume_percent_val, show_loader=True,
            stop_after_first=_quick, processed_targets=processed_targets,
            scan_state=scan_state,
        )
        _active_race = scan_state.get('race')
        if _active_race is not None:
            remaining_targets = _active_race.pending_items()
        else:
            processed_set = set((id(p), rid) for p, rid in processed_targets)
            remaining_targets = [t for t in targets if (id(t[0]), t[1]) not in processed_set]
        if not entries and fallback_targets:
            processed_targets = []
            try:
                if _active_race is not None:
                    _active_race.cancel()
            except Exception:
                pass
            scan_state = {}
            entries = _collect_stream_entries(
                fallback_targets, media_type, canonical_id, best_meta, art, bg, ids,
                title=title or video_id, video_id=video_id, season=season, episode=episode,
                show_title=best_meta.get('name') or canonical_id, resume_seconds=resume_seconds, resume_percent=resume_percent_val, show_loader=True,
                stop_after_first=_quick, processed_targets=processed_targets,
                scan_state=scan_state,
            )
            _active_race = scan_state.get('race')
            if _active_race is not None:
                remaining_targets = _active_race.pending_items()
            else:
                processed_set = set((id(p), rid) for p, rid in processed_targets)
                remaining_targets = [t for t in fallback_targets if (id(t[0]), t[1]) not in processed_set]
    if not entries and _kodi_late:
        entries = _kodi_collect(_kodi_late, _kodi_rows_converter(
            media_type, canonical_id, best_meta, art, bg, ids, title=title or video_id, video_id=video_id,
            season=season, episode=episode, show_title=best_meta.get('name') or canonical_id,
            resume_seconds=resume_seconds, resume_percent=resume_percent_val))
        _kodi_late = None
    if not entries:
        try:
            if entries is None or _active_race is not None:
                _active_race.cancel()
        except Exception:
            pass
        _clear_tmdbh_transient()
        _clear_source_transient_props(clear_global=True)
        if _source_scan_cancelled():
            xbmc.log('[DexHub] source scan cancelled by the user — no error', xbmc.LOGINFO)
            return end_dir(cache=False)
        error(tr('لم يتم العثور على روابط تشغيل للحلقة'))
        return end_dir()
    entries = _finalize_stream_entries(entries, media_type=media_type, canonical_id=canonical_id, video_id=video_id)
    # Pull plot/year/genre/rating from best_meta so the source window can
    # render the redesigned hero panel for the episode picker too.
    _ep_genres = best_meta.get('genres') or []
    if isinstance(_ep_genres, list):
        _ep_genre_str = ' / '.join([str(g) for g in _ep_genres[:3] if g])
    else:
        _ep_genre_str = str(_ep_genres or '')
    _ep_year_val = ''
    _ep_release = best_meta.get('releaseInfo') or best_meta.get('year') or ''
    if _ep_release:
        _ep_ymatch = YEAR_RE.search(str(_ep_release))
        if _ep_ymatch:
            _ep_year_val = _ep_ymatch.group(1)
    _ep_rating = best_meta.get('imdbRating') or ''
    try:
        if _ep_rating:
            _ep_rating = '%.1f' % float(_ep_rating)
    except Exception:
        _ep_rating = str(_ep_rating or '')
    _ep_info = _stream_meta_info_payload(best_meta, media_type=media_type, title=title or video_id, show_title=best_meta.get('name') or canonical_id, season=season, episode=episode)
    _ep_studio = _ep_info.get('studio') or ''
    if isinstance(_ep_studio, (list, tuple)):
        _ep_studio = ' / '.join([str(x) for x in _ep_studio if x])
    meta = {
        'title': title or video_id,
        'poster': art.get('poster') or provider_fb.get('poster') or provider_fb.get('thumb') or '',
        'fanart': _content_background(art, provider_fb),
        'clearlogo': art.get('clearlogo') or '',
        'plot': best_meta.get('description') or best_meta.get('overview') or '',
        'year': _ep_year_val,
        'genre': _ep_genre_str,
        'rating': _ep_rating,
        'studio': _ep_studio,
        'imdb_id': ids.get('imdb_id') or '',
        'tmdb_id': ids.get('tmdb_id') or '',
        'tvdb_id': ids.get('tvdb_id') or '',
        'media_type': media_type,
        'canonical_id': canonical_id,
        'season': season,
        'episode': episode,
    }
    session_key = ''
    if remaining_targets or _kodi_late:
        session_key = source_session.create(entries, done=False, version=1)
        if remaining_targets:
            _start_stream_session_refresh(
                session_key, entries, remaining_targets, media_type, canonical_id, best_meta, art, bg, ids,
                title=title or video_id, video_id=video_id, season=season, episode=episode,
                show_title=best_meta.get('name') or canonical_id, resume_seconds=resume_seconds, resume_percent=resume_percent_val,
                scan_race=_active_race,
            )
        if _kodi_late:
            _kodi_late.attach(session_key, _kodi_rows_converter(
            media_type, canonical_id, best_meta, art, bg, ids, title=title or video_id, video_id=video_id,
            season=season, episode=episode, show_title=best_meta.get('name') or canonical_id,
            resume_seconds=resume_seconds, resume_percent=resume_percent_val), base_done=not remaining_targets)
    return _show_stream_window(entries, meta, session_key=session_key)

def _resolve_best_id(video_type, tmdb_id='', imdb_id='', tvdb_id='', title=''):
    if tmdb_id:
        return 'tmdb:%s' % tmdb_id
    if imdb_id:
        return imdb_id if str(imdb_id).startswith('tt') else 'imdb:%s' % imdb_id
    if tvdb_id:
        return 'tvdb:%s' % tvdb_id
    return title or ''

def _find_episode_video_id(canonical_id, season, episode):
    cached = _meta_mem_get('series', canonical_id) or {}
    for video in cached.get('videos') or []:
        try:
            if (int(video.get('season') or 0) == int(season) and
                    int(video.get('episode') or 0) == int(episode) and video.get('id')):
                return video['id'], cached.get('name') or cached.get('title') or ''
        except (TypeError, ValueError, AttributeError):
            continue
    providers = _provider_order_for_id('series', canonical_id)
    for provider in providers:
        try:
            data = fetch_meta(provider, 'series', canonical_id, timeout_override=fast_timeout('meta'))
            meta = data.get('meta') or data.get('metas')
            if isinstance(meta, list):
                meta = meta[0] if meta else None
            videos = (meta or {}).get('videos') or []
            if isinstance(meta, dict) and videos:
                _meta_mem_put('series', canonical_id, meta)
            for video in videos:
                if int(video.get('season') or 0) == int(season or 0) and int(video.get('episode') or 0) == int(episode or 0):
                    return video.get('id') or canonical_id, (meta or {}).get('name') or canonical_id
        except Exception:
            continue
    return canonical_id, ''

def _tmdbh_resume_from_continue(media_type='movie', canonical_id='', tmdb_id='', imdb_id='', tvdb_id='', season='', episode='', title=''):
    from .helper_route import resume_from_continue
    return resume_from_continue(sys.modules[__name__], media_type=media_type, canonical_id=canonical_id, tmdb_id=tmdb_id, imdb_id=imdb_id, tvdb_id=tvdb_id, season=season, episode=episode, title=title)

def _persist_unified_resume_hint(hint, media_type, canonical_id, video_id, title='', season=None, episode=None, ids=None, poster='', fanart='', clearlogo=''):
    from .helper_route import persist_resume_hint
    return persist_resume_hint(sys.modules[__name__], hint=hint, media_type=media_type, canonical_id=canonical_id, video_id=video_id, title=title, season=season, episode=episode, ids=ids, poster=poster, fanart=fanart, clearlogo=clearlogo)

def _normalise_imdb_id_value(value):
    from .playback_context import normalise_imdb_id_value
    return normalise_imdb_id_value(sys.modules[__name__], value=value)

def _seed_ids_from_values(tmdb_id='', imdb_id='', tvdb_id='', canonical_id=''):
    from .playback_context import seed_ids_from_values
    return seed_ids_from_values(sys.modules[__name__], tmdb_id=tmdb_id, imdb_id=imdb_id, tvdb_id=tvdb_id, canonical_id=canonical_id)

def _ids_from_playback_ctx(ctx):
    from .playback_context import ids_from_playback_ctx
    return ids_from_playback_ctx(sys.modules[__name__], ctx=ctx)

def _ensure_playback_ids(ctx):
    from .playback_context import ensure_playback_ids
    return ensure_playback_ids(sys.modules[__name__], ctx=ctx)

def _append_a4k_ids_to_url(url, ctx):
    """Append Syncler/Stremio-style |ids={...} metadata for a4kSubtitles.

    a4kSubtitles supports IMDb metadata passed through the playing file URL;
    adding the compact ids object lets it recover IMDb even when Kodi's
    VideoPlayer.IMDBNumber infolabel is delayed/empty for plugin handoffs.
    """
    url = str(url or '').strip()
    if not url:
        return url
    lower = url.lower()
    # Do not append |ids={...} to real media URLs. Kodi treats the pipe suffix
    # as URL/header options, and several PlexBridge/Plexio/CDN links fail to
    # open when an unknown ids option is added after the file URL. The playback
    # ListItem still carries IMDb/TMDb/TVDb via InfoTag, UniqueIDs and window
    # properties for a4k/subtitle addons.
    if lower.startswith(('http://', 'https://', 'ftp://', 'smb://', 'nfs://', 'dav://', 'davs://', 'file://')):
        return url
    if lower.startswith(('plugin://', 'magnet:', 'bluray://', 'udf://')) or '|ids=' in lower or '&ids=' in lower:
        return url
    ids = _ids_from_playback_ctx(ctx)
    payload = {}
    if ids.get('tmdb_id'):
        try:
            payload['tmdb'] = int(str(ids.get('tmdb_id')))
        except Exception:
            payload['tmdb'] = str(ids.get('tmdb_id'))
    if ids.get('imdb_id'):
        payload['imdb'] = str(ids.get('imdb_id'))
    if ids.get('tvdb_id'):
        try:
            payload['tvdb'] = int(str(ids.get('tvdb_id')))
        except Exception:
            payload['tvdb'] = str(ids.get('tvdb_id'))
    try:
        if ctx.get('season') not in (None, '', '0', 0):
            payload['season'] = int(ctx.get('season') or 0)
        if ctx.get('episode') not in (None, '', '0', 0):
            payload['episode'] = int(ctx.get('episode') or 0)
    except Exception:
        pass
    if not payload.get('imdb'):
        return url
    marker = 'ids=' + json.dumps(payload, separators=(',', ':'), ensure_ascii=False)
    if '|' in url:
        base, opts = url.split('|', 1)
        return base + '|' + (opts + '&' if opts else '') + marker
    return url + '|' + marker

def _meta_with_seed_ids(meta, ids):
    """Expose resolved ids to stream target discovery without changing UI meta."""
    out = dict(meta or {})
    ids = ids or {}
    external = dict(out.get('externalIds') or {}) if isinstance(out.get('externalIds') or {}, dict) else {}
    for src, external_key, camel_key in (
        ('imdb_id', 'imdb', 'imdbId'),
        ('tmdb_id', 'tmdb', 'tmdbId'),
        ('tvdb_id', 'tvdb', 'tvdbId'),
    ):
        val = str(ids.get(src) or '').strip()
        if not val:
            continue
        out.setdefault(src, val)
        out.setdefault(camel_key, val)
        external.setdefault(external_key, val)
    if external:
        out['externalIds'] = external
    return out

def _local_resume_lookup(media_type, canonical_id, video_id='', season=None, episode=None):
    """(seconds, percent) from Dex Hub's local progress DB, else (0.0, 0.0).

    v3.9.153: playback launched from TMDb Helper's own lists reaches
    _auto_play_first_* with resume 0 because TMDbH cannot know Dex Hub's
    saved positions. Continue-Watching data already lives in
    playback_store — look the item up so "استكمال المشاهدة" works no matter
    which side started playback. Finished items (>=95%) and tiny positions
    (<=30s) return zero so fresh plays stay fresh.
    """
    def _n(v):
        t = str(v).strip() if v is not None else ''
        return str(int(t)) if t.isdigit() else t
    want_mt = 'series' if _is_series_media(media_type) else str(media_type or 'movie')
    # Fast indexed lookup first. This avoids loading and scanning up to 500
    # continue-watching rows on every TMDb Helper handoff.
    try:
        ids = extract_ids({'id': canonical_id or ''}) or {}
        row = playback_store.find_resume_entry(
            media_type=want_mt,
            canonical_id=canonical_id or video_id or '',
            tmdb_id=ids.get('tmdb_id') or '',
            imdb_id=ids.get('imdb_id') or '',
            tvdb_id=ids.get('tvdb_id') or '',
            season=season, episode=episode,
        )
        if row:
            pos = float(row.get('position') or 0.0)
            dur = float(row.get('duration') or 0.0)
            pct = float(row.get('percent') or 0.0)
            if pct <= 0.0 and dur > 0:
                pct = pos / dur * 100.0
            if pos > 30.0 and (pct <= 0.0 or pct < 95.0):
                return pos, pct
            return 0.0, 0.0
    except Exception:
        pass

    # Compatibility fallback for old/pre-migration rows that do not yet carry
    # indexed external IDs. It only runs after the fast path misses.
    try:
        rows = playback_store.list_continue_items(limit=500) or []
    except Exception:
        return 0.0, 0.0
    cid, vid = _n(canonical_id), _n(video_id)
    sn, ep = _n(season), _n(episode)
    for r in rows:
        try:
            if str(r.get('media_type') or '') != want_mt:
                continue
            if not ((cid and _n(r.get('canonical_id')) == cid) or (vid and _n(r.get('video_id')) == vid)):
                continue
            if sn and _n(r.get('season')) != sn:
                continue
            if ep and _n(r.get('episode')) != ep:
                continue
            pos = float(r.get('position') or 0.0)
            dur = float(r.get('duration') or 0.0)
            pct = float(r.get('percent') or 0.0)
            if pct <= 0.0 and dur > 0:
                pct = pos / dur * 100.0
            if pos > 30.0 and (pct <= 0.0 or pct < 95.0):
                return pos, pct
            return 0.0, 0.0
        except Exception:
            continue
    return 0.0, 0.0

def _auto_play_first_movie(canonical_id, title='', seed_ids=None, preferred_provider_name='', resume_seconds=0.0, resume_percent=0.0, source_provider_id='', source_mode='', pick_dialog=False, ui_seed=None, source_server_id=''):
    # v5.10.172: play_item's quick-same path passes the server like the
    # episode path does; a movie took no such argument and Resume failed
    if source_server_id and not (ui_seed or {}).get('native_server_id'):
        ui_seed = dict(ui_seed or {}, native_server_id=source_server_id)
    try:
        if float(resume_seconds or 0) <= 1.0 and float(resume_percent or 0) <= 1.0:
            _rs, _rp = _local_resume_lookup('movie', canonical_id)
            if _rs > 1.0 or _rp > 1.0:
                resume_seconds, resume_percent = _rs, _rp
    except Exception:
        pass
    providers = _provider_order_for_id_with_context('movie', canonical_id, source_provider_id=source_provider_id)
    if source_mode == 'quick_same':
        best_meta, _cached = _fast_meta_for_sources('movie', canonical_id, providers,
            title=title, source_provider_id=source_provider_id, seed_ids=seed_ids)
    else:
        best_meta, _cached = None, False
        if _autopick_active(pick_dialog):
            # v5.10.295: the picker already opens from cached metadata; autoplay
            # waited for a network meta fetch before asking any add-on.
            try:
                best_meta, _cached = _fast_meta_for_sources('movie', canonical_id, providers,
                    title=title, source_provider_id=source_provider_id, seed_ids=seed_ids)
            except Exception:
                best_meta, _cached = None, False
        if not _cached:
            best_meta = _best_meta_for_item('movie', canonical_id, providers, source_provider_id=source_provider_id)
    if ui_seed:
        best_meta = _merge_ui_seed_into_meta(best_meta, ui_seed)
    provider_fb = _item_fallback_art(providers[0] if providers else {}, 'movie')
    art = _resolve_meta_art(providers[0] if providers else {}, 'movie', best_meta, fallback_art=provider_fb)
    art = _prefer_item_art(art, best_meta, 'movie', fallback_art=provider_fb)
    bg = _content_background(art, provider_fb)
    ids = _merge_seed_ids(extract_ids(best_meta), seed_ids or _get_tmdbh_seed_ids(canonical_id))
    ids = _enrich_stream_ids(ids, 'movie', meta=best_meta, canonical_id=canonical_id, title=title or best_meta.get('name') or best_meta.get('title') or '')
    stream_meta = _meta_with_seed_ids(best_meta, ids)
    entries = []
    targets_all = _prioritize_provider_targets(list(_stream_provider_targets('movie', canonical_id, meta=stream_meta)), preferred_provider_name=preferred_provider_name)

    def _quick_same_fallback(reason):
        # v5.10.103: see _auto_play_first_episode
        xbmc.log('[DexHub] quick same-source: %s for %s; opening the source picker'
                 % (reason, source_provider_id or preferred_provider_name or '?'), xbmc.LOGINFO)
        return streams('movie', canonical_id, title=title, resume_seconds=resume_seconds,
                       resume_percent=resume_percent,
                       preferred_provider_name=preferred_provider_name,
                       source_provider_id=source_provider_id, source_mode='',
                       seed_ids=seed_ids, ui_seed=ui_seed)

    if source_mode == 'quick_same':
        targets_all = _quick_same_source_targets(targets_all, source_provider_id,
            preferred_provider_name, (ui_seed or {}).get('native_server_id') or '')
        if not targets_all:
            return _quick_same_fallback('no stream targets')
    targets, fallback_targets = _split_targets_by_source_mode(targets_all, source_provider_id=source_provider_id, source_mode=source_mode)

    def _fetch(t):
        return _fetch_stream_payload(t, 'movie')

    def _append(target, data):
        p, rid = target
        _append_stream_entries_from_data(entries, data, p, rid, 'movie', canonical_id, best_meta, art, bg, ids, title=title, resume_seconds=resume_seconds, resume_percent=resume_percent)

    _fast = _autopick_active(pick_dialog)
    if _fast:
        _autopick_collect(targets, _fetch, _append, entries)
    else:
        # v5.10.314: the choice is made after the first sources settle (patient
        # scan setting: every provider, as before)
        for target, data in (run_parallel(_fetch, targets) if _full_parallel_source_scan_enabled()
                             else _run_parallel_settle(_fetch, targets)):
            if isinstance(data, Exception) or not data:
                continue
            _append(target, data)
    if not entries and fallback_targets:
        for target, data in run_parallel(_fetch, fallback_targets):
            if isinstance(data, Exception) or not data:
                continue
            p, rid = target
            _append_stream_entries_from_data(entries, data, p, rid, 'movie', canonical_id, best_meta, art, bg, ids, title=title, resume_seconds=resume_seconds, resume_percent=resume_percent)
    if not entries and source_mode == 'quick_same':
        return _quick_same_fallback('no links')
    if not entries:
        _clear_tmdbh_transient()
        _clear_source_transient_props(clear_global=True)
        error(tr('لم يتم العثور على روابط تشغيل'))
        return end_dir()
    entries = _finalize_stream_entries(entries, media_type='movie', canonical_id=canonical_id)
    if pick_dialog:
        try:
            items = []
            for e in entries:
                li = xbmcgui.ListItem(e.get('name') or e.get('stream_title') or '?')
                try:
                    li.setLabel2(_entry_second_line(e))
                    _p = art.get('poster') or ''
                    if _p:
                        li.setArt({'icon': _p, 'thumb': _p, 'poster': _p})
                except Exception:
                    pass
                items.append(li)
            choice = xbmcgui.Dialog().select(tr('اختر السورس'), items, useDetails=True)
        except Exception:
            choice = xbmcgui.Dialog().select(tr('اختر السورس'), [e.get('name') or '?' for e in entries])
        if choice < 0:
            _clear_tmdbh_transient()
            _clear_source_transient_props(clear_global=True)
            if HANDLE >= 0:
                try:
                    xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
                except Exception:
                    pass
            return
        return play(entries[choice]['stream_key'], resume_seconds=resume_seconds, resume_percent=resume_percent)
    if _fast:
        return _autopick_play(entries, resume_seconds, resume_percent)
    return play(entries[0]['stream_key'], resume_seconds=resume_seconds, resume_percent=resume_percent)

def _auto_play_first_episode(canonical_id, video_id, season, episode, title='', seed_ids=None, preferred_provider_name='', resume_seconds=0.0, resume_percent=0.0, source_provider_id='', source_mode='', pick_dialog=False, source_server_id='', source_affinity=None, ui_seed=None):
    try:
        if float(resume_seconds or 0) <= 1.0 and float(resume_percent or 0) <= 1.0:
            _rs, _rp = _local_resume_lookup('series', canonical_id, video_id, season, episode)
            if _rs > 1.0 or _rp > 1.0:
                resume_seconds, resume_percent = _rs, _rp
    except Exception:
        pass
    providers = _provider_order_for_id_with_context('series', canonical_id, source_provider_id=source_provider_id)
    if source_mode == 'quick_same':
        best_meta, _cached = _fast_meta_for_sources('series', canonical_id, providers,
            title=title, source_provider_id=source_provider_id, seed_ids=seed_ids)
    else:
        best_meta, _cached = None, False
        if _autopick_active(pick_dialog):
            # v5.10.295: the picker already opens from cached metadata; autoplay
            # waited for a network meta fetch before asking any add-on.
            try:
                best_meta, _cached = _fast_meta_for_sources('series', canonical_id, providers,
                    title=title, source_provider_id=source_provider_id, seed_ids=seed_ids)
            except Exception:
                best_meta, _cached = None, False
        if not _cached:
            best_meta = _best_meta_for_item('series', canonical_id, providers, source_provider_id=source_provider_id)
    if ui_seed:
        best_meta = _merge_ui_seed_into_meta(best_meta, ui_seed)
    provider_fb = _item_fallback_art(providers[0] if providers else {}, 'series')
    art = _resolve_meta_art(providers[0] if providers else {}, 'series', best_meta, fallback_art=provider_fb)
    art = _prefer_item_art(art, best_meta, 'series', fallback_art=provider_fb)
    bg = _content_background(art, provider_fb)
    ids = _merge_seed_ids(extract_ids(best_meta), seed_ids or _get_tmdbh_seed_ids(canonical_id))
    ids = _enrich_stream_ids(ids, 'series', meta=best_meta, canonical_id=canonical_id, title=title or best_meta.get('name') or best_meta.get('title') or '')
    stream_meta = _meta_with_seed_ids(best_meta, ids)
    entries = []
    request_id = video_id or ('%s:%s:%s' % (canonical_id, season, episode))
    targets_all = _prioritize_provider_targets(list(_stream_provider_targets('series', canonical_id, meta=stream_meta, season=season, episode=episode)), preferred_provider_name=preferred_provider_name)

    def _quick_same_fallback(reason):
        # v5.10.103: the item's own source cannot play it (a catalog or
        # metadata add-on without streams, or no link for this episode):
        # the normal source picker instead of an instant "no links".
        xbmc.log('[DexHub] quick same-source: %s for %s; opening the source picker'
                 % (reason, source_provider_id or preferred_provider_name or '?'), xbmc.LOGINFO)
        return episode_streams(canonical_id, video_id, season, episode, title=title,
                               media_type='series', resume_seconds=resume_seconds,
                               resume_percent=resume_percent,
                               preferred_provider_name=preferred_provider_name,
                               source_provider_id=source_provider_id, source_mode='',
                               seed_ids=seed_ids, ui_seed=ui_seed)

    if source_mode == 'quick_same':
        targets_all = _quick_same_source_targets(targets_all, source_provider_id,
            preferred_provider_name, (ui_seed or {}).get('native_server_id') or '')
        if not targets_all:
            return _quick_same_fallback('no stream targets')
    targets, fallback_targets = _split_targets_by_source_mode(targets_all, source_provider_id=source_provider_id, source_mode=source_mode)
    if source_server_id:
        targets = _binge_source.filter_targets(
            targets, provider_id=source_provider_id,
            server_id=source_server_id)
        fallback_targets = []

    def _fetch(t):
        return _fetch_stream_payload(t, 'series')

    def _append(target, data):
        p, rid = target
        _append_stream_entries_from_data(entries, data, p, rid, 'series', canonical_id, best_meta, art, bg, ids, title=title, video_id=video_id, season=season, episode=episode, resume_seconds=resume_seconds, resume_percent=resume_percent)

    _fast = _autopick_active(pick_dialog)
    if _fast:
        _autopick_collect(targets, _fetch, _append, entries)
    else:
        # v5.10.314: the choice is made after the first sources settle (patient
        # scan setting: every provider, as before)
        for target, data in (run_parallel(_fetch, targets) if _full_parallel_source_scan_enabled()
                             else _run_parallel_settle(_fetch, targets)):
            if isinstance(data, Exception) or not data:
                continue
            _append(target, data)
    if not entries and fallback_targets:
        for target, data in run_parallel(_fetch, fallback_targets):
            if isinstance(data, Exception) or not data:
                continue
            p, rid = target
            _append_stream_entries_from_data(entries, data, p, rid, 'series', canonical_id, best_meta, art, bg, ids, title=title, video_id=video_id, season=season, episode=episode, resume_seconds=resume_seconds, resume_percent=resume_percent)
    if not entries and source_mode == 'quick_same':
        return _quick_same_fallback('no links')
    if not entries:
        _clear_tmdbh_transient()
        _clear_source_transient_props(clear_global=True)
        error(tr('لم يتم العثور على روابط تشغيل'))
        return end_dir()
    entries = _finalize_stream_entries(entries, media_type='series', canonical_id=canonical_id, video_id=video_id)
    if not source_affinity and _fast:
        try:
            from . import autopick as _autopick
            source_affinity = _autopick.show_affinity(_profile_path(), 'series|%s' % (canonical_id or '')) or None
        except Exception:
            source_affinity = None
    if source_affinity:
        entries = _binge_source.prioritize_entries(entries, source_affinity)
    if pick_dialog:
        try:
            items = []
            for e in entries:
                li = xbmcgui.ListItem(e.get('name') or e.get('stream_title') or '?')
                try:
                    li.setLabel2(_entry_second_line(e))
                    _p = art.get('poster') or ''
                    if _p:
                        li.setArt({'icon': _p, 'thumb': _p, 'poster': _p})
                except Exception:
                    pass
                items.append(li)
            choice = xbmcgui.Dialog().select(tr('اختر السورس'), items, useDetails=True)
        except Exception:
            choice = xbmcgui.Dialog().select(tr('اختر السورس'), [e.get('name') or '?' for e in entries])
        if choice < 0:
            _clear_tmdbh_transient()
            _clear_source_transient_props(clear_global=True)
            if HANDLE >= 0:
                try:
                    xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
                except Exception:
                    pass
            return
        return play(entries[choice]['stream_key'], resume_seconds=resume_seconds, resume_percent=resume_percent)
    if _fast:
        return _autopick_play(entries, resume_seconds, resume_percent,
                              show_key='series|%s' % (canonical_id or ''))
    return play(entries[0]['stream_key'], resume_seconds=resume_seconds, resume_percent=resume_percent)

def play_next_episode_same_source(canonical_id='', video_id='', season='', episode='',
                                  title='', source_provider_id='', source_server_id='',
                                  preferred_provider_name='', preferred_binge_group='',
                                  preferred_source_addon='', preferred_source_indexer='',
                                  preferred_source_service='', preferred_source_type=''):
    """Auto-play the next episode from the selected provider/server only."""
    affinity = {
        'provider_id': source_provider_id or '',
        'provider_name': preferred_provider_name or '',
        'server_id': source_server_id or '',
        'binge_group': preferred_binge_group or '',
        'source_addon': preferred_source_addon or '',
        'source_indexer': preferred_source_indexer or '',
        'source_service': preferred_source_service or '',
        'source_type': preferred_source_type or '',
    }
    return _auto_play_first_episode(
        canonical_id, video_id or canonical_id, season, episode,
        title=title or canonical_id,
        preferred_provider_name=preferred_provider_name or '',
        source_provider_id=source_provider_id or '',
        source_mode='only',
        source_server_id=source_server_id or '',
        source_affinity=affinity,
        pick_dialog=False,
    )

def _continue_row_is_episode(row):
    try:
        return int(row.get('season') or 0) > 0 and int(row.get('episode') or 0) >= 0
    except Exception:
        return False

_CW_CODE_RE = re.compile(r'^(?:(?=[A-Z0-9]*[A-Z])[A-Z0-9]{4,}|\d{5,})$')

def _cw_looks_like_code(text):
    """True for id-like 'titles' (JSGB4701, 28739) that must never be shown."""
    t = str(text or '').strip()
    return (not t) or bool(_CW_CODE_RE.match(t))

def play(stream_key, resume_seconds='', resume_percent='', fallback_keys=None, switch_subtitle_path='', switch_subtitle_enabled='', switch_subtitle_name=''):
    from .playback_engine import play_selected
    return play_selected(sys.modules[__name__], stream_key=stream_key, resume_seconds=resume_seconds, resume_percent=resume_percent, fallback_keys=fallback_keys, switch_subtitle_path=switch_subtitle_path, switch_subtitle_enabled=switch_subtitle_enabled, switch_subtitle_name=switch_subtitle_name)

_WIDGET_PICK_KEYS = {
    'widget': 'dexhub.tmp.widget',
    'type': 'dexhub.tmp.widget.type',
    'name': 'dexhub.tmp.widget.name',
    'target': 'dexhub.tmp.widget.target',
    'path': 'dexhub.tmp.widget.path',
}

_KODI_CONTAINER_SCHEMES = (
    'plugin://', 'videodb://', 'musicdb://', 'library://', 'addons://',
    'sources://', 'special://', 'pvr://', 'upnp://', 'smb://', 'nfs://',
    'ftp://', 'ftps://', 'http://', 'https://'
)

def _reset_invocation_state():
    """Clear state that must NOT survive from a previous plugin invocation.

    v3.9.235: addon.xml sets reuselanguageinvoker=true, so the Python VM (and
    every module-level global) stays alive between invocations. `_PENDING_ITEMS`
    is the buffer that add_item() appends to and that _flush_pending_items()
    drains on end_dir(). If an action raises BETWEEN those two points — an
    upstream error, a user backing out mid-render — the buffer is never drained
    and the leftovers stay resident. The NEXT screen then flushes them together
    with its own rows: ghost entries and stale art from the previous directory.

    run() already swallows the exception so Kodi shows a dialog rather than
    dying, which means the leak is silent and reproducible. Clearing at the
    START of every dispatch is the only place guaranteed to run.
    """
    global _PENDING_ITEMS
    from .runtime_binding import bind
    bind(sys.modules[__name__])
    if _PENDING_ITEMS:
        try:
            xbmc.log('[DexHub] dropping %d stale buffered item(s) from a previous '
                     'invocation (reuselanguageinvoker warm VM)' % len(_PENDING_ITEMS),
                     xbmc.LOGWARNING)
        except Exception:
            pass
    _PENDING_ITEMS = []
    # v4.6.4: `from .context import *` COPIES HANDLE into this module's
    # namespace at import time, and the warm VM keeps that copy across
    # invocations — a RunPlugin invocation (handle -1) then poisoned every
    # later folder render in the same VM (empty ".." directory, dead
    # endOfDirectory). Refresh the source of truth AND this module's copy
    # at the start of every dispatch.
    global HANDLE
    try:
        from . import context as _ctx_mod
        HANDLE = _ctx_mod.refresh_invocation()
    except Exception:
        try:
            HANDLE = int(sys.argv[1])
        except Exception:
            HANDLE = -1
    # v4.6.9: ui_core captures its OWN module-level HANDLE at import time
    # and end_dir()/setContent() run on it — the third frozen copy of the
    # same warm-VM bug 4.6.4 fixed in context/plugin. Rebind it too.
    try:
        from . import ui_core as _ui_mod
        _ui_mod.HANDLE = HANDLE
    except Exception:
        pass

def _streams_item_key(canonical_id, season, episode):
    def _n(v):
        t = str(v).strip() if v is not None else ''
        return str(int(t)) if t.isdigit() else t
    return '%s|%s|%s' % (_n(canonical_id), _n(season), _n(episode))

def _entry_second_line(e):
    """Small provider-first line: addon site size quality."""
    parts = []
    prov = str(e.get('provider_name_raw') or e.get('addon') or '').strip()
    if prov:
        parts.append(prov)
    site = str(e.get('source_site') or '').strip()
    if site and site.lower() != prov.lower():
        parts.append(site)
    size = str(e.get('size_label') or '').strip()
    if size and size != '--':
        parts.append(size)
    q = str(e.get('quality') or '').strip()
    if q:
        parts.append(q)
    return ' \u00b7 '.join(parts)

def _named_ids(ctx):
    """v5.10.255: a server title with no IMDb or TMDb id (a Plex library
    that never matched it, such as an Arabic series named only in Arabic)
    is looked up on TMDb by its name and year, so the source search can ask
    the add-ons for it (it asked them for plex:<server>:<item> and found
    nothing). The show's name for an episode."""
    ctx = dict(ctx or {})
    canonical = str(ctx.get('canonical_id') or '')
    if not canonical.startswith(('plex:', 'emby:', 'jellyfin:', 'silo:')):
        return ctx
    is_ep = ctx.get('season') not in (None, '', 0, '0') and ctx.get('episode') not in (None, '', 0, '0')
    if is_ep and (ctx.get('show_imdb_id') or ctx.get('show_tmdb_id')):
        return ctx
    if not is_ep and (ctx.get('imdb_id') or ctx.get('tmdb_id')):
        return ctx
    name = (ctx.get('show_title') if is_ep else ctx.get('title')) or ''
    if not name:
        return ctx
    year = str(ctx.get('show_year') or ctx.get('year') or '').strip()
    kind = 'tv' if is_ep else 'movie'
    try:
        from . import tmdb_direct as _td
        tmdb_id = _td._resolve_tmdb_from_search(name, year, kind) if year.isdigit() else ''
        tmdb_id = tmdb_id or _td._resolve_tmdb_from_search(name, '', kind)
        if not tmdb_id:
            return ctx
        imdb_id = ''
        try:
            imdb_id = _td.imdb_id_for(tmdb_id, media_type='series' if is_ep else 'movie', timeout=4) or ''
        except Exception:
            imdb_id = ''
    except Exception as exc:
        xbmc.log('[DexHub] panel search: name lookup failed: %s' % exc, xbmc.LOGDEBUG)
        return ctx
    if is_ep:
        ctx['show_tmdb_id'] = tmdb_id
        ctx['show_imdb_id'] = imdb_id
    else:
        ctx['tmdb_id'] = tmdb_id
        ctx['imdb_id'] = imdb_id
    xbmc.log('[DexHub] panel search: "%s" %s found on TMDb as %s %s'
             % (name, year, tmdb_id, imdb_id), xbmc.LOGINFO)
    return ctx


def osd_rescan(ctx, on_progress=None):
    """v5.10.252: the player's Sources panel searches again in place.

    The same silent search as the next-episode pre-cache (no loader, no
    picker, no notice): every source for the playing title, by its own ids
    (a server play searches by the show's or movie's ids, safe_helpers
    _search_ctx). The rows go into the source index the panel lists, under
    the search's key and the playing session's key. Returns the entries."""
    from .safe_helpers import _search_ctx
    sctx = _search_ctx(_named_ids(ctx or {}))
    media_type = sctx.get('media_type') or 'movie'
    canonical_id = sctx.get('canonical_id') or ''
    if not canonical_id:
        return []
    season, episode = sctx.get('season'), sctx.get('episode')
    is_ep = (_is_series_media(media_type) and season not in (None, '', 0, '0')
             and episode not in (None, '', 0, '0'))
    season_i = int(season) if is_ep else None
    episode_i = int(episode) if is_ep else None
    video_id = (sctx.get('video_id') or canonical_id) if is_ep else ''
    title = sctx.get('show_title') or sctx.get('title') or canonical_id
    providers = _provider_order_for_id_with_context(media_type, canonical_id, source_provider_id='')
    best_meta, _has = _fast_meta_for_sources(media_type, canonical_id, providers,
                                             title=title, source_provider_id='')
    ids = _merge_seed_ids(extract_ids(best_meta), _get_tmdbh_seed_ids(canonical_id))
    ids = _enrich_stream_ids(ids, media_type, meta=best_meta, canonical_id=canonical_id,
                             title=title or best_meta.get('name') or best_meta.get('title') or '')
    stream_meta = _meta_with_seed_ids(best_meta, ids)
    targets_all = list(_stream_provider_targets(media_type, canonical_id, meta=stream_meta,
                                                season=season_i, episode=episode_i))
    if is_ep:
        direct_targets = []
        for provider in store.list_providers():
            if not _get_bool_setting('stremio_sources_enabled', True):
                break
            if provider.get('enabled') is False or _source_left_out(provider):
                continue
            if supports_resource(provider, 'stream', media_type=media_type, item_id=video_id):
                direct_targets.append((provider, video_id))
        from .search.episode_route import merge_targets
        targets_all = merge_targets(targets_all, direct_targets)
    targets_all = _prioritize_provider_targets(targets_all, preferred_provider_name='')
    targets, fallback_targets = _split_targets_by_source_mode(targets_all, source_provider_id='', source_mode='')
    poster = (ctx or {}).get('poster') or ''
    playing = ctx or {}
    keys = [(canonical_id, season_i, episode_i)]
    # the panel lists the playing session's own key (skinui/osd_sources.rows):
    # compared whole, a film whose session holds a season or an episode (a
    # server's item, "S0E5") was searched under another key and the panel
    # stayed at 0 sources after finding 164
    playing_key = (playing.get('canonical_id'), playing.get('season'), playing.get('episode'))
    if (playing.get('canonical_id') or playing.get('video_id')) and \
            _streams_item_key(*playing_key) != _streams_item_key(canonical_id, season_i, episode_i):
        keys.append(playing_key)

    def _publish(found):
        for cid, s_, e_ in keys:
            try:
                _publish_last_streams_index(cid, s_, e_, found, poster=poster)
            except Exception as exc:
                xbmc.log('[DexHub] panel search: index failed: %s' % exc, xbmc.LOGWARNING)

    shown = {'n': -1, 't': 0.0}

    def _progress(done, total, so_far):
        # v5.10.253: each provider's answer reaches the open panel (at most
        # every 0.8 s, and only when the list grew)
        if on_progress is None:
            return
        now = time.monotonic()
        grew = len(so_far) != shown['n']
        if grew and now - shown['t'] >= 0.8:
            try:
                _publish(_finalize_stream_entries(list(so_far), media_type=media_type,
                                                  canonical_id=canonical_id, video_id=video_id))
            except Exception:
                _publish(list(so_far))
            shown['n'], shown['t'] = len(so_far), now
        on_progress(done, total, len(so_far))

    entries = []
    for group in (targets, fallback_targets):
        if entries or not group:
            continue
        entries = _collect_stream_entries(
            group, media_type, canonical_id, best_meta, {}, '', ids,
            title=title, video_id=video_id, season=season_i, episode=episode_i,
            show_title=best_meta.get('name') or title,
            resume_seconds=0.0, resume_percent=0.0,
            show_loader=False, stop_after_first=False, processed_targets=None,
            progress=_progress,
        ) or []
    if entries:
        entries = _finalize_stream_entries(entries, media_type=media_type, canonical_id=canonical_id,
                                           video_id=video_id)
    _publish(entries)
    xbmc.log('[DexHub] panel search: %d source(s) for %s s%s e%s'
             % (len(entries), canonical_id, season_i, episode_i), xbmc.LOGINFO)
    return entries


def _publish_last_streams_index(canonical_id, season, episode, entries, poster=''):
    """Keep a one-slot index of the LAST rendered source list (v3.9.151).

    Written after every row append so live-filling providers are captured;
    last-writer-wins on a single Window(10000) property, so memory stays
    bounded to one item.  switch_source() reads this to offer an instant
    overlay of the previous search instead of re-scraping.
    """
    rows = []
    for e in entries:
        k = e.get('stream_key')
        if not k:
            continue
        rows.append({'k': k,
                     'l': e.get('name') or e.get('stream_title') or '?',
                     'l2': _entry_second_line(e),
                     # v5.10.294: what the sources window shows on the row, so
                     # the player's Sources panel reads the same
                     'id': str(e.get('source_identity_line') or e.get('origin_line')
                               or e.get('provider') or ''),
                     # v5.10.296: the add-on name the sources window shows
                     'p': str(e.get('provider') or e.get('provider_name_raw') or ''),
                     's': str(e.get('size_label') or ''),
                     # v5.10.297: Nuvio-style row and sort keys
                     'n': str(e.get('stream_name_raw') or ''),
                     'd': str(e.get('stream_desc_raw') or ''),
                     'q': str(e.get('quality') or ''),
                     'c': e.get('cached') if e.get('cached') in (True, False) else None,
                     'lib': bool(e.get('in_library'))})
    payload = {
        'item': _streams_item_key(canonical_id, season, episode),
        'poster': poster or '',
        'rows': rows,
        'ts': int(time.time()),
    }
    data = json.dumps(payload)
    xbmcgui.Window(WINDOW_ID).setProperty('dexhub.last_streams', data)
    # Window properties can disappear when Kodi replaces the player or starts a
    # fresh plugin invocation. Keep the exact same list in the lightweight
    # SQLite cache so source switching never needs to scrape providers again.
    try:
        cache_store.update('source_index', payload['item'], payload)
    except Exception:
        pass

_SOURCE_SWITCH_HANDOFF_PROP = 'dexhub.source_switch_handoff.v2'

def _dispatch():
    params = dict(parse_qsl(sys.argv[2].lstrip('?')))
    action = params.get('action')
    # v5.10.156 (issue #5): the user's refresh setting back before real playback
    try:
        from . import refresh_guard
        refresh_guard.restore()
    except Exception:
        pass
    if action == 'tmdb_player':
        # Helper no longer loads/scans the unrelated account/catalog dispatcher.
        # The supplied runtime remains explicit until source adapters are split.
        from .helper_entry import dispatch as _helper_dispatch
        return _helper_dispatch(params, sys.modules[__name__])
    if action == 'native_resume':
        from . import native_continue
        return native_continue.play(sys.modules[__name__], params.get('key', ''))
    if action == 'cw_resume':
        from . import continue_playback
        keys = ('media_type', 'canonical_id', 'video_id', 'season', 'episode',
                'title', 'position', 'resume_percent', 'provider_name', 'direct',
                'source_provider_id', 'ui_poster', 'ui_fanart', 'ui_clearlogo',
                'studio', 'ui_seed_key')
        return continue_playback.resume(sys.modules[__name__],
                                         **{k: params[k] for k in keys if k in params})
    if action == 'jellyfin_play':
        servers = jellyfin_client.servers()
        if not servers:
            return error(tr('تعذر العثور على العنصر'))
        return emby_play(params.get('key', ''), server=servers[0], backend='jellyfin',
                         ui_seed_key=params.get('ui_seed_key', ''))
    if action == 'emby_play':
        return emby_play(params.get('item_id', ''), ui_seed_key=params.get('ui_seed_key', ''))
    if action == 'silo_play':
        return silo_play(params.get('item_id', ''), ui_seed_key=params.get('ui_seed_key', ''))
    if action == 'plex_play':
        return plex_play(params.get('server_id', ''), params.get('rating_key', ''),
                         ui_seed_key=params.get('ui_seed_key', ''))
    if action == 'streams':
        from . import playback_choices
        return playback_choices.route(sys.modules[__name__], params, episodic=False)
    if action == 'play_item':
        return play_item(media_type=params.get('media_type', 'movie'), canonical_id=params.get('canonical_id', ''), title=params.get('title', ''), video_id=params.get('video_id', ''), season=params.get('season', ''), episode=params.get('episode', ''), resume_seconds=params.get('resume_seconds', '0'), resume_percent=params.get('resume_percent', ''), preferred_provider_name=params.get('preferred_provider_name', ''), tmdb_id=params.get('tmdb_id', ''), imdb_id=params.get('imdb_id', ''), tvdb_id=params.get('tvdb_id', ''), source_provider_id=params.get('source_provider_id', ''), source_mode=params.get('source_mode', ''), ui_poster=params.get('ui_poster', ''), ui_fanart=params.get('ui_fanart', ''), ui_clearlogo=params.get('ui_clearlogo', ''), ui_seed_key=params.get('ui_seed_key', ''))
    if action == 'play_next_same_source':
        return play_next_episode_same_source(
            canonical_id=params.get('canonical_id', ''),
            video_id=params.get('video_id', ''),
            season=params.get('season', ''),
            episode=params.get('episode', ''),
            title=params.get('title', ''),
            source_provider_id=params.get('source_provider_id', ''),
            source_server_id=params.get('source_server_id', ''),
            preferred_provider_name=params.get('preferred_provider_name', ''),
            preferred_binge_group=params.get('preferred_binge_group', ''),
            preferred_source_addon=params.get('preferred_source_addon', ''),
            preferred_source_indexer=params.get('preferred_source_indexer', ''),
            preferred_source_service=params.get('preferred_source_service', ''),
            preferred_source_type=params.get('preferred_source_type', ''),
        )
    if action == 'episode_streams':
        from . import playback_choices
        return playback_choices.route(sys.modules[__name__], params, episodic=True)
    if action == 'play':
        try:
            fallback_keys = json.loads(params.get('fallback_keys') or '[]')
            if not isinstance(fallback_keys, list):
                fallback_keys = []
        except Exception:
            fallback_keys = []
        return play(params.get('stream_key', ''), resume_seconds=params.get('resume_seconds', ''), resume_percent=params.get('resume_percent', ''), fallback_keys=fallback_keys, switch_subtitle_path=params.get('switch_subtitle_path', ''), switch_subtitle_enabled=params.get('switch_subtitle_enabled', ''), switch_subtitle_name=params.get('switch_subtitle_name', ''))
    if action == 'switch_source':
        from . import source_switch
        return source_switch.run(sys.modules[__name__], params)
    raise ValueError("Unsupported player action")

def run():
    # v3.9.53: defensive wrapper around the entire dispatcher. If ANY
    # action fails with an uncaught exception, the traceback is logged
    # before re-raising. Previously a silent error in a handler could
    # make a home button appear to "do nothing", with no diagnostic
    # trace in kodi.log. Now every failure leaves a full traceback that
    # identifies the failing function and line.
    #
    # v3.9.71: also surface the traceback in a textviewer dialog so the
    # user can read and screenshot it on TV/mobile without diving into
    # kodi.log. Crash before playback is the canonical case where this
    # is critical — silent failures here just look like "nothing
    # happens" to the user.
    _reset_invocation_state()
    try:
        return _dispatch()
    except Exception as _exc:
        try:
            import traceback as _tb
            _trace = _tb.format_exc()
            xbmc.log('[DexHub] DISPATCHER ERROR: %s\n%s' % (_exc, _trace),
                     xbmc.LOGERROR)
        except Exception:
            _trace = str(_exc)
        try:
            _action_for_dialog = ''
            try:
                _action_for_dialog = dict(parse_qsl(sys.argv[2].lstrip('?'))).get('action', '')
            except Exception:
                pass
            xbmcgui.Dialog().textviewer(
                tr('Dex Hub — حدث خطأ غير متوقع'),
                ('Action: %s\nArgv: %s\n\nError:\n%s\n\n%s') % (
                    _action_for_dialog or '?',
                    sys.argv[2] if len(sys.argv) > 2 else '?',
                    str(_exc),
                    _trace,
                ),
            )
        except Exception:
            pass
        # Don't re-raise — the user has seen the diagnostic dialog
        # already, and re-raising adds Kodi's own less-useful crash
        # notification on top. Returning None keeps the addon alive so
        # the next click works.
        return
