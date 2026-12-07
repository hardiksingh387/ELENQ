# ELENQ runtime repair — 26 September 2026

## Actual causes and applied changes

The reported image requests had **zero dispatched calls** because the guest account had already consumed its **120/120 daily provider-call allowance**. The adapter incorrectly collapsed a legitimate quota rejection and unexpected accounting errors into one vague message. Image and remote-chat admission now fail early with the exact safe daily-limit/reset message. Typed deadline/request-limit failures remain distinct; unexpected storage errors stay redacted. Existing quotas and usage records were not reset or bypassed. Usage is visible under the composer and refreshed after responses. Daily reset is 00:00 UTC (05:30 India time).

Auto routing no longer interprets academic words such as statistics/research methods or everyday study plans containing today as a demand for web verification. Ordinary analysis of a sentence or arithmetic stays Direct. Eligible catalog free models are preferred before lightweight provider fallbacks; provider-specific prices/credits are not assumed universally free. A simple Auto current-fact lookup uses validated web evidence directly, without opening a Council or paying for an unnecessary final synthesis. Explicit verification, political factual comparisons and manually selected Deep Verify retain the debate pipeline.

The composer now has **+ Attach image**, PNG/JPEG/WebP preview/removal, clipboard paste and drag/drop. Examine can submit an image with no typed question, using Describe this image. Uploads remain bounded, CSRF-protected and not persisted. Failed sends keep the attachment for retry; successful sends and chat switches clear it. The existing Analyze/Create image dialogs remain available. Image generation still requires explicit acknowledgement of possible provider charges.

Analysis does not depend on browser WebGPU. A new optional `local_runtime.py` uses an operator-owned Ollama model on loopback for Direct answers and schema-constrained Council classification, with bounded same-model continuation and strict grounding validation. If absent/busy/invalid/incomplete, ELENQ uses the existing provider fallback. Browser availability is labelled separately. Remote classification sends only two short contextual history excerpts while preserving every supplied member passage; it has a larger bounded output allowance and apportions time across fallback candidates without consuming synthesis reserves. Invalid classifications still cannot create a percentage. Agreement may remain unavailable if all valid analyzers fail, the quota/deadline expires, or fewer than two distinct members respond.

ELENQ's controller remains the owner of routing, internet evidence and tool permissions. The model cannot run arbitrary shell commands, fetch arbitrary URLs or access API keys. The user's current question is preserved, not silently rewritten by another model; prompt savings come from routing and bounded analyzer context. This is an improved assistant/orchestrator with optional local inference, not a newly trained proprietary foundation model or a guarantee of superiority over other apps.

## Executed checks

- **234/234 backend mock/unit tests passed.** The complete suite blocks DNS/socket connections and does not load real credentials.
- **29/29 frontend unit checks passed.** First-party JavaScript syntax checks passed.
- **51/51 in-browser checks passed** against the isolated Flask test server, including 12 new inline-attachment checks, upload safety, retry retention, paste/drop, image-only Examine and CSRF.
- **46 Python files compiled; all root modules imported offline.** Production-mode Waitress startup, database health, secure cookies and headers passed with temporary storage.
- Browser error log: no JavaScript errors. The final app starts on port 8080 and shows the new attachment control, provider usage and independent browser-accelerator status.
- `.env` values were not read or modified. No live AI-provider inference was used in this repair pass.

## External setup and truthful limitations

No Ollama executable/model is installed on this machine. To enable server local inference, install Ollama from its official distribution, install a local text model sized for your hardware, and set `ELENQ_LOCAL_MODEL` to its installed name. `ELENQ_LOCAL_AI_URL` optionally selects a loopback endpoint (default http://127.0.0.1:11434). Cloud-tagged models, public/private-network hosts, URL credentials, redirects and proxy forwarding are rejected by this adapter. Requests are stateless across users, concurrency-limited and never run model tools. Hosting credentials, GPU/model quality and latency must still be validated in the actual deployment. Reference: [Ollama chat API](https://docs.ollama.com/api/chat).

Browser WebGPU remains device-dependent. Provider search/image generation still require eligible provider access and credits, independently of ELENQ's own daily allowance. Live image/search inference was not repeated here. Existing OAuth/billing/email/SSO and public HTTPS deployment requirements remain in README/RUNBOOK. No claim of production security certification is made.
