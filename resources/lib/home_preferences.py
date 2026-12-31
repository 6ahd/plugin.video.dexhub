"""Profile-scoped Home presentation, independent of the trailer service."""
# v5.10.286: cinema (full screen) and netflix (hero and one row) join; the
# first stays the fallback default
# v5.10.649: Dex Hub TV first, the default of a new install
# v5.10.676: three only (the user's choice), each with its own Home
# v5.10.687: Abyss, the look of CB1's Abyss skin (the user's choice, 30 Dec 2026)
# v5.10.689: Horizon goes (the user, 31 Dec 2026); a device left on it goes to Abyss, its twin
MODES = ('dexhub_tv', 'cinema', 'abyss')
# the modes of before: a device left on one of them goes to Cinematic
OLD_MODES = ('cinematic', 'two_rows', 'spotlight_posters', 'netflix', 'shelf', 'legacy')
# v5.10.626: Dex Hub TV (the Android app) is a Home mode of its own beside the
# others: skin.dexhub's look (Skin.String(dh.tvlook)) on the full-screen
# Home, with the app's smaller posters (its tvcard rows are drawn for this)
TV_MODE = 'dexhub_tv'
TV_BASE = 'cinema'
TV_POSTERS = 0.91
NAV_POSITIONS = ('top', 'side')
# v5.10.676: a Home of its own in the skin, with its own bar at the top; a skin without its
# file shows the full-screen Home. v5.10.689: only the inner name of the Home Abyss stands on
HORIZON = 'horizon'
# v5.10.687: Includes_DexAbyss.xml, Skin.String(dh.hzlook)
ABYSS = 'abyss'


def publish():
    import xbmc
    import xbmcaddon
    import xbmcgui
    from . import profile_scope
    if not profile_scope.is_current():
        return
    addon = xbmcaddon.Addon('plugin.video.dexhub')
    home = xbmcgui.Window(10000)
    scale = poster_scale(addon.getSetting('homeui_poster_scale'))
    if addon.getSetting('poster_scale_v477') != 'true' and addon.getSetting('tv_mode_v626') != 'true':
        _first_run(addon)
    if addon.getSetting('poster_scale_v477') != 'true':
        # v5.10.477: the Home at 100 % by default again (the user's choice);
        # a Home left at 120 %, the default of 5.10.462 to 5.10.476 that a
        # one-time step forced on every device, comes back to 100 % once
        from .trailer_preferences import write_setting as save
        try:
            if scale == 120:
                scale = 100
                save('homeui_poster_scale', '100')
            save('poster_scale_v477', 'true')
            save('poster_scale_v462', 'true')
        except Exception:
            pass
    # Old skin zoom must not stack on top of the percentage geometry. Preserve
    # the legacy choice once, in the active profile's numeric preference.
    legacy = xbmc.getInfoLabel('Skin.String(DexHub.CardSize)')
    if legacy in ('large', 'xlarge'):
        if scale == 100:
            scale = 120 if legacy == 'large' else 130
            from .trailer_preferences import write_setting as save
            save('homeui_poster_scale', str(scale))
        xbmc.executebuiltin('Skin.Reset(DexHub.CardSize)')
    # Two complete rows must fit; keep the user's larger preference for the
    # cinematic/Spotlight layouts and restore it when they switch back.
    _tv_mode_once(addon)
    _old_mode(addon)
    _horizon_once(addon)
    mode = addon.getSetting('homeui_layout_mode')
    if mode == 'two_rows':
        scale = min(scale, 100)
    tv = mode == TV_MODE
    _tv_look(tv)
    if tv:
        scale = max(50, int(round(scale * TV_POSTERS)))
    home.setProperty('dhs.home.poster_scale', str(scale))
    _keep_scale(scale)
    try:
        # v5.10.479: the bar's sections (hidden ones, your own)
        from . import bar_sections
        bar_sections.publish()
    except Exception:
        pass
    layout, nav = effective(addon)
    home.setProperty('dhs.home.layout', layout)
    try:
        # v5.10.676: the mode's own name for the skin's settings page (it knew three of the nine)
        from . import quick_setup
        from .i18n import is_english
        names = {row[0]: row[2 if is_english() else 1] for row in quick_setup.LAYOUTS}
        home.setProperty('dhs.home.layout.name', names.get(addon.getSetting('homeui_layout_mode') or layout, ''))
    except Exception:
        pass
    home.setProperty('dhs.home.nav', nav)
    look = hz_look(addon, layout)
    home.setProperty('dhs.home.look', look)
    skin_strings(layout, nav, look)


