"""Label definitions (§5). Each label is observed in a FUTURE window strictly after `as_of` — the
other half of the point-in-time discipline. Windows are documented in DECISIONS.md.

- self_cure: bucket back to `current` within N days with <= k contacts (cured ~on its own).
- p2p: any payment within the horizon.
- broken_ptp: an open PTP at as_of that is not honoured (no payment) in the window.
- expected_recovery: amount recovered over the window (regression).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.enums import DelinquencyBucket
from app.models import AccountStateDaily, Payment

WINDOWS = {  # days
    "self_cure": 21,
    "p2p": 14,
    "broken_ptp": 14,
    "expected_recovery": 21,
}
SELF_CURE_MAX_CONTACTS = 1


def _future_snaps(db: Session, account_id: str, as_of: date, days: int) -> list[AccountStateDaily]:
    return list(
        db.scalars(
            select(AccountStateDaily)
            .where(
                AccountStateDaily.account_id == account_id,
                AccountStateDaily.snapshot_date >= as_of,
                AccountStateDaily.snapshot_date <= as_of + timedelta(days=days),
            )
            .order_by(AccountStateDaily.snapshot_date)
        ).all()
    )


def compute_label(db: Session, account_id: str, as_of: date, model: str) -> float | None:
    days = WINDOWS[model]
    snaps = _future_snaps(db, account_id, as_of, days)
    if len(snaps) < max(3, days // 3):  # need enough future to observe an outcome
        return None

    if model == "p2p":
        return 1.0 if any(s.paid_today for s in snaps) else 0.0

    if model == "self_cure":
        cured = snaps[-1].delinquency_bucket == DelinquencyBucket.current
        contacts = sum(1 for s in snaps if s.is_contacted_today)
        return 1.0 if (cured and contacts <= SELF_CURE_MAX_CONTACTS) else 0.0

    if model == "broken_ptp":
        # Only defined when a PTP is open at as_of.
        if not snaps[0].ptp_open:
            return None
        paid = any(s.paid_today for s in snaps)
        return 0.0 if paid else 1.0  # broken = not honoured

    if model == "expected_recovery":
        total = db.scalar(select(Payment.amount).where(Payment.account_id == account_id).limit(1))
        _ = total
        payments = db.scalars(select(Payment).where(Payment.account_id == account_id)).all()
        amt = sum(
            (
                p.amount
                for p in payments
                if as_of <= p.created_at.date() <= as_of + timedelta(days=days)
            ),
            Decimal(0),
        )
        return float(amt)

    return None
