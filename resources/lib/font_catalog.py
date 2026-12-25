"""Discover local user media fonts and register a selected face in Kodi's skin.

Font.xml needs literal filenames. Only the chosen local media font is added,
atomically, with the same font roles as Default. No subtitle settings change.
"""
import copy
import hashlib
import os
import struct
from xml.etree import ElementTree as E

MEDIA_DIRS = ('special://home/media/Fonts/', 'special://home/media/fonts/',
              'special://home/media/', 'special://xbmc/media/Fonts/')
USER_PREFIX = 'User-'


def skin_font_file():
    import xbmcvfs
    return xbmcvfs.translatePath('special://home/addons/skin.dexhub/xml/Font.xml')


def font_name(path):
    """Read a bounded SFNT name table; filenames remain a safe fallback."""
    fallback = os.path.splitext(os.path.basename(path))[0].replace('_', ' ')
    try:
        with open(path, 'rb') as fh:
            header = fh.read(12)
            if len(header) != 12 or header[:4] not in (b'\0\1\0\0', b'true'):
                return ''
            count = struct.unpack_from('>H', header, 4)[0]
            if not 1 <= count <= 256:return ''
            records = fh.read(count * 16)
            if len(records) != count * 16:return ''
            total = os.fstat(fh.fileno()).st_size
            tags = set()
            offset = length = 0
            for i in range(count):
                tag, _, at, size = struct.unpack_from('>4sIII', records, i*16)
                if at + size > total:return ''
                tags.add(tag)
                if tag == b'name':offset,length=at,size
            if not {b'head',b'maxp',b'cmap',b'glyf'}.issubset(tags):return ''
            if not offset or not 6 <= length <= 1048576:return fallback
            fh.seek(offset);data=fh.read(length)
        _, count, strings = struct.unpack_from('>HHH',data)
        names=[]
        for i in range(min(count,1024)):
            platform,encoding,language,name_id,size,at=struct.unpack_from('>HHHHHH',data,6+i*12)
            if name_id not in (1,16):continue
            raw=data[strings+at:strings+at+size]
            value=raw.decode('utf-16-be' if platform in (0,3) else 'mac_roman',errors='replace').strip()
            if value and '\ufffd' not in value:
                names.append(((name_id==16,language in (0,0x409)),value))
        return max(names)[1] if names else fallback
    except (OSError,ValueError,struct.error,UnicodeError):return ''


def coverage(path):
    """v5.10.662: (has English letters, has Arabic letters) from the font's cmap; (True, True) when
    it cannot be read. Kodi borrows no letter from another font, so a missing one is a square
    (Apple's Al Nile, picked as the interface font on box .54, has no A-Z at all)."""
    try:
        with open(path, 'rb') as fh:
            d = fh.read(4 * 1024 * 1024)
        n = struct.unpack_from('>H', d, 4)[0]
        cmap = None
        for i in range(min(n, 64)):
            tag, _, at, _size = struct.unpack_from('>4sIII', d, 12 + i * 16)
            if tag == b'cmap':
                cmap = at
        if cmap is None:
            return True, True
        segments = []
        for i in range(struct.unpack_from('>H', d, cmap + 2)[0]):
            _pid, _eid, sub = struct.unpack_from('>HHI', d, cmap + 4 + i * 8)
            st = cmap + sub
            fmt = struct.unpack_from('>H', d, st)[0]
            if fmt == 4:
                seg = struct.unpack_from('>H', d, st + 6)[0] // 2
                ends = struct.unpack_from('>%dH' % seg, d, st + 14)
                starts = struct.unpack_from('>%dH' % seg, d, st + 16 + seg * 2)
                segments.extend(zip(starts, ends))
            elif fmt == 12:
                for g in range(struct.unpack_from('>I', d, st + 12)[0]):
                    a, b, _ = struct.unpack_from('>III', d, st + 16 + g * 12)
                    segments.append((a, b))

        def has(text):
            return all(any(a <= ord(ch) <= b for a, b in segments) for ch in text)
        return has('AZaz'), has('\u0627\u0644\u0639')
    except Exception:
        return True, True