def _keep_scale(scale):
    """v5.10.678: the size in the skin's own memory too. Kodi reads the sizes as the skin loads, and at a start that is
    before Dex Hub runs: the Home came up at 100 % and the skin was loaded again seconds later (every start in the
    Dex Hub mode, whose posters are 91 %)."""
    import xbmc
    try:
        if xbmc.getSkinDir() == 'skin.dexhub' and xbmc.getInfoLabel('Skin.String(dh.posterscale)') != str(scale):
            xbmc.executebuiltin('Skin.SetString(dh.posterscale,%d)' % scale, True)
    except Exception:
        pass


def effective(addon):
    """(layout, nav) as the skin draws them: Window(Home).Property(dhs.home.layout/nav)."""
    out = []
    for key, choices in (('homeui_layout_mode', MODES), ('homeui_nav_position', NAV_POSITIONS)):
        value = addon.getSetting(key)
        value = ABYSS if value == HORIZON else value
        value = value if value in choices else choices[0]
        out.append(value)
    if (addon.getSetting('homeui_layout_mode') or '') in OLD_MODES:
        out[0] = 'cinema'
    layout, nav = out
    if layout == TV_MODE:
        # the skin draws the look on its full-screen Home; v5.10.627: the
        # app's bar is at the top (the side bar is the other modes')
        layout, nav = TV_BASE, 'top'
    elif layout == ABYSS:
        # v5.10.687: the sections at the side there too, with a skin that draws them (it held both at the top)
        layout, nav = (HORIZON if _has_horizon() else TV_BASE), (nav if not _has_horizon() or _has_horizon('Side') else 'top')
    return layout, nav


def hz_look(addon, layout):
    """The look the skin is told (its colours ask for it); nothing in the other modes."""
    if layout != HORIZON:
        return ''
    return ABYSS


def _has_horizon(name='Abyss'):
    import xbmcvfs
    try:
        return bool(xbmcvfs.exists('special://skin/xml/Includes_Dex%s.xml' % name))
    except Exception:
        return False


# v5.10.639: skin.dexhub (3.28.253+) builds only the Home mode, nav and look
# in use, read when the skin loads from these two strings (and dh.tvlook);
# the Home's load says what it built (Window(Home).Property(dhs.mode.loaded.*),
# "all" when the strings were empty: every mode, as before)
# v5.10.676: small letters only. Kodi kept 'DexHub.HomeLayout' twice in the
# skin's settings, as written and in small letters: it wrote one and could
# read the other at the next load, so a new mode did not always come. The
# old names stay for a skin older than 3.28.277.
_MODE_STRINGS = (('dh.homelayout', 0), ('dh.homenav', 1), ('DexHub.HomeLayout', 0), ('DexHub.HomeNav', 1))


def skin_strings(layout, nav, look=''):
    """The skin's copy of the mode and nav; True when one changed."""
    import xbmc
    try:
        if xbmc.getSkinDir() != 'skin.dexhub':
            return False
        changed = False
        for string, which in _MODE_STRINGS + (('dh.hzlook', 2),):
            value = (layout, nav, look)[which]
            if value and xbmc.getInfoLabel('Skin.String(%s)' % string) != value:
                xbmc.executebuiltin('Skin.SetString(%s,%s)' % (string, value), True)
                changed = True
        if changed:
            import time
            import xbmcgui
            xbmcgui.Window(10000).setProperty('dhs.mode.string_at', str(time.time()))
        return changed
    except Exception:
        return False


def _reload(home):
    """Load the skin again once Kodi has written the mode's strings down.

    v5.10.676: it writes them half a second after they are set, and the skin
    reads the file as it loads: a reload at once built the old mode again."""
    import time
    import xbmc
    try:
        left = 1.5 - (time.time() - float(home.getProperty('dhs.mode.string_at') or 0))
    except ValueError:
        left = 0
    if 0 < left <= 1.5:
        xbmc.sleep(int(left * 1000))
    home.setProperty('dhs.scale.reload_at', str(time.time()))
    xbmc.executebuiltin('ReloadSkin()')


