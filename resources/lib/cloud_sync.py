# -*- coding: utf-8 -*-
"""v5.10.415: syncing the TVs item by item (DexCloud device sync).

Before, a TV sent its whole setup as one block and the newest block replaced
everything on the other TVs, the parts that TV never touched too; and a TV
sent whenever its copy differed, so what an update changed by itself (a
migrated setting, rows it had just seen) went out and undid the layout on
the others.

Now every setting, file, Kodi setting and skin setting is an item of its own
(the "units"), and the account page picks how the TVs agree:

  latest  each item: the last one changed, on any TV, wins. A TV sends only
          the items it changed since it last synced, merged into the
          account's copy, and takes the items the others changed.
  source  one TV is the source: only it sends; the others take what it has
          and send nothing (the hub refuses them too).

Never sent, whatever the mode:
  * what an add-on or skin update changes by itself: the first sync after a
    new version takes the account's copy and counts what this TV has as
    synced, without sending it. v5.10.686: but the settings a one-time move
    changed here (moves.py) do go up, or the account keeps the old look
    and gives it to the next TV linked
  * the add-on's own bookkeeping (INTERNAL: flags, device ids, caches) and
    what belongs to this screen (DEVICE: its size, its light mode...)
  * the rows a TV has seen ('known' in the Home's layout)

v5.10.690:
  * a sign-in removed on one TV (REMOVABLE, a file) is an item too: the
    account's copy keeps a mark of what was removed ('gone'), and the TVs that
    have that same sign-in remove it. Before, the next sync brought it back
  * a TV names the revision it merged into: when another TV wrote meanwhile
    the hub refuses (409) and the round runs again on the new copy

The state of the last sync is kept in cloud_sync.json: the version it ran
under, the account's revision, a hash per item and when each was changed.
"""
import base64
import hashlib
import json
import os
import re
import time

import xbmc
import xbmcaddon
import xbmcgui

STATE_FILE = 'cloud_sync.json'
INTERNAL = frozenset(('welcome_seen', 'setup_done', 'homeui_nav_focus_migrated', 'player_badges_colorful_adopted', 'badges_place_v676', 'bar_stays_v676',
                      'player_loading_art_migrated', 'dexhub_defaults_rev', 'jellyfin_device_id', 'emby_device_id',
                      'silo_device_id', 'last_account_sync_at', 'plex_servers_cache_json', 'ui_lang_autodetected',
                      'nuvio_token_keep', 'stremio_token_keep', 'trakt_token_keep', 'plex_client_identifier',
                      'silo_auth_json', 'silo_tg_hook'))     # v5.10.451: one Silo sign-in per device
DEVICE = frozenset(('homeui_debug', 'homeui_autostart', 'homeui_size', 'homeui_light_mode', 'homeui_ss_preload',
                    'player_badges_folder', 'player_badges_json_url'))
LAYOUT = 'homeui/layout.json'
# sign-ins kept in a file of their own, which a sign-out deletes (v5.10.690)
REMOVABLE = ('accounts:f:easynews.json', 'accounts:f:plex_account.json', 'accounts:f:simkl_token.json',
             'accounts:f:stremio_token.json')
TRIES = 3
# v5.10.676: a one-time move's mark (look_v654, badges_v613...) says what ran on this TV;
# taken from the account, it stopped a TV's own move (box 64 kept circles, 24 Dec 2026)
MARK = re.compile(r'_v\d+$')


def _addon():
    return xbmcaddon.Addon('plugin.video.dexhub')


def _t(ar, en):
    try:
        from .i18n import is_english
        return en if is_english() else ar
    except Exception:
        return ar


def _log(text):
    xbmc.log('[DexHub] device sync: %s' % text, xbmc.LOGINFO)


def _path():
    from . import profile_scope
    return profile_scope.path(STATE_FILE)


def load_state():
    try:
        with open(_path(), encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state):
    path = _path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(state, fh, separators=(',', ':'))
        os.replace(tmp, path)
    except Exception as exc:
        xbmc.log('[DexHub] device sync state not kept: %s' % exc, xbmc.LOGWARNING)


def version():
    """The add-on's and the skin's versions: a change means an update ran."""
    try:
        skin = xbmc.getSkinDir()
        skin_ver = xbmcaddon.Addon(skin).getAddonInfo('version') if skin else ''
    except Exception:
        skin, skin_ver = '', ''
    return '%s|%s|%s' % (_addon().getAddonInfo('version'), skin, skin_ver)


