"""Trailer resolver regressions without Kodi or external services."""
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import io

SOURCE = Path(__file__).resolve().parents[1] / 'resources/lib/homeui/trailers.py'


class Trailers(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('trailer_test', SOURCE)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.calls = []

    def answer(self, query, variables, timeout=8):
        self.calls.append((query, variables))
        video = {'id': 'vi123456789', 'name': {'value': 'Official Trailer'},
                 'playbackURLs': [{'url': 'https://video.example/trailer.mp4',
                                  'videoDefinition': 'DEF_720p', 'videoMimeType': 'MP4'}]}
        return {'title': {'latestTrailer': video}, 'video': video}

    def resolver(self, folder=None, request=None):
        r = self.m.TrailerResolver(folder or self.tmp.name, request=request or self.answer)
        r._plex = lambda *args: None
        r._youtube = lambda *args: None
        return r

    def seed(self, data):
        Path(self.tmp.name, 'trailers.json').write_text(json.dumps(data))

    def test_graphql_sends_required_client_header(self):
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":{"title":{"id":"tt0133093"}}}'
        with patch.object(self.m, 'urlopen', return_value=response) as post:
            self.m.TrailerResolver(self.tmp.name)._post(self.m._Q_COMBINED, {'id': 'tt0133093'})
        req = post.call_args.args[0]
        self.assertEqual(req.get_header('X-imdb-client-name'), 'imdb-web-next')
        self.assertEqual(req.get_method(), 'POST')

    def test_signed_mp4_resolves_directly(self):
        stream = self.resolver().resolve('tt0133093')
        self.assertEqual(stream['mime'], 'video/mp4')
        self.assertEqual(len(self.calls), 1)

    def test_old_six_hour_block_does_not_mask_header_fix(self):
        self.seed({'_v374': {'t': 4102444800}, '_imdb_refused': {'until': time.time()+21600},
                   'tt0133093:': {'none': 1, 't': time.time()}})
        r = self.resolver()
        self.assertFalse(r.cached('tt0133093')[0])
        self.assertIsNotNone(r.resolve('tt0133093'))

    def test_migration_preserves_discovered_video_ids(self):
        self.seed({'_v374': {'t': 4102444800}, 'tt0133093:': {'vid': 'vi123456789', 't': time.time()}})
        self.resolver().resolve('tt0133093')
        self.assertEqual(self.calls[0][1]['id'], 'vi123456789')

    def test_migration_is_persisted_even_on_cached_lookup(self):
        self.seed({'_imdb_refused': {'until': time.time()+21600}})
        r=self.resolver();r.cached('tt0133093');r.flush()
        data=json.loads(Path(r._path).read_text())
        self.assertNotIn('_imdb_refused', data)
        self.assertEqual(data['_imdb_client']['v'], self.m._CLIENT_REV)

    def test_current_negative_entry_remains_cached(self):
        self.seed({'_v374': {'t':4102444800}, '_imdb_client': {'v':1},
                   'tt0133093:': {'none':1, 't':time.time()}})
        self.assertEqual(self.resolver().cached('tt0133093'), (True, None))

    def test_http_refusal_does_not_repeat_combined_then_strip(self):
        def refused(*args, **kwargs):
            self.calls.append(1)
            err = HTTPError(self.m.ENDPOINT,403,'Forbidden',{},io.BytesIO())
            self.addCleanup(err.close)
            raise err
        r=self.resolver(request=refused)
        self.assertIsNone(r.resolve('tt0133093'))
        self.assertEqual(len(self.calls),1)
        self.assertAlmostEqual(r._load()['_imdb_refused']['until']-time.time(),21600,delta=2)
        self.assertNotIn('tt0133093:', r._load())

    def test_refused_network_falls_back_immediately_and_stays_blocked_for_six_hours(self):
        def refused(*a, **kw):
            err=HTTPError(self.m.ENDPOINT,403,'Forbidden',{},io.BytesIO())
            self.addCleanup(err.close)
            raise err
        r=self.resolver(request=refused)
        r._youtube=unittest.mock.Mock(return_value={'url':'https://video.example/youtube','mime':'video/mp4'})
        with patch.object(self.m.time,'sleep') as sleep:
            self.assertIsNotNone(r.resolve('tt0133093'))
            self.assertIsNotNone(r.resolve('tt1375666'))
        sleep.assert_not_called()
        self.assertEqual(r._youtube.call_count,2)
        self.assertEqual(self.m._REFUSED_FOR,21600)

    def test_word_403_in_unrelated_exception_is_not_network_block(self):
        def failure(*args, **kwargs):raise ValueError('invalid video 403123')
        r=self.resolver(request=failure)
        with patch.object(self.m.time,'sleep'):
            self.assertIsNone(r.resolve('tt0133093'))
        self.assertNotIn('_imdb_refused',r._load())

    def test_http_rate_limit_is_not_treated_as_no_trailer(self):
        def limited(*args, **kwargs):
            self.calls.append(1)
            err = HTTPError(self.m.ENDPOINT,429,'Too many requests',{},io.BytesIO())
            self.addCleanup(err.close)
            raise err
        r=self.resolver(request=limited)
        self.assertIsNone(r.resolve('tt0133093'))
        self.assertEqual(len(self.calls),1)
        self.assertNotIn('tt0133093:',r._load())

    def test_graphql_schema_rejection_retains_two_step_fallback(self):
        def data(query, variables, timeout=8):
            if query==self.m._Q_COMBINED:raise ValueError('unknown latestTrailer playbackURLs field')
            if query==self.m._Q_STRIP:
                return {'title':{'videoStrip':{'edges':[{'node':{'id':'vi123456789'}}]}}}
            return self.answer(query,variables,timeout)
        self.assertIsNotNone(self.resolver(request=data).resolve('tt0133093'))

    def test_profiles_do_not_share_memory_results(self):
        one=self.resolver();two=self.resolver(str(Path(self.tmp.name)/'other'))
        one.resolve('tt0133093')
        self.assertFalse(two.cached('tt0133093')[0])
        two.resolve('tt0133093');self.assertEqual(len(self.calls),2)

    def test_profiles_do_not_share_refusal_state(self):
        one=self.resolver();one._load()['_imdb_refused']={'until':time.time()+900}
        two=self.resolver(str(Path(self.tmp.name)/'other'))
        self.assertIsNotNone(two.resolve('tt0133093'))

    def test_same_title_lookups_share_one_request(self):
        arrived=threading.Event();release=threading.Event();results=[]
        def slow(*args,**kw):arrived.set();release.wait(2);return self.answer(*args,**kw)
        r=self.resolver(request=slow)
        a=threading.Thread(target=lambda:results.append(r.resolve('tt0133093')))
        b=threading.Thread(target=lambda:results.append(r.resolve('tt0133093')))
        a.start();self.assertTrue(arrived.wait(1));b.start();release.set();a.join(3);b.join(3)
        self.assertEqual(len(self.calls),1);self.assertEqual(len(results),2)
        self.assertTrue(all(results))

    def test_failed_disk_write_remains_dirty_for_retry(self):
        r=self.resolver();r.resolve('tt0133093');self.m._DIRTY.add(r._path)
        with patch.object(self.m.os,'replace',side_effect=OSError('No space')):r.flush()
        self.assertIn(r._path,self.m._DIRTY)
        r.flush();self.assertNotIn(r._path,self.m._DIRTY)

    def test_stream_quality_respects_user_limit(self):
        streams=[{'url':'https://video.example/'+str(h),'videoDefinition':'DEF_%dp'%h,'videoMimeType':'MP4'} for h in (480,720,1080)]
        self.assertEqual(self.m.choose_stream(streams,720)['videoDefinition'],'DEF_720p')

    def test_expired_signed_address_is_not_reused(self):
        self.assertEqual(self.m._url_ttl('https://video.example/?Expires='+str(int(time.time())-1)),0)

    def test_invalid_imdb_never_requests_network(self):
        self.assertIsNone(self.resolver().resolve('not-an-imdb-id'))
        self.assertEqual(self.calls,[])


if __name__=='__main__':unittest.main()
