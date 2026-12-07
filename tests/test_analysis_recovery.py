"""Per-request browser analyzer circuit; all provider inference is mocked."""
import copy
import time
import unittest
from unittest.mock import patch

import council
import local_runtime
from agreement_engine import validate_analysis
from test_council import members, analysis


def state():
    return {"question": "Compare solar batteries", "history": [], "members": members(),
            "round_number": 0, "synthesis_reserve": 14, "absolute_deadline": time.time()+60,
            "trail": [], "models_used": [], "local_analysis_count": 0,
            "remote_analysis_count": 0, "challenge_completed": False}


class AnalysisRecoveryTests(unittest.TestCase):
    def fallback(self, current, output=None, error="timeout"):
        validated = validate_analysis(analysis("same"), current["members"])
        with patch.object(local_runtime, "configuration", return_value=(None, None)), \
             patch.object(council, "_remote_analyze", return_value={"success": True, "analysis": validated}) as remote:
            result = council._obtain_analysis(current, output, error)
        return result, remote.call_count

    def test_timeout_skips_next_browser_round_but_remote_still_runs(self):
        current = state()
        result, calls = self.fallback(current)
        self.assertEqual(result["agreement"], 100)
        self.assertEqual(calls, 1)
        self.assertTrue(current["local_analysis_disabled"])
        first_status = current["local_analysis_status"]
        current["round_number"] = 1
        task = council._local_task(current)
        self.assertEqual(task["max_wait_ms"], 0)
        self.assertEqual(task["skip_reason"], "request_circuit_open")
        result, calls = self.fallback(current, error="budget")
        self.assertEqual(calls, 1)
        self.assertEqual(current["remote_analysis_count"], 2)
        self.assertEqual(current["local_analysis_status"], first_status)
        self.assertEqual(current["local_analysis_count"], 0)

    def test_semantic_and_placeholder_failures_open_request_circuit(self):
        invalid = analysis("same")
        invalid["claims"][0]["claim"] = "one atomic claim"
        semantic = analysis("same")
        semantic["claims"][0]["what_differs"] = "Backup reliability depends on conflicting battery capacities."
        for raw in (invalid, semantic):
            with self.subTest(raw=raw):
                current = state()
                result, calls = self.fallback(current, raw, "")
                self.assertTrue(current["local_analysis_disabled"])
                self.assertEqual(calls, 1)
                self.assertEqual(current["local_analysis_count"], 0)
                self.assertEqual(council._local_task(current)["max_wait_ms"], 0)

    def test_valid_local_runs_keep_acceleration_enabled(self):
        current = state()
        with patch.object(council, "_remote_analyze") as remote:
            for _ in range(2):
                result = council._obtain_analysis(current, analysis("same"), "")
                self.assertEqual(result["agreement"], 100)
                self.assertGreater(council._local_task(current)["max_wait_ms"], 0)
            remote.assert_not_called()
        self.assertEqual(current["local_analysis_count"], 2)
        self.assertFalse(current.get("local_analysis_disabled", False))

    def test_failure_is_scoped_to_one_request_and_not_global_engine(self):
        failed, fresh = state(), state()
        self.fallback(failed)
        self.assertEqual(council._local_task(failed)["max_wait_ms"], 0)
        self.assertGreater(council._local_task(fresh)["max_wait_ms"], 0)
        self.assertFalse(fresh.get("local_analysis_disabled", False))

    def test_transient_loading_busy_or_no_time_can_recover(self):
        for status in ("loading", "busy", "budget"):
            with self.subTest(status=status):
                current = state()
                self.fallback(current, error=status)
                self.assertFalse(current.get("local_analysis_disabled", False))
                self.assertGreater(council._local_task(current)["max_wait_ms"], 0)
                with patch.object(council, "_remote_analyze") as remote:
                    result = council._obtain_analysis(current, analysis("same"), "")
                remote.assert_not_called()
                self.assertEqual(result["agreement"], 100)

    def test_all_persistent_failure_codes_skip_later_inference(self):
        for status in ("unsupported", "disabled", "engine_unavailable", "context_limit", "output_limit", "validation_failed"):
            with self.subTest(status=status):
                current = state()
                self.fallback(current, error=status)
                self.assertEqual(council._local_task(current)["max_wait_ms"], 0)

    def test_stale_local_result_cannot_reclose_circuit(self):
        current = state()
        self.fallback(current)
        _, calls = self.fallback(current, analysis("same"), "")
        self.assertEqual(calls, 1)
        self.assertEqual(current["local_analysis_count"], 0)
        self.assertTrue(current["local_analysis_disabled"])

    def test_expired_request_skips_fallback_without_fabricating_score(self):
        current = state()
        current["absolute_deadline"] = time.time()-1
        with patch.object(council, "_remote_analyze") as remote:
            self.assertIsNone(council._obtain_analysis(current, None, "timeout"))
        remote.assert_not_called()
        self.assertEqual(council._local_task(current)["max_wait_ms"], 0)
        self.assertNotIn("agreement", current)
