"""Compliance schema models (Phase 2B). All live in the `compliance` Postgres schema — the
service's own namespace, separate from the collections tables."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.engine.enums import Channel

from .enums import ConsentState, DsrStatus, DsrType, GrievanceStatus, Role

SCHEMA = "compliance"


def _enum(enum_cls, name: str) -> SAEnum:
    return SAEnum(
        enum_cls, name=name, values_callable=lambda e: [m.value for m in e], schema=None
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RoleAssignment(Base):
    __tablename__ = "role_assignments"
    __table_args__ = (Index("ix_role_user", "user_id"), {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    role: Mapped[Role] = mapped_column(_enum(Role, "compliance_role"))
    assigned_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ConsentEntry(Base):
    """Append-only consent ledger — purpose + channel specific (DPDP). Latest entry wins."""

    __tablename__ = "consent_ledger"
    __table_args__ = (
        Index("ix_consent_lookup", "borrower_id", "channel", "purpose"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    borrower_id: Mapped[int] = mapped_column(BigInteger)
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "channel"))
    purpose: Mapped[str] = mapped_column(String(40), default="collections")
    state: Mapped[ConsentState] = mapped_column(_enum(ConsentState, "consent_state"))
    source: Mapped[str] = mapped_column(String(80), default="")
    proof_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    granted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PolicyConfig(Base):
    __tablename__ = "policy_config"
    __table_args__ = {"schema": SCHEMA}

    lender_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    calling_window_start: Mapped[str] = mapped_column(String(5), default="08:00")
    calling_window_end: Mapped[str] = mapped_column(String(5), default="19:00")
    per_channel_daily_caps: Mapped[dict] = mapped_column(JSONB, default=dict)
    female_agent_rule: Mapped[bool] = mapped_column(Boolean, default=True)
    third_party_contact_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    quiet_dates: Mapped[list] = mapped_column(JSONB, default=list)  # ["YYYY-MM-DD", ...]
    grievance_blocks_escalation: Mapped[bool] = mapped_column(Boolean, default=True)


class Grievance(Base):
    __tablename__ = "grievances"
    __table_args__ = (
        Index("ix_grievance_borrower", "borrower_id"),
        Index("ix_grievance_status", "lender_id", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    borrower_id: Mapped[int] = mapped_column(BigInteger)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    raised_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    channel: Mapped[str] = mapped_column(String(40), default="phone")
    category: Mapped[str] = mapped_column(String(80), default="conduct")
    status: Mapped[GrievanceStatus] = mapped_column(
        _enum(GrievanceStatus, "grievance_status"), default=GrievanceStatus.open
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hold_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Recording(Base):
    """Recording metadata + storage pointer only (no blob in MVP)."""

    __tablename__ = "recordings"
    __table_args__ = (Index("ix_recording_attempt", "attempt_id"), {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "channel"))
    storage_ref: Mapped[str] = mapped_column(String(300))
    retention_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AuditEntry(Base):
    """Append-only, hash-chained audit log (per-lender chain)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_caudit_lender", "lender_id", "id"),
        Index("ix_caudit_target", "target_type", "target_id"),
        Index("ix_caudit_event", "event_type"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    actor_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    event_type: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DataSubjectRequest(Base):
    __tablename__ = "data_subject_requests"
    __table_args__ = (Index("ix_dsr_borrower", "borrower_id"), {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    borrower_id: Mapped[int] = mapped_column(BigInteger)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    type: Mapped[DsrType] = mapped_column(_enum(DsrType, "dsr_type"))
    status: Mapped[DsrStatus] = mapped_column(
        _enum(DsrStatus, "dsr_status"), default=DsrStatus.pending
    )
    requested_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class BreachEvent(Base):
    """DPDP breach-notification stub — logs a breach and starts a 72h timer."""

    __tablename__ = "breach_events"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    detected_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    description: Mapped[str] = mapped_column(String(400))
    notify_due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="open")
    affected_count: Mapped[int] = mapped_column(Integer, default=0)
