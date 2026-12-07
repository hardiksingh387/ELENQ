"""Request-local credentials and accounting, inherited explicitly by worker threads.

Keys never enter model messages, result objects or logs. ContextVars prevent one
user's connections from leaking into another concurrent Flask request.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib


@dataclass(frozen=True)
class ProviderContext:
    credentials: dict = field(default_factory=dict)
    scope: str = "shared"
    before_call: object = None
    allow_shared: bool = True


_current = ContextVar("elenq_provider_context", default=ProviderContext())


@contextmanager
def provider_context(credentials=None, scope="shared", before_call=None, allow_shared=True):
    keys = {provider: value.strip() for provider, value in (credentials or {}).items()
            if provider in ("openrouter", "groq", "gemini", "mistral")
            and isinstance(value, str) and value.strip()}
    token = _current.set(ProviderContext(keys, str(scope), before_call, bool(allow_shared)))
    try:
        yield
    finally:
        _current.reset(token)


def effective_credentials(shared):
    context = _current.get()
    result = dict(shared) if context.allow_shared else {}
    result.update(context.credentials)
    return result


def health_scope(provider):
    context = _current.get()
    key = context.credentials.get(provider)
    if key:
        # Rotation starts fresh health without retaining the actual key.
        fingerprint = hashlib.sha256(key.encode()).hexdigest()[:16]
        return "user:" + context.scope + ":" + fingerprint
    return "shared"


def before_network_call(provider, model=None, operation="completion"):
    callback = _current.get().before_call
    if callback is not None:
        callback(provider=provider, model=model, operation=operation)
