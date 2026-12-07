# ELENQ

https://elenq.onrender.com/

Current runtime repairs and honest validation limits: [RUNTIME_RECOVERY.md](RUNTIME_RECOVERY.md).

**Intelligence, examined.** Adaptive AI Verification & Orchestration Engine.

ELENQ chooses Direct, Review, Council or Deep Verify, keeps minority dissent visible, and separates **Model Agreement** (consensus among distinct models) from **Evidence Confidence** (a categorical source-support estimate). Neither is a probability of truth.

## Run on Windows CMD

Use Python 3.12 or newer. Your existing `.env` is retained; never paste keys into source files, logs or this README.

```cmd
cd /d "C:\Users\HARDIK SINGH\ELENQ"
venv\Scripts\activate
python -m pip install -r requirements.txt
python app.py
```

For a fresh checkout without a virtual environment, first run `python -m venv venv`. The existing project environment has already received the pinned dependencies.

Open http://127.0.0.1:5000. This is the local development server. For deployment use `python serve.py` with the configuration in [RUNBOOK.md](RUNBOOK.md). Account / Chats contains sign-in, saved conversations, encrypted provider connections, usage, client tokens and diagnostics. Existing unscoped browser history remains available through **Import existing local chat**; no automatic cross-account import occurs.

## What changed

The original analyzer trusted copied schema examples and arbitrary numbers; failed Council seats could silently become duplicate models; truncation and request-specific limits were mistaken for successful completion or provider outages. Staged browser state was an unsafe source of identities and history. These boundaries now validate provenance and ownership before reuse. Existing deterministic routing, multi-provider fallback, the optional worker, the ELENQ identity and the four response panels remain.

- Flask owns sessions, canonical history, quotas and staged Council state in SQLite. Browsers receive only an opaque, single-use, expiring continuation token. Local classifications and extracts remain untrusted inputs.
- The zero-token Gatekeeper routes requests. Direct normally uses one remote answer; Review adds an independent model when available. Political factual comparisons are allowed; overall endorsements/rankings and election-winner predictions are refused without converting votes into recommendations.
- Council opens independently, deduplicates actual identities across providers, locks successful seats, and attempts one cross-model challenge even when opening consensus meets the target. Only a disputed pair normally debates; a failed seat keeps its old stance and reports `no_response`. Best valid state and later dissent are both retained for synthesis.
- Optional WebGPU performs grounded claim classification and exact-excerpt history compression. Original recent turns and full history for safety routing remain canonical. Invalid/local unavailable output falls back to one bounded remote analyzer attempt where time permits; otherwise agreement is unavailable.
- Central provider transport enforces model caps, structured error scope, bounded fallback, per-call accounting and at most two same-model continuations. Groq Qwen is capped at 900 output tokens or lower metadata limits. Genuine OpenRouter daily exhaustion blocks that credential scope until reset; model/output failures do not disable unrelated models.
- Final responses never silently label a token-limited completion as finished. Recovery merges overlap; exhaustion returns a labelled complete prefix or a complete prior position. This can be shorter than the requested answer and is explicitly degraded.
- Locally vendored Markdown sanitizer and KaTeX render safely without a CDN dependency. Optional WebLLM still downloads its runtime/model. Keyboard controls, accessible dialogs, responsive styling and restored response panels are wired into the active page.

## Consensus and budgets

Every claim requires real positions and exact source quotes from **all current distinct members**, at least two. Unknown IDs, duplicate models, copied examples, fabricated quotes and arbitrary numerical agreement are rejected. Claim IDs survive re-analysis. Category mapping: same 100; minor_difference 95; mostly_same 85; partial 65; different 35; opposite 10. Weighted agreement is capped by critical disagreement. Grounding validates provenance, not semantic correctness; the classifier can still misinterpret answers.

| Target | Opening seats | Debate rounds maximum | Total budget | Synthesis reserve |
|---|---:|---:|---:|---:|
| 80 Fast | 3–5 | 1 | 32 s | 10 s |
| 85 Balanced | 3–5 | 1 | 60 s | 14 s |
| 90 Thorough | 3–5 | 2 | 72 s | 14 s |
| 95 Maximum Consensus | 3–5 | 3 | 110 s | 14 s |

Council selects three openings for a focused comparison, four for external-evidence or multi-constraint questions, and five for broad questions (or evidence/multi-constraint questions at 90/95). This is a requested quorum, never a promise of provider availability. All five positions must pass the same grounding validator; a fifth minority cannot be omitted. Equally useful challenge pairs rotate across rounds.

