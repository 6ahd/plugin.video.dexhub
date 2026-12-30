# -*- coding: utf-8 -*-
"""What this TV takes from the account (DexCloud), group by group.

The account page's parts are the whole account's and wide: the player's
buttons travel with every other setting, so an old copy of one TV's player
came back on another. Here each TV says for itself what it takes. A group
switched off is this TV's own: it is not taken by the device sync, by the
cloud look nor by "Bring everything back", and the device sync does not send
it to the other TVs. A TV that is the account's source still sends it all.

Kept in hub_link.json as take_off, the names of the groups switched off.
Items are named as in cloud_sync.units.
"""
GROUPS = (
    ('player', 'شكل المشغل وأزراره', 'Player look and buttons',
     'الأزرار وترتيبها وشاراتها وشعارات الصيغ', 'Buttons, their order, badges and format logos'),
    ('look', 'الثيم والرئيسية', 'Theme and Home',
     'الألوان والخط والقائمة والصفوف وترتيبها', 'Colours, font, menu, rows and their order'),
    ('language', 'الصوت والترجمة', 'Audio and subtitles',
     'اللغات وشكل الترجمة ومزامنتها', 'Languages, subtitle style and sync'),
    ('sources', 'المصادر والإضافات', 'Sources and add-ons', '', ''),
    ('collections', 'المجموعات', 'Collections', '', ''),
    ('library', 'المفضلة', 'Favourites', '', ''),
    ('progress', 'متابعة المشاهدة', 'Watching progress', '', ''),
    ('accounts', 'الحسابات والمفاتيح', 'Accounts and keys', '', ''),
    ('settings', 'باقي الإعدادات', 'Other settings',
     'مصدر المعلومات والجودة والتشغيل وغيرها', 'Metadata source, quality, playback and the rest'),
)
KEYS = tuple(g[0] for g in GROUPS)
_PLAYER = ('player_', 'osd_', 'format_', 'elite_badges_')
_PLAYER_SKIN = ('osd', 'dexhub.badgesplace', 'dh.caplogos', 'dh.codecpanel', 'codeclogos', 'seekbar.', 'infobar.', 'infotags.')
_LOOK = ('theme_', 'homeui_', 'home_', 'interface_font')
_LANGUAGE = ('subtitle', 'audio_language', 'audio_prefer', 'audio_avoid', 'dual_sub', 'autosync', 'ai_sub', 'share_synced')


def group(key):
    """The group an item belongs to."""
    head, _sep, rest = key.partition(':')
    sid = rest.partition(':')[2].lower()
    if head == 'skin':
        return 'player' if any(mark in sid for mark in _PLAYER_SKIN) else 'look'
    if head == 'home':
        return 'look'
    if head == 'kodi':
        return 'language' if rest.startswith(('subtitles.', 'locale.', 'videoplayer.')) else 'settings'
    if head != 'settings':
        return head
    if any(mark in sid for mark in _LANGUAGE):
        return 'language'
    if sid == 'introdb_manual_buttons' or sid.startswith(_PLAYER):
        return 'player'
    from . import cloud_look
    if sid.startswith(_LOOK) or sid in cloud_look.EXTRA:
        return 'look'
    return 'settings'


def off():
    """The groups this TV keeps its own."""
    from . import hub_client
    kept = hub_client.state().get('take_off') or ()
    return frozenset(k for k in kept if k in KEYS)


def set_off(names):
    from . import hub_client
    hub_client.save(take_off=[k for k in KEYS if k in names])


def paused():
    """v5.10.687: this TV stands out of the sync altogether (the user, 30 Dec 2026): nothing of it goes to the other
    TVs and nothing of theirs comes here. The other TVs go on among themselves."""
    from . import hub_client
    return bool(hub_client.state().get('sync_paused'))


def pause_menu():
    """The switch. Back on, the user says whose setup counts: this TV has gone its own way meanwhile."""
    from . import cloud_sync, hub_client
    from .hub_client import _note, _t
    from .homeui.options import choose
    if not paused():
        hub_client.save(sync_paused=True)
        _note(_t('وقفت المزامنة من هذا الجهاز ✓', 'This device no longer syncs ✓'))
        return
    pick = choose(_t('رجوع المزامنة', 'Sync again'), [
        (_t('خذ إعدادات أجهزتي', "Take my other TVs' setup"), _t('اللي تغيّر هنا وقت الإيقاف يروح', 'What changed here meanwhile is replaced')),
        (_t('خل إعدادات هذا الجهاز وأرسلها', "Keep this TV's setup and send it"), _t('توصل لباقي أجهزتك', 'It goes to your other TVs'))])
    if pick < 0:
        return
    if pick == 0:
        cloud_sync.save_state({})           # as a first sync: the account's copy wins, nothing of this TV is sent
    hub_client.save(sync_paused=False)
    from . import cloud_profile
    cloud_profile._round()
    _note(_t('رجعت المزامنة ✓', 'Syncing again ✓'))


def trim(data):
    """A setup's body (cloud_profile.collect) without what this TV does not take."""
    closed = off()
    if not closed:
        return data
    data = dict(data)
    parts = {}
    for part, body in (data.get('parts') or {}).items():
        body = dict(body)
        for field, kind in (('settings', 's'), ('files', 'f')):
            if isinstance(body.get(field), dict):
                body[field] = dict((k, v) for k, v in body[field].items() if group('%s:%s:%s' % (part, kind, k)) not in closed)
        for field in ('favorites', 'playback'):
            if field in body and group('%s:%s' % (part, field)) in closed:
                body.pop(field)
        parts[part] = body
    data['parts'] = parts
    if isinstance(data.get('kodi'), dict):
        data['kodi'] = dict((k, v) for k, v in data['kodi'].items() if group('kodi:' + k) not in closed)
    if isinstance(data.get('skin'), dict):
        skin = dict(data['skin'])
        for field, kind in (('strings', 's'), ('bools', 'b')):
            if isinstance(skin.get(field), dict):
                skin[field] = dict((k, v) for k, v in skin[field].items() if group('skin:%s:%s' % (kind, k)) not in closed)
        data['skin'] = skin
    return data


def summary():
    from .hub_client import _t
    kept = [_t(g[1], g[2]) for g in GROUPS if g[0] in off()]
    if not kept:
        return _t('ياخذ كل شي', 'Takes everything')
    return _t('ما ياخذ: %s', 'Does not take: %s') % _t('، ', ', ').join(kept)


def menu():
    """One row a group; OK turns it on or off for this TV."""
    from .hub_client import _t
    from .homeui.options import choose
    at = -1
    while True:
        closed = set(off())
        rows = [(('○ ' if g[0] in closed else '✓ ') + _t(g[1], g[2]),
                 _t('خاص بهذا التلفزيون', 'This TV keeps its own') if g[0] in closed else _t(g[3], g[4])) for g in GROUPS]
        at = choose(_t('وش ياخذ هذا التلفزيون', 'What this TV takes'), rows, preselect=at,
                    subtitle=_t('✓ ياخذه من DexCloud', '✓ taken from DexCloud'))
        if at < 0:
            return
        closed.symmetric_difference_update((KEYS[at],))
        set_off(closed)
