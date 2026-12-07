"""Pure extractive-history validation; no model or network is involved."""
import copy
import unittest
from history_compression import validate_extractive_summary


def history():
    turns = [
        {"role": "user", "content": "My project uses solar batteries for household backup. "
            + "This old contextual paragraph can be omitted during compression. " * 12},
        {"role": "assistant", "content": "Battery capacity should match evening energy demand. "
            + "This old explanatory paragraph can also be omitted during compression. " * 12},
    ]
    turns += [{"role": "user" if n % 2 == 0 else "assistant", "content": "Recent canonical message " + str(n)} for n in range(4)]
    return turns

SUMMARY = "USER: My project uses solar batteries for household backup.\nASSISTANT: Battery capacity should match evening energy demand."


class CompressionTests(unittest.TestCase):
    def test_grounded_extract_preserves_canonical_recent_turns(self):
        original = history()
        snapshot = copy.deepcopy(original)
        result = validate_extractive_summary(SUMMARY, original)
        self.assertIsNotNone(result)
        self.assertIn("Unverified excerpts", result[0]["content"])
        self.assertEqual(result[-4:], original[-4:])
        self.assertEqual(original, snapshot)
        self.assertIsNot(result[-1], original[-1])

    def test_paraphrase_or_hallucination_rejected(self):
        for bad in ("USER: My project runs on nuclear power.",
                    "USER: My project uses SOLAR batteries for household backup.",
                    "A concise summary of our conversation."):
            self.assertIsNone(validate_extractive_summary(bad, history()))

    def test_role_cannot_be_reassigned(self):
        self.assertIsNone(validate_extractive_summary("ASSISTANT: My project uses solar batteries for household backup.", history()))

    def test_recent_quote_is_not_valid_old_context(self):
        self.assertIsNone(validate_extractive_summary("USER: Recent canonical message 0", history()))

    def test_no_quote_can_cross_turn_boundaries(self):
        self.assertIsNone(validate_extractive_summary("USER: household backup. Battery capacity should match evening energy demand.", history()))

    def test_invalid_payload_types_and_sizes(self):
        for summary in (None, [], {}, "", "USER: " + "x" * 1800, "USER: a", "USER: " + "x" * 20):
            self.assertIsNone(validate_extractive_summary(summary, history()))
        for turns in (None, {}, [], history()[:4], history()*3, [None]*6):
            self.assertIsNone(validate_extractive_summary(SUMMARY, turns))

    def test_duplicate_quotes_rejected(self):
        line = "USER: My project uses solar batteries for household backup."
        self.assertIsNone(validate_extractive_summary(line + "\n" + line, history()))

    def test_partial_validity_does_not_accept_fabricated_line(self):
        self.assertIsNone(validate_extractive_summary(SUMMARY + "\nUSER: Exact fabricated schema claim.", history()))

    def test_no_gain_falls_back_to_original_context(self):
        short = history()
        short[0]["content"] = "My project uses solar batteries for household backup."
        short[1]["content"] = "Battery capacity should match evening energy demand."
        self.assertIsNone(validate_extractive_summary(SUMMARY, short))

    def test_extra_metadata_cannot_change_recent_roles(self):
        canonical = history()
        canonical[-1]["role"] = "system"
        self.assertIsNone(validate_extractive_summary(SUMMARY, canonical))


if __name__ == "__main__":
    unittest.main()
