"""Codec Logos and XB Zar where the system carries them itself (Phenix007's LibreELEC)."""
import ast
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

LIB = Path(__file__).resolve().parents[1] / 'resources/lib'


def pick(file, names, package, **env):
    """The named functions and constants of a module, run with stand-ins for Kodi."""
    tree = ast.parse((LIB / file).read_text(encoding='utf-8'))
    nodes = [n for n in tree.body if getattr(n, 'name', '') in names
             or isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') in names]
    scope = {'__package__': package, **env}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), file, 'exec'), scope)
    return scope


class Logos(unittest.TestCase):
    def folder(self, *there):
        vfs = NS(exists=lambda p: any(p.startswith('special://%s/' % at) for at in there))
        return pick('skinui/playerinfo.py', ['CL_ID', 'CL_DIR'], '', xbmcvfs=vfs)['CL_DIR']

    def test_users_folder_first_then_the_systems(self):
        home, system = ('special://%s/addons/service.codec.logos/logos/' % at for at in ('home', 'xbmc'))
        self.assertEqual(self.folder('home', 'xbmc'), home)
        self.assertEqual(self.folder('xbmc'), system)
        self.assertEqual(self.folder(), home)

    def head(self, steel):
        props, row = {}, NS(keys=lambda info: ['hdr_dv'], picture=Mock(return_value='row.png'))
        pkg, sub = ModuleType('_dexcl'), ModuleType('_dexcl.skinui')
        pkg.__path__, sub.__path__ = [], []
        pkg.format_panel = NS(shows=lambda w: True, style=lambda: 'codec', layer=lambda i: '')
        pkg.format_row = row
        with patch.dict(sys.modules, {'_dexcl': pkg, '_dexcl.skinui': sub}):
            pick('skinui/playerinfo.py', ['header_logos'], '_dexcl.skinui', CL_DIR='x/', put=props.__setitem__, info=lambda n: '',
                 steel_logos=lambda: steel, xbmc=NS(log=Mock(), LOGDEBUG=0), xbmcvfs=NS(translatePath=str))['header_logos']()
        return props, row.picture

    def test_our_silver_row_when_its_frame_is_not_there(self):
        props, picture = self.head({})
        self.assertEqual((props['fx.row'], props['cl.on']), ('row.png', ''))
        self.assertEqual(picture.call_args[0][1], 'silver')

    def test_its_frame_when_it_is_there(self):
        props, picture = self.head({'video': 'HDR10.png', 'audio': ''})
        self.assertEqual((props['fx.row'], props['cl.on'], props['cl.video']), ('', '1', 'x/HDR10.png'))
        picture.assert_not_called()

    def follows(self, key, show):
        pkg = ModuleType('_dexcl'); pkg.__path__ = []
        codec = NS(old=lambda: False, follow=Mock())
        pkg.codec_logos = codec
        prefs = ModuleType('_dexcl.ui_preferences')
        prefs.value = {'format_show': show, 'format_style': 'silver'}.get
        with patch.dict(sys.modules, {'_dexcl': pkg, '_dexcl.ui_preferences': prefs}):
            pick('format_panel.py', ['KEYS', 'after_write'], '_dexcl', xbmc=NS(getCondVisibility=lambda c: False, log=Mock(), LOGWARNING=0),
                 clear=Mock(), publish=Mock())['after_write'](key, '')
        return codec.follow.called

    def test_codec_logos_left_alone_while_ours_are_off(self):
        self.assertFalse(self.follows('format_place', 'off'))
        self.assertFalse(self.follows('format_style', 'off'))
        self.assertTrue(self.follows('format_show', 'off'))
        self.assertTrue(self.follows('format_style', 'both'))


class Zar(unittest.TestCase):
    NAME = 'dexhub_font_xb_zar.ttf'

    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        for name, data in (('skin/fonts/' + self.NAME, b'ours'), ('skin/fonts/ui_tajawal_bold.ttf', b'face')):
            self.write(name, data)

    def write(self, name, data):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Path(path).write_bytes(data)

    def install(self):
        vfs = NS(translatePath=lambda p: p.replace('special://', self.root + '/'))
        addon = NS(Addon=lambda i: NS(getAddonInfo=lambda k: self.root + '/skin'))
        with patch.dict(sys.modules, {'xbmcvfs': vfs, 'xbmcaddon': addon}):
            pick('skinui/substyle.py', ['FONTS', 'NO_ARABIC', 'NO_ARABIC_FAMILIES', '_MARK', 'XB_ZAR', '_user_fonts', '_system_zar', 'install_fonts'],
                 '', os=os, shutil=shutil, xbmc=NS(LOGWARNING=0), xbmcgui=Mock(), C=Mock())['install_fonts']()
        return {p.name: p.read_bytes() for p in Path(self.root, 'home/media/Fonts').glob('*.ttf')}

    def test_copied_where_the_system_has_none(self):
        self.assertIn(self.NAME, self.install())

    def test_not_beside_the_systems_own(self):
        self.write('xbmc/media/Fonts/XB-Zar.ttf', b'the system')
        self.assertEqual(list(self.install()), ['ui_tajawal_bold.ttf'])

    def test_our_earlier_copy_taken_back_and_another_kept(self):
        self.install()
        self.write('xbmc/media/Fonts/XB-Zar.ttf', b'the system')
        self.assertNotIn(self.NAME, self.install())
        self.write('home/media/Fonts/' + self.NAME, b'the system')
        self.assertEqual(self.install()[self.NAME], b'the system')


if __name__ == '__main__':
    unittest.main()
