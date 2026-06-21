"""Collections flow analytics (Phase 2A §5), computed from the `account_state_daily` spine.

All functions are filterable by date range, product, region, and vintage band. Bucket movement
is derived by comparing two snapshots; severity ordering decides forward-roll vs cure.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.enums import DELINQUENCY_SEVERITY, DelinquencyBucket, LifecycleState
from app.models import Account, AccountStateDaily

BUCKET_ORDER = [
    DelinquencyBucket.current,
    DelinquencyBucket.sma_0,
    DelinquencyBucket.sma_1,
    DelinquencyBucket.sma_2,
    DelinquencyBucket.npa,
    DelinquencyBucket.written_off,
]
NPA = DelinquencyBucket.npa
DEFAULT_PROVISION_COVERAGE = Decimal("0.5")  # PCR assumption for Net NPA (documented)


@dataclass
class Filters:
    product: str | None = None
    region: str | None = None
    vintage_min: int | None = None
    vintage_max: int | None = None


def _apply_filters(stmt, f: Filters):
    if f.product:
        stmt = stmt.where(AccountStateDaily.product == f.product)
    if f.region:
        stmt = stmt.where(AccountStateDaily.region == f.region)
    if f.vintage_min is not None:
        stmt = stmt.where(AccountStateDaily.vintage_months >= f.vintage_min)
    if f.vintage_max is not None:
        stmt = stmt.where(AccountStateDaily.vintage_months <= f.vintage_max)
    return stmt


def date_bounds(db: Session, lender_id: int) -> tuple[date | None, date | None]:
    row = db.execute(
        select(
            func.min(AccountStateDaily.snapshot_date),
            func.max(AccountStateDaily.snapshot_date),
        ).where(AccountStateDaily.lender_id == lender_id)
    ).one()
    return row[0], row[1]


def _snapshot_on(
    db: Session, lender_id: int, on: date, f: Filters
) -> dict[str, AccountStateDaily]:
    stmt = select(AccountStateDaily).where(
        AccountStateDaily.lender_id == lender_id, AccountStateDaily.snapshot_date == on
    )
    stmt = _apply_filters(stmt, f)
    return {r.account_id: r for r in db.scalars(stmt).all()}


def _resolve_range(
    db: Session, lender_id: int, from_date: date | None, to_date: date | None
) -> tuple[date, date]:
    lo, hi = date_bounds(db, lender_id)
    if lo is None or hi is None:
        raise ValueError("no snapshots — run the simulation")
    return (from_date or lo, to_date or hi)


# ---------------------------------------------------------------------------------------
def roll_rates(
    db: Session, lender_id: int, from_date=None, to_date=None, f: Filters = Filters()
) -> dict:
    a, b = _resolve_range(db, lender_id, from_date, to_date)
    start = _snapshot_on(db, lender_id, a, f)
    end = _snapshot_on(db, lender_id, b, f)

    rows = []
    for bucket in BUCKET_ORDER[:-1]:
        sev = DELINQUENCY_SEVERITY[bucket]
        opening = [s for s in start.values() if s.delinquency_bucket == bucket]
        n = len(opening)
        open_val = sum((s.outstanding for s in opening), Decimal(0))
        fwd_v = cure_v = Decimal(0)
        fwd_n = cure_n = 0
        for s in opening:
            e = end.get(s.account_id)
            if not e:
                continue
            esev = DELINQUENCY_SEVERITY[e.delinquency_bucket]
            if esev > sev:
                fwd_n += 1
                fwd_v += s.outstanding
            elif esev < sev:
                cure_n += 1
                cure_v += s.outstanding
        rows.append(
            {
                "bucket": bucket.value,
                "opening_count": n,
                "opening_value": str(open_val),
                "roll_forward_pct": round(fwd_n / n, 4) if n else 0.0,
                "roll_forward_value_pct": float(fwd_v / open_val) if open_val else 0.0,
                "cure_pct": round(cure_n / n, 4) if n else 0.0,
                "cure_value_pct": float(cure_v / open_val) if open_val else 0.0,
            }
        )
    return {"from": str(a), "to": str(b), "rows": rows}


def transition_matrix(
    db: Session, lender_id: int, from_date=None, to_date=None, f: Filters = Filters()
) -> dict:
    a, b = _resolve_range(db, lender_id, from_date, to_date)
    start = _snapshot_on(db, lender_id, a, f)
    end = _snapshot_on(db, lender_id, b, f)
    labels = [bk.value for bk in BUCKET_ORDER]
    index = {bk: i for i, bk in enumerate(BUCKET_ORDER)}
    matrix = [[0 for _ in labels] for _ in labels]
    for acc, s in start.items():
        e = end.get(acc)
        if not e:
            continue
        matrix[index[s.delinquency_bucket]][index[e.delinquency_bucket]] += 1
    return {"from": str(a), "to": str(b), "labels": labels, "matrix": matrix}


def cure_rates(
    db: Session, lender_id: int, from_date=None, to_date=None, f: Filters = Filters()
) -> dict:
    rr = roll_rates(db, lender_id, from_date, to_date, f)
    return {
        "from": rr["from"],
        "to": rr["to"],
        "rows": [
            {
                "bucket": r["bucket"],
                "cure_pct": r["cure_pct"],
                "cure_value_pct": r["cure_value_pct"],
            }
            for r in rr["rows"]
        ],
    }


def npa_formation(
    db: Session, lender_id: int, from_date=None, to_date=None, f: Filters = Filters()
) -> dict:
    a, b = _resolve_range(db, lender_id, from_date, to_date)
    start = _snapshot_on(db, lender_id, a, f)
    end = _snapshot_on(db, lender_id, b, f)

    standard_open = sum(
        (s.outstanding for s in start.values() if s.delinquency_bucket != NPA), Decimal(0)
    )

    # Formation summed across consecutive snapshots (catches accounts that crossed into NPA
    # mid-window, not just first-vs-last), counting each account's first NPA crossing once.
    stmt = select(AccountStateDaily).where(
        AccountStateDaily.lender_id == lender_id,
        AccountStateDaily.snapshot_date >= a,
        AccountStateDaily.snapshot_date <= b,
    )
    stmt = _apply_filters(stmt, f).order_by(AccountStateDaily.snapshot_date)
    prior: dict[str, DelinquencyBucket] = {}
    counted: set[str] = set()
    new_npa_value = Decimal(0)
    for r in db.scalars(stmt).all():
        was = prior.get(r.account_id)
        if (
            r.delinquency_bucket == NPA
            and was is not None
            and was != NPA
            and r.account_id not in counted
        ):
            new_npa_value += r.outstanding
            counted.add(r.account_id)
        prior[r.account_id] = r.delinquency_bucket

    # GNPA / NNPA from the closing snapshot.
    total_close = sum((e.outstanding for e in end.values()), Decimal(0))
    npa_close = sum(
        (e.outstanding for e in end.values() if e.delinquency_bucket == NPA), Decimal(0)
    )
    gnpa = float(npa_close / total_close) if total_close else 0.0
    net_npa = npa_close * (1 - DEFAULT_PROVISION_COVERAGE)
    nnpa = float(net_npa / total_close) if total_close else 0.0

    return {
        "from": str(a),
        "to": str(b),
        "npa_formation_value": str(new_npa_value),
        "npa_formation_rate": float(new_npa_value / standard_open) if standard_open else 0.0,
        "gnpa_ratio": round(gnpa, 4),
        "nnpa_ratio": round(nnpa, 4),
        "provision_coverage_assumed": float(DEFAULT_PROVISION_COVERAGE),
    }


def recovery_by_bucket(
    db: Session, lender_id: int, from_date=None, to_date=None, f: Filters = Filters()
) -> dict:
    a, b = _resolve_range(db, lender_id, from_date, to_date)
    start = _snapshot_on(db, lender_id, a, f)
    end = _snapshot_on(db, lender_id, b, f)
    rows = []
    for bucket in BUCKET_ORDER[:-1]:
        opening = [s for s in start.values() if s.delinquency_bucket == bucket]
        open_val = sum((s.outstanding for s in opening), Decimal(0))
        recovered = Decimal(0)
        for s in opening:
            e = end.get(s.account_id)
            if e and e.outstanding < s.outstanding:
                recovered += s.outstanding - e.outstanding
        rows.append(
            {
                "bucket": bucket.value,
                "opening_value": str(open_val),
                "recovered_value": str(recovered),
                "recovery_pct": float(recovered / open_val) if open_val else 0.0,
            }
        )
    return {"from": str(a), "to": str(b), "rows": rows}


def operational(
    db: Session, lender_id: int, from_date=None, to_date=None, f: Filters = Filters()
) -> dict:
    a, b = _resolve_range(db, lender_id, from_date, to_date)
    stmt = select(AccountStateDaily).where(
        AccountStateDaily.lender_id == lender_id,
        AccountStateDaily.snapshot_date >= a,
        AccountStateDaily.snapshot_date <= b,
    )
    stmt = _apply_filters(stmt, f)
    rows = db.scalars(stmt).all()

    accounts = {r.account_id for r in rows}
    contacted = {r.account_id for r in rows if r.is_contacted_today}
    total = len(accounts)

    # PTP fulfilment from the orthogonal lifecycle state set by the day-end job (kept vs broken
    # are resolved across days, unlike a single snapshot row).
    lc = db.execute(
        select(Account.lifecycle_state, func.count())
        .where(Account.lender_id == lender_id)
        .group_by(Account.lifecycle_state)
    ).all()
    counts: dict[LifecycleState | None, int] = {}
    for state, n in lc:
        counts[state] = n
    kept = counts.get(LifecycleState.ptp_kept, 0)
    broken = counts.get(LifecycleState.ptp_broken, 0)
    open_ptp = counts.get(LifecycleState.ptp_open, 0)
    resolved = kept + broken
    return {
        "from": str(a),
        "to": str(b),
        "accounts": total,
        "contact_rate": round(len(contacted) / total, 4) if total else 0.0,
        "ptp_open": open_ptp,
        "ptp_kept": kept,
        "ptp_broken": broken,
        "ptp_fulfilment_rate": round(kept / resolved, 4) if resolved else 0.0,
        "broken_ptp_rate": round(broken / resolved, 4) if resolved else 0.0,
    }


VINTAGE_BANDS = [("0-6", 0, 6), ("7-12", 7, 12), ("13-24", 13, 24), ("25+", 25, 10_000)]


def cohorts(db: Session, lender_id: int, as_of=None, f: Filters = Filters()) -> dict:
    _, hi = date_bounds(db, lender_id)
    on = as_of or hi
    if on is None:
        return {"as_of": None, "rows": []}
    snap = _snapshot_on(db, lender_id, on, f)
    rows = []
    for label, lo_v, hi_v in VINTAGE_BANDS:
        band = [s for s in snap.values() if lo_v <= s.vintage_months <= hi_v]
        n = len(band)
        delinquent = sum(1 for s in band if s.delinquency_bucket != DelinquencyBucket.current)
        npa = sum(1 for s in band if s.delinquency_bucket == NPA)
        rows.append(
            {
                "vintage": label,
                "accounts": n,
                "delinquent_pct": round(delinquent / n, 4) if n else 0.0,
                "npa_pct": round(npa / n, 4) if n else 0.0,
            }
        )
    return {"as_of": str(on), "rows": rows}
