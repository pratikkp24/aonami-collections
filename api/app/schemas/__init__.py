"""Pydantic v2 request/response schemas (§9)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.engine.enums import (
    Channel,
    DelinquencyBucket,
    LifecycleState,
    NpaClass,
    RiskBucket,
    Status,
)
from app.models import PaymentSource


# --- Lenders ---------------------------------------------------------------------------
class LenderCreate(BaseModel):
    name: str


class ComplianceConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    quiet_start: str
    quiet_end: str
    daily_contact_cap: int
    dpd_agency_threshold: int
    dpd_legal_threshold: int


class LenderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    created_at: datetime


# --- Strategy --------------------------------------------------------------------------
class RungOut(BaseModel):
    delinquency_bucket: DelinquencyBucket
    rung_index: int
    channel: Channel
    wait_hours: int


class StrategyOut(BaseModel):
    lender_id: int
    compliance: ComplianceConfigOut
    ladders: dict[str, list[RungOut]]


class RungIn(BaseModel):
    rung_index: int
    channel: Channel
    wait_hours: int = Field(ge=0)


class StrategyUpdate(BaseModel):
    compliance: ComplianceConfigOut | None = None
    ladders: dict[DelinquencyBucket, list[RungIn]] | None = None


# --- Ingestion -------------------------------------------------------------------------
class IngestRow(BaseModel):
    account_id: str
    borrower_name: str
    phone_e164: str
    email: str | None = None
    language: str = "en"
    region: str = ""
    dpd: int = 0
    outstanding: Decimal = Decimal(0)
    consent_whatsapp: bool = True
    dnd: bool = False
    bounce_count: int = 0
    flagged_willful: bool = False


class IngestRequest(BaseModel):
    accounts: list[IngestRow]


class IngestResult(BaseModel):
    created: int
    updated: int
    total: int


# --- Accounts --------------------------------------------------------------------------
class AccountListItem(BaseModel):
    account_id: str
    borrower_name: str  # masked
    phone_e164: str  # masked
    risk_bucket: RiskBucket
    delinquency_bucket: DelinquencyBucket
    product: str
    status: Status
    dpd: int
    outstanding: Decimal
    next_action_channel: Channel | None = None
    next_run_at: datetime | None = None


class AccountList(BaseModel):
    items: list[AccountListItem]
    total: int
    page: int
    page_size: int


class TimelineEvent(BaseModel):
    kind: str  # "decision" | "attempt" | "payment"
    at: datetime
    channel: Channel | None = None
    title: str
    reason: str | None = None
    outcome: str | None = None
    compliance_block: str | None = None
    detail: dict = {}


class BucketHistoryPoint(BaseModel):
    date: str
    bucket: DelinquencyBucket
    dpd: int


class FacilitySummary(BaseModel):
    account_id: str
    product: str
    facility_bucket: DelinquencyBucket
    outstanding: Decimal
    dpd: int


class AccountDetail(BaseModel):
    account_id: str
    borrower_name: str  # masked
    phone_e164: str  # masked
    email: str | None = None  # masked
    language: str
    region: str
    product: str
    risk_bucket: RiskBucket
    delinquency_bucket: DelinquencyBucket
    facility_bucket: DelinquencyBucket
    npa_class: NpaClass | None = None
    lifecycle_state: LifecycleState | None = None
    status: Status
    dpd: int
    outstanding: Decimal
    consent_whatsapp: bool
    dnd: bool
    ptp_date: datetime | None
    contacts_today: int
    next_run_at: datetime | None
    next_action_channel: Channel | None
    # Borrower-level rollup across all facilities (Phase 2A §2).
    borrower_worst_bucket: DelinquencyBucket | None = None
    facilities: list[FacilitySummary] = []
    bucket_history: list[BucketHistoryPoint] = []
    timeline: list[TimelineEvent]


class UnmaskResponse(BaseModel):
    account_id: str
    borrower_name: str
    phone_e164: str
    email: str | None = None


# --- Manual actions --------------------------------------------------------------------
class ActionRequest(BaseModel):
    action: str  # force_channel | record_ptp | mark_settled | mark_disputed | reset
    confirm: bool = False
    channel: Channel | None = None
    ptp_date: datetime | None = None
    note: str | None = None


class ActionResponse(BaseModel):
    ok: bool
    message: str


# --- Payments --------------------------------------------------------------------------
class PaymentRequest(BaseModel):
    amount: Decimal = Field(gt=0)
    source: PaymentSource = PaymentSource.pay_link


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    account_id: str
    amount: Decimal
    source: PaymentSource
    status: str
    created_at: datetime


# --- Metrics ---------------------------------------------------------------------------
class MetricsResponse(BaseModel):
    lender_id: int
    total_outstanding: Decimal
    accounts_total: int
    resolution_rate: float
    accounts_by_bucket: dict[str, int]
    accounts_by_status: dict[str, int]
    dpd_bands: dict[str, int]
    channel_performance: dict[str, dict[str, int]]
    recent_escalations: list[TimelineEvent]
    cost_to_collect_proxy: Decimal


# --- Sim -------------------------------------------------------------------------------
class SimRunRequest(BaseModel):
    days: int = 30
    reseed: bool = False


class SimRunResponse(BaseModel):
    days: int
    ticks: int
    summary: dict


# --- Errors ----------------------------------------------------------------------------
class ErrorEnvelope(BaseModel):
    error: dict
