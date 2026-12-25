# -*- coding: utf-8 -*-
"""An actor's (or director's) page (v5.10.595), after Silo's app (the user,
21 Nov 2026): their photo, name, details and story over a tilted wall of
their posters, then Known For (wide pictures), Movies, TV Shows, Directed and
a Timeline of every part, newest first. The page takes the colour of their
best-known title, as the search and the Home do.

WindowXMLDialog on dexhub_person*.xml (tools/make_person_window.py). Opened
from the title page's cast row (skinui/title.py, action home_person) and from
a person in the search. One TMDb request (/person/{id} with its combined
credits), kept three days; the story in English when the interface language
has none. A credit opens its title page over this one; Back is this page.
"""
import threading

import xbmc
import xbmcgui
from .rtl_lists import RtlWindow

SEEN, KNOWN, MOVIES, TV, DIRECTED, TIMELINE = 300, 301, 302, 303, 304, 305
SOON = 306                          # v5.10.662: Coming soon (after Seen in)
BIO_BUTTON = 320                    # v5.10.662: the whole story
ROWS = (SEEN, SOON, KNOWN, MOVIES, TV, DIRECTED, TIMELINE)
A_BACK = (9, 10, 92, 216, 247, 257, 275, 61467, 61448)
TTL = 3 * 24 * 3600
SKIP_GENRES = {10763, 10767}         # news and talk shows: a guest's every visit
PAGE_TONE = 'FF0B0C12'
# v5.10.660: over a playing video (the player's Cast panel) the page is dark glass: a neutral
# colour, more than half see-through (the title's own colour tinted the whole video), its side
# and lower fades keeping the words and the rows readable
OVER_TONE = '70000000'
OVER_PROP = 'dhs.person.over'       # the Cast panel steps aside while this page is up
MONTHS_AR = ('يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر')
MONTHS_EN = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _age(born, died=''):
    """v5.10.662: their age today (or when they died), from TMDb's dates; 0 when unknown."""
    import datetime
    try:
        start = datetime.date(int(born[:4]), int(born[5:7]), int(born[8:10]))
        end = datetime.date(int(died[:4]), int(died[5:7]), int(died[8:10])) if died[:4].isdigit() else datetime.date.today()
    except (TypeError, ValueError):
        return 0
    years = end.year - start.year - ((end.month, end.day) < (start.month, start.day))
    return years if 0 < years < 125 else 0


def _over_video():
    """A video playing full screen under the page (not the Home's trailer behind its rows)."""
    try:
        return xbmc.Player().isPlayingVideo() and xbmc.getCondVisibility('Window.IsActive(fullscreenvideo)')
    except Exception:
        return False


def _log(text, level=xbmc.LOGINFO):
    xbmc.log('[DexHub] person page: %s' % text, level)


def _img(path, size):
    from .. import tmdb_direct as T
    if not path:
        return ''
    base = T.IMAGE_BASE_POSTER.rsplit('/', 1)[0]
    return '%s/%s%s' % (base, size, path)


def person_data(person_id):
    """TMDb's person with their combined credits, cached; {} when unknown."""
    from .. import tmdb_direct as T
    # v5.10.604: the metadata language, as the title pages (it followed the interface: an English
    # Kodi with Arabic metadata showed an English page)
    try:
        from ..meta_source import meta_language
        lang = 'ar-SA' if meta_language() == 'ar' else 'en-US'
    except Exception:
        lang = (T._card_language() or 'en-US')
    key = 'dh-person-v1:%s:%s' % (person_id, lang)
    data = T._cache_get(key)
    if isinstance(data, dict) and data:
        return data
    data = T._request('/person/%s' % person_id, {'append_to_response': 'combined_credits', 'language': lang},
                      timeout=8, max_attempts=2) or {}
    if data and not (data.get('biography') or '').strip() and not lang.lower().startswith('en'):
        english = T._request('/person/%s' % person_id, {'language': 'en-US'}, timeout=6, max_attempts=1) or {}
        data['biography'] = english.get('biography') or ''
    if data:
        T._cache_set(key, data, TTL)
    return data


