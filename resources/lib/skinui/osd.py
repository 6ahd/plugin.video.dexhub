# -*- coding: utf-8 -*-
"""The player's panels in skin.dexhub 3.1 (Arctic Fuse 3's OSD, v5.10.114).

AF3 asked script.skinvariables and TMDb Helper for these; skin.dexhub asks
Dex Hub, so the player works without either add-on:

  skin_osd_streams   the playing video's audio or subtitle streams (a list)
  skin_osd_stream    switch to one of them
  skin_osd_next      the next episode, for the "up next" panel (a list)
  skin_osd_playnext  play it
  skin_osd_episodes  the playing season's episodes (the panel under the OSD)
  skin_osd_info      the playing title's page

Lists end the call with SystemExit like the skin's widgets (serve.widget):
two panels can ask at the same instant.
"""
import json
import time
from urllib.parse import parse_qsl

import xbmc
import xbmcgui
import xbmcplugin

from . import common as C

STREAMS = {'audio': ('audiostreams', 'currentaudiostream'),
           'subtitle': ('subtitles', 'currentsubtitle')}
# the OSD and its panels (AF3's closeosd list)
OSD_WINDOWS = ('videoosd', 'musicosd', '1140', '1141', '1142', '1143', '1144', '1145', '1146',
               '1147', '1148', '1149', '1155')
NEXT_PROPERTY = 'dexhub.tidb.next_episode.v1'


def _rpc(method, params=None):
    payload = {'jsonrpc': '2.0', 'id': 1, 'method': method}
    if params is not None:
        payload['params'] = params
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps(payload))).get('result')
    except Exception:
        return None


def _video_player():
    for player in _rpc('Player.GetActivePlayers') or []:
        if player.get('type') == 'video':
            return player.get('playerid', 1)
    return 1


def _end(handle, entries, content=''):
    if handle < 0:
        return
    if content:
        try:
            xbmcplugin.setContent(handle, content)
        except Exception:
            pass
    if entries:
        xbmcplugin.addDirectoryItems(handle, entries, len(entries))
    xbmcplugin.endOfDirectory(handle, succeeded=True, updateListing=False, cacheToDisc=False)


# --------------------------------------------------------------- streams
def streams(params, handle):
    kind = params.get('stream_type') or 'audio'
    keys = STREAMS.get(kind)
    entries = []
    if keys and xbmc.Player().isPlayingVideo():
        result = _rpc('Player.GetProperties', {'playerid': _video_player(), 'properties': list(keys)}) or {}
        current = result.get(keys[1]) or {}
        current_index = current.get('index') if isinstance(current, dict) else None
        rows = [s for s in (result.get(keys[0]) or []) if isinstance(s, dict)]
        if kind == 'subtitle':
            rows, toggle = _filter_subtitles(rows, current_index)
            # v5.10.320: the Classic player design keeps its 3.28.56 list
            if xbmc.getInfoLabel('Skin.String(DexHub.OsdDesign)') != 'classic':
                entries.append(_style_row())
            if toggle:
                entries.append(toggle)
        elif xbmc.getInfoLabel('Skin.String(DexHub.OsdDesign)') != 'classic':
            entries.append(_sound_row())        # v5.10.692: as the app's list, first
        for stream in rows:
            index = stream.get('index', 0)
            li = xbmcgui.ListItem(label=stream.get('language') or 'UND', label2=stream.get('name') or '',
                                  offscreen=True)
            props = dict(('%s' % k, '%s' % v) for k, v in stream.items() if v not in (None, '', False, 0))
            props['index'] = str(index)
            if current_index == index:
                props['iscurrent'] = 'true'
            props['isfolder'] = 'false'
            # v5.10.317: flag, language, full name, badges (skinui/streamrows.py)
            from . import streamrows
            props.update(streamrows.props(kind, stream))
            li.setProperties(props)
            path = C.url('skin_osd_stream', method='set_player_%s' % ('audiostream' if kind == 'audio' else 'subtitle'),
                         index=str(index))
            entries.append((path, li, False))
        # v5.10.692: the list opens on the track in use (skin: DhQuickAt_audio, DhQuickAt_subtitles)
        at = next((n for n, (_p, row, _f) in enumerate(entries) if row.getProperty('iscurrent')), 0)
        xbmcgui.Window(10000).setProperty('dhs.quick.at.%s' % ('audio' if kind == 'audio' else 'subtitles'), str(at))
    _end(handle, entries)


