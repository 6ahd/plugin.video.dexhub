# -*- coding: utf-8 -*-
"""Whole-Kodi backups and their restore (v5.10.569).

Two kinds of ZIP, next to Dex Hub's own part-by-part backup (backup.py):

  full      everything in Kodi's home folder: the add-ons (with their
            repositories), userdata (Kodi's settings, every add-on's
            settings and data, sources, favourites, keymaps, the library
            databases, profiles). A new device restored from it is the old one.
  settings  userdata only: Kodi's own settings and every add-on's settings
            and data, the library and favourites, without the add-ons
            themselves (the ZIP lists them; the restore installs the missing
            ones from their repositories when it can).

Left out of both: the picture cache (Thumbnails, Textures*.db, which Kodi
rebuilds), downloaded add-on ZIPs (addons/packages), temp folders, logs.
Each ZIP holds dexhub_kodi_backup.json (kind, date, device, Kodi version,
the installed add-ons).

A restore writes the files back into Kodi's home folder, then closes Kodi at
once (without letting it save its settings over the restored ones): the next
start is the restored Kodi.

v5.10.635: the settings files (Kodi's guisettings.xml and its other userdata
XML, every add-on's settings.xml) are written last, after the closing notice,
and Kodi closes the moment they are written. Written first, as before, Kodi
and the running add-ons kept saving their settings from memory while the rest
of a full backup was written and the notice waited for OK, and a restored
device came back without Kodi's settings (Dec 2026).

v5.10.669: the full backup came out far too large (2.2 GB on a Mac whose add-ons
are 1.3 GB). A third of it was things a restored Kodi makes again by itself, and
nothing kept a backup made by another tool, or one renamed, out of the next one.
Left out now, in both kinds (the way OpenWizard's build backup and AB Tools'
do it, and further):

  caches of Dex Hub   cache.db, the TMDb cache, the saved Home rows and title
                      pages (skin/rows, skin/titles), the focus art, seek
                      previews, theme tunes, calendar and search caches, its
                      .bak safety copies
  caches of others    any add-on's database with "cache" in its name, TMDb
                      Helper's databases (its settings and players stay)
  old backups         a ZIP that is itself a backup, whatever its name: ours (by
                      its manifest), a wizard's build (addons + userdata inside),
                      AB Tools' (guisettings.xml + addon_data inside); and the
                      add-on ZIPs left in the add-ons folder after an install
  old databases       MyVideos121.db next to MyVideos131.db: only the newest of
                      each is Kodi's; the rest are what it upgraded from
  junk                .DS_Store, ._ files, Thumbs.db, compiled Python

A restore writes files over the present ones and removes nothing, so leaving
these out only means Kodi and the add-ons build them again.

v5.10.685: with or without the caches is asked (the user's words, 28 Dec 2026). With
them, the pictures (Thumbnails and Textures*.db, which belong together) and the caches
of Dex Hub and of the others go in too, so the restored device opens with its pictures;
temp folders, add-on packages, logs, old backups, old databases and what streams leave
behind stay out of both. The size told at the end is the ZIP's own: it was that of the
files before they were packed (687 MB for a ZIP of 332).
"""
import json
import os
import re
import shutil
import time
import zipfile

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

MANIFEST = 'dexhub_kodi_backup.json'
FORMAT = 'dexhub_kodi_backup'
SKIP_DIRS = {'thumbnails', 'packages', 'temp', 'cache', '.cache', '__pycache__', 'archive_cache', 'http_cache',
             'artcache', 'thumbs', 'lost+found', 'dexhub_backups',
             # v5.10.669
             'seek_previews', 'floppy_cache', 'focusart', 'live_cache', 'nzb-cache', 'search-cache',
             'source_results', 'ss_blur', 'peripheral_data', 'my_builds', '__macosx', '.git', '.svn'}
