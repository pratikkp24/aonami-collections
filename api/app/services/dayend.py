"""Day-end (EOD) classification + snapshot (Phase 2A §2, §4).

Idempotent and re-runnable for a given date:
- recomputes DPD (from the oldest unpaid due date) and each facility's own bucket,
- stamps the borrower's WORST status onto every facility (borrower-level classification),
- manages NPA sub-classification by time-in-NPA,
- updates orthogonal lifecycle state (PTP kept/broken/open),
- writes one `account_state_daily` row per account for the date (the analytics spine).

Idempotency: recompute is a fixpoint, NPA stickiness is order-independent, and the snapshot is
upserted (delete-by-date then insert). The job does NOT reset per-day flags — that happens at the
next calendar day's first decision cycle — so re-running a date yields identical rows.

Note: this is an EOD batch. Buckets it computes feed the *next* day's collection cycles — a
realistic one-day lag, exactly like a real EOD classification batch.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.engine import (
    DelinquencyBucket,
    DelinquencyConfig,
    LifecycleState,
    Status,
    dpd_from,
    npa_class_for,
    recompute_bucket,
    worst_bucket,
)
from app.models import Account, AccountStateDaily, Borrower, ProductConfig


def _config_map(db: Session, lender_id: int) -> dict[str, DelinquencyConfig]:
    rows = db.scalars(select(ProductConfig).where(ProductConfig.lender_id == lender_id)).all()
    return {
        r.product: DelinquencyConfig(
            sma_0_max=r.sma_0_max,
            sma_1_max=r.sma_1_max,
            sma_2_max=r.sma_2_max,
            npa_doubtful_months=r.npa_doubtful_months,
        )
        for r in rows
    }


def _vintage_months(opened_on: date | None, as_of: date) -> int:
    if opened_on is None:
        return 0
    return max(0, (as_of.year - opened_on.year) * 12 + (as_of.month - opened_on.month))


def _update_lifecycle(account: Account, as_of: date) -> None:
    if account.ptp_date is None:
        return
    ptp_day = account.ptp_date.date()
    if ptp_day >= as_of and account.status == Status.promise_to_pay:
        account.lifecycle_state = LifecycleState.ptp_open
    elif ptp_day < as_of:
        kept = account.status in (Status.paid, Status.partially_paid) or account.paid_today
        account.lifecycle_state = LifecycleState.ptp_kept if kept else LifecycleState.ptp_broken


def run_day_end(db: Session, snapshot_date: date, lender_id: int | None = None) -> dict:
    """Run the EOD classification + snapshot for `snapshot_date`. Returns a small summary."""
    stmt = select(Account)
    if lender_id is not None:
        stmt = stmt.where(Account.lender_id == lender_id)
    accounts = db.scalars(stmt).all()

    cfg_cache: dict[int, dict[str, DelinquencyConfig]] = {}

    def cfg_for(acc: Account) -> DelinquencyConfig:
        per_lender = cfg_cache.setdefault(acc.lender_id, _config_map(db, acc.lender_id))
        return per_lender.get(acc.product, DelinquencyConfig())

    # Group facilities by borrower (fall back to the account itself when unlinked).
    groups: dict[tuple[str, object], list[Account]] = {}
    for a in accounts:
        key: tuple[str, object] = (
            ("b", a.borrower_id) if a.borrower_id is not None else ("a", a.account_id)
        )
        groups.setdefault(key, []).append(a)

    for key, facilities in groups.items():
        for a in facilities:
            cfg = cfg_for(a)
            a.dpd = dpd_from(a.delinquency_since, snapshot_date, a.outstanding)
            a.facility_bucket = recompute_bucket(a.dpd, a.outstanding, a.facility_bucket, cfg)
            if a.facility_bucket == DelinquencyBucket.npa:
                if a.npa_since is None:
                    a.npa_since = snapshot_date
                a.npa_class = npa_class_for(a.npa_since, snapshot_date, cfg)
            else:
                a.npa_since = None
                a.npa_class = None

        worst = worst_bucket([a.facility_bucket for a in facilities])
        for a in facilities:
            a.delinquency_bucket = worst  # borrower-level stamp
            _update_lifecycle(a, snapshot_date)

        if key[0] == "b":
            borrower = db.get(Borrower, key[1])
            if borrower is not None:
                borrower.worst_bucket = worst

    # Idempotent snapshot: clear this date's rows, then write fresh.
    del_stmt = delete(AccountStateDaily).where(AccountStateDaily.snapshot_date == snapshot_date)
    if lender_id is not None:
        del_stmt = del_stmt.where(AccountStateDaily.lender_id == lender_id)
    db.execute(del_stmt)

    bucket_counts: dict[str, int] = {}
    for a in accounts:
        bucket_counts[a.delinquency_bucket.value] = (
            bucket_counts.get(a.delinquency_bucket.value, 0) + 1
        )
        ptp_open = (
            a.status == Status.promise_to_pay
            and a.ptp_date is not None
            and a.ptp_date.date() >= snapshot_date
        )
        db.add(
            AccountStateDaily(
                snapshot_date=snapshot_date,
                account_id=a.account_id,
                borrower_id=a.borrower_id,
                lender_id=a.lender_id,
                product=a.product,
                region=a.region,
                delinquency_bucket=a.delinquency_bucket,
                dpd=a.dpd,
                outstanding=a.outstanding,
                status=a.status,
                vintage_months=_vintage_months(a.opened_on, snapshot_date),
                is_contacted_today=a.contacted_today,
                ptp_open=ptp_open,
                paid_today=a.paid_today,
            )
        )

    db.commit()
    return {
        "snapshot_date": str(snapshot_date),
        "accounts": len(accounts),
        "by_bucket": bucket_counts,
    }
