"""Compliance & Audit API (Phase 2B). Role-gated per separation-of-duties: senders cannot
configure policy or run RBAC; only compliance roles can."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.engine.enums import Channel

from . import services
from .enums import (
    CAP_CONFIGURE_POLICY,
    CAP_DPDP,
    CAP_HANDLE_GRIEVANCE,
    CAP_MANAGE_CONSENT,
    CAP_MANAGE_RBAC,
    CAP_RUN_REPORTS,
    Role,
)
from .models import Grievance, PolicyConfig, RoleAssignment, User
from .rbac import Actor, require, seed_users

router = APIRouter(prefix="/compliance", tags=["compliance"])


# --- Policy ----------------------------------------------------------------------------
class PolicyBody(BaseModel):
    calling_window_start: str | None = None
    calling_window_end: str | None = None
    per_channel_daily_caps: dict | None = None
    female_agent_rule: bool | None = None
    third_party_contact_allowed: bool | None = None
    quiet_dates: list[str] | None = None
    grievance_blocks_escalation: bool | None = None


@router.get("/policy/{lender_id}")
def get_policy(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_CONFIGURE_POLICY))
) -> dict:
    p = db.get(PolicyConfig, lender_id) or PolicyConfig(lender_id=lender_id)
    return {
        "lender_id": lender_id,
        "calling_window_start": p.calling_window_start,
        "calling_window_end": p.calling_window_end,
        "per_channel_daily_caps": p.per_channel_daily_caps or {},
        "female_agent_rule": p.female_agent_rule,
        "third_party_contact_allowed": p.third_party_contact_allowed,
        "quiet_dates": p.quiet_dates or [],
        "grievance_blocks_escalation": p.grievance_blocks_escalation,
    }


@router.put("/policy/{lender_id}")
def update_policy(
    lender_id: int,
    body: PolicyBody,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    p = db.get(PolicyConfig, lender_id)
    if p is None:
        p = PolicyConfig(lender_id=lender_id)
        db.add(p)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    services.audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor.id,
        event_type="policy_changed",
        target_type="policy",
        target_id=str(lender_id),
        detail=body.model_dump(exclude_none=True),
    )
    db.commit()
    return get_policy(lender_id, db, actor)


# --- Consent ---------------------------------------------------------------------------
class ConsentBody(BaseModel):
    channel: Channel
    purpose: str = "collections"
    source: str = "agent"
    proof_ref: str | None = None
    lender_id: int


@router.get("/consent/{borrower_id}")
def consent_state(
    borrower_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_MANAGE_CONSENT))
) -> dict:
    return {"borrower_id": borrower_id, "items": services.consent_state(db, borrower_id)}


@router.post("/consent/{borrower_id}/capture")
def capture_consent(
    borrower_id: int,
    body: ConsentBody,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_MANAGE_CONSENT)),
) -> dict:
    services.capture_consent(
        db,
        lender_id=body.lender_id,
        borrower_id=borrower_id,
        channel=body.channel,
        purpose=body.purpose,
        source=body.source,
        proof_ref=body.proof_ref,
        actor_id=actor.id,
        now=datetime.now(),
    )
    return {"ok": True}


@router.post("/consent/{borrower_id}/withdraw")
def withdraw_consent(
    borrower_id: int,
    body: ConsentBody,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_MANAGE_CONSENT)),
) -> dict:
    services.withdraw_consent(
        db,
        lender_id=body.lender_id,
        borrower_id=borrower_id,
        channel=body.channel,
        purpose=body.purpose,
        actor_id=actor.id,
        now=datetime.now(),
    )
    return {
        "ok": True,
        "message": f"{body.channel.value} consent withdrawn — effective immediately",
    }


# --- Grievances ------------------------------------------------------------------------
class GrievanceBody(BaseModel):
    lender_id: int
    borrower_id: int
    channel: str = "phone"
    category: str = "conduct"


@router.get("/grievances/{lender_id}")
def list_grievances(
    lender_id: int,
    status: str | None = None,
    db: Session = Depends(get_db),
    _: Actor = Depends(require(CAP_HANDLE_GRIEVANCE)),
) -> dict:
    stmt = select(Grievance).where(Grievance.lender_id == lender_id).order_by(Grievance.id.desc())
    if status:
        stmt = stmt.where(Grievance.status == status)
    rows = db.scalars(stmt).all()
    return {
        "items": [
            {
                "id": g.id,
                "borrower_id": g.borrower_id,
                "status": g.status.value,
                "category": g.category,
                "hold_active": g.hold_active,
                "raised_at": g.raised_at,
                "sla_due_at": g.sla_due_at,
                "resolved_at": g.resolved_at,
            }
            for g in rows
        ]
    }


@router.post("/grievances")
def raise_grievance(
    body: GrievanceBody,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_HANDLE_GRIEVANCE)),
) -> dict:
    g = services.raise_grievance(
        db,
        lender_id=body.lender_id,
        borrower_id=body.borrower_id,
        channel=body.channel,
        category=body.category,
        actor_id=actor.id,
        now=datetime.now(),
    )
    return {"id": g.id, "hold_active": g.hold_active}


@router.post("/grievances/{grievance_id}/resolve")
def resolve_grievance(
    grievance_id: int,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_HANDLE_GRIEVANCE)),
) -> dict:
    g = services.resolve_grievance(
        db, grievance_id=grievance_id, actor_id=actor.id, now=datetime.now()
    )
    if g is None:
        raise HTTPException(404, "grievance not found")
    return {"id": g.id, "status": g.status.value, "hold_active": g.hold_active}


# --- DPDP ------------------------------------------------------------------------------
class ErasureBody(BaseModel):
    lender_id: int
    execute: bool = False


@router.post("/dpdp/{borrower_id}/erasure")
def erasure(
    borrower_id: int,
    body: ErasureBody,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_DPDP)),
) -> dict:
    services.request_erasure(
        db, lender_id=body.lender_id, borrower_id=borrower_id, actor_id=actor.id, now=datetime.now()
    )
    if body.execute:
        res = services.execute_erasure(
            db,
            lender_id=body.lender_id,
            borrower_id=borrower_id,
            actor_id=actor.id,
            now=datetime.now(),
        )
        return {"requested": True, "executed": True, **res}
    return {"requested": True, "executed": False}


@router.get("/dpdp/{borrower_id}/access")
def access(
    borrower_id: int,
    lender_id: int,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_DPDP)),
) -> dict:
    return services.access_export(
        db, lender_id=lender_id, borrower_id=borrower_id, actor_id=actor.id
    )


class BreachBody(BaseModel):
    lender_id: int
    description: str
    affected_count: int = 0


@router.post("/breach")
def breach(
    body: BreachBody, db: Session = Depends(get_db), actor: Actor = Depends(require(CAP_DPDP))
) -> dict:
    b = services.log_breach(
        db,
        lender_id=body.lender_id,
        description=body.description,
        affected_count=body.affected_count,
        actor_id=actor.id,
        now=datetime.now(),
    )
    return {"id": b.id, "notify_due_at": b.notify_due_at, "status": b.status}


# --- RBAC ------------------------------------------------------------------------------
@router.get("/users/{lender_id}")
def list_users(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_MANAGE_RBAC))
) -> dict:
    users = db.scalars(select(User).where(User.lender_id == lender_id)).all()
    out = []
    for u in users:
        roles = db.scalars(select(RoleAssignment.role).where(RoleAssignment.user_id == u.id)).all()
        out.append(
            {"id": u.id, "name": u.name, "email": u.email, "roles": [r.value for r in roles]}
        )
    return {"items": out}


class UserBody(BaseModel):
    lender_id: int
    name: str
    email: str
    role: Role


@router.post("/users")
def create_user(
    body: UserBody, db: Session = Depends(get_db), actor: Actor = Depends(require(CAP_MANAGE_RBAC))
) -> dict:
    u = User(lender_id=body.lender_id, name=body.name, email=body.email)
    db.add(u)
    db.flush()
    db.add(RoleAssignment(user_id=u.id, role=body.role, assigned_by=actor.id))
    services.audit.append(
        db,
        lender_id=body.lender_id,
        actor_id=actor.id,
        event_type="rbac_user_created",
        target_type="user",
        target_id=str(u.id),
        detail={"role": body.role.value},
    )
    db.commit()
    return {"id": u.id}


@router.post("/users/seed/{lender_id}")
def seed_demo_users(lender_id: int, db: Session = Depends(get_db)) -> dict:
    """Bootstrap one demo user per role (open — minimal-identity bootstrap)."""
    out = seed_users(db, lender_id)
    db.commit()
    return {"users": out}


# --- Reports ---------------------------------------------------------------------------
@router.get("/reports/{lender_id}/rbi-pack")
def rbi_pack(
    lender_id: int,
    date_from: datetime,
    date_to: datetime,
    db: Session = Depends(get_db),
    _: Actor = Depends(require(CAP_RUN_REPORTS)),
) -> dict:
    return services.rbi_audit_pack(db, lender_id=lender_id, date_from=date_from, date_to=date_to)


@router.get("/reports/{lender_id}/exception")
def exception(
    lender_id: int,
    date_from: datetime,
    date_to: datetime,
    db: Session = Depends(get_db),
    _: Actor = Depends(require(CAP_RUN_REPORTS)),
) -> dict:
    return services.exception_report(db, lender_id=lender_id, date_from=date_from, date_to=date_to)
