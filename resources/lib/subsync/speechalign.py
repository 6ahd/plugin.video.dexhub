# -*- coding: utf-8 -*-
"""A subtitle's timing against where people speak in the film (Dex Hub 5.10.597).

soundref.py gives bit masks of speech (50 ms frames) for a few pieces of the
film. The subtitle's lines become one long mask on the same frames; sliding
it over the pieces, the right timing is the one where the most subtitle time
falls on speech. Python's big integers do the sliding: one AND and one
bit count a piece and a position, so every offset of three minutes either
way, for the seven frame-rate differences, is a fraction of a second.

The decision is as careful as the one on a subtitle reference: the best
timing must stand clearly above the film's speech density and above the best
alternative more than a second and a half away, and it must beat the
subtitle's own timing by a margin; otherwise the subtitle stays as it is.

v5.10.669, line starts: a line shows when someone begins to speak, so the lines that
follow a pause are also laid over the moments speech begins in the pieces. Time on
speech is a broad measure (in a talkative film many timings cover speech about as
well); a start on a start is a sharp one. The count is judged against the same lines
moved a little either way in the same scenes, so busy dialogue does not flatter it.
It settles what the time on speech leaves open: a timing it backs strongly is taken
though its lead was thin, a rival it backs while the first choice has none takes its
place, and a long move or a speed change with no start behind it is not applied.
"""
import math

from .dexalign import SCALES

MAX_OFFSET_MS = 180000
RIVAL_MS = 1500
NOOP_MS = 300


def _mask(intervals, scale, frame_ms):
    bits = 0
    for a, b in intervals:
        x = int(round(a * scale / frame_ms))
        y = int(round(b * scale / frame_ms))
        if y > x >= 0:
            bits |= ((1 << (y - x)) - 1) << x
    return bits


try:
    _ones = int.bit_count                       # Python 3.10+
except AttributeError:                          # pragma: no cover
    def _ones(x):
        return bin(x).count('1')


def _windows(mask, pieces, R):
    """Each piece's part of the subtitle mask, R frames either side, cut once."""
    out = []
    for start, n, speech in pieces:
        a = start - R
        width = n + 2 * R
        part = (mask >> a) if a >= 0 else (mask << -a)
        out.append((part & ((1 << width) - 1), n, speech, _ones(speech) / float(n or 1)))
    return out


def _score(windows, R, off):
    """(excess, subtitle frames on speech, subtitle frames) with the subtitle moved by off
    frames. excess: the frames on speech beyond what chance gives in each piece (its
    speech density), so a timing that pushes the subtitle out of the pieces or onto
    the busiest one does not win by percentage alone."""
    hit = tot = 0
    excess = 0.0
    for part, n, speech, density in windows:
        seg = (part >> (R - off)) & ((1 << n) - 1)
        if seg:
            t = _ones(seg)
            h = _ones(seg & speech)
            tot += t
            hit += h
            excess += h - density * t
    return excess, hit, tot


# ── v5.10.669: line starts on the moments speech begins ──
START_PAUSE_MS = 300        # a line is a start when the line before it ended this long ago
START_LEAD = 4              # frames a line may show before the voice (200 ms)
START_LAG = 3               # and after it (150 ms: the detector hears a voice a little late)
START_STEP = 4              # the other placements a start count is judged against: 200 ms apart,
START_SPAN = 60             # 60 either side (12 s), the nearest second left out
START_MIN = 14              # starts inside the pieces before they have a say
# How sure the starts are is a count of zeros: s = 8 is one chance in 10^8 that so many starts
# fall on a voice starting by luck. The search tries some 50 000 timings (every 100 ms of three
# minutes either way, at seven speeds), so luck alone reaches s = 5 to 6; a film's own subtitle
# usually stands at 10 to 30.
S_SURE = 8.0                # the starts settle a timing
S_GAP = 2.0                 # this far above the next timing they like
S_LEAD = 1.5                # what one timing's starts must have over another's
S_NONE = 1.0                # no start behind a timing
Z_LOCAL = 3.0               # and above the same lines moved a little, in standard deviations
START_VETO_MS = 3000        # a move this long (or a speed change) needs a start behind it
# One timing for the whole film means its starts hold in every piece listened to. Pieces where
# they do not are a subtitle of another cut (a scene less, an ad break more): the lines after the
# cut are off by its length. Such a timing is not settled by the starts; the pieces are asked one
# by one instead (align_pieces).
PLAIN_NEAR_MS = 4000        # a plain timing this near a speed-changed one is the same claim without the change
PLAIN_LEAD = 3.0            # what a speed change's starts must have over it
REST_SURE = 6.0             # the pieces the one offset does not hold in settle a second one together
PIECE_STARTS = 5            # starts and voice starts a piece needs to have a say
PIECE_AGREE = 1.3           # a piece's starts are behind the timing (one chance in 20)
PIECE_HOLDS = 2.0           # and clearly so (one in 100): a piece under this is asked again with the rest
PIECE_NONE = 0.5            # a piece's starts are what luck gives
S_PIECE = 4.5               # a piece's own starts settle its own timing
S_PIECE_ALONE = 6.5         # and alone, with no neighbour that agrees
START_VETO_MIN = START_MIN  # when enough starts were there to judge by


