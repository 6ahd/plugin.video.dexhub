# -*- coding: utf-8 -*-
"""What moves on the player info page: each speaker with its own channel, the brightness with the picture.

Sound   Kodi does not tell how loud each channel is. The film's own track is read a few seconds ahead of the
        player by the sound decoder AutoSync uses (or the one of the Dex Hub edition), which measures every
        channel each 80 ms; the page shows the values of the moment that plays. It is a second reading of the same
        file, so it runs only while the sound is on the page, and never for live channels or an IPTV panel's films
        (an account there may allow one connection only). Without a decoder the speakers are simply lit.
Picture Kodi's own small capture of the frame, four times a second. The metadata of many films is one value from
        the first minute to the last (box 64, 28 Dec 2026), and the user saw a graph that stood still.

No text of the address is ever logged: it may carry an account.
"""
import os
import re
import subprocess
import threading
import time

FRAME = 0.08
AHEAD, AHEAD_FILE = 6.0, 1.0     # read this far before the player: a link takes seconds to open
BURST = 8
KEEP = 45.0
SPEAKERS = ("l", "c", "r", "lfe", "sl", "sr", "sbl", "sbr")
ORDER = {1: ("c",), 2: ("l", "r"), 3: ("l", "r", "lfe"), 4: ("l", "r", "sl", "sr"), 5: ("l", "r", "c", "sl", "sr"),
         6: ("l", "r", "c", "lfe", "sl", "sr"), 7: ("l", "r", "c", "lfe", "sbl", "sl", "sr"),
         8: ("l", "r", "c", "lfe", "sbl", "sbr", "sl", "sr")}
OWN = ("/storage/.dexhub/ffmpeg/ffmpeg",)
_XTREAM = re.compile(r"/(?:movie|series|live|timeshift)/[^/]+/[^/]+/", re.I)
_LISTS = (".mpd", ".m3u8", ".m3u", ".ism", ".isml", ".strm")


def share(db):
    """A level in dB as 0..1 of a meter: -54 dB is still, -8 dB is full."""
    return max(0.0, min(1.0, (db + 54.0) / 46.0))


def refused(url, duration):
    """Why the sound of this address is not read ('' when it may be)."""
    low = (url or "").split("|")[0].split("?")[0].lower()
    if not low or low.startswith(("pvr://", "plugin://", "udp://", "rtp://", "rtmp", "rtsp://", "bluray://", "dvd://", "iso9660://", "udf://", "stack://")):
        return "kind"
    if not duration or duration < 20:
        return "live"
    if low.endswith(_LISTS) or "manifest" in low.rsplit("/", 1)[-1]:
        return "list"
    if low.startswith("http") and _XTREAM.search(low):
        return "iptv"
    return ""


def parse(state, line, base):
    """One line of the decoder's answer into state: {'t', 'v': {channel: dB}}; returns a finished (time, values)."""
    done = None
    if line.startswith("frame:"):
        if state.get("v"):
            done = (state["t"], [state["v"].get(n, -120.0) for n in range(1, max(state["v"]) + 1)])
        m = re.search(r"pts_time:([\d.]+)", line)
        state["t"], state["v"] = base + (float(m.group(1)) if m else 0.0), {}
    elif line.startswith("lavfi.astats.") and ".RMS_level=" in line:
        name, value = line.split("=", 1)
        try:
            state.setdefault("v", {})[int(name.split(".")[2])] = max(-120.0, float(value))
        except (ValueError, IndexError):
            pass
    return done


