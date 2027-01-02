# -*- coding: utf-8 -*-
"""v5.10.694: Kodi's own dialogs take a line's direction from its first letter, so an Arabic line a Latin name opens
("TorBox · مربوط", "Debrid: حساباتك") was laid out from the left, its name at the end. Every such line of ours now
says its direction itself: one place for all the add-on's Dialog() calls."""
import re

RLM = '\u200f'
LATIN_FIRST = re.compile('[^A-Za-z\u0600-\u06ff\u200e\u200f]*[A-Za-z].*[\u0600-\u06ff]', re.S)
TAGS = re.compile(r'\[/?(?:B|I|COLOR|UPPERCASE|LOWERCASE|CAPITALIZE|LIGHT)(?: [^\]]*)?\]')
ARABIC = re.compile('[\u0600-\u06ff]')
BREAK = re.compile(r'(\n|\[CR\])')


def line(text):
    return RLM + text if LATIN_FIRST.match(TAGS.sub('', text)) else text


def aright(value):
    """The same text, its lines from the right when they are Arabic; anything else as it is."""
    if isinstance(value, str):
        return ''.join(part if BREAK.fullmatch(part) else line(part) for part in BREAK.split(value)) if value else value
    if isinstance(value, (list, tuple)):
        return type(value)(aright(one) for one in value) if type(value) in (list, tuple) else value
    try:                                  # a ListItem
        label, second = value.getLabel(), value.getLabel2()
        if aright(label) != label:
            value.setLabel(aright(label))
        if aright(second) != second:
            value.setLabel2(aright(second))
    except Exception:
        pass
    return value


def broken(text, width=56):
    """A question's text, its long Arabic lines broken by us: Kodi measures a line before its letters are
    joined, and one it breaks itself came out wider than the box, its first word cut."""
    if not isinstance(text, str) or not ARABIC.search(text):
        return text
    out = []
    for part in text.replace('[CR]', '\n').split('\n'):
        rows = ['']
        for word in part.split(' ') if len(part) > width else [part]:
            if rows[-1] and len(rows[-1]) + len(word) >= width and '[' not in part:
                rows.append(word)
            else:
                rows[-1] += (' ' if rows[-1] else '') + word
        out += rows
    return '\n'.join(out)


def install():
    import xbmcgui
    if getattr(xbmcgui.Dialog, 'dexhub_aright', False):
        return

    class Dialog(xbmcgui.Dialog):
        dexhub_aright = True

    def shown(name, places, words):
        kodi = getattr(xbmcgui.Dialog, name)

        def call(self, *args, **kwargs):
            if name in ('ok', 'yesno', 'yesnocustom'):          # their second word is the question
                args = tuple(broken(a) if i == 1 else a for i, a in enumerate(args))
                if 'message' in kwargs:
                    kwargs['message'] = broken(kwargs['message'])
            args = tuple(aright(a) if i in places else a for i, a in enumerate(args))
            return kodi(self, *args, **{k: aright(v) if k in words else v for k, v in kwargs.items()})
        call.__name__ = name
        return call
    # never what the user typed or a path: an input's default, a browse's start
    for name, places, words in (
            ('select', (0, 1), ('heading', 'list')), ('multiselect', (0, 1), ('heading', 'options')), ('contextmenu', (0,), ('list',)),
            ('yesno', (0, 1, 2, 3), ('heading', 'message', 'nolabel', 'yeslabel')), ('ok', (0, 1), ('heading', 'message')),
            ('yesnocustom', (0, 1, 2, 3, 4), ('heading', 'message', 'customlabel', 'nolabel', 'yeslabel')),
            ('textviewer', (0, 1), ('heading', 'text')), ('notification', (0, 1), ('heading', 'message')),
            ('input', (0,), ('heading',)), ('numeric', (1,), ('heading',)), ('browse', (1,), ('heading',)),
            ('browseSingle', (1,), ('heading',)), ('browseMultiple', (1,), ('heading',))):
        if hasattr(xbmcgui.Dialog, name):
            setattr(Dialog, name, shown(name, places, words))
    xbmcgui.Dialog = Dialog
