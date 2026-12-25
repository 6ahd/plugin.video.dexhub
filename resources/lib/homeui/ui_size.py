# -*- coding: utf-8 -*-
"""The size of the Dex Hub windows (v5.10.110).

gen_xml.py lays every window out three times, each on its own canvas that
Kodi zooms to fill the screen: normal (the 1080 design as it was), large
(about Arctic Fuse 3's size, the default) and extra large. The setting
homeui_size picks the file a window opens with: dexhub_browse.xml,
dexhub_browse_l.xml or dexhub_browse_xl.xml.
"""
import os
import re

import xbmcaddon

ADDON_ID = 'plugin.video.dexhub'
SETTING = 'homeui_size'
# the setting's stored values (labelenum values) and their files
SUFFIX = {'normal': '', 'large': '_l', 'extra large': '_xl'}
DEFAULT = 'normal'       # v5.10.477 (large before)
ORDER = ('Normal', 'Large', 'Extra large')


def current():
    """The chosen size: 'normal', 'large' or 'extra large'."""
    try:
        value = (xbmcaddon.Addon(ADDON_ID).getSetting(SETTING) or '').strip().lower()
    except Exception:
        value = ''
    return value if value in SUFFIX else DEFAULT


def xml(name):
    """The window file for the chosen size ('dexhub_browse.xml' ->
    'dexhub_browse_l.xml' on the large size)."""
    try:
        # v5.10.298: every Dex Hub window opens through here; make sure the
        # colours it is drawn with exist (white cards with no text otherwise)
        from .. import skin_theme
        skin_theme.ensure_theme()
    except Exception:
        pass
    suffix = SUFFIX[current()]
    if not name.endswith('.xml'):
        return name
    if suffix:
        name = name[:-4] + suffix + '.xml'
    return look(rtl(name))


def one_size(name):
    """v5.10.676: a window drawn once (the mode chooser), in the mode's look (v5.10.678: and mirrored,
    when it has a mirrored copy and the skin is right to left)."""
    try:
        from .. import skin_theme
        skin_theme.ensure_theme()
    except Exception:
        pass
    return look(rtl(name))


def look(name):
    """v5.10.676: the same window in Horizon's letters and colours ('dexhub_search_hz.xml'), when there
    is one (tools/hades/dress_addon.py). v5.10.678: in every Home mode: Horizon is the base, the modes
    differ by their Home alone; Skin.String(dh.kodiwin)=classic brings the older look back."""
    try:
        import xbmc
        if xbmc.getSkinDir() != 'skin.dexhub' or (xbmc.getInfoLabel('Skin.String(dh.kodiwin)') or '').lower() == 'classic':
            return name
        folder = os.path.join(xbmcaddon.Addon(ADDON_ID).getAddonInfo('path'), 'resources', 'skins', 'skin.dexhub', 'xml')
        # a large size without a dressed copy of its own is drawn as the normal one: that one's copy
        for one in (name[:-4], re.sub(r'_x?l(?=_rtl$|$)', '', name[:-4])):
            if os.path.exists(os.path.join(folder, one + '_hz.xml')):
                return one + '_hz.xml'
        return name
    except Exception:
        return name


def rtl(name):
    """v5.10.626: the window mirrored ('dexhub_control_rtl.xml') while
    skin.dexhub is right to left (an Arabic viewer, or Control Centre's
    direction), when there is one (work-general/tools/rtl_windows.py)."""
    try:
        from ..skinui import rtl_rows
        if not rtl_rows.active():
            return name
        mirrored = name[:-4] + '_rtl.xml'
        path = os.path.join(xbmcaddon.Addon(ADDON_ID).getAddonInfo('path'),
                            'resources', 'skins', 'skin.dexhub', 'xml', mirrored)
        return mirrored if os.path.exists(path) else name
    except Exception:
        return name


def choose(tr):
    """Pick the size in Dex Hub's options menu; True when it changed."""
    from .options import choose as menu
    options = [(tr('عادي'), '100%'), (tr('كبير'), '120%'), (tr('كبير جداً'), '130%')]
    index = [v.lower() for v in ORDER].index(current())
    choice = menu(tr('حجم الواجهة'), options, preselect=index)
    if choice < 0 or choice == index:
        return False
    try:
        xbmcaddon.Addon(ADDON_ID).setSetting(SETTING, ORDER[choice])
    except Exception:
        return False
    return True