# ------------------------------------------------------------ translation services
def trans_services(params, handle):
    """v5.10.590: the Translate subtitle button's list (skin.dexhub Custom_1155): the services
    ready to use, the one in use checked; a click translates with it and keeps it."""
    from .. import ai_search
    from ..i18n import tr
    now = ai_search.feature('subtitles').get('service') or 'google'
    entries = []
    # v5.10.609: a translation started on this video and liked: DexWorld translates all of it
    upload = _trans_upload_row()
    if upload:
        entries.append(upload)
    for sid, name, model, note in ai_search.subtitle_choices():
        li = xbmcgui.ListItem(label=name, label2=' · '.join(x for x in (model, note) if x), offscreen=True)
        props = {'index': sid, 'dh_service': sid, 'isfolder': 'false', 'language': '', 'name': '',
                 'dh_icon': 'dexhub/osd/legacy/subtrans.png', 'dh_note': note}
        if sid == now:
            props['iscurrent'] = 'true'
        li.setProperties(props)
        entries.append((C.url('subtitle_translate', service=sid), li, False))
    li = xbmcgui.ListItem(label=tr('خدمة أو نموذج ثاني…'), label2=tr('من خدمات الذكاء الاصطناعي ونماذجها'),
                          offscreen=True)
    li.setProperties({'index': 'more', 'dh_service': 'more', 'isfolder': 'false', 'language': '', 'name': '',
                      'dh_icon': 'dexhub/osd/legacy/style.png'})
    entries.append((C.url('subtitle_translate', service='more'), li, False))
    _end(handle, entries)


# ------------------------------------------------------------ v5.10.609: sync and upload
def _t(ar, en):
    try:
        from ..i18n import is_english
        return en if is_english() else ar
    except Exception:
        return ar


def _upload_note(why):
    """The upload rows' second line when the upload cannot go (share_synced.ready())."""
    return {'code': _t('يحتاج كود DexWorld (مركز التحكم ← الذكاء الاصطناعي)', 'Needs a DexWorld code (Control Centre › AI)'),
            'imdb': _t('ما عرفت رقم IMDb لهذا العمل', "This title's IMDb id is not known")}.get(why, '')


def _row(option_url, label, label2, icon, service):
    li = xbmcgui.ListItem(label=label, label2=label2, offscreen=True)
    li.setProperties({'index': service, 'dh_service': service, 'isfolder': 'false', 'language': '', 'name': '',
                      'dh_icon': icon})
    return option_url, li, False


def _trans_upload_row():
    """The Translate subtitle list's «رفع للسيرفر», while a translation started on this video
    (transflow._LAST_PROP) is into Arabic."""
    try:
        last = json.loads(xbmcgui.Window(10000).getProperty('dexhub.subtrans.last') or '{}')
        player = xbmc.Player()
        if not (last and player.isPlayingVideo() and last.get('media') == player.getPlayingFile()):
            return None
    except Exception:
        return None
    if last.get('target') != 'ar':
        note = _t('DexWorld يترجم للعربي بس', 'DexWorld translates into Arabic only')
    else:
        from ..subsync import share_synced
        note = _upload_note(share_synced.ready()) or _t('DexWorld يترجمها كاملة للعربي ويحفظها لنسختك',
                                                         'DexWorld translates all of it into Arabic and keeps it for your release')
    return _row(C.url('subtitle_translate', service='upload'),
                _t('رفع للسيرفر يترجمها كاملة', 'Upload: the server translates all of it'), note,
                'dexhub/osd/legacy/subtrans.png', 'upload')


