# -*- coding: utf-8 -*-
"""The player's subtitles and audio: one panel on the right (v5.10.451,
after Nuvio Arc's track panel; one page with a side page before). The
Subtitles and Audio buttons open it on their own tracks.

Subtitles, the tracks view:
  شكل الترجمة      the settings view in the same panel: show, delay, auto
                   sync, the ready looks, font, size, colour... (Kodi's own
                   subtitle settings, applied to the line on screen)
  بحث عن ترجمة     the add-ons and Kodi's subtitle services, in the panel
  بدون ترجمة
  then one row per language (its flag, name and how many): your languages
  first, the others by name, an unknown language last. OK on a language
  lists its subtitles (the file's own first, then the add-ons' results,
  asked as the panel opens); a language with one subtitle takes it at once.
Audio, the tracks view: ضبط الصوت (delay, volume, amplification,
passthrough, stereo upmix, Kodi's audio dialog), then every track in the
file's order with its flag, details and channel and codec badges.

Back goes from a language to the languages, from the settings or the
search to the tracks, then closes. A Dex Hub window (WindowXMLDialog,
dexhub_subtitles.xml): Left and Right change a settings row in this
window's own Python. Delay, position and amplification are player actions
sent to the application (Kodi's player controller listens there).
"""
import os
import re
import threading
import time

import xbmc
import xbmcgui

from . import common as C
from . import substyle as S

LEFT, RIGHT, UP, DOWN = 1, 2, 3, 4
# 18: over a video a TV remote's Back (CEC) comes as FullScreen, from Dex Hub's own keymap
CLOSE = (92, 10, 13, 18, 216, 247, 257, 275, 61448, 61467)
MAIN, SIDE, HEAD, DEX, KODI = 100, 200, 210, 220, 300
PROVIDER = 'dhs.subpage.provider'
BACK_ICON = 'dexhub/osd/legacy/chevron-left.png'

_AR = {'ar': 'العربية', 'en': 'الإنجليزية', 'fr': 'الفرنسية', 'es': 'الإسبانية', 'de': 'الألمانية',
       'it': 'الإيطالية', 'tr': 'التركية', 'fa': 'الفارسية', 'ur': 'الأردية', 'hi': 'الهندية', 'ru': 'الروسية',
       'pt': 'البرتغالية', 'nl': 'الهولندية', 'ja': 'اليابانية', 'ko': 'الكورية', 'zh': 'الصينية',
       'id': 'الإندونيسية', 'ms': 'الملايوية', 'he': 'العبرية', 'el': 'اليونانية', 'pl': 'البولندية',
       'sv': 'السويدية', 'no': 'النرويجية', 'da': 'الدنماركية', 'fi': 'الفنلندية', 'ro': 'الرومانية',
       'hu': 'المجرية', 'cs': 'التشيكية', 'th': 'التايلاندية', 'vi': 'الفيتنامية', 'bn': 'البنغالية',
       'uk': 'الأوكرانية', 'bg': 'البلغارية', 'hr': 'الكرواتية', 'sr': 'الصربية'}


def _t(ar, en):
    return S._t(ar, en)


def _english():
    return bool(_t('', 'en'))


def _rpc(method, params=None):
    return S._rpc(method, params)


def _player_id():
    for player in (_rpc('Player.GetActivePlayers').get('result') or []):
        if player.get('type') == 'video':
            return player.get('playerid', 1)
    return 1


def _props(*names):
    return (_rpc('Player.GetProperties', {'playerid': _player_id(), 'properties': list(names)})
            .get('result') or {})


def _code(value):
    """ISO 639-1 of a track's language ('ara', 'Arabic', 'ar-SA' -> 'ar')."""
    text = str(value or '').strip()
    if not text:
        return 'und'
    try:
        from ..playback.subtitle_files import _normalize_lang
        key = _normalize_lang(text)
        # it hands back the text itself when it knows no language in it
        if key and key != 'und' and re.match(r'^[a-z]{2,3}(-[a-z]{2})?$', key):
            return key
    except Exception:
        pass
    try:
        short = xbmc.convertLanguage(text.split('-')[0], xbmc.ISO_639_1)
        if short:
            return short.lower()
    except Exception:
        pass
    return 'und'


def _lang_label(code):
    if not code or code == 'und':
        return _t('لغة غير معروفة', 'Unknown language')
    if not _english() and code in _AR:
        return _AR[code]
    try:
        return xbmc.convertLanguage(code, xbmc.ENGLISH_NAME) or code.upper()
    except Exception:
        return code.upper()


def _flag_for(code):
    """A language's flag (v5.10.451); a globe when it is not known."""
    from . import streamrows
    if code in streamrows.OWN_FLAGS:
        return streamrows.OWN_FLAGS[code]
    if code and code in streamrows.FLAGS:
        return streamrows.FLAG_DIR + code + '.png'
    return 'dexhub/osd/legacy/globe.png'


def _preferred():
    try:
        from ..playback.subtitle_files import _preferred_subtitle_lang_keys
        keys = [k for k in _preferred_subtitle_lang_keys() if k]
        if keys:
            return keys
    except Exception:
        pass
    return ['ar', 'en']


def _clean_name(name):
    text = str(name or '').strip()
    for tail in ('(External)', '(خارجية)'):
        if text.endswith(tail):
            text = text[:-len(tail)].strip()
    for ext in ('.srt', '.ass', '.ssa', '.vtt', '.sub'):
        if text.lower().endswith(ext):
            text = text[:-len(ext)]
    # flags (regional indicator pairs) and other emoji
    text = ''.join(ch for ch in text if not (0x1F1E6 <= ord(ch) <= 0x1F1FF or 0x1F300 <= ord(ch) <= 0x1FAFF
                                              or 0x2600 <= ord(ch) <= 0x27BF or ord(ch) in (0xFE0F, 0x200D)))
    try:
        from ..subtitle_service import _clean
        text = _clean(text, text)
    except Exception:
        pass
    return text.strip(' -·') or ''


_GENERIC = re.compile(r'(?i)^(?:srt|ass|ssa|vtt|sub|subs|subtitle|subtitles|external|embedded|forced|sdh|cc|hi|ai|'
                      r'utf8|utf|[a-z]{2,3}|v\d+|\d+)$')


def _release_name(name, provider, lang):
    """The subtitle's own name when it has one ('' when it is only the
    add-on, the language and the format: most Stremio add-ons give none)."""
    from . import streamrows
    text = str(name or '').strip()
    if not text:
        return ''
    words = re.findall(r'[^\W_]+', text.lower(), re.UNICODE)
    drop = set(re.findall(r'[^\W_]+', str(provider or '').lower(), re.UNICODE))
    drop.update(streamrows._NAMES)
    drop.update((_lang_label(lang).lower(), str(lang or '').lower()))
    left = [w for w in words if w not in drop and not _GENERIC.match(w)]
    return text if len(''.join(left)) >= 3 else ''


def _readable(name):
    """v5.10.323: a release's dotted file name with spaces, so the page can
    wrap it and show it whole (Widows.Bay.S01E02.1080p -> Widows Bay S01E02 1080p)."""
    text = re.sub(r'\.(srt|ass|ssa|vtt|sub|zip)$', '', str(name or '').strip(), flags=re.I)

    def spaced(word):
        word = re.sub(r'[._](?=\d{3,4}p\b)', ' ', word, flags=re.I)
        return re.sub(r'(?<!\d)[._](?!\d)|(?<=\d)[._](?=\D)|(?<=\D)[._](?=\d)|_', ' ', word)
    if text.count(' ') <= 1 and (text.count('.') + text.count('_')) >= 2:
        text = spaced(text)
    else:
        # v5.10.585: a dotted file name inside a longer name ("OpenSubtitles ·
        # SRT · The.Odyssey.2026.1080p...") gets spaces too: Kodi breaks a
        # line only at a space, so one long word was cut at the panel's edge
        text = ' '.join(spaced(w) if (w.count('.') + w.count('_')) >= 2 else w for w in text.split(' '))
    return re.sub(r'\s+', ' ', text).strip()


def _text_width(text, size=24):
    """Roughly how wide a text is in the panel's font (InterArabic at 24)."""
    width = 0.0
    for ch in text:
        if ch == ' ':
            width += 6.5
        elif ch.isdigit() or ch.isupper():
            width += 15.0
        elif ch in '.,:;·•|!()[]-_/\'"':
            width += 8.0
        else:
            width += 12.5
    return width * size / 24.0


def _lines(text, width):
    """v5.10.585: how many lines a name takes at a width, wrapped at spaces
    as Kodi wraps it (the focused row grows to show the whole name)."""
    lines, used = 1, 0.0
    space = _text_width(' ')
    for word in str(text or '').split():
        w = _text_width(word) * 1.12
        if used and used + space + w > width:
            lines += 1
            used = w
        else:
            used += (space if used else 0) + w
    return lines


SHIFT = 'subtitle_shift_steps'


def _shift_steps():
    try:
        from ..settings_cache import cached_addon
        return int(cached_addon().getSetting(SHIFT) or 0)
    except Exception:
        return 0


def _shift_save(value):
    try:
        from ..settings_cache import cached_addon, invalidate
        cached_addon().setSetting(SHIFT, str(int(value)))
        invalidate()
    except Exception:
        pass


def _shift_text(value):
    """0 where it started, +3 three steps up, -2 two down (the row's own
    arrows say Left and Right change it)."""
    return '%+d' % value if value else '0'


def _act(name):
    """A player action, to the application (Kodi's player controller listens
    there), waited for; its slider is closed again, the page shows the value."""
    xbmc.executebuiltin('Action(%s)' % name, True)
    xbmc.executebuiltin('Dialog.Close(sliderdialog,true)')


# Kodi moves a subtitle by speed: one pixel on the first action, nothing for a
# second one in the same frame, then faster while actions come within 200 ms.
# 5 actions 120 ms apart are about 13 pixels, a step you can see
SHIFT_ACTIONS, SHIFT_GAP, SHIFT_PIXELS = 5, 120, 12
QUIET = 'dh.sub.quiet'  # skin: DialogSlider draws nothing, it dimmed the whole screen a moment


