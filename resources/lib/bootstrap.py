# -*- coding: utf-8 -*-
"""Small Kodi entry point.

The static Home and normal Settings front door are handled without importing
the large compatibility router. Feature code is loaded only after the user
opens a real destination.
"""

def _native_settings_state():
    """(open, category) of Kodi's settings dialog when an action button of
    Dex Hub's own settings ran this call (RunPlugin: handle -1)."""
    import sys
    if len(sys.argv) < 2 or sys.argv[1] != '-1':
        return None
    try:
        import xbmc
        if not xbmc.getCondVisibility('Window.IsVisible(addonsettings)'):
            return None
        import xbmcgui
        return (xbmc.getInfoLabel('Container(3).CurrentItem') or '', xbmcgui.getCurrentWindowId())
    except Exception:
        return None


def _back_to_native_settings(state):
    """v5.10.161: a page opened from Dex Hub's settings closes Kodi's
    settings dialog (its own copy of the settings would undo the choice);
    Back from that page returned to nothing. The dialog opens again, on the
    category it was on, unless the action went to another window."""
    try:
        import xbmc
        import xbmcgui
        category, window = state
        xbmc.sleep(100)
        if (xbmcgui.getCurrentWindowId() != window or
                xbmc.getCondVisibility('Window.IsVisible(addonsettings) | Player.HasVideo')):
            return
        xbmc.executebuiltin('Addon.OpenSettings(plugin.video.dexhub)')
        if category and category.isdigit() and int(category) > 1:
            for _ in range(60):
                xbmc.sleep(50)
                if (xbmc.getCondVisibility('Window.IsActive(addonsettings)') and
                        xbmc.getInfoLabel('Container(3).NumItems') not in ('', '0')):
                    break
            # the dialog opens with its category list focused; SetFocus to
            # an item of it does not take there, a move down does
            xbmc.sleep(150)
            for _ in range(int(category) - 1):
                if xbmc.getInfoLabel('Container(3).CurrentItem') == category:
                    break
                xbmc.executebuiltin('Action(Down)')
                xbmc.sleep(60)
    except Exception:
        pass


def run():
    settings = _native_settings_state()
    try:
        return _run_inner()
    finally:
        if settings is not None:
            _back_to_native_settings(settings)
        # v5.10.15: the invocation is over, so every worker thread it started
        # must be told to exit. Without this Kodi's invoker sits in its
        # "wait for the script's threads" loop until it times out, then leaks
        # the whole generation of pools — see shutdown_lane_pools().
        try:
            from .runtime_cleanup import shutdown_loaded_pools
            shutdown_loaded_pools()
        except Exception:
            pass
        _log_threads_left()


def _log_threads_left():
    """v5.10.435: name every thread still running when the call is over, and
    the line it waits on. Kodi waits for each of them before the call ends,
    and one that never ends froze Kodi on quit (\"script didn't stop in 5
    seconds\" after a cancelled source search); this tells which one."""
    try:
        import sys
        import threading
        import xbmc
        frames = sys._current_frames()
        left = []
        for thread in threading.enumerate():
            if thread is threading.main_thread() or thread is threading.current_thread():
                continue
            frame = frames.get(thread.ident)
            where = ''
            while frame is not None and frame.f_back is not None and 'threading.py' in frame.f_code.co_filename:
                frame = frame.f_back
            if frame is not None:
                where = '%s:%d %s' % (frame.f_code.co_filename.rsplit('/', 1)[-1], frame.f_lineno, frame.f_code.co_name)
            left.append('%s @ %s' % (thread.name, where or '?'))
        if left:
            xbmc.log('[DexHub] threads still running at the end of the call: %s' % ' | '.join(left[:12]), xbmc.LOGINFO)
    except Exception:
        pass


def _unquote(text):
    """urllib.parse.unquote_plus without importing urllib.parse (v5.10.133:
    with what it brings along, a quarter of a row call's imports)."""
    text = text.replace('+', ' ')
    if '%' not in text:
        return text
    parts = text.split('%')
    out = bytearray(parts[0].encode('utf-8'))
    for part in parts[1:]:
        code = part[:2]
        if len(code) == 2 and all(c in '0123456789abcdefABCDEF' for c in code):
            out.append(int(code, 16))
            out += part[2:].encode('utf-8')
        else:
            out += ('%' + part).encode('utf-8')
    return out.decode('utf-8', 'replace')


