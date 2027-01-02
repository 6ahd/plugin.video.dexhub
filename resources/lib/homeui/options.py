# -*- coding: utf-8 -*-
"""The Home's own options menu (v5.10.103).

A centred panel in the Home's design (idea from the Nuvio Hub community
build) in place of Kodi's context menu and select dialogs: the options of a
title, of a row, the Home menu, the trailer speed. The skin draws it from
dexhub_sheet.xml (v5.10.694, tools/settings/sheet_xml.py; 'menu': dexhub_cards.xml): list 100 holds the options (label, optional hint on the
right), window properties do.title and do.subtitle the heading.

choose() returns the chosen index or -1, like Dialog().contextmenu(); if the
window cannot open (a skin without the file), Kodi's own dialog is used.
"""
import xbmc
import xbmcaddon
import xbmcgui
from .rtl_lists import RtlWindow

ADDON_ID = 'plugin.video.dexhub'
LIST = 100
A_BACK = {9, 10, 92, 216, 247, 257, 275, 61448, 61467}
A_CONTEXT = {117, 101}


class OptionsDialog(RtlWindow, xbmcgui.WindowXMLDialog):
    def __new__(cls, xml_file, addon_path, skin='Default', res='1080i', **kwargs):
        # Keep title/options out of Kodi's native XML constructor parser.
        return super(OptionsDialog, cls).__new__(cls, xml_file, addon_path, skin, res)

    def __init__(self, *args, **kwargs):
        super(OptionsDialog, self).__init__(*args)
        self.heading = kwargs.get('title') or ''
        self.subtitle = kwargs.get('subtitle') or ''
        self.options = list(kwargs.get('options') or [])
        self.preselect = int(kwargs.get('preselect', -1))
        self.layout = kwargs.get('layout') or ''
        self.choice = -1

    def onInit(self):
        from ..discover_feed import short, toward
        # a panel as tall as its choices, in the middle of the screen (the gallery and the modes have pages of their own)
        fits = {'menu': (100, 8), 'lines': (92, 8), 'list': (76, 10)}.get(self.layout)
        if fits:
            self.setProperty('do.title', toward(self.heading))
            self.setProperty('do.subtitle', short(self.subtitle, 72 if self.layout == 'list' else 80))
            try:
                tall = 156 + fits[0] * min(len(self.options), fits[1])
                self.getControl(10).setPosition(self.getControl(10).getX(), (1080 - tall) // 2)
                for cid in (11, 12):
                    self.getControl(cid).setHeight(tall)
            except Exception as exc:
                xbmc.log('[DexHub] options panel: %s' % exc, xbmc.LOGWARNING)
        else:
            self.setProperty('do.title', self.heading)
            self.setProperty('do.subtitle', self.subtitle)
        items = []
        for at, option in enumerate(self.options):
            icon = desc = ''
            if isinstance(option, (list, tuple)):
                label = option[0] if option else ''
                hint = option[1] if len(option) > 1 else ''
                # v5.10.146: the menu layout's cards: an icon and a line
                icon = option[2] if len(option) > 2 else ''
                desc = option[3] if len(option) > 3 else ''
            else:
                label, hint = option, ''
            switch = ''
            if self.layout == 'menu':
                # on and off as a switch, and no line that only says it opens
                switch = {'مفعّل': 'on', 'On': 'on', 'مطفأ': 'off', 'Off': 'off'}.get(str(desc), '')
                desc = '' if switch or desc in ('فتح', 'Open') else desc
            if self.layout == 'gallery':
                label, desc = short(label, 34), toward(str(desc or ''))
            if fits:
                label, hint, desc = toward(str(label or '')), toward(str(hint or '')), toward(str(desc or ''))
            li = xbmcgui.ListItem(label=str(label or ''))
            if switch:
                li.setProperty('switch', switch)
            if fits and at == self.preselect:
                li.setProperty('sel', '1')
            if hint:
                li.setProperty('hint', str(hint))
                if self.layout == 'list' and len(str(label)) > 30 and len(str(hint)) < 14:
                    li.setProperty('long', '1')
            if icon:
                li.setArt({'icon': icon})
                # v5.10.147: a service's own logo keeps its colours (the
                # menu's line icons are drawn in the text colour)
                if '/media/menu/' not in icon.replace('\\', '/'):
                    li.setProperty('logo', 'true')
            if desc:
                li.setProperty('desc', str(desc))
            # v5.10.448: the gallery's tags (the style's kind and its colour; suggested)
            if isinstance(option, (list, tuple)) and len(option) > 4:
                li.setProperty('group', str(option[4] or ''))
                li.setProperty('gtint', str(option[5] or '') if len(option) > 5 else '')
                li.setProperty('suggested', str(option[6] or '') if len(option) > 6 else '')
            items.append(li)
        try:
            ctrl = self.getControl(LIST)
            ctrl.reset()
            ctrl.addItems(items)
            if 0 <= self.preselect < len(items):
                ctrl.selectItem(self.preselect)
        except Exception:
            pass
        self.setFocusId(LIST)

    def onClick(self, control_id):
        if control_id == LIST:
            try:
                position = int(self.getControl(LIST).getSelectedPosition())
                self.choice = position if 0 <= position < len(self.options) else -1
            except Exception:
                self.choice = -1
            self.close()

    def onAction(self, action):
        if action.getId() in A_BACK or action.getId() in A_CONTEXT:
            self.choice = -1
            self.close()


def _labels(options):
    return [str(o[0] if isinstance(o, (list, tuple)) else o) for o in options]


def choose(title, options, preselect=-1, subtitle='', layout='list'):
    """Index of the chosen option (a label, or (label, hint), or for the
    'menu' layout (label, hint, icon, description)), or -1."""
    options = list(options or [])
    if not options:
        return -1
    try:
        path = xbmcaddon.Addon(ADDON_ID).getAddonInfo('path')
        from . import ui_size
        if layout == 'list' and any(len(str(o[1] or '')) > 26 for o in options if isinstance(o, (list, tuple)) and len(o) > 1):
            layout = 'lines'              # a sentence beside a name has no room: it goes under it
        name = {'menu': 'dexhub_cards.xml', 'lines': 'dexhub_lines.xml', 'gallery': 'dexhub_gallery.xml'}.get(layout, 'dexhub_sheet.xml')
        if layout == 'modes':
            # v5.10.676: the Home modes, one size, the same in both directions
            window = ui_size.one_size('dexhub_modes.xml')
        else:
            window = ui_size.xml(name) if layout == 'gallery' else ui_size.one_size(name)
        dialog = OptionsDialog(window, path, 'Default', '1080i', title=title, layout=layout,
                               subtitle=subtitle, options=options, preselect=preselect)
        dialog.doModal()
        choice = dialog.choice
        del dialog
        return choice
    except Exception as exc:
        xbmc.log('[DexHub] homeui: options menu unavailable (%s); using Kodi dialog' % exc,
                 xbmc.LOGWARNING)
    try:
        if title and preselect >= 0:
            return xbmcgui.Dialog().select(title, _labels(options), preselect=preselect)
        return xbmcgui.Dialog().contextmenu(_labels(options))
    except Exception:
        return -1
