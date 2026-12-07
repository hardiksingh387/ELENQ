# Regression matrix

All automated AI/search responses are mocks; the Python runner blocks socket connections and DNS and ignores `.env`. Browser tests block external HTTP. Live inference, real search billing, hardware WebGPU and public deployment are deliberately separate checks.

| Test | Input/fault | Expected behavior | Automated coverage |
|---|---|---|---|
| A — Direct | Simple stable question | One successful remote response normally; no fabricated consensus/evidence; useful answer | API and provider tests; browser HTTP with mock model |
| B — Council 85 | Three distinct openings, partial then mostly_same | Locked quorum 3, validated local analysis, two targeted challenges, synthesis, 85 from category | Council + complete staged HTTP lifecycle, saved result |
| C — Council 95 | Persisting disagreements | At most three rounds within budget; never manufacture 95 | Council targets/best state/deadline tests |
| D — WebGPU absent | Worker cold/error/timeout or invalid JSON | Immediate bounded remote fallback or unavailable score; controls recover | Worker unit + browser staged fallback + Council tests |
| E — Gemini 503 | Temporary model failure | Other openings survive; established seat retains prior stance | Provider classification + Council tests |
| F — OpenRouter daily quota | Confirmed account quota/reset | Block matching credential scope; subsequent calls skip | Provider test, shared/BYOK isolation |
| G — Groq Qwen output request | 1050 tokens/oversized 429 | Cap at 900 before POST; no global Groq block | Provider token/error-scope tests |
| H — Duplicate model | Different seats/providers resolve same identity | Deduplicate; honest quorum; lock identity after opening | Council + provider identity tests |
| I — Truncation | length / MAX_TOKENS and repeated overlap | Same-model continuation max2; safe merge; complete alternate or labelled incomplete prefix | Provider continuation, Review independence, API completion flags |
| J — Placeholder analyzer | one atomic claim; exact difference; Model A public position; short summary; point | Reject even syntactically valid JSON; no made-up score | Agreement server and worker tests |
| K — Evidence disabled | Deep Verify without enabled search | Unavailable, confidence null; no search call | Evidence, Council and API tests |
| K2 — Evidence enabled | Observed search, public citations, complete report | Checked only with provider metadata; separate categorical confidence | Evidence adapter/report tests; slow evidence wait regression |
| L — Tampered state | Arbitrary state, foreign/replayed/expired token | Reject before orchestration; no model call | API ownership, expiry/replay tests |
| M — Accounts | Signup/login/logout and guest migration | Password hash, session rotation, isolated chats; old session revoked | API + real browser account lifecycle |
| N — Connections/quotas | BYOK save/read; daily/request limit; bearer revoke | Encrypted at rest, never returned; atomic counts; owner scope | API + provider tests + settings browser flow |
| O — Persistence | Refresh, New Chat, saved chat selection | Active server chat restored; original panels retained; new chat separate | Browser regression + stored Council result test |
| P — Math/XSS | Inline/display LaTeX, code fences, currency, unsafe HTML/links/TeX | Math renders; code/currency stay literal; dangerous markup inert | Real Edge with vendored marked/DOMPurify/KaTeX |
| Q — Controls/accessibility | Enter/Shift+Enter/Examine/selectors/panels/mobile | Correct submission/newline, four panels, no horizontal overflow, keyboard dialogs | Browser smoke and full browser regression |
| R — Compression | Exact older quotes, forged role/content, recent turns | Validate against canonical DB history, full context still routes safety | Ten extraction tests + active HTTP wiring test |
| S — Political/ordinary questions | Best politician; current factual comparison; birthday party | Neutral boundary/current evidence; ordinary questions not over-refused | API + Gatekeeper tests |
| T — Network/security | SSRF URLs, huge/malformed body, raw exception, CSRF/Host | Safe rejection, bounded transport, no secrets in output | Evidence/provider/API tests |

Additional final-pass regressions cover reserve-pool quorum recovery, incomplete synthesis metadata, retry after HTTP/staged exceptions, all four routes over HTTP, all four panel dialogs and Escape handling, source/code/electrical routing, concurrent same-chat admission, active-chat deletion and empty-chat cleanup on quota rejection. Browser failures are injected per test account.

Browser regression files: `tests/browser_server.py`, `tests/browser_e2e.cjs`; lightweight console checks: `static/browser_smoke.js`; deterministic worker/client checks: `tests/frontend_unit.cjs`. Python modules: `tests/test_api.py`, `test_council.py`, `test_providers.py`, `test_evidence.py`, `test_compression.py`, `test_gatekeeper.py`.

Do not change or replace existing `.env`, `.env.example`, virtual environments, database files, encryption keys or browser local data when applying source files. See VALIDATION.md for the final executed results and FILE_MANIFEST.json for applied source hashes.

## Live-regression additions

`tests/test_live_contracts.py` covers exact current-political routing, server quote references, placeholder/cross-member rejection, conservative word-form relevance, short reference normalization, latest amendments and stable quote IDs, structured provider payloads/thinking budgets, malformed/truncated analyzer fallback, explicit peer challenges without a map, empty rebuttal rejection, alternate locked challengers, preserved unclassified dissent, honest best-state selection and bounded single-flight catalog discovery. The actual in-browser runner is `tests/browser_smoke_runner.js`, loaded only by the isolated test server. Test cookies are isolated from the live app even on the same host.

See VALIDATION.md for current automated results and separate, explicitly authorized live-provider calls; do not confuse those two forms of validation.

## Web/image/local/SEO additions

- `tests/test_search_fallback.py`: settings precedence, enabled/disabled search, OpenRouter-to-Gemini fallback, actual search metadata and support provenance, deadline/error paths and sanitized Search Suggestions.
- `tests/test_media.py`: raster/MIME/size validation, missing credentials, account-scoped usage, successful analysis/generation, continuation, timeout/truncation, provider errors and no automatic generation retry.
- `tests/test_product_api.py`: CSRF/typed request limits, private asset ownership/expiry/deletion, non-persistence of uploads, guest-account migration, quota admission, BYOK scope, failure persistence, safe capabilities, public/private SEO metadata and CSP nonce.
- `tests/frontend_unit.cjs`: local states, grounded constrained SEO JSON, placeholder rejection and Checked / Not scored evidence.
- Test-only browser runner: all previous send/debate/math/security checks plus SEO fallback, local controls, generation consent, private generated images, saved-image restoration, upload preview and image analysis. All provider inference is fake. Normal app pages never load the test runner.

## Runtime repair regressions

`tests/test_assistant_repairs.py` covers everyday Auto routing, Direct current-fact search without extra synthesis, explicit verification routing, free-catalog priority, exact exhausted-quota errors before any network call, bounded analysis history with all member spans, validated server-local analysis and invalid-output fallback, loopback/runtime isolation, hidden-thinking rejection, incomplete local continuation, active Flask local/remote Direct behavior and pre-admission image quota rejection. The browser runner now also verifies inline attachment preview/removal, type rejection, paste/drop, New Chat cleanup, retained failed uploads, default image-only questions and CSRF.
