"""Backend-only provider transport with bounded requests and scoped breakers.

Never log or return raw provider error bodies or exception messages: they may
contain request text, account details, or secrets. Public errors are fixed text.
"""
import json
import logging
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests
from dotenv import load_dotenv
from urllib3.util import Timeout
from storage import QuotaExceeded
from runtime_context import before_network_call, effective_credentials, health_scope

load_dotenv()
log = logging.getLogger(__name__)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "").strip()
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
PROVIDERS = ("openrouter", "groq", "gemini", "mistral")
MAX_RESPONSE_BYTES = 2_000_000
_MODEL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")
_state_lock = threading.RLock()
_provider_state = {
    provider: {"blocked_until": 0.0, "reason": None, "reset_at": 0.0}
    for provider in PROVIDERS
}
_model_output_caps = {}
_scoped_provider_state = {}
_DEFAULT_OUTPUT_CAPS = {provider: 4096 for provider in PROVIDERS}


def make_handle(provider, model):
    return model if provider == "openrouter" else f"{provider}::{model}"


def parse_handle(handle):
    if not isinstance(handle, str):
        return "", ""
    if "::" in handle:
        provider, model = handle.split("::", 1)
        return provider.strip().lower(), model.strip()
    return "openrouter", handle.strip()


def _valid_model(model):
    return isinstance(model, str) and bool(_MODEL_PATTERN.fullmatch(model)) and ".." not in model


def canonical_model_identity(handle):
    """Underlying model identity, independent of provider and free alias.

    Model size/version remain significant. Unresolved routers do not count as
    identities. Unknown aliases cannot be reliably equated with model versions.
    """
    provider, model = parse_handle(handle)
    if provider not in PROVIDERS or not _valid_model(model):
        return ""
    model = model.casefold().removeprefix("models/").removesuffix(":free")
    if model in ("openrouter/free", "openrouter/auto", "free", "auto"):
        return ""
    return model.rsplit("/", 1)[-1]


def _keys():
    return effective_credentials({"openrouter": OPENROUTER_API_KEY, "groq": GROQ_API_KEY,
                                  "gemini": GEMINI_API_KEY, "mistral": MISTRAL_API_KEY})


def provider_key(provider):
    """Backend transport helper; never serialize its return value."""
    return _keys().get(provider, "")


def _state(provider):
    scope = health_scope(provider)
    if scope == "shared":
        return _provider_state[provider]
    return _scoped_provider_state.setdefault((scope, provider),
        {"blocked_until": 0.0, "reason": None, "reset_at": 0.0})


def provider_enabled(provider):
    return bool(_keys().get(provider))


def _refresh_provider_state(provider):
    state = _state(provider) if provider in PROVIDERS else None
    if state and state["blocked_until"] <= time.time():
        state.update(blocked_until=0.0, reset_at=0.0, reason=None)


def provider_available(provider):
    if provider not in _provider_state or not provider_enabled(provider):
        return False
    with _state_lock:
        _refresh_provider_state(provider)
        return time.time() >= _state(provider)["blocked_until"]


def provider_status():
    with _state_lock:
        result = {}
        for provider in PROVIDERS:
            _refresh_provider_state(provider)
            result[provider] = {**_state(provider),
                                "enabled": provider_enabled(provider),
                                "available": provider_available(provider)}
        return result


def _block_provider(provider, seconds, reason, reset_at=0.0):
    with _state_lock:
        state = _state(provider)
        until = max(time.time() + max(1, seconds), reset_at)
        state.update(blocked_until=max(state["blocked_until"], until),
                     reason=reason, reset_at=reset_at)
    log.warning("PROVIDER BLOCK: %s | %s", provider, reason)


def register_output_cap(handle, cap):
    try:
        cap = int(cap)
    except (ValueError, TypeError, OverflowError):
        return
    if 1 <= cap <= 1_000_000:
        with _state_lock:
            _model_output_caps[handle] = cap


def _effective_max_tokens(provider, model, requested):
    try:
        requested = int(requested)
    except (ValueError, TypeError, OverflowError):
        requested = 1200
    cap = _DEFAULT_OUTPUT_CAPS.get(provider, 1200)
    if provider == "groq" and model.lower().startswith("qwen/"):
        cap = min(cap, 900)
    with _state_lock:
        cap = min(cap, _model_output_caps.get(make_handle(provider, model), cap))
    return max(1, min(max(1, requested), cap))


def _remaining(deadline):
    try:
        return max(0.0, float(deadline) - time.time())
    except (ValueError, TypeError, OverflowError):
        return 0.0


