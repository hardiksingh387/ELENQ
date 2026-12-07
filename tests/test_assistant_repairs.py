"""Offline regressions for reported quota/routing/local-runtime failures."""
import json
import os
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from cryptography.fernet import Fernet
import ai_models
import council
import local_runtime
import media_engine
import model_registry
from app import create_app
from gatekeeper import classify_query
from runtime_context import provider_context
from storage import QuotaExceeded, utc_day
from test_providers import Response
from test_media import png
from test_council import members, analysis
from agreement_engine import validate_analysis


class AssistantRepairs(unittest.TestCase):
    def test_auto_conversation_and_academic_keywords_are_direct(self):
        for q in ['Hi','How are you today?','Explain statistics.','Explain research methods.',
                  'Help me study Python today.','Make a study plan for this week.',
                  'Analyze this sentence: the sky is blue.','Evaluate 2 + 2.',
                  'Explain my current code.','Explain electric current.','Write a poem today.']:
            with self.subTest(q=q):
                gate=classify_query(q,[])
                self.assertEqual(gate['route'],'Direct');self.assertFalse(gate['evidence_required'])

    def test_auto_current_lookup_uses_search_without_debate(self):
        for q in ['What is the latest RBI repo rate?','What is the weather today?', 'Search the web for the latest Python version.']:
            gate=classify_query(q,[])
            self.assertEqual(gate['route'],'Direct');self.assertTrue(gate['evidence_required'])

    def test_explicit_verification_and_politics_keep_deep_verify(self):
        for q,route in [('Fact-check this public report.','Auto'),('Compare election candidates.','Auto'),
                        ('Who is the current president?','Auto'),('Explain binary search.','Deep Verify')]:
            self.assertEqual(classify_query(q,[],route)['route'],'Deep Verify')

    def test_direct_prefers_catalog_free_before_small_provider_fallback(self):
        choices=model_registry._preferred_ids('direct')
        self.assertTrue(choices[0].endswith(':free'))
        self.assertLess(choices.index('groq::openai/gpt-oss-20b'),choices.index('groq::qwen/qwen3.8-27b'))

    def test_true_quota_failure_is_specific_and_sends_nothing(self):
        with patch.object(media_engine,'healthy',return_value=True), provider_context(before_call=Mock(side_effect=QuotaExceeded('Daily model-call allowance reached. It resets at 00:00 UTC.','daily_call_limit'))), patch('media_engine.requests.post') as post:
            result=media_engine.analyze_image('Describe.',png(),time.time()+10)
        self.assertEqual(result['budget_reason'],'daily_call_limit')
        self.assertIn('00:00 UTC',result['error']);post.assert_not_called()

    def test_remote_failover_keeps_quota_explanation(self):
        failure={'success':False,'error_kind':'budget','error_scope':'request','budget_reason':'daily_call_limit','error':'Daily model-call allowance reached.'}
        with patch('ai_models.provider_available',return_value=True),patch('ai_models.call_provider_model',return_value=failure) as provider:
            result=ai_models.call_model_chain(['groq::openai/gpt-oss-20b'],[],time.time()+10,use_router_fallback=False)
        self.assertEqual(result['answer'],failure['error']);self.assertEqual(provider.call_count,1)

    def test_remote_analyzer_bounds_history_but_preserves_member_spans(self):
        seats=members();raw=analysis('mostly_same',seats)
        with patch('council.select_models',return_value=['groq::openai/gpt-oss-20b']),patch('council.call_model_chain',return_value={'success':True,'answer':json.dumps(raw),'actual_model':'groq::openai/gpt-oss-20b','finish_reason':'stop'}) as call:
            result=council._remote_analyze('Compare.',[{'role':'user','content':'x'*7000}]*12,seats,time.time()+10)
        self.assertTrue(result['success'])
        payload=json.loads(call.call_args.args[1][1]['content'])
        self.assertLessEqual(len(json.dumps(payload['history'])),900)
        self.assertEqual(len(payload['positions']),3)
        self.assertGreaterEqual(call.call_args.kwargs['max_tokens'],500)

    def test_server_analyzer_independent_of_webgpu_and_still_validated(self):
        state={'members':members(),'history':[],'question':'Compare.','round_number':0,
            'absolute_deadline':time.time()+40,'synthesis_reserve':10,'challenge_completed':False,
            'trail':[],'models_used':[],'remote_analysis_count':0,'local_analysis_count':0}
        with patch('local_runtime.configuration',return_value=('http://127.0.0.1:11434','test-model')),patch('local_runtime.complete',return_value={'success':True,'answer':json.dumps(analysis('mostly_same')),'actual_model':'local::test-model','truncated':False}),patch('council._remote_analyze') as remote:
            result=council._obtain_analysis(state,None,'browser unavailable')
        self.assertEqual(result['agreement'],85);remote.assert_not_called()
        self.assertEqual(state['server_analysis_count'],1)

    def test_fake_server_analysis_falls_back_without_score(self):
        state={'members':members(),'history':[],'question':'Compare.','round_number':0,
            'absolute_deadline':time.time()+40,'synthesis_reserve':10,'challenge_completed':False,
            'trail':[],'models_used':[],'remote_analysis_count':0,'local_analysis_count':0}
        raw=analysis();raw['claims'][0]['claim']='one atomic claim'
        with patch('local_runtime.configuration',return_value=('http://127.0.0.1:11434','test-model')),patch('local_runtime.complete',return_value={'success':True,'answer':json.dumps(raw),'actual_model':'local::test-model','truncated':False}),patch('council._remote_analyze',return_value={'success':False}) as remote:
            self.assertIsNone(council._obtain_analysis(state,None,''))
        self.assertEqual(remote.call_count,1)


