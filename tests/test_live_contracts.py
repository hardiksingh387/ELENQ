"""Offline regressions for the September live query failures."""
import copy,json,time,unittest
from unittest.mock import patch
import council
import agreement_engine as agreement
import provider_manager as provider
from gatekeeper import classify_query
from test_council import members,analysis,HANDLES,QUOTE
from test_providers import completion,Response

def references(seats=None):
    seats=members() if seats is None else seats
    raw=analysis('mostly_same',seats)
    for p,m in zip(raw['claims'][0]['positions'],seats):
        p.clear();p.update(model=m['member_id'],quote_id=agreement.member_quotes(m)[0]['id'])
    return raw

class LiveContracts(unittest.TestCase):
    def test_exact_query_routes_to_current_political_evidence_not_endorsement(self):
        q='who is the most powerful leader diplomatically currently all over world'
        for route in ('Council','Deep Verify'):
            result=classify_query(q,[],route)
            self.assertEqual(result['route'],'Deep Verify')
            self.assertEqual(result['task_type'],'political')
            self.assertTrue(result['evidence_required'])
            self.assertIsNone(result['neutrality_response'])

    def test_server_references_resolve_only_actual_member_spans(self):
        result=agreement.validate_analysis(references(),members())
        self.assertEqual(result['agreement'],85)
        self.assertTrue(all(p['source_quote']==QUOTE for p in result['claims'][0]['positions']))
        for invalid in ('B:Q1','A:Q999',{},None):
            raw=references();raw['claims'][0]['positions'][0]['quote_id']=invalid
            self.assertIsNone(agreement.validate_analysis(raw,members()))

    def test_references_cannot_ground_placeholders_unrelated_titles_or_omit_member(self):
        for title in ('one atomic claim','short summary','Astronauts grow oranges on Venus'):
            raw=references();raw['claims'][0]['claim']=title
            self.assertIsNone(agreement.validate_analysis(raw,members()))
        raw=references();raw['claims'][0]['positions'].pop()
        self.assertIsNone(agreement.validate_analysis(raw,members()))

    def test_spans_are_contiguous_bounded_and_keep_later_amendments(self):
        m=members()[0];m['answer']=('Solar battery storage helps households. '*40)+'\nLater public amendment: battery storage has limited reliability.'
        quotes=agreement.member_quotes(m)
        self.assertTrue(all(q['text'] in m['answer'] and 12<=len(q['text'])<=480 for q in quotes))
        self.assertIn('limited reliability',quotes[-1]['text'])
        self.assertEqual(quotes,agreement.member_quotes(m))

    def test_invalid_analyzer_result_tries_next_candidate_with_json_mode(self):
        results=[{'success':True,'answer':'{"claims":[]}','actual_model':HANDLES[0]},
                 {'success':True,'answer':json.dumps(references()),'actual_model':HANDLES[1]}]
        with patch.object(council,'select_models',return_value=HANDLES),patch.object(council,'call_model_chain',side_effect=results) as call:
            result=council._remote_analyze('Solar batteries?',[],members(),time.time()+10)
        self.assertTrue(result['success']);self.assertEqual(call.call_count,2)
        self.assertTrue(all(c.kwargs['json_mode'] for c in call.call_args_list))
        payload=json.loads(call.call_args.args[1][1]['content'])
        self.assertNotIn('answer',payload['positions'][0]);self.assertIn('quotes',payload['positions'][0])
        self.assertTrue(all('model' not in member for member in payload['positions']))
        self.assertIn('member_id',payload['positions'][0])

    def test_remote_analyzer_never_accepts_truncated_structured_json(self):
        with patch.object(council,'select_models',return_value=HANDLES[:1]),patch.object(council,'call_model_chain',return_value={'success':True,'answer':json.dumps(references()),'finish_reason':'MAX_TOKENS'}):
            result=council._remote_analyze('Question',[],members(),time.time()+10)
        self.assertFalse(result['success'])

    def test_alternate_established_member_can_complete_failed_challenge(self):
        seats=members()
        def debate(m,*a):
            if m['member_id']!='C':return {'success':False,'error_kind':'model_rate_limit'}
            return {'success':True,'public_statement':'Capacity limits the proposed backup.', 'claim_responses':[]}
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_debate_member',side_effect=debate):
            result=council._run_debate_round(seats,'Question',[],None,1,time.time()+10)
        self.assertEqual(result['responded'],1)
        self.assertEqual([m['model'] for m in result['members']],HANDLES)
        self.assertEqual(result['turns'][2]['status'],'responded')
        self.assertIn('model_rate_limit',result['turns'][0]['public_statement'])

    def test_unavailable_best_state_does_not_claim_validated_snapshot(self):
        with patch.object(council,'select_models',return_value=HANDLES),patch.object(council,'_parallel_initial',return_value=members()):
            state=council.start_council('Question',[],85,time.time()+60)['state']
        state['round_number']=1
        self.assertFalse(council._finalize_state(state,False)['council_analysis']['final_state_from_best'])

    def test_json_transport_and_gemini_thinking_budget(self):
        cases=[('groq::openai/gpt-oss-20b','groq',None),('mistral::ministral-14b-2512','mistral',None),('vendor/mock:free','openrouter',None),('gemini::gemini-3.6-flash','gemini','minimal'),('gemini::gemini-3.8-flash','gemini','low')]
        with patch.object(provider,'provider_available',return_value=True):
            for handle,kind,level in cases:
                payload=({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':'{"claims":[]}'}]}}]} if kind=='gemini' else {'choices':[{'finish_reason':'stop','message':{'content':'{"claims":[]}'}}]})
                with self.subTest(handle=handle),patch.object(provider.requests,'post',return_value=Response(payload)) as post:
                    result=provider.call_provider_model(handle,[{'role':'user','content':'Return JSON'}],time.time()+10,json_mode=True)
                self.assertTrue(result['success'])
                body=post.call_args.kwargs['json']
                if kind=='gemini':
                    self.assertEqual(body['generationConfig']['responseMimeType'],'application/json')
                    self.assertEqual(body['generationConfig']['thinkingConfig']['thinkingLevel'],level)
                else:self.assertEqual(body['response_format'],{'type':'json_object'})

    def test_no_claim_map_still_assigns_concrete_peer_challenge(self):
        seats=members()
        def answer(models,messages,deadline,**kw):
            payload=json.loads(messages[-1]['content'])
            self.assertEqual(payload['claims_to_challenge'][0]['id'],'GENERAL')
            self.assertEqual(payload['assigned_peer'],'B')
            self.assertIn('empty claim_responses',messages[0]['content'])
            self.assertTrue(kw['json_mode'])
            return {'success':True,'actual_model':models[0],'answer':json.dumps({'public_statement':'Member B overlooks battery capacity.',
                'claim_responses':[{'claim_id':'GENERAL','addresses_model':'B','changed':False,'response':'Backup duration requires a capacity estimate.',
                    'new_position':QUOTE,'change_reason':''}]})}
        with patch.object(council,'call_model_chain',side_effect=answer):
            self.assertTrue(council._debate_member(seats[0],seats,'Question',[],None,1,time.time()+10)['success'])

    def test_empty_rebuttal_is_never_counted_as_debate(self):
        with patch.object(council,'call_model_chain',return_value={'success':True,'actual_model':HANDLES[0],
            'answer':'{"public_statement":"No disputed claims were provided.","claim_responses":[]}'}):
            result=council._debate_member(members()[0],members(),'Question',[],None,1,time.time()+10)
        self.assertFalse(result['success']);self.assertEqual(result['error_kind'],'invalid_debate_json')

    def test_general_dissent_is_not_erased_by_later_unanimous_mapping(self):
        with patch.object(council,'select_models',return_value=HANDLES),patch.object(council,'_parallel_initial',return_value=members()):
            state=council.start_council('Question',[],85,time.time()+60)['state']
        state['round_number']=1;state['challenge_completed']=True
        state['timeline']=[{'round':1,'turns':[{'member_id':'A','status':'responded','public_statement':'Current evidence is missing.',
            'claim_responses':[{'claim_id':'GENERAL','addresses_model':'B','response':'The superiority claim has no source.',
                'new_position':'Current diplomatic influence is unverified.','changed':True,'change_reason':'No sources.'}]}]}]
        council._apply_analysis(state,agreement.validate_analysis(analysis('same'),members()))
        with patch.object(council,'_synthesize',return_value={'success':True,'answer':'Complete answer.'}) as synth:
            final=council._finalize_state(state)
        self.assertEqual(final['agreement'],100)  # Classified claims only; no invented penalty.
        self.assertEqual(len(final['council_analysis']['unmapped_challenges']),1)
        self.assertFalse(final['council_analysis']['target_reached'])
        self.assertTrue(final['degraded'])
        self.assertEqual(len(synth.call_args.args[-1]),1)  # Same-round challenge also reaches synthesis.

    def test_short_quote_label_resolves_exact_span_without_accepting_unknown_ids(self):
        raw=references();raw['claims'][0]['positions'][2]['quote_id']='C:1'
        self.assertIsNotNone(agreement.validate_analysis(raw,members()))
        raw['claims'][0]['positions'][2]['quote_id']='C:999'
        self.assertIsNone(agreement.validate_analysis(raw,members()))

    def test_round_prefix_does_not_break_grounded_latest_amendment(self):
        seats=members();prior=agreement.validate_analysis(analysis(),seats)['claims']
        seats[0]['active_claim_positions']={'C1':'Insufficient evidence to support that conclusion.'}
        seats[0]['answer']+='\n\nPublic amendments (later updates supersede earlier stances):\nRound 1 C1: '+seats[0]['active_claim_positions']['C1']
        quote=next(q for q in agreement.member_quotes(seats[0]) if q['current_claim_ids']==['C1'])
        self.assertEqual(quote['text'],seats[0]['active_claim_positions']['C1'])
        raw=references(seats);raw['claims'][0]['positions'][0]['quote_id']=quote['id']
        self.assertIsNotNone(agreement.validate_analysis(raw,seats,prior))
        raw['claims'][0]['positions'][0]['quote_id']='A:Q1'
        self.assertIsNone(agreement.validate_analysis(raw,seats,prior))

    def test_reference_relevance_accepts_adverb_without_accepting_unrelated_content(self):
        seats=members()
        for seat in seats:
            seat['answer']='No single leader is the most powerful diplomatically worldwide.'
        seats[-1]['answer']='Diplomatic influence depends on alliance networks and economic leverage.'
        raw=references(seats)
        raw['claims'][0]['claim']='No single leader is the most powerful diplomatically worldwide.'
        self.assertIsNotNone(agreement.validate_analysis(raw,seats))
        seats[-1]['answer']='Battery capacity limits household backup duration.'
        self.assertIsNone(agreement.validate_analysis(raw,seats))

    def test_one_failed_challenger_is_recovered_by_another_locked_member(self):
        seats=members()
        def debate(member,*args):
            if member['member_id']=='B':return {'success':False,'error_kind':'transient'}
            return {'success':True,'public_statement':'Capacity needs evidence.','claim_responses':[]}
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_debate_member',side_effect=debate) as call:
            result=council._run_debate_round(seats,'Question',[],None,1,time.time()+10)
        self.assertEqual(result['responded'],2)
        self.assertEqual(call.call_count,3)
        self.assertEqual([m['model'] for m in result['members']],HANDLES)

    def test_current_quotes_are_first_without_changing_server_reference_ids(self):
        seats=members();seats[0]['active_claim_positions']={'C1':'Capacity requires more evidence.'}
        seats[0]['answer']+='\nRound 1 C1: Capacity requires more evidence.'
        before=agreement.member_quotes(seats[0])
        payload=council._analysis_payload('Question',[],seats)
        self.assertEqual(payload['positions'][0]['quotes'][0]['current_claim_ids'],['C1'])
        self.assertEqual({q['id']:q['text'] for q in before},
                         {q['id']:q['text'] for q in payload['positions'][0]['quotes']})

    def test_slow_catalog_does_not_consume_opening_budget_or_spawn_duplicates(self):
        import model_registry as registry
        import threading
        from concurrent.futures import TimeoutError
        started=threading.Event();release=threading.Event()
        def fetch(*args):
            started.set();release.wait(4)
        saved=registry._catalog_future
        registry._catalog_future=None
        try:
            with patch.dict(registry._cache,{'fetched_at':0,'attempted_at':0}), \
                 patch.object(registry,'provider_available',return_value=True), \
                 patch.object(registry,'_refresh_free_models',side_effect=fetch) as get:
                before=time.monotonic()
                catalog=registry.refresh_free_models(deadline=time.time()+1.05)
                self.assertLess(time.monotonic()-before,1.3)
                self.assertTrue(started.is_set())
                self.assertTrue(any(m['provider']=='groq' for m in catalog))
                registry.refresh_free_models(deadline=time.time()+1.01)
                self.assertEqual(get.call_count,1)
        finally:
            release.set()
            if registry._catalog_future:registry._catalog_future.result(timeout=2)
            registry._catalog_future=saved
