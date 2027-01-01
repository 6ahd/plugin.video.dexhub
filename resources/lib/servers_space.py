# -*- coding: utf-8 -*-
"""Silo and Floppy between the devices of an account (DexCloud, docs/SYNC-API.md, space "servers").

Floppy  its address and the token the user typed. A device with none takes them.
Silo    only which server and which profile. Never a session: each device signs
        in for itself, and a device already in lets it in (silo_join.py).

The rest of the accounts travel in the setup (cloud_sync.py); this space is
also Dex Hub TV's, so both kinds of device share these two. Moves only while
the devices sync and "accounts" is chosen, on the account page and on this TV.

servers_space.json keeps the revisions, hashes of what was synced, and the Silo
servers this device could join. No token is written there.
"""
import hashlib
import json
import os
import threading
import time

import xbmc

SPACE = 'servers'
FLOPPY = 'service.dexhub.floppy'
_LOCK = threading.Lock()


def _t(ar, en):
    from .hub_client import _t as say
    return say(ar, en)


def _log(text):
    xbmc.log('[DexHub] servers: %s' % text, xbmc.LOGINFO)


def _path():
    from . import profile_scope
    return profile_scope.path('servers_space.json')


def load():
    try:
        with open(_path(), encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save(state):
    path = _path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(state, fh, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, path)
    except Exception as exc:
        xbmc.log('[DexHub] servers state not kept: %s' % exc, xbmc.LOGWARNING)


def short(address):
    """An address in a key: a hash, for keys are not encrypted on the hub."""
    return hashlib.sha256(str(address or '').strip().rstrip('/').lower().encode('utf-8')).hexdigest()[:16]


def digest(value):
    from .cloud_sync import digest as of
    return of(value)


def roles():
    """(sends, takes) for this device; (False, False) when accounts do not sync here."""
    from . import cloud_profile, cloud_take, hub_client
    if not hub_client.linked() or cloud_take.paused() or 'accounts' in cloud_take.off():
        return False, False
    chosen = cloud_profile.devsync()
    if not chosen.get('on') or 'accounts' not in (chosen.get('parts') or []):
        return False, False
    if (chosen.get('mode') or 'latest') != 'source':
        return True, True
    source = chosen.get('source') or ''
    mine = source == (hub_client.state().get('device_id') or '')
    return bool(source) and mine, bool(source) and not mine


# ------------------------------------------------------------------ Floppy
def _floppy():
    """Its add-on, None when it is not there or off."""
    from . import floppy_progress
    return floppy_progress._service()


def floppy_here():
    """('floppy:<h>', {url, token}) of this device, ('', {}) when not set up."""
    from . import floppy_progress
    floppy_progress._CREDS['t'] = 0.0
    url, token = floppy_progress.credentials()
    return ('floppy:' + short(url), {'url': url, 'token': token}) if url and token else ('', {})


def _set_floppy(url, token):
    addon = _floppy()
    if addon is None:
        return False
    addon.setSetting('server', url)
    addon.setSetting('token', token)
    from . import floppy_progress
    floppy_progress._CREDS['t'] = 0.0
    return True


# ------------------------------------------------------------------ Silo
def silo_id(auth, state):
    """The server's own id, asked once an address."""
    from .providers import silo_provider
    kept = state.setdefault('sid', {})
    at = short(auth.get('url'))
    if not kept.get(at):
        try:
            value = silo_provider._api('system/identity', auth=auth, profile=False, retry=False)
            kept[at] = str(value.get('server_id') or '')
        except Exception:
            return ''
    return kept[at]


def silo_accounts():
    """[(slot, auth)] of the Silo profiles this device is signed in to."""
    from . import account_slots
    from .providers import silo_provider
    out = []
    for slot in [''] + account_slots.ids('silo'):
        with account_slots.use('silo', slot):
            if silo_provider.is_signed_in():
                out.append((slot, dict(silo_provider.account() or {})))
    return out


def silo_here(state, signed=None):
    """{key: value} of this device's Silo profiles (``signed``: filled with when each signed in)."""
    out = {}
    for _slot, auth in silo_accounts():
        url = str(auth.get('url') or '').rstrip('/')
        key = 'silo:%s:%s' % (silo_id(auth, state) or short(url), auth.get('profile_id'))
        if signed is not None:
            signed[key] = int(auth.get('signed_in_at') or 0)
        out[key] = {'name': str(auth.get('server_name') or 'Silo'), 'urls': [url],
                    'profile': str(auth.get('profile_name') or ''), 'profile_id': str(auth.get('profile_id') or '')}
    return out


def offers():
    """[(key, value)] of the Silo profiles of the user's other devices that are not on this one."""
    state = load()
    here = silo_here(state)
    save_sid(state)
    mine = set((short(url), v['profile_id']) for v in here.values() for url in v['urls'])
    return [(k, v) for k, v in sorted((state.get('silo') or {}).items()) if k not in here and (v.get('urls') or [])
            and not any((short(url), str(v.get('profile_id') or '')) in mine for url in v['urls'])]     # the same one under another key


def save_sid(state):
    now = load()
    if state.get('sid') != now.get('sid'):
        now['sid'] = state.get('sid') or {}
        save(now)


# ------------------------------------------------------------------ the round
def _read(state):
    """The items changed since the last round; the kept revisions are dropped when the hub says so."""
    from . import hub_client
    found, since, epoch = {}, int(state.get('next') or 0), state.get('epoch') or ''
    for _page in range(50):
        answer = hub_client.request('GET', '/api/device/sync/%s?since=%d&epoch=%s&limit=500' % (SPACE, since, epoch), timeout=20)
        if answer.get('reset'):
            for row in (state.get('items') or {}).values():
                row['rev'] = 0
            state['silo'], found = {}, {}
        for item in answer.get('items') or []:
            # Dex Hub TV before 1.2.45 wrote an address where the server's id belongs: not a key of ours
            if str(item.get('k') or '').startswith(('silo:', 'floppy:')) and '://' not in item['k']:
                found[item['k']] = item
        epoch, since = answer.get('epoch') or '', int(answer.get('next') or 0)
        if not answer.get('more'):
            break
    state['epoch'], state['next'] = epoch, since
    return found


def _take_floppy(state, found):
    """Floppy's items from the other devices. True when it was filled in or removed here."""
    items, changed = state['items'], False
    here, mine = floppy_here()
    rows = [(k, r) for k, r in found.items() if k.startswith('floppy:')]
    # removals first (a move to another Floppy is a removal and a new item), then the newest
    for key, item in sorted(rows, key=lambda r: (not r[1].get('del'), -(r[1].get('at') or 0))):
        value = item.get('v') or {}
        kept = items.setdefault(key, {})
        kept['rev'] = item.get('rev') or 0
        same = key == here and digest(mine) == kept.get('h')        # as it was at the last sync
        if item.get('del'):
            if same and _set_floppy('', ''):
                here, mine, changed = '', {}, True
            if key != here:
                items.pop(key)
            continue
        kept['x'] = dict((k, v) for k, v in value.items() if k not in ('url', 'token'))
        url, token = str(value.get('url') or '').strip(), str(value.get('token') or '').strip()
        if not url.startswith(('http://', 'https://')) or not token:
            continue
        if (not here or same) and {'url': url, 'token': token} != mine:
            if _floppy() is None:
                state['floppy_wait'] = True
                continue
            if not _set_floppy(url, token):
                continue
            here, mine, changed = key, {'url': url, 'token': token}, True
        if key == here and ({'url': url, 'token': token} == mine or not kept.get('h')):
            kept['h'] = digest(mine)        # the same, or two devices that each had a token before they met: each keeps its own
    return changed


def _round(state, sends, takes):
    from . import hub_client
    items = state.setdefault('items', {})
    servers = state.setdefault('silo', {})
    if state.get('floppy_wait') and _floppy() is not None:
        state['floppy_wait'], state['next'], state['epoch'] = False, 0, ''      # it is there now: read its item again
    found = _read(state)
    changed = _take_floppy(state, found) if takes else False
    for key, item in found.items():
        if key.startswith('silo:'):
            items.setdefault(key, {})['rev'] = item.get('rev') or 0
            if item.get('del'):
                servers.pop(key, None)          # its session here is this device's own and stays
                state.setdefault('gone', {})[key] = item.get('at') or int(time.time() * 1000)
            else:
                servers[key] = dict(item.get('v') or {})
                state.setdefault('gone', {}).pop(key, None)
    signed = {}
    silo = silo_here(state, signed)
    left = state.setdefault('left', {})                 # signed out of here: never signed in again by itself
    for key in state.get('had') or []:
        if key not in silo:
            left.setdefault(key, int(time.time()))
    for key in silo:
        left.pop(key, None)
    state['had'] = sorted(silo)
    if not sends:
        return changed, False
    # what this device has and the account has not
    out = []
    key, mine = floppy_here()
    if key and items.get(key, {}).get('h') != digest(mine):
        out.append({'k': key, 'v': dict(items.get(key, {}).get('x') or {}, **mine), 'base': items.get(key, {}).get('rev') or 0})
    if _floppy() is not None:
        for old in [k for k, row in items.items() if k.startswith('floppy:') and row.get('h') and k != key]:
            out.append({'k': old, 'del': True, 'base': items[old].get('rev') or 0})         # signed out here
    for key, mine in silo.items():
        there = servers.get(key)
        if (state.get('gone') or {}).get(key, 0) >= signed.get(key, 0) * 1000 and key in (state.get('gone') or {}):
            continue                            # removed on another device after this one signed in
        if not there:
            out.append({'k': key, 'v': mine, 'base': items.get(key, {}).get('rev') or 0})
        elif mine['urls'][0] not in (there.get('urls') or []):
            out.append({'k': key, 'v': dict(there, urls=list(there.get('urls') or []) + mine['urls']),
                        'base': items.get(key, {}).get('rev') or 0})
        hashed = 'silo:%s:%s' % (short(mine['urls'][0]), mine['profile_id'])
        if hashed != key and hashed in servers:
            out.append({'k': hashed, 'del': True, 'base': items.get(hashed, {}).get('rev') or 0})   # its id is known now
    if not out:
        return changed, False
    reply = hub_client.request('POST', '/api/device/sync/' + SPACE, {'epoch': state.get('epoch') or '', 'items': out}, timeout=20)
    if reply.get('reset'):
        state['next'], state['epoch'] = 0, ''
        return changed, True
    state['epoch'] = reply.get('epoch') or state.get('epoch') or ''
    sent = dict((row['k'], row) for row in out)
    for row in reply.get('saved') or []:
        was = sent.get(row.get('k')) or {}
        if was.get('del'):
            items.pop(row['k'], None)
            servers.pop(row['k'], None)
            continue
        kept = items.setdefault(row['k'], {})
        kept['rev'] = row.get('rev') or 0
        if row['k'].startswith('floppy:'):
            kept['h'] = digest(mine_of(was))
        else:
            servers[row['k']] = was.get('v') or {}
    conflicts = reply.get('conflicts') or []
    for row in conflicts:
        items.setdefault(row.get('k') or '', {})['rev'] = row.get('rev') or 0
    if conflicts:
        state['next'], state['epoch'] = 0, ''           # another device wrote it meanwhile: read, then again
    return changed, bool(conflicts)


def mine_of(row):
    value = row.get('v') or {}
    return {'url': value.get('url') or '', 'token': value.get('token') or ''}


def sync():
    """One round. True when Floppy was filled in or removed here."""
    sends, takes = roles()
    if not (sends or takes) or not _LOCK.acquire(False):
        return False
    changed = False
    try:
        from . import hub_client
        state, device = load(), hub_client.state().get('device_id') or ''
        if state.get('device') != device:
            # linked anew, maybe to another account: nothing of the last one counts
            state = {'device': device, 'sid': state.get('sid') or {}, 'told': state.get('told') or {},
                     'left': state.get('left') or {}, 'had': state.get('had') or []}
        for _try in range(3):
            done, again = _round(state, sends, takes)
            changed = changed or done
            save(state)
            if not again:
                break
        if changed:
            _log('Floppy changed from another device')
    except Exception as exc:
        # no error is a reason to change anything here; the next round asks again
        _log('not synced: %s' % (getattr(exc, 'status', 0) or exc.__class__.__name__))
    finally:
        _LOCK.release()
    return changed


def after():
    """After a round, in the service: tell the user once of what waits for them."""
    from . import silo_join

    def work():
        if not silo_join.join():
            silo_join.announce()
    threading.Thread(target=work, name='DexHub-silo-offer', daemon=True).start()


def tick():
    changed = sync()
    if changed and floppy_here()[0]:
        from .hub_client import _note
        _note(_t('وصل Floppy من أجهزتك ✓', 'Floppy came from your devices ✓'))
    if roles()[1]:
        after()
    return changed


def told(name):
    """True the first time for this name: each offer is made once."""
    state = load()
    names = state.setdefault('told', {})
    if name in names:
        return False
    names[name] = int(time.time())
    save(state)
    return True
