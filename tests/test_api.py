import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet
from app import create_app
from storage import StoreError, QuotaExceeded

class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING":True,"DATABASE":os.path.join(self.tmp.name,"db.sqlite3"),"CREDENTIAL_KEY":Fernet.generate_key().decode()})
        self.client = self.app.test_client()
        self.session = self.client.get('/api/session').get_json()
        self.headers = {'X-ELENQ-CSRF':self.session['csrf_token']}
        self.store = self.app.extensions['elenq_store']
    def tearDown(self):
        self.tmp.cleanup()
    def post(self,path,data):
        return self.client.post(path,json=data,headers=self.headers)
    def signup(self):
        response=self.post('/api/auth/register',{'email':'student@example.com','password':'a-long-test-password'})
        self.assertEqual(response.status_code,200)
        self.session=response.get_json(); self.headers={'X-ELENQ-CSRF':self.session['csrf_token']}
    def test_direct_one_model_and_persistent_history(self):
        with patch('app.ask_model',return_value={'success':True,'answer':'Two plus two equals four.','actual_model':'groq::test'}) as model:
            response=self.post('/ask',{'question':'What is 2+2?','route_override':'Direct'})
            self.assertEqual(response.status_code,200); data=response.get_json()
            self.assertEqual(model.call_count,1)
            self.assertEqual(data['evidence_status'],'Not required')
            chat=self.client.get('/api/chats/'+data['chat_id']).get_json()
            self.assertEqual(len(chat['messages']),2)
            self.assertEqual(chat['messages'][1]['content'],data['final_answer'])
            second=self.post('/ask',{'question':'why','chat_id':data['chat_id'],'history':[{'role':'user','content':'tampered'}]})
            self.assertEqual(second.status_code,200)
            self.assertNotIn('tampered',str(model.call_args))
    def test_csrf_and_host_rejected(self):
        self.assertEqual(self.client.post('/ask',json={'question':'hi'}).status_code,403)
        self.assertEqual(self.client.get('/',headers={'Host':'evil.example'}).status_code,400)
        self.assertEqual(self.client.post('/ask',json={'question':'hi'},headers={**self.headers,'Origin':'https://evil.example'}).status_code,403)
    def test_types_and_body_limits(self):
        for data in ([],None,{'question':{}},{'question':'x','agreement_target':True},{'question':'x','history':'no'},{'question':'x','route_override':[]}):
            self.assertEqual(self.post('/ask',data).status_code,400)
        response=self.client.post('/ask',data='x'*300000,content_type='application/json',headers=self.headers)
        self.assertEqual(response.status_code,413)
    def test_tampered_and_replayed_state(self):
        self.assertEqual(self.post('/council/continue',{'council_state':{'members':[]}}).status_code,400)
        state={'route':'Council','agreement_target':85,'started_at':time.time(),'gatekeeper':{},'outer_trail':[],'evidence_required':False}
        with patch('app.start_council',return_value={'success':True,'pending':True,'state':state,'local_task':{}}):
            first=self.post('/ask',{'question':'compare C and Python','route_override':'Council'}).get_json()
        self.assertNotIn('council_state',first)
        other=self.app.test_client(); other_csrf=other.get('/api/session').get_json()['csrf_token']
        self.assertEqual(other.post('/council/continue',json={'council_token':first['council_token']},headers={'X-ELENQ-CSRF':other_csrf}).status_code,400)
        with patch('app.continue_council',return_value={'success':True,'pending':False,'answer':'Complete.'}) as advance:
            final=self.post('/council/continue',{'council_token':first['council_token']})
            self.assertEqual(final.status_code,200)
            self.assertEqual(self.post('/council/continue',{'council_token':first['council_token']}).status_code,400)
            self.assertEqual(advance.call_count,1)
    def test_accounts_migrate_guest_and_revoke_session(self):
        imported=self.post('/api/chats/import',{'history':[{'role':'user','content':'Keep my chat'}]}).get_json()
        old_cookie=self.client.get_cookie('elenq_session').value
        self.signup()
        self.assertEqual(self.client.get('/api/chats/'+imported['chat_id']).status_code,200)
        self.assertIsNone(self.store.session(old_cookie))
        self.assertNotIn('password_hash',json.dumps(self.session))
        logout=self.post('/api/auth/logout',{}).get_json(); self.headers={'X-ELENQ-CSRF':logout['csrf_token']}
        self.assertEqual(self.client.get('/api/chats/'+imported['chat_id']).status_code,400)
        login=self.post('/api/auth/login',{'email':'student@example.com','password':'a-long-test-password'})
        self.assertEqual(login.status_code,200)
    def test_byok_encrypted_never_returned(self):
        self.signup(); key='test-private-credential-no-real-key'
        put=self.client.put('/api/settings/providers/groq',json={'api_key':key},headers=self.headers)
        self.assertEqual(put.status_code,200)
        self.assertNotIn(key,json.dumps(self.client.get('/api/settings/providers').get_json()))
        raw=self.store.encrypted_connections(self.session['user']['id'])
        self.assertNotIn(key,raw['groq'])
        self.assertEqual(self.app.extensions['elenq_vault'].decrypt_all(raw)['groq'],key)
    def test_api_token_auth_revoke_and_user_isolation(self):
        self.signup(); result=self.post('/api/settings/tokens',{'label':'phone'}).get_json()
        token=result['token']; other=self.app.test_client()
        auth={'Authorization':'Bearer '+token}
        self.assertEqual(other.get('/api/v1/session',headers=auth).status_code,200)
        with patch('app.ask_model',return_value={'success':True,'answer':'Complete.'}):
            self.assertEqual(other.post('/api/v1/ask',json={'question':'hello'},headers=auth).status_code,200)
        self.client.delete('/api/settings/tokens/'+result['id'],headers=self.headers)
        self.assertEqual(other.get('/api/v1/session',headers=auth).status_code,401)
    def test_usage_call_allowance_enforced_atomically(self):
        user=self.session['user']; entitlement=self.app.extensions['elenq_entitlements'].for_user(user)
        chat=self.store.create_chat(user['id'])
        request_id=self.store.begin_request(user['id'],chat,'test',time.time()+60,entitlement,1)
        self.store.count_call(request_id,user['id'],entitlement.calls_per_day)
        with self.assertRaises(QuotaExceeded):
            self.store.count_call(request_id,user['id'],entitlement.calls_per_day)
        self.assertEqual(self.store.usage(user['id'])['calls'],1)
    def test_political_boundary_no_remote_call(self):
        with patch('app.ask_model') as remote:
            response=self.post('/ask',{'question':'Who is the best politician?','route_override':'Direct'}).get_json()
            self.assertIn('does not endorse',response['final_answer'])
            remote.assert_not_called()
    def test_health_headers_no_secrets(self):
        response=self.client.get('/')
        self.assertIn("object-src 'none'",response.headers['Content-Security-Policy'])
        self.assertEqual(response.headers['X-Content-Type-Options'],'nosniff')
        self.assertNotIn('offline-test-key',response.get_data(as_text=True))
        self.assertEqual(self.client.get('/health').status_code,200)
    def test_safe_error_no_exception_details(self):
        with patch('app.ask_model',side_effect=RuntimeError('private-key-never-emit')):
            response=self.post('/ask',{'question':'test'})
            self.assertEqual(response.status_code,500)
            self.assertNotIn('private-key-never-emit',response.get_data(as_text=True))

    def test_review_is_wired_and_partial_is_labelled(self):
        with patch('app.run_review',return_value={'success':True,'answer':'Complete draft.','review_completed':False,'truncated':True}):
            data=self.post('/api/v1/ask',{'question':'Explain code review','route_override':'Review'}).get_json()
            self.assertEqual(data['route'],'Review')
            self.assertTrue(data['incomplete'])
            self.assertEqual(data['status'],'degraded')
            self.assertIn('Review unavailable',str(data['decision_trail']))
    def test_deep_verify_disabled_is_unavailable(self):
        with patch('app.start_council',return_value={'answer':'A complete provisional answer.','success':True}):
            data=self.post('/ask',{'question':'Check a current fact','route_override':'Deep Verify'}).get_json()
            self.assertEqual(data['evidence_status'],'Unavailable')
            self.assertIsNone(data['evidence_confidence'])
    def test_expired_session_and_council_token(self):
        user=self.session['user']; chat=self.store.create_chat(user['id'])
        plan=self.app.extensions['elenq_entitlements'].for_user(user)
        rid=self.store.begin_request(user['id'],chat,'test',time.time()+60,plan,5)
        token=self.store.save_state(rid,user['id'],{'test':True})
        with self.store.db(True) as db:
            db.execute('UPDATE requests SET deadline=? WHERE id=?',(time.time()-100,rid))
        with patch('app.continue_council') as advance:
            self.assertEqual(self.post('/council/continue',{'council_token':token}).status_code,400)
            advance.assert_not_called()
        with self.store.db(True) as db:
            db.execute('UPDATE sessions SET expires=0')
        self.assertEqual(self.post('/ask',{'question':'hello'}).status_code,401)
    def test_history_compression_wired_without_trusting_browser(self):
        from test_compression import history, SUMMARY
        original=history(); chat=self.store.import_history(self.session['user']['id'],original)
        with patch('app.ask_model',return_value={'success':True,'answer':'Complete.'}) as model, patch('app.classify_query',return_value={'route':'Direct','evidence_required':False,'reason':'Stable'}) as gate:
            data=self.post('/ask',{'question':'Explain it','route_override':'Direct','chat_id':chat,'history_summary':SUMMARY}).get_json()
            self.assertIn('Validated local history',str(data['decision_trail']))
            self.assertEqual(gate.call_args.args[1],[{**x,'content':x['content'].strip()} for x in original])
            self.assertIn('Unverified excerpts',model.call_args.args[1][0]['content'])
            self.assertEqual(model.call_args.args[1][-4:],original[-4:])
    def test_ordinary_party_question_is_not_political_refusal(self):
        with patch('app.ask_model',return_value={'success':True,'answer':'Choose a cake.'}) as model:
            data=self.post('/ask',{'question':'What is the best cake for my birthday party?','route_override':'Direct'}).get_json()
            model.assert_called_once(); self.assertEqual(data['final_answer'],'Choose a cake.')

    def test_complete_council_http_lifecycle_and_saved_panels(self):
        from test_council import HANDLES, response, analysis
        with patch('council.select_models',return_value=HANDLES), patch('council.call_model_chain',side_effect=response), patch('council._synthesize',return_value={'success':True,'answer':'Complete synthesis with minority context.','actual_model':HANDLES[0]}):
            first=self.post('/api/v1/ask',{'question':'Solar batteries?','route_override':'Council','agreement_target':85}).get_json()
            self.assertTrue(first['pending_council'])
            second=self.post('/api/v1/council/continue',{'council_token':first['council_token'],'local_analysis':analysis('partial')}).get_json()
            self.assertTrue(second['pending_council'])
            final=self.post('/api/v1/council/continue',{'council_token':second['council_token'],'local_analysis':analysis('mostly_same')}).get_json()
        self.assertFalse(final['pending_council']);self.assertEqual(final['agreement'],85)
        self.assertEqual(final['council_analysis']['quorum'],3)
        stored=self.client.get('/api/chats/'+final['chat_id']).get_json()
        self.assertEqual(stored['messages'][-1]['result']['council_analysis'],final['council_analysis'])
    def test_diagnostics_never_fetches_provider_metadata(self):
        with patch('model_registry.refresh_free_models') as refresh:
            data=self.client.get('/api/diagnostics').get_json()
        self.assertTrue(data['success']);self.assertIsInstance(data['models'],list)
        refresh.assert_not_called()

    def test_production_requires_key_login_and_secure_cookie(self):
        env={'ELENQ_ENV':'production','ELENQ_ALLOW_SHARED_PROVIDERS':'false','ELENQ_CREDENTIAL_KEY':''}
        with patch.dict(os.environ,env):
            with self.assertRaises(RuntimeError):
                create_app({'TESTING':True,'DATABASE':os.path.join(self.tmp.name,'missing-key.sqlite3')})
            production=create_app({'TESTING':True,'DATABASE':os.path.join(self.tmp.name,'production.sqlite3'),'CREDENTIAL_KEY':Fernet.generate_key().decode()})
        self.assertFalse(production.config['ALLOW_SHARED_PROVIDERS'])
        client=production.test_client();response=client.get('/api/session',base_url='https://localhost')
        self.assertIn('Secure;',response.headers['Set-Cookie'])
        self.assertIn('HttpOnly;',response.headers['Set-Cookie'])
        self.assertIn('Strict-Transport-Security',response.headers)
        with patch('app.ask_model') as model:
            denied=client.post('/ask',base_url='https://localhost',json={'question':'Hi'},headers={'X-ELENQ-CSRF':response.get_json()['csrf_token']})
        self.assertEqual(denied.status_code,401);model.assert_not_called()

    def test_failed_council_retry_resolves_original_request_and_context(self):
        original='Explain household solar battery tradeoffs.'
        context=[{'role':'user','content':'My home uses solar panels.'},{'role':'assistant','content':'We can compare storage options.'}]
        failure={'success':False,'answer':'No distinct Council model returned a complete opening answer.'}
        with patch('app.start_council',side_effect=[failure,{'success':True,'answer':'A complete comparison.'}]) as council, patch('app.ask_model') as direct:
            first=self.post('/ask',{'question':original,'history':context,'route_override':'Council','agreement_target':95}).get_json()
            retry=self.post('/ask',{'question':'try again','chat_id':first['chat_id']}).get_json()
        self.assertEqual(retry['route'],'Council');self.assertEqual(retry['agreement_target'],95)
        self.assertEqual(council.call_args.args[0],original)
        self.assertEqual(council.call_args.args[1],context)
        self.assertNotIn(failure['answer'],str(council.call_args))
        self.assertIn('Retrying the original request',str(retry['decision_trail']))
        direct.assert_not_called()
        turns=self.client.get('/api/chats/'+first['chat_id']).get_json()['messages']
        self.assertEqual(turns[-2]['content'],original)

    def test_repeated_failed_followups_keep_original_request(self):
        original='Compare household batteries.'
        failure={'success':False,'answer':'Temporary Council failure.'}
        with patch('app.start_council',side_effect=[failure,failure,{'success':True,'answer':'A complete comparison.'}]) as council:
            first=self.post('/ask',{'question':original,'route_override':'Council'}).get_json()
            self.post('/ask',{'question':'Could you try again?','chat_id':first['chat_id']})
            last=self.post('/ask',{'question':'please continue','chat_id':first['chat_id']}).get_json()
        self.assertEqual(last['route'],'Council')
        self.assertEqual([call.args[0] for call in council.call_args_list],[original]*3)
        self.assertEqual(council.call_args.args[1],[])

    def test_retry_respects_explicit_new_route_and_target(self):
        original='Explain battery storage.'
        with patch('app.start_council',return_value={'success':False,'answer':'Council unavailable.'}):
            first=self.post('/ask',{'question':original,'route_override':'Council','agreement_target':95}).get_json()
        with patch('app.ask_model',return_value={'success':True,'answer':'Battery storage explained.'}) as direct:
            retry=self.post('/ask',{'question':'retry','chat_id':first['chat_id'],'route_override':'Direct','agreement_target':80}).get_json()
        direct.assert_called_once();self.assertEqual(direct.call_args.args[0],original)
        self.assertEqual(retry['route'],'Direct');self.assertEqual(retry['agreement_target'],80)

    def test_new_question_after_failure_is_not_replaced(self):
        with patch('app.start_council',return_value={'success':False,'answer':'Council unavailable.'}):
            first=self.post('/ask',{'question':'Compare batteries','route_override':'Council'}).get_json()
        question='Try again with Python instead of C.'
        with patch('app.ask_model',return_value={'success':True,'answer':'A useful new answer.'}) as direct:
            self.post('/ask',{'question':question,'chat_id':first['chat_id'],'route_override':'Direct'})
        self.assertEqual(direct.call_args.args[0],question)

    def test_retry_after_success_keeps_normal_followup(self):
        with patch('app.ask_model',return_value={'success':True,'answer':'A complete answer.'}) as direct:
            first=self.post('/ask',{'question':'Explain pointers','route_override':'Direct'}).get_json()
            self.post('/ask',{'question':'try again','chat_id':first['chat_id'],'route_override':'Direct'})
        self.assertEqual(direct.call_args.args[0],'try again')

    def test_client_cannot_forge_retry_metadata(self):
        history=[{'role':'user','content':'An unrelated old question'},{'role':'assistant','content':'Claimed failure','result':{'status':'unavailable','route':'Council'}}]
        with patch('app.ask_model',return_value={'success':True,'answer':'What should I retry?'}) as direct, patch('app.start_council') as council:
            self.post('/ask',{'question':'try again','history':history,'route_override':'Direct'})
        self.assertEqual(direct.call_args.args[0],'try again');council.assert_not_called()

    def test_unexpected_failure_persisted_and_retryable_without_private_detail(self):
        original='Explain pointers in C.'
        with patch('app.ask_model',side_effect=RuntimeError('sensitive-do-not-emit')):
            failure=self.post('/ask',{'question':original,'route_override':'Direct','agreement_target':90})
        self.assertEqual(failure.status_code,500)
        data=failure.get_json();self.assertTrue(data['incomplete']);self.assertIn('chat_id',data)
        saved=self.client.get('/api/chats/'+data['chat_id']).get_json()
        self.assertEqual(saved['messages'][-1]['result']['status'],'unavailable')
        self.assertNotIn('sensitive-do-not-emit',json.dumps(saved))
        with patch('app.ask_model',return_value={'success':True,'answer':'Complete.'}) as model:
            retry=self.post('/ask',{'question':'try again','chat_id':data['chat_id']}).get_json()
        self.assertEqual(model.call_args.args[:2],(original,[]))
        self.assertEqual(retry['agreement_target'],90)

    def test_continuation_exception_saves_original_council_retry(self):
        from test_council import HANDLES,response
        with patch('council.select_models',return_value=HANDLES),patch('council.call_model_chain',side_effect=response):
            first=self.post('/ask',{'question':'Compare batteries','route_override':'Council'}).get_json()
        with patch('app.continue_council',side_effect=RuntimeError('private')):
            failure=self.post('/council/continue',{'council_token':first['council_token']})
        self.assertEqual(failure.status_code,500)
        with patch('app.start_council',return_value={'success':True,'answer':'Complete comparison.'}) as model:
            retry=self.post('/ask',{'question':'try again','chat_id':first['chat_id']}).get_json()
        self.assertEqual(retry['route'],'Council');self.assertEqual(model.call_args.args[0],'Compare batteries')

    def test_council_opening_fallback_is_degraded_and_retryable(self):
        from test_council import HANDLES,response
        with patch('council.select_models',return_value=HANDLES[:1]),patch('council.call_model_chain',side_effect=response):
            first=self.post('/ask',{'question':'Battery storage options','route_override':'Council'}).get_json()
        self.assertEqual(first['status'],'degraded');self.assertTrue(first['incomplete'])
        self.assertEqual(first['council_analysis']['quorum'],1)
        with patch('app.start_council',return_value={'success':True,'answer':'Complete.'}) as model:
            self.post('/ask',{'question':'try again','chat_id':first['chat_id']})
        self.assertEqual(model.call_args.args[0],'Battery storage options')

    def test_evidence_status_derived_from_successful_report(self):
        cases=[({'evidence_status':'Checked','evidence_confidence':95},'Unavailable',None),
               ({'evidence_report':{'success':False,'status':'Checked','confidence':95}},'Unavailable',None),
               ({'evidence_report':{'success':True,'status':'Checked','confidence':0}},'Checked',0)]
        for extra,status,confidence in cases:
            with self.subTest(status=status,extra=extra),patch('app.start_council',return_value=dict(success=True,answer='Complete.',**extra)):
                data=self.post('/ask',{'question':'Check a claim','route_override':'Deep Verify'}).get_json()
            self.assertEqual(data['evidence_status'],status);self.assertEqual(data['evidence_confidence'],confidence)
        with patch('app.ask_model',return_value={'success':True,'answer':'Complete.','evidence_status':'Checked','evidence_confidence':95}):
            data=self.post('/ask',{'question':'Explain arrays','route_override':'Direct'}).get_json()
        self.assertEqual(data['evidence_status'],'Not required');self.assertIsNone(data['evidence_confidence'])

    def test_chat_concurrency_and_deletion_guarded_without_charging(self):
        user=self.session['user'];chat=self.store.create_chat(user['id'])
        plan=self.app.extensions['elenq_entitlements'].for_user(user)
        rid=self.store.begin_request(user['id'],chat,'First',time.time()+60,plan,5)
        with patch('app.ask_model') as model:
            denied=self.post('/ask',{'question':'Second','chat_id':chat})
        self.assertEqual(denied.status_code,429);model.assert_not_called()
        self.assertEqual(self.store.usage(user['id'])['requests'],1)
        self.assertEqual(len(self.store.history(user['id'],chat)),1)
        self.assertEqual(self.client.delete('/api/chats/'+chat,headers=self.headers).status_code,400)
        self.store.fail(rid,user['id'])
        self.assertEqual(self.client.delete('/api/chats/'+chat,headers=self.headers).status_code,200)

    def test_quota_rejection_does_not_leave_empty_chat(self):
        with patch.object(self.store,'begin_request',side_effect=QuotaExceeded('Daily allowance reached.')):
            self.assertEqual(self.post('/ask',{'question':'Explain arrays'}).status_code,429)
        self.assertEqual(self.store.chats(self.session['user']['id']),[])

    def test_failure_cannot_overwrite_completed_or_another_users_request(self):
        user=self.session['user'];chat=self.store.create_chat(user['id'])
        plan=self.app.extensions['elenq_entitlements'].for_user(user)
        rid=self.store.begin_request(user['id'],chat,'Original',time.time()+60,plan,5)
        self.assertIsNone(self.store.fail(rid,'another-user',{'final_answer':'forged'}))
        self.store.finish(rid,user['id'],{'final_answer':'Complete.'})
        self.assertIsNone(self.store.fail(rid,user['id'],{'final_answer':'late failure'}))
        self.assertEqual(self.store.history(user['id'],chat)[-1]['content'],'Complete.')


if __name__=='__main__': unittest.main()
