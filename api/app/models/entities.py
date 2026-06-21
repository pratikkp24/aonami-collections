"""SQLAlchemy models (§5). Enums reuse the engine's canonical definitions."""

from __future__ import annotations

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.engine.enums import (
    Channel,
    DelinquencyBucket,
    LifecycleState,
    NpaClass,
    Outcome,
    RiskBucket,
    Status,
)


class PaymentSource(str, enum.Enum):
    pay_link = "pay_link"
    agent = "agent"
    field = "field"
    upi = "upi"
    nach = "nach"


class PaymentStatus(str, enum.Enum):
    pending = "pending"
    reconciled = "reconciled"
    failed = "failed"


def _enum(enum_cls, name: str) -> SAEnum:
    return SAEnum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e])


class Lender(Base):
    __tablename__ = "lenders"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    compliance: Mapped[ComplianceConfigRow] = relationship(
        back_populates="lender", uselist=False, cascade="all, delete-orphan"
    )
    rungs: Mapped[list[StrategyRung]] = relationship(
        back_populates="lender", cascade="all, delete-orphan"
    )


class Borrower(Base):
    """A borrower owns one or more facilities (accounts). Delinquency is classified at this
    level: the worst facility status stamps every facility (Phase 2A §2)."""

    __tablename__ = "borrowers"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(ForeignKey("lenders.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    phone_e164: Mapped[str] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    region: Mapped[str] = mapped_column(String(80), default="")
    # Borrower-level rollup (worst across facilities), refreshed by the day-end job.
    worst_bucket: Mapped[DelinquencyBucket | None] = mapped_column(
        _enum(DelinquencyBucket, "delinquency_bucket"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    accounts: Mapped[list[Account]] = relationship(back_populates="borrower")

    __table_args__ = (Index("ix_borrowers_lender", "lender_id"),)


class ProductConfig(Base):
    """Per-product delinquency thresholds. Defaults to the RBI 30/60/90 regime."""

    __tablename__ = "product_config"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(ForeignKey("lenders.id", ondelete="CASCADE"))
    product: Mapped[str] = mapped_column(String(60))
    sma_0_max: Mapped[int] = mapped_column(Integer, default=30)
    sma_1_max: Mapped[int] = mapped_column(Integer, default=60)
    sma_2_max: Mapped[int] = mapped_column(Integer, default=90)
    npa_doubtful_months: Mapped[int] = mapped_column(Integer, default=12)

    __table_args__ = (
        UniqueConstraint("lender_id", "product", name="uq_product_per_lender"),
    )


class ComplianceConfigRow(Base):
    __tablename__ = "compliance_config"

    lender_id: Mapped[int] = mapped_column(
        ForeignKey("lenders.id", ondelete="CASCADE"), primary_key=True
    )
    quiet_start: Mapped[str] = mapped_column(String(5), default="08:00")
    quiet_end: Mapped[str] = mapped_column(String(5), default="19:00")
    daily_contact_cap: Mapped[int] = mapped_column(Integer, default=3)
    dpd_agency_threshold: Mapped[int] = mapped_column(Integer, default=60)
    dpd_legal_threshold: Mapped[int] = mapped_column(Integer, default=90)

    lender: Mapped[Lender] = relationship(back_populates="compliance")


class StrategyRung(Base):
    __tablename__ = "strategy_rungs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(ForeignKey("lenders.id", ondelete="CASCADE"))
    # Phase 2A: ladders are now keyed by the delinquency bucket (legacy risk_bucket kept,
    # nullable, for back-compat). The strategy resolver selects on delinquency_bucket.
    risk_bucket: Mapped[RiskBucket | None] = mapped_column(
        _enum(RiskBucket, "risk_bucket"), nullable=True
    )
    delinquency_bucket: Mapped[DelinquencyBucket | None] = mapped_column(
        _enum(DelinquencyBucket, "delinquency_bucket"), nullable=True
    )
    rung_index: Mapped[int] = mapped_column(Integer)
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "channel"))
    wait_hours: Mapped[int] = mapped_column(Integer)

    lender: Mapped[Lender] = relationship(back_populates="rungs")

    __table_args__ = (
        Index("ix_rung_lookup", "lender_id", "delinquency_bucket", "rung_index"),
    )


class Account(Base):
    __tablename__ = "accounts"

    account_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    lender_id: Mapped[int] = mapped_column(ForeignKey("lenders.id", ondelete="CASCADE"))
    borrower_id: Mapped[int | None] = mapped_column(
        ForeignKey("borrowers.id", ondelete="CASCADE"), nullable=True
    )
    borrower_name: Mapped[str] = mapped_column(String(200))
    phone_e164: Mapped[str] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    language: Mapped[str] = mapped_column(String(20), default="en")
    region: Mapped[str] = mapped_column(String(80), default="")
    product: Mapped[str] = mapped_column(String(60), default="personal_loan")
    risk_bucket: Mapped[RiskBucket] = mapped_column(_enum(RiskBucket, "risk_bucket"))
    # Phase 2A delinquency state.
    delinquency_bucket: Mapped[DelinquencyBucket] = mapped_column(
        _enum(DelinquencyBucket, "delinquency_bucket"),
        default=DelinquencyBucket.current,
    )
    facility_bucket: Mapped[DelinquencyBucket] = mapped_column(
        _enum(DelinquencyBucket, "delinquency_bucket"),
        default=DelinquencyBucket.current,
    )
    npa_class: Mapped[NpaClass | None] = mapped_column(_enum(NpaClass, "npa_class"), nullable=True)
    npa_since: Mapped[date | None] = mapped_column(Date, nullable=True)
    delinquency_since: Mapped[date | None] = mapped_column(Date, nullable=True)
    lifecycle_state: Mapped[LifecycleState | None] = mapped_column(
        _enum(LifecycleState, "lifecycle_state"), nullable=True
    )
    opened_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    dpd: Mapped[int] = mapped_column(Integer, default=0)
    outstanding: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    status: Mapped[Status] = mapped_column(_enum(Status, "status"), default=Status.active)
    consent_whatsapp: Mapped[bool] = mapped_column(Boolean, default=True)
    dnd: Mapped[bool] = mapped_column(Boolean, default=False)
    ptp_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    contacts_today: Mapped[int] = mapped_column(Integer, default=0)
    paid_today: Mapped[bool] = mapped_column(Boolean, default=False)
    contacted_today: Mapped[bool] = mapped_column(Boolean, default=False)
    # Bookkeeping for the cycle: when the next action is due, and the last cap-reset date.
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    contacts_reset_on: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    bounce_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    borrower: Mapped[Borrower | None] = relationship(back_populates="accounts")
    attempts: Mapped[list[Attempt]] = relationship(
        back_populates="account", cascade="all, delete-orphan", order_by="Attempt.sent_at"
    )
    decisions: Mapped[list[DecisionRow]] = relationship(
        back_populates="account", cascade="all, delete-orphan", order_by="DecisionRow.decided_at"
    )
    payments: Mapped[list[Payment]] = relationship(
        back_populates="account", cascade="all, delete-orphan", order_by="Payment.created_at"
    )

    __table_args__ = (
        Index("ix_accounts_lender_status", "lender_id", "status"),
        Index("ix_accounts_bucket", "risk_bucket"),
        Index("ix_accounts_delinquency", "delinquency_bucket"),
        Index("ix_accounts_borrower", "borrower_id"),
        Index("ix_accounts_dpd", "dpd"),
        Index("ix_accounts_next_run", "next_run_at"),
    )


class Attempt(Base):
    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.account_id", ondelete="CASCADE")
    )
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "channel"))
    sent_at: Mapped[datetime] = mapped_column(DateTime)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    engaged: Mapped[bool] = mapped_column(Boolean, default=False)
    promised: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    account: Mapped[Account] = relationship(back_populates="attempts")

    __table_args__ = (Index("ix_attempts_account", "account_id", "sent_at"),)


