"""Compliance domain services: consent, grievance, DPDP workflows, regulatory reports (§5,6,9,10).

These read collections tables for reporting/erasure (the boundary is one-way: the engine must not
read compliance tables, but the compliance service may read collections data for its duties)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.engine.enums import Channel
from app.models import Account, Attempt, Borrower, DecisionRow, Payment

from . import audit
from .enums import ConsentState, GrievanceStatus
from .models import (
    AuditEntry,
    BreachEvent,
    ConsentEntry,
    DataSubjectRequest,
    DsrStatus,
    DsrType,
    Grievance,
    Recording,
)

GRIEVANCE_SLA_DAYS = 7
ERASURE_DUE_DAYS = 30
BREACH_NOTIFY_HOURS = 72


# --- Consent (DPDP) --------------------------------------------------------------------
def capture_consent(
    db, *, lender_id, borrower_id, channel: Channel, purpose, source, proof_ref, actor_id, now
):
    entry = ConsentEntry(
        borrower_id=borrower_id,
        channel=channel,
        purpose=purpose,
        state=ConsentState.granted,
        source=source,
        proof_ref=proof_ref,
        granted_at=now,
    )
    db.add(entry)
    audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type="consent_granted",
        target_type="borrower",
        target_id=str(borrower_id),
        detail={"channel": channel.value, "purpose": purpose, "source": source},
    )
    db.commit()
    return entry


def withdraw_consent(db, *, lender_id, borrower_id, channel: Channel, purpose, actor_id, now):
    """Withdrawal takes effect immediately (the gate reads the latest ledger entry)."""
    entry = ConsentEntry(
        borrower_id=borrower_id,
        channel=channel,
        purpose=purpose,
        state=ConsentState.withdrawn,
        withdrawn_at=now,
        source="borrower_request",
    )
    db.add(entry)
    audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type="consent_withdrawn",
        target_type="borrower",
        target_id=str(borrower_id),
        detail={"channel": channel.value, "purpose": purpose},
    )
    db.commit()
    return entry


def consent_state(db, borrower_id) -> list[dict]:
    rows = db.scalars(
        select(ConsentEntry)
        .where(ConsentEntry.borrower_id == borrower_id)
        .order_by(ConsentEntry.id)
    ).all()
    latest: dict[tuple[str, str], ConsentEntry] = {}
    for r in rows:
        latest[(r.channel.value, r.purpose)] = r
    return [
        {"channel": ch, "purpose": pu, "state": e.state.value, "at": e.created_at}
        for (ch, pu), e in latest.items()
    ]


# --- Grievance (RBI RBC) ---------------------------------------------------------------
def raise_grievance(db, *, lender_id, borrower_id, channel, category, actor_id, now):
    g = Grievance(
        borrower_id=borrower_id,
        lender_id=lender_id,
        channel=channel,
        category=category,
        status=GrievanceStatus.open,
        hold_active=True,
        sla_due_at=now + timedelta(days=GRIEVANCE_SLA_DAYS),
    )
    db.add(g)
    db.flush()
    audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type="grievance_raised",
        target_type="grievance",
        target_id=str(g.id),
        detail={"borrower_id": borrower_id, "category": category, "hold": True},
    )
    db.commit()
    return g


def resolve_grievance(db, *, grievance_id, actor_id, now):
    g = db.get(Grievance, grievance_id)
    if g is None:
        return None
    g.status = GrievanceStatus.resolved
    g.hold_active = False  # lifting the hold re-enables escalation
    g.resolved_at = now
    audit.append(
        db,
        lender_id=g.lender_id,
        actor_id=actor_id,
        event_type="grievance_resolved",
        target_type="grievance",
        target_id=str(g.id),
        detail={"borrower_id": g.borrower_id, "hold": False},
    )
    db.commit()
    return g


# --- DPDP data-subject workflows -------------------------------------------------------
def request_erasure(db, *, lender_id, borrower_id, actor_id, now):
    dsr = DataSubjectRequest(
        borrower_id=borrower_id,
        lender_id=lender_id,
        type=DsrType.erasure,
        status=DsrStatus.pending,
        due_at=now + timedelta(days=ERASURE_DUE_DAYS),
    )
    db.add(dsr)
    db.flush()
    audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type="erasure_requested",
        target_type="borrower",
        target_id=str(borrower_id),
        detail={"dsr_id": dsr.id},
    )
    db.commit()
    return dsr


def execute_erasure(db, *, lender_id, borrower_id, actor_id, now):
    """Redact borrower PII while preserving audit-chain integrity (we never modify audit rows —
    we record THAT an erasure occurred, not the erased values)."""
    borrower = db.get(Borrower, borrower_id)
    if borrower:
        borrower.name = "[erased]"
        borrower.phone_e164 = "[erased]"
        borrower.email = None
    accounts = db.scalars(select(Account).where(Account.borrower_id == borrower_id)).all()
    for a in accounts:
        a.borrower_name = "[erased]"
        a.phone_e164 = "[erased]"
        a.email = None
    # Mark any pending erasure DSRs completed.
    for dsr in db.scalars(
        select(DataSubjectRequest).where(
            DataSubjectRequest.borrower_id == borrower_id,
            DataSubjectRequest.type == DsrType.erasure,
            DataSubjectRequest.status == DsrStatus.pending,
        )
    ).all():
        dsr.status = DsrStatus.completed
        dsr.executed_at = now
    audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type="erasure_executed",
        target_type="borrower",
        target_id=str(borrower_id),
        detail={"fields": ["name", "phone", "email"], "accounts": len(accounts)},
    )
    db.commit()
    return {"borrower_id": borrower_id, "accounts_erased": len(accounts)}


def access_export(db, *, lender_id, borrower_id, actor_id):
    borrower = db.get(Borrower, borrower_id)
    accounts = db.scalars(select(Account).where(Account.borrower_id == borrower_id)).all()
    acc_ids = [a.account_id for a in accounts]
    attempts = (
        db.scalars(select(Attempt).where(Attempt.account_id.in_(acc_ids))).all() if acc_ids else []
    )
    payments = (
        db.scalars(select(Payment).where(Payment.account_id.in_(acc_ids))).all() if acc_ids else []
    )
    consent = consent_state(db, borrower_id)
    grievances = db.scalars(select(Grievance).where(Grievance.borrower_id == borrower_id)).all()
    audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type="access_exported",
        target_type="borrower",
        target_id=str(borrower_id),
        detail={"accounts": len(acc_ids)},
    )
    db.commit()
    return {
        "borrower": {
            "id": borrower_id,
            "name": borrower.name if borrower else None,
            "phone": borrower.phone_e164 if borrower else None,
            "email": borrower.email if borrower else None,
        },
        "accounts": [
            {"account_id": a.account_id, "product": a.product, "outstanding": str(a.outstanding)}
            for a in accounts
        ],
        "attempts": [
            {"channel": t.channel.value, "sent_at": t.sent_at, "delivered": t.delivered}
            for t in attempts
        ],
        "payments": [
            {"amount": str(p.amount), "source": p.source.value, "at": p.created_at}
            for p in payments
        ],
        "consent": consent,
        "grievances": [
            {"id": g.id, "status": g.status.value, "raised_at": g.raised_at} for g in grievances
        ],
    }


def log_breach(db, *, lender_id, description, affected_count, actor_id, now):
    b = BreachEvent(
        lender_id=lender_id,
        description=description,
        affected_count=affected_count,
        notify_due_at=now + timedelta(hours=BREACH_NOTIFY_HOURS),
        status="open",
    )
    db.add(b)
    db.flush()
    audit.append(
        db,
        lender_id=lender_id,
        actor_id=actor_id,
        event_type="breach_logged",
        target_type="breach",
        target_id=str(b.id),
        detail={"affected": affected_count, "notify_due_at": str(b.notify_due_at)},
    )
    db.commit()
    return b


# --- Regulatory reports (§10) ----------------------------------------------------------
def rbi_audit_pack(db, *, lender_id, date_from, date_to) -> dict:
    def _in_range(q):
        return q.where(AuditEntry.created_at >= date_from, AuditEntry.created_at <= date_to)

    actions = db.scalars(
        _in_range(
            select(AuditEntry).where(
                AuditEntry.lender_id == lender_id,
                AuditEntry.event_type.in_(["outbound_action", "gate_eval"]),
            )
        ).order_by(AuditEntry.id)
    ).all()
    calling_hours_defers = db.scalars(
        select(DecisionRow)
        .join(Account)
        .where(
            Account.lender_id == lender_id,
            DecisionRow.compliance_block.in_(["quiet_hours", "calling_window"]),
            DecisionRow.decided_at >= date_from,
            DecisionRow.decided_at <= date_to,
        )
    ).all()
    recordings = db.scalars(select(Recording).where(Recording.lender_id == lender_id)).all()
    grievances = db.scalars(select(Grievance).where(Grievance.lender_id == lender_id)).all()
    consents = db.scalars(
        select(ConsentEntry)
        .join(Borrower, ConsentEntry.borrower_id == Borrower.id)
        .where(Borrower.lender_id == lender_id)
    ).all()
    return {
        "lender_id": lender_id,
        "from": str(date_from),
        "to": str(date_to),
        "fair_practices_actions": len(actions),
        "calling_hours_violations": len(calling_hours_defers),
        "recording_index": [
            {
                "id": r.id,
                "attempt_id": r.attempt_id,
                "ref": r.storage_ref,
                "channel": r.channel.value,
            }
            for r in recordings
        ],
        "grievance_register": [
            {
                "id": g.id,
                "borrower_id": g.borrower_id,
                "status": g.status.value,
                "raised_at": g.raised_at,
            }
            for g in grievances
        ],
        "consent_records": len(consents),
    }


def exception_report(db, *, lender_id, date_from, date_to) -> dict:
    blocked = db.scalars(
        select(DecisionRow)
        .join(Account)
        .where(
            Account.lender_id == lender_id,
            DecisionRow.compliance_block.is_not(None),
            DecisionRow.decided_at >= date_from,
            DecisionRow.decided_at <= date_to,
        )
        .order_by(DecisionRow.decided_at.desc())
        .limit(500)
    ).all()
    by_reason: dict[str, int] = {}
    for d in blocked:
        by_reason[d.compliance_block] = by_reason.get(d.compliance_block, 0) + 1
    return {
        "lender_id": lender_id,
        "from": str(date_from),
        "to": str(date_to),
        "total": len(blocked),
        "by_reason": by_reason,
        "items": [
            {
                "account_id": d.account_id,
                "at": d.decided_at,
                "block": d.compliance_block,
                "reason": d.reason,
            }
            for d in blocked[:100]
        ],
    }
