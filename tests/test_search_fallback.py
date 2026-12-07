"""Search fixtures use no external HTTP or DNS and never consume real quota."""
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import evidence_engine as evidence
import provider_manager as providers
from runtime_context import provider_context
from search_settings import web_search_enabled, web_search_status


def grounded():
    sentence = "The official public record states that the policy took effect in September."
    return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": sentence}]},
            "groundingMetadata": {"webSearchQueries": ["official policy effective date"],
                "groundingChunks": [{"web": {"uri": "https://8.8.8.8/record", "title": "<b>Public record</b>"}}],
                "groundingSupports": [{"segment": {"text": sentence}, "groundingChunkIndices": [0]}],
                "searchEntryPoint": {"renderedContent": '<div>Google <a href="https://www.google.com/search?q=policy">Policy</a></div>'}}}]}


class SearchFallbackTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"ELENQ_SERVICE_SETTINGS_PATH": "", "ELENQ_ENABLE_WEB_SEARCH": "true"})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_service_override_enables_without_env_change(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder)/"settings.json"
            settings.write_text('{"web_search_enabled":true}',encoding="utf-8")
            with patch.dict(os.environ, {"ELENQ_SERVICE_SETTINGS_PATH": str(settings), "ELENQ_ENABLE_WEB_SEARCH": "false"}):
                self.assertTrue(web_search_enabled())
                self.assertEqual(os.environ["ELENQ_ENABLE_WEB_SEARCH"], "false")
                settings.write_text('{"web_search_enabled":false}',encoding="utf-8")
                self.assertFalse(web_search_enabled())
                settings.write_text('{bad',encoding="utf-8")
                self.assertFalse(web_search_enabled())

    def test_blank_settings_path_honors_explicit_disabled_env(self):
        with patch.dict(os.environ, {"ELENQ_ENABLE_WEB_SEARCH": "false"}), patch('evidence_engine.call_openrouter_search') as call:
            self.assertFalse(web_search_enabled())
            self.assertEqual(evidence.verify_with_web('question',[],time.time()+10)['status'],'Unavailable')
            call.assert_not_called()

    def test_status_respects_account_credentials(self):
        with provider_context(credentials={}, allow_shared=False):
            status = web_search_status()
            self.assertTrue(status['enabled'])
            self.assertFalse(status['available'])
            self.assertTrue(all(not item['configured'] for item in status['providers']))

    def test_gemini_grounding_is_checked_but_not_numeric_confidence(self):
        result = evidence._parse_gemini_report(grounded(),time.time()+2)
        self.assertEqual(result['status'],'Checked')
        self.assertIsNone(result['confidence'])
        self.assertEqual(result['claims'][0]['status'],'source_linked')
        self.assertEqual(result['claims'][0]['sources'][0]['title'],'Public record')

    def test_grounding_requires_search_support_and_exact_segment(self):
        for field in ('webSearchQueries','groundingChunks','groundingSupports'):
            value = grounded(); value['candidates'][0]['groundingMetadata'][field] = []
            self.assertEqual(evidence._parse_gemini_report(value,time.time()+2)['status'],'Unavailable',field)
        value = grounded(); value['candidates'][0]['groundingMetadata']['groundingSupports'][0]['segment']['text'] = 'A fabricated claim unrelated to the actual response.'
        self.assertEqual(evidence._parse_gemini_report(value,time.time()+2)['status'],'Unavailable')

    def test_truncated_grounding_and_private_sources_are_unavailable(self):
        value = grounded(); value['candidates'][0]['finishReason'] = 'MAX_TOKENS'
        self.assertEqual(evidence._parse_gemini_report(value,time.time()+2)['status'],'Unavailable')
        value = grounded(); value['candidates'][0]['groundingMetadata']['groundingChunks'][0]['web']['uri'] = 'http://127.0.0.1/private'
        self.assertEqual(evidence._parse_gemini_report(value,time.time()+2)['status'],'Unavailable')

    def test_fallback_retains_deadline_and_marks_provider(self):
        deadline = time.time()+14
        with patch('evidence_engine.provider_available',return_value=True), \
             patch('evidence_engine.call_openrouter_search',return_value={'success':False,'error':'Unavailable','error_kind':'daily_quota'}) as first, \
             patch('evidence_engine.call_gemini_search',return_value={'success':True,'data':grounded()}) as fallback:
            result=evidence.verify_with_web('current policy',[],deadline)
        self.assertEqual(result['status'],'Checked'); self.assertTrue(result['fallback_used'])
        self.assertEqual(result['provider'],'gemini')
        self.assertLess(first.call_args.args[1],deadline-4)
        self.assertEqual(fallback.call_args.args[1],deadline)

    def test_usage_denial_stops_fallback(self):
        with patch('evidence_engine.provider_available',return_value=True), \
             patch('evidence_engine.call_openrouter_search',return_value={'success':False,'error':'Budget unavailable','error_kind':'budget'}), \
             patch('evidence_engine.call_gemini_search') as fallback:
            result=evidence.verify_with_web('policy',[],time.time()+10)
        self.assertEqual(result['status'],'Unavailable'); fallback.assert_not_called()

    def test_no_time_means_no_network(self):
        with patch('evidence_engine.call_openrouter_search') as first, patch('evidence_engine.call_gemini_search') as fallback:
            result=evidence.verify_with_web('policy',[],time.time()+0.1)
        self.assertEqual(result['status'],'Unavailable'); first.assert_not_called(); fallback.assert_not_called()

    def test_gemini_request_uses_grounding_without_forced_json(self):
        with patch('provider_manager.provider_available',return_value=True), patch('provider_manager._post_json',return_value={'success':True,'data':grounded()}) as post:
            result=providers.call_gemini_search([{'role':'user','content':'current policy'}],time.time()+10)
        self.assertTrue(result['success'])
        payload=post.call_args.args[3]
        self.assertEqual(payload['tools'],[{'google_search':{}}])
        self.assertNotIn('responseMimeType',payload['generationConfig'])
        self.assertNotIn('model',payload)

    def test_grounding_call_obeys_account_usage_denial(self):
        with provider_context({'gemini':'test-only-key'},'offline',before_call=Mock(side_effect=RuntimeError('denied')),allow_shared=False), patch('provider_manager.requests.post') as post:
            result=providers.call_gemini_search([{'role':'user','content':'question'}],time.time()+10)
        self.assertEqual(result['error_kind'],'accounting_unavailable');post.assert_not_called()

    def test_widget_sanitizer_strips_active_html_links_and_css(self):
        malicious = '<div onclick="alert(1)"><script>secret()</script><style>@import "https://evil.example";</style><a href="javascript:alert(1)">bad</a><a href="https://evil.example">evil</a><img src="http://127.0.0.1/x"><iframe src="https://evil.example">hidden</iframe><a href="https://www.google.com/search?q=test">Google</a></div>'
        clean=evidence.safe_search_widget(malicious)
        for value in ('onclick','alert','secret','@import','evil.example','127.0.0.1','iframe'):
            self.assertNotIn(value,clean)
        self.assertIn('rel="noopener noreferrer"',clean)
        self.assertIn('https://www.google.com/search?q=test',clean)

    def test_widget_and_settings_limits_are_bounded(self):
        self.assertEqual(evidence.safe_search_widget('x'*30001),'')
        with tempfile.TemporaryDirectory() as folder:
            settings=Path(folder)/'settings.json';settings.write_text('x'*17000,encoding='utf-8')
            with patch.dict(os.environ,{'ELENQ_SERVICE_SETTINGS_PATH':str(settings)}):
                self.assertFalse(web_search_enabled())

    def test_expired_link_validation_never_resolves_dns(self):
        with patch('socket.getaddrinfo') as dns:
            self.assertIsNone(evidence.public_source_url('https://example.com',time.time()-1))
        dns.assert_not_called()
