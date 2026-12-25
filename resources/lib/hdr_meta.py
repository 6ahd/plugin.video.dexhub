# -*- coding: utf-8 -*-
"""The picture's own HDR metadata, from CB1's Player.Process(video.sidedata) (v5.10.676).

LibreELEC × CB1 publishes the original metadata of the frame on screen as JSON with
base64 values (its docs/cb1/KODI-INFORMATION.md): ``dovi.config`` (the 24-byte decoder
configuration record), ``dovi.rpu`` (the escaped HEVC NAL 62), ``mdcv`` (mastering
display, 24 bytes), ``cll`` (content light, 4 bytes) and ``hdr10plus`` (an ST 2094-40
T.35 record). Read here without Kodi, so it is tested outside it:

  mastering   the mastering display's darkest and brightest (nits) and its colours
  cll         MaxCLL and MaxFALL (nits)
  frame       the scene's brightness now: Dolby Vision L1 (min / max / average) or
              HDR10+ (MaxSCL and the average MaxRGB)
  dovi        profile, level and whether an enhancement layer rides along

A part that does not read cleanly is left out; nothing is guessed.

CoreELEC 22 publishes the same label from its Amlogic player (the format CB1 follows), with two plain keys:
``structure`` (st-dl / dt-dl: a dual-layer Dolby Vision stream, its enhancement layer in the same track or a
second one) and ``flags`` (a JSON array: converted, rpu-removed, hdr10plus-removed, l5-zeroed).
"""
import base64
import json

# SMPTE ST 2084 (PQ)
_M1, _M2 = 2610.0 / 16384, 2523.0 / 4096 * 128
_C1, _C2, _C3 = 3424.0 / 4096, 2413.0 / 4096 * 32, 2392.0 / 4096 * 32


def pq_nits(code, bits=12):
    """A PQ code value (12 bits in Dolby Vision's metadata) in nits."""
    e = max(0.0, min(1.0, float(code) / ((1 << bits) - 1)))
    p = e ** (1.0 / _M2)
    return 10000.0 * (max(p - _C1, 0.0) / (_C2 - _C3 * p)) ** (1.0 / _M1)


