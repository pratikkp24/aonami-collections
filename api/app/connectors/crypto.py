"""Credential encryption at rest (§2). Fernet key derived from a server-side passphrase.

Secrets are encrypted before storage, decrypted only at call time, and never returned to clients
or logged. A real deployment supplies CONNECTOR_SECRET_KEY via a secrets manager / KMS.
"""

from __future__ import annotations

import base64
import hashlib
import json

from cryptography.fernet import Fernet

from app.core.config import settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.connector_secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(secrets: dict) -> str:
    return _fernet().encrypt(json.dumps(secrets).encode()).decode()


def decrypt(token: str) -> dict:
    return json.loads(_fernet().decrypt(token.encode()).decode())
