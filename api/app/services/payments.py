"""Payment recording + reconciliation (§6.E)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.engine.enums import Status
from app.models import Account, Payment, PaymentSource, PaymentStatus

from .audit import audit


def record_payment(
    db: Session,
    account: Account,
    *,
    amount: Decimal,
    source: PaymentSource,
    now: datetime,
) -> Payment:
    """Record a payment and reconcile it against the account's outstanding."""
    amount = Decimal(amount)
    payment = Payment(
        account_id=account.account_id,
        amount=amount,
        source=source,
        status=PaymentStatus.reconciled,
        reconciled_at=now,
    )
    db.add(payment)

    account.paid_today = True
    new_outstanding = (account.outstanding or Decimal(0)) - amount
    if new_outstanding <= 0:
        account.outstanding = Decimal("0.00")
        account.status = Status.paid
        account.dpd = 0
        account.ptp_date = None
        account.next_run_at = None
        # Full clearance cures delinquency (day-end will move the bucket to current).
        account.delinquency_since = None
    else:
        account.outstanding = new_outstanding
        account.status = Status.partially_paid
        # Partial cure: advance the oldest-unpaid-due forward ~one cycle (30d), so SMA
        # buckets de-escalate at day-end. NPA stays sticky (handled in recompute_bucket).
        if account.delinquency_since is not None:
            account.delinquency_since = account.delinquency_since + timedelta(days=30)

    audit(
        db,
        event="payment_reconciled",
        lender_id=account.lender_id,
        account_id=account.account_id,
        detail={
            "amount": str(amount),
            "source": source.value,
            "outstanding_after": str(account.outstanding),
            "status": account.status.value,
        },
    )
    return payment