The registry contains **15 documented general-purpose candidates across Groq/Gemini/Mistral**, plus the live free OpenRouter catalog: at least ten reserve candidates for a five-seat request when those three provider connections are enabled and their models are eligible. Opening recovery considers up to **20 distinct candidates** and attempts at most **15 reserves**. See [MODEL_CATALOG.md](MODEL_CATALOG.md) for exact IDs, sources and access caveats. Fast/Balanced/Thorough/Maximum modes allow at most 10/12/15/15 reserve attempts over 12/16/20/30 additional seconds respectively, always bounded by the overall deadline and reserving time for a first challenge and synthesis. Reserve selection rotates across providers so a failing provider cannot consume every opportunity before another provider is tried. At least two complete distinct openings are necessary for debate. Same-provider models may restore quorum, but do not imply provider or model-family diversity. Opening failures appear individually in Response Trail.

Targets are stopping conditions, never scores to manufacture. Balanced typically uses 3 openings + 2 challenges + 1 synthesis with validated local analysis. Remote analysis, continuation and failures can add calls; Council per-request ceilings are 24/30/36/40 calls at targets 80/85/90/95. These are failure-recovery ceilings, not calls normally spent; daily allowances and the original wall-clock budgets still apply. Direct/Review retain their previous caps. Browser stage delay counts against the server deadline. The optional first model download never blocks a request. Socket timeouts and deadline checks bound phases, but Python cannot instantly interrupt every OS DNS/read operation; this is not a hard real-time system.

## Evidence

`Not required`: routing did not require external evidence. `Unavailable`: required search was disabled, failed, exceeded budget, produced no verified search metadata/citations, or returned malformed data. `Checked`: the provider reported actual search use, returned public-source citation metadata, and the report passed validation. OpenRouter validates a structured claim report; Gemini requires actual search queries, source chunks and grounded text spans. Gemini source links are labelled Source linked, with Evidence Confidence Not scored; no support percentage is fabricated. A model writing a URL or saying it searched is insufficient.

