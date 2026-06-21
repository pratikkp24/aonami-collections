"""Training pipeline (§6) — `make train`. Reproducible: assemble -> TIME-BASED split -> train
(scikit-learn HistGradientBoosting; LightGBM/XGBoost are drop-in later) -> evaluate -> register.

Stores per-feature global importances + means with each model so the scoring service can produce
per-prediction reason codes (a SHAP-style attribution; real SHAP is a documented later swap)."""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, roc_auc_score
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.logging import configure_logging, get_logger

from . import registry
from .dataset import Dataset, build_dataset, temporal_split
from .features import FEATURE_COLUMNS, assert_no_protected_features

log = get_logger("train")

# model -> task
CATALOGUE = {
    "self_cure": "classification",
    "p2p": "classification",
    "broken_ptp": "classification",
    "expected_recovery": "regression",
}
MIN_ROWS = 40  # data-sufficiency floor before a model is trusted (else rule-based fallback)


def _xy(rows: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    x = np.array([r["x"] for r in rows], dtype=float)
    y = np.array([r["y"] for r in rows], dtype=float)
    return x, y


def train_model(db: Session, model: str) -> dict:
    assert_no_protected_features()
    task = CATALOGUE[model]
    ds: Dataset = build_dataset(db, model)
    if ds.n < MIN_ROWS:
        log.warning("insufficient data", extra={"extra_fields": {"model": model, "n": ds.n}})
        return {"model": model, "trained": False, "n": ds.n, "reason": "insufficient_data"}

    train_rows, val_rows = temporal_split(ds)
    if not train_rows or not val_rows:
        return {"model": model, "trained": False, "n": ds.n, "reason": "split_empty"}
    xtr, ytr = _xy(train_rows)
    xva, yva = _xy(val_rows)

    if task == "classification":
        if len(np.unique(ytr)) < 2:
            return {"model": model, "trained": False, "n": ds.n, "reason": "one_class"}
        est = HistGradientBoostingClassifier(max_depth=3, max_iter=120, learning_rate=0.08)
        est.fit(xtr, ytr)
        proba = est.predict_proba(xva)[:, 1]
        auc = float(roc_auc_score(yva, proba)) if len(np.unique(yva)) > 1 else 0.5
        metric = {"auc": round(auc, 4), "base_rate": round(float(ytr.mean()), 4)}
        scorer = "roc_auc"
    else:
        est = HistGradientBoostingRegressor(max_depth=3, max_iter=120, learning_rate=0.08)
        est.fit(xtr, ytr)
        pred = est.predict(xva)
        metric = {"mae": round(float(mean_absolute_error(yva, pred)), 2)}
        scorer = None

    # Global importances (permutation) + feature means for reason-code attribution.
    try:
        imp = permutation_importance(est, xva, yva, n_repeats=4, random_state=42, scoring=scorer)
        importances = [round(float(v), 5) for v in imp.importances_mean]
    except Exception:  # noqa: BLE001
        importances = [0.0] * len(FEATURE_COLUMNS)
    means = [round(float(v), 5) for v in xtr.mean(axis=0)]

    metrics = {
        **metric,
        "n": ds.n,
        "n_train": len(train_rows),
        "n_val": len(val_rows),
        "importances": importances,
        "feature_means": means,
    }
    mv = registry.register(
        db,
        model=model,
        task=task,
        estimator=est,
        metrics=metrics,
        feature_list=ds.feature_list,
        train_window=ds.train_window,
        data_hash=ds.data_hash,
    )
    log.info("trained", extra={"extra_fields": {"model": model, "version": mv.version, **metric}})
    return {"model": model, "trained": True, "version": mv.version, **metric, "n": ds.n}


def train_all(db: Session) -> list[dict]:
    return [train_model(db, m) for m in CATALOGUE]


def main() -> None:
    configure_logging()
    db = SessionLocal()
    try:
        results = train_all(db)
    finally:
        db.close()
    print("\n=== Aonami Collections — model training (Phase 3) ===")
    for r in results:
        if r.get("trained"):
            extra = f"auc={r.get('auc')}" if "auc" in r else f"mae={r.get('mae')}"
            print(f"  {r['model']:18} v{r['version']}  n={r['n']:5}  {extra}")
        else:
            print(f"  {r['model']:18} skipped ({r.get('reason')}, n={r.get('n')})")


if __name__ == "__main__":
    main()
