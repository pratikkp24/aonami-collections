"""Comms schema models (Phase 2F). Own `comms` Postgres namespace. Statuses are plain strings
(like the connectors schema) to keep migrations simple; the channel reuses the engine enum."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.engine.enums import Channel

SCHEMA = "comms"

# status vocabularies (validated in the service layer)
TEMPLATE_STATUSES = ("draft", "submitted", "approved", "active", "paused", "rejected")
DLT_CATEGORIES = ("promotional", "service_explicit", "service_implicit", "transactional")
CAMPAIGN_STATUSES = ("draft", "running", "completed", "paused")
RECIPIENT_STATUSES = ("assigned", "sent", "delivered", "engaged", "converted", "suppressed")


def _channel(name: str) -> SAEnum:
    return SAEnum(Channel, name=name, values_callable=lambda e: [m.value for m in e])


class Template(Base):
    """A versioned, per-channel/language/bucket/purpose message template. Owned here, not in
    connectors — connectors consume only approved + registered templates."""

    __tablename__ = "templates"
    __table_args__ = (
        UniqueConstraint("template_key", "version", name="uq_template_version"),
        Index("ix_template_lookup", "lender_id", "channel", "language", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    template_key: Mapped[str] = mapped_column(String(80))  # groups versions
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    channel: Mapped[Channel] = mapped_column(_channel("channel"))
    language: Mapped[str] = mapped_column(String(8), default="en")
    bucket: Mapped[str | None] = mapped_column(String(20), nullable=True)  # delinquency bucket
    purpose: Mapped[str] = mapped_column(String(40), default="collections")
    name: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    variables: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    category: Mapped[str] = mapped_column(String(30), default="service_implicit")
    # DLT (SMS) + Meta (WhatsApp) registration linkage.
    dlt_template_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    dlt_header: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class DltRegistration(Base):
    """DLT/TRAI registry (modelled + mock-validated). SMS is sendable only against a registered
    template id + header."""

    __tablename__ = "dlt_registrations"
    __table_args__ = (
        UniqueConstraint("lender_id", "kind", "identifier", name="uq_dlt_identifier"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(16))  # header | template | pe_tm
    identifier: Mapped[str] = mapped_column(String(60))
    category: Mapped[str] = mapped_column(String(30), default="service_implicit")
    # registered | pending | rejected
    status: Mapped[str] = mapped_column(String(16), default="registered")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (Index("ix_campaign_lender", "lender_id"), {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lender_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(160))
    channel: Mapped[Channel] = mapped_column(_channel("channel"))
    segment: Mapped[dict] = mapped_column(JSONB, default=dict)  # {bucket, product, region, score_*}
    schedule_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    throttle_per_min: Mapped[int] = mapped_column(Integer, default=600)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CampaignVariant(Base):
    __tablename__ = "campaign_variants"
    __table_args__ = (Index("ix_variant_campaign", "campaign_id"), {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(BigInteger)
    label: Mapped[str] = mapped_column(String(8))  # A | B | C ...
    template_id: Mapped[int] = mapped_column(BigInteger)
    weight: Mapped[int] = mapped_column(Integer, default=50)  # split percentage


class CampaignRecipient(Base):
    __tablename__ = "campaign_recipients"
    __table_args__ = (
        UniqueConstraint("campaign_id", "account_id", name="uq_campaign_recipient"),
        Index("ix_recipient_campaign", "campaign_id", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(BigInteger)
    account_id: Mapped[str] = mapped_column(String(64))
    borrower_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    variant_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="assigned")
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    engaged: Mapped[bool] = mapped_column(Boolean, default=False)
    converted: Mapped[bool] = mapped_column(Boolean, default=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
