"""Bounded catalog discovery and credential-scoped health for model selection."""
import logging
import math
import re
import threading
import time

import requests
from urllib3.util import Timeout

from config import (MODEL_CATALOG_CACHE_SECONDS, MODEL_COOLDOWN_DEAD,
                    MODEL_COOLDOWN_EMPTY, MODEL_COOLDOWN_RATE_LIMIT,
                    MODEL_COOLDOWN_TIMEOUT, RESTRICTED_MODEL_IDS, ROLE_PREFERENCES)
from provider_manager import (canonical_model_identity, make_handle, parse_handle,
                              provider_available, provider_enabled, provider_status,
                              register_output_cap, _read_response)
from runtime_context import health_scope

log = logging.getLogger(__name__)
MODELS_URL = "https://openrouter.ai/api/v1/models"
_cache = {"fetched_at": 0.0, "attempted_at": 0.0, "models": []}
_health = {}
_lock = threading.RLock()
_refresh_lock = threading.Lock()

EXTERNAL_MODELS = [
    {"id": "groq::openai/gpt-oss-120b", "provider": "groq", "family": "gpt-oss", "name": "Groq · GPT-OSS 120B", "context_length": 131072},
    {"id": "groq::qwen/qwen3.8-27b", "provider": "groq", "family": "qwen", "name": "Groq · Qwen 3.8 27B", "context_length": 131042},
    {"id": "groq::openai/gpt-oss-20b", "provider": "groq", "family": "gpt-oss", "name": "Groq · GPT-OSS 20B", "context_length": 131072},
    {"id": "gemini::gemini-3.6-flash", "provider": "gemini", "family": "gemini", "name": "Google · Gemini 3.6 Flash", "context_length": 1000000},
    {"id": "mistral::mistral-small-latest", "provider": "mistral", "family": "mistral", "name": "Mistral · Small Latest", "context_length": 32000},
    {'id': 'gemini::gemini-3.8-flash', 'provider': 'gemini', 'family': 'gemini', 'name': 'Gemini 3.8 Flash', 'context_length': 1000000},
    {'id': 'gemini::gemini-3.7-flash', 'provider': 'gemini', 'family': 'gemini', 'name': 'Gemini 3.7 Flash', 'context_length': 1000000},
    {'id': 'gemini::gemini-3.5-flash', 'provider': 'gemini', 'family': 'gemini', 'name': 'Gemini 3.5 Flash', 'context_length': 1000000},
    {'id': 'gemini::gemini-3.5-flash-lite', 'provider': 'gemini', 'family': 'gemini', 'name': 'Gemini 3.5 Flash Lite', 'context_length': 1000000},
    {'id': 'gemini::gemini-3.1-flash-lite', 'provider': 'gemini', 'family': 'gemini', 'name': 'Gemini 3.1 Flash Lite', 'context_length': 1000000},
    {'id': 'mistral::mistral-medium-3-5', 'provider': 'mistral', 'family': 'mistral', 'name': 'Mistral Medium 3.5', 'context_length': 256000},
    {'id': 'mistral::mistral-large-2512', 'provider': 'mistral', 'family': 'mistral', 'name': 'Mistral Large 3', 'context_length': 256000},
    {'id': 'mistral::ministral-14b-2512', 'provider': 'mistral', 'family': 'ministral', 'name': 'Ministral 3 14B', 'context_length': 256000},
    {'id': 'mistral::ministral-8b-2512', 'provider': 'mistral', 'family': 'ministral', 'name': 'Ministral 3 8B', 'context_length': 256000},
    {'id': 'mistral::ministral-3b-2512', 'provider': 'mistral', 'family': 'ministral', 'name': 'Ministral 3 3B', 'context_length': 256000},
]
MULTI_PROVIDER_ROLE_PREFERENCES = {
    "direct": ["groq::openai/gpt-oss-20b", "groq::qwen/qwen3.8-27b", "mistral::ministral-3b-2512", "gemini::gemini-3.1-flash-lite"],
    "council": ["groq::openai/gpt-oss-120b", "gemini::gemini-3.1-flash-lite", "deepseek/deepseek-v4-flash-0731:free", "mistral::mistral-small-latest", "groq::qwen/qwen3.8-27b", "groq::openai/gpt-oss-20b"],
    "analyzer": ["groq::openai/gpt-oss-120b", "groq::qwen/qwen3.8-27b", "gemini::gemini-3.1-flash-lite", "mistral::ministral-14b-2512", "groq::openai/gpt-oss-20b"],
    "synthesis": ["gemini::gemini-3.1-flash-lite", "groq::openai/gpt-oss-120b", "groq::qwen/qwen3.8-27b", "mistral::mistral-small-latest"],
}


