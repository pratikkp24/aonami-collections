"""Append-only audit log helper (§13)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import AuditLog


def audit(
    db: Session,
    *,
    event: str,
    lender_id: int | None = None,
    account_id: str | None = None,
    actor: str = "system",
    detail: dict | None = None,
) -> AuditLog:
    row = AuditLog(
        lender_id=lender_id,
        account_id=account_id,
        actor=actor,
        event=event,
        detail=detail or {},
    )
    db.add(row)
    return row