def sync_options(params, handle):
    """The Sync subtitle button's list (skin.dexhub 3.28.238, Custom_1156): the button's own Best synced
    subtitle, the subtitle on screen synced, and that subtitle uploaded to DexWorld. A click runs
    ?action=subtitle_sync_option&option=<dh_service>."""
    from ..subsync import share_synced
    icon = 'dexhub/osd/legacy/subsync.png'      # v5.10.612: the icon packs moved it
    # v5.10.669: what happened to the subtitle on screen, and the rows that fit it (subsync/syncpanel.py)
    first, fitting = [], []
    try:
        from ..subsync import syncpanel
        state = syncpanel.state()
        head, line = syncpanel.headline(state)
        first = [_row(C.url('subtitle_sync_option', option='info'), head, line, icon, 'info')]
        fitting = [_row(C.url('subtitle_sync_option', option=opt), label, note, icon, opt)
                   for opt, label, note in syncpanel.options(state)]
    except Exception as exc:
        xbmc.log('[DexHub] sync list: %s' % exc, xbmc.LOGWARNING)
    # v5.10.692: the delay on its own row: Left and Right change it (skin window 1156), OK takes it back to 0
    delay = [_row(C.url('subtitle_sync_option', option='delay'), _t('تأخير الترجمة', 'Subtitle delay'),
                  '' if xbmc.getInfoLabel('Skin.String(DexHub.OsdDesign)') == 'classic' else
                  _t('يمين ويسار يغيّره، وموافق يرجعه للصفر', 'Left and Right change it, OK takes it back to 0'),
                  'dexhub/osd/legacy/clock.png', 'delay')]
    entries = delay + first + [
        _row(C.url('subtitle_sync_option', option='best'), _t('أفضل ترجمة متزامنة', 'Best synced subtitle'),
             _t('تزامن الشغالة، ولو ما انضبطت تجرب غيرها وتحط الأحسن',
                'Syncs the one on screen; if it will not match, tries others and puts on the best'), icon, 'best'),
        _row(C.url('subtitle_sync_option', option='current'), _t('مزامنة الترجمة الحالية', 'Sync the current subtitle'),
             _t('تضبط توقيت الترجمة اللي على الشاشة بس', 'Times the subtitle on screen, nothing else'), icon, 'current'),
        _row(C.url('subtitle_sync_option', option='upload'), _t('رفع الترجمة المتزامنة للسيرفر', 'Upload the synced subtitle'),
             _upload_note(share_synced.ready()) or _t('تتأكد من توقيتها وترفعها لـ DexWorld لنسختك',
                                                      'Checks its timing and sends it to DexWorld for your release'),
             icon, 'upload'),
    ]
    entries[-1:-1] = fitting                    # before the upload row
    _end(handle, entries)


def delay_to_zero():
    """v5.10.692: OK on the delay's row. Kodi has no call that sets it, so its own steps go back to 0."""
    import re
    home = xbmcgui.Window(10000)
    home.setProperty('dh.sub.quiet', '1')       # DialogSlider draws nothing
    for _ in range(4):
        found = re.search(r'-?\d+(?:[.,]\d+)?', xbmc.getInfoLabel('Player.SubtitleDelay') or '')
        steps = int(round(float(found.group(0).replace(',', '.')) * 10)) if found else 0
        if not steps:
            return
        for _n in range(min(abs(steps), 600)):
            xbmc.executebuiltin('Action(SubtitleDelay%s)' % ('Minus' if steps > 0 else 'Plus'))
        xbmc.sleep(250)


# ------------------------------------------------------------ subtitle filter
FILTER_INDEX = -7   # v5.10.311: the list's first row toggles the filter


def _filter_mode():
    try:
        from .. import ui_preferences
        return ui_preferences.value('player_subtitle_filter')
    except Exception:
        return 'off'


def _my_languages(mode):
    try:
        from ..playback.subtitle_files import _preferred_subtitle_lang_keys
        keys = _preferred_subtitle_lang_keys()
    except Exception:
        keys = ['ar', 'en']
    return keys[:1] if mode == 'first' else keys


def _stream_lang(stream):
    try:
        from ..playback.subtitle_files import _normalize_lang
        for value in (stream.get('language'), stream.get('name')):
            key = _normalize_lang(value) if value else 'und'
            if key and key != 'und':
                return key
    except Exception:
        pass
    return 'und'


