# SPDX-License-Identifier: AGPL-3.0-or-later
# Phenix007, 2026-12-23. Release tags are hints, not certification.
import os
import re
import unicodedata
from urllib.parse import unquote

def words(s):
    return re.sub(r'[\W_]+', ' ', unicodedata.normalize('NFKC', s).casefold()).strip()

def path_names(path):
    # Kodi may wrap the original SMB ISO URI several times.
    for _ in range(4):
        path = re.split(r'[?#|]', path, 1)[0]
        new = unquote(path)
        if new == path:
            break
        path = new
    path = re.split(r'[?#|]', path, 1)[0].replace('\\', '/')
    path = re.sub(r'[a-zA-Z0-9+.-]+://[^/]*@', '', path)
    path = re.sub(r'(?i)(?:smb|nfs|https?|plugin|ftp)://[^/]+/', '/', path)
    path = re.split(r'(?i)/(?:BDMV|VIDEO_TS)/', path, 1)[0]
    path = re.split(r'(?i)\.iso(?:/|$)', path, 1)[0]
    parts = [s for s in path.split('/') if s]
    return parts[-2:]

def title_list(root, profile, bundled):
    paths = [os.path.join(root, 'resources', 'imax_titles.txt')] if bundled else []
    if profile:
        paths.append(os.path.join(profile, 'imax_titles.txt'))
    titles = set()
    for path in paths:
        try:
            with open(path, encoding='utf-8-sig') as f:
                for line in f:
                    title = words(line.split('#')[0].split('@')[0])
                    if title:
                        titles.add(title)
        except (OSError, UnicodeError):
            pass
    return titles

def detect(names, titles=()):
    names = [words(n) for n in names if n]
    if any(re.search(r'\b(?:non|no|not) ?imax\b', n) for n in names):
        return ''
    if any(re.search(r'\bimax ?enhanced\b', n) for n in names):
        return 'imax-enhanced.png'
    if any(re.search(r'\bimax\b', n) for n in names):
        return 'imax-film.png'
    for n in names:
        for title in titles:
            if n == title or (n.startswith(title+' ') and re.match(
                    r'(?:19\d\d|20\d\d|2160p|1080p|4k|uhd|blu ?ray|remux|mkv|iso|mp4)\b', n[len(title)+1:])):
                return 'imax-film.png'
    return ''

def current(player, info, titles):
    names = []
    try:
        names.extend(path_names(player.getPlayingFile() or ''))
    except (RuntimeError, ValueError):
        pass
    for key in ('Player.Filenameandpath', 'Player.Filename', 'VideoPlayer.Title', 'Player.Title'):
        value = info(key)
        if value:
            names.extend(path_names(value) if 'Filename' in key else [value])
    return detect(names, titles)
