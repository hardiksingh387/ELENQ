# WebGPU and news routing — 27 September 2026

## Verified causes and repairs

The actual news request was `whats happening in todyas news`. The temporal-keyword router missed the misspelling and did not treat a general news request as fresh information. `try again to find info about that laptop model on web` also missed the former online-search patterns. Both now request web evidence through the active Direct route without unnecessary Council debate. Definition/writing questions remain ordinary requests. The original question is preserved.

The supplied ASUS store page returned **HTTP 403**, confirmed by a live page-only probe with no provider credentials or AI call. Its old error combined all rejection and redirect statuses. Actual website blocks now have a truthful safe status. Up to two HTTP redirects are supported, each with fresh all-address public-IP validation and pinned TLS connections inside the original six-second retrieval budget. Private/credential-bearing targets, insecure HTTPS downgrades, loops and excess hops remain rejected. Failed valid public-page reads can use independent provider search for indexed information. Unsafe targets are never forwarded to a search provider. A site block and provider search quota remain external limits; the app does not bypass access controls or promise to read every site.

The WebGPU loader previously hid GPU, library and model-download errors under one generic message. It now reports safe specific stages/reasons, checks the actual adapter, chooses a supported FP16/FP32 model variant from WebLLM metadata, and resets progress on retry. The existing **Llama-3.2-1B-Instruct-q4f16_1-MLC** was observed reaching **ready** in the in-app browser on 27 September. This disproves the earlier blanket suggestion that WebGPU itself was unavailable in this browser. Different browsers/origins maintain separate model caches and availability.

A concrete local-analysis regression was a **four-second Council timeout that terminated the entire worker**, leaving it unavailable for the rest of the page session. Council now allows up to twelve seconds when the absolute request deadline has room, preserving synthesis/challenge time and an additional four seconds for fallback. A timeout interrupts only the current generation; the loaded model is retained after cancellation acknowledgement. A two-second watchdog still terminates an unresponsive engine. A live ten-second local task timeout was observed recovering to **ready**, proving that a slow task no longer disables local AI. Standalone SEO allows twenty seconds and now distinguishes model readiness, task timeout and output validation failure. Grounded SEO metadata can be fitted to display-length limits without another inference; grounding is rechecked after fitting. No incomplete/schema-copied analysis is accepted.

Model readiness does not guarantee every classification finishes quickly or passes grounding validation. Zero local Council runs can still be valid when the model is loading, data exceeds its context, inference exceeds the remaining budget, or output validation fails. Remote fallback still uses provider quota. No additional model/runtime was installed, and no private data or API keys were added to browser code.

Implementation references: [WebLLM initialization](https://webllm.mlc.ai/docs/user/basic_usage.html), [WebLLM interface and interruptGenerate](https://github.com/mlc-ai/web-llm/blob/main/src/types.ts).

## Validation

- 263 backend unit/mock tests passed with networking blocked except explicit in-process fakes.
- 31 frontend checks, 9 GPU loader/cancellation checks and 51 offline browser checks passed.
- 49 Python files compiled; all root imports, production startup/security checks and first-party JavaScript syntax checks passed.
- Live WebGPU model loading, recovery after local inference timeout, and a successful grounded SEO draft (29-character title, 157-character description) were verified in the browser. A complete live Council classification is not claimed by these checks.
- The actual ASUS public URL returned HTTP 403 in 0.60 seconds. Redirect handling and successful search recovery from a blocked page were verified with mocks. Real search-provider quota was not consumed by automated tests.