# ------------------------------------------------------------------ units
def _layout_value(b64):
    """The Home's layout without the rows this TV has seen (its own)."""
    try:
        data = json.loads(base64.b64decode(b64).decode('utf-8'))
        if isinstance(data, dict):
            data.pop('known', None)
            return data
    except Exception:
        pass
    return b64


def units(data):
    """{key: value} of a setup (cloud_profile.collect's body)."""
    out = {}
    for part, body in (data.get('parts') or {}).items():
        for sid, value in (body.get('settings') or {}).items():
            if sid in INTERNAL or sid in DEVICE or MARK.search(sid):
                continue
            out['%s:s:%s' % (part, sid)] = value
        for name, b64 in (body.get('files') or {}).items():
            out['%s:f:%s' % (part, name)] = _layout_value(b64) if name == LAYOUT else b64
        if 'favorites' in body:
            out['%s:favorites' % part] = body.get('favorites') or []
        if 'playback' in body:
            out['%s:playback' % part] = body.get('playback') or []
    for sid, value in (data.get('kodi') or {}).items():
        out['kodi:%s' % sid] = value
    skin = data.get('skin') or {}
    for sid, value in (skin.get('strings') or {}).items():
        out['skin:s:%s' % sid] = value
    for sid, value in (skin.get('bools') or {}).items():
        out['skin:b:%s' % sid] = bool(value)
    return out


