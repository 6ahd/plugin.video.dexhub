# -*- coding: utf-8 -*-
"""v5.10.675: an outside commentator for a live channel, as Dex Hub TV has it.

Kodi plays one stream, so the commentator's sound (a radio: Icecast MP3/AAC, an HLS sound, or
another channel's sound) is woven into the channel's own MPEG-TS stream as one more audio
track, first in the channel's programme map. Kodi then shows two tracks, the commentator and
the channel's own sound. The commentator's frames get times on the picture's clock, plus the
delay the viewer set: positive holds the commentator back (TV pictures are behind the radio),
negative brings it forward (the picture is held once by the controller, see commentary.py).

The server runs in the service (service.py). It answers from sockets and its own threads and
calls nothing of Kodi's while it answers, so Kodi's look-up of the address when the channel
stops is answered at once (the 2-minute stop of 21-22 Dec 2026, youtube_lists.py).

A channel plays as http://127.0.0.1:<port>/comm/<sid>.ts; <sid>.json in FOLDER holds the
channel's address, the commentator's and the delay. The file is read again while it plays, so
a new delay or another commentator applies without stopping the channel.
"""
import json
import os
import re
import socket
import struct
import threading
import time
import zlib
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin
from urllib.request import Request, urlopen

HOST = '127.0.0.1'
WINDOW_ID = 10000
PROP_PORT = 'dexhub.commentary.port'
FOLDER = 'special://temp/dexhub_commentary/'
UA = 'Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'
_PATH = re.compile(r'^/comm/([A-Za-z0-9_-]{4,40})\.ts$')

TS = 188
CLOCK = 90000
WRAP = 1 << 33
AUDIO_PID = 0x1FC1             # the commentator's track (a PID a channel seldom uses)
LEAD = int(0.25 * CLOCK)       # a frame goes out this far ahead of the picture it plays with
LATE = int(2.0 * CLOCK)        # frames later than this: the commentator stalled, its clock moves on
MAX_DELAY_MS = 180000
MAX_HELD = 96 * 1024 * 1024    # the channel's bytes held (a pause, a negative delay)
MAX_HOLD_MS = 30000            # a commentator behind the picture: the picture is held at most this
RETRY = 3.0                    # seconds before a dropped commentator is opened again

_server = None
_folder = ''
_live = {}                     # sid -> the Mux playing it (one per address: Kodi opens it again)
_lock = threading.Lock()


def _log(text):
    try:
        import xbmc
        xbmc.log('[DexHub] commentary: %s' % text, xbmc.LOGINFO)
    except Exception:
        pass


def diff(a, b):
    """a - b on the 33-bit clock."""
    return ((a - b + (WRAP >> 1)) % WRAP) - (WRAP >> 1)


# ------------------------------------------------------------------ CRC and TS writing
def crc32_mpeg(data):
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
    return crc


def pts_bytes(pts, marker=0x21):
    pts %= WRAP
    return bytes((marker | ((pts >> 29) & 0x0E), (pts >> 22) & 0xFF, ((pts >> 14) & 0xFE) | 1,
                  (pts >> 7) & 0xFF, ((pts << 1) & 0xFE) | 1))


def payload_of(p):
    """A TS packet's payload, after its adaptation field ('' when it has none)."""
    afc = (p[3] >> 4) & 3
    off = 4
    if afc & 2:
        off += 1 + p[4]
    if not afc & 1 or off >= TS:
        return b''
    return p[off:]


def read_pts(b):
    return (((b[0] >> 1) & 7) << 30) | (b[1] << 22) | ((b[2] >> 1) << 15) | (b[3] << 7) | (b[4] >> 1)


def packetize(pid, payload, counter, start=True):
    """TS packets of one PES (or section) on pid; returns (bytes, next continuity counter)."""
    out = bytearray()
    pos = 0
    first = True
    while pos < len(payload) or first:
        chunk = payload[pos:pos + 184]
        head = bytes((0x47, ((0x40 if (first and start) else 0) | (pid >> 8)) & 0x5F, pid & 0xFF))
        if len(chunk) < 184:
            fill = 184 - len(chunk)
            if fill == 1:
                adapt = b'\x00'
            else:
                adapt = bytes((fill - 1, 0x00)) + b'\xff' * (fill - 2)
            out += head + bytes((0x30 | counter,)) + adapt + chunk
        else:
            out += head + bytes((0x10 | counter,)) + chunk
        counter = (counter + 1) & 0x0F
        pos += len(chunk)
        first = False
    return bytes(out), counter


