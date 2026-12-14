# -*- coding: utf-8 -*-
# One engine for Dex Hub and DexSubtitles (v5.10.597): these files are Dex Hub's
# resources/lib/subsync, copied as they are into DexSubtitles by
# tools/sync_dexsubtitles.py; host.py tells which add-on runs them. Dex Hub runs
# AutoSync itself only while DexSubtitles is not enabled (subsync/runner.py), so
# the two never sync the same subtitle.
"""DexSubtitles AutoSync (AUTOSYNC_V570 + V572 + V573): المزامنة على نفس الجهاز.

الترجمة الأصلية تشتغل فوراً. خدمة الخلفية تقرأ فهرس Cues من نفس ملف التشغيل
(غالباً أقل من 2 ميغا بطلبين أو ثلاثة، بدون ما تقرأ الفيديو)، وتاخذ توقيت الترجمة
النصية المدمجة مرجعاً، وتطابق عليه توقيت الترجمة العربية، وتبدلها بس إذا كان
التطابق عالي وواضح. غير كذا تبقى الترجمة الأصلية كما هي.
ما فيه سيرفر ولا مفاتيح، وكل الشغل في خيط خلفي ما يوقف التشغيل.
"""

import os
import io
import json
import time
import hashlib
import threading
from urllib.parse import urlsplit, parse_qsl, unquote_plus

import xbmc
import xbmcgui
import xbmcaddon
import xbmcvfs
try:
    import requests
except Exception:
    from . import minireq as requests
try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass

from . import dexcues
from . import dexalign
from . import host

ADDON = host.addon()
BASE_TEMP = xbmcvfs.translatePath("special://temp/")
TEMP_DIR = os.path.join(BASE_TEMP, "dexworld_subs")
# v5.10.590: Dex Hub's own queue, not DexSubtitles' autosync_queue: with both installed, DexSubtitles'
# service took a disc's job from the shared folder and dropped it ("no readable MKV index"), and its
# "handled" marks kept Dex Hub off the subtitles it had picked (LibreELEC PC, 20 Nov)
QUEUE_DIR = os.path.join(TEMP_DIR, host.QUEUE_NAME)
CACHE_DIR = os.path.join(TEMP_DIR, "autosync_cache")
WATCH_DIR = os.path.join(TEMP_DIR, "autosync_watch")   # AUTOSYNC_V573: نسخ الترجمات اللي لقاها مراقب الترجمات
for _d in (TEMP_DIR, QUEUE_DIR, CACHE_DIR, WATCH_DIR):
    try:
        if not xbmcvfs.exists(_d):
            xbmcvfs.mkdirs(_d)
    except Exception:
        pass

_MAX_SUB_BYTES = 8 * 1024 * 1024
_MIN_JOB_AGE = 2          # ثواني: نخلي Kodi يحمّل الترجمة الأصلية قبل ما نبدّلها
_JOB_TTL = 180
_REF_OK_TTL = 30 * 60
_REF_FAIL_TTL = 10 * 60
_TRANSIENT = ('timeout', 'http_io', 'io_error', 'budget_requests', 'budget_bytes')
_WORK_LOCK = threading.Lock()
_RUNNING = set()
_REF_LOCK = threading.Lock()
_REF_CACHE = {}
_LAST_CLEAN = [0]
_SESSION = requests.Session()
_SESSION.headers.update({'User-Agent': host.AGENT})
_SUB_EXTS = ('.srt', '.ass', '.ssa', '.vtt')
_VFS_PREFIXES = ('smb://', 'nfs://', 'special://', 'dav://', 'davs://', 'ftp://', 'sftp://', 'upnp://', 'file://')


def _t(text):
    """Dex Hub's language (the messages are DexSubtitles' Arabic)."""
    return host.tr(text)


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log(host.log_prefix('autosync') + msg, level)


def _setting_bool(key, default=False):
    try:
        raw = (ADDON.getSetting(key) or '').strip().lower()
        if raw in ('1', 'true', 'yes', 'on'):
            return True
        if raw in ('0', 'false', 'no', 'off'):
            return False
    except Exception:
        pass
    return default


def _setting_int(key, default, lo=None, hi=None):
    try:
        value = int(float(ADDON.getSetting(key) or default))
    except Exception:
        value = int(default)
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


# AUTOSYNC_V572: كل اختيار يطلع له نتيجة على الشاشة، وآخر اختيار هو اللي يثبت.
_REASONS = {
    'not_mkv': 'الملف مو MKV، غالباً MP4، فما فيه فهرس نأخذ منه التوقيت',
    'no_cues': 'فهرس الملف ناقص', 'no_segment': 'فهرس الملف ناقص', 'unknown_size': 'فهرس الملف ناقص',
    'truncated': 'فهرس الملف ناقص', 'short_file': 'فهرس الملف ناقص', 'no_tracks': 'فهرس الملف ناقص',
    'no_subtitle_tracks': 'الملف ما فيه ترجمة مدمجة نأخذ منها التوقيت',
    'no_usable_subtitles': 'الترجمات المدمجة في الملف ما تصلح مرجعاً',
    'no_usable_text_track': 'الترجمات المدمجة في الملف قليلة أو ما تصلح مرجعاً',
    'no_range': 'الخادم ما يسمح بقراءة جزء من الملف',
    'cues_too_large': 'فهرس الملف كبير جداً', 'element_too_large': 'فهرس الملف كبير جداً',
    # v5.10.581: a disc is timed from a REMUX of it in the sources list
    'disc_no_remux': 'القرص ما فيه فهرس توقيت، وما لقيت نسخة REMUX منه في المصادر نأخذ منها التوقيت',
    'disc_remux_unread': 'ما قدرت أقرأ توقيت نسخة REMUX من القرص في المصادر',
    'sound_quiet': 'ما فيه ترجمة داخل الفيديو، وصوته ما يفرّق الكلام عن غيره',
    'sound_unread': 'ما فيه ترجمة داخل الفيديو، وما قدرت أسمع صوته الحين',
    'sound_short': 'الفيديو قصير وما فيه ترجمة داخله نأخذ منها التوقيت',
}


def _reason_text(reason):
    reason = str(reason or '')
    if reason in _REASONS:
        return _t(_REASONS[reason])
    if reason in _TRANSIENT or reason.startswith('http_') or reason == 'error':
        return _t('ما قدرت أقرأ فهرس الملف الحين، بحاول مع الاختيار الجاي')
    return _t('ما لقيت مرجع توقيت في الملف')


def _notify(msg, ok):
    """ok: نجحت المزامنة. غير كذا تنبيه بالسبب، وله إعداد لحاله."""
    if not _setting_bool('autosync_notify' if ok else 'autosync_notify_skip', True):
        return
    try:
        xbmcgui.Dialog().notification('%s AutoSync' % host.NAME, msg,
                                      xbmcgui.NOTIFICATION_INFO if ok else xbmcgui.NOTIFICATION_WARNING, 3500)
    except Exception:
        pass


def _latest_path(media_url):
    tag = hashlib.sha1((media_url or '').encode('utf-8', 'ignore')).hexdigest()[:16]
    return os.path.join(QUEUE_DIR, 'latest_%s.txt' % tag)


def _mark_latest(media_url, key):
    try:
        _write_bytes(_latest_path(media_url), key.encode('ascii'))
    except Exception:
        pass


def _is_latest(job):
    try:
        with io.open(_latest_path(job.get('media_url') or ''), 'r', encoding='ascii') as f:
            return f.read().strip() == (job.get('key') or '')
    except Exception:
        return True


def _safe_host(url):
    try:
        u = urlsplit(url or '')
        return '%s://%s' % (u.scheme, u.hostname or '') if u.scheme else '(local)'
    except Exception:
        return ''


def _split_kodi_media_url(url):
    """يفصل صيغة Kodi: رابط|Header=Value بدون ما يسجّل أي توكن."""
    raw = str(url or '')
    if '|' not in raw:
        return raw, {}
    base, tail = raw.split('|', 1)
    headers = {}
    try:
        for k, v in parse_qsl(tail, keep_blank_values=True):
            k = str(k or '').strip()
            if not k or len(k) > 80 or len(v) > 4096:
                continue
            headers[k] = unquote_plus(v)
    except Exception:
        headers = {}
    return base, headers