def _tail(n, p, k):
    """-log10 of the chance that k or more of n starts fall on a voice starting, each with chance p."""
    if k <= 0 or n <= 0:
        return 0.0
    p = min(max(p, 1e-6), 1.0 - 1e-6)
    lp, lq = math.log(p), math.log(1.0 - p)
    total = 0.0
    for i in range(k, n + 1):
        total += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq)
    return -math.log10(max(total, 1e-300))


def _start_mask(intervals, scale, frame_ms):
    """One bit a line that begins after a pause (the first of a run of lines)."""
    bits = 0
    last_end = None
    for a, b in sorted(intervals):
        if last_end is None or a - last_end >= START_PAUSE_MS:
            x = int(round(a * scale / frame_ms))
            if x >= 0:
                bits |= 1 << x
        last_end = b if last_end is None else max(last_end, b)
    return bits


def _onsets(sref):
    """Each piece's moments speech begins, widened to what a line start may differ by.
    Whisper gives the sentences' own starts (sref['starts']); the sound's masks give the
    frames speech rises on (soundref fills pauses under 300 ms, so a rise follows a pause)."""
    fm = sref['frame_ms']
    heard = sref.get('starts')
    out = []
    for start, n, speech in sref['pieces']:
        full = (1 << n) - 1
        if heard:
            rise = 0
            for ms in heard:
                f = int(round(ms / float(fm))) - start
                if 0 <= f < n:
                    rise |= 1 << f
        else:
            rise = speech & ~(speech << 1) & ~1         # frame 0: what came before is not known
        wide = 0
        for k in range(START_LAG + 1):
            wide |= rise << k
        for k in range(1, START_LEAD + 1):
            wide |= rise >> k
        out.append(wide & full)
    return out


def _start_windows(mask, pieces, wide, R):
    out = []
    for (start, n, _speech), w in zip(pieces, wide):
        a = start - R
        width = n + 2 * R
        part = (mask >> a) if a >= 0 else (mask << -a)
        out.append((part & ((1 << width) - 1), n, w, _ones(w) / float(n or 1)))
    return out


def _start_hits(wins, R, off):
    """(starts on a moment speech begins, starts inside the pieces, the starts chance alone puts
    there: a piece full of short exchanges gives more than a quiet one) with the subtitle moved by off."""
    hit = tot = 0
    luck = 0.0
    for part, n, wide, chance in wins:
        sh = R - off
        seg = ((part >> sh) if sh >= 0 else (part << -sh)) & ((1 << n) - 1)
        if seg:
            k = _ones(seg)
            tot += k
            luck += k * chance
            hit += _ones(seg & wide)
    return hit, tot, luck


