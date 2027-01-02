# -*- coding: utf-8 -*-
"""The Dex Hub control centre (v5.10.198): the Home's menu, by section.

skin.dexhub's Menu and the add-on Home's Menu open it (open_centre). The
sections are on the left: Home, Metadata, Accounts and sources, Player,
Look and System; the section's entries are cards on the right, each with
its current value and a line on what it does.

  open    the centre closes and its key goes back to the caller
          (skinui.actions.menu, homeui.window._menu_popup), which opens the
          page as before; keys the caller does not know run their route
          (launch)
  pick    a choice over the centre; the card shows the new value
  toggle  on or off at once (a switch on the card)
  run     a dialog of its own over the centre (the metadata source, the
          TMDb key, the focus colour, clearing the metadata cache)

Values are read from one settings snapshot as the centre opens; the few
that need more (the linked accounts, an add-on's name) are read on a thread
and fill their cards a moment later.

v5.10.694: dexhub_centre.xml (tools/settings/page_xml.py). Every section has its colour, the long ones
show their options in groups under tabs (GROUPS), the panel lists the choices, the switch between Basic
and All stands under the sections, and the search row lists what was changed.
"""
import os
import re
import threading
import time

import xbmc
import xbmcaddon
import xbmcgui

from .rtl_lists import RtlWindow

ADDON_ID = 'plugin.video.dexhub'
SECTIONS, TABS, ENTRIES = 100, 150, 200
A_BACK = {9, 10, 92, 216, 247, 257, 275, 61448, 61467}
LAST_PROP = 'dexhub.control.section'
ENTRY_PROP = 'dexhub.control.entry'     # v5.10.358: the entry last opened
OPEN_PROP = 'dexhub.control.open'       # v5.10.656: the centre is on screen (it is modal)
PAGE_PROP = 'dexhub.control.page'       # v5.10.656: a route run over it asks it to step aside
HERE_ARG = 'dh_cc=1'                    # a route run over the centre (plugin.py's hook)


def install_route_hook(argv):
    """v5.10.656: in a route run over the control centre (HERE_ARG), a page
    (ActivateWindow / ReplaceWindow) waits for the centre to step aside: Kodi
    refuses a window while a modal dialog is up. Dialogs show over it as they are."""
    if HERE_ARG not in ' '.join(str(a) for a in (argv or [])):
        return
    real = xbmc.executebuiltin
    home = xbmcgui.Window(10000)

    def step_aside():
        if not home.getProperty(OPEN_PROP):
            return
        home.setProperty(PAGE_PROP, '1')
        monitor = xbmc.Monitor()
        end = time.time() + 5.0
        while home.getProperty(OPEN_PROP) and time.time() < end:
            if monitor.waitForAbort(0.05):
                return
        # its closing (and the list that asked) still count as modal for a moment
        end = time.time() + 3.0
        while xbmc.getCondVisibility('System.HasModalDialog') and time.time() < end:
            if monitor.waitForAbort(0.05):
                return
        monitor.waitForAbort(0.1)

    def executebuiltin(command, *args, **kwargs):
        if str(command).strip().lower().startswith(('activatewindow', 'replacewindow')):
            step_aside()
        return real(command, *args, **kwargs)
    xbmc.executebuiltin = executebuiltin

