"""Nonsecret service settings; never changed by an ordinary browser user.

An operator-owned JSON override enables search without rewriting .env credentials.
Set ELENQ_SERVICE_SETTINGS_PATH to an empty string to ignore files (offline tests).
"""
import json
import os
from pathlib import Path


def _enabled_setting(name, variable):
    path = os.getenv("ELENQ_SERVICE_SETTINGS_PATH", str(Path(__file__).parent / "instance" / "settings.json"))
    if path:
        try:
            setting_file = Path(path)
            if setting_file.stat().st_size > 16384:
                return False
            data = json.loads(setting_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and type(data.get(name)) is bool:
                return data[name]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError):
            return False
    return os.getenv(variable, "false").strip().lower() in {"1", "true", "yes", "on"}


def web_search_enabled():
    return _enabled_setting('web_search_enabled', 'ELENQ_ENABLE_WEB_SEARCH')


def public_search_enabled():
    # Explicit operator opt-in: only bounded search queries go to DuckDuckGo.
    # Never turn on a new external destination just because AI quotas run out.
    return web_search_enabled() and _enabled_setting('public_search_enabled', 'ELENQ_PUBLIC_SEARCH_ENABLED')


def web_search_status():
    from provider_manager import provider_available, provider_enabled, search_available
    enabled = web_search_enabled()
    providers = [{"provider": name, "configured": provider_enabled(name), "available": search_available(name)}
                 for name in ("openrouter", "gemini")]
    return {"enabled": enabled, "providers": providers,
            "available": enabled and (public_search_enabled() or any(item["available"] for item in providers)),
            "public_search": {"configured": public_search_enabled(), "engine": "DuckDuckGo", "availability": "checked_on_request"},
            "public_page_reader": enabled,
            "note": "When explicitly enabled, public search sends a bounded query to DuckDuckGo without model quota. Page retrieval does not use AI quota. Provider-assisted verification may require credits. Availability is checked per request. Login-only social feeds and script-only pages cannot be read; citations do not prove truth."}
