# -*- coding: utf-8 -*-
"""What the Sync subtitle list says about the subtitle on screen (Dex Hub 5.10.669).

The list's first row tells what happened to the subtitle on screen: what it was timed by
(the subtitle inside the file, an English subtitle of the same release, DexWorld's
reference, the film's speech), how far it was moved or which frame-rate difference was
fixed, the match, and with the film's sound how many of its lines begin where a voice
begins. Under it the list offers what fits that state:

  * time it by the film's sound instead of the file's own subtitle, or back again (the
    file's subtitle is the better clock when it belongs to the film; a release muxed with
    a subtitle of another cut is the case the sound settles);
  * AutoSync off for this one subtitle on this video (it goes back to the timing it came
    with and is left alone; the other subtitles keep syncing), and on again.

state() is cheap enough for a list: the playing subtitle's file is looked for on this
device only (never a network folder), and nothing is analysed.
"""
import os
import time

import xbmc

from . import autosync
from . import dexwatch

_FPS = ((25.0 / 23.976, '23.976 / 25'), (25.0 / 24.0, '24 / 25'), (24.0 / 23.976, '23.976 / 24'))


def _is_ar():
    try:
        from ..i18n import is_english
        return not is_english()
    except Exception:
        return True


def T(ar, en):
    return ar if _is_ar() else en


def via_name(via, short=False):
    names = {
        'file': (T('ترجمة الملف', "the file's subtitle"), T('الترجمة المدمجة في الملف', "the file's own subtitle")),
        'remux': (T('REMUX القرص', "the disc's REMUX"), T('نسخة REMUX من القرص', "a REMUX of the disc")),
        'shared': (T('مرجع DexWorld', "DexWorld's reference"),
                   T('مرجع DexWorld لنفس النسخة', "DexWorld's reference for this release")),
        'server': (T('مزامنة DexWorld', "DexWorld's sync"),
                   T('مزامنة محفوظة في DexWorld لنفس النسخة', 'a sync DexWorld keeps for this release')),
        'english': (T('ترجمة إنجليزية للنسخة', 'an English subtitle'),
                    T('ترجمة إنجليزية لنفس النسخة', 'an English subtitle of this release')),
        'whisper': (T('كلام الفيلم', "the film's speech"), T('كلام الفيلم (Whisper)', "the film's speech (Whisper)")),
        'sound': (T('صوت الفيلم', "the film's sound"), T('صوت الفيلم', "the film's sound")),
    }
    pair = names.get(str(via or ''), (T('توقيت الملف', "the file's timing"),) * 2)
    return pair[0] if short else pair[1]


def _move(info):
    if info.get('parts'):
        return T('صحّحتها على %d أجزاء' % info['parts'], 'fixed in %d parts' % info['parts'])
    sc = float(info.get('scale') or 1.0)
    if abs(sc - 1.0) > 0.0005:
        for ratio, label in _FPS:
            if abs(sc - ratio) < 0.002 or abs(sc - 1.0 / ratio) < 0.002:
                return T('صحّحت فرق السرعة %s' % label, 'fixed the %s fps speed' % label)
        return T('صحّحت فرق السرعة', 'fixed the speed')
    sec = abs(int(info.get('offset_ms') or 0)) / 1000.0
    if int(info.get('offset_ms') or 0) < 0:
        return T('قدّمتها %.1f ث' % sec, 'moved %.1fs earlier' % sec)
    return T('أخّرتها %.1f ث' % sec, 'moved %.1fs later' % sec)


def _pct(info):
    return int(round(float(info.get('matched') or 0) * 100))


def _stats(info, short=True):
    """With the film's sound: the lines that begin where a voice begins. Else the match."""
    if info.get('via') in ('sound', 'whisper'):
        if info.get('starts_n') and info.get('starts_hits') is not None:
            pair = (info['starts_hits'], info['starts_n'])
            if short:
                return [T('%d من %d سطر مع الكلام' % pair, '%d of %d lines on a voice' % pair)]
            return [T('%d من %d سطر يبدأ مع بداية كلام في المقاطع المسموعة' % pair,
                      '%d of %d lines begin where a voice begins, in the pieces listened to' % pair)]
        return []
    return [T('تطابق %d%%' % _pct(info), '%d%% match' % _pct(info))] if _pct(info) else []


def state():
    """{'kind': 'novideo' | 'nosub' | 'embedded' | 'unknown' | 'known', 'media', 'name', and for
    'known' autosync.result_for's fields (status, via, key, role, off...)}."""
    out = {'kind': 'novideo', 'media': '', 'name': ''}
    try:
        player = xbmc.Player()
        if not player.isPlayingVideo():
            return out
        media = player.getPlayingFile()
    except Exception:
        return out
    out['media'] = media
    cur = dexwatch.current_subtitle()
    if not cur or cur.get('index') is None or not cur.get('enabled'):
        out['kind'] = 'nosub'
        return out
    if not cur.get('external'):
        out['kind'] = 'embedded'
        return out
    out['kind'] = 'unknown'
    try:
        since = time.time() - 6 * 3600
        cands = dexwatch.collect(media, since=since, own_dir=autosync.TEMP_DIR, deep_since=since, network=False)
        pick = dexwatch.identify(cur, cands, media)[0]
        if not pick or not dexwatch._is_local(pick['path']):
            return out
        with open(pick['path'], 'rb') as f:
            raw = f.read(autosync._MAX_SUB_BYTES + 1)
        if not raw or len(raw) > autosync._MAX_SUB_BYTES:
            return out
        info = autosync.result_for(raw, media)
    except Exception as e:
        xbmc.log('[DexHub] sync list: the playing subtitle was not read: %s' % e, xbmc.LOGWARNING)
        return out
    out.update(info)
    out['kind'] = 'known'
    out['name'] = os.path.splitext(str(info.get('name') or pick['name']))[0]
    return out


