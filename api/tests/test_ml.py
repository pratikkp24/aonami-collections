"""Phase 3 ML tests (§13): leakage, temporal split, label windows, excluded features, reason codes,
rule fallback, compliance precedence, registry round-trip, champion/challenger."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sqlalchemy import select

from app.engine.enums import DelinquencyBucket, RiskBucket, Status
from app.ml import governance, registry, scoring
from app.ml.dataset import Dataset, temporal_split
from app.ml.features import (
    EXCLUDED_FEATURES,
    FEATURE_COLUMNS,
    assert_no_protected_features,
    compute_features,
)
from app.ml.labels import compute_label
from app.ml.models import AccountScore
from app.models import Account, AccountStateDaily, Lender, Payment, PaymentSource


def _lender(db) -> int:
    li = Lender(name="ML NBFC")
    db.add(li)
    db.flush()
    return li.id


def _snap(
    db, lid, acc_id, d: date, bucket, dpd, *, contacted=False, paid=False, ptp=False, out=10000
):
    db.add(
        AccountStateDaily(
            snapshot_date=d,
            account_id=acc_id,
            lender_id=lid,
            product="personal_loan",
            region="Mumbai",
            delinquency_bucket=bucket,
            dpd=dpd,
            outstanding=Decimal(out),
            status=Status.active,
            vintage_months=12,
            is_contacted_today=contacted,
            ptp_open=ptp,
            paid_today=paid,
        )
    )


def _account(db, lid, acc_id, **kw):
    a = Account(
        account_id=acc_id,
        lender_id=lid,
        borrower_name="x",
        phone_e164="+910000000000",
        risk_bucket=RiskBucket.medium,
        status=kw.get("status", Status.active),
        outstanding=Decimal(kw.get("out", 10000)),
        dpd=kw.get("dpd", 20),
        delinquency_bucket=kw.get("bucket", DelinquencyBucket.sma_0),
    )
    db.add(a)
    db.flush()
    return a


# --- guardrails ------------------------------------------------------------------------
def test_no_protected_features():
    assert_no_protected_features()  # raises if a protected feature leaks
    assert set(FEATURE_COLUMNS) & EXCLUDED_FEATURES == set()
    for banned in ("gender", "religion", "caste"):
        assert banned not in FEATURE_COLUMNS


# --- point-in-time / leakage -----------------------------------------------------------
def test_features_use_only_past_data_no_leakage(db):
    lid = _lender(db)
    _account(db, lid, "L-1")
    base = date(2026, 6, 1)
    for i in range(10):
        _snap(db, lid, "L-1", base + timedelta(days=i), DelinquencyBucket.sma_0, 10 + i)
    db.commit()
    as_of = base + timedelta(days=8)
    f1 = compute_features(db, "L-1", as_of)
    # Add a wildly different FUTURE snapshot (beyond the loop); features as-of must NOT change.
    _snap(db, lid, "L-1", base + timedelta(days=20), DelinquencyBucket.npa, 999, out=999999)
    db.commit()
    f2 = compute_features(db, "L-1", as_of)
    assert f1 == f2


def test_temporal_split_is_time_ordered():
    rows = [
        {"account_id": "a", "as_of": date(2026, 6, d), "x": [0.0], "y": 0.0} for d in range(1, 11)
    ]
    ds = Dataset("p2p", rows, FEATURE_COLUMNS, {}, "h")
    train, val = temporal_split(ds, 0.7)
    assert max(r["as_of"] for r in train) <= min(r["as_of"] for r in val)


def test_label_window_p2p(db):
    lid = _lender(db)
    _account(db, lid, "LB-1")
    base = date(2026, 6, 1)
    for i in range(20):
        paid = i == 5  # payment 5 days into the future window
        _snap(db, lid, "LB-1", base + timedelta(days=i), DelinquencyBucket.sma_0, 10, paid=paid)
    db.commit()
    assert compute_label(db, "LB-1", base, "p2p") == 1.0
    # A window starting after the payment sees none.
    assert compute_label(db, "LB-1", base + timedelta(days=8), "p2p") == 0.0


# --- registry round-trip + scoring -----------------------------------------------------
def _toy_model():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(80, len(FEATURE_COLUMNS)))
    y = (x[:, 0] > 0).astype(float)
    est = HistGradientBoostingClassifier(max_iter=30).fit(x, y)
    return est, x.mean(axis=0)


def test_registry_round_trip_and_scoring_reason_codes(db):
    lid = _lender(db)
    est, means = _toy_model()
    registry.register(
        db,
        model="p2p",
        task="classification",
        estimator=est,
        metrics={
            "auc": 0.9,
            "importances": [1.0] + [0.1] * (len(FEATURE_COLUMNS) - 1),
            "feature_means": list(means),
        },
        feature_list=FEATURE_COLUMNS,
        train_window={},
        data_hash="abc",
    )
    loaded, mv = registry.load(db, "p2p")
    assert loaded is not None and mv.version == 1

    _account(db, lid, "S-1")
    base = date(2026, 6, 1)
    for i in range(10):
        _snap(db, lid, "S-1", base + timedelta(days=i), DelinquencyBucket.sma_0, 10 + i)
    db.commit()
    acc = db.get(Account, "S-1")
    res = scoring.score_account(db, acc, base + timedelta(days=11), {"p2p": (loaded, mv)})
    db.commit()
    assert "p2p" in res
    row = db.scalar(select(AccountScore).where(AccountScore.account_id == "S-1"))
    assert row.reason_codes  # reason codes persisted


# --- engine fallback + compliance precedence -------------------------------------------
def test_risk_bucket_falls_back_to_rules_without_scores(db):
    lid = _lender(db)
    _account(db, lid, "F-1", dpd=12, out=40000)
    db.commit()
    bucket, source = scoring.risk_bucket_for(db, "F-1", dpd=12, outstanding=Decimal(40000))
    assert source == "rule" and bucket in set(RiskBucket)


def test_self_cure_suppression_is_bounded(db):
    """ML can only REDUCE contact in early buckets below the floor — never cross the regulatory
    escalation threshold (compliance/2A precedence)."""
    db.add(
        AccountScore(
            account_id="B-1", lender_id=1, model="self_cure", version=1, score=0.95, reason_codes=[]
        )
    )
    db.commit()
    # Early bucket, below floor -> suppression allowed.
    early = SimpleNamespace(account_id="B-1", delinquency_bucket=DelinquencyBucket.sma_0, dpd=20)
    ok, _ = scoring.should_suppress(db, early, agency_threshold=60)
    assert ok is True
    # Past the agency floor -> NEVER suppress (regulatory escalation due).
    late = SimpleNamespace(account_id="B-1", delinquency_bucket=DelinquencyBucket.sma_0, dpd=70)
    assert scoring.should_suppress(db, late, agency_threshold=60)[0] is False
    # Beyond early buckets -> NEVER suppress.
    deep = SimpleNamespace(account_id="B-1", delinquency_bucket=DelinquencyBucket.npa, dpd=20)
    assert scoring.should_suppress(db, deep, agency_threshold=60)[0] is False


# --- champion / challenger -------------------------------------------------------------
def test_champion_challenger_structure(db):
    lid = _lender(db)
    for i in range(8):
        aid = f"CC-{i}"
        _account(db, lid, aid, status=Status.paid if i % 2 == 0 else Status.active)
        db.add(
            AccountScore(
                account_id=aid,
                lender_id=lid,
                model="self_cure",
                version=1,
                score=0.8,
                reason_codes=[],
            )
        )
        db.add(Payment(account_id=aid, amount=Decimal(1000), source=PaymentSource.upi))
    db.commit()
    cc = governance.champion_challenger(db, lid, holdout=0.25)
    assert "challenger_ml" in cc and "champion_rule" in cc and "self_cure_cohort" in cc
    assert cc["self_cure_cohort"]["accounts"] == 8
