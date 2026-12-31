# -*- coding: utf-8 -*-
"""The weather beside the Home's clock (v5.10.690, off by default: setting homeui_weather).

The service reads it (run) and gives it to the skin as Home window properties dhs.wx.*; the skin draws a capsule of the clock and the
weather in every mode and a panel (Custom_1197_DexWeather.xml). Nothing here needs a key or Kodi's own weather add-ons.

Where: the city the person picked; else about where the connection is (geojs.io), held against the device's own clock: when the place's
time is not this device's (a VPN), the main city of the device's time zone is taken instead. The place stays on this device
(weather.json, never in the synced setup) and goes out rounded to about a kilometre.
What: open-meteo.com (free for non-commercial use, no key): now, the hours, sunrise and sunset, and the dust in the air. Read every
30 minutes; between two reads, and with no connection for a day, the hour's own forecast is shown. Day and night follow the place's sun."""
import json
import os
import time

PREF = 'homeui_weather'
P = 'dhs.wx.'
EVERY, RETRY, PLACE_TTL, KEEP = 1800, 300, 86400, 30 * 3600
HOURS = 6
DUST_SKY = 400          # µg/m³ from which dry air is drawn as dust
FORECAST = ('https://api.open-meteo.com/v1/forecast?latitude=%.2f&longitude=%.2f&current=temperature_2m,weather_code'
            '&hourly=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min,sunrise,sunset'
            '&forecast_days=3&timezone=auto&timeformat=unixtime')
DUST = 'https://air-quality-api.open-meteo.com/v1/air-quality?latitude=%.2f&longitude=%.2f&current=dust'
SEARCH = 'https://geocoding-api.open-meteo.com/v1/search?name=%s&count=%d&language=%s'
WHERE = 'https://get.geojs.io/v1/ip/geo.json'

SKY = {'clear': ('صافي', 'Clear'), 'mostly': ('صافي غالبًا', 'Mostly clear'), 'part': ('غيوم متفرقة', 'Partly cloudy'),
       'cloud': ('غائم', 'Cloudy'), 'fog': ('ضباب', 'Fog'), 'drizzle': ('رذاذ', 'Drizzle'), 'rain': ('مطر', 'Rain'),
       'heavy': ('مطر غزير', 'Heavy rain'), 'showers': ('زخات مطر', 'Showers'), 'snow': ('ثلج', 'Snow'),
       'storm': ('عاصفة رعدية', 'Thunderstorm'), 'dust': ('غبار', 'Dust')}
DUST_WORDS = ((50, 'قليل', 'Low'), (150, 'متوسط', 'Medium'), (DUST_SKY, 'مرتفع', 'High'), (10 ** 9, 'شديد', 'Very high'))


def sky(code):
    """The words' key for a WMO weather code."""
    code = int(code)
    if code <= 3:
        return ('clear', 'mostly', 'part', 'cloud')[max(0, code)]
    if code in (45, 48):
        return 'fog'
    if code <= 57:
        return 'drizzle'
    if code <= 67:
        return 'heavy' if code == 65 else 'rain'
    if code <= 77 or code in (85, 86):
        return 'snow'
    if code <= 82:
        return 'heavy' if code == 82 else 'showers'
    return 'storm'


def icon(kind, day):
    """The picture's name for a sky (media/dexhub/wx)."""
    if kind in ('clear', 'mostly'):
        return 'sun' if day else 'moon'
    if kind == 'part':
        return 'pday' if day else 'pnight'
    if kind == 'dust':
        return 'dust' if day else 'dnight'
    return 'rain' if kind in ('drizzle', 'heavy', 'showers') else kind


def is_day(suns, now):
    """suns: [(sunrise, sunset)] of the days read; None when they do not cover now."""
    for rise, down in suns:
        if rise <= now < down:
            return True
    return False if suns and suns[0][0] - 86400 < now < suns[-1][1] + 86400 else None


def degrees(value, fahrenheit):
    value = float(value) * 9 / 5 + 32 if fahrenheit else float(value)
    return '%d°' % int(round(value))


