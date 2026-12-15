# -*- coding: utf-8 -*-
"""A folder's own listing when Kodi's JSON-RPC will not give it (Dex Hub 5.10.672).

A bar section takes a row from any Kodi path ("From Kodi" > "Type a path"). The row and
the editor both read the folder with Files.GetDirectory, and Kodi answers that call only
for a path under one of its sources or on a drive it lists as removable
(CFileUtils::RemoteAccessAllowed). A typed path to a USB stick or a folder that is no
source came back empty, so the section's row stayed empty ("it doesn't seem to work").
Kodi's file layer itself reads such a folder (xbmcvfs.listdir): this is that reading,
as rows shaped like Files.GetDirectory's (file, label, filetype).

Only for real folders: add-on, library and other made-up paths have no files to list.
"""
import re

VIRTUAL = ('plugin://', 'videodb://', 'musicdb://', 'library://', 'sources://', 'addons://', 'upnp://',
           'favourites://', 'pvr://', 'androidapp://', 'resource://', 'virtualpath://', 'script://')
SKIP = ('$recycle.bin', 'system volume information', 'lost.dir', 'android', '@eadir', '.trashes', '.spotlight-v100',
        '.fseventsd', 'found.000')
VIDEO = ('.mkv', '.mp4', '.m4v', '.avi', '.mov', '.ts', '.m2ts', '.mts', '.wmv', '.flv', '.webm', '.mpg', '.mpeg',
         '.vob', '.iso', '.ogm', '.ogv', '.divx', '.3gp', '.asf', '.strm', '.rmvb', '.f4v', '.mk3d', '.dv')


def real_folder(path):
    """A path with files of its own: a local one, a drive letter, smb://, nfs:// and the like."""
    low = str(path or '').strip().lower()
    if not low or low.startswith(VIRTUAL):
        return False
    return '://' in low or low.startswith('/') or (len(low) > 2 and low[1] == ':')


def tidy(path):
    """A typed path as Kodi reads it: no quotes, forward slashes, one slash at its end."""
    path = str(path or '').strip().strip('"\'')
    if not path:
        return ''
    if '://' not in path and len(path) > 1 and path[1] == ':':
        path = path.replace('\\', '/')            # E:\Movies -> E:/Movies/
    if real_folder(path) and not path.endswith('/'):
        path += '/'
    return path


def _natural(name):
    return [int(part) if part.isdigit() else part for part in re.split(r'(\d+)', name.casefold())]


def video_extensions():
    try:
        import xbmc
        found = tuple(e.lower() for e in (xbmc.getSupportedMedia('video') or '').split('|') if e.startswith('.'))
        return found or VIDEO
    except Exception:
        return VIDEO


def listing(path, listdir=None, extensions=None):
    """The folders and the video files of ``path`` as Files.GetDirectory rows, folders first;
    None when the folder cannot be read (not there, no permission, the drive is out)."""
    if not real_folder(path):
        return None
    base = tidy(path)
    if listdir is None:
        import xbmcvfs
        listdir = xbmcvfs.listdir
    try:
        dirs, files = listdir(base)
    except Exception:
        return None
    extensions = extensions or video_extensions()
    rows = []
    for name in sorted((str(d) for d in dirs or []), key=_natural):
        clean = name.strip('/\\')
        if not clean or clean.startswith('.') or clean.casefold() in SKIP:
            continue
        rows.append({'file': base + clean + '/', 'label': clean, 'filetype': 'directory'})
    for name in sorted((str(f) for f in files or []), key=_natural):
        if name.startswith('.') or not name.lower().endswith(extensions):
            continue
        rows.append({'file': base + name, 'label': name.rsplit('.', 1)[0], 'filetype': 'file', 'type': 'unknown'})
    return rows
