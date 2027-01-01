import importlib.util
import os
import unittest

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resources', 'lib')


def load(name):
    spec = importlib.util.spec_from_file_location('dh_' + name, os.path.join(ROOT, name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


merge, state = load('continue_nextup').merge, load('nextup_state')
DONE = {'canonical_id': 'tt1', 'media_type': 'series', 'season': 1, 'episode': 3, 'percent': 100, 'event_type': 'watched',
        'updated_at': 1000}
NEXT = {'canonical_id': 'tt1', 'media_type': 'series', 'season': 1, 'episode': 4}


def keys(row):
    return {row['canonical_id']}


class NextAfterMark(unittest.TestCase):
    def test_trakts_clock_a_few_seconds_off(self):
        done = state.Snapshot([DONE]).done_at(NEXT)
        rows = merge([], [dict(NEXT, last_watched_at=996, done_at=done)], [DONE], keys)
        self.assertEqual([(r['episode'], r['updated_at']) for r in rows], [(4, 1000)])

    def test_a_removed_series_stays_away(self):
        self.assertEqual(merge([], [dict(NEXT, last_watched_at=996, done_at=1000)], [], keys), [])
        self.assertEqual(merge([], [dict(NEXT, last_watched_at=996, done_at=1000)], [dict(DONE, updated_at=500)], keys), [])

    def test_an_old_half_way_episode_does_not_hide_it(self):
        old = {'canonical_id': 'tt1', 'season': 1, 'episode': 1, 'percent': 60}
        for at, shown in ((900, True), (900000000000000, False), (1100, False), ('1970-01-01T00:10:00Z', True), ('?', False)):
            rows = merge([dict(old, updated_at=at)], [dict(NEXT, last_watched_at=1000, done_at=1000)], [DONE], keys)
            self.assertEqual([r['episode'] for r in rows], [1, 4] if shown else [1], at)

    def test_never_finished_here(self):
        self.assertEqual(state.Snapshot([]).done_at(NEXT), 0)
        self.assertEqual(merge([], [dict(NEXT, last_watched_at=996, done_at=0)], [], keys), [])


if __name__ == '__main__':
    unittest.main()