# (key, kind, icon, title, line, where); where: '' everywhere, 'skin' in
# skin.dexhub, 'addon' outside it, 'player' in skin.dexhub or Arctic Fuse 3,
# 'coreelec' on CoreELEC
SECTION_LIST = (('theme', 'palette', 'الثيم والمظهر', 'الثيم والألوان والزجاج والتحديد', (('interface_fonts', 'open', 'tags', 'خط الواجهة وحجمه', 'من إعدادات كودي، أو خط من ملفاتك', ''), ('screensaver', 'open', 'moon', 'شاشة التوقف', 'سينما أو سبوتلايت أو قائمتك أو أخبار السينما، مع معاينة', ''), ('glass_focus', 'open', 'sliders', 'الزجاج والتحديد', 'تشغيل الزجاج ولون التحديد وحركته', ''), ('theme', 'open', 'palette', 'أشكال الثيمات والألوان', 'معاينة الثيمات واختيار الألوان', ''), ('focus_colour', 'run', 'palette', 'لون التحديد', 'لون المؤشر في السكين ونوافذ كودي', 'skin'), ('focus_text', 'pick', 'tags', 'الكتابة على التحديد', 'تلقائي حسب اللون أو أبيض أو داكن', 'skin'), ('kodi_focus', 'pick', 'sliders', 'شكل التحديد', 'داخله وحلقته: داخل داكن وحلقة ملونة في الشريط مثل البروفايل، أو تعبئة بلون التحديد أو أبيض أو لون العمل', 'skin'), ('header_look', 'pick', 'sliders', 'شكل الهيدر', 'كبسولات، أو نظيف بدون كبسولات، أو شريط زجاجي واحد بظل وحافة مضيئة', 'skin'), ('ui_motion', 'pick', 'wand-magic-sparkles', 'حركة الواجهة', 'غنية: الرئيسية تفتح بتكبير خفيف، الهيدر ينزل بعدها، والتبويب المحدد يرتد', 'skin'), ('amoled', 'toggle', 'moon', 'أسود كامل AMOLED', 'خلفية الصفحات سوداء تمامًا', 'skin'), ('glow', 'pick', 'wand-magic-sparkles', 'إضاءة الصفحات', 'هادئة أو قوية أو بدون', 'skin'), ('page_tone', 'pick', 'palette', 'لون خلفية الصفحات', 'يتبع لون العمل، أو كحلي أو أسود أو لون ثيمك أو غيرها، لصفحة الكوليكشن وصفحة العمل', 'skin'), ('art_rotate', 'pick', 'images', 'تبديل البوسترات والخلفيات', 'صور مختلفة من TMDb لكل عمل كل فترة، مثل Apple TV ونتفلكس', ''), ('focus_glow', 'toggle', 'wand-magic-sparkles', 'إضاءة حول البطاقة المحددة', 'هالة خفيفة بلون التحديد', 'skin'), ('background_style', 'pick', 'display', 'نمط الخلفية', 'خلفية كاملة أو سينمائية أو هادئة أو داكنة', ''), ('clean_look', 'toggle', 'wand-magic-sparkles', 'مظهر نظيف', 'تحديد أبيض، سطر المعلومات كلام بدون كبسولات ملونة، وأسماء الصفوف مختصرة', 'skin'), ('focus_motion', 'pick', 'wand-magic-sparkles', 'حركة التحديد', 'تكبير أو رفع أو قفزة أو إضاءة', ''), ('category_theme', 'open', 'sliders', 'كل خيارات الثيم والمظهر', 'الخيارات التفصيلية لهذا القسم', ''))), ('home', 'house', 'الرئيسية والصفوف', 'التخطيط والتنقّل والبطاقات والبانر', (('home_layout_mode', 'pick', 'display', 'وضع الواجهة', 'Dex Hub أو Cinematic أو Abyss، بصورة لكل واحد', 'skin'), ('abyss_tone', 'pick', 'palette', 'ألوان Abyss', 'Ink وSlate وAltair وFrost وBoreal، تتغير على طول', 'abyss'), ('ui_direction', 'pick', 'display', 'اتجاه الواجهة', 'تلقائي حسب لغة Dex Hub، أو من اليمين أو من اليسار: الشريط والهيرو والصفوف', 'tv'), ('nav_position', 'pick', 'list-ul', 'مكان تبويبات الأقسام', 'شريط علوي أو قائمة جانبية', 'classic'), ('nav_icons', 'toggle', 'list-ul', 'القائمة الجانبية أيقونات فقط', 'ما تنفتح بالكلمات لما تروح لها', 'classic'), ('nav_autohide', 'toggle', 'circle-xmark', 'إخفاء القائمة عند التمرير', 'الشريط العلوي أو القائمة الجانبية تختفي لما تنزل للصفوف وترجع لما تطلع أو تروح يسار', 'classic'), ('nav_focus_open', 'toggle', 'circle-dot', 'فتح الأقسام بالتمرير', 'القسم ينفتح لما توقف على أيقونته ثانية، بدون ضغط', 'skin'), ('nav_names', 'toggle', 'list-ul', 'أسماء الأقسام', 'أسماء بجانب أيقونات الشريط', 'classic'), ('bar_sections', 'open', 'list-ul', 'أقسام الشريط', 'إخفاء أي قسم، أو قسم جديد باسمك وكتالوجاتك', ''), ('bar_order', 'open', 'sliders', 'ترتيب أيقونات الشريط', 'فوق وتحت في القائمة الجانبية، ونفس الترتيب في الشريط العلوي', ''), ('bar_addons', 'toggle', 'shapes', 'زر الإضافات في الشريط', 'يفتح إضافات كودي بضغطة؛ يظهر لما يكون قسم الإضافات مخفي من الشريط، عشان ما يتكرر', 'skin'), ('bar_skin_back', 'toggle', 'arrow-rotate-left', 'زر الرجوع للسكين الثاني في الشريط', 'بجانب زر الطاقة، يرجعك لسكينك الثاني بضغطة', 'skin'), ('bar_weather', 'toggle', 'clock-rotate-left', 'الطقس في لوحة التنبيهات', 'يظهر لما تفتح الجرس، إذا فيه إضافة طقس مفعّلة في إعدادات كودي', 'skin'), ('bar_sysinfo', 'toggle', 'gauge-high', 'حرارة المعالج والرام', 'تظهر في لوحة التنبيهات لما تفتح الجرس', 'skin'), ('folder_view', 'pick', 'sliders', 'طريقة فتح الكوليكشن', 'تبويبات (الكل، Top 10…) وصف واحد مثل المنصات، أو صفوف بوسترات', ''), ('follow_rows', 'toggle', 'layer-group', 'الصفوف التابعة عند الوقوف', 'فتح الكوليكشن المحدد في صف تحته؛ التحكم متاح لكل صف', ''), ('follow_works', 'toggle', 'film', 'توصيات الأعمال في صف تابع', 'للأفلام والمسلسلات؛ معطّل افتراضيًا ويمكن تفعيله لكل صف', ''), ('search', 'open', 'search', 'بحث', 'أفلام ومسلسلات وأشخاص من كل مصادرك', ''), ('search_modes', 'toggle', 'search', 'أزرار اللغات في كيبورد البحث', 'EN وعربي و123 جنب الحروف؛ بدونها تجي الأرقام آخر الصف', ''), ('layout', 'open', 'table-cells-large', 'أشكال الصفوف والكتالوجات', 'شكل كل صف وترتيبه وحجمه', ''), ('catalogs', 'open', 'layer-group', 'إدارة الكتالوجات والمجموعات', 'اختيار الكتالوجات وترتيب المجموعات', ''), ('new_rows', 'toggle', 'circle-xmark', 'صفوف جديدة مخفية', 'تنتظرك في ترتيب الصفحة', ''), ('group_recs', 'toggle', 'layer-group', 'تجميع التوصيات', '«لأنك شاهدت» في صف واحد', ''), ('community', 'open', 'users', 'Dex Community', 'كتالوجات جاهزة تضيفها بضغطة', ''), ('dexworld_rows', 'open', 'layer-group', 'صفوف DexWorld', 'شبكات ومنصات واستوديوهات في الرئيسية والأفلام والمسلسلات، أو بدون', ''), ('refresh', 'open', 'arrows-rotate', 'تحديث الرئيسية', 'جلب الصفوف من جديد', ''), ('bg_settle', 'toggle', 'image', 'الخلفية تتبع التحديد بعد التوقف', 'خلفية الرئيسية تتغير لما توقف على العمل، فالتنقل أخف', 'skin'), ('card_style', 'pick', 'layer-group', 'عناوين البطاقات', 'على الصورة أو تحتها أو بدون', ''), ('poster_logo', 'toggle', 'image', 'بوسترات بشعار العمل', 'البوستر أغمق شوي وشعار العمل واضح عليه من تحت، مثل Apple TV', 'skin'), ('title_look', 'open', 'clapperboard', 'شكل صفحة العمل', 'كلاسيكي بالبوستر أو بدونه أو سينمائي، والأقسام صفحة وحدة أو تبويبات', 'skin'), ('title_style', 'pick', 'image', 'عنوان العمل', 'شعار العمل أو نص', ''), ('spotlight', 'run', 'clapperboard', 'أعمال السبوت لايت', 'الصف اللي تجي منه أعمال السبوت لايت في هذا القسم، أو بدون', 'skin'), ('spot_count', 'run', 'clapperboard', 'عدد أعمال السبوت لايت', 'من 5 إلى 20 عمل', 'skin'), ('spot_section', 'toggle', 'display', 'سبوت لايت كامل', 'لما تطلع للسبوت لايت تنزل الصفوف تحت ويصير العمل قدامك مثل Arctic Fuse 3', 'skin'), ('row_dim', 'pick', 'display', 'تعتيم الصفوف', 'الصفوف غير المحددة', ''), ('watched_titles', 'pick', 'circle-xmark', 'الأفلام اللي شفتها', 'عادية أو باهتة أو مخفية في صفوف الرئيسية؛ متابعة المشاهدة والمكتبة والبحث ما تتأثر', ''), ('row_source', 'toggle', 'tags', 'إظهار مصدر الصف', 'From بجانب عنوان الصف', ''), ('season_names', 'toggle', 'tags', 'أسماء المواسم', 'الموسم 1: Murder House بدل الموسم 1', ''), ('rating_inline', 'toggle', 'star', 'التقييم في سطر التفاصيل', 'بعد التصنيفات والسنة والمدة بدل سطر لحاله', ''), ('compact_hero', 'toggle', 'display', 'هيرو الصفين أصغر', 'أزرار وأسماء صفوف أصغر ونبذة أعرض في وضع الصفين', 'classic'), ('kenburns', 'toggle', 'image', 'تحريك الخلفيات', 'حركة بطيئة للصورة خلف العمل', ''), ('focus_gif', 'toggle', 'film', 'الصور المتحركة', 'صور GIF للأعمال اللي فيها', ''), ('carousel', 'toggle', 'clapperboard', 'تدوير البانر', 'التنقل التلقائي بين الأعمال', ''), ('plot_scroll', 'toggle', 'sliders', 'تحريك النبذة', 'تمرير النبذة الطويلة', ''), ('hide_plot', 'toggle', 'circle-xmark', 'إخفاء النبذة', 'واجهة أبسط مع عنوان العمل وتفاصيله', ''), ('hero_shuffle', 'toggle', 'clapperboard', 'خلط أعمال البانر', 'ترتيب جديد كل يوم من نفس الكتالوج', ''), ('category_home', 'open', 'sliders', 'كل خيارات الرئيسية والصفوف', 'الخيارات التفصيلية لهذا القسم', ''))), ('trailers', 'clapperboard', 'التريلر', 'التشغيل التلقائي والصوت والجودة وملء الشاشة', (('trailers', 'pick', 'clapperboard', 'التريلرات', 'متى يبدأ تريلر العمل المحدد', ''), ('trailer_sound', 'toggle', 'film', 'صوت التريلر', 'التريلر بصوته أو صامت', ''), ('theme_music', 'toggle', 'film', 'الموسيقى الخلفية', 'موسيقى العمل تشتغل بهدوء في صفحته، وتوقف مع التريلر والتشغيل', ''), ('theme_music_volume', 'pick', 'film', 'مستوى الموسيقى الخلفية', 'صوت كودي ينزل لهذا المستوى وقت الموسيقى ويرجع بعدها', ''), ('trailer_volume', 'pick', 'film', 'مستوى صوت التريلر', 'من 0 إلى 100؛ يرجع صوت المشاهدة بعد التريلر', ''), ('trailer_place', 'pick', 'clapperboard', 'مكان التريلر', 'خلف الصفحة، أو داخل البطاقة المحددة وهي مفتوحة في صفها', ''), ('trailer_clean', 'toggle', 'circle-xmark', 'تريلر بدون كتابة', 'الشعار والتصنيفات والتقييمات تختفي وقت التريلر وترجع مع أي زر', ''), ('immersive_after', 'pick', 'clapperboard', 'ملء الشاشة بعد', 'بعد كم ثانية يملأ التريلر الشاشة وتختفي الصفوف', 'classic'), ('category_trailers', 'open', 'sliders', 'كل خيارات التريلر', 'الخيارات التفصيلية لهذا القسم', ''))), ('player', 'circle-play', 'المشغّل', 'التشغيل وأزرار المشغّل وشكله والحلقة التالية', (('audio_tracks', 'open', 'sliders', 'الصوت والفيديو', 'مسارات الصوت والصورة والترجمة وتفضيلات التشغيل', ''), ('ppi_page', 'pick', 'gauge-high', 'زر PPI في المشغل', 'يفتح صفحة Dex Hub أو TinyPPI', 'player'), ('player_element_capsule', 'run', 'sliders', 'التصنيف الرقابي عند بداية التشغيل', 'تفعيل بطاقة التصنيف ووقت ظهورها ومكانها ومدتها', ''), ('player_element_loading', 'run', 'image', 'خلفية وشعار أثناء التحميل', 'انتقال ناعم للفيديو عند توفر أول إطار؛ يحتاج سكين Dex Hub المحدث', 'skin'), ('player_element_logo', 'run', 'image', 'شعار العمل · Clear logo', 'إظهار الشعار وحجمه ومكانه', 'player'), ('player_element_studio', 'run', 'image', 'شعار الاستديو', 'إظهار الشعار وحجمه وزاوية عرضه', 'player'), ('player_element_plot', 'run', 'list-ul', 'الوصف · Plot', 'حجم الخط وعرض الوصف والتمرير', 'player'), ('player_element_badges', 'run', 'tags', 'شارات الجودة · Badges', 'الحجم والمكان والشفافية والوضوح', 'player'), ('player', 'open', 'circle-play', 'خيارات المشغل', 'الشعار والتقييمات وسطر المعلومات', 'player'), ('osd_buttons', 'open', 'circle-play', 'أزرار المشغل وشكله', 'الأزرار وترتيبها مع معاينة النمط واللون', 'player'), ('format_show', 'pick', 'tags', 'شعارات الصيغ', 'شعار الصورة والصوت والطبقة: مطفية، أو في صفحة المعلومات، أو أول الفيلم', 'player'), ('format_style', 'pick', 'palette', 'شكل شعارات الصيغ', 'زجاجي أو معدني', 'player'), ('format_imax', 'toggle', 'film', 'شعار IMAX', 'يظهر مع الشعارات إذا اسم الملف فيه IMAX', 'player'), ('format_osd', 'toggle', 'film', 'شعارات الصيغ مع قائمة المشغل', 'شريط الشعارات تحت الساعة كل ما فتحت القائمة', 'player'), ('player_element_format', 'run', 'sliders', 'شعارات الصيغ أول الفيلم', 'مكانها وحجمها وكم ثانية تجلس', 'player'), ('osd_preset', 'pick', 'wand-magic-sparkles', 'شكل جاهز للمشغل', 'Nuvio وApple TV وNetflix وغيرها بضغطة', 'player'), ('osd_style', 'pick', 'display', 'نمط شريط المشغل', 'كلاسيكي أو زجاجي أو سينمائي أو بسيط', 'player'), ('osd_dim', 'pick', 'sliders', 'تعتيم خلفية المشغل', 'من شفاف بدون ظل إلى 95%', 'player'), ('osd_area', 'pick', 'sliders', 'مكان ظل المشغل', 'تحت الشريط أو فوق وتحت أو بدون', 'player'), ('osd_scrim', 'pick', 'palette', 'لون ظل المشغل', 'أسود أو لون الثيم أو العمل أو لون تختاره', 'player'), ('osd_buttons_bg', 'pick', 'circle-dot', 'خلفية أزرار المشغل', 'بدون أو شكل خفيف أو إطار', 'player'), ('osd_shape', 'pick', 'circle-dot', 'شكل المؤشر في المشغل', 'دائرة أو مربع أو حلقة أو خط أو نقطة أو شفاف', 'player'), ('osd_icons', 'pick', 'shapes', 'أيقونات المشغل', 'ممتلئة أو لونين أو عريضة أو رفيعة', 'player'), ('osd_accent', 'pick', 'palette', 'لون المشغل', 'أبيض أو لون الثيم أو يتبع العمل المشغّل', 'player'), ('badges_visible', 'toggle', 'sliders', 'إظهار رموز الجودة في المشغّل', 'إخفاؤها أو إرجاعها دون تغيير حزمة الرموز', ''), ('badges_brightness', 'pick', 'sliders', 'وضوح رموز الجودة', 'واضح بلا تعتيم أو هادئ', ''), ('badges', 'open', 'tags', 'رموز الجودة', 'في المشغل والسيرفرات والروابط', ''), ('episodes', 'open', 'forward-step', 'الحلقات والتخطي', 'الحلقة التالية وتخطي المقدمة', ''), ('credits_panel', 'pick', 'forward-step', 'شاشة نهاية الحلقة', 'الحلقة التالية أو أعمال مشابهة مع بداية التترات', ''), ('after_play', 'pick', 'circle-play', 'شاشة بعد التشغيل', 'متى تطلع: وين وقفت، وحفظ مشاهدتك، والتقييم والحلقة التالية', ''), ('after_play_time', 'pick', 'clock-rotate-left', 'مدة شاشة بعد التشغيل', 'تظل لين تقفلها، أو تختفي لحالها بعد وقت', ''), ('category_player', 'open', 'sliders', 'كل خيارات المشغّل', 'الخيارات التفصيلية لهذا القسم', ''))), ('metadata', 'image', 'الميتاداتا والصور', 'المصادر واللغة والبوسترات والشعارات والتقييمات', (('metadata_refresh', 'toggle', 'arrows-rotate', 'تحديث الميتاداتا تلقائيًا', 'استكمال البيانات وتحديث التقييم وحالة المسلسل دوريًا', ''), ('image_quality', 'run', 'image', 'جودة الصور', 'الخلفيات والبوسترات: عادية، أو عالية 1080 للأجهزة القوية', ''), ('meta_source', 'run', 'database', 'مصدر الميتاداتا والصور', 'للكتالوجات وصفحات الأعمال', ''), ('meta_lang', 'pick', 'language', 'لغة الميتاداتا', 'لغة القصص والشعارات', ''), ('server_meta', 'pick', 'server', 'ميتاداتا السيرفرات', 'Plex وEmby وJellyfin وSilo', ''), ('tmdb_key', 'run', 'key', 'مفتاح TMDb', 'مفتاحك الخاص يسرّع الصفحات', ''), ('mdblist_key', 'run', 'key', 'مفتاح MDBList', 'التقييمات كاملة: IMDb وRotten Tomatoes وMetacritic وTrakt وLetterboxd', ''), ('posters', 'open', 'images', 'مصدر البوسترات', 'بوسترات الكتالوجات كلها', ''), ('logos', 'open', 'image', 'الشعارات والخلفيات', 'Fanart.tv وClearLogo', ''), ('ratings', 'toggle', 'star', 'تعزيز التقييمات', 'التقييمات وشعار الشبكة', ''), ('ratings_pick', 'run', 'star', 'التقييمات الظاهرة', 'اختار اللي يظهر: IMDb وRotten Tomatoes وMetacritic وغيرها', ''), ('meta_refresh', 'run', 'arrows-rotate', 'مسح كاش الميتاداتا', 'البيانات والصور من جديد', ''), ('category_metadata', 'open', 'sliders', 'كل خيارات الميتاداتا والصور', 'الخيارات التفصيلية لهذا القسم', ''))), ('sources', 'server', 'مصادر التشغيل', 'إضافات البحث والفلترة وترتيب روابط التشغيل', (('title_rail', 'toggle', 'list-ul', 'المصادر في صفحة العمل مثل Flix', 'بطاقات تحت زر التشغيل بشعار الإضافة والجودة، وتفتح المصادر على إضافتها', ''), ('title_rail_page', 'pick', 'layer-group', 'صفحة نسخ البطاقة', 'Dex Glass الجديدة فوق صفحة العمل، أو صفحة المصادر السابقة', ''), ('sources_style', 'pick', 'list-ul', 'ثيم البحث والمصادر', 'Prism أو مختصرة أو Halo أو كلاسيكي أو Aura أو Flix أو Dex Glass', ''), ('playback', 'open', 'gauge-high', 'طريقة التشغيل', 'أول رابط أو قائمة المصادر', ''), ('source_behavior', 'open', 'list-check', 'المصادر وسلوك التشغيل', 'الترتيب والفلترة والاستئناف', ''), ('auto_next', 'toggle', 'arrows-rotate', 'جرّب المصدر اللي بعده', 'لو الرابط ما اشتغل يجرب لين 3 مصادر، مع نافذة إلغاء', ''), ('source_addons', 'open', 'list-check', 'إضافات البحث عن المصادر', 'الإضافات اللي يسألها البحث، ومنها Fen Light وUmbrella', ''), ('nas', 'open', 'server', 'الـNAS وروابط SMB', 'أفلامك ومسلسلاتك في الـNAS أو SMB تطلع مع المصادر', ''), ('usenet', 'open', 'server', 'Usenet: مزودك ومفهرساتك', 'مزود NNTP ومفهرسات Newznab، والتشغيل من المزود مباشرة', ''), ('debrid', 'open', 'server', 'Debrid: Real-Debrid وAllDebrid وTorBox وPremiumize', 'اربط حسابك بالباركود والتورنت يشتغل منه مباشرة', ''), ('easynews', 'open', 'server', 'EasyNews', 'سجّل دخول حسابك وملفاته تطلع مع المصادر', ''), ('add_source', 'open', 'circle-plus', 'إضافة مصدر', 'رابط إضافة Stremio أو Nuvio', ''), ('category_sources', 'open', 'sliders', 'كل خيارات مصادر التشغيل', 'الخيارات التفصيلية لهذا القسم', ''))), ('subtitles', 'comment-dots', 'الترجمة', 'البحث واللغة والتصفية والمزامنة', (('subtitles', 'open', 'closed-captioning', 'الترجمة', 'اللغة والمزامنة التلقائية', ''), ('autosync_sound', 'toggle', 'closed-captioning', 'المزامنة على كلام الفيلم', 'لما ما فيه ترجمة داخل الفيديو نطابق على صوته', ''), ('sync_share', 'toggle', 'closed-captioning', 'المزامنة المشتركة', 'ترجمة انضبطت عند غيرك لنفس النسخة تنضبط عندك، وتشارك تصحيحاتك (التوقيت بس)', ''), ('category_subtitles', 'open', 'sliders', 'كل خيارات الترجمة', 'الخيارات التفصيلية لهذا القسم', ''))), ('ai_section', 'wand-magic-sparkles', 'الذكاء الاصطناعي', 'البحث والمقترحات وترجمة الترجمة، ولكل وحدة خدمتها ونموذجها', (('ai_search', 'run', 'search', 'البحث بالذكاء الاصطناعي', 'تكتب وصف في البحث وتطلع لك أعمال تناسبه', ''), ('ai_lists', 'run', 'wand-magic-sparkles', 'المقترحات وقوائم AI', '«مقترحات لك» من اللي شفته، وصفوف من وصف تكتبه', ''), ('ai_subtitles', 'run', 'language', 'ترجمة الترجمة', 'زر «ترجمة آلية»: Google Translate أو DexWorld أو خدمة AI', ''), ('ai_ocr', 'run', 'images', 'ترجمة من PGS', 'ترجمة الصور (PGS) تنقرا نص على جهازك ثم تنترجم', ''), ('ai_metadata', 'run', 'language', 'ترجمة الميتاداتا', 'قصة العمل بلغتك لما TMDb ما عنده ترجمتها', ''), ('ai_services', 'run', 'key', 'الخدمات والمفاتيح', 'Groq وGemini وOpenAI وClaude وDexWorld وأي عنوان', ''), ('ai_sent', 'run', 'circle-dot', 'وش ينرسل لكل خدمة', 'البيانات اللي تطلع من جهازك لكل ميزة', ''))), ('accounts', 'user-gear', 'الحسابات والمزامنة', 'الربط وإدارة الحسابات والمزامنة والمشاهدة الجماعية', (('quick_setup', 'open', 'wand-magic-sparkles', 'الإعداد السريع', 'أربع خطوات: الحسابات والتشغيل والشكل وجهازك', ''), ('phone', 'open', 'mobile', 'إعداد من الجوال', 'امسح الباركود وجهّز كل شي من جوالك', ''), ('phone_remote', 'run', 'mobile', 'الجوال كريموت', 'امسح الباركود: جوالك يصير ريموت ولوحة كتابة للتلفزيون', ''), ('phone_list', 'run', 'mobile', 'جوالاتك', 'الجوالات اللي تتحكم بالتلفزيون، وانسَ أي واحد منها', ''), ('setup', 'open', 'user-gear', 'الحسابات', 'Nuvio وStremio وTrakt والسيرفرات', ''), ('sources', 'open', 'link', 'صفحة المصادر', 'كل مصدر وحالته في صفحة وحدة', ''), ('nuvio', 'open', 'id-card', 'مزامنة Nuvio', 'الهوم والمجموعات ومتابعة المشاهدة', ''), ('trakt', 'open', 'clock-rotate-left', 'Trakt', 'سجل المشاهدة والمزامنة', ''), ('hub_extra', 'open', 'star', 'DexCloud', 'شكلك في حسابك، صفوف أسرع، ومشاهدة جماعية', ''), ('party', 'open', 'users', 'مشاهدة جماعية', 'تتفرجون مع بعض، كل واحد على تلفزيونه', ''), ('category_accounts', 'open', 'sliders', 'كل خيارات الحسابات والمزامنة', 'الخيارات التفصيلية لهذا القسم', ''))), ('library', 'list-check', 'المكتبة والمتابعة', 'المفضلة والقوائم وسجل المشاهدة والحلقات', (('library', 'open', 'list-check', 'فتح مكتبتي', 'كل المحفوظات وقوائم المشاهدة حسب المصدر', ''), ('follow', 'open', 'clock-rotate-left', 'نشاط المشاهدة', 'متابعة المشاهدة والحلقة التالية والقادم', ''), ('my_opens', 'pick', 'list-check', 'زر «مكتبتي» في الشريط', 'الصفحة اللي يفتحها: اللوحة أو المكتبة كاملة أو نشاط المشاهدة', ''), ('downloads', 'open', 'download', 'التحميلات', 'تابع التحميلات وشغّلها واحذفها', ''), ('library_split', 'toggle', 'table-cells-large', 'فصل الأفلام والمسلسلات في المكتبة', 'صف للأفلام وصف للمسلسلات لكل مصدر', ''), ('watching', 'open', 'clock-rotate-left', 'متابعة المشاهدة والحلقة التالية', 'المصدر وحسابات التقدم وشكل البطاقات', ''), ('continue_split', 'run', 'table-cells-large', 'متابعة المشاهدة في الرئيسية', 'صف واحد للكل أو صفين: أفلام ومسلسلات', ''), ('follow_order', 'pick', 'sliders', 'ترتيب متابعة المشاهدة', 'في الرئيسية وفي متابعتي', ''), ('episode_art', 'pick', 'image', 'صور الحلقات', 'صورة الحلقة نفسها بدل صورة المسلسل', ''), ('spoiler_blur', 'toggle', 'images', 'تمويه الحلقات اللي ما شفتها', 'صور الحلقات الجاية في صفحة العمل تطلع مموّهة عشان ما تحرق الأحداث', ''), ('episode_titles', 'pick', 'tags', 'أسماء الحلقات', 'اسم الحلقة بدل «الحلقة 3»', ''), ('follow_merge', 'toggle', 'layer-group', 'دمج الخدمات', 'العمل مرة وحدة ولو كان في أكثر من خدمة', ''), ('nextup_unaired', 'toggle', 'clock-rotate-left', 'الحلقات اللي ما نزلت', 'في الحلقة التالية مع يوم نزولها، أو تختفي لين تنزل', ''), ('lib_sort', 'pick', 'list-ul', 'ترتيب المفضلة وقوائم المشاهدة', 'في المكتبة وفي متابعتي', ''), ('trakt_smart', 'toggle', 'arrows-rotate', 'مزامنة Trakt الذكية', 'يجلب من Trakt بس لما يتغير شي فيه', ''), ('reminders', 'toggle', 'clock-rotate-left', 'تذكير بالحلقات الجديدة', 'إشعار يوم ما تنزل حلقة من مسلسل تتابعه', ''), ('category_library', 'open', 'sliders', 'كل خيارات المكتبة والمتابعة', 'الخيارات التفصيلية لهذا القسم', ''))), ('live', 'display', 'IPTV والسيرفرات', 'القنوات وVOD ودليل البرامج ومكتبات السيرفرات', (('servers', 'toggle', 'server', 'قسم السيرفرات', 'Plex وEmby وJellyfin وSilo في الرئيسية', ''), ('category_live', 'open', 'sliders', 'كل خيارات IPTV والسيرفرات', 'الخيارات التفصيلية لهذا القسم', ''))), ('skin', 'brush', 'السكين واللغة', 'السكين المؤقت والتبديل واللغة والحجم والأصوات', (('temporary_skin', 'toggle', 'brush', 'سكين Dex Hub مؤقت', 'يتغير عند فتح الإضافة ويرجع لسكينك عند الخروج', ''), ('ss_preload', 'toggle', 'moon', 'تجهيز الرئيسية وقت شاشة التوقف', 'الصفوف والصور تتجهز والجهاز فاضي، فترجع للرئيسية وهي جاهزة', 'skin'), ('back_exit', 'toggle', 'power-off', 'الرجوع من القائمة يسأل عن الخروج', 'زر الرجوع على الشريط العلوي أو القائمة الجانبية يسألك تطلع من كودي', 'skin_exit'), ('size', 'open', 'up-right-and-down-left-from-center', 'حجم الواجهة والبطاقات', 'من 50% إلى 200%؛ وضع Dex Hub TV يعرض البوسترات أصغر شوي مثل التطبيق', ''), ('ui_sounds', 'run', 'sliders', 'أصوات التنقل', 'نقرة ناعمة مثل Apple TV، أو أصوات كودي، أو بدون', ''), ('skin_pick', 'open', 'brush', 'تغيير السكين', 'أي سكين مثبت على طول', ''), ('skin_back', 'open', 'arrow-rotate-left', 'الرجوع للسكين السابق', 'السكين اللي كان قبل Dex Hub', 'skin'), ('skin_back_menu', 'toggle', 'arrow-rotate-left', 'الرجوع للسكين السابق في قائمة الطاقة', 'زر في قائمة الإيقاف يرجعك لسكينك السابق بضغطة', 'skin'), ('skin', 'open', 'brush', 'سكين Dex Hub', 'يصير Dex Hub سكين كودي', 'addon'), ('category_skin', 'open', 'sliders', 'كل خيارات السكين واللغة', 'الخيارات التفصيلية لهذا القسم', ''))), ('maintenance', 'gears', 'الصيانة والنسخ الاحتياطي', 'الأداء والكاش والتشخيص والنسخ والاستعادة', (('speed', 'open', 'bolt', 'وضع السرعة', 'إعداد الخفة للبحث والتشغيل بضغطة', ''), ('diagnostics', 'open', 'stethoscope', 'التشخيص', 'حالة المصادر والاتصال', ''), ('report_problem', 'run', 'stethoscope', 'بلّغ عن مشكلة', 'سجل كودي بدون بياناتك، برابط ترسله لنا', ''), ('backup', 'open', 'box-archive', 'النسخ الاحتياطي', 'كل الإعداد أو أجزاء منه، وترجّعه متى ما تبي', ''), ('clear_cache', 'open', 'broom', 'مسح الكاش', 'كاش الصفحات والطلبات', ''), ('category_maintenance', 'open', 'sliders', 'كل خيارات الصيانة والنسخ الاحتياطي', 'الخيارات التفصيلية لهذا القسم', ''))), ('system', 'power-off', 'كودي والخروج', 'إضافات كودي وإعداداته والخروج وإعادة التشغيل', (('kodi_addons', 'open', 'shapes', 'إضافات كودي', 'فتح قسم الإضافات من كودي', ''), ('leave_dexhub', 'open', 'arrow-rotate-left', 'الخروج من Dex Hub والرجوع لسكيني', 'استعادة السكين الأصلي', 'temporary'), ('classic', 'open', 'list-ul', 'قائمة Dex Hub', 'كل أقسام الإضافة في قائمة', ''), ('kodi', 'open', 'kodi', 'إعدادات كودي', 'النظام والصوت والشاشة', ''), ('power', 'open', 'power-off', 'إيقاف التشغيل', 'إطفاء أو إعادة تشغيل الجهاز', ''), ('android', 'open', 'circle-dot', 'إعادة التشغيل إلى أندرويد', 'تشغيل أندرويد الجهاز', 'coreelec'), ('category_system', 'open', 'sliders', 'كل خيارات كودي والخروج', 'الخيارات التفصيلية لهذا القسم', ''))))

