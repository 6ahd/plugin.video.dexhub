"""Simkl history persists new titles and paints cached cards without remote writes."""
import ast
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import threading
import time
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
from test_interface_regressions import functions, LIB


class SimklWatched(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'playback.db'
        pkg=ModuleType('_dexqa');pkg.__path__=[str(LIB)]
        self.changed=Mock()
        self.mods=patch.dict(sys.modules,{'_dexqa':pkg,'_dexqa.progress_events':NS(changed=self.changed),'_dexqa.profile_scope':NS(key=lambda:'A')})
        self.mods.start();self.addCleanup(self.mods.stop)
        constants={}
        for n in ast.parse((LIB/'dexhub/playback_store.py').read_text()).body:
            if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('_ID_COLUMNS','_UPSERT_SQL','WATCHED_SQL')for t in n.targets):
                constants[n.targets[0].id]=ast.literal_eval(n.value)
        self.m=functions('dexhub/playback_store.py',['_ensure_db','_upsert_params','show_id','mark_remote_watched','list_finished_items','list_recent_items'],
            _connect=lambda:sqlite3.connect(self.db),DB_PATH=self.db,_DB_READY=set(),_DB_LOCK=threading.RLock(),
            os=__import__('os'),time=time,_SHOW_IN_VIDEO=re.compile(r'^(tt\d{5,12}):\d+:\d+$'),**constants)
        self.m.mark_remote_watched.__globals__['__package__']='_dexqa.dexhub'
        self.m._ensure_db();self.changed.reset_mock()

    def put(self,cid='tt1',video='tt1',percent=40,stamp=100,imdb='tt1',kind='movie',season=None,episode=None,provider='Local'):
        with closing(sqlite3.connect(self.db))as c:
            c.execute('INSERT INTO playback(media_type,canonical_id,video_id,title,provider_name,percent,updated_at,imdb_id,season,episode,position,duration,event_type)VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                      (kind,cid,video,'Local',provider,percent,stamp,imdb,season,episode,40,100,'progress'));c.commit()

    def rows(self):
        with closing(sqlite3.connect(self.db))as c:
            c.row_factory=sqlite3.Row
            return [dict(r)for r in c.execute('SELECT * FROM playback')]

    def movie(self,**kw):return dict(canonical_id='tt1',imdb_id='tt1',media_type='movie',watched_at=200,title='Remote film',**kw)

    def test_never_played_here_movie_is_persisted_as_watched(self):
        self.assertEqual(self.m.mark_remote_watched([self.movie()]),(1,0))
        r=self.rows()[0];self.assertEqual((r['percent'],r['event_type'],r['updated_at']),(100,'watched',200))
        self.assertEqual(r['title'],'Remote film');self.changed.assert_called_once()
        self.assertEqual(self.m.mark_remote_watched([self.movie()]),(0,0))
        self.assertEqual(len(self.rows()),1)

    def test_remote_episode_import_does_not_guess_unreported_episodes(self):
        e={'canonical_id':'tt1234567','imdb_id':'tt1234567','media_type':'series','season':2,'episode':4,'watched_at':30}
        self.assertEqual(self.m.mark_remote_watched([e]),(0,1))
        r=self.rows()[0];self.assertEqual((r['season'],r['episode'],r['video_id']),(2,4,'tt1234567:2:4'))

    def test_newer_local_rewatch_is_preserved_without_parallel_remote_row(self):
        self.put(cid='plex:123',video='plex:123',stamp=300)
        self.assertEqual(self.m.mark_remote_watched([self.movie()]),(0,0))
        self.assertEqual(len(self.rows()),1);self.assertEqual(self.rows()[0]['percent'],40)
        self.changed.assert_not_called()

    def test_new_remote_finish_updates_older_pause_by_alias(self):
        self.put(cid='plex:123',video='plex:123',stamp=100)
        self.assertEqual(self.m.mark_remote_watched([self.movie()]),(1,0))
        self.assertEqual(self.rows()[0]['percent'],100);self.assertEqual(len(self.rows()),1)

    def test_unknown_watch_date_stays_unknown(self):
        e=self.movie();e['watched_at']=0
        self.m.mark_remote_watched([e]);self.assertEqual(self.rows()[0]['updated_at'],0)

    def test_unknown_date_does_not_erase_real_pause(self):
        self.put();e=self.movie();e['watched_at']=0
        self.assertEqual(self.m.mark_remote_watched([e]),(0,0));self.assertEqual(self.rows()[0]['percent'],40)

    def test_finished_movie_query_is_not_crowded_out_by_recent_episode_history(self):
        self.m.mark_remote_watched([self.movie()])
        self.put(cid='tt2',video='tt2:1:1',kind='series',season=1,episode=1,percent=100,stamp=900,imdb='tt2')
        found=self.m.list_finished_items(limit=0,media_types=('movie','movies'))
        self.assertEqual([r['canonical_id']for r in found],['tt1'])

    def test_title_progress_query_uses_aliases_and_media_type(self):
        self.put(cid='plex:show',video='plex:ep',kind='series',imdb='tt2',season=1,episode=1)
        self.put(cid='other',video='other',kind='movie',imdb='tt2')
        rows=self.m.list_recent_items(limit=0,media_types=('series',),imdb_id='tt2')
        self.assertEqual([r['canonical_id']for r in rows],['plex:show'])

    def test_cached_card_receives_mark_and_finished_progress_is_cleared(self):
        m=functions('skinui/rows.py',['watched_marks','_seen','_begun'])
        item={'src':{'media_type':'movie','imdb_id':'tt1'},'props':{'kind':'work'},'progress':40,'watched':False}
        updated=m.watched_marks([item],{'tt1'},{});self.assertTrue(updated[0]['watched']);self.assertEqual(updated[0]['progress'],0)
        self.assertFalse(item['watched'])
        updated=m.watched_marks(updated,{'tt1'},{'tt1':22});self.assertFalse(updated[0]['watched']);self.assertEqual(updated[0]['progress'],22)

    def test_cached_folder_and_episode_do_not_become_watched_from_show_id(self):
        m=functions('skinui/rows.py',['watched_marks','_seen','_begun'])
        items=[{'src':{'media_type':'series','imdb_id':'tt1'},'props':{'kind':'work'}},
               {'src':{'media_type':'movie','imdb_id':'tt1'},'props':{'kind':'folder'}}]
        self.assertEqual(m.watched_marks(items,{'tt1'},{}),items)

    def test_same_simkl_account_imports_history_for_each_local_profile(self):
        current=['A'];sys.modules['_dexqa.profile_scope']=NS(key=lambda:current[0])
        store=NS(mark_remote_watched=Mock(return_value=(0,0)))
        sys.modules['_dexqa.trakt']=NS(_parse_trakt_ts=lambda v:0)
        m=functions('simkl.py',['import_watched','_canonical_for'],enabled=lambda:True,authorized=lambda:True,
                    _snapshot_for_kind=lambda *a,**k:{'stamp':'same','rows':[]},KINDS=('movies','shows','anime'),
                    _account_key=lambda:'same-account',_HISTORY_IMPORTED={},playback_store=store)
        m.import_watched();m.import_watched();self.assertEqual(store.mark_remote_watched.call_count,1)
        current[0]='B';m.import_watched();self.assertEqual(store.mark_remote_watched.call_count,2)

    def test_history_import_is_not_truncated_at_1000_titles(self):
        rows=[{'ids':{'imdb':'tt%07d'%i},'_status':'completed','title':'Film'}for i in range(1003)]
        store=NS(mark_remote_watched=Mock(return_value=(1003,0)))
        sys.modules['_dexqa.trakt']=NS(_parse_trakt_ts=lambda v:0)
        m=functions('simkl.py',['import_watched','_canonical_for'],enabled=lambda:True,authorized=lambda:True,
                    _snapshot_for_kind=lambda kind,**k:{'stamp':'same','rows':rows if kind=='movies'else[]},
                    KINDS=('movies','shows','anime'),_account_key=lambda:'A',_HISTORY_IMPORTED={},playback_store=store)
        self.assertEqual(m.import_watched(),(1003,0))
        self.assertEqual(len(store.mark_remote_watched.call_args.args[0]),1003)

if __name__=='__main__':unittest.main()