def _shift(up):
    """One press: a step anyone can see, kept for every video (save). The
    position must be Manual, the only one Kodi moves while playing."""
    if S._get('subtitles.align') != 0:
        S._set('subtitles.align', 0)
    home = xbmcgui.Window(10000)
    home.setProperty(QUIET, '1')
    name = 'subtitleshiftup' if up else 'subtitleshiftdown'
    for _action in range(SHIFT_ACTIONS):
        xbmc.executebuiltin('%s(save)' % name, True)
        xbmc.sleep(SHIFT_GAP)
    xbmc.executebuiltin('Dialog.Close(sliderdialog,true)', True)
    home.clearProperty(QUIET)


PASSTHROUGH = 'dhs.audio.passthrough'


def _passthrough():
    """Kodi's Allow passthrough. JSON-RPC answers only while the setting is
    shown in Kodi's settings (a Mac with no passthrough output hides it);
    Kodi's audio dialog shows it anyway, so it is read from guisettings.xml
    then, and the value this panel set last wins (the file is written later)."""
    value = S._get('audiooutput.passthrough')
    if value is not None:
        return bool(value)
    kept = xbmcgui.Window(10000).getProperty(PASSTHROUGH)
    if kept:
        return kept == 'true'
    try:
        import xbmcvfs
        with open(xbmcvfs.translatePath('special://profile/guisettings.xml'), encoding='utf-8') as fh:
            found = re.search(r'id="audiooutput\.passthrough"[^>]*>(\w+)<', fh.read())
        return bool(found) and found.group(1) == 'true'
    except Exception:
        return False


def _toggle_passthrough():
    now = _passthrough()
    if S._get('audiooutput.passthrough') is not None:
        S._set('audiooutput.passthrough', not now)
        xbmcgui.Window(10000).clearProperty(PASSTHROUGH)
        return
    # the hidden setting: Kodi's own switch (the action of its dialog's toggle)
    xbmc.executebuiltin('Action(AudioToggleDigital)', True)
    xbmcgui.Window(10000).setProperty(PASSTHROUGH, 'false' if now else 'true')



def _disc_offer(local):
    """v5.10.567: a subtitle file on a disc in its menus never shows; offer the main movie."""
    try:
        # v5.10.632: AutoSync gets the file itself (it cannot always tell it by Kodi's name)
        from ..subsync import dexwatch
        dexwatch.mark_page_pick(local, xbmc.Player().getPlayingFile())
    except Exception as exc:
        C.log('subtitle page: pick mark: %s' % exc, xbmc.LOGDEBUG)
    try:
        from .. import disc_menu
        disc_menu.offer(local, os.path.basename(local))
    except Exception as exc:
        C.log('subtitle page: disc offer: %s' % exc, xbmc.LOGDEBUG)

