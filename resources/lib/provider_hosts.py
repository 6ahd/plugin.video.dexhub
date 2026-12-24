# -*- coding: utf-8 -*-
"""v5.10.675: the device's own addresses for add-ons on the home network.

An add-on installed by address on the home network (AIOMetadata at http://192.168.68.55:3232) stops
answering when the machine it ran on moves (it moved to the mini PC, .64; box 64, 23 Dec 2026), and
every catalog and picture from it went with it. The account keeps the address it was given; each
device finds where that same add-on answers now and keeps it in its own file:
  - an add-on whose address is on the home network and does not answer is looked for on this device
    (127.0.0.1) and then on the home network at the same port;
  - an address counts only when it serves the same add-on (its manifest's id) at the same path;
  - the map is applied when the providers are read (dexhub.store.list_providers) and taken off
    again when they are written, so providers.json and the account keep their own addresses.
"""
import ipaddress
import json
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

FILE_NAME = 'provider_hosts.json'
CHECK_EVERY = 1800              # s between checks while Kodi runs
_LOCK = threading.Lock()
_MAP = {'at': None, 'map': {}}


def _log(msg):
    try:
        import xbmc
        xbmc.log('[DexHub] provider hosts: %s' % msg, xbmc.LOGINFO)
    except Exception:
        pass


