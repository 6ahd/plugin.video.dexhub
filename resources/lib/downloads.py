# -*- coding: utf-8 -*-
"""Downloads (Dex Hub 5.10.661).

A copy from the sources page («تحميل» in the results menu) is resolved there the
way playback resolves it (Debrid, EasyNews, a Kodi add-on, a plain link), then
handed to the service, which downloads it in the background (two at a time,
resumed where it stopped on a local disk) to the downloads folder.

The Downloads page (?action=downloads) lists them with their progress, and a
press on one plays it (when it is finished) or offers pause, resume, retry,
cancel and delete.

Kodi add-on processes never write the list: they leave a command file in
downloads/cmd and the service applies it, so two writers never meet.
"""
import json
import os
import re
import threading
import time
import uuid

import xbmc
import xbmcgui
import xbmcvfs

ADDON_ID = 'plugin.video.dexhub'
KICK = 'dexhub.dl.kick'
SUMMARY = 'dexhub.dl.summary'
PAGE_ACTION = 'action=downloads'
MAX_PARALLEL = 2
CHUNK = 1024 * 512
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
_VIDEO_EXT = ('mkv', 'mp4', 'avi', 'm4v', 'mov', 'ts', 'm2ts', 'webm', 'wmv', 'iso', 'mpg', 'mpeg', 'flv')


def _t(ar, en):
    try:
        from .i18n import is_english
        return en if is_english() else ar
    except Exception:
        return ar


def _addon():
    import xbmcaddon
    return xbmcaddon.Addon(ADDON_ID)


def _data_dir():
    path = xbmcvfs.translatePath('special://profile/addon_data/%s/downloads/' % ADDON_ID)
    os.makedirs(os.path.join(path, 'cmd'), exist_ok=True)
    return path


def _list_path():
    return os.path.join(_data_dir(), 'downloads.json')