class Sound(object):
    """The levels of the track that plays, read ahead of it."""

    def __init__(self, tool=None, log=None):
        self.tool, self.log = tool, log or (lambda text: None)
        self.lock = threading.Lock()
        self.levels = []                    # (time, [dB per channel]), oldest first
        self.proc = self.server = self.thread = None
        self.key = None
        self.started = 0.0
        self.tries = 0
        self.plain = False                  # an older decoder without -readrate

    def want(self, key, url, track, now):
        """Keep the reader on this file, track and place; called about once a second."""
        if key != self.key:
            self.stop()
            self.key, self.tries = key, 0
        with self.lock:
            first = self.levels[0][0] if self.levels else None
            last = self.levels[-1][0] if self.levels else None
        alive = self.thread is not None and self.thread.is_alive()
        if alive and first is None:
            if time.time() - self.started < 25:
                return
        elif alive and first - 9 <= now <= last + 4:
            return
        if self.tries >= 6 and first is None:
            return                              # this one does not read: leave it alone
        self.start(url, track, now)

    def start(self, url, track, now):
        self.halt()
        tool = self.tool() if callable(self.tool) else self.tool
        if not tool:
            self.tries = 99
            return
        self.tries += 1
        self.started = time.time()
        with self.lock:
            self.levels = []
        base = now + (AHEAD if "://" in url else AHEAD_FILE)
        self.stopped = stopped = threading.Event()
        self.thread = threading.Thread(target=self.read, args=(tool, url, track, base, stopped), name="DexHubLevels", daemon=True)
        self.thread.start()

    def command(self, tool, src, extra, track, base):
        pace = ["-re"] if self.plain else ["-readrate", "1", "-readrate_initial_burst", str(BURST)]
        return ([tool, "-nostdin", "-hide_banner", "-v", "error"] + extra +
                ["-probesize", "3M", "-analyzeduration", "1M", "-ss", "%.2f" % base] + pace +
                ["-i", src, "-map", "0:a:%d" % track, "-vn", "-sn", "-dn", "-af",
                 "aresample=48000,asetnsamples=n=%d:p=0,astats=metadata=1:reset=1:measure_perchannel=RMS_level:"
                 "measure_overall=none,ametadata=mode=print:file=-:direct=1" % int(48000 * FRAME), "-f", "null", "-"])

    def read(self, tool, url, track, base, stopped):
        server = proc = None
        got = 0
        try:
            from ..subsync import soundref
            extra, src = [], url.split("|")[0] if url.startswith("http") else url
            if src.startswith("http"):
                headers = {}
                if "|" in url:
                    from urllib.parse import parse_qsl
                    headers = dict(parse_qsl(url.split("|", 1)[1]))
                extra = soundref._http_args(headers)
            elif "://" in src:
                server = soundref._VfsServer(src)
                src = server.url
            proc = subprocess.Popen(self.command(tool, src, extra, track, base), stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, env=soundref._env(tool))
            self.proc = proc
            state = {}
            for raw in proc.stdout:
                if stopped.is_set():
                    break
                row = parse(state, raw.decode("ascii", "ignore").strip(), base)
                if row:
                    got += 1
                    with self.lock:
                        if stopped.is_set():
                            break
                        self.levels.append(row)
                        while self.levels and row[0] - self.levels[0][0] > KEEP:
                            self.levels.pop(0)
        except Exception as exc:  # noqa: BLE001
            self.log("levels: %s" % type(exc).__name__)
        finally:
            if proc is not None:
                try:
                    proc.kill()
                    proc.stdout.close()
                    proc.wait(3)
                except Exception:  # noqa: BLE001
                    pass
            if server is not None:
                try:
                    server.close()
                except Exception:  # noqa: BLE001
                    pass
        if not got and not stopped.is_set():
            self.plain = not self.plain        # the other way next time

    def at(self, now):
        """{speaker: dB} of this moment, or None when it is not known."""
        with self.lock:
            rows = self.levels
            if not rows or now < rows[0][0] - FRAME or now > rows[-1][0] + 2 * FRAME:
                return None
            n = int(round((now - rows[0][0]) / FRAME))
            row = rows[max(0, min(len(rows) - 1, n))]
        names = ORDER.get(min(8, len(row[1])))
        return dict(zip(names, row[1])) if names else None

    def halt(self):
        event = getattr(self, "stopped", None)
        if event is not None:
            event.set()
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        thread, self.thread = self.thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(3)

    def stop(self):
        self.halt()
        with self.lock:
            self.levels = []


def decoder():
    """The sound decoder's path here, or ''."""
    from ..subsync import soundref
    found = soundref.tool()
    if found:
        return found
    return next((p for p in OWN if os.path.isfile(p) and os.access(p, os.X_OK)), "")


# ------------------------------------------------------------------ the picture
def _pq(code):
    from .. import hdr_meta
    return hdr_meta.pq_nits(code, 8)


def nits(code, kind):
    """An 8-bit code of the captured frame in nits, for PQ, HLG and SDR (100 nits white)."""
    e = max(0.0, min(255.0, float(code))) / 255.0
    if kind == "pq":
        return _pq(code)
    if kind == "hlg":
        import math
        light = e * e / 3.0 if e <= .5 else (math.exp((e - .55991073) / .17883277) + .28466892) / 12.0
        return 1000.0 * light ** 1.2
    return 100.0 * e ** 2.4


TO_XYZ = {"2020": ((.6370, .1446, .1689), (.2627, .6780, .0593), (0.0, .0281, 1.0610)),
          "709": ((.4124, .3576, .1805), (.2126, .7152, .0722), (.0193, .1192, .9505))}


def chroma(rgb, gamut):
    """x, y on the CIE diagram of a linear colour."""
    x, y, z = (sum(k * c for k, c in zip(row, rgb)) for row in TO_XYZ[gamut])
    total = x + y + z
    return (x / total, y / total) if total > 1e-6 else (.3127, .3290)


def measure(data, kind):
    """{'max', 'avg'} in nits and 'xy' of a captured BGRA frame."""
    b, g, r = data[0::4], data[1::4], data[2::4]
    n = len(b)
    if not n:
        return None
    top = sorted(map(max, r, g, b))
    mean = [sum(c) / float(n) for c in (r, g, b)]
    return {"max": nits(top[min(n - 1, int(n * .998))], kind), "avg": nits(sum(top) / float(n), kind), "code": top[-1],
            "xy": chroma([nits(c, kind) for c in mean], "709" if kind == "sdr" else "2020")}


class Picture(object):
    def __init__(self):
        self.capture = None
        self.ok = False                 # a frame with a picture in it has come: this box can be measured
        self.blank = 0
        self.last = None
        self.second = []                # the samples since the graph's last step

    def sample(self, kind):
        if self.blank > 40:
            return None                 # nothing comes on this system (the video has its own plane)
        import xbmc
        if self.capture is None:
            self.capture = xbmc.RenderCapture()
        self.capture.capture(128, 72)
        data = self.capture.getImage(400)
        got = measure(data, kind) if data and self.capture.getImageFormat() == "BGRA" else None
        if got is None or (got["code"] <= 8 and not self.ok):
            self.blank += 1
            return None
        self.ok, self.blank, self.last = True, 0, got
        self.second.append(got)
        return got

    def step(self):
        """The brightest and the middle of what was seen since the last call."""
        seen, self.second = self.second, []
        if not seen:
            return self.last
        return {"max": max(s["max"] for s in seen), "avg": sum(s["avg"] for s in seen) / len(seen), "xy": seen[-1]["xy"]}