class Bits(object):
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def left(self):
        return len(self.data) * 8 - self.pos

    def u(self, n):
        if n > self.left():
            raise ValueError('out of data')
        value = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]
            value = (value << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return value

    def ue(self):
        zeros = 0
        while self.u(1) == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError('bad exp-golomb')
        return (1 << zeros) - 1 + (self.u(zeros) if zeros else 0)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k & 1 else -(k // 2)

    def align(self):
        while self.pos & 7:
            self.u(1)

    def skip(self, n):
        if n > self.left():
            raise ValueError('out of data')
        self.pos += n


def unescape(nal):
    """The NAL's payload without its emulation prevention bytes (00 00 03)."""
    out = bytearray()
    zeros = 0
    for byte in bytearray(nal):
        if zeros >= 2 and byte == 3:
            zeros = 0
            continue
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def dovi_l1(nal):
    """Dolby Vision's L1 of this frame from an HEVC RPU NAL (type 62):
    {'min', 'max', 'avg', 'src_min', 'src_max'} in nits, or None."""
    try:
        return _dovi_l1(nal)
    except (ValueError, IndexError):
        return None


def _dovi_l1(nal):
    data = unescape(nal)
    if len(data) > 2 and data[0] == 0x7C and data[1] == 0x01:
        data = data[2:]                               # the NAL header
    if not data or data[0] != 0x19:
        return None                                   # rpu_nal_prefix
    b = Bits(data[1:])
    if b.u(6) != 2:                                   # rpu_type
        return None
    rpu_format = b.u(11)
    b.u(4)                                            # vdr_rpu_profile
    b.u(4)                                            # vdr_rpu_level
    coef_type, denom, bl_bits, el_bits, residual = 0, 0, 10, 10, False
    if b.u(1):                                        # vdr_seq_info_present_flag
        b.u(1)                                        # chroma_resampling_explicit_filter_flag
        coef_type = b.u(2)
        if coef_type == 0:
            denom = b.ue()
        b.u(2)                                        # vdr_rpu_normalized_idc
        b.u(1)                                        # bl_video_full_range_flag
        if rpu_format & 0x700 == 0:
            bl_bits = b.ue() + 8
            el_bits = b.ue() + 8
            b.ue()                                    # vdr_bit_depth_minus8
            b.u(1)                                    # spatial_resampling_filter_flag
            b.u(3)                                    # reserved_zero_3bits
            b.u(1)                                    # el_spatial_resampling_filter_flag
            residual = not b.u(1)                     # disable_residual_flag
    if coef_type != 0 or denom > 32:
        return None                                   # float coefficients: not read here
    dm_present = b.u(1)
    if b.u(1):                                        # use_prev_vdr_rpu_flag
        b.ue()
        pivots = None
    else:
        b.ue()                                        # vdr_rpu_id
        b.ue()                                        # mapping_color_space
        b.ue()                                        # mapping_chroma_format_idc
        pivots = []
        for _cmp in range(3):
            count = b.ue() + 2
            if count > 9:
                return None
            for _ in range(count):
                b.u(bl_bits)
            pivots.append(count)
        nlq = None
        if rpu_format & 0x700 == 0 and residual:
            nlq = b.u(3)                              # nlq_method_idc
        b.ue()                                        # num_x_partitions_minus1
        b.ue()                                        # num_y_partitions_minus1
        for count in pivots:
            for _piece in range(count - 1):
                idc = b.ue()
                if idc == 0:                          # polynomial
                    order = b.ue() + 1
                    if order == 1 and b.u(1):         # linear_interp_flag
                        return None
                    if order > 3:
                        return None
                    for _ in range(order + 1):
                        b.se()
                        b.u(denom)
                elif idc == 1:                        # MMR
                    order = b.u(2) + 1
                    if order > 3:
                        return None
                    b.se()
                    b.u(denom)
                    for _ in range(order * 7):
                        b.se()
                        b.u(denom)
                else:
                    return None
        if nlq is not None:
            for _cmp in range(3):
                b.u(el_bits)                          # nlq_offset
                b.ue()
                b.u(denom)                            # vdr_in_max
                if nlq == 0:                          # linear dead zone
                    b.ue()
                    b.u(denom)
                    b.ue()
                    b.u(denom)
    if not dm_present:
        return None
    b.ue()                                            # affected_dm_metadata_id
    b.ue()                                            # current_dm_metadata_id
    b.ue()                                            # scene_refresh_flag
    b.skip(9 * 16 + 3 * 32 + 9 * 16)                  # ycc_to_rgb, offsets, rgb_to_lms
    b.skip(16 + 16 + 16 + 32)                         # signal_eotf and its parameters
    b.skip(5 + 2 + 2 + 2)                             # bit depth, colour space, chroma, range
    src_min, src_max = b.u(12), b.u(12)
    b.u(10)                                           # source_diagonal
    blocks = b.ue()
    if blocks > 32:
        return None
    if blocks:
        b.align()
    out = None
    for _ in range(blocks):
        length = b.ue()
        level = b.u(8)
        start = b.pos
        if level == 1 and length >= 5:
            lo, hi, avg = b.u(12), b.u(12), b.u(12)
            if not lo <= avg <= hi:
                return None
            out = {'min': pq_nits(lo), 'max': pq_nits(hi), 'avg': pq_nits(avg)}
        b.pos = start
        b.skip(length * 8)
    if out is None or src_max < src_min:
        return None
    out['src_min'], out['src_max'] = pq_nits(src_min), pq_nits(src_max)
    return out


def hdr10plus(record):
    """HDR10+ of this frame (ST 2094-40, one window): {'maxscl', 'avg', 'target'} in nits."""
    data = bytes(record)
    if data[:1] == b'\xb5':
        data = data[5:]                               # country, provider and its code
    b = Bits(data)
    if b.u(8) != 4:                                   # application_identifier
        return None
    b.u(8)                                            # application_version
    if b.u(2) != 1:                                   # num_windows
        return None
    target = b.u(27)
    if b.u(1):                                        # targeted display's actual peak
        rows, cols = b.u(5), b.u(5)
        b.skip(rows * cols * 4)
    maxscl = [b.u(17) for _ in range(3)]
    avg = b.u(17)
    return {'maxscl': max(maxscl) / 10.0, 'avg': avg / 10.0, 'target': float(target)}


def mastering(record):
    """The mastering display: {'min', 'max'} nits and 'gamut' (BT.2020, P3, BT.709, '')."""
    data = bytes(record)
    if len(data) < 24:
        return None
    u16 = [int.from_bytes(data[i:i + 2], 'big') for i in range(0, 16, 2)]
    hi = int.from_bytes(data[16:20], 'big') / 10000.0
    lo = int.from_bytes(data[20:24], 'big') / 10000.0
    # SEI order: green, blue, red; the red primary names the gamut
    rx, ry = u16[4] * 0.00002, u16[5] * 0.00002
    gamut = ''
    for name, x, y in (('BT.2020', 0.708, 0.292), ('P3', 0.680, 0.320), ('BT.709', 0.640, 0.330)):
        if abs(rx - x) < 0.006 and abs(ry - y) < 0.006:
            gamut = name
    if not 0 < hi <= 10000 or lo > hi:
        return None
    return {'min': lo, 'max': hi, 'gamut': gamut}


def cll(record):
    data = bytes(record)
    if len(data) < 4:
        return None
    return {'maxcll': int.from_bytes(data[0:2], 'big'), 'maxfall': int.from_bytes(data[2:4], 'big')}


def dovi_config(record):
    data = bytes(record)
    if len(data) < 5:
        return None
    word = int.from_bytes(data[2:4], 'big')
    return {'profile': word >> 9, 'level': (word >> 3) & 0x3F, 'rpu': bool(word & 4),
            'el': bool(word & 2), 'bl': bool(word & 1), 'compat': data[4] >> 4}


def _sections(label):
    text = (label or '').strip()
    if not text:
        return {}
    try:
        if not text.startswith('{'):
            text = base64.b64decode(text).decode('utf-8')
        data = json.loads(text)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def read(label):
    """All that this frame's sidedata says (see the module's text)."""
    out = {}
    for key, value in _sections(label).items():
        # CoreELEC 22 (the same label, its Amlogic player): two plain keys beside the base64 ones
        if key == 'structure':
            if value in ('st-dl', 'dt-dl'):
                out['dual'] = value                   # dual layer: the enhancement layer in this track or a second one
            continue
        if key == 'flags':
            words = value if isinstance(value, list) else str(value or '').split()
            out['flags'] = [str(w) for w in words if w]
            continue
        try:
            raw = base64.b64decode(value) if isinstance(value, str) else b''
        except Exception:
            continue
        if not raw:
            continue
        try:
            if key == 'mdcv':
                part = mastering(raw)
                if part:
                    out['mastering'] = part
            elif key == 'cll':
                part = cll(raw)
                if part and (part['maxcll'] or part['maxfall']):
                    out['cll'] = part
            elif key == 'dovi.config':
                part = dovi_config(raw)
                if part:
                    out['dovi'] = part
            elif key == 'dovi.rpu':
                part = dovi_l1(raw)
                if part:
                    out['frame'] = dict(part, kind='dv')
            elif key == 'hdr10plus' and 'frame' not in out:
                part = hdr10plus(raw)
                if part:
                    out['frame'] = {'max': part['maxscl'], 'avg': part['avg'], 'kind': 'hdr10plus',
                                    'target': part['target']}
        except (ValueError, IndexError):
            continue
    return out