def clock(at, h12, english, minutes=True, offset=None):
    """The place's own time (the device's when its offset is not known), 12 or 24 hours as the device's clock is set."""
    t = time.localtime(at) if offset is None else time.gmtime(at + offset)
    if not h12:
        return '%02d:%02d' % (t.tm_hour, t.tm_min) if minutes else '%02d:00' % t.tm_hour
    half = (('AM', 'PM') if english else ('ص', 'م'))[t.tm_hour >= 12]
    hour = t.tm_hour % 12 or 12
    return '%d:%02d %s' % (hour, t.tm_min, half) if minutes else '%d %s' % (hour, half)


def picture(data, now, english=False, fahrenheit=False, h12=False):
    """{property: value} for the skin out of what was read; {} when there is nothing fit to show now."""
    fc = (data or {}).get('forecast') or {}
    if not fc or now - float(data.get('at') or 0) > KEEP:
        return {}
    say = lambda pair: pair[1] if english else pair[0]
    hourly, daily, current = fc.get('hourly') or {}, fc.get('daily') or {}, fc.get('current') or {}
    hours = [h for h in zip(hourly.get('time') or (), hourly.get('temperature_2m') or (), hourly.get('weather_code') or ()) if None not in h]
    suns = [s for s in zip(daily.get('sunrise') or (), daily.get('sunset') or ()) if None not in s and s[0] < s[1]]
    this = [h for h in hours if h[0] <= now < h[0] + 3600]
    fresh = now - float(data['at']) < 4500 and None not in (current.get('temperature_2m'), current.get('weather_code'))
    if fresh:
        temp, code = current['temperature_2m'], current['weather_code']
    elif this:
        temp, code = this[0][1], this[0][2]
    else:
        return {}
    dust, offset = data.get('dust'), fc.get('utc_offset_seconds')

    def look(code, at):
        day = is_day(suns, at)
        if day is None:
            day = 6 <= (time.localtime(at) if offset is None else time.gmtime(at + offset)).tm_hour < 18
        return sky(code), day
    kind, day = look(code, now)
    if dust is not None and dust >= DUST_SKY and fresh and kind in ('clear', 'mostly', 'part', 'cloud', 'fog'):
        kind = 'dust'
    words = say(SKY[kind])
    if kind == 'clear' and not day:
        words = 'Clear night' if english else 'ليل صافي'
    place = data.get('place') or {}
    out = {'on': '1', 'icon': icon(kind, day), 'temp': degrees(temp, fahrenheit), 'text': words,
           'city': place.get('name_en' if english else 'name') or place.get('name') or place.get('name_en') or ''}
    today = [i for i, at in enumerate(daily.get('time') or ()) if at <= now < at + 86400]
    if today:
        i = today[0]
        high, low = (daily.get('temperature_2m_max') or [None] * 9)[i], (daily.get('temperature_2m_min') or [None] * 9)[i]
        if None not in (high, low):
            out['range'] = ('High %s  •  Low %s' if english else 'العليا \u200e%s\u200e  •  الصغرى \u200e%s\u200e') % (degrees(high, fahrenheit), degrees(low, fahrenheit))
        if i < len(suns):
            for key, at in (('rise', suns[i][0]), ('set', suns[i][1])):
                out[key], _, more = clock(at, h12, english, offset=offset).partition(' ')
                if more:
                    out[key + '.x'] = more       # AM or PM, drawn smaller
    out.update((key, say(pair)) for key, pair in WORDS.items())
    if dust is not None and now - float(data['at']) < 6 * 3600:
        out['dust'] = next((en if english else ar) for top, ar, en in DUST_WORDS if dust < top)
    ahead = [h for h in hours if h[0] > now][:HOURS - 1]
    for n, (at, t, c) in enumerate([(now, temp, None)] + ahead, 1):
        out['h%d.t' % n] = ('Now' if english else 'الآن') if n == 1 else clock(at, h12, english, minutes=False, offset=offset)
        out['h%d.i' % n] = out['icon'] if n == 1 else icon(*look(c, at))
        out['h%d.d' % n] = degrees(t, fahrenheit)
    return out


WORDS = {'l.rise': ('الشروق', 'Sunrise'), 'l.set': ('الغروب', 'Sunset'), 'l.dust': ('الغبار', 'Dust'), 'l.city': ('غيّر المدينة', 'Change city')}
PROPS = ('on', 'icon', 'temp', 'text', 'city', 'range', 'rise', 'set', 'rise.x', 'set.x', 'dust', 'wide') + tuple(WORDS) + tuple(
    'h%d.%s' % (n, k) for n in range(1, HOURS + 1) for k in 'tid')