class SubtitleWindow(xbmcgui.WindowXMLDialog):

    def __init__(self, *args, **kwargs):
        super(SubtitleWindow, self).__init__(*args)
        self.section = kwargs.get('section') or ''
        self.kind = kwargs.get('kind') or 'subtitles'      # the section the page opens on
        self.side_kind = self.kind                          # whose tracks the side page lists
        self.rows = []
        self.side_rows = []
        self.side = ''              # '', 'tracks', 'online' (whose rows fill_side lists)
        self.view = 'tracks'        # 'tracks', 'settings', 'online', 'comm': what the panel shows
        self.comm_open = ''         # v5.10.675: the commentator view's open group (fox, anis, mine, shared)
        self.comm_after = None      # a commentator to start once the panel has closed (the channel restarts)
        self.power_after = ''       # v5.10.675: a power row or tool to run once the panel has closed
        self.lang = ''              # the language whose subtitles the tracks view lists
        self.list = None
        self.side_list = None
        self.found = None           # the add-ons' subtitles, while the page is open
        self.searching = False
        self.lock = threading.RLock()
        self.closed = False
        self.threads = []
        self.providers = None
        self.prov = 0
        self.query = ''
        self.head_rows = []

    # ------------------------------------------------------------ main rows
    def _audio_rows(self):
        rows = []
        rows.append({'id': 'adelay', 'label': _t('تأخير الصوت', 'Audio delay'),
                     'value': xbmc.getInfoLabel('Player.AudioDelay') or '0.000 s', 'adjust': True})
        volume = ((_rpc('Application.GetProperties', {'properties': ['volume']}).get('result') or {}).get('volume'))
        # v5.10.451: in dB as Kodi's audio dialog shows it (60 dB over the
        # range: 30 % is -42.0 dB), and the percent after it
        level = ''
        if volume is not None:
            level = ('%.1f dB  ·  %s %%' % ((float(volume) / 100.0 - 1.0) * 60.0, volume)) if volume > 0 \
                else _t('صامت', 'Muted')
        rows.append({'id': 'volume', 'label': _t('مقدار الصوت', 'Volume'),
                     'value': level, 'adjust': True,
                     'pct': max(1, min(99, int(volume or 0))) if volume is not None else 0})
        rows.append({'id': 'amp', 'label': _t('تضخيم الصوت', 'Volume amplification'), 'value': '', 'adjust': True})
        on, off = _t('مفعّل', 'On'), _t('مطفأ', 'Off')
        # v5.10.451: always there, as in Kodi's audio dialog (_passthrough)
        rows.append({'id': 'passthrough', 'label': _t('السماح بتمرير الصوت', 'Allow passthrough'),
                     'value': on if _passthrough() else off, 'adjust': True})
        value = S._get('audiooutput.stereoupmix')
        if value is not None:
            rows.append({'id': 'audiooutput.stereoupmix', 'label': _t('توسيع الستيريو', 'Stereo upmix'),
                         'value': on if value else off, 'adjust': True, 'toggle': True})
        return rows

    # ------------------------------------------------------------ the commentator (v5.10.675)
    def _comm_rows(self):
        """Dex Hub TV's commentator panel (DexCommentaryPanel.kt) in this panel: what plays and its
        delay first (Left and Right move it, as the app's -1 -0.2 +0.2 +1 and -10 -5 +5 +10 buttons),
        then the services, my sounds and the shared list, each opening under its row."""
        from .. import commentary as CM
        home = xbmcgui.Window(10000)
        record = CM.remembered(home.getProperty(CM.P_KEY)) or {}
        on = CM.through_us() and record.get('on')
        rows = [{'id': 'back', 'label': _t('رجوع للمسارات', 'Back to tracks'), 'value': '', 'flag': BACK_ICON}]
        if on:
            delay = int(record.get('delay') or 0)
            rows.append({'id': 'c_now', 'label': record.get('name') or _t('المعلق', 'Commentator'),
                         'value': _t('المعلق الحين', 'Playing now'), 'current': True})
            now = CM._seconds(delay)
            for key, step in (('c_d02', 0.2), ('c_d1', 1), ('c_d5', 5), ('c_d10', 10)):
                rows.append({'id': key, 'label': '%s  ±%g %s' % (_t('التأخير', 'Delay'), step, _t('ث', 's')),
                             'value': now, 'adjust': True})
            rows.append({'id': 'c_d0', 'label': _t('بدون تأخير', 'No delay'), 'value': '', 'opens': True})
            rows.append({'id': 'c_match', 'label': _t('مطابقة تلقائية', 'Auto match'),
                         'value': CM.match_text(CM.match_state()), 'opens': True})
            rows.append({'id': 'c_stop', 'label': _t('صوت القناة', "Channel's sound"),
                         'value': _t('يوقف المعلق', 'Stops it'), 'opens': True})
        elif record.get('url'):
            rows.append({'id': 'c_again', 'label': '%s: %s' % (_t('شغّل مرة ثانية', 'Play again'), record.get('name') or ''),
                         'value': CM._seconds(int(record.get('delay') or 0)), 'opens': True})
        remote = home.getProperty('dhs.remote.url')
        if remote:
            # v5.10.675: Dex Hub TV's phone page (commentary_phone.py), its QR on the TV
            rows.append({'id': 'c_phone', 'label': _t('تحكم من الجوال', 'From your phone'),
                         'value': remote.split('//', 1)[-1].split('/', 1)[0], 'opens': True})
        tokens = CM.tokens()
        for provider in CM.PROVIDERS:
            gid = provider['id']
            have = tokens.get(gid)
            rows.append({'id': 'g:' + gid, 'label': provider['name'],
                         'value': ('%d' % len(provider['channels'])) if have else _t('يحتاج توكن', 'Token needed'),
                         'opens': True, 'kick': _t('خدمة', 'Service')})
            if self.comm_open == gid and have:
                for n, sound in enumerate(CM.provider_sounds(provider, have)):
                    rows.append({'id': 's:%s:%d' % (gid, n), 'label': '   ' + sound['name'].split(' · ', 1)[-1],
                                 'value': '', 'current': sound['url'] == record.get('url') and on})
                rows.append({'id': 'tok:' + gid, 'label': '   ' + _t('غيّر التوكن', 'Change the token'), 'value': '', 'opens': True})
        mine = CM.mine()
        rows.append({'id': 'g:mine', 'label': _t('أصواتي', 'My sounds'), 'value': str(len(mine)), 'opens': True})
        if self.comm_open == 'mine':
            for n, sound in enumerate(mine):
                rows.append({'id': 's:mine:%d' % n, 'label': '   ' + sound['name'], 'value': '',
                             'current': sound['url'] == record.get('url') and on})
            rows.append({'id': 'add', 'label': '   ' + _t('أضف رابط صوت أو قائمة M3U', 'Add a sound link or an M3U list'),
                         'value': '', 'opens': True})
        rows.append({'id': 'g:shared', 'label': _t('القائمة المشتركة', 'Shared list'), 'value': '', 'opens': True})
        if self.comm_open == 'shared':
            shared = CM.shared_sounds()
            for n, sound in enumerate(shared):
                rows.append({'id': 's:shared:%d' % n, 'label': '   ' + sound['name'], 'value': sound.get('group') or '',
                             'current': sound['url'] == record.get('url') and on})
            if not shared:
                rows.append({'id': 'note', 'label': '   ' + _t('القائمة فاضية الحين', 'The list is empty for now'), 'value': ''})
        return rows

    def _comm_sound(self, rid):
        from .. import commentary as CM
        _s, group, n = rid.split(':', 2)
        n = int(n)
        if group == 'mine':
            sounds = CM.mine()
        elif group == 'shared':
            sounds = CM.shared_sounds()
        else:
            provider = next(p for p in CM.PROVIDERS if p['id'] == group)
            sounds = CM.provider_sounds(provider, CM.tokens().get(group) or '')
        return sounds[n] if 0 <= n < len(sounds) else None

    def _comm_token(self, gid):
        from .. import commentary as CM
        provider = next(p for p in CM.PROVIDERS if p['id'] == gid)
        text = xbmcgui.Dialog().input('%s — %s %s' % (_t('الصق التوكن', 'Paste the token'), _t('من', 'from'), provider['bot']))
        token = CM.token_from(provider, text)
        if token:
            data = CM.tokens()
            data[gid] = token
            CM._save('tokens.json', data)
        return bool(token)

    def comm_click(self, rid):
        from .. import commentary as CM
        home = xbmcgui.Window(10000)
        if rid.startswith('g:'):
            gid = rid[2:]
            if gid in ('fox', 'anis') and not CM.tokens().get(gid) and not self._comm_token(gid):
                return
            self.comm_open = '' if self.comm_open == gid else gid
            self.build(keep=rid)
        elif rid.startswith('tok:'):
            self._comm_token(rid[4:])
            self.build(keep=rid)
        elif rid == 'add':
            added = CM.add_mine(xbmcgui.Dialog().input(_t('رابط الصوت أو القائمة', 'Sound or list link')))
            if added:
                self.build(keep='s:mine:%d' % (len(CM.mine()) - 1))
        elif rid == 'c_d0':
            CM.set_delay(0)
            self.refresh_row(-1)
        elif rid == 'c_match':
            state = CM.match_state()
            if state.get('state') == 'found':
                CM.set_delay(int(state.get('delay') or 0))      # the viewer's Apply, as in Dex Hub TV
                CM.clear_match()
                self.refresh_row(-1)
                return
            if state.get('state') == 'listening':
                return
            if CM.start_match():
                self.refresh_row(-1)
                self._watch_match()
        elif rid == 'c_stop':
            self.comm_after = 'stop'
            self.close()
        elif rid == 'c_phone':
            self.comm_after = 'phone'
            self.close()
        elif rid == 'c_again':
            self.comm_after = dict(CM.remembered(home.getProperty(CM.P_KEY)) or {})
            self.close()
        elif rid.startswith('s:'):
            sound = self._comm_sound(rid)
            if not sound:
                return
            record = CM.remembered(home.getProperty(CM.P_KEY)) or {}
            chosen = {'url': sound['url'], 'name': sound.get('name') or '', 'kind': '',
                      'delay': record.get('delay') or 0 if record.get('url') == sound['url'] else 0}
            if CM.through_us() and record.get('on'):
                # the channel already plays through the server: the commentator changes in place
                xbmcgui.Dialog().notification(_t('المعلق', 'Commentator'), chosen['name'], xbmcgui.NOTIFICATION_INFO, 1500)
                if CM.apply(chosen):
                    self.build(keep=rid)
                return
            self.comm_after = chosen
            self.close()

    def _watch_match(self):
        """The match row's state, every second, while the panel shows the commentator."""
        from .. import commentary as CM

        def run():
            mon = xbmc.Monitor()
            while not self.closed and self.view == 'comm' and not mon.waitForAbort(1.0):
                state = CM.match_state()
                try:
                    self.refresh_id('c_match')
                except Exception:
                    return
                if state.get('state') != 'listening':
                    return
        th = threading.Thread(target=run, name='DexHub-commentary-match', daemon=True)
        self.threads.append(th)
        th.start()

    # ------------------------------------------------------------ the power menu (v5.10.675)
    TOOLS = (('t:skin', 'واجهة Dex Hub', 'Interface settings', 'skin', 'RunPlugin(plugin://plugin.video.dexhub/?action=skin_menu)'),
             ('t:settings', 'إعدادات Kodi', 'Settings', 'settings', 'ActivateWindow(settings)'),
             ('t:search', 'بحث', 'Search', 'search', 'RunPlugin(plugin://plugin.video.dexhub/?action=home_search)'),
             ('t:info', 'معلومات النظام', 'System information', 'info', 'ActivateWindow(systeminfo)'),
             ('t:files', 'مدير الملفات', 'File manager', 'folder', 'ActivateWindow(filemanager)'),
             ('t:reload', 'إعادة تحميل الواجهة', 'Reload skin', 'reload', 'AlarmClock(dhreloadskin,ReloadSkin(),00:01,silent)'))

    def _power_rows(self):
        """The power menu as this panel: the rows the viewer chose (power_menu.py), then Dex Hub's tools."""
        from .. import power_menu as PM
        rows = []
        for n, key in enumerate(PM.rows()):
            row = PM._row(key)
            rows.append({'id': 'pw:' + key, 'label': _t(row[1], row[2]), 'value': '', 'flag': PM.ICON % row[3],
                         'kick': _t('الطاقة', 'Power') if n == 0 else ''})
        for n, (rid, ar, en, icon, _do) in enumerate(self.TOOLS):
            rows.append({'id': rid, 'label': _t(ar, en), 'value': '', 'flag': PM.ICON % icon,
                         'kick': _t('أدوات', 'Tools') if n == 0 else ''})
        rows.append({'id': 'pw_edit', 'label': _t('تخصيص قائمة الطاقة', 'Customise the power menu'),
                     'value': _t('جاهزة أو بنفسك', 'Ready or your own'), 'flag': PM.ICON % 'settings', 'opens': True})
        return rows

    def _power_edit_rows(self):
        """Ready lists first; then every row that works here, the shown ones in their order:
        OK shows or hides a row, Left and Right move it."""
        from .. import power_menu as PM
        chosen = PM.choice()
        rows = [{'id': 'back', 'label': _t('رجوع للطاقة', 'Back to Power'), 'value': '', 'flag': BACK_ICON}]
        for n, (name, ar, en) in enumerate(PM.PRESETS):
            rows.append({'id': 'ps:' + name, 'label': _t(ar, en), 'current': chosen['preset'] == name,
                         'value': ('✓  ' if chosen['preset'] == name else '') + _t('%d أزرار', '%d rows') % len(PM.preset_rows(name)),
                         'kick': _t('قوائم جاهزة', 'Ready lists') if n == 0 else ''})
        shown = PM.rows()
        hidden = [k for k in PM.KEYS if PM.works(k) and k not in shown]
        for n, key in enumerate(shown + hidden):
            row = PM._row(key)
            on = key in shown
            rows.append({'id': 'pi:' + key, 'label': _t(row[1], row[2]), 'flag': PM.ICON % row[3],
                         'value': (_t('ظاهر  ◀ ▶', 'Shown  ◀ ▶') if on else _t('مخفي', 'Hidden')),
                         'current': on, 'adjust': on,
                         'kick': _t('أزرارك · OK يظهر ويخفي · ◀ ▶ يرتب', 'Your rows · OK shows/hides · ◀ ▶ moves')
                         if n == 0 else ''})
        return rows

    def power_click(self, rid):
        from .. import power_menu as PM
        if rid == 'pw_edit':
            self.show_view('power_edit')
        elif rid.startswith('pw:') or rid.startswith('t:'):
            self.power_after = rid
            self.close()
        elif rid.startswith('ps:'):
            PM.save(rid[3:])
            self.build(keep=rid)
        elif rid.startswith('pi:'):
            key = rid[3:]
            keys = PM.rows()
            if key in keys:
                keys.remove(key)
            else:
                keys.append(key)
            PM.save('custom', keys)
            self.build(keep=rid)

    def power_move(self, rid, step):
        from .. import power_menu as PM
        if not rid.startswith('pi:'):
            return
        key = rid[3:]
        keys = PM.rows()
        if key not in keys:
            return
        at = keys.index(key)
        to = max(0, min(len(keys) - 1, at + step))
        if to == at:
            return
        keys.insert(to, keys.pop(at))
        PM.save('custom', keys)
        self.build(keep=rid)

    def comm_change(self, rid, step):
        from .. import commentary as CM
        size = {'c_d02': 200, 'c_d1': 1000, 'c_d5': 5000, 'c_d10': 10000}.get(rid)
        if not size:
            return False
        record = CM.remembered(xbmcgui.Window(10000).getProperty(CM.P_KEY)) or {}
        CM.set_delay(int(record.get('delay') or 0) + size * step)
        self.refresh_row(-1)
        return True

    def _rows(self):
        """The settings view of the panel's kind, a row back to the tracks first."""
        if self.view == 'comm':
            return self._comm_rows()
        if self.view in ('power', 'power_edit'):
            return self._power_rows() if self.view == 'power' else self._power_edit_rows()
        rows = [{'id': 'back', 'label': _t('رجوع للمسارات', 'Back to tracks'), 'value': '', 'flag': BACK_ICON}]
        if self.side_kind == 'audio':
            rows.extend(self._audio_rows())
            # what Kodi keeps to its own dialog (no add-on can set them)
            rows.append({'id': 'kodi_audio', 'label': _t('إعدادات Kodi للصوت', 'Kodi audio settings'),
                         'value': _t('مستوى الوسط والافتراضي', 'Centre mix, default'), 'opens': True})
            return rows
        state = _props('subtitleenabled')
        enabled = bool(state.get('subtitleenabled'))
        rows.append({'id': 'show', 'label': _t('إظهار الترجمة', 'Show subtitles'),
                     'value': _t('مفعّلة', 'On') if enabled else _t('مطفأة', 'Off'), 'adjust': True})
        rows.append({'id': 'delay', 'label': _t('التأخير', 'Delay'),
                     'value': xbmc.getInfoLabel('Player.SubtitleDelay') or '0.000 s', 'adjust': True})
        # v5.10.539: always here, no need to pick Manual first
        rows.append({'id': 'shift', 'label': _t('رفع وخفض الترجمة', 'Height'),
                     'value': _shift_text(_shift_steps()), 'adjust': True})
        # v5.10.491: one switch for every subtitle (a Silo one syncs on the
        # server, any other locally), and the one-off sync beside it
        from ..subsync import sync_prefs
        rows.append({'id': 'autosync', 'label': _t('مزامنة تلقائية', 'Auto sync'),
                     'value': _t('شغالة لكل الترجمات', 'On, all subtitles') if sync_prefs.auto_on() else _t('مطفية', 'Off'),
                     'adjust': True})
        rows.append({'id': 'sync', 'label': _t('زامن الترجمة الحين', 'Sync this subtitle now'), 'value': '', 'opens': True})
        preset = xbmcgui.Window(10000).getProperty('dhs.substyle.preset')
        rows.append({'id': 'preset', 'label': _t('شكل جاهز', 'Look'),
                     'value': dict(PRESET_NAMES).get(preset, ('', ''))[1 if _english() else 0] or _t('اختر', 'Choose'),
                     'adjust': True})
        settings = S._all()
        background = (settings.get('subtitles.backgroundtype') or {}).get('value')
        for row in S.ROWS:
            key, ar, en, kind, extra = row
            setting = settings.get(key)
            if not setting:
                continue
            if key in S._SHOWN_IF and background not in S._SHOWN_IF[key]:
                continue
            value = setting.get('value')
            entry = {'id': key, 'label': _t(ar, en), 'value': S._value_text(row, setting, value), 'adjust': True}
            if kind == 'colour':
                entry['swatch'] = str(value or 'FFFFFFFF')
                # v5.10.451: the ready colours as a row of swatches (Nuvio
                # Arc's), the one in use ringed; Left and Right go along it
                entry['swatches'] = [c for c, _a, _e in extra]
                upper = [c.upper() for c in entry['swatches']]
                shown = str(value or '').upper()
                if key == 'subtitles.colorpick':
                    shown = S.base_of(shown)        # a shade rings its colour
                    entry['value'] = dict((c.upper(), _t(a, e)) for c, a, e in extra).get(shown, entry['value'])
                entry['sel'] = upper.index(shown) if shown in upper else -1
            if kind in ('pct', 'int'):
                low, high, _step = extra
                try:
                    entry['pct'] = max(1, min(99, int(round((float(value) - low) * 100.0 / max(1, high - low)))))
                except Exception:
                    entry['pct'] = 1
            rows.append(entry)
            if key == 'subtitles.colorpick':
                # v5.10.451: right under it, the colour's shades, darker to lighter
                at = S.shade_index(value)
                rows.append({'id': 'shade', 'label': _t('درجة اللون', 'Shade'), 'adjust': True,
                             'value': _t(*S.SHADE_NAMES[at]) if at >= 0 else '',
                             'swatches': S.shades(S.base_of(value)), 'sel': at})
        if S.fonts_waiting():
            rows.append({'id': 'note', 'label': _t('خطوط عربية جديدة', 'New Arabic fonts'),
                         'value': _t('بعد إعادة التشغيل', 'after a restart')})
        rows.append({'id': 'kodi', 'label': _t('إعدادات Kodi للترجمة', 'Kodi subtitle settings'), 'value': '',
                     'opens': True})
        return rows

    @staticmethod
    def _item(row):
        li = xbmcgui.ListItem(label=row.get('label') or '', label2=row.get('value') or '', offscreen=True)
        li.setProperties({'id': str(row.get('id') or ''), 'adjust': '1' if row.get('adjust') else '',
                          'opens': '1' if row.get('opens') else '', 'kick': row.get('kick') or '',
                          'swatch': row.get('swatch') or '', 'pct': str(row.get('pct') or ''),
                          'current': '1' if row.get('current') else '', 'busy': '1' if row.get('busy') else '',
                          'flag': row.get('flag') or '', 'count': str(row.get('count') or ''),
                          'b1': row.get('b1') or '', 'b2': row.get('b2') or ''})
        # the name's lines: a long name shows two lines, and all of it (up to
        # four) on the focused row (v5.10.585, dexhub_subtitles.xml)
        width = (654 if not row.get('flag') else 592) - (110 if (row.get('b1') or row.get('b2')) else 0)
        li.setProperty('lines', str(min(4, _lines(row.get('label') or '', width - 8))))
        SubtitleWindow._swatches(li, row)
        if row.get('pct'):
            try:
                li.getVideoInfoTag().setResumePoint(float(row['pct']), 100.0)
            except Exception:
                pass
        return li

    @staticmethod
    def _swatches(li, row):
        colours = row.get('swatches') or []
        for i in range(10):
            li.setProperty('c%d' % i, colours[i] if i < len(colours) else '')
        li.setProperty('sel', str(row.get('sel', -1)) if colours else '')
        li.setProperty('n', str(len(colours)) if colours else '')

    def build(self, keep=''):
        with self.lock:
            self.rows = self._rows()
            position = 0
            if keep:
                position = next((i for i, r in enumerate(self.rows) if r['id'] == keep), 0)
            elif self.section == 'look':
                position = next((i for i, r in enumerate(self.rows) if r['id'] == 'preset'), 0)
            elif self.view == 'comm':
                position = next((i for i, r in enumerate(self.rows) if r['id'].startswith('c_d')), min(1, len(self.rows) - 1))
            elif self.view == 'power':
                position = 0
            elif self.view == 'power_edit':
                position = next((i for i, r in enumerate(self.rows) if r['id'].startswith('ps:') and r.get('current')), 1)
            else:
                position = min(1, len(self.rows) - 1)       # the first setting, under the way back
            self.list.reset()
            self.list.addItems([self._item(r) for r in self.rows])
            self.list.selectItem(position)
        if self.view in ('settings', 'comm', 'power', 'power_edit'):
            self.setFocusId(MAIN)

    def refresh_row(self, index):
        """The rows' values again (the whole list when a change shows or
        hides rows: the background's). index -1: every row."""
        with self.lock:
            rows = self._rows()
            if [r['id'] for r in rows] != [r['id'] for r in self.rows]:
                keep = self.rows[index]['id'] if 0 <= index < len(self.rows) else ''
                self.build(keep=keep)
                return
            self.rows = rows
            for i in ([index] if index >= 0 else range(len(rows))):
                row = rows[i]
                li = self.list.getListItem(i)
                li.setLabel2(row.get('value') or '')
                li.setProperty('swatch', row.get('swatch') or '')
                self._swatches(li, row)
                li.setProperty('pct', str(row.get('pct') or ''))
                if row.get('pct'):
                    try:
                        li.getVideoInfoTag().setResumePoint(float(row['pct']), 100.0)
                    except Exception:
                        pass

    def refresh_id(self, row_id):
        index = next((i for i, r in enumerate(self.rows) if r['id'] == row_id), -1)
        if index >= 0:
            self.refresh_row(index)

    # ------------------------------------------------------------ tracks view
    def _track_rows(self):
        if self.side_kind == 'audio':
            return self._audio_tracks()
        enabled, items = self._subtitle_items()
        if self.lang:
            # a language's subtitles: the file's own first, then the add-ons'
            mine = [r for r in items if r.get('lang') == self.lang]
            mine.sort(key=lambda r: (0 if r['id'].startswith('s:') else 1))
            return [{'id': 'back', 'label': _lang_label(self.lang), 'value': _t('كل اللغات', 'All languages'),
                     'flag': BACK_ICON}] + mine
        if self.searching and not self.found:
            online = _t('أبحث في إضافات الترجمة…', 'Asking the subtitle add-ons…')
        elif self.found:
            online = _t('%d ترجمة من الإضافات', '%d from the add-ons') % len(self.found)
        else:
            online = self._provider().get('name', '')
        rows = [{'id': 'look', 'label': _t('شكل الترجمة', 'Subtitle look'),
                 'value': _t('التأخير، الخط، الحجم، اللون', 'Delay, font, size, colour'),
                 'flag': 'dexhub/osd/legacy/style.png', 'opens': True},
                {'id': 'online', 'label': _t('بحث عن ترجمة', 'Find subtitles'), 'value': online,
                 'flag': 'dexhub/osd/legacy/search.png', 'opens': True, 'busy': self.searching},
                # v5.10.557: a subtitle file of the viewer's own
                {'id': 'file', 'label': _t('ترجمة من ملف', 'Subtitle from a file'),
                 'value': _t('من الجهاز، الشبكة، أو اللي رفعته من الجوال', 'This device, the network, or sent from a phone'),
                 'flag': 'dexhub/osd/legacy/download.png', 'opens': True},
                {'id': 'off', 'label': _t('بدون ترجمة', 'No subtitles'), 'value': '', 'current': not enabled,
                 'flag': 'dexhub/osd/legacy/x.png'}]
        # v5.10.661: Dex Hub TV's Subtitle 2, two subtitles on screen at once
        rows[3:3] = self._second_rows()
        langs = {}
        for row in items:
            langs.setdefault(row.get('lang') or 'und', []).append(row)
        rank = dict((c, i) for i, c in enumerate(_preferred()))
        for code in sorted(langs, key=lambda c: (rank.get(c, 99), c == 'und', _lang_label(c))):
            group = langs[code]
            own = sum(1 for r in group if r['id'].startswith('s:'))
            added = len(group) - own
            parts = []
            if own:
                parts.append(_t('%d في الملف', '%d in the file') % own)
            if added:
                parts.append(_t('%d من الإضافات', '%d from add-ons') % added)
            rows.append({'id': 'L:' + code, 'label': _lang_label(code), 'value': '  ·  '.join(parts),
                         'count': len(group), 'flag': _flag_for(code), 'opens': True,
                         'current': any(r.get('current') for r in group)})
        return rows

    def _second_rows(self):
        from ..playback import dual_subs as DS
        on = bool(DS.state())
        rows = [{'id': 'second', 'label': _t('الترجمة الثانية', 'Second subtitle'),
                 'value': (_t('شغالة: %s', 'On: %s') % DS.label()) if on else
                 _t('ترجمتين مع بعض على الشاشة', 'Two subtitles on screen at once'),
                 'flag': 'dexhub/osd/legacy/languages.png', 'opens': True}]
        if on:
            top = DS.position() == 'top'
            rows.append({'id': 'secondplace', 'label': _t('مكان الترجمة الثانية', 'Second subtitle place'),
                         'value': _t('أعلى الشاشة', 'Top of the screen') if top else
                         _t('فوق الترجمة الأساسية', 'Above the main subtitle'),
                         'flag': 'dexhub/osd/legacy/style.png', 'opens': True})
        return rows

    def _subtitle_items(self):
        """(subtitles on, every subtitle as a row): the file's tracks (and the
        files added to it) and the add-ons' results not added yet."""
        got = _props('currentsubtitle', 'subtitleenabled', 'subtitles')
        enabled = bool(got.get('subtitleenabled'))
        current = (got.get('currentsubtitle') or {}).get('index') if enabled else None
        from . import streamrows
        rows = []
        for stream in got.get('subtitles') or []:
            raw = str(stream.get('name') or '')
            code = streamrows.track_code(stream)
            external = 'External' in raw or 'خارجية' in raw or raw.lower().endswith(('.srt', '.ass', '.vtt'))
            tags = []
            known = streamrows._known(stream)
            label = ((known.get('n') or known.get('s')) if known else '') or _clean_name(raw) or _lang_label(code)
            if known and known.get('s') and known.get('s') != label:
                tags.append(known['s'])
            elif not known:
                tags.append(_t('خارجية', 'External') if external else _t('في الملف', 'In the file'))
            fmt = str(stream.get('codec') or '').upper()
            if fmt and fmt not in ('UND', 'NONE'):
                tags.append(fmt.replace('SUBRIP', 'SRT').replace('HDMV_PGS_SUBTITLE', 'PGS'))
            if stream.get('isforced'):
                tags.append(_t('إجبارية', 'Forced'))
            if stream.get('isimpaired'):
                tags.append('SDH')
            rows.append({'id': 's:%s' % stream.get('index'), 'label': _readable(label),
                         'value': '  ·  '.join(tags), 'lang': code,
                         'current': stream.get('index') == current,
                         'flag': streamrows.props('subtitle', stream).get('dh_flag') or _flag_for(code),
                         'index': stream.get('index')})
        return enabled, rows + [r for r in self._result_rows() if not r.get('_loaded')]

    def _audio_tracks(self):
        got = _props('currentaudiostream', 'audiostreams')
        current = (got.get('currentaudiostream') or {}).get('index')
        from . import streamrows
        rows = [{'id': 'look', 'label': _t('ضبط الصوت', 'Sound settings'),
                 'value': _t('التأخير، مستوى الصوت، التضخيم', 'Delay, volume, amplification'),
                 'flag': 'dexhub/osd/legacy/sliders-horizontal.png', 'opens': True}]
        # v5.10.675: a live channel: its outside commentator (commentary.py), the first track when on
        commented = ''
        try:
            from .. import commentary
            if commentary.live_now():
                record = commentary.remembered(xbmcgui.Window(10000).getProperty(commentary.P_KEY)) or {}
                commented = (record.get('name') or _t('المعلق', 'Commentator')) if commentary.through_us() else ''
                rows.append({'id': 'comm', 'label': _t('المعلق الخارجي', 'Outside commentator'),
                             'value': commented or _t('Fox · Anis · أصواتي', 'Fox · Anis · my sounds'),
                             'flag': 'dexhub/osd/legacy/sliders-horizontal.png', 'opens': True})
        except Exception:
            commented = ''
        for stream in got.get('audiostreams') or []:
            code = _code(stream.get('language'))
            look = streamrows.props('audio', stream)
            if commented and stream.get('index') == 0:
                look = dict(look, dh_title='%s: %s' % (_t('المعلق', 'Commentator'), commented))
            rows.append({'id': 'a:%s' % stream.get('index'), 'label': look.get('dh_title') or _lang_label(code),
                         'value': '  ·  '.join(x for x in (_lang_label(code), look.get('dh_tags')) if x),
                         'lang': code, 'flag': look.get('dh_flag') or _flag_for(code),
                         'b1': look.get('dh_b1') or '', 'b2': look.get('dh_b2') or '',
                         'current': stream.get('index') == current, 'index': stream.get('index')})
        return rows

    def _result_rows(self):
        """The add-ons' subtitles as rows (r:<n>), each with its language."""
        if not self.found:
            return []
        from .. import subtitle_service as SS
        rows = []
        seen = {}
        for i, row in enumerate(self.found):
            lang = _code(SS._base(row.get('lang')) or 'und')
            provider = SS._clean(row.get('sourceName') or 'Dex Hub', 'Dex Hub')
            release = _release_name(SS._row_name(row), provider, lang)
            key = (provider, lang)
            seen[key] = seen.get(key, 0) + 1
            details = [provider if release else '']      # no name of its own: the add-on is the row's name
            if SS._is_ai(row):
                details.append(_t('ذكاء اصطناعي', 'AI'))
            hearing = row.get('hearing_impaired') or row.get('hi') or row.get('sdh')
            if hearing in (True, 'true', '1', 1):
                details.append('SDH')
            rows.append({'id': 'r:%d' % i, 'label': _readable(release) or provider, '_n': seen[key], '_key': key,
                         'value': '  ·  '.join(x for x in details if x), 'lang': lang, 'flag': _flag_for(lang),
                         'current': bool(row.get('_loaded')), 'busy': bool(row.get('_loading')),
                         '_loaded': bool(row.get('_loaded'))})
        # the same add-on's subtitles told apart: "OpenSubtitles v3  ·  2"
        for row in rows:
            if seen[row['_key']] > 1 and row['label'] == row['_key'][0]:
                row['label'] = '%s  ·  %d' % (row['label'], row['_n'])
        return rows

    def _online_rows(self):
        if self.searching and not self.found:
            return [{'id': 'wait', 'label': _t('أسأل إضافات الترجمة…', 'Asking the subtitle add-ons…'),
                     'value': '', 'busy': True}]
        if not self.found:
            return [{'id': 'again', 'label': _t('ما لقيت ترجمة', 'No subtitles found'),
                     'value': _t('اضغط للبحث مرة ثانية', 'Press to search again')}]
        rows = self._result_rows()
        for row in rows:
            row['value'] = '  ·  '.join(x for x in (_lang_label(row['lang']), row['value']) if x)
        return rows

    # ------------------------------------------------------------ providers
    def _providers(self):
        """Dex Hub (the subtitle add-ons it asks itself) and every subtitle
        service installed in Kodi, as Kodi's subtitle dialog lists them."""
        if self.providers is None:
            out = [{'id': 'dexhub', 'name': 'Dex Hub', 'icon': 'dexhub/osd/legacy/download.png'}]
            got = _rpc('Addons.GetAddons', {'type': 'xbmc.subtitle.module', 'enabled': True,
                                            'properties': ['name', 'thumbnail']})
            for addon in ((got.get('result') or {}).get('addons') or []):
                aid = str(addon.get('addonid') or '')
                if not aid or aid.startswith('plugin.video.dexhub'):
                    continue
                out.append({'id': aid, 'name': addon.get('name') or aid, 'icon': addon.get('thumbnail') or ''})
            self.providers = out
            last = xbmcgui.Window(10000).getProperty(PROVIDER)
            self.prov = next((i for i, p in enumerate(out) if p['id'] == last), 0)
        return self.providers

    def _provider(self):
        providers = self._providers()
        return providers[self.prov % len(providers)] if providers else {}

    def _service_url(self):
        from urllib.parse import quote
        names = []
        for code in _preferred():
            try:
                name = xbmc.convertLanguage(code.split('-')[0], xbmc.ENGLISH_NAME)
            except Exception:
                name = ''
            if name and name not in names:
                names.append(name)
        names = names or ['English']
        base = 'plugin://%s/?action=%s&languages=%s&preferredlanguage=%s' % (
            self._provider()['id'], 'manualsearch' if self.query else 'search', quote(','.join(names)), quote(names[0]))
        if self.query:
            base += '&searchstring=' + quote(self.query)
        return base

    def _head_rows(self):
        provider = self._provider()
        count = len(self._providers())
        return [{'id': 'prov', 'kick': _t('المزوّد', 'PROVIDER'), 'label': provider.get('name', ''),
                 'value': '%d / %d' % (self.prov % count + 1, count), 'adjust': count > 1,
                 'flag': provider.get('icon') or 'dexhub/osd/legacy/download.png'},
                {'id': 'manual', 'label': _t('بحث بالاسم', 'Search by name'),
                 'value': self.query or '', 'opens': True, 'flag': 'dexhub/osd/legacy/search.png'}]

    def fill_head(self):
        self.head_rows = self._head_rows()
        at = self.head_list.getSelectedPosition() if self.head_list.size() else 0
        self.head_list.reset()
        self.head_list.addItems([self._item(r) for r in self.head_rows])
        self.head_list.selectItem(max(0, at))

    def use_provider(self, step=0, fresh=False):
        providers = self._providers()
        self.prov = (self.prov + step) % len(providers)
        provider = self._provider()
        xbmcgui.Window(10000).setProperty(PROVIDER, provider['id'])
        self.fill_head()
        self.setProperty('side_wait', _t('أبحث في %s…', 'Searching %s…') % provider['name'])
        self.setProperty('side_none', _t('ما لقى %s ترجمة', '%s found nothing') % provider['name'])
        if provider['id'] == 'dexhub':
            self.setProperty('src', 'dexhub')
            self.side_list = self.dex_list
            if fresh or (self.found is None and not self.searching):
                self.search()
            self.side_rows = []
            self.fill_side(focus_current=True)
        else:
            self.setProperty('src', 'kodi')
            # v5.10.612: DexSubtitles answers only Kodi's subtitle window and this page (its owner
            # does not want other services pulling from it): the page says it is asking
            import time as _time
            xbmcgui.Window(10000).setProperty('dexsubs.ask', '%s|%d' % (provider['id'], int(_time.time())))
            self.setProperty('kodi_url', self._service_url())

    def ask_name(self):
        default = self.query or xbmc.getInfoLabel('VideoPlayer.TVShowTitle') or xbmc.getInfoLabel('VideoPlayer.Title')
        text = xbmcgui.Dialog().input(_t('اسم العمل', 'Title'), default)
        if text is None:
            return
        self.query = text.strip()
        self.use_provider(fresh=self._provider().get('id') == 'dexhub')

    def show_view(self, view, select=''):
        """The panel shows its tracks, its settings or the subtitle search."""
        self.view = view
        audio = self.side_kind == 'audio'
        if view == 'settings':
            self.side = ''
            self.build()
            title = _t('ضبط الصوت', 'Sound settings') if audio else _t('شكل الترجمة', 'Subtitle look')
            focus = MAIN
        elif view == 'comm':
            self.side = ''
            self.build(keep=select)
            title = _t('المعلق الخارجي', 'Outside commentator')
            focus = MAIN
        elif view in ('power', 'power_edit'):
            self.side = ''
            self.build(keep=select)
            title = _t('الطاقة', 'Power') if view == 'power' else _t('تخصيص قائمة الطاقة', 'Customise the power menu')
            focus = MAIN
        elif view == 'online':
            self.side = 'online'
            self.use_provider()
            title = _t('بحث عن ترجمة', 'Find subtitles')
            focus = HEAD
        else:
            self.side = 'tracks'
            self.side_list = self.track_list
            self.side_rows = []
            self.fill_side(focus_current=not select, select=select)
            title = _t('الصوت', 'Audio') if audio else _t('الترجمة', 'Subtitles')
            focus = SIDE
        self.setProperty('title', title)
        # the commentator's view is drawn in the settings' frame and list (dexhub_subtitles.xml)
        self.setProperty('view', 'settings' if view in ('comm', 'power', 'power_edit') else view)
        self.setFocusId(focus)

    def go_back(self):
        """Back: a language to the languages, the settings or the search to
        the tracks; False when the panel is on its tracks (it closes)."""
        if self.view == 'settings':
            self.show_view('tracks', select='look')
            return True
        if self.view == 'power_edit' and self.side_kind == 'power' and self.section != 'edit':
            self.show_view('power', select='pw_edit')
            return True
        if self.view in ('power', 'power_edit'):
            return False
        if self.view == 'comm':
            if self.comm_open:
                gid, self.comm_open = self.comm_open, ''
                self.build(keep='g:' + gid)
                return True
            self.show_view('tracks', select='comm')
            return True
        if self.view == 'online':
            self.show_view('tracks', select='online')
            return True
        if self.lang:
            code, self.lang = self.lang, ''
            self.side_rows = []
            self.fill_side(select='L:' + code)
            return True
        return False

    def _side_ids(self):
        return (SIDE,) if self.side == 'tracks' else (HEAD, KODI if self.getProperty('src') == 'kodi' else DEX)

    def fill_side(self, focus_current=False, select=''):
        with self.lock:
            if self.side == 'online' and self.side_list is not self.dex_list:
                return
            if self.side not in ('tracks', 'online'):
                return
            rows = self._track_rows() if self.side == 'tracks' else self._online_rows()
            same = bool(self.side_rows) and [r['id'] for r in rows] == [r['id'] for r in self.side_rows]
            at = self.side_list.getSelectedPosition() if self.side_rows else 0
            # the cursor stays on its row when rows come in above it (the
            # add-ons' languages arrive after the panel opened)
            was = self.side_rows[at]['id'] if 0 <= at < len(self.side_rows) else ''
            self.side_rows = rows
            if same and not select:
                for i, row in enumerate(rows):
                    li = self.side_list.getListItem(i)
                    li.setLabel2(row.get('value') or '')
                    li.setProperty('current', '1' if row.get('current') else '')
                    li.setProperty('busy', '1' if row.get('busy') else '')
                return
            self.side_list.reset()
            self.side_list.addItems([self._item(r) for r in rows])
            if select:
                at = next((i for i, r in enumerate(rows) if r['id'] == select), at)
            elif focus_current:
                at = next((i for i, r in enumerate(rows) if r.get('current')), 0)
            elif was:
                at = next((i for i, r in enumerate(rows) if r['id'] == was), at)
            self.side_list.selectItem(max(0, min(at, len(rows) - 1)))

    def pick(self):
        index = self.side_list.getSelectedPosition()
        if not 0 <= index < len(self.side_rows):
            return
        row = self.side_rows[index]
        rid = row['id']
        if rid == 'look':
            self.show_view('settings')
            return
        if rid == 'comm':
            self.show_view('comm')
            return
        if rid == 'online':
            self.show_view('online')
            return
        if rid == 'file':
            self.load_file()
            return
        if rid == 'second':
            self.second_pick()
            return
        if rid == 'secondplace':
            self.second_place()
            return
        if rid == 'back':
            self.go_back()
            return
        if rid.startswith('L:'):
            code = rid[2:]
            _enabled, items = self._subtitle_items()
            mine = [r for r in items if r.get('lang') == code]
            if len(mine) == 1:
                # one subtitle in the language: it is taken at once
                self._take(mine[0])
                return
            self.lang = code
            self.side_rows = []
            self.fill_side(focus_current=True)
            if not any(r.get('current') for r in self.side_rows):
                self.side_list.selectItem(min(1, len(self.side_rows) - 1))
            return
        if rid == 'again':
            self.search()
            self.fill_side()
            return
        self._take(row)

    def load_file(self):
        """v5.10.557: a subtitle file of the viewer's own (the user: "add loading a local
        subtitle"). Kodi's file browser opens on the folder the phone page's Files sends to
        (special://home/dexhub-files), and reaches this device, USB sticks and the network
        sources too. The file is copied next to Dex Hub's own subtitle files, its text turned
        into what Kodi reads (an Arabic file saved as Windows-1256 would show as noise), then
        shown."""
        import xbmcvfs
        start = 'special://home/dexhub-files/'
        try:
            if not xbmcvfs.exists(start):
                xbmcvfs.mkdirs(start)
        except Exception:
            pass
        kinds = ('srt', 'ass', 'ssa', 'vtt', 'sub', 'smi', 'sup', 'idx', 'txt')
        try:
            path = xbmcgui.Dialog().browse(1, _t('اختر ملف الترجمة', 'Choose the subtitle file'), 'files',
                                           '|'.join('.' + k for k in kinds), False, False, start)
        except Exception as exc:
            C.log('subtitle page: file browser: %s' % exc, xbmc.LOGWARNING)
            return
        if not path or path == start or path.endswith('/'):
            return
        ext = path.rsplit('.', 1)[-1].lower() if '.' in path[-6:] else ''
        if ext not in kinds:
            self.setProperty('side_hint', _t('هذا مو ملف ترجمة', 'That is not a subtitle file'))
            return
        local = path
        try:
            from ..playback import subtitle_files as sf
            from ..playback import subtitle_names
            name = os.path.basename(path.rstrip('/')).rsplit('.', 1)[0]
            stem = sf._safe_subtitle_filename_part(name or 'subtitle', limit=60) or 'subtitle'
            target = os.path.join(sf._subs_tmp_dir(), '%s - %s.%s' % (stem, _t('ملفي', 'my file'), ext))
            handle = xbmcvfs.File(path)
            try:
                payload = bytes(handle.readBytes())
            finally:
                handle.close()
            if ext in ('srt', 'ass', 'ssa', 'vtt', 'smi', 'txt', 'sub') and payload:
                try:
                    from .. import subtitle_encoding
                    # a file that is not UTF-8 is read in the viewer's subtitle language's
                    # old encoding (Arabic: Windows-1256), then marked for Kodi
                    payload = subtitle_encoding.normalize(payload, (list(_preferred() or []) + ['ar'])[0])
                    fixed = subtitle_encoding.for_kodi(payload, ext)
                    payload = fixed if isinstance(fixed, (bytes, bytearray)) else (
                        fixed.encode('utf-8') if isinstance(fixed, str) else payload)
                except Exception as exc:
                    C.log('subtitle page: encoding left as is: %s' % exc, xbmc.LOGDEBUG)
            if payload:
                with open(target, 'wb') as out:
                    out.write(payload)
                local = target
                subtitle_names.remember(local, name, _t('ملفي', 'My file'), '')
        except Exception as exc:
            C.log('subtitle page: own file used in place: %s' % exc, xbmc.LOGWARNING)
        try:
            player = xbmc.Player()
            player.setSubtitles(local)
            player.showSubtitles(True)
            C.log('subtitle page: showing the viewer\'s own file %s' % os.path.basename(local))
            _disc_offer(local)
            self.setProperty('side_hint', _t('تعمل الآن: %s', 'Showing: %s') % os.path.basename(path))
        except Exception as exc:
            C.log('subtitle page: could not show %s: %s' % (local, exc), xbmc.LOGWARNING)
            self.setProperty('side_hint', _t('ما قدرت أشغّل هذا الملف', 'Could not show this file'))
            return
        xbmc.sleep(400)         # Kodi adds the file a moment after setSubtitles
        if not self.closed:
            self.fill_side()

    def _take(self, row):
        """Show a subtitle (off, a track, an add-on's result) or play an audio track."""
        rid = row['id']
        if rid == 'off' or rid.startswith(('s:', 'r:')):
            # v5.10.661: another subtitle (or none) ends the second subtitle's pair
            from ..playback import dual_subs as DS
            if DS.state() and not (rid.startswith('s:') and self._is_pair(row)):
                DS._save({})
        if rid == 'off':
            xbmc.Player().showSubtitles(False)
        elif rid.startswith('s:'):
            _rpc('Player.SetSubtitle', {'playerid': _player_id(), 'subtitle': row['index'], 'enable': True})
        elif rid.startswith('a:'):
            _rpc('Player.SetAudioStream', {'playerid': _player_id(), 'stream': row['index']})
        elif rid.startswith('r:'):
            self.download(int(rid[2:]))
            return
        else:
            return
        xbmc.sleep(150)         # Kodi's change lands first
        self.fill_side()

    # ------------------------------------------------------------ online
    def search(self):
        if self.searching:
            return
        self.searching = True
        self.found = None
        self._start(self._search)

    def _start(self, target, *args):
        th = threading.Thread(target=target, args=args, name='DexHubSubPage', daemon=True)
        self.threads.append(th)
        th.start()

    def _search(self):
        found = []
        try:
            from .. import subtitle_service as SS
            from .. import subtitle_broker
            rows = subtitle_broker.search_subtitles(SS._playing_ctx(manual_title=self.query),
                                                    max_results=SS._MAX_RESULTS)
            found = SS._order(rows, _preferred())
        except Exception as exc:
            C.log('subtitle page: search failed: %s' % exc, xbmc.LOGWARNING)
        self.found = found
        self.searching = False
        C.log('subtitle page: %d subtitle(s) from the add-ons' % len(found))
        if self.closed:
            return
        try:
            self.fill_side()
        except Exception:
            pass

    def download(self, i):
        if not self.found or not 0 <= i < len(self.found):
            return
        row = self.found[i]
        if row.get('_loading'):
            return
        row['_loading'] = True
        self.fill_side()
        self._start(self._download, row)

    def _fetch(self, row):
        """An add-on's subtitle downloaded next to Dex Hub's other subtitle files (its path, or '')."""
        local = ''
        try:
            from .. import subtitle_service as SS
            from ..playback import subtitle_files as sf
            url = str(row.get('url') or '')
            lang = str(row.get('lang') or 'und')
            name = SS._row_name(row)
            ext = sf._detect_subtitle_extension({'format': row.get('format') or row.get('codec') or ''}, url)
            stem = (sf._safe_subtitle_filename_part(name, limit=60) or 'subtitle').replace(' ', '.')
            target = os.path.join(sf._subs_tmp_dir(), 'dexhub.%s.%s.%s' % (stem, SS._base(lang) or 'und', ext))
            local = sf._download_remote_subtitle(url, target) or ''
            if local:
                from ..playback import subtitle_names
                subtitle_names.remember(local, name, SS._clean(row.get('sourceName') or '', ''), SS._base(lang))
        except Exception as exc:
            C.log('subtitle page: download failed: %s' % exc, xbmc.LOGWARNING)
        return local

    # ------------------------------------------------------------ second subtitle
    def _is_pair(self, row):
        """The row is the merged file of the second subtitle (it stays on)."""
        from ..playback import subtitle_names
        got = _props('subtitles')
        for stream in got.get('subtitles') or []:
            if stream.get('index') == row.get('index'):
                known = subtitle_names.lookup(stream.get('name')) or {}
                return os.path.basename(known.get('p') or '').startswith('dexhub.dual.')
        return False

    def _choices(self, exclude):
        """[(label, line, kind, payload, lang)]: the subtitle files of this play, then the add-ons' results."""
        from ..playback import dual_subs as DS
        from .. import subtitle_service as SS
        out = []
        for info in DS.files(exclude=exclude):
            code = _code(info.get('l') or 'und')
            line = '  ·  '.join(x for x in (_readable(info.get('n') or ''), info.get('s') or '') if x)
            out.append((_lang_label(code), line, 'file', info['p'], code))
        if self.searching:
            xbmc.executebuiltin('ActivateWindow(busydialognocancel)')
            try:
                end = time.time() + 15
                while self.searching and time.time() < end and not self.closed:
                    xbmc.sleep(200)
            finally:
                xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        rank = dict((c, i) for i, c in enumerate(_preferred()))
        online = []
        for i, row in enumerate(self.found or []):
            if row.get('_loaded'):
                continue
            code = _code(SS._base(row.get('lang')) or 'und')
            provider = SS._clean(row.get('sourceName') or 'Dex Hub', 'Dex Hub')
            line = '  ·  '.join(x for x in (_readable(_release_name(SS._row_name(row), provider, code)), provider) if x)
            online.append((_lang_label(code), line, 'online', i, code))
        online.sort(key=lambda o: (rank.get(o[4], 99), o[0]))
        return out + online

    def _ask(self, title, choices, first=None):
        items = []
        if first:
            items.append(xbmcgui.ListItem(first[0], first[1], offscreen=True))
        for label, line, kind, _payload, code in choices:
            li = xbmcgui.ListItem(label, line, offscreen=True)
            li.setArt({'icon': _flag_for(code)})
            items.append(li)
        if not items:
            return -2
        pick = xbmcgui.Dialog().select(title, items, useDetails=True)
        if pick < 0:
            return -2
        return pick - 1 if first else pick

    def _path_of(self, choice):
        _label, _line, kind, payload, _code_ = choice
        if kind == 'file':
            return payload
        row = (self.found or [])[payload]
        xbmc.executebuiltin('ActivateWindow(busydialognocancel)')
        try:
            local = self._fetch(row)
        finally:
            xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        if local:
            row['_dual'] = True
        return local

    def second_pick(self):
        """v5.10.661: the second subtitle: a file of this play or an add-on's result, merged with the one on screen."""
        from ..playback import dual_subs as DS
        on = DS.state()
        if on:
            main, main_index, main_lang = on.get('main'), on.get('main_index'), on.get('main_lang') or ''
        else:
            main_index, name, main = DS.current()
            if os.path.basename(main or '').startswith('dexhub.dual.'):
                main = ''
            main_lang = ''
            if main:
                from ..playback import subtitle_names
                main_lang = _code((subtitle_names.lookup(name) or {}).get('l') or 'und')
        if not main:
            # the subtitle on screen is inside the video (or none): the main one is picked first
            choices = self._choices(())
            if not choices:
                xbmcgui.Dialog().ok(_t('الترجمة الثانية', 'Second subtitle'),
                                    _t('ما فيه ملفات ترجمة لهذا الفيديو. ابحث عن ترجمة أولاً.',
                                       'No subtitle files for this video yet. Find subtitles first.'))
                return
            at = self._ask(_t('الترجمة الأساسية (تحت)', 'Main subtitle (below)'), choices)
            if at < 0:
                return
            main_lang = choices[at][4]
            main = self._path_of(choices[at])
            main_index = None
            if not main:
                self.setProperty('side_hint', _t('ما قدرت أنزل هذي الترجمة', 'Could not download it'))
                return
        choices = self._choices((main, on.get('second') if on else ''))
        first = (_t('إيقاف الترجمة الثانية', 'Turn the second subtitle off'), '') if on else None
        at = self._ask(_t('الترجمة الثانية (فوق)', 'Second subtitle (above)'), choices, first)
        if at == -2:
            return
        if at == -1:
            DS.disable()
        else:
            second = self._path_of(choices[at])
            if not second:
                self.setProperty('side_hint', _t('ما قدرت أنزل هذي الترجمة', 'Could not download it'))
                return
            xbmc.executebuiltin('ActivateWindow(busydialognocancel)')
            try:
                ok = DS.enable(main, second, main_index, main_lang, choices[at][4])
            finally:
                xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
            self.setProperty('side_hint', (_t('ترجمتين: %s', 'Two subtitles: %s') % DS.label()) if ok else
                             _t('ما قدرت أقرأ ملف الترجمة', 'Could not read the subtitle file'))
        xbmc.sleep(500)         # Kodi adds the file a moment after setSubtitles
        if not self.closed:
            self.fill_side(select='second')

    def second_place(self):
        from ..playback import dual_subs as DS
        on = DS.state()
        pos = DS.set_position('above' if DS.position() == 'top' else 'top')
        if on:
            xbmc.executebuiltin('ActivateWindow(busydialognocancel)')
            try:
                DS.enable(on['main'], on['second'], on.get('main_index'), on.get('main_lang') or '',
                          on.get('second_lang') or '', pos=pos)
            finally:
                xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
            xbmc.sleep(500)
        if not self.closed:
            self.fill_side(select='secondplace')

    def _download(self, row):
        local = ''
        try:
            from .. import subtitle_service as SS
            from ..playback import subtitle_files as sf
            url = str(row.get('url') or '')
            lang = str(row.get('lang') or 'und')
            name = SS._row_name(row)
            ext = sf._detect_subtitle_extension({'format': row.get('format') or row.get('codec') or ''}, url)
            stem = (sf._safe_subtitle_filename_part(name, limit=60) or 'subtitle').replace(' ', '.')
            target = os.path.join(sf._subs_tmp_dir(), 'dexhub.%s.%s.%s' % (stem, SS._base(lang) or 'und', ext))
            local = sf._download_remote_subtitle(url, target) or ''
            if local:
                from ..playback import subtitle_names
                subtitle_names.remember(local, name, SS._clean(row.get('sourceName') or '', ''), SS._base(lang))
        except Exception as exc:
            C.log('subtitle page: download failed: %s' % exc, xbmc.LOGWARNING)
        row['_loading'] = False
        if local:
            for other in self.found or []:
                other['_loaded'] = False
            row['_loaded'] = True
            try:
                player = xbmc.Player()
                player.setSubtitles(local)
                player.showSubtitles(True)
            except Exception as exc:
                C.log('subtitle page: could not show %s: %s' % (local, exc), xbmc.LOGWARNING)
            C.log('subtitle page: showing %s' % os.path.basename(local))
            _disc_offer(local)
        else:
            xbmcgui.Dialog().notification('Dex Hub', _t('ما قدرت أنزل هذي الترجمة', 'Could not download it'),
                                          xbmcgui.NOTIFICATION_WARNING, 2500, False)
        if self.closed:
            return
        try:
            self.fill_side()
            time.sleep(0.6)             # Kodi lists the file among the subtitles
            if not self.closed:
                self.fill_side()
        except Exception:
            pass

    def service_pick(self):
        path = xbmc.getInfoLabel('Container(%d).ListItem.FileNameAndPath' % KODI)
        if not path:
            return
        info = {'name': xbmc.getInfoLabel('Container(%d).ListItem.Label2' % KODI),
                'lang': xbmc.getInfoLabel('Container(%d).ListItem.Thumb' % KODI),
                'source': self._provider().get('name', '')}
        self.setProperty('side_hint', _t('أنزّل الترجمة…', 'Downloading…'))
        self._start(self._service_download, path, info)

    def _service_download(self, path, info):
        """What Kodi's subtitle dialog does with a result: list its download
        path (the service writes the file and answers with it), then show
        it. The file is copied next to Dex Hub's own subtitle files first
        (a service may clear its folder)."""
        local = ''
        try:
            import xbmcvfs
            from ..playback import subtitle_files as sf
            from ..playback import subtitle_names
            got = _rpc('Files.GetDirectory', {'directory': path, 'media': 'files'})
            files = [f.get('file') for f in ((got.get('result') or {}).get('files') or []) if f.get('file')]
            for src in files:
                ext = src.rsplit('.', 1)[-1].lower() if '.' in src[-6:] else 'srt'
                if ext not in ('srt', 'ass', 'ssa', 'vtt', 'sub', 'smi', 'txt', 'idx', 'sup'):
                    continue
                stem = (sf._safe_subtitle_filename_part(info['name'] or 'subtitle', limit=60) or 'subtitle')
                lang = (info['lang'] or 'und').split('-')[0][:3]
                target = os.path.join(sf._subs_tmp_dir(), '%s - %s - %s.%s' % (
                    stem, lang, sf._safe_subtitle_filename_part(info['source'], 30) or 'service', ext))
                local = target if xbmcvfs.copy(src, target) else src
                subtitle_names.remember(local, info['name'], info['source'], lang)
                break
        except Exception as exc:
            C.log('subtitle page: %s download failed: %s' % (info.get('source'), exc), xbmc.LOGWARNING)
        if local:
            try:
                player = xbmc.Player()
                player.setSubtitles(local)
                player.showSubtitles(True)
            except Exception as exc:
                C.log('subtitle page: could not show %s: %s' % (local, exc), xbmc.LOGWARNING)
            C.log('subtitle page: showing %s from %s' % (os.path.basename(local), info.get('source')))
            _disc_offer(local)
        if self.closed:
            return
        self.setProperty('side_hint', (_t('تعمل الآن: %s', 'Showing: %s') % (info['name'] or info['source']))
                         if local else _t('ما قدرت أنزل هذي الترجمة', 'Could not download it'))
        try:
            time.sleep(0.6)
            if not self.closed:
                self.fill_side()
        except Exception:
            pass

    # ------------------------------------------------------------ Kodi
    def onInit(self):
        self.list = self.getControl(MAIN)
        self.track_list = self.getControl(SIDE)
        self.head_list = self.getControl(HEAD)
        self.dex_list = self.getControl(DEX)
        self.side_list = self.track_list
        if self.side_kind == 'power':
            self.show_view('power_edit' if self.section == 'edit' else 'power')
            return
        if self.side_kind != 'audio':
            # the add-ons are asked as the panel opens: their subtitles join
            # the languages when they come (Nuvio Arc lists them together)
            self.search()
        self.show_view('comm' if self.section == 'comm' else ('settings' if self.section == 'look' else 'tracks'))

    def onAction(self, action):
        aid = action.getId()
        focus = self.getFocusId()
        # v5.10.331: the subtitle services' list is filled by Kodi (its
        # <content>), so Kodi handled OK on it itself: it opened the item
        # (the Home came up over the video) and onClick never ran. The list
        # now has a no-op onclick and its pick is taken here.
        if focus == KODI and aid in (7, 100):
            self.service_pick()
            return
        if aid in CLOSE:
            if not self.go_back():
                self.close()
            return
        if self.view == 'online':
            ids = self._side_ids()
            if focus == HEAD and aid in (LEFT, RIGHT) and self.head_list.getSelectedPosition() == 0:
                self.use_provider(-1 if aid == LEFT else 1)
            elif focus not in ids and aid in (LEFT, UP, DOWN):
                self.setFocusId(ids[0])
            return
        if self.view == 'tracks':
            if focus != SIDE and aid in (LEFT, RIGHT, UP, DOWN):
                self.setFocusId(SIDE)
            return
        if focus != MAIN:
            if aid in (LEFT, RIGHT, UP, DOWN):
                self.setFocusId(MAIN)
            return
        if aid in (LEFT, RIGHT):
            self.change(-1 if aid == LEFT else 1)

    def onClick(self, control_id):
        if control_id in (SIDE, DEX):
            self.pick()
            return
        if control_id == HEAD:
            if self.head_list.getSelectedPosition() == 0:
                self.use_provider(1)
            else:
                self.ask_name()
            return
        if control_id == KODI:
            self.service_pick()
            return
        if control_id != MAIN:
            return
        index = self.list.getSelectedPosition()
        row = self.rows[index] if 0 <= index < len(self.rows) else {}
        rid = row.get('id')
        if self.view in ('power', 'power_edit') and rid != 'back':
            self.power_click(rid)
            return
        if self.view == 'comm' and rid != 'back':
            if row.get('adjust'):
                self.comm_change(rid, 1)
            else:
                self.comm_click(rid)
            return
        if rid == 'back':
            self.go_back()
        elif rid == 'sync':
            self.close()
            xbmc.executebuiltin('RunPlugin(%s)' % C.url('subtitle_sync'))
        elif rid == 'kodi':
            self.close()
            xbmc.executebuiltin('ActivateWindow(osdsubtitlesettings)')
        elif rid == 'kodi_audio':
            self.close()
            xbmc.executebuiltin('ActivateWindow(osdaudiosettings)')
        elif row.get('adjust'):
            self.change(1)

    def change(self, step):
        index = self.list.getSelectedPosition()
        if not 0 <= index < len(self.rows):
            return
        row = self.rows[index]
        if not row.get('adjust'):
            return
        key = row['id']
        if self.view == 'comm':
            self.comm_change(key, step)
            return
        if self.view == 'power_edit':
            self.power_move(key, step)
            return
        if key == 'show':
            xbmc.Player().showSubtitles(not bool(_props('subtitleenabled').get('subtitleenabled')))
        elif key == 'delay':
            _act('SubtitleDelayPlus' if step > 0 else 'SubtitleDelayMinus')
        elif key == 'shift':
            # v5.10.448: a number the user can read (0 where it started, +1
            # a step up); Kodi moves a subtitle only in its Manual position
            _shift(step > 0)
            _shift_save(_shift_steps() + (SHIFT_PIXELS if step > 0 else -SHIFT_PIXELS))
            self.refresh_row(-1)        # the Position row may have changed
            return
        elif key == 'adelay':
            _act('AudioDelayPlus' if step > 0 else 'AudioDelayMinus')
        elif key == 'volume':
            _rpc('Application.SetVolume', {'volume': 'increment' if step > 0 else 'decrement'})
        elif key == 'amp':
            _act('VolAmpUp' if step > 0 else 'VolAmpDown')
        elif key == 'passthrough':
            _toggle_passthrough()
        elif key == 'autosync':
            from ..subsync import sync_prefs
            sync_prefs.set_auto(not sync_prefs.auto_on())
        elif row.get('toggle'):
            S._set(key, not bool(S._get(key)))
        elif key == 'shade':
            S.set_shade(step)
        elif key == 'preset':
            names = [n for n, _l in PRESET_NAMES]
            current = xbmcgui.Window(10000).getProperty('dhs.substyle.preset')
            at = names.index(current) if current in names else -1
            S.preset({'name': names[(at + step) % len(names)]})
            self.build(keep='preset')
            return
        else:
            S.step({'key': key, 'step': str(step)})
        xbmc.sleep(80)          # Kodi's own changes (show, track) land first
        self.refresh_row(index)