def _media_kind(url):
    """http للروابط، vfs للملفات المحلية والشبكة، وفاضي لكل شي ما نقدر نقرأ فهرسه."""
    base, _h = _split_kodi_media_url(url)
    low = (base or '').strip().lower()
    if not low:
        return ''
    # v5.10.581: a Blu-ray disc is timed from a REMUX of it in the sources list (discref,
    # Dex Hub only: DexSubtitles leaves discs to Dex Hub)
    try:
        from . import discref
        if discref.is_disc(base):
            return 'disc' if host.IS_DEXHUB else ''
    except ImportError:
        if base.lower().startswith(('bluray://', 'udf://')):
            return ''
    path = low.split('?', 1)[0]
    if path.endswith(('.m3u8', '.mpd', '.iso', '.strm')) or '/master.m3u8' in low:
        return ''
    if low.startswith(('http://', 'https://')):
        return 'http'
    if low.startswith(_VFS_PREFIXES) or low.startswith('/') or (len(low) > 2 and low[1] == ':' and low[2] in '\\/'):
        return 'vfs'
    return ''  # plugin:// pvr:// stack:// rtmp:// udp:// ...


def _current_media_url(player=None):
    try:
        p = player or xbmc.Player()
        return p.getPlayingFile() or ''
    except Exception:
        return ''


def _read_bytes(path):
    with io.open(path, 'rb') as f:
        return f.read(_MAX_SUB_BYTES + 1)


def _write_bytes(path, data):
    tmp = path + '.tmp'
    with io.open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)


def _sub_ext(path):
    ext = os.path.splitext(path or '')[1].lower()
    return ext if ext in _SUB_EXTS else '.srt'


def _job_key(sub_hash, media_url):
    return hashlib.sha1(('%s\n%s' % (sub_hash, media_url or '')).encode('utf-8', 'ignore')).hexdigest()


