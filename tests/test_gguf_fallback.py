import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import unittest
from unittest.mock import patch
import council
from offline_engine import get_available_models, run_offline_completion

class GgufFallbackTests(unittest.TestCase):
    def test_offline_engine_detects_empty_models(self):
        models = get_available_models()
        self.assertIsInstance(models, list)

    def test_run_offline_completion_deterministic(self):
        res = run_offline_completion("Test prompt", system_prompt="System instructions", persona="arbiter")
        self.assertTrue(res.get("success"))
        self.assertIn("text", res)
        self.assertTrue(res.get("offline"))

    def test_council_gguf_analyzer_branch_mocked(self):
        fake_analysis = {
            "agreement": 85.0,
            "claims": [
                {
                    "id": "claim_1",
                    "claim": "Gold price fell due to rising treasury yields.",
                    "importance": 5,
                    "agreement_level": "consensus",
                    "stances": {"m1": "supports", "m2": "supports"}
                }
            ],
            "context_summary": "Both agree on yield pressure.",
            "shared_ground": ["Yields pressured gold."],
            "major_disagreements": []
        }
        def custom_validate(data, members, previous=None):
            if data and isinstance(data, dict) and data.get("claims"):
                return fake_analysis
            return None

        with patch("offline_engine.get_available_models", return_value=[{"filename": "test.gguf", "persona": "arbiter"}]), \
             patch("offline_engine.run_offline_completion", return_value={"success": True, "text": '{"claims":[{"id":"c1","claim":"Gold price fell due to treasury yields","importance":5,"agreement_level":"consensus","stances":{"m1":"supports","m2":"supports"}}],"context_summary":"agree","shared_ground":[],"major_disagreements":[]}', "model": "test.gguf"}), \
             patch("council.validate_analysis", side_effect=custom_validate):
            state = {
                "question": "Why did gold fall?",
                "history": [],
                "members": [{"member_id": "m1", "model": "groq::model1", "answer": "Yields rose.", "quotes": []}, {"member_id": "m2", "model": "gemini::model2", "answer": "Yields surged.", "quotes": []}],
                "round_number": 0,
                "absolute_deadline": 9999999999,
                "synthesis_reserve": 10,
                "challenge_completed": False,
                "trail": [],
                "models_used": [],
                "local_analysis_count": 0,
                "server_analysis_count": 0
            }
            # Test that council's native GGUF analyzer picks it up cleanly
            analysis = council._obtain_analysis(state, None, "loading")
            self.assertEqual(analysis["agreement"], 85.0)
            self.assertEqual(analysis["analyzer_model"], "gguf::test.gguf")
            self.assertEqual(state["server_analysis_count"], 1)
            self.assertIn("Native GGUF analyzer passed quotation", state["trail"][-1])

if __name__ == "__main__":
    unittest.main()