def digest(value):
    return hashlib.sha1(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()[:20]


def part_of(key):
    """The account page's part an item belongs to."""
    head = key.split(':', 1)[0]
    return {'sources': 'addons', 'kodi': 'settings', 'skin': 'home'}.get(head, head)


def _put(data, key, value):
    """Write one item into a setup body (the merged copy that goes up)."""
    head, _sep, rest = key.partition(':')
    if head == 'kodi':
        data.setdefault('kodi', {})[rest] = value
        return
    if head == 'skin':
        kind, _sep, sid = rest.partition(':')
        skin = data.setdefault('skin', {})
        skin.setdefault('strings' if kind == 's' else 'bools', {})[sid] = value
        return
    body = data.setdefault('parts', {}).setdefault(head, {})
    kind, _sep, name = rest.partition(':')
    if rest in ('favorites', 'playback'):
        body[rest] = value
    elif kind == 's':
        body.setdefault('settings', {})[name] = value
    elif kind == 'f':
        if name == LAYOUT and isinstance(value, dict):
            value = base64.b64encode(json.dumps(value, ensure_ascii=False).encode('utf-8')).decode('ascii')
        body.setdefault('files', {})[name] = value


def _drop(data, key):
    """Take one file out of a setup body."""
    head, _kind, name = key.split(':', 2)
    (((data.get('parts') or {}).get(head) or {}).get('files') or {}).pop(name, None)


def _signed_out(key):
    """The file of a sign-in is really not there (one that could not be read is no sign-out)."""
    from . import backup
    name = key.split(':', 2)[2]
    path = backup._file_path(name)
    if not os.path.exists(path):
        return True
    if name != 'plex_account.json':
        return False
    try:
        from .page_accounts import key_of
        with open(path, encoding='utf-8') as fh:
            return bool(key_of(fh.read()))          # the page's account took its place
    except Exception:
        return False


def remove_units(items):
    """Another TV signed out of these ({key: hash}): this TV signs out of the same sign-in, if it is
    still the one in the file. Returns how many."""
    from . import backup
    count = 0
    for key, was in items.items():
        name = key.split(':', 2)[2]
        try:
            if digest(backup._files((name,)).get(name)) != was:
                continue
            if name == 'easynews.json':
                from . import easynews_source
                easynews_source._save('', '')
            elif name == 'plex_account.json':
                from . import page_accounts
                page_accounts.empty('plex')
            elif name == 'simkl_token.json':
                from . import simkl
                simkl.clear_token()
            elif name == 'stremio_token.json':
                from .dexhub.nuvio_stremio_sync import Stremio
                Stremio.clear()
            count += 1
        except Exception as exc:
            xbmc.log('[DexHub] device sync: %s not removed: %s' % (key, exc), xbmc.LOGWARNING)
    return count


AUTH = {'accounts:s:plex_auth_json': 'plex', 'accounts:s:emby_auth_json': 'emby', 'accounts:s:jellyfin_auth_json': 'jellyfin'}


def _apply_account(service, value):
    """v5.10.690: a server's main account from another TV, through the client, which keeps more
    copies of it than the setting (a sign-out taken as an empty setting came back from them)."""
    from . import page_accounts, server_accounts
    try:
        auth = json.loads(value or '{}') or {}
    except Exception:
        auth = {}
    if not auth.get('token') and page_accounts.key_of(page_accounts.main_auth(service)):
        return                          # none of the TVs' own: the page's stays
    if auth.get('token'):
        page_accounts.aside(service, auth)
        page_accounts.save_main(service, auth)
    else:
        page_accounts.empty(service)
    server_accounts.changed(service)


def apply_units(items):
    """Put the account's items on this TV: {key: value}. Returns how many."""
    from . import backup, cloud_profile, home_preferences
    addon = _addon()
    count = 0
    for key, value in items.items():
        head, _sep, rest = key.partition(':')
        try:
            if head == 'kodi':
                if cloud_profile._rpc('Settings.SetSettingValue', {'setting': rest, 'value': value}) is not None:
                    count += 1
            elif head == 'skin':
                kind, _sep, sid = rest.partition(':')
                if kind == 's':
                    xbmc.executebuiltin(('Skin.SetString(%s,%s)' % (sid, str(value).replace(',', '\\,'))) if value
                                        else ('Skin.Reset(%s)' % sid))
                else:
                    xbmc.executebuiltin(('Skin.SetBool(%s)' if value else 'Skin.Reset(%s)') % sid)
                count += 1
            elif rest == 'favorites' or rest == 'playback':
                backup.restore({'parts': {head: {rest: value}}}, [head])
                count += 1
            else:
                kind, _sep, name = rest.partition(':')
                if key in AUTH:
                    _apply_account(AUTH[key], value)
                    count += 1
                elif kind == 's':
                    addon.setSetting(name, '' if value is None else home_preferences.offered(name, str(value)))
                    count += 1
                elif kind == 'f' and name in backup.FILES.get(head, ()):
                    if name == LAYOUT and isinstance(value, dict):
                        value = dict(value)
                        known = _local_known()
                        if known is not None:
                            value['known'] = known      # the rows this TV has seen stay
                        value = base64.b64encode(json.dumps(value, ensure_ascii=False, indent=1).encode('utf-8')).decode('ascii')
                    backup._write_file(name, value)
                    count += 1
        except Exception as exc:
            xbmc.log('[DexHub] device sync: %s not applied: %s' % (key, exc), xbmc.LOGWARNING)
    if count:
        try:
            from . import settings_cache
            settings_cache.invalidate()
        except Exception:
            pass
    return count


def _local_known():
    from . import profile_scope
    try:
        with open(profile_scope.path(LAYOUT), encoding='utf-8') as fh:
            data = json.load(fh)
        return data.get('known') if isinstance(data, dict) else None
    except Exception:
        return None


# ------------------------------------------------------------------ sync
RESULT = {'done': False, 'sent': 0, 'refused': False}     # the last round here, for the menu


def sync(notify=True, edited_at=0.0):
    """A round, again at once when another TV wrote into the account meanwhile."""
    changed = False
    for attempt in range(TRIES):
        CONFLICT['on'] = False
        changed = _round(notify, edited_at) or changed
        if not CONFLICT['on'] or xbmc.Monitor().waitForAbort(0.3 + 0.7 * attempt):
            break
    return changed


CONFLICT = {'on': False}


def _round(notify=True, edited_at=0.0):
    """One round: take what the others changed, send what this TV changed
    (``edited_at``: when this TV's change was made, if known). True when
    something changed here."""
    from . import hub_client, cloud_profile, cloud_take, moves
    RESULT.update(done=False, sent=0, refused=False)
    if cloud_take.paused():             # v5.10.687
        return False
    devsync = cloud_profile.devsync()
    if not devsync.get('on') or not hub_client.linked():
        return False
    chosen = set(devsync.get('parts') or [])
    mode = devsync.get('mode') or 'latest'
    me = hub_client.state().get('device_id') or ''
    source = devsync.get('source') or ''
    if mode == 'source' and not source:
        return False                    # no source TV picked yet: nothing moves
    sender = mode == 'latest' or source == me
    taker = mode == 'latest' or source != me

    state = load_state()
    fresh = state.get('ver') != version()      # an update ran since the last sync
    base = state.get('items') or {}
    # v5.10.676: items this TV keeps its own value of while the account has
    # another (left so after an update): the account's hash as last seen
    held = state.get('held') or {}
    edits = state.get('edits') or {}
    now = time.time()
    # what this TV keeps its own (cloud_take); the source sends all it has
    closed = cloud_take.off() if taker else frozenset()
    opened = set(state.get('off') or ()) - closed if base else set()     # taken again since the last sync

    def ours(key):
        return part_of(key) in chosen and not (closed and cloud_take.group(key) in closed)

    local_data = cloud_profile.collect()
    local = dict((k, v) for k, v in units(local_data).items() if ours(k))
    local_hash = dict((k, digest(v)) for k, v in local.items())

    for kept in (held, edits):
        for key in [k for k in kept if not ours(k)]:
            kept.pop(key)
    # sign-ins removed here since the last sync (after an update: not told from what it moved, so not sent)
    left = set(k for k in REMOVABLE if base.get(k) and k not in local_hash and ours(k) and _signed_out(k))
    for key in local_hash:
        if opened and cloud_take.group(key) in opened:
            base[key] = local_hash[key]         # not a change made here: the account's comes down

    answer = cloud_profile.remote(None if opened else state.get('rev') or None)
    if not answer:
        return False
    cloud_profile._remember(answer)
    if answer.get('z'):
        cloud_data = cloud_profile._unpack(answer['z'])
        cloud_rev = answer.get('rev') or 0
    elif answer.get('unchanged'):
        cloud_data, cloud_rev = None, answer.get('rev') or 0
    else:
        cloud_data, cloud_rev = {}, 0                       # nothing in the account yet
    if cloud_data is not None:
        cloud = dict((k, v) for k, v in units(cloud_data).items() if ours(k))
        cloud_hash = dict((k, digest(v)) for k, v in cloud.items())
        cloud_when = dict((cloud_data.get('units') or {}))
    else:
        # the account has not moved since this TV last synced: it holds this
        # TV's synced copy, the base
        cloud, cloud_hash, cloud_when = None, dict(base), {}
        cloud_hash.update(held)

    take, send, moved, old = {}, [], [], set()
    noted = moves.noted()                       # what one-time moves changed here since the last sync
    if not base:
        # first sync: the account's copy wins, what this TV has is counted as
        # synced, nothing of it is sent
        if cloud and taker:
            take = dict((k, v) for k, v in cloud.items() if local_hash.get(k) != cloud_hash[k])
            # v5.10.686: but not a look from before a move this TV has made
            old = moves.older(take, cloud_when)
            for key in old:
                del take[key]
                held[key] = cloud_hash[key]             # this TV's own stays, until the account's changes
        elif not cloud and sender and not cloud_rev:
            send = list(local)                              # the account is empty: this TV starts it
    elif fresh:
        # v5.10.676: after an update, only what the other TVs changed since
        # this TV last synced comes down. What the update changed here stays
        # here and is not sent. Before, the account's whole copy won: an item
        # it had held unchanged for months came back over this TV's own. Box
        # 64's player went back to circles without the glass discs at every
        # update, because the account still had the look from before Dex Hub
        # TV's player became the default (5.10.654, set on each TV, never sent).
        # v5.10.686: except what a one-time move changed here, while the account
        # still has what this TV last saw there: that goes up
        if sender and noted:
            ids = set(sid for sids in noted.values() for sid in sids)
            moved = [key for key in local if moves.sid_of(key) in ids and local_hash[key] != cloud_hash.get(key)
                     and (key not in cloud_hash or cloud_hash[key] == held.get(key, base.get(key)))]
            send = list(moved)
        if cloud is not None and taker:
            for key in cloud:
                if key in moved:
                    continue
                if local_hash.get(key) == cloud_hash[key]:
                    held.pop(key, None)
                elif cloud_hash[key] != held.get(key, base.get(key)):
                    take[key] = cloud[key]              # another TV changed it
                    held.pop(key, None)
                else:
                    held[key] = cloud_hash[key]         # this TV's own stays
        edits.clear()
    else:
        for key in set(local_hash) | set(cloud_hash) | left:
            mine_changed = key in left or (key in local_hash and local_hash[key] != base.get(key))
            theirs_changed = key in cloud_hash and cloud_hash[key] != held.get(key, base.get(key))
            if key in held and (theirs_changed or mine_changed or local_hash.get(key) == cloud_hash.get(key)):
                held.pop(key, None)                 # moved on: synced the usual way again
            if mine_changed and key not in edits:
                edits[key] = edited_at or now
            if not mine_changed:
                edits.pop(key, None)
            if theirs_changed and taker and (not mine_changed or not sender
                                             or float(cloud_when.get(key) or 0) > float(edits.get(key) or 0)):
                if cloud is not None and key in cloud and local_hash.get(key) != cloud_hash[key]:
                    take[key] = cloud[key]
                edits.pop(key, None)
                left.discard(key)               # signed in again on another TV, later
            elif mine_changed and sender:
                send.append(key)

    # what another TV signed out of: the same sign-in goes here too (a different one stays)
    drops = {}
    for key, mark in ((cloud_data or {}).get('gone') or {}).items():
        if (taker and key in REMOVABLE and ours(key) and key not in cloud_hash and key not in send
                and local_hash.get(key) and local_hash[key] == (mark or {}).get('h')):
            drops[key] = local_hash[key]

    applied = apply_units(take) if take else 0
    applied += remove_units(drops) if drops else 0

    sent = False
    if send:
        if cloud_data is None:
            # the account has not moved: its whole copy, to merge into (the
            # parts not synced must stay as they are there)
            full = cloud_profile.remote(None) or {}
            cloud_data = cloud_profile._unpack(full['z']) if full.get('z') else {}
            if (full.get('rev') or 0) != cloud_rev:
                CONFLICT['on'] = True               # another TV wrote between the two answers
        merged = cloud_data if cloud_data else local_data   # an empty account: this TV starts it
        merged = json.loads(json.dumps(merged))             # a copy
        when = dict((merged.get('units') or {}))
        gone = dict(merged.get('gone') or {})
        for key in send:
            if key in left:
                _drop(merged, key)
                when.pop(key, None)
                gone[key] = {'h': base[key], 'at': int(edits.get(key) or now)}
                continue
            _put(merged, key, local[key])
            when[key] = edits.get(key) or now
            gone.pop(key, None)
        merged['units'] = when
        if gone:
            merged['gone'] = gone
        else:
            merged.pop('gone', None)
        try:
            if CONFLICT['on']:
                raise hub_client.HubError('another TV wrote meanwhile', 409)
            reply = hub_client.request('PUT', '/api/device/profile',
                                       {'z': cloud_profile._pack(merged), 'sig': cloud_profile.signature(merged),
                                        'base_rev': cloud_rev,
                                        'label': hub_client.state().get('label') or ''}, timeout=60)
            cloud_profile._remember(reply)
            if reply.get('refused'):
                RESULT['refused'] = True
                _log('not sent: "%s" is the source' % (devsync.get('source') or ''))
            else:
                cloud_rev = reply.get('rev') or cloud_rev
                sent = True
                if moved:
                    _log('sent %d items an update moved' % len(moved))
                for key in send:
                    edits.pop(key, None)
                for key in moved:
                    held.pop(key, None)
        except Exception as exc:
            CONFLICT['on'] = getattr(exc, 'status', 0) == 409
            _log('not sent: %s' % exc)
            if CONFLICT['on'] and not base:
                return bool(applied)                # still a first sync: again from the start

    # the new synced copy: what each item is now on this TV
    synced = dict((k, h) for k, h in local_hash.items() if k not in drops)
    for key, value in take.items():
        synced[key] = digest(value)
    if send and not sent:
        # not sent: these stay changes of this TV for the next round
        for key in send:
            synced[key] = base.get(key, '')
    again = CONFLICT['on'] and fresh            # refused while an update's moves went up: they are still to go
    state.update(ver=state.get('ver') if again else version(), rev=cloud_rev, items=synced, edits=edits, held=held, off=sorted(closed), at=int(now))
    save_state(state)
    if not again:
        moves.forget(noted)
    if old:
        _log('left %d account items older than a move' % len(old))
    RESULT.update(done=sent or not send, sent=len(send) if sent else 0)
    if applied:
        _after_apply()
        if notify:
            xbmcgui.Dialog().notification('Dex Hub', _t('تحدّث من أجهزتك (%d) ✓', 'Updated from your TVs (%d) ✓') % applied,
                                          xbmcgui.NOTIFICATION_INFO, 3500, sound=False)
    _log('mode %s%s: took %d, sent %d%s' % (mode, ' (after an update)' if fresh else '', applied,
                                            len(send) if sent else 0, '' if sent or not send else ' (not sent)'))
    return bool(applied)


def _after_apply():
    try:
        from . import cloud_look
        cloud_look._after_apply()
    except Exception:
        pass
    try:
        from .phone_setup import _republish
        _republish('sync')
    except Exception:
        pass
