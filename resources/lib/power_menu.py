# -*- coding: utf-8 -*-
"""v5.10.675: the power menu's own rows, ready for each kind of box and the viewer's to change.

Dex Hub runs on CoreELEC boxes (Android beside it), LibreELEC PCs (Windows beside it), the Kodi
app on Android TV and on computers. Each row of CATALOG says where it works; a preset picks the rows
that suit the box (auto), the fewest (simple) or every one that works here (all), or the viewer's own
list and order (custom). skin.dexhub's DialogButtonMenu.xml shows up to SLOTS rows from the Window(Home)
properties dhs.pw.<n>.label / .icon; a row runs plugin://...?action=power_do&slot=<n>.
"""
import json
import os

import xbmc
import xbmcgui
import xbmcvfs

HOME = xbmcgui.Window(10000)
SLOTS = 12
P = 'dhs.pw.'
ICON = 'dexhub/power/%s.png'


def _arabic():
    return xbmc.getLanguage(xbmc.ISO_639_1) == 'ar'


def _t(ar, en):
    return ar if _arabic() else en


def _has(condition):
    try:
        return bool(xbmc.getCondVisibility(condition))
    except Exception:
        return False


def coreelec():
    return _has('System.HasAddon(service.coreelec.settings)')


def libreelec():
    return _has('System.HasAddon(service.libreelec.settings)')


def android():
    return _has('System.Platform.Android')


def computer():
    return _has('System.Platform.Windows | System.Platform.OSX') or (
        _has('System.Platform.Linux') and not (coreelec() or libreelec() or android() or
                                                 _has('System.HasAddon(service.osmc.settings)')))


def _efi(name):
    from . import power
    return power.windows_entry() is not None if name == 'windows' else power.can_open_firmware()


# key: (Arabic, English, icon, what it runs, where it works)
# v5.10.680: the first three belong to Dex Hub's system add-on (service.dexhub.boot) and show only where it is.
# It looks for them in this exact form and adds them itself when they are missing: do not reword them.
CATALOG = (
    ('systems', 'الأنظمة', 'Systems', 'reboot', 'RunScript(service.dexhub.boot)',
     lambda: _has('System.HasAddon(service.dexhub.boot)')),
    ('phone', 'ريموت الجوال', 'Phone remote', 'awake', 'RunScript(service.dexhub.boot,phone)',
     lambda: _has('System.HasAddon(service.dexhub.boot)')),
    ('headphones', 'سماعة محيطي', 'Surround headphones', 'person', 'RunScript(service.dexhub.boot,headphones)',
     lambda: _has('System.HasAddon(service.dexhub.boot)')),
    ('reboot', 'إعادة التشغيل', 'Reboot', 'reboot', 'Reboot', lambda: _has('System.CanReboot')),
    ('android', 'إعادة التشغيل على أندرويد', 'Reboot to Android', 'reboot', ':android', coreelec),
    ('windows', 'أعد التشغيل على ويندوز', 'Reboot to Windows', 'reboot', ':windows',
     lambda: libreelec() and _efi('windows')),
    ('bios', 'أعد التشغيل على البايوس', 'Reboot to BIOS', 'settings', ':bios', lambda: libreelec() and _efi('bios')),
    ('power_off', 'إطفاء الجهاز', 'Power off', 'power', 'Powerdown', lambda: _has('System.CanPowerDown')),
    ('suspend', 'سكون', 'Suspend', 'moon', 'Suspend', lambda: _has('System.CanSuspend')),
    ('hibernate', 'إسبات', 'Hibernate', 'moon', 'Hibernate', lambda: _has('System.CanHibernate')),
    ('restart_kodi', 'إعادة تشغيل كودي', 'Restart Kodi', 'reload', 'RestartApp', lambda: not android()),
    ('exit_kodi', 'الخروج من كودي', 'Exit Kodi', 'exit', 'Quit',
     lambda: not (coreelec() or libreelec() or _has('System.HasAddon(service.osmc.settings)'))),
    ('minimize', 'تصغير كودي', 'Minimise Kodi', 'exit', 'Minimize', lambda: android() or computer()),
    ('android_settings', 'إعدادات أندرويد', 'Android settings', 'settings',
     'StartAndroidActivity(com.android.settings)', android),
    ('tv_off', 'إطفاء التلفزيون (CEC)', 'Turn the TV off (CEC)', 'power', 'CECStandby',
     lambda: coreelec() or libreelec() or android()),
    ('tv_on', 'تشغيل التلفزيون وجعله على الجهاز (CEC)', 'TV on, this input (CEC)', 'awake', 'CECActivateSource',
     lambda: coreelec() or libreelec() or android()),
    ('timer', 'مؤقت الإطفاء', 'Shutdown timer', 'timer', 'AlarmClock(shutdowntimer,Shutdown())',
     lambda: _has('!System.HasAlarm(shutdowntimer) + [System.CanPowerDown | System.CanSuspend | System.CanHibernate]')),
    ('timer_off', 'إلغاء مؤقت الإطفاء', 'Cancel the shutdown timer', 'timer', 'CancelAlarm(shutdowntimer)',
     lambda: _has('System.HasAlarm(shutdowntimer)')),
    ('screensaver', 'شاشة التوقف الحين', 'Screensaver now', 'moon', 'ActivateScreensaver', lambda: True),
    ('logoff', 'تبديل الملف الشخصي', 'Switch profile', 'person', 'System.LogOff',
     lambda: _has('Integer.IsGreater(System.ProfileCount,1)')),
)
KEYS = [row[0] for row in CATALOG]
# their own signs: the box under the clock shows a row's name only while it is chosen (CATALOG stays word for word)
FACES = {'systems': 'systems', 'phone': 'phone', 'headphones': 'headphones', 'windows': 'windows', 'bios': 'chip', 'android': 'tablet',
         'minimize': 'minimize', 'tv_off': 'tv', 'tv_on': 'tv'}