def enqueue(subtitle_path, media_url=None, display_name='', source_url='', provider='', is_ai=False,
            origin='dexsubs', quiet=False, expect=None, source=None):
    """يضيف مهمة مزامنة للخدمة الخلفية. ما يوقف التشغيل أبداً.
    origin (AUTOSYNC_V573): dexsubs اختيار من DexSubtitles، watch اختيار من إضافة ثانية،
    startup ترجمة شغّلها كودي لحاله (جنب الفيديو أو من الإضافة) وتنبيهها بس لو انضبطت.
    expect: الترجمة الشغالة وقت الطلب؛ لو تغيرت أو انطفت الترجمة قبل التطبيق ما نطبق.
    source: الملف اللي كودي شغّله {'path','stat'}؛ لو انكتب فوقه (اختيار جديد بنفس الاسم) ما نطبق."""
    if not _setting_bool('autosync_enabled', True):
        return False
    if is_ai and not _setting_bool('autosync_include_ai', False):
        if not quiet:
            _notify(_t('ترجمة AI: المزامنة مطفية لها من الإعدادات'), False)
        return False
    subtitle_path = xbmcvfs.translatePath(subtitle_path or '')
    if not subtitle_path or not os.path.exists(subtitle_path):
        return False
    media_url = media_url or _current_media_url()
    if not _media_kind(media_url):
        _log('skip: playback source has no readable MKV index (%s)' % _safe_host(_split_kodi_media_url(media_url)[0]))
        if media_url and not quiet:
            _notify(_t('المصدر بث مباشر أو رابط ما ينقرى فهرسه، فما فيه مزامنة'), False)
        return False
    try:
        raw = _read_bytes(subtitle_path)
    except Exception:
        return False
    if not raw or len(raw) > _MAX_SUB_BYTES:
        _log('skip: subtitle empty or too large', xbmc.LOGWARNING)
        return False
    sub_hash = hashlib.sha1(raw).hexdigest()
    key = _job_key(sub_hash, media_url)
    job_path = os.path.join(QUEUE_DIR, '%s.json' % key)
    _mark_latest(media_url, key)  # AUTOSYNC_V572: آخر اختيار يغلب أي مهمة أقدم
    if os.path.exists(job_path):
        return True
    job = {
        'v': 2,
        'key': key,
        'created_at': time.time(),
        'subtitle_path': subtitle_path,
        'sub_hash': sub_hash,
        'media_url': media_url,
        'display_name': str(display_name or ''),
        'provider': str(provider or ''),
        'origin': str(origin or 'dexsubs'),
        'expect': expect if isinstance(expect, dict) else None,
        'source': source if isinstance(source, dict) else None,
    }
    try:
        with io.open(job_path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(job, f, ensure_ascii=False)
        os.replace(job_path + '.tmp', job_path)
        _log('queued %s (%s)' % (key[:8], _safe_host(_split_kodi_media_url(media_url)[0])))
        return True
    except Exception as e:
        _log('queue failed: %s' % e, xbmc.LOGWARNING)
        try:
            os.remove(job_path + '.tmp')
        except Exception:
            pass
        return False


def _still_same_playback(player, job):
    try:
        if not player.isPlayingVideo():
            return False
        cur = player.getPlayingFile() or ''
        return bool(cur and cur == (job.get('media_url') or ''))
    except Exception:
        return False


def _vfs_open(path):
    return xbmcvfs.File(path)


def _reference(media_url):
    """جدول توقيت المرجع من فهرس الملف، مع ذاكرة لنفس الفيديو (تبديل الترجمات ما يعيد القراءة)."""
    now = time.time()
    with _REF_LOCK:
        hit = _REF_CACHE.get(media_url)
        if hit and now < hit[0]:
            return hit[1], True
    kind = _media_kind(media_url)
    if kind == 'disc':
        return _disc_reference(media_url), False
    base, headers = _split_kodi_media_url(media_url)
    budget = dexcues.Budget(dexcues.DEFAULTS)
    try:
        if kind == 'http':
            # the playing video's own address (a local Plex or proxy with its own
            # certificate, often); only its timing index is read, nothing is sent
            src = dexcues.HttpSource(base, budget, _SESSION, headers=headers, verify=False)
        else:
            src = dexcues.VfsSource(base, budget, _vfs_open)
        r = dexcues.load(src)
    except dexcues.CuesError as e:
        r = {'ok': False, 'reason': e.reason, 'detail': e.detail, 'stats': budget.stats()}
    out = {'ok': False, 'reason': r.get('reason', ''), 'detail': r.get('detail', ''), 'stats': r.get('stats')}
    if r.get('ok'):
        t = dexcues.pick_reference(r['tracks'])
        if t:
            out = {'ok': True, 'starts': [c[0] for c in t['cues']], 'stats': r['stats'], 'via': r.get('via'),
                   'track': {'number': t['number'], 'lang': t['lang'] or '?', 'codec': t['codec'], 'cues': len(t['cues']),
                             'estimated': t['estimated'], 'name': t['name'], 'kind': t.get('kind', 'text')}}
        else:
            out['reason'] = 'no_usable_text_track'
            out['detail'] = ' '.join('%s:%d' % (x['lang'] or '?', len(x['cues'])) for x in r['tracks'])[:120]
    ttl = _REF_OK_TTL if out['ok'] else (60 if out['reason'] in _TRANSIENT else _REF_FAIL_TTL)
    with _REF_LOCK:
        _REF_CACHE[media_url] = (time.time() + ttl, out)
        while len(_REF_CACHE) > 6:
            _REF_CACHE.pop(min(_REF_CACHE, key=lambda k: _REF_CACHE[k][0]))
    return out, False


def _disc_reference(media_url):
    """v5.10.581: a disc's timing reference: the index of a REMUX of the same disc in the
    sources list, the first of up to four that reads (discref)."""
    from . import discref
    out = {'ok': False, 'reason': 'disc_no_remux', 'detail': '', 'stats': None}
    for link, label in discref.candidates(media_url):
        base, headers = _split_kodi_media_url(link)
        budget = dexcues.Budget(dexcues.DEFAULTS)
        try:
            r = dexcues.load(dexcues.HttpSource(base, budget, _SESSION, headers=headers, verify=False))
        except dexcues.CuesError as e:
            _log('disc: %s not read (%s)' % (label, e.reason))
            out = {'ok': False, 'reason': 'disc_remux_unread', 'detail': e.reason, 'stats': budget.stats()}
            continue
        t = dexcues.pick_reference(r.get('tracks') or []) if r.get('ok') else None
        if not t:
            _log('disc: %s has no timed subtitle track' % label)
            out = {'ok': False, 'reason': 'disc_remux_unread', 'detail': 'no track', 'stats': r.get('stats')}
            continue
        _log('disc: timed from %s (%s, %d lines)' % (label, t['lang'] or '?', len(t['cues'])))
        out = {'ok': True, 'starts': [c[0] for c in t['cues']], 'stats': r['stats'], 'via': 'remux',
               'track': {'number': t['number'], 'lang': t['lang'] or '?', 'codec': t['codec'], 'cues': len(t['cues']),
                         'estimated': t['estimated'], 'name': t['name'], 'kind': t.get('kind', 'text')}}
        break
    ttl = _REF_OK_TTL if out['ok'] else 120
    with _REF_LOCK:
        _REF_CACHE[media_url] = (time.time() + ttl, out)
        while len(_REF_CACHE) > 6:
            _REF_CACHE.pop(min(_REF_CACHE, key=lambda k: _REF_CACHE[k][0]))
    return out


_SOUND_OK_TTL = 45 * 60
_SOUND_FAIL_TTL = 15 * 60


def _sound_media(media_url):
    """What the sound reader can open: a link (HLS too), a local file, or a file Kodi reads
    (SMB, NFS...). A disc image is timed from its REMUX instead (discref)."""
    base, headers = _split_kodi_media_url(media_url)
    low = (base or '').strip().lower()
    if not low or low.split('?', 1)[0].endswith(('.iso', '.strm')):
        return None
    try:
        from . import discref
        if discref.is_disc(base):
            return None
    except Exception:
        pass
    if low.startswith(('http://', 'https://')):
        return {'kind': 'http', 'path': base, 'headers': headers}
    if low.startswith('file://'):
        base = base[7:]
        low = low[7:]
    if low.startswith('/') or (len(low) > 2 and low[1] == ':' and low[2] in '\\/'):
        return {'kind': 'file', 'path': base}
    if low.startswith(_VFS_PREFIXES):
        return {'kind': 'vfs', 'path': base}
    return None


def _sound_reference(media_url):
    """v5.10.597: the film's own sound (soundref), when its index gave nothing to time by:
    where people speak is where the lines should show. Kept per video, as the index is."""
    if not _setting_bool('autosync_sound', True):
        return {'ok': False, 'reason': 'sound_off'}
    key = 'sound|' + media_url
    now = time.time()
    with _REF_LOCK:
        hit = _REF_CACHE.get(key)
        if hit and now < hit[0]:
            return hit[1]
    media = _sound_media(media_url)
    if not media:
        return {'ok': False, 'reason': 'sound_unsupported'}
    from . import soundref
    duration = 0.0
    try:
        player = xbmc.Player()
        if player.isPlayingVideo() and player.getPlayingFile() == media_url:
            duration = float(player.getTotalTime() or 0)
    except Exception:
        pass
    try:
        def moved_on():
            playing = _current_media_url()
            return bool(playing) and playing != media_url      # another video started
        out = soundref.reference(media, duration, abort=moved_on)
        _log('sound: %d pieces read in %.1fs (%s), speech %d%%' % (
            len(out['pieces']), out['seconds'], out.get('layout', '?'), round(out['speech'] * 100)))
    except soundref.SoundError as e:
        out = {'ok': False, 'reason': e.reason, 'detail': e.detail}
        _log('sound: %s %s' % (e.reason, e.detail or ''))
    except Exception as e:
        out = {'ok': False, 'reason': 'sound_unread', 'detail': str(e)[:120]}
        _log('sound failed: %s' % e, xbmc.LOGWARNING)
    if out.get('reason') == 'sound_cancelled':
        return out
    ttl = _SOUND_OK_TTL if out['ok'] else (24 * 3600 if out.get('reason') == 'sound_no_tool' else _SOUND_FAIL_TTL)
    with _REF_LOCK:
        _REF_CACHE[key] = (time.time() + ttl, out)
        while len(_REF_CACHE) > 8:
            _REF_CACHE.pop(min(_REF_CACHE, key=lambda k: _REF_CACHE[k][0]))
    return out


def _by_sound(raw, name, sref):
    """(res, decision) of a subtitle against the film's sound (speechalign.settle: one offset,
    then v5.10.598's parts for a subtitle of a version with other cuts)."""
    from . import speechalign
    intervals = dexalign.parse_intervals(raw, name)
    res, decision = speechalign.settle(intervals, sref, _video_fps())
    if res.get('segments'):
        _log('sound segments: %s' % ', '.join('%ds %+dms' % (first // 1000, off) for first, off in res['segments']))
    elif res.get('reason_cut'):
        _log('sound: %d pieces are sure of another timing and no parts could be made: another cut, left as it is'
             % res.get('pieces_against', 0))
    return res, decision


def _video_fps():
    """v5.10.598: the playing video's frame rate as Kodi reads it (0 when unknown)."""
    try:
        return float(xbmc.getInfoLabel('Player.Process(VideoFPS)') or 0)
    except Exception:
        return 0.0


_FPS_NAMES = ((25.0 / 23.976, '23.976 و25'), (25.0 / 24.0, '24 و25'), (24.0 / 23.976, '23.976 و24'))


def _segmented(res, ref_starts, starts, decision, min_match):
    """DEX_SEGMENTS_V578: إزاحة وحدة ما كفت: ترجمة لنسخة فيها فواصل مختلفة؟ جزء جزء."""
    if decision != 'unsure' or res.get('reason'):
        return res, decision
    try:
        seg = dexalign.align_segments(ref_starts, starts, res, min_match=min_match)
    except Exception as e:
        _log('segments failed: %s' % e, xbmc.LOGWARNING)
        return res, decision
    if not seg:
        return res, decision
    res = dict(res)
    res.update(seg)
    _log('segments: %s' % ', '.join('%ds %+dms' % (a // 1000, off) for a, off in seg['segments']))
    return res, 'sync'


def _lines(res, ref_starts, raw, name):
    """5.10.601: after the main fit, each part of the film its own small correction (per line),
    kept only when the lines clearly land closer to the reference."""
    try:
        got = dexalign.refine_lines(ref_starts, raw, res['scale'], res.get('offset_ms', 0),
                                    res.get('segments'), name)
    except Exception as e:
        _log('lines failed: %s' % e, xbmc.LOGWARNING)
        return res
    if not got:
        return res
    res = dict(res)
    res['lines'] = got['lines']
    _log('lines: within 150 ms %d%% -> %d%%' % (round(got['tight_before'] * 100), round(got['tight_after'] * 100)))
    return res


def _transform(raw, res, name):
    if res.get('lines'):
        return dexalign.apply_lines(raw, res['scale'], res['lines'], res.get('offset_ms', 0),
                                    res.get('segments'), name)
    if res.get('segments'):
        return dexalign.apply_segments(raw, res['scale'], res['segments'], name)
    return dexalign.apply_transform(raw, res['scale'], res['offset_ms'], name)


def _describe(res, starts):
    if res.get('segments'):
        return 'صحّحت توقيت الترجمة على %d أجزاء (لها نسخة فيها فواصل مختلفة)' % len(res['segments'])
    sc = res['scale']
    if abs(sc - 1.0) > 0.0005:
        # الإزاحة تتغير على طول الفيلم، فنذكر فرق السرعة بدل رقم ثواني واحد
        for ratio, label in _FPS_NAMES:
            if abs(sc - ratio) < 0.002 or abs(sc - 1.0 / ratio) < 0.002:
                return _t('صحّحت فرق السرعة بين %s فريم') % _t(label)
        return _t('صحّحت فرق السرعة (%.2f%%)') % ((sc - 1.0) * 100)
    word = _t('قدّمت') if res['offset_ms'] < 0 else _t('أخّرت')
    return _t('%s الترجمة %.1f ث') % (word, abs(res['offset_ms']) / 1000.0)


def _apply(player, path):
    # v5.10.584: a synced copy Dex Hub puts on is not the viewer's choice (disc_menu.watch)
    try:
        import time
        import xbmcgui
        xbmcgui.Window(10000).setProperty('dexhub.subs.attached_at', '%.1f' % time.time())
    except Exception:
        pass
    player.setSubtitles(path)
    player.showSubtitles(True)


def _current_raw():
    """AUTOSYNC_V573: الترجمة الشغالة من كودي (JSON-RPC): (index, name, enabled) أو None."""
    try:
        players = json.loads(xbmc.executeJSONRPC(json.dumps(
            {'jsonrpc': '2.0', 'id': 1, 'method': 'Player.GetActivePlayers'}))).get('result') or []
        pid = next((p.get('playerid') for p in players if (p or {}).get('type') == 'video'), None)
        if pid is None:
            return None
        r = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Player.GetProperties',
                                                       'params': {'playerid': pid, 'properties': ['currentsubtitle', 'subtitleenabled']}}))).get('result') or {}
        cur = r.get('currentsubtitle') or {}
        return cur.get('index'), str(cur.get('name') or ''), bool(r.get('subtitleenabled'))
    except Exception:
        return None


def _file_stat(path):
    try:
        if path.startswith('/') or (len(path) > 2 and path[1] == ':'):
            st = os.stat(path)
            return [st.st_mtime, st.st_size]
        st = xbmcvfs.Stat(path)
        return [float(st.st_mtime()), int(st.st_size())]
    except Exception:
        return None


def _viewer_moved(job):
    """المشاهد اختار ترجمة ثانية أو طفاها بعد ما انطلبت المزامنة؟
    source: كودي يكتب الاختيار الجاي فوق نفس الملف (TempSubtitle) وبنفس رقم الترجمة، فنشيك على الملف.
    expect: الترجمة الشغالة وقت الطلب (مهام مراقب الترجمات)."""
    src = job.get('source') or {}
    if src.get('path') and _file_stat(src['path']) != list(src.get('stat') or []):
        # انكتب من جديد: لو بنفس المحتوى (نفس الاختيار مرة ثانية) ما تغير شي
        try:
            p = src['path']
            if p.startswith('/') or (len(p) > 2 and p[1] == ':'):
                data = _read_bytes(p)
            else:
                f = xbmcvfs.File(p)
                try:
                    data = bytes(f.readBytes(_MAX_SUB_BYTES + 1))
                finally:
                    f.close()
            if not data or hashlib.sha1(data).hexdigest() != job.get('sub_hash'):
                return True
        except Exception:
            return True
    exp = job.get('expect')
    if not exp:
        return False
    cur = _current_raw()
    if cur is None:
        return True
    index, name, enabled = cur
    return (not enabled) or index != exp.get('index') or name != exp.get('name')


def attach_source(sub_hash, media_url, path, stat):
    """مراقب الترجمات لقى نسخة كودي من اختيار DexSubtitles: نربطها بمهمته، فلو انكتب فوقها
    اختيار جديد قبل ما تخلص المزامنة ما تنطبق فوقه."""
    key = _job_key(sub_hash, media_url)
    job_path = os.path.join(QUEUE_DIR, '%s.json' % key)
    with _WORK_LOCK:   # ما نلمس مهمة شغالة، ولا نرجّع ملف مهمة خلصت وانحذفت
        if key in _RUNNING or not os.path.exists(job_path):
            return
        try:
            with io.open(job_path, 'r', encoding='utf-8') as f:
                job = json.load(f)
            if job.get('source'):
                return
            job['source'] = {'path': path, 'stat': list(stat or [])}
            with io.open(job_path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(job, f, ensure_ascii=False)
            os.replace(job_path + '.tmp', job_path)
        except Exception:
            pass


def _job_notify(job, msg, kind):
    """AUTOSYNC_V573: ترجمة شغّلها كودي لحاله (origin=startup) نبلغ عنها بس لو انضبطت فعلاً."""
    if (job or {}).get('origin') == 'startup' and kind != 'applied':
        return
    _notify(msg, kind != 'skip')


_SHARE_VIDEO = {}


def _share_video(media_url, ref_starts=None):
    """SYNC_SHARE_V1 (5.10.601): this release's keys for DexWorld's shared sync (no link, no path)."""
    try:
        from . import syncshare
        if not syncshare.enabled():
            return None
        hit = _SHARE_VIDEO.get(media_url)
        if hit is None:
            src = None
            kind = _media_kind(media_url)
            base, headers = _split_kodi_media_url(media_url)
            if kind in ('http', 'vfs'):
                budget = dexcues.Budget(dict(dexcues.DEFAULTS, timeout=8, max_requests=4))
                try:
                    src = (dexcues.HttpSource(base, budget, _SESSION, headers=headers, verify=False)
                           if kind == 'http' else dexcues.VfsSource(base, budget, _vfs_open))
                except Exception:
                    src = None
            info = xbmc.getInfoLabel
            ids = {'imdb': info('VideoPlayer.IMDBNumber') or info('Window(Home).Property(dexhub.sub.imdb_id)'),
                   's': info('VideoPlayer.Season') or info('Window(Home).Property(dexhub.sub.season)'),
                   'e': info('VideoPlayer.Episode') or info('Window(Home).Property(dexhub.sub.episode)')}
            if not str(ids['imdb']).startswith('tt'):
                ids['imdb'] = ''
            hit = syncshare.video_keys(src, None, info('Player.Filename') or base, ids)
            try:
                if src is not None:
                    src.close()
            except Exception:
                pass
            _SHARE_VIDEO.clear()
            _SHARE_VIDEO[media_url] = hit
        video = dict(hit)
        cf = syncshare.cues_key(ref_starts) if ref_starts else ''
        if cf:
            video['cf'] = cf
        return video if video else None
    except Exception as e:
        _log('sync share keys failed: %s' % e, xbmc.LOGWARNING)
        return None


def _share_report(media_url, raw, name, res, method, ref_starts=None):
    try:
        from . import syncshare
        video = _share_video(media_url, ref_starts)
        if not syncshare.is_arabic(raw):
            return                                  # DexWorld shares Arabic fixes only
        sh, tf = syncshare.sub_keys(raw, name)
        if video and sh and tf:
            syncshare.report(video, sh, tf, 'ar', syncshare.fix_of(res, method), name)
        if video and ref_starts and method == 'embedded':
            syncshare.send_timeline(video, ref_starts)
    except Exception as e:
        _log('sync share report failed: %s' % e, xbmc.LOGWARNING)


def _english_reference(media_url):
    """5.10.601: an English subtitle of this very release as the reference (engref), or None."""
    try:
        if not _setting_bool('autosync_english', True):
            return None
        from . import engref
        video = _share_video(media_url) or {}
        info = xbmc.getInfoLabel
        ids = {'imdb': video.get('imdb') or info('VideoPlayer.IMDBNumber') or info('Window(Home).Property(dexhub.sub.imdb_id)'),
               's': video.get('s') or info('VideoPlayer.Season') or info('Window(Home).Property(dexhub.sub.season)'),
               'e': video.get('e') or info('VideoPlayer.Episode') or info('Window(Home).Property(dexhub.sub.episode)')}
        got = engref.reference(media_url, ids, xbmc.getInfoLabel('Player.Filename'),
                               video.get('oh') or '', video.get('size'), _video_fps())
        if not got.get('ok'):
            return None
        return {'ok': True, 'starts': got['starts'], 'stats': None, 'via': 'english',
                'track': {'number': '-', 'lang': 'en', 'codec': 'OpenSubtitles', 'cues': len(got['starts']),
                          'estimated': 0, 'name': got['name'], 'kind': 'text'}}
    except Exception as e:
        _log('english reference failed: %s' % e, xbmc.LOGWARNING)
        return None


def _whisper_reference(media_url):
    """v5.10.607: the film's speech heard by Whisper with the viewer's own Groq or OpenAI key
    (whisperref), or None. Kept per video like the sound reference."""
    if not _setting_bool('autosync_whisper', True):
        return None
    try:
        from . import whisperref
        if not whisperref.available():
            return None
    except Exception:
        return None
    key = 'whisper|' + media_url
    now = time.time()
    with _REF_LOCK:
        hit = _REF_CACHE.get(key)
        if hit and now < hit[0]:
            return hit[1]
    media = _sound_media(media_url)
    if not media:
        return None
    duration = 0.0
    try:
        player = xbmc.Player()
        if player.isPlayingVideo() and player.getPlayingFile() == media_url:
            duration = float(player.getTotalTime() or 0)
    except Exception:
        pass
    out = None
    try:
        def moved_on():
            playing = _current_media_url()
            return bool(playing) and playing != media_url
        out = whisperref.reference(media, duration, abort=moved_on)   # speech masks, like soundref
    except whisperref.WhisperError as e:
        _log('whisper: %s %s' % (e.reason, e.detail or ''))
        if e.reason == 'cancelled':
            return None
    except Exception as e:
        _log('whisper failed: %s' % e, xbmc.LOGWARNING)
    with _REF_LOCK:
        _REF_CACHE[key] = (time.time() + (_SOUND_OK_TTL if out else _SOUND_FAIL_TTL), out)
    return out


def _share_lookup(media_url, raw, name):
    """What DexWorld knows of this Arabic subtitle on this release: (a fix it trusts, as AutoSync's
    result, or None; the release's shared reference times, or [])."""
    try:
        from . import syncshare
        if not syncshare.is_arabic(raw):
            return None, []
        video = _share_video(media_url)
        sh, tf = syncshare.sub_keys(raw, name)
        if not (video and sh and tf):
            _log('sync share: not asked (release keys %s, subtitle keys %s)' % (
                ','.join(sorted(video or {})) or 'none', 'yes' if sh and tf else 'no'))
            return None, []
        got = syncshare.lookup(video, [(sh, tf)])
        fix = got['fixes'].get((sh, tf))
        if fix:
            return syncshare.res_of(fix), []
        if got['timeline'] and got['release']:
            return None, syncshare.get_timeline(got['release'])
        return None, []
    except Exception as e:
        _log('sync share lookup failed: %s' % e, xbmc.LOGWARNING)
        return None, []


# ── v5.10.669: what was done to each subtitle, for the Sync subtitle list ──
# <key>.info: the last result for a subtitle on a video (what it was timed by, the move, the
# match). <key>.orig: the subtitle as it came, when a synced copy went on screen. applied_<hash>:
# a synced copy's own hash to its key, so the copy on screen leads back to both. <key>.off: the
# viewer turned AutoSync off for this subtitle on this video. All in the cache folder both
# add-ons share, cleaned with it after a week.
def _info_path(key):
    return os.path.join(CACHE_DIR, key + '.info')


def _off_path(key):
    return os.path.join(CACHE_DIR, key + '.off')


def _applied_path(data_hash):
    return os.path.join(CACHE_DIR, 'applied_%s' % (data_hash or '')[:24])


def note_result(raw, media_url, res, status, via='', name='', applied=None):
    """raw: the subtitle as it came. applied: the synced bytes put on screen (None when the
    subtitle stays as it is)."""
    try:
        key = _job_key(hashlib.sha1(raw).hexdigest(), media_url)
        res = res or {}
        info = {'t': time.time(), 'status': status, 'via': via or '', 'name': str(name or '')[:120],
                'scale': float(res.get('scale') or 1.0), 'offset_ms': int(res.get('offset_ms') or 0),
                'matched': float(res.get('matched') or 0.0), 'rival': float(res.get('rival') or 0.0),
                'parts': len(res.get('segments') or []),
                'starts': res.get('starts') or '', 'starts_hits': res.get('starts_hits'),
                'starts_n': res.get('starts_n'),
                # how many of the pieces listened to the timing's starts hold in (a subtitle of
                # another cut holds in some and not in others)
                'pieces_agree': res.get('pieces_agree'), 'pieces_judged': res.get('pieces_judged')}
        if not os.path.isdir(CACHE_DIR):
            os.makedirs(CACHE_DIR)
        _write_bytes(_info_path(key), json.dumps(info).encode('utf-8'))
        if applied:
            _write_bytes(os.path.join(CACHE_DIR, key + '.orig'), raw)
            _write_bytes(_applied_path(hashlib.sha1(applied).hexdigest()), key.encode('ascii'))
        return key
    except Exception as e:
        _log('result not kept: %s' % e, xbmc.LOGWARNING)
        return ''


def result_for(data, media_url):
    """What is known of the subtitle these bytes are: {'key', 'role': 'synced' (a copy we timed) |
    'original', 'off', and note_result's fields when it was looked at before}."""
    h = hashlib.sha1(data or b'').hexdigest()
    key = ''
    try:
        key = _read_bytes(_applied_path(h)).decode('ascii').strip()
    except Exception:
        pass
    role = 'synced' if key else 'original'
    if not key:
        key = _job_key(h, media_url)
    try:
        info = json.loads(_read_bytes(_info_path(key)).decode('utf-8'))
        info = info if isinstance(info, dict) else {}
    except Exception:
        info = {}
    info.update({'key': key, 'role': role, 'off': is_off(key)})
    return info


def original_of(key):
    """The subtitle as it came, of a synced copy (b'' when it was not kept)."""
    try:
        return _read_bytes(os.path.join(CACHE_DIR, key + '.orig'))
    except Exception:
        return b''


def is_off(key):
    return bool(key) and os.path.exists(_off_path(key))


def set_off(key, off):
    """AutoSync off (or on again) for one subtitle on one video. A press of a sync button still syncs it."""
    try:
        if off:
            if not os.path.isdir(CACHE_DIR):
                os.makedirs(CACHE_DIR)
            _write_bytes(_off_path(key), b'1')
        elif os.path.exists(_off_path(key)):
            os.remove(_off_path(key))
        return True
    except Exception as e:
        _log('off switch not kept: %s' % e, xbmc.LOGWARNING)
        return False


def reference_by(media_url, which):
    """v5.10.669: one reference by name, for the Sync list's «على صوت الفيلم» and «على الترجمة المدمجة»:
    'sound': the film's speech (Whisper with the viewer's key when set up, else the sound itself),
    'file': the timing the video file carries (or its REMUX, for a disc)."""
    if not _media_kind(media_url):
        return {'ok': False, 'reason': 'nomedia'}
    try:
        if which == 'sound':
            return _whisper_reference(media_url) or _sound_reference(media_url)
        return _reference(media_url)[0]
    except Exception as e:
        _log('reference (%s) failed: %s' % (which, e), xbmc.LOGWARNING)
        return {'ok': False, 'reason': 'error'}


def _analyze(raw, name, media_url, key, ext, use_marker=True):
    """v5.10.669: _analyze_core, its result kept for the Sync list, and a subtitle the viewer turned
    AutoSync off for left alone (the queue only: use_marker is False for a button's own press)."""
    if use_marker and is_off(key):
        _log('%s: AutoSync is off for this subtitle' % key[:8])
        return {'status': 'off', 'path': None, 'msg': _t('المزامنة موقّفة لهذي الترجمة')}
    a = _analyze_core(raw, name, media_url, key, ext, use_marker)
    try:
        if a['status'] in ('synced', 'in_sync', 'unsure', 'noref', 'few'):
            applied = _read_bytes(a['path']) if (a['status'] == 'synced' and a.get('path')) else None
            note_result(raw, media_url, a.get('res'), a['status'], a.get('via') or '', name, applied)
    except Exception as e:
        _log('result not kept: %s' % e, xbmc.LOGWARNING)
    return a


def _analyze_core(raw, name, media_url, key, ext, use_marker=True):
    """AUTOSYNC_V573: قلب المزامنة، مشترك بين الطابور والزر اليدوي.
    يرجّع dict: status = cached | known | few | noref | in_sync | unsure | synced، و path للنسخة المتزامنة، و msg."""
    cached = os.path.join(CACHE_DIR, key + ext)
    marker = os.path.join(CACHE_DIR, key + '.skip2')
    if os.path.exists(cached) and os.path.getsize(cached) > 20:
        _log('%s: cache hit' % key[:8])
        return {'status': 'cached', 'path': cached, 'msg': _t('طبّقت نسخة متزامنة محفوظة لهذي الترجمة')}
    if use_marker and os.path.exists(marker):
        _log('%s: known result, original kept' % key[:8])
        try:
            with io.open(marker, 'r', encoding='utf-8') as f:
                known = f.read().strip()
        except Exception:
            known = ''
        return {'status': 'known', 'path': None, 'msg': (known or _t('ما انضبطت في المرة الماضية، خليت الأصل')) + _t(' (نفس نتيجة قبل)')}

    starts = dexalign.parse_starts(raw, name)
    if len(starts) < 30:
        _log('%s: only %d timed lines, original kept' % (key[:8], len(starts)))
        return {'status': 'few', 'path': None, 'msg': _t('الترجمة سطورها قليلة (%d) وما تكفي للمطابقة') % len(starts)}
    ref, from_mem = _reference(media_url)
    if not ref['ok']:
        _log('%s: no reference (%s %s) %s' % (key[:8], ref.get('reason'), ref.get('detail') or '',
                                              '' if from_mem else dexcues.fmt_stats(ref.get('stats'))))
        shared, timeline = _share_lookup(media_url, raw, name)
        if shared:
            out = _transform(raw, shared, name)
            _write_bytes(cached, out)
            _log('%s: shared fix applied (%s)' % (key[:8], 'parts' if shared.get('segments') else '%+dms' % shared['offset_ms']))
            return {'status': 'synced', 'path': cached, 'res': shared, 'via': 'server',
                    'msg': _t('طبّقت مزامنة مشتركة لنفس النسخة من DexWorld')}
        if len(timeline) >= 30:
            # the release's reference from another device that read the file: aligned as our own
            ref = {'ok': True, 'starts': sorted(timeline), 'stats': None, 'via': 'shared',
                   'track': {'number': '-', 'lang': 'shared', 'codec': 'DexWorld', 'cues': len(timeline),
                             'estimated': 0, 'name': '', 'kind': 'text'}}
            from_mem = True
        else:
            eng = _english_reference(media_url)
            if eng:
                ref, from_mem = eng, True
        if not ref.get('ok'):
            heard = _whisper_reference(media_url)   # v5.10.607: Whisper with the viewer's key, slid like the sound
            if heard:
                return _analyze_sound(raw, name, key, ext, cached, marker, heard, media_url)
            sref = _sound_reference(media_url)
            if sref.get('ok'):
                return _analyze_sound(raw, name, key, ext, cached, marker, sref, media_url)
            reason = sref.get('reason') if sref.get('reason') in _REASONS else ref.get('reason')
            return {'status': 'noref', 'path': None, 'msg': _reason_text(reason) + _t('، خليت الترجمة كما هي')}
    tr = ref['track']
    t1 = time.time()
    res = dexalign.align(ref['starts'], starts)
    min_match = _setting_int('autosync_min_match', 45, 20, 95) / 100.0
    decision = dexalign.decide(res, min_match=min_match)
    res, decision = _segmented(res, ref['starts'], starts, decision, min_match)
    _log('%s: ref #%s %s %s %d %s%s %s | match %d%% rival %d%% offset %dms scale %.6f align %.2fs -> %s' % (
        key[:8], tr['number'], tr['lang'], tr['codec'], tr['cues'],
        'image events' if tr.get('kind') == 'image' else 'cues',
        (', %d estimated' % tr['estimated']) if tr['estimated'] and tr.get('kind') != 'image' else '',
        '(index cached)' if from_mem else dexcues.fmt_stats(ref.get('stats')),
        round(res['matched'] * 100), round(res['rival'] * 100), res['offset_ms'], res['scale'],
        time.time() - t1, decision))
    if decision != 'sync':
        pct = round(res['matched'] * 100)
        if decision == 'in_sync' and ref.get('via') not in ('shared', 'english', 'whisper'):
            # 5.10.605: a subtitle found in time is worth sharing too (others can use it as it is),
            # and the release's reference times with it
            _share_report(media_url, raw, name, {'scale': 1.0, 'offset_ms': 0, 'matched': res['matched'],
                                                  'rival': res['rival']}, 'embedded', ref['starts'])
        if decision == 'in_sync':
            why = _t('الترجمة مضبوطة أصلاً (تطابق %d%%)') % pct
        elif res.get('reason'):
            why = _t('ما لقيت تطابق بين الترجمة والملف، خليت الأصل')
        elif res['matched'] < min_match:
            why = _t('التطابق %d%% أقل من %d%% المطلوبة، غالباً الترجمة لنسخة ثانية، خليت الأصل') % (pct, round(min_match * 100))
        else:
            why = _t('التطابق %d%% بس مو واضح عن البدائل، خليت الأصل') % pct
        try:
            with io.open(marker, 'w', encoding='utf-8') as f:
                f.write(why)
        except Exception:
            pass
        return {'status': 'in_sync' if decision == 'in_sync' else 'unsure', 'path': None, 'msg': why,
                'res': res, 'via': ref.get('via') or 'file'}
    res = _lines(res, ref['starts'], raw, name)
    out = _transform(raw, res, name)
    _write_bytes(cached, out)
    via = ref.get('via')
    _share_report(media_url, raw, name, res, {'shared': 'server', 'english': 'english', 'whisper': 'speech'}.get(via, 'embedded'),
                  None if via in ('shared', 'english', 'whisper') else ref['starts'])
    return {'status': 'synced', 'path': cached, 'res': res, 'via': via or 'file',
            'msg': _t('%s (تطابق %d%%)') % (_describe(res, starts), round(res['matched'] * 100))}


def _starts_text(res):
    """v5.10.669: the line starts' say, for the log (what a field log is read by)."""
    if res.get('starts_s') is None:
        return 'starts: too few (%s)' % res.get('starts_n', '-')
    return 'starts %s of %s on a voice starting, s %.1f (next %.1f, own %s)%s%s' % (
        res.get('starts_hits'), res.get('starts_n'), res['starts_s'], res.get('starts_rival_s') or 0.0,
        ('%.1f' % res['starts_own_s']) if res.get('starts_own_s') is not None else '-',
        (' ' + res['starts']) if res.get('starts') else '', ' VETO' if res.get('starts_veto') else '')


def _analyze_sound(raw, name, key, ext, cached, marker, sref, media_url=''):
    """v5.10.597: _analyze's end with the film's sound as the reference."""
    t1 = time.time()
    res, decision = _by_sound(raw, name, sref)
    _log('%s: sound ref (%d pieces, speech %d%%) | match %d%% rival %d%% own %d%% offset %dms scale %.6f '
         'align %.2fs -> %s | %s' % (key[:8], len(sref['pieces']), round(sref['speech'] * 100), round(res['matched'] * 100),
                                     round(res['rival'] * 100), round(res['identity'] * 100), res['offset_ms'],
                                     res['scale'], time.time() - t1, decision + (' (fps)' if res.get('fps_prior') else ''),
                                     _starts_text(res)))
    heard = sref.get('via') or 'sound'
    if decision == 'in_sync':
        return {'status': 'in_sync', 'path': None, 'msg': _t('الترجمة مضبوطة على كلام الفيلم'), 'res': res, 'via': heard}
    if decision != 'sync':
        why = _t('ما قدرت أطابق الترجمة على كلام الفيلم بثقة، خليت الأصل')
        try:
            with io.open(marker, 'w', encoding='utf-8') as f:
                f.write(why)
        except Exception:
            pass
        return {'status': 'unsure', 'path': None, 'msg': why, 'res': res, 'via': heard}
    out = dexalign.apply_transform(raw, res['scale'], res['offset_ms'], name)
    _write_bytes(cached, out)
    if media_url:
        _share_report(media_url, raw, name, res, 'speech')
    return {'status': 'synced', 'path': cached, 'res': res, 'via': heard,
            'msg': _t('%s على كلام الفيلم') % _describe(res, None)}


def _process_job(job, player):
    key = job.get('key', '')
    subtitle_path = job.get('subtitle_path') or ''
    media_url = job.get('media_url') or ''
    if not (subtitle_path and os.path.exists(subtitle_path) and _media_kind(media_url)):
        return False
    if not _still_same_playback(player, job):
        _log('drop stale job %s' % key[:8])
        return False
    if not _is_latest(job):
        _log('drop %s: a newer subtitle was chosen' % key[:8])
        return False
    raw = _read_bytes(subtitle_path)
    if not raw or len(raw) > _MAX_SUB_BYTES or hashlib.sha1(raw).hexdigest() != job.get('sub_hash'):
        _log('drop %s: subtitle file changed or unreadable' % key[:8])
        return False
    t0 = time.time()
    a = _analyze(raw, os.path.basename(subtitle_path), media_url, key, _sub_ext(subtitle_path))
    if a['status'] == 'off':
        return False
    if a['status'] in ('cached', 'synced'):
        if not _still_same_playback(player, job):
            return False
        if not _is_latest(job):
            _log('%s: synced, but a newer subtitle was chosen; not applied' % key[:8])
            return False
        try:
            with io.open(os.path.join(QUEUE_DIR, '%s.json' % key), 'r', encoding='utf-8') as f:
                job['source'] = json.load(f).get('source') or job.get('source')
        except Exception:
            pass
        if _viewer_moved(job):
            _log('%s: synced, but the viewer changed or hid the subtitle; not applied' % key[:8])
            return False
        try:
            _apply(player, a['path'])
        except Exception as e:
            _log('apply failed: %s' % e, xbmc.LOGWARNING)
            return False
        _log('%s: applied in %.1fs (%s)' % (key[:8], time.time() - t0, job.get('origin') or 'dexsubs'))
        _job_notify(job, a['msg'], 'applied')
        try:   # DEVICE_SYNCED_V1: the synced text goes to DexWorld once (translated / kept, and saved for this release)
            from . import share_synced
            share_synced.send(a['path'], job, media_url)
        except Exception as e:
            _log('share skipped: %s' % e)
        return True
    if _is_latest(job):
        _job_notify(job, a['msg'], 'info' if a['status'] == 'in_sync' else 'skip')
    return False


def sync_now(subtitle_path, media_url, name='', progress=None):
    """AUTOSYNC_V573: مزامنة فورية لزر «زامن الترجمة الشغالة».
    ما تلمس المشغل: كودي نفسه يطبّق الملف اللي يرجع من نافذة الترجمات."""
    if not _media_kind(media_url):
        return {'status': 'nomedia', 'path': None, 'msg': _t('المصدر بث مباشر أو ملف ما ينقرى فهرسه (مو MKV)، فما فيه مزامنة')}
    try:
        raw = _read_bytes(subtitle_path)
    except Exception:
        raw = b''
    if not raw or len(raw) > _MAX_SUB_BYTES:
        return {'status': 'bad', 'path': None, 'msg': _t('ما قدرت أقرأ ملف الترجمة')}
    key = _job_key(hashlib.sha1(raw).hexdigest(), media_url)
    _mark_latest(media_url, key)  # أي مهمة أقدم بالطابور ما تغلب هذا الاختيار
    if progress:
        try:
            progress(35, _t('أقرأ توقيت الفيديو وأطابق عليه…'))
        except Exception:
            pass
    a = _analyze(raw, name or os.path.basename(subtitle_path), media_url, key, _sub_ext(subtitle_path), use_marker=False)
    _log('%s: manual sync -> %s' % (key[:8], a['status']))
    return a


# ── AUTOSYNC_V573: الملفات اللي نرجّعها لكودي بنفسنا ما يعيد مراقب الترجمات معالجتها ──
# ── AUTOPICK_V576 (vendored from DexSubtitles 5.7.6 for Dex Hub 5.10.290): scoring without
#    applying, for the player buttons (subsync/osdflow.py) ──
def reference(media_url):
    """مرجع التوقيت من فهرس الفيديو (بذاكرة نفس الفيديو). {'ok': False, 'reason': ...} لو ما فيه."""
    if not _media_kind(media_url):
        return {'ok': False, 'reason': 'nomedia'}
    try:
        ref = _reference(media_url)[0]
        if ref.get('ok'):
            return ref
        eng = _english_reference(media_url)      # 5.10.601: an English subtitle of this release
        if eng:
            return eng
        heard = _whisper_reference(media_url)    # v5.10.607: Whisper, with the viewer's own key
        if heard:
            return heard
        sref = _sound_reference(media_url)       # v5.10.597: the film's sound
        return sref if sref.get('ok') else ref
    except Exception as e:
        _log('reference failed: %s' % e, xbmc.LOGWARNING)
        return {'ok': False, 'reason': 'error'}


def min_match():
    return _setting_int('autosync_min_match', 45, 20, 95) / 100.0


def score(raw, name, media_url, ref=None):
    """يقيّم ترجمة على مرجع الفيديو بدون ما يطبق ولا يكتب شي. يرجّع dict:
    status = bad | few | noref | unsure | in_sync | synced، matched و rival (0..1) و scale و offset_ms،
    data = النص المصحح (synced) أو الأصل (in_sync)، reason سبب غياب المرجع، desc وصف التصحيح."""
    out = {'status': 'bad', 'matched': 0.0, 'rival': 0.0, 'hits': 0, 'scale': 1.0, 'offset_ms': 0,
           'lines': 0, 'reason': '', 'data': None, 'desc': ''}
    if not raw or len(raw) > _MAX_SUB_BYTES:
        return out
    try:
        starts = dexalign.parse_starts(raw, name)
    except Exception:
        starts = []
    out['lines'] = len(starts)
    if len(starts) < 30:
        out['status'] = 'few'
        return out
    if ref is None:
        ref = reference(media_url)
    if not ref.get('ok'):
        out['status'] = 'noref'
        out['reason'] = ref.get('reason') or ''
        if media_url:
            note_result(raw, media_url, None, 'noref', '', name)      # v5.10.669: for the Sync list
        return out
    t1 = time.time()
    if ref.get('via') in ('sound', 'whisper'):
        res, decision = _by_sound(raw, name, ref)
    else:
        res = dexalign.align(ref['starts'], starts)
        decision = dexalign.decide(res, min_match=min_match())
        res, decision = _segmented(res, ref['starts'], starts, decision, min_match())
    out.update({'matched': res['matched'], 'rival': res['rival'], 'hits': res['hits'],
                'scale': res['scale'], 'offset_ms': res['offset_ms'],
                'via': ref.get('via') or 'file', 'res': res})        # v5.10.669: for note_result
    if decision == 'sync':
        out['status'] = 'synced'
        if ref.get('via') not in ('sound', 'whisper'):
            res = _lines(res, ref['starts'], raw, name)
        out['data'] = _transform(raw, res, name)
        if media_url:
            _share_report(media_url, raw, name, res,
                          {'sound': 'speech', 'whisper': 'speech', 'english': 'english', 'shared': 'server'}.get(ref.get('via'), 'embedded'),
                          None if ref.get('via') in ('sound', 'whisper', 'english', 'shared') else ref.get('starts'))
        out['desc'] = _describe(res, starts) + (_t(' على كلام الفيلم') if ref.get('via') in ('sound', 'whisper') else '')
    elif decision == 'in_sync':
        out['status'] = 'in_sync'
        out['data'] = raw
    else:
        out['status'] = 'unsure'
    _log('score %s: match %d%% rival %d%% offset %dms scale %.6f align %.2fs -> %s%s' % (
        (name or '')[:40], round(res['matched'] * 100), round(res['rival'] * 100), res['offset_ms'],
        res['scale'], time.time() - t1, out['status'],
        (' | ' + _starts_text(res)) if ref.get('via') in ('sound', 'whisper') else ''))
    if media_url:
        # v5.10.669: for the Sync list (a synced one's copy is tied to it when it is stored)
        note_result(raw, media_url, res, out['status'], out['via'], name)
    return out


def store_synced(raw, media_url, ext, data):
    """النسخة المتزامنة في الكاش بنفس مفتاح الطابور، فلو اخترت نفس الترجمة بعدين تنطبق على طول."""
    key = _job_key(hashlib.sha1(raw).hexdigest(), media_url)
    path = os.path.join(CACHE_DIR, key + (ext if ext in _SUB_EXTS else '.srt'))
    _write_bytes(path, data)
    try:
        # v5.10.669: the copy on screen leads back to the subtitle as it came (the Sync list)
        _write_bytes(os.path.join(CACHE_DIR, key + '.orig'), raw)
        _write_bytes(_applied_path(hashlib.sha1(data).hexdigest()), key.encode('ascii'))
    except Exception:
        pass
    return path


def claim_latest(raw, media_url):
    """الترجمة اللي طبقها زر المشغل هي آخر اختيار: أي مهمة أقدم بالطابور ما تنطبق فوقها."""
    try:
        _mark_latest(media_url, _job_key(hashlib.sha1(raw).hexdigest(), media_url))
    except Exception:
        pass


# ── AUTOSYNC_V573: الملفات اللي نرجّعها لكودي بنفسنا ما يعيد مراقب الترجمات معالجتها ──


def _handled_path(sub_hash):
    return os.path.join(QUEUE_DIR, 'handled_%s' % (sub_hash or '')[:24])


def note_handled(path, is_ai=False, live=False):
    """ملف رجع لكودي من DexSubtitles (اختيار من القائمة أو زر المزامنة). كودي ينسخه باسم ثاني
    (TempSubtitle أو جنب الفيديو)، فنسجل بصمة محتواه ونوعه عشان مراقب الترجمات يعرفه، حتى
    لو رجع كودي حمّل النسخة المحفوظة بعدين (ترجمة AI تبقى مستثناة لو إعدادها مطفي)."""
    now = time.time()
    try:
        raw = _read_bytes(xbmcvfs.translatePath(path or ''))
        if raw:
            _write_bytes(_handled_path(hashlib.sha1(raw).hexdigest()),
                         json.dumps({'t': now, 'ai': bool(is_ai)}).encode('ascii'))
    except Exception:
        pass
    if live:
        try:
            _write_bytes(os.path.join(QUEUE_DIR, 'last_live'), str(now).encode('ascii'))
        except Exception:
            pass


def synced_copy(sub_hash, media_url):
    """The synced copy made earlier for this subtitle on this video, or ''."""
    key = _job_key(sub_hash, media_url)
    if is_off(key):
        return ''                                    # v5.10.669: the viewer wants this one as it came
    for ext in SUB_EXTS_CACHE:
        path = os.path.join(CACHE_DIR, key + ext)
        try:
            if os.path.getsize(path) > 20:
                return path
        except OSError:
            pass
    return ''


SUB_EXTS_CACHE = ('.srt', '.vtt', '.ass', '.ssa', '.sub')


def handled_info(sub_hash):
    """{'t': وقت، 'ai': ترجمة AI؟} لو الملف رجع من DexSubtitles، وإلا None."""
    try:
        with io.open(_handled_path(sub_hash), 'r', encoding='ascii') as f:
            d = json.loads(f.read() or '{}')
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def last_live_pick_at():
    try:
        return os.path.getmtime(os.path.join(QUEUE_DIR, 'last_live'))
    except Exception:
        return 0.0


def notify_always(msg, ok):
    """تنبيه زر المزامنة: يطلع دايماً (المستخدم ضغط الزر بنفسه)، بغض النظر عن إعدادات التنبيه."""
    try:
        xbmcgui.Dialog().notification('%s AutoSync' % host.NAME, msg,
                                      xbmcgui.NOTIFICATION_INFO if ok else xbmcgui.NOTIFICATION_WARNING, 4000)
    except Exception:
        pass


def defer_notify(msg, ok):
    """تنبيه زر المزامنة تعرضه خدمة الإضافة بعد ثانية (بعد تنبيه كودي «Failed to download subtitle»
    لما الزر يطبق الترجمة بنفسه وما يرجع ملف لنافذة الترجمات)."""
    try:
        _write_bytes(os.path.join(QUEUE_DIR, 'notice'),
                     json.dumps({'t': time.time(), 'msg': str(msg), 'ok': bool(ok)}, ensure_ascii=False).encode('utf-8'))
    except Exception:
        notify_always(msg, ok)


def flush_notice():
    p = os.path.join(QUEUE_DIR, 'notice')
    try:
        if not os.path.exists(p) or time.time() - os.path.getmtime(p) < 0.8:
            return
        with io.open(p, 'r', encoding='utf-8') as f:
            d = json.loads(f.read() or '{}')
        os.remove(p)
        if time.time() - float(d.get('t') or 0) < 120:
            notify_always(d.get('msg') or '', bool(d.get('ok')))
    except Exception:
        try:
            os.remove(p)
        except Exception:
            pass


def _run_job_thread(job, player, path, key):
    try:
        _process_job(job, player)
    except Exception as e:
        _log('job %s failed: %s' % (key[:8], e), xbmc.LOGWARNING)
    finally:
        with _WORK_LOCK:
            try:
                os.remove(path)
            except Exception:
                pass
            _RUNNING.discard(key)


def _clean_cache():
    now = time.time()
    if now - _LAST_CLEAN[0] < 3600:
        return
    _LAST_CLEAN[0] = now
    try:
        for n in os.listdir(CACHE_DIR):
            p = os.path.join(CACHE_DIR, n)
            if now - os.path.getmtime(p) > 7 * 86400:
                os.remove(p)
    except Exception:
        pass
    # AUTOSYNC_V573: علامات الملفات المعالجة ونسخ مراقب الترجمات
    for folder, prefix, age in ((QUEUE_DIR, 'handled_', 7 * 86400), (WATCH_DIR, '', 2 * 86400)):
        try:
            for n in os.listdir(folder):
                p = os.path.join(folder, n)
                if n.startswith(prefix) and now - os.path.getmtime(p) > age:
                    os.remove(p)
        except Exception:
            pass


def process_queue_once(player):
    """يبدأ مهمة وحدة على الأكثر بدون ما يوقف حلقة خدمة Kodi."""
    if not _setting_bool('autosync_enabled', True):
        return False
    _clean_cache()
    with _WORK_LOCK:
        if _RUNNING:
            return False
        try:
            names = [x for x in os.listdir(QUEUE_DIR) if x.endswith('.json')]
        except Exception:
            names = []
        now = time.time()
        jobs = []
        for name in names:
            path = os.path.join(QUEUE_DIR, name)
            try:
                with io.open(path, 'r', encoding='utf-8') as f:
                    jobs.append((name, path, json.load(f)))
            except Exception:
                try:
                    os.remove(path)
                except Exception:
                    pass
        # AUTOSYNC_V572: الأحدث أول، والأقدم ينحذف لحاله لأنه ما عاد آخر اختيار
        jobs.sort(key=lambda x: -float(x[2].get('created_at') or 0))
        for name, path, job in jobs:
            created = float(job.get('created_at') or now)
            if now - created > _JOB_TTL or int(job.get('v') or 1) < 2:
                try:
                    os.remove(path)
                except Exception:
                    pass
                continue
            if now - created < _MIN_JOB_AGE:
                continue
            key = job.get('key') or name
            _RUNNING.add(key)
            threading.Thread(target=_run_job_thread, args=(job, player, path, key), daemon=True).start()
            return True
    return False