# v5.10.685: the caches that a backup "with the caches" keeps; the others of SKIP_DIRS are never kept
CACHE_DIRS = {'thumbnails', 'cache', '.cache', 'http_cache', 'artcache', 'thumbs', 'seek_previews', 'focusart',
              'search-cache', 'ss_blur'}
SKIP_FILES = ('kodi.log', 'kodi.old.log', 'xbmc.log', 'xbmc.old.log',
              '.ds_store', 'thumbs.db', 'access.log', 'queue.db', 'saltshd.lite.db')        # v5.10.669
# v5.10.669: Dex Hub's own folders that are caches (in its data folder, or in a profile's part of it)
_DEX_DATA = r'userdata/(?:profiles/[^/]+/)?addon_data/plugin\.video\.dexhub/(?:profiles/[^/]+/)?'
_DEX_CACHE_DIR = re.compile('^' + _DEX_DATA + r'(?:skin/(?:rows|titles)|themes)$')
_DEX_CACHE_FILE = re.compile('^' + _DEX_DATA + r'(?:anime_ids\.db|[^/]+\.bak)$')
_ADDON_DATA = re.compile(r'^userdata/(?:profiles/[^/]+/)?addon_data/')
_CACHE_DB = re.compile(r'cache[^/]*\.(?:db|sqlite|sqlite3)(?:-wal|-shm|-journal)?$')
_TMDBH_DB = re.compile(r'^userdata/(?:profiles/[^/]+/)?addon_data/plugin\.video\.themoviedb\.helper/.*\.db(?:-wal|-shm|-journal)?$')
_KODI_DB = re.compile(r'^(userdata/(?:profiles/[^/]+/)?database)/(addons|adsp|epg|mymusic|myvideos|textures|tv|viewmodes)(\d+)'
                      r'\.db(?:-wal|-shm|-journal)?$')      # an old one's -wal and -shm go with it
_TEXTURES_DB = re.compile(r'^userdata/(?:profiles/[^/]+/)?database/textures\d+\.db(?:-wal|-shm|-journal)?$')
BACKUP_ZIP_MIN = 256 * 1024            # a ZIP smaller than this is not looked into
_UNCOUNTED = ('thumbnails', 'packages', 'temp', 'lost+found')


def _t(ar, en):
    try:
        from .i18n import is_english
        return en if is_english() else ar
    except Exception:
        return ar


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] Kodi backup: %s' % msg, level)


def home():
    return xbmcvfs.translatePath('special://home/')


def _skip_file(rel, name, cache=False):
    low = name.lower()
    if low in SKIP_FILES or low.endswith(('.tmp', '.log', '.dexhub_new', '.pyc', '.pyo')) or low.startswith('._'):
        return True
    if low.startswith(('kodi_full_', 'kodi_settings_')) and low.endswith('.zip'):
        return True                     # an earlier backup kept inside Kodi's folder
    rel_low = rel.replace('\\', '/').lower()
    if not cache and rel_low.startswith('userdata/database/') and low.startswith('textures'):
        return True
    # v5.10.669
    if not cache and _ADDON_DATA.match(rel_low) and (_CACHE_DB.search(low) or _DEX_CACHE_FILE.match(rel_low) or _TMDBH_DB.match(rel_low)):
        return True                     # a cache: built again
    if low.endswith('.zip') and rel_low.startswith('addons/') and rel_low.count('/') == 1:
        return True                     # an add-on's ZIP left after its install
    return False


def _skip_dir(rel_dir):
    """v5.10.669: a folder left out by where it is (SKIP_DIRS leaves out by name alone)."""
    return bool(_DEX_CACHE_DIR.match(rel_dir.replace('\\', '/').lower()))


