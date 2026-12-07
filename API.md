# HTTP API v1

JSON responses and same-origin cookie authentication are the browser default. `GET /api/v1/session` establishes a guest session and returns a CSRF token. Send `X-ELENQ-CSRF` on cookie-authenticated mutations. Production requires an account before inference. TLS is required outside local development.

For native/mobile/desktop clients, generate a 90-day personal token in Account / Chats and use `Authorization: Bearer <token>`. Tokens are hashed at rest, owner-scoped and revocable. No CORS wildcard is enabled. A browser session and client token have identical quota/ownership enforcement; backend provider keys never belong in native bundles.

| Method | Path | Contract |
|---|---|---|
| GET | /health | Database health, no inference |
| GET | /api/v1/session | Current user, CSRF, usage and limits |
| POST | /api/auth/register, /api/auth/login | email, password (12–128 characters) |
| POST | /api/auth/logout | Revoke cookie session |
| POST | /api/v1/ask | question; optional route_override, agreement_target, chat_id, history, history_summary |
| POST | /api/v1/council/continue | council_token; optional local_analysis object or local_error string |
| GET | /api/chats | Owned recent chats |
| GET, DELETE | /api/chats/{id} | Owned history/results or deletion |
| POST | /api/chats/import | Bounded legacy history |
| GET | /api/settings/providers | Connection names/status only |
| PUT, DELETE | /api/settings/providers/{provider} | api_key for encrypted storage, or remove |
| POST | /api/settings/providers/{provider}/oauth | Explicit 501 until service adapter configured |
| GET, POST | /api/settings/tokens | List token metadata or create with label |
| DELETE | /api/settings/tokens/{id} | Revoke owned token |
| GET | /api/diagnostics | Caller-scoped health and usage; no remote calls |

`/ask`, `/council/continue`, `/api/session` remain compatibility aliases for the three v1 routes. Other account paths are stable resource boundaries shared by clients; no separate alternate orchestration path exists.

Ask: routes Auto/Direct/Review/Council/Deep Verify; targets integer 80/85/90/95. Limit 12,000 question characters, 12 history turns of 7,000 characters and 256 KiB JSON body. Existing chat_id always uses database history; supplied history cannot replace it. Optional history_summary must contain validated exact older-turn excerpts. Full canonical history still informs safety routing.

Pending response: success=true, pending_council=true, council_token, local_task, chat_id, request_id and decision_trail. Send the token once with validated local output, or local_error when WebGPU is absent. Never echo identities or Council state back as authority. Token expiry follows the absolute request deadline with a short cleanup allowance. Replays/foreign tokens fail safely.

Final response: pending_council=false, final_answer, status, incomplete, route, agreement_target, agreement (number or null), evidence_status, evidence_confidence (number or null), evidence_report, models_used, decision_trail, council_analysis, chat_id, request_id, time. `success=true` means a response envelope completed; inspect `status` and `incomplete` for degraded/unavailable answers. Do not equate null with zero agreement, or consensus with evidence.

Errors: success=false, safe message, request_id; 400 malformed/state/ownership, 401 expired or required authentication, 403 CSRF/origin, 413 size, 429 admission quotas (Retry-After), 500 safe internal failure, 501 unconfigured integration. Requests consume an admission count; attempted model/search/continuation POSTs consume call counts even if upstream fails. Counts reset daily at UTC midnight. A browser retry is a new billable attempt; do not retry writes automatically.

SQLite Store, EntitlementProvider, OAuthProviderAdapter and provider_context isolate persistence, plan policy, external authorization and caller credentials. Future adapters must keep these ownership, quota and secret rules; receiving an OAuth authorization URL is not authorization to mark a provider connected.

A Council opening fallback is marked `status=degraded`, `incomplete=true`, even though the displayed opening itself is complete. `council_analysis.synthesis_completed` distinguishes this from a completed synthesis. Missing agreement, quorum/challenge failures and unavailable required evidence also mark degradation; they never manufacture consensus. Evidence status comes from actual report success, not an arbitrary label.

