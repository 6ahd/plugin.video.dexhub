"""Build skin 3.28.249 from the unmodified 3.28.248 release ZIP.

Preserves assets and generated XML formatting; no live Kodi files are read.
Usage: python3 maintenance/skin_249.py skin.dexhub-3.28.248.zip output.zip
"""
import re
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

NOTE = ("3.28.249\nAn unconfigured or empty spotlight now requests an empty listing instead of displaying filesystem folders as titles.\n"
        "Top bar: reserve space for the profile name before the classic LTR tabs. Honor clock and alert visibility controls from Dex Hub 5.10.633. Skip Home focus animations while modal dialogs are open.\n\n")


def home(text):
    def animation(match):
        tag=match.group()
        condition=re.search(r'condition="([^"]+)"',tag)
        if condition and any(k in condition[1] for k in ('Control.HasFocus(', 'ControlGroup(')):
            tag=tag[:condition.start(1)]+'!System.HasActiveModalDialog + ['+condition[1]+']'+tag[condition.end(1):]
        return tag
    text=re.sub(r'<animation\b[^>]*>',animation,text)
    old='<control type="grouplist" id="9000"><left>214</left><top>34</top><width>1036</width>'
    if text.count(old)!=1:raise ValueError('Unexpected top navigation layout')
    text=text.replace(old,old.replace('214','318').replace('1036','932'))
    text=text.replace('end="303,0" time="0" condition="$EXP[dhs_tv] + !$EXP[dhs_rtl]"','end="199,0" time="0" condition="$EXP[dhs_tv] + !$EXP[dhs_rtl]"',1)
    text=text.replace('end="153,0" time="0" condition="$EXP[dhs_rtl]"','end="49,0" time="0" condition="$EXP[dhs_rtl]"',1)
    root=ET.fromstring(text);controls=list(root.iter('control'));parents={c:p for p in root.iter() for c in p}
    openings=[m for m in re.finditer(r'<control\b[^>]*>',text)]
    if len(openings)!=len(controls):raise ValueError('Unexpected control syntax')
    index={c:i for i,c in enumerate(controls)};edits=[];gated=set()
    clock='!String.IsEqual(Window(Home).Property(dhs.pref.homeui_show_clock),false)'
    alerts='!String.IsEqual(Window(Home).Property(dhs.pref.alerts_enabled),false)'
    def gate(control,condition):
        key=(index[control],condition)
        if key not in gated:
            edits.append((openings[index[control]].end(),'<visible>'+condition+'</visible>'));gated.add(key)
    bell=root.find('.//control[@id="9510"]');group=parents[bell]
    clockgroups={parents[c] for c in controls if any('System.Time' in (x.text or '') for x in c.findall('label'))}
    for g in clockgroups:
        for c in g.findall('control'):
            if c.get('type')=='label' and any('System.Time' in (x.text or '') for x in c.findall('label')):
                gate(c,clock)
                if c.findtext('left')=='74':
                    edits.append((openings[index[c]].end(),'<animation effect="slide" end="-74,0" time="0" condition="String.IsEqual(Window(Home).Property(dhs.pref.alerts_enabled),false)">Conditional</animation>'))
            elif c.get('type')=='image' and c.findtext('width')=='2':gate(c,clock+' + '+alerts)
            elif g is group or g.findtext('left')=='302':gate(c,alerts)
    for g in clockgroups:
        if any(c.findtext('left')=='-160' for c in g.findall('control')):
            for c in g.findall('control'):
                if c.get('type')=='group':gate(c,alerts)
    for at,insert in sorted(edits,reverse=True):text=text[:at]+insert+text[at:]
    ET.fromstring(text)
    return text


def includes(text):
    match=re.search(r'<variable name="DhsSpotPath">.*?</variable>',text,re.S)
    if not match:raise ValueError('Missing spotlight path variable')
    frag,count=re.subn(r'<value condition="([^"]+)">\$INFO\[(Window\(Home\)\.Property\([^]]+\))\]</value>',
        lambda m:'<value condition="['+m[1]+'] + !String.IsEmpty('+m[2]+')">$INFO['+m[2]+']</value>',match.group())
    if count!=10:raise ValueError('Unexpected spotlight tabs')
    frag=frag.replace('<value />','<value>plugin://plugin.video.dexhub/?action=skin_empty</value>')
    text=text[:match.start()]+frag+text[match.end():];ET.fromstring(text)
    return text


def build(source,target):
    with ZipFile(source) as src,ZipFile(target,'w',ZIP_DEFLATED) as dst:
        manifest=src.read('skin.dexhub/addon.xml').decode()
        if ET.fromstring(manifest).get('version')!='3.28.248':raise ValueError('Expected skin 3.28.248')
        for info in src.infolist():
            data=src.read(info.filename)
            if info.filename=='skin.dexhub/xml/Home.xml':data=home(data.decode()).encode()
            elif info.filename=='skin.dexhub/xml/Includes_DexHub.xml':data=includes(data.decode()).encode()
            elif info.filename=='skin.dexhub/addon.xml':data=manifest.replace('version="3.28.248"','version="3.28.249"',1).encode()
            elif info.filename=='skin.dexhub/changelog.txt':data=NOTE.encode()+data
            dst.writestr(info,data)

if __name__=='__main__':build(Path(sys.argv[1]),Path(sys.argv[2]))