def _date(entry):
    # v5.10.662: a series' date is their first episode in it (first_credit_air_date), not the
    # series' own start (Law & Order's 1990 made Timothée Chalamet "active since 1990")
    return str(entry.get('release_date') or entry.get('first_credit_air_date') or entry.get('first_air_date') or '')


def _credit(entry, role):
    media = 'series' if entry.get('media_type') == 'tv' else 'movie'
    date = _date(entry)
    return {'tmdb': str(entry.get('id') or ''), 'media': media, 'title': entry.get('title') or entry.get('name') or '',
            'date': date, 'year': date[:4], 'month': int(date[5:7]) if len(date) >= 7 and date[5:7].isdigit() else 0,
            'poster': _img(entry.get('poster_path'), 'w342'), 'fanart': _img(entry.get('backdrop_path'), 'w780'),
            'votes': int(entry.get('vote_count') or 0), 'rating': float(entry.get('vote_average') or 0),
            'popularity': float(entry.get('popularity') or 0), 'role': role,
            'genres': set(entry.get('genre_ids') or [])}


def shape(data):
    """The page's sections from TMDb's person: {known, movie, tv, directed,
    timeline, wall, credits}."""
    credits = data.get('combined_credits') or {}
    cast = [_credit(e, ('character', e.get('character') or '')) for e in credits.get('cast') or [] if isinstance(e, dict)]
    crew = [_credit(e, ('job', e.get('job') or '')) for e in credits.get('crew') or [] if isinstance(e, dict)]
    cast = [c for c in cast if c['title'] and not (c['genres'] & SKIP_GENRES)]
    directed = [c for c in crew if c['title'] and c['role'][1] == 'Director']

    def unique(rows):
        seen, out = set(), []
        for row in rows:
            key = (row['media'], row['tmdb'])
            if key in seen:
                continue
            seen.add(key)
            out.append(row)
        return out

    department = data.get('known_for_department') or ''
    pool = unique((directed + cast) if department == 'Directing' else (cast + directed))
    known = sorted([c for c in pool if c['fanart']], key=lambda c: (-c['votes'], -c['popularity']))[:15]
    def newest(rows):
        # newest first; a title with no poster yet (most often one not out)
        # goes to the row's end instead of opening it with an empty card
        rows = sorted(rows, key=lambda c: c['date'] or '0000', reverse=True)
        return [c for c in rows if c['poster']] + [c for c in rows if not c['poster']]
    movies = newest(unique([c for c in cast if c['media'] == 'movie']))
    shows = newest(unique([c for c in cast if c['media'] == 'series']))
    directed = newest(unique(directed))
    # the timeline keeps its order: every part where it falls
    timeline = sorted(unique([c for c in cast + directed if c['date']]), key=lambda c: c['date'], reverse=True)[:60]
    wall = [c['poster'] for c in sorted(pool, key=lambda c: -c['popularity']) if c['poster']][:12]
    every = {(c['media'], c['tmdb']) for c in cast} | {(c['media'], c['tmdb']) for c in crew}
    # v5.10.662: Coming soon (a date ahead, soonest first; announced ones with no date after them)
    # and the years they have worked
    import datetime
    today = datetime.date.today().isoformat()
    # a part played or a film directed: not archive footage of them, nor them as themselves in a
    # documentary or an award show (Timothée Chalamet "since 1953", Harrison Ford "since 1948")
    def real(c):
        what, part = c['role']
        if c['genres'] & {99, 10763, 10767}:
            return False
        part = str(part or '').lower()
        return not (what == 'character' and (not part or 'self' in part or 'archive' in part or 'نفسه' in part))
    works = [c for c in unique(cast + directed) if real(c)]
    ahead = [c for c in works if c['date'] > today]
    ahead.sort(key=lambda c: c['date'])
    undated = [c for c in works if not c['date'] and c['poster']]
    born = str(data.get('birthday') or '')[:4]
    floor = int(born) + 3 if born.isdigit() else 0
    years = sorted(int(c['year']) for c in works if c['year'].isdigit() and c['date'] <= today
                   and int(c['year']) >= floor)
    backdrop = next((c['fanart'].replace('/w780/', '/w1280/') for c in known if c['fanart']), '')
    return {'known': known, 'movie': movies, 'tv': shows, 'directed': directed, 'timeline': timeline,
            'wall': wall, 'credits': len(every), 'soon': (ahead + undated)[:20],
            'years': (years[0], years[-1]) if years else None, 'backdrop': backdrop}


