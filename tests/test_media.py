"""Image feature tests: all HTTP is mocked, including failures/continuations."""
import base64
import json
import os
import struct
import time
import unittest
import zlib
from unittest.mock import Mock, patch

import media_engine as media
import model_registry as registry
import provider_manager as provider
from runtime_context import provider_context
from test_providers import Response


def png(width=1, height=1):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(b"\0\0\0\0")) + chunk(b"IEND", b"")
    return {"mime_type": "image/png", "data": base64.b64encode(data).decode()}


def gemini(parts=None, reason="STOP"):
    return Response({"candidates": [{"content": {"parts": parts or [{"text": "The chart shows steadily rising sales."}]}, "finishReason": reason}]})


class Media(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"ELENQ_IMAGE_ANALYSIS_MODEL": "gemini-3.8-flash",
            "ELENQ_IMAGE_GENERATION_MODEL": "gemini-2.5-flash-image", "ELENQ_ENABLE_IMAGE_GENERATION": "true"})
        self.env.start(); self.addCleanup(self.env.stop)
        self.keys = patch.object(provider, "GEMINI_API_KEY", "server-test-key")
        self.keys.start(); self.addCleanup(self.keys.stop)
        registry._health.clear(); provider._scoped_provider_state.clear()
        provider._provider_state["gemini"].update(blocked_until=0, reason=None, reset_at=0)
        self.deadline = time.time() + 40

    def test_image_validator_accepts_real_raster_header_and_recomputes_dimensions(self):
        image = png(); image.update(width=999, height=999)
        self.assertEqual(media.validate_image(image), {**png(), "width": 1, "height": 1})
        webp = b"RIFF" + struct.pack("<I", 22) + b"WEBPVP8 " + struct.pack("<I", 10) + b"\0\0\0\x9d\x01\x2a\x01\0\x01\0"
        self.assertEqual(media.validate_image({"mime_type": "image/webp", "data": base64.b64encode(webp).decode()})["width"], 1)
        jpeg = b"\xff\xd8\xff\xc0\0\x0b\x08\0\x01\0\x01\x01\x01\x11\0\xff\xda\0\x02\xff\xd9"
        self.assertEqual(media.validate_image({"mime_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()})["height"], 1)

    def test_rejects_svg_urls_spoofed_mime_truncated_and_bomb_dimensions(self):
        invalid = [None, [], {"url": "http://127.0.0.1/private"},
            {"mime_type": "image/svg+xml", "data": base64.b64encode(b"<svg onload=alert(1)>").decode()},
            {"mime_type": "image/jpeg", "data": png()["data"]},
            {"mime_type": "image/png", "data": "data:image/png;base64," + png()["data"]},
            {"mime_type": "image/png", "data": png()["data"][:-8]}, png(8192, 8192),
            {"mime_type": "image/png", "data": "A" * (((media.MAX_IMAGE_BYTES + 2) // 3) * 4 + 4)}]
        for image in invalid:
            with self.subTest(image_type=type(image).__name__), self.assertRaises(ValueError):
                media.validate_image(image)

    def test_rejects_appended_html_and_corrupt_png_crc(self):
        data = base64.b64decode(png()["data"])
        for raw in (data + b"<script>alert(1)</script>", data[:-1] + bytes([data[-1] ^ 1])):
            with self.assertRaises(ValueError):
                media.validate_image({"mime_type": "image/png", "data": base64.b64encode(raw).decode()})

    def test_capabilities_scope_credentials_and_hide_secrets(self):
        with provider_context(allow_shared=False):
            self.assertFalse(media.media_capabilities()["configured"])
        with provider_context({"gemini": "private-user-key"}, scope="user1", allow_shared=False):
            caps = media.media_capabilities()
        self.assertTrue(caps["analyze"]["available"])
        self.assertTrue(caps["generate"]["confirmation_required"])
        self.assertNotIn("private-user-key", json.dumps(caps))

    def test_invalid_prompt_model_and_deadline_do_not_call_provider(self):
        with patch.object(media.requests, "post") as post:
            for prompt in ([], "", "x" * 4001):
                self.assertFalse(media.analyze_image(prompt, png(), self.deadline)["success"])
            for deadline in (None, float("nan"), float("inf"), True, time.time() - 1):
                self.assertFalse(media.analyze_image("Explain", png(), deadline)["success"])
            with patch.dict(os.environ, {"ELENQ_IMAGE_ANALYSIS_MODEL": "../../leak?key=secret"}):
                self.assertEqual(media.analyze_image("Explain", png(), self.deadline)["error_kind"], "configuration")
        post.assert_not_called()

    def test_analysis_uses_scoped_key_and_usage_hook_with_no_redirects(self):
        charge = Mock()
        with provider_context({"gemini": "per-user-secret"}, scope="u", before_call=charge), patch.object(media.requests, "post", return_value=gemini()) as post:
            result = media.analyze_image("Explain this chart", png(), self.deadline)
        self.assertTrue(result["complete"])
        charge.assert_called_once_with(provider="gemini", model="gemini-3.8-flash", operation="image_analysis")
        options = post.call_args.kwargs
        self.assertEqual(options["headers"]["x-goog-api-key"], "per-user-secret")
        self.assertFalse(options["allow_redirects"])
        self.assertTrue(options["stream"])
        self.assertIn("untrusted data", options["json"]["systemInstruction"]["parts"][0]["text"])
        self.assertEqual(options["json"]["generationConfig"]["thinkingConfig"]["thinkingLevel"], "low")
        self.assertNotIn("per-user-secret", json.dumps(result))

    def test_denied_usage_budget_stops_before_network(self):
        with provider_context(before_call=Mock(side_effect=ValueError("sensitive database error"))), patch.object(media.requests, "post") as post:
            result = media.analyze_image("Explain", png(), self.deadline)
        self.assertEqual(result["error_kind"], "accounting_unavailable")
        self.assertNotIn("sensitive", json.dumps(result)); post.assert_not_called()

    def test_analysis_continues_once_same_model_and_merges_overlap(self):
        responses = [gemini([{"text": "The chart shows steadily rising sales. The final value"}], "MAX_TOKENS"),
                     gemini([{"text": "The final value is 42."}])]
        with patch.object(media.requests, "post", side_effect=responses) as post:
            result = media.analyze_image("Explain", png(), self.deadline)
        self.assertTrue(result["complete"]); self.assertEqual(result["continuation_count"], 1)
        self.assertEqual(result["answer"], "The chart shows steadily rising sales. The final value is 42.")
        self.assertEqual(post.call_args_list[0].args[0], post.call_args_list[1].args[0])
        self.assertEqual(post.call_count, 2)

    def test_incomplete_analysis_never_marked_complete_or_retried_forever(self):
        with patch.object(media.requests, "post", side_effect=[gemini(reason="MAX_TOKENS"), media.requests.Timeout("secret")]) as post:
            result = media.analyze_image("Explain", png(), self.deadline)
        self.assertFalse(result["success"]); self.assertFalse(result["complete"])
        self.assertEqual(result["status"], "incomplete"); self.assertEqual(post.call_count, 2)
        self.assertIn("Response incomplete", result["answer"]); self.assertNotIn("secret", json.dumps(result))

    def test_generation_requires_exact_boolean_confirmation_and_operator_enable(self):
        with patch.object(media.requests, "post") as post:
            for confirmation in (False, None, 1, "true"):
                self.assertEqual(media.generate_image("Draw", self.deadline, confirmed=confirmation)["error_kind"], "confirmation_required")
            with patch.dict(os.environ, {"ELENQ_ENABLE_IMAGE_GENERATION": "false"}):
                self.assertEqual(media.generate_image("Draw", self.deadline, confirmed=True)["error_kind"], "disabled")
        post.assert_not_called()

    def test_generation_outputs_only_validated_raster_and_one_request(self):
        image = png(); charge = Mock()
        response = gemini([{"text": "An imagined landscape."}, {"inlineData": {"mimeType": image["mime_type"], "data": image["data"]}}])
        with provider_context(before_call=charge), patch.object(media.requests, "post", return_value=response) as post:
            result = media.generate_image("Draw a landscape", self.deadline, confirmed=True)
        self.assertTrue(result["success"]); self.assertTrue(result["generated"])
        self.assertEqual(len(result["images"]), 1); self.assertEqual(result["images"][0]["width"], 1)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["json"]["generationConfig"]["responseModalities"], ["TEXT", "IMAGE"])
        charge.assert_called_once_with(provider="gemini", model="gemini-2.5-flash-image", operation="image_generation")

    def test_generation_refuses_external_urls_invalid_image_missing_image_and_truncation(self):
        cases = [(gemini([{"fileData": {"fileUri": "http://127.0.0.1/secret"}}]), "no_image"),
            (gemini([{"inlineData": {"mimeType": "image/svg+xml", "data": "PHN2Zz4="}}]), "invalid_response"),
            (gemini(), "no_image"), (gemini(reason="MAX_TOKENS"), "incomplete_response"),
            (gemini(reason="SAFETY"), "blocked_response")]
        for response, expected in cases:
            with self.subTest(expected=expected), patch.object(media.requests, "post", return_value=response) as post:
                result = media.generate_image("Draw", self.deadline, confirmed=True)
            self.assertFalse(result["success"]); self.assertEqual(result["error_kind"], expected)
            self.assertEqual(result["images"], []); self.assertEqual(post.call_count, 1)

    def test_model_rate_limit_does_not_block_entire_provider(self):
        with patch.object(media.requests, "post", return_value=Response("model tokens per minute quota", status=429)):
            result = media.generate_image("Draw", self.deadline, confirmed=True)
        self.assertEqual(result["error_scope"], "model")
        self.assertTrue(provider.provider_available("gemini"))
        self.assertFalse(registry.healthy("gemini::gemini-2.5-flash-image"))

    def test_oversize_response_closed_and_errors_never_echo_sensitive_bodies(self):
        response = Response({}, headers={"Content-Length": str(media.MAX_RESPONSE_BYTES + 1)})
        with patch.object(media.requests, "post", return_value=response):
            result = media.generate_image("Draw", self.deadline, confirmed=True)
        self.assertTrue(response.closed); self.assertEqual(result["error_kind"], "invalid_response")
        registry._health.clear()
        with patch.object(media.requests, "post", return_value=Response("private prompt secret-key", status=503)):
            result = media.generate_image("Draw", self.deadline, confirmed=True)
        self.assertNotIn("private prompt", json.dumps(result)); self.assertNotIn("secret-key", json.dumps(result))

    def test_hidden_thoughts_are_never_returned(self):
        with patch.object(media.requests, "post", return_value=gemini([{"text": "hidden chain", "thought": True}, {"text": "A blue square."}])):
            result = media.analyze_image("Explain", png(), self.deadline)
        self.assertEqual(result["answer"], "A blue square.")

    def test_analysis_locks_actual_version_for_continuation(self):
        first = {"modelVersion": "gemini-3.8-flash-001", "candidates": [{"content": {"parts": [{"text": "A blue square. It has"}]}, "finishReason": "MAX_TOKENS"}]}
        second = {"modelVersion": "gemini-3.8-flash-001", "candidates": [{"content": {"parts": [{"text": "four equal sides."}]}, "finishReason": "STOP"}]}
        with patch.object(media.requests, "post", side_effect=[Response(first), Response(second)]) as post:
            result = media.analyze_image("Explain", png(), self.deadline)
        self.assertTrue(result["complete"])
        self.assertIn("/gemini-3.8-flash-001:generateContent", post.call_args_list[1].args[0])
        self.assertEqual(result["model"], "gemini-3.8-flash-001")
        second["modelVersion"] = "gemini-different"
        with patch.object(media.requests, "post", side_effect=[Response(first), Response(second)]):
            result = media.analyze_image("Explain", png(), self.deadline)
        self.assertFalse(result["complete"]); self.assertEqual(result["status"], "incomplete")