def is_backup_zip(path):
    """v5.10.669: this ZIP is itself a Kodi backup, whatever it is called: one of ours (its manifest),
    a wizard's build (addons and userdata inside), AB Tools' (guisettings.xml and addon_data inside),
    or Dex Hub's own data snapshot. The next backup does not carry the last one inside it."""
    try:
        if os.path.getsize(path) < BACKUP_ZIP_MIN:
            return False
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except Exception:
        return False
    tops = set(n.replace('\\', '/').split('/', 1)[0].lower() for n in names)
    if MANIFEST in names or {'addons', 'userdata'} <= tops or {'guisettings.xml', 'addon_data'} <= tops:
        return True
    if 'manifest.json' in tops and 'profiles' in tops and tops <= {'manifest.json', 'profiles', 'fonts'}:
        return True
    return False


def _old_databases(entries):
    """v5.10.669: MyVideos121.db next to MyVideos131.db is what Kodi upgraded from: the paths in the
    ZIP of every database that is not the newest of its kind in its folder."""
    newest = {}
    for _path, rel in entries:
        m = _KODI_DB.match(rel.lower())
        if m:
            key = (m.group(1), m.group(2))
            newest[key] = max(newest.get(key, 0), int(m.group(3)))
    old = set()
    for _path, rel in entries:
        m = _KODI_DB.match(rel.lower())
        if m and int(m.group(3)) < newest[(m.group(1), m.group(2))]:
            old.add(rel)
    return old


def plan(kind, root=None, left=None, cache=False):
    """[(absolute path, path in the ZIP)] and the total size. left (v5.10.669): a dict that gets
    what was left out: 'bytes' and 'files' of caches and junk, 'backups' (old backups found).
    cache (v5.10.685): the pictures and the caches go in too."""
    root = root or home()
    tops = ['userdata'] if kind == 'settings' else ['addons', 'userdata', 'media', 'system']
    out, sizes = [], {}
    left = left if left is not None else {}
    left.update({'bytes': 0, 'files': 0, 'backups': 0})

    def leave(path, backup=False):
        try:
            left['bytes'] += os.path.getsize(path)
        except OSError:
            pass
        left['files'] += 1
        left['backups'] += 1 if backup else 0

    def leave_tree(folder):
        for sub, _dirs, names in os.walk(folder):
            for name in names:
                leave(os.path.join(sub, name))
    for top in tops:
        base = os.path.join(root, top)
        if not os.path.isdir(base):
            continue
        for folder, dirs, names in os.walk(base):
            rel_folder = os.path.relpath(folder, root).replace('\\', '/')
            keep = []
            for d in dirs:
                if cache and (d.lower() in CACHE_DIRS or _skip_dir(rel_folder + '/' + d)):
                    keep.append(d)
                    continue
                if d.lower() in _UNCOUNTED:
                    continue                        # tens of thousands of pictures: not walked to be counted
                if d.lower() in SKIP_DIRS or _skip_dir(rel_folder + '/' + d):
                    leave_tree(os.path.join(folder, d))
                else:
                    keep.append(d)
            dirs[:] = keep
            for name in names:
                path = os.path.join(folder, name)
                rel = rel_folder + '/' + name
                if os.path.islink(path):
                    continue
                if _skip_file(rel, name, cache):
                    leave(path)
                    continue
                if name.lower().endswith('.zip') and is_backup_zip(path):
                    leave(path, backup=True)
                    _log('an old backup is left out: %s' % rel)
                    continue
                try:
                    sizes[rel] = os.path.getsize(path)
                except OSError:
                    continue
                out.append((path, rel))
    old = _old_databases(out)
    if old:
        for path, rel in out:
            if rel in old:
                leave(path)
        out = [(path, rel) for path, rel in out if rel not in old]
    total = sum(sizes[rel] for _path, rel in out)
    _log('%s backup%s: %d files, %s; left out %d files, %s (%d old backups)'
         % (kind, ' with the caches' if cache else '', len(out), _gb(total), left['files'], _gb(left['bytes']), left['backups']))
    return out, total


def installed_addons():
    try:
        answer = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.GetAddons',
            'params': {'properties': ['name', 'version', 'enabled']}})))
        return [{'id': a.get('addonid'), 'name': a.get('name'), 'version': a.get('version'), 'enabled': a.get('enabled')}
                for a in (answer.get('result') or {}).get('addons') or []]
    except Exception:
        return []


