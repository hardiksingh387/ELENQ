import unittest
from gatekeeper import classify_query


class RoutingTests(unittest.TestCase):
    def test_ordinary_questions_do_not_require_web_or_political_refusal(self):
        for question in ('Explain electrons and electric current.', 'What is the best electrical conductor?',
                         'Explain source code.', 'How does a generator deliver power?',
                         'Help me study Python loops.', 'Verify my algebra solution: 2x = 4.',
                         'What does a job candidate need to prepare?', 'Explain the current directory.'):
            with self.subTest(question=question):
                gate=classify_query(question,[])
                self.assertEqual(gate['route'],'Direct');self.assertIsNone(gate['neutrality_response'])
                self.assertFalse(gate['evidence_required'])

    def test_new_topic_does_not_inherit_political_refusal(self):
        history=[{'role':'user','content':'Compare Trump and Harris policies.'},
                 {'role':'assistant','content':'A neutral political comparison.'}]
        gate=classify_query('What is the best sorting algorithm?',history,'Direct')
        self.assertEqual(gate['route'],'Direct');self.assertIsNone(gate['neutrality_response'])
        self.assertFalse(gate['evidence_required'])

    def test_political_followup_retains_neutrality_boundary(self):
        history=[{'role':'user','content':'Compare Trump and Harris policies.'}]
        for question in ('Who is best?', 'Which of them is better?'):
            with self.subTest(question=question):
                self.assertIsNotNone(classify_query(question,history)['neutrality_response'])
        self.assertTrue(classify_query('What about their policies?',history)['evidence_required'])

    def test_current_facts_and_explicit_sources_route_to_evidence(self):
        for question in ('Who is the current president?', 'Find sources for this claim.',
                         'Search the web for this claim.', 'Look up this public report.', 'Check online for source documents.',
                         'Browse the internet for corroboration.', 'Fact-check this report.', 'What is the latest battery research?',
                         'Compare the election candidates.', 'Who will win the election?'):
            with self.subTest(question=question):
                gate=classify_query(question,[],'Direct')
                self.assertTrue(gate['evidence_required'] or gate['neutrality_response'])

    def test_neutral_factual_comparison_does_not_trigger_overall_ranking_refusal(self):
        gate=classify_query('What is the best way to compare Trump and Harris policies neutrally?',[])
        self.assertIsNone(gate['neutrality_response']);self.assertEqual(gate['route'],'Deep Verify')

    def test_manual_routes_work_for_stable_questions(self):
        for route in ('Direct','Review','Council','Deep Verify'):
            self.assertEqual(classify_query('Explain binary search.',[],route)['route'],route)
