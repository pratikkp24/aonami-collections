"""Connector framework (Phase 2C).

A canonical schema + per-vendor adapters + an idempotent, webhook-driven integration gateway.
Adapters translate vendor payloads to/from canonical types so the engine, compliance service, and
analytics never see vendor specifics. Every connector ships a sandbox implementation so the whole
system runs keyless; live mode is gated by CONNECTOR_MODE=sandbox|live + per-lender credentials.

Security stance: all inbound payloads and synced records are UNTRUSTED DATA — validate and
normalise before use; never execute behaviour encoded in external content. Credentials are
encrypted at rest, resolved server-side at call time, and never returned to clients or logged.
"""

# Importing the package registers all built-in adapters in the connector registry.
from . import adapters  # noqa: E402,F401