def _start_wins(intervals, sref, scale, max_offset_ms, cache):
    fm = sref['frame_ms']
    R = int(max_offset_ms // fm) + START_STEP * START_SPAN
    if 'wide' not in cache:
        cache['wide'] = _onsets(sref)
    key = round(scale, 6)
    if key not in cache:
        cache[key] = _start_windows(_start_mask(intervals, scale, fm), sref['pieces'], cache['wide'], R)
    return cache[key], R


def start_peaks(intervals, sref, scale, max_offset_ms=MAX_OFFSET_MS, cache=None, keep=2):
    """The offsets (frames) the line starts like best at this speed: the starts on a moment speech
    begins beyond what chance gives, over every offset, the best few more than a rival apart."""
    cache = cache if cache is not None else {}
    wins, R = _start_wins(intervals, sref, scale, max_offset_ms, cache)
    fm = sref['frame_ms']
    reach = int(max_offset_ms // fm)
    scored = []
    for off in range(-reach, reach + 1, 2):
        hit, tot, luck = _start_hits(wins, R, off)
        if tot >= START_MIN:
            scored.append((hit - luck, off))
    scored.sort(reverse=True)
    taken = []
    for ex, off in scored:
        if len(taken) >= keep:
            break
        if all(abs(off - o) > RIVAL_MS // fm for o in taken):
            taken.append(off)
    return taken


def _start_centre(wins, R, off, reach):
    """A start may sit anywhere in the window a voice allows (350 ms): the middle of the
    offsets that keep the count, not the first one the search met."""
    best, at = -1, off
    for o in range(off - START_LEAD, off + START_LEAD + 1):
        if abs(o) > reach:
            continue
        v = sum(_start_hits(wins, R, o + k)[0] for k in (-1, 0, 1))
        if v > best or (v == best and abs(o - off) < abs(at - off)):
            best, at = v, o
    return at


def piece_support(intervals, sref, scale, off, max_offset_ms=MAX_OFFSET_MS, cache=None):
    """(pieces whose starts are behind this timing, pieces whose starts are only luck, pieces
    that had a say, pieces clearly behind it). A piece under music has no voice starting to judge
    by, and no say."""
    cache = cache if cache is not None else {}
    wins, R = _start_wins(intervals, sref, scale, max_offset_ms, cache)
    agree = none = judged = clear = 0
    for win in wins:
        hit, tot, _luck = _start_hits([win], R, off)
        if tot < PIECE_STARTS or _ones(win[2]) < PIECE_STARTS * (START_LEAD + START_LAG + 1) // 2:
            continue
        judged += 1
        s = _tail(tot, win[3], hit)
        if s >= PIECE_AGREE:
            agree += 1
        elif s < PIECE_NONE:
            none += 1
        if s >= PIECE_HOLDS:
            clear += 1
    return agree, none, judged, clear


def start_support(intervals, sref, scale, off, max_offset_ms=MAX_OFFSET_MS, _cache=None):
    """{'s', 'z', 'hits', 'n'}: s, how unlikely so many line starts on a voice starting are by
    luck (zeros of the chance, _tail); z, how far they stand above the same lines moved up to
    12 s either way in the same scenes (standard deviations). Both None with too few starts."""
    fm = sref['frame_ms']
    cache = _cache if _cache is not None else {}
    wins, R = _start_wins(intervals, sref, scale, max_offset_ms, cache)
    hits, n, luck = _start_hits(wins, R, off)
    if n < START_MIN:
        return {'s': None, 'z': None, 'hits': hits, 'n': n}
    near = int(1000 // fm)
    others = []
    for k in range(-START_SPAN, START_SPAN + 1):
        d = k * START_STEP
        if abs(d) < near:
            continue
        h, t, _l = _start_hits(wins, R, off + d)
        if t >= START_MIN:
            others.append(h * n / float(t))               # as if as many starts were inside
    if len(others) < 20:
        return {'s': None, 'z': None, 'hits': hits, 'n': n}
    mean = sum(others) / len(others)
    var = sum((x - mean) ** 2 for x in others) / len(others)
    sd = max(var ** 0.5, (max(mean, 1.0) * 0.5) ** 0.5, 1.0)
    # the chance of one start: what the pieces' own voices give, or what the lines moved a
    # little got when that is more (dialogue with a beat of its own)
    chance = max(luck, mean) / float(n)
    return {'s': _tail(n, chance, hits), 'z': (hits - mean) / sd, 'hits': hits, 'n': n}


def align(intervals, sref, max_offset_ms=MAX_OFFSET_MS):
    """{'scale', 'offset_ms', 'matched', 'rival', 'identity', 'density', 'hits', 'total', 'max_move_ms'}
    matched, rival, identity: the subtitle frames on speech beyond chance, as a share of the
    subtitle frames in the pieces, at the best timing, the best alternative and the subtitle's
    own timing; density: the film's share of speech."""
    fm = sref['frame_ms']
    pieces = sref['pieces']
    res = {'scale': 1.0, 'offset_ms': 0, 'matched': 0.0, 'rival': 0.0, 'identity': 0.0,
           'density': float(sref.get('speech') or 0), 'hits': 0, 'total': len(intervals), 'max_move_ms': 0}
    if len(intervals) < 30:
        res['reason'] = 'too_few_lines'
        return res
    R = int(max_offset_ms // fm)
    base = _windows(_mask(intervals, 1.0, fm), pieces, R)
    _e, _h, own_tot = _score(base, R, 0)
    if own_tot < 200:
        res['reason'] = 'no_overlap'
        return res
    norm = float(own_tot)

    def share(excess):
        return excess / norm
    found = []                     # (excess, scale, offset frames, hits)
    by_scale = {}
    for sc in SCALES:
        wins = base if sc == 1.0 else _windows(_mask(intervals, sc, fm), pieces, R)
        by_scale[sc] = wins
        best = []
        for off in range(-R, R + 1, 2):            # every 100 ms first
            ex, hit, tot = _score(wins, R, off)
            best.append((ex, off))
        best.sort(reverse=True)
        taken = []
        for ex, off in best:
            if len(taken) >= 3:
                break
            if all(abs(off - o) > RIVAL_MS // fm for _v, o in taken):
                taken.append((ex, off))
        for ex, off in taken:                       # then to the frame
            top = (ex, off)
            for o in (off - 1, off + 1):
                if abs(o) <= R:
                    e2 = _score(wins, R, o)[0]
                    if e2 > top[0]:
                        top = (e2, o)
            found.append((top[0], sc, top[1]))
    found.sort(reverse=True)
    excess, scale, off = found[0]
    if scale != 1.0:
        # a speed change only when it clearly does better than the plain timing: a wrong
        # one drifts seconds over a long film
        plain = [f for f in found if f[1] == 1.0]
        if plain and plain[0][0] >= excess * 0.94:
            excess, scale, off = plain[0]
    probes = (intervals[0][0], intervals[len(intervals) // 2][0], intervals[-1][0])

    def moved(sc, o, sc2, o2):
        return max(abs((p * sc + o * fm) - (p * sc2 + o2 * fm)) for p in probes)
    # v5.10.669: the line starts. Every timing the time on speech liked, and the few the starts
    # like best themselves, are asked how far their starts stand above chance
    cache, asked = {}, {}

    def starts(sc, o):
        if (sc, o) not in asked:
            asked[(sc, o)] = start_support(intervals, sref, sc, o, max_offset_ms, cache)
        return asked[(sc, o)]
    cands = list(found)
    try:
        for sc in SCALES:
            for o in start_peaks(intervals, sref, sc, max_offset_ms, cache):
                o = _start_centre(cache[round(sc, 6)], R + START_STEP * START_SPAN, o, R)
                if not any(s2 == sc and abs(o2 - o) <= 1 for _e, s2, o2 in cands):
                    cands.append((_score(by_scale[sc], R, o)[0], sc, o))
        judged = sorted(((starts(sc, o)['s'], e, sc, o) for e, sc, o in cands
                         if e > 0 and starts(sc, o)['s'] is not None), reverse=True)
    except Exception:
        judged = []                                    # the time on speech stands alone, as before
    note = ''
    s_rival = 0.0
    if judged:
        s1, e1, sc1, o1 = judged[0]
        if sc1 != 1.0:
            # a speed change is a strong claim: where the lines sit in a short stretch of the film,
            # 23.976 against 24 moves them a frame or two and the starts cannot tell. The plain
            # timing next to it is taken unless the change's starts are clearly better
            near = [(v, e, sc, o) for v, e, sc, o in judged[1:]
                    if sc == 1.0 and moved(sc, o, sc1, o1) <= PLAIN_NEAR_MS and v >= s1 - PLAIN_LEAD]
            if near:
                s1, e1, sc1, o1 = near[0]
        s_rival = next((v for v, _e, sc, o in judged if moved(sc, o, sc1, o1) > max(RIVAL_MS, PLAIN_NEAR_MS if sc != sc1 else 0)), 0.0)
        if s1 >= S_SURE and s1 - s_rival >= S_GAP and starts(sc1, o1)['z'] >= Z_LOCAL:
            agree, none, judged_pieces, clear = piece_support(intervals, sref, sc1, o1, max_offset_ms, cache)
            res['pieces_agree'], res['pieces_none'], res['pieces_judged'] = agree, none, judged_pieces
            # a speed change shows only between pieces far apart: one piece's starts fit any speed,
            # so two pieces must be clearly behind it
            if none <= 1 and agree >= 2 and agree * 2 >= judged_pieces and (sc1 == 1.0 or clear >= 2):
                note = 'backed' if moved(sc1, o1, scale, off) <= RIVAL_MS else 'switched'
                excess, scale, off = e1, sc1, o1
            else:
                res['starts_split'] = True          # strong in some pieces, absent in others: another cut?
    rival = 0.0
    for e, sc, o in sorted(cands, reverse=True):
        if moved(sc, o, scale, off) > RIVAL_MS:
            rival = e
            break
    identity = _score(base, R, 0)[0]
    res.update({'scale': scale, 'offset_ms': int(off * fm), 'matched': share(excess), 'rival': share(rival),
                'identity': share(identity), 'hits': int(excess),
                'max_move_ms': int(round(moved(scale, off, 1.0, 0)))})
    try:
        own = starts(scale, off)
        res.update({'starts_s': own['s'], 'starts_z': own['z'], 'starts_hits': own['hits'], 'starts_n': own['n'],
                    'starts_rival_s': s_rival, 'starts_own_s': starts(1.0, 0)['s']})
        if (not note and own['s'] is not None and own['s'] < S_NONE and own['n'] >= START_VETO_MIN
                and (res['max_move_ms'] > START_VETO_MS or scale != 1.0)):
            note = 'none'
    except Exception:
        pass
    res['starts'] = note
    return res


# ── v5.10.598: a subtitle made for a version with other cuts (an ad break out, a scene more) ──
# One offset fits no such film. Each piece of sound is asked alone where the subtitle fits it;
# when the pieces fall into a few runs, each run agreeing with itself and the runs together
# clearly beating the one offset, the subtitle moves run by run. The cut itself lies somewhere
# between two pieces that were not listened to: it is put in the longest silence between lines
# there, where an ad break or a scene change most likely was.
PIECE_MIN_FRAMES = 240             # 12 s of subtitle in a piece before it has a say
PIECE_MIN_LIFT = 0.15
PIECE_MIN_MARGIN = 0.06
RUN_TOL_MS = 500
SEG_MIN_GAIN = 0.04                # a single piece after a cut is a sixth of what was heard


def align_pieces(intervals, sref, single=None, max_offset_ms=MAX_OFFSET_MS, info=None):
    """{'segments': [(first line ms, offset ms)...], 'scale', 'matched', 'rival', 'identity', 'via'}
    or None when the pieces do not tell of cuts clearly (the single result stands).
    info (v5.10.669), a dict that gets 'against': the pieces that are sure of a timing of their own,
    more than a rival away from the one offset, while their starts have nothing for the one offset:
    with no parts found, such a film is not one the single offset is true for (see settle)."""
    single = single or {}
    info = info if info is not None else {}
    info['against'] = 0
    fm = sref['frame_ms']
    pieces = sref['pieces']
    if len(pieces) < 3 or len(intervals) < 30:
        return None
    scale = single.get('scale', 1.0) if abs(single.get('scale', 1.0) - 1.0) > 0.0005 else 1.0
    R = int(max_offset_ms // fm)
    mask = _mask(intervals, scale, fm)
    wins = _windows(mask, pieces, R)
    votes = []                                   # (piece index, offset frames, excess, frames) of the sure ones
    for n, win in enumerate(wins):
        one = [win]
        scored = sorted(((_score(one, R, off)[0], off) for off in range(-R, R + 1, 2)), reverse=True)
        ex, off = scored[0]
        for o in (off - 1, off + 1):
            if abs(o) <= R:
                e2 = _score(one, R, o)[0]
                if e2 > ex:
                    ex, off = e2, o
        tot = _score(one, R, off)[2]
        if tot < PIECE_MIN_FRAMES:
            continue
        rival = next((e for e, o in scored if abs(o - off) > RIVAL_MS // fm), 0.0)
        if ex / tot >= PIECE_MIN_LIFT and (ex - rival) / tot >= PIECE_MIN_MARGIN:
            votes.append((n, off, ex, tot, (ex - rival) / tot))
    # v5.10.669: each piece's own line starts. Sharper than its time on speech, and two pieces
    # that put the subtitle at the same offset on their own are no accident
    by_starts = {}
    try:
        cache = {}
        swins, SR = _start_wins(intervals, sref, scale, max_offset_ms, cache)
        for n, win in enumerate(swins):
            if _ones(win[2]) < PIECE_STARTS * (START_LEAD + START_LAG + 1) // 2:
                continue
            ranked = []
            for off in range(-R, R + 1, 2):
                hit, tot, luck = _start_hits([win], SR, off)
                if tot >= PIECE_STARTS:
                    ranked.append((hit - luck, off, hit, tot))
            ranked.sort(reverse=True)
            if not ranked:
                continue
            _x, off, hit, tot = ranked[0]
            off = _start_centre([win], SR, off, R)
            hit, tot, _luck = _start_hits([win], SR, off)
            s = _tail(tot, win[3], hit)
            nxt = next((_tail(t, win[3], h) for _e, o, h, t in ranked[1:] if abs(o - off) > RIVAL_MS // fm), 0.0)
            if tot >= PIECE_STARTS and s >= S_PIECE and s - nxt >= 1.0:
                by_starts[n] = (off, s, hit, tot)
    except Exception:
        by_starts = {}
    try:
        # the pieces the one offset's starts do not hold in, asked together: after a cut they share
        # one other offset, and two or three pieces together have the starts one piece lacks
        one = int(round(single.get('offset_ms', 0) / float(fm)))
        holds = []
        for n, win in enumerate(swins):
            h, t, _l = _start_hits([win], SR, one)
            holds.append(t >= PIECE_STARTS and _tail(t, win[3], h) >= PIECE_HOLDS)
        rest = [n for n in range(len(swins)) if not holds[n]]
        if any(holds) and rest:
            group = [swins[n] for n in rest]
            ranked = []
            for off in range(-R, R + 1, 2):
                hit, tot, luck = _start_hits(group, SR, off)
                if tot >= START_MIN and abs(off - one) > RIVAL_MS // fm:
                    ranked.append((hit - luck, off, hit, tot, luck))
            ranked.sort(reverse=True)
            if ranked:
                _x, off2, _h, _t, _l = ranked[0]
                off2 = _start_centre(group, SR, off2, R)
                hit, tot, luck = _start_hits(group, SR, off2)
                s2 = _tail(tot, luck / float(tot or 1), hit) if tot >= START_MIN else 0.0
                nxt = next((_tail(t, l / float(t), h) for _e, o, h, t, l in ranked[1:]
                            if abs(o - off2) > RIVAL_MS // fm), 0.0)
                info['rest'] = (len(rest), round(s2, 1), round(nxt, 1))
                if s2 >= REST_SURE and s2 - nxt >= S_GAP:
                    for n in rest:
                        h, t, _l = _start_hits([swins[n]], SR, off2)
                        sv = _tail(t, swins[n][3], h) if t >= PIECE_STARTS else 0.0
                        if sv >= PIECE_AGREE and (n not in by_starts or by_starts[n][1] < S_PIECE_ALONE):
                            by_starts[n] = (off2, max(sv, S_PIECE_ALONE), h, t)     # sure: the group settled it
                    for n in range(len(swins)):
                        if holds[n] and n not in by_starts:
                            h, t, _l = _start_hits([swins[n]], SR, one)
                            by_starts[n] = (one, S_PIECE_ALONE, h, t)
    except Exception:
        pass
    try:
        one = int(round(single.get('offset_ms', 0) / float(fm)))
        far = [n for n, (off, sv, _h, _t) in by_starts.items()
               if abs(off - one) > RIVAL_MS // fm
               and _tail(*(lambda h, t, l: (t, swins[n][3], h))(*_start_hits([swins[n]], SR, one))) < PIECE_AGREE]
        # one piece alone must be far beyond luck; two that agree with each other need not be
        alone = [n for n in far if by_starts[n][1] >= S_PIECE_ALONE]
        paired = [n for n in far if any(m != n and abs(by_starts[m][0] - by_starts[n][0]) * fm <= RUN_TOL_MS for m in far)]
        info['against'] = len(set(alone) | set(paired))
    except Exception:
        info['against'] = 0
    if by_starts:
        merged, seen = [], set()
        for v in votes:                              # a piece both ways: they must agree, the starts' offset is taken
            n = v[0]
            seen.add(n)
            if n in by_starts:
                if abs(by_starts[n][0] - v[1]) * fm > RUN_TOL_MS:
                    continue
                merged.append((n, by_starts[n][0], v[2], v[3], max(v[4], PIECE_MIN_MARGIN * 2.5)))
            else:
                merged.append(v)
        for n, (off, s, hit, tot) in by_starts.items():
            if n not in seen:
                # in the place of lift and margin: sure alone only with starts far beyond luck
                sure = s >= S_PIECE_ALONE
                merged.append((n, off, (PIECE_MIN_LIFT * 2 if sure else PIECE_MIN_LIFT) * 100.0, 100.0,
                               PIECE_MIN_MARGIN * (2.5 if sure else 1.0)))
        votes = sorted(merged)
    info['votes'] = len(votes)
    if len(votes) < 3:
        return None
    runs = []                                    # [[votes of one offset]...] in the film's order
    for v in votes:
        if runs and abs(v[1] - runs[-1][-1][1]) * fm <= RUN_TOL_MS:
            runs[-1].append(v)
        else:
            runs.append([v])
    info['runs'] = len(runs)
    if not 2 <= len(runs) <= 4:
        return None
    for run in runs:
        # a run of one piece must be very sure of itself
        if len(run) < 2 and (run[0][2] / run[0][3] < PIECE_MIN_LIFT * 2 or run[0][4] < PIECE_MIN_MARGIN * 2.5):
            return None
    offs = [sorted(v[1] for v in run)[len(run) // 2] for run in runs]
    if any(abs(offs[k + 1] - offs[k]) * fm < 1500 for k in range(len(offs) - 1)):
        return None
    # every piece scored with its run's offset (a piece with no say goes with the run before it)
    owner, k = [], 0
    for n in range(len(pieces)):
        while k + 1 < len(runs) and n >= runs[k + 1][0][0]:
            k += 1
        owner.append(k)
    excess = tot = 0.0
    for n, win in enumerate(wins):
        ex, _h, t = _score([win], R, offs[owner[n]])
        excess += ex
        tot += t
    _e, _h, own_tot = _score(wins, R, 0)
    norm = float(max(own_tot, tot, 1))
    matched = excess / norm
    by_cover = matched >= single.get('matched', 0.0) + SEG_MIN_GAIN and matched >= PIECE_MIN_LIFT
    by_start = False
    if by_starts and not by_cover:
        # v5.10.669: the parts together put many more starts on a voice starting than the one
        # offset does, and far more than luck
        try:
            one_off = int(round(single.get('offset_ms', 0) / float(fm)))
            hits_parts = hits_one = tot_parts = 0
            luck_parts = 0.0
            for n, win in enumerate(swins):
                h, t, l = _start_hits([win], SR, offs[owner[n]])
                hits_parts += h
                tot_parts += t
                luck_parts += l
                hits_one += _start_hits([win], SR, one_off)[0]
            if tot_parts >= START_MIN:
                by_start = (hits_parts >= hits_one + max(5, hits_one // 4)
                            and _tail(tot_parts, luck_parts / float(tot_parts), hits_parts) >= S_SURE)
        except Exception:
            by_start = False
    info['by'] = 'cover' if by_cover else ('starts' if by_start else '')
    if not (by_cover or by_start):
        return None
    # where each run starts in the subtitle's own time: the longest silence between the last
    # piece of one run and the first piece of the next
    starts = sorted(a * scale for a, _b in intervals)
    segments = [(int(round(starts[0] / scale)), int(offs[0] * fm))]
    for k in range(1, len(runs)):
        last_piece = pieces[runs[k - 1][-1][0]]
        next_piece = pieces[runs[k][0][0]]
        lo = (last_piece[0] + last_piece[1]) * fm - offs[k - 1] * fm      # film time -> subtitle time
        hi = next_piece[0] * fm - offs[k] * fm
        inside = [x for x in starts if lo <= x <= hi]
        if len(inside) >= 2:
            gap, at = max((inside[i + 1] - inside[i], inside[i + 1]) for i in range(len(inside) - 1))
        elif inside:
            at = inside[0]
        else:
            at = (lo + hi) / 2.0
        segments.append((int(round(at / scale)), int(offs[k] * fm)))
    return {'segments': segments, 'scale': scale, 'matched': matched, 'rival': single.get('matched', 0.0),
            'identity': single.get('identity', 0.0), 'offset_ms': int(offs[0] * fm), 'via': 'sound',
            'pieces_sure': len(votes), 'total': len(intervals)}


def settle(intervals, sref, video_fps=0):
    """(res, decision): one offset (align, decide), then the pieces asked for a subtitle of another
    cut (align_pieces). v5.10.669: when pieces are sure of another timing and no parts could be
    made of them, one offset is not this film's: the subtitle is left as it is, not moved onto the
    larger part with the rest a scene's length off."""
    res = align(intervals, sref)
    decision = decide(res, video_fps=video_fps)
    if res.get('reason'):
        return res, decision
    info = {}
    seg = align_pieces(intervals, sref, res, info=info)
    res['pieces_against'] = info.get('against', 0)
    if seg:
        res = dict(res)
        res.update(seg)
        return res, 'sync'
    if decision == 'sync' and info.get('against'):
        res['starts_veto'] = True
        res['reason_cut'] = True
        return res, 'unsure'
    return res, decision


FPS_STEPS = (23.976, 24.0, 25.0)


def fps_expected(scale, video_fps):
    """v5.10.598: the speed change is exactly the one between the video's frame rate and another
    usual one (a PAL 25 fps video and a subtitle made for 23.976, the common case on British
    shows): the video itself says so, which a sound match alone cannot."""
    try:
        v = float(video_fps or 0)
    except (TypeError, ValueError):
        return False
    if v < 20 or v > 31 or abs(scale - 1.0) < 1e-6:
        return False
    v = min(FPS_STEPS, key=lambda f: abs(f - v)) if min(abs(f - v) for f in FPS_STEPS) < 0.05 else 0
    return bool(v) and any(abs(scale - src / v) < 2e-4 for src in FPS_STEPS if src != v)


def decide(res, min_lift=0.12, min_margin=0.06, min_gain=0.05, video_fps=0):
    """sync | in_sync | unsure, as dexalign.decide, for a sound reference. The shares are
    of speech beyond chance: 0 is what a random timing gets."""
    if res.get('reason'):
        return 'unsure'
    if res.get('starts') in ('backed', 'switched'):
        # v5.10.669: the line starts settle it. The subtitle's own timing stands when the move is
        # nothing to see, or when its own starts are as good (a few frames inside the same window)
        own = res.get('starts_own_s')
        if res['max_move_ms'] < NOOP_MS or (own is not None and own > res['starts_s'] - S_LEAD):
            return 'in_sync'
        return 'sync'
    clear = res['matched'] >= min_lift and (res['matched'] - res['rival']) >= min_margin
    if clear and res.get('starts') == 'none' and (res['matched'] - res['rival']) < 2.5 * min_margin:
        # a long move or a speed change, the time on speech only fairly sure, and not one line
        # start more than chance on a voice starting: unrelated dialogue laid over dialogue
        res['starts_veto'] = True
        return 'unsure'
    if not clear and fps_expected(res.get('scale', 1.0), video_fps):
        # v5.10.598: the video's own frame rate backs the speed change: a smaller margin over the
        # rival is enough, when the change clearly beats the subtitle's own timing
        clear = (res['matched'] >= min_lift and (res['matched'] - res['rival']) >= 0.02
                 and (res['matched'] - res['identity']) >= 0.10)
        if clear:
            res['fps_prior'] = True
    if not clear:
        return 'unsure'
    if res['max_move_ms'] < NOOP_MS or (res['matched'] - res['identity']) < min_gain:
        # the subtitle's own timing is as good as sound can tell
        return 'in_sync' if res['identity'] >= min_lift else 'unsure'
    return 'sync'