def _filter_subtitles(rows, current_index):
    """v5.10.311: only the tracks in your languages (the one playing always
    stays), and a first row that says how many are hidden and switches the
    filter. Only the list changes: sync, next subtitle and the automatic pick
    read Kodi's full list."""
    from ..i18n import tr
    mode = _filter_mode()
    langs = _my_languages('first' if mode == 'first' else 'mine')
    mine = [s for s in rows if _stream_lang(s) in langs or s.get('index') == current_index]
    others = len(rows) - len(mine)
    if not rows or (others == 0 and mode == 'off'):
        return rows, None
    names = ' · '.join(l.upper() for l in langs)
    if mode == 'off':
        label = tr('إظهار لغاتي فقط')
        label2 = '%s  ·  %d' % (names, len(mine))
        shown = rows
    elif mine:
        label = tr('إظهار كل الترجمات')
        label2 = tr('%d مخفية') % others
        shown = mine
    else:
        # nothing in your languages: everything stays visible
        label = tr('لا توجد ترجمة بلغتك')
        label2 = names
        shown = rows
    li = xbmcgui.ListItem(label=label, label2=label2, offscreen=True)
    li.setProperties({'index': str(FILTER_INDEX), 'isfolder': 'false', 'dh_filter': mode,
                      'language': '', 'name': label2, 'dh_icon': 'dexhub/osd/legacy/languages.png'})
    path = C.url('skin_osd_stream', method='set_player_subtitle', index=str(FILTER_INDEX))
    return shown, (path, li, False)


STYLE_INDEX = -8   # v5.10.314: the row that opens the subtitle look


def _style_row():
    from ..i18n import tr
    li = xbmcgui.ListItem(label=tr('شكل الترجمة وإعداداتها'), label2=tr('الخط والحجم واللون والتأخير'), offscreen=True)
    li.setProperties({'index': str(STYLE_INDEX), 'isfolder': 'false', 'dh_style': '1', 'language': '', 'name': '',
                      'dh_icon': 'dexhub/osd/legacy/style.png'})
    return ('substyle://open', li, False)


SOUND_INDEX = -9   # v5.10.692: the audio list's row that opens the sound page


def _sound_row():
    li = xbmcgui.ListItem(label=_t('إعدادات الصوت', 'Audio settings'),
                          label2=_t('التأخير والتضخيم والتمرير', 'Delay, boost and passthrough'), offscreen=True)
    li.setProperties({'index': str(SOUND_INDEX), 'isfolder': 'false', 'language': '', 'name': '',
                      'dh_icon': 'dexhub/osd/legacy/sliders-horizontal.png'})
    return ('sound://open', li, False)


def _toggle_filter():
    from .. import ui_preferences
    mode = _filter_mode()
    ui_preferences.set_value('player_subtitle_filter', 'off' if mode != 'off' else 'mine')


def set_stream(params):
    method = params.get('method') or ''
    try:
        index = int(params.get('index') or 0)
    except ValueError:
        index = 0
    if index == STYLE_INDEX:
        from . import subwindow
        return subwindow.open_window({'section': 'look'})
    if index == SOUND_INDEX:
        from . import subwindow
        return subwindow.open_window({'kind': 'audio', 'section': 'look'})
    if index == FILTER_INDEX:
        _toggle_filter()
        xbmc.executebuiltin('SetProperty(UID,%s)' % time.time())
        return
    player = _video_player()
    if method == 'set_player_audiostream':
        _rpc('Player.SetAudioStream', {'playerid': player, 'stream': index})
    elif method == 'set_player_subtitle':
        _rpc('Player.SetSubtitle', {'playerid': player, 'subtitle': index, 'enable': True})
    # the panel's list reads its content again (its path names this property)
    xbmc.executebuiltin('SetProperty(UID,%s)' % time.time())
    # v5.10.140: custom badges follow the new track from the service
    # (CompanionPlayer.onAVChange, once Kodi has switched); starting one more
    # add-on process here read the labels before the switch anyway


# ------------------------------------------------------------ next episode
def _next_episode():
    try:
        data = json.loads(C.home().getProperty(NEXT_PROPERTY) or '{}')
    except Exception:
        data = {}
    return data if isinstance(data, dict) and data.get('url') else {}


def _info(label):
    try:
        return xbmc.getInfoLabel(label) or ''
    except Exception:
        return ''


