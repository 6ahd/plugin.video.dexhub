# -*- coding: utf-8 -*-
"""The player info page's fourth tab in three columns: the source, the processing, what leaves the box (v5.10.687).

The order is CB1 R3.0.0's own panel (Input / Processing / Output, the Dolby Vision levels as chips, the
gauges along the foot); the code and the drawing (tools/ppi_flow_xml.py) are Dex Hub's. Each fact comes from
whoever knows it on this box, the first that answers: CB1's Player.Process labels, the Dex Hub edition's own
report (Window(Home) hades.*, published only while CHECK is set), Kodi's labels, or the picture's own metadata
(hdr_meta). A fact nobody tells is left out; nothing is guessed.
"""
import re

import xbmc
import xbmcgui

HOME = xbmcgui.Window(10000)
CHECK = 'hades.check.running'
SLOTS, CHIPS = 19, 13                                  # the chips are a column's last line
BODY = 446                                             # the columns' height on the page (tools/ppi_flow_xml.py)
TALL = {'h': 32, 'r': 24, 'c': 32}
_mine = {'check': False}


def ask(on):
    """The Dex Hub edition's core publishes its report only while someone asks; another asker's mark is left alone."""
    if on and not HOME.getProperty(CHECK):
        HOME.setProperty(CHECK, '1')
        _mine['check'] = True
    elif not on and _mine['check']:
        HOME.clearProperty(CHECK)
        _mine['check'] = False


def own(name):
    return HOME.getProperty('hades.' + name).strip()


def levels(text):
    return [int(n) for n in re.findall(r'\d+', text or '')]


def level_marks(name):
    """The edition's marks, one property a level."""
    return [n for n in (1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 254, 255) if own('dv.%s.%d' % (name, n)) not in ('', '0', '-', 'no', 'false')]


def join(*parts):
    return ' · '.join(str(p) for p in parts if p not in (None, '', 0))


def nits(values):
    return ' · '.join(str(n) for n in values) + ' nits' if values else ''


def fit(sections):
    """[(heading, rows, chips)] -> the slots that fit: a row marked spare goes first, from the last one up."""
    def clean():
        return [(head, [r for r in rows if r and r[1]], chips) for head, rows, chips in sections]

    def height(parts):
        return sum((TALL['h'] + len(rows) * TALL['r'] + (TALL['c'] if chips else 0)) for _, rows, chips in parts if rows or chips)
    parts = clean()
    while height(parts) > BODY:
        for _, rows, _ in reversed(parts):
            spare = [r for r in rows if len(r) > 2]
            if spare:
                rows.remove(spare[-1])
                break
        else:
            break
    out, marks = [], []
    for head, rows, chips in parts:
        if rows or chips:
            out.append(('h', head, ''))
            out += [('r', r[0], r[1]) for r in rows]
            marks = chips or marks
    return out[:SLOTS], marks


def fill(put, column, found):
    slots, marks = found
    for n in range(1, SLOTS + 1):
        kind, key, value = slots[n - 1] if n <= len(slots) else ('', '', '')
        put('fl.%s.%d.t' % (column, n), kind)
        put('fl.%s.%d.k' % (column, n), key)
        put('fl.%s.%d.v' % (column, n), value)
    for i in range(1, CHIPS + 1):
        put('fl.%s.c%d' % (column, i), 'L%d' % marks[i - 1] if i <= len(marks) else '')


