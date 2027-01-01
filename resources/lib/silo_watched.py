# -*- coding: utf-8 -*-
"""Silo hears what is marked watched, or not, by hand in Dex Hub.

Silo's own operations for a mark (docs/progress-api.md): POST and DELETE on
/api/v2/watched/{id}, for the profile this device is signed in to. An unmark
there clears the resume point too and keeps the history. Neither is sent a
second time after a lost answer: Silo calls them non-retryable.

The first Silo account only; a title Silo does not have is left alone.
"""
from urllib.parse import quote

import xbmc


def _log(text):
    xbmc.log('[DexHub] Silo mark: %s' % text, xbmc.LOGINFO)


def _own_id(canonical, server):
    """The item in 'silo:<id>' (or 'silo:<server>:<id>'), '' for other ids."""
    canonical = str(canonical or '')
    if not canonical.lower().startswith('silo:'):
        return ''
    rest = canonical[5:]
    head = str(server.get('id') or '') + ':'
    return rest[len(head):] if head != ':' and rest.startswith(head) else rest


def item_id(provider, server, series, canonical, ids, titles, season, episode):
    """Silo's id of the film or the episode; '' when Silo does not have it."""
    own = _own_id(canonical, server)
    if own and not series:
        return own
    if own:
        show = {'rating_key': own}
    else:
        media = 'series' if series else 'movie'
        show = provider.find_by_ids(server, ids, media)         # Silo's own lookup by id: exact
        for title in ([] if show else [t for t in titles if t]):
            show = provider.find_by_ids(server, ids, media, title)
            # the same title is not proof enough to change what someone has watched
            if show and any(ids.get(k) and str((show.get('ids') or {}).get(k) or '').lower() == str(ids[k]).lower()
                            for k in ('imdb_id', 'tmdb_id', 'tvdb_id')):
                break
            show = None
    if not show:
        return ''
    if not series:
        return str(show.get('rating_key') or '')
    row = provider.episode_item(server, show, season, episode)
    return str((row or {}).get('rating_key') or '')


def send(watched, series, canonical='', ids=None, titles=(), season=0, episode=0):
    """True when Silo took the mark. Runs on the caller's thread (watch_marks)."""
    from . import account_slots
    from .providers import silo_provider as provider
    with account_slots.use('silo', ''):
        if not provider.is_signed_in():
            return False
        server = provider._one_server()[0]
        found = item_id(provider, server, series, canonical, dict(ids or {}), list(titles or ()), season, episode)
        if not found:
            _log('not in this Silo')
            return False
        provider._api('watched/' + quote(found, safe=''), method='POST' if watched else 'DELETE',
                      auth=provider.account())
    _log('watched' if watched else 'not watched')
    return True