def _num(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _free(model):
    pricing = model.get("pricing", {})
    return (isinstance(pricing, dict) and _num(pricing.get("prompt")) == 0
            and _num(pricing.get("completion")) == 0
            and _num(pricing.get("request", 0)) == 0)


def _family_from_openrouter_id(model_id):
    lowered = model_id.lower()
    for family in ("gpt-oss", "deepseek", "gemini", "gemma", "qwen", "nemotron", "glm", "mistral", "llama", "gpt"):
        if family in lowered:
            return family
    return lowered.split("/", 1)[0]


def _usable(model):
    model_id = model.get("id")
    if not isinstance(model_id, str) or not canonical_model_identity(model_id):
        return False
    text = " ".join(str(model.get(key, "")) for key in ("id", "name", "description")).lower()
    if any(word in text for word in ("embedding", "rerank", "transcription", "speech-to-text",
                                     "text-to-speech", "text-to-audio", "text-to-image", "text-to-video",
                                     "music generation", "audio generation", "lyria", "clip-preview",
                                     "moderation", "content safety", "content-safety",
                                     "safety classifier", "image generation", "video generation", "agentic harness")):
        return False
    architecture = model.get("architecture", {})
    out_mods = architecture.get("output_modalities", []) if isinstance(architecture, dict) else []
    return (isinstance(architecture, dict) and "text" in architecture.get("input_modalities", [])
            and "text" in out_mods and "audio" not in out_mods)


def _external_models():
    return [dict(model) for model in EXTERNAL_MODELS if provider_enabled(model["provider"])]


def _visible_catalog():
    # Cache holds public model metadata only, never user availability or keys.
    with _lock:
        models = [dict(model) for model in _cache["models"] if model.get("provider") == "openrouter"]
    models.extend(_external_models())
    return [model for model in models if provider_enabled(model["provider"])]


def _refresh_free_models(force=False, deadline=None):
    """Single-flight public catalog refresh; preserve last good catalog on outage.

    A registry GET is metadata discovery and does not spend inference quota.
    Forced diagnostics remain throttled to one fetch per minute.
    """
    now = time.time()
    deadline = now + 4 if deadline is None else deadline
    with _lock:
        fresh = now - _cache["fetched_at"] < MODEL_CATALOG_CACHE_SECONDS
        recently_tried = now - _cache.get("attempted_at", 0) < 60
    if (not provider_available("openrouter") or (fresh and not force) or recently_tried
            or deadline - now < 1.0 or not _refresh_lock.acquire(blocking=False)):
        return _visible_catalog()
    try:
        with _lock:
            _cache["attempted_at"] = now
        timeout = min(4.0, deadline - now - 0.2)
        response = requests.get(MODELS_URL, timeout=Timeout(total=timeout, connect=min(2, timeout), read=timeout),
                                stream=True, allow_redirects=False)
        body = _read_response(response, min(deadline, now + 4), max_bytes=8_000_000)
        if response.status_code != 200:
            raise ValueError("catalog_http_error")
        import json
        payload = json.loads(body)
        entries = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            raise ValueError("catalog_shape")
        models = []
        for raw in entries[:10000]:
            if (not isinstance(raw, dict) or raw.get("id") in RESTRICTED_MODEL_IDS
                    or not _free(raw) or not _usable(raw)):
                continue
            model_id = raw["id"]
            models.append({"id": model_id, "provider": "openrouter",
                           "family": _family_from_openrouter_id(model_id),
                           "name": re.sub(r"[\x00-\x1f<>]", "", str(raw.get("name", model_id)))[:160],
                           "context_length": max(0, int(_num(raw.get("context_length")) or 0)),
                           "image_pricing_free": _num(raw["pricing"].get("image", 0)) == 0,
                           "input_modalities": [item for item in raw["architecture"].get("input_modalities", [])
                                                if item in ("text", "image")],
                           "output_modalities": [item for item in raw["architecture"].get("output_modalities", [])
                                                 if item == "text"]})
            metadata = raw.get("top_provider", {})
            if isinstance(metadata, dict):
                register_output_cap(model_id, metadata.get("max_completion_tokens"))
        if not models:
            raise ValueError("catalog_empty")
        with _lock:
            _cache.update(models=models, fetched_at=time.time())
        log.info("MODEL REGISTRY: %s free OpenRouter models loaded", len(models))
    except (requests.RequestException, ValueError, TypeError, OverflowError):
        log.warning("MODEL REGISTRY: refresh unavailable; retaining cached catalog")
    finally:
        _refresh_lock.release()
    return _visible_catalog()



from concurrent.futures import ThreadPoolExecutor, TimeoutError as CatalogWaitTimeout
import contextvars

_catalog_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="elenq-catalog")
_catalog_future = None
_catalog_dispatch_lock = threading.Lock()