# Lightweight header switches: properties change without rebuilding the skin.
_HEADER_ROWS = (('nav_clock', 'toggle', 'clock-rotate-left', 'الساعة في الشريط', 'إظهار الساعة أو إخفاؤها بدون تغيير ترتيب الأقسام', ''),
                ('nav_weather', 'toggle', 'cloud-sun', 'الطقس مع الساعة', 'الحرارة ورمز السماء جنب الساعة، واضغط عليها تفتح الساعات الجاية', 'skin'),
                ('nav_box', 'toggle', 'table-cells-large', 'مربع واحد تحت الساعة', 'اضغط على الساعة يفتح لك الطقس والتنبيهات والحساب والخيارات والطاقة سوا، وتختفي أزرارها من الشريط', 'skin'),
                ('weather_city', 'open', 'location-dot', 'مدينة الطقس', 'تلقائي حسب الاتصال وتوقيت الجهاز، أو مدينة تختارها', 'skin'),
                ('alerts', 'toggle', 'comment-dots', 'التنبيهات وزر الجرس', 'إخفاء الجرس وإيقاف تنبيهات Dex Hub', ''))
_SOURCE_ROW = ('continue_provider', 'toggle', 'tags', 'مصدر العمل في متابعة المشاهدة', 'إظهار اسم المصدر تحت بطاقة العمل أو إخفاؤه', '')
def _beside_the_bar(rows):
    """The header's own switches stand after the bar's icon order, not at the end of the page."""
    at = next((n + 1 for n, row in enumerate(rows) if row[0] == 'bar_order'), len(rows))
    return rows[:at] + _HEADER_ROWS + rows[at:]


SECTION_LIST = tuple(row[:4] + (_beside_the_bar(row[4]) if row[0] == 'home' else row[4] + ((_SOURCE_ROW,) if row[0] == 'library' else ()),)
                     for row in SECTION_LIST)

# v5.10.694: a section's colour
TINTS = {'cc_search': '64748B', 'cc_more': '475569', 'theme': '8B5CF6', 'home': '3B82F6', 'trailers': 'E5484D', 'player': 'E08A1E', 'metadata': '12A594',
         'sources': '30A46C', 'subtitles': '0E9BB8', 'ai_section': 'A144AF', 'accounts': '5B6CFF', 'library': 'D6409F', 'live': '0284C7',
         'skin': 'EA6A2A', 'maintenance': '6B7A90', 'system': 'B4434F',
         'b_start': '5B6CFF', 'b_ai': 'A144AF', 'b_look': '8B5CF6', 'b_rows': '3B82F6', 'b_sources': '30A46C', 'b_play': 'E08A1E', 'b_system': '6B7A90'}
# the groups of a long section: (tab, the keys it holds); a key named in none goes to the last one
GROUPS = {
    'theme': (('الألوان', ('theme', 'focus_colour', 'page_tone', 'background_style', 'amoled', 'glow', 'clean_look')),
              ('التحديد', ('kodi_focus', 'focus_text', 'focus_glow', 'focus_motion', 'glass_focus')),
              ('الواجهة', ('header_look', 'ui_motion', 'interface_fonts', 'art_rotate', 'screensaver'))),
    'home': (('الواجهة', ('home_layout_mode', 'abyss_tone', 'ui_direction', 'nav_position', 'nav_icons', 'nav_autohide', 'nav_names', 'nav_focus_open',
                          'folder_view', 'search', 'search_modes', 'refresh', 'category_home')),
             ('الشريط', ('bar_sections', 'bar_order', 'nav_clock', 'nav_weather', 'nav_box', 'weather_city', 'alerts', 'bar_addons', 'bar_skin_back',
                         'bar_weather', 'bar_sysinfo')),
             ('الصفوف', ('layout', 'catalogs', 'new_rows', 'group_recs', 'dexworld_rows', 'community', 'follow_rows', 'follow_works', 'row_source', 'row_dim')),
             ('البطاقات', ('card_style', 'poster_logo', 'watched_titles', 'season_names', 'focus_gif')),
             ('البانر', ('spotlight', 'spot_count', 'spot_section', 'hero_shuffle', 'carousel', 'kenburns', 'bg_settle', 'compact_hero', 'rating_inline',
                         'plot_scroll', 'hide_plot')),
             ('صفحة العمل', ('title_look', 'title_style'))),
    'player': (('التشغيل', ('audio_tracks', 'player', 'episodes', 'credits_panel', 'after_play', 'after_play_time', 'ppi_page', 'category_player')),
               ('الشكل', ('osd_preset', 'osd_style', 'osd_buttons', 'osd_icons', 'osd_accent', 'osd_shape', 'osd_buttons_bg', 'osd_dim', 'osd_area', 'osd_scrim')),
               ('أول الفيلم', ('player_element_loading', 'player_element_logo', 'player_element_studio', 'player_element_plot', 'player_element_badges',
                               'player_element_capsule')),
               ('الشعارات', ('format_show', 'format_style', 'format_imax', 'format_osd', 'player_element_format', 'badges_visible', 'badges', 'badges_brightness'))),
    'metadata': (('المصدر', ('meta_source', 'meta_lang', 'server_meta', 'metadata_refresh', 'meta_refresh', 'category_metadata')),
                 ('الصور', ('image_quality', 'posters', 'logos')), ('التقييمات', ('ratings', 'ratings_pick', 'mdblist_key', 'tmdb_key'))),
    'sources': (('المصادر', ('source_addons', 'debrid', 'usenet', 'easynews', 'nas', 'add_source')),
                ('السلوك', ('playback', 'source_behavior', 'auto_next', 'category_sources')), ('الشكل', ('sources_style', 'title_rail', 'title_rail_page'))),
    'accounts': (('الحسابات', ('quick_setup', 'setup', 'trakt', 'nuvio', 'hub_extra', 'sources', 'party', 'category_accounts')),
                 ('الجوال', ('phone', 'phone_remote', 'phone_list'))),
    'library': (('المكتبة', ('library', 'follow', 'downloads', 'my_opens', 'library_split', 'lib_sort', 'follow_merge', 'trakt_smart', 'category_library')),
                ('المتابعة', ('watching', 'continue_split', 'follow_order', 'continue_provider', 'nextup_unaired', 'reminders')),
                ('الحلقات', ('episode_art', 'spoiler_blur', 'episode_titles'))),
}


def groups(sid, entries):
    """[(tab, its entries)] of a section: one without a name for a short section. Every entry is in one."""
    named = GROUPS.get(sid)
    if not named:
        return [('', list(entries))]
    by_key = dict((e[0], e) for e in entries)
    out = [(tab, [by_key.pop(k) for k in keys if k in by_key]) for tab, keys in named]
    if by_key:
        out[-1][1].extend(e for e in entries if e[0] in by_key)
    out = [row for row in out if row[1]]
    return out if len(out) > 1 else [('', list(entries))]


# open entries the callers leave to their route
ROUTES = {'debrid': 'debrid_setup', 'usenet': 'usenet_setup', 'easynews': 'easynews_setup', 'bar_sections': 'bar_sections', 'title_look': 'skin_title_look', 'bar_order': 'bar_order', 'dexworld_rows': 'dexworld_rows', 'quick_setup': 'quick_setup', 'interface_fonts': 'interface_fonts', 'weather_city': 'weather_city', 'audio_tracks': 'av_settings', 'glass_focus': 'appearance_options', 'leave_dexhub': 'temporary_skin_exit', 'phone': 'phone_setup', 'add_source': 'add_provider', 'library': 'home_library', 'follow': 'home_follow', 'downloads': 'downloads', 'watching': 'simple_watching', 'nuvio': 'simple_open_page&target=nuvio_sync_menu', 'trakt': 'simple_trakt', 'playback': 'playback_mode', 'source_behavior': 'simple_source_behavior', 'source_addons': 'source_addons', 'nas': 'nas_setup', 'subtitles': 'setup_subtitles', 'subtrans': 'subtitle_trans_service', 'episodes': 'simple_episode_controls', 'posters': 'poster_pick_global', 'logos': 'simple_fanarttv', 'speed': 'setup_stability', 'diagnostics': 'setup_diagnostics', 'backup': 'backup_menu', 'hub_extra': 'hub_extra', 'party': 'party', 'clear_cache': 'clear_cache', 'osd_buttons': 'osd_buttons', 'category_player': 'preferences_player', 'category_trailers': 'preferences_trailers', 'category_theme': 'preferences_theme', 'category_home': 'preferences_home', 'category_metadata': 'preferences_metadata', 'category_sources': 'preferences_sources', 'category_subtitles': 'preferences_subtitles', 'category_accounts': 'preferences_accounts', 'category_library': 'preferences_library', 'category_live': 'preferences_live', 'category_skin': 'preferences_skin', 'category_maintenance': 'preferences_maintenance', 'category_system': 'preferences_system', 'kodi_addons': 'open_kodi_addons', 'theme': 'theme_select', 'catalogs': 'simple_nuvio_collections'}

# v5.10.656: open entries whose route is a page (the centre steps aside for them)
PAGE_ENTRIES = ('catalogs', 'library', 'follow', 'downloads', 'kodi_addons', 'leave_dexhub')

# v5.10.694: entries of the Menu (skinui/actions.py) that show dialogs: they too open over the centre
OVER_ENTRIES = ('layout', 'community', 'setup', 'player', 'badges', 'size', 'screensaver', 'power', 'skin_pick')

TRAILER_STEPS = ((0, 'فوري'), (1, 'بعد ثانية'), (2, 'بعد ثانيتين'), (3, 'بعد 3 ثوانٍ'),
                 (5, 'بعد 5 ثوانٍ'), (8, 'بعد 8 ثوانٍ'))
