# -*- coding: utf-8 -*-
"""Reboot to Android from CoreELEC (v5.10.131), as Arctic Fuse 3's shortcut does.

CoreELEC's rebootfromnand marks the next start for the box's internal system
(Android), and Kodi's Reboot starts it. Offered only where CoreELEC runs.
"""
import xbmc
import xbmcgui

REBOOT_FROM_NAND = '/usr/sbin/rebootfromnand'


def coreelec():
    """Is this Kodi CoreELEC's? (its settings add-on is part of the system)"""
    try:
        return bool(xbmc.getCondVisibility('System.HasAddon(service.coreelec.settings)'))
    except Exception:
        return False


def appliance():
    """v5.10.367: Kodi is the box's whole system (CoreELEC, LibreELEC, OSMC):
    leaving Kodi leaves nothing, so Dex Hub never offers to exit it there."""
    try:
        return bool(xbmc.getCondVisibility(
            'System.HasAddon(service.coreelec.settings) | System.HasAddon(service.libreelec.settings) | '
            'System.HasAddon(service.osmc.settings) | System.HasAddon(script.osmc.settings)'))
    except Exception:
        return False


def reboot_to_android(tr=None, confirm=True):
    """Restart the box into Android; False when the user changed their mind."""
    tr = tr or (lambda text: text)
    if confirm and not xbmcgui.Dialog().yesno('Dex Hub', tr('يعيد الجهاز التشغيل إلى أندرويد. متابعة؟')):
        return False
    xbmc.log('[DexHub] power: reboot to Android', xbmc.LOGINFO)
    xbmc.executebuiltin('System.ExecWait("%s")' % REBOOT_FROM_NAND, True)
    xbmc.executebuiltin('Reboot')
    return True


# ---------------------------------------------------------------- v5.10.675: a PC with LibreELEC and Windows
# (box 64, a GMKtec K12: LibreELEC first in the firmware's order, Windows after it). The firmware's
# BootNext starts Windows once; OsIndications' first bit opens the firmware's setup once. Both are
# EFI variables Kodi (root on LibreELEC) writes itself: the build has no efibootmgr.
EFIVARS = '/sys/firmware/efi/efivars'
GLOBAL = '8be4df61-93ca-11d2-aa0d-00e098032b8c'
P_WINDOWS, P_BIOS = 'dhs.power.windows', 'dhs.power.bios'


def _var(name):
    try:
        with open('%s/%s-%s' % (EFIVARS, name, GLOBAL), 'rb') as handle:
            return handle.read()[4:]
    except OSError:
        return None


def _set_var(name, data):
    import struct
    import subprocess
    path = '%s/%s-%s' % (EFIVARS, name, GLOBAL)
    import os
    if os.path.exists(path):
        subprocess.run(['chattr', '-i', path], capture_output=True, timeout=5)   # efivarfs guards its files
    with open(path, 'wb', buffering=0) as handle:
        handle.write(struct.pack('<I', 7) + data)                                  # non-volatile, boot and run time


def _del_var(name):
    import os
    import subprocess
    path = '%s/%s-%s' % (EFIVARS, name, GLOBAL)
    if os.path.exists(path):
        subprocess.run(['chattr', '-i', path], capture_output=True, timeout=5)
        try:
            os.remove(path)
        except OSError as exc:
            xbmc.log('[DexHub] power: %s not removed: %s' % (name, exc), xbmc.LOGWARNING)


def windows_entry():
    """The firmware's number of Windows Boot Manager, or None (no EFI, no Windows)."""
    import os
    import struct
    try:
        names = os.listdir(EFIVARS)
    except OSError:
        return None
    for name in sorted(names):
        if not (name.startswith('Boot') and name.endswith(GLOBAL) and len(name) == 8 + 1 + len(GLOBAL)):
            continue
        number = name[4:8]
        if not all(c in '0123456789ABCDEF' for c in number):
            continue
        data = _var(name[:8]) or b''
        description = data[6:].split(b'\x00\x00\x00')[0] + b'\x00'
        if 'windows boot manager' in description.decode('utf-16-le', 'replace').lower():
            return int(number, 16)
    return None


def can_open_firmware():
    import struct
    data = _var('OsIndicationsSupported')
    return bool(data and len(data) >= 8 and struct.unpack('<Q', data[:8])[0] & 1)


def publish():
    """The power menu's two rows (skin.dexhub DialogButtonMenu.xml): their names, where they apply."""
    home = xbmcgui.Window(10000)
    if not xbmc.getCondVisibility('System.HasAddon(service.libreelec.settings)'):
        return
    arabic = xbmc.getLanguage(xbmc.ISO_639_1) == 'ar'
    if windows_entry() is not None:
        home.setProperty(P_WINDOWS, 'أعد التشغيل على ويندوز' if arabic else 'Reboot to Windows')
    if can_open_firmware():
        home.setProperty(P_BIOS, 'أعد التشغيل على البايوس' if arabic else 'Reboot to BIOS')


def reboot_to(target, confirm=True):
    import struct
    arabic = xbmc.getLanguage(xbmc.ISO_639_1) == 'ar'
    if target == 'windows':
        number = windows_entry()
        if number is None:
            return False
        ask = 'يشتغل ويندوز مرة وحدة، وبعدها يرجع LibreELEC. متابعة؟' if arabic else \
            'Windows starts once, then LibreELEC again. Continue?'
        if confirm and not xbmcgui.Dialog().yesno('Dex Hub', ask):
            return False
        _set_var('BootNext', struct.pack('<H', number))
    elif target == 'bios':
        if not can_open_firmware():
            return False
        ask = 'يفتح البايوس عند إعادة التشغيل. متابعة؟' if arabic else 'The BIOS opens on the restart. Continue?'
        if confirm and not xbmcgui.Dialog().yesno('Dex Hub', ask):
            return False
        # box 64 (24 Dec 2026): the BIOS did not open. A BootNext the system left (LibreELEC's own number)
        # starts its entry before the firmware looks at OsIndications: it goes, then the request is
        # written, read back, and systemd restarts with --firmware-setup (it writes the same request)
        _del_var('BootNext')
        now = _var('OsIndications') or b'\x00' * 8
        _set_var('OsIndications', struct.pack('<Q', struct.unpack('<Q', now[:8].ljust(8, b'\x00'))[0] | 1))
        back = _var('OsIndications') or b''
        xbmc.log('[DexHub] power: OsIndications now %s, BootNext %s' % (back.hex(), (_var('BootNext') or b'').hex()),
                 xbmc.LOGINFO)
        import shutil
        import subprocess
        if shutil.which('systemctl'):
            xbmc.log('[DexHub] power: reboot to bios (systemctl --firmware-setup)', xbmc.LOGINFO)
            subprocess.Popen(['systemctl', 'reboot', '--firmware-setup'])
            return True
    else:
        return False
    xbmc.log('[DexHub] power: reboot to %s' % target, xbmc.LOGINFO)
    xbmc.executebuiltin('Reboot')
    return True
