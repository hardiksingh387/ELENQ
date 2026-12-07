# Deployment and operations

Current runtime repairs and honest validation limits: [RUNTIME_RECOVERY.md](RUNTIME_RECOVERY.md).

## Windows local setup

Follow README.md. Preserve the existing `.env`; never include it in backups intended for sharing or put keys in command arguments. Install `requirements.txt` in a Python 3.12 virtual environment. `cryptography` encrypts BYOK secrets; Waitress provides a non-development WSGI server. Other dependencies are existing Flask, requests and dotenv. Vendored frontend libraries include licenses and a verified npm integrity manifest.

## Single-host deployment

1. Supply production environment settings using your deployment secret store. Set ELENQ_ENV to production. Provide a stable Fernet encryption key in ELENQ_CREDENTIAL_KEY. Keep an encrypted recovery copy separately from database backups. Do not rotate this value in place without decrypting/re-encrypting saved provider connections first.
2. Set ELENQ_ALLOWED_HOSTS to your real hostname and localhost,127.0.0.1 for local health checks. Use a persistent local-disk ELENQ_DATABASE_PATH. Restrict the service account's access to that directory.
3. Start `python serve.py`. Default binding is loopback port 8080. Put Caddy or another trusted TLS reverse proxy in front. `deploy/Caddyfile` uses ELENQ_DOMAIN and manages certificates after DNS is configured. Only enable ELENQ_TRUST_PROXY behind exactly one trusted proxy that overwrites forwarded headers; prevent direct public access to Waitress.
4. Production requires login and defaults to user BYOK. ELENQ_ALLOW_SHARED_PROVIDERS is a deliberate server-admin opt-in to use your account's shared provider quota. Entitlements never come from the browser.
5. Keep requests/time/call caps in place. Enable web evidence explicitly. Public DuckDuckGo search requires its separate operator opt-in; Gemini/OpenRouter search depends on configured provider capabilities and quota. A disabled search must show Unavailable for Deep Verify.
6. Use one service process for consistent provider health state. Configure OS service supervision/restart, log rotation, scheduled cleanup and encrypted database backups. Health checks do not contact any AI provider.

Dockerfile supplies a non-root single-host alternative on port 8080 and persistent `/data`. Build with `docker build -t elenq .`; run with deployment environment supplied securely and a mounted data volume. Secrets are not baked into the image. Set the proxy and allowed hosts for your environment. Container construction/TLS/real hosting are external deployment steps, not validated as live in this pass.

## Admin commands (CMD)

```cmd
python manage.py integrity
python manage.py backup backups\elenq-backup.sqlite3
python manage.py prune-expired
python manage.py set-plan student@example.com pro
python manage.py reset-password student@example.com
```

Replace the account email with an existing user's email. Reset prompts securely and revokes sessions/client tokens. Plan assignment does not bill the user. Backups refuse existing destinations and use SQLite's consistent online backup API. Protect backup access; they contain conversations, hashes and encrypted credentials. To restore, stop the service and restore a tested backup together with the matching vault key; do not overwrite a live WAL database.

## Diagnostics and expected log patterns

`GET /health` checks the database only. Account / Chats → Refresh diagnostics shows this user's connection availability, web-search setting and usage without returning secrets. JSON access events contain method, route template, status, request ID and elapsed milliseconds. Error events identify an exception class and request ID, never the conversation or raw exception message.

Expected provider messages: `AI TRY`, `AI OK`, `AI FAILED` with sanitized error kind/scope; `TOKEN CAP: groq ... 1050 -> 900`; `MODEL COOLDOWN`; `PROVIDER BLOCK: openrouter | openrouter_free_tier_daily`; `AI CONTINUE ... attempt=1`; `EVIDENCE SEARCH: response_received`. The Response Trail records local validation/fallback, quorum, targeted challenges, best snapshot and budget degradation. None of these logs prove correctness or checked evidence by themselves.

If a 429 is model/request-scoped, inspect that model's cap/cooldown; do not disable the whole provider. True account quota blocks remain until reset. A Gemini 503 keeps healthy alternate openings available; after lock, a seat reports no_response. For unavailable evidence inspect enabled setting, search credits, citation metadata and deadline; do not turn agreement into evidence confidence. If local analysis fails, the UI proceeds remotely when time allows. If a page fails to load, check script syntax, local vendor assets and CSP console messages.

## Security checklist

