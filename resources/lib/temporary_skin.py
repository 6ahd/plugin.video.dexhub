# -*- coding: utf-8 -*-
"""Recoverable temporary Dex Hub skin session; the user's skin is kept intact."""
import os
import time
import uuid

PROP='dexhub.temporary_skin.active'
BUSY='dexhub.temporary_skin.busy'
NO_INSTALL='dexhub.temporary_skin.noinstall'

def _parts():
    import xbmc,xbmcgui
    from .skinui import common as C, switch
    return xbmc,xbmcgui,C,switch

def _path(C):
    from .profile_scope import root
    folder=root();os.makedirs(folder,exist_ok=True)
    return os.path.join(folder,'temporary-skin.json')

def _state(C):return C.read_json(_path(C),{}) or {}

def active():
    xbmc,gui,C,switch=_parts()
    state=_state(C)
    return bool(state.get('original') and switch.current()==switch.SKIN)

def _clear(C,gui):
    try:os.remove(_path(C))
    except FileNotFoundError:pass
    gui.Window(10000).clearProperty(PROP)

def _apply(target,C,switch,xbmc):
    monitor=xbmc.Monitor()
    if not switch.enable(target,monitor):return False
    if not switch._clear_screen(monitor):return False
    return switch.apply(target,monitor)

_LOOK=('lookandfeel.skincolors','lookandfeel.skintheme')

def _kodi_setting(name,value=None):
    """Kodi's own setting ``name``: read, or written when ``value`` is given."""
    import json,xbmc
    try:
        if value is None:
            reply=json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc':'2.0','id':1,'method':'Settings.GetSettingValue','params':{'setting':name}})) or '{}')
            return str((reply.get('result') or {}).get('value') or '')
        reply=json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc':'2.0','id':1,'method':'Settings.SetSettingValue','params':{'setting':name,'value':value}})) or '{}')
        return bool(reply.get('result'))
    except Exception:
        return '' if value is None else False

def _dress(monitor,xbmc):
    """v5.10.671: Dex Hub's skin comes up in the user's font and colour theme at once.

    Kodi puts both back to the skin's defaults whenever the skin changes, and each one set
    again reloads the skin. They were set by the skin's worker when it found the Home idle:
    about 20 and 30 seconds after Dex Hub opened, the Home went away and was built again,
    twice, under the user's hands (box 54, 15 Dec 2026). Set here, before the Home is shown,
    the two reloads are part of the opening. The worker then finds nothing to do."""
    done=[]
    try:
        from . import interface_fonts as F
        from .settings_cache import cached_addon
        addon=cached_addon();kept=addon.getSetting('interface_font_kodi') or ''
        if not kept and addon.getSetting('interface_font'):
            kept=F.fontset(addon.getSetting('interface_font'),addon.getSetting('interface_font_scale') or '100',
                           addon.getSetting('interface_font_weight') or 'normal')
        if kept and kept!='Default' and F.current_font()=='Default' and F._known(kept) and F.restore_original(kept):
            done.append('font %s'%kept)
            if monitor.waitForAbort(1.2):return
    except Exception as exc:
        xbmc.log('[DexHub] temporary skin: font not set (%s)'%exc,xbmc.LOGWARNING)
    try:
        from . import theme_sync as S
        setting=S._setting()
        if (S.skin_colours() in ('','SKINDEFAULT') and setting not in ('0',S.T.DEFAULT_PRESET)
                and S.T.colour_file(setting) and S.set_skin_colours(setting)):
            done.append('colours %s'%S.T.colour_file(setting))
            if monitor.waitForAbort(1.2):return
    except Exception as exc:
        xbmc.log('[DexHub] temporary skin: colour theme not set (%s)'%exc,xbmc.LOGWARNING)
    if done:xbmc.log('[DexHub] temporary skin: set as the skin came up: %s'%', '.join(done),xbmc.LOGINFO)

def initialize_defaults():
    """Upgrade the old saved-off default once, then preserve every user choice."""
    from .settings_cache import cached_addon
    addon=cached_addon()
    try:
        if addon.getSetting('interface_defaults_v6')=='true':
            return False
        addon.setSetting('temporary_skin_on_launch','true')
        addon.setSetting('homeui_background_style','fullscreen')
        addon.setSetting('homeui_title_page','Dex Hub')
        addon.setSetting('catalog_click_mode','Dex Hub')
        # v5.10.560: the skin's own look too, once skin.dexhub is in use (skin_defaults)
        addon.setSetting('skin_defaults_pending','true')
        addon.setSetting('interface_defaults_v6','true')
    except Exception:
        return False
    try:
        from .settings_cache import invalidate
        invalidate()
        from .ui_preferences import publish
        publish()
    except Exception:
        pass
    try:
        import xbmcgui
        xbmcgui.Window(10000).clearProperty('dexhub.control.section')
    except Exception:
        pass
    return True


def _frontdoor_url(url):
    """A source, widget, search or helper URL is never an interface launch."""
    from urllib.parse import urlsplit, parse_qsl
    try:
        parsed=urlsplit(str(url or ''))
        params=dict(parse_qsl(parsed.query,keep_blank_values=True))
        return (parsed.scheme=='plugin' and parsed.netloc=='plugin.video.dexhub' and
                parsed.path in ('','/') and not parsed.fragment and
                set(params)<= {'action'} and params.get('action','') in ('','home'))
    except Exception:
        return False


