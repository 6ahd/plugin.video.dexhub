# -*- coding: utf-8 -*-
"""The phone remote's library (v5.10.676): the Home rows as the TV last drew them.

Read from the rows' own caches, so asking for them loads nothing and calls no
server. The phone gets titles and short marks only: an item's address (it can hold
a server's token) and its picture's address stay here, behind the mark."""
import hashlib
import os
import threading
from collections import OrderedDict
from urllib.parse import quote_plus

ROWS, ITEMS, KEEP = 10, 14, 4000
FONTS = {'400': 'regular', '600': 'semibold', '700': 'bold'}
_lock = threading.Lock()
_known = OrderedDict()          # mark -> (builtin, picture)


def _click(item):
    """What OK on the item's card runs, or ''."""
    from .skinui import items as SI
    from .skinui import widgetclick as W
    props = item.get('props') or {}
    click, path = props.get('dhs.click') or '', item.get('path') or ''
    if click == 'info':
        target = SI.title_target(props.get('dhs.q') or '') or path
    elif click == 'grid' and props.get('dhs.fold'):
        target = props['dhs.fold']
    else:
        target = props.get('dhs.target') or path
    target = str(target or '').replace('"', '%22')
    if not target or target.startswith(W.FAVOURITES):
        return ''
    if click == 'grid' and not props.get('dhs.fold'):
        return 'ActivateWindow(Videos,"%s",return)' % target
    if target.startswith('plugin://'):
        return 'RunPlugin("%s")' % target
    return 'PlayMedia("%s")' % target


def _mark(builtin, picture):
    mark = hashlib.sha256(('%s\n%s' % (builtin, picture)).encode('utf-8')).hexdigest()[:16]
    with _lock:
        _known[mark] = (builtin, picture)
        _known.move_to_end(mark)
        while len(_known) > KEEP:
            _known.popitem(last=False)
    return mark


def _item(item, tall):
    props, art = item.get('props') or {}, item.get('art') or {}
    if props.get('kind') in ('more', 'collage'):
        return None
    builtin = _click(item)
    label = str(item.get('label') or props.get('title') or '').strip()
    if not builtin or not label:
        return None
    order = ('poster', 'thumb', 'landscape', 'fanart') if tall else ('landscape', 'thumb', 'fanart', 'poster')
    picture = next((str(art[name]) for name in order if art.get(name)), '')
    try:
        done = min(100, max(0, int(float(item.get('progress') or 0))))
    except (TypeError, ValueError):
        done = 0
    return {'i': _mark(builtin, picture), 't': label[:120], 's': str(props.get('subtitle') or '')[:120],
            'p': done, 'art': bool(picture)}


def rows(tab='all'):
    from .skinui import common as C
    spec = C.read_json(C.spec_file(tab), {}) or {}
    out = []
    # what is being watched comes first on the phone, wherever the TV has it
    for row in sorted(spec.get('rows') or [], key=lambda r: not r.get('progress')):
        if len(out) >= ROWS:
            break
        data = C.read_row(C.row_file(tab, row.get('id'))) or {}
        tall = (data.get('shape') or row.get('shape')) == 'poster'
        items = [x for x in (_item(i, tall) for i in (data.get('items') or [])[:ITEMS]) if x]
        if items:
            out.append({'t': str(row.get('title') or '')[:80], 'tall': tall, 'items': items})
    return out


def builtin(mark):
    with _lock:
        return (_known.get(str(mark or '')) or ('', ''))[0]


def picture(mark):
    with _lock:
        return (_known.get(str(mark or '')) or ('', ''))[1]


def search(words):
    words = ' '.join(str(words or '').split())[:120]
    if not words:
        return ''
    return 'RunPlugin("plugin://plugin.video.dexhub/?action=home_search&query=%s")' % quote_plus(words)


def font(weight):
    """The skin's Arabic letters, for a page that looks the same on every phone."""
    import xbmcvfs
    name = FONTS.get(str(weight or ''))
    path = xbmcvfs.translatePath('special://home/addons/skin.dexhub/fonts/ui_ibm_plex_sans_arabic_%s.ttf' % name) if name else ''
    if not path or not os.path.isfile(path):
        return None, ''
    with open(path, 'rb') as handle:
        return handle.read(), 'font/ttf'