def tab(v, meta, p):
    """v: the page's values this second (playerinfo.tick), meta: hdr_meta.read, p: the playerinfo module."""
    L, info, put, num = p.L, p.info, p.put, p.num

    def pp(name):
        return info('Player.Process(%s)' % name)
    hdr = v['hdr'] if v['hdr'] in p.HDR_NAME else 'sdr'
    dv = hdr == 'dolbyvision'
    dm, dovi = meta.get('dm') or {}, meta.get('dovi') or {}
    yes, no = L('شغّال', 'on'), L('مطفي', 'off')

    # ---------------------------------------------------------------- the source
    profile = pp('videodvprofile') or (v['prof'].group(1) if v['prof'] else '') or str(dovi.get('profile') or '')
    level = pp('videodvlevel') or str(dovi.get('level') or '') or pp('video.dovi.level').lstrip('0')
    el = (pp('video.dovi.el.type') or pp('amlogic.dv.el') or own('dv.layers')).upper()
    el = 'FEL' if 'FEL' in el else 'MEL' if 'MEL' in el else v['layer'] or ('EL' if meta.get('dual') or dovi.get('el') else '')
    layers = pp('videodvlayers')
    layers = layers if 'BL' in layers else ' + '.join(x for x in ('BL', el, 'RPU') if x)
    major = pp('video.dovi.version.major')
    major = '' if major == '0' else major             # Kodi says 0 for unknown
    version = pp('videodvversion') or ('%s.%s' % (major, pp('video.dovi.version.minor') or '0') if major else '')
    cm = pp('videodvcmversion') or (('CM v4.0' if dm.get('cm4') else 'CM v2.9') if dm else '')
    in_file = levels(pp('videodvparsedblocks')) or dm.get('levels') or level_marks('lvfile')
    scan = 'p' if v['scan'].startswith('p') else 'i' if v['scan'].startswith('i') else ''
    colour = own('video.color') or ('BT.2020 · ' + ('HLG' if hdr == 'hlg' else 'PQ') if hdr != 'sdr' else 'BT.709')
    objects = pp('audiobedobjects')
    if not objects:
        count = pp('audio.object.count')
        bed = pp('audiobedlayout')
        objects = join(bed, L('%s عنصر' % count, '%s objects' % count) if count.isdigit() and int(count) else '')
    dialnorm = pp('audiodialnorminfo') or pp('audiodialoguelevel') or pp('audiodialnormgain')
    audio_rate = pp('audiosourcebitrate') or ('%.1f Mb/s' % v['abr'] if v['abr'] >= 1 else '%d kb/s' % v['abr_k'] if v['abr_k'] else '')
    master, light = meta.get('mastering'), meta.get('cll')
    put('fl.in.big', '[COLOR %s]%s[/COLOR]' % (p.HDR_COLOUR[hdr], join(p.HDR_NAME[hdr] + (' ' + profile if dv and profile else ''), el if dv else '')))
    put('fl.in.sub', join(v['along'], v['chs']))
    fill(put, 'in', fit([
        (L('الفيديو', 'Video'), [
            (L('الصورة', 'Stream'), join('%s×%s%s' % (v['w'], v['h'], scan) if v['w'] and v['h'] else '', '%s fps' % v['fps'] if v['fps'] else '')),
            (L('الترميز', 'Codec'), v['vname']),
            (L('العمق والألوان', 'Depth, colour'), join(v['depth'], colour)),
            (L('الأبعاد', 'Aspect ratio'), v['dar'] + ':1' if v['dar'] else '', 1),
            (L('السرعة', 'Bitrate'), '%.1f Mb/s' % v['vbr'] if v['vbr'] else '')], None),
        (L('الصوت', 'Audio'), [
            (L('الصيغة', 'Format'), pp('audiosourceformat') and join(pp('audiosourcechannels'), pp('audiosourceformat')) or join(v['chs'], own('audio.srcrate') and '%s kHz' % own('audio.srcrate') if own('audio.srcrate').replace('.', '').isdigit() else own('audio.srcrate') or v['khz'])),
            (pp('audiobedobjectslabel') or L('القنوات والعناصر', 'Bed, objects'), objects),
            (L('مستوى الحوار', 'Dialnorm'), dialnorm, 1),
            (L('السرعة', 'Bitrate'), audio_rate)], None),
        ('Dolby Vision', [
            (L('البروفايل والمستوى', 'Profile, level'), join(profile, level)),
            (L('النسخة', 'Version'), join(version, cm)),
            (L('الطبقات', 'Layers'), layers)] if dv else [], None),
        ('HDR', [
            (L('شاشة الماستر', 'Mastering'), '%s – %s nits' % (p._nits(master['min']), p._nits(master['max'])) if master else ''),
            ('MaxCLL · MaxFALL', '%s · %s nits' % (light['maxcll'], light['maxfall']) if light else '')] if not dv else [], None),
        (L('بيانات الملف', 'File metadata'), [], in_file if dv else None)]))

    # ---------------------------------------------------------------- the processing
    mode = re.sub(r'^Dolby Vision\s+', '', pp('videoprocessingmode'))
    engine = pp('videoprocessingengine')
    way = own('dv.transport') if dv else ''
    sent = (pp('videooutputhdrtype') or '').lower() or {'dv': 'dolbyvision', 'hdr10plus': 'hdr10plus', 'pq': 'hdr10', 'hlg': 'hlg', 'sdr': 'sdr'}.get(own('out.signal'), '')
    vs10 = pp('amlogic.vs10.mode')
    if mode:
        big = mode
    elif vs10:
        big = 'VS10 · ' + vs10
    elif way == 'lowlatency':
        big = 'Low-Latency'
    elif way == 'source':
        big = L('التلفزيون يعالج', 'TV-led')
    elif way or (sent and sent != hdr):
        big = L('تحويل', 'Converted')
    else:
        big = L('بدون تغيير', 'Untouched')
    put('fl.pr.big', '[COLOR FF7BE0A8]%s[/COLOR]' % big)
    put('fl.pr.sub', engine or p.platform())
    decoder = pp('videodecoder')
    hw = xbmc.getCondVisibility('Player.Process(videohwdecoder)') or 'vaapi' in decoder
    fallback = pp('videoprocessingfallback') or {'fallback': L('هالفيديو ما ينرسل كما هو', 'this video cannot be sent as it is')}.get(way, '')
    trims = levels(pp('videodvappliedblocks')) or level_marks('lvused')
    forwarded = sent == 'dolbyvision' and way != 'lowlatency' and 'lldv' not in mode.lower()
    trim_word = own('dv.trims') == 'out' and L('ما تنرسل', 'left out') or (L('تنرسل للتلفزيون', 'forwarded to the TV') if forwarded else L('تنطبق هنا', 'applied here') if trims else '')
    fel = own('dv.fel')
    passed = v['adec'].lower().startswith('pt-')
    l1 = dm.get('l1')
    crop = dm.get('l5')
    l6 = dm.get('l6') or {}
    kinds = {1: L('فيلم', 'film'), 2: L('لعبة', 'game'), 3: L('رياضة', 'sport'), 4: L('من المستخدم', "user's own")}
    frame = meta.get('frame') or {}
    scene = [
        (L('السطوع الحين', 'Brightness now'), L('%s · متوسط %s nits', '%s · average %s nits') % (p._nits(l1[1]), p._nits(l1[2])) if l1 else
         L('%s · متوسط %s nits', '%s · average %s nits') % (p._nits(frame['max']), p._nits(frame['avg'])) if frame.get('kind') == 'hdr10plus' else ''),
        (L('الأشرطة L5', 'Bars L5'), ('%d | %d | %d | %d' % crop if any(crop) else L('ما فيه', 'none')) if crop else '', 1),
        (L('الماستر', 'Mastering'), '%s – %s nits' % (p._nits(l6['min']), p._nits(l6['max'])) if l6.get('max') else ''),
        ('MaxCLL · MaxFALL', '%s · %s nits' % (l6['maxcll'], l6['maxfall']) if l6.get('maxcll') or l6.get('maxfall') else ''),
        (L('أهداف L2', 'L2 targets'), nits(dm.get('l2')), 1),
        (L('أهداف L8', 'L8 targets'), nits(dm.get('l8')), 1),
        (L('المحتوى', 'Content'), join(kinds.get(dm.get('l11'), ''), dm.get('l9')), 1)]
    fill(put, 'pr', fit([
        (L('الصورة', 'Picture'), [
            (L('المسار', 'Circuit'), pp('videoprocessingcircuit')),
            (L('فك الترميز', 'Decoder'), join(decoder, L('عتادي', 'hardware') if hw else L('برمجي', 'software')) if decoder else ''),
            (L('التكبير', 'Scaling'), own('video.upscaler') or own('video.scaling'), 1),
            (L('إزالة التشابك', 'Deinterlacing'), pp('deintmethod') if scan == 'i' else ''),
            (L('تعديلات المخرج', 'Creative trims'), trim_word if dv else ''),
            (L('طبقة FEL', 'FEL layer'), fel if dv else ''),
            (L('خفض السطوع', 'Tone mapping'), own('video.tonemap'), 1),
            (L('التراجع', 'Fallback'), '[COLOR FFFF6B6B]%s[/COLOR]' % fallback if fallback else ''),
            (L('الرسم', 'Drawn'), '%.2f fps' % v['rfps'] if v['rfps'] else '', 1)], None),
        (L('معالجة الصوت', 'Sound'), [
            (L('فك الترميز', 'Decoder'), L('ما يتفك هنا', 'not decoded here') if passed else v['adec']),
            (L('خلط القنوات', 'Mix'), '%s ← %s' % (p.sent_layout(v), v['chs']) if p.AR and not passed and p.sent_layout(v) not in ('', v['chs'])
             else '%s → %s' % (v['chs'], p.sent_layout(v)) if not passed and p.sent_layout(v) not in ('', v['chs']) else '')], None),
        (L('بيانات المشهد', 'Scene metadata'), scene, None),
        (L('المستخدم هنا', 'Used here'), [], trims if dv else None)]))

    # ---------------------------------------------------------------- what leaves the box
    sett = p.kodi_settings(v['now'])
    screen = info('System.ScreenResolution')
    m, hz = re.search(r'(\d+)\s*x\s*(\d+)', screen), re.search(r'@\s*([\d.,]+)', screen)
    hz_v, film = num(hz.group(1)) if hz else 0.0, num(v['fps'])
    match = hz_v and film and any(abs(hz_v - film * k) < 0.05 for k in (1, 2))
    pixels = {'rgb': 'RGB', '444': 'YCbCr 4:4:4', '422': 'YCbCr 4:2:2', '420': 'YCbCr 4:2:0'}.get(own('out.pixelformat').lower(), own('out.linkformat'))
    signal = {'lowlatency': L('الجهاز يعالج · 12bit', 'player-led · 12-bit'), 'source': L('التلفزيون يعالج · 12bit', 'TV-led · 12-bit'),
              'bt2020': L('محوّلة إلى BT.2020', 'converted to BT.2020'), 'fallback': L('محوّلة إلى BT.2020', 'converted to BT.2020')}.get(way, '')
    out_name = p.HDR_NAME.get(sent, '') or pp('amlogic.eoft_gamut')
    put('fl.out.big', '[COLOR %s]%s[/COLOR]' % (p.HDR_COLOUR.get(sent, 'FFFFFFFF'), out_name or L('خرج كودي', 'Kodi output')))
    put('fl.out.sub', join(v['along'] if passed else 'PCM', L('يمر كما هو', 'passthrough') if passed else p.sent_layout(v)))
    device = p.device_name(sett.get('audiooutput.passthroughdevice') if passed else sett.get('audiooutput.audiodevice'))
    vq, aq = v['vq'], v['aq']
    fill(put, 'out', fit([
        (L('الفيديو · HDMI', 'Video · HDMI'), [
            (L('الشاشة', 'Display'), join('%s×%s' % m.groups() if m else screen, '%.3f Hz' % hz_v + (' ✓' if match else '') if hz_v else '')),
            (L('الصيغة', 'Format'), pp('videooutputformat') or pixels),
            (L('العمق', 'Depth'), pp('videooutputbits')),
            (L('الإشارة', 'Signal'), signal),
            (L('المنفذ', 'Connector'), own('out.connector'), 1)], None),
        (L('الصوت', 'Audio'), [
            (L('النقل', 'Transport'), pp('audiooutputtransport') or (L('تمرير', 'passthrough') if passed else 'PCM')),
            (L('البيانات', 'Data'), pp('audiooutputdata') or join('%s-bit' % v['bits'] if v['bits'] not in ('', '0') else '', v['khz'])),
            (L('القنوات', 'Channels'), pp('audiooutputchannels') or (v['chs'] if passed else p.sent_layout(v))),
            (L('الجهاز', 'Device'), device)], None),
        (L('التشغيل', 'Playback'), [
            (L('طابور الصورة والصوت', 'Buffers V · A'), '%.0f%% · %.0f%%' % (vq, aq)),
            (L('إطارات طاحت', 'Dropped, skipped'), '%s · %s' % (own('play.dropped'), own('play.skipped') or '0') if own('play.dropped') else '')], None),
        (L('المرسل للتلفزيون', 'Sent to the TV'), [], (levels(pp('videodvtransmittedblocks')) or level_marks('lvsent')) if dv else None)]))

    # ---------------------------------------------------------------- the gauges along the foot
    gauges = [(L('المعالج', 'CPU'), '%.0f%%' % v['avg'], v['avg']),
              (L('الذاكرة', 'Memory'), '%.0f%%' % v['mem_p'], v['mem_p']),
              (L('التخزين المؤقت', 'Player cache'), '%.0f%%' % v['cache'], v['cache']),
              (L('طابور الصورة', 'Video queue'), '%.0f%%' % vq, vq),
              (L('حرارة المعالج', 'CPU temperature'), '%.0f °C' % v['ct'] if v['ct'] >= 0 else '–', v['ct']),
              (L('حرارة الرسوميات', 'GPU temperature'), '%.0f °C' % v['gt'] if v['gt'] >= 0 else '–', v['gt'])]
    for n, (key, value, bar) in enumerate(gauges, 1):
        put('fl.g%d.k' % n, key)
        put('fl.g%d.v' % n, value)
        put('fl.g%d.b' % n, p.step(max(0.0, bar), 20))
    for n, word in (('in', L('المصدر', 'Input')), ('pr', L('المعالجة', 'Processing')), ('out', L('الخرج', 'Output'))):
        put('fl.%s.head' % n, word)
