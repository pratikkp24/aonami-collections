"""DLT/TRAI registry (§Scope). Modelled + mock-validated: in sandbox a registration auto-succeeds;
a live integration would call the operator portal. SMS sendability checks against this registry."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.audit import audit

from .models import DltRegistration


def register(db: Session, *, lender_id, kind: str, identifier: str, category="service_implicit",
             actor_id=None) -> DltRegistration:
    existing = db.scalar(
        select(DltRegistration).where(
            DltRegistration.lender_id == lender_id,
            DltRegistration.kind == kind,
            DltRegistration.identifier == identifier,
        )
    )
    if existing:
        existing.status = "registered"
        reg = existing
    else:
        reg = DltRegistration(
            lender_id=lender_id, kind=kind, identifier=identifier, category=category,
            status="registered",  # sandbox mock-validation; live calls the operator portal
        )
        db.add(reg)
    audit(
        db, event="dlt_registered", lender_id=lender_id, actor_id=actor_id,
        detail={"kind": kind, "identifier": identifier, "category": category},
    )
    db.flush()
    return reg


def is_registered(db: Session, lender_id: int, kind: str, identifier: str | None) -> bool:
    if not identifier:
        return False
    reg = db.scalar(
        select(DltRegistration).where(
            DltRegistration.lender_id == lender_id,
            DltRegistration.kind == kind,
            DltRegistration.identifier == identifier,
            DltRegistration.status == "registered",
        )
    )
    return reg is not None
