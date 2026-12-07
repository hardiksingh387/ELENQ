# Runtime recovery — 1 October 2026

## Additional reliability repairs — 1 October

Public search now tries up to three distinct result URLs when a destination is blocked or unavailable, sharing one three-second retrieval budget. Every destination still passes the existing public-address, redirect and response-size checks. Failed retrieval retains the real search excerpts without inventing confidence or claiming the page was read.

The optional server-local runtime cools down for 30 seconds after transport/malformed-response failure. Subsequent requests proceed to provider fallback immediately. A new operator model does not inherit the previous model's cooldown. Busy/expired requests do not poison health, and body reads share the same 20-second maximum attempt deadline. This reduces repeated waiting; it cannot make a small model universally reliable.

Reopening the browser restores the selected owner-scoped server chat, including Debate, Trail, Evidence and Council Analysis. Only an opaque chat ID is persisted in browser selection storage; every restore still requires server authentication and ownership checks. Temporary server failures preserve that pointer; deleted/forbidden chats clear it. Existing local text history remains available. Settings now correctly says public search needs no AI-provider credits.

Latest validation: 323 offline backend tests, 40 frontend checks, 9 GPU checks, 56 Python compilations, six JavaScript syntax checks, imports and isolated production startup passed. No real provider calls were made during this follow-up. Two saved-panel browser checks were added (60 total defined); browser automation could not start because its sandbox helper failed. The prior 58 browser checks passed at 1280px and 375px before this follow-up, not after it. Re-run the browser suite when the automation/browser environment is available.

Still external: provider quotas/model access, site access restrictions, optional Ollama installation/model, public hosting/TLS, OAuth/mail/billing service configuration. Live image understanding previously passed; live image generation remains unverified and requires a capable account with explicit cost consent. No credentials or `.env` were read or changed by these repairs.

## Final polish

Long URLs, code and analysis panels no longer widen the page or conversation. Flex/grid children shrink correctly and long text wraps. The offline browser suite passed all 58 checks at both 1280px and 375px, including Debate, Trail, Evidence and Council Analysis overflow checks. Wide mathematical expressions or tables may still scroll inside their own bounded container.

A failed local semantic analysis now opens a breaker for that request only. Later rounds skip the same failing accelerator immediately and continue with bounded server/remote fallback, retaining the diagnostic. Loading/busy/budget skips remain recoverable; a new request can try the accelerator again. The UI no longer reports local analysis in progress for a skipped attempt.

One manual live image request successfully described a synthetic red circle on blue background in 11.45 seconds. Gemini transient failure and Mistral model rate limiting were followed by a successful Gemini reserve. This manual smoke used three provider attempts; automated tests used zero. No private user image was uploaded. Image generation still requires an enabled, configured provider and applicable cost consent; live generation was not tested.

## Applied and verified

Public web search is enabled in this installation through the operator-owned nonsecret `instance/settings.json`, following the user's approval. `.env` was neither edited nor exposed. The DuckDuckGo HTML adapter sends only a bounded query, not full conversations, image data or API credentials. Relative DuckDuckGo result links now unwrap correctly and pass public-address validation. An actual ASUS model-specification query returned four relevant public sources in 3.2 seconds with zero AI-provider calls. That ASUS store page still returned HTTP 403; ELENQ retains indexed excerpts instead of pretending the destination was read. Search snippets can be stale and have **no invented numeric Evidence Confidence**. Search availability is checked per request.

Direct web requests prefer this public adapter, with safe page retrieval within the original deadline. Provider-assisted search remains a bounded fallback. Council evidence preserves its existing provider interpretation path with public fallback. Follow-ups such as scores, check online and named-source requests retain the most recent user topic/public URL without inheriting assistant speculation. Sports fixture wording using “vs” no longer triggers unnecessary debate. Ordinary explanations and unrelated questions do not inherit web lookup requirements. Public pages/news/product information can be retrieved; authenticated social feeds and access-controlled websites are not universal web access.

The actual browser model had a JSON-mode whitespace loop and an empty-output shortcut. The compact grammar now bounds strings/whitespace, constrains each position to that actual member's server-owned quote IDs, and requires a classification attempt. A shorter quote-first prompt reduces output overhead. No category, percentage or target is preselected. Invalid results remain rejected on the server. Generic category definitions cannot stand in for actual differences; explicit clause-level negations cannot be classified as high agreement; a claim labelled same cannot also state a difference. These are narrow consistency/provenance guards, not a proof of semantic correctness.

