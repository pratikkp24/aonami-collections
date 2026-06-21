"""NACH / e-mandate re-presentation (§5) — the high-ROI lever and the demo centerpiece.

A bounced auto-debit re-presented on a better date (the borrower's salary cycle) is treated as a
primary recovery action. Return codes are classified table-driven as retriable vs terminal; a
successful debit reconciles via `record_payment`, feeding the Phase-2A cure/upgrade logic.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Account, PaymentSource
from app.services.audit import audit
from app.services.payments import record_payment

from . import gateway
from .base import get_connector
from .models import Mandate, NachPresentation, NachReturnCode

MAX_REPRESENT = 2  # cap re-presentations per mandate per cycle (policy)
SALARY_OFFSET_DAYS = 5  # re-present on a "better date" near the salary cycle

DEFAULT_RETURN_CODES = {
    "INSUFFICIENT_FUNDS": "retriable",
    "INSUFFICIENT_BALANCE": "retriable",
    "TECHNICAL_ERROR": "retriable",
    "EXCEED_LIMIT": "retriable",
    "ACCOUNT_CLOSED": "terminal",
    "MANDATE_CANCELLED": "terminal",
    "NO_SUCH_ACCOUNT": "terminal",
    "PAYMENT_STOPPED": "terminal",
}


def seed_return_codes(db: Session) -> None:
    for code, cls in DEFAULT_RETURN_CODES.items():
        if db.get(NachReturnCode, code) is None:
            db.add(
                NachReturnCode(
                    code=code, description=code.replace("_", " ").title(), classification=cls
                )
            )


def classify(db: Session, code: str | None) -> str:
    if not code:
        return "terminal"
    row = db.get(NachReturnCode, code)
    if row:
        return row.classification
    return "retriable"  # unknown codes are conservatively retriable (still attempt-capped)


def ensure_mandate(db: Session, account: Account, now: datetime) -> Mandate:
    m = db.scalar(
        select(Mandate).where(Mandate.account_id == account.account_id, Mandate.status == "active")
    )
    if m:
        return m
    conn = get_connector("nach", "razorpay")
    assert conn is not None, "nach connector not registered"
    res = conn.execute(
        "mandate_register", {"account_id": account.account_id}, sandbox=True, creds=None
    )
    m = Mandate(
        account_id=account.account_id,
        lender_id=account.lender_id,
        umrn=res["umrn"],
        status="active",
        max_amount=account.outstanding or Decimal(0),
        valid_from=now.date(),
        valid_to=(now + timedelta(days=365)).date(),
    )
    db.add(m)
    db.flush()
    return m


def schedule_present(
    db: Session, account: Account, mandate: Mandate, present_date, attempt_no: int
) -> NachPresentation:
    p = NachPresentation(
        mandate_id=mandate.id,
        account_id=account.account_id,
        lender_id=account.lender_id,
        amount=account.outstanding or Decimal(0),
        present_date=present_date,
        status="scheduled",
        attempt_no=attempt_no,
    )
    db.add(p)
    db.flush()
    return p


def attempt_presentation(db: Session, presentation: NachPresentation, now: datetime) -> dict:
    """Execute one scheduled presentation through the gateway; classify + reconcile/reschedule."""
    account = db.get(Account, presentation.account_id)
    if account is None:
        presentation.status = "terminal"
        return {"status": "terminal"}

    conn = get_connector("nach", "razorpay")
    assert conn is not None, "nach connector not registered"
    sandbox = settings.connector_mode != "live"
    result = gateway.call(
        db,
        connector=conn,
        action="present_debit",
        payload={
            "account_id": account.account_id,
            "amount": str(presentation.amount),
            "present_date": str(presentation.present_date),
            "attempt_no": presentation.attempt_no,
        },
        idempotency_key=f"nach-{account.account_id}-{presentation.present_date}-{presentation.attempt_no}",
        lender_id=account.lender_id,
        sandbox=sandbox,
    )
    presentation.provider_ref = result.get("provider_ref")

    if result["status"] == "success":
        presentation.status = "success"
        record_payment(db, account, amount=presentation.amount, source=PaymentSource.nach, now=now)
        audit(
            db,
            event="nach_debit_success",
            lender_id=account.lender_id,
            account_id=account.account_id,
            detail={
                "amount": str(presentation.amount),
                "umrn": presentation.mandate_id,
                "ref": presentation.provider_ref,
            },
        )
        return {"status": "success", "rescheduled": False}

    # returned
    code = result.get("return_code")
    presentation.status = "returned"
    presentation.return_code = code
    presentation.classification = classify(db, code)
    rescheduled = False
    if presentation.classification == "retriable" and presentation.attempt_no < MAX_REPRESENT:
        mandate = db.get(Mandate, presentation.mandate_id)
        if mandate is not None:
            next_date = presentation.present_date + timedelta(days=SALARY_OFFSET_DAYS)
            schedule_present(db, account, mandate, next_date, presentation.attempt_no + 1)
            rescheduled = True
    audit(
        db,
        event="nach_debit_returned",
        lender_id=account.lender_id,
        account_id=account.account_id,
        detail={
            "return_code": code,
            "classification": presentation.classification,
            "rescheduled": rescheduled,
        },
    )
    return {
        "status": "returned",
        "classification": presentation.classification,
        "rescheduled": rescheduled,
    }


def run_due_presentations(db: Session, now: datetime, lender_id: int | None = None) -> dict:
    """Process all scheduled presentations due on/before `now`. Idempotent per
    (account, date, attempt) via the gateway idempotency key."""
    stmt = select(NachPresentation).where(
        NachPresentation.status == "scheduled",
        NachPresentation.present_date <= now.date(),
    )
    if lender_id is not None:
        stmt = stmt.where(NachPresentation.lender_id == lender_id)
    due = db.scalars(stmt).all()
    counts = {"success": 0, "returned": 0, "rescheduled": 0}
    for p in due:
        r = attempt_presentation(db, p, now)
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        if r.get("rescheduled"):
            counts["rescheduled"] += 1
    db.commit()
    return counts
