# Current validation — 1 October 2026

**323 backend tests, 40 frontend checks and 9 GPU loader/cancellation checks passed.** All 56 Python files compiled. Imports, six first-party JavaScript syntax checks, production startup/security headers, account/API runtime wiring and public credential-pattern checks passed. Automated tests used zero real AI-provider calls.

New regressions cover bounded recovery from blocked search destinations, local-runtime cooldown/recovery/deadlines, account-isolated saved-chat selection and restoration of full server reports. Two saved-panel browser checks were added (60 defined). This follow-up could not run browser checks: the browser-automation sandbox helper failed to start, including after reset. The previous 58 checks passed at desktop/mobile widths before this follow-up; that is historical evidence, not a current browser run.

Previously verified live: public search returned four sources without AI quota; image analysis described a synthetic image through a reserve model after two failures. Browser inference succeeded on one identical-position fixture, but false consensus on opposition was rejected. Small local models remain optional and validated; live image generation remains unverified.

Run `venv\Scripts\python.exe run_tests.py`, `node tests/frontend_unit.cjs`, and `node tests/gpu_loader_test.cjs`. For browser validation without Node, run `venv\Scripts\python.exe tests/browser_server.py`, open http://127.0.0.1:5097/ and select **Run offline browser checks**. The browser server blocks provider network calls and uses a temporary database.

See [RUNTIME_RECOVERY.md](RUNTIME_RECOVERY.md) for behavior and external requirements. The source/mirror/ZIP are hash-verified; `.env`, credentials, databases and private images are excluded.
