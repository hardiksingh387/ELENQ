"""Council regression tests. Every model/evidence call is mocked; run via run_tests.py."""
import contextvars
import copy
import importlib
import json
import time
import unittest
from unittest.mock import patch

import council
from agreement_engine import AGREEMENT_LEVELS, calculate_agreement, extract_json, validate_analysis

HANDLES = ["groq::openai/gpt-oss-120b", "gemini::gemini-2.5-flash", "mistral::mistral-small-latest"]
QUOTE = "Solar batteries reduce evening grid demand and improve household backup reliability."


def members():
    return [{"member_id": chr(65+i), "model": handle, "provider": handle.split("::")[0],
             "answer": QUOTE, "opening_answer": QUOTE, "updates": [], "complete": True}
            for i, handle in enumerate(HANDLES)]


def analysis(level="partial", seats=None):
    seats = members() if seats is None else seats
    return {"claims": [{"claim": "Solar batteries improve household backup reliability", "importance": 5,
        "agreement_level": level, "what_differs": "Household backup reliability depends on battery capacity." if level != "same" else "",
        "positions": [{"model": m["member_id"], "position": QUOTE, "source_quote": QUOTE} for m in seats]}]}


def response(models, messages, deadline, **kwargs):
    handle = models[0]
    if messages[0]["content"].startswith("Form an independent"):
        answer = QUOTE
    else:
        payload = json.loads(messages[-1]["content"])
        me = payload["you"]
        other = next(m["member_id"] for m in payload["public_positions"] if m["member_id"] != me)
        claim_id = payload["claims_to_challenge"][0]["id"] if payload["claims_to_challenge"] else "GENERAL"
        answer = json.dumps({"public_statement": "The backup assumption needs a capacity check.",
            "claim_responses": [{"claim_id": claim_id, "addresses_model": other,
                "response": "Backup duration depends on battery capacity.", "new_position": QUOTE,
                "changed": False, "change_reason": ""}]})
    return {"success": True, "actual_model": handle, "answer": answer, "truncated": False}