class PersonWindow(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(PersonWindow, self).__init__(*args)
        self.app = kwargs.get('app')
        self.person_id = str(kwargs.get('person_id') or '')
        self.name = kwargs.get('name') or ''
        self.rows = {}
        self.next = None
        self._closing = False
        self._inited = False
        self._touched = False       # a key pressed on the page: "Seen in" does not take the focus
        # v5.10.660: opened over a playing video (the player's Cast panel): see-through
        self.over = _over_video()

    def _translate_bio(self, bio, name):
        """v5.10.604: TMDb often has the biography in English only: in the metadata language a
        moment later, by the metadata translation service (Control Centre > AI), when it is on."""
        try:
            from .. import meta_ai
            from ..meta_source import meta_language
            code = 'ar' if meta_language() == 'ar' else meta_ai.target()
            if not (bio and code and meta_ai.needs(bio, code) and meta_ai.enabled()):
                return
        except Exception:
            return
        import threading

        def work():
            try:
                done = meta_ai.translate(bio, title=name, kind='biography', code=code)
                if done:
                    self.setProperty('bio', done)
            except Exception:
                pass
        threading.Thread(target=work, name='DexHub-person-bio', daemon=True).start()

    def tr(self, text):
        return self.app.tr(text) if self.app is not None else text

    def _tone(self, colour):
        """The page's colour; over a playing video a see-through one."""
        colour = str(colour or PAGE_TONE)
        return OVER_TONE if self.over else str(colour or PAGE_TONE)

    def _release(self, date):
        try:
            year, month, day = int(date[:4]), int(date[5:7]), int(date[8:10])
        except (TypeError, ValueError):
            return ''
        months = MONTHS_AR if self._arabic() else MONTHS_EN
        return '%d %s %d' % (day, months[month - 1], year)

    def _arabic(self):
        try:
            return xbmc.getInfoLabel('System.Language').lower().startswith('arab')
        except Exception:
            return False

    def onInit(self):
        if self._inited:
            return
        self._inited = True
        self.setProperty('overplay', '1' if self.over else '')
        if self.over:
            xbmcgui.Window(10000).setProperty(OVER_PROP, '1')
        self.setProperty('tone', self._tone(PAGE_TONE))
        self.setProperty('name', self.name)
        words = [w for w in self.name.split() if w]
        self.setProperty('initials', ''.join(w[0] for w in words[:2]).upper())
        self.setProperty('busy', self.tr('جاري التحميل…'))
        self.setProperty('biobutton', self.tr('القصة كاملة'))
        for key, title in (('seen', 'تابعته في'), ('soon', 'قريباً'), ('known', 'معروف بـ'), ('movie', 'أفلام'), ('tv', 'مسلسلات'),
                           ('directed', 'أعمال من إخراجه'), ('timeline', 'الخط الزمني')):
            self.setProperty('row.%s' % key, self.tr(title))
        threading.Thread(target=self._load, name='DexHubPersonPage', daemon=True).start()

    # ---------------------------------------------------------------- data
    def _load(self):
        try:
            data = person_data(self.person_id) if self.person_id.isdigit() else {}
        except Exception as exc:
            _log('read %s: %s' % (self.person_id, exc), xbmc.LOGWARNING)
            data = {}
        if self._closing:
            return
        if not data:
            self.setProperty('busy', self.tr('ما لقينا صفحة هذا الشخص'))
            return
        page = shape(data)
        self.setProperty('name', data.get('name') or self.name)
        self.setProperty('photo', _img(data.get('profile_path'), 'w500'))
        self.setProperty('meta', self._meta(data))
        self.setProperty('credits', self.tr('%d مشاركة') % page['credits'] if page['credits'] else '')
        self.total = page['credits']
        if page['years']:
            first, last = page['years']
            import datetime
            now = datetime.date.today().year
            self.setProperty('years', (self.tr('منذ %d') % first) if last >= now - 1 else
                             ('%d – %d' % (first, last) if first != last else str(first)))
        if not self.over and page.get('backdrop'):
            self.setProperty('backdrop', page['backdrop'])
        # "Seen in", said of her or of him (TMDb's gender 1: a woman)
        self.setProperty('row.seen', self.tr('تابعتها في' if data.get('gender') == 1 else 'تابعته في'))
        bio = (data.get('biography') or '').strip()
        self.setProperty('bio', bio)
        self.setProperty('busy', '')
        self._translate_bio(bio, data.get('name') or self.name)
        for index, poster in enumerate(page['wall']):
            self.setProperty('wall.%d' % index, poster)
        for cid, key in ((SOON, 'soon'), (KNOWN, 'known'), (MOVIES, 'movie'), (TV, 'tv'), (DIRECTED, 'directed'),
                         (TIMELINE, 'timeline')):
            self._fill(cid, key, page[key])
        self._focus_first()
        known = page['known'] or page['movie'] or page['tv']
        if known:
            self._tint(known[0].get('fanart') or known[0].get('poster'))
        self._seen(page)

    def _seen(self, page):
        """v5.10.660: "Seen in": their titles you have seen (Trakt, MDBList, Floppy, Kodi's
        library, Dex Hub's history; seen_titles.py), first on the page, and a tick on those
        titles in every row."""
        try:
            from .. import seen_titles
            seen = seen_titles.index()
        except Exception as exc:
            _log('seen titles: %s' % exc, xbmc.LOGWARNING)
            return
        if self._closing or not seen:
            return
        rows, done = [], set()
        for row in page['timeline'] + page['movie'] + page['tv'] + page['directed']:
            key = (row['media'], str(row['tmdb']))
            if key in seen and key not in done:
                done.add(key)
                rows.append(dict(row, seen_eps=seen[key].get('eps') or 0))
        for cid in (KNOWN, MOVIES, TV, DIRECTED, TIMELINE):
            try:
                ctrl = self.getControl(cid)
            except Exception:
                continue
            for pos, row in enumerate(self.rows.get(cid) or []):
                if (row['media'], str(row['tmdb'])) in seen:
                    try:
                        ctrl.getListItem(pos).setProperty('seen', '1')
                    except Exception:
                        pass
        if not rows:
            return
        # v5.10.662: how many of their works you have seen
        total = getattr(self, 'total', 0) or 0
        self.setProperty('seen', (self.tr('تابعت %d من %d') % (len(rows), total)) if total else
                         (self.tr('تابعت %d') % len(rows)))
        if total:
            self.setProperty('seenpct', str(max(4, min(100, int(round(len(rows) * 100.0 / total))))))
        self._fill(SEEN, 'seen', rows)
        if not self._touched and not self._closing:
            self.setFocusId(SEEN)


    def _meta(self, data):
        parts = []
        department = data.get('known_for_department') or ''
        names = {'Acting': 'تمثيل', 'Directing': 'مخرج', 'Writing': 'كتابة', 'Production': 'إنتاج'}
        if department:
            parts.append(self.tr(names.get(department, department)))
        born = str(data.get('birthday') or '')
        died = str(data.get('deathday') or '')
        age = _age(born, died)
        if born[:4].isdigit():
            parts.append(self.tr('وُلد %s') % born[:4])
        if died[:4].isdigit():
            parts.append((self.tr('توفي %s عن %d سنة') % (died[:4], age)) if age else (self.tr('توفي %s') % died[:4]))
        elif age:
            parts.append(self.tr('%d سنة') % age)
        place = str(data.get('place_of_birth') or '').strip()
        if place:
            parts.append(place)
        return u'  ·  '.join(parts)

    def _fill(self, cid, key, rows):
        try:
            ctrl = self.getControl(cid)
        except Exception:
            return
        items = []
        for row in rows:
            li = xbmcgui.ListItem(row['title'])
            kind = self.tr('فيلم') if row['media'] == 'movie' else self.tr('مسلسل')
            if key == 'soon':
                # v5.10.662: when it comes out
                li.setLabel2(self._release(row['date']) or self.tr('قريباً'))
            elif key in ('known', 'movie', 'tv', 'directed'):
                # v5.10.662: the year and the rating, the part played on a line under them
                bits = [row['year']] + ([kind] if key == 'known' else [])
                if row['rating'] and row['votes'] >= 20:
                    bits.append(u'★ %.1f' % row['rating'])
                li.setLabel2(u'  ·  '.join(b for b in bits if b))
            else:
                li.setLabel2(row['year'])
            li.setArt({'poster': row['poster'], 'thumb': row['poster'], 'fanart': row['fanart']})
            li.setProperty('year', row['year'])
            if row['month']:
                months = MONTHS_AR if self._arabic() else MONTHS_EN
                li.setProperty('month', months[row['month'] - 1])
            li.setProperty('kind', kind)
            what, part = row['role']
            if what == 'character' and part:
                li.setProperty('role', self.tr('بدور %s') % part)
            elif what == 'job':
                li.setProperty('role', self.tr('مخرج') if part == 'Director' else part)
            if key == 'seen':
                # v5.10.660: the part played, and how much of a series you saw
                eps = row.get('seen_eps') or 0
                bits = [li.getProperty('role') or row['year']]
                if row['media'] == 'series' and eps:
                    bits.append(self.tr('تابعت حلقة وحدة') if eps == 1 else self.tr('تابعت %d حلقة') % eps)
                li.setLabel2(u'  ·  '.join(b for b in bits if b))
                li.setProperty('role', '')      # v5.10.668: it is on the line above (the part showed twice)
                li.setProperty('seen', '1')
            items.append(li)
        self.rows[cid] = list(rows)
        self.setProperty('row.%s.n' % key, str(len(rows)) if rows else '')
        ctrl.reset()
        if items:
            ctrl.addItems(items)

    def _focus_first(self):
        for cid in ROWS:
            if self.rows.get(cid):
                self.setFocusId(cid)
                return

    def _tint(self, url):
        if not url:
            return

        def run():
            try:
                from .. import art_colour
                found = art_colour.colour(url)
            except Exception:
                found = None
            if found and not self._closing and not self.over:
                self.setProperty('tone', self._tone(found.get('tone') or PAGE_TONE))
                self.setProperty('glow', found.get('glow') or '')

        threading.Thread(target=run, name='DexHubPersonTint', daemon=True).start()

    # -------------------------------------------------------------- events
    def onClick(self, cid):
        if cid == BIO_BUTTON:
            # v5.10.662: the whole story (the box shows three lines)
            bio = self.getProperty('bio')
            if bio:
                xbmcgui.Dialog().textviewer(self.getProperty('name') or self.name, bio)
            return
        rows = self.rows.get(cid) or []
        try:
            pos = self.getControl(cid).getSelectedPosition()
        except Exception:
            pos = -1
        if not 0 <= pos < len(rows):
            return
        row = rows[pos]
        if not row.get('tmdb'):
            return
        q = {'m': row['media'], 'title': row['title'], 'tmdb': row['tmdb'], 'imdb': ''}
        try:
            from ..skinui.items import title_over_window
            if title_over_window(self, q):
                return
        except Exception as exc:
            _log('title page: %s' % exc, xbmc.LOGWARNING)
        self.next = {'kind': 'work', 'media_type': row['media'], 'tmdb_id': row['tmdb'], 'title': row['title'],
                     'poster': row['poster'], 'fanart': row['fanart'], 'year': row['year']}
        self.close()

    def onAction(self, action):
        if action.getId() not in (0, 107, 999):      # not a mouse move
            self._touched = True
        if action.getId() in A_BACK:
            self._closing = True
            self.close()


def open_person(app, params):
    """The page; a credit the skin's title page cannot show opens the
    add-on's own details after it closes."""
    from . import ui_size
    person_id = str(params.get('person_id') or params.get('id') or '')
    if not person_id.isdigit():
        return
    window = PersonWindow(ui_size.xml('dexhub_person.xml'), app.addon_path, 'Default', '1080i',
                          app=app, person_id=person_id, name=params.get('name') or '')
    window.setProperty('tone', OVER_TONE if _over_video() else PAGE_TONE)  # v5.10.621: no flash before onInit
    try:
        app._show(window)
    finally:
        xbmcgui.Window(10000).clearProperty(OVER_PROP)
    tile = window.next
    del window
    if tile:
        try:
            app.open_details(tile)
        except Exception as exc:
            _log('details: %s' % exc, xbmc.LOGWARNING)