def _manifest(kind, files_count, size, cache=False):
    return {'format': FORMAT, 'version': 1, 'kind': kind, 'created': int(time.time()),
            'device': xbmc.getInfoLabel('System.FriendlyName') or 'Kodi',
            'platform': next((p for p in ('Android', 'Windows', 'OSX', 'IOS', 'TVOS', 'Linux')
                              if xbmc.getCondVisibility('System.Platform.%s' % p)), ''),
            'kodi': xbmc.getInfoLabel('System.BuildVersion'), 'files': files_count, 'size': size, 'cache': bool(cache),
            'addons': installed_addons()}


def _gb(size):
    return '%.2f GB' % (size / 1073741824.0) if size >= 1073741824 else '%d MB' % max(1, size // 1048576)


# ================================================================ making one
def _ask_cache():
    """v5.10.685: True with the caches, False without, None when backed out of."""
    from .homeui.options import choose
    media = os.path.join(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path'), 'resources', 'media', 'menu')
    pick = choose(_t('الكاش', 'The caches'), [
        (_t('بدون كاش', 'Without the caches'), '', os.path.join(media, 'box-archive.png'),
         _t('أصغر وأسرع، والصور تنزل من جديد', 'Smaller and faster; pictures load again')),
        (_t('مع الكاش', 'With the caches'), '', os.path.join(media, 'layer-group.png'),
         _t('أكبر، والصور تظهر من أول تشغيل', 'Larger; pictures are there at once'))],
        subtitle=_t('إعداداتك وحساباتك تنحفظ في الحالتين', 'Your settings and accounts are kept either way'), layout='menu')
    return {0: False, 1: True}.get(pick)


def create(kind, destination_folder='', cache=None):
    """Write the ZIP; its path, or '' when cancelled or failed. cache: None asks."""
    if cache is None:
        cache = _ask_cache()
        if cache is None:
            return ''
    dialog = xbmcgui.Dialog()
    label = _t('نسخة كاملة لكودي', 'Full Kodi backup') if kind == 'full' else _t('نسخة إعدادات كودي', 'Kodi settings backup')
    progress = xbmcgui.DialogProgress()
    progress.create(label, _t('نحسب الملفات…', 'Counting the files…'))
    left = {}
    entries, total = plan(kind, left=left, cache=cache)
    progress.close()
    if not entries:
        dialog.ok(label, _t('ما لقينا ملفات نحفظها.', 'Nothing was found to back up.'))
        return ''
    if not destination_folder:
        destination_folder = dialog.browse(3, _t('وين نحفظ النسخة؟ (%s قبل الضغط)', 'Where should the backup go? (%s before packing)') % _gb(total),
                                           'files', '', False, False, 'special://home/')
    if not destination_folder:
        return ''
    stamp = time.strftime('%Y-%m-%d_%H%M')
    name = 'kodi_%s_%s.zip' % ('full' if kind == 'full' else 'settings', stamp)
    local_target = xbmcvfs.translatePath(destination_folder)
    direct = os.path.isdir(local_target) and os.access(local_target, os.W_OK)
    work = os.path.join(local_target, name) if direct else os.path.join(xbmcvfs.translatePath('special://temp/'), name)
    progress.create(label, _t('نحفظ…', 'Saving…'))
    done_bytes, failed = 0, 0
    try:
        with zipfile.ZipFile(work, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            archive.writestr(MANIFEST, json.dumps(_manifest(kind, len(entries), total, cache), ensure_ascii=False, indent=1))
            for index, (path, rel) in enumerate(entries):
                if progress.iscanceled():
                    raise KeyboardInterrupt
                if index % 25 == 0:
                    progress.update(int(done_bytes * 100 / max(1, total)),
                                    '%s\n%s / %s' % (rel[-70:], _gb(done_bytes), _gb(total)))
                try:
                    compress = zipfile.ZIP_STORED if rel.lower().endswith(
                        ('.zip', '.jpg', '.jpeg', '.png', '.webp', '.gif', '.mp4', '.mkv', '.m4a', '.mp3', '.ttf',
                         '.gz', '.7z', '.apk')) else zipfile.ZIP_DEFLATED
                    archive.write(path, rel, compress_type=compress)
                    done_bytes += os.path.getsize(path)
                except (OSError, ValueError) as exc:
                    failed += 1
                    _log('left out %s: %s' % (rel, exc), xbmc.LOGWARNING)
        packed = os.path.getsize(work)
        if not direct:
            progress.update(99, _t('ننقل الملف للمكان اللي اخترته…', 'Copying it to the place you chose…'))
            target = destination_folder.rstrip('/\\') + '/' + name
            if not xbmcvfs.copy(work, target):
                raise IOError('copy to %s failed' % destination_folder)
            os.remove(work)
            work = target
    except KeyboardInterrupt:
        progress.close()
        _remove(work)
        return ''
    except Exception as exc:
        progress.close()
        _remove(work)
        _log('backup failed: %s' % exc, xbmc.LOGERROR)
        dialog.ok(label, _t('ما كملت النسخة: %s', 'The backup did not finish: %s') % exc)
        return ''
    progress.close()
    note = _t('\n%d ملف ما انحفظ (مفتوح أو ممنوع).', '\n%d files could not be read (open or locked).') % failed if failed else ''
    if cache:
        note += _t('\nمع الكاش والصور', '\nWith the caches and pictures')
    elif left.get('bytes', 0) >= 10 * 1048576:
        # v5.10.669: what makes it smaller than the folder it came from
        note += _t('\nبدون %s كاش (ينبني من جديد)', '\nWithout %s of caches (built again)') % _gb(left['bytes'])
        if left.get('backups'):
            note += _t('، ومنها %d نسخة قديمة', ', %d old backups among it') % left['backups']
    dialog.ok(label, _t('تم ✓\n%s\n%d ملف، حجم النسخة %s (قبل الضغط %s)',
                        'Done ✓\n%s\n%d files, the backup is %s (%s before packing)') % (
        work, len(entries) - failed, _gb(packed), _gb(done_bytes)) + note)
    return work


def _remove(path):
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except Exception:
        pass


# ================================================================ restoring one
def read_manifest(path):
    with zipfile.ZipFile(path) as archive:
        try:
            data = json.loads(archive.read(MANIFEST).decode('utf-8'))
        except KeyError:
            return None
    return data if data.get('format') == FORMAT else None


def _safe(rel):
    rel = rel.replace('\\', '/')
    parts = [p for p in rel.split('/') if p not in ('', '.')]
    if not parts or '..' in parts or rel.startswith('/') or ':' in parts[0]:
        return ''
    return '/'.join(parts)


def _late(rel):
    """A settings file Kodi or a running add-on writes again from memory: restored last. So is the
    list of the pictures (v5.10.685): Kodi writes to it with every picture it draws."""
    low = rel.lower()
    if _TEXTURES_DB.match(low):
        return True
    if not low.startswith('userdata/') or not low.endswith('.xml'):
        return False
    return low.count('/') == 1 or low.endswith(('/settings.xml', '/guisettings.xml')) or \
        (low.startswith('userdata/profiles/') and low.count('/') == 3)


def extract(path, root=None, progress=None, keep=None):
    """Write the ZIP's files under Kodi's home; (written, failed)."""
    root = root or home()
    written, failed = 0, 0
    with zipfile.ZipFile(path) as archive:
        members = [m for m in archive.infolist() if m.filename != MANIFEST and not m.is_dir()]
        inside = set(m.filename.lower() for m in members)
        for index, member in enumerate(members):
            rel = _safe(member.filename)
            if not rel or (keep and not keep(rel)):
                continue
            if progress is not None and index % 25 == 0:
                if progress.iscanceled():
                    break
                progress.update(int(index * 100 / max(1, len(members))), rel[-70:])
            target = os.path.join(root, *rel.split('/'))
            try:
                folder = os.path.dirname(target)
                if not os.path.isdir(folder):
                    os.makedirs(folder)
                with archive.open(member) as source, open(target + '.dexhub_new', 'wb') as out:
                    shutil.copyfileobj(source, out, 1048576)
                os.replace(target + '.dexhub_new', target)
                if _KODI_DB.match(rel.lower()) and rel.lower().endswith('.db'):
                    # v5.10.685: what SQLite left beside the replaced database is not this one's
                    for tail in ('-wal', '-shm', '-journal'):
                        if rel.lower() + tail not in inside:
                            _remove(target + tail)
                written += 1
            except Exception as exc:
                failed += 1
                _remove(target + '.dexhub_new')
                _log('not restored %s: %s' % (rel, exc), xbmc.LOGWARNING)
    return written, failed


def restore(path=''):
    dialog = xbmcgui.Dialog()
    if not path:
        path = dialog.browse(1, _t('اختر ملف النسخة', 'Pick the backup file'), 'files', '.zip|.json')
    if not path:
        return False
    if path.lower().endswith('.json'):
        from . import backup
        return backup.restore_dialog(path)
    local = xbmcvfs.translatePath(path)
    copied = ''
    if not os.path.isfile(local):
        copied = os.path.join(xbmcvfs.translatePath('special://temp/'), 'dexhub_restore.zip')
        if not xbmcvfs.copy(path, copied):
            dialog.ok('Dex Hub', _t('ما قدرنا نقرأ الملف.', 'The file could not be read.'))
            return False
        local = copied
    try:
        manifest = read_manifest(local)
    except zipfile.BadZipFile:
        manifest = None
    if not manifest:
        dialog.ok('Dex Hub', _t('هذا الملف مو نسخة كودي من Dex Hub.', 'This file is not a Kodi backup made by Dex Hub.'))
        _remove(copied)
        return False
    kind = manifest.get('kind')
    if manifest.get('cache'):
        what_cache = _t(' مع الكاش', ' with the caches')
    else:
        what_cache = ''
    when = time.strftime('%Y-%m-%d %H:%M', time.localtime(manifest.get('created') or 0))
    what = _t('نسخة كاملة', 'A full backup') if kind == 'full' else _t('نسخة الإعدادات', 'A settings backup')
    what += what_cache
    here = next((p for p in ('Android', 'Windows', 'OSX', 'IOS', 'TVOS', 'Linux')
                 if xbmc.getCondVisibility('System.Platform.%s' % p)), '')
    warn = ''
    if kind == 'full' and manifest.get('platform') and here and manifest['platform'] != here:
        warn = _t('\n\nتنبيه: النسخة من %s وهذا الجهاز %s؛ بعض الإضافات المبنية للجهاز (مثل inputstream) ما بتشتغل.',
                  '\n\nNote: the backup is from %s and this device is %s; add-ons built for a device (inputstream…) will not work.') % (
            manifest['platform'], here)
    if not dialog.yesno(_t('استرجاع', 'Restore'), _t(
            '%s من %s (%s، كودي %s).\n\nبترجع ملفاته مكان الحالية، وبعدها يتسكّر كودي عشان يفتح بالنسخة.',
            '%s from %s (%s, Kodi %s).\n\nIts files replace the current ones, then Kodi closes so it opens as the backup.') % (
            what, manifest.get('device') or '?', when, manifest.get('kodi') or '?') + warn):
        _remove(copied)
        return False
    progress = xbmcgui.DialogProgress()
    progress.create(_t('استرجاع', 'Restore'), '')
    written, failed = extract(local, progress=progress, keep=lambda rel: not _late(rel))
    progress.close()
    missing = []
    if kind == 'settings':
        have = {a['id'] for a in installed_addons()}
        missing = [a['id'] for a in manifest.get('addons') or [] if a.get('id') and a['id'] not in have]
        _save_missing(missing)
    note = _t('\n%d ملف ما ترجّع.', '\n%d files were not restored.') % failed if failed else ''
    if missing:
        note += _t('\n%d إضافة ناقصة، بنثبّتها من مستودعاتها لما يفتح كودي.',
                   '\n%d add-ons are missing; they are installed from their repositories when Kodi opens.') % len(missing)
    dialog.ok(_t('استرجاع', 'Restore'), _t('ترجّع %d ملف ✓', '%d files restored ✓') % written + note +
              _t('\n\nلما تضغط OK نرجّع الإعدادات ويتسكّر كودي على طول، افتحه من جديد.',
                 '\n\nPress OK: the settings are put back and Kodi closes at once; open it again.'))
    # the settings last, then closed at once: Kodi and the add-ons still running write their
    # settings from memory, over restored ones written earlier (or a normal exit would)
    late, late_failed = extract(local, keep=_late)
    _remove(copied)
    _log('restored %d files and %d settings files (%d failed) from a %s backup; closing Kodi'
         % (written, late, failed + late_failed, kind))
    os._exit(0)


# ================================================================ add-ons missing after a settings restore
def _missing_file():
    return xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/restore_missing_addons.json')


def _save_missing(ids):
    try:
        if ids:
            with open(_missing_file(), 'w', encoding='utf-8') as handle:
                json.dump(ids, handle)
    except Exception as exc:
        _log('missing add-ons not noted: %s' % exc, xbmc.LOGWARNING)


def install_missing():
    """Called by the service at start: InstallAddon for each add-on the restored settings belong to."""
    path = _missing_file()
    if not os.path.isfile(path):
        return
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            ids = json.load(handle) or []
        os.remove(path)
    except Exception:
        return
    monitor = xbmc.Monitor()
    for addon_id in ids:
        if monitor.abortRequested():
            break
        if not xbmc.getCondVisibility('System.HasAddon(%s)' % addon_id):
            xbmc.executebuiltin('InstallAddon(%s)' % addon_id, True)
            monitor.waitForAbort(2)


# ================================================================ the menu
def menu():
    # v5.10.623: Settings' cards (an icon, the name, and its whole line under it): in the list the
    # line sat beside the name and was cut ("…يد يصير نفس القديم")
    from .homeui.options import choose
    import xbmcaddon

    def icon(name):
        return os.path.join(xbmcaddon.Addon('plugin.video.dexhub').getAddonInfo('path'),
                            'resources', 'media', 'menu', name + '.png')
    options = [
        (_t('نسخة كاملة لكودي', 'Full Kodi backup'), '', icon('box-archive'),
         _t('كل شي: الإضافات والإعدادات والمكتبة', 'Everything: add-ons, settings, library')),
        (_t('نسخة إعدادات كودي كلها', 'All of Kodi\'s settings'), '', icon('gears'),
         _t('إعدادات كودي وبيانات الإضافات، بدون الإضافات', 'Kodi\'s settings and add-on data only')),
        (_t('نسخة Dex Hub فقط', 'Dex Hub only'), '', icon('layer-group'),
         _t('إعداداته ومصادره وحساباته، جزء جزء', 'Its settings, sources and accounts')),
        (_t('استرجاع من نسخة', 'Restore a backup'), '', icon('clock-rotate-left'),
         _t('أي نسخة من الثلاث (ZIP أو JSON)', 'Any of the three (ZIP or JSON)')),
    ]
    pick = choose(_t('النسخ الاحتياطي', 'Backup'), options,
                  subtitle=_t('اختر وش تحفظ — الكاملة تخلي جهاز جديد نفس القديم', 'Pick what to keep — a full backup makes a new device the old one'), layout='menu')
    if pick == 0:
        return bool(create('full'))
    if pick == 1:
        return bool(create('settings'))
    if pick == 2:
        from . import backup
        return backup.backup_dialog()
    if pick == 3:
        return restore()
    return False
