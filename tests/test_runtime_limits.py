"""Offline regressions: no real provider, search or local-model calls."""
import time
import unittest
from unittest.mock import Mock, patch

import local_runtime as local
import public_search as search
from test_providers import Response


class RuntimeRecovery(unittest.TestCase):
    def setUp(self):
        for fixture in (patch.dict(local._health, clear=True),
                        patch.object(local, 'configuration', return_value=('http://127.0.0.1:11434', 'fixture'))):
            fixture.start()
            self.addCleanup(fixture.stop)

    def session(self, **kwargs):
        session = Mock()
        session.post = Mock(**kwargs)
        factory = Mock()
        factory.return_value.__enter__ = Mock(return_value=session)
        factory.return_value.__exit__ = Mock(return_value=False)
        return factory, session

    def response(self):
        return Response({'model':'fixture', 'done':True, 'done_reason':'stop',
                         'message':{'content':'A complete answer.'}})

    def test_failed_runtime_skipped_until_cooldown_expires_then_recovers(self):
        factory, session = self.session(side_effect=[local.requests.Timeout(), self.response()])
        with patch.object(local.requests, 'Session', factory), patch.object(local.time, 'monotonic', return_value=100):
            self.assertFalse(local.complete([], time.time()+5)['success'])
            self.assertEqual(local.complete([], time.time()+5)['error_kind'], 'local_cooldown')
            self.assertEqual(local.status()['retry_after_seconds'], 30)
            self.assertEqual(session.post.call_count, 1)
        with patch.object(local.requests, 'Session', factory), patch.object(local.time, 'monotonic', return_value=131):
            self.assertTrue(local.complete([], time.time()+5)['success'])
            self.assertEqual(local.status()['status'], 'ready')
        self.assertEqual(session.post.call_count, 2)

    def test_operator_model_change_does_not_inherit_failure(self):
        local._record_health('http://127.0.0.1:11434', 'old-model', False)
        self.assertEqual(local.status()['status'], 'configured')
        factory, session = self.session(return_value=self.response())
        with patch.object(local.requests, 'Session', factory):
            self.assertTrue(local.complete([], time.time()+5)['success'])
        session.post.assert_called_once()

    def test_busy_and_expired_requests_do_not_poison_runtime(self):
        with patch.object(local, '_slot') as slot:
            slot.acquire.return_value = False
            self.assertEqual(local.complete([], time.time()+5)['error_kind'], 'local_busy')
        self.assertFalse(local.complete([], time.time()-1)['success'])
        self.assertEqual(local.status()['status'], 'configured')

    def test_slow_body_reader_uses_same_attempt_deadline(self):
        factory, _ = self.session(return_value=self.response())
        body = '{"model":"fixture","done":true,"done_reason":"stop","message":{"content":"Complete."}}'
        with patch.object(local.requests, 'Session', factory), patch.object(local.time, 'time', return_value=100), patch.object(local, '_read_response', return_value=body) as read:
            self.assertTrue(local.complete([], 200)['success'])
        self.assertEqual(read.call_args.args[1], 120)

    def test_http_failure_cools_down_without_returning_provider_body(self):
        factory, _ = self.session(return_value=Response({'error':'private detail'}, status=503))
        with patch.object(local.requests, 'Session', factory):
            result = local.complete([], time.time()+5)
        self.assertNotIn('private', str(result))
        self.assertEqual(local.status()['status'], 'cooling_down')


class SourceRecovery(unittest.TestCase):
    def report(self, count=4):
        return {'success':True, 'status':'Checked', 'confidence':None, 'retrieval_count':0,
                'claims':[{'sources':[{'url':f'https://8.8.8.8/source-{i}'}]} for i in range(count)]}

    def test_blocked_first_source_reaches_other_result(self):
        report = self.report()
        with patch('public_web.read_public_page', side_effect=[{'success':False}, {'success':True, 'summary':'Publisher excerpt'}]) as read:
            result = search.retrieve_search_source(report, 'specs', time.time()+9)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(result['retrieval_attempts'], 2)
        self.assertEqual(result['retrieval_count'], 1)
        self.assertIsNone(result['confidence'])
        self.assertEqual(report['retrieval_count'], 0)

    def test_three_attempt_cap_and_one_shared_budget(self):
        with patch.object(search.time, 'time', return_value=100), patch('public_web.read_public_page', return_value={'success':False}) as read:
            result = search.retrieve_search_source(self.report(), 'specs', 150)
        self.assertEqual(read.call_count, 3)
        self.assertEqual(read.call_args_list[0].args[2], 101)
        self.assertTrue(all(call.args[2] <= 103 for call in read.call_args_list))
        self.assertEqual(result['retrieval_count'], 0)
        self.assertEqual(result['status'], 'Checked')  # The search still ran.

    def test_deadline_exhaustion_stops_reserves(self):
        clock = [100.0]
        def failed(*args):
            clock[0] = 104
            return {'success':False}
        with patch.object(search.time, 'time', side_effect=lambda:clock[0]), patch('public_web.read_public_page', side_effect=failed) as read:
            result = search.retrieve_search_source(self.report(), 'specs', 102)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(result['retrieval_attempts'], 1)

    def test_duplicate_url_never_retried(self):
        report = self.report(1)
        report['claims'] *= 4
        with patch('public_web.read_public_page', return_value={'success':False}) as read:
            search.retrieve_search_source(report, 'specs', time.time()+9)
        self.assertEqual(read.call_count, 1)

    def test_each_alternative_keeps_safe_reader_boundary(self):
        report = self.report(2)
        report['claims'][0]['sources'][0]['url'] = 'http://127.0.0.1/private'
        with patch('public_web.read_public_page', side_effect=[{'success':False,'error_kind':'unsafe_url'}, {'success':True}]) as read:
            result = search.retrieve_search_source(report, 'specs', time.time()+9)
        self.assertTrue(result['success'])
        self.assertEqual(read.call_count, 2)

    def test_no_time_preserves_snippets_without_fetch(self):
        report = self.report()
        with patch('public_web.read_public_page') as read:
            self.assertIs(search.retrieve_search_source(report, 'specs', time.time()-1), report)
        read.assert_not_called()