class LocalRuntime(unittest.TestCase):
    def setUp(self):
        health=patch.dict(local_runtime._health, clear=True)
        health.start();self.addCleanup(health.stop)
        env=patch.dict(os.environ,{'ELENQ_LOCAL_MODEL':'test-model','ELENQ_LOCAL_AI_URL':'http://localhost:11434'})
        env.start();self.addCleanup(env.stop)

    def test_only_operator_loopback_endpoints_and_local_models(self):
        for url in ['https://public.example','http://192.168.1.5:11434','http://user:pass@localhost:11434','http://127.0.0.1:11434/path']:
            with patch.dict(os.environ,{'ELENQ_LOCAL_AI_URL':url}):self.assertFalse(local_runtime.configuration()[0])
        with patch.dict(os.environ,{'ELENQ_LOCAL_MODEL':'model-cloud'}):self.assertFalse(local_runtime.configuration()[1])
        self.assertEqual(local_runtime.configuration()[0],'http://127.0.0.1:11434')

    def test_no_model_means_no_network(self):
        with patch.dict(os.environ,{'ELENQ_LOCAL_MODEL':''}),patch('local_runtime.requests.Session') as session:
            self.assertFalse(local_runtime.complete([],time.time()+2)['success']);session.assert_not_called()

    def test_valid_completion_ignores_thinking_and_disables_proxy_redirects(self):
        session=Mock();session.post.return_value=Response({'model':'test-model','done':True,'done_reason':'stop','message':{'content':'A complete local answer.','thinking':'PRIVATE'}})
        factory=Mock();factory.return_value.__enter__=Mock(return_value=session);factory.return_value.__exit__=Mock(return_value=False)
        with patch('local_runtime.requests.Session',factory):result=local_runtime.complete([],time.time()+4,schema={'type':'object'})
        self.assertTrue(result['success']);self.assertNotIn('PRIVATE',json.dumps(result))
        self.assertFalse(session.trust_env);self.assertFalse(session.post.call_args.kwargs['allow_redirects'])
        self.assertEqual(session.post.call_args.kwargs['json']['format'],{'type':'object'})

    def test_malformed_or_unknown_completion_status_rejected(self):
        for data in [[],{'model':'test-model','done':True,'message':{'content':'text'}},
                     {'model':'different','done':True,'done_reason':'stop','message':{'content':'text'}}]:
            session=Mock();session.post.return_value=Response(data)
            factory=Mock();factory.return_value.__enter__=Mock(return_value=session);factory.return_value.__exit__=Mock(return_value=False)
            with patch('local_runtime.requests.Session',factory):self.assertFalse(local_runtime.complete([],time.time()+4)['success'])

    def test_local_direct_continues_once_and_never_returns_cut_text_complete(self):
        first={'success':True,'answer':'The number is','actual_model':'local::test-model','truncated':True,'finish_reason':'length'}
        final={'success':True,'answer':'is 42.','actual_model':'local::test-model','truncated':False,'finish_reason':'stop'}
        with patch('local_runtime.complete',side_effect=[first,final]) as run:
            answer=local_runtime.answer_direct('Question',[],time.time()+10)
        self.assertTrue(answer['success']);self.assertEqual(run.call_count,2);self.assertEqual(answer['continuation_count'],1)
        with patch('local_runtime.complete',return_value=first) as run:
            self.assertFalse(local_runtime.answer_direct('Question',[],time.time()+10)['success'])
        self.assertEqual(run.call_count,2)