# ------------------------------------------------------------------ this device
def _t(ar, en):
    from .i18n import is_english
    return en if is_english() else ar


def _path():
    import xbmcaddon
    import xbmcvfs
    folder = xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('profile'))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, 'weather.json')


def load():
    try:
        with open(_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def store(data):
    path = _path()
    with open(path + '.tmp', 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(path + '.tmp', path)


def _read(url):
    from .sport_feed import _http
    out = _http(url, timeout=12)
    if not isinstance(out, dict):
        raise ValueError('no answer')
    return out


def search(name, count=8, language='ar'):
    """Cities of that name: [{name, name_en, country, admin, lat, lon, zone}]."""
    from urllib.parse import quote
    rows = _read(SEARCH % (quote(name), count, language)).get('results') or []
    return [{'name': r.get('name') or name, 'country': r.get('country') or '', 'admin': r.get('admin1') or '', 'lat': float(r['latitude']),
             'lon': float(r['longitude']), 'zone': r.get('timezone') or '', 'people': r.get('population') or 0, 'id': r.get('id')}
            for r in rows if r.get('latitude') is not None and r.get('longitude') is not None]


def _near(a, b):
    from math import cos, hypot, radians
    return hypot(a['lat'] - b['lat'], (a['lon'] - b['lon']) * cos(radians(a['lat']))) * 111


def named(place):
    """The place with its name in both languages (the search knows them; the connection's city comes in English)."""
    asked = place.get('name_en') or place.get('name') or ''
    for key, language in (('name', 'ar'), ('name_en', 'en')):
        try:
            hits = [r for r in search(asked, 8, language) if _near(place, r) < 60]
            if hits:
                place[key] = hits[0]['name']
        except Exception:
            pass
    return place


def zone():
    """The device's time zone (Asia/Riyadh); '' when it does not say."""
    try:
        import xbmc
        got = json.loads(xbmc.executeJSONRPC('{"jsonrpc":"2.0","id":1,"method":"Settings.GetSettingValue","params":{"setting":"locale.timezone"}}'))
        value = str((got.get('result') or {}).get('value') or '')
        if '/' in value:
            return value
    except Exception:
        pass
    path = os.path.realpath('/etc/localtime')
    return path.split('zoneinfo/', 1)[1] if 'zoneinfo/' in path else ''


def by_connection():
    got = _read(WHERE)
    place = {'lat': float(got['latitude']), 'lon': float(got['longitude']), 'name_en': got.get('city') or got.get('region') or got.get('country') or ''}
    return dict(named(place) if place['name_en'] else place, by='connection')


def by_zone():
    name = zone()
    if not name:
        return None
    rows = [r for r in search(name.rsplit('/', 1)[1].replace('_', ' '), 8, 'en') if r['zone'] == name]
    if not rows:
        return None
    best = max(rows, key=lambda r: r['people'])
    return dict(named({'lat': best['lat'], 'lon': best['lon'], 'name_en': best['name']}), by='zone')


def refresh(data, now=None):
    """The stored state brought up to date (raises when the forecast cannot be read)."""
    now = now or time.time()
    data = dict(data)
    place = data.get('picked') or data.get('place')
    if data.get('picked'):
        data['place'] = place
    elif not place or place.get('by') == 'picked' or now - float(data.get('placed') or 0) > PLACE_TTL:
        try:
            place = by_connection()
        except Exception:
            place = (place if place and place.get('by') != 'picked' else None) or by_zone()
        if not place:
            raise ValueError('the place is not known')
        data['place'], data['placed'] = place, now
    got = _read(FORECAST % (place['lat'], place['lon']))
    if place.get('by') == 'connection' and got.get('utc_offset_seconds') is not None and got['utc_offset_seconds'] != time.localtime(now).tm_gmtoff:
        try:
            other = by_zone()               # the connection comes out somewhere else (a VPN): the device's own clock knows better
        except Exception:
            other = None
        if other:
            place = data['place'] = other
            got = _read(FORECAST % (place['lat'], place['lon']))
    if not (got.get('hourly') or {}).get('time'):
        raise ValueError('no forecast')
    data['forecast'], data['at'] = got, now
    try:
        value = (_read(DUST % (place['lat'], place['lon'])).get('current') or {}).get('dust')
        data['dust'] = None if value is None else float(value)
    except Exception:
        data['dust'] = None
    return data


def show(win, values):
    """The properties, only those that changed; the icon moves for a few seconds when it changes."""
    changed = values.get('icon') and win.getProperty(P + 'icon') != values['icon']
    for key in PROPS:
        value = values.get(key) or ''
        if win.getProperty(P + key) != value:
            win.setProperty(P + key, value) if value else win.clearProperty(P + key)
    return bool(changed)


def run(monitor):
    """The service's thread: nothing is read while the option is off."""
    import xbmc
    import xbmcgui
    from .ui_preferences import enabled
    win = xbmcgui.Window(10000)
    data, tried, still = None, 0.0, 0.0
    while not monitor.abortRequested():
        try:
            now = time.time()
            if not enabled(PREF) or xbmc.getSkinDir() != 'skin.dexhub':
                if win.getProperty(P + 'on'):
                    show(win, {})
                data = None
            else:
                asked = win.getProperty(P + 'ask')
                if data is None or asked:
                    win.clearProperty(P + 'ask')
                    data = load()
                    if asked:
                        tried = 0.0
                if (now - float(data.get('at') or 0) > EVERY or asked) and abs(now - tried) > RETRY:
                    tried = now
                    try:
                        data = refresh(data, now)
                        store(data)
                    except Exception as exc:
                        xbmc.log('[DexHub] weather not read: %s' % type(exc).__name__, xbmc.LOGINFO)
                h12 = '%p' in (xbmc.getRegion('time') or '') or '%I' in (xbmc.getRegion('time') or '')
                values = picture(data, now, _t(False, True), (xbmc.getRegion('tempunit') or '').upper().endswith('F'), h12)
                if values and h12:
                    values['wide'] = '1'
                if show(win, values):
                    win.setProperty(P + 'play', '1')
                    still = now + 9
                elif still and now > still:
                    win.clearProperty(P + 'play')
                    still = 0.0
        except Exception as exc:
            xbmc.log('[DexHub] weather: %s' % exc, xbmc.LOGWARNING)
        if monitor.waitForAbort(3):
            return


# ------------------------------------------------------------------ the person's choices
def ask():
    import xbmcgui
    xbmcgui.Window(10000).setProperty(P + 'ask', '1')


def switch():
    """The skin's own settings page: on or off."""
    from . import ui_preferences as U
    on = not U.enabled(PREF)
    U.set_value(PREF, 'true' if on else 'false')
    if on:
        ask()


def choose_city():
    """Automatic, or a city by its name; kept on this device."""
    import xbmcgui
    dialog, data = xbmcgui.Dialog(), load()
    picked = data.get('picked') or {}
    shown = picked.get(_t('name', 'name_en')) or picked.get('name') or ''
    at = dialog.select(_t('مدينة الطقس', 'Weather city'), [
        _t('تلقائي حسب الاتصال وتوقيت الجهاز', 'Automatic, from the connection and this device\'s time zone'),
        _t('اكتب اسم المدينة', 'Type the city\'s name') + ('  •  ' + shown if shown else '')], preselect=1 if picked else 0)
    if at < 0:
        return False
    if at == 0:
        data.pop('picked', None)
        data.pop('place', None)
    else:
        name = (dialog.input(_t('اسم المدينة', 'City\'s name')) or '').strip()
        if not name:
            return False
        arabic = any('\u0600' <= c <= '\u06ff' for c in name)
        try:
            rows = search(name, 10, 'ar' if arabic or _t(True, False) else 'en')
        except Exception:
            rows = None
        if not rows:
            dialog.notification('Dex Hub', _t('ما لقيت المدينة', 'City not found') if rows is not None
                                else _t('تعذر البحث، تأكد من الإنترنت', 'Search failed, check the connection'))
            return False
        n = dialog.select(name, ['  •  '.join(dict.fromkeys(x for x in (r['name'], r['admin'], r['country']) if x)) for r in rows])
        if n < 0:
            return False
        data['picked'] = data['place'] = dict(named({'lat': rows[n]['lat'], 'lon': rows[n]['lon'], 'name': rows[n]['name']}), by='picked')
    for key in ('forecast', 'at', 'dust', 'placed'):
        data.pop(key, None)
    store(data)
    ask()
    return True
