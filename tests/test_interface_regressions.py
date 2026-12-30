"""Exercise production callbacks with small Kodi/service substitutes."""
import ast
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

LIB = Path(__file__).resolve().parents[1] / 'resources/lib'


def functions(file, names, **env):
    tree = ast.parse((LIB / file).read_text())
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    for n in nodes:
        n.decorator_list = []
    tree = ast.Module(body=nodes, type_ignores=[])
    scope = {'__package__': '_dexqa', **env}
    exec(compile(tree, str(LIB / file), 'exec'), scope)
    return NS(**scope)


class InterfaceRegressions(unittest.TestCase):
    def setUp(self):
        self.pkg = ModuleType('_dexqa'); self.pkg.__path__ = [str(LIB)]
        self.modules = patch.dict(sys.modules, {'_dexqa': self.pkg})
        self.modules.start(); self.addCleanup(self.modules.stop)

    def skin(self, modal=False, window=10000, playing=False, last=0):
        props = {'dexhub.skin_strings.reload': str(last)}
        win = NS(getProperty=lambda k: props.get(k, ''), setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        xbmc = NS(getSkinDir=lambda: 'skin.dexhub', getCondVisibility=lambda c: modal,
                  Player=lambda: NS(isPlayingVideo=lambda: playing), executebuiltin=Mock(), log=Mock(), LOGINFO=1)
        values = {'player_osd_design': 'modern', 'player_title_actions': 'text'}
        saved = {}
        m = functions('ui_preferences.py', ['sync_skin_place'], xbmc=xbmc,
                      xbmcgui=NS(Window=lambda i: win, getCurrentWindowId=lambda: window),
                      value=values.get, _applied=lambda: {'DexHub.OsdDesign': 'legacy', 'DexHub.TitleActions': 'icons'},
                      _remember_applied=saved.update)
        return m, xbmc, props, saved

    def test_no_skin_reload_inside_modal(self):
        m, x, props, _ = self.skin(modal=True)
        self.assertFalse(m.sync_skin_place()); x.executebuiltin.assert_not_called()
        self.assertIn('dexhub.skin_strings.pending', props)

    def test_no_skin_reload_in_settings_window(self):
        m, x, _, _ = self.skin(window=13007)
        self.assertFalse(m.sync_skin_place()); x.executebuiltin.assert_not_called()

    def test_no_skin_reload_under_video(self):
        m, x, _, _ = self.skin(playing=True)
        self.assertFalse(m.sync_skin_place()); x.executebuiltin.assert_not_called()

    def test_deferred_reload_occurs_at_safe_home(self):
        m, x, props, saved = self.skin()
        self.assertTrue(m.sync_skin_place())
        self.assertEqual(x.executebuiltin.call_args.args, ('ReloadSkin()',))
        self.assertEqual(saved['DexHub.TitleActions'], 'text')
        self.assertNotIn('dexhub.skin_strings.pending', props)

    def test_throttle_keeps_retry_pending(self):
        m, x, props, _ = self.skin(last=time.time())
        self.assertFalse(m.sync_skin_place()); x.executebuiltin.assert_not_called()
        self.assertIn('dexhub.skin_strings.pending', props)

    def pill(self, busy=False, window=10000, last=0, now=''):
        props = {'dhs.osd.shape': 'pill', 'dexhub.skin_strings.reload': str(last)}
        home = NS(getProperty=lambda k: props.get(k, ''), setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        xbmc = NS(getSkinDir=lambda: 'skin.dexhub', getInfoLabel=lambda n: now, executebuiltin=Mock())
        self.pkg.theme_sync = NS(busy=lambda: busy)
        m = functions('osd_look.py', ['_sync_skin_pill'], xbmc=xbmc, xbmcgui=NS(getCurrentWindowId=lambda: window),
                      _HOME=home, _log=Mock(), time=time, PILL_WAITS='waits')
        m._sync_skin_pill()
        return [c.args[0] for c in xbmc.executebuiltin.call_args_list], 'waits' in props

    def test_player_buttons_reload_only_at_a_free_home(self):
        self.assertEqual(self.pill(), (['Skin.SetString(dh.osdpill,on)', 'ReloadSkin()'], False))
        self.assertEqual(self.pill(busy=True), ([], True))
        self.assertEqual(self.pill(window=13000), ([], True))
        self.assertEqual(self.pill(last=time.time()), ([], True))
        self.assertEqual(self.pill(now='on', busy=True), ([], False))

    def test_kodi_settings_closes_modal_then_activates_without_wait(self):
        calls = []
        x = NS(executebuiltin=lambda *a, **kw: calls.append((a, kw)))
        def leave(): calls.append(('leave', {})); return True
        m = functions('temporary_skin.py', ['open_kodi_settings'], _parts=lambda: (x,None,None,None), leave=leave)
        with patch.dict(sys.modules, {'xbmc':x}):m.open_kodi_settings()
        self.assertEqual(calls, [(('Dialog.Close(all,true)',), {}), ('leave', {}), (('ActivateWindow(Settings)',), {})])

    def test_failed_skin_exit_does_not_open_settings(self):
        x = NS(executebuiltin=Mock())
        m = functions('temporary_skin.py', ['open_kodi_settings'], _parts=lambda: (x,None,None,None), leave=lambda: False)
        with patch.dict(sys.modules, {'xbmc':x}):m.open_kodi_settings()
        self.assertEqual(x.executebuiltin.call_count, 1)

    def test_hide_provider_preserves_other_card_facts(self):
        enabled = Mock(return_value=False)
        sys.modules['_dexqa.ui_preferences'] = NS(enabled=enabled)
        m = functions('plugin.py', ['_cw_source_label'])
        row = {'provider_name':'AIOSTREAMS', 'season':1,'episode':2}; facts={'label2':'AIOSTREAMS'}
        self.assertEqual(m._cw_source_label(row, facts), '')
        self.assertEqual(row['episode'], 2)
        enabled.return_value = True
        self.assertEqual(m._cw_source_label(row, facts), 'AIOSTREAMS')

    def test_master_alert_switch_covers_known_and_unknown_notices(self):
        sys.modules['_dexqa.ui_preferences'] = NS(enabled=lambda k: False)
        m = functions('alerts_prefs.py', ['on','notice_on'], values=lambda:{'newep':True}, COVERS={'newep':('newep',)})
        self.assertFalse(m.notice_on('newep')); self.assertFalse(m.notice_on('future_kind'))

    def test_local_empty_library_is_authoritative_but_catalog_keeps_grace(self):
        def read(spec):
            c=NS(log=Mock(),write_json=Mock(),row_file=lambda *a:'row',TABS=('library',),ask_republish=Mock())
            m=functions('skinui/rows.py',['_fetch_marked'], C=c, xbmc=NS(LOGWARNING=2),time=time,
                        _load=lambda *a,**k:([],None),is_note=lambda t:False,
                        _store=lambda tab,spec,tiles,more,old:{'items':tiles},is_published=lambda *a:False,
                        _follow_spot=Mock(),EMPTY_GRACE=600,ttl_of=lambda s:300)
            return m._fetch_marked('library','lib:nuvio',spec,{'items':[{'id':'tt1'}],'ttl':300},True,1,time.monotonic())
        self.assertEqual(read({'params':{'action':'favorites','source':'nuvio'}})['items'],[])
        self.assertEqual(len(read({'params':{'action':'catalog'}})['items']),1)

    def test_library_event_is_profile_scoped_and_expires_only_saved_rows(self):
        from contextlib import nullcontext
        saved={'row:lib:nuvio':{'t':123,'fails':2,'items':[{'id':'tt1'}]}}
        writes=[]
        c=NS(prop=lambda k:'library', TABS=('library',),row_file=lambda tab,r:'row:'+r,
             file_lock=lambda p:nullcontext(), read_json=lambda p:saved.get(p),
             write_json=lambda p,d:writes.append((p,dict(d))))
        rows=NS(publish=Mock(),load_specs=lambda t:[{'id':'lib:nuvio','params':{'action':'favorites','source':'nuvio'}},
                                                  {'id':'net','params':{'action':'catalog'}}])
        sys.modules['_dexqa.profile_scope']=NS(key=lambda:'profile-A')
        pkg=ModuleType('_dexqa.skinui');pkg.rows=rows
        sys.modules['_dexqa.skinui']=pkg
        m=functions('skinui/worker.py',['refresh_favorites'],C=c)
        m.refresh_favorites.__globals__['__package__']='_dexqa.skinui'
        w=NS(player=NS(isPlayingVideo=lambda:False),refresh=Mock())
        m.refresh_favorites(w,json.dumps({'scope':'profile-B'}))
        rows.publish.assert_not_called();w.refresh.assert_not_called()
        m.refresh_favorites(w,json.dumps({'scope':'profile-A'}))
        self.assertEqual(writes,[('row:lib:nuvio',{'t':0,'items':[{'id':'tt1'}]})])
        w.refresh.assert_called_once_with('library','lib:nuvio',{'id':'lib:nuvio','params':{'action':'favorites','source':'nuvio'}})

    def test_provider_snapshot_commits_before_event_and_preserves_other_sources(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as folder:
            db=Path(folder)/'favorites.db'
            with closing(sqlite3.connect(db)) as c:
                c.execute('CREATE TABLE favorites(media_type TEXT,canonical_id TEXT,title TEXT,poster TEXT,background TEXT,clearlogo TEXT,year INTEGER,plot TEXT,source TEXT,added_at INTEGER,PRIMARY KEY(media_type,canonical_id,source))')
                c.execute("INSERT INTO favorites VALUES('movie','tt1','Local','','','',2020,'','local',1)")
                c.execute("INSERT INTO favorites VALUES('movie','tt2','Old','old-art','','',2021,'','nuvio',2)")
                c.execute("CREATE TRIGGER reject_bad BEFORE INSERT ON favorites WHEN NEW.title='bad' BEGIN SELECT RAISE(ABORT,'reject');END")
                c.commit()
            def favorites(limit=0,source=''):
                with closing(sqlite3.connect(db)) as c:
                    c.row_factory=sqlite3.Row
                    return [dict(r) for r in c.execute('SELECT * FROM favorites WHERE source=?',(source,))]
            events=[]
            m=functions('favorites_store.py',['replace_source_mirror'],list_favorites=favorites,
                        _backup_nuvio_library=Mock(),_ensure_db=lambda:None,_connect=lambda:sqlite3.connect(db),
                        _library_changed=lambda:events.append(favorites(source='nuvio')),time=time)
            m.replace_source_mirror('nuvio',[{'media_type':'movie','canonical_id':'tt2','title':'Updated'}])
            self.assertEqual(events[-1][0]['title'],'Updated');self.assertEqual(events[-1][0]['poster'],'old-art')
            self.assertEqual(favorites(source='local')[0]['canonical_id'],'tt1')
            with self.assertRaises(sqlite3.IntegrityError):m.replace_source_mirror('nuvio',[{'canonical_id':'tt3','title':'bad'}])
            self.assertEqual(len(events),1);self.assertEqual(favorites(source='nuvio')[0]['canonical_id'],'tt2')
            m.replace_source_mirror('nuvio',[])
            self.assertEqual(events[-1],[]);self.assertEqual(len(favorites(source='local')),1)

    def guide_module(self, folder):
        spec=importlib.util.spec_from_file_location('_dexqa.parents_guide', LIB/'parents_guide.py')
        m=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'xbmc':NS(log=Mock(),LOGINFO=1)}):spec.loader.exec_module(m)
        m._PATH[:] = [str(Path(folder)/'guide.json')]
        return m

    def test_guide_failure_is_short_retry_and_not_persisted_as_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            m=self.guide_module(folder);m._ask=Mock(side_effect=TimeoutError())
            self.assertIsNone(m.guide('tt0133093'));self.assertIsNone(m.guide('tt0133093'))
            self.assertEqual(m._ask.call_count,1)
            self.assertFalse(Path(m._path()).exists())
            m._MEMO['tt0133093']['t']-=61;m._ask=Mock(return_value=[['VIOLENCE','SEVERE']])
            self.assertEqual(m.guide('tt0133093'),[['VIOLENCE','SEVERE']])

    def test_guide_upgrade_retries_legacy_empty_preserves_real_categories(self):
        with tempfile.TemporaryDirectory() as folder:
            m=self.guide_module(folder)
            Path(m._path()).write_text(json.dumps({'tt0133093':{'t':time.time(),'g':[]},'tt0903747':{'t':time.time(),'g':[['VIOLENCE','SEVERE']]}}))
            m._ask=Mock(return_value=[['NUDITY','MILD']])
            self.assertEqual(m.guide('tt0133093'),[['NUDITY','MILD']]);self.assertEqual(m.guide('tt0903747'),[['VIOLENCE','SEVERE']])
            self.assertEqual(m._ask.call_count,1)

    def test_incomplete_imdb_guide_response_is_not_a_genuine_empty_guide(self):
        response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.read.return_value=b'{"errors":[{"message":"busy"}]}'
        with tempfile.TemporaryDirectory() as folder:
            m=self.guide_module(folder)
            with patch('urllib.request.urlopen',return_value=response):
                with self.assertRaises(ValueError):m._ask('tt0133093',1)

    def test_card_time_options_and_english_labels_include_30_seconds(self):
        with patch.dict(sys.modules, {'xbmc':NS(), 'xbmcgui':NS(), 'xbmcaddon':NS(), 'xbmcvfs':NS()}):
            spec=importlib.util.spec_from_file_location('_dexqa.ui_preferences',LIB/'ui_preferences.py')
            m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        self.assertIn('30',m.OPTIONS['player_capsule_time'][1])
        labels=functions('player_controls.py',['label'],text=lambda ar,en:en,FORMAT_VALUES={})
        self.assertEqual(labels.label('30'),'30 s')

    def test_mirrored_window_leaves_its_class_alone(self):
        """Kodi 22 RC2 on LibreELEC refuses any change to a window's class (5.10.678: every page failed to load there)."""
        class Locked(type):
            def __setattr__(cls, name, value):
                raise AttributeError('cannot modify read-only attribute')
        Window = Locked('Window', (), {'__new__': lambda cls, *a, **k: object.__new__(cls)})
        with patch.dict(sys.modules, {'xbmc': NS(log=Mock(), LOGDEBUG=0, LOGWARNING=1), 'xbmcgui': NS(WindowXMLDialog=Window)}):
            spec = importlib.util.spec_from_file_location('_dexqa.rtl_lists', LIB / 'homeui/rtl_lists.py')
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        for on in (True, False):
            m.mirrored = lambda name: on
            seen = []

            class Page(m.RtlWindow, Window):
                def _rtl_settle(self):
                    seen.append('settle')

                def onAction(self, action):
                    seen.append(action)
            page = Page('x_rtl.xml')
            page.onAction(7)
            self.assertEqual(seen, ['settle', 7] if on else [7])

if __name__ == '__main__': unittest.main()