class ActiveRuntime(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.app=create_app({'TESTING':True,'DATABASE':folder.name+'/runtime.sqlite3','CREDENTIAL_KEY':Fernet.generate_key().decode()})
        self.client=self.app.test_client();self.session=self.client.get('/api/session').get_json()
        self.headers={'X-ELENQ-CSRF':self.session['csrf_token']};self.store=self.app.extensions['elenq_store'];self.uid=self.session['user']['id']

    def test_exhausted_image_quota_rejected_before_adapter_or_empty_chat(self):
        with self.store.db(True) as db:db.execute('INSERT INTO usage_daily VALUES(?,?,?,?)',(self.uid,utc_day(),7,120))
        with patch('media_engine.generate_image') as generation:
            response=self.client.post('/api/v1/media/generate',json={'prompt':'A blue sky.','confirmed':True},headers=self.headers)
        self.assertEqual(response.status_code,429);self.assertIn('00:00 UTC',response.get_json()['message']);generation.assert_not_called()
        self.assertEqual(self.store.chats(self.uid),[])

    def test_web_lookup_does_not_start_council_or_extra_synthesis(self):
        report={'success':True,'status':'Checked','summary':'A verified public fact.','claims':[],'provider':'gemini','confidence':None}
        with patch('evidence_engine.verify_with_web',return_value=report),patch('app.start_council') as council_call,patch('app.ask_model') as direct:
            result=self.client.post('/ask',json={'question':'What is the latest RBI repo rate?'},headers=self.headers).get_json()
        self.assertEqual(result['route'],'Direct');self.assertEqual(result['evidence_status'],'Checked')
        self.assertEqual(result['final_answer'],report['summary']);self.assertIsNone(result['agreement'])
        council_call.assert_not_called();direct.assert_not_called()

    def test_direct_can_use_server_runtime_without_provider_quota(self):
        with patch('local_runtime.configuration',return_value=('http://127.0.0.1:11434','test-model')),patch('local_runtime.answer_direct',return_value={'success':True,'answer':'Hello.','actual_model':'local::test-model','provider':'local'}),patch('app.ask_model') as remote:
            result=self.client.post('/ask',json={'question':'Hello'},headers=self.headers).get_json()
        self.assertEqual(result['final_answer'],'Hello.');remote.assert_not_called()
        self.assertEqual(self.store.usage(self.uid)['calls'],0)

    def test_missing_server_runtime_falls_back_to_normal_direct(self):
        with patch('local_runtime.configuration',return_value=('','')),patch('app.ask_model',return_value={'success':True,'answer':'Complete remote answer.'}) as remote:
            result=self.client.post('/ask',json={'question':'Explain statistics.'},headers=self.headers).get_json()
        self.assertEqual(result['route'],'Direct');self.assertEqual(remote.call_count,1)

    def test_public_page_reader_is_wired_with_no_remote_usage(self):
        from test_web_vision import PAGE
        with self.store.db(True) as db:
            db.execute('INSERT INTO usage_daily VALUES(?,?,?,?)',(self.uid,utc_day(),7,120))
        with patch.dict(os.environ,ELENQ_ENABLE_WEB_SEARCH='true'),patch('public_web._fetch',return_value=(PAGE,'text/html')),patch('app.start_council') as council_call,patch('evidence_engine.call_openrouter_search') as remote:
            response=self.client.post('/ask',json={'question':'Read battery specs at https://8.8.8.8/device'},headers=self.headers)
        result=response.get_json()
        self.assertEqual(response.status_code,200);self.assertEqual(result['route'],'Direct')
        self.assertEqual(result['evidence_status'],'Checked');self.assertIsNone(result['evidence_confidence'])
        self.assertIn('5000 mAh',result['final_answer']);self.assertEqual(self.store.usage(self.uid)['calls'],120)
        self.assertEqual(result['models_used'],[])
        council_call.assert_not_called();remote.assert_not_called()

    def test_active_image_api_falls_back_accounts_and_persists(self):
        from test_media import png
        import provider_manager
        model_registry._health.clear()
        provider_manager._scoped_provider_state.clear()
        for state in provider_manager._provider_state.values():
            state.update(blocked_until=0,reason=None,reset_at=0)
        backup=Response({'model':'mistral-small-2506','choices':[{'finish_reason':'stop','message':{'content':'The chart shows rising sales.'}}]})
        with patch('media_engine.requests.post',side_effect=[Response({},status=503),backup]):
            response=self.client.post('/api/v1/media/analyze',json={'prompt':'Explain','image':png()},headers=self.headers)
        result=response.get_json()
        self.assertEqual(response.status_code,200);self.assertEqual(result['status'],'complete')
        self.assertEqual(result['models_used'][0]['provider'],'mistral')
        self.assertEqual(self.store.usage(self.uid)['calls'],2)
        self.assertIn('mistral / mistral-small-latest', ' '.join(result['decision_trail']))
        self.assertIn('rising sales',self.store.history(self.uid,result['chat_id'],4)[-1]['content'])

    def test_reported_news_typo_uses_evidence_in_live_flask_route(self):
        report={'success':True,'status':'Checked','summary':'Current headlines from observed search sources.','claims':[],'provider':'gemini','confidence':None}
        with patch('evidence_engine.verify_with_web',return_value=report) as evidence,patch('app.ask_model') as direct,patch('app.start_council') as debate:
            result=self.client.post('/ask',json={'question':'whats happening in todyas news'},headers=self.headers).get_json()
        self.assertEqual(result['evidence_status'],'Checked');self.assertEqual(result['route'],'Direct')
        self.assertIn('Current headlines',result['final_answer']);evidence.assert_called_once();direct.assert_not_called();debate.assert_not_called()
