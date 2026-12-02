# -*- coding: utf-8 -*-
"""A Dex Hub page's sideways rows right to left (v5.10.626).

A page opened mirrored (ui_size.rtl: dexhub_<page>_rtl.xml) has its rows on
the other side, but a Kodi list always fills from its left. A page that wants
its rows to run from the right hands its items here: they go in last first,
the last (its first title) is selected, and a row shorter than its list is
moved right so it ends at the list's right edge (a long row by what is
left over after its whole places, which Kodi leaves on the right)."""
import os

import xbmc


class RtlLists(object):
    def __init__(self, xml_name, addon_path):
        self.on = bool(xml_name) and xml_name.endswith('_rtl.xml')
        self.cards = {}         # list id -> (card width, list width)
        self.base = {}          # list id -> its own (x, y)
        if not self.on:
            return
        path = os.path.join(addon_path, 'resources', 'skins', 'skin.dexhub', 'xml', xml_name)
        try:
            import xml.etree.ElementTree as ET
            root = ET.parse(path).getroot()
            for c in root.iter('control'):
                if c.get('type') != 'list' or not c.get('id') or (c.findtext('orientation') or '') != 'horizontal':
                    continue
                layout = c.find('itemlayout')
                try:
                    self.cards[int(c.get('id'))] = (float(layout.get('width')), float(c.findtext('width')))
                except (TypeError, ValueError, AttributeError):
                    pass
        except Exception as exc:
            xbmc.log('[DexHub] right to left rows: %s' % exc, xbmc.LOGDEBUG)

    def order(self, items):
        """The items as the row shows them: last first, right to left."""
        return list(reversed(items)) if self.on else items

    def position(self, pos, count):
        """An item's place in the row from its place in the list given."""
        return count - 1 - pos if self.on and 0 <= pos < count else pos

    def fill(self, cid, control, items, keep=-1):
        """addItems right to left: the row ends at the right edge, its first
        title (the last item) selected unless ``keep`` (a place in the row
        as shown) is to stay."""
        control.addItems(items)
        if not self.on:
            return
        count = len(items)
        if count and not (0 <= keep < count):
            control.selectItem(count - 1)
        card = self.cards.get(cid)
        if not card:
            return
        try:
            if cid not in self.base:
                self.base[cid] = (control.getX(), control.getY())
            x, y = self.base[cid]
            card_w, list_w = card
            # Kodi fills whole places from the left and leaves what is over on
            # the right: the row moves right by that, a short row by its room
            fits = max(1, int(list_w // card_w))
            shift = max(0, int(list_w - min(count, fits) * card_w))
            control.setPosition(int(x + shift), int(y))
        except Exception as exc:
            xbmc.log('[DexHub] right to left rows: %s' % exc, xbmc.LOGDEBUG)

