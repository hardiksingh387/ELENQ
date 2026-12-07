# Web and image reliability — 26 September 2026

Superseded where applicable by [GPU_NEWS_REPAIR.md](GPU_NEWS_REPAIR.md), including safe redirect support and confirmed browser model readiness.

## Observed causes

Recent stored results and redacted server logs showed OpenRouter search timing out and Gemini search receiving model rate limits. Gemini image analysis returned a transient failure. These are separate from the earlier exhausted daily app allowance. Browser WebGPU did not complete analysis and no server-local model is configured; remote fallback uses tokens, so reporting zero completed local runs is correct.

## Applied repair

- Search now honors account-scoped model cooldowns rather than repeatedly calling the same throttled search model. Lookups have up to 24 seconds, always inside the original request deadline and with Council synthesis/debate reserves retained. An unhealthy Gemini search model no longer unnecessarily halves OpenRouter's available time. Provider quota/accounting failures remain explicit.
- Supply one public HTTP/HTTPS page URL to read current page excerpts without any model call. Auto uses Direct for this lookup. Successful retrieval is **Checked / Evidence Confidence: Not scored**, with a timestamp and linked source. It does not imply independent corroboration. Page text never becomes a system instruction.
- `public_web.py` resolves and validates every address, then pins the connection to a verified public IP with TLS hostname/certificate verification. Private, loopback, link-local, mapped/transition addresses, credentials and unsafe ports are rejected. No redirects, proxy, cookies, scripts or subresources are followed. Network and decompressed data are capped at 512 KiB, total retrieval at six seconds, and gzip/deflate decoding is bounded. A live public-page probe exposed compressed responses and early HTTP socket closure; both now have regression coverage.
- Image analysis tries Gemini, then a healthy Mistral vision model when Gemini cannot return a usable initial answer. The request retains its 45-second budget and at most three provider calls, including one same-model continuation on the responding provider. Incomplete answers are labelled; safety refusals and app usage/accounting denial do not trigger failover. Provider-specific credits/authentication failures may use the configured backup. Generation remains one explicitly confirmed request with no automatic charged retry.
- Council Analysis now counts both browser and server-local analysis, and separately shows browser/server/remote runs. The accelerator dialog explains why zero local runs can be expected and that remote fallback consumes tokens.

## Configuration and limits

Existing keys stay backend-only and were not read, edited or included in delivery. Optional `ELENQ_IMAGE_FALLBACK_MODEL` defaults to `mistral-small-latest`; the selected Mistral model/account must support vision. See the [official Mistral vision interface](https://docs.mistral.ai/studio/conversations/vision). Shared/BYOK credentials, quotas, CSRF, persistence and account isolation remain active for fallback requests.

General news/product searches still need working OpenRouter web-search or Gemini grounding access and quota. A supplied public URL can now be read independently of those services. The app does not promise access to login-only social feeds, paywalls, anti-bot pages, script-only sites, arbitrary file formats or automatic redirected links; provide the final publicly readable page. This is a page reader, not an independently operated search index or an authenticated social-media integration.

For token-free model inference, install/run a compatible local Ollama model and configure `ELENQ_LOCAL_MODEL` (and optionally `ELENQ_LOCAL_AI_URL`), or enable a working browser WebGPU model. No model/runtime was installed or silently downloaded by this repair. The deterministic gatekeeper itself already uses zero tokens. A local model does not bypass search-service quotas or provide internet access by itself.

## Validation

- 253 backend unit/mock tests passed with provider HTTP and DNS blocked except explicit in-process fakes.
- 30 frontend checks and 51 offline browser checks passed; all first-party JavaScript syntax checks passed.
- 48 Python files compiled; all root imports, active Flask routes, production startup, security headers/cookies and public credential-pattern scans passed.
- Live ordinary public HTTPS retrieval from www.python.org succeeded in 0.81 seconds, with four source passages, one retrieval, no numerical confidence and zero AI calls.
- Real Gemini/Mistral image generation/analysis and provider web search were not re-run; account/provider availability is not guaranteed by mock tests. Local GPU/model execution remains device/operator setup.
