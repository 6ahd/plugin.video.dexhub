# -*- coding: utf-8 -*-
"""What the phone remote's Picture sheet says, from made-up labels of Kodi (phone_picture.py)."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('phone_picture', os.path.join(HERE, '../resources/lib/phone_picture.py'))
picture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(picture)

FILM = {'VideoPlayer.HdrType': 'dolbyvision', 'Player.Process(videooutputhdrtype)': 'dolbyvision', 'Player.Process(videodvprofile)': '7.6',
        'Player.Process(videodvlayers)': 'BL+EL+RPU (FEL)', 'VideoPlayer.VideoResolution': '4K', 'VideoPlayer.VideoCodec': 'hevc',
        'Player.Process(videofps)': '23.976', 'System.ScreenResolution': '3840x2160 @ 23.976 Hz - Full screen',
        'VideoPlayer.AudioCodec': 'truehd_atmos', 'VideoPlayer.AudioChannels': '8', 'Player.Process(audiodecoder)': 'pt-truehd'}


def read(**changed):
    labels = dict(FILM, **{{'film': 'VideoPlayer.HdrType', 'out': 'Player.Process(videooutputhdrtype)', 'fps': 'Player.Process(videofps)',
                            'screen': 'System.ScreenResolution', 'sound': 'VideoPlayer.AudioCodec', 'decoder': 'Player.Process(audiodecoder)'}[k]: v
                           for k, v in changed.items()})
    return picture.read(lambda name: labels.get(name, ''))


class Picture(unittest.TestCase):
    def test_as_in_the_film(self):
        got = read()
        self.assertEqual((got['film'], got['layer'], got['out'], got['verdict']), ('dv', 'P7 FEL', 'dv', 'same'))
        self.assertEqual((got['sound'], got['room'], got['objects'], got['whole']), ('TrueHD Atmos', '7.1', 'Atmos', True))

    def test_converted(self):
        self.assertEqual(read(out='hdr10')['verdict'], 'changed')
        self.assertEqual(read(film='hdr10plus', out='HDR10')['verdict'], 'changed')
        self.assertFalse(read(decoder='truehd')['whole'])

    def test_no_guess_without_an_output(self):
        got = read(out='', decoder='')
        self.assertEqual((got['out'], got['verdict'], got['whole']), ('', '', None))

    def test_plain_film(self):
        self.assertEqual((read(film='', out='sdr')['film'], read(film='', out='sdr')['verdict']), ('sdr', 'same'))

    def test_speed(self):
        self.assertTrue(read()['speed'])
        self.assertFalse(read(screen='3840x2160 @ 60.00 Hz - Full screen')['speed'])
        self.assertFalse(read(screen='3840x2160 @ 24.00 Hz')['speed'])
        self.assertTrue(read(fps='25.000', screen='1920x1080 @ 50.00 Hz')['speed'])
        self.assertIsNone(read(fps='')['speed'])

    def test_nothing_known(self):
        self.assertEqual(picture.read(lambda name: '')['verdict'], '')


if __name__ == '__main__':
    unittest.main()