# (setting, [(value, label)]) of the pick entries kept in one setting
PICKS = {'format_show': ('format_show', (('off', 'مطفية'), ('info', 'صفحة المعلومات'), ('player', 'أول الفيلم'), ('both', 'صفحة المعلومات وأول الفيلم'))), 'format_style': ('format_style', (('silver', 'زجاج غامق فضي'), ('line', 'زجاجي'), ('codec', 'معدني · Codec Logos'))), 'my_opens': ('my_library_page', (('dashboard', 'لوحة مكتبتي'), ('library', 'المكتبة كاملة'), ('watching', 'نشاط المشاهدة'))), 'after_play': ('after_play_screen', (('always', 'دايمًا'), ('finished', 'لما تخلص الحلقة أو الفيلم'), ('stopped', 'لما توقف قبل النهاية'), ('off', 'مطفية'))), 'after_play_time': ('after_play_timeout', (('0', 'تظل لين تقفلها'), ('10', '10 ثواني'), ('20', '20 ثانية'), ('30', '30 ثانية'), ('60', 'دقيقة'))), 'theme_music_volume': ('theme_music_volume', (('60', '60%'), ('20', '20%'), ('35', '35%'), ('50', '50%'), ('70', '70%'), ('100', '100%'))), 'art_rotate': ('art_rotation', (('daily', 'يومياً'), ('6h', 'كل 6 ساعات'), ('session', 'كل ما يشتغل كودي'), ('off', 'ثابتة · صور المصدر'))), 'ppi_page': ('player_ppi_page', (('dexhub', 'صفحة Dex Hub'), ('tiny', 'TinyPPI'))), 'folder_view': ('homeui_folder_view', (('catalogs', 'تبويبات الكتالوجات وصف واحد'), ('rows', 'صفوف بوسترات الكتالوجات'))), 'badges_brightness': ('player_badges_brightness', (('solid', 'واضح بلا تعتيم'), ('soft', 'هادئ'))), 'title_style': ('homeui_title_style', (('logo', 'شعار العمل'), ('text', 'نص'))), 'background_style': ('homeui_background_style', (('cinematic', 'سينمائي'), ('soft', 'هادئ'), ('dark', 'داكن'), ('fullscreen', 'خلفية كاملة'))), 'home_layout_mode': ('homeui_layout_mode', (('cinema', 'Cinematic'), ('abyss', 'Abyss'), ('dexhub_tv', 'Dex Hub'))), 'abyss_tone': ('abyss_tone', (('ink', 'Ink'), ('slate', 'Slate'), ('altair', 'Altair'), ('frost', 'Frost'), ('boreal', 'Boreal'))), 'nav_position': ('homeui_nav_position', (('top', 'أعلى الشاشة'), ('side', 'قائمة جانبية'))), 'trailer_volume': ('homeui_trailer_volume', (('0', '0%'), ('5', '5%'), ('10', '10%'), ('15', '15%'), ('20', '20%'), ('25', '25%'), ('30', '30%'), ('35', '35%'), ('40', '40%'), ('45', '45%'), ('50', '50%'), ('55', '55%'), ('60', '60%'), ('65', '65%'), ('70', '70%'), ('75', '75%'), ('80', '80%'), ('85', '85%'), ('90', '90%'), ('95', '95%'), ('100', '100%'))), 'trailer_place': ('homeui_trailer_mode', (('background', 'خلفية الشاشة'), ('card', 'داخل البطاقة'))), 'immersive_after': ('homeui_immersive_delay', (('4', 'بعد 4 ثوانٍ'), ('6', 'بعد 6 ثوانٍ'), ('8', 'بعد 8 ثوانٍ'), ('10', 'بعد 10 ثوانٍ'), ('12', 'بعد 12 ثانية'), ('16', 'بعد 16 ثانية'), ('20', 'بعد 20 ثانية'))), 'meta_lang': ('homeui_metadata_language', (('Auto', 'تلقائي (لغة الواجهة)'), ('Arabic', 'العربية'), ('English', 'English'))), 'server_meta': ('server_metadata', (('0', 'من السيرفر أولاً'), ('1', 'من المصدر المختار'))), 'card_style': ('homeui_card_style', (('Overlay', 'على الصورة'), ('Below', 'تحت الصورة'), ('None', 'بدون عناوين'))), 'focus_motion': ('homeui_focus_motion', (('tvos', 'Apple TV · تكبير ورفع وظل'), ('zoom', 'تكبير ناعم'), ('lift', 'رفع للأعلى'), ('pop', 'قفزة'), ('glow', 'إضاءة فقط'))), 'row_dim': ('homeui_row_dim', (('light', 'خفيف'), ('off', 'بدون'), ('strong', 'قوي'))), 'watched_titles': ('homeui_watched', (('normal', 'عادية'), ('dim', 'باهتة'), ('hide', 'مخفية'))), 'follow_order': ('follow_order', (('recent', 'آخر مشاهدة أولاً'), ('almost', 'الأقرب للنهاية أولاً'), ('oldest', 'الأقدم أولاً'))), 'lib_sort': ('library_sort', (('added', 'وقت الإضافة'), ('title', 'الاسم'), ('year', 'السنة'))), 'episode_art': ('continue_episode_art', (('off', 'صورة المسلسل'), ('started', 'الحلقات اللي بدأتها'), ('all', 'كل الحلقات'))), 'credits_panel': ('credits_panel', (('auto', 'مع التترات'), ('end', 'آخر الحلقة'), ('off', 'بدون'))), 'episode_titles': ('episode_titles', (('all', 'كل الحلقات'), ('started', 'الحلقات اللي بدأتها'), ('off', 'الرقم فقط'))), 'sources_style': ('sources_row_style', (('full', 'Prism · سطور الإضافة كاملة بشاراتك'), ('compact', 'مختصرة · بشاراتك والتقييمات تحت الصورة'), ('halo', 'Halo · جاهز بشاراته'), ('classic', 'كلاسيكي · كل التقييمات فوق'), ('aura', 'Aura · زجاج فوق الخلفية وتفاصيل الملف'), ('flix', 'Flix · بطاقات بتحديد أبيض'), ('glass', 'Dex Glass · لوح زجاجي فوق صفحة العمل'))), 'osd_style': ('player_osd_style', (('classic', 'كلاسيكي'), ('glass', 'زجاجي'), ('cinematic', 'سينمائي'), ('minimal', 'بسيط'))), 'osd_shape': ('player_osd_shape', (('circle', 'دائرة'), ('square', 'مربع مثل Apple TV'), ('ring', 'حلقة دائرية'), ('line', 'خط تحت الأيقونة'), ('dot', 'نقطة تحت الأيقونة'), ('soft', 'دائرة شفافة'), ('pill', 'كبسولة باسم الزر · مثل Dex Hub TV'))), 'osd_dim': ('player_osd_dim', (('0', 'شفاف بدون ظل'), ('15', '15%'), ('30', '30%'), ('50', '50%'), ('55', '55% مثل Flix'), ('60', '60%'), ('70', '70%'), ('80', '80% مثل Nuvio'), ('85', '85%'), ('95', '95%'))), 'osd_area': ('player_osd_area', (('bottom', 'تحت الشريط فقط'), ('both', 'فوق وتحت مثل Nuvio'), ('none', 'بدون ظل · شفاف'))), 'osd_scrim': ('player_osd_scrim', (('auto', 'أسود بلمسة من لون المشغل'), ('black', 'أسود'), ('theme', 'لون خلفية الثيم'), ('artwork', 'يتبع ألوان العمل المشغّل'), ('navy', 'كحلي'), ('plum', 'بنفسجي غامق'), ('wine', 'عنابي'), ('forest', 'أخضر غامق'), ('slate', 'رمادي أزرق'), ('warm', 'بني دافئ'))), 'osd_buttons_bg': ('player_osd_buttons', (('none', 'بدون خلفية'), ('soft', 'شكل خفيف خلف كل زر'), ('outline', 'إطار حول كل زر'), ('glass', 'قرص زجاجي · مثل Dex Hub TV'))), 'title_rail_page': ('title_sources_page', (('glass', 'Dex Glass · لوح زجاجي فوق صفحة العمل'), ('theme', 'صفحة المصادر السابقة (ثيمك)'))), 'osd_icons': ('player_osd_icons', (('fill', 'ممتلئة · مثل Apple TV'), ('duo', 'لونين · ظل خفيف داخلها'), ('bold', 'خطوط عريضة'), ('line', 'خطوط رفيعة (السابقة)'))), 'osd_preset': ('player_osd_preset', (('custom', 'مخصص (اختياراتك)'), ('dhtv', 'Dex Hub TV'), ('dex', 'Dex · شفاف مثل Flix'), ('nuvio', 'Nuvio'), ('appletv', 'Apple TV'), ('netflix', 'على طريقة Netflix'), ('infuse', 'على طريقة Infuse'), ('plex', 'على طريقة Plex'), ('disney', 'على طريقة Disney+'), ('artwork', 'ألوان العمل'), ('clean', 'شفاف ونظيف'), ('theme', 'ألوان الثيم'))), 'osd_accent': ('player_osd_accent', (('white', 'أبيض'), ('theme', 'لون الثيم'), ('artwork', 'يتبع العمل المشغّل'), ('violet', 'بنفسجي'), ('blue', 'أزرق'), ('cyan', 'سماوي'), ('green', 'أخضر'), ('gold', 'ذهبي'), ('orange', 'برتقالي'), ('red', 'أحمر'), ('pink', 'وردي')))}
# v5.10.299: the skin's own looks (skin strings; the theme is published again at once)
#   key: (skin string, ((value, label), ...)); '' is the skin's default (Skin.Reset)
FOCUS_LOOK = 'dh.focuslook'      # v5.10.638: no skin string of its own (skin_value / set_skin_string)
_RELOAD = {'skin': False}         # a look whose pictures the skin fixes as it loads: ReloadSkin as the centre closes


def skin_value(string):
    """A skin string as the centre's choices name it (the focus look from its two strings)."""
    if string == FOCUS_LOOK:
        colour = (xbmc.getInfoLabel('Skin.String(dh.kodifocus)') or '').strip().lower() or 'white'
        if (xbmc.getInfoLabel('Skin.String(dh.focusring)') or '').strip().lower() == 'off':
            return colour
        return 'ring:' + colour
    return (xbmc.getInfoLabel('Skin.String(%s)' % string) or '').strip().lower()


SKIN_PICKS = {
    # v5.10.675 / skin 3.28.275: the Home header's look and the interface's motion (skin
    # tools/header_look.py), read while the skin runs: no reload
    'header_look': ('dh.headlook', (('', 'كبسولات'), ('clean', 'نظيف بدون كبسولات'), ('glass', 'شريط زجاجي واحد'))),
    'ui_motion': ('dh.motion', (('', 'عادية'), ('rich', 'غنية'))),
    'focus_text': ('dh.ontext', (('', 'تلقائي حسب اللون'), ('white', 'أبيض'), ('dark', 'داكن'))),
    'glow': ('dh.glow', (('', 'هادئة'), ('vivid', 'قوية'), ('off', 'بدون'))),
    # v5.10.448: the colour of the pages drawn like the sources page (the
    # collection page, the title page); skin.dexhub's DhPageTone
    'title_layout': ('dh.titlelayout', (('', 'كلاسيكي'), ('cinematic', 'سينمائي'), ('abyss', 'Abyss'))),
    'page_tone': ('dh.pagetone', (('', 'كحلي'), ('artwork', 'يتبع لون العمل'), ('theme', 'لون خلفية الثيم'), ('black', 'أسود'),
                                  ('plum', 'بنفسجي غامق'), ('wine', 'عنابي'), ('forest', 'أخضر غامق'),
                                  ('slate', 'رمادي أزرق'), ('warm', 'بني دافئ'))),
    # v5.10.624: the skin reads '' as white; 'artwork' = ring and glow in the title's colour (Dex Hub Home)
    # v5.10.638: the focus look is its inside and its ring: a ring in the focus colour round dark
    # glass as the profile's (Skin.String(dh.focusring) empty, the default), or filled as before
    # ('off'); the colour stays Skin.String(dh.kodifocus). One choice, two skin strings (FOCUS_LOOK).
    'kodi_focus': (FOCUS_LOOK, (('ring:accent', 'داخل داكن وحلقة بلون التحديد، مثل البروفايل'),
                                ('ring:white', 'داخل داكن وحلقة بيضاء'),
                                ('ring:artwork', 'داخل داكن وحلقة بلون العمل'),
                                ('accent', 'تعبئة بلون التحديد'), ('white', 'تعبئة بيضاء مثل Nuvio'),
                                ('artwork', 'تعبئة بلون العمل'))),
    # v5.10.625: Dex Hub TV's look right to left as Nuvio in Arabic (skinui/rtl_rows.py)
    'ui_direction': ('dh.direction', (('', 'تلقائي حسب اللغة'), ('rtl', 'من اليمين لليسار'), ('ltr', 'من اليسار لليمين'))),
}
#   key: (skin string, its value when on, on by default)
SKIN_TOGGLES = {'amoled': ('dh.amoled', 'on', False),
                # v5.10.625: Dex Hub TV's look on the Home (skin tools/tv_look.py), on unless switched off
                'tv_look': ('dh.tvlook', '', True), 'focus_glow': ('dh.focusglow', '', True),
                # v5.10.552: posters a little darker with the work's logo clear on them
                'poster_logo': ('dh.posterlogo', 'on', False),
                # v5.10.556: the title page's sections as tabs (skin tools/s556/title_tabs.py)
                'title_tabs': ('dh.titletabs', 'on', False),
                # v5.10.554 / skin 3.28.223: the top bar's right side (the user's notes)
                'bar_addons': ('dh.bar.addons', 'on', True), 'bar_skin_back': ('dh.bar.skinback', 'on', False),
                'bar_weather': ('dh.bar.weather', 'on', True), 'bar_sysinfo': ('dh.bar.sysinfo', 'on', False)}
# v5.10.452: Basic is four short sections of the everyday entries (picked by
# key from SECTION_LIST, so an entry is the same in both modes); the last
# card of each switches to All options, SECTION_LIST's sections (kept in the
# add-on's settings, control_advanced)
BASIC_SECTIONS = (
    # v5.10.576: DexCloud and the AI and TMDb keys join the start; Debrid,
    # EasyNews, backups, the player's buttons and episodes, and the Apple TV
    # player (its own build only: a key a device lacks is left out) join theirs
    ('b_start', 'wand-magic-sparkles', 'البداية', 'الإعداد السريع والحسابات وDexCloud والمفاتيح',
     ('quick_setup', 'setup', 'hub_extra', 'phone', 'mdblist_key', 'tmdb_key')),
    # v5.10.588: AI is a section of its own: each feature with its service and model
    ('b_ai', 'wand-magic-sparkles', 'الذكاء الاصطناعي', 'البحث والمقترحات وترجمة الترجمة، ولكل وحدة خدمتها ونموذجها',
     ('ai_search', 'ai_lists', 'ai_subtitles', 'ai_ocr', 'ai_metadata', 'ai_services', 'ai_sent')),
    ('b_look', 'palette', 'الشكل', 'الثيم وشكل الرئيسية وصفحة العمل والحجم',
     ('home_layout_mode', 'abyss_tone', 'ui_direction', 'theme', 'poster_logo', 'title_look', 'size')),
    # v5.10.543: rows and sources have sections of their own in Basic
    ('b_rows', 'table-cells-large', 'الصفوف والكتالوجات', 'ترتيبها وإخفاؤها وشكلها، وأقسام الشريط',
     ('layout', 'bar_sections', 'bar_order', 'bar_addons', 'bar_skin_back', 'bar_weather', 'bar_sysinfo',
      'catalogs', 'dexworld_rows', 'community', 'refresh')),
    ('b_sources', 'server', 'مصادر التشغيل', 'الإضافات والديبريد وUsenet والـNAS وطريقة التشغيل',
     ('playback', 'source_addons', 'debrid', 'usenet', 'easynews', 'nas', 'add_source', 'source_behavior',
      'sources_style', 'title_rail', 'title_rail_page')),
    ('b_play', 'circle-play', 'التشغيل', 'الصوت والترجمة وأزرار المشغّل والحلقات والتريلر',
     ('tv_player', 'audio_tracks', 'subtitles', 'osd_buttons', 'osd_preset', 'osd_icons', 'badges', 'badges_visible',
      'episodes', 'trailers')),     # v5.10.613: the player's badges in Basic (the user did not find them)
    ('b_system', 'gears', 'النظام', 'النسخ الاحتياطي والكاش والتشخيص وكودي والخروج',
     ('kodi_addons', 'backup', 'clear_cache', 'diagnostics', 'leave_dexhub', 'skin', 'kodi', 'power', 'android')),
)
# a section of All options asked for by name opens in Basic as the one that
# holds its everyday entries; the others open All options for that time
BASIC_OF = {'accounts': 'b_start', 'theme': 'b_look', 'home': 'b_look', 'skin': 'b_look', 'player': 'b_play',
            'trailers': 'b_play', 'subtitles': 'b_play', 'sources': 'b_sources', 'maintenance': 'b_system',
            'system': 'b_system', 'ai_section': 'b_ai'}
# v5.10.451: choices shown as pictures (resources/media/looks/<key>_<value>_<rev>.jpg,
# drawn by tools/draw_previews.py)
# with a line each, so the difference is seen before choosing
PREVIEW_LINES = {
    'title_layout': {'': 'البوستر جنب المعلومات، والمواسم والحلقات تحتها',
                     'cinematic': 'الخلفية بملء الصفحة، أزرار زجاج، والمعلومات يسار',
                     'abyss': 'بوستر كبير، والأقسام تحت بعض'},
    'folder_view': {'catalogs': 'تبويبات الكتالوجات، وعناوين التبويب في صف واحد تحتها',
                    'rows': 'كل كتالوج صف بوسترات'},
    'sources_style': {'full': 'سطور الإضافة كاملة، والسطر المحدد يكبر، بشاراتك',
                      'compact': 'صفوف قصيرة بتحديد أبيض، بشاراتك، والتقييمات تحت الصورة',
                      'halo': 'شارات ملونة جاهزة وإطار متدرج',
                      'classic': 'التصميم السابق: البوستر يسار، الشعار وكل التقييمات فوق بكبسولات زجاج، ومجموعات المصادر',
                      'aura': 'الخلفية واضحة والألواح زجاج، كل مصدر بالكلام مع شاراته الملونة، وتفاصيل الملف المحدد كمربعات واسمه الكامل',
                      'flix': 'مثل Flix: خلفية بنفسجية، والنسخ بطاقات في عمودين',
                      'glass': 'Dex Glass: لوح زجاجي فوق صفحة العمل، شرائح ملونة وفلاتر فوق'},
}


