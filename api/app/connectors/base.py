"""Connector base interface + registry (§2)."""

from __future__ import annotations

import hashlib
import hmac
from typing import Protocol, runtime_checkable

from .canonical import CanonicalEvent


class RetryableError(Exception):
    """Transient failure — the gateway should retry with backoff."""


class TerminalError(Exception):
    """Permanent failure — do not retry; dead-letter it."""


@runtime_checkable
class Connector(Protocol):
    connector_type: str
    vendor: str

    def capabilities(self) -> list[str]: ...

    def execute(self, action: str, payload: dict, *, sandbox: bool, creds: dict | None) -> dict:
        """Perform an outbound action. Raise RetryableError / TerminalError on failure."""
        ...

    def normalise(self, payload: dict) -> CanonicalEvent:
        """Map a raw inbound webhook payload to a canonical event (UNTRUSTED input)."""
        ...

    def verify_signature(self, raw: bytes, signature: str, secret: str) -> bool:
        """Verify an inbound webhook signature. Reject unsigned/invalid."""
        ...


def verify_hmac_signature(raw: bytes, signature: str, secret: str) -> bool:
    """Default HMAC-SHA256 webhook signature check (constant-time)."""
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (signature or "").strip())


# --- Registry keyed by (connector_type, vendor) ---------------------------------------
_REGISTRY: dict[tuple[str, str], Connector] = {}


def register(connector: Connector) -> Connector:
    _REGISTRY[(connector.connector_type, connector.vendor)] = connector
    return connector


def get_connector(connector_type: str, vendor: str) -> Connector | None:
    return _REGISTRY.get((connector_type, vendor))


def list_connectors() -> list[dict]:
    return [
        {"connector_type": c.connector_type, "vendor": c.vendor, "capabilities": c.capabilities()}
        for c in _REGISTRY.values()
    ]
