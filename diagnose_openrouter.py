"""Safe manual diagnostics. Offline by default; --live explicitly spends quota."""
import argparse
import json
import time
from provider_manager import call_provider_model, provider_status
from model_registry import registry_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send one real OpenRouter completion request (uses quota)")
    parser.add_argument("--catalog", action="store_true", help="Refresh public model metadata (network; no completion)")
    args = parser.parse_args()
    print("ELENQ provider diagnostics (no keys or raw errors are displayed)")
    print(json.dumps(provider_status(), indent=2))
    if args.catalog:
        print(json.dumps(registry_summary(), indent=2))
    if args.live:
        result = call_provider_model("openrouter/free", [{"role": "user", "content": "Reply only OK."}],
                                     time.time() + 15, temperature=0, max_tokens=16, timeout=10)
        print(json.dumps({key: result.get(key) for key in ("success", "actual_model", "error_kind", "error_scope", "finish_reason", "response_time")}, indent=2))
    else:
        print("No model request sent. Use --live only when you deliberately want to spend one request.")


if __name__ == "__main__":
    main()