# ------------------------------------------------------------------ audio frames
_ADTS_RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)
_MP3_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
_MP3_KBPS = {
    (3, 1): (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    (3, 2): (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    (3, 3): (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    (2, 1): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    (2, 2): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    (2, 3): (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
}


def frame_at(buf, i):
    """(kind, length, ticks of 90 kHz) of the audio frame at buf[i], or None."""
    if i + 7 > len(buf) or buf[i] != 0xFF:
        return None
    b1 = buf[i + 1]
    if (b1 & 0xF6) == 0xF0:                                   # ADTS (AAC), layer 0
        rate_i = (buf[i + 2] >> 2) & 0x0F
        if rate_i >= len(_ADTS_RATES):
            return None
        length = ((buf[i + 3] & 0x03) << 11) | (buf[i + 4] << 3) | (buf[i + 5] >> 5)
        if length < 7:
            return None
        blocks = (buf[i + 6] & 0x03) + 1
        return 'aac', length, 1024 * blocks * CLOCK // _ADTS_RATES[rate_i]
    if (b1 & 0xE0) == 0xE0:                                   # MPEG audio (MP3 / MP2)
        version = (b1 >> 3) & 3
        layer = (b1 >> 1) & 3
        if version == 1 or layer == 0:
            return None
        b2 = buf[i + 2]
        rate_i = (b2 >> 2) & 3
        kbps_i = b2 >> 4
        if rate_i == 3 or kbps_i in (0, 15):
            return None
        rate = _MP3_RATES[version][rate_i]
        kbps = _MP3_KBPS[(3 if version == 3 else 2, layer)][kbps_i]
        pad = (b2 >> 1) & 1
        if layer == 3:                                        # layer I
            length = (12 * kbps * 1000 // rate + pad) * 4
            samples = 384
        elif layer == 2 or version == 3:                      # layer II, or layer III of MPEG-1
            length = 144 * kbps * 1000 // rate + pad
            samples = 1152
        else:                                                 # layer III of MPEG-2 / 2.5
            length = 72 * kbps * 1000 // rate + pad
            samples = 576
        if length < 4:
            return None
        return ('mp3' if version == 3 else 'mp3lsf'), length, samples * CLOCK // rate
    return None


class FrameCutter(object):
    """Raw sound bytes in, whole frames out; skips ID3 tags and stray bytes."""

    def __init__(self):
        self.buf = bytearray()
        self.kind = ''

    def feed(self, data):
        self.buf += data
        out = []
        i = 0
        buf = self.buf
        while i + 10 <= len(buf):
            if buf[i:i + 3] == b'ID3':
                size = ((buf[i + 6] & 0x7F) << 21) | ((buf[i + 7] & 0x7F) << 14) | ((buf[i + 8] & 0x7F) << 7) | (buf[i + 9] & 0x7F)
                if i + 10 + size > len(buf):
                    break
                i += 10 + size
                continue
            found = frame_at(buf, i)
            if found is None:
                i += 1
                continue
            kind, length, ticks = found
            if i + length > len(buf):
                break
            # a real frame is followed by another (or the buffer's end): stray 0xFF bytes are not
            nxt = i + length
            if nxt + 2 <= len(buf) and frame_at(buf, nxt) is None and buf[nxt:nxt + 3] != b'ID3':
                i += 1
                continue
            if not self.kind:
                self.kind = kind
            if kind == self.kind:
                out.append((bytes(buf[i:nxt]), ticks))
            i = nxt
        del self.buf[:i]
        if len(self.buf) > 1 << 20:
            del self.buf[:-4096]
        return out


class TsAudio(object):
    """The first audio track of an MPEG-TS stream (a channel used as commentator, an HLS part)."""

    def __init__(self):
        self.pmt = -1
        self.pid = -1
        self.rest = b''
        self.pes = bytearray()

    def feed(self, data):
        data = self.rest + data
        out = bytearray()
        n = len(data) - len(data) % TS
        for i in range(0, n, TS):
            p = data[i:i + TS]
            if p[0] != 0x47:
                continue
            pid = ((p[1] & 0x1F) << 8) | p[2]
            afc = (p[3] >> 4) & 3
            off = 4
            if afc & 2:
                off += 1 + p[4]
            if not afc & 1 or off >= TS:
                continue
            body = p[off:]
            if pid == 0 and p[1] & 0x40:
                sec = body[1 + body[0]:]
                if len(sec) > 12:
                    self.pmt = ((sec[10] & 0x1F) << 8) | sec[11]
            elif pid == self.pmt and p[1] & 0x40 and self.pid < 0:
                sec = body[1 + body[0]:]
                end = 3 + (((sec[1] & 0x0F) << 8) | sec[2]) - 4
                j = 12 + (((sec[10] & 0x0F) << 8) | sec[11])
                while j + 5 <= min(end, len(sec)):
                    st = sec[j]
                    epid = ((sec[j + 1] & 0x1F) << 8) | sec[j + 2]
                    if st in (0x03, 0x04, 0x0F):
                        self.pid = epid
                        break
                    j += 5 + (((sec[j + 3] & 0x0F) << 8) | sec[j + 4])
            elif pid == self.pid:
                if p[1] & 0x40:
                    out += self._payload()
                    self.pes = bytearray(body)
                else:
                    self.pes += body
        self.rest = data[n:]
        return bytes(out)

    def _payload(self):
        pes = self.pes
        if len(pes) < 9 or pes[:3] != b'\x00\x00\x01':
            return b''
        return bytes(pes[9 + pes[8]:])


# ------------------------------------------------------------------ readers
def _open(url, headers, timeout=12):
    hdrs = {'User-Agent': UA, 'Icy-MetaData': '0'}
    hdrs.update(headers or {})
    return urlopen(Request(url, headers=hdrs), timeout=timeout)


def split_url(url):
    """(address, headers) of a Kodi address with headers after '|'."""
    from urllib.parse import parse_qsl
    plain, _sep, given = str(url or '').partition('|')
    return plain, dict(parse_qsl(given)) if given else {}


def _hls_parts(text, base, sound=False):
    """(parts of a media list as (number, address)), or the list to read instead: a list of
    variants gives its first variant, or for a sound (sound=True) its audio list when it names one."""
    parts, seq, audio, variant, want = [], 0, '', '', False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('#EXT-X-MEDIA-SEQUENCE:'):
            try:
                seq = int(line.split(':', 1)[1])
            except ValueError:
                pass
        elif line.startswith('#EXT-X-MEDIA:') and 'TYPE=AUDIO' in line:
            m = re.search(r'URI="([^"]+)"', line)
            if m and not audio:
                audio = urljoin(base, m.group(1))
        elif line.startswith('#EXT-X-STREAM-INF'):
            want = True
        elif line and not line.startswith('#'):
            if want:
                variant = variant or urljoin(base, line)
                want = False
            else:
                parts.append((seq, urljoin(base, line)))
                seq += 1
    if parts:
        return parts, ''
    return parts, ((audio or variant) if sound else (variant or audio))


def read_stream(url, headers, sink, alive, sound=False):
    """Bytes of a live address into sink() until alive() is False: a plain stream, or an HLS
    list read part after part (its parts joined as one stream)."""
    with _open(url, headers) as answer:
        kind = (answer.headers.get('Content-Type') or '').lower()
        first = (getattr(answer, 'read1', None) or answer.read)(4096)
        if b'#EXTM3U' in first[:16] or 'mpegurl' in kind:
            text = (first + answer.read()).decode('utf-8', 'replace')
            final = answer.geturl()
        else:
            sink(first)
            # read1: what has come so far (read() waits for the whole 32 KB: a 32 kbps radio came in
            # 8 s bursts, late for its picture, and its clock moved on every time)
            take = getattr(answer, 'read1', None) or answer.read
            while alive():
                data = take(32768)
                if not data:
                    return
                sink(data)
            return
    # HLS: a list of variants (the first, its audio list when it names one) or a media list
    parts, media = _hls_parts(text, final, sound)
    if media:
        final = media
        with _open(final, headers) as answer:
            text = answer.read().decode('utf-8', 'replace')
        parts, _m = _hls_parts(text, final, sound)
    done = -1
    if parts:
        done = parts[-1][0] - 3                # start three parts from the live edge
    while alive():
        for seq, part in parts:
            if seq <= done or not alive():
                continue
            with _open(part, headers) as answer:
                while alive():
                    data = answer.read(65536)
                    if not data:
                        break
                    sink(data)
            done = seq
        time.sleep(1.0)
        with _open(final, headers) as answer:
            text = answer.read().decode('utf-8', 'replace')
        parts, _m = _hls_parts(text, final, sound)


# ------------------------------------------------------------------ the weaving
class Mux(object):
    def __init__(self, sid, conf, wfile):
        self.sid = sid
        self.conf = conf
        self.wfile = wfile
        self.alive = True
        self.held = deque()
        self.held_size = 0
        self.held_cond = threading.Condition()
        self.frames = deque()                  # (bytes, ticks) of the commentator, oldest first
        self.frames_lock = threading.Lock()
        self.kind = ''
        self.base = None                       # the next commentator frame's time
        self.video_pid = -1
        self.pmt_pid = -1
        self.last_pts = None                   # the picture's newest time
        self.cc = 0
        self.pmt_cache = {}
        self.delay = 0
        self.audio_url = ''
        self.audio_gen = 0
        self.conf_mtime = 0.0
        # v5.10.675: the auto match's loudness lines (bins of 50 ms on the picture's clock)
        self.chan_env = {}
        self.radio_env = {}
        self.chan_audio_pid = -1
        self.chan_audio_ok = None              # False: the channel's sound has no gain to read (AC-3, MP2)
        self.chan_pes = bytearray()
        self.chan_cutter = FrameCutter()
        self.match_nonce = ''

    # ---- the controller's file
    def _conf_path(self):
        return os.path.join(_folder, self.sid + '.json')

    def reload(self):
        try:
            mtime = os.path.getmtime(self._conf_path())
        except OSError:
            return
        if mtime == self.conf_mtime:
            return
        self.conf_mtime = mtime
        try:
            with open(self._conf_path(), 'r', encoding='utf-8') as handle:
                conf = json.load(handle)
        except (OSError, ValueError):
            return
        self.conf = conf
        delay = max(-MAX_DELAY_MS, min(MAX_DELAY_MS, int(conf.get('delay') or 0)))
        if delay != self.delay:
            if self.base is not None:
                # a new delay moves the waiting frames' times (a negative one holds the picture
                # back instead, in _take: the commentator's times stay on the sent picture's)
                step = max(0, delay) - max(0, self.delay)
                self.base = (self.base + step * CLOCK // 1000) % WRAP
            self.delay = delay
        nonce = str(conf.get('match') or '')
        if nonce and nonce != self.match_nonce:
            self.match_nonce = nonce
            threading.Thread(target=self._match, args=(nonce,), daemon=True, name='DexHubCommentaryMatch').start()
        if (conf.get('audio') or '') != self.audio_url:
            self.audio_url = conf.get('audio') or ''
            self.audio_gen += 1
            with self.frames_lock:
                self.frames.clear()
            self.base = None
            self.kind = ''
            if self.audio_url:
                threading.Thread(target=self._audio_loop, args=(self.audio_gen,), daemon=True,
                                 name='DexHubCommentaryAudio').start()

    # ---- the channel
    def _channel_loop(self):
        url, headers = split_url(self.conf.get('channel'))
        while self.alive:
            try:
                read_stream(url, headers, self._hold, lambda: self.alive)
            except Exception as exc:
                _log('channel read stopped: %s' % exc)
            if self.alive:
                time.sleep(1.0)

    def _hold(self, data):
        with self.held_cond:
            self.held.append((time.monotonic(), data))
            self.held_size += len(data)
            while self.held_size > MAX_HELD and self.held:
                self.held_size -= len(self.held.popleft()[1])
            self.held_cond.notify()

    def _take(self):
        """The channel's bytes that waited the picture's hold (a negative delay) or more."""
        hold = min(MAX_HOLD_MS, max(0, -self.delay)) / 1000.0
        with self.held_cond:
            while self.alive:
                now = time.monotonic()
                if self.held and self.held[0][0] <= now - hold:
                    break
                wait = 0.5 if not self.held else min(0.5, self.held[0][0] + hold - now)
                self.held_cond.wait(max(0.02, wait))
            if not self.alive:
                return None
            out = []
            limit = time.monotonic() - hold
            while self.held and self.held[0][0] <= limit:
                at, data = self.held.popleft()
                self.held_size -= len(data)
                out.append(data)
            return b''.join(out)

    # ---- the commentator
    def _audio_loop(self, gen):
        while self.alive and gen == self.audio_gen:
            url, headers = split_url(self.audio_url)
            cutter = FrameCutter()
            ts = TsAudio()
            state = {'ts': None}

            def sink(data):
                if state['ts'] is None:
                    state['ts'] = data[:1] == b'\x47' and len(data) > TS and data[TS:TS + 1] == b'\x47'
                if state['ts']:
                    data = ts.feed(data)
                found = cutter.feed(data)
                if found:
                    with self.frames_lock:
                        self.frames.extend(found)
                        # never more than the longest delay and a little
                        while len(self.frames) > 12000:
                            self.frames.popleft()
                    self.kind = self.kind or cutter.kind
            try:
                read_stream(url, headers, sink, lambda: self.alive and gen == self.audio_gen, sound=True)
            except Exception as exc:
                _log('commentator read stopped: %s' % exc)
            if self.alive and gen == self.audio_gen:
                time.sleep(RETRY)

    # ---- writing
    def _pmt(self, packet):
        """The channel's programme map with the commentator's track first."""
        kind = self.conf.get('kind') or self.kind or 'aac'
        key = (bytes(payload_of(packet)), kind)
        cached = self.pmt_cache.get(key)
        if cached is not None:
            return bytes(packet[:3]) + bytes((0x10 | (packet[3] & 0x0F),)) + cached
        body = payload_of(packet)
        if not body or body[0] > len(body) - 4:
            return packet
        sec = bytearray(body[1 + body[0]:])
        length = ((sec[1] & 0x0F) << 8) | sec[2]
        if 3 + length > len(sec) or 3 + length + 20 > 184:
            return packet                          # a map over more than one packet: left alone
        info_len = ((sec[10] & 0x0F) << 8) | sec[11]
        j = 12 + info_len
        end = 3 + length - 4
        while j + 5 <= end:
            st = sec[j]
            epid = ((sec[j + 1] & 0x1F) << 8) | sec[j + 2]
            if st in (0x01, 0x02, 0x1B, 0x24, 0x10, 0xEA, 0x42) and self.video_pid < 0:
                self.video_pid = epid
            elif self.chan_audio_ok is None and epid != AUDIO_PID and st in (0x03, 0x04, 0x0F, 0x11, 0x81, 0x87, 0x06):
                self.chan_audio_pid = epid
                self.chan_audio_ok = st in (0x03, 0x04, 0x0F)
            if epid == AUDIO_PID:
                return packet
            j += 5 + (((sec[j + 3] & 0x0F) << 8) | sec[j + 4])
        stream_type = {'aac': 0x0F, 'mp3': 0x03, 'mp3lsf': 0x04}.get(kind, 0x0F)
        lang = b'\x0a\x04ara\x00'
        entry = bytes((stream_type, 0xE0 | (AUDIO_PID >> 8), AUDIO_PID & 0xFF, 0xF0, len(lang))) + lang
        head = sec[:12 + info_len]
        streams = sec[12 + info_len:end]
        new = bytearray(head) + entry + streams
        new_len = len(new) - 3 + 4
        new[1] = (new[1] & 0xF0) | ((new_len >> 8) & 0x0F)
        new[2] = new_len & 0xFF
        new += struct.pack('>I', crc32_mpeg(bytes(new)))
        payload = b'\x00' + bytes(new)
        payload += b'\xff' * (184 - len(payload))
        self.pmt_cache[key] = payload
        return bytes(packet[:3]) + bytes((0x10 | (packet[3] & 0x0F),)) + payload

    def _video_time(self, packet):
        afc = (packet[3] >> 4) & 3
        off = 4
        if afc & 2:
            off += 1 + packet[4]
        if not afc & 1 or off + 14 > TS:
            return
        pes = packet[off:]
        if pes[:3] == b'\x00\x00\x01' and pes[7] & 0x80:
            self.last_pts = read_pts(pes[9:14])

    def _due(self):
        """PES of the commentator's frames that play before the picture's newest time + LEAD."""
        if self.last_pts is None or not self.kind:
            return b''
        out = bytearray()
        with self.frames_lock:
            if self.base is None:
                if not self.frames:
                    return b''
                # a radio sends seconds of what it already played when it is opened: only the last
                # second of that is kept, so the commentator starts as near live as it can
                total, keep = 0, 0
                for _data, ticks in reversed(self.frames):
                    total += ticks
                    keep += 1
                    if total >= CLOCK:
                        break
                while len(self.frames) > keep:
                    self.frames.popleft()
                self.base = (self.last_pts + max(0, self.delay) * CLOCK // 1000) % WRAP
            group, first = [], self.base
            while self.frames:
                ahead = diff(self.base, self.last_pts)
                if ahead > LEAD:
                    break
                data, ticks = self.frames.popleft()
                if ahead < -LATE:
                    # the commentator stalled and is late: its clock moves on to the picture's
                    self.base = (self.base - ahead) % WRAP
                    first = self.base
                    group = []
                if not group:
                    first = self.base
                group.append(data)
                gain = frame_gain(data)
                if gain is not None:
                    add_gain(self.radio_env, self.base, gain)
                self.base = (self.base + ticks) % WRAP
                if len(group) >= 6:
                    out += self._pes(first, group)
                    group = []
            if group:
                out += self._pes(first, group)
        return bytes(out)

    def _channel_sound(self, packet):
        body = payload_of(packet)
        if packet[1] & 0x40:
            pes = self.chan_pes
            if len(pes) > 14 and pes[:3] == b'\x00\x00\x01' and pes[7] & 0x80:
                pts = read_pts(pes[9:14])
                at = pts
                for data, ticks in self.chan_cutter.feed(bytes(pes[9 + pes[8]:])):
                    gain = frame_gain(data)
                    if gain is not None:
                        add_gain(self.chan_env, at, gain)
                    at += ticks
                if len(self.chan_env) > KEEP_S * 25:
                    edge = max(self.chan_env) - KEEP_S * 20
                    for key in [k for k in self.chan_env if k < edge]:
                        del self.chan_env[key]
                    edge = max(self.radio_env or [0]) - KEEP_S * 20
                    for key in [k for k in self.radio_env if k < edge]:
                        del self.radio_env[key]
            self.chan_pes = bytearray(body)
        else:
            self.chan_pes += body

    def _match_state(self, state):
        try:
            path = os.path.join(_folder, self.sid + '.match.json')
            with open(path + '.new', 'w', encoding='utf-8') as handle:
                json.dump(state, handle)
            os.replace(path + '.new', path)
        except OSError:
            pass

    def _match(self, nonce):
        """Three looks 5 s apart that agree within 250 ms, as Dex Hub TV asks, then the delay found."""
        found = []
        tries = 0
        self._match_state({'nonce': nonce, 'state': 'listening', 'got': 0})
        while self.alive and nonce == self.match_nonce and tries < 12 and len(found) < 3:
            time.sleep(5.0 if tries else 2.0)
            tries += 1
            if self.chan_audio_ok is False:
                self._match_state({'nonce': nonce, 'state': 'unsupported'})
                return
            delay = self.delay
            radio = dict((k, list(v)) for k, v in self.radio_env.items())
            with self.frames_lock:
                at = self.base
                waiting = list(self.frames)
            if at is not None:
                for data, ticks in waiting:          # the frames still to play, at the times they will
                    gain = frame_gain(data)
                    if gain is not None:
                        add_gain(radio, at, gain)
                    at = (at + ticks) % WRAP
            # a shift on the commentator's present times: the delay that plays it with its picture is the
            # present one plus the shift (a negative present delay already holds the picture back)
            low = (-MAX_HOLD_MS - delay) // 50
            high = (MAX_DELAY_MS - delay) // 50
            try:
                got = best_shift(dict((k, list(v)) for k, v in self.chan_env.items()), radio, low, high)
            except Exception as exc:
                _log('match failed: %s' % exc)
                got = None
            if got and got[1] > 0.15 and got[1] > got[2] * 1.25:
                found.append(delay + got[0] * 50)
                found = [d for d in found if abs(d - found[-1]) <= 250]
            self._match_state({'nonce': nonce, 'state': 'listening', 'got': len(found), 'try': tries})
        if len(found) >= 3:
            found.sort()
            self._match_state({'nonce': nonce, 'state': 'found', 'delay': int(found[len(found) // 2])})
        elif nonce == self.match_nonce:
            self._match_state({'nonce': nonce, 'state': 'failed'})

    def _pes(self, pts, frames):
        payload = b''.join(frames)
        head = b'\x00\x00\x01\xc0' + struct.pack('>H', min(0xFFFF, len(payload) + 8)) + b'\x80\x80\x05' + pts_bytes(pts)
        data, self.cc = packetize(AUDIO_PID, head + payload, self.cc)
        return data

    def run(self):
        self.reload()
        threading.Thread(target=self._channel_loop, daemon=True, name='DexHubCommentaryChannel').start()
        rest = b''
        last_conf = 0.0
        pat_pmt = -1
        try:
            while self.alive:
                chunk = self._take()
                if chunk is None:
                    break
                now = time.monotonic()
                if now - last_conf > 0.5:
                    last_conf = now
                    self.reload()
                data = rest + chunk
                # resync on the sync byte
                start = 0
                while start < len(data) and not (data[start] == 0x47 and (start + TS >= len(data) or data[start + TS] == 0x47)):
                    start += 1
                n = start + (len(data) - start) // TS * TS
                out = bytearray()
                for i in range(start, n, TS):
                    p = data[i:i + TS]
                    if p[0] != 0x47:
                        continue
                    pid = ((p[1] & 0x1F) << 8) | p[2]
                    if pid == 0 and p[1] & 0x40:
                        body = payload_of(p)
                        if body and body[0] < len(body) - 12:
                            sec = body[1 + body[0]:]
                            if len(sec) > 12:
                                pat_pmt = ((sec[10] & 0x1F) << 8) | sec[11]
                    elif pid == pat_pmt and p[1] & 0x40 and self.audio_url:
                        p = self._pmt(p)
                    elif pid == self.video_pid and p[1] & 0x40:
                        self._video_time(p)
                        out += p
                        out += self._due()
                        continue
                    elif pid == self.chan_audio_pid and self.chan_audio_ok:
                        self._channel_sound(p)
                    out += p
                rest = data[n:]
                self.wfile.write(bytes(out))
        except (OSError, ValueError):
            pass                                  # Kodi closed the stream
        finally:
            self.alive = False


# ------------------------------------------------------------------ the server
class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        return

    def _conf(self):
        found = _PATH.match(self.path.split('?', 1)[0])
        if not found or not _folder:
            return None, None
        try:
            with open(os.path.join(_folder, found.group(1) + '.json'), 'r', encoding='utf-8') as handle:
                return found.group(1), json.load(handle)
        except (OSError, ValueError):
            return None, None

    def _head(self, ok):
        self.send_response(200 if ok else 404)
        self.send_header('Content-Type', 'video/mp2t' if ok else 'text/plain')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        if not ok:
            self.send_header('Content-Length', '0')
        self.end_headers()

    def do_HEAD(self):
        sid, conf = self._conf()
        self._head(conf is not None)

    def do_GET(self):
        sid, conf = self._conf()
        self._head(conf is not None)
        if conf is None:
            return
        mux = Mux(sid, conf, self.wfile)
        with _lock:
            old = _live.get(sid)
            _live[sid] = mux
        if old is not None:
            old.alive = False                      # Kodi opened the address again: one upstream only
        try:
            mux.run()
        finally:
            with _lock:
                if _live.get(sid) is mux:
                    _live.pop(sid, None)


def start():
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
        threading.Thread(target=server.serve_forever, name='DexHubCommentary', daemon=True).start()
        _server = server
        xbmcgui.Window(WINDOW_ID).setProperty(PROP_PORT, str(port))
        xbmc.log('[DexHub] commentary served on %s:%d' % (HOST, port), xbmc.LOGINFO)
        return True
    except Exception as exc:
        _log('not served: %s' % exc)
        _server = None
        return False


def stop():
    global _server
    server, _server = _server, None
    with _lock:
        for mux in _live.values():
            mux.alive = False
        _live.clear()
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


# ------------------------------------------------------------------ auto match (v5.10.675)
# Dex Hub TV matches by listening (GCC-PHAT on decoded sound, DexCommentarySync.kt). Kodi's Python can
# decode no sound, so here each frame's loudness is read from the compressed frame itself (AAC and MP3
# store a "global gain" per frame) and the two loudness lines are slid against each other: the stadium,
# the goals, the pauses rise and fall together when the commentator follows the same match.
BIN = CLOCK // 20                      # 50 ms
WINDOW_S = 20                          # the channel's last 20 s are looked for in the commentator's
KEEP_S = 240


class _Bits(object):
    def __init__(self, data, pos=0):
        self.data, self.pos = data, pos * 8

    def read(self, n):
        value = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]
            value = (value << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return value


def frame_gain(frame):
    """The frame's global gain (a loudness step, about 1.5 dB) or None (MP2, AC-3, an odd element)."""
    try:
        b1 = frame[1]
        if (b1 & 0xF6) == 0xF0:                                     # ADTS AAC
            start = 7 if b1 & 1 else 9
            bits = _Bits(frame, start)
            element = bits.read(3)
            if element in (0, 3):                                   # SCE, LFE
                bits.read(4)
                return bits.read(8)
            if element == 1:                                        # CPE
                bits.read(4)
                if bits.read(1):                                    # common window: its ics_info first
                    bits.read(1)
                    sequence = bits.read(2)
                    bits.read(1)
                    if sequence == 2:
                        max_sfb = bits.read(4)
                        grouping = bits.read(7)
                        groups = 1 + bin(grouping ^ 0x7F).count('1')
                    else:
                        max_sfb = bits.read(6)
                        if bits.read(1):
                            return None                             # prediction (AAC Main)
                        groups = 1
                    if bits.read(2) == 1:
                        bits.read(groups * max_sfb)
                return bits.read(8)
            return None
        if (b1 & 0xE0) == 0xE0 and ((b1 >> 1) & 3) == 1:            # MPEG audio layer III
            version = (b1 >> 3) & 3
            mono = (frame[3] >> 6) == 3
            bits = _Bits(frame, 4 if b1 & 1 else 6)
            if version == 3:
                bits.read(9)
                bits.read(5 if mono else 3)
                bits.read(4 if mono else 8)
            else:
                bits.read(8)
                bits.read(1 if mono else 2)
            bits.read(12)
            bits.read(9)
            return bits.read(8)
    except IndexError:
        return None
    return None


def add_gain(env, at, gain):
    """A frame's gain into its 50 ms bin (frames of 21-46 ms: a bin holds one, two or none)."""
    cell = env.get(at // BIN)
    if cell is None:
        env[at // BIN] = [gain, 1]
    else:
        cell[0] += gain
        cell[1] += 1


def _shape(values):
    """A loudness line made comparable: gaps filled from their neighbours, the slow level (2 s)
    taken away, mean 0 and spread 1. None when it has too little sound."""
    known = [i for i, v in enumerate(values) if v is not None]
    if len(known) < 100:
        return None
    line = [0.0] * len(values)
    for a, b in zip(known, known[1:] + [None]):
        line[a] = float(values[a])
        if b is not None and b - a > 1:
            for k in range(a + 1, b):
                line[k] = values[a] + (values[b] - values[a]) * (k - a) / float(b - a)
    for k in range(0, known[0]):
        line[k] = float(values[known[0]])
    for k in range(known[-1] + 1, len(values)):
        line[k] = float(values[known[-1]])
    half = 20
    prefix = [0.0]
    for x in line:
        prefix.append(prefix[-1] + x)
    out = []
    for i in range(len(line)):
        lo, hi = max(0, i - half), min(len(line), i + half + 1)
        out.append(line[i] - (prefix[hi] - prefix[lo]) / (hi - lo))
    spread = (sum(x * x for x in out) / len(out)) ** 0.5 or 1.0
    return [x / spread for x in out]


def best_shift(channel, radio, low, high):
    """channel, radio: {bin: gain} on the picture's clock (bins of 50 ms), the radio's by the times its
    frames are (or will be) played with. Returns (shift in bins, score, runner-up) where moving every
    radio time by +shift makes it play with the matching picture, or None."""
    if not channel or not radio:
        return None
    top = max(channel)
    first = top - WINDOW_S * 20
    def mean(cell):
        return None if cell is None else cell[0] / float(cell[1])
    c = _shape([mean(channel.get(i)) for i in range(first, top + 1)])
    if c is None:
        return None
    lo_r = min(radio)
    r_line = _shape([mean(radio.get(i)) for i in range(lo_r, max(radio) + 1)])
    if r_line is None:
        return None
    scores = []
    for shift in range(low, high + 1):
        # radio bin j moved by shift plays at j + shift: the channel's bin i matches radio bin i - shift
        start = first - shift - lo_r
        if start < 0 or start + len(c) > len(r_line):
            scores.append((shift, None))
            continue
        seg = r_line[start:start + len(c)]
        scores.append((shift, sum(a * b for a, b in zip(c, seg)) / len(c)))
    good = [(s, v) for s, v in scores if v is not None]
    if not good:
        return None
    shift, value = max(good, key=lambda x: x[1])
    runner = max([v for s, v in good if abs(s - shift) > 20] or [0.0])
    return shift, value, runner
