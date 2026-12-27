"""A playlist only the linked YouTube account can see (its mixes, liked videos) opens with the account."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

FEED = Path(__file__).resolve().parents[1] / 'resources/lib/youtube_feed.py'
NAMES = ('playlist', '_account_playlist', '_walk')


def feed(**env):
    tree = ast.parse(FEED.read_text(encoding='utf-8'))
    scope = dict(env)
    exec(compile(ast.Module(body=[n for n in tree.body if getattr(n, 'name', '') in NAMES], type_ignores=[]), 'feed', 'exec'), scope)
    return NS(**scope)


def page(ids, more=''):
    return {'playlistVideoListRenderer': {'contents': [{'tileRenderer': i} for i in ids],
                                          'continuations': [{'nextContinuationData': {'continuation': more}}] if more else []}}


class AccountPlaylists(unittest.TestCase):
    def setUp(self):
        self.public, self.account = [], []

    def feed(self, linked=True, public=(), pages=None, mix=()):
        pages = pages or {'': page(['a', 'b'], 'two'), 'two': page(['b', 'c'])}

        def ask(_endpoint, body):
            self.public.append(body)
            if public is None:
                raise OSError('400')
            return list(public)

        def tv(browse, token=''):
            self.account.append((browse, token))
            return pages[token]
        return feed(linked=lambda: linked, _ask=ask, _tv_ask=tv, _tile=lambda t: {'kind': 'video', 'id': t}, _log=lambda s: None,
                    items_of=lambda a: [{'kind': 'video', 'id': i} for i in a], _mix_videos=lambda p: [{'kind': 'video', 'id': i} for i in mix],
                    _kept=lambda key, make: make())

    def ids(self, f, name):
        return [i['id'] for i in f.playlist(name)]

    def test_my_mix_is_asked_with_the_account_page_after_page(self):
        self.assertEqual(self.ids(self.feed(), 'RDTMAK5uy_x'), ['a', 'b', 'c'])
        self.assertEqual(self.account, [('VLRDTMAK5uy_x', ''), ('VLRDTMAK5uy_x', 'two')])
        self.assertEqual(self.public, [])

    def test_public_list_does_not_use_the_account(self):
        self.assertEqual(self.ids(self.feed(public=['p']), 'PLx'), ['p'])
        self.assertEqual(self.account, [])

    def test_private_list_falls_back_to_the_account(self):
        self.assertEqual(self.ids(self.feed(public=None), 'PLprivate'), ['a', 'b', 'c'])
        self.assertEqual(self.ids(self.feed(public=[]), 'PLprivate'), ['a', 'b', 'c'])

    def test_public_mix_as_before(self):
        self.assertEqual(self.ids(self.feed(mix=['m']), 'RDabcdefghijk'), ['m'])
        self.assertEqual(self.account, [])

    def test_unlinked_is_empty_and_quiet(self):
        self.assertEqual(self.ids(self.feed(linked=False), 'RDTMAK5uy_x'), [])
        self.assertEqual(self.account, [])


if __name__ == '__main__':
    unittest.main()
