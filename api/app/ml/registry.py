"""Lightweight model registry (§6). Versions each model with metrics, training window, feature list,
and a hash of the training data; artefacts are pickled to disk and loaded by version. (A small
custom table instead of MLflow — justified in DECISIONS.md to keep the stack keyless/lightweight.)
"""

from __future__ import annotations

import pickle
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ModelVersion

ARTIFACT_DIR = Path(__file__).resolve().parents[2] / ".models"
ARTIFACT_DIR.mkdir(exist_ok=True)


def next_version(db: Session, model: str) -> int:
    last = db.scalar(
        select(ModelVersion.version)
        .where(ModelVersion.model == model)
        .order_by(ModelVersion.version.desc())
        .limit(1)
    )
    return (last or 0) + 1


def register(
    db: Session,
    *,
    model: str,
    task: str,
    estimator,
    metrics: dict,
    feature_list: list[str],
    train_window: dict,
    data_hash: str,
) -> ModelVersion:
    version = next_version(db, model)
    path = ARTIFACT_DIR / f"{model}_v{version}.pkl"
    with open(path, "wb") as f:
        pickle.dump(estimator, f)

    is_first = (
        db.scalar(select(ModelVersion.id).where(ModelVersion.model == model).limit(1)) is None
    )
    mv = ModelVersion(
        model=model,
        version=version,
        task=task,
        metrics=metrics,
        feature_list=feature_list,
        train_window=train_window,
        data_hash=data_hash,
        artifact_path=str(path),
        is_champion=is_first,
        promoted=True,  # newest trained model serves by default; promote/rollback toggles this
    )
    db.add(mv)
    db.commit()
    return mv


def latest(db: Session, model: str) -> ModelVersion | None:
    return db.scalar(
        select(ModelVersion)
        .where(ModelVersion.model == model, ModelVersion.promoted.is_(True))
        .order_by(ModelVersion.version.desc())
        .limit(1)
    )


def load(db: Session, model: str, version: int | None = None):
    if version is None:
        mv = latest(db, model)
    else:
        mv = db.scalar(
            select(ModelVersion).where(ModelVersion.model == model, ModelVersion.version == version)
        )
    if mv is None:
        return None, None
    with open(mv.artifact_path, "rb") as f:
        return pickle.load(f), mv