def _path():
    import xbmcvfs
    return os.path.join(xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/'), FILE_NAME)


def _origin(url):
    parts = urlsplit(str(url or ''))
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        return ''
    return '%s://%s' % (parts.scheme, parts.netloc)


def _home_host(host):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private and not ip.is_loopback


def load():
    """{old origin: new origin} of this device."""
    with _LOCK:
        try:
            stamp = os.path.getmtime(_path())
        except OSError:
            stamp = None
        if stamp is None:
            _MAP['map'], _MAP['at'] = {}, None
        elif stamp != _MAP['at']:
            try:
                with open(_path(), encoding='utf-8') as handle:
                    data = json.load(handle)
                _MAP['map'] = dict((k, v) for k, v in (data.get('map') or {}).items() if k and v)
            except (OSError, ValueError, AttributeError):
                _MAP['map'] = {}
            _MAP['at'] = stamp
        return dict(_MAP['map'])


def _save(mapping):
    path = _path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w', encoding='utf-8') as handle:
            json.dump({'map': mapping, 'checked': int(time.time())}, handle, indent=1)
        os.replace(path + '.tmp', path)
    except OSError as exc:
        _log('not saved: %s' % exc)


def _swap(value, pairs):
    if isinstance(value, str):
        for old, new in pairs:
            if value.startswith(old + '/') or value == old:
                return new + value[len(old):]
        return value
    if isinstance(value, dict):
        return dict((k, _swap(v, pairs)) for k, v in value.items())
    if isinstance(value, list):
        return [_swap(v, pairs) for v in value]
    return value


def apply(rows):
    """The providers with this device's addresses (a copy; the rows given are left as they are)."""
    mapping = load()
    if not mapping or not isinstance(rows, list):
        return rows
    return _swap(rows, list(mapping.items()))


def unapply(rows):
    """The providers with their own addresses again, before they are written."""
    mapping = load()
    if not mapping or not isinstance(rows, list):
        return rows
    return _swap(rows, [(new, old) for old, new in mapping.items()])


def _forms(origin):
    """An origin as it appears in a picture's address: plain, and quoted once and twice (Kodi's
    image:// wraps the address quoted, and Dex Hub's own links quote that again)."""
    from urllib.parse import quote
    once = quote(origin, safe='')
    return [origin, once, quote(once, safe='')]


def art(value):
    """A picture's address (or a dict of them) with this device's address for a home add-on, in any of
    its forms: the Continue Watching keeps the pictures it was given in playback.db."""
    mapping = load()
    if not mapping or not value:
        return value
    if isinstance(value, dict):
        return dict((k, art(v)) for k, v in value.items())
    if not isinstance(value, str):
        return value
    for old, new in mapping.items():
        for before, after in zip(_forms(old), _forms(new)):
            if before in value:
                value = value.replace(before, after)
    return value


# ------------------------------------------------------------ finding them
def _answers(host, port, timeout=1.5):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _manifest_id(url, timeout=6):
    try:
        with urlopen(Request(url, headers={'User-Agent': 'DexHub'}), timeout=timeout) as answer:
            return (json.loads(answer.read(2 * 1024 * 1024).decode('utf-8', 'replace')) or {}).get('id') or ''
    except Exception:
        return ''


def _own_addresses():
    found = set()
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(('10.255.255.255', 1))
        found.add(probe.getsockname()[0])
        probe.close()
    except OSError:
        pass
    return found


def _candidates(old_host, port):
    """This device first, then the rest of the old address's home network (its /24)."""
    yield '127.0.0.1'
    own = _own_addresses()
    for address in sorted(own):
        yield address
    try:
        net = ipaddress.ip_network('%s/24' % old_host, strict=False)
    except ValueError:
        return
    hosts = [str(h) for h in net.hosts() if str(h) != old_host and str(h) not in own]
    with ThreadPoolExecutor(max_workers=48) as pool:
        open_ = list(pool.map(lambda h: h if _answers(h, port, 0.4) else '', hosts))
    for host in open_:
        if host:
            yield host


def _find(manifest_url, want_id):
    parts = urlsplit(manifest_url)
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    for host in _candidates(parts.hostname, port):
        if host != '127.0.0.1' and not _answers(host, port, 0.8):
            continue
        origin = '%s://%s:%d' % (parts.scheme, host, port)
        got = _manifest_id(origin + parts.path)
        if got and (not want_id or got == want_id):
            return origin
    return ''


def check(rows):
    """Looks the home-network add-ons up and keeps where each answers; True when the map changed."""
    mapping = load()
    changed = False
    seen = set()
    for row in rows or []:
        manifest_url = (row or {}).get('manifest_url') or ''
        old = _origin(manifest_url)
        host = urlsplit(manifest_url).hostname or ''
        if not old or old in seen or not _home_host(host):
            continue
        seen.add(old)
        parts = urlsplit(manifest_url)
        port = parts.port or (443 if parts.scheme == 'https' else 80)
        current = mapping.get(old)
        if current and _manifest_id(current + parts.path, 4):
            continue                                   # its new address still answers
        if _answers(host, port):
            if current:
                mapping.pop(old, None)                 # back at its own address
                changed = True
            continue
        want = ((row.get('manifest') or {}).get('id')) or ''
        found = _find(manifest_url, want)
        if found and found != old:
            mapping[old] = found
            changed = True
            _log('%s answers at %s on this device' % (old, found))
        elif current:
            mapping.pop(old, None)
            changed = True
    if changed:
        _save(mapping)
        _refresh_kept(mapping)
    return changed


def _refresh_kept(mapping):
    """Rows and title pages kept from before carry the old address in their pictures: changed in
    place, so the Home shows them without waiting for the next refresh."""
    import xbmcvfs
    root = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/')
    pairs = list(mapping.items())
    for folder, _dirs, files in os.walk(root):
        at_root = os.path.normpath(folder) == os.path.normpath(root)
        if not at_root and not any(os.sep + part + os.sep in folder + os.sep for part in ('skin', 'homeui')):
            continue
        for name in files:
            if not name.endswith('.json') or (at_root and name != 'art_colours.json'):
                continue
            path = os.path.join(folder, name)
            try:
                with open(path, encoding='utf-8') as handle:
                    text = handle.read()
            except (OSError, UnicodeDecodeError):
                continue
            new_text = text
            for old, new in pairs:
                new_text = new_text.replace(old + '/', new + '/')
                for before, after in list(zip(_forms(old), _forms(new)))[1:]:
                    new_text = new_text.replace(before, after)
            if new_text != text:
                try:
                    with open(path + '.tmp', 'w', encoding='utf-8') as handle:
                        handle.write(new_text)
                    os.replace(path + '.tmp', path)
                except OSError:
                    pass


def all_rows():
    """Every profile's providers as written (their own addresses)."""
    import glob
    import xbmcvfs
    root = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.dexhub/')
    rows = []
    for path in [os.path.join(root, 'providers.json')] + glob.glob(os.path.join(root, 'profiles', '*', 'providers.json')):
        try:
            with open(path, encoding='utf-8') as handle:
                found = json.load(handle)
            if isinstance(found, list):
                rows.extend(r for r in found if isinstance(r, dict))
        except (OSError, ValueError):
            pass
    return rows


def check_async(rows_of=None):
    """Started by the service: a check now and every half hour."""
    rows_of = rows_of or all_rows

    def run():
        import xbmc
        monitor = xbmc.Monitor()
        if monitor.waitForAbort(20):               # after Kodi's start has settled
            return
        while not monitor.abortRequested():
            try:
                check(rows_of())
            except Exception as exc:
                _log('check failed: %s' % exc.__class__.__name__)
            if monitor.waitForAbort(CHECK_EVERY):
                break
    thread = threading.Thread(target=run, name='DexHubProviderHosts', daemon=True)
    thread.start()
    return thread