def preview_cards(key, options, preselect, tr):
    """The gallery cards of a choice, or None when a picture is missing."""
    lines = PREVIEW_LINES.get(key)
    if not lines:
        return None
    folder = os.path.join(xbmcaddon.Addon(ADDON_ID).getAddonInfo('path'), 'resources', 'media', 'looks')
    cards = []
    for i, (value, label) in enumerate(options):
        image = os.path.join(folder, '%s_%s_%d.jpg' % (key, value or 'classic', LOOKS_REV))
        if not os.path.exists(image):
            return None
        cards.append((tr(label), 'current' if i == preselect else '', image, tr(lines.get(value, ''))))
    return cards


LOOKS_REV = 2        # in the pictures' names (Kodi keeps a picture by its path)
# v5.10.545: picks that rebuild the Home stay on OK (no Left/Right stepping)
# v5.10.555: and the sources theme: one Right on its row turned Halo into
# Classic (the box's log, 10 Nov 04:35: the search and the sources page came
# up as Classic until Halo was picked again from the list). In Arabic the
# sections sit on the right, so Right reads as "back to the sections".
NO_CYCLE = {'home_layout_mode', 'nav_position', 'meta_lang', 'sources_style'}
SEARCH = 'cc_search'             # v5.10.657: the search row on top of the sections
A_MENU = {117, 101}               # v5.10.657: a long OK / the Menu key: back to the default
MORE = 'cc_more'                 # the card that switches Basic and All options
ADVANCED_SETTING = 'control_advanced'
PICK_LINES = {
    'ppi_page': 'TinyPPI لازم تكون مثبتة، وإذا مو مثبتة تفتح صفحة Dex Hub',
    'osd_accent': '«يتبع العمل» ياخذ لون من صورة العمل اللي تشغله',
    'osd_dim': 'خلفية شريط المشغل: كل ما زادت النسبة صارت أغمق، وشفاف بدون ظل أبدًا',
    'osd_preset': 'يغير النمط والظل واللون والمؤشر والأزرار مرة وحدة، وتقدر تعدل كل واحد بعدها',
    'osd_scrim': 'الظل اللي فوق وتحت الشريط',
    'server_meta': 'السيرفر يعطي العنوان والقصة والصور، والناقص مثل الشعار من مصدرك',
    'meta_lang': 'القصص والشعارات بهذه اللغة إذا كانت متوفرة',
    'follow_order': 'صف متابعة المشاهدة في الرئيسية وأول قسم في متابعتي',
    'lib_sort': 'المفضلة وقوائم المشاهدة في المكتبة وفي متابعتي',
    'my_opens': 'اللوحة فيها اللي تتابعه والتقويم والأرقام، والمكتبة كاملة تعرض كل محفوظاتك على الشاشة كلها',
    'episode_art': 'في متابعة المشاهدة والحلقة التالية. «الحلقات اللي بدأتها» يخلي الحلقة القادمة بصورة المسلسل حتى ما تنكشف',
    'credits_panel': 'الفيديو يصغر في الزاوية وتطلع الحلقة التالية بعد عد تنازلي، وللأفلام أعمال مشابهة. «مع التترات» يبدأ مع فصل التترات أو قبل النهاية بقليل',
    'episode_titles': 'في البطاقات وقائمة حلقات الموسم. «الحلقات اللي بدأتها» يخلي اللي ما شفتها بالرقم حتى ما ينكشف شي',
}
TOGGLES = {'spoiler_blur': ('episode_spoiler_blur', 'false'), 'title_rail': ('title_sources_rail', 'false'), 'theme_music': ('theme_music', 'true'), 'autosync_sound': ('autosync_sound', 'true'), 'sync_share': ('sync_share', 'true'), 'auto_next': ('auto_next_source', 'true'), 'follow_works': ('homeui_follow_works', 'false'), 'follow_rows': ('homeui_follow_rows', 'false'), 'metadata_refresh': ('metadata_refresh', 'true'), 'temporary_skin': ('temporary_skin_on_launch', 'true'), 'title_poster': ('homeui_title_poster', 'true'), 'library_split': ('library_split_media', 'true'), 'badges_visible': ('player_badges_visible', 'true'), 'row_source': ('homeui_show_row_source', 'true'), 'plot_scroll': ('homeui_plot_scroll', 'true'), 'hide_plot': ('homeui_hide_plot', 'false'), 'rating_inline': ('homeui_rating_inline', 'true'), 'compact_hero': ('homeui_compact_hero', 'true'), 'nav_icons': ('homeui_nav_icons_only', 'false'), 'nav_autohide': ('homeui_nav_autohide', 'false'), 'nav_focus_open': ('homeui_nav_focus_open', 'false'), 'back_exit': ('homeui_back_exit', 'true'), 'skin_back_menu': ('homeui_skin_back_menu', 'true'), 'hero_shuffle': ('homeui_hero_shuffle', 'false'), 'clean_look': ('homeui_clean_look', 'true'), 'spot_section': ('homeui_spot_section', 'true'), 'ss_preload': ('homeui_ss_preload', 'true'), 'servers': ('show_servers', 'true'), 'bg_settle': ('homeui_bg_settle', 'true'), 'trailer_clean': ('homeui_trailer_clean', 'true'), 'carousel': ('homeui_carousel', 'true'), 'trailer_sound': ('homeui_trailer_sound', 'true'), 'ratings': ('metadata_badges', 'true'), 'nav_names': ('homeui_nav_names', 'false'), 'follow_merge': ('follow_merge', 'true'), 'nextup_unaired': ('nextup_show_unaired', 'true'), 'trakt_smart': ('trakt_smart_sync', 'true'), 'season_names': ('season_names', 'true'), 'reminders': ('episode_reminders', 'true'), 'new_rows': ('home_hide_new_rows', 'false'), 'group_recs': ('home_group_recs', 'false'), 'kenburns': ('homeui_kenburns', 'true'), 'focus_gif': ('homeui_focus_gif', 'true')}

TOGGLES.update({'search_modes': ('search_keyboard_modes', 'true'), 'nav_clock': ('homeui_show_clock', 'true'), 'nav_weather': ('homeui_weather', 'false'), 'nav_box': ('homeui_quick_box', 'false'), 'alerts': ('alerts_enabled', 'true'), 'continue_provider': ('continue_show_provider', 'true'), 'format_imax': ('format_imax', 'true'), 'format_osd': ('format_osd', 'false')})
SIZES = {'': 'عادي', 'large': 'كبير', 'xlarge': 'كبير جداً',
         'normal': 'عادي', 'extra large': 'كبير جداً'}
_SETTINGS = ('theme_music', 'theme_music_volume', 'homeui_folder_view', 'homeui_skin_back_menu', 'temporary_skin_on_launch', 'homeui_title_poster', 'homeui_nav_icons_only', 'homeui_nav_autohide', 'homeui_nav_focus_open', 'homeui_back_exit', 'homeui_immersive_delay', 'homeui_hero_shuffle', 'homeui_clean_look', 'homeui_spot_section', 'homeui_spot_count', 'homeui_spot_source', 'homeui_ss_preload', 'show_servers', 'homeui_bg_settle', 'homeui_trailer_clean', 'ratings_shown', 'library_split_media', 'player_badges_visible', 'player_badges_brightness', 'homeui_poster_scale', 'homeui_show_row_source', 'homeui_title_style', 'homeui_background_style', 'homeui_plot_scroll', 'homeui_hide_plot', 'homeui_rating_inline', 'homeui_compact_hero', 'homeui_carousel', 'homeui_layout_mode', 'homeui_nav_position', 'homeui_metadata_language', 'server_metadata', 'homeui_card_style', 'homeui_focus_motion',
             'homeui_row_dim', 'homeui_watched', 'homeui_trailer_sound', 'metadata_badges', 'homeui_nav_names', 'homeui_trailers',
             'homeui_trailer_delay', 'homeui_trailer_volume', 'homeui_trailer_mode', 'homeui_size', 'global_meta_source_id', 'global_meta_source_all',
             'tmdb_api_key', 'global_poster_source_id', 'follow_order', 'library_sort', 'follow_merge',
             'trakt_smart_sync', 'continue_episode_art', 'season_names', 'episode_titles', 'episode_reminders', 'credits_panel',
             'home_hide_new_rows', 'home_group_recs', 'homeui_kenburns', 'homeui_focus_gif',
             'player_osd_style', 'player_osd_dim', 'player_osd_accent', 'player_osd_shape', 'sources_row_style',
             'player_ppi_page', 'player_osd_scrim', 'player_osd_area', 'player_osd_buttons', 'player_osd_preset', 'player_osd_icons', 'title_sources_rail', 'title_sources_page')

_SETTINGS += ('homeui_show_clock', 'homeui_weather', 'homeui_quick_box', 'alerts_enabled', 'continue_show_provider')
_SETTINGS += ('after_play_screen', 'after_play_timeout')     # v5.10.657
_SETTINGS += ('abyss_tone', 'format_show', 'format_style', 'format_imax', 'format_osd')     # v5.10.676


def _addon():
    return xbmcaddon.Addon(ADDON_ID)


def in_order(options):
    """A choice of numbers from the least to the most (its default stands first where it is written)."""
    try:
        return tuple(sorted(options, key=lambda one: float(one[0]))) if len(options) > 2 else options
    except ValueError:
        return options


def _where():
    """What this place offers: skin.dexhub, Arctic Fuse 3, CoreELEC."""
    skin = xbmc.getSkinDir()
    try:
        from .. import power
        coreelec = bool(power.coreelec())
        appliance = bool(power.appliance())
    except Exception:
        coreelec = appliance = False
    try:
        mode = _addon().getSetting('homeui_layout_mode')
        tv, abyss = mode == 'dexhub_tv', mode == 'abyss'
    except Exception:
        tv = abyss = False
    return {'skin': skin == 'skin.dexhub', 'addon': skin != 'skin.dexhub',
            'player': skin in ('skin.dexhub', 'skin.arctic.fuse.3'), 'coreelec': coreelec, '': True,
            'temporary': bool(xbmcgui.Window(10000).getProperty('dexhub.temporary_skin.active')),
            'skin_exit': skin == 'skin.dexhub' and not appliance,     # v5.10.367
            # v5.10.627: options of the Dex Hub TV mode, and those only the other modes use
            'tv': skin == 'skin.dexhub' and tv, 'classic': skin == 'skin.dexhub' and not tv,
            'abyss': skin == 'skin.dexhub' and abyss}     # v5.10.687


def sections(basic=False):
    """[(id, icon, title, line, [entries])] that apply here (v5.10.452: Basic's
    four with basic=True)."""
    place = _where()
    out = []
    for sid, icon, title, line, entries in SECTION_LIST:
        shown = [e for e in entries if place.get(e[5], False)]
        if shown:
            out.append((sid, icon, title, line, shown))
    if not basic:
        return out
    by_key = dict((e[0], e) for _s, _i, _t, _l, entries in out for e in entries)
    picked = []
    for sid, icon, title, line, keys in BASIC_SECTIONS:
        shown = [by_key[k] for k in keys if k in by_key]
        if shown:
            picked.append((sid, icon, title, line, shown))
    return picked


def launch(key):
    """Run an open entry the caller does not handle itself (its route)."""
    route = ROUTES.get(key)
    if route and key in ('catalogs', 'downloads'):      # v5.10.661: the Downloads page
        xbmc.executebuiltin('ActivateWindow(Videos,plugin://%s/?action=%s,return)' % (ADDON_ID, route))
        return True
    if route:
        xbmc.executebuiltin('RunPlugin(plugin://%s/?action=%s)' % (ADDON_ID, route))
        return True
    return False


def write(setting, value):
    """One setting written the way the centre writes it (v5.10.286: shared
    with the phone setup page)."""
    if setting in ('homeui_show_clock', 'homeui_weather', 'homeui_quick_box', 'alerts_enabled', 'continue_show_provider'):
        from ..ui_preferences import set_value
        set_value(setting, value)
        return
    if setting in ('homeui_layout_mode', 'homeui_nav_position'):
        from ..home_preferences import write_setting
        write_setting(setting, value)
    elif setting in ('homeui_trailer_mode', 'homeui_trailer_volume', 'homeui_trailers', 'homeui_trailer_sound', 'homeui_trailer_delay'):
        from ..trailer_preferences import write_setting
        write_setting(setting, value)
    else:
        _addon().setSetting(setting, value)
    try:
        from ..settings_cache import invalidate
        invalidate()
        from ..ui_preferences import publish
        publish()
    except Exception:
        pass


def _skin_on(key):
    string, on_value, default = SKIN_TOGGLES[key]
    value = (xbmc.getInfoLabel('Skin.String(%s)' % string) or '').strip().lower()
    if default:
        # on unless switched off (focus_glow, and the bar's default-on switches)
        return value != 'off'
    return value == on_value if value else default


def set_skin_string(string, value):
    """v5.10.299: one of the skin's looks, shown at once: the string, then
    the theme published again (the skin and Dex Hub's windows read it)."""
    if string == FOCUS_LOOK:
        ring = value.startswith('ring:')
        colour = value.split(':', 1)[-1]
        was_ring = (xbmc.getInfoLabel('Skin.String(dh.focusring)') or '').strip().lower() != 'off'
        if ring != was_ring:
            _RELOAD['skin'] = True
        set_skin_string('dh.focusring', '' if ring else 'off')
        string, value = 'dh.kodifocus', colour
    if value:
        xbmc.executebuiltin('Skin.SetString(%s,%s)' % (string, value), True)
    else:
        xbmc.executebuiltin('Skin.Reset(%s)' % string, True)
    try:
        from .. import skin_theme
        skin_theme.publish_theme()
    except Exception:
        pass


def phone_values():
    """v5.10.286: the current value of every pick and toggle entry, for the
    phone setup page ({entry key: value})."""
    addon = _addon()
    out = {}
    for key, (setting, options) in PICKS.items():
        current = (addon.getSetting(setting) or options[0][0]).lower()
        out[key] = next((v for v, _l in options if v.lower() == current), options[0][0])
    for key, (setting, default) in TOGGLES.items():
        out[key] = (addon.getSetting(setting) or default).lower() == 'true'
    try:
        from .layout import continue_is_split
        out['continue_split'] = bool(continue_is_split())
    except Exception:
        out['continue_split'] = False
    return out


def apply_entry(key, value):
    """v5.10.286: a pick or toggle entry set to value, with the same follow-ups
    as on the TV. Returns True when the rows should be read again once the
    caller's dialogs close (the centre's refresh_after)."""
    if key in PICKS:
        setting, options = PICKS[key]
        value = str(value)
        if value not in [v for v, _l in options]:
            raise ValueError('bad value')
        write(setting, value)
        if setting.startswith('format_'):
            try:
                from .. import format_panel, ui_preferences as _prefs     # v5.10.676
                _prefs.publish()
                format_panel.after_write(setting, value)
            except Exception:
                pass
        if setting.startswith('player_osd_'):
            # v5.10.302: a ready look writes its parts; a part makes it custom
            try:
                from .. import osd_look
                osd_look.after_write(setting, value)
            except Exception:
                pass
        if key == 'episode_titles':
            try:
                from .. import episode_titles
                episode_titles.forget()
                import time as _time
                xbmcgui.Window(10000).setProperty('dhs.tp.rev.episodes', '%d' % int(_time.time() * 1000))
            except Exception:
                pass
        if key == 'server_meta':
            try:
                from ..meta_policy import refresh_server_rows
                refresh_server_rows()
            except Exception:
                pass
        if key == 'watched_titles':
            # v5.10.448: the rows are built again from what is kept (no new reads)
            try:
                from ..skinui import rows as _rows
                _rows.rebuild('watched')
            except Exception:
                pass
        return key in ('follow_order', 'lib_sort', 'episode_art', 'episode_titles')
    if key in TOGGLES:
        setting, default = TOGGLES[key]
        if isinstance(value, str):
            value = value.strip().lower() == 'true'
        was_on = (_addon().getSetting(setting) or default).lower() == 'true'
        write(setting, 'true' if value else 'false')
        if key in ('format_imax', 'format_osd'):
            try:
                from .. import format_panel, ui_preferences as _prefs     # v5.10.676
                _prefs.publish()
                format_panel.after_write(setting, 'true' if value else 'false')
            except Exception:
                pass
        if key == 'follow_rows':
            from ..skinui.common import ask_republish
            ask_republish('catalog settings changed')
        if key in ('new_rows', 'group_recs', 'row_source'):
            # v5.10.236: the Home's rows again with the new choice
            # (v5.10.286: and with or without their source line)
            from .layout import _skin_follows
            if key == 'new_rows' and was_on and not value:
                # turned off: turned on again later, it starts from the rows then shown
                try:
                    import xbmcvfs
                    from .layout import Layout
                    Layout(os.path.join(xbmcvfs.translatePath(_addon().getAddonInfo('profile')),
                                        'homeui')).forget_known()
                except Exception:
                    pass
            _skin_follows()
        if key == 'nextup_unaired':
            try:
                from ..nextup_logic import invalidate_nextup_cache
                invalidate_nextup_cache(xbmcgui.Window(10000))
            except Exception:
                pass
        return key in ('library_split', 'nextup_unaired')
    if key == 'continue_split':
        from .layout import continue_split
        if isinstance(value, str):
            value = value.strip().lower() == 'true'
        continue_split(bool(value))
        return True
    raise ValueError('unknown entry')


