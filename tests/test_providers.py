"""Provider regression tests: all HTTP responses are mocks, never live quota."""
import json
import time
import unittest
from unittest.mock import Mock, patch

import ai_models as ai
import model_registry as registry
import provider_manager as pm
from review_engine import run_review
from runtime_context import provider_context
from safety import SYSTEM_SAFETY


class Response:
    def __init__(self, data, status=200, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self.body = (data if isinstance(data, str) else json.dumps(data)).encode()
        self.closed = False

    def iter_content(self, chunk_size=16384):
        for offset in range(0, len(self.body), chunk_size):
            yield self.body[offset:offset + chunk_size]

    def close(self):
        self.closed = True


def completion(answer="A complete answer.", reason="stop", model="openai/gpt-oss-120b"):
    return Response({"model": model, "choices": [{"message": {"content": answer}, "finish_reason": reason}]})


def result(answer="A complete answer.", reason="stop", model="groq::openai/gpt-oss-120b"):
    return {"success": True, "answer": answer, "finish_reason": reason,
            "actual_model": model, "truncated": reason.lower() in ("length", "max_tokens")}


class Providers(unittest.TestCase):
    def setUp(self):
        self.keys = patch.multiple(pm, OPENROUTER_API_KEY="server-or", GROQ_API_KEY="server-groq",
                                  GEMINI_API_KEY="server-gemini", MISTRAL_API_KEY="server-mistral")
        self.keys.start()
        self.addCleanup(self.keys.stop)
        pm._scoped_provider_state.clear()
        pm._model_output_caps.clear()
        registry._health.clear()
        for state in pm._provider_state.values():
            state.update(blocked_until=0, reason=None, reset_at=0)
        self.deadline = time.time() + 30
        self.messages = [{"role": "user", "content": "Hello"}]

    def test_groq_qwen_cap_before_http_and_no_provider_block(self):
        with patch.object(pm.requests, "post", return_value=completion(model="qwen/qwen3.8-27b")) as post:
            value = pm.call_provider_model("groq::qwen/qwen3.8-27b", self.messages, self.deadline, max_tokens=1050)
        self.assertTrue(value["success"])
        self.assertEqual(post.call_args.kwargs["json"]["max_completion_tokens"], 900)
        self.assertTrue(pm.provider_available("groq"))
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertEqual(post.call_args.kwargs["json"]["messages"][0]["content"], SYSTEM_SAFETY)

    def test_live_metadata_can_lower_output_cap(self):
        pm.register_output_cap("groq::qwen/qwen3.8-27b", 700)
        self.assertEqual(pm._effective_max_tokens("groq", "qwen/qwen3.8-27b", 1050), 700)
        pm.register_output_cap("groq::qwen/qwen3.8-27b", 8000)
        self.assertEqual(pm._effective_max_tokens("groq", "qwen/qwen3.8-27b", 1050), 900)

    def test_output_429_scope_is_request(self):
        value = pm.classify_provider_error("groq", 429, "Expected output tokens: Limit 1000, Requested 1050")
        self.assertEqual(value["error_scope"], "request")
        self.assertEqual(value["error_kind"], "request_limit")
        with patch.object(pm.requests, "post", return_value=Response("max_tokens exceeds maximum", 429)):
            value = pm.call_provider_model("groq::qwen/qwen3.8-27b", self.messages, self.deadline)
        self.assertEqual(value["error_scope"], "request")
        self.assertTrue(pm.provider_available("groq"))

    def test_generic_rate_limit_and_503_do_not_globally_block(self):
        for status, text in [(429, "Tokens per minute for this model exceeded"), (503, "High demand")]:
            with self.subTest(status=status), patch.object(pm.requests, "post", return_value=Response(text, status)):
                value = pm.call_provider_model("gemini::gemini-3.6-flash", self.messages, self.deadline)
            self.assertEqual(value["error_scope"], "model")
            self.assertTrue(pm.provider_available("gemini"))

    def test_timeout_does_not_globally_block(self):
        with patch.object(pm.requests, "post", side_effect=pm.requests.Timeout):
            value = pm.call_provider_model("groq::openai/gpt-oss-120b", self.messages, self.deadline)
        self.assertEqual(value["error_kind"], "timeout")
        self.assertTrue(pm.provider_available("groq"))

    def test_openrouter_daily_quota_blocks_and_skips_further_calls(self):
        response = Response({"error": {"metadata": {"limit_source": "openrouter_free_tier_daily"}}}, 429)
        with patch.object(pm.requests, "post", return_value=response) as post:
            first = pm.call_provider_model("vendor/model:free", self.messages, self.deadline)
            second = pm.call_provider_model("openrouter/free", self.messages, self.deadline)
        self.assertEqual(first["error_kind"], "daily_quota")
        self.assertFalse(second["success"])
        self.assertEqual(post.call_count, 1)
        self.assertTrue(pm.provider_available("groq"))

    def test_explicit_account_rate_limit_blocks_provider(self):
        with patch.object(pm.requests, "post", return_value=Response("Account-wide rate limit", 429)):
            value = pm.call_provider_model("groq::openai/gpt-oss-120b", self.messages, self.deadline)
        self.assertEqual(value["error_scope"], "provider")
        self.assertFalse(pm.provider_available("groq"))

    def test_credentials_and_health_are_user_and_key_scoped(self):
        with provider_context({"groq": "alice-key"}, "alice", allow_shared=False):
            self.assertTrue(pm.provider_enabled("groq"))
            self.assertFalse(pm.provider_enabled("gemini"))
            with patch.object(pm.requests, "post", return_value=completion()) as post:
                value = pm.call_provider_model("groq::openai/gpt-oss-120b", self.messages, self.deadline)
            self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer alice-key")
            self.assertNotIn("alice-key", json.dumps(value))
            pm._block_provider("groq", 300, "authentication")
            registry.mark_model_failure("groq::openai/gpt-oss-120b", {"error_kind": "timeout", "error_scope": "model"})
            self.assertFalse(pm.provider_available("groq"))
        with provider_context({"groq": "bob-key"}, "bob", allow_shared=False):
            self.assertTrue(pm.provider_available("groq"))
            self.assertTrue(registry.healthy("groq::openai/gpt-oss-120b"))
        with provider_context({"groq": "rotated-alice-key"}, "alice", allow_shared=False):
            self.assertTrue(pm.provider_available("groq"))
        self.assertTrue(pm.provider_available("groq"))

    def test_shared_key_block_shared_across_users(self):
        with provider_context(scope="alice"):
            pm._block_provider("groq", 120, "provider_rate_limit")
        with provider_context(scope="bob"):
            self.assertFalse(pm.provider_available("groq"))
        with provider_context({"groq": "own-key"}, "bob"):
            self.assertTrue(pm.provider_available("groq"))

    def test_accounting_callback_counts_each_continuation_and_search(self):
        counter = Mock()
        with provider_context({"groq": "own-key"}, "alice", before_call=counter), \
             patch.object(pm.requests, "post", side_effect=[completion("Start incomplete", "length"), completion("then complete."), Response({"choices": []})]) as post:
            value = ai.call_model_chain(["groq::openai/gpt-oss-120b"], self.messages, self.deadline,
                                       use_router_fallback=False, auto_continue=True)
            search = pm.call_openrouter_search(self.messages, self.deadline)
        self.assertTrue(value["success"])
        self.assertTrue(search["success"])
        self.assertEqual(counter.call_count, 3)
        self.assertEqual(post.call_count, 3)
        self.assertEqual(counter.call_args.kwargs["operation"], "search")

    def test_denied_quota_never_sends_or_falls_back(self):
        with provider_context(before_call=Mock(side_effect=RuntimeError("secret internal error"))), patch.object(pm.requests, "post") as post:
            value = ai.call_model_chain(["groq::openai/gpt-oss-120b", "gemini::gemini-3.6-flash"], self.messages, self.deadline)
        self.assertFalse(value["success"])
        self.assertEqual(value["error_kind"], "accounting_unavailable")
        self.assertEqual(len(value["attempted_models"]), 1)
        self.assertNotIn("secret", json.dumps(value))
        post.assert_not_called()

    def test_expired_deadline_does_not_count_or_call(self):
        counter = Mock()
        with provider_context(before_call=counter), patch.object(pm.requests, "post") as post:
            value = pm.call_provider_model("groq::openai/gpt-oss-120b", self.messages, time.time() - 1)
        self.assertEqual(value["error_kind"], "deadline")
        counter.assert_not_called()
        post.assert_not_called()

    def test_council_opening_length_is_repaired_same_model(self):
        from council import _independent_member
        handle="groq::openai/gpt-oss-120b"
        opening="A complete first paragraph explains battery storage clearly.\n\nThe backup condition is"
        with patch.object(pm.requests,"post",side_effect=[completion(opening,"length"),completion("The backup condition is adequate capacity.")]) as post:
            member=_independent_member({"member_id":"A","models":[handle]},"Solar batteries?",[],self.deadline)
        self.assertTrue(member['complete']);self.assertEqual(member['model'],handle)
        self.assertEqual(member['answer'],opening+" adequate capacity.")
        self.assertEqual(post.call_count,2)
        self.assertEqual([c.kwargs['json']['model'] for c in post.call_args_list],['openai/gpt-oss-120b']*2)
        self.assertEqual(post.call_args.kwargs['json']['messages'][-2]['content'],opening)

    def test_council_opening_gemini_max_tokens_is_repaired(self):
        from council import _independent_member
        handle="gemini::gemini-3.6-flash"
        def gemini(text,reason):
            return Response({'modelVersion':'gemini-3.6-flash','candidates':[{'finishReason':reason,'content':{'parts':[{'text':text}]}}]})
        with patch.object(pm.requests,'post',side_effect=[gemini('Battery capacity must','MAX_TOKENS'),gemini('Battery capacity must match demand.','STOP')]) as post:
            member=_independent_member({'member_id':'B','models':[handle]},'Solar batteries?',[],self.deadline)
        self.assertTrue(member['complete']);self.assertEqual(member['model'],handle)
        self.assertEqual(member['answer'],'Battery capacity must match demand.')
        self.assertEqual(post.call_count,2)
        self.assertEqual(post.call_args_list[0].args[0],post.call_args_list[1].args[0])

    def test_council_incomplete_opening_rejected_after_two_continuations(self):
        from council import _independent_member
        items=[completion('A complete sentence. Still unfinished','length'),completion('and still incomplete','length'),completion('with more unfinished','length')]
        with patch.object(pm.requests,'post',side_effect=items) as post:
            member=_independent_member({'member_id':'A','models':['groq::openai/gpt-oss-120b']},'Solar batteries?',[],self.deadline)
        self.assertFalse(member['success']);self.assertEqual(post.call_count,3)

    def test_council_opening_continuation_identity_change_rejected(self):
        from council import _independent_member
        with patch.object(pm.requests,'post',side_effect=[completion('Initial position unfinished','length'),completion('A different model answered.',model='openai/gpt-oss-20b')]) as post:
            member=_independent_member({'member_id':'A','models':['groq::openai/gpt-oss-120b']},'Solar batteries?',[],self.deadline)
        self.assertFalse(member['success']);self.assertEqual(post.call_count,2)

    def test_council_opening_expired_deadline_never_calls(self):
        from council import _independent_member
        with patch.object(pm.requests,'post') as post:
            member=_independent_member({'member_id':'A','models':['groq::openai/gpt-oss-120b']},'Solar batteries?',[],time.time()-1)
        self.assertFalse(member['success']);post.assert_not_called()

    def test_gemini_max_tokens_and_hidden_thoughts(self):
        response = Response({"modelVersion": "gemini-3.6-flash", "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "private chain", "thought": True}, {"text": "Visible answer"}]}}]})
        with patch.object(pm.requests, "post", return_value=response) as post:
            value = pm.call_provider_model("gemini::gemini-3.6-flash", self.messages, self.deadline)
        self.assertTrue(value["truncated"])
        self.assertEqual(value["answer"], "Visible answer")
        self.assertNotIn("key=", post.call_args.args[0])

    def test_response_size_and_raw_secret_errors_are_safe(self):
        with patch.object(pm.requests, "post", return_value=Response("secret-key-private-text", 500)):
            value = pm.call_provider_model("groq::openai/gpt-oss-120b", self.messages, self.deadline)
        self.assertNotIn("secret-key", json.dumps(value))
        response = Response("huge", headers={"Content-Length": "999999999"})
        with patch.object(pm.requests, "post", return_value=response):
            value = pm.call_provider_model("groq::openai/gpt-oss-120b", self.messages, self.deadline)
        self.assertEqual(value["error_kind"], "invalid_response")
        self.assertTrue(response.closed)

    def test_continuation_same_actual_identity_and_overlap(self):
        opening = result("An already complete paragraph with enough detail to avoid duplicates.\n\nThe final condition is", "length")
        second = result("The final condition is checked.")
        with patch.object(ai, "call_provider_model", side_effect=[opening, second]) as call:
            value = ai.call_model_chain(["groq::openai/gpt-oss-120b"], self.messages, self.deadline,
                                       use_router_fallback=False, auto_continue=True)
        self.assertFalse(value["truncated"])
        self.assertEqual(value["answer"].count("The final condition is"), 1)
        self.assertEqual(call.call_args.kwargs["handle"], opening["actual_model"])
        self.assertEqual(call.call_args.kwargs["messages"][-2]["content"], opening["answer"])

    def test_continuations_are_bounded_and_partial_is_labelled(self):
        items = [result("A complete first sentence. Unfinished", "length"), result("still incomplete", "length"), result("again unfinished", "length")]
        with patch.object(ai, "call_provider_model", side_effect=items) as call:
            value = ai.call_model_chain(["groq::openai/gpt-oss-120b"], self.messages, self.deadline,
                                       use_router_fallback=False, auto_continue=True, max_continuations=100)
        self.assertEqual(call.call_count, 3)
        self.assertTrue(value["truncated"])
        self.assertEqual(value["completion_status"], "partial")
        self.assertIn("Response incomplete", value["answer"])
        self.assertNotIn("Unfinished", value["answer"])

    def test_failed_continuation_can_fallback_to_complete_model(self):
        items = [result("A first sentence. Incomplete", "length"), {"success": False, "error_kind": "timeout", "error_scope": "model"}, result("A complete replacement.", model="gemini::gemini-3.6-flash")]
        with patch.object(ai, "call_provider_model", side_effect=items):
            value = ai.call_model_chain(["groq::openai/gpt-oss-120b", "gemini::gemini-3.6-flash"], self.messages,
                                       self.deadline, use_router_fallback=False, auto_continue=True)
        self.assertEqual(value["answer"], "A complete replacement.")
        self.assertFalse(value["truncated"])

    def test_continuation_identity_change_not_accepted(self):
        with patch.object(ai, "call_provider_model", side_effect=[result("First complete. Trailing", "length"), result("other answer", model="groq::qwen/qwen3.8-27b")]):
            value = ai.call_model_chain(["groq::openai/gpt-oss-120b"], self.messages, self.deadline,
                                       use_router_fallback=False, auto_continue=True)
        self.assertEqual(value["completion_status"], "partial")
        self.assertNotIn("other answer", value["answer"])

    def test_repeated_paragraph_merge_and_short_overlap(self):
        paragraph = "This is a sufficiently long paragraph that should not repeat in the final response."
        merged = ai._merge_continuation(paragraph, paragraph + "\n\nThe continuation is complete.")
        self.assertEqual(merged.count(paragraph), 1)
        self.assertEqual(ai._merge_continuation("The result is blue", "is blue and green."), "The result is blue and green.")

    def test_review_excludes_draft_identity(self):
        with patch("review_engine.call_dynamic_role", side_effect=[result(), result(model="gemini::gemini-3.6-flash")]) as call:
            value = run_review("Explain", [], self.deadline)
        self.assertTrue(value["review_completed"])
        self.assertEqual(call.call_args.kwargs["exclude"], ["groq::openai/gpt-oss-120b"])
        self.assertTrue(call.call_args.kwargs["auto_continue"])
        self.assertFalse(call.call_args.kwargs["use_router_fallback"])

    def test_review_does_not_pretend_same_model_is_independent(self):
        with patch("review_engine.call_dynamic_role", side_effect=[result(), result()]):
            value = run_review("Explain", [], self.deadline)
        self.assertFalse(value["review_completed"])
        self.assertIn("unavailable", value["review_warning"])

    def test_model_scoped_cooldown_and_request_errors(self):
        registry.mark_model_failure("groq::qwen/qwen3.8-27b", {"error_kind": "model_rate_limit", "error_scope": "model"})
        self.assertFalse(registry.healthy("groq::qwen/qwen3.8-27b"))
        self.assertTrue(registry.healthy("groq::openai/gpt-oss-120b"))
        registry.mark_model_failure("groq::openai/gpt-oss-120b", {"error_kind": "request_limit", "error_scope": "request"})
        self.assertTrue(registry.healthy("groq::openai/gpt-oss-120b"))

    def test_catalog_outage_preserves_cache_and_throttles(self):
        old = [{"id": "vendor/good:free", "provider": "openrouter", "family": "good", "context_length": 10000}]
        with patch.dict(registry._cache, {"fetched_at": 0, "attempted_at": 0, "models": old}), \
             patch.object(registry.requests, "get", side_effect=pm.requests.Timeout) as get:
            first = registry.refresh_free_models(force=True, deadline=self.deadline)
            second = registry.refresh_free_models(force=True, deadline=self.deadline)
        self.assertIn("vendor/good:free", [model["id"] for model in first])
        self.assertEqual(first, second)
        self.assertEqual(get.call_count, 1)

    def test_selection_distinct_identity_provider_and_exclusions(self):
        models = registry.EXTERNAL_MODELS + [{"id": "openai/gpt-oss-120b:free", "provider": "openrouter", "family": "gpt-oss", "context_length": 10000}]
        with patch.object(registry, "refresh_free_models", return_value=models):
            chosen = registry.select_models("council", count=3, deadline=self.deadline)
            all_models = registry.select_models("council", count=12, exclude=["groq::openai/gpt-oss-120b"])
        self.assertEqual(len({pm.parse_handle(model)[0] for model in chosen}), 3)
        self.assertEqual(len({pm.canonical_model_identity(model) for model in chosen}), 3)
        self.assertNotIn("gpt-oss-120b", {pm.canonical_model_identity(model) for model in all_models})

    def test_registry_near_deadline_does_not_fetch(self):
        with patch.dict(registry._cache, {"fetched_at": 0, "attempted_at": 0, "models": []}), patch.object(registry.requests, "get") as get:
            registry.select_models("council", deadline=time.time() + .01)
        get.assert_not_called()


    def test_large_council_pool_keeps_distinct_groq_reserve(self):
        models=registry.EXTERNAL_MODELS+[{'id':'vendor/model-'+str(i)+':free','provider':'openrouter','family':'vendor','context_length':1000000} for i in range(20)]
        with patch.object(registry,'refresh_free_models',return_value=models),patch.object(registry,'healthy',return_value=True):
            selected=registry.select_models('council',count=12)
        self.assertIn('groq::openai/gpt-oss-20b',selected)
        self.assertIn('groq::qwen/qwen3.8-27b',selected)

if __name__ == "__main__":
    unittest.main()
