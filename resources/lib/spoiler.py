# -*- coding: utf-8 -*-
"""v5.10.657: unwatched episodes' pictures blurred on the title page (as Nuvio's "Blur
unwatched episodes"). Kodi draws no blur: TMDb's smallest copy of the still (92 pixels
wide) drawn at the card's size reads as a blur. A picture from elsewhere (no small copy
to ask for) gives way to the show's own backdrop.

Control Centre > Library: episode_spoiler_blur (off by default)."""
import re

SETTING = 'episode_spoiler_blur'
_TMDB = re.compile(r'(image\.tmdb\.org/t/p/)(w\d+|original|h\d+)(/)')


def on():
    try:
        from .settings_cache import cached_addon
        return (cached_addon().getSetting(SETTING) or 'false').lower() == 'true'
    except Exception:
        return False


def picture(url, fallback=''):
    """The episode's picture for one not seen yet: TMDb's tiny copy, else the fallback."""
    url = str(url or '')
    if _TMDB.search(url):
        return _TMDB.sub(r'\1w92\3', url, count=1)
    return fallback
