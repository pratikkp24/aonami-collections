"""Connectors schema models (Phase 2C). Own `connectors` Postgres namespace."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "connectors"


class ConnectorConfig(Base):
    __tablename__ = "connector_config"
    __table_args__ = (
        UniqueConstraint("lender_id", "connector_type", "vendor", name="uq_connector"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    connector_type: Mapped[str] = mapped_column(String(40))
    vendor: Mapped[str] = mapped_column(String(60))
    mode: Mapped[str] = mapped_column(String(12), default="sandbox")  # sandbox | live
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)  # non-secret config only
    health: Mapped[str] = mapped_column(String(20), default="unknown")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ConnectorCredential(Base):
    """Encrypted-at-rest vendor credentials. Never returned to the client, never logged."""

    __tablename__ = "connector_credentials"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    connector_config_id: Mapped[int] = mapped_column(BigInteger)
    ciphertext: Mapped[str] = mapped_column(Text)  # Fernet token
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Mandate(Base):
    """e-NACH / UPI-Autopay mandate registry."""

    __tablename__ = "mandates"
    __table_args__ = (Index("ix_mandate_account", "account_id"), {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(String(64))
    lender_id: Mapped[int] = mapped_column(BigInteger)
    vendor: Mapped[str] = mapped_column(String(60), default="razorpay")
    umrn: Mapped[str] = mapped_column(String(60))  # unique mandate ref
    status: Mapped[str] = mapped_column(String(20), default="active")  # registered|active|cancelled
    max_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class NachPresentation(Base):
    __tablename__ = "nach_presentations"
    __table_args__ = (
        Index("ix_present_account", "account_id"),
        Index("ix_present_status", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    mandate_id: Mapped[int] = mapped_column(BigInteger)
    account_id: Mapped[str] = mapped_column(String(64))
    lender_id: Mapped[int] = mapped_column(BigInteger)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    present_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        String(20), default="scheduled"
    )  # scheduled|presented|success|returned
    return_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    classification: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )  # retriable|terminal
    attempt_no: Mapped[int] = mapped_column(Integer, default=1)
    provider_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class NachReturnCode(Base):
    """Configurable return-code classification (retriable vs terminal)."""

    __tablename__ = "nach_return_codes"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))
    classification: Mapped[str] = mapped_column(String(20))  # retriable | terminal


class WebhookEvent(Base):
    """Inbound webhook events — deduped by (vendor, event_id) for idempotency."""

    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("vendor", "event_id", name="uq_webhook_event"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    vendor: Mapped[str] = mapped_column(String(60))
    event_id: Mapped[str] = mapped_column(String(120))
    signature_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    received_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ConnectorCall(Base):
    """Outbound gateway call log (idempotency + retry/circuit-break audit trail)."""

    __tablename__ = "connector_calls"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_idem"),
        Index("ix_call_vendor", "vendor"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    vendor: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(60))
    idempotency_key: Mapped[str] = mapped_column(String(120))
    correlation_id: Mapped[str] = mapped_column(String(40))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | retry | dead
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DlqItem(Base):
    """Dead-letter queue — terminal failures land here with alerting (logged)."""

    __tablename__ = "dlq_items"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    vendor: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(40))  # outbound | webhook
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str] = mapped_column(String(300))
    retried: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SyncRun(Base):
    __tablename__ = "sync_runs"
    __table_args__ = (Index("ix_sync_lender", "lender_id"), {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    connector_type: Mapped[str] = mapped_column(String(40))
    direction: Mapped[str] = mapped_column(String(10))  # pull | push
    kind: Mapped[str] = mapped_column(String(10))  # full | delta
    counts: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="ok")
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