def _query(text):
    """dict(parse_qsl(text, keep_blank_values=True)), for the skin's calls."""
    out = {}
    for pair in text.split('&'):
        if pair:
            key, _sep, value = pair.partition('=')
            out[_unquote(key)] = _unquote(value)
    return out


def _run_inner():
    import sys
    _menu_params = _query(sys.argv[2].lstrip('?')) if len(sys.argv) > 2 else {}
    _menu_action = _menu_params.get('action', '')
    if _menu_action.startswith('control_section_'):
        from .menu_taxonomy import META
        section=_menu_action[len('control_section_'):]
        if section in META:
            from .skinui.actions import menu
            return menu({'key':'section_'+section},-1)
    if _menu_action.startswith('preferences_'):
        from .menu_taxonomy import META
        from .simple_settings_menu import run
        if _menu_action[len('preferences_'):] in META:
            return run(_menu_action[len('preferences_'):])
    if _menu_action == 'simple_settings':
        from .simple_settings_menu import run
        return run(_menu_params.get('category', ''))
    if _menu_action in ('temporary_skin_exit', 'open_kodi_addons', 'open_kodi_settings'):
        from . import temporary_skin
        return {'temporary_skin_exit': temporary_skin.leave, 'open_kodi_addons': temporary_skin.open_kodi_addons, 'open_kodi_settings': temporary_skin.open_kodi_settings}[_menu_action]()
    if _menu_action in ('', 'home'):
        from .folder_view import initialize_defaults as _folder_defaults
        _folder_defaults()
        from .temporary_skin import enter
        if enter(int(sys.argv[1]) if len(sys.argv) > 1 else -1, _menu_params):
            return None
    # Open the skin's appearance section before loading catalog routes.
    if len(sys.argv) > 2 and _query(sys.argv[2].lstrip('?')).get('action') == 'appearance_options':
        from .appearance_options import open_settings
        return open_settings()
    # v5.10.109: skin.dexhub's own routes. skin_row (a row of the skin's Home)
    # is answered from its cache before anything else is imported.
    if len(sys.argv) > 2 and 'action=skin_' in sys.argv[2]:
        try:
            _skin_params = _query(sys.argv[2].lstrip('?'))
        except Exception:
            _skin_params = {}
        if str(_skin_params.get('action') or '').startswith('skin_'):
            if _skin_params.get('action') != 'skin_row':
                try:
                    from .settings_cache import invalidate as _dh_invalidate
                    _dh_invalidate()
                except Exception:
                    pass
            from .skinui import serve as _skin_serve
            return _skin_serve.run(_skin_params)
    try:
        from .settings_cache import invalidate as _dh_invalidate
        _dh_invalidate()
    except Exception:
        pass

    # Player actions bypass all catalog/account routing. Once selected, errors
    # must not fall through and start the same playback a second time.
    import sys
    from urllib.parse import parse_qsl
    # v5.10.96: the Dex Hub Home windows (homeui) open before any router
    # import; the router loads later on a worker thread when a row needs it.
    try:
        _home_params = dict(parse_qsl(sys.argv[2].lstrip('?'))) if len(sys.argv) > 2 else {}
    except Exception:
        _home_params = {}
    if _home_params.get('action') == 'choose_player':
        from .play_with import run as _choose_player
        return _choose_player(_home_params)
    if _home_params.get('action') == 'title_seasons_pick':
        # v5.10.224: every season of the title page at once
        from .skinui.season_pick import run as _seasons
        return _seasons(_home_params)
    if _home_params.get('action') == 'phone_setup':
        # v5.10.229: set Dex Hub up from a phone (QR on the TV, page on the phone)
        from .phone_setup import run as _phone
        return _phone(section=_home_params.get('section', ''))
    if _home_params.get('action') == 'dexworld_rows':
        # v5.10.521: DexWorld's rows on Home, Movies, TV Shows, or none (home_seed.choose)
        from .home_seed import choose as _dexworld_rows
        return _dexworld_rows()
    if _home_params.get('action') == 'bar_order':
        # v5.10.556: the bar's icons in your own order (side menu and top bar)
        from .bar_order import run as _bar_order
        return _bar_order()
    if _home_params.get('action') == 'bar_sections':
        # v5.10.479: which sections the Home bar shows, and your own
        from .bar_sections import open_page as _bar_page
        return _bar_page()
    if _home_params.get('action') == 'alerts_settings':
        # v5.10.474: the alert switches (the panel's Alert settings button)
        from .island import inbox as _inbox
        return _inbox(settings=True)
    if _home_params.get('action') in ('downloads', 'download_op'):
        # v5.10.661: the Downloads page and its items (downloads.py)
        from . import downloads as _downloads
        if _home_params.get('action') == 'downloads':
            return _downloads.page(int(sys.argv[1]) if len(sys.argv) > 1 and str(sys.argv[1]).lstrip('-').isdigit() else -1,
                                   _home_params)
        return _downloads.op(_home_params)
    if _home_params.get('action') == 'island_inbox':
        # v5.10.218: the bell on skin.dexhub's Home
        from .island import inbox as _inbox
        return _inbox()
    if _home_params.get('action') in ('home_ui', 'home_folder', 'home_grid', 'home_layout', 'home_setup',
                                       'home_live', 'home_screensaver', 'home_servers', 'home_search',
                                       'home_details', 'home_vod_play', 'home_library', 'home_community',
                                       'home_menu', 'home_follow', 'home_calendar', 'home_sport', 'home_discover', 'home_vod_series', 'home_my',
                                       'home_dexworld', 'home_youtube', 'home_person', 'home_world'):
        from .homeui.app import run as _home_run
        return _home_run(_home_params)
    # v5.10.101: Kodi's subtitle dialog (Dex Hub is a subtitle service too).
    if _home_params.get('action') in ('search', 'manualsearch', 'dexsub_download'):
        from . import subtitle_service as _subs
        if _subs.wants(_home_params):
            return _subs.run(_home_params)
    # v5.10.84: a Home widget asking for a stable listing it already received
    # is answered from the recording before any router module is imported.
    try:
        from . import widget_cache
        if len(sys.argv) > 1 and str(sys.argv[1]) == '-1':
            # an action run for its effect (RunPlugin: a watched mark, a
            # removal, playback): continue and next up render fresh next time
            from .settings_sections import SETTING_ACTIONS
            if _home_params.get('action') not in SETTING_ACTIONS:
                widget_cache.mark_changed()
        elif widget_cache.try_replay():
            return None
        else:
            widget_cache.begin()
    except Exception:
        pass
    from . import player_entry
    params = dict(parse_qsl(sys.argv[2].lstrip('?'))) if len(sys.argv) > 2 else {}
    if params.get('action') in player_entry.ACTIONS:
        return player_entry.run()

    # v5.4.32: zero-heavy-import front door. This intentionally runs before
    # i18n/plugin imports so Home/Settings stay instant on ARM/CoreELEC.
    try:
        from .routes import simple_entry as _simple
        result = _simple.dispatch()
        if result is not _simple._NOT_HANDLED:
            return result
    except Exception:
        # Never strand the user because of the fast path; the mature router
        # remains the compatibility fallback.
        #
        # v5.10.77: but never silently. A crash inside a Home/Settings screen
        # used to vanish without a line in kodi.log and then fall through to the
        # full router, which cannot explain an action it never owned — the user
        # saw "nothing happened" and there was nothing to diagnose it from.
        try:
            import traceback
            import xbmc
            xbmc.log('[DexHub] fast-path route failed, falling back to the full '
                     'router:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
        except Exception:
            pass

    try:
        from .i18n import reset_language_cache
        reset_language_cache()
    except Exception:
        pass
    from .plugin import run as plugin_run
    return plugin_run()
