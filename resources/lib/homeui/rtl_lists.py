# -*- coding: utf-8 -*-
"""A Dex Hub page's sideways rows right to left (v5.10.626).

A page opened mirrored (ui_size.rtl: dexhub_<page>_rtl.xml) has its rows on
the other side, but a Kodi list always fills from its left. A page that wants
its rows to run from the right hands its items here: they go in last first,
the last (its first title) is selected, and a row shorter than its list is
moved right so it ends at the list's right edge (a long row by what is
left over after its whole places, which Kodi leaves on the right)."""
import os
import re
import weakref

import xbmc


_LATIN_FIRST = re.compile('[^A-Za-z\u0600-\u06ff\u200f]*[A-Za-z].*[\u0600-\u06ff]', re.S)


def mirrored(xml_name):
    """A mirrored window's file: dexhub_my_rtl.xml, or dexhub_my_rtl_hz.xml in Horizon."""
    return '_rtl' in os.path.basename(xml_name or '')


class RtlLists(object):
    def __init__(self, xml_name, addon_path):
        self.on = mirrored(xml_name)
        self.cards = {}         # list id -> (card width, list width)
        self.base = {}          # list id -> its own (x, y)
        if not self.on:
            return
        path = os.path.join(addon_path, 'resources', 'skins', 'skin.dexhub', 'xml', xml_name)
        try:
            import xml.etree.ElementTree as ET
            root = ET.parse(path).getroot()
            for c in root.iter('control'):
                if c.get('type') != 'list' or not c.get('id') or (c.findtext('orientation') or '').lower() != 'horizontal':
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


# ---------------------------------------------------------------- v5.10.678: any page, as it is
class ControlProxy(object):
    """A window's control as Kodi gave it, whose neighbours may be named by proxies."""

    def __init__(self, control):
        self.control = control

    def __getattr__(self, name):                # everything else is the control's own
        return getattr(self.control, name)


