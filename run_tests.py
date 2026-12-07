"""Offline test entry point. It cannot consume provider quota, even accidentally."""
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def main():
    import dotenv
    # Disable dotenv before importing any application module (works with old dotenv too).
    dotenv.load_dotenv = lambda *args, **kwargs: False
    for name in ("OPENROUTER_API_KEY","GROQ_API_KEY","GEMINI_API_KEY","MISTRAL_API_KEY"):
        os.environ[name] = "offline-test-key"
    os.environ["ELENQ_ENABLE_WEB_SEARCH"] = "false"
    os.environ["ELENQ_PUBLIC_SEARCH_ENABLED"] = "false"
    os.environ["ELENQ_SERVICE_SETTINGS_PATH"] = ""
    os.environ["ELENQ_ENV"] = "development"
    os.environ["ELENQ_CREDENTIAL_KEY"] = ""
    os.environ["ELENQ_LOCAL_MODEL"] = ""
    with tempfile.TemporaryDirectory(prefix="elenq-test-") as folder:
        os.environ["ELENQ_DATABASE_PATH"] = os.path.join(folder,"bootstrap.sqlite3")
        with patch.object(socket.socket,"connect",side_effect=AssertionError("NETWORK DISABLED IN TESTS")), \
             patch.object(socket.socket,"connect_ex",side_effect=AssertionError("NETWORK DISABLED IN TESTS")), \
             patch("socket.getaddrinfo",side_effect=AssertionError("DNS DISABLED IN TESTS")):
            test_dir = str(Path(__file__).resolve().parent / "tests")
            suite = unittest.defaultTestLoader.discover(test_dir,pattern="test_*.py",top_level_dir=test_dir)
            result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)

if __name__ == "__main__":
    main()
