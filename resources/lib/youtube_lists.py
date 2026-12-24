# -*- coding: utf-8 -*-
"""v5.10.675: hands Kodi the YouTube video lists copied into its temp folder.

Kodi's adaptive player only reads a video list from a web address (a file path failed:
"Download failed, internal error", box 64, 22 Dec 2026), and when a video stops Kodi looks
that address up while its screen waits. The YouTube add-on's own server waited on Kodi's
screen then, and both stood 2 minutes. This server only reads files from one folder and calls
nothing of Kodi's while it answers, so the look-up is answered at once.

Started by service.py; its port is the Window property dexhub.youtube_lists.port.
"""
import os
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = '127.0.0.1'
WINDOW_ID = 10000
PROP_PORT = 'dexhub.youtube_lists.port'
FOLDER = 'special://temp/dexhub_youtube/manifest/'
# the address keeps youtube/manifest/<id>.mpd: Dex Hub's tests for a YouTube video playing know it
_PATH = re.compile(r'^/youtube/manifest/([\w-]{11})\.mpd$')

_server = None
_folder = ''


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        return

    def _answer(self, body_too):
        found = _PATH.match(self.path.split('?', 1)[0])
        body = None
        if found and _folder:
            try:
                with open(os.path.join(_folder, found.group(1) + '.mpd'), 'rb') as handle:
                    body = handle.read()
            except OSError:
                body = None
        if body is None:
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.send_header('Connection', 'close')
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/dash+xml')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.end_headers()
        if body_too:
            try:
                self.wfile.write(body)
            except OSError:
                pass

    def do_GET(self):
        self._answer(True)

    def do_HEAD(self):
        self._answer(False)


def start():
    """Start the server once; True when it runs."""
    global _server, _folder
    if _server is not None:
        return True
    try:
        import xbmc
        import xbmcgui
        import xbmcvfs
        _folder = xbmcvfs.translatePath(FOLDER)
        os.makedirs(_folder, exist_ok=True)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((HOST, 0))
            port = probe.getsockname()[1]
        server = ThreadingHTTPServer((HOST, port), _Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, name='DexHubYouTubeLists', daemon=True).start()
        _server = server
        xbmcgui.Window(WINDOW_ID).setProperty(PROP_PORT, str(port))
        xbmc.log('[DexHub] youtube lists served on %s:%d' % (HOST, port), xbmc.LOGINFO)
        return True
    except Exception as exc:
        try:
            import xbmc
            xbmc.log('[DexHub] youtube lists not served: %s' % exc, xbmc.LOGWARNING)
        except Exception:
            pass
        _server = None
        return False


def stop():
    global _server
    server, _server = _server, None
    if server is None:
        return
    try:
        server.shutdown()
        server.server_close()
    except Exception:
        pass
    try:
        import xbmcgui
        xbmcgui.Window(WINDOW_ID).clearProperty(PROP_PORT)
    except Exception:
        pass


def address(video_id):
    """The list's web address on this server, or '' when the server does not run."""
    try:
        import xbmcgui
        port = xbmcgui.Window(WINDOW_ID).getProperty(PROP_PORT) or ''
    except Exception:
        return ''
    if not port.isdigit():
        return ''
    return 'http://%s:%s/youtube/manifest/%s.mpd' % (HOST, port, video_id)
