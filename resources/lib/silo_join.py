# -*- coding: utf-8 -*-
"""A new device into Silo with the help of one already in.

From Silo's own rules (docs/architecture/device-login.md):
  * each device has a session of its own; none is ever copied
  * the new device opens a device sign-in on the server and shows its code and
    QR as always. The hub only passes the code to the user's other devices
  * a code is looked up only on the server it belongs to, and only an account
    that holds the profile asked for lets it in
  * a request left before it was answered is cancelled, so nobody can approve
    it later

One point departs from them. Silo asks that a person compares the code before
it is allowed; the user chose on 1 Jan 2027 that their devices do it by
themselves («تلقائيا الكل»), knowing that whoever controls the hub could then
get into their Silo. So: a notice each time, the last ones kept on the DexCloud
page, at most AN_HOUR, and a switch there for the card with «سماح» instead.
The card also comes when no profile is named or the limit is reached.
"""
import json
import os
import re
import threading
import time
from urllib.parse import urlsplit

import xbmc
import xbmcgui

_OPEN = threading.Lock()        # one card at a time
_SEEN = {}                      # codes already shown
AN_HOUR = 5                     # let in without a press, in one hour
WAIT = 90                       # seconds a sign-in in the background waits
AGAIN = (600, 3600, 6 * 3600, 24 * 3600)        # before the next one, after each that nobody let in
_FILE = threading.Lock()
_BACK = threading.Lock()        # one sign-in in the background at a time


def _t(ar, en):
    from .hub_client import _t as say
    return say(ar, en)


def _log(text):
    xbmc.log('[DexHub] Silo join: %s' % text, xbmc.LOGINFO)


def digits(code):
    return re.sub(r'[\s-]', '', str(code or ''))


def shown(code):
    """As Silo's apps show it: 4821 7730."""
    code = digits(code)
    return '%s %s' % (code[:4], code[4:]) if len(code) == 8 else code


def _when(value):
    """An RFC 3339 instant in seconds, 0 when it is not one."""
    import calendar
    m = re.match(r'(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)$', str(value or ''))
    if not m:
        return 0
    at = calendar.timegm(tuple(int(x) for x in m.groups()[:6]) + (0, 0, 0))
    zone = m.group(7)
    if zone != 'Z':
        shift = (int(zone[1:3]) * 60 + int(zone[4:6])) * 60
        at -= shift if zone[0] == '+' else -shift
    return at


# ------------------------------------------------------------------ kept on this device, never synced
def _path():
    from . import profile_scope
    return profile_scope.path('silo_join.json')


def _kept():
    try:
        with open(_path(), encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _keep(change):
    """``change(state)`` under the lock; True when it is on disk."""
    with _FILE:
        state = _kept()
        change(state)
        path = _path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + '.tmp', 'w', encoding='utf-8') as fh:
                json.dump(state, fh, ensure_ascii=False)
            os.replace(path + '.tmp', path)
            return True
        except Exception as exc:
            _log('not kept: %s' % exc)
            return False


def automatic():
    from . import hub_client
    return not hub_client.state().get('silo_ask')


def row():
    """(label, line under it) of the switch on the DexCloud page."""
    last = (_kept().get('allowed') or [])[-1:]
    line = (_t('آخر جهاز دخل: %s • %s', 'Last device in: %s • %s') % (
        last[0].get('name') or 'Silo', time.strftime('%d/%m %H:%M', time.localtime(last[0].get('at') or 0)))
        if last else _t('أجهزتك على DexCloud تدخل حسابك من هذا الجهاز', 'Your DexCloud devices get into your account through this one'))
    return (_t('دخول أجهزتي لـSilo: %s', 'My devices into Silo: %s') % (
        _t('تلقائي', 'Automatic') if automatic() else _t('بضغطة «سماح»', 'I press Allow')), line)


def toggle():
    from . import hub_client
    hub_client.save(silo_ask=automatic())