class RowProxy(ControlProxy):
    """A page's list or panel right to left. The page counts its items from the first as before;
    Kodi's own list holds them so that the first stands at the right end (a grid: at the right end
    of each line, the last line filled up with empty places, which tools/rtl_pages.py keeps unseen)."""

    def __init__(self, control, cid, place):
        super(RowProxy, self).__init__(control)
        self.cid = cid
        self.kind, self.card, self.width, self.cols, self.wide = place
        self.items, self.pads, self.base = [], 0, None

    def _swap(self, n):
        """The item's place in Kodi's list from the page's count, and back."""
        if self.kind != 'panel':
            return len(self.items) - 1 - n
        line, at = divmod(n, self.cols)
        return line * self.cols + self.cols - 1 - at

    def reset(self):
        self.items, self.pads = [], 0
        self.control.reset()

    def addItem(self, item):
        self.addItems([item])

    def addItems(self, items):
        keep = self.getSelectedPosition() if self.items else 0
        if self.items:
            self.control.reset()
        self.items = self.items + list(items)
        self._put(keep)

    def removeItem(self, n):
        keep = self.getSelectedPosition()
        del self.items[n]
        self.control.reset()
        self._put(min(keep, len(self.items) - 1))

    def _put(self, keep):
        count = len(self.items)
        for n, item in enumerate(self.items):   # the "3 / 12" of a mirrored window (tools/rtl_pages.py)
            item.setProperties({'dh.n': str(n + 1), 'dh.count': str(count)})
        if self.kind != 'panel':
            shown = self.items[::-1]
        else:
            import xbmcgui
            self.pads = -count % self.cols
            full = list(self.items)
            for _ in range(self.pads):
                pad = xbmcgui.ListItem('', offscreen=True)
                pad.setProperty('dh.pad', '1')
                full.append(pad)
            shown = [x for i in range(0, len(full), self.cols) for x in full[i:i + self.cols][::-1]]
        if not count:
            return
        self.control.addItems(shown)
        self.control.selectItem(self._swap(max(0, keep)))
        self._place(count)

    def _place(self, count):
        """Kodi fills whole places from the left and leaves what is over on the right."""
        if not (self.card and self.width):
            return
        try:
            if self.base is None:
                self.base = (self.control.getX(), self.control.getY())
            if self.kind == 'fixed':            # its cursor stands at the last place, however few items
                count = 1000
            fits = max(1, int((self.width - self.wide) // self.card) + 1)
            used = (min(count, fits) - 1) * self.card + self.wide if self.kind != 'panel' else self.cols * self.card
            self.control.setPosition(int(self.base[0] + max(0, self.width - used)), int(self.base[1]))
        except Exception as exc:
            xbmc.log('[DexHub] right to left rows: %s' % exc, xbmc.LOGDEBUG)

    def selectItem(self, n):
        if 0 <= n < len(self.items):
            self.control.selectItem(self._swap(n))

    def getSelectedPosition(self):
        at = self.control.getSelectedPosition()
        if at < 0 or not self.items:
            return at
        return max(0, min(len(self.items) - 1, self._swap(at)))

    def getSelectedItem(self):
        return self.items[self.getSelectedPosition()] if self.on_pad() else self.control.getSelectedItem()

    def getListItem(self, n):
        return self.control.getListItem(self._swap(n))

    def size(self):
        return max(0, self.control.size() - self.pads)

    def on_pad(self):
        return bool(self.pads and self.items and self._swap(self.control.getSelectedPosition()) >= len(self.items))


def _way(name):
    def go(self, *others):
        return getattr(self.control, name)(*[o.control if isinstance(o, ControlProxy) else o for o in others])
    return go


for _name in ('controlUp', 'controlDown', 'controlLeft', 'controlRight', 'setNavigation'):
    setattr(ControlProxy, _name, _way(_name))


def _places(xml_name, addon_path):
    """{id: (row, fixed or panel, card width, list width, columns, focused card width)} for the sideways lists and the panels of a window's file."""
    found = {}
    try:
        import xml.etree.ElementTree as ET
        root = ET.parse(os.path.join(addon_path, 'resources', 'skins', 'skin.dexhub', 'xml', xml_name)).getroot()
        for c in root.iter('control'):
            kind = c.get('type')
            if kind not in ('list', 'fixedlist', 'panel') or not c.get('id') or c.find('content') is not None:
                continue
            if kind != 'panel' and (c.findtext('orientation') or '').lower() != 'horizontal':
                continue
            layout = c.find('itemlayout')
            try:
                card, width = float(layout.get('width')), float(c.findtext('width'))
                wide = float(c.find('focusedlayout').get('width') or card)
            except (TypeError, ValueError, AttributeError):
                card = width = wide = 0
            cols = max(1, int(width // card)) if card else 1
            if kind == 'panel' and (cols < 2 or (c.findtext('orientation') or 'vertical').lower() != 'vertical'):
                continue
            found[int(c.get('id'))] = ({'list': 'row', 'fixedlist': 'fixed'}.get(kind, kind), card, width, cols, wide)
    except Exception as exc:
        xbmc.log('[DexHub] right to left rows: %s' % exc, xbmc.LOGWARNING)
    return found


class RtlWindow(object):
    """Put first among a window's parents: opened mirrored, its rows and grids run from the right,
    and the window's own code goes on counting from the first item."""
    rtl_on = False

    def __new__(cls, *args, **kwargs):
        self = super(RtlWindow, cls).__new__(cls, *args, **kwargs)
        name = args[0] if args else ''
        self._rtl_rows_of = {}
        self._rtl_places = _places(name, args[1]) if len(args) > 1 and mirrored(name) else {}
        self.rtl_on = mirrored(name)
        own = getattr(cls, 'onAction', None)
        if self.rtl_on and own:
            # on the window itself, never on its class: some builds of Kodi 22 refuse a change to a window's class
            me = weakref.ref(self)

            def on_action(action):
                window = me()
                if window is not None:
                    window._rtl_settle()
                    return own(window, action)
            self.onAction = on_action
        return self

    def getControl(self, cid):
        control = super(RtlWindow, self).getControl(cid)
        if not self.rtl_on:
            return control
        if cid not in self._rtl_places:
            return ControlProxy(control)        # it may be given a row as its neighbour
        if cid not in self._rtl_rows_of:
            self._rtl_rows_of[cid] = RowProxy(control, cid, self._rtl_places[cid])
        return self._rtl_rows_of[cid]

    def setProperty(self, name, value):
        """v5.10.694: an Arabic line that a Latin word opens ("OK يفتح القسم") was laid out from the left, its
        first word at the end: it says its direction itself."""
        if self.rtl_on and isinstance(value, str) and _LATIN_FIRST.match(value):
            value = '[CR]'.join('\u200f' + line if _LATIN_FIRST.match(line) else line for line in value.split('[CR]'))
        super(RtlWindow, self).setProperty(name, value)

    def setFocus(self, control):
        super(RtlWindow, self).setFocus(control.control if isinstance(control, ControlProxy) else control)

    def way(self, action_id):
        """Left and Right as the page means them: 1 = towards the first item, 2 = away from it."""
        return {1: 2, 2: 1}.get(action_id, action_id) if self.rtl_on else action_id

    def side(self, text):
        """A hint that names a side, for the side it is on now."""
        if not self.rtl_on or not isinstance(text, str):
            return text
        other = {'يمين': 'يسار', 'يسار': 'يمين', 'Right': 'Left', 'Left': 'Right', 'right': 'left', 'left': 'right'}
        return re.sub(r'يمين|يسار|\b(?:Right|Left|right|left)\b', lambda m: other[m.group(0)], text)

    def bar(self, cid, width, start=0):
        """A bar drawn in code: as wide as asked, from its own end (the right one, mirrored). start is how far
        from that end it begins (the parts of a shared bar); cid may be (the bar's first part, this part)."""
        first, cid = cid if isinstance(cid, tuple) else (cid, cid)
        control = self.getControl(cid)
        if self.rtl_on:
            edges = self.__dict__.setdefault('_rtl_edges', {})
            if first not in edges:
                one = self.getControl(first)
                edges[first] = one.getX() + one.getWidth()
            control.setPosition(int(edges[first] - start - width), control.getY())
        control.setWidth(int(width))
        return control

    def _rtl_gone(self):
        """The skin was reloaded under the window: its controls are not to be touched."""
        return False

    def _rtl_settle(self):
        """The cursor never rests on a grid's empty places."""
        if self._rtl_gone() or not any(row.pads for row in self._rtl_rows_of.values()):
            return
        try:
            row = self._rtl_rows_of.get(self.getFocusId())
            if row is not None and row.on_pad():
                row.selectItem(len(row.items) - 1)
        except Exception:
            pass
