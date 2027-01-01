"""The world map: every country has its pictures and can be walked to; the questions asked of TMDb."""
import datetime
import json
import sys
import types
import unittest
from pathlib import Path
from test_interface_regressions import functions, LIB

WORLD = LIB.parent / 'media' / 'world'
DATA = json.loads((WORLD / 'countries.json').read_text(encoding='utf-8'))
import json as _json, math, os, time


class WorldMap(unittest.TestCase):
    def setUp(self):
        import ast
        tree = ast.parse((LIB / 'homeui/world_page.py').read_text(encoding='utf-8'))
        keep = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.Assign)) and getattr(n, 'name', '') != 'WorldWindow']
        self.m = types.SimpleNamespace()
        space = {'json': _json, 'math': math, 'os': os, 'time': time, 'xbmc': types.SimpleNamespace(LOGINFO=1)}
        exec(compile(ast.Module(keep, []), 'world_page', 'exec'), space)
        self.space, self.world = space, space['World'](str(WORLD))

    def test_pictures(self):
        for country in DATA['countries']:
            self.assertTrue((WORLD / ('lit_%s.png' % country['c'])).exists(), country['c'])
            self.assertTrue(country['ar'] and country['en'])
        self.assertEqual(len(list(WORLD.glob('tile_*.jpg'))), DATA['rows'] * DATA['cols'])

    def test_every_country_once_on_the_line(self):
        for home in ('SA', 'US', 'XX'):
            line = self.world.line(home)
            self.assertEqual(sorted(line), sorted(c['c'] for c in DATA['countries']))
        self.assertEqual(self.world.line('SA')[0], 'SA')

    def test_a_flight_cut_short_goes_on_from_where_it_is(self):
        flight = self.space['Flight']()
        flight.go((1.0, 0.0, 0.0), still=True)
        flight.go((2.0, 100.0, 100.0)); flight.began -= 0.23
        old = flight.go((1.0, 0.0, 0.0))
        self.assertTrue(1.5 < old[0] < 2.0 and 50 < old[1] < 100, old)

    def test_names_do_not_meet(self):
        for code in ('SA', 'FR', 'US', 'QA'):
            c = self.world.by[code]; size = c['s']
            found = self.space['names_around'](self.world, code, size, 960 - c['x'] * size, 459 - c['y'] * size, lambda x: x['ar'])
            self.assertTrue(len(found) <= 24)
            for i, a in enumerate(found):
                for b in found[:i]:
                    self.assertFalse(abs(a[2] - b[2]) < 30 and abs(a[1] - b[1]) < (len(a[0]) + len(b[0])) * 5, (a, b))

    def test_questions(self):
        m = functions('world_feed.py', ['params', 'told'], NOT_SERIES='1', datetime=datetime, english=lambda: True)
        fresh = m.params('SA', 'fresh', True, today=datetime.date(2027, 1, 2))
        self.assertEqual((fresh['with_origin_country'], fresh['first_air_date.gte'], fresh['first_air_date.lte']), ('SA', '2026-01-02', '2027-01-02'))
        self.assertEqual(m.params('KR', 'best', False, 30)['vote_count.gte'], 30)
        self.assertEqual((m.told(1243), m.told(30000)), ('1,243', 'over 20,000'))


if __name__ == '__main__':
    unittest.main()