class ControlCentre(RtlWindow, xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(ControlCentre, self).__init__(*args)
        # the sections stand on the right of the options right to left (dexhub_centre_rtl.xml)
        self.rtl = bool(args) and '_rtl' in str(args[0])
        self.tr = kwargs.get('tr') or (lambda text: text)
        self.media = kwargs.get('media') or ''
        self.version = kwargs.get('version') or ''
        self.menu_dir = kwargs.get('menu_dir') or ''
        self.backdrop = kwargs.get('backdrop') or ''
        self.choice = ''
        self.section = 0
        self.items = []
        self._painted_values = {}
        self.snap = {}
        self.slow = {}
        self._lock = threading.Lock()
        self._closing = False
        self._shown = -1
        self.groups, self.tab, self.query = [], 0, ''
        self.refresh_after = False
        try:
            self.advanced = xbmcaddon.Addon(ADDON_ID).getSetting(ADVANCED_SETTING) == 'true'
        except Exception:
            self.advanced = False
        self.sections = sections(basic=not self.advanced)
        self._all_count = 0

    # ------------------------------------------------------------ values
    def _read(self):
        addon = _addon()
        snap = {}
        # v5.10.657: every pick and toggle too (eight of them were left out and always read as
        # their default)
        names = tuple(_SETTINGS) + tuple(s for s, _o in PICKS.values()) + tuple(s for s, _d in TOGGLES.values())
        for key in dict.fromkeys(names):
            try:
                snap[key] = addon.getSetting(key) or ''
            except Exception:
                snap[key] = ''
        self.snap = snap

    def _value(self, key):
        """(value, switch) of an entry: switch 'on', 'off' or ''."""
        tr, snap = self.tr, self.snap
        if key == 'title_look':
            return self._value('title_layout')
        if key.startswith('player_element_'):
            from .. import player_controls, ui_preferences
            group = key[len('player_element_'):]
            keys = player_controls.GROUPS[group][2]
            if group == 'format':                  # the rest of it has entries of its own beside this one
                return ' · '.join(player_controls.label(ui_preferences.value(k), k) for k in ('format_place', 'format_size')), ''
            return ' · '.join(player_controls.label(ui_preferences.value(k)) for k in keys[:3]), ''
        if key in PICKS:
            setting, options = PICKS[key]
            from ..ui_preferences import OPTIONS
            current = snap.get(setting) or (OPTIONS[setting][0] if setting in OPTIONS else options[0][0])
            for value, label in options:
                if value.lower() == current.lower():
                    return tr(label), ''
            return tr(options[0][1]), ''
        if key in TOGGLES:
            setting, default = TOGGLES[key]
            on = (snap.get(setting) or default).lower() == 'true'
            return (tr('شغال') if on else tr('مطفأ')), ('on' if on else 'off')
        if key == 'ratings_pick':
            from . import ratings as RB
            keys = RB.chosen(snap.get('ratings_shown'))
            if len(keys) == len(RB.ORDER):
                return tr('الكل'), ''
            return ' · '.join(RB.NAMES[k] for k in keys)[:60], ''
        if key == 'continue_split':
            try:
                from .layout import continue_is_split
                split = continue_is_split()
            except Exception:
                split = False
            return (tr('صفين: أفلام ومسلسلات') if split else tr('صف واحد')), ''
        if key == 'spotlight':
            from ..skinui import spot_source
            return spot_source.summary(tr), ''
        if key == 'spot_count':
            from ..skinui import spot_source
            return tr('%d أعمال') % spot_source.count(), ''
        if key == 'image_quality':
            from ..image_quality import current as _iq
            return (tr('عالية 1080') if _iq() == 'high' else tr('عادية')), ''
        if key == 'ui_sounds':
            from ..ui_sounds import current
            return tr({'dexhub': 'ناعمة مثل Apple TV', 'kodi': 'أصوات كودي', 'off': 'بدون',
                       'other': 'حزمة أخرى'}[current()]), ''
        if key == 'trailers':
            if (snap.get('homeui_trailers') or 'true').lower() != 'true':
                return tr('متوقفة'), ''
            try:
                seconds = int(float(snap.get('homeui_trailer_delay') or 3))
            except ValueError:
                seconds = 3
            for value, label in TRAILER_STEPS:
                if value == seconds:
                    return tr(label), ''
            return tr('بعد %d ثوانٍ') % seconds, ''
        if key == 'poster_scale':
            # v5.10.288: the same reading as the size entry (clamped, the old skin size)
            from ..home_preferences import current_scale, scale_label
            return scale_label(tr, current_scale(setting=snap.get('homeui_poster_scale') or '')), ''
        if key == 'size':
            if xbmc.getSkinDir() == 'skin.dexhub':
                # v5.10.288: skin.dexhub's size is homeui_poster_scale (50-200 %).
                # This read Skin.String(DexHub.CardSize), which set_poster_scale
                # resets on every change, so the card always said Normal
                from ..home_preferences import current_scale, scale_label
                return scale_label(tr, current_scale(setting=snap.get('homeui_poster_scale') or '')), ''
            # v5.10.288: with its percentage, like the picker (ui_size.choose);
            # an empty setting is ui_size's default, Large
            from ..home_preferences import scale_label, UI_SIZE_PERCENT
            current = (snap.get('homeui_size') or 'Large').strip().lower()
            return scale_label(tr, UI_SIZE_PERCENT.get(current, 100)), ''
        if key == 'tmdb_key':
            return self.slow.get('tmdb_key', ''), ''
        if key == 'mdblist_key':
            return self.slow.get('mdblist_key', ''), ''
        if key == 'ai':
            return self.slow.get('ai', ''), ''
        if key in ('ai_search', 'ai_lists', 'ai_subtitles', 'ai_ocr', 'ai_metadata', 'ai_services'):
            return self.slow.get(key, ''), ''
        if key == 'meta_source':
            return self.slow.get('meta_source', ''), ''
        if key == 'setup':
            return self.slow.get('setup', ''), ''
        if key == 'posters':
            return self.slow.get('posters', ''), ''
        if key == 'focus_colour':
            name = xbmc.getInfoLabel('Skin.String(dh.accent.name)') or ''
            return name or tr('لون الثيم'), ''
        if key in SKIN_PICKS:
            string, options = SKIN_PICKS[key]
            current = skin_value(string)
            return tr(next((label for value, label in options if value == current), options[0][1])), ''
        if key in SKIN_TOGGLES:
            on = _skin_on(key)
            return (tr('شغال') if on else tr('مطفأ')), ('on' if on else 'off')
        if key == 'theme':
            # v5.10.440: Kodi says "SKINDEFAULT" for the skin's own colours
            name = (xbmc.getInfoLabel('Skin.CurrentColourTheme') or '').strip()
            if not name or name.lower() in ('skindefault', 'default', 'defaults'):
                return tr('الافتراضي'), ''
            return name.replace('_', ' ').replace('-', ' ').strip().title(), ''
        return self.slow.get(key, ''), ''

    def _slow_values(self):
        """The values that need more than a setting (on a thread)."""
        tr = self.tr
        found = {}
        snap = dict(self.snap)
        try:
            from ..tmdb_direct import DEFAULT_API_KEY
            key = (snap.get('tmdb_api_key') or '').strip()
            found['tmdb_key'] = tr('مفتاحك ✓') if key and key != DEFAULT_API_KEY else tr('المفتاح المشترك')
        except Exception:
            pass
        try:
            # v5.10.576: the viewer's AI service
            from .. import ai_search as _ai
            found['ai'] = _ai.label()
            # v5.10.588: each AI feature's service and model, and the services set up
            for fid in ('search', 'lists', 'subtitles', 'ocr', 'metadata'):
                found['ai_' + fid] = re.sub(r'[\w.-]+/', '', _ai.feature_label(fid))     # the model without its maker
            found['ai_services'] = _ai.label()
        except Exception:
            pass
        try:
            # v5.10.554: the ratings key, next to TMDb's; one borrowed from
            # TMDb Helper gives ratings only (mdblist.ratings_key)
            from .. import mdblist as _mdb
            if _mdb.api_key():
                found['mdblist_key'] = tr('مفتاحك ✓')
            elif _mdb.ratings_key():
                found['mdblist_key'] = tr('من TMDb Helper')
            else:
                found['mdblist_key'] = tr('غير مضاف')
        except Exception:
            pass
        found['meta_source'] = self._source_name(snap.get('global_meta_source_id') or '',
                                                 snap.get('global_meta_source_all') or 'true')
        poster = (snap.get('global_poster_source_id') or 'same').strip()
        found['posters'] = tr('مثل مصدر الميتاداتا') if poster in ('', 'same') else self._source_name(poster, 'true')
        found['setup'] = self._linked_line()
        found.update(self._standing())
        if self._closing:
            return
        with self._lock:
            self.slow.update(found)
        self._paint(only_values=True)

    def _standing(self):
        """v5.10.694: how the entries that open a page of their own stand now: linked, set up, how many
        (local reads; one that fails says nothing)."""
        tr, addon = self.tr, _addon()
        yes, no = tr('مربوط ✓'), tr('غير مربوط')

        def account(key):
            from .setup import _linked
            return yes if _linked(key) else no

        def hub():
            from .. import hub_client
            return yes if hub_client.linked() else no

        def debrid():
            from ..debrid import services
            return ' · '.join(s.name for s in services.linked()) or no

        def usenet():
            from .. import usenet_source
            held = usenet_source.config()
            count = len([p for p in held['providers'] if not p.get('off')]), len([i for i in held['indexers'] if not i.get('off')])
            return tr('%d مزود · %d مفهرس') % count if any(count) else no

        def easynews():
            from .. import easynews_source
            return yes if easynews_source.is_set_up() else no

        def addons():
            from .setup import _addon_count
            return tr('%d إضافة') % _addon_count()

        def city():
            from .. import weather
            from ..i18n import is_english
            picked = weather.load().get('picked') or {}
            return (picked.get('name_en') if is_english() else picked.get('name')) or tr('تلقائي')

        def font():
            name = (addon.getSetting('interface_font') or '').strip()
            return name if name and name.lower() != 'default' else tr('الافتراضي')

        def saver():
            from .screensaver import current_mode
            mode = current_mode()
            return 'Dex Hub' if mode == ADDON_ID else tr('شاشة كودي') if mode else tr('بدون')

        def spoken():
            names = {'ar': 'العربية', 'en': 'English', 'fr': 'Français', 'tr': 'Türkçe', 'es': 'Español', 'de': 'Deutsch', 'fa': 'فارسی', 'ur': 'اردو'}
            codes = [c.strip().lower()[:2] for c in (addon.getSetting('preferred_subtitle_langs') or 'ar,en').split(',') if c.strip()]
            return ' · '.join(names.get(c, c.upper()) for c in codes[:3])

        out = {}
        for key, read in (('trakt', lambda: account('trakt')), ('nuvio', lambda: account('nuvio')), ('hub_extra', hub), ('debrid', debrid), ('usenet', usenet),
                          ('easynews', easynews), ('source_addons', addons), ('weather_city', city), ('interface_fonts', font), ('screensaver', saver),
                          ('subtitles', spoken)):
            if self._closing:
                break
            try:
                out[key] = read()
            except Exception as exc:
                xbmc.log('[DexHub] control standing %s: %s' % (key, type(exc).__name__), xbmc.LOGDEBUG)
        return out

    def _source_name(self, selected, apply_all):
        tr = self.tr
        selected = (selected or '').strip()
        if not selected or selected == 'auto' or apply_all != 'true':
            return tr('تلقائي (ذكي)')
        if selected == 'tmdb_helper':
            return 'TMDb Helper'
        if selected == 'native':
            return tr('مثل Nuvio (بيانات المصدر)')
        try:
            from ..dexhub import store
            row = store.get_provider(selected) or {}
        except Exception:
            row = {}
        return str(row.get('name') or selected)

    def _linked_line(self):
        """The linked accounts, by name (local reads: settings, window copies)."""
        names = []
        try:
            from .setup import _linked
        except Exception:
            return ''
        for key, name in (('nuvio', 'Nuvio'), ('stremio', 'Stremio'), ('trakt', 'Trakt'), ('plex', 'Plex'),
                          ('emby', 'Emby'), ('jellyfin', 'Jellyfin'), ('silo', 'Silo')):
            if self._closing:
                return ''
            try:
                if _linked(key):
                    names.append(name)
            except Exception:
                pass
        return u' \u2022 '.join(names) if names else self.tr('لا يوجد حساب مربوط')

    # ------------------------------------------------------------- drawing
    def onInit(self):
        tr = self.tr
        self.setProperty('cc.version', 'Dex Hub %s' % self.version if self.version else 'Dex Hub')
        for n, (button, does) in enumerate((('OK', 'فتح أو تغيير'), (tr('مطوّل'), 'للافتراضي'), (tr('رجوع'), 'للأقسام')), 1):
            self.setProperty('cc.k%d' % n, button)
            self.setProperty('cc.w%d' % n, tr(does))
        try:
            from .. import skin_theme
            skin_theme.publish_theme()
        except Exception:
            pass
        self._read()
        want = xbmcgui.Window(10000).getProperty(LAST_PROP) or ''
        from ..menu_taxonomy import CONTROL_ALIASES
        want = CONTROL_ALIASES.get(want, want)
        if not self.advanced and want and not want.startswith('b_'):
            # v5.10.452: a section of All options asked for by name
            if want in BASIC_OF:
                want = BASIC_OF[want]
            elif any(s[0] == want for s in SECTION_LIST):
                self.advanced = True          # this time only (the setting stays)
                self.sections = sections()
        if not self._fill_sections():
            return
        control = self.getControl(SECTIONS)
        start = next((i for i, s in enumerate(self.sections) if s[0] == want), 1)
        control.selectItem(start)
        self._show_section(start)
        self.setFocusId(SECTIONS)
        # v5.10.358: back from an entry's page: the focus on that entry
        entry = xbmcgui.Window(10000).getProperty(ENTRY_PROP)
        xbmcgui.Window(10000).clearProperty(ENTRY_PROP)
        at = next((n for n, (_tab, rows) in enumerate(self.groups) if entry and any(row[0] == entry for row in rows)), None)
        if at:
            self._show_tab(at)
        keys = [li.getProperty('key') for li in self.items]
        if entry and entry in keys:
            try:
                self.getControl(ENTRIES).selectItem(keys.index(entry))
                self.setFocusId(ENTRIES)
            except Exception:
                pass
        threading.Thread(target=self._slow_values, name='dexhub-control-values', daemon=True).start()

    def _icon(self, name):
        return os.path.join(self.menu_dir, name + '.png')

    def _search_section(self, entries=(), query=''):
        tr = self.tr
        if query:
            title = tr('نتائج «%s»') % query
            line = (tr('النتائج: %d') % len(entries)) if entries else tr('ما لقينا خيار بهالكلمة، جرّب كلمة ثانية')
        else:
            title, line = tr('بحث في الإعدادات'), tr('اضغط OK واكتب كلمة. وتحت اللي غيّرته عن الافتراضي')
            entries = self._changed()
        return (SEARCH, 'search', title, line, list(entries))

    def _changed(self):
        """v5.10.694: every option that is not at its default, in one place."""
        out, seen = [], set()
        for _sid, _icon, _title, _line, entries in sections():
            for entry in entries:
                if entry[0] not in seen and self._default(entry[0]) is not None and not self._is_default(entry[0]):
                    seen.add(entry[0])
                    out.append(entry)
        return out

    def _said(self, text):
        """The interface's words, right to left from the start also when a Latin name opens them."""
        from ..discover_feed import toward
        return toward(self.tr(text))

    def _ask_search(self):
        """v5.10.657: a word, then the options of every section that have it in their
        name or line (Arabic and English), in place of the search row's section."""
        tr = self.tr
        query = (xbmcgui.Dialog().input(tr('ابحث في الإعدادات')) or '').strip()
        if not query:
            return
        words = [w for w in query.casefold().split() if w]
        found, seen = [], set()
        for _sid, _icon, _title, _line, entries in sections():
            for entry in entries:
                key, _kind, _icon2, name, desc, _w = entry
                if key in seen:
                    continue
                text = ' '.join((name, desc, tr(name), tr(desc))).casefold()
                if all(w in text for w in words):
                    seen.add(key)
                    found.append(entry)
        self.query = query
        self.sections[0] = self._search_section(found, query)
        self._shown = -1
        self._show_section(0)
        if found:
            self.setFocusId(ENTRIES)

    def _fill_sections(self):
        """The left list: this mode's sections (False when it is missing)."""
        tr = self.tr
        if not self.sections or self.sections[0][0] != SEARCH:
            self.sections = [self._search_section()] + list(self.sections)
        everything = [s for s in (self.sections[1:] if self.advanced else sections()) if s[0] != MORE]
        self._all_count = sum(len(s[4]) for s in everything)
        if self.sections[-1][0] != MORE:
            # v5.10.694: Basic and All options swap on the last row of the sections (it stood among the options)
            self.sections.append((MORE, 'sliders', 'الإعدادات الأساسية' if self.advanced else 'كل الإعدادات',
                                  'أهم الخيارات في أقسام قصيرة' if self.advanced else tr('%d خيار في كل الأقسام') % self._all_count, []))
        items = []
        for sid, icon, title, line, entries in self.sections:
            li = xbmcgui.ListItem(label=self._said(title), label2=tr(line))
            li.setArt({'icon': self._icon(icon)})
            li.setProperties({'sid': sid, 'tint': 'FF' + TINTS.get(sid, '475569'), 'count': str(len(entries)) if entries else ''})
            self._say(li, title, line)
            # the panel beside: the tabs of a long section, the first options of a short one
            held = groups(sid, entries)
            names = [tab for tab, _rows in held] if len(held) > 1 else [e[3] for e in entries[:8]]
            if sid == MORE:
                names = [s[2] for s in sections(basic=self.advanced)]
            li.setProperty('head', tr('غيّرتها') if sid == SEARCH and entries else tr('فيه') if names else '')
            for n, name in enumerate(names[:8], 1):
                li.setProperty('o%d' % n, self._said(name))
            items.append(li)
        try:
            control = self.getControl(SECTIONS)
            control.reset()
            control.addItems(items)
        except Exception:
            return False
        self.setProperty('cc.mode', tr('كل الإعدادات') if self.advanced else tr('الإعدادات الأساسية'))
        return True

    def _switch_mode(self):
        """v5.10.452: Basic's four sections and All options' every section
        swap in the left list; the cursor goes to the first section."""
        self.advanced = not self.advanced
        try:
            xbmcaddon.Addon(ADDON_ID).setSetting(ADVANCED_SETTING, 'true' if self.advanced else 'false')
        except Exception:
            pass
        self.sections = sections(basic=not self.advanced)
        self._shown = -1
        if not self._fill_sections():
            return
        try:
            self.getControl(SECTIONS).selectItem(1)
        except Exception:
            pass
        self._show_section(1)
        try:
            self.setFocusId(SECTIONS)
        except Exception:
            pass

    def _show_section(self, index):
        if not (0 <= index < len(self.sections)) or index == self._shown:
            return
        self._shown = index
        self.section = index
        if index == 0 and not self.query:
            self.sections[0] = self._search_section()
        sid, _icon, title, line, entries = self.sections[index]
        tint = TINTS.get(sid, '475569')
        self.setProperty('cc.title', self._said(title))
        self.setProperty('cc.desc', self._said(line))
        xbmcgui.Window(10000).setProperty('dhc.tint', 'FF' + tint)
        xbmcgui.Window(10000).setProperty('dhc.light', '59' + tint)
        xbmcgui.Window(10000).setProperty('dhc.light2', '2E' + tint)
        if sid != MORE:
            xbmcgui.Window(10000).setProperty(LAST_PROP, sid)
        self.groups = groups(sid, entries)
        self.setProperty('cc.tabs', '1' if len(self.groups) > 1 else '')
        self._show_tab(0)

    def _show_tab(self, at):
        """v5.10.694: one group of the section's options."""
        self.tab = at = max(0, min(at, len(self.groups) - 1))
        if len(self.groups) > 1:
            try:
                control = self.getControl(TABS)
                if control.size() != len(self.groups) or control.getListItem(0).getLabel() != self._said(self.groups[0][0]):
                    control.reset()
                    control.addItems([xbmcgui.ListItem(self._said(tab)) for tab, _rows in self.groups])
                for n in range(len(self.groups)):
                    control.getListItem(n).setProperty('sel', '1' if n == at else '')
                if control.getSelectedPosition() != at:
                    control.selectItem(at)
            except Exception as exc:
                xbmc.log('[DexHub] control tabs: %s' % exc, xbmc.LOGWARNING)
        items = []
        for key, kind, icon, name, desc, _where_ in self.groups[at][1]:
            li = xbmcgui.ListItem(label=self._said(name), label2=self.tr(desc))
            li.setArt({'icon': self._icon(icon)})
            li.setProperties({'key': key, 'kind': kind})
            self._say(li, name, desc)
            items.append(li)
        with self._lock:
            self.items = items
            self._painted_values = {}
        self._paint(only_values=True)
        try:
            control = self.getControl(ENTRIES)
            control.reset()
            control.addItems(items)
        except Exception:
            pass

    def _say(self, li, name, desc):
        """The panel's words, in lines of our own (Kodi cut the first word of an Arabic line it broke)."""
        from ..discover_feed import lines
        li.setProperty('name', lines(self.tr(name), 27, 2))
        li.setProperty('about', lines(self.tr(desc), 33, 4))

    def _paint(self, only_values=False):
        with self._lock:
            items = list(self.items)
        for li in items:
            key = li.getProperty('key')
            try:
                value, switch = self._value(key)
            except Exception as exc:
                # One unreadable preference must not erase every card in
                # the section. Keep the entry available and log its key.
                xbmc.log('[DexHub] control value %s: %s' % (key, type(exc).__name__), xbmc.LOGWARNING)
                value, switch = self.tr('غير متاح الآن'), ''
            previous = self._painted_values.get(key)
            if previous == (li, value, switch):
                continue
            li.setProperty('value', '' if switch else self._said(value))
            li.setProperty('switch', switch)
            self._painted_values[key] = (li, value, switch)
            try:
                self._describe(li, key, value, switch)
            except Exception as exc:
                xbmc.log('[DexHub] control panel %s: %s' % (key, type(exc).__name__), xbmc.LOGWARNING)

    def _describe(self, li, key, value, switch):
        """v5.10.598: the panel beside the options (v5.10.694: each choice on a line of its own, the one in
        use marked), and the default when it was changed."""
        from ..discover_feed import short
        tr = self.tr
        if switch:
            labels, now = [tr('شغال'), tr('مطفأ')], tr('شغال') if switch == 'on' else tr('مطفأ')
        else:
            labels, now = [tr(label) for _v, label in in_order((PICKS.get(key) or SKIN_PICKS.get(key) or ('', ()))[1])], value or ''
            if key == 'trailers':
                labels = [tr(label) for _s, label in TRAILER_STEPS] + [tr('متوقفة')]
        if not labels and now:
            labels = [now]
        at = labels.index(now) if now in labels else -1
        first = max(0, min(at - 4, len(labels) - 8))        # eight are seen: those round the one in use
        said = {'head': (tr('الاختيارات') if len(labels) > 1 else tr('الحالي')) if labels else tr('اضغط OK للفتح')}
        for n in range(1, 9):
            place = first + n - 1
            said['o%d' % n] = short(labels[place], 32) if place < len(labels) else ''
            said['o%d.on' % n] = '1' if place == at else ''
        default = self._default(key)
        changed = default is not None and not self._is_default(key)
        said['changed'] = '1' if changed else ''
        said['default'] = self._said(tr('الافتراضي: %s') % default[1]) if changed else ''
        said['preview'] = self._preview(key)
        li.setProperties(said)

    def _preview(self, key):
        """v5.10.657: a picture of what the option is set to now, for the panel (the
        choices drawn as pictures: the Home's layouts, the sources' themes, the folders)."""
        if key not in PICKS or (key != 'home_layout_mode' and key not in PREVIEW_LINES):
            return ''
        setting, options = PICKS[key]
        from ..ui_preferences import OPTIONS
        value = (self.snap.get(setting) or (OPTIONS[setting][0] if setting in OPTIONS else options[0][0])).lower()
        base = os.path.join(xbmcaddon.Addon(ADDON_ID).getAddonInfo('path'), 'resources', 'media')
        if key == 'home_layout_mode':
            from ..quick_setup import layout_picture
            path = layout_picture(os.path.join(base, 'homeui'), value)
        else:
            path = os.path.join(base, 'looks', '%s_%s_%d.jpg' % (key, value or 'classic', LOOKS_REV))
        return path if os.path.exists(path) else ''

    # ------------------------------------------------------------ actions
    @staticmethod
    def _cycles(key, kind):
        """v5.10.545: rows whose value Left/Right change in place (OK still opens
        every choice). The Home's layout and the bar's place rebuild the Home, so
        they stay on OK."""
        if key in NO_CYCLE:
            return False
        if kind == 'toggle':
            return key in TOGGLES or key in SKIN_TOGGLES
        if kind == 'pick':
            return key in PICKS or key in SKIN_PICKS or key == 'trailers'
        return False

    def _step(self, key, kind, step):
        """One value further (step +1) or back (-1), written at once."""
        if kind == 'toggle':
            return self._toggle(key)
        if key in SKIN_PICKS:
            string, options = SKIN_PICKS[key]
            current = skin_value(string)
            index = next((i for i, (value, _l) in enumerate(options) if value == current), 0)
            set_skin_string(string, options[(index + step) % len(options)][0])
            return True
        if key == 'trailers':
            values = [seconds for seconds, _label in TRAILER_STEPS] + [None]
            on = (self.snap.get('homeui_trailers') or 'true').lower() == 'true'
            try:
                current = int(float(self.snap.get('homeui_trailer_delay') or 3))
            except ValueError:
                current = 3
            index = values.index(current) if on and current in values else len(values) - 1
            value = values[(index + step) % len(values)]
            if value is None:
                self._write('homeui_trailers', 'false')
            else:
                self._write('homeui_trailer_delay', str(value))
                if not on:
                    self._write('homeui_trailers', 'true')
            return True
        setting, options = PICKS[key]
        current = (self.snap.get(setting) or options[0][0]).lower()
        index = next((i for i, (value, _l) in enumerate(options) if value.lower() == current), 0)
        if apply_entry(key, options[(index + step) % len(options)][0]):
            self.refresh_after = True
        return True

    def onAction(self, action):
        aid = action.getId()
        focus = 0
        try:
            focus = self.getFocusId()
        except Exception:
            pass
        if aid in A_BACK:
            if focus in (ENTRIES, TABS):
                # v5.10.545: Back leaves the options for the sections first
                self.setFocusId(SECTIONS)
                return
            self._closing = True
            self.close()
            return
        if aid in A_MENU and focus in (ENTRIES, SECTIONS):
            try:
                self._reset(focus)
            except Exception:
                import traceback
                xbmc.log('[DexHub] control centre reset:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
            return
        if focus == TABS:
            at = self.getControl(TABS).getSelectedPosition()
            if aid in (1, 2) and at == self.tab == 0 and aid == (2 if self.rtl else 1):
                self.setFocusId(SECTIONS)
            elif 0 <= at != self.tab:
                self._show_tab(at)
            return
        if aid in (1, 2) and focus == ENTRIES:       # left, right
            # v5.10.657: Left / Right only move (a value changed by itself when the
            # cursor went across); towards the sections they take the focus there
            if aid == (2 if self.rtl else 1):
                self.setFocusId(SECTIONS)
            return
        try:
            if self.getFocusId() == SECTIONS:
                # the section under the cursor (keys, a mouse) fills the cards
                self._show_section(self.getControl(SECTIONS).getSelectedPosition())
        except Exception:
            pass

    def onClick(self, control_id):
        if control_id == SECTIONS:
            if self.sections and self.section == 0 and self.sections[0][0] == SEARCH:
                self._ask_search()
                return
            if self.sections and self.sections[self.section][0] == MORE:
                self._switch_mode()
                return
            self.setFocusId(ENTRIES)
            return
        if control_id == TABS:
            self.setFocusId(ENTRIES)
        if control_id != ENTRIES:
            return
        try:
            li = self.getControl(ENTRIES).getSelectedItem()
        except Exception:
            return
        if li is None:
            return
        key, kind = li.getProperty('key'), li.getProperty('kind')
        if kind == 'open':
            # v5.10.358: Back from what it opens finds this card again
            xbmcgui.Window(10000).setProperty(ENTRY_PROP, key)
            if self._open_here(key):
                return
            self.choice = key
            self._closing = True
            self.close()
            return
        changed = False
        try:
            if kind == 'pick':
                changed = self._pick(key)
            elif kind == 'toggle':
                changed = self._toggle(key)
            elif kind == 'run':
                changed = self._run(key)
        except Exception:
            import traceback
            xbmc.log('[DexHub] control centre %s:\n%s' % (key, traceback.format_exc()), xbmc.LOGWARNING)
            if key in ('home_layout_mode', 'nav_position'):
                xbmcgui.Dialog().notification('Dex Hub', self.tr('تعذر حفظ وضع الواجهة؛ حدّث الإضافة وأعد تشغيل Kodi'), sound=False)
            if key in ('trailer_volume', 'trailer_sound', 'trailers', 'trailer_place'):
                xbmcgui.Dialog().notification('Dex Hub', self.tr('تعذر حفظ إعداد التريلر؛ حدّث الإضافة وأعد تشغيل Kodi'), sound=False)
        if changed:
            self._read()
            if key == 'home_layout_mode':
                self._rebuild()
            if key in ('meta_source', 'tmdb_key', 'mdblist_key', 'posters'):
                threading.Thread(target=self._slow_values, name='dexhub-control-values', daemon=True).start()
            self._paint()

    def _open_here(self, key):
        """v5.10.656: an entry whose route shows dialogs (a list, a question)
        runs over the centre, which stays: Back from it lands here, with no
        trip through the Home and no centre built again. A route that opens
        a page makes the centre step aside ('opened:' + key: the Menu comes
        back after the page, as before)."""
        # v5.10.694: and those the Menu opens itself (the centre went away for a list over the Home)
        route = ROUTES.get(key) or ('skin_menu&key=' + key if key in OVER_ENTRIES else '')
        if not route or key in PAGE_ENTRIES:
            return False
        base = xbmcgui.getCurrentWindowId()
        mine = xbmcgui.getCurrentWindowDialogId()
        home = xbmcgui.Window(10000)
        home.clearProperty(PAGE_PROP)
        xbmc.executebuiltin('RunPlugin(plugin://%s/?action=%s&%s)' % (ADDON_ID, route, HERE_ARG))
        monitor = xbmc.Monitor()
        begin, shown, quiet = time.time(), False, 0
        while not monitor.abortRequested():
            if monitor.waitForAbort(0.15):
                return True
            if home.getProperty(PAGE_PROP) or xbmcgui.getCurrentWindowId() != base:
                self.choice = 'opened:' + key
                self._closing = True
                self.close()
                return True
            over = xbmcgui.getCurrentWindowDialogId() != mine or xbmc.getCondVisibility(
                'Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)')
            if over:
                shown, quiet = True, 0
                continue
            quiet += 1
            # closed (seen twice: one dialog often opens the next), or nothing came
            if (shown and quiet >= 3) or (not shown and time.time() - begin > 8):
                break
        try:
            self._read()
            self._paint()
        except Exception:
            pass
        # a page the route opens after its last dialog (Kodi's own settings):
        # the centre steps aside for it then too
        threading.Thread(target=self._page_after, args=(base, key), name='dexhub-control-page', daemon=True).start()
        return True

    def _page_after(self, base, key, seconds=6.0):
        monitor = xbmc.Monitor()
        end = time.time() + seconds
        while time.time() < end and not monitor.abortRequested() and not self._closing:
            if monitor.waitForAbort(0.2):
                return
            if xbmcgui.Window(10000).getProperty(PAGE_PROP) or xbmcgui.getCurrentWindowId() != base:
                self.choice = 'opened:' + key
                self._closing = True
                self.close()
                return

    # ------------------------------------------------------------ v5.10.657: back to the default
    def _default(self, key):
        """(value to write, its label) of an option's default, or None when it has none here."""
        if key in PICKS:
            setting, options = PICKS[key]
            from ..ui_preferences import OPTIONS
            value = OPTIONS[setting][0] if setting in OPTIONS else options[0][0]
            label = next((l for v, l in options if v.lower() == str(value).lower()), options[0][1])
            return value, self.tr(label)
        if key in TOGGLES:
            on = str(TOGGLES[key][1]).lower() == 'true'
            return on, self.tr('شغال') if on else self.tr('مطفأ')
        if key in SKIN_TOGGLES:
            string, _on_value, on_by_default = SKIN_TOGGLES[key]
            return '', self.tr('شغال') if on_by_default else self.tr('مطفأ')
        return None

    def _is_default(self, key):
        if key in PICKS:
            setting, options = PICKS[key]
            want = str(self._default(key)[0]).lower()
            from ..ui_preferences import OPTIONS
            now = (self.snap.get(setting) or (OPTIONS[setting][0] if setting in OPTIONS else options[0][0])).lower()
            return now == want
        if key in TOGGLES:
            setting, default = TOGGLES[key]
            return (self.snap.get(setting) or default).lower() == str(default).lower()
        if key in SKIN_TOGGLES:
            return not skin_value(SKIN_TOGGLES[key][0])
        return True

    def _apply_default(self, key):
        value, _label = self._default(key)
        if key in SKIN_TOGGLES:
            set_skin_string(SKIN_TOGGLES[key][0], '')
            return
        if apply_entry(key, value):
            self.refresh_after = True

    def _reset(self, focus):
        tr = self.tr
        if focus == ENTRIES:
            li = self.getControl(ENTRIES).getSelectedItem()
            key = li.getProperty('key') if li is not None else ''
            default = self._default(key) if key else None
            if default is None:
                xbmcgui.Dialog().notification('Dex Hub', tr('هذا الخيار ما له قيمة افتراضية'), sound=False)
                return
            if self._is_default(key):
                xbmcgui.Dialog().notification('Dex Hub', tr('على الافتراضي من قبل: %s') % default[1], sound=False)
                return
            if not xbmcgui.Dialog().yesno(tr('رجّع للافتراضي'), '%s\n%s' % (li.getLabel(), tr('الافتراضي: %s') % default[1]),
                                          nolabel=tr('لا'), yeslabel=tr('رجّعه')):
                return
            self._apply_default(key)
        else:
            if self.section == 0:
                return
            sid, _icon, title, _line, entries = self.sections[self.section]
            keys = [e[0] for e in entries if self._default(e[0]) is not None and not self._is_default(e[0])]
            if not keys:
                xbmcgui.Dialog().notification('Dex Hub', tr('كل خيارات القسم على الافتراضي'), sound=False)
                return
            if not xbmcgui.Dialog().yesno(tr('رجّع القسم للافتراضي'),
                                          tr('%s: %d من الخيارات ترجع لقيمها الافتراضية') % (tr(title), len(keys)),
                                          nolabel=tr('لا'), yeslabel=tr('رجّعه')):
                return
            for key in keys:
                self._apply_default(key)
        self._read()
        self._paint()

    def _rebuild(self):
        """v5.10.627: the sections again (the Dex Hub TV mode has options of
        its own, and leaves out those it does not use), the cursor kept."""
        try:
            sid = self.sections[self.section][0]
            focused, tab = self.getControl(ENTRIES).getSelectedPosition(), self.tab
        except Exception:
            sid, focused, tab = '', 0, 0
        self.sections = sections(basic=not self.advanced)
        if not self._fill_sections():
            return
        index = next((i for i, s in enumerate(self.sections) if s[0] == sid), 1)
        self._shown = -1
        try:
            self.getControl(SECTIONS).selectItem(index)
        except Exception:
            pass
        self._show_section(index)
        if tab:
            self._show_tab(tab)
        try:
            self.getControl(ENTRIES).selectItem(min(focused, len(self.items) - 1))
        except Exception:
            pass

    def _write(self, setting, value):
        write(setting, value)  # v5.10.286: shared with the phone page

    def _pick(self, key):
        from .options import choose
        tr = self.tr
        if key in SKIN_PICKS:
            string, options = SKIN_PICKS[key]
            current = skin_value(string)
            preselect = next((i for i, (value, _l) in enumerate(options) if value == current), 0)
            title = next((e[3] for sec in self.sections for e in sec[4] if e[0] == key), '')
            cards = preview_cards(key, options, preselect, tr)
            if cards:
                choice = choose(tr(title), cards, preselect=preselect, subtitle=tr(PICK_LINES.get(key, '')),
                                layout='gallery')
            else:
                choice = choose(tr(title), [tr(label) for _v, label in options], preselect=preselect)
            if choice < 0 or choice == preselect:
                return False
            set_skin_string(string, options[choice][0])
            return True
        if key == 'trailers':
            labels = [tr(label) for _seconds, label in TRAILER_STEPS] + [tr('إيقاف التريلرات')]
            values = [seconds for seconds, _label in TRAILER_STEPS] + [None]
            on = (self.snap.get('homeui_trailers') or 'true').lower() == 'true'
            try:
                current = int(float(self.snap.get('homeui_trailer_delay') or 3))
            except ValueError:
                current = 3
            preselect = values.index(current) if on and current in values else (len(values) - 1 if not on else -1)
            choice = choose(tr('التريلرات'), labels, preselect=preselect, subtitle=tr('متى يبدأ تريلر العمل المحدد'))
            if choice < 0:
                return False
            if values[choice] is None:
                self._write('homeui_trailers', 'false')
            else:
                self._write('homeui_trailer_delay', str(values[choice]))
                if not on:
                    self._write('homeui_trailers', 'true')
            return True
        setting, options = PICKS[key]
        current = (self.snap.get(setting) or options[0][0]).lower()
        options = in_order(options)
        preselect = next((i for i, (value, _label) in enumerate(options) if value.lower() == current), 0)
        title = next((e[3] for s in self.sections for e in s[4] if e[0] == key), '')
        if key == 'home_layout_mode':
            # v5.10.289: the layouts as pictures of the Home (homelayout_<key>.jpg)
            import os
            import xbmcaddon
            folder = os.path.join(xbmcaddon.Addon().getAddonInfo('path'), 'resources', 'media', 'homeui')
            from ..quick_setup import LAYOUTS as modes, layout_picture
            lines = {row[0]: row[3] for row in modes}
            gallery = [(tr(label), 'current' if i == preselect else '',
                        layout_picture(folder, value), tr(lines.get(value, '')))
                       for i, (value, label) in enumerate(options)]
            choice = choose(tr(title), gallery, preselect=preselect,
                            subtitle=tr(PICK_LINES.get(key, '')), layout='modes')
        elif preview_cards(key, options, preselect, tr):
            choice = choose(tr(title), preview_cards(key, options, preselect, tr), preselect=preselect,
                            subtitle=tr(PICK_LINES.get(key, '')), layout='gallery')
        else:
            choice = choose(tr(title), [tr(label) for _value, label in options], preselect=preselect,
                            subtitle=tr(PICK_LINES.get(key, '')))
        if choice < 0 or choice == preselect:
            return False
        # v5.10.286: the write and its follow-ups live in apply_entry (the phone
        # page uses it too). v5.10.210: the rows are read again once the centre
        # closes, not under it (a republish of every tab while two dialogs were
        # open came right before a crash on a CoreELEC box)
        if apply_entry(key, options[choice][0]):
            self.refresh_after = True
        return True

    def _toggle(self, key):
        if key in SKIN_TOGGLES:
            string, on_value, _default = SKIN_TOGGLES[key]
            if _default:
                set_skin_string(string, 'off' if _skin_on(key) else '')
            else:
                set_skin_string(string, '' if _skin_on(key) else on_value)
            if key == 'tv_look':
                try:
                    from .. import bar_sections     # v5.10.625: the look's short bar, or the whole one back
                    bar_sections.publish()
                except Exception:
                    pass
            return True
        setting, default = TOGGLES[key]
        on = (self.snap.get(setting) or default).lower() == 'true'
        # v5.10.286: the write and its follow-ups live in apply_entry
        if apply_entry(key, not on):
            self.refresh_after = True
        return True

    def _run(self, key):
        tr = self.tr
        if key == 'phone_remote':
            from .. import phone_remote
            return phone_remote.show_qr(tr)
        if key == 'phone_list':
            from .. import phone_remote
            return phone_remote.show_phones()
        if key == 'report_problem':
            from .. import report_problem
            return report_problem.run(tr)
        if key.startswith('player_element_'):
            from .. import player_controls
            player_controls.show(key[len('player_element_'):])
            return True
        if key == 'ratings_pick':
            # v5.10.334: which ratings show (the Home, the title pages, the player)
            from . import ratings as RB
            return RB.pick(tr)
        if key == 'poster_scale':
            from ..home_preferences import choose_poster_scale
            return choose_poster_scale(tr)
        if key == 'meta_source':
            from .. import meta_mode
            return bool(meta_mode.pick())
        if key == 'tmdb_key':
            from ..routes.simple_entry import tmdb_api_key_dialog
            tmdb_api_key_dialog()
            return True
        if key == 'ai':
            from .. import ai_search
            return bool(ai_search.setup())
        if key in ('ai_search', 'ai_lists', 'ai_subtitles', 'ai_ocr', 'ai_metadata'):
            from .. import ai_search
            return bool(ai_search.edit_feature(key[3:]))
        if key == 'ai_services':
            from .. import ai_search
            return bool(ai_search.edit_services())
        if key == 'ai_sent':
            from .. import ai_search
            ai_search.show_sent()
            return False
        if key == 'mdblist_key':
            # v5.10.554: the user looked for it beside the TMDb key; it was
            # only on the Accounts page
            current = (_addon().getSetting('mdblist_api_key') or '').strip()
            value = xbmcgui.Dialog().input('%s  (mdblist.com/preferences)' % tr('أدخل MDBList API Key'),
                                           defaultt=current)
            value = (value or '').strip()
            if not value or value == current:
                return False
            write('mdblist_api_key', value)
            try:
                from .. import mdblist as _mdb
                _mdb.clear_cache()
            except Exception:
                pass
            return True
        if key == 'focus_colour':
            from ..skinui import actions
            actions.focus_colour({}, -1)
            return True
        if key == 'ui_sounds':
            # v5.10.365: Kodi's navigation sounds (no skin has its own)
            from .options import choose
            from .. import ui_sounds
            names = [tr('ناعمة مثل Apple TV'), tr('أصوات كودي'), tr('بدون')]
            now = ui_sounds.current()
            pick = choose(tr('أصوات التنقل'), names, preselect=ui_sounds.CHOICES.index(now) if now in ui_sounds.CHOICES else 0,
                          subtitle=tr('تنسمع لما يتحرك التحديد وOK والرجوع'))
            if pick < 0:
                return False
            return ui_sounds.apply(ui_sounds.CHOICES[pick], notify=lambda: xbmcgui.Dialog().notification(
                'Dex Hub', tr('ثبّت Dex Hub UI Sounds من مستودع Dex Hub'), sound=False))
        if key == 'spotlight':
            from ..skinui import spot_source
            return spot_source.pick(tr)
        if key == 'spot_count':
            from ..skinui import spot_source
            return spot_source.pick_count(tr)
        if key == 'image_quality':
            from .options import choose
            from .. import image_quality
            now = image_quality.current()
            rows = [(tr('عادية'), tr('خلفيات 720 وبوسترات w500: الأخف للأجهزة الصغيرة')),
                    (tr('عالية 1080'), tr('خلفيات 1080 من الأصل وبوسترات أوضح: Shield وApple TV 4K والماك'))]
            pick = choose(tr('جودة الصور'), rows, preselect=image_quality.CHOICES.index(now), subtitle=tr('الخلفيات والبوسترات'))
            if pick < 0 or image_quality.CHOICES[pick] == now:
                return False
            done = image_quality.apply(image_quality.CHOICES[pick])
            if done.get('own'):
                xbmcgui.Dialog().ok('Dex Hub', tr('ملف advancedsettings.xml فيه imageres من قبل، فما غيرناه. الصور من TMDb تغيرت.'))
            if done.get('changed') and xbmcgui.Dialog().yesno('Dex Hub', tr('كودي يقرأ جودة الصور لما يشتغل. نعيد تشغيله الحين؟'),
                                                            nolabel=tr('لاحقًا'), yeslabel=tr('أعد التشغيل')):
                xbmc.executebuiltin('RestartApp')
            self.refresh_after = True
            return True
        if key == 'continue_split':
            from .options import choose
            from .layout import continue_split, continue_is_split
            current = 1 if continue_is_split() else 0
            choice = choose(tr('متابعة المشاهدة في الرئيسية'), [tr('صف واحد'), tr('صفين: أفلام ومسلسلات')],
                            preselect=current, subtitle=tr('في صفحة الكل؛ الأفلام والمسلسلات لها صفها دائماً'))
            if choice < 0 or choice == current:
                return False
            continue_split(choice == 1)
            self.refresh_after = True
            return True
        if key == 'meta_refresh':
            if not xbmcgui.Dialog().yesno('Dex Hub', tr('نمسح كاش الميتاداتا ونحمل البيانات والصور من جديد؟')):
                return False
            from .. import meta_mode
            meta_mode.clear_metadata_caches(notify=True, reload_ui=True)
            return False
        return False


def fallback_choose(tr):
    """Every entry in one plain list, for a skin the window cannot open in."""
    from .options import choose
    keys, labels = [], []
    for _sid, _icon, title, _line, entries in sections():
        for key, _kind, _icon2, name, _desc, _w in entries:
            keys.append(key)
            labels.append('%s  \u2022  %s' % (tr(title), tr(name)))
    choice = choose('Dex Hub', labels, subtitle=tr('القائمة'))
    return keys[choice] if choice >= 0 else ''


_LAST_BACKDROP = ''


def open_centre(tr=None, media=''):
    """Show the control centre; the key of the open entry chosen, or ''."""
    addon = _addon()
    if tr is None:
        try:
            from ..i18n import tr
        except Exception:
            tr = lambda text: text
    try:
        from . import ui_size
        path = addon.getAddonInfo('path')
        # v5.10.598: the picture behind the page: what plays, else the title under the cursor on
        # the page the centre opens over (read now, before the centre takes the focus)
        backdrop = ''
        try:
            cid = xbmc.getInfoLabel('System.CurrentControlID')
            for label in ('Player.Art(fanart)', 'Container(%s).ListItem.Art(fanart)' % cid, 'ListItem.Art(fanart)',
                          'Container(%s).ListItem.Art(landscape)' % cid, 'Container(%s).ListItem.Art(thumb)' % cid):
                backdrop = xbmc.getInfoLabel(label) or ''
                if backdrop:
                    break
        except Exception:
            backdrop = ''
        # as Flix's ambient artwork: a small copy of the picture, stretched over the page, is soft
        # like a blur (Kodi has no blur of its own); TMDb serves every size by its address
        import re as _re
        backdrop = _re.sub(r'(image\.tmdb\.org/t/p/)[a-z0-9]+/', r'\1w300/', backdrop)
        global _LAST_BACKDROP
        _LAST_BACKDROP = backdrop or _LAST_BACKDROP
        window = ControlCentre(ui_size.one_size('dexhub_centre.xml'), path, 'Default', '1080i', tr=tr, media=media,
                               backdrop=_LAST_BACKDROP,
                               version=addon.getAddonInfo('version'),
                               menu_dir=os.path.join(path, 'resources', 'media', 'menu'))
        _RELOAD['skin'] = False
        home = xbmcgui.Window(10000)
        home.setProperty(OPEN_PROP, '1')
        try:
            window.doModal()
        finally:
            home.clearProperty(OPEN_PROP)
            home.clearProperty(PAGE_PROP)
        choice = window.choice
        window._closing = True
        if _RELOAD['skin']:
            # v5.10.638: the bar's focus pictures follow the focus look as the skin loads
            _RELOAD['skin'] = False
            xbmc.executebuiltin('ReloadSkin()')
        if window.refresh_after:
            try:
                from ..routes.simple_entry import _refresh_continue
                _refresh_continue()
            except Exception:
                pass
        del window
        return choice
    except Exception:
        import traceback
        xbmc.log('[DexHub] control centre unavailable:\n%s' % traceback.format_exc(), xbmc.LOGWARNING)
    return None