The adapter tries OpenRouter search, then Gemini Google Search grounding if the first path is unavailable and time remains. Each uses a fixed provider endpoint, bounded response bytes, a shared deadline and account call accounting. No arbitrary page-fetch route exists. Citation URLs reject private/internal/link-local/localhost targets, credentials and unsafe schemes; DNS checks are deadline-bound. Search suggestions supplied by Gemini are sanitized and displayed in a sandbox without scripts. Search requires provider access and may incur charges, even when ordinary inference is free. References: [OpenRouter server tools](https://openrouter.ai/docs/guides/features/server-tools/web-search), [Gemini grounding](https://ai.google.dev/gemini-api/docs/generate-content/google-search).

This installation enables search through the nonsecret operator setting `instance/settings.json` (`web_search_enabled: true`); `.env` credentials remain unchanged. That boolean overrides the legacy environment flag. Other installations can copy `deploy/settings.example.json` after checking provider search billing. `ELENQ_SERVICE_SETTINGS_PATH` selects another settings file; an empty value ignores files, as the offline tests do. Missing credentials, credits or usable search metadata produce Unavailable, never Checked.

## Environment variable names (no secret values)

Existing: `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `ELENQ_ENABLE_WEB_SEARCH`.

Deployment: `ELENQ_ENV`, `ELENQ_CREDENTIAL_KEY`, `ELENQ_DATABASE_PATH`, `ELENQ_ALLOWED_HOSTS`, `ELENQ_ALLOW_SHARED_PROVIDERS`, `ELENQ_LISTEN`, `ELENQ_TRUST_PROXY`, `ELENQ_DOMAIN`, `PORT`.

Optional features: `ELENQ_SERVICE_SETTINGS_PATH`, `ELENQ_OPENROUTER_SEARCH_MODEL`, `ELENQ_GEMINI_SEARCH_MODEL`, `ELENQ_IMAGE_ANALYSIS_MODEL`, `ELENQ_IMAGE_GENERATION_MODEL`, `ELENQ_ENABLE_IMAGE_GENERATION`, `ELENQ_PUBLIC_URL`.

Optional browser tests: `ELENQ_BROWSER_PATH`.

Development creates `instance/credential.key` only when an encryption key is not supplied. Production requires a stable, independently protected Fernet key. Losing it loses access to saved BYOK credentials. `.env`, instance data, encryption keys and databases are excluded from version control and container builds.

## Validation without provider quota

```cmd
python -m py_compile app.py ai_models.py agreement_engine.py history_compression.py config.py conversation.py council.py credentials.py debate_engine.py diagnose_openrouter.py disagreement_engine.py entitlements.py evidence_engine.py gatekeeper.py manage.py model_registry.py provider_manager.py request_controller.py review_engine.py runtime_context.py safety.py serve.py speed_policy.py storage.py synthesis_engine.py media_engine.py media_store.py product_routes.py search_settings.py run_tests.py
python run_tests.py
```

The runner disables dotenv loading, uses dummy keys and temporary databases, and rejects socket connections/DNS. It never tests against your live credentials. Compatibility scripts `test_ai.py` and `test_registry.py` invoke this same offline suite; importing them cannot spend quota.

With Node available:

```cmd
node --check static/app.js
node --check static/studio.js
node --check static/account.js
node --check static/accessibility.js
node --check static/local_ai_worker.js
node --check static/browser_smoke.js
node tests/frontend_unit.cjs
```

Without Node, start the local app, open browser developer tools, and run:

```javascript
await import('/static/browser_smoke.js').then(m => m.runBrowserSmoke())
```

This mocks `/ask` and continuation requests, then restores the current conversation. It must finish with every check passed and no syntax errors. Do not run while an answer is in progress.

Full automated browser regression uses an entirely offline mocked Flask runtime. In one CMD window run `python tests\browser_server.py`; in a second run `npm install --ignore-scripts`, then `node tests\browser_e2e.cjs`. Windows uses installed Edge; other systems need `npx playwright install chromium`. Stop the mock server with Ctrl+C. It runs only on port 5097, ignores `.env`, and rejects external HTTP. See [TEST_MATRIX.md](TEST_MATRIX.md) for coverage and [API.md](API.md) for the client contract.

## Active files and legacy paths

Active pipeline: `app.py` → `gatekeeper.py` → `ai_models.py` / `review_engine.py` / `council.py` → `model_registry.py` → `provider_manager.py`. Agreement, compression, evidence and shared safety modules validate their respective data. `runtime_context.py` carries caller credentials and accounting into parallel work. `storage.py`, `credentials.py` and `entitlements.py` are active Flask dependencies, not unused scaffolding.

`debate_engine.py`, `disagreement_engine.py`, `synthesis_engine.py`, `speed_policy.py` are compatibility adapters to the active implementation. They no longer contain an alternative request lifecycle. `diagnose_openrouter.py` is safe local diagnostics by default. `README_SETUP.txt` and `README_REPLACE.txt` now point here. Original `static/style.css` remains; the focused `product.css` overlay supplies the new presentation. Browser smoke code is never loaded by the production page.

## Remaining deployment work and limits

Accounts, encrypted API-key connections and local entitlements work now. OAuth, hosted password recovery/email verification, paid billing and enterprise SSO require real service adapters and credentials; their interfaces or explicit unavailable boundaries are provided, not a pretend connection. Local admin password reset and plan assignment are available. Current B2B hooks are per-user entitlements, not shared organization workspaces.

SQLite/WAL targets one host and a modest prototype workload. Quotas are transactional; model health/cache lives in one process. Use the supplied single-process Waitress configuration; multiple replicas require shared database/health implementations behind the same interfaces. Store chats on encrypted disk with access controls and a retention/backup policy. Authentication has no MFA or self-service email verification yet. Prompt-injection instructions reduce risk but do not prove model obedience. Dependencies, live provider compatibility and hardware WebGPU need ongoing operational checks. This is a hardened prototype, not a security certification or an already deployed service.

## Live Council reliability follow-up

See [VALIDATION.md](VALIDATION.md) for the actual live query results and remaining provider/evidence limitations. Classifiers now reference server-owned passages instead of recopying quotes. A completed public challenge survives failed re-analysis; older scores are labelled **Best measured agreement** and unclassified dissent remains visible. Optional catalog discovery cannot consume the opening budget while waiting for DNS.

For Node-free offline browser checks, run `python tests\browser_server.py`, open `http://127.0.0.1:5097/`, and click **Run offline browser checks**. This test-only runtime ignores `.env`, blocks external HTTP, uses temporary storage and a separate cookie name. Its test controls are absent from production. Stop it with Ctrl+C when finished.

## Image tools, local acceleration and SEO

**Analyze image** accepts one PNG/JPEG/WebP up to 4 MB plus a question. The authenticated backend validates raster structure and dimensions, then sends it to the account's Gemini connection. Uploaded image bytes are not retained. **Create image** requires explicit acknowledgement of possible provider charges, makes one generation attempt, validates the returned image, and stores it privately for 30 days with a 25 MB account cap. Download a copy to keep it. Chat deletion removes its generated assets; expired assets are inaccessible and removable with `manage.py prune-expired`. Chat backups now contain generated images too. Provider policy and model access may prevent a task; the UI reports failure instead of inventing an image. No arbitrary image URL fetching is supported.

Image endpoints use the same CSRF, login policy, account isolation, call quotas and encrypted BYOK credentials as chat. Images are served through authenticated URLs and excluded from indexing. Image analysis allows bounded same-model completion repair; generation does not auto-retry a potentially charged call. Defaults are configurable Gemini image models; see [image understanding](https://ai.google.dev/gemini-api/docs/image-understanding) and [image generation](https://ai.google.dev/gemini-api/docs/image-generation). Live image billing/model access must be verified for your provider account; automated tests never call it.

The local status button offers enable/retry/pause and download progress. WebGPU stays optional and never replaces the deterministic zero-token gatekeeper. Council JSON uses a constrained schema plus server grounding validation. Failed local work falls back within the existing request budget. The **SEO draft** tool uses local inference when ready and a clearly labelled excerpt fallback otherwise; neither path uses a provider call. Review suggestions before publishing. It cannot guarantee search rankings.

The public homepage includes description/Open Graph metadata and nonce-protected WebApplication structured data. Set `ELENQ_PUBLIC_URL` to the real HTTPS origin for a canonical URL, sitemap and public indexing. Without it, the app stays noindex. API responses, saved chats and authenticated pages remain noindex. SEO never publishes private conversations. The logo/name/tagline are unchanged; `studio.js` and `studio.css` add the tool dialog and responsive composer controls.

## Runtime repairs and optional server local AI

See [RUNTIME_REPAIR.md](RUNTIME_REPAIR.md) for the 26 September repair, exact quota diagnosis and current test results. Auto now keeps ordinary academic/conversational requests Direct and performs simple current-fact web lookups without Council; explicit verification and political comparisons retain Deep Verify. Use **+ Attach image** in the composer, paste an image or drop one onto it. The visible usage allowance resets at 00:00 UTC (05:30 IST); provider-specific quotas remain separate.

`ELENQ_LOCAL_MODEL` enables an already-installed local Ollama text model for Direct answers and grounded Council classification. `ELENQ_LOCAL_AI_URL` is an optional operator-owned loopback HTTP origin; the default is http://127.0.0.1:11434. No model is bundled/downloaded automatically. Local inference is independent of WebGPU and falls back to the configured providers when unavailable. Without these settings ELENQ keeps working with remote models. The controller retains deterministic routing and validated internet/tool boundaries; the current user question is not silently rewritten. Schema validity alone never makes a local classification trustworthy. [Official local chat protocol](https://docs.ollama.com/api/chat).

## Public-page access and image fallback

See [WEB_IMAGE_REPAIR.md](WEB_IMAGE_REPAIR.md) for the latest diagnostics, behavior and checks. Give ELENQ a final public webpage URL to retrieve source excerpts without model tokens; Evidence Confidence stays Not scored until support is actually evaluated. General search still requires functioning search-provider access/quota. Login-only social feeds and script-only/paywalled pages are not supported.

Image analysis has a bounded Gemini → Mistral fallback using the existing account-scoped provider connections. `ELENQ_IMAGE_FALLBACK_MODEL` optionally selects a Mistral vision model (default `mistral-small-latest`). Image generation remains separately confirmed with no automatic paid retry. Browser/server/remote analysis counters are separate; local inference requires a working WebGPU model or configured Ollama model, and the routing gatekeeper already uses zero tokens.

## WebGPU and current-news repairs (27 September)

See [GPU_NEWS_REPAIR.md](GPU_NEWS_REPAIR.md) for the verified timeout regression, ASUS HTTP 403 diagnosis and current validation. Local timeouts now cancel one generation while retaining the loaded model. Open **Browser accelerator** to see its actual load/failure stage and retry. News/headline requests and natural “find … on web” phrasing request evidence. Public page redirects are limited to two validated hops; blocked public pages can fall back to provider search. Search quotas and site access restrictions remain external limits.

The separate offline accelerator checks run with `node tests/gpu_loader_test.cjs` and are included in CI. Model-ready status does not promise every small-model classification is valid or fits its time/context budget.