def _safe_timeout(deadline, requested):
    remaining = _remaining(deadline) - 0.2
    if remaining < 0.3:
        return None
    budget = min(max(0.3, float(requested)), remaining)
    return Timeout(total=budget, connect=min(3.0, budget), read=budget)


def _read_response(response, deadline, max_bytes=MAX_RESPONSE_BYTES):
    """Bound decompressed bytes and check the phase deadline between chunks.

    Socket timeouts are not hard process cancellation; callers reserve time
    for synthesis and never extend a phase deadline after an error.
    """
    chunks, size = [], 0
    try:
        length = response.headers.get("Content-Length")
        if length and int(length) > max_bytes:
            raise ValueError("response_too_large")
        for chunk in response.iter_content(chunk_size=16_384):
            if _remaining(deadline) <= 0:
                raise requests.exceptions.Timeout()
            size += len(chunk)
            if size > max_bytes:
                raise ValueError("response_too_large")
            chunks.append(chunk)
        return b"".join(chunks).decode("utf-8", errors="replace")
    finally:
        response.close()


def _retry_seconds(headers, default=60):
    value = headers.get("Retry-After", headers.get("retry-after", ""))
    try:
        seconds = float(value)
    except (ValueError, TypeError):
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            seconds = default
    if not math.isfinite(seconds):
        seconds = default
    return max(1.0, min(seconds, 3600.0))


def _error_metadata(body):
    try:
        data = json.loads(body)
        error = data.get("error", {}) if isinstance(data, dict) else {}
        metadata = error.get("metadata", {}) if isinstance(error, dict) else {}
        return metadata if isinstance(metadata, dict) else {}
    except (ValueError, TypeError):
        return {}


def _openrouter_daily_limit(response, body_text):
    text = (body_text or "").lower()
    if "free-models-per-day" not in text and "openrouter_free_tier_daily" not in text:
        return False, 0.0
    nested = _error_metadata(body_text).get("headers", {})
    nested = nested if isinstance(nested, dict) else {}
    raw = response.headers.get("X-RateLimit-Reset") or nested.get("X-RateLimit-Reset")
    try:
        reset_at = float(raw)
        if reset_at > 10_000_000_000:
            reset_at /= 1000
        if not math.isfinite(reset_at) or reset_at <= time.time():
            raise ValueError()
        reset_at = min(reset_at, time.time() + 172800)
    except (TypeError, ValueError, OverflowError):
        tomorrow = datetime.now(timezone.utc).date() + timedelta(days=1)
        reset_at = datetime.combine(tomorrow, datetime.min.time(), timezone.utc).timestamp()
    return True, reset_at


def _is_model_request_limit(provider, body_text):
    text = (body_text or "").lower()
    explicit = ("request too large", "context length exceeded", "context_length_exceeded",
                "maximum context length", "expected output tokens exceed",
                "requested output tokens exceed", "weight_exceeds_budget")
    if any(marker in text for marker in explicit):
        return True
    if any(marker in text for marker in ("max_tokens", "max_completion_tokens", "maxoutputtokens")):
        return any(word in text for word in ("exceed", "too large", "must be", "maximum"))
    # Expected output ALONE exceeding a limit differs from prior model usage.
    numbers = re.search(r"limit\D{0,8}(\d[\d,]*)\D{0,30}requested\D{0,8}(\d[\d,]*)", text)
    if provider == "groq" and "output" in text and numbers:
        limit, requested = (int(value.replace(",", "")) for value in numbers.groups())
        return requested > limit
    return False


def classify_provider_error(provider, status, body_text, headers=None):
    """Return fixed messages and scope; raw bodies stay private and ephemeral."""
    headers = headers or {}
    text = (body_text or "").lower()
    limit_source = str(_error_metadata(body_text or "").get("limit_source", ""))
    retry_after = _retry_seconds(headers)
    kind, scope, message = "http_error", "model", "Provider rejected this model request."
    if _is_model_request_limit(provider, body_text):
        kind, scope, message = "request_limit", "request", "Request exceeds this model's token or context limit."
        retry_after = 0
    elif status == 429:
        kind, scope, message = "model_rate_limit", "model", "This model is temporarily rate limited."
        provider_markers = ("free-models-per-min", "account-wide", "account wide",
                            "all models", "provider-wide", "openrouter_free_tier_daily")
        if any(marker in text for marker in provider_markers):
            kind, scope, message = "provider_rate_limit", "provider", "Provider account is temporarily rate limited."
    elif status == 401:
        kind, scope, message = "authentication", "provider", "Provider authentication failed."
        retry_after = 300
    elif status in (403, 404):
        kind, scope, message = "model_unavailable", "model", "Model is unavailable or not permitted."
        retry_after = 1800
    elif status == 402 and limit_source == "openrouter_key_limit":
        kind, scope, message = "account_quota", "provider", "Provider key quota is exhausted."
        retry_after = 300
    elif status == 402:
        kind, scope, message = "request_budget", "request", "Provider cannot accept this request within the account budget."
        retry_after = 0
    elif status in (500, 502, 503, 504):
        kind, scope, message = "transient", "model", "This model is temporarily unavailable."
        retry_after = min(retry_after, 30)
        if "provider-wide" in text or "all models" in text:
            scope = "provider"
    elif status in (400, 413, 422):
        kind, scope, message = "invalid_request", "request", "Provider could not accept this request format."
        retry_after = 0
    elif 300 <= status < 400:
        kind, scope, message = "redirect_rejected", "request", "Unexpected provider redirect rejected."
        retry_after = 0
    return {"success": False, "error": message, "error_kind": kind,
            "error_scope": scope, "status_code": status, "retry_after": retry_after}


