# -*- coding: utf-8 -*-
"""Where to resume when the position was never measured on a file (Dex Hub 5.10.670).

Trakt, Simkl and MDBList keep how far a title was watched as a percentage. Dex Hub turned
it into seconds with the runtime those services list (whole minutes: trakt.py's
`position = duration * progress / 100`), and the player went to those seconds. A file is
never exactly its listed runtime (credits cut, a longer cut, 25 fps), so the film started
past where it was left, or past its end when nearly watched; the next stop then reported
that later point back.

Such a position is known by what it was measured on: position * 100 / percent is the
length it stands for, and a listed runtime is a whole number of minutes, which a file's
own length is not. When that length is a round number of minutes and is not this
stream's length, the percentage is what is true, and it is taken of the stream's own
length. A position measured on a file (Dex Hub's own rows, another device's) keeps its
seconds: on the same file both ways give the same second, so nothing changes there.
(One file in about twenty is within a second or two of a whole minute; such a row played
on another release resumes by its share too, which is as fair a guess as its seconds.)

Pure arithmetic, nothing from Kodi.
"""

MINUTE_SLACK = 1.0          # seconds a listed runtime may be off a whole minute, and what a percentage
PERCENT_STEP = 0.001        # passed on with fewer decimals adds to that
SAME_LENGTH = 0.005         # the stream is the length the position was measured on: within half a percent
SAME_LENGTH_FLOOR = 20.0    # or within twenty seconds


def measured_on(position, percent):
    """The length in seconds a position and its percentage stand for (0 when not told)."""
    try:
        position, percent = float(position or 0), float(percent or 0)
    except (TypeError, ValueError):
        return 0.0
    if position <= 0 or not (1.0 < percent < 95.0):
        return 0.0
    return position * 100.0 / percent


def from_listed_runtime(position, percent, stream_length):
    """The position came from a percentage and a listed runtime, and this stream is another length."""
    try:
        stream_length = float(stream_length or 0)
    except (TypeError, ValueError):
        return False
    length = measured_on(position, percent)
    if length < 300 or stream_length <= 60:
        return False
    off_minute = length % 60.0
    slack = MINUTE_SLACK + length * PERCENT_STEP / float(percent)
    if min(off_minute, 60.0 - off_minute) > slack:
        return False                                     # a file's own length: its seconds stand
    return abs(length - stream_length) > max(SAME_LENGTH_FLOOR, SAME_LENGTH * stream_length)


def on_stream(percent, stream_length):
    """The same share of this stream, in seconds."""
    return float(stream_length) * float(percent) / 100.0