def _row(key):
    return next((row for row in CATALOG if row[0] == key), None)


def works(key):
    row = _row(key)
    try:
        return bool(row and row[5]())
    except Exception:
        return False


def preset_rows(name):
    """The rows of a ready list for this box, in their order."""
    if name == 'simple':
        wanted = ['reboot', 'power_off'] if not android() else ['exit_kodi', 'minimize']
    elif name == 'all':
        wanted = list(KEYS)
    else:                                   # auto: what suits this kind of box
        if coreelec():
            wanted = ['reboot', 'android', 'power_off', 'suspend', 'restart_kodi', 'tv_off', 'timer', 'timer_off']
        elif libreelec():
            wanted = ['systems', 'phone', 'headphones', 'reboot', 'windows', 'bios', 'power_off', 'suspend', 'restart_kodi', 'tv_off', 'timer',
                      'timer_off']
        elif android():
            wanted = ['exit_kodi', 'minimize', 'android_settings', 'tv_off', 'tv_on', 'timer', 'timer_off',
                      'screensaver']
        else:
            wanted = ['exit_kodi', 'minimize', 'restart_kodi', 'reboot', 'power_off', 'suspend', 'timer',
                      'timer_off']
    return [key for key in wanted if works(key)]


# ---------------------------------------------------------------- the viewer's choice
def _path():
    folder = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/')
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, 'power_menu.json')