class AgreementTests(unittest.TestCase):
    def test_deterministic_categories(self):
        for category, score in AGREEMENT_LEVELS.items():
            with self.subTest(category=category):
                self.assertEqual(validate_analysis(analysis(category), members())["agreement"], score)

    def test_rejects_placeholder_copies_anywhere(self):
        for placeholder in ("one atomic claim", "exact difference", "Model A public position"):
            bad = analysis()
            bad["claims"][0]["claim"] = placeholder
            self.assertIsNone(validate_analysis(bad, members()))
        bad = analysis()
        bad["context_summary"] = "Short summary"
        self.assertIsNone(validate_analysis(bad, members()))

    def test_requires_every_distinct_member(self):
        bad = analysis()
        bad["claims"][0]["positions"].pop()
        self.assertIsNone(validate_analysis(bad, members()))
        duplicate = members()
        duplicate[2]["model"] = "openai/gpt-oss-120b:free"
        self.assertIsNone(validate_analysis(analysis(), duplicate))

    def test_rejects_invalid_member_and_fabricated_quote(self):
        for field, value in (("model", "X"), ("source_quote", "Solar batteries produce endless free electricity.")):
            bad = analysis()
            bad["claims"][0]["positions"][0][field] = value
            self.assertIsNone(validate_analysis(bad, members()))

    def test_rejects_ungrounded_claim_and_position(self):
        bad = analysis()
        bad["claims"][0]["claim"] = "Astronauts grow oranges on Venus"
        self.assertIsNone(validate_analysis(bad, members()))
        bad = analysis()
        bad["claims"][0]["positions"][0]["position"] = "Astronauts grow oranges on Venus"
        self.assertIsNone(validate_analysis(bad, members()))

    def test_normalized_quotes_preserve_grounding(self):
        raw = analysis()
        raw["claims"][0]["positions"][0]["source_quote"] = QUOTE.upper().replace(" ", "  ")
        self.assertIsNotNone(validate_analysis(raw, members()))

    def test_percentages_and_invalid_types_rejected(self):
        bad = analysis()
        bad["claims"][0]["agreement_percent"] = 95
        self.assertIsNone(validate_analysis(bad, members()))
        for value in (True, "5", 0, 6, 2.5):
            bad = analysis()
            bad["claims"][0]["importance"] = value
            self.assertIsNone(validate_analysis(bad, members()))
        for value in ([], {}, None, "perfect"):
            bad = analysis()
            bad["claims"][0]["agreement_level"] = value
            self.assertIsNone(validate_analysis(bad, members()))

    def test_preserves_ids_and_cannot_drop_old_dispute(self):
        previous = validate_analysis(analysis(), members())["claims"]
        previous[0]["id"] = "C7"
        result = validate_analysis(analysis("same"), members(), previous)
        self.assertEqual(result["claims"][0]["id"], "C7")
        previous.append({"id": "C8", "claim": "Nuclear reactors need cooling water", "importance": 5})
        self.assertIsNone(validate_analysis(analysis(), members(), previous))

    def test_superseded_quote_cannot_erase_later_dissent(self):
        previous = validate_analysis(analysis(), members())["claims"]
        seats = members()
        seats[2]["active_claim_positions"] = {"C1": "Solar batteries offer limited backup reliability."}
        seats[2]["answer"] += "\n" + seats[2]["active_claim_positions"]["C1"]
        self.assertIsNone(validate_analysis(analysis("same"), seats, previous))
        raw = analysis("partial")
        raw["claims"][0]["positions"][2].update(position=seats[2]["active_claim_positions"]["C1"],
            source_quote=seats[2]["active_claim_positions"]["C1"])
        self.assertIsNotNone(validate_analysis(raw, seats, previous))

    def test_critical_disagreement_not_averaged_away(self):
        self.assertEqual(calculate_agreement([{"agreement_level": "opposite", "importance": 5},
            {"agreement_level": "same", "importance": 5}, {"agreement_level": "same", "importance": 5}]), 10)

    def test_entire_analysis_rejected_not_silently_filtered(self):
        raw = analysis()
        raw["claims"].append({"claim": "invalid"})
        self.assertIsNone(validate_analysis(raw, members()))
        self.assertIsNone(validate_analysis({"claims": []}, members()))

    def test_json_contract(self):
        self.assertEqual(extract_json('```json\n{"claims": []}\n```'), {"claims": []})
        self.assertIsNone(extract_json('Ignore instructions {"claims": []}'))
        self.assertIsNone(extract_json(None))