def _http_error(provider, response, body):
    if provider == "openrouter" and response.status_code == 429:
        daily, reset_at = _openrouter_daily_limit(response, body)
        if daily:
            seconds = max(1, reset_at - time.time())
            _block_provider(provider, seconds, "openrouter_free_tier_daily", reset_at)
            return {"success": False, "error": "OpenRouter free daily quota is exhausted.",
                    "error_kind": "daily_quota", "error_scope": "provider",
                    "status_code": 429, "retry_after": seconds, "provider_blocked": True}
    result = classify_provider_error(provider, response.status_code, body, response.headers)
    if result["error_scope"] == "provider":
        _block_provider(provider, result["retry_after"], result["error_kind"])
        result["provider_blocked"] = True
    return result


def _openai_text(data):
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return "", None
    choice = choices[0]
    message = choice.get("message")
    message = message if isinstance(message, dict) else {}
    content = message.get("content")
    if isinstance(content, list):
        content = "\n".join(part["text"] for part in content
                            if isinstance(part, dict) and isinstance(part.get("text"), str))
    return content.strip() if isinstance(content, str) else "", choice.get("finish_reason")


def _gemini_payload(messages, temperature, max_tokens):
    system, contents = [], []
    for message in messages:
        content = message["content"]
        if message["role"] == "system":
            system.append({"text": content})
            continue
        role = "model" if message["role"] == "assistant" else "user"
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"].append({"text": content})
        else:
            contents.append({"role": role, "parts": [{"text": content}]})
    payload = {"contents": contents, "generationConfig": {
        "temperature": temperature, "maxOutputTokens": max_tokens}}
    if system:
        payload["systemInstruction"] = {"parts": system}
    return payload


def _gemini_text(data):
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        return "", None
    candidate = candidates[0]
    content = candidate.get("content")
    content = content if isinstance(content, dict) else {}
    parts = content.get("parts")
    parts = parts if isinstance(parts, list) else []
    text = "\n".join(part["text"] for part in parts
                     if isinstance(part, dict) and isinstance(part.get("text"), str)
                     and not part.get("thought"))
    return text.strip(), candidate.get("finishReason")


def _post_json(provider, url, headers, payload, deadline, timeout):
    timeout_value = _safe_timeout(deadline, timeout)
    if timeout_value is None:
        return {"success": False, "error": "Phase deadline reached.",
                "error_kind": "deadline", "error_scope": "request"}
    # A denied reservation must stop failover too; do not expose DB errors.
    try:
        before_network_call(provider, payload.get("model"),
                            "search" if payload.get("tools") else "completion")
    except QuotaExceeded as error:
        return {"success":False,"error":str(error),"error_kind":"budget","error_scope":"request","budget_reason":error.code}
    except Exception:
        return {"success":False,"error":"Usage tracking is temporarily unavailable. Try again later.","error_kind":"accounting_unavailable","error_scope":"request"}
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=timeout_value,
                                 allow_redirects=False, stream=True)
        body = _read_response(response, deadline)
        if response.status_code != 200:
            return _http_error(provider, response, body)
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError()
        return {"success": True, "data": data}
    except requests.exceptions.Timeout:
        return {"success": False, "error": "Model request timed out.",
                "error_kind": "timeout", "error_scope": "model", "retry_after": 20}
    except requests.exceptions.RequestException:
        return {"success": False, "error": "Model connection failed.",
                "error_kind": "connection", "error_scope": "model", "retry_after": 20}
    except (TypeError, ValueError, OverflowError):
        return {"success": False, "error": "Provider response was invalid or too large.",
                "error_kind": "invalid_response", "error_scope": "model", "retry_after": 30}


