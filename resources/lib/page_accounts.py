# -*- coding: utf-8 -*-
"""The media server accounts of the DexCloud page, on this TV (v5.10.690).

The page keeps Plex, Emby and Jellyfin accounts for the whole account
(GET /api/device/accounts, "servers") and says they join the sources of every
TV; until now no TV read them. Here they do:

  * a service this TV has no account of takes the page's main one as its own
    main account; the others come as extra accounts (account_slots)
  * an account this TV signed in to by itself stays its main one, and one that
    is on the page too is not listed twice
  * every account taken carries `page_key`, the page's name for it. One the
    page no longer lists leaves this TV; one this TV signed out of stays out
  * they never travel with the TVs' sync (cloud_profile.collect leaves them
    out): the page is where they live, or a removal there would not last

"servers": null means the hub could not read them: nothing changes. An
account with auth null is still there but unreadable: this TV keeps its copy.

Silo is left out: its maintainers asked for one sign-in a device, and the
page's is one for all of them.
"""
import json
import time

import xbmc

SERVICES = ('plex', 'emby', 'jellyfin')
NAMES = {'plex': 'Plex', 'emby': 'Emby', 'jellyfin': 'Jellyfin'}


def key_of(auth):
    """The page's name of an account, '' for one of this TV's own (a dict or its JSON)."""
    if isinstance(auth, (str, bytes)):
        try:
            auth = json.loads(auth or '{}')
        except Exception:
            return ''
    return str(auth.get('page_key') or '') if isinstance(auth, dict) else ''


def _client(service):
    if service == 'plex':
        from . import plex_client
        return plex_client
    from . import emby_client
    return emby_client


def main_auth(service):
    client = _client(service)
    return dict((client.account() if service == 'plex' else client.account(service)) or {})


def save_main(service, auth):
    """`auth` as the main account of the service ({}: none), with every copy the clients read."""
    if service == 'plex':
        _client(service).set_account(auth)
    else:
        _client(service).set_account(service, auth)


def _plain(value):
    return str(value or '').replace('-', '').strip().lower()


def same(service, one, other):
    """The same account: the user id (unique across servers in Emby and Jellyfin), else the address and name."""
    a, b = _plain((one or {}).get('user_id')), _plain((other or {}).get('user_id'))
    if a and b and (service == 'plex' or len(a) == 32):
        return a == b
    if service == 'plex':
        return bool((one or {}).get('token')) and one.get('token') == (other or {}).get('token')
    url = [str((x or {}).get('url') or '').rstrip('/').lower() for x in (one, other)]
    return bool(url[0]) and url[0] == url[1] and a == b


def _auth(service, row, before):
    """The page's account in the form this TV's own sign-in saves."""
    got = row.get('auth') or {}
    out = {'token': str(got.get('token') or ''), 'username': got.get('username') or '',
           'user_id': str(got.get('user_id') or ''), 'page_key': str(row.get('key') or '')}
    if service == 'plex':
        out['server_name'] = got.get('server_name') or ''
    else:
        out.update(url=str(got.get('url') or '').rstrip('/'), backend=service,
                   server_name=got.get('server_name') or NAMES[service])
    kept = before.get(out['page_key']) or {}
    out['signed_in_at'] = kept.get('signed_in_at') if kept.get('token') == out['token'] else int(time.time())
    return out


def take(servers):
    """The page's accounts put here. Returns (the services that changed, whether all went in)."""
    if not isinstance(servers, dict):
        return [], True
    changed, whole = [], True
    for service in SERVICES:
        rows = servers.get(service)
        if not isinstance(rows, list):
            continue                            # not in the answer: not known
        try:
            if _take(service, [r for r in rows if isinstance(r, dict) and r.get('key')]):
                changed.append(service)
        except Exception as exc:
            whole = False
            xbmc.log('[DexHub] page accounts: %s: %s' % (service, exc), xbmc.LOGWARNING)
    return changed, whole


def _take(service, rows):
    from . import account_slots
    main = main_auth(service)
    slots = account_slots.slots(service)
    before = dict((key_of(a), a) for a in [main] + [s.get('auth') or {} for s in slots] if key_of(a))
    hidden = account_slots.hidden()
    want = []
    for row in sorted(rows, key=lambda r: not r.get('main')):
        key = str(row['key'])
        if key in hidden:
            continue
        auth = _auth(service, row, before) if row.get('auth') else before.get(key)      # unreadable there: the copy here stays
        if auth and auth.get('token') and (service == 'plex' or (auth.get('url') and auth.get('user_id'))):
            want.append(auth)
    own = [a for a in [main] + [s.get('auth') or {} for s in slots] if a.get('token') and not key_of(a)]
    want = [a for a in want if not any(same(service, a, mine) for mine in own)]

    touched = False
    if key_of(main) or not main.get('token'):
        own_slots = [s for s in slots if (s.get('auth') or {}).get('token') and not key_of(s.get('auth'))]
        new = want.pop(0) if want else {}
        if not new and main and own_slots:
            new = dict(own_slots[0]['auth'])            # the page's account left: this TV's own extra one is main again
            account_slots.remove(service, own_slots[0]['slot'], stay_out=False)
        if new != main:
            save_main(service, new)
            touched = True
    keep = dict((key_of(a), a) for a in want)
    for slot in slots:
        key = key_of(slot.get('auth'))
        if key and key not in keep:
            account_slots.remove(service, slot['slot'], stay_out=False)
            touched = True
    for key, auth in keep.items():
        slot = 'p' + key[:15]
        if account_slots.read(service, slot, 'auth') != auth:
            account_slots.write(service, slot, 'auth', auth)
            touched = True
    return touched


def aside(service, value):
    """The TVs' sync brings another main account over the page's one: the page's becomes an extra one
    (unless they are the same account)."""
    from . import account_slots
    main = main_auth(service)
    for slot in account_slots.slots(service):
        if key_of(slot.get('auth')) and same(service, slot['auth'], value):
            account_slots.remove(service, slot['slot'], stay_out=False)
    if key_of(main) and not same(service, main, value):
        account_slots.write(service, 'p' + key_of(main)[:15], 'auth', main)


def empty(service):
    """The TVs' sync removed the main account: an extra one takes its place, as after a sign-out here."""
    from . import account_slots
    save_main(service, account_slots.promote(service))
