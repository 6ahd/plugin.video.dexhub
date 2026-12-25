"""Element-based player controls shared by the TV menus and phone settings."""
import xbmcgui

GROUPS = {
    'loading': ('بدء التشغيل', 'Playback start', ('player_loading_art',)),
    # v5.10.417: the capsule at the top when a video or another source starts
    'capsule': ('بطاقة التصنيف', 'Rating card',
                ('player_capsule', 'player_capsule_when', 'player_capsule_place', 'player_capsule_time')),
    # v5.10.676: the format logos (format_panel.py)
    'format': ('شعارات الصيغ', 'Format logos',
               ('format_show', 'format_style', 'format_imax', 'format_osd', 'format_place', 'format_size', 'format_time')),
    'logo': ('شعار العمل · Clear logo', 'Clear logo',
             ('player_show_clearlogo', 'player_logo_size', 'player_logo_position')),
    'studio': ('شعار الاستديو', 'Studio logo',
               ('player_show_studio', 'player_studio_size', 'player_studio_position')),
    'plot': ('الوصف · Plot', 'Plot',
             ('player_show_plot', 'player_plot_size', 'player_plot_width', 'player_plot_scroll')),
    'badges': ('شارات الجودة · Badges', 'Quality badges',
               ('player_badges_visible', 'player_badges_size', 'player_badges_place',
                'player_badges_opacity', 'player_badges_brightness')),
    'info': ('البيانات والتقييمات', 'Metadata and ratings',
             ('player_show_metadata', 'player_show_ratings', 'parents_guide')),   # v5.10.416 (GitHub #21)
}


def text(ar, en):
    from .i18n import is_english
    return en if is_english() else ar


# v5.10.676: the format logos: where they show, and their look
FORMAT_VALUES = {'format_show': {'off': ('مطفية', 'Off'), 'info': ('صفحة المعلومات', 'Info page'), 'player': ('أول الفيلم', 'When a film starts'),
                                 'both': ('صفحة المعلومات وأول الفيلم', 'Info page and when a film starts')},
                 'format_style': {'silver': ('زجاج غامق فضي', 'Dark glass and silver'), 'line': ('زجاجي', 'Glass'), 'codec': ('معدني · Codec Logos', 'Steel · Codec Logos')}}


def label(value, key=''):
    if value in FORMAT_VALUES.get(key, {}):
        return text(*FORMAT_VALUES[key][value])
    labels = {'true': ('مفعّل', 'On'), 'false': ('مطفأ', 'Off'),
              'normal': ('متوسط', 'Medium'), 'small': ('صغير', 'Small'),
              'large': ('كبير', 'Large'), 'short': ('مختصر', 'Compact'),
              'wide': ('عريض', 'Wide'), 'auto': ('تلقائي', 'Auto'),
              'original': ('أصلي', 'Original'), 'solid': ('واضح', 'Solid'),
              'soft': ('هادئ', 'Soft'), 'above_info': ('فوق البيانات', 'Above details'),
              'top_left': ('أعلى اليسار', 'Top left'), 'top_right': ('أعلى اليمين', 'Top right'),
              'top_center': ('أعلى بالنص', 'Top centre'), 'clock': ('تحت الساعة', 'Under the clock'), '4': ('4 ثواني', '4 s'), '6': ('6 ثواني', '6 s'),
              '10': ('10 ثواني', '10 s'), '15': ('15 ثانية', '15 s'),
              '20': ('20 ثانية', '20 s'), '30': ('30 ثانية', '30 s'),
              'both': ('أول التشغيل ومع OK', 'At start and with OK'), 'start': ('أول التشغيل', 'At start'),
              'ok': ('مع OK', 'With OK'), 
              'bottom_left': ('أسفل اليسار', 'Bottom left'), 'bottom_right': ('أسفل اليمين', 'Bottom right'),
              'title': ('مع العنوان', 'With the title'), 'seekbar': ('فوق شريط التقدم', 'Above seek bar'), 'info': ('تحت البيانات', 'Under details')}
    return text(*labels[value]) if value in labels else value


def show(group):
    from . import ui_preferences as prefs
    ar, en, keys = GROUPS[group]
    selected = 0
    while True:
        items = [xbmcgui.ListItem(label=text(*prefs.OPTIONS[k][2:]),
                                  label2=label(prefs.value(k), k) + ('%' if k.endswith('opacity') else ''),
                                  offscreen=True) for k in keys]
        selected = xbmcgui.Dialog().select(text(ar, en), items, useDetails=True, preselect=selected)
        if selected < 0:
            return
        prefs.edit(keys[selected], text)
