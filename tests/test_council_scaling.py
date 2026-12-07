"""Expanded Councils use real orchestration with mocked inference only."""
import copy
import time
import unittest
from unittest.mock import patch

import council
import model_registry as registry
from agreement_engine import ANALYSIS_SCHEMA, validate_analysis
from provider_manager import canonical_model_identity, parse_handle
from request_controller import council_size_for_query, get_policy
from test_council import HANDLES, QUOTE, analysis, response

FIVE = [*HANDLES, "vendor/deepseek:free", "groq::qwen/qwen3.8-27b"]

def seats():
    return [{"member_id": chr(65+i), "model": handle, "provider": parse_handle(handle)[0],
             "answer": QUOTE, "opening_answer": QUOTE, "updates": [], "complete": True}
            for i, handle in enumerate(FIVE)]

class ScalingTests(unittest.TestCase):
    def test_query_policy_has_three_four_and_five_seats(self):
        for target in (80,85,90,95):
            self.assertEqual(council_size_for_query('Compare Python and Java',target),3)
        self.assertEqual(council_size_for_query('Check a current fact',85,True),4)
        self.assertEqual(council_size_for_query('Check a current fact',95,True),5)
        self.assertEqual(council_size_for_query('Compare cost, security and reliability',85),4)
        self.assertEqual(council_size_for_query('Compare cost, security and reliability',90),5)
        self.assertEqual(council_size_for_query('cost security reliability policy climate',80),5)

    def test_catalog_contains_ten_backups_even_without_openrouter(self):
        models=registry.EXTERNAL_MODELS
        self.assertEqual(len(models),15)
        self.assertEqual(len({canonical_model_identity(m['id']) for m in models}),15)
        with patch.object(registry,'refresh_free_models',return_value=models),patch.object(registry,'healthy',return_value=True):
            chosen=registry.select_models('council',20)
        self.assertEqual(len(chosen)-5,10)
        self.assertEqual(len({parse_handle(h)[0] for h in chosen[:5]}),3)
        self.assertIn('groq::qwen/qwen3.8-27b',chosen[:5])

    def test_twenty_model_pool_has_four_providers_and_five_opening_families(self):
        models=registry.EXTERNAL_MODELS+[
            {'id':'vendor/backup-'+str(i)+':free','provider':'openrouter','family':'deepseek','context_length':200000}
            for i in range(20)]
        family={m['id']:m['family'] for m in models}
        with patch.object(registry,'refresh_free_models',return_value=models),patch.object(registry,'healthy',return_value=True):
            chosen=registry.select_models('council',100)
        self.assertEqual(len(chosen),20)
        self.assertEqual(len({canonical_model_identity(h) for h in chosen}),20)
        self.assertEqual(len({parse_handle(h)[0] for h in chosen[:5]}),4)
        self.assertEqual(len({family[h] for h in chosen[:5]}),5)
        self.assertIn('groq::openai/gpt-oss-20b',chosen)
        self.assertGreaterEqual(sum(h.startswith('gemini::') for h in chosen[5:]),3)
        self.assertGreaterEqual(sum(h.startswith('mistral::') for h in chosen[5:]),3)

    def test_unavailable_models_and_duplicate_aliases_are_never_reserves(self):
        models=registry.EXTERNAL_MODELS+[{'id':'openai/gpt-oss-120b:free','provider':'openrouter','family':'gpt-oss'}]
        with patch.object(registry,'refresh_free_models',return_value=models),patch.object(registry,'healthy',side_effect=lambda h:not h.startswith('gemini::')):
            chosen=registry.select_models('council',20,exclude=[HANDLES[0]])
        self.assertFalse(any(h.startswith('gemini::') for h in chosen))
        self.assertNotIn('gpt-oss-120b',{canonical_model_identity(h) for h in chosen})

    def test_every_fifth_position_required_and_grounded(self):
        members=seats()
        self.assertIsNotNone(validate_analysis(analysis('same',members),members))
        raw=analysis('same',members);raw['claims'][0]['positions'].pop()
        self.assertIsNone(validate_analysis(raw,members))
        raw=analysis('same',members);raw['claims'][0]['positions'][4]['source_quote']='one atomic claim'
        self.assertIsNone(validate_analysis(raw,members))
        members[4]['model']=members[0]['model']
        self.assertIsNone(validate_analysis(analysis('same',members),members))
        schema=ANALYSIS_SCHEMA['properties']['claims']['items']['properties']['positions']
        self.assertEqual(schema['maxItems'],5)

    def test_fifth_minority_is_challenged_and_tied_majorities_rotate(self):
        members=seats();clean=validate_analysis(analysis('partial',members),members)
        positions=clean['claims'][0]['positions']
        for p in positions[:4]:p['position']='reliable inexpensive renewable storage'
        positions[4]['position']='costly hazardous equipment'
        pairs=[{m['member_id'] for m in council._active_debaters(members,clean,i)} for i in (1,2,3)]
        self.assertTrue(all('E' in p for p in pairs))
        self.assertEqual(len({tuple(sorted(p)) for p in pairs}),3)

    def test_deep_verify_five_openings_real_debate_and_synthesis(self):
        with patch.object(council,'select_models',return_value=FIVE),patch.object(council,'call_model_chain',side_effect=response) as calls,patch.object(council,'verify_with_web',return_value={'success':False,'status':'Unavailable'}),patch.object(council,'_synthesize',return_value={'success':True,'answer':'Complete five-model synthesis.','actual_model':FIVE[0]}) as synthesis:
            first=council.start_council('Check solar batteries',[],95,time.time()+110,True,'Deep Verify')
            self.assertEqual(first['state']['expected_quorum'],5)
            self.assertEqual(len(first['local_task']['positions']),5)
            second=council.continue_council(first['state'],analysis('same',seats()))
            self.assertEqual([m['model'] for m in second['state']['members']],FIVE)
            final=council.continue_council(second['state'],analysis('same',seats()))
        self.assertEqual(calls.call_count,7)  # Five openings + two targeted rebuttals.
        self.assertEqual(synthesis.call_count,1)
        self.assertEqual(len(synthesis.call_args.args[2]),5)
        self.assertEqual(final['council_analysis']['quorum'],5)
        self.assertEqual(final['council_analysis']['debate_status'],'completed')
        self.assertEqual(final['agreement'],100)
        self.assertEqual(final['evidence_status'],'Unavailable')

    def test_five_member_state_keeps_locked_models_on_debate_failure(self):
        members=seats()
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_debate_member',return_value={'success':False}):
            result=council._run_debate_round(members,'Question',[],None,1,time.time()+10)
        self.assertEqual(result['members'],members)
        self.assertEqual(len(result['turns']),5)
        self.assertEqual(sum(t['status']=='no_response' for t in result['turns']),4)

    def test_recovery_reaches_late_backups_without_replacing_established_seats(self):
        # Ten early failures must not hide the later healthy candidates.
        pool=[FIVE[0]]+['vendor/unavailable-'+str(i)+':free' for i in range(10)]+FIVE[1:]
        old=seats()[:1]
        def opening(seat,*args):
            h=seat['models'][0]
            if h not in FIVE:return {'success':False,'error_kind':'model_rate_limit'}
            return {**copy.deepcopy(seats()[FIVE.index(h)]),'member_id':seat['member_id'],'success':True}
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_independent_member',side_effect=opening) as calls:
            complete,trail=council._fill_opening_quorum('Question',[],old,[{'models':[FIVE[0]]}],pool,5,time.time()+30,max_attempts=15)
        self.assertEqual(len(complete),5)
        self.assertEqual(complete[0],old[0])
        self.assertLessEqual(calls.call_count,15)
        self.assertEqual(len({m['model'] for m in complete}),5)

    def test_six_member_state_is_rejected(self):
        self.assertFalse(council.continue_council({'version':7,'members':[{}]*6,'absolute_deadline':time.time()+10})['success'])

    def test_call_and_time_caps_stay_finite(self):
        for target in (80,85,90,95):
            policy=get_policy(target)
            self.assertLessEqual(policy['opening_reserve_attempts'],15)
            self.assertLessEqual(policy['max_remote_calls'],40)
            self.assertLessEqual(policy['time_budget'],110)
