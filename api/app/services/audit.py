"""Audit bridge (§13). Phase 2B: all audit writes now go to the tamper-evident, hash-chained
compliance audit log. This thin wrapper preserves the Phase-1 call sites (cycle, payments,
ingestion, account actions) while the chain becomes the single source of audit truth."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.compliance import audit as chain
from app.compliance.models import AuditEntry


def audit(
    db: Session,
    *,
    event: str,
    lender_id: int | None = None,
    account_id: str | None = None,
    actor: str = "system",
    actor_id: int | None = None,
    detail: dict | None = None,
) -> AuditEntry:
    payload = dict(detail or {})
    # Legacy string actor (system/user) is preserved in detail; actor_id carries real identity.
    payload.setdefault("actor", actor)
    return chain.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type=event,
        target_type="account" if account_id else None,
        target_id=account_id,
        detail=payload,
    )