Safe failures after request admission are saved with the original route/target and returned with `chat_id` and failure metadata; clients should keep this chat ID even on HTTP 500. A short "try again" then retries the original request without including the failed exchange in model context. Error envelopes also include a tracing ID. One active request per chat prevents interleaved results; separate chats can use the two-request account allowance. Deleting an active chat is rejected. Quota-rejected new requests do not leave empty chats.

`council_analysis.debate_status` is `completed` only after a valid cross-model challenge, `unavailable_quorum` when fewer than two complete distinct models are available, or `no_valid_challenge` when no challenge succeeded within the budget. Inspect this alongside quorum and agreement; selecting Deep Verify alone does not imply that a debate or evidence search succeeded.

## Product capabilities and private images

- `GET /api/v1/capabilities`: account-scoped provider availability, image model metadata, search-enabled state and optional local-AI/SEO flags. No credentials are returned. Availability means configured/healthy, not proven model access or sufficient credits.
- `POST /api/v1/media/analyze`: `prompt` (1–4000 characters), `image` (`mime_type`, raw `data` base64), optional owned `chat_id`. PNG/JPEG/still-WebP only, <=4 MB decoded; 6 MB transport ceiling. Uploaded bytes are not persisted. Maximum 45-second deadline / two calls including completion repair.
- `POST /api/v1/media/generate`: `prompt`, optional owned `chat_id`, and boolean `confirmed: true`. Maximum 90-second deadline / one provider attempt. Callers must disclose possible billing before setting confirmed. No automatic retry.
- `GET /api/v1/media/assets/{id}`: authenticated owner-only raster bytes; `?download=1` adds an attachment disposition. Expired/unknown/not-owned assets return 404. Stored image URLs are private and expire after 30 days.

Both POSTs use existing session CSRF or bearer authentication, plan admission, concurrent-request limits, usage tracking and account provider context. Responses follow the chat shape (`chat_id`, `request_id`, `route`, `final_answer`, `status`, `incomplete`, `images`). Each image contains its private URL, MIME type, dimensions and expiry. Provider failure is a persisted unavailable result with `incomplete: true`; HTTP/auth/input/quota errors keep existing safe error responses. Uploaded base64 and provider credentials never enter response/history metadata. The server never fetches user-supplied image URLs.

`GET /robots.txt` and `GET /sitemap.xml` expose only the configured public homepage. `ELENQ_PUBLIC_URL` must be a public HTTPS origin. All private routes send noindex headers; no chat URLs appear in the sitemap.

## Runtime capability and admission update

`/api/v1/capabilities` now includes safe `server_ai` configuration metadata, current-account `usage`, and plan `limits`. A configured local model does not imply it is loaded or healthy; `available: null` avoids an unsupported promise. Browser WebGPU status remains device-local. Image requests with exhausted daily call allowance return 429 before provider dispatch or creation of an empty chat. The same early admission applies to remote chat/debate. Local Direct requests can still run within their daily request limit without consuming remote call allowance.

Auto simple current-fact queries may return `route: Direct` with evidence status Checked/Unavailable and no Council score. Clients must use `evidence_required` and `evidence_status`, not infer evidence solely from the route label. Explicit Deep Verify remains a Council workflow.

## Public page / image fallback update

An Auto `/api/v1/ask` request with a public HTTP/HTTPS URL may return a Direct page lookup. `evidence_report.provider=public_web`, `retrieval_count=1`, `search_count=0`, `retrieved_at` and source-linked excerpts identify real page retrieval. `confidence=null` means Not scored; never reinterpret it as zero or as model agreement. There is no browser-supplied arbitrary fetch endpoint; normal question, authentication, CSRF, request limits and storage apply. No model call allowance is spent on this path.

Image analysis allows up to three calls within 45 seconds (Gemini attempt plus Mistral with a same-model continuation). Final `models_used` identifies the responding provider; Response Trail discloses backup use. `/api/v1/capabilities` includes `media.analyze.providers`, account-scoped provider/model availability and `web_search.public_page_reader`. Search cooldown metadata is advisory; it does not guarantee paid access or a successful search.
