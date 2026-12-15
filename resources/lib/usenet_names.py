# -*- coding: utf-8 -*-
"""Is this Usenet release the series that was asked for? (Dex Hub 5.10.670)

A film found by name was already checked against its name and year (usenet_source._film_check).
An episode was not checked at all: when no indexer knows the series' id, the episode is searched
as "Title S01E02", which finds every series of that name, every longer name that begins with it
and every other show with an episode called like it; and some indexers file one series' releases
under another's id. The wrong series then played.

What a release's name and the day it was posted can tell, each rule on its own:

  the name      (found by name) the release begins with the series' name, then at most a year
                and a country, then the episode: "House.S01E02" is House; "House.of.the.Dragon
                .S01E02" and "Other.Show.S01E02.House.720p" are not. It must be the episode asked.
  the year      a year written next to the name is the series' first year or the searched
                season's, give or take one: "Shogun.1980.S01E02" is not 2024's Shogun.
  the country   a country written next to the name (US, UK, AU, CA, NZ) is the series' own:
                "The.Office.US.S01E02" is not the British one.
  the day       a release posted three days or more before the episode first aired is not that
                episode: every older series of the name falls here.
  the episode   a name with neither year nor country goes by the episode's own name when it
                gives one: "The.Office.S01E02.Work.Experience" is the British one,
                "The.Office.S01E02.Diversity.Day" the American.
  bare names    a name with nothing to tell it by is the better known series': an older one
                with ten times the votes (release groups then write the newer one with its
                year or country), or a later one with half the votes at least, once its own
                episode of that number had aired when the release was posted. Used only once a
                release that is surely the series was found: the list never empties by it.

A rule with nothing to judge by keeps the release: an unknown year, a series with no listed
country, a release with no date. A release found by the series' id whose name is in another
language is kept as it is; only what its name plainly says can remove it.

Pure Python, nothing from Kodi: check() takes the releases and the facts, returns what stays.
"""
import re

COUNTRY_TAGS = ('us', 'uk', 'au', 'ca', 'nz')
_COUNTRY_OF = {'us': 'us', 'usa': 'us', 'united states': 'us', 'united states of america': 'us',
               'gb': 'uk', 'uk': 'uk', 'united kingdom': 'uk', 'great britain': 'uk',
               'au': 'au', 'australia': 'au', 'ca': 'ca', 'canada': 'ca', 'nz': 'nz', 'new zealand': 'nz'}
DAY_SLACK = 3 * 86400           # a release may come this long before the listed air date
DOMINANT_VOTES = 10             # the older namesake's votes, at least
DOMINANT_TIMES = 10.0           # and how many times the searched series' votes
LATER_SHARE = 0.5               # a later namesake's votes over the searched series', to claim a bare name

_EPISODE = re.compile(r'(?<![a-z0-9])s(\d{1,2}) ?e(\d{1,3})(?:(?: ?e| )\d{1,3})*(?![a-z0-9])'
                      r'|(?<![a-z0-9])(\d{1,2})x(\d{2,3})(?![a-z0-9])')
_DATE = re.compile(r'(?<![0-9])(?:19|20)\d\d (?:0[1-9]|1[0-2]) (?:[0-2]\d|3[01])(?![0-9])')
_YEAR_NEXT = re.compile(r'^ ?((?:19|20)\d\d)(?![0-9])')
_TAIL = re.compile(r'^(?: ((?:19|20)\d\d))?(?: (%s))?(?: ((?:19|20)\d\d))?$' % '|'.join(COUNTRY_TAGS))


def norm(text):
    """A name as release names write it: lower case, letters and digits, no leading "the"."""
    text = re.sub(r"['’]", '', str(text or '').lower())
    text = re.sub(r'[^a-z0-9]+', ' ', text).strip()
    return re.sub(r'^the ', '', text)


def _letters(name):
    """A name's letters and digits alone, "and" left out."""
    return ''.join(w for w in norm(name).split() if w != 'and')


def country_tag(country):
    """The tag release groups write for a country ('' for one they never tag)."""
    return _COUNTRY_OF.get(str(country or '').strip().lower(), '')


def read(title, names):
    """What a release name says: {'episode': (season, episode) or None, 'dated': a date stands for
    the episode, 'named': it begins with one of the names, 'year', 'country', 'bare': the name
    alone, 'after': the series' name only comes after the episode}."""
    text = norm(title)
    out = {'episode': None, 'dated': False, 'named': False, 'year': None, 'country': '', 'bare': False,
           'after': False, 'rest': ''}
    m = _EPISODE.search(text)
    d = _DATE.search(text)
    if m:
        out['episode'] = (int(m.group(1) or m.group(3)), int(m.group(2) or m.group(4)))
    cut = m.start() if m else (d.start() if d else -1)
    if d and not m:
        out['dated'] = True
    if cut < 0:
        return out
    head, tail = text[:cut].strip(), text[cut:]
    out['rest'] = text[m.end():].strip() if m else ''          # what follows the episode: its name, the quality
    # compared letter by letter, spaces and "and" aside: S.W.A.T. is SWAT, Law & Order is Law.and.Order
    words = [w for w in head.split() if w != 'and']
    for name in sorted(set(_letters(x) for x in names) - {''}, key=len, reverse=True):
        joined = ''
        for k, word in enumerate(words):
            joined += word
            if len(joined) >= len(name):
                break
        else:
            continue
        if joined != name:
            continue
        rest = _TAIL.match(''.join(' ' + w for w in words[k + 1:]))
        if rest is None:
            continue                            # a longer name that only begins with this one
        out['named'] = True
        year = rest.group(1) or rest.group(3)
        if not year and m:
            after = _YEAR_NEXT.match(text[m.end():])     # "The.Office.S01E02.2005.1080p": the year after
            year = after.group(1) if after else None
        out['year'] = int(year) if year else None
        out['country'] = rest.group(2) or ''
        out['bare'] = not (year or rest.group(2))
        return out
    out['after'] = any(re.search(r'(?<![a-z0-9])%s(?![a-z0-9])' % re.escape(norm(n)), tail)
                       for n in names if norm(n))
    return out


