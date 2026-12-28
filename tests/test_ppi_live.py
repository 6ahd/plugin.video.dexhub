# -*- coding: utf-8 -*-
"""The player info page's moving parts (skinui/ppi_live.py), outside Kodi."""
import os
import shutil
import sys
import tempfile
import time
import types
import unittest

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resources', 'lib')
for _name, _path in (('ppi_t', ROOT), ('ppi_t.skinui', os.path.join(ROOT, 'skinui'))):
    if _name not in sys.modules:
        _mod = types.ModuleType(_name)
        _mod.__path__ = [_path]
        sys.modules[_name] = _mod
from ppi_t.skinui import ppi_live  # noqa: E402


class Refused(unittest.TestCase):
    def test_what_is_never_read_twice(self):
        for url in ('http://host:80/movie/user/pass/12.mkv', 'http://host/series/u/p/9.mp4?x=1', 'pvr://channels/1.pvr',
                    'http://127.0.0.1:1/a/manifest.mpd', 'https://host/x.m3u8|User-Agent=a', 'plugin://x/?a=1', ''):
            self.assertTrue(ppi_live.refused(url, 5000), url)
        self.assertTrue(ppi_live.refused('https://host/a.mkv', 0))

    def test_a_film_is_read(self):
        for url in ('https://host/a/b/film.mkv', '/storage/videos/a.mkv', 'smb://nas/movies/a.mkv'):
            self.assertEqual(ppi_live.refused(url, 5000), '', url)


class Levels(unittest.TestCase):
    def lines(self, start, values):
        out = []
        for n, row in enumerate(values):
            out.append('frame:%d    pts:%d   pts_time:%g' % (n, n * 3840, n * ppi_live.FRAME))
            out += ['lavfi.astats.%d.RMS_level=%s' % (k + 1, v) for k, v in enumerate(row)]
        return out + ['frame:%d pts:0 pts_time:%g' % (len(values), len(values) * ppi_live.FRAME)]

    def test_each_speaker_its_channel(self):
        sound, state = ppi_live.Sound(), {}
        rows = [(-20, -30, -10, '-inf', -40, -50), (-21, -31, -11, -60, -41, -51)]
        for line in self.lines(100, rows):
            got = ppi_live.parse(state, line, 100.0)
            if got:
                sound.levels.append(got)
        self.assertEqual(sound.at(100.0), {'l': -20, 'r': -30, 'c': -10, 'lfe': -120, 'sl': -40, 'sr': -50})
        self.assertEqual(sound.at(100.08)['c'], -11)
        self.assertIsNone(sound.at(90.0))
        self.assertIsNone(sound.at(101.0))

    def test_follows_the_film(self):
        """A jump in the film starts the reading again there; leaving stops the decoder."""
        folder = tempfile.mkdtemp()
        tool = os.path.join(folder, 'decoder')
        with open(tool, 'w') as out:
            out.write('#!%s\nimport time\nfor n in range(40):\n    print("frame:%%d pts:0 pts_time:%%g" %% (n, n * .08))\n'
                      '    print("lavfi.astats.1.RMS_level=-%%d" %% (n + 1), flush=True)\ntime.sleep(30)\n' % sys.executable)
        os.chmod(tool, 0o755)
        sound = ppi_live.Sound(tool)

        def wait(place):
            until = time.time() + 10
            while time.time() < until:
                sound.want('film', '/film.mkv', 0, place)
                got = sound.at(place + ppi_live.AHEAD_FILE + .16)
                if got:
                    return got
                time.sleep(.05)
        try:
            self.assertEqual(wait(100.0), {'c': -3.0})
            self.assertEqual(wait(900.0), {'c': -3.0})
            self.assertIsNone(sound.at(101.0))
            proc = sound.proc
            sound.stop()
            self.assertIsNotNone(proc.poll())
            self.assertIsNone(sound.at(901.0))
        finally:
            sound.stop()
            shutil.rmtree(folder)

    def test_share(self):
        self.assertEqual((ppi_live.share(-120), ppi_live.share(0)), (0.0, 1.0))
        self.assertAlmostEqual(ppi_live.share(-31), .5)


class Picture(unittest.TestCase):
    def frame(self, b, g, r):
        return bytes((b, g, r, 255)) * 400

    def test_white_and_red(self):
        white = ppi_live.measure(self.frame(128, 128, 128), 'pq')
        self.assertAlmostEqual(white['xy'][0], .3127, 2)
        self.assertAlmostEqual(white['xy'][1], .3290, 2)
        self.assertAlmostEqual(white['max'], white['avg'], 5)
        self.assertTrue(80 < white['max'] < 105)                # code .5 of PQ is 92 nits
        red = ppi_live.measure(self.frame(0, 0, 255), 'sdr')
        self.assertAlmostEqual(red['xy'][0], .64, 2)

    def test_sdr_white_is_100(self):
        self.assertAlmostEqual(ppi_live.nits(255, 'sdr'), 100.0)

    def test_nothing(self):
        self.assertIsNone(ppi_live.measure(b'', 'pq'))


if __name__ == '__main__':
    unittest.main()
