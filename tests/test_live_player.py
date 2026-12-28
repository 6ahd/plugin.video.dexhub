"""The live channel's player: its starts again, an Xtream address's other form, its keys (homeui/live_player.py, keymap.py)."""
import ast
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'resources/lib/homeui'


def pieces(name, wanted, **space):
    """Some functions, classes and constants of a module, without Kodi."""
    tree = ast.parse((LIB / name).read_text(encoding='utf-8'))
    def named(node):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            return node.name in wanted
        return isinstance(node, ast.Assign) and any(getattr(t, 'id', '') in wanted for t in node.targets)
    space.setdefault('re', re)
    exec(compile(ast.Module(body=[n for n in tree.body if named(n)], type_ignores=[]), name, 'exec'), space)
    return space


P = pieces('live_player.py', {'other_form', 'initials', 'Recovery', 'RETRIES', 'HEALTHY', 'DELAYS', 'BAR_W'})


class LivePlayer(unittest.TestCase):
    def test_other_form_of_an_xtream_address(self):
        other = P['other_form']
        self.assertEqual(other('http://a.b:80/live/u/p/7.ts|User-Agent=x'), 'http://a.b:80/live/u/p/7.m3u8|User-Agent=x')
        self.assertEqual(other('http://a.b/live/u/p/7.m3u8'), 'http://a.b/live/u/p/7.ts')
        for plain in ('http://a.b/stream/index.m3u8', 'http://a.b/live/u/p/7', '', None):
            self.assertEqual(other(plain), '')

    def test_three_starts_given_back_after_two_good_minutes(self):
        r = P['Recovery']()
        r.playing(10.0)
        self.assertEqual([r.again() for _ in range(4)], [0.3, 2.0, 5.0, None])
        r.playing(100.0)
        r.playing(150.0)
        self.assertIsNone(r.again())
        r.playing(200.0)
        r.playing(321.0)
        self.assertEqual(r.again(), 0.3)

    def test_initials_without_the_article(self):
        self.assertEqual([P['initials'](t) for t in ('الجزيرة', 'beIN 1', 'ال', None)], ['جز', 'be', 'ال', ''])

    def test_the_keys_are_for_the_full_screen_player_only(self):
        root = ET.fromstring(pieces('keymap.py', {'_live_content'})['_live_content']())
        self.assertEqual([n.tag for n in root], ['FullscreenVideo'])
        keys = {n.tag: n.text for n in root.find('FullscreenVideo/remote')}
        self.assertEqual(keys['up'], 'SetProperty(dhl.key,up,home)')
        self.assertEqual((keys['left'], keys['right']), ('SetProperty(dhl.key,left,home)', 'SetProperty(dhl.key,right,home)'))
        self.assertNotIn('back', keys)
        self.assertNotIn('select', keys)

    def test_the_windows_match_the_code(self):
        for path in sorted((ROOT / 'resources/skins').glob('*/*/dexhub_live_player*.xml')):
            root = ET.parse(path).getroot()
            ids = {n.get('id') for n in root.iter('control')}
            self.assertLessEqual({'9', '310', '500', '501'}, ids, path)
            self.assertIn('<width>%d</width>' % P['BAR_W'], path.read_text(encoding='utf-8'))
        self.assertEqual(len(list((ROOT / 'resources/skins').glob('*/*/dexhub_live_player*.xml'))), 12)


class Library(unittest.TestCase):
    """The search in a source's films, and the three buttons over its categories (tools/live_tabs.py)."""
    def test_search_takes_every_word_and_puts_the_beginning_first(self):
        fold = pieces('guide.py', {'fold', '_AR_FOLD', '_MARKS'})['fold']
        match = pieces('vod.py', {'matching'})['matching']
        films = [{'name': n} for n in ('The Dark Knight', 'Dark City', 'أحلام', 'Knight and Day')] + [{'title': 'Dark'}]
        names = lambda q: [m.get('name') or m.get('title') for m in match(films, q, fold)]
        self.assertEqual(names('dark'), ['Dark City', 'Dark', 'The Dark Knight'])
        self.assertEqual(names('knight dark'), ['The Dark Knight'])
        self.assertEqual(names('احلام'), ['أحلام'])
        self.assertEqual(names('  '), [])

    def test_tabs_in_every_copy_of_the_page(self):
        files = [f for f in (ROOT / 'resources/skins').glob('*/*/dexhub_live*.xml') if 'live_player' not in f.name]
        self.assertEqual(len(files), 24)
        for f in files:
            controls = {c.get('id'): c for c in ET.parse(f).getroot().iter('control') if c.get('id')}
            for cid in ('331', '332', '333'):
                self.assertEqual(controls[cid].findtext('ondown'), '320', f)
            self.assertEqual([e.text for e in controls['320'].findall('onup')], ['331', '332', '333', '310'], f)
            self.assertEqual([e.text for e in controls['310'].findall('ondown')], ['331', '332', '333', '320'], f)


if __name__ == '__main__':
    unittest.main()
