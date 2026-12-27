"""Movies and TV Shows get the collections when Nuvio's Home was never pulled and nothing else filled them."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

WINDOW = Path(__file__).resolve().parents[1] / 'resources/lib/homeui/window.py'


def fallback():
    """The fallback block of _candidate_rows as a function of its own names."""
    tree = ast.parse(WINDOW.read_text(encoding='utf-8'))
    func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_candidate_rows')
    block = [n for n in func.body if isinstance(n, ast.If) and 'fallback_collection_entries' in ast.dump(n)]
    assert len(block) == 1
    return compile(ast.Module(body=block, type_ignores=[]), 'window', 'exec')


class Row(object):
    def __init__(self, key, title='', **kw):
        self.key, self.title = key, title
        self.kw = kw


def rows_after(media, has_nuvio, keys):
    asked = []

    def tiles(entry, set_id, wrap=None, gif_enabled=True, media_filter=''):
        asked.append(media_filter)
        return ['t'] if media_filter in ('', entry['m']) else []
    R = NS(Row=Row, dominant_shape=lambda t, d: d, folder_tiles=tiles,
           fallback_collection_entries=lambda: [('s', {'id': 'A', 'name': 'a', 'm': 'series'}), ('s', {'id': 'B', 'name': 'b', 'm': 'movie'})])
    rows = [Row(k) for k in keys]
    exec(fallback(), dict(R=R, rows=rows, media=media, has_nuvio=has_nuvio, wrap=None, self=NS(gif_on=False),
                          media_filter=media if media in ('movie', 'series') else ''))
    return [r.key for r in rows][len(keys):]


class MediaPageRows(unittest.TestCase):
    def test_empty_series_and_movie_pages_get_their_collections(self):
        self.assertEqual(rows_after('series', False, ['continue', 'nextup', 'recent_shows']), ['col:A'])
        self.assertEqual(rows_after('movie', False, ['continue']), ['col:B'])

    def test_a_page_with_catalogs_stays_as_it_is(self):
        self.assertEqual(rows_after('series', False, ['continue', 'cat:betterposters:series:x']), [])
        self.assertEqual(rows_after('movie', False, ['col:mine']), [])

    def test_nuvio_home_stays_as_the_user_arranged_it(self):
        for media in ('all', 'movie', 'series'):
            self.assertEqual(rows_after(media, True, ['continue']), [])

    def test_home_as_before(self):
        self.assertEqual(rows_after('all', False, ['continue', 'cat:x']), ['col:A', 'col:B'])


if __name__ == '__main__':
    unittest.main()