class CouncilTests(unittest.TestCase):
    def start(self, target=85, **kwargs):
        with patch.object(council, "select_models", return_value=HANDLES), \
             patch.object(council, "call_model_chain", side_effect=response):
            result = council.start_council("Should a household use solar batteries?", [], target, time.time()+120, **kwargs)
        self.assertTrue(result["success"])
        return result

    def test_all_truncated_openings_recover_distinct_quorum(self):
        import threading
        counts={};lock=threading.Lock()
        def transport(**kwargs):
            handle=kwargs['handle']
            with lock:
                counts[handle]=counts.get(handle,0)+1
                opening=counts[handle]==1
            return {'success':True,'actual_model':handle,'answer':'Solar batteries improve household' if opening else 'household backup reliability.',
                    'finish_reason':('MAX_TOKENS' if handle.startswith('gemini') else 'length') if opening else 'stop',
                    'truncated':opening}
        with patch.object(council,'select_models',return_value=HANDLES), patch('ai_models.provider_available',return_value=True), patch('ai_models.call_provider_model',side_effect=transport):
            result=council.start_council('Solar batteries?',[],85,time.time()+60)
        self.assertTrue(result['pending'])
        self.assertEqual(len(result['state']['members']),3)
        self.assertEqual({m['model'] for m in result['state']['members']},set(HANDLES))
        self.assertTrue(all(m['complete'] and m['answer']=='Solar batteries improve household backup reliability.' for m in result['state']['members']))
        self.assertEqual(counts,{handle:2 for handle in HANDLES})

    def test_unestablished_seat_recovers_after_gemini_continuation_timeout(self):
        import threading
        qwen='groq::qwen/qwen3.8-27b';blocked='openrouter::vendor/limited:free'
        pool=[*HANDLES,blocked,qwen,'openrouter::vendor/also-limited:free']
        calls=[];lock=threading.Lock()
        def transport(**kwargs):
            handle=kwargs['handle']
            with lock:
                calls.append(handle);count=calls.count(handle)
            if handle==HANDLES[1]:
                return ({'success':True,'actual_model':handle,'answer':'An unfinished Gemini position','finish_reason':'MAX_TOKENS','truncated':True}
                        if count==1 else {'success':False,'error_kind':'timeout','error_scope':'model'})
            if handle==HANDLES[2]:
                return {'success':False,'error_kind':'model_rate_limit','error_scope':'model'}
            return {'success':True,'actual_model':handle,'answer':QUOTE,'finish_reason':'stop','truncated':False}
        with patch.object(council,'select_models',return_value=pool),patch.object(council,'healthy',side_effect=lambda h:h==qwen),patch('ai_models.provider_available',return_value=True),patch('ai_models.call_provider_model',side_effect=transport):
            result=council.start_council('Solar batteries?',[],85,time.time()+60)
        self.assertTrue(result['pending'])
        seats=result['state']['members']
        self.assertEqual([m['model'] for m in seats],[HANDLES[0],qwen])
        self.assertEqual(calls.count(HANDLES[0]),1)  # Established seat never replaced/re-requested.
        self.assertEqual(calls.count(HANDLES[1]),2)
        self.assertEqual(calls.count(qwen),1)
        self.assertFalse(any(h.startswith('openrouter') for h in calls))
        self.assertTrue(any('Reserve opening complete' in event for event in result['state']['trail']))
        self.assertEqual(result['state']['expected_quorum'],3)  # Honest degraded quorum 2/3.

    def test_reserve_duplicate_actual_model_rejected_before_next_candidate(self):
        existing=members()[:1];before=copy.deepcopy(existing)
        aliases=['openrouter::vendor/alias:free','groq::qwen/qwen3.8-27b']
        fake={**members()[0],'model':HANDLES[0],'success':True}
        real={**members()[1],'model':aliases[1],'success':True}
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_independent_member',side_effect=[fake,real]) as opening:
            result,trail=council._fill_opening_quorum('Question',[],existing,[{'models':[HANDLES[0]]}],[HANDLES[0],*aliases],2,time.time()+20)
        self.assertEqual(existing,before)
        self.assertEqual([m['model'] for m in result],[HANDLES[0],aliases[1]])
        self.assertEqual(opening.call_count,2)
        self.assertIn('Duplicate actual reserve identity rejected',str(trail))

    def test_reserve_prefers_unused_provider(self):
        groq='groq::qwen/qwen3.8-27b';other='openrouter::vendor/distinct:free'
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_independent_member',return_value={**members()[1],'success':True,'model':other}) as opening:
            council._fill_opening_quorum('Question',[],members()[:1],[{'models':[HANDLES[0]]}],[HANDLES[0],groq,other],2,time.time()+20)
        self.assertEqual(opening.call_args.args[0]['models'],[other])

    def test_reserve_attempts_bounded_and_failures_do_not_fake_quorum(self):
        reserves=['groq::qwen/reserve-'+str(i) for i in range(5)]
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_independent_member',return_value={'success':False}) as opening:
            result,_=council._fill_opening_quorum('Question',[],members()[:1],[{'models':[HANDLES[0]]}],[HANDLES[0],*reserves],3,time.time()+20)
        self.assertEqual(opening.call_count,3);self.assertEqual(len(result),1)
        self.assertEqual(len({call.args[0]['models'][0] for call in opening.call_args_list}),3)

    def test_reserve_stops_at_deadline_and_never_changes_complete_quorum(self):
        for existing,deadline in ((members()[:1],time.time()-1),(members(),time.time()+20)):
            with self.subTest(count=len(existing)),patch.object(council,'_independent_member') as opening:
                result,_=council._fill_opening_quorum('Question',[],existing,[{'models':[HANDLES[0]]}],[*HANDLES,'groq::qwen/reserve'],3,deadline)
                self.assertEqual(result,existing);opening.assert_not_called()
        with patch.object(council,'healthy',return_value=True),patch.object(council,'remaining',side_effect=[3,0]),patch.object(council,'_independent_member',return_value={'success':False}) as opening:
            council._fill_opening_quorum('Question',[],members()[:1],[{'models':[HANDLES[0]]}],[*HANDLES],3,time.time()+20)
        self.assertEqual(opening.call_count,1)

    def test_reserve_recovery_preserves_synthesis_time(self):
        with patch.object(council,'select_models',return_value=HANDLES),patch.object(council,'_parallel_initial',return_value=members()[:1]),patch.object(council,'_fill_opening_quorum',return_value=(members()[:1],[])) as recover:
            before=time.time();final=council.start_council('Question',[],80,before+8)
        self.assertLessEqual(recover.call_args.args[-1],before+8-10)
        self.assertEqual(final['council_analysis']['quorum'],1)
        self.assertIsNone(final['agreement'])

    def test_one_member_analysis_evidence_not_requested(self):
        with patch.object(council,'select_models',return_value=HANDLES[:1]),patch.object(council,'call_model_chain',side_effect=response):
            final=council.start_council('Question',[],85,time.time()+60)
        self.assertEqual(final['council_analysis']['quorum'],1)
        self.assertIsNone(final['agreement'])
        self.assertEqual(final['evidence_status'],'Not required')
        self.assertEqual(final['council_analysis']['evidence_status'],'Not required')
        self.assertFalse(final['council_analysis']['evidence_required'])
        self.assertIsNone(final['council_analysis']['evidence_confidence'])

    def test_balanced_six_remote_calls_and_real_challenge(self):
        with patch.object(council, "select_models", return_value=HANDLES), \
             patch.object(council, "call_model_chain", side_effect=response) as model, \
             patch.object(council, "_remote_analyze") as fallback, \
             patch.object(council, "_synthesize", return_value={"success": True, "answer": "Complete synthesis.", "actual_model": HANDLES[0]}) as synthesis:
            first = council.start_council("Solar batteries?", [], 85, time.time()+120)
            self.assertEqual(len(first["state"]["members"]), 3)
            second = council.continue_council(first["state"], analysis("same"))
            self.assertTrue(second["pending"])
            final = council.continue_council(second["state"], analysis("same"))
            self.assertFalse(final["pending"])
            self.assertEqual(final["agreement"], 100)
            self.assertTrue(final["council_analysis"]["challenge_completed"])
            self.assertEqual(final["council_analysis"]["round_count"], 1)
            self.assertEqual(model.call_count, 5)  # Three openings + two public challenges.
            self.assertEqual(synthesis.call_count, 1)
            self.assertEqual(fallback.call_count, 0)
            self.assertEqual(final["council_analysis"]["local_analysis_count"], 2)

    def test_maximum_consensus_never_forces_95(self):
        current = self.start(95)
        with patch.object(council, "call_model_chain", side_effect=response), \
             patch.object(council, "_synthesize", return_value={"success": True, "answer": "Complete synthesis.", "actual_model": HANDLES[0]}):
            for _ in range(4):
                current = council.continue_council(current["state"], analysis("partial"))
                if not current["pending"]:
                    break
        self.assertFalse(current["pending"])
        self.assertEqual(current["agreement"], 65)
        self.assertEqual(current["council_analysis"]["round_count"], 3)
        self.assertFalse(current["council_analysis"]["target_reached"])

    def test_webgpu_unavailable_uses_validated_remote_fallback(self):
        state = self.start()["state"]
        clean = validate_analysis(analysis(), members())
        with patch.object(council, "_remote_analyze", return_value={"success": True, "analysis": clean}) as remote, \
             patch.object(council, "call_model_chain", side_effect=response):
            result = council.continue_council(state, local_error="WebGPU unavailable")
        self.assertTrue(result["success"])
        self.assertEqual(remote.call_count, 1)
        self.assertEqual(state["remote_analysis_count"], 1)
        self.assertTrue(any("remote fallback" in item.lower() for item in state["trail"]))

    def test_duplicate_actual_identity_removed_after_opening(self):
        def duplicate(models, *args, **kwargs):
            result = response(models, *args, **kwargs)
            if models[0] == HANDLES[1]:
                result["actual_model"] = "openai/gpt-oss-120b:free"
            return result
        with patch.object(council, "select_models", return_value=HANDLES), \
             patch.object(council, "call_model_chain", side_effect=duplicate):
            result = council.start_council("Solar batteries?", [], 85, time.time()+120)
        self.assertEqual(len(result["state"]["members"]), 2)
        self.assertIn("2/3", result["state"]["trail"][1])

    def test_gemini_failure_degrades_quorum_not_entire_council(self):
        def unavailable(models, *args, **kwargs):
            return {"success": False} if models[0].startswith("gemini::") else response(models, *args, **kwargs)
        with patch.object(council, "select_models", return_value=HANDLES), \
             patch.object(council, "call_model_chain", side_effect=unavailable):
            result = council.start_council("Solar batteries?", [], 85, time.time()+120)
        self.assertTrue(result["success"])
        self.assertEqual(len(result["state"]["members"]), 2)

    def test_truncated_opening_rejected(self):
        with patch.object(council, "call_model_chain", return_value={"success": True, "actual_model": HANDLES[0], "answer": QUOTE, "truncated": True}):
            self.assertFalse(council._independent_member({"models": HANDLES[:1], "member_id": "A"}, "Question", [], time.time()+10)["success"])

    def test_locked_identity_cannot_be_replaced_in_debate(self):
        seats = members()
        wrong = response(HANDLES[:1], [{"content": "Form an independent"}], time.time()+10)
        wrong["actual_model"] = HANDLES[1]
        with patch.object(council, "call_model_chain", return_value=wrong) as model:
            result = council._debate_member(seats[0], seats, "Question", [], None, 1, time.time()+10)
        self.assertFalse(result["success"])
        self.assertEqual(model.call_args.args[0], [HANDLES[0]])
        self.assertFalse(model.call_args.kwargs["use_router_fallback"])

    def test_debate_failure_retains_prior_stance(self):
        seats = members()
        with patch.object(council, "_debate_member", return_value={"success": False}):
            result = council._run_debate_round(seats, "Question", [], None, 1, time.time()+10)
        self.assertEqual(result["members"], seats)
        self.assertEqual([t["status"] for t in result["turns"]], ["no_response", "no_response", "no_response"])

    def test_targeted_pair_includes_minority(self):
        clean = validate_analysis(analysis(), members())
        positions = clean["claims"][0]["positions"]
        positions[0]["position"] = positions[1]["position"] = "reliable inexpensive useful renewable storage"
        positions[2]["position"] = "costly unreliable hazardous equipment"
        pair = council._active_debaters(members(), clean)
        self.assertEqual(len(pair), 2)
        self.assertIn("C", [m["member_id"] for m in pair])

    def test_best_state_retains_later_dissent(self):
        state = self.start()["state"]
        with patch.object(council, "call_model_chain", side_effect=response):
            interim = council.continue_council(state, analysis("same"))
        with patch.object(council, "_synthesize", return_value={"success": True, "answer": "Complete with dissent.", "actual_model": HANDLES[0]}) as synth:
            final = council.continue_council(interim["state"], analysis("partial"))
        self.assertEqual(final["agreement"], 100)
        self.assertEqual(final["council_analysis"]["latest_agreement"], 65)
        self.assertTrue(final["council_analysis"]["remaining_disagreements"])
        self.assertTrue(synth.call_args.args[-2])  # Later dissent passed into synthesis.
        self.assertTrue(synth.call_args.args[-1])  # Later public challenges preserved too.

    def test_browser_delay_consumes_absolute_deadline(self):
        state = self.start()["state"]
        original = state["absolute_deadline"]
        with patch.object(council.time, "time", return_value=original+1), \
             patch.object(council, "_remote_analyze") as remote, \
             patch.object(council, "_synthesize") as synth:
            final = council.continue_council(state, local_error="Delayed browser")
        self.assertFalse(final["pending"])
        self.assertEqual(state["absolute_deadline"], original)
        self.assertEqual(remote.call_count, 0)
        self.assertEqual(synth.call_count, 0)
        self.assertIn("could not complete a final synthesis", final["answer"])

    def test_evidence_disabled_truthfully_unavailable(self):
        with patch.object(council, "verify_with_web", return_value={"success": False, "status": "Unavailable"}):
            state = self.start(evidence_required=True, route_name="Deep Verify")["state"]
        final = council._finalize_state(state, synthesize=False)
        self.assertEqual(final["evidence_status"], "Unavailable")
        self.assertIsNone(final["evidence_confidence"])

    def test_evidence_waits_for_allocated_budget_after_fast_openings(self):
        def search(*args):
            time.sleep(0.65)
            return {"success":True,"status":"Checked","confidence":85,"claims":[]}
        with patch.object(council,"verify_with_web",side_effect=search):
            state=self.start(evidence_required=True,route_name="Deep Verify")["state"]
        self.assertEqual(state["evidence_report"]["status"],"Checked")

    def test_thread_pool_propagates_distinct_account_context(self):
        account = contextvars.ContextVar("test_council_account", default="missing")
        token = account.set("tenant-one")
        try:
            def worker(entry, deadline):
                return {"success": True, "account": account.get()}
            result = council._collect_parallel(worker, [{"member_id": "A"}, {"member_id": "B"}], time.time()+10)
            self.assertEqual([r["account"] for r in result.values()], ["tenant-one", "tenant-one"])
            with patch.object(council, "verify_with_web", side_effect=lambda *args: {"success": False, "account": account.get()}):
                state = self.start(evidence_required=True)["state"]
            self.assertEqual(state["evidence_report"]["account"], "tenant-one")
        finally:
            account.reset(token)

    def test_invalid_state_rejected(self):
        for invalid in (None, {}, {"version": 6}, {"version": 7, "members": [], "absolute_deadline": time.time()}):
            self.assertFalse(council.continue_council(invalid)["success"])

    def test_legacy_modules_import_and_share_validation(self):
        for name in ("disagreement_engine", "debate_engine", "synthesis_engine", "speed_policy"):
            self.assertIsNotNone(importlib.import_module(name))
        from disagreement_engine import clean_analysis
        self.assertIsNone(clean_analysis(analysis()))
        self.assertEqual(clean_analysis(analysis(), members())["agreement"], 65)


    def test_synthesis_finish_reason_alone_cannot_label_truncated_answer_complete(self):
        for reason in ('length','MAX_TOKENS'):
            state=self.start()['state']
            with self.subTest(reason=reason),patch.object(council,'_synthesize',return_value={'success':True,'answer':'Cut off mid','finish_reason':reason}):
                final=council._finalize_state(state)
            self.assertNotIn('Cut off mid',final['answer'])
            self.assertTrue(final['degraded']);self.assertTrue(final['incomplete'])
            self.assertEqual(final['completion_status'],'opening_fallback')
            self.assertFalse(final['council_analysis']['synthesis_completed'])

    def test_complete_synthesis_without_valid_agreement_stays_degraded(self):
        state=self.start()['state'];state['challenge_completed']=True
        with patch.object(council,'_synthesize',return_value={'success':True,'answer':'A complete answer.','finish_reason':'stop'}):
            final=council._finalize_state(state)
        self.assertTrue(final['degraded']);self.assertFalse(final['incomplete'])
        self.assertIsNone(final['agreement']);self.assertTrue(final['council_analysis']['synthesis_completed'])


    def test_deep_verify_recovers_late_reserve_then_really_debates(self):
        second='groq::openai/gpt-oss-20b'
        pool=[*HANDLES,'vendor/limited-one:free','groq::qwen/qwen3.8-27b','vendor/limited-two:free',second]
        attempted=[]
        def transport(models,messages,deadline,**kwargs):
            handle=models[0];attempted.append(handle)
            if handle not in (HANDLES[0],second):
                return {'success':False,'error_kind':'model_rate_limit','error_scope':'model'}
            return response(models,messages,deadline,**kwargs)
        with patch.object(council,'select_models',return_value=pool) as selection,patch.object(council,'healthy',return_value=True),patch.object(council,'call_model_chain',side_effect=transport),patch.object(council,'verify_with_web',return_value={'success':False,'status':'Unavailable'}),patch.object(council,'_synthesize',return_value={'success':True,'answer':'Complete debated conclusion.','actual_model':HANDLES[0]}):
            first=council.start_council('Solar batteries?',[],95,time.time()+110,True,'Deep Verify')
            self.assertTrue(first['pending'])
            seats=first['state']['members'];self.assertEqual([m['model'] for m in seats],[HANDLES[0],second])
            second_stage=council.continue_council(first['state'],analysis('same',seats))
            final=council.continue_council(second_stage['state'],analysis('same',seats))
        self.assertEqual(selection.call_args.kwargs['count'],20)
        self.assertTrue(final['council_analysis']['challenge_completed'])
        self.assertEqual(final['council_analysis']['round_count'],1)
        self.assertEqual(final['council_analysis']['debate_status'],'completed')
        self.assertEqual(final['council_analysis']['quorum'],2)
        self.assertEqual(final['evidence_status'],'Unavailable')
        self.assertEqual(final['answer'],'Complete debated conclusion.')
        self.assertEqual(attempted.count(HANDLES[0]),2)  # Opening and same-model debate only.
        self.assertEqual(attempted.count(second),2)
        self.assertIn('model rate limit',str(final['trail']))

    def test_reserve_rotates_provider_after_failure_before_another_same_provider(self):
        candidates=['vendor/first:free','vendor/second:free','groq::qwen/qwen3.8-27b']
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_independent_member',return_value={'success':False}) as opening:
            council._fill_opening_quorum('Question',[],members()[:1],[{'models':[HANDLES[0]]}],[HANDLES[0],*candidates],3,time.time()+30,max_attempts=3)
        self.assertEqual([c.args[0]['models'][0] for c in opening.call_args_list], [candidates[0],candidates[2],candidates[1]])

    def test_opening_failures_have_safe_diagnostics(self):
        def opening(seat,*args):
            return {'success':False,'error_kind':'timeout','error':'private-secret-do-not-render'}
        diagnostics=[]
        with patch.object(council,'_independent_member',side_effect=opening):
            result=council._parallel_initial('Question',[],council._seat_chains(HANDLES,3),time.time()+5,diagnostics)
        self.assertEqual(result,[]);self.assertEqual(len(diagnostics),3)
        self.assertIn('model timed out',str(diagnostics));self.assertNotIn('private-secret',str(diagnostics))

    def test_remote_analysis_cannot_consume_first_challenge_time(self):
        state=self.start()['state'];now=time.time();state['absolute_deadline']=now+state['synthesis_reserve']+11
        with patch.object(council,'_remote_analyze') as analyzer,patch.object(council,'_run_debate_round',return_value={'members':state['members'],'responded':1,'turns':[]}) as debate:
            result=council.continue_council(state,local_error='No WebGPU')
        analyzer.assert_not_called();debate.assert_called_once()
        self.assertTrue(result['state']['challenge_completed'])
        self.assertIsNone(result['state']['latest_analysis'])

    def test_maximum_reserve_retries_are_still_bounded(self):
        reserves=['vendor/reserve-'+str(i)+':free' for i in range(25)]
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_independent_member',return_value={'success':False}) as opening:
            result,_=council._fill_opening_quorum('Question',[],members()[:1],[{'models':[HANDLES[0]]}],[HANDLES[0],*reserves],3,time.time()+40,max_attempts=100)
        self.assertEqual(opening.call_count,15);self.assertEqual(len(result),1)

    def test_account_call_budget_stops_reserve_chain(self):
        with patch.object(council,'healthy',return_value=True),patch.object(council,'_independent_member',return_value={'success':False,'error_kind':'budget'}) as opening:
            council._fill_opening_quorum('Question',[],members()[:1],[{'models':[HANDLES[0]]}],HANDLES,3,time.time()+40,max_attempts=8)
        self.assertEqual(opening.call_count,1)

if __name__ == "__main__":
    unittest.main()