Live browser inference produced a correctly grounded identical-position classification in 5.68 seconds. A separate opposing-position fixture exposed a small-model mistake; the final server validator rejected it in the live browser, returning no score and requiring remote fallback. Another repeat exceeded the diagnostic timeout. **The 1B model is not a reliable universal debate judge.** Production continues to cap a local attempt at 12 seconds within the request deadline, then uses bounded server-local/remote fallback where configured and affordable. No percentage is filled in when all analyzers fail. Readiness and validated local-run counts are separate UI indicators. Timeout cancellation retains a responsive loaded engine; the watchdog still terminates a stuck one.

Image understanding tries up to three healthy, distinct configured candidates within one 45-second budget: Gemini, Mistral and cached catalog-confirmed free OpenRouter vision models, with a Gemini reserve when appropriate. Catalog modalities and image pricing are retained; text-only models are not guessed to support images. Once a partial answer establishes identity, continuation stays on that model. Account/quota denial does not cause quota-bypassing fallback. Image generation retains its existing explicit cost consent and configured provider requirements. Live reserve recovery was verified with the synthetic image described above; transient errors, caps, ownership and continuation were also tested with fakes.

A real browser regression also exposed a delayed dialog-close event clearing a newly selected image after reopening. That event now clears input only if the dialog remains closed. Upload preview, analysis, paste/drop, retry retention and saved generated-image rendering all pass the browser suite.

## Reproduce safely

From Windows CMD in the project directory:

```cmd
venv\Scripts\python.exe run_tests.py
venv\Scripts\python.exe -m compileall -q -x "venv|instance" .
node tests/frontend_unit.cjs
node tests/gpu_loader_test.cjs
venv\Scripts\python.exe tests/browser_server.py
```

Node is optional for browser validation. Open `http://127.0.0.1:5097/` and click **Run offline browser checks**. The temporary test server uses fake providers and a temporary database, blocks external provider HTTP, and has a separate session cookie. After establishing its root-page session, `/test-only/local-gpu` runs synthetic browser inference and validates it through the real server validator. The opposing fixture passes when opposition is classified correctly OR false consensus is safely rejected; its `outcome` and `grounding_passed` fields distinguish these cases. Browser-model assets may download, but these fixtures never call AI-provider APIs. Diagnostic worker output exists only on the isolated test server and uses synthetic data. These routes are never registered in the real app.

## Operator settings and remaining limits

Configuration names: `ELENQ_ENABLE_WEB_SEARCH`, `ELENQ_PUBLIC_SEARCH_ENABLED`, `ELENQ_SERVICE_SETTINGS_PATH`, `ELENQ_IMAGE_ANALYSIS_MODEL`, `ELENQ_IMAGE_FALLBACK_MODEL`, `ELENQ_IMAGE_ANALYSIS_BACKUP_MODEL`. See existing local-runtime/deployment documentation for optional server-model settings. Public search is opt-in for a fresh installation. To reproduce this installation without changing `.env`, an operator may set the booleans `web_search_enabled` and `public_search_enabled` to true in the existing service settings file, preserving other settings. That file is private deployment state and is excluded from source delivery.

Site blocking, search-engine challenges, provider quotas/availability and paid image-generation access remain external limits. No CAPTCHA, login or access-control bypass is implemented. Optional server-local inference needs a separately installed/configured model; there is no newly trained ELENQ foundation model. OAuth, billing and organization integrations remain interfaces needing real service configuration, as documented previously. TLS/hosting and production secret-store setup remain deployment tasks. This is a hardened prototype, not a claim of production security or guaranteed truth.

## Validation

312 backend tests, 34 frontend unit checks, 9 GPU loader/cancellation checks and 58 browser checks passed at desktop and mobile widths. All 55 Python files compiled; root imports, runtime account/API registration, six first-party JavaScript syntax checks, production startup/security checks and public credential-pattern checks passed. Automated tests used zero real AI-provider calls. Public search and browser inference were also exercised as described above. Current source, delivery mirror and ZIP are hash-verified; secrets, databases and user images are excluded.
