"""ML schema models (Phase 3) — model registry + per-account scores. Own `ml` Postgres namespace."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "ml"


class ModelVersion(Base):
    """A trained model artefact + its provenance (training window, features, data hash, metrics)."""

    __tablename__ = "model_registry"
    __table_args__ = (
        UniqueConstraint("model", "version", name="uq_model_version"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    model: Mapped[str] = mapped_column(String(40))  # self_cure | p2p | broken_ptp | ...
    version: Mapped[int] = mapped_column(Integer)
    task: Mapped[str] = mapped_column(String(20))  # classification | regression
    metrics: Mapped[dict] = mapped_column(JSONB, default=dict)  # auc, n, base_rate, ...
    feature_list: Mapped[list] = mapped_column(JSONB, default=list)
    train_window: Mapped[dict] = mapped_column(JSONB, default=dict)  # {from, to}
    data_hash: Mapped[str] = mapped_column(String(64))
    artifact_path: Mapped[str] = mapped_column(String(300))
    is_champion: Mapped[bool] = mapped_column(Boolean, default=False)
    promoted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AccountScore(Base):
    """Latest score per (account, model). Reason codes are SHAP-style top contributors."""

    __tablename__ = "account_scores"
    __table_args__ = (
        Index("ix_score_lookup", "account_id", "model"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(String(64))
    lender_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    model: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)
    reason_codes: Mapped[list] = mapped_column(JSONB, default=list)
    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
