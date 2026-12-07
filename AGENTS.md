# ELENQ & ELENQ+ BETA — Master Architecture & Agent Context

## 1. Project Overview & Creators
- **ELENQ & ELENQ+ BETA** are advanced multi-model consensus and analytical intelligence engines.
- **Creator**: **Hardik Singh**
- **Key Contributor**: **Ankita Das**
- **Attribution Rule**: Under no circumstances should GNIOT or any college group be credited.

---

## 2. Codebases & Directories
- **Original Stable Release**: `C:\Users\HARDIK SINGH\ELENQ`
  - Cloud-augmented multi-model consensus engine (Groq, Gemini, OpenRouter, Mistral, Nvidia).
  - Client-side WebGPU browser accelerator with bounded remote fallback.
  - Current status: 324/324 automated tests passing.
- **Offline / Autonomous Branch**: `C:\Users\HARDIK SINGH\ELENQ+ BETA`
  - Pure native standalone offline engine and local multi-agent council.
  - Completely independent codebase (isolated copy; do NOT alter original ELENQ).
  - Current status: 327/327 automated tests passing.

---

## 3. ELENQ+ BETA Offline Architecture
- **Goal**: 100% self-contained, independent, local AI inference on user PC/hardware with zero dependence on external corporate rules, cloud APIs, or third-party background services.
- **No Ollama / No External Services**: Everything runs directly in-process. No background daemon, no Docker, no external network requirements.
- **Native GGUF Engine (`offline_engine.py`)**:
  - Drop-in `.gguf` weights stored in `ELENQ+ BETA/models/` (e.g., Qwen 2.5 0.5B / 1.5B Instruct, Llama-3.2-1B).
  - Directly binds embedded native runtime (`llama-cpp-python` / native bindings).
  - Deterministic air-gapped fallback synthesizer for zero-quota testing and unweighted execution.
- **Autonomous Sequential Council (`offline_council.py`)**:
  - 3-Agent Council:
    1. **Agent 1 (Proposer / Reasoner)**: Initial comprehensive resolution.
    2. **Agent 2 (Adversarial Critic)**: Counter-arguments, vulnerability analysis, edge-cases.
    3. **Agent 3 (Neutral Arbiter)**: Reconciles critique and proposal into final consensus.
  - **Sequential Memory-Swapping (<1.5 GB RAM footprint)**:
    - Never loads multiple models simultaneously into RAM.
    - Sequentially loads Agent 1 -> unloads & triggers `gc.collect()` -> loads Agent 2 -> unloads -> loads Agent 3.
    - Enables multi-agent council deliberation on standard consumer laptops without crashing memory.
- **Zero-Token Gatekeeper (`gatekeeper.py`)**:
  - Offline intent classifier routing queries to `Direct`, `Review`, `Council`, or `Deep Verify` without API token expenditure.

---

## 4. Solved Issues & Engineering Rules
1. **Search Follow-ups**:
   - Follow-up queries (e.g. "do a deep analysis", "give more well analysed response with evidence") must NOT be searched literally on DuckDuckGo.
   - `gatekeeper.py` and `public_search.py` resolve the conversation subject from chat history and strip meta-directives.
2. **Council Debate & Synthesis**:
   - Model name matching in debate responses is case-insensitive and quote-tolerant to prevent `0 valid response(s)` errors.
   - Adaptive timeouts: `min(28, ...)` for synthesis, `min(18, ...)` for debate members.
3. **Browser Accelerator UI**:
   - Do not abruptly flip to "unavailable" when a model is initializing; show model loading or seamless remote fallback.
4. **UI Styling**:
   - Light mode: Champagne rose / blush quartz palette (`#fff0f5` to `#faedf2`), jewel berry-rose user bubbles (`#db2777` / `#be185d`), deep charcoal text (`#10050d` / `#241420`) with 320px bottom scroll padding.
5. **Desktop PDF Code Guides (Auto-Update Rule)**:
   - Whenever ANY change (small or big) is made to `ELENQ` or `ELENQ+ BETA`, ALWAYS update the corresponding beginner-friendly & interview-ready PDF guide on the Desktop (`C:\Users\HARDIK SINGH\OneDrive\Desktop\ELENQ_Code_Guide.pdf` and `C:\Users\HARDIK SINGH\OneDrive\Desktop\ELENQ_PLUS_BETA_Code_Guide.pdf`) using `C:\Users\HARDIK SINGH\.gemini\antigravity\scratch\build_code_guides.py`.