# ------------------------------------------------------------------ the new device
def ask(pairing, profile_id=''):
    """Tell the user's other devices of this sign-in. How many were reached (0: show the code only).
    ``profile_id``: the Silo profile wanted, so a device in another account of that server stays out of it."""
    from . import hub_client, servers_space
    from .providers import silo_provider
    try:
        if not any(servers_space.roles()):
            return 0
        code = digits(pairing.get('user_code'))
        if not re.fullmatch(r'\d{8}', code):
            return 0
        value = silo_provider._api('system/identity', auth={'url': pairing.get('_server_url'), 'backend': 'silo'},
                                   profile=False, retry=False)
        if not value.get('server_id'):
            return 0
        answer = hub_client.request('POST', '/api/device/silo/ask', {
            'server_id': str(value['server_id']), 'profile_id': str(profile_id or ''), 'user_code': code,
            'expires_at': str(pairing.get('expires_at') or '')}, timeout=8)
        told = int(answer.get('told') or 0)
    except Exception as exc:
        _log('the other devices were not asked: %s' % (getattr(exc, 'status', 0) or exc.__class__.__name__))
        return 0
    _log('asked %d device(s)' % told)
    return told


def qr_text(told, url, code):
    """Beside the QR. With another device asked, that comes first and the rest is shorter: the box is small."""
    if told:
        return _t('بيدخل لحاله من جهازك الثاني. إذا سألك، اضغط «سماح» على نفس الرقم:\n\n[B]%s[/B]\n\nأو امسح الباركود، أو افتح:\n%s\n\n(رجوع للإلغاء)',
                  'Your other device lets it in. If it asks, press “Allow” on the same code:\n\n[B]%s[/B]\n\nOr scan the QR code, or open:\n%s\n\n(Back to cancel)') % (code, url)
    return ''


def choose_server():
    """The Silo servers of the user's other devices: (addresses, profile id), (None, '') for
    an address typed by hand, None when the user went back."""
    from . import servers_space
    from .homeui.options import choose
    try:
        rows = servers_space.offers() if any(servers_space.roles()) else []
    except Exception:
        rows = []
    if not rows:
        return None, ''
    labels = [('%s • %s' % (v.get('name') or 'Silo', v.get('profile') or 'Profile'), urlsplit(v['urls'][0]).netloc)
              for _k, v in rows]
    labels.append((_t('سيرفر ثاني', 'Another server'), _t('تكتب عنوانه', 'You type its address')))
    at = choose(_t('دخول Silo', 'Sign in to Silo'), labels, subtitle=_t('من أجهزتك', 'From your devices'))
    if at < 0:
        return None
    if at == len(rows):
        return None, ''
    return list(rows[at][1]['urls']), str(rows[at][1].get('profile_id') or '')


def announce():
    """Once for each: a Silo profile (or Floppy) of the user's other devices could be set up here."""
    from . import servers_space
    try:
        state = servers_space.load()
        new = [(k, v) for k, v in servers_space.offers()
               if k not in (state.get('told') or {}) and k not in (state.get('left') or {})]
        floppy = bool(state.get('floppy_wait')) and 'floppy' not in (state.get('told') or {})
        if not (new or floppy) or not _free():
            return
        if floppy and servers_space.told('floppy'):
            if xbmcgui.Dialog().yesno('Floppy', _t('Floppy مضبوط على أجهزتك الثانية.\nنركّب إضافته هنا وتتعبى لحالها؟',
                                                 'Floppy is set up on your other devices.\nInstall its add-on here? It fills in by itself.'),
                                      nolabel=_t('لا', 'No'), yeslabel=_t('ركّبها', 'Install')):
                xbmc.executebuiltin('InstallAddon(%s)' % servers_space.FLOPPY)
            return
        key, value = new[0]
        if servers_space.told(key) and xbmcgui.Dialog().yesno(
                'Silo', _t('حسابك «%s» في %s موجود على أجهزتك الثانية.\nتدخله هنا بعد؟',
                           'Your profile “%s” on %s is on your other devices.\nSign in to it here too?') % (
                    value.get('profile') or 'Silo', value.get('name') or 'Silo'),
                nolabel=_t('لا', 'No'), yeslabel=_t('ادخل', 'Sign in')):
            xbmc.executebuiltin('RunPlugin(plugin://plugin.video.dexhub/?action=silo_qr_login)')
    except Exception as exc:
        _log('offer: %s' % exc)


def _due(key):
    """Is it time to try this one in the background again?"""
    tries = (_kept().get('tries') or {}).get(key) or [0, 0]
    return not tries[0] or time.time() - tries[1] >= AGAIN[min(tries[0], len(AGAIN)) - 1]


