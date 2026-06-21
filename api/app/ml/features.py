"""Point-in-time feature assembly (§4). The #1 risk is leakage, so features are computed STRICTLY
from data dated before the prediction `as_of` date; labels (labels.py) come from the future window.

No protected attributes or proxies (§2): gender/religion/caste are never collected and are asserted
absent from the feature list; borrower name/phone (PII) are excluded too. Region is included but the
fairness report (governance.py) checks disparity across it.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.enums import DELINQUENCY_SEVERITY, DelinquencyBucket
from app.models import AccountStateDaily, Attempt

# The numeric feature matrix, in a fixed order. Models train/score on exactly these.
FEATURE_COLUMNS = [
    "dpd",
    "bucket_severity",
    "dpd_velocity_7d",
    "bucket_changes",
    "n_contacts",
    "n_payments",
    "n_ptp_open",
    "engagement_rate",
    "delivered_rate",
    "outstanding_log",
    "vintage_months",
    "product_code",
    "region_code",
]

# Attributes that must NEVER enter a model (protected classes, their proxies, and PII).
EXCLUDED_FEATURES = frozenset(
    {
        "gender",
        "sex",
        "religion",
        "caste",
        "community",
        "borrower_name",
        "name",
        "phone",
        "phone_e164",
        "email",
    }
)

_PRODUCTS = ["personal_loan", "two_wheeler", "business_loan", "credit_card"]
_REGIONS = [
    "Mumbai",
    "Delhi",
    "Bengaluru",
    "Hyderabad",
    "Chennai",
    "Pune",
    "Kolkata",
    "Ahmedabad",
    "Jaipur",
    "Lucknow",
    "Surat",
    "Indore",
    "Nagpur",
    "Coimbatore",
]


def _code(value: str, table: list[str]) -> int:
    try:
        return table.index(value)
    except ValueError:
        return len(table)  # unknown bucket


def compute_features(db: Session, account_id: str, as_of: date) -> dict | None:
    """Assemble the as-of feature row for one account, using ONLY data before `as_of`."""
    snaps = db.scalars(
        select(AccountStateDaily)
        .where(
            AccountStateDaily.account_id == account_id,
            AccountStateDaily.snapshot_date < as_of,
        )
        .order_by(AccountStateDaily.snapshot_date)
    ).all()
    if not snaps:
        return None

    last = snaps[-1]
    # DPD ~7 days before the latest snapshot, for velocity.
    prior = next(
        (s for s in reversed(snaps[:-1]) if (last.snapshot_date - s.snapshot_date).days >= 7),
        snaps[0],
    )
    bucket_changes = sum(
        1
        for a, b in zip(snaps, snaps[1:], strict=False)
        if a.delinquency_bucket != b.delinquency_bucket
    )
    n_contacts = sum(1 for s in snaps if s.is_contacted_today)
    n_payments = sum(1 for s in snaps if s.paid_today)
    n_ptp_open = sum(1 for s in snaps if s.ptp_open)

    attempts = db.scalars(
        select(Attempt).where(Attempt.account_id == account_id, Attempt.sent_at < as_of)
    ).all()
    n_att = len(attempts)
    delivered_rate = (sum(1 for a in attempts if a.delivered) / n_att) if n_att else 0.0
    engagement_rate = (sum(1 for a in attempts if a.engaged) / n_att) if n_att else 0.0

    outstanding = float(last.outstanding or 0)
    import math

    return {
        "dpd": float(last.dpd),
        "bucket_severity": float(DELINQUENCY_SEVERITY.get(last.delinquency_bucket, 0)),
        "dpd_velocity_7d": float(last.dpd - prior.dpd),
        "bucket_changes": float(bucket_changes),
        "n_contacts": float(n_contacts),
        "n_payments": float(n_payments),
        "n_ptp_open": float(n_ptp_open),
        "engagement_rate": engagement_rate,
        "delivered_rate": delivered_rate,
        "outstanding_log": math.log1p(max(0.0, outstanding)),
        "vintage_months": float(last.vintage_months),
        "product_code": float(_code(last.product, _PRODUCTS)),
        "region_code": float(_code(last.region, _REGIONS)),
    }


def to_vector(features: dict) -> list[float]:
    return [features[c] for c in FEATURE_COLUMNS]


def assert_no_protected_features() -> None:
    """Structural guard: the feature list must contain none of the excluded attributes."""
    bad = set(FEATURE_COLUMNS) & EXCLUDED_FEATURES
    if bad:
        raise AssertionError(f"protected/PII features leaked into the model: {bad}")


# Current bucket helper for label computation.
def bucket_is_resolved(bucket: DelinquencyBucket) -> bool:
    return bucket == DelinquencyBucket.current
