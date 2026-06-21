"""Scoring service (§7-8). Batch-scores active accounts after the day-end job, writes scores +
reason codes to `account_scores` and the 2B audit log. The engine reads these; if a fresh score is
missing or a model is unavailable it FALLS BACK to the rule-based `assign_bucket` (cold-start)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.engine import RiskBucket, assign_bucket
from app.models import Account, AccountStateDaily
from app.services.audit import audit

from . import registry
from .features import FEATURE_COLUMNS, compute_features, to_vector
from .models import AccountScore

SCORE_MODELS = ["self_cure", "p2p", "broken_ptp", "expected_recovery"]
FRESH_DAYS = 7
SELF_CURE_SUPPRESS = 0.6  # leave high-self-cure accounts alone (the biggest cost lever)

# Human-readable reason templates per feature.
REASON_TEXT = {
    "dpd": "days past due",
    "bucket_severity": "delinquency severity",
    "dpd_velocity_7d": "recent DPD movement",
    "bucket_changes": "bucket volatility",
    "n_contacts": "contact history",
    "n_payments": "recent payments",
    "n_ptp_open": "open promise-to-pay",
    "engagement_rate": "engagement with outreach",
    "delivered_rate": "reachability",
    "outstanding_log": "outstanding exposure",
    "vintage_months": "months on book",
    "product_code": "product",
    "region_code": "region",
}


def _scoring_as_of(db: Session, lender_id: int | None) -> date:
    stmt = select(func.max(AccountStateDaily.snapshot_date))
    if lender_id is not None:
        stmt = stmt.where(AccountStateDaily.lender_id == lender_id)
    hi = db.scalar(stmt)
    return (hi + timedelta(days=1)) if hi else datetime.now().date()


def _reason_codes(x: list[float], mv) -> list[dict]:
    importances = mv.metrics.get("importances") or [0.0] * len(FEATURE_COLUMNS)
    means = mv.metrics.get("feature_means") or [0.0] * len(FEATURE_COLUMNS)
    contribs = []
    for i, col in enumerate(FEATURE_COLUMNS):
        c = importances[i] * (x[i] - means[i])
        contribs.append((col, c))
    contribs.sort(key=lambda t: abs(t[1]), reverse=True)
    out = []
    for col, c in contribs[:3]:
        if abs(c) < 1e-9:
            continue
        out.append(
            {
                "feature": col,
                "label": REASON_TEXT.get(col, col),
                "direction": "raises" if c > 0 else "lowers",
                "weight": round(float(c), 4),
            }
        )
    return out


def score_account(db: Session, account: Account, as_of: date, models: dict) -> dict:
    feats = compute_features(db, account.account_id, as_of)
    result: dict[str, float] = {}
    reasons: dict[str, list] = {}
    if feats is None:
        return result
    x = to_vector(feats)
    xa = np.array([x], dtype=float)
    for model, (est, mv) in models.items():
        if est is None:
            continue
        if mv.task == "classification":
            score = float(est.predict_proba(xa)[0, 1])
        else:
            score = float(est.predict(xa)[0])
        rc = _reason_codes(x, mv)
        result[model] = score
        reasons[model] = rc
        # upsert latest score
        db.execute(
            delete(AccountScore).where(
                AccountScore.account_id == account.account_id, AccountScore.model == model
            )
        )
        db.add(
            AccountScore(
                account_id=account.account_id,
                lender_id=account.lender_id,
                model=model,
                version=mv.version,
                score=score,
                reason_codes=rc,
            )
        )
    # Explainability: every treatment-relevant score is auditable.
    if result:
        audit(
            db,
            event="ml_scored",
            lender_id=account.lender_id,
            account_id=account.account_id,
            detail={
                "scores": {k: round(v, 4) for k, v in result.items()},
                "top_reason": (reasons.get("p2p") or [{}])[0].get("label"),
            },
        )
    return result


def batch_score(db: Session, lender_id: int | None = None) -> dict:
    as_of = _scoring_as_of(db, lender_id)
    models = {m: registry.load(db, m) for m in SCORE_MODELS}
    models = {m: v for m, v in models.items() if v[0] is not None}
    if not models:
        return {"scored": 0, "models": [], "reason": "no_trained_models"}

    stmt = select(Account)
    if lender_id is not None:
        stmt = stmt.where(Account.lender_id == lender_id)
    accounts = db.scalars(stmt).all()
    n = 0
    for acc in accounts:
        res = score_account(db, acc, as_of, models)
        if res:
            n += 1
            # ML drives the propensity/risk tier (NOT the regulatory delinquency bucket).
            acc.risk_bucket = _tier(res.get("p2p"), res.get("self_cure"), acc.bounce_count)
    db.commit()
    return {"scored": n, "as_of": str(as_of), "models": list(models.keys())}


def _tier(p2p: float | None, self_cure: float | None, _bounce: int = 0) -> RiskBucket:
    if p2p is None:
        return RiskBucket.medium
    if self_cure is not None and self_cure >= 0.6:
        return RiskBucket.self_cure
    if p2p >= 0.55:
        return RiskBucket.low
    if p2p < 0.30:
        return RiskBucket.high
    return RiskBucket.medium


def get_scores(db: Session, account_id: str) -> dict:
    rows = db.scalars(select(AccountScore).where(AccountScore.account_id == account_id)).all()
    return {
        r.model: {"score": r.score, "version": r.version, "reason_codes": r.reason_codes}
        for r in rows
    }


def _fresh_score(db: Session, account_id: str, model: str) -> AccountScore | None:
    row = db.scalar(
        select(AccountScore).where(
            AccountScore.account_id == account_id, AccountScore.model == model
        )
    )
    if row and row.scored_at >= datetime.now() - timedelta(days=FRESH_DAYS):
        return row
    return None


def risk_bucket_for(
    db: Session,
    account_id: str,
    *,
    dpd: int,
    outstanding,
    bounce_count: int = 0,
    flagged_willful: bool = False,
) -> tuple[RiskBucket, str]:
    """ML-driven propensity/strategy tier with rule-based fallback. Returns (bucket, source).

    This is the PROPENSITY layer only — the regulatory delinquency bucket (2A) is untouched, and
    the compliance gate (2B) still has final say on any action."""
    p2p = _fresh_score(db, account_id, "p2p")
    self_cure = _fresh_score(db, account_id, "self_cure")
    if flagged_willful:
        return RiskBucket.willful, "rule"
    if p2p is None:
        # Cold-start / model unavailable -> rule-based baseline (also the challenger).
        return (
            assign_bucket(
                dpd=dpd,
                outstanding=outstanding,
                bounce_count=bounce_count,
                flagged_willful=flagged_willful,
            ),
            "rule",
        )
    return _tier(p2p.score, self_cure.score if self_cure else None), "ml"


def should_suppress(db: Session, account, agency_threshold: int = 60) -> tuple[bool, dict | None]:
    """ML self-cure suppression — leave high-self-cure accounts alone (lighter touch). Hard bounds:
    only in the early buckets and only below the regulatory escalation floor, so ML can never
    suppress a contact that regulation/compliance requires; it only ever REDUCES contact."""
    from app.engine.enums import DelinquencyBucket

    sc = _fresh_score(db, account.account_id, "self_cure")
    if sc is None or sc.score < SELF_CURE_SUPPRESS:
        return False, None
    if account.delinquency_bucket not in (DelinquencyBucket.current, DelinquencyBucket.sma_0):
        return False, None  # never suppress past early delinquency (regulatory bound)
    if account.dpd >= agency_threshold:
        return False, None  # never suppress once escalation is due
    return True, {"self_cure": round(sc.score, 3), "reasons": sc.reason_codes}


def main() -> None:
    from app.core.db import SessionLocal
    from app.core.logging import configure_logging

    configure_logging()
    db = SessionLocal()
    try:
        result = batch_score(db)
    finally:
        db.close()
    print(f"Batch scored {result.get('scored')} accounts · models {result.get('models')}")


if __name__ == "__main__":
    main()
