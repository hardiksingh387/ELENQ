"""Encrypted API-key storage; no secret is returned by a settings read."""
import os
from cryptography.fernet import Fernet, InvalidToken

PROVIDERS = ("openrouter", "groq", "gemini", "mistral")

class CredentialVault:
    def __init__(self, key=None):
        value = key if key is not None else os.getenv("ELENQ_CREDENTIAL_KEY", "")
        self.cipher = None
        if value:
            try:
                self.cipher = Fernet(value.encode("ascii"))
            except (ValueError, UnicodeError):
                raise RuntimeError("ELENQ_CREDENTIAL_KEY must be a Fernet encryption key.") from None

    @property
    def available(self):
        return self.cipher is not None

    def encrypt(self, value):
        if not self.cipher:
            raise ValueError("Provider connection storage requires ELENQ_CREDENTIAL_KEY on the server.")
        return self.cipher.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt_all(self, encrypted):
        if encrypted and not self.cipher:
            raise ValueError("Provider credentials cannot be opened: server encryption key is unavailable.")
        try:
            return {provider:self.cipher.decrypt(value.encode("ascii")).decode("utf-8") for provider,value in encrypted.items()}
        except (InvalidToken, ValueError, UnicodeError):
            raise ValueError("Provider credentials cannot be opened. Restore the server encryption key or reconnect the provider.") from None