def join():
    """This device into a Silo of the user's other devices, by itself. True when it is in.
    Only a device with no Silo at all: one it has is never replaced. Not one the user signed out of here,
    nor a profile with a PIN: those wait for the person (announce, and the Silo page)."""
    from . import servers_space
    if not servers_space.roles()[1] or not _BACK.acquire(False):
        return False
    try:
        if servers_space.silo_accounts():
            return False
        state, kept = servers_space.load(), _kept()
        if state.get('left') or state.get('had'):       # it had one and the user signed it out
            return False
        for key, value in servers_space.offers():
            if key in (kept.get('pin') or {}) or not value.get('profile_id') or not _due(key):
                continue
            return _join(key, value)
    except Exception as exc:
        _log('not joined: %s' % (getattr(exc, 'status', 0) or exc.__class__.__name__))
    finally:
        _BACK.release()
    return False


def _join(key, value):
    from . import servers_space
    from .providers import silo_provider
    want = str(value['profile_id'])

    def tried(asked):
        def change(state):
            row = state.setdefault('tries', {}).setdefault(key, [0, 0])
            row[0], row[1] = (row[0] + 1 if asked else max(1, row[0])), int(time.time())
        _keep(change)

    pairing = None
    for url in value.get('urls') or []:
        try:
            pairing = silo_provider.start_device_login(url)
            break
        except Exception:
            continue
    if pairing is None:
        tried(False)
        return False
    linked, waiting = None, True
    try:
        told = ask(pairing, want)
        tried(bool(told))
        if not told:
            return False
        # the code, for a device that is set to ask: there is something to compare it with
        xbmcgui.Dialog().notification('Silo', _t('يدخل من أجهزتك • الرقم %s', 'Signing in through your devices • %s') % shown(pairing.get('user_code')),
                                      xbmcgui.NOTIFICATION_INFO, 8000, sound=False)
        monitor, end = xbmc.Monitor(), time.time() + WAIT
        while time.time() < end:
            if monitor.waitForAbort(max(2, min(int(pairing.get('interval') or 5), 10))):
                return False
            status, answer = silo_provider.poll_device_login(pairing)
            if status == 'approved':
                linked, waiting = answer, False
                break
            if status in ('denied', 'expired', 'consumed', 'canceled'):
                waiting = False
                return False
    finally:
        if waiting:
            silo_provider.cancel_device_login(pairing)
    if not linked:
        return False
    used = False
    try:
        profile = next((p for p in silo_provider.list_profiles(linked) if str(p.get('id') or '') == want), None)
        if profile is not None and profile.get('has_pin'):
            _keep(lambda state: state.setdefault('pin', {}).update({key: int(time.time())}))
        elif profile is not None and not servers_space.silo_accounts():         # none came meanwhile
            silo_provider.select_profile(linked, profile)
            used = True
    finally:
        if not used:
            silo_provider.end_session(linked)
    if not used:
        return False
    _keep(lambda state: (state.get('tries') or {}).pop(key, None))
    try:
        import xbmcaddon
        xbmcaddon.Addon('plugin.video.dexhub').setSetting('silo_in_sources', 'true')
        from . import server_accounts
        server_accounts.changed('silo')
    except Exception:
        pass
    _log('joined')
    xbmcgui.Dialog().notification('Silo', _t('دخل Silo من أجهزتك ✓ • %s', 'Silo is in, through your devices ✓ • %s') % _plain(profile.get('name')),
                                  xbmcgui.NOTIFICATION_INFO, 5000, sound=False)
    return True


def _free():
    """Nothing plays and no window is open over the page."""
    return not (xbmc.getCondVisibility('Player.HasMedia') or xbmc.getCondVisibility('System.HasActiveModalDialog')
                or xbmc.getCondVisibility('System.ScreenSaverActive'))


# ------------------------------------------------------------------ the device already in
def _account(server_id, profile_id=''):
    """(slot, auth) of this device's account on that server, None without one. With
    ``profile_id`` only the account that holds that profile, by the server's own list:
    the new device lands in the account that allows it."""
    from . import account_slots, servers_space
    from .providers import silo_provider
    if not server_id:
        return None
    state = servers_space.load()
    try:
        for slot, auth in servers_space.silo_accounts():
            if servers_space.silo_id(auth, state) != server_id:
                continue
            if profile_id and str(auth.get('profile_id') or '') != profile_id:
                try:
                    with account_slots.use('silo', slot):
                        if profile_id not in [str(p.get('id') or '') for p in silo_provider.list_profiles()]:
                            continue
                except Exception:
                    continue
            return slot, auth
    finally:
        servers_space.save_sid(state)
    return None


def _plain(text, most=40):
    """A name someone else chose: one line, no Kodi markup."""
    return re.sub(r'[\[\]\s]+', ' ', str(text or '')).strip()[:most]


