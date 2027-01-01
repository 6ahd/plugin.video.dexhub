import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resources', 'lib'))

import silo_social


class Membership(unittest.TestCase):
    def sent(self, kind, included):
        client = silo_social.Client.__new__(silo_social.Client)
        calls = []
        client.api = lambda path, **kw: calls.append((kw['method'], path))
        client.membership(kind, 'a/b', included)
        return calls[0]

    def test_v2_methods(self):
        self.assertEqual(self.sent('watched', True), ('POST', 'watched/a%2Fb'))
        for kind in ('watchlist', 'favorites'):
            self.assertEqual(self.sent(kind, True), ('PUT', kind + '/a%2Fb'))
        for kind in ('watchlist', 'favorites', 'watched'):
            self.assertEqual(self.sent(kind, False), ('DELETE', kind + '/a%2Fb'))


if __name__ == '__main__':
    unittest.main()