def load():
    try:
        with open(_list_path(), encoding='utf-8') as f:
            data = json.load(f)
        return [j for j in data if isinstance(j, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write(jobs):
    path = _list_path()
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(jobs, f, ensure_ascii=False)
    os.replace(tmp, path)


# ---------------------------------------------------------------- the folder
def _default_folder():
    for path in ('/storage/downloads', os.path.expanduser('~/Downloads')):
        if os.path.isdir(path) and os.access(path, os.W_OK):
            return os.path.join(path, 'Dex Hub') if path.endswith('Downloads') else path
    return xbmcvfs.translatePath('special://home/downloads')


def folder():
    path = (_addon().getSetting('download_path') or '').strip()
    return path or _default_folder()


def choose_folder():
    start = folder()
    picked = xbmcgui.Dialog().browse(3, _t('مجلد التحميلات', 'Downloads folder'), 'files', '', False, False,
                                     start if start.endswith(('/', '\\')) else start + '/')
    if picked and picked != start:
        _addon().setSetting('download_path', picked)
        return picked
    return ''


# ---------------------------------------------------------------- the library (v5.10.661)
# Each folder of the Downloads page (the downloads folder, a hard disk, any folder the viewer
# adds) is one of nas_sources' shares: its files are read, told apart by their names (S01E02,
# a year), matched on TMDB (with the IMDb id) and listed as Movies / Series / Recently added;
# a title's page then has the file among its sources.
def _shares():
    from . import nas_sources
    return nas_sources.shares()


def add_folder(path, name='', kind='folder'):
    """The folder joins the library (once); its files are read in the background. Its share id."""
    from . import nas_sources
    path = str(path or '').strip()
    if not path:
        return ''
    root = path if path.endswith(('/', '\\')) else path + '/'
    share_id = nas_sources._share_id(root)
    rows = nas_sources.shares()
    if not any(r.get('id') == share_id for r in rows):
        base = root.rstrip('/\\').replace('\\', '/').rsplit('/', 1)[-1] or root
        rows.append({'id': share_id, 'root': root, 'name': name or base, 'host': 'local' if _is_local(root) else
                     re.sub(r'^\w+://(?:[^@/]*@)?', '', root).split('/')[0], 'user': '', 'password': '',
                     'from': 'downloads', 'kind': kind})
        nas_sources._save_shares(rows)
    rescan()
    return share_id


def remove_folder(share_id):
    from . import nas_sources
    nas_sources._save_shares([r for r in nas_sources.shares() if r.get('id') != share_id])
    rescan()


def rescan():
    from . import nas_sources
    threading.Thread(target=nas_sources.scan, name='DexHub-downloads-scan', daemon=True).start()


def drives():
    """[(path, name)] of the disks plugged in now: USB and external hard disks, SD cards."""
    out = []
    candidates = []
    for base in ('/var/media', '/media', '/run/media', '/mnt', '/Volumes', '/storage'):
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for name in names:
            path = os.path.join(base, name)
            if base == '/storage' and not re.match(r'^[0-9A-F]{4}-[0-9A-F]{4}$', name, re.I):
                continue            # Android: an SD card or a USB disk is /storage/XXXX-XXXX
            if base in ('/media', '/run/media') and os.path.isdir(path) and not os.path.ismount(path):
                try:        # /media/<user>/<disk>
                    candidates += [(os.path.join(path, n), n) for n in sorted(os.listdir(path))]
                except OSError:
                    pass
                continue
            candidates.append((path, name))
    system = os.path.realpath('/')
    for path, name in candidates:
        if name.startswith('.') or not os.path.isdir(path):
            continue
        try:
            if os.path.realpath(path) == system:        # /Volumes/Macintosh HD
                continue
        except OSError:
            continue
        out.append((path, name))
    return out


def _is_local(path):
    return not re.match(r'^[a-z][a-z0-9+.-]*://', str(path or ''), re.I) or str(path).startswith('special://')


# ---------------------------------------------------------------- commands
def post(op, **data):
    data['op'] = op
    data['at'] = time.time()
    name = '%d-%s.json' % (int(time.time() * 1000), uuid.uuid4().hex[:6])
    path = os.path.join(_data_dir(), 'cmd', name)
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(path + '.tmp', path)
    xbmcgui.Window(10000).setProperty(KICK, str(time.time()))


def _take_commands():
    cmd_dir = os.path.join(_data_dir(), 'cmd')
    out = []
    for name in sorted(os.listdir(cmd_dir)):
        if not name.endswith('.json'):
            continue
        path = os.path.join(cmd_dir, name)
        try:
            with open(path, encoding='utf-8') as f:
                out.append(json.load(f))
        except (OSError, ValueError):
            pass
        try:
            os.remove(path)
        except OSError:
            pass
    return out


# ---------------------------------------------------------------- from the sources page
def _safe(text, limit=120):
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', ' ', str(text or '')).strip(' .')
    return re.sub(r'\s+', ' ', text)[:limit] or 'Dex Hub'


def _ext_of(url, name=''):
    for value in (name, str(url or '').split('|', 1)[0].split('?', 1)[0]):
        m = re.search(r'\.([A-Za-z0-9]{2,4})$', str(value or ''))
        if m and m.group(1).lower() in _VIDEO_EXT:
            return m.group(1).lower()
    return ''


def resolve_link(ctx):
    """(link, why) for a source row's context, resolved the way playback does it."""
    ctx = dict(ctx or {})
    try:
        from . import debrid_source
        if debrid_source.is_row(ctx):
            return debrid_source.resolve(ctx) or '', 'debrid'
    except Exception as exc:
        xbmc.log('[DexHub] download: Debrid: %s' % exc, xbmc.LOGWARNING)
    try:
        from . import usenet_source
        if usenet_source.is_row(ctx):
            # v5.10.661: read by the Usenet engine from the provider when the download starts
            return str(ctx.get('stream_url') or '').split('|', 1)[0], 'usenet'
    except Exception:
        pass
    try:
        from . import easynews_source
        if easynews_source.is_row(ctx):
            return easynews_source.resolve(ctx) or '', 'easynews'
    except Exception as exc:
        xbmc.log('[DexHub] download: EasyNews: %s' % exc, xbmc.LOGWARNING)
    try:
        from . import kodi_sources
        if kodi_sources.is_kodi_row(ctx):
            return kodi_sources.resolve(ctx) or '', 'kodi'
    except Exception as exc:
        xbmc.log('[DexHub] download: Kodi add-on: %s' % exc, xbmc.LOGWARNING)
    return str(ctx.get('stream_url') or ''), ''


def file_name(meta, ctx, url):
    """«Title (Year).mkv» or «Show S01E02.mkv»."""
    meta = meta or {}
    title = meta.get('show_title') or meta.get('tvshowtitle') or ctx.get('show_title') or \
        meta.get('title') or ctx.get('title') or 'Dex Hub'
    season, episode = ctx.get('season') or meta.get('season'), ctx.get('episode') or meta.get('episode')
    try:
        if season not in (None, '') and episode not in (None, ''):
            stem = '%s S%02dE%02d' % (title, int(season), int(episode))
        else:
            year = str(meta.get('year') or ctx.get('year') or '')[:4]
            stem = '%s (%s)' % (title, year) if year.isdigit() else title
    except (TypeError, ValueError):
        stem = title
    ext = _ext_of(url, ctx.get('filename') or ctx.get('name') or '') or 'mkv'
    return '%s.%s' % (_safe(stem), ext)


def start_from_row(stream_key, meta=None, label=''):
    """The sources page's «تحميل»: resolve, ask for the folder the first time, queue."""
    from . import cache_store
    ctx = cache_store.get('stream', stream_key) or {}
    if not ctx:
        xbmcgui.Dialog().notification('Dex Hub', _t('انتهت بيانات المصدر، افتح المصادر من جديد', 'The source expired, open the sources again'),
                                      xbmcgui.NOTIFICATION_WARNING, 3500)
        return False
    if not (_addon().getSetting('download_path') or '').strip():
        here = _default_folder()
        pick = xbmcgui.Dialog().yesnocustom(
            _t('مجلد التحميلات', 'Downloads folder'),
            _t('أحفظ التحميلات في:\n%s', 'Downloads go to:\n%s') % here,
            _t('مجلد ثاني', 'Another folder'), _t('إلغاء', 'Cancel'), _t('تمام', 'OK'))
        if pick in (0, -1):
            return False
        if pick == 2:
            if not choose_folder():
                return False
        else:
            _addon().setSetting('download_path', here)
    xbmc.executebuiltin('ActivateWindow(busydialognocancel)')
    try:
        link, why = resolve_link(ctx)
    finally:
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
    url = link.split('|', 1)[0]
    if why == 'usenet' and link:
        msg = ''
    elif not link:
        msg = _t('ما قدرت أجيب رابط هذي النسخة', 'Could not get a link for this copy')
    elif not re.match(r'^https?://', url, re.I):
        msg = _t('هذي النسخة ما تتحمل (رابطها مو ملف)', 'This copy cannot be downloaded (its link is not a file)')
    else:
        msg = ''
    if msg:
        xbmcgui.Dialog().notification('Dex Hub', msg, xbmcgui.NOTIFICATION_WARNING, 4000)
        return False
    meta = dict(meta or {})
    job = {
        'id': uuid.uuid4().hex[:10],
        'url': link,
        'name': file_name(meta, ctx, link),
        'label': str(label or ctx.get('name') or '')[:200],
        'title': meta.get('title') or ctx.get('title') or '',
        'poster': meta.get('poster') or ctx.get('poster') or '',
        'fanart': meta.get('fanart') or ctx.get('fanart') or '',
        'media_type': ctx.get('media_type') or meta.get('media_type') or '',
        'season': ctx.get('season') or '', 'episode': ctx.get('episode') or '',
        'size': int(ctx.get('size_bytes') or 0),
        'folder': folder(),
    }
    if why == 'usenet':
        # the NZB is kept, not an engine address: a pause or a restart opens a new session
        job['usenet'] = {'nzb': link, 'season': ctx.get('season') or '', 'episode': ctx.get('episode') or ''}
        job['url'] = ''
    post('add', job=job)
    try:
        add_folder(job['folder'], _t('التحميلات', 'Downloads'), 'downloads')
    except Exception as exc:
        xbmc.log('[DexHub] downloads library: %s' % exc, xbmc.LOGWARNING)
    xbmcgui.Dialog().notification('Dex Hub', _t('بدأ التحميل: %s', 'Downloading: %s') % job['name'],
                                  xbmcgui.NOTIFICATION_INFO, 3000)
    return True


# ---------------------------------------------------------------- the service
class _Worker(object):
    def __init__(self, monitor):
        self.monitor = monitor
        self.jobs = load()
        self.lock = threading.RLock()
        self.threads = {}
        self.stop_flags = {}
        self.dirty = False
        self.last_save = 0.0
        self.last_refresh = 0.0
        for job in self.jobs:
            if job.get('state') in ('running', 'queued'):
                job['state'] = 'queued'
            job.pop('speed', None)

    def find(self, jid):
        return next((j for j in self.jobs if j.get('id') == jid), None)

    # ------------------------------------------------ commands
    def apply(self, cmd):
        op = cmd.get('op')
        with self.lock:
            if op == 'add':
                job = dict(cmd.get('job') or {})
                if not job.get('url') and not job.get('usenet'):
                    return
                job.update({'state': 'queued', 'done': 0, 'added': int(time.time()), 'error': ''})
                job['path'] = self._unique(os.path.join(job.pop('folder', '') or folder(), job['name']))
                self.jobs.insert(0, job)
            else:
                job = self.find(cmd.get('id'))
                if not job:
                    return
                if op == 'pause' and job.get('state') in ('queued', 'running'):
                    self.stop_flags[job['id']] = 'paused'
                    job['state'] = 'paused'
                elif op in ('resume', 'retry') and job.get('state') in ('paused', 'failed', 'cancelled'):
                    job['state'] = 'queued'
                    job['error'] = ''
                elif op == 'cancel':
                    self.stop_flags[job['id']] = 'cancelled'
                    job['state'] = 'cancelled'
                    self._remove_file(job, partial_only=True)
                elif op == 'delete':
                    self.stop_flags[job['id']] = 'deleted'
                    self._remove_file(job, partial_only=not cmd.get('file'))
                    self.jobs = [j for j in self.jobs if j is not job]
                elif op == 'clear_done':
                    pass
            if op == 'clear_done':
                self.jobs = [j for j in self.jobs if j.get('state') != 'done']
            self.dirty = True

    def _unique(self, path):
        taken = set(j.get('path') for j in self.jobs)
        stem, ext = os.path.splitext(path)
        n = 1
        while path in taken or xbmcvfs.exists(path):
            n += 1
            path = '%s (%d)%s' % (stem, n, ext)
        return path

    def _remove_file(self, job, partial_only=False):
        path = job.get('path') or ''
        for target in ([path + '.part'] if partial_only else [path + '.part', path]):
            try:
                if xbmcvfs.exists(target):
                    xbmcvfs.delete(target)
            except Exception:
                pass

    # ------------------------------------------------ downloading
    def _run(self, job):
        jid = job['id']
        usenet = bool(job.get('usenet'))
        url, _sep, head = str(job.get('url') or '').partition('|')
        if usenet:
            try:
                from . import usenet_source
                url, _real_name = usenet_source.open_for_download(job['usenet'])
                head = ''
                xbmc.log('[DexHub] download: Usenet session open for %s' % job.get('name'), xbmc.LOGINFO)
            except Exception as exc:
                with self.lock:
                    if job.get('state') == 'running':
                        job['state'] = 'failed'
                        job['error'] = 'Usenet: %s' % str(exc)[:150]
                    self.threads.pop(jid, None)
                    self.stop_flags.pop(jid, None)
                    self.dirty = True
                return
        headers = {'User-Agent': UA}
        if head:
            from urllib.parse import parse_qsl
            headers.update(dict(parse_qsl(head)))
        final = job['path']
        part = final + '.part'
        local = _is_local(final)
        try:
            if local:
                real = xbmcvfs.translatePath(part)
                os.makedirs(os.path.dirname(real), exist_ok=True)
                have = os.path.getsize(real) if os.path.exists(real) else 0
            else:
                xbmcvfs.mkdirs(os.path.dirname(final.rstrip('/')) + '/')
                have = 0
            from urllib.request import Request, urlopen
            if have:
                headers['Range'] = 'bytes=%d-' % have
            response = urlopen(Request(url, headers=headers), timeout=30)
            code = getattr(response, 'status', 200)
            if have and code != 206:
                have = 0              # the server starts over
            length = int(response.headers.get('Content-Length') or 0)
            with self.lock:
                if length:
                    job['size'] = have + length
                job['done'] = have
            if local:
                out = open(real, 'ab' if have else 'wb')
            else:
                out = xbmcvfs.File(part, 'w')
            began, began_bytes = time.time(), have
            try:
                while True:
                    flag = self.stop_flags.get(jid)
                    if flag or self.monitor.abortRequested():
                        return
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk if local else bytearray(chunk))
                    have += len(chunk)
                    now = time.time()
                    with self.lock:
                        job['done'] = have
                        if now - began >= 1.0:
                            job['speed'] = int((have - began_bytes) / (now - began))
                            began, began_bytes = now, have
                        self.dirty = True
            finally:
                out.close()
                response.close()
            if job.get('size') and have < job['size']:
                raise IOError('the link closed at %d of %d bytes' % (have, job['size']))
            if xbmcvfs.exists(final):
                xbmcvfs.delete(final)
            if local:
                os.replace(real, xbmcvfs.translatePath(final))
            elif not xbmcvfs.rename(part, final):
                raise IOError('could not rename %s' % part)
            with self.lock:
                job.update({'state': 'done', 'done': have, 'size': have, 'finished': int(time.time())})
                job.pop('speed', None)
                self.dirty = True
            xbmc.log('[DexHub] download done: %s (%d MB)' % (job['name'], have // 1048576), xbmc.LOGINFO)
            try:
                rescan()            # the film joins the library with its poster and IMDb id
            except Exception:
                pass
            xbmcgui.Dialog().notification('Dex Hub', _t('اكتمل التحميل: %s', 'Downloaded: %s') % job['name'],
                                          xbmcgui.NOTIFICATION_INFO, 4000)
        except Exception as exc:
            xbmc.log('[DexHub] download failed: %s: %s' % (job.get('name'), exc), xbmc.LOGWARNING)
            with self.lock:
                if job.get('state') == 'running':
                    job['state'] = 'failed'
                    job['error'] = str(exc)[:160]
                job.pop('speed', None)
                self.dirty = True
        finally:
            if usenet:
                try:
                    from . import usenet_engine
                    usenet_engine.close_download()
                except Exception:
                    pass
            with self.lock:
                self.threads.pop(jid, None)
                self.stop_flags.pop(jid, None)

    def schedule(self):
        with self.lock:
            running = [j for j in self.jobs if j.get('state') == 'running']
            for job in reversed(self.jobs):
                if len(running) >= MAX_PARALLEL:
                    break
                if job.get('state') == 'queued' and job['id'] not in self.threads:
                    # the Usenet engine holds two sessions: one download and the film playing
                    if job.get('usenet') and any(j.get('usenet') for j in running):
                        continue
                    job['state'] = 'running'
                    self.stop_flags.pop(job['id'], None)
                    th = threading.Thread(target=self._run, args=(job,), name='DexHub-download', daemon=True)
                    self.threads[job['id']] = th
                    running.append(job)
                    th.start()
                    self.dirty = True

    def publish(self):
        now = time.time()
        with self.lock:
            active = [j for j in self.jobs if j.get('state') in ('running', 'queued')]
            if self.dirty and (now - self.last_save >= 2.0 or not active):
                try:
                    _write(self.jobs)
                except Exception as exc:
                    xbmc.log('[DexHub] downloads list: %s' % exc, xbmc.LOGWARNING)
                self.dirty = False
                self.last_save = now
            done = sum(j.get('done') or 0 for j in active)
            size = sum(j.get('size') or 0 for j in active)
        home = xbmcgui.Window(10000)
        text = ''
        if active:
            text = '%d  ·  %s' % (len(active), ('%d%%' % (done * 100 // size)) if size else _human(done))
        if home.getProperty(SUMMARY) != text:
            home.setProperty(SUMMARY, text)
        # the open Downloads page follows the numbers
        if active and now - self.last_refresh >= 3.0 and PAGE_ACTION in xbmc.getInfoLabel('Container.FolderPath') \
                and not xbmc.getCondVisibility('System.HasActiveModalDialog | Window.IsActive(contextmenu)'):       # v5.10.671
            self.last_refresh = now
            xbmc.executebuiltin('Container.Refresh')

    def loop(self):
        home = xbmcgui.Window(10000)
        seen = None
        while not self.monitor.abortRequested():
            kick = home.getProperty(KICK)
            if kick != seen:
                seen = kick
                for cmd in _take_commands():
                    self.apply(cmd)
            self.schedule()
            self.publish()
            busy = bool(self.threads)
            if self.monitor.waitForAbort(1.0 if busy else 2.0):
                break
        for jid in list(self.threads):
            self.stop_flags[jid] = 'paused'
        with self.lock:
            for job in self.jobs:
                if job.get('state') == 'running':
                    job['state'] = 'queued'
            try:
                _write(self.jobs)
            except Exception:
                pass


def run(monitor):
    """The service's downloads thread."""
    try:
        _Worker(monitor).loop()
    except Exception as exc:
        xbmc.log('[DexHub] downloads worker stopped: %s' % exc, xbmc.LOGWARNING)


# ---------------------------------------------------------------- the page
def _human(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return ('%.0f %s' if unit in ('B', 'KB') else '%.1f %s') % (n, unit)
        n /= 1024.0


def _state_text(job):
    state = job.get('state')
    done, size = job.get('done') or 0, job.get('size') or 0
    pct = ('%d%%' % (done * 100 // size)) if size else ''
    amount = '%s / %s' % (_human(done), _human(size)) if size else _human(done)
    if state == 'running':
        speed = job.get('speed')
        return '  ·  '.join(x for x in (pct, amount, ('%s/s' % _human(speed)) if speed else '') if x)
    if state == 'queued':
        return _t('بالانتظار', 'Waiting') + ('  ·  ' + pct if pct else '')
    if state == 'paused':
        return _t('موقوف مؤقتاً', 'Paused') + ('  ·  ' + pct if pct else '')
    if state == 'failed':
        return _t('ما اكتمل', 'Failed') + ('  ·  ' + pct if pct else '')
    if state == 'cancelled':
        return _t('ملغي', 'Cancelled')
    return _t('مكتمل', 'Done') + '  ·  ' + _human(size or done)


def _url(**params):
    from urllib.parse import urlencode
    return 'plugin://%s/?%s' % (ADDON_ID, urlencode(params))


def _folder_item(label, line, icon='DefaultFolder.png', plot=''):
    li = xbmcgui.ListItem(label, line, offscreen=True)
    li.setArt({'icon': icon, 'thumb': icon})
    li.setInfo('video', {'title': label, 'plot': plot or line})
    return li


def _library_entries():
    """The page's folders: each with its films and series, the disks plugged in, Add a folder."""
    from . import nas_sources
    out = []
    mine = [r for r in _shares() if r.get('from') == 'downloads']
    known = set(os.path.normcase(str(r.get('root') or '').rstrip('/\\')) for r in _shares())
    for share in mine:
        root = str(share.get('root') or '')
        films, series = nas_sources.counts(share['id'])
        here = not _is_local(root) or os.path.isdir(xbmcvfs.translatePath(root))
        if here:
            line = _t('%d فيلم  ·  %d مسلسل', '%d films  ·  %d series') % (films, series)
        else:
            line = _t('مو متصل الحين', 'Not connected now')
        icon = 'DefaultHardDisk.png' if share.get('kind') == 'drive' else 'DefaultFolder.png'
        li = _folder_item(share.get('name') or root, line, icon, '%s\n%s' % (line, root))
        li.addContextMenuItems([
            (_t('قراءة الملفات الآن', 'Read the files now'), 'RunPlugin(%s)' % _url(action='download_op', op='rescan')),
            (_t('إزالة من القسم (الملفات تبقى)', 'Remove from the section (files stay)'),
             'RunPlugin(%s)' % _url(action='download_op', op='remove_folder', share=share['id']))])
        out.append((_url(action='downloads', share=share['id']), li, True))
    for path, name in drives():
        if os.path.normcase(path.rstrip('/\\')) in known:
            continue
        li = _folder_item(_t('هاردسك متصل: %s', 'Disk plugged in: %s') % name,
                          _t('اضغط وتطلع أفلامه ومسلسلاته هنا', 'Press to list its films and series here'),
                          'DefaultHardDisk.png', path)
        out.append((_url(action='download_op', op='add_folder', path=path, name=name, kind='drive'), li, False))
    out.append((_url(action='download_op', op='add_folder'),
                _folder_item(_t('إضافة مجلد أو هاردسك', 'Add a folder or a disk'),
                             _t('من الجهاز أو USB أو الشبكة', 'This device, USB or the network'), 'DefaultAddSource.png'),
                False))
    return out


def folder_page(handle, share_id):
    """One folder of the page: its Movies, Series and Recently added (TMDB-matched, as the NAS rows)."""
    import xbmcplugin
    from urllib.parse import urlencode
    from . import nas_sources
    share = next((r for r in _shares() if r.get('id') == share_id), {})
    films, series = nas_sources.counts(share_id)
    entries = []
    for kind, count in (('recent', films + series), ('movie', films), ('series', series)):
        if not count:
            continue
        params = nas_sources.list_params(share_id, kind)
        li = _folder_item(params['title'], str(count), 'DefaultVideo.png')
        entries.append(('plugin://%s/?%s' % (ADDON_ID, urlencode(params)), li, True))
    if not entries:
        entries.append((_url(action='download_op', op='none'),
                        _folder_item(_t('ما لقيت أفلام أو مسلسلات هنا (بعد)', 'No films or series here (yet)'),
                                     _t('القراءة تاخذ دقيقة أول مرة', 'The first read takes a minute')), False))
    entries.append((_url(action='download_op', op='rescan'),
                    _folder_item(_t('قراءة الملفات الآن', 'Read the files now'), share.get('root') or '',
                                 'DefaultAddonsUpdates.png'), False))
    entries.append((_url(action='download_op', op='remove_folder', share=share_id),
                    _folder_item(_t('إزالة من القسم', 'Remove from the section'),
                                 _t('الملفات تبقى مكانها', 'The files stay where they are'), 'DefaultIconError.png'), False))
    xbmcplugin.setPluginCategory(handle, share.get('name') or _t('التحميلات', 'Downloads'))
    xbmcplugin.addDirectoryItems(handle, entries, len(entries))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)


def page(handle, params=None):
    import xbmcplugin
    if (params or {}).get('share'):
        return folder_page(handle, params['share'])
    jobs = load()
    entries = []
    head = xbmcgui.ListItem(_t('مجلد التحميلات', 'Downloads folder'), folder(), offscreen=True)
    head.setArt({'icon': 'DefaultFolder.png', 'thumb': 'DefaultFolder.png'})
    head.setInfo('video', {'title': _t('مجلد التحميلات', 'Downloads folder'), 'plot': folder()})
    entries.append((_url(action='download_op', op='folder'), head, False))
    if not jobs:
        empty = xbmcgui.ListItem(_t('ما فيه تحميلات', 'No downloads yet'),
                                 _t('من صفحة المصادر: زر القائمة ← تحميل', 'From the sources page: Menu → Download'),
                                 offscreen=True)
        empty.setInfo('video', {'title': empty.getLabel(), 'plot': empty.getLabel2()})
        entries.append((_url(action='download_op', op='none'), empty, False))
    for job in jobs:
        state = job.get('state')
        title = job.get('name') or job.get('title') or 'Dex Hub'
        line = _state_text(job)
        li = xbmcgui.ListItem(title, line, offscreen=True)
        art = {'poster': job.get('poster') or 'DefaultVideo.png', 'thumb': job.get('poster') or 'DefaultVideo.png',
               'fanart': job.get('fanart') or '', 'icon': job.get('poster') or 'DefaultVideo.png'}
        li.setArt(art)
        plot = '\n'.join(x for x in (line, job.get('label') or '', job.get('path') or '',
                                     (_t('السبب: %s', 'Why: %s') % job['error']) if job.get('error') else '') if x)
        li.setInfo('video', {'title': title, 'plot': plot, 'mediatype': 'video'})
        size, done = job.get('size') or 0, job.get('done') or 0
        li.setProperty('dh_progress', str(done * 100 // size) if size else '0')
        li.setProperty('dh_state', state or '')
        menu = []
        if state in ('running', 'queued'):
            menu.append((_t('إيقاف مؤقت', 'Pause'), 'RunPlugin(%s)' % _url(action='download_op', op='pause', id=job['id'])))
        if state in ('paused', 'failed', 'cancelled'):
            menu.append((_t('استئناف', 'Resume'), 'RunPlugin(%s)' % _url(action='download_op', op='resume', id=job['id'])))
        if state != 'done':
            menu.append((_t('إلغاء التحميل', 'Cancel'), 'RunPlugin(%s)' % _url(action='download_op', op='cancel', id=job['id'])))
        menu.append((_t('حذف', 'Delete'), 'RunPlugin(%s)' % _url(action='download_op', op='delete', id=job['id'])))
        li.addContextMenuItems(menu)
        entries.append((_url(action='download_op', op='menu', id=job['id']), li, False))
    if any(j.get('state') == 'done' for j in jobs):
        clear = xbmcgui.ListItem(_t('مسح المكتملة من القائمة', 'Clear finished from the list'),
                                 _t('الملفات تبقى في المجلد', 'The files stay in the folder'), offscreen=True)
        clear.setInfo('video', {'title': clear.getLabel(), 'plot': clear.getLabel2()})
        entries.append((_url(action='download_op', op='clear_done'), clear, False))
    try:
        entries.extend(_library_entries())
    except Exception as exc:
        xbmc.log('[DexHub] downloads page folders: %s' % exc, xbmc.LOGWARNING)
    xbmcplugin.setContent(handle, 'videos')
    xbmcplugin.setPluginCategory(handle, _t('التحميلات', 'Downloads'))
    xbmcplugin.addDirectoryItems(handle, entries, len(entries))
    xbmcplugin.endOfDirectory(handle, succeeded=True, updateListing=False, cacheToDisc=False)


def _play(job):
    path = job.get('path') or ''
    if not xbmcvfs.exists(path):
        xbmcgui.Dialog().notification('Dex Hub', _t('الملف مو موجود في المجلد', 'The file is not in the folder'),
                                      xbmcgui.NOTIFICATION_WARNING, 3500)
        return
    li = xbmcgui.ListItem(job.get('title') or job.get('name') or '', path=path, offscreen=True)
    li.setArt({'poster': job.get('poster') or '', 'fanart': job.get('fanart') or '', 'thumb': job.get('poster') or ''})
    info = {'title': job.get('title') or job.get('name') or ''}
    try:
        if job.get('season') not in (None, '') and job.get('episode') not in (None, ''):
            info.update({'season': int(job['season']), 'episode': int(job['episode']), 'mediatype': 'episode'})
        elif job.get('media_type') == 'movie':
            info['mediatype'] = 'movie'
    except (TypeError, ValueError):
        pass
    li.setInfo('video', info)
    xbmc.Player().play(path, li)


def op(params):
    action = params.get('op') or ''
    if action == 'none':
        return
    if action == 'folder':
        if choose_folder():
            xbmc.executebuiltin('Container.Refresh')
        return
    if action == 'add_folder':
        path = params.get('path') or ''
        kind = params.get('kind') or 'folder'
        if not path:
            path = xbmcgui.Dialog().browse(0, _t('اختر المجلد أو الهاردسك', 'Choose the folder or disk'), 'files')
            if not path:
                return
        add_folder(path, params.get('name') or '', kind)
        xbmcgui.Dialog().notification('Dex Hub', _t('أقرأ الملفات وأطابقها…', 'Reading and matching the files…'),
                                      xbmcgui.NOTIFICATION_INFO, 3000)
        xbmc.sleep(1500)
        xbmc.executebuiltin('Container.Refresh')
        return
    if action == 'remove_folder':
        if xbmcgui.Dialog().yesno(_t('إزالة من القسم', 'Remove from the section'),
                                  _t('أشيله من قسم التحميلات؟ الملفات تبقى مكانها.',
                                     'Remove it from Downloads? The files stay where they are.')):
            remove_folder(params.get('share') or '')
            xbmc.executebuiltin('Container.Refresh')
        return
    if action == 'rescan':
        from . import nas_sources
        nas_sources._scan_now()
        xbmc.executebuiltin('Container.Refresh')
        return
    if action == 'clear_done':
        post('clear_done')
        xbmc.sleep(1200)
        xbmc.executebuiltin('Container.Refresh')
        return
    jid = params.get('id') or ''
    job = next((j for j in load() if j.get('id') == jid), None)
    if not job:
        return
    if action == 'menu':
        state = job.get('state')
        if state == 'done':
            choices = [('play', _t('تشغيل', 'Play')), ('delete', _t('حذف الملف', 'Delete the file')),
                       ('forget', _t('شيله من القائمة وخلي الملف', 'Remove from the list, keep the file'))]
        else:
            choices = []
            if state in ('running', 'queued'):
                choices.append(('pause', _t('إيقاف مؤقت', 'Pause')))
            if state in ('paused', 'failed', 'cancelled'):
                choices.append(('resume', _t('استئناف', 'Resume') if state == 'paused' else _t('إعادة المحاولة', 'Retry')))
            if state != 'cancelled':
                choices.append(('cancel', _t('إلغاء التحميل', 'Cancel the download')))
            choices.append(('delete', _t('حذف', 'Delete')))
        pick = xbmcgui.Dialog().select(job.get('name') or '', [c[1] for c in choices])
        if pick < 0:
            return
        action = choices[pick][0]
    if action == 'play':
        return _play(job)
    if action == 'delete':
        if job.get('state') == 'done' and not xbmcgui.Dialog().yesno(
                _t('حذف الملف', 'Delete the file'),
                _t('أحذف الملف من المجلد؟ ما ينرجع.\n%s', 'Delete the file from the folder? It cannot be undone.\n%s') % job.get('path')):
            return
        post('delete', id=jid, file=True)
    elif action == 'forget':
        post('delete', id=jid, file=False)
    elif action in ('pause', 'resume', 'retry', 'cancel'):
        post(action, id=jid)
    else:
        return
    xbmc.sleep(1200)
    xbmc.executebuiltin('Container.Refresh')
