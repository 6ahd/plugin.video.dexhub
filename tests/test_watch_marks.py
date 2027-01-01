import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resources', 'lib'))
for name in ('xbmc',):
    if name not in sys.modules:
        sys.modules[name] = type(sys)(name)

import floppy_watched
import watch_marks


class Marks(unittest.TestCase):
    def test_ids(self):
        self.assertEqual(watch_marks.ids_of('tt0944947:2:3', tmdb='1399'), {'imdb_id': 'tt0944947', 'tmdb_id': '1399'})
        self.assertEqual(watch_marks.ids_of('tmdb:tv:1399'), {'tmdb_id': '1399'})
        self.assertEqual(watch_marks.ids_of('silo:abc'), {})

    def test_floppy_body(self):
        ids = {'imdb_id': 'tt0944947', 'tmdb_id': '1399'}
        on = floppy_watched.body(True, True, ids, 'Show', 'Ep', 2, 3, 0)
        off = floppy_watched.body(False, True, ids, 'Show', 'Ep', 2, 3, 0)
        self.assertEqual((on['action'], on['completed'], off['action'], 'completed' in off), ('stop', True, 'unwatch', False))
        self.assertEqual((off['series_title'], off['season_number'], off['episode_number']), ('Show', 2, 3))
        self.assertNotEqual(on['client_event_id'], off['client_event_id'])
        self.assertIsNone(floppy_watched.body(True, False, {}, 'Film'))


if __name__ == '__main__':
    unittest.main()
