"""Metrics + audit-log routers (§9 /metrics, §10.5 compliance & audit)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.compliance import audit as audit_chain
from app.compliance.models import AuditEntry
from app.core.db import get_db
from app.models import DecisionRow, Lender
from app.schemas import MetricsResponse

from .helpers import compute_metrics

router = APIRouter(tags=["metrics"])


@router.get("/metrics/{lender_id}", response_model=MetricsResponse)
def metrics(lender_id: int, db: Session = Depends(get_db)) -> MetricsResponse:
    if not db.get(Lender, lender_id):
        raise HTTPException(404, "lender not found")
    return MetricsResponse(**compute_metrics(db, lender_id))


@router.get("/audit")
def audit_log(
    db: Session = Depends(get_db),
    lender_id: int | None = None,
    account_id: str | None = None,
    event: str | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    """Read the tamper-evident hash-chained audit log (Phase 2B)."""
    stmt = select(AuditEntry).order_by(AuditEntry.id.desc())
    if lender_id is not None:
        stmt = stmt.where(AuditEntry.lender_id == lender_id)
    if account_id:
        stmt = stmt.where(AuditEntry.target_id == account_id)
    if event:
        stmt = stmt.where(AuditEntry.event_type == event)
    rows = db.scalars(stmt.limit(limit)).all()
    return {
        "items": [
            {
                "id": r.id,
                "at": r.created_at,
                "actor": (r.detail or {}).get("actor", "system"),
                "actor_id": r.actor_id,
                "event": r.event_type,
                "account_id": r.target_id if r.target_type == "account" else None,
                "detail": r.detail,
                "entry_hash": r.entry_hash[:12],
            }
            for r in rows
        ]
    }


@router.get("/audit/verify")
def audit_verify(db: Session = Depends(get_db), lender_id: int | None = None) -> dict:
    """Re-walk the hash chain and report the first broken link (if any)."""
    return audit_chain.verify(db, lender_id)


@router.get("/compliance/{lender_id}")
def compliance_holds(
    db: Session = Depends(get_db),
    lender_id: int = 0,
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    """Deferred / blocked actions and why (§10.5)."""
    rows = db.scalars(
        select(DecisionRow)
        .where(DecisionRow.compliance_block.is_not(None))
        .order_by(DecisionRow.decided_at.desc())
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "account_id": r.account_id,
                "at": r.decided_at,
                "block": r.compliance_block,
                "reason": r.reason,
                "run_at": r.run_at,
            }
            for r in rows
        ]
    }