def media_fonts(extra=''):
    import xbmcvfs
    found=[];seen=set()
    for directory in ((extra,) if extra else ()) + MEDIA_DIRS:
        try:
            real=xbmcvfs.translatePath(directory)
            if not os.path.isabs(real) or not os.path.isdir(real):continue
            for entry in sorted(os.scandir(real),key=lambda e:e.name.casefold()):
                if not entry.is_file() or not entry.name.lower().endswith('.ttf'):continue
                path=os.path.realpath(entry.path)
                if path in seen:continue
                seen.add(path);label=font_name(path)
                if not label:continue
                # Include the filename to distinguish regular/bold faces and
                # identical family names from different user directories.
                latin,arabic=coverage(path)
                note=('' if latin and arabic else
                      '  ⚠ عربي فقط: الإنجليزي يطلع مربعات' if arabic else '  ⚠ بدون عربي: العربي يطلع مربعات')
                found.append({'id':USER_PREFIX+hashlib.sha256(path.encode()).hexdigest()[:16],
                              'label':label+' — '+entry.name+note,'source':path,'latin':latin,'arabic':arabic})
                if len(found)>=256:return found
        except OSError:continue
    return found


def presets():
    """Read the skin's own families instead of assuming a language or skin."""
    try:
        tree=E.parse(skin_font_file());out=[]
        for fs in tree.getroot().findall('fontset'):
            ident=fs.get('id') or ''
            if not ident or ' · ' in ident or ident.startswith(USER_PREFIX):continue
            out.append({'id':ident,'label':ident,'source':''})
        return out
    except (OSError,E.ParseError):return [{'id':'Default','label':'Default','source':''}]


def bold_style(font):
    style=font.find('style')
    if style is None:style=E.SubElement(font,'style')
    parts=(style.text or '').split()
    parts=[p for p in parts if p not in ('normal','lighten')]
    if 'bold' not in parts and 'bolditalics' not in parts:parts.append('bold')
    style.text=' '.join(parts)


def text_role(font):
    name=(font.findtext('name') or '').lower()
    file=(font.findtext('filename') or '').lower()
    return 'subtitle' not in name and not any(v in file for v in ('fa-solid','fa-regular','iconic-font'))


# v5.10.675: the skin's story boxes (tools/plot_lines.py) use fonts dhplot_<font>_<height> whose line spacing makes
# whole lines fill the box for the skin's own font file. A local font has other metrics, so its copy kept the Default
# font's spacing and the last line of every story showed cut in half (Home, title page, episodes). They are worked
# out again here for the chosen file, the way plot_lines.py does it.
PLOT_MARK='plot3'
_SCREEN_SCALES=(1.0,4.0/3,1.5,2.0)


def _face(path):
    with open(path,'rb') as fh:d=fh.read()
    tables={}
    for i in range(struct.unpack('>H',d[4:6])[0]):
        tag,_cs,off,_ln=struct.unpack('>4sIII',d[12+16*i:28+16*i])
        tables[tag]=off
    upem=struct.unpack('>H',d[tables[b'head']+18:tables[b'head']+20])[0]
    h=tables[b'hhea'];asc,desc,gap=struct.unpack('>hhh',d[h+4:h+10])
    os2=tables.get(b'OS/2')
    if os2 is not None and asc==0 and desc==0:asc,desc,gap=struct.unpack('>hhh',d[os2+68:os2+74])
    return asc,-desc,gap,upem


def _natural(face,size):
    import math
    asc,desc,gap,upem=face
    best=0.0
    for scale in _SCREEN_SCALES:
        px=size*scale
        up=math.ceil(asc*px/upem-1e-6)+math.ceil(desc*px/upem-1e-6)
        best=max(best,max(up,round((asc+desc+gap)*px/upem))/scale)
    return best


def plot_fit(face,size,spacing,height):
    """(size, linespacing) that make whole lines fill a story box of this height (tools/plot_lines.py's rule)."""
    natural=_natural(face,size)
    n=max(1,int(round(height/(natural*spacing))))
    new=((height-0.5)/n)/natural
    if new<0.92 and n>1:
        n-=1;new=((height-0.5)/n)/natural
    if new>1.14:
        step=size
        while step>=size*0.84:
            nat=_natural(face,step)*spacing
            if ((height-0.5)/(n+1))/nat>=0.92:
                n+=1;natural=nat/spacing;new=((height-0.5)/n)/natural
                return step,new
            step-=0.25
    return size,new


def _fit_plot_fonts(fs,source):
    try:face=_face(source)
    except Exception:return
    fonts={f.findtext('name'):f for f in fs.findall('font')}
    for f in fs.findall('font'):
        name=f.findtext('name') or ''
        if not name.startswith('dhplot_'):continue
        try:
            own,height=name[len('dhplot_'):].rsplit('_',1);height=float(height)
        except ValueError:continue
        base=fonts.get(own)
        if base is None or base.find('size') is None or f.find('size') is None:continue
        spacing=float(base.findtext('linespacing') or 1.0)
        size,new=plot_fit(face,float(base.findtext('size')),spacing,height)
        f.find('size').text=('%.2f' % size).rstrip('0').rstrip('.')
        ls=f.find('linespacing')
        if ls is None:ls=E.SubElement(f,'linespacing')
        ls.text='%.4f' % new