def mode_reload_due(home=None):
    """The Home was built for another mode, nav or look than it shows now."""
    import xbmc
    import xbmcgui
    home = home or xbmcgui.Window(10000)
    loaded = [home.getProperty('dhs.mode.loaded.%s' % k) for k in ('layout', 'nav', 'tv')]
    if not loaded[0] or not loaded[1]:
        return False                # an older skin
    if 'all' in loaded[:2] and home.getProperty('dhs.home.layout') != HORIZON:
        return False                # every mode built (Horizon only when it is the one)
    want = (home.getProperty('dhs.home.layout'), home.getProperty('dhs.home.nav'))
    if not all(want) or xbmc.getSkinDir() != 'skin.dexhub':
        return False
    tv = 'off' if (xbmc.getInfoLabel('Skin.String(dh.tvlook)') or '').strip().lower() == 'off' else 'on'
    if want[0] == HORIZON and home.getProperty('dhs.mode.loaded.look') and home.getProperty('dhs.home.look') != home.getProperty('dhs.mode.loaded.look'):
        return True                 # v5.10.687: Horizon and Abyss are one Home, read from two files
    return tuple(loaded) != want + (tv,)


def _tv_look(on):
    """skin.dexhub's Dex Hub TV look, on in the Dex Hub TV mode only."""
    import xbmc
    try:
        if xbmc.getSkinDir() != 'skin.dexhub':
            return
        off = (xbmc.getInfoLabel('Skin.String(dh.tvlook)') or '').strip().lower() == 'off'
        if on and off:
            xbmc.executebuiltin('Skin.Reset(dh.tvlook)', True)
        elif not on and not off:
            xbmc.executebuiltin('Skin.SetString(dh.tvlook,off)', True)
    except Exception:
        pass


def _first_run(addon):
    """v5.10.689: a new install starts on Abyss (before: Horizon, which stood on the same Home). A device
    that ran Dex Hub before has these two marks and keeps its mode."""
    from .trailer_preferences import write_setting as save
    try:
        save('homeui_layout_mode', ABYSS)
        save('tv_mode_v626', 'true')
    except Exception:
        pass


def _tv_mode_once(addon):
    """5.10.624/625 had the look as its own switch, on by default, over any
    mode: a Home that shows it keeps it as the Dex Hub TV mode (once)."""
    if addon.getSetting('tv_mode_v626') == 'true':
        return
    import xbmc
    from .trailer_preferences import write_setting as save
    try:
        if (xbmc.getSkinDir() == 'skin.dexhub'
                and (xbmc.getInfoLabel('Skin.String(dh.tvlook)') or '').strip().lower() != 'off'
                and addon.getSetting('homeui_layout_mode') != TV_MODE):
            from . import moves
            was = moves.before('tv_mode_v626')
            save('homeui_layout_mode', TV_MODE)
            moves.note('tv_mode_v626', was)
        save('tv_mode_v626', 'true')
    except Exception:
        pass


def offered(key, value):
    """A saved value as this version knows it: Horizon, from an account, a backup or a profile of before, is Abyss."""
    return ABYSS if key == 'homeui_layout_mode' and value == HORIZON else value


def _horizon_once(addon):
    """v5.10.689: Kodi drops a value its settings.xml no longer lists before any of this runs, so a TV that was on
    Horizon reads as the default here; the skin's own copy of the mode still says it (once)."""
    if addon.getSetting('horizon_gone_v689') == 'true':
        return
    import xbmc
    from .trailer_preferences import write_setting as save
    try:
        if (xbmc.getSkinDir() == 'skin.dexhub' and addon.getSetting('homeui_layout_mode') in ('', TV_MODE)
                and xbmc.getInfoLabel('Skin.String(dh.homelayout)') == HORIZON):
            save('homeui_layout_mode', ABYSS)
        save('horizon_gone_v689', 'true')
    except Exception:
        pass


def _old_mode(addon):
    """v5.10.676: a mode that is no longer offered is saved as Cinematic, once (Horizon as Abyss)."""
    mode = addon.getSetting('homeui_layout_mode') or ''
    if mode == HORIZON or mode in OLD_MODES:
        try:
            from .trailer_preferences import write_setting as save
            save('homeui_layout_mode', ABYSS if mode == HORIZON else 'cinema')
        except Exception:
            pass


