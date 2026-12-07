"""Public search mocks: no external DNS/HTTP/provider calls are permitted."""
import ipaddress
import os
import time
import unittest
from unittest.mock import patch

import evidence_engine as evidence
import public_search as search
import public_web

PUBLIC = ipaddress.ip_address('8.8.8.8')
RESULTS = '''<html><div class="result"><h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2F8.8.8.8%2Flaptop&amp;rut=x">ASUS <b>S3607CA</b> specifications</a></h2><a class="result__snippet">The ASUS S3607CA laptop has a sixteen inch display according to the manufacturer specifications.</a></div></html>'''
CHECKED = {'success': True, 'status': 'Checked', 'confidence': None, 'provider': 'public_search', 'claims': []}


class PublicSearchTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'ELENQ_SERVICE_SETTINGS_PATH': '', 'ELENQ_ENABLE_WEB_SEARCH': 'true', 'ELENQ_PUBLIC_SEARCH_ENABLED': 'true'})
        self.env.start(); self.addCleanup(self.env.stop)

    def fetch_report(self, body=RESULTS, question='Asus S3607CA specs'):
        with patch.object(evidence, 'public_source_target', side_effect=lambda value, deadline: (value, [PUBLIC])), patch.object(search, '_fetch', return_value=(body, 'text/html')):
            return search.search_public_web(question, time.time() + 5)

    def test_real_excerpts_keep_provenance_without_inventing_confidence(self):
        report = self.fetch_report()
        self.assertTrue(report['success']); self.assertIsNone(report['confidence'])
        self.assertEqual(report['provider'], 'public_search'); self.assertEqual(report['search_count'], 1)
        self.assertEqual(report['retrieval_count'], 0)
        self.assertEqual(report['claims'][0]['sources'][0]['url'], 'https://8.8.8.8/laptop')
        self.assertIn('sixteen inch', report['claims'][0]['claim'])
        self.assertIn('stale', report['confidence_method'])

    def test_challenge_empty_and_unrelated_results_fail_truthfully(self):
        for body in ('<form id="challenge-form">verify</form>', '<p>No results</p>', RESULTS.replace('S3607CA', 'Unrelated')):
            with self.subTest(body=body[:40]):
                self.assertFalse(self.fetch_report(body)['success'])

    def test_private_result_links_are_rejected_without_fetching_them(self):
        with patch.object(evidence, 'public_source_target', return_value=('https://html.duckduckgo.com/html/?q=specs', [PUBLIC])), patch.object(evidence, 'public_source_url', return_value=None) as source, patch.object(search, '_fetch', return_value=(RESULTS.replace('8.8.8.8','127.0.0.1'),'text/html')) as fetch:
            report = search.search_public_web('ASUS S3607CA specs', time.time()+5)
        self.assertFalse(report['success']); fetch.assert_called_once()
        self.assertIn('127.0.0.1', source.call_args.args[0])

    def test_no_time_and_no_safe_search_address_make_no_request(self):
        with patch.object(search, '_fetch') as fetch:
            self.assertFalse(search.search_public_web('news', time.time()-1)['success'])
            with patch.object(evidence, 'public_source_target', return_value=None):
                self.assertFalse(search.search_public_web('news', time.time()+5)['success'])
        fetch.assert_not_called()

    def test_search_query_omits_url_secrets_and_bounds_private_text(self):
        query = search.search_query('Check https://example.com/laptop-specs?token=secret#private api_key=private password=hidden Bearer abc123 sk-testkey1234567890')
        self.assertIn('example.com laptop specs', query)
        for secret in ('secret','private','hidden','abc123','sk-testkey'):
            self.assertNotIn(secret, query)
        self.assertLessEqual(len(search.search_query('a'*2000)), 400)

    def test_foreign_tracking_or_malformed_urls_are_not_unwrapped(self):
        self.assertIsNone(search._result_url('https://duckduckgo.com/other?uddg=https://8.8.8.8'))
        self.assertIsNone(search._result_url('https://duckduckgo.com/l/?uddg=a&uddg=b'))
        self.assertEqual(search._result_url('https://8.8.8.8/a'), 'https://8.8.8.8/a')

    def test_http_denial_redirect_and_network_error_are_not_bypassed(self):
        for error in (public_web.PageHTTPError(403), public_web.PageRedirect('/challenge'), TimeoutError()):
            with patch.object(evidence, 'public_source_target', return_value=('https://html.duckduckgo.com/',[PUBLIC])), patch.object(search, '_fetch', side_effect=error) as fetch:
                self.assertFalse(search.search_public_web('news',time.time()+5)['success'])
            fetch.assert_called_once()

    def test_provider_failures_reach_public_fallback_inside_original_deadline(self):
        deadline=time.time()+24
        with patch.object(evidence,'provider_available',return_value=True), patch.object(evidence,'search_available',return_value=True), patch.object(evidence,'call_openrouter_search',return_value={'success':False,'error_kind':'timeout'}) as first, patch.object(evidence,'call_gemini_search',return_value={'success':False,'error_kind':'model_rate_limit'}) as second, patch.object(search,'search_public_web',return_value=dict(CHECKED)) as public:
            report=evidence.verify_with_web('latest laptop specs',[],deadline)
        self.assertTrue(report['success']); self.assertTrue(report['fallback_used'])
        self.assertLess(first.call_args.args[1], second.call_args.args[1])
        self.assertLessEqual(second.call_args.args[1], deadline-5)
        self.assertEqual(public.call_args.args[1], deadline)

    def test_account_denial_does_not_fall_through_to_public_search(self):
        for kind in ('budget','accounting_unavailable'):
            with patch.object(evidence,'call_openrouter_search',return_value={'success':False,'error_kind':kind}),patch.object(search,'search_public_web') as public:
                self.assertFalse(evidence.verify_with_web('news',[],time.time()+10)['success'])
            public.assert_not_called()

    def test_disabled_and_unsafe_page_never_call_public_search(self):
        with patch.dict(os.environ,ELENQ_ENABLE_WEB_SEARCH='false'),patch.object(search,'search_public_web') as public:
            self.assertFalse(evidence.verify_with_web('news',[],time.time()+10)['success'])
        public.assert_not_called()
        with patch.object(public_web,'read_public_page',return_value={'success':False,'error_kind':'unsafe_url'}),patch.object(search,'search_public_web') as public:
            self.assertFalse(evidence.verify_with_web('https://127.0.0.1',[],time.time()+10)['success'])
        public.assert_not_called()


    def test_public_search_requires_explicit_opt_in(self):
        with patch.dict(os.environ, ELENQ_PUBLIC_SEARCH_ENABLED='false'), patch.object(search,'_fetch') as fetch:
            self.assertFalse(search.search_public_web('latest news',time.time()+10)['success'])
        fetch.assert_not_called()

    def test_provider_failure_does_not_enable_unapproved_destination(self):
        with patch.dict(os.environ, ELENQ_PUBLIC_SEARCH_ENABLED='false'), patch.object(evidence,'provider_available',return_value=False), patch.object(evidence,'call_openrouter_search',return_value={'success':False,'error':'Unavailable','error_kind':'timeout'}), patch.object(search,'search_public_web') as public:
            self.assertFalse(evidence.verify_with_web('latest news',[],time.time()+10,prefer_public=True)['success'])
        public.assert_not_called()

    def test_opted_in_direct_search_uses_zero_model_calls(self):
        with patch.object(search,'search_public_web',return_value=dict(CHECKED)) as public, patch.object(evidence,'call_openrouter_search') as remote, patch.object(evidence,'call_gemini_search') as gemini:
            self.assertTrue(evidence.verify_with_web('laptop specs',[],time.time()+10,prefer_public=True)['success'])
        public.assert_called_once();remote.assert_not_called();gemini.assert_not_called()


    def test_retrieved_destination_is_distinguished_from_index_excerpt(self):
        report={**CHECKED,'retrieved_at':'fixture-time','claims':[{'sources':[{'url':'https://8.8.8.8/page'}]}]}
        deadline=time.time()+8
        with patch.object(public_web,'read_public_page',return_value={'success':True,'status':'Checked','claims':[]}) as page:
            result=search.retrieve_search_source(report,'Laptop battery specifications',deadline)
        self.assertEqual(result['retrieval_count'],1);self.assertIsNone(result['confidence'])
        self.assertLessEqual(page.call_args.args[2],deadline)

    def test_blocked_destination_keeps_search_results_without_fake_retrieval(self):
        report={**CHECKED,'claims':[{'sources':[{'url':'https://8.8.8.8/page'}]}],'retrieval_count':0}
        with patch.object(public_web,'read_public_page',return_value={'success':False,'status':'Unavailable'}):
            result=search.retrieve_search_source(report,'specifications',time.time()+5)
        self.assertEqual(result['retrieval_count'],0);self.assertEqual(result['source_retrieval_status'],'unavailable')


    def test_live_relative_tracking_link_is_unwrapped_before_validation(self):
        body=RESULTS.replace('//duckduckgo.com/l/','/l/')
        result=self.fetch_report(body)
        self.assertTrue(result['success'])
        self.assertEqual(result['claims'][0]['sources'][0]['url'],'https://8.8.8.8/laptop')
        self.assertIsNone(search._result_url('/settings'))
