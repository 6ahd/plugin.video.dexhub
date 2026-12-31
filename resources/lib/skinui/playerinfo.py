# -*- coding: utf-8 -*-
"""The player's info page. tick() runs every second while it is open and fills
Window(Home).Property(dh.ppi.*). Only the server's name shows as location, never the address."""
import json
import math
import os
import re
import sys
import time
import urllib.parse
import zlib
import struct

import xbmc
import xbmcgui
import xbmcvfs

HOME = xbmcgui.Window(10000)

def _arabic():
    """Dex Hub's language choice, else Kodi's."""
    try:
        import xbmcaddon
        return xbmcaddon.Addon("plugin.video.dexhub").getSetting("ui_language").strip().lower().startswith("ar")
    except Exception:  # noqa: BLE001
        return xbmc.getLanguage(xbmc.ISO_639_1) == "ar"


AR = False
WORDS = {'SOURCE': 'المصدر', 'VIDEO': 'الفيديو', 'Video': 'الفيديو', 'AUDIO': 'الصوت', 'TV': 'التلفزيون', 'NETWORK': 'الشبكة', 'SYSTEM': 'الجهاز', 'File': 'الملف', 'Location': 'الموقع', 'Type': 'النوع', 'Bitrate': 'السرعة', 'Format': 'الصيغة', 'Decoder': 'فك الترميز', 'Deinterlace': 'إزالة التشابك', 'Display': 'الشاشة', 'Queue': 'الطابور', 'Buffer': 'التخزين', 'CPU clock': 'تردد المعالج', 'Memory': 'الذاكرة', 'Player info': 'معلومات التشغيل', 'Picture': 'الصورة', 'Sound': 'الصوت', 'Subtitles': 'الترجمة', 'Container': 'الحاوية', 'Resolution': 'الدقة', 'Track': 'المسار', 'Quality': 'الجودة', 'Temperature CPU': 'حرارة المعالج', 'Temperature GPU': 'حرارة الرسوميات', 'Render': 'الرسم', 'Video queue': 'طابور الفيديو', 'Overview': 'نظرة عامة', 'switch': 'للتبديل', 'Aspect ratio': 'النسبة', 'Frame rate': 'الإطارات', 'Scan': 'المسح', 'Brightness · HDR': 'السطوع · HDR', 'Colour': 'الألوان', 'From file to screen': 'من الملف إلى الشاشة', 'Picture bitrate': 'سرعة الصورة', 'From file to your speakers': 'من الملف إلى السماعات', 'What you hear': 'اللي تسمعه', 'Output': 'الخرج', 'Device': 'الجهاز', 'Configuration': 'الإعداد', 'Volume': 'الصوت', 'Audio queue': 'طابور الصوت', 'sofa': 'الكنبة', 'HEIGHT': 'الارتفاع', 'Playing': 'شغال', 'this device': 'هذا الجهاز', 'progressive': 'تدريجي', 'interlaced': 'متشابك', 'Off': 'مطفية', 'Local file': 'ملف محلي', 'Stream · internet': 'بث · إنترنت', 'not needed': 'ما يحتاج', 'hardware ✓': 'عتادي ✓', 'drawn per second': 'رسم في الثانية', 'decodes itself': 'يفك الترميز', 'untouched ✓': 'بدون تغيير ✓', 'Out': 'الخرج', 'Receiver': 'المستقبل', 'plays': 'يشغّل', 'Speakers': 'السماعات', 'Fixed': 'محدد', 'Best match': 'الأفضل', 'Optimized': 'الأنسب', 'no delay': 'بدون تأخير', 'muted': 'صامت', 'Your room': 'غرفتك', 'Channels': 'القنوات', 'Audio tracks': 'مسارات الصوت', 'Unknown': 'غير محددة', 'standard definition': 'دقة عادية', '1 billion colours': 'مليار لون', '16.7 million colours': '16.7 مليون لون', 'Colours: ': 'الألوان: ', 'Transfer: ': 'النقل: ', 'Mastered ': 'الماستر ', 'average ': 'المتوسط ', 'peak so far ': 'أعلى سطوع ', 'No per-frame brightness in this picture': 'هالصورة ما فيها سطوع لكل إطار', 'Brightness now': 'السطوع الحين'}
LABELS = {'31190': 'SOURCE', '31191': 'Video', '31192': 'Sound', '31193': 'NETWORK', '31194': 'SYSTEM', '31195': 'File', '31196': 'Location', '31197': 'Type', '31198': 'Bitrate', '31200': 'HDR', '31201': 'Format', '31202': 'Decoder', '31203': 'Deinterlace', '31204': 'Display', '31205': 'Queue', '31208': 'Buffer', '31212': 'CPU clock', '31213': 'Memory', '31726': 'Player info', '31727': 'Picture', '31728': 'Sound', '31729': 'Subtitles', '31730': 'Container', '31731': 'Resolution', '31732': 'Track', '31733': 'Quality', '31734': 'Temperature CPU', '31735': 'Temperature GPU', '31736': 'Render', '31737': 'Video queue', '31738': 'Overview', '31739': 'switch', '31740': 'Resolution', '31741': 'Aspect ratio', '31742': 'Frame rate', '31743': 'Scan', '31744': 'Brightness · HDR', '31745': 'Colour', '31746': 'From file to screen', '31747': 'Picture bitrate', '31748': 'From file to your speakers', '31749': 'What you hear', '31750': 'Output', '31751': 'Device', '31752': 'Configuration', '31753': 'Volume', '31754': 'Audio queue', '31755': 'sofa', '31756': 'HEIGHT', '31757': 'Playing'}
P = "dh.ppi."
_STATE = {"hist": [], "vhist": [], "lhist": [], "ahist": [], "bhist": [], "nhist": [], "peak": 0.0, "set": {}, "sett": 0.0, "path": None, "size": "", "rpc": 0.0, "tracks": {}, "maxclk": 0.0, "spark": 0, "open": False}
SPARK_DIR = "special://temp/dexhub_ppi/"


def t(en, nl):
    return WORDS.get(en, en) if AR else en

def chan_word(n):
    if AR:
        return {"1": "قناة وحدة", "2": "قناتين"}.get(str(n), f"{n} قنوات")
    return t(f"{n} channel", f"{n} kanaal") if str(n) == "1" else t(f"{n} channels", f"{n} kanalen")


def app_volume():
    """Kodi's own volume in percent (Player.Volume only gives dB)."""
    try:
        req = {"jsonrpc": "2.0", "id": 1, "method": "Application.GetProperties", "params": {"properties": ["volume", "muted"]}}
        res = json.loads(xbmc.executeJSONRPC(json.dumps(req))).get("result") or {}
        return res.get("volume"), bool(res.get("muted"))
    except Exception:
        return None, xbmc.getCondVisibility("Player.Muted")



def info(name):
    value = xbmc.getInfoLabel(name)
    return "" if value == name else value              # Kodi gives the name back for a label it does not know


def celsius(name):
    """v5.10.675: a temperature in °C; Kodi gives it in the region's unit ("100°F" on box 64, shown as 100 °C)."""
    raw = info(name)
    value = num(raw, -1)
    if value >= 0 and "F" in raw.upper():
        value = (value - 32) * 5 / 9
    return value


DV2_NAME = re.compile(r"(?i)(?<![a-z0-9])(?:dv2|dovi[ ._-]?2|dolby[ ._-]?vision[ ._-]?2)(?![a-z0-9])")


def dv_from_name(name):
    """What the release name says about Dolby Vision: Dolby Vision 2, the profile (P5 / P7 / P8) and the layer (FEL / MEL)."""
    name = name or ""
    prof = re.search(r"(?i)(?<![a-z0-9])(?:dv|dovi)?[ ._-]?p([578])(?:[ ._]\d)?(?![0-9a-z])", name)
    layer = re.search(r"(?i)(?<![a-z0-9])(fel|mel)(?![a-z0-9])", name)
    return {"dv2": bool(DV2_NAME.search(name)), "prof": prof.group(1) if prof else "", "layer": layer.group(1).upper() if layer else ""}


def dv_line(hdr, prof, layer, dvn):
    """Video tab: what Kodi, the file name and the box + screen say about Dolby Vision, and what a Dolby Vision 2 TV does with it."""
    if hdr != "dolbyvision":
        put("v.dv.on", "")
        return
    put("v.dv.on", "1")
    kodi = "Dolby Vision" + ((t(" · profile ", " · profiel ") + prof.group(1) + (f" {layer}" if layer else "")) if prof else "")
    named = " · ".join(x for x in ((f"P{dvn['prof']}" + (f" {dvn['layer']}" if dvn["layer"] else "")) if dvn.get("prof") else dvn.get("layer", ""),
                                    "DV2" if dvn.get("dv2") else "") if x) or t("nothing extra", "niets extra")
    hdr_types = info("System.SupportedHDRTypes").lower()
    screen = t("Dolby Vision ✓", "Dolby Vision ✓") if "dolby" in hdr_types else (t("no Dolby Vision reported", "geen Dolby Vision gemeld") if hdr_types
                                                                                    else t("not reported", "niet gemeld"))
    v = "[COLOR FFFFFFFF][B]{}[/B][/COLOR]"
    put("v.dv.line", "   ·   ".join((t("Kodi: ", "Kodi: ") + v.format(kodi), t("File name: ", "Bestandsnaam: ") + v.format(named),
                                     t("Box + screen: ", "Box + scherm: ") + v.format(screen))))
    put("v.dv.note", t("The release says Dolby Vision 2: a TV with Dolby Vision 2 uses its extra information.",
                       "De release noemt Dolby Vision 2: een tv met Dolby Vision 2 gebruikt die extra informatie.") if dvn.get("dv2") else
        t("A TV with Dolby Vision 2 applies its new picture processing to this Dolby Vision picture by itself.",
          "Een tv met Dolby Vision 2 past zijn nieuwe beeldverwerking zelf toe op dit Dolby Vision-beeld."))


def put(key, value):
    value = "" if value is None else str(value)
    if HOME.getProperty(P + key) != value:
        HOME.setProperty(P + key, value)


def num(text, default=0.0):
    m = re.search(r"-?\d+(?:[.,]\d+)?", text or "")
    return float(m.group(0).replace(",", ".")) if m else default


def step(percent, steps=40):
    try:
        return max(0, min(steps, round(float(percent) * steps / 100.0)))
    except (TypeError, ValueError):
        return 0


# ----------------------------------------------------------------------------- names
ACODEC = {"truehd_atmos": "TrueHD Atmos", "eac3_ddp_atmos": "Dolby Digital+ Atmos", "dtshd_ma_x_imax": "DTS:X IMAX",
          "dtshd_ma_x": "DTS:X", "truehd": "TrueHD", "dtshd_ma": "DTS-HD MA", "dtshd_hra": "DTS-HD HRA", "dts": "DTS",
          "eac3": "Dolby Digital+", "ac3": "Dolby Digital", "aac": "AAC", "aac_lc": "AAC", "he_aac": "HE-AAC", "he_aac_v2": "HE-AAC", "flac": "FLAC", "opus": "Opus", "mp3": "MP3",
          "vorbis": "Vorbis", "mp2": "MP2"}
ABADGE = {"truehd_atmos": "TrueHD", "truehd": "TrueHD", "eac3_ddp_atmos": "DD+", "eac3": "DD+", "ac3": "DD",
          "dtshd_ma_x_imax": "DTS-HD MA", "dtshd_ma_x": "DTS-HD MA", "dtshd_ma": "DTS-HD MA", "dtshd_hra": "DTS-HD HRA",
          "dts": "DTS", "aac": "AAC", "aac_lc": "AAC", "he_aac": "HE-AAC", "he_aac_v2": "HE-AAC", "flac": "FLAC", "opus": "OPUS", "mp3": "MP3"}
VCODEC = {"hevc": "HEVC", "h264": "H.264", "av1": "AV1", "vp9": "VP9", "mpeg2video": "MPEG-2", "vc1": "VC-1"}
CONTAINER = {"mkv": "Matroska (MKV)", "mp4": "MPEG-4 (MP4)", "m4v": "MPEG-4 (M4V)", "ts": "MPEG-TS", "m2ts": "Blu-ray (M2TS)",
             "avi": "AVI", "webm": "WebM", "mov": "QuickTime (MOV)", "iso": "ISO", "m3u8": "HLS (M3U8)", "mpd": "DASH (MPD)",
             "wmv": "WMV", "flv": "FLV"}
CHANNELS = {1: "1.0", 2: "2.0", 3: "2.1", 6: "5.1", 7: "6.1", 8: "7.1"}
LANG_NL = {"eng": "Engels", "dut": "Nederlands", "nld": "Nederlands", "ger": "Duits", "deu": "Duits", "fre": "Frans",
           "fra": "Frans", "spa": "Spaans", "ita": "Italiaans", "por": "Portugees", "jpn": "Japans", "kor": "Koreaans",
           "chi": "Chinees", "zho": "Chinees", "rus": "Russisch", "ara": "Arabisch", "tur": "Turks", "pol": "Pools",
           "swe": "Zweeds", "nor": "Noors", "dan": "Deens", "fin": "Fins", "ukr": "Oekraïens", "cze": "Tsjechisch",
           "ces": "Tsjechisch", "hin": "Hindi", "gre": "Grieks", "ell": "Grieks", "hun": "Hongaars", "heb": "Hebreeuws"}


def lang_name(code):
    code = (code or "").lower()
    if not code or code in ("und", "unk"):
        return ""
    if False and code in LANG_NL:
        return LANG_NL[code]
    try:
        return xbmc.convertLanguage(code, xbmc.ENGLISH_NAME) or code.upper()
    except Exception:  # noqa: BLE001
        return code.upper()


def lang_short(code):
    try:
        two = xbmc.convertLanguage(code or "", xbmc.ISO_639_1)
    except Exception:  # noqa: BLE001
        two = ""
    return (two or code or "").upper()[:3]


def middle(text, keep=64):
    """A long file name with the middle left out: 'The.Expanse.S03E07.2160p … TrueHD.Atmos.7.1-FGT.mkv'."""
    if len(text) <= keep:
        return text
    head = keep * 55 // 100
    return f"{text[:head].rstrip('.')} … {text[-(keep - head - 3):].lstrip('.')}"


