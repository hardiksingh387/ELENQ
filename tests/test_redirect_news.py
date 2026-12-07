"""Offline routing and per-hop SSRF regressions."""
import ipaddress
import os
import time
import unittest
from unittest.mock import Mock, patch

import evidence_engine as evidence
import public_web as web
from gatekeeper import classify_query
from test_web_vision import PAGE, PUBLIC
import test_evidence


class RedirectNews(unittest.TestCase):
    def test_reported_news_typo_and_online_followup_request_evidence(self):
        for question in ('whats happening in todyas news','News headlines','Any news?','What is in the news?',
                         'try again to find info about that laptop model on web',
                         'Find this laptop online','Browse the internet for laptop specifications'):
            with self.subTest(question=question):
                gate=classify_query(question,[])
                self.assertEqual(gate['route'],'Direct');self.assertTrue(gate['evidence_required'])

    def test_news_writing_definitions_and_unrelated_followups_stay_offline(self):
        for question in ('Define news','Write a fictional news article','Explain news writing','Explain binary search'):
            gate=classify_query(question,[{'role':'user','content':'News headlines'}])
            self.assertFalse(gate['evidence_required'])

    def test_two_public_redirects_are_revalidated_pinned_and_share_deadline(self):
        targets=[('https://8.8.8.8/a',[PUBLIC]),('https://1.1.1.1/b',[ipaddress.ip_address('1.1.1.1')]),('https://1.1.1.1/c',[ipaddress.ip_address('1.1.1.1')])]
        with patch.object(evidence,'public_source_target',side_effect=targets) as validate,patch.object(web,'_fetch',side_effect=[web.PageRedirect('https://1.1.1.1/b'),web.PageRedirect('/c'),(PAGE,'text/html')]) as fetch:
            report=web.read_public_page('https://8.8.8.8/a','battery specs',time.time()+5)
        self.assertTrue(report['success']);self.assertEqual(report['redirect_count'],2)
        self.assertEqual(validate.call_count,3)
        self.assertEqual(len({call.args[2] for call in fetch.call_args_list}),1)
        self.assertEqual(report['claims'][0]['sources'][0]['url'],'https://1.1.1.1/c')

    def test_private_credential_and_https_downgrade_redirects_are_not_fetched(self):
        for target in ('https://127.0.0.1/private','https://169.254.169.254/','https://user:secret@8.8.8.8/','http://8.8.8.8/insecure'):
            with self.subTest(target=target),patch.object(web,'_fetch',side_effect=web.PageRedirect(target)) as fetch:
                report=web.read_public_page('https://8.8.8.8','read',time.time()+5)
            self.assertFalse(report['success']);self.assertEqual(report['error_kind'],'unsafe_url');self.assertEqual(fetch.call_count,1)

    def test_redirect_loops_and_long_chains_are_bounded(self):
        with patch.object(web,'_fetch',side_effect=web.PageRedirect('/start')) as fetch:
            self.assertFalse(web.read_public_page('https://8.8.8.8/start','read',time.time()+5)['success'])
        self.assertEqual(fetch.call_count,1)
        with patch.object(web,'_fetch',side_effect=[web.PageRedirect('/b'),web.PageRedirect('/c'),web.PageRedirect('/d')]) as fetch:
            self.assertFalse(web.read_public_page('https://8.8.8.8/a','read',time.time()+5)['success'])
        self.assertEqual(fetch.call_count,3)

    def test_http_block_has_accurate_error_then_search_can_recover(self):
        data=test_evidence.EvidenceTests().report()
        with patch.dict(os.environ,ELENQ_ENABLE_WEB_SEARCH='true'),patch.object(web,'_fetch',side_effect=web.PageHTTPError(403)),patch.object(evidence,'call_openrouter_search',return_value={'success':True,'data':data}) as search:
            result=evidence.verify_with_web('Specs https://8.8.8.8/laptop',[],time.time()+10)
        self.assertEqual(result['status'],'Checked');self.assertTrue(result['fallback_used'])
        self.assertIn('HTTP 403',result['page_retrieval_error']);search.assert_called_once()

    def test_unsafe_redirects_never_escape_to_remote_search(self):
        with patch.dict(os.environ,ELENQ_ENABLE_WEB_SEARCH='true'),patch.object(web,'_fetch',side_effect=web.PageRedirect('https://127.0.0.1/secret')),patch.object(evidence,'call_openrouter_search') as remote:
            result=evidence.verify_with_web('Read https://8.8.8.8',[],time.time()+10)
        self.assertEqual(result['status'],'Unavailable');remote.assert_not_called()

    def test_redirect_response_body_is_never_read(self):
        response=Mock(status=301);response.getheader.return_value='https://1.1.1.1/final'
        connection=Mock();connection.getresponse.return_value=response
        with patch.object(web.socket,'socket'),patch.object(web.http.client,'HTTPConnection',return_value=connection),self.assertRaises(web.PageRedirect):
            web._fetch('http://8.8.8.8',[PUBLIC],time.time()+3)
        response.read1.assert_not_called();connection.close.assert_called_once()

    def test_local_budget_gives_inference_time_without_using_final_reserve(self):
        import council
        state={'question':'Compare','history':[],'members':[],'round_number':0,'synthesis_reserve':14}
        with patch.object(council,'_analysis_payload',return_value={'positions':[]}),patch.object(council,'_refresh_budget',return_value=50):
            self.assertEqual(council._local_task(state)['max_wait_ms'],20000)
        with patch.object(council,'_analysis_payload',return_value={'positions':[]}),patch.object(council,'_refresh_budget',return_value=29):
            self.assertEqual(council._local_task(state)['max_wait_ms'],1000)