def choice():
    try:
        with open(_path(), 'r', encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    return {'preset': data.get('preset') or 'auto', 'items': [k for k in data.get('items') or [] if k in KEYS]}


def save(preset, items=None):
    data = {'preset': preset, 'items': list(items or [])}
    with open(_path() + '.new', 'w', encoding='utf-8') as handle:
        json.dump(data, handle)
    os.replace(_path() + '.new', _path())
    publish()


def rows():
    chosen = choice()
    if chosen['preset'] == 'custom':
        return [key for key in chosen['items'] if works(key)]
    return preset_rows(chosen['preset'])


def publish():
    """The rows into the skin's properties (the menu reads them each time it opens)."""
    keys = rows()[:SLOTS]
    for n in range(1, SLOTS + 1):
        key = keys[n - 1] if n <= len(keys) else ''
        row = _row(key)
        HOME.setProperty(P + '%d.key' % n, key)
        HOME.setProperty(P + '%d.label' % n, _t(row[1], row[2]) if row else '')
        HOME.setProperty(P + '%d.icon' % n, ICON % FACES.get(key, row[3]) if row else '')
    HOME.setProperty(P + 'count', str(len(keys)))
    HOME.setProperty(P + 'edit', _t('تخصيص قائمة الطاقة', 'Customise the power menu'))


def run(slot=None, key=None):
    """A row of the menu, by its slot (the skin) or its key."""
    if not key:
        try:
            key = HOME.getProperty(P + '%d.key' % int(slot))
        except (TypeError, ValueError):
            key = ''
    row = _row(key)
    if not row:
        return False
    action = row[4]
    if action.startswith(':'):
        from . import power
        if action == ':android':
            return power.reboot_to_android()
        return power.reboot_to(action[1:])
    xbmc.log('[DexHub] power menu: %s' % key, xbmc.LOGINFO)
    xbmc.executebuiltin(action)
    if key in ('timer', 'timer_off'):
        xbmc.sleep(400)
        publish()                           # the timer's two rows follow its state
    return True


# ---------------------------------------------------------------- the editor
PRESETS = (('auto', 'جاهزة لجهازك', 'Ready for this box'), ('simple', 'بسيطة', 'Simple'),
           ('all', 'كل الأزرار', 'Every row'))


def _names(keys):
    return _t('، ', ', ').join(_t(_row(k)[1], _row(k)[2]) for k in keys) if keys else _t('فاضية', 'empty')


def edit():
    """Ready lists to pick, or the viewer's own rows and their order."""
    dialog = xbmcgui.Dialog()
    while True:
        chosen = choice()
        current = chosen['preset']
        labels, acts = [], []
        for name, ar, en in PRESETS:
            mark = '✓ ' if current == name else ''
            item = xbmcgui.ListItem(mark + _t('قائمة ', 'List: ') + _t(ar, en), _names(preset_rows(name)))
            labels.append(item)
            acts.append(name)
        own = chosen['items'] if current == 'custom' else rows()
        labels.append(xbmcgui.ListItem(('✓ ' if current == 'custom' else '') + _t('اختر الأزرار بنفسك', 'Pick the rows yourself'),
                                       _names([k for k in own if works(k)])))
        acts.append('pick')
        labels.append(xbmcgui.ListItem(_t('رتّب الأزرار', 'Order the rows'), _names(rows())))
        acts.append('order')
        at = dialog.select(_t('قائمة الطاقة', 'Power menu'), labels, useDetails=True)
        if at < 0:
            return
        act = acts[at]
        if act in ('auto', 'simple', 'all'):
            save(act)
            xbmcgui.Dialog().notification(_t('قائمة الطاقة', 'Power menu'), _t('انحفظت', 'Saved'),
                                          xbmcgui.NOTIFICATION_INFO, 1500)
        elif act == 'pick':
            available = [k for k in KEYS if works(k)]
            have = rows()
            picked = dialog.multiselect(_t('الأزرار اللي تبيها', 'The rows you want'),
                                        [_t(_row(k)[1], _row(k)[2]) for k in available],
                                        preselect=[i for i, k in enumerate(available) if k in have])
            if picked is None:
                continue
            keys = [k for k in have if k in [available[i] for i in picked]]
            keys += [available[i] for i in picked if available[i] not in keys]
            save('custom', keys)
        elif act == 'order':
            keys = rows()
            while keys:
                at = dialog.select(_t('اختر زر تنقله', 'Pick a row to move'),
                                   ['%d.  %s' % (n + 1, _t(_row(k)[1], _row(k)[2])) for n, k in enumerate(keys)])
                if at < 0:
                    break
                to = dialog.select(_t('حطه في المكان', 'Put it at'),
                                   ['%d' % (n + 1) for n in range(len(keys))], preselect=at)
                if to < 0 or to == at:
                    continue
                keys.insert(to, keys.pop(at))
                save('custom', keys)