PRESET_NAMES = (('dexhub', ('Dex Hub', 'Dex Hub')), ('cinema', ('سينما', 'Cinema')),
                ('box', ('صندوق', 'Box')), ('large', ('كبير', 'Large')))


def _logos(shown):
    """The add-on Codec Logos adds its logos to the player's own window: they rest while the glass panel lies over them."""
    if not xbmc.getCondVisibility('System.AddonIsEnabled(service.codec.logos) + Window.IsVisible(videoosd)'):
        return
    try:
        osd = xbmcgui.Window(12901)
        for cid in range(3001, 3012):       # the ids Kodi gives controls added by an add-on
            try:
                osd.getControl(cid).setVisible(shown)
            except RuntimeError:            # no such control
                pass
    except Exception as exc:
        C.log('subtitle page: the logos: %s' % exc, xbmc.LOGDEBUG)


def open_window(params):
    import xbmcaddon
    try:
        # the colours the page is drawn with exist (v5.10.298)
        from .. import skin_theme
        skin_theme.ensure_theme()
    except Exception:
        pass
    # the quick list behind (the player's Audio or Subtitles panel) closes
    xbmc.executebuiltin('Dialog.Close(1146,true)')
    xbmc.executebuiltin('Dialog.Close(1147,true)')
    addon = xbmcaddon.Addon(C.ADDON_ID)
    from . import rtl_rows
    # v5.10.678: the power menu is not the player's: right to left it opens from the left, as its button is there
    arabic = rtl_rows.active()
    # v5.10.684: over a film the panel stays by its button, on the right; its rows run right to left (dexhub_subtitles_ar.xml)
    page = 'dexhub_subtitles%s.xml' % ('' if not arabic else '_rtl' if params.get('kind') == 'power' else '_ar')
    window = SubtitleWindow(page, addon.getAddonInfo('path'), 'Default', '1080i',
                            section=params.get('section') or '',
                            kind=params.get('kind') if params.get('kind') in ('audio', 'power') else 'subtitles')
    _logos(False)
    window.doModal()
    window.closed = True
    _logos(True)
    # a search or a download still running ends here, before the add-on's
    # interpreter does (a thread calling Kodi after it would be unsafe)
    for th in list(window.threads):
        th.join(20)
    after = window.comm_after
    power_after = window.power_after
    del window
    if power_after:
        xbmc.sleep(150)
        if power_after.startswith('pw:'):
            from .. import power_menu as PM
            PM.run(key=power_after[3:])
        else:
            builtin = next((t[4] for t in SubtitleWindow.TOOLS if t[0] == power_after), '')
            if builtin:
                xbmc.executebuiltin(builtin)
    if after:
        from .. import commentary as CM
        if after == 'stop':
            CM.stop_commentary()
        elif after == 'phone':
            from .. import phone_remote
            phone_remote.show_qr(page='audio')
        else:
            CM.apply(after)
    return None
