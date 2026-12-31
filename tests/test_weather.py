"""The weather beside the clock: the sky's words and picture, day and night by the place's sun, the hours, old and missing data."""
import importlib.util
import os
from pathlib import Path
import time
import unittest

spec = importlib.util.spec_from_file_location('dh_weather', Path(__file__).resolve().parents[1] / 'resources/lib/weather.py')
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)
DAY = 1798675200          # 31 Dec 2026, 00:00 UTC
H = 3600


def data(now, code=0, dust=20.0, age=0, codes=None):
    start = DAY - 3 * H                                # the place's midnight, three hours ahead of UTC
    hours = [start + i * H for i in range(72)]
    return {'at': now - age, 'dust': dust, 'place': {'name': 'الرياض', 'name_en': 'Riyadh'}, 'forecast': {
        'current': {'temperature_2m': 17.4, 'weather_code': code},
        'hourly': {'time': hours, 'temperature_2m': [10.0 + i for i in range(72)], 'weather_code': codes or [61] * 72},
        'daily': {'time': [start + i * 86400 for i in range(3)], 'temperature_2m_max': [21.2, 22, 23], 'temperature_2m_min': [11.6, 12, 13],
                  'sunrise': [start + i * 86400 + 6.6 * H for i in range(3)], 'sunset': [start + i * 86400 + 17.25 * H for i in range(3)]}}}


class Weather(unittest.TestCase):
    def setUp(self):
        self.zone = os.environ.get('TZ')
        os.environ['TZ'] = 'Asia/Riyadh'
        time.tzset()

    def tearDown(self):
        os.environ.pop('TZ') if self.zone is None else os.environ.update(TZ=self.zone)
        time.tzset()

    def test_sun_by_day_moon_by_night(self):
        noon, night = DAY + 9 * H, DAY + 17 * H        # 12:00 and 20:00 there
        self.assertEqual((W.picture(data(noon), noon)['icon'], W.picture(data(noon), noon)['text']), ('sun', 'صافي'))
        self.assertEqual((W.picture(data(night), night)['icon'], W.picture(data(night), night)['text']), ('moon', 'ليل صافي'))
        self.assertEqual(W.picture(data(night, 2), night)['icon'], 'pnight')

    def test_the_place_sun_not_the_clock(self):
        at = DAY + 14 * H + 600                        # 17:10 there: the sun is still up, it sets at 17:15
        self.assertEqual(W.picture(data(at), at)['icon'], 'sun')
        self.assertEqual(W.picture(data(at + 600), at + 600)['icon'], 'moon')

    def test_every_code_has_words_and_a_picture(self):
        names = {'sun', 'moon', 'pday', 'pnight', 'cloud', 'fog', 'rain', 'snow', 'storm', 'dust', 'dnight'}
        for code in (0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99):
            self.assertIn(W.sky(code), W.SKY)
            for day in (True, False):
                self.assertIn(W.icon(W.sky(code), day), names)
        self.assertEqual([W.icon(W.sky(c), True) for c in (65, 86, 82, 95)], ['rain', 'snow', 'rain', 'storm'])

    def test_hours_and_place(self):
        now = DAY + 9 * H
        out = W.picture(data(now), now)
        self.assertEqual([out['h%d.t' % n] for n in range(1, 7)], ['الآن', '13:00', '14:00', '15:00', '16:00', '17:00'])
        self.assertEqual((out['h1.i'], out['h2.i'], out['h1.d'], out['h2.d']), ('sun', 'rain', '17°', '23°'))
        self.assertEqual((out['city'], out['rise'], out['set'], out['range']), ('الرياض', '06:36', '17:15', 'العليا \u200e21°\u200e  •  الصغرى \u200e12°\u200e'))
        out = W.picture(data(now), now, True, True, True)
        self.assertEqual((out['city'], out['temp'], out['h2.t'], out['set'], out['set.x'], out['dust']), ('Riyadh', '63°', '1 PM', '5:15', 'PM', 'Low'))

    def test_a_far_city_in_its_own_time(self):
        now = DAY + 9 * H
        far = data(now)
        far['forecast']['utc_offset_seconds'] = -5 * H
        out = W.picture(far, now)
        self.assertEqual((out['h2.t'], out['rise'], out['set']), ('05:00', '22:36', '09:15'))

    def refresh(self, stored, offset, lost=False):
        """refresh() with the outside put in: the connection comes out abroad, the device's zone is Riyadh's."""
        asked = []
        fc = dict(data(DAY)['forecast'], utc_offset_seconds=offset)

        def read(url):
            asked.append(url)
            if url == W.WHERE:
                if lost:
                    raise ValueError('no answer')
                return {'latitude': '52.3702', 'longitude': '4.8951', 'city': 'Amsterdam'}
            if 'geocoding' in url:
                return {'results': [{'name': 'Riyadh', 'latitude': 24.68, 'longitude': 46.72, 'timezone': 'Asia/Riyadh', 'population': 4000000}]}
            return {'current': {'dust': 30}} if 'air-quality' in url else fc
        was = W._read, W.zone
        W._read, W.zone = read, lambda: 'Asia/Riyadh'
        try:
            return W.refresh(stored, DAY), asked
        finally:
            W._read, W.zone = was

    def test_a_vpn_abroad_gives_the_devices_own_zone(self):
        self.assertEqual(self.refresh({}, 3600)[0]['place']['by'], 'zone')
        self.assertEqual(self.refresh({}, 3 * H)[0]['place']['by'], 'connection')
        self.assertEqual(self.refresh({}, 3 * H, lost=True)[0]['place']['by'], 'zone')

    def test_a_picked_city_is_never_looked_up(self):
        place = {'lat': 26.4, 'lon': 50.1, 'name': 'الدمام', 'by': 'picked'}
        out, asked = self.refresh({'picked': place}, 3600)
        self.assertEqual((out['place'], out['dust']), (place, 30.0))
        self.assertFalse([u for u in asked if u == W.WHERE or 'geocoding' in u])
        self.assertTrue(all('latitude=26.40&longitude=50.10' in u for u in asked))

    def test_dust(self):
        now = DAY + 9 * H
        self.assertEqual((W.picture(data(now, dust=650), now)['icon'], W.picture(data(now, dust=650), now)['dust']), ('dust', 'شديد'))
        self.assertEqual(W.picture(data(now, 95, dust=650), now)['icon'], 'storm')
        self.assertEqual(W.picture(data(now + 9 * H, dust=650), now + 9 * H)['icon'], 'dnight')
        self.assertNotIn('dust', W.picture(data(now, dust=None), now))

    def test_without_connection(self):
        now = DAY + 9 * H
        out = W.picture(data(now, age=5 * H), now)
        self.assertEqual((out['temp'], out['icon']), ('22°', 'rain'))      # the hour's own forecast
        self.assertEqual(W.picture(data(now, age=31 * H), now), {})
        self.assertEqual(W.picture({}, now), {})
        self.assertEqual(W.picture({'at': now, 'forecast': {'hourly': {}}}, now), {})
        self.assertTrue(set(out) <= set(W.PROPS))


if __name__ == '__main__':
    unittest.main()
