"""Offline integration coverage for private image tools and public SEO boundaries."""
import base64
import json
import os
import re
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from app import create_app
from entitlements import Entitlement
from product_routes import public_site_url
from runtime_context import before_network_call, effective_credentials
from storage import QuotaExceeded, StoreError
from test_media import png


class ProductApiTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"ELENQ_SERVICE_SETTINGS_PATH": "", "ELENQ_PUBLIC_URL": "", "ELENQ_ENABLE_WEB_SEARCH": "false"})
        self.environment.start(); self.addCleanup(self.environment.stop)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": os.path.join(self.folder.name, "api.sqlite3"),
                               "CREDENTIAL_KEY": Fernet.generate_key().decode()})
        self.client = self.app.test_client()
        self.session = self.client.get('/api/session').get_json()
        self.headers = {'X-ELENQ-CSRF': self.session['csrf_token']}
        self.user_id = self.session['user']['id']
        self.store = self.app.extensions['elenq_store']
        self.assets = self.app.extensions['elenq_media_assets']
        self.plans = self.app.extensions['elenq_entitlements']

    def post(self, action, data):
        return self.client.post('/api/v1/media/' + action, json=data, headers=self.headers)

    def register(self):
        response = self.client.post('/api/auth/register', json={
            'email': 'media@example.com', 'password': 'offline-example-password'}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.session = response.get_json()
        self.headers = {'X-ELENQ-CSRF': self.session['csrf_token']}

    @staticmethod
    def analysis_result():
        return {'success': True, 'complete': True, 'answer': 'The image contains one dark pixel.',
                'provider': 'gemini', 'model': 'mock-vision', 'images': []}

    @staticmethod
    def generated_result():
        return {'success': True, 'complete': True, 'answer': '', 'provider': 'gemini',
                'model': 'mock-image', 'images': [png()]}

    def generated(self, **extra):
        with patch('product_routes.media_engine.generate_image', return_value=self.generated_result()):
            response = self.post('generate', dict(prompt='A small blue planet.', confirmed=True, **extra))
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_generation_checks_storage_before_charged_provider_call(self):
        from storage import StoreError
        with patch.object(self.assets, 'ensure_capacity', side_effect=StoreError('Storage full.')), \
             patch('product_routes.media_engine.generate_image') as adapter:
            response = self.client.post('/api/v1/media/generate', json={'prompt':'A shape.','confirmed':True}, headers=self.headers)
        self.assertEqual(response.status_code,400)
        adapter.assert_not_called()

    def test_analyze_requires_csrf_and_same_origin(self):
        body = {'prompt': 'Describe the image.', 'image': png()}
        with patch('product_routes.media_engine.analyze_image') as adapter:
            response = self.client.post('/api/v1/media/analyze', json=body)
            self.assertEqual(response.status_code, 403)
            response = self.client.post('/api/v1/media/analyze', json=body,
                headers={**self.headers, 'Origin': 'https://attacker.example'})
            self.assertEqual(response.status_code, 403)
        adapter.assert_not_called()

    def test_media_input_types_and_unknown_action_are_rejected(self):
        values = [[], None, {}, {'prompt': []}, {'prompt': True}, {'prompt': ' '},
                  {'prompt': 'x' * 4001}, {'prompt': 'Describe.', 'image': []},
                  {'prompt': 'Describe.', 'image': png(), 'chat_id': []}]
        with patch('product_routes.media_engine.analyze_image') as adapter:
            for body in values:
                with self.subTest(body_type=type(body).__name__):
                    self.assertEqual(self.post('analyze', body).status_code, 400)
            self.assertEqual(self.post('unknown', {'prompt': 'hello'}).status_code, 404)
        adapter.assert_not_called()
        self.assertEqual(self.store.usage(self.user_id)['requests'], 0)

    def test_generation_requires_boolean_explicit_confirmation(self):
        with patch('product_routes.media_engine.generate_image') as adapter:
            for value in (None, False, 'true', 1, [], {}):
                with self.subTest(value=value):
                    self.assertEqual(self.post('generate', {'prompt': 'A landscape.', 'confirmed': value}).status_code, 400)
        adapter.assert_not_called()
        self.assertEqual(self.store.chats(self.user_id), [])

    def test_generated_image_persists_owned_url_not_base64_and_restores(self):
        data = self.generated()
        self.assertEqual(data['route'], 'Image generation')
        self.assertEqual(data['status'], 'complete')
        self.assertEqual(data['evidence_status'], 'Not required')
        self.assertIsNone(data['agreement'])
        self.assertEqual(data['images'][0]['width'], 1)
        image = self.client.get(data['images'][0]['url'])
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.content_type, 'image/png')
        self.assertEqual(image.data, base64.b64decode(png()['data']))
        self.assertEqual(image.headers['Cache-Control'], 'no-store')
        self.assertEqual(image.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('noindex', image.headers['X-Robots-Tag'])
        restored = self.client.get('/api/chats/' + data['chat_id']).get_json()
        self.assertEqual(restored['messages'][-1]['result']['images'], data['images'])
        self.assertNotIn(png()['data'], json.dumps(restored))
        downloaded = self.client.get(data['images'][0]['url'] + '?download=1')
        self.assertIn('attachment;', downloaded.headers['Content-Disposition'])

    def test_image_analysis_only_saves_prompt_and_result(self):
        def analyze(prompt, image, deadline):
            self.assertEqual(image, png())
            self.assertGreater(deadline, time.time())
            self.assertLessEqual(deadline, time.time() + 45)
            before_network_call('gemini', 'mock-vision', 'image_analysis')
            return self.analysis_result()
        with patch('product_routes.media_engine.analyze_image', side_effect=analyze):
            response = self.post('analyze', {'prompt': 'Describe the image.', 'image': png()})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data['route'], 'Image analysis')
        self.assertEqual(self.store.usage(self.user_id), {'requests': 1, 'calls': 1})
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM media_assets').fetchone()[0], 0)
            persisted = [tuple(row) for row in db.execute('SELECT content,result FROM messages')]
        self.assertNotIn(png()['data'], json.dumps(persisted))
        self.assertEqual(len(self.store.history(self.user_id, data['chat_id'])), 2)

    def test_foreign_chat_and_foreign_asset_rejected(self):
        data = self.generated()
        other = self.app.test_client()
        csrf = other.get('/api/session').get_json()['csrf_token']
        self.assertEqual(other.get(data['images'][0]['url']).status_code, 404)
        with patch('product_routes.media_engine.generate_image') as adapter:
            response = other.post('/api/v1/media/generate', json={'prompt': 'A shape.',
                'confirmed': True, 'chat_id': data['chat_id']}, headers={'X-ELENQ-CSRF': csrf})
        self.assertEqual(response.status_code, 400)
        adapter.assert_not_called()

    def test_expired_asset_not_served_and_next_save_removes_it(self):
        data = self.generated()
        asset_id = data['images'][0]['url'].rsplit('/', 1)[1]
        with self.store.db(True) as db:
            db.execute('UPDATE media_assets SET expires=? WHERE id=?', (time.time() - 1, asset_id))
        self.assertEqual(self.client.get(data['images'][0]['url']).status_code, 404)
        self.generated(chat_id=data['chat_id'])
        with self.store.db() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM media_assets WHERE id=?', (asset_id,)).fetchone())

    def test_delete_chat_cascades_private_assets(self):
        data = self.generated()
        response = self.client.delete('/api/chats/' + data['chat_id'], headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(data['images'][0]['url']).status_code, 404)
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM media_assets').fetchone()[0], 0)

    def test_guest_registration_preserves_asset_ownership_and_logout_hides_it(self):
        data = self.generated()
        self.register()
        self.assertEqual(self.session['user']['id'], self.user_id)
        self.assertEqual(self.client.get(data['images'][0]['url']).status_code, 200)
        self.assertEqual(self.client.get('/api/chats/' + data['chat_id']).status_code, 200)
        self.client.post('/api/auth/logout', json={}, headers=self.headers)
        self.assertEqual(self.client.get(data['images'][0]['url']).status_code, 404)

    def test_storage_revalidates_generated_image_and_ownership(self):
        chat = self.store.create_chat(self.user_id)
        image = dict(png(), width=999, height=999)
        saved = self.assets.save(self.user_id, chat, image)
        self.assertEqual((saved['width'], saved['height']), (1, 1))
        with self.assertRaises(StoreError):
            self.assets.save('foreign-account', chat, image)
        with self.assertRaises(ValueError):
            self.assets.save(self.user_id, chat, {'mime_type': 'image/svg+xml', 'data': 'PHN2Zz4='})

    def test_per_account_storage_cap_isolated(self):
        chat = self.store.create_chat(self.user_id)
        with self.store.db(True) as db:
            db.execute('INSERT INTO media_assets VALUES(?,?,?,?,?,?)',
                ('full', chat, 'image/png', bytes(25 * 1024 * 1024), time.time(), time.time() + 60))
        with self.assertRaises(StoreError):
            self.assets.save(self.user_id, chat, png())
        _, other = self.store.new_session()
        other_chat = self.store.create_chat(other['id'])
        self.assertIn('url', self.assets.save(other['id'], other_chat, png()))

    def test_provider_failure_is_truthful_persistent_and_not_retried(self):
        failure = {'success': False, 'complete': False, 'error': 'Image provider unavailable.',
                   'error_kind': 'rate_limit', 'provider': 'gemini', 'model': 'mock-image', 'images': []}
        with patch('product_routes.media_engine.generate_image', return_value=failure) as adapter:
            data = self.post('generate', {'prompt': 'A landscape.', 'confirmed': True}).get_json()
        self.assertEqual(adapter.call_count, 1)
        self.assertEqual(data['status'], 'unavailable')
        self.assertTrue(data['incomplete'])
        self.assertEqual(data['images'], [])
        self.assertEqual(self.store.history(self.user_id, data['chat_id'])[-1]['content'], 'Image provider unavailable.')

    def test_partial_analysis_is_never_marked_complete(self):
        result = dict(self.analysis_result(), success=False, complete=False, answer='The complete visible sentence.')
        with patch('product_routes.media_engine.analyze_image', return_value=result):
            data = self.post('analyze', {'prompt': 'Describe.', 'image': png()}).get_json()
        self.assertTrue(data['incomplete'])
        self.assertEqual(data['status'], 'unavailable')
        self.assertEqual(data['final_answer'], 'The complete visible sentence.')

    def test_unexpected_media_exception_redacted_and_request_released(self):
        with patch('product_routes.media_engine.generate_image', side_effect=RuntimeError('never-log-private-credential')):
            with self.assertLogs(self.app.logger, level='INFO') as logged:
                response = self.post('generate', {'prompt': 'A landscape.', 'confirmed': True})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn('never-log-private-credential', response.get_data(as_text=True) + str(logged.output))
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT status FROM requests').fetchone()[0], 'failed')

    def test_admission_quota_blocks_without_provider_or_empty_chat(self):
        with patch.object(self.store, 'begin_request', side_effect=QuotaExceeded('Daily allowance reached.')), \
             patch('product_routes.media_engine.generate_image') as adapter:
            response = self.post('generate', {'prompt': 'A landscape.', 'confirmed': True})
        self.assertEqual(response.status_code, 429)
        adapter.assert_not_called()
        self.assertEqual(self.store.chats(self.user_id), [])

    def test_generation_uses_exactly_one_counted_call_budget(self):
        def generate(prompt, deadline, *, confirmed):
            self.assertTrue(confirmed)
            before_network_call('gemini', 'mock-image', 'image_generation')
            with self.assertRaises(QuotaExceeded):
                before_network_call('gemini', 'mock-image', 'image_generation')
            return self.generated_result()
        with patch('product_routes.media_engine.generate_image', side_effect=generate):
            response = self.post('generate', {'prompt': 'A landscape.', 'confirmed': True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.store.usage(self.user_id), {'requests': 1, 'calls': 1})

    def test_daily_call_quota_enforced_inside_media_context(self):
        def generate(*args, **kwargs):
            before_network_call('gemini', 'mock-image', 'image_generation')
            self.fail('Quota should block network admission.')
        with patch.object(self.plans, 'for_user', return_value=Entitlement(20, 0)), \
             patch('product_routes.media_engine.generate_image', side_effect=generate):
            response = self.post('generate', {'prompt': 'A landscape.', 'confirmed': True})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.store.usage(self.user_id)['calls'], 0)

    def test_production_login_policy_applies_to_media(self):
        self.app.config['REQUIRE_LOGIN'] = True
        with patch('product_routes.media_engine.generate_image') as adapter:
            response = self.post('generate', {'prompt': 'A landscape.', 'confirmed': True})
        self.assertEqual(response.status_code, 401)
        adapter.assert_not_called()

    def test_media_uses_only_current_account_byok_when_shared_disabled(self):
        self.register()
        key = 'private-media-key-fixture'
        response = self.client.put('/api/settings/providers/gemini', json={'api_key': key}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.app.config['ALLOW_SHARED_PROVIDERS'] = False
        def generate(*args, **kwargs):
            self.assertEqual(effective_credentials({'gemini': 'unrelated-shared-key'}), {'gemini': key})
            before_network_call('gemini', 'mock-image', 'image_generation')
            return self.generated_result()
        with patch('product_routes.media_engine.generate_image', side_effect=generate):
            response = self.post('generate', {'prompt': 'A landscape.', 'confirmed': True})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(key, response.get_data(as_text=True))
        chat = response.get_json()['chat_id']
        self.assertNotIn(key, self.client.get('/api/chats/' + chat).get_data(as_text=True))

    def test_media_body_limit_preserves_smaller_general_api_limit(self):
        with patch('product_routes.media_engine.analyze_image', return_value=self.analysis_result()) as adapter:
            payload = {'prompt': 'Describe.', 'image': png(), 'ignored': 'x' * 300000}
            self.assertEqual(self.post('analyze', payload).status_code, 200)
            self.assertEqual(self.client.post('/ask', json=payload, headers=self.headers).status_code, 413)
            payload['ignored'] = 'x' * (6 * 1024 * 1024)
            self.assertEqual(self.post('analyze', payload).status_code, 413)
        self.assertEqual(adapter.call_count, 1)

    def test_capabilities_are_private_safe_metadata(self):
        with patch('media_engine.provider_enabled', return_value=True), \
             patch('media_engine.provider_available', return_value=True), \
             patch('media_engine.healthy', return_value=True):
            response = self.client.get('/api/v1/capabilities')
        data = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(data['media']['generate']['confirmation_required'])
        self.assertFalse(data['web_search']['enabled'])
        self.assertTrue(data['local_ai']['optional'])
        self.assertFalse(data['seo']['private_chats_indexed'])
        text = response.get_data(as_text=True)
        for forbidden in ('offline-test-key', 'api_key', 'password_hash', 'encrypted_key'):
            self.assertNotIn(forbidden, text)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertIn('noindex', response.headers['X-Robots-Tag'])
        self.assertEqual(self.app.test_client().get('/api/v1/capabilities').status_code, 401)

    def test_local_site_is_noindex_and_public_files_require_no_session(self):
        client = self.app.test_client()
        robots = client.get('/robots.txt')
        self.assertEqual(robots.status_code, 200)
        self.assertIn('Disallow: /\n', robots.get_data(as_text=True))
        self.assertIsNone(client.get_cookie('elenq_session'))
        sitemap = client.get('/sitemap.xml')
        self.assertEqual(sitemap.status_code, 200)
        self.assertNotIn('<loc>', sitemap.get_data(as_text=True))
        self.assertIn('noindex', client.get('/').headers['X-Robots-Tag'])

    def test_public_canonical_robots_sitemap_exclude_chats(self):
        with patch.dict(os.environ, {'ELENQ_PUBLIC_URL': 'https://elenq-demo.com'}):
            robots = self.client.get('/robots.txt').get_data(as_text=True)
            self.assertIn('Sitemap: https://elenq-demo.com/sitemap.xml', robots)
            self.assertIn('Disallow: /api/', robots)
            sitemap = self.client.get('/sitemap.xml').get_data(as_text=True)
            self.assertEqual(sitemap.count('<loc>'), 1)
            self.assertIn('<loc>https://elenq-demo.com/</loc>', sitemap)
            response = self.client.get('/')
            self.assertNotIn('X-Robots-Tag', response.headers)
            self.assertIn('rel="canonical" href="https://elenq-demo.com/"', response.get_data(as_text=True))
            self.register()
            self.assertIn('noindex', self.client.get('/').headers['X-Robots-Tag'])

    def test_seo_structured_data_has_nonce_csp_and_only_public_metadata(self):
        with patch.dict(os.environ, {'ELENQ_PUBLIC_URL': 'https://elenq-demo.com'}):
            response = self.client.get('/')
        html = response.get_data(as_text=True)
        match = re.search(r'<script type="application/ld\+json" nonce="([^"]+)">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        self.assertIn("'nonce-" + match.group(1) + "'", response.headers['Content-Security-Policy'])
        structured = json.loads(match.group(2))
        self.assertEqual(structured['@type'], 'WebApplication')
        self.assertEqual(structured['name'], 'ELENQ')
        self.assertEqual(structured['url'], 'https://elenq-demo.com/')
        self.assertNotIn(self.user_id, json.dumps(structured))
        self.assertNotIn(self.session['csrf_token'], json.dumps(structured))

    def test_untrusted_or_local_public_url_cannot_enable_indexing(self):
        values = ['http://elenq.example', 'https://name:password@elenq.example',
            'https://elenq.example/path', 'https://elenq.example?secret=x',
            'https://elenq.example#hash', 'https://elenq.example:8080',
            'https://localhost', 'https://127.0.0.1', 'https://10.0.0.1',
            'https://169.254.169.254', 'https://app.localhost', 'https://device.local']
        for value in values:
            with self.subTest(value=value), patch.dict(os.environ, {'ELENQ_PUBLIC_URL': value}):
                self.assertEqual(public_site_url(), '')


if __name__ == '__main__':
    unittest.main()
