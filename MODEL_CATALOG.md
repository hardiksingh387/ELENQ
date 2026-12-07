# Council model catalog

Catalog checked against official provider documentation on 24 September 2026. These are backend candidates, not a guarantee of account access, available quota, free usage, independent training, or successful responses. No new credentials are needed beyond the existing four provider connections.

| Provider | Model IDs |
|---|---|
| Groq (3) | `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b` |
| Gemini (6) | `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` |
| Mistral (6) | `mistral-small-latest`, `mistral-medium-3-5`, `mistral-large-2512`, `ministral-14b-2512`, `ministral-8b-2512`, `ministral-3b-2512` |
| OpenRouter | Discovered from its public catalog; only text-capable models whose listed input, output and request prices are all zero are eligible. No unverified hard-coded fallback IDs are called. |

Sources: [Groq models](https://console.groq.com/docs/models), [Gemini models](https://ai.google.dev/gemini-api/docs/models), [Mistral models](https://docs.mistral.ai/models). Mistral version references: [Medium 3.5](https://docs.mistral.ai/models/mistral-medium-3-5-26-04), [Large 3](https://docs.mistral.ai/models/mistral-large-3-25-12), [Ministral 14B](https://docs.mistral.ai/models/ministral-3-14b-25-12), [8B](https://docs.mistral.ai/models/ministral-3-8b-25-12), [3B](https://docs.mistral.ai/models/ministral-3-3b-25-12). OpenRouter discovery endpoint: `https://openrouter.ai/api/v1/models`.

## Selection and recovery

- Focused Council requests ask three distinct models. Evidence or multi-constraint questions ask four; very broad questions and deeper 90/95 evidence/multi-constraint requests ask five. Fast mode also requests at least three. Actual quorum is always reported.
- The first five candidates prefer different providers and families. The remainder rotates across providers instead of allowing one large catalog to hide the others. The pool is capped at 20 distinct identities. Up to 15 reserve attempts share the original deadline and preserve time for a challenge and synthesis; slower/failing providers can exhaust that budget sooner.
- Fifteen static candidates provide ten possible backups for five seats without OpenRouter discovery. Dynamic OpenRouter candidates can extend the pool to 20 (five seats plus fifteen reserves). Disconnected, blocked, excluded, duplicate or cooling-down identities are removed. Account-level quotas may affect several models together.
- Reserve substitutions happen only before a complete opening establishes identity. A truncated opening gets bounded same-model continuation first. During debate an established model either responds itself or retains its prior position with `no_response`.
- Two targeted models debate the most important disputed claim. All 3–5 openings, minority dissent, retained stances and later challenges feed final synthesis. Agreement requires a grounded position from every actual member; another version from the same family is distinct but is not evidence of independent training or truth.
- Settings diagnostics distinguishes untested candidates from models with observed health. A valid API key does not imply every model is accessible. Model access failures cool down that model; explicit account-wide blocks skip the provider. No automatic test probes consume inference quota.

## Maintenance

OpenRouter refreshes its public catalog with bounded metadata requests and retains the last good result on failure. Stable direct-provider candidates are listed in `model_registry.py`; check the linked official catalogs when a model is retired. Do not add enterprise-only, audio, embedding, guard, or unresolved router models merely to increase the count. Update model IDs and mock fixtures together. Existing Qwen output caps, credential-scoped health and account quotas apply to every fallback.

Discovery cannot block openings: callers wait at most 1.5 seconds for the single in-flight public metadata job, then use cached/static candidates. A cold-start outage may temporarily exclude undiscovered OpenRouter models while Groq/Gemini/Mistral candidates remain available. The grounded analyzer prefers GPT-OSS 120B with distinct healthy fallback candidates; it validates JSON and member references before accepting any score.