# v5.10.678: Horizon's letters (HX..., hz_..., hzb_...) are measured for its own font, horizon_*.ttf. In another font
# they take a size that looks the same, and a line spacing that keeps every line as tall as it was.
HORIZON=('HX','hz_','hzb_')
HORIZON_SIZE=0.94


def horizon_fit(f,was,face,factor=HORIZON_SIZE):
    """Size and line spacing of one Horizon letter for another font; was, face: _face() of its own font and the new."""
    size=float(f.findtext('size'));new=round(size*factor*2)/2.0
    ls=f.find('linespacing')
    if ls is None:ls=E.SubElement(f,'linespacing')
    ls.text='%.4f'%(float(ls.text or 1)*_natural(was,size)/_natural(face,new))
    f.find('size').text='%g'%new


def _fit_horizon(fs,source):
    try:
        face=_face(source);folder=os.path.join(os.path.dirname(os.path.dirname(skin_font_file())),'fonts')
        was=_face(os.path.join(folder,'horizon_regular.ttf'))
    except Exception:return
    for f in fs.findall('font'):
        if (f.findtext('name') or '').startswith(HORIZON) and f.findtext('filename')==source:horizon_fit(f,was,face)


def register(family,source,scale,weight):
    """Install only the selected user font set; return whether XML changed."""
    if not family.startswith(USER_PREFIX):return False
    if not os.path.isabs(source) or not os.path.isfile(source) or not font_name(source):
        raise ValueError('The selected local font is unavailable')
    from .interface_fonts import fontset
    path=skin_font_file();tree=E.parse(path);root=tree.getroot()
    target=fontset(family,scale,weight)
    signature=hashlib.sha256((source+'|'+str(os.stat(source).st_mtime_ns)+'|'+str(os.stat(source).st_size)+'|'+PLOT_MARK).encode()).hexdigest()
    for fs in root.findall('fontset'):
        if fs.get('id')==target and fs.get('dexhub_source')==signature:return False
    base=next(fs for fs in root.findall('fontset') if fs.get('id')=='Default')
    fs=copy.deepcopy(base);fs.set('id',target);fs.set('unicode','true');fs.set('dexhub_source',signature);fs.set('dexhub_plot',PLOT_MARK)
    fs.attrib.pop('idloc',None)   # its own name, not the Default set's (skin 3.28.161 names every set)
    for f in fs.findall('font'):
        if not text_role(f):continue
        f.find('filename').text=source
        size=f.find('size')
        if size is not None:size.text='%g' % (float(size.text)*int(scale)/100)
        if weight=='bold':bold_style(f)
    _fit_plot_fonts(fs,source)
    _fit_horizon(fs,source)
    # Keep one selected custom face; a different profile regenerates its own
    # choice when activated. Old files themselves are never modified.
    for old in list(root.findall('fontset')):
        if (old.get('id') or '').startswith(USER_PREFIX):root.remove(old)
    root.append(fs)
    import tempfile
    fd,temp=tempfile.mkstemp(prefix='Font.user-',suffix='.xml',dir=os.path.dirname(path))
    try:
        with os.fdopen(fd,'wb') as fh:tree.write(fh,encoding='utf-8',xml_declaration=True)
        os.replace(temp,path)
    finally:
        if os.path.exists(temp):os.unlink(temp)
    return True


def refit_current(font):
    """v5.10.675: a local font chosen before the story fix gets its story fonts worked out again, once. Font.xml
    is only rewritten (no skin reload, which crashes Kodi under a Dex Hub page): Kodi reads it at its next start."""
    if not font.startswith(USER_PREFIX):return False
    try:
        root=E.parse(skin_font_file()).getroot()
        fs=next((x for x in root.findall('fontset') if x.get('id')==font),None)
        if fs is None or fs.get('dexhub_plot')==PLOT_MARK:return False
        source=next((f.findtext('filename') for f in fs.findall('font') if text_role(f)),'')
        family=font.split(' · ')[0]
        scale=next((p[:-1] for p in font.split(' · ')[1:] if p.endswith('%')),'100')
        weight='bold' if font.endswith(' · Bold') else 'normal'
        return register(family,source,scale,weight)
    except Exception:
        return False