def older_dominant(own_year, own_votes, namesakes):
    """An older series of the same name is far better known. namesakes: [(first year, votes)...]."""
    try:
        own_year, own_votes = int(own_year or 0), float(own_votes or 0)
    except (TypeError, ValueError):
        return False
    if not own_year:
        return False
    for year, votes in namesakes or []:
        try:
            year, votes = int(year or 0), float(votes or 0)
        except (TypeError, ValueError):
            continue
        if year and year < own_year and votes >= DOMINANT_VOTES and votes >= DOMINANT_TIMES * max(own_votes, 0.0):
            return True
    return False


def _gives(rest, name):
    """What follows the episode begins with this episode name."""
    name = _letters(name)
    if len(name) < 4 or name.isdigit() or re.match(r'^(episode|part|chapter|pilot)\d*$', name):
        return False                                    # "Episode 2", "Pilot": every series has one
    joined = ''
    for word in (w for w in rest.split() if w != 'and'):
        joined += word
        if len(joined) >= len(name):
            break
    return joined == name


def check(rows, facts, examples=None):
    """(the rows that stay, {reason: how many left}). examples: a dict that gets the first name
    that left for each reason (for the log). rows: [{'title', 'posted': epoch or 0,
    'by_name': found by a name search}...]. facts: {'names', 'season', 'episode', 'first_year',
    'season_year', 'origin' (a country as TMDb gives it), 'aired' (epoch of the episode's first
    airing, 0 when not known), 'episode_name', 'older_dominant', 'others': the other series of
    the name that have this episode, [{'episode_name', 'aired' (epoch), 'votes_share': its votes
    over the searched series'}...]}."""
    names = [n for n in (facts.get('names') or []) if norm(n)]
    if not names:
        return list(rows), {}
    try:
        want = (int(facts.get('season')), int(facts.get('episode')))
    except (TypeError, ValueError):
        want = None
    years = set()
    for key in ('first_year', 'season_year'):
        try:
            if int(facts.get(key) or 0):
                years.add(int(facts[key]))
        except (TypeError, ValueError):
            pass
    origin = country_tag(facts.get('origin'))
    origin_known = bool(str(facts.get('origin') or '').strip())
    try:
        aired = float(facts.get('aired') or 0)
    except (TypeError, ValueError):
        aired = 0.0
    kept, gone, read_of = [], {}, {}
    others = [o for o in (facts.get('others') or []) if isinstance(o, dict)]

    def drop(why):
        gone[why] = gone.get(why, 0) + 1
        if examples is not None:
            examples.setdefault(why, str(row.get('title') or '')[:70])

    for row in rows:
        info = read(row.get('title'), names)
        by_name = bool(row.get('by_name'))
        if by_name:
            if want and not info['episode'] and not info['dated']:
                drop('no episode')
                continue
            if not info['named']:
                drop('another name' if not info['after'] else 'the name after the episode')
                continue
            if want and info['episode'] and info['episode'] != want:
                drop('another episode')
                continue
        if info['named']:
            if info['year'] and years and min(abs(info['year'] - y) for y in years) > 1:
                drop('another year')
                continue
            if info['country'] and origin_known and info['country'] != origin:
                drop('another country')
                continue
        try:
            posted = float(row.get('posted') or 0)
        except (TypeError, ValueError):
            posted = 0.0
        if aired and posted and posted < aired - DAY_SLACK:
            drop('posted before it aired')
            continue
        info['own_episode'] = bool(info['named'] and _gives(info['rest'], facts.get('episode_name') or ''))
        if info['named'] and info['bare'] and not info['own_episode'] and any(
                _gives(info['rest'], o.get('episode_name') or '') for o in others):
            drop("another series' episode name")
            continue
        info['posted'] = posted
        read_of[id(row)] = info
        kept.append(row)
    # a name with nothing to tell it by is the better known series', once one that is surely ours is there
    sure = [r for r in kept if read_of[id(r)]['named'] and (
        (read_of[id(r)]['year'] and years) or (read_of[id(r)]['country'] and read_of[id(r)]['country'] == origin)
        or read_of[id(r)]['own_episode'])]
    if sure:
        def others_claim(info):
            if facts.get('older_dominant'):
                return True
            for o in others:
                try:
                    if float(o.get('votes_share') or 0) >= LATER_SHARE and float(o.get('aired') or 0) and \
                            info['posted'] and info['posted'] >= float(o['aired']) - DAY_SLACK and \
                            (not aired or float(o['aired']) > aired):
                        return True
                except (TypeError, ValueError):
                    continue
            return False
        stay = [r for r in kept if not (read_of[id(r)]['named'] and read_of[id(r)]['bare']
                                        and not read_of[id(r)]['own_episode'] and others_claim(read_of[id(r)]))]
        if stay and len(stay) != len(kept):
            gone['the better known series of the name'] = len(kept) - len(stay)
            if examples is not None:
                left = [r for r in kept if r not in stay]
                examples.setdefault('the better known series of the name', str(left[0].get('title') or '')[:70])
            kept = stay
    return kept, gone