def card(info, auth):
    """What the person reads before allowing it: four short lines, the code first (the box holds five)."""
    asked = _when(info.get('requested_at'))
    at = ' • ' + time.strftime('%H:%M', time.localtime(asked)) if asked else ''
    return '\n'.join((
        _t('الرقم: [B]%s[/B]', 'Code: [B]%s[/B]') % shown(info.get('user_code')),
        _t('اسمح فقط إذا كان نفس الرقم على الجهاز الجديد', 'Allow only if the new device shows the same code'),
        _t('الجهاز: %s%s', 'Device: %s%s') % (_plain(info.get('device_name')) or 'Silo', at),
        _t('السيرفر: %s (%s)', 'Server: %s (%s)') % (
            _plain(info.get('server_name') or auth.get('server_name')) or 'Silo', urlsplit(str(auth.get('url') or '')).netloc)))


def on_notice(notice):
    """The hub passed a code on. Every check is made on the user's own server, not on the notice."""
    from . import account_slots, servers_space
    from .providers import silo_provider
    code = digits(notice.get('user_code'))
    now = time.time()
    for old in [c for c, at in _SEEN.items() if now - at > 1800]:
        _SEEN.pop(old, None)
    if not re.fullmatch(r'\d{8}', code) or code in _SEEN or not any(servers_space.roles()):
        return False
    until = _when(notice.get('expires_at'))
    if until and until < now:
        return False
    found = _account(str(notice.get('server_id') or ''), str(notice.get('profile_id') or ''))
    if not found or not _OPEN.acquire(False):
        return False
    try:
        _SEEN[code] = now
        slot, auth = found
        recent = [r for r in _kept().get('allowed') or [] if r.get('auto') and now - (r.get('at') or 0) < 3600]
        alone = bool(notice.get('profile_id')) and automatic() and len(recent) < AN_HOUR
        if not alone and not _free():
            # nothing opens over a film: the new device still has its QR
            xbmcgui.Dialog().notification('Silo', _t('جهاز يبي يدخل Silo. استخدم الـQR عليه', 'A device wants to sign in to Silo. Use its QR code'),
                                          xbmcgui.NOTIFICATION_INFO, 5000, sound=False)
            return False
        with account_slots.use('silo', slot):
            info = silo_provider.device_request(code)
            if (str(info.get('status') or '') != 'pending' or info.get('temporary')
                    or str(info.get('client_purpose') or 'device_login') != 'device_login'
                    or digits(info.get('user_code')) != code
                    or (info.get('server_id') and info['server_id'] != notice.get('server_id'))):
                _log('not a sign-in waiting on this server')
                return False
            name = _plain(info.get('device_name')) or 'Silo'
            # written down first: what cannot be counted and shown later is not let in alone
            if alone and not _keep(lambda state: state.update(
                    allowed=((state.get('allowed') or []) + [{'name': name, 'at': int(now), 'auto': 1}])[-20:])):
                return False
            if not alone and not xbmcgui.Dialog().yesno(_t('جهاز يبي يدخل حسابك في Silo', 'A device wants into your Silo account'), card(info, auth),
                                           nolabel=_t('لا', 'No'), yeslabel=_t('سماح', 'Allow')):
                _log('not allowed')
                return False
            silo_provider.approve_device(code)
        _log('allowed%s' % (' by itself' if alone else ''))
        if alone:
            xbmcgui.Dialog().notification('Silo', _t('دخل حسابك: %s', 'Now in your account: %s') % name, xbmcgui.NOTIFICATION_INFO, 6000, sound=False)
            return True
        _keep(lambda state: state.update(allowed=((state.get('allowed') or []) + [{'name': name, 'at': int(now)}])[-20:]))
        from .hub_client import _note
        _note(_t('سمحت له ✓ يدخل الحين', 'Allowed ✓ it signs in now'))
        return True
    except Exception as exc:
        _log('not done: %s' % (getattr(exc, 'status', 0) or exc.__class__.__name__))
        if getattr(exc, 'status', 0):       # the server said no: it is not in (without an answer it may be, and stays listed)
            _keep(lambda state: state.update(allowed=[r for r in state.get('allowed') or [] if not (r.get('auto') and r.get('at') == int(now))]))
        xbmcgui.Dialog().notification('Silo', _t('ما تم السماح. استخدم الـQR على الجهاز الجديد', 'Not allowed. Use the QR code on the new device'),
                                      xbmcgui.NOTIFICATION_WARNING, 4500, sound=False)
        return False
    finally:
        _OPEN.release()
