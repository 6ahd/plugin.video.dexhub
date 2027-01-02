# -*- coding: utf-8 -*-
"""dialog_direction.py: an Arabic line a Latin name opens says its direction; nothing else changes."""
import importlib
import sys
import types
import unittest
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))


class Direction(unittest.TestCase):
    def setUp(self):
        self.asked = asked = []

        class Dialog(object):
            def select(self, heading, list, autoclose=0, preselect=-1, useDetails=False):
                asked.append((heading, list, preselect))
                return 1

            def input(self, heading, defaultt='', type=0):
                asked.append((heading, defaultt))
                return defaultt
        self.old = sys.modules.get('xbmcgui')
        sys.modules['xbmcgui'] = types.SimpleNamespace(Dialog=Dialog)
        self.D = importlib.import_module('resources.lib.dialog_direction')

    def tearDown(self):
        if self.old is not None:
            sys.modules['xbmcgui'] = self.old
        else:
            sys.modules.pop('xbmcgui')

    def test_lines(self):
        a, R = self.D.aright, self.D.RLM
        self.assertEqual(a('TorBox · مربوط'), R + 'TorBox · مربوط')
        self.assertEqual(a('[B]Fanart.tv[/B] والشعار'), R + '[B]Fanart.tv[/B] والشعار')
        for same in ('مربوط TorBox', 'TorBox', '', None, 7, '[COLOR FFAABBCC]نص[/COLOR]', R + 'TorBox مربوط'):
            self.assertEqual(a(same), same)
        self.assertEqual(a('سطر\nOK يفتح[CR]Back'), 'سطر\n' + R + 'OK يفتح[CR]Back')

    def test_broken(self):
        b = self.D.broken
        long = 'كلمة ' * 30
        self.assertTrue(all(len(x) <= 56 for x in b(long.strip()).split('\n')))
        self.assertEqual(b(long.strip()).replace('\n', ' '), long.strip())
        for same in ('قصير', 'Long english ' * 20, 'سطر\nسطر', None):
            self.assertEqual(b(same), same)

    def test_dialog(self):
        import xbmcgui
        self.D.install()
        self.D.install()
        self.assertEqual(xbmcgui.Dialog().select('Debrid: حساباتك', ['A', 'B مربوط'], preselect=1), 1)
        self.assertEqual(self.asked[-1], (self.D.RLM + 'Debrid: حساباتك', ['A', self.D.RLM + 'B مربوط'], 1))
        # what is typed is never touched
        self.assertEqual(xbmcgui.Dialog().input('TMDb مفتاح', 'x ي'), 'x ي')


if __name__ == '__main__':
    unittest.main()