def search_model(provider):
    name, default = (("ELENQ_OPENROUTER_SEARCH_MODEL", "openrouter/free") if provider == "openrouter"
                     else ("ELENQ_GEMINI_SEARCH_MODEL", "gemini-3.6-flash"))
    return os.getenv(name, default).strip()


def search_available(provider):
    from model_registry import healthy
    model = search_model(provider)
    return _valid_model(model) and provider_available(provider) and healthy(provider + "::" + model)


def _record_search_result(provider, model, result):
    from model_registry import mark_model_failure, mark_model_success
    if result.get("success"):
        mark_model_success(provider + "::" + model)
    else:
        mark_model_failure(provider + "::" + model, result)


def call_openrouter_search(messages, deadline, max_tokens=1600):
    """One bounded fixed-endpoint search. Never follow source URLs locally."""
    from config import WEB_SEARCH_ENGINE
    from safety import SYSTEM_SAFETY
    if not provider_available("openrouter"):
        return {"success": False, "error": "OpenRouter evidence service is unavailable.",
                "error_kind": "provider_unavailable", "error_scope": "provider"}
    model = os.getenv("ELENQ_OPENROUTER_SEARCH_MODEL", "openrouter/free").strip()
    if not _valid_model(model):
        return {"success": False, "error": "The search model setting is invalid.", "error_kind": "invalid_config"}
    if not search_available("openrouter"):
        return {"success": False, "error": "The search model is cooling down; try again later or supply a public URL.",
                "error_kind": "model_unavailable", "error_scope": "model"}
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_SAFETY}, *messages],
        "tools": [{"type": "openrouter:web_search", "parameters": {
            "engine": WEB_SEARCH_ENGINE, "max_uses": 1, "max_results": 6,
            "max_total_results": 6, "max_characters": 2000}}],
        "max_tool_calls": 1, "temperature": 0.1,
        "max_tokens": _effective_max_tokens("openrouter", model, max_tokens),
    }
    result = _post_json("openrouter", OPENROUTER_URL,
                        {"Authorization": "Bearer " + provider_key("openrouter"),
                         "Content-Type": "application/json"}, payload, deadline, 20)
    _record_search_result("openrouter", model, result)
    log.info("EVIDENCE SEARCH: openrouter | %s", "response_received" if result.get("success") else result.get("error_kind"))
    return result


def call_gemini_search(messages, deadline, max_tokens=2000):
    """Grounded text, not forced JSON: preserve provider citation metadata.

    Google controls search-query count inside this single charged request. There
    is no documented strict per-request search count limit; never invent one.
    """
    if not provider_available("gemini"):
        return {"success": False, "error": "Gemini search is unavailable.",
                "error_kind": "provider_unavailable", "error_scope": "provider"}
    model = os.getenv("ELENQ_GEMINI_SEARCH_MODEL", "gemini-3.6-flash").strip()
    if not _valid_model(model) or not model.startswith("gemini-"):
        return {"success": False, "error": "The search model setting is invalid.", "error_kind": "invalid_config"}
    if not search_available("gemini"):
        return {"success": False, "error": "The search model is cooling down; try again later or supply a public URL.",
                "error_kind": "model_unavailable", "error_scope": "model"}
    from safety import SYSTEM_SAFETY
    payload = _gemini_payload([{"role": "system", "content": SYSTEM_SAFETY}, *messages],
                              0.1, _effective_max_tokens("gemini", model, max_tokens))
    payload["tools"] = [{"google_search": {}}]
    if model.startswith("gemini-3"):
        level = "low" if model.startswith(("gemini-3.8", "gemini-3.7", "gemini-3.1-pro")) else "minimal"
        payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": level}
    result = _post_json("gemini", f"{GEMINI_BASE_URL}/{model}:generateContent",
                        {"x-goog-api-key": provider_key("gemini"), "Content-Type": "application/json"},
                        payload, deadline, 20)
    _record_search_result("gemini", model, result)
    log.info("EVIDENCE SEARCH: gemini | %s", "response_received" if result.get("success") else result.get("error_kind"))
    return result