- Backend-only shared keys; encrypted per-user BYOK; credentials never returned by GET, logs, errors or model payload state.
- Scrypt password hashes; random hashed session/API tokens; expiry, revocation and ownership checks. Cookie HttpOnly/SameSite; production Secure and HSTS. CSRF and Origin/Sec-Fetch checks for cookie mutations; bearer requests require an explicit token.
- Typed JSON, bounded questions/history/body, admission/call quotas and two concurrent requests per user (one per chat). Continuation tokens rotate atomically and are owner-bound; arbitrary browser Council state is rejected.
- Allowlisted sanitized Markdown, safe external links, trust-disabled bounded KaTeX, no model HTML resource execution. Security headers include CSP, no framing and no MIME sniffing.
- Fixed outbound provider endpoints, TLS verification, no redirects, read/deadline/size caps. No arbitrary evidence-page fetch; public citation URL/DNS checks reject internal targets.
- Analyzer quotes are checked against member answers; prior IDs and minority positions retained. Prompt boundaries mark model/page/history material as untrusted. Hidden provider reasoning is not a UI feature.
- Run the network-blocked regression suite after changes. Keep `.env`, databases, keys and data out of Git/container build contexts.

Before public launch add/validate email verification/recovery or external identity, MFA if required, abuse controls suitable for your traffic, retention/privacy terms, dependency vulnerability review, backups/restore exercise and independent security/load testing. These are operational and service integrations, not claims made by the prototype.

## A Council answer appears without debate

Check the explicit debate status and quorum. `Debate unavailable: fewer than 2 models` means only one complete distinct opening survived; that answer is a labelled single-model fallback, not a Council verdict. Deep Verify adds evidence requirements but cannot create a second responding model. Response Trail lists each attempted opening and fixed failure reasons (model rate limit, timeout, token/context limit, provider unavailable, and so on). No raw provider error bodies are exposed.

Higher targets now try more healthy distinct reserves within the same total budget, including Groq GPT-OSS 20B when available. First-challenge time is reserved ahead of remote analysis. If two models respond, they retain their exact identities through targeted debate; if all alternatives are unavailable, do not count repeat calls to the one successful model as independent votes. Restart the ELENQ server after applying code changes.

## Adaptive 3–5-member Council and reserves

The active registry now has fifteen static candidates plus live free OpenRouter discovery. See [MODEL_CATALOG.md](MODEL_CATALOG.md). A five-seat request can have up to fifteen distinct reserves. Settings shows untested candidates honestly; neither catalog membership nor four connected keys guarantees four usable providers. Check each opening outcome in Response Trail before concluding that debate was skipped. Once a model completes its opening, reserve substitutions stop for that seat. Deep Verify normally requests four openings, or five at targets 90/95. Broader Council questions also request more seats. Actual 1/5 or 2/5 quorum remains visibly degraded. All 3–5 openings appear in View Debate, with two targeted rebuttals per round.

No new environment variables or keys are needed. Restart `start.cmd` (or the running Python service) to load the updated catalog and Council policy. Larger requested Councils can spend more API quota; all original time limits, daily allowances and bounded retries still apply.

## Agreement unavailable despite successful openings

Use View Debate to count complete **distinct** openings, then read Response Trail. A final answer is one synthesis, not evidence that only one model participated. `ANALYSIS_REJECTED` distinguishes local unavailability, invalid remote references/classifications and provider failures. The classifier must select server-owned quote IDs for every seat; copied schema text, missing members and stale stance quotes remain invalid. Gemini JSON output uses bounded thinking settings, and structured tasks request provider JSON mode. Invalid structured JSON is retried on a bounded alternative, never concatenated as prose.

If no valid map exists, a GENERAL task still challenges a concrete peer assertion. Another locked member may take a failed challenge within the existing round budget. This does not replace the failed member. If re-analysis fails after debate, an older score is labelled Best measured agreement; unclassified challenges remain visible and cannot satisfy the target. Even 100% only describes the selected classified claims, not factual accuracy or all content in the answers.

`MODEL REGISTRY: metadata still loading; using cached/static candidates` means optional discovery exceeded its 1.5-second caller wait. Only one metadata job remains in flight; configured direct providers can start without it. `refresh unavailable` keeps previously discovered metadata. Catalog access does not prove inference availability. A provider timeout still affects that model, not every other model on the provider.