class DecisionRow(Base):
    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.account_id", ondelete="CASCADE")
    )
    decided_at: Mapped[datetime] = mapped_column(DateTime)
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "channel"))
    reason: Mapped[str] = mapped_column(String(500))
    run_at: Mapped[datetime] = mapped_column(DateTime)
    outcome: Mapped[Outcome] = mapped_column(_enum(Outcome, "outcome"))
    compliance_block: Mapped[str | None] = mapped_column(String(60), nullable=True)
    rung_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    account: Mapped[Account] = relationship(back_populates="decisions")

    __table_args__ = (
        Index("ix_decisions_account", "account_id", "decided_at"),
        Index("ix_decisions_block", "compliance_block"),
    )


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.account_id", ondelete="CASCADE")
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    source: Mapped[PaymentSource] = mapped_column(_enum(PaymentSource, "payment_source"))
    status: Mapped[PaymentStatus] = mapped_column(
        _enum(PaymentStatus, "payment_status"), default=PaymentStatus.pending
    )
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    account: Mapped[Account] = relationship(back_populates="payments")

    __table_args__ = (Index("ix_payments_account", "account_id"),)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor: Mapped[str] = mapped_column(String(80), default="system")
    event: Mapped[str] = mapped_column(String(80))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_audit_lender", "lender_id", "created_at"),
        Index("ix_audit_account", "account_id", "created_at"),
    )


class AccountStateDaily(Base):
    """The analytics spine (Phase 2A §4): one row per account per calendar day, written by the
    day-end job. Source of truth for all flow metrics and the future ML training set."""

    __tablename__ = "account_state_daily"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.account_id", ondelete="CASCADE")
    )
    borrower_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    product: Mapped[str] = mapped_column(String(60), default="")
    region: Mapped[str] = mapped_column(String(80), default="")
    delinquency_bucket: Mapped[DelinquencyBucket] = mapped_column(
        _enum(DelinquencyBucket, "delinquency_bucket")
    )
    dpd: Mapped[int] = mapped_column(Integer, default=0)
    outstanding: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    status: Mapped[Status] = mapped_column(_enum(Status, "status"))
    vintage_months: Mapped[int] = mapped_column(Integer, default=0)
    is_contacted_today: Mapped[bool] = mapped_column(Boolean, default=False)
    ptp_open: Mapped[bool] = mapped_column(Boolean, default=False)
    paid_today: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (
        UniqueConstraint("account_id", "snapshot_date", name="uq_account_snapshot"),
        Index("ix_asd_lender_date_bucket", "lender_id", "snapshot_date", "delinquency_bucket"),
        Index("ix_asd_account_date", "account_id", "snapshot_date"),
    )
