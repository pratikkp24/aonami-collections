"""Bounded Compliance & Audit service (Phase 2B).

This package owns consent, grievances, recording metadata, RBAC, policy, the tamper-evident audit
log, and DPDP workflows. It is the SINGLE AUTHORITY on whether a borrower interaction may occur:
the engine/cycle call `ComplianceGate.evaluate(...)` and never read these tables directly, so the
service can be extracted into its own deployable later.

Separation of duties is the load-bearing rationale: the roles that send communications cannot
modify policy or the audit log. The boundary (own schema + own interface) enforces it.
"""