def refresh_free_models(force=False, deadline=None):
    """Bound optional metadata discovery independently of inference time.

    Requests timeouts cannot bound OS DNS resolution. At most one metadata job
    may remain in flight; callers immediately reuse cached/static candidates
    after a short wait. Public metadata only is cached, never account keys.
    """
    global _catalog_future
    now = time.time()
    deadline = now + 4 if deadline is None else deadline
    with _lock:
        fresh = now - _cache["fetched_at"] < MODEL_CATALOG_CACHE_SECONDS
        recently_tried = now - _cache.get("attempted_at", 0) < 60
    if (not provider_available("openrouter") or (fresh and not force)
            or deadline - now < 1 or recently_tried):
        return _visible_catalog()
    with _catalog_dispatch_lock:
        if _catalog_future is None or _catalog_future.done():
            _catalog_future = _catalog_executor.submit(
                contextvars.copy_context().run, _refresh_free_models, force,
                min(deadline, now + 4))
        future = _catalog_future
    try:
        future.result(timeout=max(0, min(1.5, deadline - time.time() - .2)))
    except CatalogWaitTimeout:
        log.info("MODEL REGISTRY: metadata still loading; using cached/static candidates")
    except Exception:
        log.warning("MODEL REGISTRY: metadata unavailable; using cached/static candidates")
    return _visible_catalog()


def cached_vision_models():
    """Free image-input models explicitly advertised by the public catalog.

    No network or inferred capabilities here: a cold catalog simply contributes
    no backup. The ordinary registry refresh populates these safe metadata.
    """
    return [model for model in _visible_catalog()
            if model.get("provider") == "openrouter"
            and model.get("image_pricing_free") is True
            and "image" in model.get("input_modalities", [])
            and "text" in model.get("output_modalities", [])
            and healthy(model["id"])]


def _health_key(model_id):
    return health_scope(parse_handle(model_id)[0]), model_id


def mark_model_success(model_id):
    if model_id:
        with _lock:
            _health[_health_key(model_id)] = {"blocked_until": 0.0, "last_error": None, "last_success": time.time()}


