# -*- coding: utf-8 -*-
"""v5.10.686: the one-time moves an update runs on a TV, for the device sync.

A move writes a new default over an old one, once (its mark says it ran). It
was written on that TV only: the account kept the look from before it, and a
TV linked later took that old look back. So each move notes the settings it
really changed here, and the first sync after the update sends those up
(cloud_sync). A move that kept the viewer's own choice notes nothing.

MIGRATED  the settings each move can write ('skin:' for skin.dexhub's strings)
RELEASED  when the version with the move came out: on a first sync, an account
          item older than that is not taken by a TV that has made the move
"""
import json
import os

import xbmc
import xbmcaddon

MIGRATED = {
    'look_v654': ('player_osd_preset', 'player_osd_style', 'player_osd_dim', 'player_osd_accent', 'player_osd_shape',
                  'player_osd_scrim', 'player_osd_area', 'player_osd_buttons', 'player_osd_icons'),
    'sources_v614': ('sources_row_style',),
    'bar_stays_v676': ('homeui_nav_autohide',),
    'rating_start_v8': ('player_capsule_when',),
    'badges_place_v676': ('player_badges_place',),
    'player_loading_art_migrated': ('player_loading_art',),
    'collection_click_only_v11': ('homeui_follow_rows', 'homeui_follow_works'),
    'homeui_nav_focus_migrated': ('homeui_nav_focus_open',),
    'tv_mode_v626': ('homeui_layout_mode',),
    'look_v595': ('skin:dh.pagetone', 'skin:dh.titlelayout'),
}
RELEASED = {
    'homeui_nav_focus_migrated': 1792687688,        # 5.10.383, 22 Oct 2026
    'player_loading_art_migrated': 1793163799,      # 5.10.431, 28 Oct 2026
    'collection_click_only_v11': 1793163799,        # 5.10.431
    'look_v595': 1795213084,                        # 5.10.595, 21 Nov 2026
    'sources_v614': 1795628102,                     # 5.10.614, 25 Nov 2026
    'tv_mode_v626': 1796195619,                     # 5.10.626, 2 Dec 2026
    'look_v654': 1796924060,                        # 5.10.654, 10 Dec 2026
    'rating_start_v8': 1796999494,                  # 5.10.657, 11 Dec 2026
    'badges_place_v676': 1798189339,                # 5.10.676, 25 Dec 2026
    'bar_stays_v676': 1798189339,                   # 5.10.676
}
DONE = {'badges_place_v676': 'back'}                # its mark is 'true' while the move is still due
FOLDER = 'moves'


def _addon():
    return xbmcaddon.Addon('plugin.video.dexhub')     # a fresh read each time


def _folder():
    from . import profile_scope
    return profile_scope.path(FOLDER)


def before(mark):
    """The settings of a move as they are, asked before it writes."""
    try:
        addon = _addon()
        return dict((sid, addon.getSetting(sid)) for sid in MIGRATED[mark] if not sid.startswith('skin:'))
    except Exception:
        return {}


def note(mark, was=None, ids=()):
    """The move ran: keep the ids it changed (``was``: what before() gave)."""
    try:
        if was:
            addon = _addon()
            ids = [sid for sid in was if addon.getSetting(sid) != was[sid]]
        ids = sorted(set(ids))
        if not ids:
            return
        folder = _folder()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, mark + '.json')     # a file per move: two add-on calls never undo each other's
        with open(path + '.tmp', 'w', encoding='utf-8') as fh:
            json.dump(ids, fh)
        os.replace(path + '.tmp', path)
    except Exception as exc:
        xbmc.log('[DexHub] move %s not noted: %s' % (mark, exc), xbmc.LOGWARNING)


def ran(mark):
    try:
        return _addon().getSetting(mark) == DONE.get(mark, 'true')
    except Exception:
        return False


def noted():
    """{mark: ids} of the moves made here since the last sync."""
    out = {}
    for mark in MIGRATED:
        try:
            with open(os.path.join(_folder(), mark + '.json'), encoding='utf-8') as fh:
                ids = [sid for sid in json.load(fh) if sid in MIGRATED[mark]]
        except Exception:
            continue
        if ids and ran(mark):
            out[mark] = ids
    return out


def forget(marks):
    """These are synced: a later update does not send them again."""
    for mark in marks:
        try:
            os.remove(os.path.join(_folder(), mark + '.json'))
        except OSError:
            pass


def sid_of(key):
    """A sync item's setting id as MIGRATED names it, '' for other items."""
    head, _sep, rest = key.partition(':')
    kind, _sep, sid = rest.partition(':')
    if kind != 's' or not sid:
        return ''
    return 'skin:' + sid if head == 'skin' else sid


def older(keys, when):
    """The account's items from before a move this TV has made: {key}.
    ``when``: the account's time of each item, missing counts as 0."""
    release = {}
    for mark, ids in MIGRATED.items():
        if ran(mark):
            for sid in ids:
                release[sid] = max(release.get(sid, 0), RELEASED[mark])
    out = set()
    for key in keys:
        try:
            if float(when.get(key) or 0) < release.get(sid_of(key), 0):
                out.add(key)
        except (TypeError, ValueError):
            continue
    return out