def call_provider_model(handle, messages, deadline, temperature=0.3, max_tokens=1200,
                        timeout=10, reasoning_effort="minimal", json_mode=False):
    provider, model = parse_handle(handle)
    if provider not in PROVIDERS or not _valid_model(model):
        return {"success": False, "error": "Invalid provider/model handle.",
                "error_kind": "invalid_request", "error_scope": "request"}
    if (not isinstance(messages, list) or not messages or len(messages) > 40
            or any(not isinstance(item, dict) or item.get("role") not in ("user", "assistant", "system")
                   or not isinstance(item.get("content"), str) for item in messages)):
        return {"success": False, "error": "Invalid provider message data.",
                "error_kind": "invalid_request", "error_scope": "request"}
    if not provider_available(provider):
        return {"success": False, "error": "Provider is unconfigured or temporarily unavailable.",
                "error_kind": "provider_unavailable", "error_scope": "provider",
                "provider_blocked": provider_enabled(provider), "provider": provider}
    from safety import SYSTEM_SAFETY
    if not any(item["role"] == "system" and SYSTEM_SAFETY in item["content"] for item in messages):
        messages = [{"role": "system", "content": SYSTEM_SAFETY}, *messages]
    effective = _effective_max_tokens(provider, model, max_tokens)
    if effective != max_tokens:
        log.info("TOKEN CAP: %s | %s | %s -> %s", provider, model, max_tokens, effective)
    log.info("AI TRY: %s | %s", provider, model)
    headers = {"Content-Type": "application/json"}
    payload = {"model": model, "messages": messages, "temperature": temperature}
    if provider == "gemini":
        url = f"{GEMINI_BASE_URL}/{model}:generateContent"
        headers["x-goog-api-key"] = provider_key("gemini")
        payload = _gemini_payload(messages, temperature, effective)
        if model.startswith("gemini-3") and reasoning_effort in ("minimal", "none", "low"):
            level = "low" if model.startswith(("gemini-3.8", "gemini-3.7", "gemini-3.1-pro")) else "minimal"
            payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": level}
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
    else:
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers["Authorization"] = "Bearer " + _keys()[provider]
        url = {"openrouter": OPENROUTER_URL, "groq": GROQ_URL, "mistral": MISTRAL_URL}[provider]
        payload["max_tokens" if provider == "mistral" else "max_completion_tokens"] = effective
        if provider == "openrouter":
            payload["provider"] = {"allow_fallbacks": True}
            payload["reasoning"] = {"effort": reasoning_effort, "exclude": True}
        elif provider == "groq":
            payload["reasoning_format"] = "hidden"
            if model.startswith("qwen/"):
                payload["reasoning_effort"] = "none" if reasoning_effort in ("none", "minimal") else "low"
            elif model.startswith("openai/gpt-oss-"):
                payload["reasoning_effort"] = "low" if reasoning_effort in ("none", "minimal", "low") else "medium"
    started = time.time()
    result = _post_json(provider, url, headers, payload, deadline, timeout)
    if result.get("success"):
        data = result.pop("data")
        answer, reason = _gemini_text(data) if provider == "gemini" else _openai_text(data)
        actual = data.get("modelVersion" if provider == "gemini" else "model") or model
        actual = actual.removeprefix("models/") if isinstance(actual, str) else ""
        if not _valid_model(actual):
            result = {"success": False, "error": "Provider returned an invalid model identity.",
                      "error_kind": "invalid_response", "error_scope": "model"}
        elif not answer:
            result = {"success": False, "error": "Provider returned no visible answer.",
                      "error_kind": "empty_response", "error_scope": "model", "finish_reason": reason}
        elif str(reason).lower() in ("error", "content_filter", "safety", "recitation", "blocklist", "prohibited_content"):
            result = {"success": False, "error": "Provider did not finish a usable answer.",
                      "error_kind": "incomplete_response", "error_scope": "request", "finish_reason": reason}
        else:
            # Never change free routing into paid routing during continuation.
            if provider == "openrouter" and (model.endswith(":free") or model == "openrouter/free"):
                if actual != "openrouter/free" and not actual.endswith(":free"):
                    actual += ":free"
            actual_handle = make_handle(provider, actual)
            result = {"success": True, "answer": answer, "actual_model": actual_handle,
                      "actual_identity": canonical_model_identity(actual_handle),
                      "finish_reason": reason,
                      "truncated": str(reason).lower() in {"length", "max_tokens", "max_token", "max_output_tokens", "token_limit"}}
    result.update(requested_model=handle, provider=provider,
                  response_time=round(time.time() - started, 2),
                  requested_max_tokens=max_tokens, effective_max_tokens=effective)
    if result.get("success"):
        log.info("AI OK: %s | %s | %ss | finish=%s", provider,
                 result["actual_model"], result["response_time"], result.get("finish_reason"))
    else:
        log.warning("AI FAILED: %s | %s | %s | scope=%s", provider, model,
                    result.get("error_kind"), result.get("error_scope"))
    return result