def _interface_launch(xbmc,handle,params):
    if handle<0 or params.get('action','') not in ('','home'):
        return False
    if set(params)-{'action'}:
        return False
    try:
        if xbmc.Player().isPlayingVideo():
            return False
        if not xbmc.getCondVisibility('Window.IsActive(videos) | Window.IsActive(programs)'):
            return False
        # Positive evidence: the focused item is the add-on icon/front door.
        # Busy dialogs alone also occur during source lookups and widget reads.
        paths=[xbmc.getInfoLabel('ListItem.FolderPath'),xbmc.getInfoLabel('ListItem.Path')]
        if not any(_frontdoor_url(path) for path in paths):
            # Kodi can replace the focused icon before dispatching the root.
            # Confirm the foreground container itself belongs to this add-on.
            if not (_frontdoor_url(xbmc.getInfoLabel('Container.FolderPath')) and
                    xbmc.getInfoLabel('Container.PluginName') in ('','plugin.video.dexhub')):
                return False
        from .routes.simple_entry import _foreground_listing
        return bool(_foreground_listing())
    except Exception:
        return False


def enter(handle=-1, params=None):
    """Handle a foreground root launch only. False leaves normal launch alone."""
    from .settings_cache import cached_addon
    initialize_defaults()
    if str(cached_addon().getSetting('temporary_skin_on_launch') or 'true').lower()!='true':return False
    xbmc,gui,C,switch=_parts();home=gui.Window(10000)
    if handle<0 or switch.current()==switch.SKIN or home.getProperty(BUSY) or switch.busy():return False
    # v5.10.610: a missing skin is installed first (once a Kodi session: a failed install opens Dex Hub without it)
    missing=not switch.installed(switch.SKIN)
    if missing and home.getProperty(NO_INSTALL):return False
    if not _interface_launch(xbmc,handle,dict(params or {})):return False
    state={'original':switch.current(),'session':uuid.uuid4().hex,'started':time.time()}
    # v5.10.671: the colour theme and the theme of the user's own skin. Kodi resets both when
    # the skin changes: back from Dex Hub, their skin was left on its default colours.
    state['look']=dict((name,_kodi_setting(name)) for name in _LOOK)
    try:
        from .interface_fonts import current_font
        state['font']=current_font()
    except Exception:
        pass
    if not state['original'] or not C.write_json(_path(C),state):return False
    # End the directory before switching to release Kodi's loading dialog.
    import xbmcplugin
    xbmcplugin.endOfDirectory(handle,succeeded=False,updateListing=False,cacheToDisc=False)
    home.setProperty(BUSY,'1')
    try:
        if missing and not switch.ensure_installed(xbmc.Monitor(),interactive=False):
            # Dex Hub opens as it is, and does not try again this session
            _clear(C,gui);home.setProperty(NO_INSTALL,'1')
            gui.Dialog().notification('Dex Hub',switch._tr('ما قدرت أثبت سكين Dex Hub، فتحت Dex Hub بدونه'))
            xbmc.executebuiltin('ActivateWindow(Videos,plugin://plugin.video.dexhub/,return)')
            return True
        if _apply(switch.SKIN,C,switch,xbmc):
            home.setProperty(PROP,state['session'])
            _dress(xbmc.Monitor(),xbmc)
            xbmc.executebuiltin('ActivateWindow(Home)',wait=True)
            return True
        # Preserve recovery information if a partly completed switch took effect.
        if switch.current()!=switch.SKIN:_clear(C,gui)
        return True
    finally:home.clearProperty(BUSY)

def leave():
    xbmc,gui,C,switch=_parts();home=gui.Window(10000);state=_state(C)
    if not state.get('original'):return True
    if home.getProperty(BUSY) or switch.busy():return False
    if switch.current()!=switch.SKIN:
        # A skin chosen explicitly by the user takes precedence.
        _clear(C,gui);return True
    target=state['original']
    if not switch.installed(target):target=switch.DEFAULT_SKIN
    home.setProperty(BUSY,'1')
    try:
        if not _apply(target,C,switch,xbmc):return False
        if state.get('font'):
            try:
                from .interface_fonts import restore_original
                restore_original(state['font'])
            except Exception:
                pass
        if target==state['original']:
            for name in _LOOK:
                value=str((state.get('look') or {}).get(name) or '')
                if value and value.upper()!='SKINDEFAULT' and _kodi_setting(name)!=value:
                    _kodi_setting(name,value)
                    xbmc.Monitor().waitForAbort(1.0)
        _clear(C,gui)
        xbmc.executebuiltin('ActivateWindow(Home)',wait=True)
        return True
    finally:home.clearProperty(BUSY)

def recover():
    """A fresh Kodi service run restores an interrupted temporary session."""
    initialize_defaults()
    xbmc,gui,C,switch=_parts();home=gui.Window(10000)
    if home.getProperty(PROP) or home.getProperty(BUSY):return
    if _state(C):leave()

def open_kodi_addons():
    import xbmc
    xbmc.executebuiltin('Dialog.Close(all,true)')
    if leave():xbmc.executebuiltin('ActivateWindow(AddonBrowser)')


def open_kodi_settings():
    import xbmc
    xbmc.executebuiltin('Dialog.Close(all,true)')
    if leave():xbmc.executebuiltin('ActivateWindow(Settings)')
