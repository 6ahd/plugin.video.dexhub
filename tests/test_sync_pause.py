"""The switch that takes this device out of the TVs' sync (cloud_take.paused): nothing up, nothing down."""
import importlib
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SyncPause(unittest.TestCase):
    def setUp(self):
        fakes = {n: mock.MagicMock(name=n) for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
        self.link = {'device_id': 'me', 'devsync': {'on': True, 'mode': 'latest', 'parts': ['home', 'settings'], 'source': ''}}
        self.calls = []
        hub = types.ModuleType('dxsync.hub_client')
        hub.state = lambda: self.link
        hub.linked = lambda: True
        hub.option = lambda _k: True
        hub.save = lambda **c: self.link.update(c)
        hub.request = lambda method, path, *a, **k: self.calls.append((method, path)) or {}
        moves = types.ModuleType('dxsync.moves')
        moves.noted, moves.older, moves.forget, moves.sid_of = (lambda: {}), (lambda *_a: set()), (lambda *_a: None), (lambda k: k)
        pkg = types.ModuleType('dxsync')
        pkg.__path__ = [os.path.join(ROOT, 'resources', 'lib')]
        fakes.update({'dxsync': pkg, 'dxsync.hub_client': hub, 'dxsync.moves': moves})
        pkg.hub_client, pkg.moves = hub, moves
        patch = mock.patch.dict(sys.modules, fakes)
        patch.start()
        self.addCleanup(patch.stop)
        self.sync = importlib.import_module('dxsync.cloud_sync')
        self.profile = importlib.import_module('dxsync.cloud_profile')
        self.look = importlib.import_module('dxsync.cloud_look')
        self.kept = {}
        for name, value in (('load_state', lambda: dict(self.kept)), ('save_state', self.kept.update), ('version', lambda: '1'),
                            ('apply_units', lambda items: len(items)), ('_after_apply', lambda: None)):
            p = mock.patch.object(self.sync, name, value)
            p.start()
            self.addCleanup(p.stop)

    def body(self, value):
        return {'parts': {'settings': {'settings': {'quality': value}}}}

    def test_paused_moves_nothing(self):
        self.link['sync_paused'] = True
        self.assertFalse(self.sync.sync())
        self.assertEqual(self.profile.upload_now(), 'paused')
        self.assertFalse(self.look._usable())
        self.profile._STATE.update(at=1.0, dirty=1.0, pending=True)
        with mock.patch.object(self.profile, '_round') as rounds, mock.patch.object(self.profile, 'push') as push:
            self.profile.tick()
        rounds.assert_not_called()
        push.assert_not_called()
        self.assertEqual(self.calls, [])

    def test_on_it_still_sends(self):
        self.kept.update(ver='1', rev=3, items={'settings:s:quality': 'old'})
        with mock.patch.object(self.profile, 'collect', lambda: self.body('4K')), \
                mock.patch.object(self.profile, 'remote', lambda rev=None: {'z': 'z', 'rev': 4}), \
                mock.patch.object(self.profile, '_unpack', lambda _z: self.body('old')), \
                mock.patch.object(self.profile, '_pack', lambda _d: 'z'), mock.patch.object(self.profile, 'signature', lambda _d: 's'):
            self.sync.sync(notify=False)
        self.assertIn(('PUT', '/api/device/profile'), self.calls)

    def test_back_on_taking_the_others_sends_nothing(self):
        with mock.patch.object(self.profile, 'collect', lambda: self.body('4K')), \
                mock.patch.object(self.profile, 'remote', lambda rev=None: {'z': 'z', 'rev': 4}), \
                mock.patch.object(self.profile, '_unpack', lambda _z: self.body('1080p')):
            self.assertTrue(self.sync.sync(notify=False))
        self.assertNotIn(('PUT', '/api/device/profile'), self.calls)


if __name__ == '__main__':
    unittest.main()