def _remaining():
    try:
        player = xbmc.Player()
        return max(0.0, float(player.getTotalTime()) - float(player.getTime()))
    except Exception:
        return 0.0


def _next_item():
    """(label, season, episode, path, art) of the episode after the one
    playing: Dex Hub's published next episode (its player's choice, same
    source), else the next card of the season's page (or the next season's
    first)."""
    data = _next_episode()
    if data:
        return {'title': data.get('title') or '', 'season': int(data.get('season') or 0),
                'episode': int(data.get('episode') or 0), 'path': data['url'], 'art': {}}
    playing = _playing()
    q = playing.get('q') or {}
    if not playing.get('series') or playing.get('season', -1) < 0 or playing.get('episode', -1) <= 0:
        return {}
    from . import title as T
    page = T.HeadlessTitle(q)
    page.load()
    season, episode = playing['season'], playing['episode']
    rows = page.episode_items(season) or []
    found = None
    for index, row in enumerate(rows):
        if _int((row.get('props') or {}).get('episode')) == episode:
            found = rows[index + 1] if index + 1 < len(rows) else None
            break
    if found is None:
        later = [_int(entry[0]) for entry in (page.seasons or []) if _int(entry[0]) > season]
        if later:
            rows = page.episode_items(min(later)) or []
            found = rows[0] if rows else None
    if not found:
        return {}
    props = found.get('props') or {}
    info = found.get('info') or {}
    return {'title': info.get('title') or found.get('label') or '', 'season': _int(props.get('season')),
            'episode': _int(props.get('episode')), 'path': props.get('dhs.target') or found.get('path') or '',
            'art': found.get('art') or {}}


