"""Model & insights API (§11). Role-gated via the 2B RBAC. Model promotion/rollback is audited."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.compliance.enums import CAP_CONFIGURE_POLICY, CAP_MANAGE_RBAC, CAP_VIEW_AUDIT
from app.compliance.rbac import Actor, require
from app.core.db import get_db
from app.services.audit import audit

from . import governance, scoring
from . import train as train_mod
from .models import ModelVersion

router = APIRouter(prefix="/ml", tags=["ml"])

_LIGHT_METRIC_KEYS = ("auc", "mae", "base_rate", "n", "n_train", "n_val")


def _light_metrics(metrics: dict) -> dict:
    return {k: metrics[k] for k in _LIGHT_METRIC_KEYS if k in metrics}


@router.get("/registry")
def registry_list(
    db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(
        select(ModelVersion).order_by(ModelVersion.model, ModelVersion.version.desc())
    ).all()
    return {
        "items": [
            {
                "model": m.model,
                "version": m.version,
                "task": m.task,
                "metrics": _light_metrics(m.metrics or {}),
                "feature_list": m.feature_list,
                "train_window": m.train_window,
                "data_hash": m.data_hash[:12],
                "is_champion": m.is_champion,
                "promoted": m.promoted,
                "created_at": m.created_at,
            }
            for m in rows
        ]
    }


@router.get("/importance/{model}")
def feature_importance(
    model: str, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    from . import registry
    from .features import FEATURE_COLUMNS

    _, mv = registry.load(db, model)
    if mv is None:
        raise HTTPException(404, "model not found")
    imp = mv.metrics.get("importances") or []
    pairs = sorted(zip(FEATURE_COLUMNS, imp, strict=False), key=lambda t: abs(t[1]), reverse=True)
    return {
        "model": model,
        "version": mv.version,
        "importance": [{"feature": f, "weight": w} for f, w in pairs],
    }


@router.get("/fairness/{lender_id}")
def fairness(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    return governance.fairness_report(db, lender_id)


@router.get("/drift/{model}")
def drift(
    model: str, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    return governance.drift_report(db, model)


@router.get("/champion-challenger/{lender_id}")
def champion_challenger(
    lender_id: int,
    holdout: float = 0.2,
    db: Session = Depends(get_db),
    _: Actor = Depends(require(CAP_VIEW_AUDIT)),
) -> dict:
    return governance.champion_challenger(db, lender_id, holdout=holdout)


@router.get("/scores/{account_id}")
def account_scores(
    account_id: str, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    return {"account_id": account_id, "scores": scoring.get_scores(db, account_id)}


@router.post("/train")
def train(
    db: Session = Depends(get_db), actor: Actor = Depends(require(CAP_CONFIGURE_POLICY))
) -> dict:
    results = train_mod.train_all(db)
    audit(
        db,
        event="ml_models_trained",
        actor_id=actor.id,
        detail={"models": [r.get("model") for r in results]},
    )
    db.commit()
    return {"results": results}


@router.post("/score/{lender_id}")
def score(
    lender_id: int,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    res = scoring.batch_score(db, lender_id=lender_id)
    audit(db, event="ml_batch_scored", lender_id=lender_id, actor_id=actor.id, detail=res)
    db.commit()
    return res


@router.post("/promote/{model}/{version}")
def promote(
    model: str,
    version: int,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_MANAGE_RBAC)),
) -> dict:
    rows = db.scalars(select(ModelVersion).where(ModelVersion.model == model)).all()
    target = next((m for m in rows if m.version == version), None)
    if target is None:
        raise HTTPException(404, "version not found")
    for m in rows:
        m.promoted = m.version == version
        m.is_champion = m.version == version
    audit(
        db,
        event="ml_model_promoted",
        actor_id=actor.id,
        detail={"model": model, "version": version},
    )  # guardrail: every promotion audited
    db.commit()
    return {"model": model, "promoted_version": version}
