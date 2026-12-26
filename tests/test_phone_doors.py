# -*- coding: utf-8 -*-
"""Which phones may use the phone remote (phone_doors.py)."""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('phone_doors', os.path.join(HERE, '../resources/lib/phone_doors.py'))
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)
IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15'


class Doors(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, 'phone_remote.json')
        with open(self.path, 'w') as handle:
            json.dump({'token': 't' * 24}, handle)
        self.t, self.tv = 1e9, []
        self.doors = D.Doors(self.path, now=lambda: self.t)

    def saved(self):
        with open(self.path) as handle:
            return json.load(handle)

    def test_a_phone_comes_in_and_is_forgotten(self):
        one, two = self.doors.let_in(IPHONE), self.doors.let_in('')
        self.assertTrue(self.doors.known(one) and self.doors.known(two))
        self.assertFalse(self.doors.known('') or self.doors.known(None) or self.doors.known('x') or self.doors.known('خ'))
        self.assertEqual(self.saved()['token'], 't' * 24)
        self.assertNotIn(one, json.dumps(self.saved()))
        # forgotten by another part of Dex Hub, through the file
        D.Doors(self.path).forget(D.hashed(one))
        self.assertEqual((self.doors.known(one), self.doors.known(two)), (False, True))
        self.doors.forget()
        self.assertFalse(self.doors.known(two))

    def test_the_number(self):
        self.assertTrue(self.doors.ask(self.tv.append))
        self.assertTrue(self.doors.ask(self.tv.append))
        self.assertEqual(len(self.tv), 1)                   # not twice in a row on the TV
        self.t += 30
        self.doors.ask(self.tv.append)
        self.assertEqual(self.tv, [self.tv[0]] * 2)
        self.t += D.CODE_SECONDS - 10                       # shown again: its whole time again
        mark = self.doors.answer(self.tv[0], IPHONE)
        self.assertTrue(self.doors.known(mark))
        self.assertIsNone(self.doors.answer(self.tv[0], IPHONE))     # one phone for one number

    def test_the_number_ends(self):
        self.assertIsNone(self.doors.answer('0000', ''))
        self.doors.ask(self.tv.append)
        self.t += D.CODE_SECONDS
        self.assertIsNone(self.doors.answer(self.tv[0], ''))

    def test_wrong_numbers_rest_the_door(self):
        self.doors.ask(self.tv.append)
        wrong = '1111' if self.tv[0] != '1111' else '2222'
        for _ in range(D.TRIES):
            self.assertIsNone(self.doors.answer(wrong, ''))
        self.assertIsNone(self.doors.answer(self.tv[0], ''))
        self.assertFalse(self.doors.ask(self.tv.append))
        self.t += D.REST_SECONDS
        self.assertTrue(self.doors.ask(self.tv.append))

    def test_the_key_of_the_qr(self):
        first = self.doors.key()
        self.assertTrue(self.doors.good_key(first))
        self.assertFalse(self.doors.good_key('') or self.doors.good_key(None) or self.doors.good_key('x'))
        self.t += D.KEY_SECONDS
        self.assertNotEqual(self.doors.key(), first)
        self.assertTrue(self.doors.good_key(first))
        self.t += D.KEY_SECONDS
        self.assertFalse(self.doors.good_key(first))

    def test_most_phones(self):
        marks = []
        for _ in range(D.MOST + 2):
            self.t += 1
            marks.append(self.doors.let_in(''))
        self.assertEqual(len(self.doors.phones()), D.MOST)
        self.assertFalse(self.doors.known(marks[0]))

    def test_names_and_cookies(self):
        self.assertEqual(D.kind(IPHONE), 'iPhone')
        self.assertEqual(D.kind('Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit'), 'SM-S918B')
        self.assertEqual(D.kind('Mozilla/5.0 (Linux; Android 10; K) AppleWebKit'), 'Android')
        self.assertEqual(D.cookie('a=b; dexphone=mark-1; c'), 'mark-1')
        self.assertEqual(D.cookie(None), '')


if __name__ == '__main__':
    unittest.main()