def _int(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


def next_listing(params, handle):
    """The "up next" panel's list (AF3 window 1143): shown by the skin in the
    last ten minutes (or with a playlist after this video)."""
    entries = []
    try:
        if xbmc.Player().isPlayingVideo() and (_remaining() < 15 * 60 or _next_episode()):
            nxt = _next_item()
        else:
            nxt = {}
    except Exception as exc:
        C.log('osd next: %s' % exc, xbmc.LOGWARNING)
        nxt = {}
    if nxt and nxt.get('path'):
        season, episode = nxt.get('season') or 0, nxt.get('episode') or 0
        code = 'S%02dE%02d' % (season, episode) if season or episode else ''
        title = nxt.get('title') or code
        li = xbmcgui.ListItem(label=title, offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setMediaType('episode')
        tag.setTitle(title)
        show = (_playing().get('q') or {}).get('title') or ''
        if show:
            tag.setTvShowTitle(show)
        if season:
            tag.setSeason(season)
        if episode:
            tag.setEpisode(episode)
        art = dict(nxt.get('art') or {})
        for key, label in (('landscape', 'Player.Art(landscape)'), ('fanart', 'Player.Art(fanart)'),
                           ('clearlogo', 'Player.Art(clearlogo)'), ('poster', 'Player.Art(poster)')):
            if not art.get(key):
                art[key] = _info(label)
        art['thumb'] = art.get('thumb') or art.get('landscape') or art.get('fanart') or ''
        li.setArt(dict((k, v) for k, v in art.items() if v))
        C.set_prop('dhs.osd.next', nxt['path'])
        # v5.10.655: what the waiting page shows when Next is pressed
        C.set_prop('dhs.osd.next.fanart', art.get('fanart') or art.get('landscape') or art['thumb'] or '')
        C.set_prop('dhs.osd.next.logo', art.get('clearlogo') or '')
        C.set_prop('dhs.osd.next.title', ('%s  ·  %s' % (show, code)) if show and code else (show or title))
        entries.append((C.url('skin_osd_playnext'), li, False))
    _end(handle, entries, 'episodes')


def close_osd():
    for window in OSD_WINDOWS:
        xbmc.executebuiltin('Dialog.Close(%s)' % window)


def play_next(params):
    path = C.prop('dhs.osd.next')
    if not path:
        try:
            path = (_next_item() or {}).get('path') or ''
        except Exception:
            path = ''
    if not path:
        return
    close_osd()
    waiting_page(C.prop('dhs.osd.next.fanart'), C.prop('dhs.osd.next.logo'), C.prop('dhs.osd.next.title'))
    xbmc.executebuiltin('RunPlugin("%s")' % path.replace('"', '%22'))


def waiting_page(fanart='', logo='', title=''):
    """v5.10.655: the waiting page over the video while the next episode's
    source is found (the playing show's art when the next one has none)."""
    try:
        from .. import loading_art
        fanart = fanart or _info('Player.Art(fanart)') or _info('Player.Art(landscape)')
        logo = logo or _info('Player.Art(clearlogo)') or _info('Player.Art(tvshow.clearlogo)')
        loading_art.next_episode(fanart, logo, title)
    except Exception as exc:
        C.log('osd next: waiting page: %s' % exc, xbmc.LOGWARNING)


# ------------------------------------------------------- playing title
def _playing():
    """What plays, as Dex Hub's title page names it: {'q': skin_open's query,
    'series', 'season', 'episode'}. Kodi 22's minimal playback item has
    neither the show nor the season in its info tag: Dex Hub's properties
    on the playing item and its source key say them."""
    player = xbmc.Player()
    try:
        tag = player.getVideoInfoTag()
    except Exception:
        return {}
    try:
        item = player.getPlayingItem()
    except Exception:
        item = None

    def prop(key):
        try:
            return (item.getProperty(key) if item is not None else '') or ''
        except Exception:
            return ''
    media = (tag.getMediaType() or '').lower()
    # Dex Hub's source key names what it plays: trusted while the playing
    # item is Dex Hub's (its properties are on it)
    dexhub_item = bool(prop('tmdb_type') or prop('imdb_id') or prop('tmdb_id'))
    key = (C.prop('dexhub.source.key') or '').split('|') if dexhub_item else []
    key_media = key[0] if key else ''
    series = (prop('tmdb_type') == 'tv' or media in ('episode', 'tvshow', 'season') or bool(tag.getTVShowTitle())
              or key_media in ('series', 'anime', 'tv'))

    def uid(name):
        try:
            return tag.getUniqueID(name) or ''
        except Exception:
            return ''
    # v5.10.209: an episode's own unique ids are the EPISODE's (Game of
    # Thrones S6E10 is TMDb 1187405, the show 1399): the title page asked TMDb
    # for /tv/1187405, got a 404 and showed no seasons. The show's ids come
    # from the item's show properties, else its Dex Hub ids, else the key.
    episode_tag = media == 'episode'
    imdb = (prop('tvshow.imdb_id') or prop('show_imdb_id') or prop('imdb_id')
            or ('' if episode_tag else uid('imdb')) or uid('tvshow.imdb'))
    if imdb and ':' in imdb:
        imdb = imdb.split(':')[0]
    tmdb = (prop('tvshow.tmdb_id') or prop('show_tmdb_id') or prop('tmdb_id')
            or ('' if episode_tag else uid('tmdb')) or uid('tvshow.tmdb'))
    if episode_tag and not tmdb and not imdb:
        tmdb = _show_of_episode(uid('imdb'))
    title = (tag.getTVShowTitle() if series else tag.getTitle()) or prop('tvshowtitle' if series else 'title') or ''
    q = {'m': 'series' if series else 'movie', 'title': title}
    if imdb.startswith('tt'):
        q['imdb'] = imdb
        q['id'] = imdb
    if tmdb:
        q['tmdb'] = tmdb
    canonical = key[1] if len(key) > 1 else ''
    if canonical and key_media in ('series', 'anime', 'movie', 'tv'):
        q['id'] = canonical
    try:
        year = tag.getYear()
    except Exception:
        year = 0
    if year and not series:
        q['year'] = str(year)
    data = _next_episode()
    if series and data and not canonical:
        nxt = dict(parse_qsl(data['url'].split('?', 1)[-1])).get('canonical_id') or ''
        if nxt:
            q['id'] = nxt
    season = _int(prop('season'), -1)
    if season < 0:
        season = _int(tag.getSeason(), -1)
    episode = _int(prop('episode'), -1)
    if episode < 0:
        episode = _int(tag.getEpisode(), -1)
    # a title Dex Hub can name (a file of the user's has no page here)
    if not (q.get('id') or q.get('tmdb')):
        return {}
    return {'q': q, 'series': series, 'season': season, 'episode': episode}


def _show_of_episode(episode_imdb):
    """The show's TMDb id from an episode's IMDb id (TMDb's /find), or ''."""
    episode_imdb = str(episode_imdb or '').split(':')[0]
    if not episode_imdb.startswith('tt'):
        return ''
    try:
        from .. import tmdb_direct as T
        found = T._request('/find/%s' % episode_imdb, {'external_source': 'imdb_id'}, timeout=6,
                           max_attempts=1) or {}
        rows = found.get('tv_episode_results') or []
        return str(rows[0].get('show_id') or '') if rows else ''
    except Exception:
        return ''


def info(params):
    playing = _playing()
    q = playing.get('q') or {}
    close_osd()
    if not q:
        xbmc.executebuiltin('ActivateWindow(fullscreeninfo)')
        return
    from .serve import _title_page
    if C.served() == 'dexhub' or _title_page():
        from . import actions
        return actions.open_title(q, -1)
    # elsewhere the add-on's own title page
    xbmc.executebuiltin('RunPlugin("%s")' % C.url('home_details', **q))


def episodes(params, handle):
    """The playing season's episodes, for the panel under the OSD (1140)."""
    entries = []
    playing = _playing() if xbmc.Player().isPlayingVideo() else {}
    home = xbmcgui.Window(10000)
    if not str(params.get('pick') or '').strip():
        # v5.10.288: no chips of the last show while this one's are read
        # (they were cleared only after a successful read)
        _publish_seasons(home, [], -1)
    if playing.get('series'):
        season = playing.get('season', -1)
        # v5.10.221: a season chosen over the panel (dhs.osd.season)
        try:
            if str(params.get('pick') or '').strip():
                season = int(params['pick'])
        except (TypeError, ValueError):
            pass
        try:
            from . import title as T
            from . import items as I
            page = T.HeadlessTitle(playing['q'])
            page.load()
            if len(page.seasons or []) < 2:
                # v5.10.288: a page kept from TMDb alone (or none) named one
                # season or none: the provider's episode list names them all
                try:
                    page.ensure_episodes()
                except Exception as exc:
                    C.log('osd episodes: seasons: %s' % exc, xbmc.LOGDEBUG)
            if season < 0 and page.seasons:
                season = page.seasons[0][0]
            rows = page.episode_items(season) if season >= 0 else []
            for row in rows:
                item = I.kodi_click(row)
                li = I.listitem(item)
                props = row.get('props') or {}
                # v5.10.451: the episode playing says so on its card (skin 3.28.170)
                if (season == playing.get('season') and _int(props.get('season'), -1) == season
                        and _int(props.get('episode'), -1) == playing.get('episode')):
                    li.setProperty('dhs.now', '1')
                entries.append((item.get('path') or '', li, bool(item.get('folder'))))
            # v5.10.221: the seasons for the chips over the panel, with no call
            # of their own; v5.10.288: published after the episodes, which may
            # have read the seasons the page did not know yet
            seasons = list(page.seasons or [])
            if not seasons and rows and season >= 0:
                from ..homeui.details import season_label
                seasons = [(season, season_label(page.tr, season, '', page.hero.get('title')))]
            _publish_seasons(home, seasons, playing.get('season', -1))
        except Exception as exc:
            C.log('osd episodes: %s' % exc, xbmc.LOGWARNING)
    _end(handle, entries, 'episodes')


def _episode_guests(tmdb_id, season, episode):
    """TMDb's guest stars of one episode, cached a week; [] when unknown."""
    if not (tmdb_id and season >= 0 and episode > 0):
        return []
    from .. import tmdb_direct as T
    try:
        from ..meta_source import meta_language
        lang = 'ar-SA' if meta_language() == 'ar' else 'en-US'
    except Exception:
        lang = 'en-US'
    key = 'dh-epguests-v1:%s:%d:%d:%s' % (tmdb_id, season, episode, lang)
    data = T._cache_get(key)
    if not isinstance(data, dict):
        data = T._request('/tv/%s/season/%d/episode/%d/credits' % (tmdb_id, season, episode),
                          {'language': lang}, timeout=6, max_attempts=1) or {}
        T._cache_set(key, data or {'guest_stars': []}, 7 * 24 * 3600)
    out = []
    for row in data.get('guest_stars') or []:
        if isinstance(row, dict) and row.get('id') and row.get('name'):
            path = row.get('profile_path') or ''
            out.append({'id': str(row['id']), 'name': row['name'], 'role': row.get('character') or '',
                        'thumb': ('https://image.tmdb.org/t/p/h632' + path) if path else ''})
    return out


def cast(params, handle):
    """v5.10.660: the player's Cast panel (Custom_1163, under the episodes): the title's cast,
    then this episode's guests; OK on a person opens their page over the playing video."""
    entries = []
    home = xbmcgui.Window(10000)
    playing = _playing() if xbmc.Player().isPlayingVideo() else {}
    people = []
    if playing:
        try:
            from . import title as T
            page = T.HeadlessTitle(playing['q'])
            page.load()
            people = [dict(p, guest='') for p in (page.cast or []) if isinstance(p, dict)]
            if playing.get('series'):
                known = set(str(p.get('id') or '') for p in people)
                for guest in _episode_guests(page.tmdb_id, playing.get('season', -1), playing.get('episode', -1)):
                    if guest['id'] not in known:
                        known.add(guest['id'])
                        people.append(dict(guest, guest='1'))
            home.setProperty('dhs.osd.cast.sub', page.hero.get('title') or playing['q'].get('title') or '')
        except Exception as exc:
            C.log('osd cast: %s' % exc, xbmc.LOGWARNING)
    home.setProperty('dhs.osd.cast.head', _t('الممثلين', 'Cast'))
    home.setProperty('dhs.osd.cast.guest', _t('ضيف الحلقة', 'Guest star'))
    for person in people[:40]:
        name = person.get('name') or ''
        if not name:
            continue
        li = xbmcgui.ListItem(name, offscreen=True)
        li.setLabel2(person.get('role') or '')
        thumb = person.get('thumb') or ''
        li.setArt({'thumb': thumb, 'icon': thumb or 'DefaultActor.png'})
        person_id = str(person.get('id') or '')
        if person_id:
            li.setProperty('dhs.person', C.url('home_person', person_id=person_id, name=name))
        li.setProperty('dhs.guest', person.get('guest') or '')
        words = [w for w in name.split() if w]
        li.setProperty('initials', ''.join(w[0] for w in words[:2]).upper())
        entries.append(('', li, False))
    home.setProperty('dhs.osd.cast.n', str(len(entries)))
    C.log('osd cast: %d people for %s' % (len(entries), (playing.get('q') or {}).get('title') or '-'), xbmc.LOGINFO)
    _end(handle, entries, 'actors')


def _publish_seasons(home, seasons, now):
    """The season chips over the episodes panel (Custom_1140 list 7100)."""
    seasons = list(seasons or [])[:20]
    for i in range(len(seasons) + 1, 21):
        home.clearProperty('dhs.osd.s.%d' % i)
        home.clearProperty('dhs.osd.s.%d.label' % i)
    for i, (number, label) in enumerate(seasons, 1):
        home.setProperty('dhs.osd.s.%d' % i, str(number))
        home.setProperty('dhs.osd.s.%d.label' % i, label)
    home.setProperty('dhs.osd.s.count', str(len(seasons)))
    home.setProperty('dhs.osd.s.now', str(now))


def seasons(params, handle):
    """v5.10.221: the playing show's seasons, as chips over the episodes
    panel (1140); OK on one shows its episodes."""
    entries = []
    playing = _playing() if xbmc.Player().isPlayingVideo() else {}
    if playing.get('series'):
        try:
            from . import title as T
            page = T.HeadlessTitle(playing['q'])
            page.load()
            now = playing.get('season', -1)
            for number, label in page.seasons or []:
                li = xbmcgui.ListItem(label)
                li.setProperty('season', str(number))
                if number == now:
                    li.setProperty('on', '1')
                entries.append(('', li, False))
        except Exception as exc:
            C.log('osd seasons: %s' % exc, xbmc.LOGWARNING)
    _end(handle, entries, '')