def write_setting(key, value):
    from .trailer_preferences import write_setting as save
    choices = {'homeui_layout_mode': MODES, 'homeui_nav_position': NAV_POSITIONS}
    if key == 'homeui_layout_mode' and value == HORIZON:
        value = ABYSS               # another device or an older backup may still say it
    if key not in choices or value not in choices[key]:
        raise ValueError('Invalid Home presentation')
    import time
    import xbmc
    import xbmcaddon
    import xbmcgui
    home = xbmcgui.Window(10000)
    reload_skin = False
    built = (home.getProperty('dhs.mode.loaded.layout'), home.getProperty('dhs.mode.loaded.nav'))
    if key == 'homeui_layout_mode' and xbmc.getSkinDir() == 'skin.dexhub':
        # v5.10.627: into or out of the Dex Hub TV mode the Home is built
        # again (the look's bar, the rows' direction, the card size). Asked
        # before anything changes: the right-to-left rows (skinui/rtl_rows.py)
        # are then left alone, never moved on a Home being unloaded (a crash)
        before = xbmcaddon.Addon('plugin.video.dexhub').getSetting('homeui_layout_mode')
        reload_skin = (before == TV_MODE) != (value == TV_MODE)
    save(key, value)
    publish()
    if (xbmc.getSkinDir() == 'skin.dexhub' and built[0] and 'all' not in built
            and mode_reload_due(home)):
        # v5.10.639: the Home holds only the mode and nav it was built for;
        # the rows move to the new mode's layouts first, so one reload does both
        reload_skin = True
        try:
            from .skinui import home_layouts
            home_layouts.retoken(home.getProperty('dhs.home.layout'))
        except Exception:
            pass
    if key == 'homeui_nav_position' and reload_skin:
        try:
            if xbmc.getCondVisibility('System.HasActiveModalDialog'):
                home.setProperty('dhs.mode.reload', '1')
            else:
                _reload(home)
        except Exception:
            pass
    if key == 'homeui_layout_mode':
        # v5.10.626: a mode with another card size loads it at once too
        # (apply_pending_scale waits for an idle Home, never while a trailer plays)
        try:
            loaded = home.getProperty('dhs.scale.loaded')
            if (not reload_skin and loaded and loaded != (home.getProperty('dhs.home.poster_scale') or '100')
                    and xbmc.getSkinDir() == 'skin.dexhub'):
                reload_skin = True
            if reload_skin and xbmc.getCondVisibility('System.HasActiveModalDialog'):
                # asked from a dialog (the Control Centre): once it is closed
                # (apply_pending_scale); a skin reloaded under a Python dialog
                # left it on a dead window
                home.setProperty('dhs.mode.reload', '1')
            elif reload_skin:
                _reload(home)
        except Exception:
            pass
        # v5.10.286: the rows are published again (the Wide card shelf opens on big cards)
        try:
            from .homeui.layout import _skin_follows
            _skin_follows()
        except Exception:
            pass


def poster_scale(value):
    try:
        return max(50, min(200, int(float(value))))
    except (TypeError, ValueError, OverflowError):
        return 100


# v5.10.288: the named sizes of the Home size picker (skinui.actions.skin_size);
# any other percentage is a custom size and shows as the bare number
SCALE_NAMES = ((100, 'عادي'), (120, 'كبير'), (130, 'كبير جداً'), (150, 'ضخم'),
               (175, 'ضخم جداً'), (200, 'أقصى حجم'))


def current_scale(addon=None, setting=None):
    """v5.10.288: the Home size in force, in percent: homeui_poster_scale, or
    skin.dexhub 3.6's old Skin.String(DexHub.CardSize) while it is still set
    and the setting is at its default (publish() moves it over once)."""
    import xbmc
    if setting is None:
        try:
            if addon is None:
                import xbmcaddon
                addon = xbmcaddon.Addon('plugin.video.dexhub')
            setting = addon.getSetting('homeui_poster_scale')
        except Exception:
            setting = ''
    scale = poster_scale(setting)
    if scale == 100:
        try:
            legacy = xbmc.getInfoLabel('Skin.String(DexHub.CardSize)') or ''
        except Exception:
            legacy = ''
        scale = {'large': 120, 'xlarge': 130}.get(legacy, scale)
    return scale


def scale_label(tr, value):
    """v5.10.288: the Home size as the Menu shows it: '100% · Normal',
    '120% · Large' or '85%' for a custom size (tr turns the name to English)."""
    scale = poster_scale(value)
    name = dict(SCALE_NAMES).get(scale)
    if name:
        return u'%d%% \u00b7 %s' % (scale, tr(name))
    return u'%d%%' % scale


# v5.10.288: homeui_size (Dex Hub's own windows outside skin.dexhub) in percent
UI_SIZE_PERCENT = {'normal': 100, 'large': 120, 'extra large': 130, 'xlarge': 130}


