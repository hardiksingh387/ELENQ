"""Offline regressions for the observed Gemini outage + Mistral connection failure."""
import json
import os
import time
import unittest
from unittest.mock import Mock, patch

import media_engine as media
import model_registry as registry
import provider_manager as provider
from runtime_context import provider_context
from storage import QuotaExceeded
from test_media import png, gemini
from test_providers import Response


class VisionReserves(unittest.TestCase):
    def setUp(self):
        registry._health.clear()
        provider._scoped_provider_state.clear()
        self.context = provider_context({'gemini': 'fixture-gemini', 'mistral': 'fixture-mistral',
                                         'openrouter': 'fixture-openrouter'},
                                        scope='vision-reserves', allow_shared=False)
        self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.env = patch.dict(os.environ, {'ELENQ_IMAGE_ANALYSIS_MODEL': 'gemini-3.8-flash',
                                          'ELENQ_IMAGE_ANALYSIS_BACKUP_MODEL': 'gemini-3.6-flash'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.catalog = patch.object(registry, '_cache', {'models': [], 'fetched_at': time.time()})
        self.catalog.start(); self.addCleanup(self.catalog.stop)

    def test_observed_two_failures_recover_with_distinct_reserve(self):
        calls = Mock()
        with provider_context({'gemini': 'fixture-gemini', 'mistral': 'fixture-mistral'},
                              scope='vision-reserves', allow_shared=False, before_call=calls), \
             patch.object(media.requests, 'post', side_effect=[Response({}, status=503),
                        media.requests.ConnectionError('private-error'), gemini()]) as post:
            result = media.analyze_image('Describe the chart.', png(), time.time() + 45)
        self.assertTrue(result['complete'])
        self.assertEqual(post.call_count, 3)
        self.assertEqual(result['model'], 'gemini-3.6-flash')
        self.assertEqual([x['status'] for x in result['attempts']], ['transient', 'connection', 'complete'])
        self.assertEqual(calls.call_count, 3)
        self.assertNotIn('private-error', json.dumps(result))

    def test_free_declared_vision_model_is_independent_third_provider(self):
        registry._cache['models'] = [
            {'id': 'fixture/vision:free', 'provider': 'openrouter', 'image_pricing_free': True,
             'input_modalities': ['text', 'image'], 'output_modalities': ['text']},
            {'id': 'fixture/text:free', 'provider': 'openrouter',
             'input_modalities': ['text'], 'output_modalities': ['text']}]
        response = Response({'model': 'fixture/vision:free', 'choices': [
            {'finish_reason': 'stop', 'message': {'content': 'The chart shows rising sales.'}}]})
        with patch.object(media.requests, 'post', side_effect=[Response({}, status=503),
                        media.requests.ConnectionError(), response]) as post:
            result = media.analyze_image('Describe.', png(), time.time() + 45)
        self.assertTrue(result['complete']); self.assertEqual(result['provider'], 'openrouter')
        self.assertEqual(post.call_count, 3)
        self.assertEqual(post.call_args.args[0], provider.OPENROUTER_URL)
        body = post.call_args.kwargs['json']
        self.assertEqual(body['model'], 'fixture/vision:free')
        self.assertTrue(body['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/png;base64,'))
        self.assertLessEqual(body['max_tokens'], 1800)
        self.assertFalse(post.call_args.kwargs['allow_redirects'])

    def test_text_only_catalog_model_is_never_guessed_as_vision(self):
        registry._cache['models'] = [{'id': 'fixture/looks-like-vision:free', 'provider': 'openrouter'}]
        self.assertEqual(registry.cached_vision_models(), [])
        self.assertNotIn('openrouter', [p for p, _ in media._vision_candidates()])

    def test_reserve_capability_stays_available_when_primary_models_cool(self):
        for handle in ('gemini::gemini-3.8-flash', 'mistral::mistral-small-latest'):
            registry.mark_model_failure(handle, {'error_kind': 'transient', 'error_scope': 'model', 'retry_after': 60})
        caps = media.media_capabilities()
        self.assertTrue(caps['analyze']['available'])
        with patch.object(media.requests, 'post', return_value=gemini()) as post:
            result = media.analyze_image('Describe.', png(), time.time() + 45)
        self.assertTrue(result['complete']); self.assertEqual(post.call_count, 1)
        self.assertEqual(result['model'], 'gemini-3.6-flash')

    def test_phase_timeout_does_not_consume_reserve_budget(self):
        ticks = [100.0]
        deadlines = []
        def first(prompt, image, deadline, model):
            deadlines.append(deadline)
            ticks[0] = deadline
            return {'success': False, 'error_kind': 'deadline'}
        def second(provider_name, model, prompt, image, deadline):
            deadlines.append(deadline)
            return {'success': True, 'complete': True, 'provider': provider_name, 'model': model,
                    'answer': 'A blue square.'}
        with patch.object(media.time, 'time', side_effect=lambda: ticks[0]), \
             patch.object(media, '_analyze_gemini', side_effect=first), \
             patch.object(media, '_analyze_compatible', side_effect=second):
            result = media.analyze_image('Describe.', png(), 145)
        self.assertTrue(result['complete'])
        self.assertEqual(deadlines, [115, 130])

    def test_account_denial_and_partial_answers_never_trigger_reserves(self):
        with provider_context({'gemini': 'fixture-gemini', 'mistral': 'fixture-mistral'},
                              scope='vision-reserves', allow_shared=False,
                              before_call=Mock(side_effect=QuotaExceeded('Daily allowance reached.', 'daily_call_limit'))), \
             patch.object(media.requests, 'post') as post:
            result = media.analyze_image('Describe.', png(), time.time() + 45)
        self.assertEqual(result['error_kind'], 'budget'); post.assert_not_called()
        with patch.object(media.requests, 'post', side_effect=[gemini(reason='MAX_TOKENS'), media.requests.Timeout()]) as post:
            result = media.analyze_image('Describe.', png(), time.time() + 45)
        self.assertFalse(result['complete']); self.assertEqual(post.call_count, 2)
        self.assertEqual(len(result['attempts']), 1)

    def test_all_failures_stop_after_three_attempts(self):
        with patch.object(media.requests, 'post', return_value=Response({}, status=503)) as post:
            result = media.analyze_image('Describe.', png(), time.time() + 45)
        self.assertFalse(result['complete'])
        self.assertEqual(post.call_count, 3)
        self.assertEqual(len(result['attempts']), 3)

    def test_gemini_analysis_respects_registered_output_cap(self):
        with patch.dict(provider._model_output_caps, {'gemini::gemini-3.8-flash': 900}), \
             patch.object(media.requests, 'post', return_value=gemini()) as post:
            result = media.analyze_image('Describe.', png(), time.time() + 45)
        self.assertTrue(result['complete'])
        self.assertEqual(post.call_args.kwargs['json']['generationConfig']['maxOutputTokens'], 900)

    def test_catalog_retains_declared_modalities_without_secret_metadata(self):
        payload = {'data': [{'id': 'fixture/vision:free', 'name': 'Fixture Vision',
                            'architecture': {'input_modalities': ['text', 'image'], 'output_modalities': ['text']},
                            'pricing': {'prompt': '0', 'completion': '0'}, 'unrelated_secret': 'do-not-keep'}]}
        with patch.object(registry.requests, 'get', return_value=Response(payload)):
            registry._refresh_free_models(force=True, deadline=time.time() + 5)
        rows = registry.cached_vision_models()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['input_modalities'], ['text', 'image'])
        self.assertNotIn('do-not-keep', json.dumps(rows))

    def test_catalog_excludes_paid_image_inputs_even_with_free_text(self):
        payload = {'data': [{'id': 'fixture/paid-image:free', 'name': 'Fixture',
            'architecture': {'input_modalities': ['text', 'image'], 'output_modalities': ['text']},
            'pricing': {'prompt': '0', 'completion': '0', 'image': '0.01'}}]}
        with patch.object(registry.requests, 'get', return_value=Response(payload)):
            registry._refresh_free_models(force=True, deadline=time.time() + 5)
        self.assertEqual(registry.cached_vision_models(), [])
