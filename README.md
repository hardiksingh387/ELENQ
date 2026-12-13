# ELENQ

**Intelligence, examined.**  
Live demo: https://elenq.onrender.com

ELENQ is a multi-model AI verification and consensus engine built with Python, Flask, SQLite, and vanilla JavaScript. Instead of blindly trusting a single model's output, ELENQ routes queries across adaptive verification modes, runs multi-round model debates, preserves minority disagreements, and separates model consensus from live web evidence.

---

## Core Features

- **Zero-Token Gatekeeper (`gatekeeper.py`)**: Deterministic query router that selects the right depth without wasting API calls:
  - **Direct**: Fast single-model answer for straightforward coding, math, and general questions.
  - **Review**: Two-model pipeline where one model drafts and an independent model audits for flaws.
  - **Council**: 3–5 diverse models answer in parallel, cross-examine each other across rounds, and compute Model Agreement (%).
  - **Deep Verify**: Grounds Council answers with DuckDuckGo search and safe public URL retrieval.
- **Disagreement Preservation**: Tracks consensus without blind majority voting; valid minority counter-arguments stay visible.
- **Hybrid Browser + Server Fallback**: Optional client-side WebGPU classification (`static/local_ai_worker.js`) with automatic fallback to local native GGUF (`offline_engine.py`) or remote LLM analysis.
- **Fault-Tolerant Provider Layer (`provider_manager.py`, `model_registry.py`)**: Supports Groq, Gemini, OpenRouter, Mistral, and Nvidia with cooldown tracking and automatic failover.
- **Security & Privacy**: Fernet-encrypted user API keys (`credentials.py`), `scrypt` password hashing, SSRF-hardened web reader (`public_web.py`), and XSS-sanitized Markdown/KaTeX rendering.

---

## Tech Stack

- **Backend**: Python 3.12+, Flask, SQLite, Waitress
- **Frontend**: HTML5, CSS3 (Dark & Champagne Rose Light themes), Vanilla JavaScript, WebGPU / WebLLM
- **Testing**: 327 offline unit & integration tests (`run_tests.py`)

---

## Quick Start (Local Development)

```bash
git clone https://github.com/hardiksingh387/ELENQ.git
cd ELENQ
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
# source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

For production deployment (e.g., Render):
```bash
python serve.py
```

---

## Environment Variables

Configure these in `.env` or your hosting dashboard (never commit secrets):

- **Providers**: `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `MISTRAL_API_KEY`
- **Production Security**: `ELENQ_ENV=production`, `ELENQ_CREDENTIAL_KEY`, `ELENQ_ALLOWED_HOSTS`, `ELENQ_TRUST_PROXY=1`
- **Optional Features**: `ELENQ_ENABLE_WEB_SEARCH=true`, `ELENQ_PUBLIC_SEARCH_ENABLED=true`

---

## Running Tests

The automated suite runs completely offline with zero API quota usage:

```bash
python run_tests.py
```

---

## Author

Created and engineered by **Hardik Singh** (with UI design support from Ankita Das).  
GitHub: https://github.com/hardiksingh387
