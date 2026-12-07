"""Runtime follow-up and small-model budget regressions, with no network."""
import copy
import unittest
from unittest.mock import patch

import council
import test_council
from agreement_engine import LOCAL_REFERENCE_SCHEMA, validate_analysis
from gatekeeper import classify_query, resolve_evidence_question


class ContextAccelerationTests(unittest.TestCase):
    def test_scores_followup_keeps_match_and_public_source(self):
        history=[{'role':'user','content':'What is the India vs West Indies ODI result today?'},
                 {'role':'assistant','content':'Unverified private model speculation'},
                 {'role':'user','content':'https://m.cricbuzz.com/live-cricket-scores/151532'}]
        resolved=resolve_evidence_question('what are the scores',history)
        self.assertIn('India vs West Indies',resolved)
        self.assertIn('cricbuzz.com',resolved)
        self.assertNotIn('speculation',resolved)
        gate=classify_query('what are the scores',history)
        self.assertTrue(gate['evidence_required']);self.assertEqual(gate['route'],'Direct')

    def test_named_source_and_web_followups_keep_topic(self):
        history=[{'role':'user','content':'What is the match result today?'},
                 {'role':'user','content':'check on cricbuzz'}]
        for question in ('check on cricbuzz','check on the web','check online'):
            self.assertTrue(classify_query(question,history)['evidence_required'])
            self.assertIn('match result',resolve_evidence_question(question,history))

    def test_unrelated_questions_do_not_inherit_web_context(self):
        history=[{'role':'user','content':'Read https://m.cricbuzz.com'}]
        for question in ('Explain recursion','Calculate my exam score','Hello','Define news'):
            self.assertEqual(resolve_evidence_question(question,history),question)
            self.assertFalse(classify_query(question,history)['evidence_required'])

    def test_context_does_not_cross_latest_subject(self):
        history=[{'role':'user','content':'What are cricket scores today?'},
                 {'role':'user','content':'Tell me about this laptop.'}]
        result=resolve_evidence_question('what about its specs?',history)
        self.assertIn('laptop',result);self.assertNotIn('cricket',result)

    def test_compact_schema_preserves_prior_claim_count_without_global_mutation(self):
        state={'question':'Compare','history':[],'members':test_council.members(),
               'round_number':0,'synthesis_reserve':14}
        with patch.object(council,'_refresh_budget',return_value=50):
            first=council._local_task(state)
            state['latest_analysis']={'claims':[{'id':'C1','claim':'Solar backup reliability'},
                                              {'id':'C2','claim':'Solar battery capacity'}]}
            again=council._local_task(state)
        self.assertEqual(first['analysis_schema']['properties']['claims']['maxItems'],1)
        self.assertEqual(again['analysis_schema']['properties']['claims']['maxItems'],2)
        self.assertEqual(LOCAL_REFERENCE_SCHEMA['properties']['claims']['maxItems'],1)
        self.assertEqual(len(first['positions']),3)
        self.assertEqual(first['max_wait_ms'],20000)

    def test_known_diagnostic_survives_without_inventing_agreement(self):
        state={'members':test_council.members(),'history':[],'question':'Compare',
               'round_number':0,'trail':[],'synthesis_reserve':14,'absolute_deadline':0,
               'challenge_completed':False}
        with patch.object(council,'_refresh_budget',return_value=0):
            self.assertIsNone(council._obtain_analysis(state,None,'context_limit'))
        self.assertIn('context',state['local_analysis_status'])
        self.assertNotIn('agreement',state)

    def test_unknown_client_diagnostic_not_logged_or_reflected(self):
        state={'members':test_council.members(),'history':[],'question':'Compare',
               'round_number':0,'trail':[],'synthesis_reserve':14,'absolute_deadline':0,
               'challenge_completed':False}
        with patch.object(council,'_refresh_budget',return_value=0):
            council._obtain_analysis(state,None,'secret-sentinel-untrusted-client-message')
        self.assertNotIn('secret-sentinel',str(state))

    def test_compact_contract_does_not_relax_placeholder_or_member_validation(self):
        raw=test_council.analysis('same')
        self.assertIsNotNone(validate_analysis(raw,test_council.members()))
        for mutate in (lambda c:c.update(claim='one atomic claim'),lambda c:c['positions'].pop()):
            bad=copy.deepcopy(raw);mutate(bad['claims'][0])
            self.assertIsNone(validate_analysis(bad,test_council.members()))


    def test_sports_fixture_is_lookup_not_comparison_debate(self):
        gate=classify_query('what is the ind vs wi odi match result today',[])
        self.assertEqual(gate['route'],'Direct');self.assertTrue(gate['evidence_required'])
        self.assertEqual(classify_query('Compare India vs West Indies cricket strategies',[])['route'],'Council')


    def test_local_grammar_allows_only_real_quote_ids_for_each_seat(self):
        state={'question':'Compare','history':[],'members':test_council.members(),
               'round_number':0,'synthesis_reserve':14}
        with patch.object(council,'_refresh_budget',return_value=50):
            task=council._local_task(state)
        positions=task['analysis_schema']['properties']['claims']['items']['properties']['positions']
        self.assertEqual(positions['required'],['A','B','C'])
        self.assertFalse(positions['additionalProperties'])
        self.assertTrue(all(value.startswith('A:Q') for value in positions['properties']['A']['enum']))

    def test_category_definition_is_not_a_grounded_difference(self):
        raw=test_council.analysis('mostly_same')
        raw['claims'][0]['what_differs']='different conclusions'
        self.assertIsNone(validate_analysis(raw,test_council.members()))

    def test_compact_server_reference_map_is_expanded_only_for_real_seats(self):
        raw = test_council.analysis('partial')
        raw['claims'][0]['positions'] = {'A':'A:Q1','B':'B:Q1','C':'C:Q1'}
        cleaned = validate_analysis(raw, test_council.members())
        self.assertIsNotNone(cleaned)
        self.assertEqual([p['model'] for p in cleaned['claims'][0]['positions']], ['A','B','C'])

    def test_local_contract_requires_a_claim_attempt(self):
        state={'question':'Compare','history':[],'members':test_council.members(),
               'round_number':0,'synthesis_reserve':14}
        with patch.object(council,'_refresh_budget',return_value=50):
            task=council._local_task(state)
        self.assertEqual(task['analysis_schema']['properties']['claims']['minItems'],1)

    def test_explicit_negation_cannot_be_presented_as_agreement(self):
        seats=test_council.members()
        seats[2]['answer']=test_council.QUOTE.replace('reduce', 'do not reduce').replace('improve', 'do not improve')
        for category in ('same','minor_difference','mostly_same','opposite'):
            raw=test_council.analysis(category)
            raw['claims'][0]['positions'][2].update(position=seats[2]['answer'],source_quote=seats[2]['answer'])
            result=validate_analysis(raw,seats)
            if category == 'opposite':
                self.assertEqual(result['agreement'],10)
            else:
                self.assertIsNone(result)

    def test_distinct_negative_topics_are_not_assumed_contradictory(self):
        from agreement_engine import _opposed_quotes
        self.assertFalse(_opposed_quotes(['Solar batteries improve household backup reliability.',
            'Solar batteries do not improve household capital costs.']))

    def test_same_with_a_stated_difference_is_rejected(self):
        raw=test_council.analysis('same')
        raw['claims'][0]['what_differs']='reduces demand'
        self.assertIsNone(validate_analysis(raw,test_council.members()))
        raw['claims'][0]['what_differs']='No material differences.'
        self.assertEqual(validate_analysis(raw,test_council.members())['agreement'],100)
