"""Project next episodes into Continue Watching without saving fake progress."""
from datetime import datetime, timezone


def released(value, now=None):
    if not value:
        return True
    try:
        date = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date <= (now or datetime.now(timezone.utc))
    except (TypeError, ValueError):
        return False


def _at(row):
    """A row's time in seconds (a service's comes in milliseconds, a server's as a date)."""
    value = row.get('updated_at')
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        try:
            date = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
            return (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:
            return float('inf')         # unknown: it keeps its place
    return value / 1000.0 if value > 1e12 else value


def merge(rows, candidates, finished, keys):
    rows = list(rows)
    # when each show was last left half way
    occupied = {}
    for row in rows:
        at = _at(row)
        for k in keys(row):
            occupied[k] = max(occupied.get(k, 0), at)
    completed = {}
    for row in finished:
        for k in keys(row):
            completed[k] = max(completed.get(k, 0), int(row.get('updated_at') or 0))
    for candidate in candidates:
        aliases = set(keys(candidate))
        stamp, done = int(candidate.get('last_watched_at') or 0), int(candidate.get('done_at') or 0)
        # A stale Next Up cache must not revive a series deleted in Nuvio.
        # An episode left half way BEFORE the last one finished does not hold the show back (an old
        # one from a past season hid the next episode); one started after it does.
        if (any(occupied.get(k, -1) >= max(stamp, done) for k in aliases)
                or not released(candidate.get('aired')) or not stamp
                or not any(completed.get(k) in (stamp, done) for k in aliases if completed.get(k))):
            continue
        row = dict(candidate, updated_at=max(stamp, done), position=0.0, duration=0.0,
                   percent=0.0, event_type='nextup', stream_url='')
        rows.append(row)
        occupied.update(dict.fromkeys(aliases, float('inf')))
    return rows