def headline(st, short=True):
    """The first row's two lines: what the subtitle on screen is, then the figures. A row has one
    narrow line each, so both are short; details() says the same in full."""
    kind = st.get('kind')
    if kind == 'novideo':
        return T('ما فيه فيديو شغال', 'No video is playing'), ''
    if kind == 'nosub':
        return T('ما فيه ترجمة على الشاشة', 'No subtitle on screen'), ''
    if kind == 'embedded':
        return (T('الترجمة مدمجة في الملف', 'The subtitle is inside the file'),
                T('توقيتها منه، ما تحتاج مزامنة', 'Timed with it; nothing to sync'))
    if st.get('off'):
        return (T('المزامنة موقّفة لهذي الترجمة', 'AutoSync is off for this subtitle'),
                T('بتوقيتها الأصلي على هذا الفيديو', 'It has the timing it came with'))
    status = st.get('status')
    if kind == 'unknown' or not status:
        return (T('الترجمة ما انفحصت بعد', 'Not checked yet'),
                T('«مزامنة الترجمة الحالية» تفحصها', 'Sync the current subtitle checks it'))
    by = via_name(st.get('via'), short)
    if status == 'synced':
        return T('متزامنة على %s' % by, 'Synced to %s' % by), u' · '.join([_move(st)] + _stats(st, short))
    if status == 'in_sync':
        return (T('مضبوطة أصلاً', 'Already in time'),
                u' · '.join([T('على %s' % by, 'with %s' % by)] + _stats(st, short)))
    if status == 'unsure':
        if st.get('via') in ('sound', 'whisper'):
            return (T('ما انضبطت، باقية كما هي', 'Not synced; left as it is'),
                    T('%s ما حسم توقيتها' % by, '%s did not settle its timing' % by))
        return (T('ما انضبطت، باقية كما هي', 'Not synced; left as it is'),
                T('على %s: التطابق %d%% مو واضح' % (by, _pct(st)), 'by %s: %d%% match is not clear' % (by, _pct(st))))
    if status == 'few':
        return T('ما انضبطت، باقية كما هي', 'Not synced; left as it is'), T('سطورها قليلة للمطابقة', 'Too few lines to match')
    return (T('ما انضبطت، باقية كما هي', 'Not synced; left as it is'),
            T('ما فيه مرجع توقيت لهذا الفيديو', 'No timing reference for this video'))


def details(st):
    """The same in full, for a click on the row."""
    one, two = headline(st, short=False)
    rows = [x for x in (one, two) if x]
    if st.get('kind') == 'known':
        if st.get('name'):
            rows.insert(0, '[B]%s[/B]' % st['name'])
        if st.get('status') in ('synced', 'in_sync', 'unsure') and st.get('via') in ('sound', 'whisper'):
            rows.append(T('وقت سطورها على الكلام فوق الصدفة: %d%%' % _pct(st),
                          'Its lines on speech beyond chance: %d%%' % _pct(st)))
            agree, judged = st.get('pieces_agree'), st.get('pieces_judged')
            if st.get('status') == 'synced' and judged and not st.get('parts'):
                rows.append(T('التوقيت ثابت في %d من %d مقاطع مسموعة' % (agree or 0, judged),
                              'The timing holds in %d of the %d pieces listened to' % (agree or 0, judged)))
                if judged - (agree or 0) >= 2:
                    rows.append(T('لو اختلف التوقيت في جزء من الفيلم فالترجمة لنسخة ثانية (مشهد زايد أو ناقص)',
                                  'If part of the film is off, the subtitle is of another cut (a scene more or less)'))
        when = float(st.get('t') or 0)
        if when and not st.get('off'):
            mins = max(0, int((time.time() - when) // 60))
            rows.append(T('انفحصت قبل %d دقيقة' % mins, 'Checked %d min ago' % mins) if mins
                        else T('انفحصت الحين', 'Checked just now'))
    return u'\n'.join(rows)


def sound_tool():
    """A sound decoder is on this device (its file is there; it is only run when a sync asks)."""
    try:
        from . import soundref
        return any(os.path.isfile(p) and os.access(p, os.X_OK) for p in soundref._candidates())
    except Exception:
        return False


def options(st):
    """The rows that fit the subtitle on screen: [(option, line, second line)...]."""
    if st.get('kind') not in ('known', 'unknown'):
        return []
    rows = []
    if st.get('off'):
        return [('off', T('شغّل المزامنة لهذي الترجمة', 'AutoSync on for this subtitle'),
                 T('تتزامن الحين، وتلقائياً بعدها', 'It syncs now, and on its own after'))]
    if st.get('via') in ('sound', 'whisper'):
        rows.append(('file', T('زامنها على ترجمة الملف', "Sync it to the file's subtitle"),
                     T('بدل صوت الفيلم', "Instead of the film's sound")))
    elif sound_tool():
        rows.append(('sound', T('زامنها على صوت الفيلم', "Sync it to the film's sound"),
                     T('لو ترجمة الملف نفسها لنسخة ثانية', "When the file's own subtitle is of another cut")))
    rows.append(('off', T('وقّف المزامنة لهذي الترجمة', 'AutoSync off for this subtitle'),
                 T('ترجع لتوقيتها الأصلي على هذا الفيديو', 'Back to the timing it came with, on this video')))
    return rows