def location(path):
    """Only the server name (or the add-on, or 'local'), never the whole address."""
    if not path:
        return ""
    if path.startswith("plugin://"):
        addon = urllib.parse.urlparse(path).netloc
        try:
            import xbmcaddon
            return xbmcaddon.Addon(addon).getAddonInfo("name")
        except Exception:  # noqa: BLE001
            return addon
    parts = urllib.parse.urlparse(path)
    if parts.scheme in ("http", "https", "rtmp", "rtsp", "udp", "rtp", "mms"):
        host = (parts.hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    if parts.scheme in ("smb", "nfs", "ftp", "sftp", "dav", "davs"):
        return f"{parts.hostname or ''} · {parts.scheme.upper()}"
    return t("this device", "dit apparaat")


def local_size(path):
    if not path or "://" in path and not path.startswith(("smb://", "nfs://", "special://")):
        return ""
    try:
        size = xbmcvfs.Stat(path).st_size()
    except Exception:  # noqa: BLE001
        return ""
    if not size:
        return ""
    return f"{size / 1073741824:.1f} GB" if size >= 1073741824 else f"{size / 1048576:.0f} MB"


# ----------------------------------------------------------------------------- tracks (JSON-RPC, every 5 s)
def tracks(now):
    if now - _STATE["rpc"] < 5 and _STATE["tracks"]:
        return _STATE["tracks"]
    _STATE["rpc"] = now
    out = {}
    try:
        req = {"jsonrpc": "2.0", "id": 1, "method": "Player.GetProperties",
               "params": {"playerid": 1, "properties": ["currentaudiostream", "audiostreams", "currentsubtitle", "subtitles",
                                                        "subtitleenabled", "currentvideostream"]}}
        res = json.loads(xbmc.executeJSONRPC(json.dumps(req))).get("result") or {}
        out = res
    except Exception:  # noqa: BLE001
        pass
    _STATE["tracks"] = out
    return out


# ----------------------------------------------------------------------------- the bitrate graph (a small PNG)
def _png(width, height, rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def spark(values, W=760, H=60, tag="spark", colour=(0x7C, 0xC4, 0xFF), floor=None, second=None):
    """Area and line of the last values (shown at half size), colour #7CC4FF.
    v5.10.676: another colour, a floor for the scale (0: from nothing) and a second,
    fainter line (the brightness graph's average under its peak)."""
    if HOME.getProperty(P + "lux") != "0":
        return ""                          # only the previous look shows these strips
    vals = values[-40:]
    if len(vals) < 2:
        return ""
    lows = (second or [])[-len(vals):]
    lo, hi = min(vals + lows), max(vals + lows)
    if floor is not None:
        lo = min(lo, floor)
    span = (hi - lo) or max(hi, 1.0)

    def line(series):
        out = []
        for x in range(W):
            pos = x / (W - 1) * (len(series) - 1)
            i = int(pos)
            f = pos - i
            v = series[i] if i + 1 >= len(series) else series[i] * (1 - f) + series[i + 1] * f
            out.append(H - 4 - (v - lo) / span * (H - 12) - (H * 0.1 if hi == lo else 0))
        return out
    ys = line(vals)
    ys2 = line(lows) if len(lows) >= 2 else None
    rows = []
    for y in range(H):
        row = bytearray(W * 4)
        for x in range(W):
            ly = ys[x]
            prev = ys[x - 1] if x else ly
            top, bot = min(ly, prev) - 2.5, max(ly, prev) + 2.5
            if top <= y <= bot:
                a = 255
            elif ys2 is not None and abs(y - ys2[x]) <= 2.0:
                a = 150
            elif y > ly:
                a = 46
            else:
                continue
            row[x * 4:x * 4 + 4] = bytes(colour + (a,))
        rows.append(row)
    folder = xbmcvfs.translatePath(SPARK_DIR)
    os.makedirs(folder, exist_ok=True)
    _STATE["spark"] += 1
    name = f"{tag}_{int(time.time())}_{_STATE['spark']}.png"
    with open(os.path.join(folder, name), "wb") as handle:
        handle.write(_png(W, H, rows))
    for old in os.listdir(folder):
        if old != name and old.startswith(tag + "_"):
            try:
                if time.time() - os.path.getmtime(os.path.join(folder, old)) > 4:
                    os.remove(os.path.join(folder, old))
            except OSError:
                pass
    return SPARK_DIR + name


# ----------------------------------------------------------------------------- one update
# v5.10.676: the head's format logos, when the setting format_show has them here (format_panel): the glass row
# (format_row), or Codec Logos' steel frame (service.codec.logos, Frodo19; its logos are TinyPPI's, U3knOwn's),
# read from its own folder: nothing of it is in Dex Hub.
CL_ID = "service.codec.logos"
# v5.10.681: Phenix007's LibreELEC has it in the system (special://xbmc/addons), not in the user's folder. The line is
# written as service.dexhub.boot's logos_hook.py writes it: keep the two alike.
CL_DIR = next((p for p in (f"special://{at}/addons/{CL_ID}/logos/" for at in ("home", "xbmc")) if xbmcvfs.exists(p + "steel.png")), f"special://home/addons/{CL_ID}/logos/")
CL_FILES = {"hdr_dv": "Dolby_Vision.png", "hdr_10plus": "HDR10Plus.png", "hdr_10": "HDR10.png", "hdr_hlg": "HLG.png",
            "audio_truehd": "Dolby_TrueHD.png", "audio_ddplus": "Dolby_Digital_Plus.png", "audio_dd": "Dolby_Digital.png",
            "audio_dtsx": "DTSX.png", "audio_dtsx_imax": "DTSX.png", "audio_dtshd_ma": "DTS-HD-MA.png",
            "audio_dtshd_hra": "DTS-HD-HRA.png", "audio_dts": "DTS.png", "audio_aac": "AAC.png", "audio_flac": "FLAC.png",
            "audio_pcm": "PCM.png", "audio_opus": "OPUS.png", "audio_mp3": "MP3.png", "audio_vorbis": "VORBIS.png"}
# Atmos with what carries it is one logo there
CL_ATMOS = {"truehd_atmos": "Dolby_TrueHD_Atmos.png", "eac3_ddp_atmos": "Dolby_Digital_Plus_Atmos.png"}


def steel_logos():
    """Codec Logos' files for what plays: {'video', 'audio'}; {} when it has no frame here."""
    from .. import player_badges
    if not xbmcvfs.exists(CL_DIR + "steel.png"):
        return {}
    labels = {key: info(key) for key in player_badges._LABELS}
    keys = player_badges.detect(labels)
    hdr = next((k for k in keys if k.startswith("hdr_")), "")
    sound = next((k for k in keys if k.startswith("audio_")), "")
    atmos = CL_ATMOS.get(str(labels.get("VideoPlayer.AudioCodec") or "").lower())
    return {"video": CL_FILES.get(hdr, "") if hdr else "SDR.png",
            "audio": atmos if atmos and sound == "audio_atmos" else CL_FILES.get(sound, "")}


def header_logos():
    """The head's format logos: the glass row, or the steel frame as Codec Logos' own panel draws it (the
    picture's logo above, the sound's below, the Dolby Vision layer's pill between); nothing unless chosen."""
    steel, row = {}, ""
    try:
        from .. import format_panel, format_row
        if format_panel.shows("info"):
            look = format_panel.style()
            if look == "codec":
                steel = steel_logos()
                look = "silver"                 # its frame is not to be found: our own row, not an empty place
            if not steel:
                row = format_row.picture(format_row.keys(info), look)
    except Exception as exc:  # noqa: BLE001
        xbmc.log(f"[DexHub] ppi: logos: {exc}", xbmc.LOGDEBUG)
    put("fx.row", row)
    put("cl.on", "1" if steel else "")
    put("cl.frame", xbmcvfs.translatePath(CL_DIR + "steel.png") if steel else "")
    put("cl.pilltex", xbmcvfs.translatePath(CL_DIR + "pill.png") if steel else "")
    for side in ("video", "audio"):
        put(f"cl.{side}", xbmcvfs.translatePath(CL_DIR + steel[side]) if steel.get(side) else "")
    layer = ""
    if steel and info("VideoPlayer.HdrType").lower() == "dolbyvision":
        layer = format_panel.layer(info) or "other"
    put("cl.pill", _cl_colour(layer) if layer else "")


CL_PILL = {"fel": "65E18D", "mel": "FF9F43", "other": "EEF2F3"}


def _cl_colour(layer):
    """The layer pill in the colour the person chose in Codec Logos (its settings for the player menu)."""
    colour = CL_PILL.get(layer, "EEF2F3")
    try:
        import xbmcaddon
        own = xbmcaddon.Addon(CL_ID).getSetting(f"lo_{layer}_color")
        if re.fullmatch(r"[0-9A-Fa-f]{6}", own or ""):
            colour = own
    except Exception:  # noqa: BLE001
        pass
    return "FF" + colour.upper()


def visible():
    return bool(HOME.getProperty(P + "open")) and xbmc.getCondVisibility("Player.HasVideo")


def tick():
    if not visible():
        if _STATE["open"]:
            _STATE.update(open=False, hist=[], vhist=[], peak=0.0)
        return
    _STATE["open"] = True
    now = time.time()
    path = info("Player.Filenameandpath")
    if path != _STATE["path"]:
        _STATE.update(path=path, hist=[], vhist=[], lhist=[], ahist=[], bhist=[], nhist=[], peak=0.0, size=local_size(path), rpc=0.0)

    # header
    show = info("VideoPlayer.TVShowTitle")
    title = info("VideoPlayer.Title")
    if show:
        s, e = info("VideoPlayer.Season"), info("VideoPlayer.Episode")
        se = f"S{s} E{e}" if s and e else ""
        put("title", " · ".join(x for x in (show, se, title) if x))
    else:
        year = info("VideoPlayer.Year")
        put("title", f"{title} ({year})" if title and year else title or re.split(r"[?|]", info("Player.Filename"))[0])
    header_logos()
    tm = f"{info('Player.Time')} / {info('Player.Duration')}" if info("Player.Duration") else info("Player.Time")
    try:
        chap, chaps = int(info("Player.Chapter") or 0), int(info("Player.ChapterCount") or 0)
    except ValueError:
        chap = chaps = 0
    if chaps > 1 and chap:
        tm += t(f" · chapter {chap} of {chaps}", f" · hoofdstuk {chap} van {chaps}")
    put("time", tm)

    # video facts
    w, h = info("Player.Process(videowidth)").replace(",", "").replace(".", ""), info("Player.Process(videoheight)").replace(",", "").replace(".", "")
    fps = info("Player.Process(videofps)")
    res = info("VideoPlayer.VideoResolution")
    res_badge = {"8K": "8K", "4K": "4K", "1080": "1080p", "720": "720p", "576": "576p", "540": "540p", "480": "480p"}.get(res, res.upper())
    hdr = info("VideoPlayer.HdrType").lower()
    detail = info("VideoPlayer.HdrDetail")
    prof = re.search(r"(\d+(?:\.\d+)?)", detail or "")          # v5.10.675: 8.1, not 8
    layer = "FEL" if "FEL" in (detail or "").upper() else "MEL" if "MEL" in (detail or "").upper() else ""
    pix = info("Player.Process(pixformat)")
    srcbits = info("Player.Process(videosourcebits)")      # v5.10.675: CB1 names it (the pixel format reads "vaapi")
    ten = bool(re.search(r"10|12", pix or "")) or srcbits.startswith(("10", "12"))
    ten = ten or (not srcbits and hdr in ("dolbyvision", "hdr10", "hdr10plus", "hlg"))      # 28 Dec 2026: "8-bit" under a Dolby Vision film
    vcodec = info("VideoPlayer.VideoCodec").lower()
    vname = VCODEC.get(vcodec, vcodec.upper())
    fname = re.split(r"[?|]", info("Player.Filename"))[0]
    dvn = dv_from_name(fname + " " + info("Player.FilenameAndPath")) if hdr == "dolbyvision" else {}

    # audio facts
    acodec = info("VideoPlayer.AudioCodec").lower()
    try:
        chn = int(info("VideoPlayer.AudioChannels") or 0)
    except ValueError:
        chn = 0
    chs = CHANNELS.get(chn, f"{chn}.0" if chn else "")
    aname_stream = info("VideoPlayer.AudioName") or ""
    atmos = "atmos" in acodec or "atmos" in aname_stream.lower()
    dtsx = acodec.startswith("dtshd_ma_x") or "dts:x" in aname_stream.lower() or "dts-x" in aname_stream.lower()
    along = ACODEC.get(acodec, acodec.upper())
    if atmos and "Atmos" not in along:
        along += " Atmos"
    rate = float(re.sub(r"\D", "", info("Player.Process(audiosamplerate)") or "") or 0)   # '44,100' / '48.000': thousands marks
    bits = info("Player.Process(audiobitspersample)")

    # badges
    put("b.res", res_badge)
    if hdr == "dolbyvision":
        put("b.dv", ("DOLBY VISION 2" if dvn.get("dv2") else "DOLBY VISION") + (f" P{prof.group(1)}" if prof else "") + (f" {layer}" if layer else ""))
        put("b.hdr", "")
    else:
        put("b.dv", "")
        put("b.hdr", {"hdr10": "HDR10", "hdr10plus": "HDR10+", "hlg": "HLG"}.get(hdr, ""))
    put("b.vc", f"{vname} 10-bit" if vname and ten else vname)
    put("b.remux", "REMUX" if re.search(r"remux", fname or "", re.I) else "")
    put("b.ac", ABADGE.get(acodec, acodec.upper()))
    put("b.imm", f"ATMOS {chs}".strip() if atmos else f"DTS:X {chs}".strip() if dtsx else "")
    put("b.ch", "" if (atmos or dtsx) else chs)
    subs_on = xbmc.getCondVisibility("VideoPlayer.SubtitlesEnabled")
    sl = info("VideoPlayer.SubtitlesLanguage")
    put("b.sub", t(f"{lang_short(sl)} subtitles", f"{lang_short(sl)} ondertitels") if subs_on and sl else "")

    # tiles
    hdr_word = {"dolbyvision": "Dolby Vision", "hdr10": "HDR10", "hdr10plus": "HDR10+", "hlg": "HLG"}.get(hdr, "")
    put("t1.big", f"{res_badge} HDR" if hdr_word else res_badge)
    put("t1.sub", " · ".join(x for x in (f"{w}×{h}" if w and h else "", fps) if x))
    put("t2.big", hdr_word or "SDR")
    put("t2.sub", t(f"profile {prof.group(1)}", f"profiel {prof.group(1)}") + (f" {layer}" if layer else "") if hdr == "dolbyvision" and prof else "")
    put("t3.big", (f"Atmos {chs}" if atmos else f"DTS:X {chs}" if dtsx else chs or along).strip())
    khz = (f"{rate / 1000:g} kHz" if rate else "")
    put("t3.sub", " · ".join(x for x in (ABADGE.get(acodec, along) if (atmos or dtsx or chs) else "", khz) if x))
    vbr = num(info("Player.Process(videolivebitrate)"))
    abr_k = float(re.sub(r"\D", "", info("Player.Process(audiolivebitrate)") or "") or 0)
    abr = abr_k / 1024.0
    total = vbr + abr
    if total:
        _STATE["hist"] = (_STATE["hist"] + [total])[-40:]
    put("t4.big", f"{total:.1f} Mb/s" if total else "–")
    put("t4.sub", t(f"picture {vbr:.1f} · audio {abr:.1f}", f"beeld {vbr:.1f} · audio {abr:.1f}") if total else "")
    if len(_STATE["hist"]) >= 2:
        try:
            put("spark", spark(_STATE["hist"]))
        except Exception as error:  # noqa: BLE001
            xbmc.log(f"[plugin.video.dexhub] playerinfo spark: {error}", xbmc.LOGINFO)
    cache = num(info("Player.CacheLevel"))
    ahead = ""
    try:
        total_s = xbmc.Player().getTotalTime()
        pc, pp = num(info("Player.ProgressCache")), num(info("Player.Progress"))
        if total_s and pc > pp:
            ahead_s = int((pc - pp) / 100.0 * total_s)
            ahead = L(f"{ahead_s} ثانية", f"{ahead_s} s ahead") if ahead_s < 600 else L(f"{ahead_s // 60} دقيقة", f"{ahead_s // 60} min ahead")
    except Exception:  # noqa: BLE001
        pass
    put("t5.big", f"{cache:.0f}%")  # cache and ahead go on to the overview (lux_tab)
    put("t5.sub", ahead)
    put("t5.bar", step(cache))

    # system
    cpu_text = info("System.CpuUsage")
    cores = [float(x) for x in re.findall(r"#\d+:\s*([\d.,]+)%", cpu_text.replace(",", "."))]
    avg = sum(cores) / len(cores) if cores else num(cpu_text)
    put("cores", min(len(cores), 8))
    for i in range(8):
        put(f"core{i}", max(1, min(27, round(cores[i] * 27 / 100))) if i < len(cores) else "")
    put("cores.label", t(f"CPU per core · avg. {avg:.0f}%", f"CPU per kern · gem. {avg:.0f}%") if cores else t(f"CPU · {avg:.0f}%", f"CPU · {avg:.0f}%"))
    ct, gt = celsius("System.CPUTemperature"), celsius("System.GPUTemperature")
    mem_p = num(info("System.Memory(used.percent)"))
    mem_u = info("System.Memory(used)").replace("MB", " MB").replace("GB", " GB").replace("  ", " ")
    put("t6.big", f"CPU {avg:.0f}%")
    put("t6.sub", " · ".join(x for x in (f"{ct:.0f} °C" if ct >= 0 else "", t(f"{mem_p:.0f}% memory", f"{mem_p:.0f}% geheugen")) if x))
    put("t6.bar", step(mem_p))
    put("m.ct", f"{ct:.0f} °C" if ct >= 0 else "–")
    put("m.ct.bar", step(ct) if ct >= 0 else 0)
    put("m.gt", f"{gt:.0f} °C" if gt >= 0 else "–")
    put("m.gt.bar", step(gt) if gt >= 0 else 0)
    put("m.mem", f"{mem_p:.0f}% · {mem_u}".strip(" ·"))
    put("m.mem.bar", step(mem_p))
    clk = num(info("System.CpuFrequency"))
    if not _STATE["maxclk"]:
        try:
            with open("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq") as handle:
                _STATE["maxclk"] = int(handle.read().strip()) / 1000.0
        except (OSError, ValueError):
            _STATE["maxclk"] = 0.0
    _STATE["maxclk"] = max(_STATE["maxclk"], clk)
    put("m.clk", f"{clk:.0f} MHz" if clk else "–")
    put("m.clk.bar", step(clk / _STATE["maxclk"] * 100) if clk and _STATE["maxclk"] else 0)
    rfps = num(info("System.FPS"))
    vfps = num(fps)
    put("m.fps", f"{rfps:.2f} fps" if rfps else "–")
    put("m.fps.bar", step(min(100.0, rfps / vfps * 100)) if rfps and vfps else 0)
    vq = num(info("Player.Process(videoqueuelevel)"))
    aq = num(info("Player.Process(audioqueuelevel)"))
    put("m.vq", f"{vq:.0f}%")
    put("m.vq.bar", step(vq))

    # rows: source
    put("r.file", middle(fname or ""))
    stream = xbmc.getCondVisibility("Player.IsInternetStream")
    loc = location(path)
    put("r.loc", f"{loc} · stream" if stream and loc else loc)
    ext = os.path.splitext(urllib.parse.urlparse(fname or "").path)[1].lower().lstrip(".")
    put("r.cont", " · ".join(x for x in (CONTAINER.get(ext, ext.upper()), _STATE["size"]) if x))
    put("r.rate", t(f"{total:.1f} Mb/s · picture {vbr:.1f} · audio {abr:.1f}", f"{total:.1f} Mb/s · beeld {vbr:.1f} · audio {abr:.1f}") if total else "–")
    # video
    scan = info("Player.Process(videoscantype)").lower()
    scan_word = t("progressive", "progressief") if scan.startswith("p") else t("interlaced", "geïnterlaced") if scan.startswith("i") else ""
    put("r.res", " · ".join(x for x in (f"{w}×{h}" if w and h else "", f"{fps} fps" if fps else "", scan_word) if x))
    if hdr == "dolbyvision":
        put("r.hdr", " · ".join(x for x in ("Dolby Vision", (t("profile ", "profiel ") + prof.group(1) + (f" {layer}" if layer else "")) if prof else "", "BT.2020") if x))
    elif hdr_word:
        put("r.hdr", f"{hdr_word} · BT.2020")
    else:
        put("r.hdr", "SDR")
    dar = info("Player.Process(videodar)")
    depth = srcbits or ("10-bit" if ten else "")
    put("r.fmt", " · ".join(x for x in (depth or pix, f"{dar}:1" if dar else "") if x))
    hw = xbmc.getCondVisibility("Player.Process(videohwdecoder)")
    put("r.vdec", " · ".join(x for x in (info("Player.Process(videodecoder)"), "hardware" if hw else "software") if x))
    disp = info("System.ScreenResolution")
    disp = re.sub(r"(\d)\s*x\s*(\d)", r"\1×\2", disp).replace(" - ", " · ")
    disp = re.sub(r"(\d)Hz", r"\1 Hz", disp)
    put("r.disp", disp)
    put("r.vq", f"{vq:.0f}%")
    put("r.vq.dot", "low" if vq <= 20 else "ok")
    # audio
    tr = tracks(now)
    streams = tr.get("audiostreams") or []
    cur = tr.get("currentaudiostream") or {}
    idx = next((n for n, s in enumerate(streams, 1) if s.get("index") == cur.get("index")), 0)
    bits_track = [t(f"{idx} of {len(streams)}", f"{idx} van {len(streams)}") if idx and len(streams) > 1 else "",
                  lang_name(cur.get("language") or info("VideoPlayer.AudioLanguage")), cur.get("name") or aname_stream]
    put("r.atrack", " · ".join(x for x in bits_track if x))
    ch_word = (t(f"{chn} channel ({chs})", f"{chn} kanaal ({chs})") if chn == 1 else
               t(f"{chn} channels ({chs})", f"{chn} kanalen ({chs})")) if chn else ""
    put("r.afmt", " · ".join(x for x in (along, ch_word) if x))
    put("r.aq", " · ".join(x for x in (khz, f"{bits} bit" if bits and bits != "0" else "") if x))
    adec = info("Player.Process(audiodecoder)")
    adec = "" if adec.lower() in ("unknown", "none") else adec
    if adec.lower().startswith("pt-"):
        adec += t(" · passthrough to receiver", " · passthrough naar receiver")
    put("r.adec", adec)
    put("r.aqueue", f"{aq:.0f}%")
    put("r.aqueue.dot", "low" if aq <= 20 else "ok")
    # subtitles
    subs = tr.get("subtitles") or []
    cs = tr.get("currentsubtitle") or {}
    if tr.get("subtitleenabled") and cs:
        sidx = next((n for n, s in enumerate(subs, 1) if s.get("index") == cs.get("index")), 0)
        codec = (cs.get("codec") or "").upper().replace("SUBRIP", "SRT")
        put("r.sub", " · ".join(x for x in (lang_name(cs.get("language")) or cs.get("name"), codec,
                                             t(f"{sidx} of {len(subs)}", f"{sidx} van {len(subs)}") if sidx else "") if x))
    else:
        put("r.sub", t("Off", "Uit") + (t(f" · {len(subs)} available", f" · {len(subs)} beschikbaar") if subs else ""))
    # network
    put("r.buf", " · ".join(x for x in (f"{cache:.0f}%", ahead) if x))
    put("r.buf.dot", "low" if cache <= 20 else "ok")
    put("r.type", t("Stream · internet", "Stream · internet") if stream else t("Local file", "Lokaal bestand"))

    # ======================================================================== tab 2: video
    try:
        video_tab(locals())
    except Exception as error:  # noqa: BLE001
        xbmc.log(f"[plugin.video.dexhub] playerinfo video: {error}", xbmc.LOGINFO)
    try:
        audio_tab(locals())
    except Exception as error:  # noqa: BLE001
        xbmc.log(f"[plugin.video.dexhub] playerinfo audio: {error}", xbmc.LOGINFO)
    try:
        cb1_tab(locals())
    except Exception as error:  # noqa: BLE001
        xbmc.log(f"[plugin.video.dexhub] playerinfo cb1: {error}", xbmc.LOGINFO)
    try:
        lux_tab(locals())
    except Exception as error:  # noqa: BLE001
        xbmc.log(f"[plugin.video.dexhub] playerinfo overview: {error}", xbmc.LOGINFO)


# ============================================================== v5.10.676: the overview, new look
# tools/ppi_lux_xml.py draws it (tab 1; Window(Home).Property(dh.ppi.lux) = 0 brings the previous one back),
# tools/ppi_lux_assets.py its fixed pictures (media/dhppi/lux). Cards: brightness now (a log graph), the colours
# (CIE 1931), the screen to scale, the network, the sound with its room, Dolby Vision and the processing.
LUM_T, LUM_B = 6, 6
LUM_W, LUM_H = 354, 196                         # half as wide as shown: a graph is drawn every second
NET_W, NET_H = 354, 170
LANG_AR = {"ara": "عربي", "eng": "إنجليزي", "fre": "فرنسي", "fra": "فرنسي", "spa": "إسباني", "ger": "ألماني",
           "deu": "ألماني", "ita": "إيطالي", "jpn": "ياباني", "kor": "كوري", "hin": "هندي", "tur": "تركي",
           "rus": "روسي", "por": "برتغالي", "chi": "صيني", "zho": "صيني", "per": "فارسي", "fas": "فارسي",
           "heb": "عبري", "dut": "هولندي", "nld": "هولندي", "pol": "بولندي", "swe": "سويدي", "tha": "تايلندي"}
LANG_TWO = {"ar": "ara", "en": "eng", "fr": "fre", "es": "spa", "de": "ger", "it": "ita", "ja": "jpn", "ko": "kor", "hi": "hin",
            "tr": "tur", "ru": "rus", "pt": "por", "zh": "chi", "fa": "per", "he": "heb", "nl": "dut", "pl": "pol", "sv": "swe", "th": "tha"}
ASPECTS = (133, 166, 178, 185, 200, 220, 235, 240, 276)


def L(ar, en):
    return ar if AR else en


def lang_word(code):
    code = (code or "").lower()[:3]
    code = LANG_TWO.get(code, code)
    if AR and code in LANG_AR:
        return LANG_AR[code]
    return lang_name(code)


def lum_y(value, height=LUM_H):
    """A brightness on the graph's log scale: 0.5 nits at the foot, 10 000 at the top."""
    value = max(float(value or 0), 0.5)
    return LUM_T + (height - LUM_T - LUM_B) * (1 - math.log10(value / 0.5) / math.log10(20000))


def chart(series, W, H, tag, ymap, marks=()):
    """A graph as a PNG: each series (values, (r, g, b), fill 0..1, line width) from the oldest on the left to
    now on the right, with an area under it when it has a fill; marks: (value, (r, g, b)) dashed across."""
    px = bytearray(W * H * 4)

    def plot(x, y, rgb, a):
        if 0 <= x < W and 0 <= y < H and a > 0:
            i = (y * W + x) * 4
            old = px[i + 3] / 255.0
            out = a + old * (1 - a)
            for k in range(3):
                px[i + k] = int((rgb[k] * a + px[i + k] * old * (1 - a)) / out) if out else 0
            px[i + 3] = int(out * 255)
    for vals, rgb, fill, width in series:
        vals = [v for v in vals[-60:]]
        if len(vals) < 2:
            continue
        ys = []
        for x in range(W):
            pos = x / (W - 1) * (len(vals) - 1)
            i = int(pos)
            f = pos - i
            v = vals[i] if i + 1 >= len(vals) else vals[i] * (1 - f) + vals[i + 1] * f
            ys.append(ymap(v))
        if fill:                                # 28 Dec 2026: written straight in, a blend a pixel held the page up
            inks = [bytes(rgb) + bytes((a,)) for a in range(256)]
            full, step_ = fill * 0.85 * 255, W * 4
            for x in range(W):
                top = max(0, int(ys[x]))
                fall = full / max(1, H - top)
                at = (top * W + x) * 4
                for n in range(H - top):
                    px[at:at + 4] = inks[int(full - fall * n)]
                    at += step_
        half = width / 2.0
        for x in range(W):
            a, b = ys[x - 1] if x else ys[x], ys[x]
            lo, hi = min(a, b) - half, max(a, b) + half
            for y in range(max(0, int(lo) - 1), min(H, int(hi) + 2)):
                cover = min(1.0, max(0.0, min(y + 1, hi) - max(y, lo)))
                plot(x, y, rgb, cover)
    for value, rgb in marks:
        y = int(round(ymap(value)))
        for x in range(W):
            if (x // 4) % 2 == 0:
                plot(x, y, rgb, 0.95)
                plot(x, y + 1, rgb, 0.5)
    rows = [px[r * W * 4:(r + 1) * W * 4] for r in range(H)]
    folder = xbmcvfs.translatePath(SPARK_DIR)
    os.makedirs(folder, exist_ok=True)
    _STATE["spark"] += 1
    name = f"{tag}_{int(time.time())}_{_STATE['spark']}.png"
    with open(os.path.join(folder, name), "wb") as handle:
        handle.write(_png(W, H, rows))
    for old in os.listdir(folder):
        if old != name and old.startswith(tag + "_"):
            try:
                if time.time() - os.path.getmtime(os.path.join(folder, old)) > 4:
                    os.remove(os.path.join(folder, old))
            except OSError:
                pass
    return SPARK_DIR + name


_FANART = {}


def _fanart(path):
    """The playing title's backdrop: Kodi's, else TMDb's (looked up once, in the background: a stream from an
    add-on often brings none, or Dex Hub's black placeholder)."""
    own = info("Player.Art(fanart)") or info("Player.Art(tvshow.fanart)")
    if own and not own.endswith(("black.png", "black.jpg")):
        return own
    key = HOME.getProperty("dexhub.np.key")          # nowplaying: movie|tmdb:940009|940009|tt18270542||
    if key in _FANART:
        return _FANART[key]
    _FANART[key] = ""
    parts = (key or "").split("|")
    if len(parts) < 4 or not (parts[2] or parts[3]):
        return ""

    def look():
        try:
            from .. import tmdb_direct
            media = "tv" if parts[0] in ("tv", "series", "episode") else "movie"
            art = tmdb_direct.art_for(tmdb_id=parts[2], imdb_id=parts[3], media_type=media) or {}
            _FANART[key] = art.get("fanart") or art.get("landscape") or ""
        except Exception as exc:  # noqa: BLE001
            xbmc.log(f"[DexHub] ppi: fanart: {exc}", xbmc.LOGDEBUG)
    import threading
    threading.Thread(target=look, name="dexhub-ppi-fanart", daemon=True).start()
    return ""


_PLATFORM = []


def platform():
    """The system playing: LibreELEC × CB1, CoreELEC, LibreELEC, Android... (the processing card's corner)."""
    if not _PLATFORM:
        text = ""
        try:
            with open("/etc/os-release", encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            pass
        if "CB1" in text or info("Player.Process(videoprocessingengine)").upper().startswith("CB1"):
            name = "LibreELEC · CB1"
        elif "coreelec" in text.lower():
            name = "CoreELEC"
        elif "libreelec" in text.lower():
            name = "LibreELEC"
        elif xbmc.getCondVisibility("System.Platform.Android"):
            name = "Android"
        else:
            name = ""
        _PLATFORM.append(name)
    return _PLATFORM[0]


def lux_tab(v):
    hdr = v["hdr"]
    tab = HOME.getProperty(P + "tab") or "1"           # only the graphs of the tab on screen are drawn
    # the head: the title's logo (else its name), a line under it, two chips
    logo = (HOME.getProperty("dexhub.np.logo") or info("Player.Art(clearlogo)") or info("Player.Art(tvshow.clearlogo)"))
    put("lx.logo", logo)
    put("lx.fanart", _fanart(v["path"]))
    show = info("VideoPlayer.TVShowTitle")
    title = HOME.getProperty("dexhub.np.title") or info("VideoPlayer.Title") or v["fname"]
    put("lx.title", show or title)
    year = info("VideoPlayer.Year")
    if show:
        s_, e_ = info("VideoPlayer.Season"), info("VideoPlayer.Episode")
        kind = " · ".join(x for x in (f"S{s_} E{e_}" if s_ and e_ else "", info("VideoPlayer.Title")) if x)
    else:
        kind = L("فيلم", "Film")
    put("lx.meta", "  ·  ".join(x for x in (year, kind, info("Player.Duration")) if x))
    tr = v["tr"]
    cur = tr.get("currentaudiostream") or {}
    alang = lang_word(cur.get("language") or info("VideoPlayer.AudioLanguage"))
    put("lx.chip1", (L(f"صوت {alang}", f"{alang} audio") if alang else ""))
    sl = info("VideoPlayer.SubtitlesLanguage")
    subs_on = xbmc.getCondVisibility("VideoPlayer.SubtitlesEnabled")
    slang = lang_word(sl) if subs_on and sl else ""
    put("lx.chip2", (L(f"ترجمة {slang}", f"{slang} subtitles") if slang else ""))
    put("lx.chip2.ar", "1" if (sl or "").lower().startswith("ar") and subs_on else "")
    try:
        chap, chaps = int(info("Player.Chapter") or 0), int(info("Player.ChapterCount") or 0)
    except ValueError:
        chap = chaps = 0
    ends = info("Player.FinishTime")
    put("lx.clock", "   ·   ".join(x for x in ((L(f"الفصل {chap} من {chaps}", f"Chapter {chap} of {chaps}") if chaps > 1 and chap else ""),
                                              (L(f"ينتهي {ends}", f"Ends {ends}") if ends else "")) if x))
    put("lx.file", v["fname"])

    # brightness now
    meta = {}
    if hdr in ("dolbyvision", "hdr10", "hdr10plus", "hlg"):
        try:
            from .. import hdr_meta
            meta = hdr_meta.read(info("Player.Process(video.sidedata)"))
        except Exception:  # noqa: BLE001
            meta = {}
    frame = meta.get("frame")
    master = meta.get("mastering")
    peak_ref = (master or {}).get("max") or (frame or {}).get("src_max") or 0
    if frame:
        _STATE["lhist"] = (_STATE["lhist"] + [frame["max"]])[-60:]
        _STATE["ahist"] = (_STATE["ahist"] + [frame["avg"]])[-60:]
    live = _LIVE["picture"].step() if _LIVE["picture"].ok else None
    if live:
        # the metadata's value holds for a whole shot, in many films for the whole film: the frame itself moves
        _STATE["lhist"] = (_STATE["lhist"][:-1] if frame else _STATE["lhist"]) + [live["max"]]
        _STATE["ahist"] = (_STATE["ahist"][:-1] if frame else _STATE["ahist"]) + [live["avg"]]
        _STATE["lhist"], _STATE["ahist"] = _STATE["lhist"][-60:], _STATE["ahist"][-60:]
        shown = {"max": live["max"], "avg": live["avg"]}
    else:
        shown = frame
    has_lum = len(_STATE["lhist"]) >= 2
    put("lx.l.on", "1" if shown else "")
    put("lx.l.live", "1" if live else "")
    put("lx.l.kick", L("مقاسة من الصورة نفسها", "measured from the picture") if live else
        ("Dolby Vision L1" if (frame or {}).get("kind") == "dv" else "HDR10+") + L(" · آخر دقيقة", " · last minute") if frame else "")
    vals = [(_nits(shown["max"]) if shown else "–", L("الحين", "Now")),
            (_nits(shown["avg"]) if shown else "–", L("المتوسط", "Average")),
            (_nits(max(_STATE["lhist"])) if _STATE["lhist"] else "–", L("أعلى سطوع", "Peak")),
            (_nits(peak_ref) if peak_ref else "–", L("الماستر", "Master"))]
    for n, (val, key) in enumerate(vals, 1):
        put(f"lx.l{n}", val)
        put(f"lx.l{n}k", key)
    put("lx.l.none", "" if shown else (L("الصورة SDR · بدون بيانات سطوع لكل مشهد", "SDR picture · no scene brightness")
                                     if hdr not in ("dolbyvision", "hdr10", "hdr10plus", "hlg") else
                                     L("هالصورة ما فيها بيانات سطوع لكل مشهد", "No scene brightness in this picture")))
    if has_lum and tab == "1":
        put("lx.l.chart", chart([(_STATE["lhist"], (0xF2, 0xC1, 0x4E), 0.55, 3.0), (_STATE["ahist"], (0xB4, 0x8C, 0xFF), 0, 2.5)],
                                LUM_W, LUM_H, "luxl", lum_y, [(peak_ref, (0xFF, 0x7A, 0x6B))] if peak_ref else []))
    elif not has_lum:
        put("lx.l.chart", "")
    put("lx.l.mark", (f"MASTER {_nits(peak_ref)}" if peak_ref and has_lum else ""))
    put("lx.l.marky", str(int(round(lum_y(peak_ref)))) if peak_ref else "")

    # the colours
    wide = hdr in ("dolbyvision", "hdr10", "hdr10plus", "hlg")
    gamut = "2020" if wide else "709"
    if master and master.get("gamut") == "P3":
        gamut_word = "BT.2020"
    else:
        gamut_word = "BT.2020" if wide else "BT.709"
    put("lx.c.gamut", gamut)
    put("lx.c.range", gamut_word)
    put("lx.c.note", L("ماستر P3", "P3 master") if master and master.get("gamut") == "P3" else "")
    put("lx.c.transfer", {"hlg": "HLG"}.get(hdr, "PQ") if wide else "SDR · gamma")
    put("lx.c.depth", "10-bit" if v["ten"] else "8-bit")
    put("lx.c.depthnote", L("مليار لون", "1 billion colours") if v["ten"] else L("16.7 مليون لون", "16.7 M colours"))

    # the screen
    try:
        width, height = int(v["w"] or 0), int(v["h"] or 0)
    except ValueError:
        width = height = 0
    dar = num(info("Player.Process(videodar)")) or (width / float(height) if width and height else 1.78)
    put("lx.s.ar", str(min(ASPECTS, key=lambda a: abs(a / 100.0 - dar))))
    disp = info("System.ScreenResolution")
    m = re.search(r"(\d+)\s*x\s*(\d+)", disp)
    hz = re.search(r"@\s*([\d.,]+)", disp)
    hz_v = num(hz.group(1)) if hz else 0.0
    vfps = num(v["fps"])
    match = hz_v and vfps and any(abs(hz_v - vfps * k) < 0.05 for k in (1, 2))
    put("lx.s.kick", " · ".join(x for x in (f"{dar:.2f}:1" if dar else "", f"{hz_v:.0f} Hz" if hz_v else "") if x))
    put("lx.s.line1", L("الصورة ", "Picture ") + (f"{width}×{height} · {dar:.2f}:1" if width else ""))
    bars = ""
    if m and width and height:
        sw, sh = int(m.group(1)), int(m.group(2))
        shown = sw / dar if dar else sh
        if sh - shown > 8:
            bars = L(f"أشرطة سوداء {int((sh - shown) / 2)} بكسل فوق وتحت", f"Black bars {int((sh - shown) / 2)} px above and below")
    put("lx.s.line2", " · ".join(x for x in (bars, (L("الإطارات تطابق الشاشة ✓", "Frame rate matches ✓") if match else
                                                  (L(f"الشاشة {hz_v:.2f} Hz", f"Screen at {hz_v:.2f} Hz") if hz_v else ""))) if x))
    put("lx.s.tv", f"{m.group(1)}×{m.group(2)}" if m else "")

    # the film itself inside the TV only where a second picture of it draws right (tools/ppi_lux_xml.py, tv())
    put("lx.s.live", "1" if _cb1_build() and (info("Player.Process(videooutputhdrtype)") or "").lower() == "dolbyvision" else "")

    # the network
    stream = xbmc.getCondVisibility("Player.IsInternetStream")
    total = v["total"]
    if not total:
        # Kodi's own labels where the build has no live bitrate (CoreELEC, stock Kodi): kb/s
        total = (num(info("VideoPlayer.VideoBitrate")) + num(info("VideoPlayer.AudioBitrate"))) / 1000.0
    cache = v["cache"]
    if total:
        _STATE["nhist"] = (_STATE["nhist"] + [total])[-60:]
    _STATE["bhist"] = (_STATE["bhist"] + [cache])[-60:]
    nh = _STATE["nhist"]
    top = max(10.0, math.ceil(max(nh + [0]) / 10.0) * 10) if nh else 40.0
    put("lx.n.kick", (location(v["path"]) if stream else L("ملف محلي", "Local file")))
    put("lx.n1", f"{total:.1f}" if total else "–")
    put("lx.n2", f"{sum(nh) / len(nh):.1f}" if nh else "–")
    put("lx.n3", f"{max(nh):.1f}" if nh else "–")
    put("lx.n4", f"{cache:.0f}%")
    put("lx.n4s", v["ahead"])
    for n in range(5):
        put(f"lx.n.t{n}", f"{top * n / 4:g}")
    if tab == "1" and (len(nh) >= 2 or len(_STATE["bhist"]) >= 2):
        put("lx.n.chart", chart([(nh, (0x7C, 0xC4, 0xFF), 0.5, 2.5),
                                 ([b * top / 100.0 for b in _STATE["bhist"]], (0x5C, 0xD6, 0xC8), 0, 2.0)],
                                NET_W, NET_H, "luxn", lambda val: 6 + (NET_H - 12) * (1 - val / top)))

    # the system (v5.10.676: back on the overview, under the network)
    ct, gt, mem_p, rfps, vfps = v["ct"], v["gt"], v["mem_p"], v["rfps"], v["vfps"]
    put("lx.y1", " · ".join(x for x in (f"{v['avg']:.0f}%", f"{ct:.0f} °C" if ct >= 0 else "") if x))
    put("lx.y1.bar", step(v["avg"]))
    put("lx.y2", f"{gt:.0f} °C" if gt >= 0 else "–")
    put("lx.y2.bar", step(gt) if gt >= 0 else 0)
    put("lx.y3", f"{mem_p:.0f}%")
    put("lx.y3.bar", step(mem_p))
    put("lx.y4", f"{rfps:.2f} fps" if rfps else "–")
    put("lx.y4.bar", step(min(100.0, rfps / vfps * 100)) if rfps and vfps else 0)

    # the sound
    acodec, chs, atmos, dtsx = v["acodec"], v["chs"], v["atmos"], v["dtsx"]
    put("lx.a.kick", " · ".join(x for x in (chs + (" + 4" if (atmos or dtsx) and chs else ""), "Atmos" if atmos else "DTS:X" if dtsx else "") if x))
    put("lx.a.track", " · ".join(x for x in (alang, ABADGE.get(acodec, v["along"]) + (" Atmos" if atmos and "Atmos" not in ABADGE.get(acodec, "") else "")) if x))
    put("lx.a.ch", (chs + L(" + 4 ارتفاع", " + 4 height") if (atmos or dtsx) and chs else chs) + (f" · {v['khz']}" if v["khz"] else ""))
    adec = info("Player.Process(audiodecoder)")
    put("lx.a.out", "Bitstream ✓" if adec.lower().startswith("pt-") else " ".join(x for x in ("PCM", sent_layout(v)) if x))
    subs = tr.get("subtitles") or []
    cs = tr.get("currentsubtitle") or {}
    sidx = next((n for n, s_ in enumerate(subs, 1) if s_.get("index") == cs.get("index")), 0)
    put("lx.a.sub", (" · ".join(x for x in (lang_word(cs.get("language")), L(f"{sidx} من {len(subs)}", f"{sidx} of {len(subs)}") if sidx else "") if x))
        if tr.get("subtitleenabled") and cs else L("مطفية", "Off"))

    # the video tab (v5.10.676): the picture's bitrate, its HDR metadata
    vh = _STATE["vhist"]
    put("lx.v.kick", v["vname"] + (" 10-bit" if v["ten"] else ""))
    put("lx.v.avg", f"{sum(vh) / len(vh):.1f} Mb/s" if vh else "–")
    put("lx.v.peak", f"{max(vh):.1f} Mb/s" if vh else "–")
    vtop = max(10.0, math.ceil(max(vh + [0]) / 10.0) * 10) if vh else 40.0
    for n in range(5):
        put(f"lx.v.t{n}", f"{vtop * n / 4:g}")
    if tab == "2":
        put("lx.v.chart", chart([(vh, (0x7C, 0xC4, 0xFF), 0.5, 2.5)], NET_W, NET_H, "luxv",
                                lambda val: 6 + (NET_H - 12) * (1 - val / vtop)) if len(vh) >= 2 else "")
    if master:
        put("lx.c.master", f"{_nits(master['min'])}–{_nits(master['max'])}")
    elif frame and frame.get("src_max"):
        put("lx.c.master", f"{_nits(frame['src_min'])}–{_nits(frame['src_max'])}")
    else:
        put("lx.c.master", "–")
    hrows = []
    fmt_word = {"dolbyvision": "Dolby Vision", "hdr10": "HDR10", "hdr10plus": "HDR10+", "hlg": "HLG"}.get(hdr, "SDR")
    hrows.append((L("الصيغة", "Format"), fmt_word))
    if master:
        hrows.append((L("شاشة الماستر", "Mastering display"), f"{_nits(master['min'])} – {_nits(master['max'])} nits" + (f" · {master['gamut']}" if master.get("gamut") else "")))
    if meta.get("cll"):
        hrows.append(("MaxCLL · MaxFALL", f"{meta['cll']['maxcll']} · {meta['cll']['maxfall']} nits"))
    if frame:
        hrows.append((L("المشهد الحين", "Scene now"), L(f"أعلى {_nits(frame['max'])} · متوسط {_nits(frame['avg'])} nits",
                                                        f"peak {_nits(frame['max'])} · average {_nits(frame['avg'])} nits")))
        if frame.get("src_max"):
            hrows.append((L("مدى المصدر", "Source range"), f"{_nits(frame['src_min'])} – {_nits(frame['src_max'])} nits"))
    cm = info("Player.Process(videodvcmversion)")
    if cm:
        hrows.append((L("نسخة البيانات", "Metadata version"), cm))
    put("lx.h.kick", ("Dolby Vision L1" if (frame or {}).get("kind") == "dv" else "HDR10+") if frame else "")
    if len(hrows) == 1:
        hrows.append(("", L("ما فيه بيانات HDR في هالصورة", "No HDR metadata in this picture")))
    for n in range(1, 7):
        key, val = hrows[n - 1] if n <= len(hrows) else ("", "")
        put(f"lx.h.k{n}", key)
        put(f"lx.h.v{n}", val)

    # the audio tab's corners: what the room and the channels show, without their own names again
    put("lx.a.roomk", HOME.getProperty(P + "a.roomlabel").split(" · ", 1)[-1] if " · " in HOME.getProperty(P + "a.roomlabel") else "")
    put("lx.a.chk", HOME.getProperty(P + "a.chlabel").split(" · ", 1)[-1] if " · " in HOME.getProperty(P + "a.chlabel") else "")

    # Dolby Vision and the processing
    dv = hdr == "dolbyvision"
    dovi = meta.get("dovi") or {}
    rows = []
    if dv:
        prof = info("Player.Process(videodvprofile)") or (v["prof"].group(1) if v["prof"] else "")
        level = info("Player.Process(videodvlevel)") or (str(dovi.get("level")) if dovi.get("level") else "")
        rows.append((L("البروفايل", "Profile"), " · ".join(x for x in (prof, L(f"المستوى {level}", f"level {level}") if level else "") if x)))
        # the layers: CB1 names them; Kodi 22 / CoreELEC name the enhancement layer; else the sidedata
        el = (info("Player.Process(video.dovi.el.type)") or info("Player.Process(amlogic.dv.el)")).upper()
        dual = meta.get("dual")
        layers = info("Player.Process(videodvlayers)") or " ".join(x for x in (
            "BL ✓", "RPU ✓", ("EL ✓ " + el).strip() if (el and el not in ("0", "NONE", "FALSE")) or dual or dovi.get("el") else "EL —") if x)
        rows.append((L("الطبقات", "Layers"), layers))
    if peak_ref:
        low = (master or {}).get("min") or (frame or {}).get("src_min") or 0
        rows.append((L("الماستر", "Master"), f"{_nits(low)} – {_nits(peak_ref)} nits"))
    light = meta.get("cll")
    if light:
        rows.append(("MaxCLL/FALL", f"{light['maxcll']} · {light['maxfall']}"))
    hw = xbmc.getCondVisibility("Player.Process(videohwdecoder)") or "vaapi" in info("Player.Process(videodecoder)")
    rows.append((L("فك الترميز", "Decoder"), " · ".join(x for x in (info("Player.Process(videodecoder)"), L("عتادي ✓", "hardware ✓") if hw else L("برمجي", "software")) if x)))
    mode = info("Player.Process(videoprocessingmode)")
    vs10 = info("Player.Process(amlogic.vs10.mode)")          # CoreELEC: the Amlogic VS10 engine's mode
    if mode:
        rows.append((L("المعالجة", "Processing"), re.sub(r"^Dolby Vision\s+", "", mode)))
    elif vs10:
        rows.append((L("المعالجة", "Processing"), "VS10 · " + vs10))
    out = (info("Player.Process(videooutputhdrtype)") or "").lower()
    eotf = info("Player.Process(amlogic.eoft_gamut)")          # CoreELEC: what goes to the TV
    if out:
        rows.append((L("للتلفزيون", "To the TV"), " · ".join(x for x in (HDR_NAME.get(out, out.upper()), info("Player.Process(videooutputbits)")) if x)))
    elif eotf:
        rows.append((L("للتلفزيون", "To the TV"), eotf))
    flags = [f for f in meta.get("flags") or [] if f]
    if flags:
        words = {"converted": L("محوّل", "converted"), "rpu-removed": L("RPU محذوف", "RPU removed"),
                 "hdr10plus-removed": L("HDR10+ محذوف", "HDR10+ removed"), "l5-zeroed": L("L5 مصفّر", "L5 zeroed")}
        rows.append((L("على الإطار", "On the frame"), " · ".join(words.get(f, f) for f in flags)))
    put("lx.p.kick", platform())
    put("lx.p.head", "Dolby Vision" if dv else L("المعالجة", "Processing"))
    for n in range(1, 8):
        key, val = rows[n - 1] if n <= len(rows) else ("", "")
        put(f"lx.p.k{n}", key)
        put(f"lx.p.v{n}", val)


def kodi_settings(now):
    """Kodi's audio output settings (every 10 s)."""
    if now - _STATE["sett"] < 10 and _STATE["set"]:
        return _STATE["set"]
    _STATE["sett"] = now
    out = {}
    for key in ("audiooutput.audiodevice", "audiooutput.passthroughdevice", "audiooutput.config", "audiooutput.channels", "audiooutput.passthrough"):
        try:
            req = {"jsonrpc": "2.0", "id": 1, "method": "Settings.GetSettingValue", "params": {"setting": key}}
            out[key] = (json.loads(xbmc.executeJSONRPC(json.dumps(req))).get("result") or {}).get("value")
        except Exception:  # noqa: BLE001
            out[key] = None
    _STATE["set"] = out
    return out


def sent_layout(v):
    """The channels that leave the box as PCM: the system's own word (the Dex Hub edition), else the smaller of the
    track's and the speakers chosen in Kodi."""
    own = HOME.getProperty("hades.audio.sent")
    if re.fullmatch(r"\d\.\d", own or ""):
        return own
    cfg = SPEAKER_CONFIG.get(kodi_settings(v["now"]).get("audiooutput.channels"), "")
    return min((x for x in (cfg, v["chs"]) if x), key=num, default="")


def device_name(raw):
    """'ALSA:hdmi:CARD=PCH,DEV=0|HDA Intel PCH, HDMI 0' -> 'HDA Intel PCH, HDMI 0'; 'AudioTrack (RAW)' stays."""
    raw = str(raw or "")
    if "|" in raw:
        raw = raw.split("|", 1)[1]
    elif ":" in raw:
        raw = raw.split(":", 1)[1]
    return raw.strip() or ""


SPEAKER_CONFIG = {1: "2.0", 2: "2.1", 3: "3.0", 4: "3.1", 5: "4.0", 6: "4.1", 7: "5.0", 8: "5.1", 9: "7.0", 10: "7.1"}   # Kodi's own numbers (1 is 2.0)


def video_tab(v):
    w, h, fps, hdr = v["w"], v["h"], v["fps"], v["hdr"]
    res_badge, prof, layer, pix, ten, vname = v["res_badge"], v["prof"], v["layer"], v["pix"], v["ten"], v["vname"]
    dvn = v.get("dvn") or {}                       # what the release name says about Dolby Vision (profile, FEL, DV2)
    try:
        width = int(w or 0)
    except ValueError:
        width = 0
    box = "4k" if width >= 3000 else "1080" if width >= 1200 else "sd"
    put("v.resbox", box)
    put("v.reslabel", f"{res_badge} · {w}×{h}" if w and h else res_badge)
    put("v.resshort", res_badge)
    put("v.resnote", {"4k": t("4× the pixels of Full HD", "4× zoveel beeldpunten als Full HD"),
                      "1080": t("Full HD" if width >= 1900 else "HD", "Full HD" if width >= 1900 else "HD"),
                      "sd": t("standard definition", "standaard beeld")}[box])
    dar = info("Player.Process(videodar)")
    try:
        ratio = float(dar.replace(",", "."))
        named = "16:9" if abs(ratio - 1.78) < 0.02 else "4:3" if abs(ratio - 1.33) < 0.02 else "21:9" if 2.3 < ratio < 2.45 else ""
    except ValueError:
        named = ""
    put("v.dar", f"{dar}:1" + (f" ({named})" if named else "") if dar else "–")
    put("v.fps", f"{fps} fps" if fps else "–")
    put("v.scan", v["scan_word"] or "–")
    deint = info("Player.Process(deintmethod)")
    put("v.deint", deint if deint and deint.lower() not in ("none", "unknown", "") else t("not needed", "niet nodig"))
    bar = {"dolbyvision": "dv", "hdr10": "hdr10", "hdr10plus": "hdr10", "hlg": "hdr10"}.get(hdr, "sdr")
    put("v.hdrbar", bar)
    put("v.hb.dv", ("DOLBY VISION 2" if dvn.get("dv2") else "DOLBY VISION") if hdr == "dolbyvision" else "")
    dv_line(hdr, prof, layer, dvn)
    put("v.hb.hdr", {"hdr10": "HDR10", "hdr10plus": "HDR10+", "hlg": "HLG"}.get(hdr, ""))
    put("v.hb.sdr", "SDR" if bar == "sdr" else "")
    put("v.hb2", (t("PROFILE ", "PROFIEL ") + prof.group(1) + (f" {layer}" if layer else "")) if hdr == "dolbyvision" and prof else "")
    wide = bar != "sdr"
    put("v.gamut", "2020" if wide else "709")
    put("v.c1", t("Colours: ", "Kleuren: ") + ("[COLOR FFFFFFFF][B]BT.2020[/B][/COLOR]" if wide else "[COLOR FFFFFFFF][B]BT.709[/B][/COLOR]"))
    transfer = {"dolbyvision": "PQ", "hdr10": "PQ", "hdr10plus": "PQ", "hlg": "HLG"}.get(hdr, "SDR (gamma)")
    put("v.c2", t("Transfer: ", "Overdracht: ") + f"[COLOR FFFFFFFF][B]{transfer}[/B][/COLOR]")
    put("v.c3", ("[COLOR FFFFFFFF][B]10-bit[/B][/COLOR] · " + t("1 billion colours", "1 miljard kleuren")) if ten
        else ("[COLOR FFFFFFFF][B]8-bit[/B][/COLOR] · " + t("16.7 million colours", "16,7 miljoen kleuren")))
    put("v.p1k", t("File", "Bestand"))
    put("v.p1", f"{vname} 10-bit" if vname and ten else vname or "–")
    put("v.p1s", pix)
    put("v.p2k", t("Decoder", "Decoder"))
    put("v.p2", info("Player.Process(videodecoder)") or "–")
    hw = xbmc.getCondVisibility("Player.Process(videohwdecoder)")
    put("v.p2s", t("hardware ✓", "hardware ✓") if hw else "software")
    rfps = num(info("System.FPS"))
    put("v.p3k", t("Picture", "Beeld"))
    put("v.p3", f"{rfps:.2f} fps" if rfps else "–")
    put("v.p3s", t("drawn per second", "getekend per seconde"))
    disp = info("System.ScreenResolution")
    m = re.search(r"(\d+)\s*x\s*(\d+)", disp)
    hz = num(re.search(r"@\s*([\d.,]+)", disp).group(1)) if re.search(r"@\s*([\d.,]+)", disp) else 0.0
    put("v.p4k", t("TV", "Tv"))
    put("v.p4", f"{m.group(1)}×{m.group(2)}" if m else disp)
    vfps = num(fps)
    match = hz and vfps and any(abs(hz - vfps * k) < 0.05 for k in (1, 2))
    put("v.p4s", f"@ {hz:.2f} Hz" + (" ✓" if match else "") if hz else "")
    vbr = v["vbr"]
    if vbr:
        _STATE["vhist"] = (_STATE["vhist"] + [vbr])[-40:]
        _STATE["peak"] = max(_STATE["peak"], vbr)
    put("v.br", f"{vbr:.1f} Mb/s" if vbr else "–")
    put("v.peak", t(f"peak {_STATE['peak']:.1f}", f"piek {_STATE['peak']:.1f}") if _STATE["peak"] else "")
    if len(_STATE["vhist"]) >= 2:
        put("v.spark", spark(_STATE["vhist"], 940, 120, "vspark"))
    hdr_live(hdr)


def _nits(value):
    """0.0001, 0.05, 146, 1000 (PQ gives 1000.6 for a 1000-nit master)."""
    if value < 0.01:
        return f"{value:.1g}" if value > 0 else "0"
    if value < 1:
        return f"{value:.2f}".rstrip("0").rstrip(".")
    if value >= 100 and abs(value - round(value, -1)) < 1.5:
        value = round(value, -1)
    return f"{value:.0f}"


def hdr_live(hdr):
    """v5.10.676: the picture's own HDR facts and its brightness now, from CB1's sidedata
    (hdr_meta): the mastering display, MaxCLL / MaxFALL and a live graph of each frame's
    peak (Dolby Vision L1 or HDR10+), the average under it. It holds while paused (CB1
    keeps the paused frame's snapshot)."""
    meta = {}
    if hdr in ("dolbyvision", "hdr10", "hdr10plus", "hlg"):
        try:
            from .. import hdr_meta
            meta = hdr_meta.read(info("Player.Process(video.sidedata)"))
        except Exception as exc:  # noqa: BLE001
            xbmc.log(f"[DexHub] ppi: hdr sidedata: {exc}", xbmc.LOGDEBUG)
    if not meta:
        put("v.lum.on", "")
        return
    put("v.lum.on", "1")
    facts = []
    master = meta.get("mastering")
    if master:
        facts.append(t("Mastered ", "Mastered ") + f"{_nits(master['min'])}–{_nits(master['max'])} nits"
                     + (f" · {master['gamut']}" if master.get("gamut") else ""))
    frame = meta.get("frame")
    if not master and frame and frame.get("src_max"):
        # Dolby Vision without the HDR10 records (profile 5, most of profile 8): its own source range
        facts.append(t("Mastered ", "Mastered ") + f"{_nits(frame['src_min'])}–{_nits(frame['src_max'])} nits")
    light = meta.get("cll")
    if light:
        facts.append(f"MaxCLL {light['maxcll']} · MaxFALL {light['maxfall']}")
    dovi = meta.get("dovi")
    if dovi and dovi.get("profile"):
        facts.append(f"Dolby Vision {dovi['profile']}" + (f".{dovi['compat']}" if dovi.get("compat") else "")
                     + (" · FEL/MEL" if dovi.get("el") else ""))
    put("v.lum.facts", "   ·   ".join(facts))
    if not frame:
        put("v.lum.now", t("No per-frame brightness in this picture", "No per-frame brightness in this picture"))
        put("v.lum.spark", "")
        return
    _STATE["lhist"] = (_STATE["lhist"] + [frame["max"]])[-40:]
    _STATE["ahist"] = (_STATE["ahist"] + [frame["avg"]])[-40:]
    where = "Dolby Vision L1" if frame["kind"] == "dv" else "HDR10+"
    put("v.lum.now", "[COLOR FFFFFFFF][B]" + f"{_nits(frame['max'])} nits" + "[/B][/COLOR]   ·   "
        + t("average ", "average ") + f"{_nits(frame['avg'])}   ·   " + t("peak so far ", "peak so far ")
        + f"{_nits(max(_STATE['lhist']))}   ·   {where}")
    if len(_STATE["lhist"]) >= 2:
        put("v.lum.spark", spark(_STATE["lhist"], 876, 160, "lspark", (0xF2, 0xC1, 0x4E), 0.0, _STATE["ahist"]))


# ------------------------------------------------------------ v5.10.675: tab 4, LibreELEC × CB1
# The CB1 build (box 64, R2.x) names what it does with the picture in Kodi's Player.Process(...)
# labels (its docs/cb1/KODI-INFORMATION.md): the source, the processing and what reaches the TV.
# Its own panel (Action(PlayerProcessInfo)) adds the full metadata and the video analyzer.
HDR_COLOUR = {"dolbyvision": "FFA67CFF", "hdr10plus": "FFF2C14E", "hdr10": "FF5AB4FF", "hlg": "FF4FD1A5", "sdr": "FFB8C0CC"}
HDR_NAME = {"dolbyvision": "Dolby Vision", "hdr10plus": "HDR10+", "hdr10": "HDR10", "hlg": "HLG", "sdr": "SDR"}
CB1_WORDS = {"INPUT": "المصدر", "PROCESSING": "المعالجة", "TO YOUR TV": "للتلفزيون", "Processing and output": "المعالجة والإخراج",
             "Profile · level": "البروفايل · المستوى", "Version · CM": "النسخة · CM", "Layers": "الطبقات", "Metadata": "البيانات",
             "Colour": "الألوان", "Circuit": "الدائرة", "Engine": "المحرك", "Creative trims": "تعديلات المخرج",
             "Fallback": "التراجع", "Decoder": "فك الترميز", "Picture": "الرسم", "Signal": "الإشارة", "Format": "الصيغة",
             "Display": "الشاشة", "Sent to the TV": "المرسل للتلفزيون", "Sound": "الصوت", "none ✓": "ما فيه ✓",
             "forwarded to the TV": "تنرسل للتلفزيون", "TV-led": "التلفزيون يعالج", "player-led": "الجهاز يعالج",
             "passthrough": "يمر كما هو", "decoded here": "يتفك هنا", "hardware": "عتادي", "software": "برمجي",
             "OK: CB1's full panel and the video analyzer": "OK: لوحة CB1 كاملة ومحلل الفيديو",
             "Processing mode": "وضع المعالجة", "Sources and quality": "المصادر والجودة", "Audio": "الصوت",
             "Subtitles": "الترجمة", "CB1 settings": "إعدادات CB1", "Full analysis": "التحليل الكامل",
             "▼ the controls   ·   OK on a button": "▼ أزرار التحكم   ·   OK للتنفيذ", "On": "يشتغل", "Off": "مطفي",
             "Spatial audio": "الصوت المحيطي", "The 3D view": "العرض ثلاثي الأبعاد", "Surround headphones": "سماعة محيطي",
             "Omniphony has this film. Choose Kodi for it in the Omniphony tab, then the headphones.": "الفيلم الحين على Omniphony. اختر له Kodi من تبويب Omniphony، وبعدها السماعة.",
             "Omniphony and the headphones are both on. Choose Kodi for this film, so that only the headphones work?":
                 "Omniphony والسماعة شغالين مع بعض. تختار Kodi لهذا الفيلم عشان تشتغل السماعة لحالها؟",
             "Output of this video": "إخراج هذا الفيديو", "Video analyser": "محلل الفيديو",
             "System settings": "إعدادات النظام", "What goes to the TV": "اللي يطلع للتلفزيون", "Brightness and colour": "السطوع والألوان",
             "Sharpness and scaling": "الحدة والتكبير", "Smooth gradients": "نعومة التدرجات", "Sound engine for new films": "محرك الصوت للأفلام الجديدة", "Your speakers": "سماعاتك", "Change it for this film": "غيّره لهذا الفيلم", "Saved": "انحفظ", "Not saved": "ما انحفظ", "the picture as it is": "الصورة كما هي"}

# v5.10.675: the controls under the cards (tools/ppi_cb1_xml.py: buttons 4101..4106). Each runs once this page
# has closed, except CB1's settings, which open over it.
# 30 Dec 2026: one page for every system, by what the box answers. Sound in space: CB1's Omniphony, our headphones (an add-on
# of Dex Hub's LibreELEC and of Phenix007), or both (spatial_settings()). PlaybackModeMenu is CB1's alone.
SYSTEM, SPATIAL, PHONES = 5, 7, "RunScript(service.dexhub.boot,headphones)"
CB1_BUTTONS = (("Processing mode", "Action(PlaybackModeMenu)"),            # CB1's switch for this video
               ("Sources and quality", "ActivateWindow(1149)"),            # Dex Hub's sources panel
               ("Audio", "RunPlugin(plugin://plugin.video.dexhub/?action=skin_osd_subtitles&kind=audio)"),
               ("Subtitles", "RunPlugin(plugin://plugin.video.dexhub/?action=skin_osd_subtitles)"),
               ("CB1 settings", ""),                                        # cb1_settings(), over this page; system_settings() elsewhere
               ("Full analysis", "Action(PlayerProcessInfo)"),             # CB1's own panel and analyzer
               ("Spatial audio", ""))                                       # drawn after Audio (tools/ppi_cb1_xml.py ORDER)
# LibreELEC Hades answers the first and the sixth in its own way: what goes out for this video, and its analyser
HADES_DO = {1: "PlayerControl(HadesDVOutput)", 6: "PlayerControl(HadesScopes)"}
# CB1's own settings (Kodi > Settings > Player > CB1 Playback) that the menu changes; the others stay in Kodi's settings
CB1_SETTINGS = ("dvbridge.hdr10source", "dvbridge.hdr10plussource", "dvbridge.hlgsource", "dvbridge.sdrsource",
                "dvbridge.hybridsource", "dvbridge.startupmode", "dvbridge.disablel2", "dvbridge.cmv40", "dvbridge.felupscaling")

# The picture's settings of the other systems (those of Hades, those for Amlogic on CoreELEC): a box shows the ones its Kodi
# returns. Colour format, bit depth and resolution are left out: a wrong one leaves the TV black.
SYSTEM_SETTINGS = (
    ("What goes to the TV", ("videoscreen.hadesdvfromhdr10", "videoscreen.hadesdvfromhdr10plusmode", "videoscreen.hadeshlgasdv", "videoscreen.hadesdvsdrvideo",
                             "videoscreen.hadesdualhdr", "coreelec.amlogic.hdr2dv", "coreelec.amlogic.sdr2dv", "coreelec.amlogic.sdr2hdr", "coreelec.amlogic.dv2hdr",
                             "coreelec.amlogic.dv2sdr", "coreelec.amlogic.hdr2sdr", "coreelec.amlogic.keepdiscoutput")),
    ("Brightness and colour", ("videoscreen.hadeshdr10brightness", "videoscreen.hadeshdr10highlights", "videoscreen.hadesdvblacklift", "videoscreen.hadesdvbrighter",
                               "videoscreen.hadesdvexpand", "videoscreen.hadesdvbrighteramount", "videoscreen.hadesdvsdrexpand", "videoscreen.hadesdvllcurve",
                               "videoscreen.hadesdvcm40", "videoscreen.hadesdvnotrims")),
    ("Sharpness and scaling", ("videoplayer.upscalerdefault", "videoplayer.hadesupscalerhd", "videoplayer.hadesupscalersd", "videoplayer.hadesupscaleranime",
                               "videoplayer.hqscalers", "videoscreen.hadessharpness", "videoscreen.hadeschromaedges")),
    ("Smooth gradients", ("coreelec.amlogic.noisereduction", "videoscreen.hadesdeband", "videoscreen.dither")))
OURS = ("videoscreen.hades", "videoplayer.hades", "coreelec.amlogic.")     # a box without any of these is some other Kodi


def _rpc(method, params):
    try:
        answer = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))
        return answer.get("result")
    except Exception:  # noqa: BLE001
        return None


def cb1_settings():
    """CB1's defaults for each kind of picture and its switches, read and changed through Kodi's settings."""
    def rows():
        found = (_rpc("Settings.GetSettings", {"level": "expert", "filter": {"section": "player", "category": "cb1playback"}}) or {}).get("settings") or []
        return sorted((x for x in found if x.get("id") in CB1_SETTINGS), key=lambda x: CB1_SETTINGS.index(x["id"]))
    _settings_menu(c1("CB1 settings"), rows)


def _all_settings():
    return (_rpc("Settings.GetSettings", {"level": "expert"}) or {}).get("settings") or []


def _choices(row):
    """[(word, value)] of a setting with a list, or of a number between two ends (at most some forty steps, its own value always there)."""
    if row.get("options"):
        return [(str(o.get("label") or "").strip(), o.get("value")) for o in row["options"]]
    low, high = row.get("minimum"), row.get("maximum")
    if row.get("type") != "integer" or not isinstance(low, int) or not isinstance(high, int) or high <= low:
        return []
    by = max(1, row.get("step") or 1)
    while (high - low) // by > 40:
        by *= 2
    return [(str(n), n) for n in sorted(set(range(low, high + 1, by)) | {x for x in (high, row.get("value"), row.get("default")) if isinstance(x, int) and low <= x <= high})]


def _usable(row):
    return row.get("enabled", True) and (row.get("type") == "boolean" or bool(_choices(row)))


def _system_groups():
    """[(title, [ids])] of what this box has; [] on CB1 (its own menu) and on any other Kodi."""
    if "sys" not in _STATE:
        have = set() if _on_cb1() else {x.get("id") for x in _all_settings() if _usable(x)}
        mine = any(str(i).startswith(OURS) for i in have)
        _STATE["sys"] = [(title, [i for i in ids if i in have]) for title, ids in SYSTEM_SETTINGS if mine and have.intersection(ids)]
    return _STATE["sys"]


def system_settings():
    """The system's own settings for the picture, a menu for each kind; a change is Kodi's at once."""
    while True:
        groups = _system_groups()
        if not groups:
            return
        pick = xbmcgui.Dialog().select(c1("System settings"), [c1(title) for title, _ids in groups]) if len(groups) > 1 else 0
        if pick < 0:
            return
        title, ids = groups[pick]

        def rows(ids=ids):
            return sorted((x for x in _all_settings() if x.get("id") in ids and _usable(x)), key=lambda x: ids.index(x["id"]))
        _settings_menu(c1(title), rows)
        _STATE.pop("sys", None)              # one setting can bring or hide another
        if len(groups) == 1:
            return


SPATIAL_NAMES = {"audiooutput.omniphony": "Sound engine for new films", "audiooutput.channels": "Your speakers"}


def _omniphony():
    """CB1's Omniphony settings, whatever this release of it has, and the speakers Kodi sends to: at 2.0 (Kodi's
    default) the 5.1 or 7.1 Omniphony makes is folded to stereo (seen on box 64, 30 Dec 2026)."""
    return [x for x in _all_settings() if ("omniphony" in x.get("id", "") or x.get("id") == "audiooutput.channels") and _usable(x)]


def _has_omniphony():
    if "omni" not in _STATE:
        _STATE["omni"] = _rpc("Settings.GetSettingValue", {"setting": "audiooutput.omniphony"}) is not None
    return _STATE["omni"]


def _on_hades():
    if "hades" not in _STATE:
        _STATE["hades"] = not _on_cb1() and _rpc("Settings.GetSettingValue", {"setting": "videoplayer.hadesscopes"}) is not None
    return _STATE["hades"]


def _has_phones():
    """CoreELEC has the add-on too, without this part of it: its engine is for a PC."""
    return platform() != "CoreELEC" and bool(xbmc.getCondVisibility("System.HasAddon(service.dexhub.boot)"))


def _phones_on():
    """Our headphones have the sound: they put an output of their own in Kodi, and the TV's settings back when they go."""
    if HOME.getProperty("Phenix.Headphones") == "on":        # said by their service, where it is new enough
        return True
    value = (_rpc("Settings.GetSettingValue", {"setting": "audiooutput.audiodevice"}) or {}).get("value")
    return "phenix_headphones" in str(value or "")


def spatial_settings():
    """What to run once this page has closed, "" for nothing. Omniphony and our headphones never together: each makes the sound
    for two ears by itself. While ours are on, only they are offered (they hold Kodi's sound settings until they go)."""
    phones, omni = _has_phones(), _has_omniphony()
    if not omni:
        return PHONES if phones else ""
    if phones and _phones_on():
        if info("Player.Process(audiodecoder)") != "Omniphony":
            return PHONES
        ask = xbmcgui.Dialog().yesno(c1("Spatial audio"), c1("Omniphony and the headphones are both on. Choose Kodi for this film, so that only the headphones work?"))
        return "Action(PlaybackModeMenu)" if ask else PHONES
    more = [(c1("Change it for this film"), "Action(PlaybackModeMenu)"), (c1("The 3D view"), "ActivateWindow(playerprocessinfo,omniphony)")]
    if phones:
        more.insert(0, (c1("Surround headphones"), PHONES))
    do = _settings_menu(c1("Spatial audio"), _omniphony, more)
    if do == PHONES and info("Player.Process(audiodecoder)") == "Omniphony":        # chosen for this film: their switch does not reach it
        xbmcgui.Dialog().ok(c1("Surround headphones"), c1("Omniphony has this film. Choose Kodi for it in the Omniphony tab, then the headphones."))
        return "Action(PlaybackModeMenu)"
    return do


def _settings_menu(title, find, more=()):
    while True:
        rows = find()
        if not rows:
            return ""
        labels = []
        for row in rows:
            value = row.get("value")
            if row.get("type") == "boolean":
                shown = c1("On") if value else c1("Off")
            else:
                shown = next((word for word, x in _choices(row) if x == value), str(value))
            name = c1(SPATIAL_NAMES[row["id"]]) if row["id"] in SPATIAL_NAMES else row.get("label")
            labels.append(f"{name}   ·   {shown}")      # no colour: grey vanished on the focused row
        pick = xbmcgui.Dialog().select(title, labels + [word for word, _do in more])
        if pick < 0:
            return ""
        if pick >= len(rows):
            return more[pick - len(rows)][1]
        row = rows[pick]
        if row.get("type") == "boolean":
            new = not row.get("value")
        else:
            options = _choices(row)
            current = next((n for n, o in enumerate(options) if o[1] == row.get("value")), 0)
            choice = xbmcgui.Dialog().select(row.get("label") or "", [o[0] for o in options], preselect=current)
            if choice < 0:
                continue
            new = options[choice][1]
        done = _rpc("Settings.SetSettingValue", {"setting": row["id"], "value": new})
        xbmcgui.Dialog().notification(title, c1("Saved") if done else c1("Not saved"), xbmcgui.NOTIFICATION_INFO, 1500)


def c1(en):
    return CB1_WORDS.get(en, en) if AR else en


def _cb1_build():
    """v5.10.675: a LibreELEC × CB1 build: its own labels exist even when it leaves the picture alone (an SDR film:
    mode "SDR Native", no engine), or its release names it."""
    if info("Player.Process(videoprocessingmode)") or info("Player.Process(videooutputhdrtype)"):
        return True
    if "cb1" not in _STATE:
        try:
            with open("/etc/os-release", encoding="utf-8") as handle:
                _STATE["cb1"] = "CB1" in handle.read()
        except OSError:
            _STATE["cb1"] = False
    return _STATE["cb1"]


def _on_cb1():
    return info("Player.Process(videoprocessingengine)").upper().startswith("CB1") or bool(info("Player.Process(videoprocessingmode)")) or _cb1_named()


def _cb1_named():
    return platform().endswith("CB1")


def cb1_tab(v):
    """The fourth tab (tools/ppi_flow_xml.py draws it, ppi_flow.py fills it), on every box."""
    from . import ppi_flow
    put("cb1", "1")
    put("cb.tab", c1("Processing and output"))
    on_cb1 = _on_cb1()
    for n, (word, _do) in enumerate(CB1_BUTTONS, 1):
        # the processing menu, CB1's settings and its own panel are only on CB1
        here = on_cb1 or 2 <= n <= 4
        if n in HADES_DO and not on_cb1 and _on_hades():
            # the choice is there for a picture Hades can send in more than one way
            here = n != 1 or bool(info("Player.Process(videodvoutputchoice)"))
            word = "Output of this video" if n == 1 else "Video analyser"
        if n == SPATIAL:
            here = _has_omniphony() or _has_phones()
        elif n == SYSTEM and not on_cb1:
            word, here = "System settings", bool(_system_groups())
        put(f"cb.b{n}", c1(word) if here else "")
    if HOME.getProperty(P + "tab") != "4":
        return
    from .. import hdr_meta
    ppi_flow.tab(v, hdr_meta.read(info("Player.Process(video.sidedata)")), sys.modules[__name__])


LAYOUT = {1: ["c"], 2: ["l", "r"], 3: ["l", "r", "lfe"], 4: ["l", "r", "sl", "sr"], 5: ["l", "r", "c", "sl", "sr"],
          6: ["l", "r", "c", "lfe", "sl", "sr"], 7: ["l", "r", "c", "lfe", "sl", "sr", "sbl"], 8: ["l", "r", "c", "lfe", "sl", "sr", "sbl", "sbr"]}


def audio_tab(v):
    acodec, chn, chs, atmos, dtsx, along = v["acodec"], v["chn"], v["chs"], v["atmos"], v["dtsx"], v["along"]
    rate, bits, khz, adec, aq = v["rate"], v["bits"], v["khz"], v["adec"], v["aq"]
    sett = kodi_settings(v["now"])
    passthrough = adec.lower().startswith("pt-") if adec else False
    long_name = {"truehd_atmos": "Dolby TrueHD", "truehd": "Dolby TrueHD", "eac3_ddp_atmos": "Dolby Digital+", "eac3": "Dolby Digital+",
                 "ac3": "Dolby Digital", "dtshd_ma_x_imax": "DTS:X", "dtshd_ma_x": "DTS:X", "dtshd_ma": "DTS-HD MA", "dtshd_hra": "DTS-HD HRA",
                 "dts": "DTS"}.get(acodec, v["along"].replace(" Atmos", ""))
    lossless = acodec.startswith(("truehd", "dtshd_ma", "flac", "pcm"))
    # the way of the sound
    put("a.c1k", t("File", "Bestand"))
    put("a.c1", f"{ABADGE.get(acodec, acodec.upper())}" + (" Atmos" if atmos else ""))
    put("a.c1s", (f"{chs} + " + t("objects", "objecten")) if (atmos or dtsx) and chs else (chan_word(chn) if chn else ""))
    put("a.c2k", "Kodi")
    omni = adec == "Omniphony"             # CB1's renderer has this film
    put("a.c2", "passthrough" if passthrough else "Omniphony" if omni else t("decodes itself", "decodeert zelf"))
    put("a.c2s", t("untouched ✓", "niet aangeraakt ✓") if passthrough else L("صوت محيطي", "sound in space") if omni else (adec or ""))
    put("a.c3k", "HDMI" if passthrough else t("Out", "Uit"))
    put("a.c3", "bitstream" if passthrough else "PCM")
    put("a.c3s", " · ".join(x for x in (khz, f"{bits} bit" if bits and bits != "0" else "") if x))
    dev = device_name(sett.get("audiooutput.passthroughdevice") if passthrough else sett.get("audiooutput.audiodevice"))
    put("a.c4k", t("Receiver", "Receiver") if passthrough else t("Device", "Apparaat"))
    put("a.c4", dev or "–")
    put("a.c4s", (t("decodes Atmos", "decodeert Atmos") if atmos else t("decodes DTS:X", "decodeert DTS:X") if dtsx else t("decodes", "decodeert"))
        if passthrough else t("plays", "speelt af"))
    cfg_ch = SPEAKER_CONFIG.get(sett.get("audiooutput.channels") if isinstance(sett.get("audiooutput.channels"), int) else -1, "")
    put("a.c5k", t("Speakers", "Luidsprekers"))
    sent = "" if passthrough else sent_layout(v)
    if passthrough or not sent:
        put("a.c5", (chs or cfg_ch) + (" + Atmos" if atmos else " + DTS:X" if dtsx else ""))
        put("a.c5s", chan_word(chn) + (t(" + height", " + hoogte") if (atmos or dtsx) else "") if chn else "")
    else:                                   # what really leaves the box
        put("a.c5", sent)
        put("a.c5s", L(f"مدموجة من {chs}", f"mixed down from {chs}") if chs and num(sent) < num(chs) else (chan_word(chn) if chn else ""))
    # objects that never leave: the decoder here keeps the bed only
    put("a.tip", L("كودي يرسل 2.0 · غيّره من الصوت المحيطي", "Kodi sends 2.0 · set it in Spatial audio")
        if omni and cfg_ch in ("2.0", "2.1") else L("التمرير مطفي، فالعناصر العلوية ما توصل للتلفزيون", "Passthrough is off: the height objects do not reach the TV")
        if (atmos or dtsx) and not passthrough and not sett.get("audiooutput.passthrough") else "")
    # what you hear
    put("a.h1", long_name)
    put("a.h2", "Atmos" if atmos else "")
    put("a.hs", " · ".join(x for x in ((chs + t(" + height", " + hoogte")) if (atmos or dtsx) and chs else chs, khz,
                                       f"{bits} bit" if bits and bits != "0" else "", "lossless" if lossless else "") if x))
    # output
    cfg = {1: t("Fixed", "Vast"), 2: t("Best match", "Beste match"), 3: t("Optimized", "Geoptimaliseerd")}.get(sett.get("audiooutput.config"), "")
    put("a.dev", ("HDMI · " if passthrough and dev and "hdmi" not in dev.lower() else "") + (dev or "–"))
    put("a.cfg", " · ".join(x for x in (cfg, cfg_ch) if x) or "–")
    vol, muted = app_volume()
    vol = f"{vol}%" if vol is not None else info("Player.Volume")
    delay = info("Player.AudioDelay")
    try:
        ms = round(float(delay.split()[0].replace(",", ".")) * 1000)
        delay = t(f"delay {ms} ms", f"vertraging {ms} ms") if ms else t("no delay", "geen vertraging")
    except (ValueError, IndexError, AttributeError):
        delay = ""
    put("a.vol", " · ".join(x for x in ((t("muted", "gedempt") if muted else vol), delay) if x) or "–")
    put("r.aqueue2", f"{aq:.0f}%")
    put("r.aqueue2.bar", step(aq))
    # speakers and bars: the channels this track has
    have = set(LAYOUT.get(chn, LAYOUT[8] if chn > 8 else []))
    if atmos or dtsx:
        have |= {"tfl", "tfr", "trl", "trr"}
    for nm in ("l", "c", "r", "sl", "sr", "sbl", "sbr", "lfe", "tfl", "tfr", "trl", "trr"):
        put(f"sp.{nm}", "1" if nm in have else "")
    room = chs + (" + Atmos" if atmos else " + DTS:X" if dtsx else "")
    put("a.roomlabel", t("Your room", "Je kamer") + (f" · {room}" if room else ""))
    put("a.chlabel", t("Channels", "Kanalen") + (f" · {chs}" if chs else "") + (t(" + 4 height", " + 4 hoogte") if (atmos or dtsx) else ""))
    objects = info("Player.Process(audio.object.count)")
    put("a.objects", (L(f"{objects} عنصر صوتي", f"{objects} sound objects") if objects.isdigit() and int(objects) else "") if atmos else "")
    # tracks
    tr = v["tr"]
    streams = tr.get("audiostreams") or []
    cur = (tr.get("currentaudiostream") or {}).get("index")
    put("a.tlabel", t("Audio tracks", "Audiosporen") + f" · {len(streams)}")
    for n in range(1, 5):
        s = streams[n - 1] if n <= len(streams) else None
        if not s:
            for k in ("lang", "codec", "sub", "on"):
                put(f"a.t{n}.{k}", "")
            continue
        codec = (s.get("codec") or "").lower()
        ch = CHANNELS.get(s.get("channels") or 0, "")
        put(f"a.t{n}.lang", lang_name(s.get("language")) or t("Unknown", "Onbekend"))
        put(f"a.t{n}.codec", ACODEC.get(codec, codec.upper()) or "–")
        put(f"a.t{n}.sub", " · ".join(x for x in (ch, s.get("name") or "") if x))
        put(f"a.t{n}.on", "1" if s.get("index") == cur else "")


# ------------------------------------------------------------ what moves (ppi_live, tools/ppi_lux_xml.py's ids)
_LIVE = {"sound": None, "picture": None, "levels": {}}
GLOW, WIDE, METER, VALUE = 5100, 5200, 5300, 5400        # + the speaker's number: its light in the small and the wide room, its meter, its dB
LIGHT, DOT_SMALL, DOT_BIG, TRACKS = 5450, 5460, 5461, 4200
DOT_SCALE = {DOT_SMALL: .5, DOT_BIG: 340 / 600.0}        # the diagram's size on the page over its picture's 600


def _live_start():
    from . import ppi_live
    _LIVE["sound"] = ppi_live.Sound(ppi_live.decoder, lambda text: xbmc.log("[plugin.video.dexhub] playerinfo: " + text, xbmc.LOGINFO))
    _LIVE["picture"] = ppi_live.Picture()
    _LIVE["levels"] = {}


class Mover(object):
    """Twelve times a second: the speakers of the tab on screen; four times: the picture's light and colour."""

    def __init__(self, window):
        self.window = window
        self.controls = {}
        self.home = {}
        self.sent = {}
        self.turn = 0

    def control(self, number):
        if number not in self.controls:
            try:
                self.controls[number] = self.window.getControl(number)
            except Exception:  # noqa: BLE001
                self.controls[number] = None
        return self.controls[number]

    def set(self, number, how, value):
        """Only what changed goes to Kodi."""
        if self.sent.get(number) == value:
            return
        control = self.control(number)
        if control is not None:
            if how == "at":
                control.setPosition(*value)
            else:
                getattr(control, how)(value)
            self.sent[number] = value

    def step(self):
        from . import ppi_live
        tab = HOME.getProperty(P + "tab") or "1"
        self.turn += 1
        if tab in ("1", "3"):
            self.speakers(ppi_live, tab)
        if tab in ("1", "2") and self.turn % 3 == 0:
            self.light(ppi_live)

    def place(self):
        try:
            return xbmc.Player().getTime()
        except RuntimeError:
            return -1.0

    def follow(self):
        """Once a second: the reader stays with the file, or rests when no speakers are on the page."""
        from . import ppi_live
        sound = _LIVE["sound"]
        if (HOME.getProperty(P + "tab") or "1") not in ("1", "3"):
            sound.stop()
            return
        try:
            player = xbmc.Player()
            url, long, now = player.getPlayingFile(), player.getTotalTime(), player.getTime()
        except RuntimeError:
            return
        if ppi_live.refused(url, long):
            sound.stop()
            return
        # the film first: not while its own buffer is low (0 where Kodi keeps none, a stream from this box)
        if url.startswith("http") and (0 < num(info("Player.CacheLevel")) < 25 or xbmc.getCondVisibility("Player.Caching")):
            sound.stop()
            return
        track = (_STATE["tracks"].get("currentaudiostream") or {}).get("index") or 0
        sound.want((url, track), url, track, now)

    def speakers(self, live, tab):
        got = _LIVE["sound"].at(self.place())
        on = bool(got)
        if on and xbmc.getCondVisibility("Player.Paused"):
            got = dict.fromkeys(got, -120.0)                # nothing sounds
        if self.sent.get("live") != on:
            self.sent["live"] = on
            put("a.live", "1" if on else "")
        held = _LIVE["levels"]
        for n, name in enumerate(live.SPEAKERS):
            goal = live.share(got[name]) if got and name in got else 0.0
            now = held.get(name, 0.0)
            held[name] = now = goal if goal > now else max(goal, now - .07)      # up at once, down gently
            alpha = int(20 + 235 * now ** 1.4) if on else 0x90
            self.set((GLOW if tab == "1" else WIDE) + n, "setColorDiffuse", "%02X5CD6C8" % (alpha // 8 * 8))
            if tab == "3":
                self.set(METER + n, "setPercent", round(now * 100.0))
                if self.turn % 4 == 0:
                    self.set(VALUE + n, "setLabel", "" if not on or name not in got else "%d dB" % round(now * 46 - 54) if now > .02 else "–")

    def light(self, live):
        if xbmc.getCondVisibility("Player.Paused") and _LIVE["picture"].last:
            return
        hdr = info("VideoPlayer.HdrType").lower()
        got = _LIVE["picture"].sample("hlg" if hdr == "hlg" else "pq" if hdr in ("dolbyvision", "hdr10", "hdr10plus") else "sdr")
        if not got:
            return
        put("lx.l1", _nits(got["max"]))
        put("lx.l2", _nits(got["avg"]))
        self.set(LIGHT, "setPercent", round(100.0 * (1 - (lum_y(got["max"]) - LUM_T) / (LUM_H - LUM_T - LUM_B))))
        for number, scale in DOT_SCALE.items():
            dot = self.control(number)
            if dot is None:
                continue
            if number not in self.home:
                self.home[number] = (dot.getX(), dot.getY())
            x0, y0 = self.home[number]
            self.set(number, "at", (int(round(x0 + (got["xy"][0] - .3127) / .8 * 520 * scale)),
                                    int(round(y0 - (got["xy"][1] - .3290) / .9 * 460 * scale))))


class Info(xbmcgui.WindowXMLDialog):
    thread = None
    closing = False
    after = ""                     # a builtin run once the page has closed (the CB1 tab's buttons)
    focus = 101                    # v5.10.675: where the page opens (back on a CB1 button after its window)
    mover = None
    shown_tracks = tracks_x = None
    rtl = False
    came_from = 0                  # the button whose window ran, so Back there brings the page back

    def onInit(self):
        self.closing = False
        HOME.setProperty(P + "tab", "4" if self.focus != 101 else "1")
        try:
            if self.focus != 101:
                # the default button's onfocus (tab 1) runs after onInit: the CB1 tab's own button sets tab 4 after it
                self.setFocusId(105)
            self.setFocusId(self.focus)
        except Exception:  # noqa: BLE001
            pass
        import threading
        self.thread = threading.Thread(target=self.loop, name="DexHubPlayerInfo", daemon=True)
        self.thread.start()
        self.mover = threading.Thread(target=self.moving, name="DexHubPlayerInfoMoves", daemon=True)
        self.mover.start()

    def moving(self):
        """What moves (Mover); the reading of the sound starts once the page has stood a second and a half."""
        mon, mover, asked = xbmc.Monitor(), Mover(self), time.time() + 0.5
        wrong = 0
        while not self.closing and not mon.abortRequested() and wrong < 20:
            try:
                if time.time() - asked >= 1:
                    asked = time.time()
                    mover.follow()
                    self.fill_tracks()
                mover.step()
            except Exception as error:  # noqa: BLE001
                wrong += 1
                if wrong == 1:
                    xbmc.log(f"[plugin.video.dexhub] playerinfo moves: {error}", xbmc.LOGINFO)
            if mon.waitForAbort(0.08):
                break
        _LIVE["sound"].stop()

    def fill_tracks(self):
        """The sound tab's row of audio tracks: all of them, OK plays one."""
        tr = _STATE["tracks"]
        streams = tr.get("audiostreams") or []
        cur = (tr.get("currentaudiostream") or {}).get("index")
        key = (cur, len(streams))
        if key == self.shown_tracks or not streams:
            return
        rows = []
        for s in streams:
            codec = (s.get("codec") or "").lower()
            row = xbmcgui.ListItem(lang_word(s.get("language")) or L("غير معروف", "Unknown"), ACODEC.get(codec, codec.upper()) or "–", offscreen=True)
            row.setProperty("sub", " · ".join(x for x in (CHANNELS.get(s.get("channels") or 0, ""), s.get("name") or "") if x))
            row.setProperty("index", str(s.get("index")))
            row.setProperty("on", "1" if s.get("index") == cur else "")
            rows.append(row)
        if self.rtl:
            rows.reverse()
        box = self.getControl(TRACKS)
        if self.rtl and len(rows) < 4:                 # a short row stands at its start, the right
            if self.tracks_x is None:
                self.tracks_x = box.getX()
            box.setPosition(self.tracks_x + (4 - len(rows)) * 435, box.getY())
        at = box.getSelectedPosition() if self.shown_tracks else -1
        box.reset()
        box.addItems(rows)
        box.selectItem(at if at >= 0 else next((n for n, r in enumerate(rows) if r.getProperty("on")), 0))
        self.shown_tracks = key

    def loop(self):
        mon = xbmc.Monitor()
        while not self.closing and not mon.abortRequested():
            try:
                tick()
            except Exception as error:  # noqa: BLE001
                xbmc.log(f"[plugin.video.dexhub] playerinfo: {error}", xbmc.LOGINFO)
            if not xbmc.getCondVisibility("Player.HasVideo"):
                self.close()
                break
            if mon.waitForAbort(1):
                break

    def onClick(self, control_id):
        if control_id == TRACKS:
            row = self.getControl(TRACKS).getSelectedItem()
            if row is not None and row.getProperty("index").isdigit() and not row.getProperty("on"):
                xbmc.Player().setAudioStream(int(row.getProperty("index")))
                _STATE["rpc"] = 0.0             # the row and the page say so on the next second
            return
        if control_id == 105 and not _on_cb1():         # no other panel behind it: the system's settings, where it has some
            system_settings()
            return
        if control_id == 105:
            self.after = "Action(PlayerProcessInfo)"     # v5.10.675: CB1's own panel, once this one has closed
            self.came_from = 105
            self.close()
            return
        if 4101 <= control_id < 4101 + len(CB1_BUTTONS):
            _word, do = CB1_BUTTONS[control_id - 4101]
            if not _on_cb1() and _on_hades():
                do = HADES_DO.get(control_id - 4100, do)
            if control_id == 4100 + SPATIAL:
                do = spatial_settings()
                _STATE["sett"] = 0.0             # the page reads the speakers again
                if not do:
                    return
            if not do:
                (cb1_settings if _on_cb1() else system_settings)()
                return
            self.after = do
            self.came_from = control_id
            self.close()
            return
        if control_id == 104:
            self.close()
            xbmc.executebuiltin("RunScript(script.tinyppi)")

    def onAction(self, action):
        if action.getId() in (9, 10, 18, 92, 216, 247, 257, 275, 61467, 61448, 11):     # back, close, info
            self.close()

    def close(self):
        self.closing = True
        HOME.clearProperty(P + "open")
        super().close()


# windows that are part of the video, not something a CB1 button opened: the OSD, seek bar, notifications
_IGNORED = {9999, 12901, 10115, 10107, 10101, 10100}


def _dialog():
    try:
        return xbmcgui.getCurrentWindowDialogId()
    except Exception:  # noqa: BLE001
        return 9999


def wait_for_window(opens=3.0, most=900.0):
    """True once a window a button opened has come up and gone again while the video plays on full screen; False if
    none came up, or the user went elsewhere (Home, another page), so the info page is not pushed over it."""
    mon = xbmc.Monitor()
    waited = 0.0
    seen = False
    while waited < most and not mon.abortRequested():
        window = xbmcgui.getCurrentWindowId()
        if window == 10000 or not xbmc.getCondVisibility("Player.HasVideo"):
            return False                               # the user left for Home, or the video ended
        if _dialog() not in _IGNORED or window != 12005:
            seen = True                                # a dialog, or a page (the sources panel) over the video
        elif seen:
            mon.waitForAbort(0.3)                      # a window that closes and opens another (a list, then a list)
            if _dialog() in _IGNORED and xbmcgui.getCurrentWindowId() == 12005:
                return True
        elif waited >= opens:
            return False
        if mon.waitForAbort(0.2):
            return False
        waited += 0.2
    return False


def open_window(params=None):
    # 'open' stays behind when Kodi stopped the call while the screen was open (a skin update, a crash): only trust it
    # when the screen is really on
    if HOME.getProperty(P + "open") and xbmc.getCondVisibility("Window.IsVisible(dexhub_playerinfo.xml) | Window.IsVisible(dexhub_playerinfo_rtl.xml)"):
        return None
    global AR
    AR = _arabic()
    xbmc.executebuiltin("Dialog.Close(videoosd,true)")
    HOME.setProperty(P + "open", "1")
    from . import ppi_flow
    ppi_flow.ask(True)
    for key, text in LABELS.items():
        HOME.setProperty(P + "w" + key, WORDS.get(text, text) if AR else text)
    try:
        import xbmcaddon
        path = xbmcaddon.Addon("plugin.video.dexhub").getAddonInfo("path")
        focus = 101
        # the Arabic page, right to left in its own words: it was written beside the English one and never opened
        page = "dexhub_playerinfo_rtl.xml" if AR else "dexhub_playerinfo.xml"
        while True:
            win = Info(page, path, "Default", "1080i")
            win.focus = focus
            win.rtl = page.endswith("_rtl.xml")
            _live_start()
            tick()
            win.doModal()
            win.closing = True
            if win.thread is not None:      # a call must not end with its threads alive (Kodi 22 gc crash)
                win.thread.join(2)
            if win.mover is not None:
                win.mover.join(5)
            after, came_from = win.after, win.came_from
            del win
            if not after:
                break
            HOME.clearProperty(P + "open")
            xbmc.sleep(250)
            xbmc.executebuiltin(after)
            # v5.10.675: Back in the window a CB1 button opened (Quick Switch, sources, audio, CB1's panel) comes back
            # here on that button, not to the bare video (the user: Back doesn't bring me back to the list)
            if not wait_for_window() or not xbmc.getCondVisibility("Player.HasVideo"):
                break
            focus = came_from or 105
            HOME.setProperty(P + "open", "1")
    finally:
        ppi_flow.ask(False)
        HOME.clearProperty(P + "open")
    return None