def size_label(tr, addon=None):
    """v5.10.288: the Home size entry's value wherever it is listed (the
    Menu, Home options): skin.dexhub sizes its Home by homeui_poster_scale
    (50-200 %); another skin opens Dex Hub's windows at homeui_size."""
    import xbmc
    if xbmc.getSkinDir() == 'skin.dexhub':
        return scale_label(tr, current_scale(addon))
    try:
        if addon is None:
            import xbmcaddon
            addon = xbmcaddon.Addon('plugin.video.dexhub')
        current = (addon.getSetting('homeui_size') or 'Large').strip().lower()
    except Exception:
        current = 'large'
    return scale_label(tr, UI_SIZE_PERCENT.get(current, 100))


def set_poster_scale(value):
    import xbmc
    from .trailer_preferences import write_setting as save
    value = str(poster_scale(value))
    save('homeui_poster_scale', value)
    xbmc.executebuiltin('Skin.Reset(DexHub.CardSize)')
    publish()
    return value


def choose_poster_scale(tr):
    import xbmcaddon
    import xbmcgui
    # v5.10.288: the size in force (the old skin size too), as the Menu shows it
    current = str(current_scale(xbmcaddon.Addon('plugin.video.dexhub')))
    value = xbmcgui.Dialog().numeric(0, tr('حجم البوستر المخصص') + ' (50–200%)', current)
    if not value:
        return False
    try:
        number = int(value)
    except (TypeError, ValueError):
        return False
    if not 50 <= number <= 200:
        xbmcgui.Dialog().ok('Dex Hub', tr('اختر نسبة بين 50 و200'))
        return False
    set_poster_scale(number)
    return True


def apply_pending_scale():
    """Kodi loads numeric skin constants once. Reload only when the Home is idle."""
    import xbmc
    import xbmcgui
    from . import profile_scope
    home = xbmcgui.Window(10000)
    desired = home.getProperty('dhs.home.poster_scale') or '100'
    loaded = home.getProperty('dhs.scale.loaded')
    if home.getProperty('dhs.mode.reload') == '1':
        # v5.10.627: a Home mode chosen in a dialog: built again once it is closed
        # (a trailer on the Home does not wait it; a film or episode playing does)
        if (xbmc.getSkinDir() == 'skin.dexhub' and xbmc.getCondVisibility('Window.IsActive(home)')
                and not xbmc.getCondVisibility('System.HasActiveModalDialog')
                and not xbmc.getCondVisibility('Player.HasVideo + String.IsEmpty(Window(Home).Property(dexhub.trailer.active))')):
            home.clearProperty('dhs.mode.reload')
            _reload(home)
            return True
        return False
    if mode_reload_due(home) and profile_scope.is_current():
        # v5.10.639: built for another mode, nav or look (a change that did
        # not reload): once, on an idle Home; never twice for the same values
        want = '|'.join((home.getProperty('dhs.home.layout'), home.getProperty('dhs.home.nav'),
                         xbmc.getInfoLabel('Skin.String(dh.tvlook)')))
        if home.getProperty('dhs.mode.reloaded') != want:
            if (not xbmc.getCondVisibility('Window.IsActive(home)')
                    or xbmc.getCondVisibility('System.HasActiveModalDialog')
                    or xbmc.getCondVisibility('Player.HasVideo + String.IsEmpty(Window(Home).Property(dexhub.trailer.active))')):
                return False
            import time as _time
            try:
                last = float(home.getProperty('dhs.scale.reload_at') or 0)
            except ValueError:
                last = 0
            if _time.time() - last < 5:
                return False
            skin_strings(home.getProperty('dhs.home.layout'), home.getProperty('dhs.home.nav'))
            home.setProperty('dhs.mode.reloaded', want)
            _reload(home)
            return True
    if not loaded or desired == loaded or not profile_scope.is_current():
        return False
    if (xbmc.getSkinDir() != 'skin.dexhub' or
            not xbmc.getCondVisibility('Window.IsActive(home)') or
            xbmc.getCondVisibility('Player.HasVideo | System.HasActiveModalDialog')):
        return False
    import time
    try:
        last = float(home.getProperty('dhs.scale.reload_at') or 0)
    except ValueError:
        last = 0
    if time.time() - last < 5:
        return False
    home.setProperty('dhs.scale.reload_at', str(time.time()))
    xbmc.executebuiltin('ReloadSkin()')
    return True
