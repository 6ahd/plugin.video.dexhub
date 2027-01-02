# -*- coding: utf-8 -*-
"""The settings centre (homeui/control.py): its tabs lose no entry, every choice has a name, every word an English
line; and the lines we break ourselves (discover_feed.py)."""
import os
import re
import subprocess
import sys
import textwrap
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
HEAD = '''
import sys, types, re
from unittest import mock
sys.path.insert(0, '.')
for m in ('xbmc', 'xbmcaddon', 'xbmcplugin', 'xbmcvfs'):
    sys.modules[m] = mock.MagicMock()
g = types.ModuleType('xbmcgui')
class W(object):
    def __init__(self, *a, **k): pass
g.WindowXMLDialog = g.WindowXML = g.Dialog = g.ListItem = W
g.Window = mock.MagicMock()
sys.modules['xbmcgui'] = g
'''


def alone(code):
    """In a Python of its own: the stubs here are not for the other tests."""
    done = subprocess.run([sys.executable, '-B', '-c', HEAD + textwrap.dedent(code)], cwd=ROOT, capture_output=True, text=True, timeout=60)
    return done.returncode, (done.stdout + done.stderr)[-1500:]


class Centre(unittest.TestCase):
    def test_tabs_hold_every_entry_once(self):
        code, said = alone('''
            import resources.lib.homeui.control as C
            for basic in (False, True):
                for sid, _i, _t, _l, entries in C.sections(basic=basic):
                    held = [e[0] for _n, rows in C.groups(sid, entries) for e in rows]
                    assert sorted(held) == sorted(e[0] for e in entries), (sid, set(e[0] for e in entries) ^ set(held))
        ''')
        self.assertEqual(code, 0, said)

    def test_every_entry_has_someone_to_open_it(self):
        """An 'open' entry closes the centre for a page: one nobody opens left the viewer at the Home."""
        code, said = alone('''
            import resources.lib.homeui.control as C
            text = open('resources/lib/skinui/actions.py', encoding='utf-8').read()
            lost = set()
            for basic in (False, True):
                for sid, _i, _t, _l, entries in C.sections(basic=basic):
                    for e in entries:
                        if e[1] == 'open' and e[0] not in C.ROUTES and e[0] not in C.OVER_ENTRIES and not e[0].startswith('category_') and "'%s'" % e[0] not in text:
                            lost.add(e[0])
            assert not lost, lost
        ''')
        self.assertEqual(code, 0, said)

    def test_numbers_in_order(self):
        code, said = alone('''
            import resources.lib.homeui.control as C
            values = [v for v, _l in C.in_order((('60', '60'), ('5', '5'), ('120', '120')))]
            assert values == ['5', '60', '120'], values
            words = (('b', 'ب'), ('a', 'أ'))
            assert tuple(C.in_order(words)) == words
        ''')
        self.assertEqual(code, 0, said)

    def test_every_choice_is_named(self):
        code, said = alone('''
            import resources.lib.ui_preferences as U, resources.lib.menu_taxonomy as M
            for key, one in U.OPTIONS.items():
                for value in one[1] or ():
                    if re.search('[a-z]', value) and not re.match(r'[0-9]+p$', value):
                        assert M.value_label(key, value, True) != value, (key, value)
        ''')
        self.assertEqual(code, 0, said)

    def test_lines(self):
        code, said = alone('''
            import resources.lib.discover_feed as F
            out = F.lines('كلمة طويلة ' * 40).split('\\n')
            assert len(out) == 3 and all(len(x) <= 74 for x in out) and out[-1].endswith('…'), out
            assert all(x.startswith(F.RLM) for x in out)
            assert F.lines('A short story. ') == 'A short story.'
            assert len(F.lines('word ' * 200)) <= 217
        ''')
        self.assertEqual(code, 0, said)


if __name__ == '__main__':
    unittest.main()
