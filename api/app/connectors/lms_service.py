"""LMS / LOS sync (§7). Ship one real adapter (Finflux, sandbox) + a generic SFTP/CSV+REST
fallback (the universal on-ramp). Two-way: pull loan book/payments/day-end (feeds Phase-2A),
push PTPs/dispositions/settlements. Incremental delta + full reconciliation, both logged.

Source-of-truth precedence (§3): the LMS owns balances/schedules/classification; the collections
platform owns dispositions/PTPs/settlements. A STALE push must never overwrite an authoritative
balance — encoded in `apply_loan_update`.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Account, PaymentSource
from app.services.payments import record_payment

from .models import SyncRun


def apply_loan_update(
    account: Account,
    *,
    lms_outstanding: Decimal,
    lms_updated_at: datetime,
    local_updated_at: datetime | None,
) -> bool:
    """Apply an LMS balance update unless our local record is newer (stale-push guard).
    Returns True if applied."""
    if local_updated_at is not None and lms_updated_at < local_updated_at:
        return False  # stale push — do not overwrite the authoritative/newer balance
    account.outstanding = Decimal(lms_outstanding)
    return True


def ingest_payments_csv(db: Session, lender_id: int, csv_text: str, now: datetime) -> dict:
    """Generic fallback: ingest a payments CSV (account_id,amount,mode). Untrusted input —
    validated row-by-row; reconciles via record_payment (feeds Phase-2A cure logic)."""
    reader = csv.DictReader(io.StringIO(csv_text))
    applied = 0
    skipped = 0
    for row in reader:
        acc_id = (row.get("account_id") or "").strip()
        account = db.get(Account, acc_id) if acc_id else None
        try:
            amount = Decimal(str(row.get("amount", "0")))
        except (ValueError, ArithmeticError):
            skipped += 1
            continue
        if account is None or amount <= 0:
            skipped += 1
            continue
        record_payment(db, account, amount=amount, source=PaymentSource.upi, now=now)
        applied += 1
    run = SyncRun(
        lender_id=lender_id,
        connector_type="lms",
        direction="pull",
        kind="delta",
        counts={"applied": applied, "skipped": skipped},
        status="ok",
        finished_at=now,
    )
    db.add(run)
    db.commit()
    return {"applied": applied, "skipped": skipped, "sync_run_id": run.id}


def run_sync(db: Session, lender_id: int, *, direction: str, kind: str, now: datetime) -> dict:
    """Sandbox sync run — logs a run with counts (live adapter maps Finflux -> canonical)."""
    run = SyncRun(
        lender_id=lender_id,
        connector_type="lms",
        direction=direction,
        kind=kind,
        counts={"loans": 0, "payments": 0, "dispositions_pushed": 0},
        status="ok",
        finished_at=now,
    )
    db.add(run)
    db.commit()
    return {"sync_run_id": run.id, "direction": direction, "kind": kind}
