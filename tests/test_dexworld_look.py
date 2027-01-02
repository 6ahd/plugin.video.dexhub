# -*- coding: utf-8 -*-
"""DexWorld's parts: each of the site's lists has a place, and a card is drawn by what its list is about."""
import importlib.util
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('dexworld_look', os.path.join(ROOT, 'resources', 'lib', 'homeui', 'dexworld_look.py'))
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


def block(name, cat, **more):
    return dict({'id': 'b:' + name, 'kind': 'block', 'cats': [cat], 'title': name}, **more)


def kit(name, *members, **more):
    return dict({'id': 'k:' + name, 'kind': 'kit', 'cats': ['collection'], 'main': True, 'title': name, 'members': [{'id': 'b:' + one, 'title': one} for one in members]}, **more)


SITE = {'rows': [
    kit('dexhub-now', 'now-trend'), kit('platforms', 'dexworld-netflix-series'), kit('actors', 'dxk-actor-31'), kit('moods', 'dxk-mood-epic'),
    block('dexworld-gulf-series', 'arabic'), block('dexworld-netflix-series', 'streaming'), block('dx-m-netflix-top-10-shows', 'streaming', style='ranked'),
    block('dexworld-trending-movies', 'world', main=True), block('something-new', 'other', main=True), block('dexworld-anime', 'anime')]}


class Look(unittest.TestCase):
    def test_what_a_list_is_about(self):
        self.assertEqual(L.subject('b:dxk-actor-6193'), ('person', '6193'))
        self.assertEqual(L.subject('b:dxk-studio-174'), ('company', '174'))
        self.assertEqual(L.subject('b:dxk-net-88'), ('network', '88'))
        self.assertEqual(L.subject('b:dexworld-90s-movies'), ('decade', '1990'))
        self.assertEqual(L.subject('b:dxk-decade-2010s'), ('decade', '2010'))
        self.assertEqual(L.subject('b:dxk-world-japan'), ('country', 'JP'))
        self.assertEqual(L.subject('b:dexworld-hbo-series', 'https://image.tmdb.org/t/p/w300/a.png')[0], 'brand')
        self.assertEqual(L.subject('b:dexhub-fel7', 'https://blocks.dexworld.cc/covers/x.png')[0], 'list')
        self.assertEqual(L.subject(None), ('list', ''))

    def test_every_list_has_a_place(self):
        parts = L.halls(SITE)
        self.assertEqual([one['id'] for one in parts], ['now', 'arabic', 'platforms', 'top10', 'world', 'asia', 'stars', 'moods'])
        under = [row['id'] for row in L.under(SITE, parts)]
        self.assertIn('b:something-new', under)                 # no part holds it: it is a row of the page
        self.assertNotIn('k:dexhub-now', under)                 # a door's very self is not there twice
        held = set(row['id'] for part in parts for row in part['rows']) | set(under)
        self.assertEqual(set(row['id'] for row in SITE['rows']) - held, {'k:dexhub-now'})

    def test_a_logo_for_a_dark_ground(self):
        self.assertEqual(L.light('https://image.tmdb.org/t/p/w300/a.png'), 'https://image.tmdb.org/t/p/w300_filter(negate,000,666)/a.png')
        self.assertEqual(L.light('https://image.tmdb.org/t/p/w300/a.svg'), '')
        self.assertEqual(L.light(None), '')

    def test_signs_and_windows_are_there(self):
        for hall in L.HALLS:
            self.assertTrue(os.path.exists(os.path.join(ROOT, 'resources', 'media', 'discover', 's_%s.png' % hall[1])), hall[1])
        for name in ('skin.dexhub/xml/dexhub_blocks.xml', 'skin.dexhub/xml/dexhub_blocks_rtl.xml', 'Default/1080i/dexhub_blocks.xml'):
            text = open(os.path.join(ROOT, 'resources', 'skins', name), encoding='utf-8').read()
            for cid in (120, 121, 300, 500, 524, 612, 724, 910):
                self.assertIn(' id="%d"' % cid, text, name)
            for picture in set(re.findall(r'plugin\.video\.dexhub/(resources/media/[\w/.-]+\.png)', text)):
                self.assertTrue(os.path.exists(os.path.join(ROOT, picture)), picture)

    def test_the_page_ends_its_threads(self):
        """DexWorld takes its closing from Discover's page; both loops of the page wait for that word."""
        here = os.path.join(ROOT, 'resources', 'lib', 'homeui')
        page = open(os.path.join(here, 'dexworld_page.py'), encoding='utf-8').read()
        for name in ('close_window', 'on_cover', 'on_uncover', 'on_close'):
            self.assertIn('    %s = DiscoverWindow.%s\n' % (name, name), page)
        discover = open(os.path.join(here, 'discover_page.py'), encoding='utf-8').read()
        for name in ('close_window', 'on_close'):
            body = discover.split('    def %s(self)' % name, 1)[1].split('\n    def ', 1)[0]
            self.assertIn('self._closing = True', body, name)
        self.assertEqual(page.count('while not self._closing:'), 2)


if __name__ == '__main__':
    unittest.main()