def mark_model_failure(model_id, error):
    if not model_id:
        return
    if isinstance(error, dict):
        if error.get("error_scope") in ("request", "provider"):
            return
        kind = error.get("error_kind", "model_failure")
        cooldown = error.get("retry_after")
    else:
        # Compatibility for old integrations; do not keep raw provider text.
        text = str(error).lower()
        kind = "model_rate_limit" if "429" in text or "rate limit" in text else "model_failure"
        if "timeout" in text or "timed out" in text:
            kind = "timeout"
        cooldown = None
    defaults = {"model_rate_limit": MODEL_COOLDOWN_RATE_LIMIT, "timeout": MODEL_COOLDOWN_TIMEOUT,
                "empty_response": MODEL_COOLDOWN_EMPTY, "model_unavailable": MODEL_COOLDOWN_DEAD,
                "transient": 30, "connection": 20, "incomplete_response": 20}
    cooldown = _num(cooldown)
    cooldown = max(1, min(cooldown if cooldown is not None else defaults.get(kind, 30), 3600))
    with _lock:
        key = _health_key(model_id)
        previous = _health.get(key, {})
        _health[key] = {"blocked_until": time.time() + cooldown, "last_error": kind,
                        "last_success": previous.get("last_success")}
    log.info("MODEL COOLDOWN: %s | %s | %ss", model_id, kind, int(cooldown))


def healthy(model_id):
    with _lock:
        state = _health.get(_health_key(model_id), {})
        if time.time() < state.get("blocked_until", 0):
            return False
    return provider_available(parse_handle(model_id)[0])


def _preferred_ids(role):
    first,second=(ROLE_PREFERENCES,MULTI_PROVIDER_ROLE_PREFERENCES) if role=="direct" else (MULTI_PROVIDER_ROLE_PREFERENCES,ROLE_PREFERENCES)
    return list(dict.fromkeys(first.get(role, []) + second.get(role, [])))


def select_models(role, count=3, exclude=None, deadline=None):
    count = max(0, min(int(count), 20))
    excluded = set(exclude or [])
    excluded_identities = {canonical_model_identity(item) for item in excluded}
    preferences = _preferred_ids(role)
    models = refresh_free_models(deadline=deadline)
    candidates = [model for model in models if model["id"] not in excluded
                  and canonical_model_identity(model["id"]) not in excluded_identities
                  and canonical_model_identity(model["id"]) and healthy(model["id"])]
    candidates.sort(key=lambda model: (preferences.index(model["id"]) if model["id"] in preferences else 1000,
                                      -model.get("context_length", 0), model["id"]))
    selected, providers, families, identities = [], set(), set(), set()
    # The first five are opening candidates: prefer providers, then families.
    opening_count = min(count, 5)
    for strictness in (3, 2, 1, 0):
        for model in candidates:
            identity = canonical_model_identity(model["id"])
            if len(selected) >= opening_count:
                break
            if identity in identities:
                continue
            if strictness >= 2 and model["provider"] in providers:
                continue
            if strictness in (3, 1) and model.get("family") in families:
                continue
            selected.append(model["id"])
            providers.add(model["provider"])
            families.add(model.get("family"))
            identities.add(identity)
    # Balance the reserve catalog too, so a large catalog from one provider
    # cannot hide all of the backups available on the other three providers.
    while len(selected) < count:
        remaining = [m for m in candidates if canonical_model_identity(m["id"]) not in identities]
        if not remaining:
            break
        usage = {p: sum(parse_handle(h)[0] == p for h in selected) for p in providers}
        model = min(remaining, key=lambda m: usage.get(m["provider"], 0))
        selected.append(model["id"])
        identities.add(canonical_model_identity(model["id"]))
        providers.add(model["provider"])
    return selected


def registry_summary():
    models = refresh_free_models()
    return {"total_models": len(models), "providers": provider_status(),
            "healthy_models": sum(healthy(model["id"]) for model in models),
            "council_pool": select_models("council", count=20),
            **{role: select_models(role, count=6) for role in ("direct", "council", "analyzer", "synthesis")}}


def cached_model_health():
    """Caller-scoped diagnostics using cached metadata only; never performs HTTP."""
    result=[]
    for model in _visible_catalog()[:100]:
        handle=model["id"]
        with _lock:
            state=dict(_health.get(_health_key(handle), {}))
        result.append({"model":handle,"provider":model["provider"],"available":healthy(handle),
                       "observed":bool(state),"last_error":state.get("last_error"),
                       "cooldown_seconds":max(0,round(state.get("blocked_until",0)-time.time()))})
    return result