Official transport references: [Groq JSON mode](https://console.groq.com/docs/structured-outputs), [Mistral JSON mode](https://docs.mistral.ai/studio/conversations/structured-output/json_mode), [Gemini thinking budgets](https://ai.google.dev/gemini-api/docs/generate-content/thinking).

## Web and image tools

Search is enabled locally through `instance/settings.json`; this is a nonsecret operator-owned configuration file, not a browser preference. Preserve it alongside deployment settings. Set `web_search_enabled` to false to disable search without changing credentials. OpenRouter failure can fall back to Gemini grounding inside the same evidence deadline. Inspect Response Trail and Evidence for provider/fallback/source status. Gemini citations without claim support scores show Checked / Not scored. Search Suggestions are displayed in a sanitized script-free sandbox. Credits, search permissions and quota remain provider-controlled.

Image tools use the account's Gemini key (or explicitly allowed shared development keys). A configured key is not proof of image-model access or billing credits. Check `/api/v1/capabilities` for safe configuration/health status. `ELENQ_ENABLE_IMAGE_GENERATION=false` disables generation. The UI requires billing acknowledgement for each generation; unsuccessful attempts may still incur provider charges. A network timeout must not trigger a blind automatic generation retry; inspect saved chats first. Input validation disallows SVG/remote URLs. Generated assets are owner-isolated, expire in 30 days, and share the chat's deletion lifetime. Run `python manage.py prune-expired` to reclaim expired images; include BLOB data in disk capacity and backup planning.

Waitress and the supplied Caddy configuration accept 6 MB for image payloads; normal Flask API bodies remain capped at 256 KB. Preserve equivalent path-scoped reverse-proxy limits. Do not enable request-body logging, since image prompts and uploads are private.

`ELENQ_PUBLIC_URL` must be your public HTTPS origin for indexing/canonical/sitemap output. DNS/TLS and actual search-engine crawling are external deployment steps. Private pages and API data remain noindex. SEO draft content stays in the browser and is never auto-published. WebGPU downloads need a compatible browser/GPU, supported model assets and network access; pause/retry from Local AI status. Chat and remote fallback remain usable if the local model cannot load.

## Runtime repairs and optional server local AI

See [RUNTIME_REPAIR.md](RUNTIME_REPAIR.md) for the 26 September repair, exact quota diagnosis and current test results. Auto now keeps ordinary academic/conversational requests Direct and performs simple current-fact web lookups without Council; explicit verification and political comparisons retain Deep Verify. Use **+ Attach image** in the composer, paste an image or drop one onto it. The visible usage allowance resets at 00:00 UTC (05:30 IST); provider-specific quotas remain separate.

`ELENQ_LOCAL_MODEL` enables an already-installed local Ollama text model for Direct answers and grounded Council classification. `ELENQ_LOCAL_AI_URL` is an optional operator-owned loopback HTTP origin; the default is http://127.0.0.1:11434. No model is bundled/downloaded automatically. Local inference is independent of WebGPU and falls back to the configured providers when unavailable. Without these settings ELENQ keeps working with remote models. The controller retains deterministic routing and validated internet/tool boundaries; the current user question is not silently rewritten. Schema validity alone never makes a local classification trustworthy. [Official local chat protocol](https://docs.ollama.com/api/chat).

## Public-page access and image fallback

See [WEB_IMAGE_REPAIR.md](WEB_IMAGE_REPAIR.md) for the latest diagnostics, behavior and checks. Give ELENQ a final public webpage URL to retrieve source excerpts without model tokens; Evidence Confidence stays Not scored until support is actually evaluated. General search still requires functioning search-provider access/quota. Login-only social feeds and script-only/paywalled pages are not supported.

Image analysis has a bounded Gemini → Mistral fallback using the existing account-scoped provider connections. `ELENQ_IMAGE_FALLBACK_MODEL` optionally selects a Mistral vision model (default `mistral-small-latest`). Image generation remains separately confirmed with no automatic paid retry. Browser/server/remote analysis counters are separate; local inference requires a working WebGPU model or configured Ollama model, and the routing gatekeeper already uses zero tokens.

## WebGPU and current-news repairs (27 September)

See [GPU_NEWS_REPAIR.md](GPU_NEWS_REPAIR.md) for the verified timeout regression, ASUS HTTP 403 diagnosis and current validation. Local timeouts now cancel one generation while retaining the loaded model. Open **Browser accelerator** to see its actual load/failure stage and retry. News/headline requests and natural “find … on web” phrasing request evidence. Public page redirects are limited to two validated hops; blocked public pages can fall back to provider search. Search quotas and site access restrictions remain external limits.

The separate offline accelerator checks run with `node tests/gpu_loader_test.cjs` and are included in CI. Model-ready status does not promise every small-model classification is valid or fits its time/context budget.
