"""Canonical schemas (§3) — normalised internal types every adapter maps to/from. Pure dataclasses;
the engine/compliance/analytics layers only ever see these, never vendor specifics.

Source-of-truth precedence (encoded in the LMS sync/merge logic):
  - LMS owns balances, schedules, and day-end classification.
  - The collections platform owns dispositions, PTPs, and settlements.
A stale push must never overwrite an authoritative balance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum


class ConnectorType(str, Enum):
    telephony = "telephony"
    nach = "nach"
    payment = "payment"
    lms = "lms"
    bureau = "bureau"
    account_aggregator = "account_aggregator"


class CanonicalEventType(str, Enum):
    # delivery / engagement (messaging + voice)
    delivered = "delivered"
    engaged = "engaged"
    # call dispositions
    connected = "connected"
    no_answer = "no_answer"
    busy = "busy"
    rnr = "rnr"  # ringing-no-response
    # mandate / debit
    mandate_registered = "mandate_registered"
    mandate_cancelled = "mandate_cancelled"
    debit_success = "debit_success"
    debit_returned = "debit_returned"
    # payment
    payment_success = "payment_success"
    payment_failed = "payment_failed"


@dataclass(frozen=True)
class CanonicalBorrower:
    borrower_ref: str
    name_masked: str
    phone_masked: str
    language: str = "en"
    region: str = ""


@dataclass(frozen=True)
class CanonicalLoan:
    account_id: str
    borrower_ref: str
    product: str
    principal: Decimal
    outstanding: Decimal
    next_due_date: date | None
    dpd: int
    day_end_status: str  # delinquency bucket value


@dataclass(frozen=True)
class CanonicalPayment:
    account_id: str
    amount: Decimal
    mode: str  # nach | upi | pay_link | ...
    status: str  # success | failed | pending
    value_date: date | None
    reference: str


@dataclass(frozen=True)
class CanonicalEvent:
    """Normalised inbound event from any vendor webhook."""

    type: CanonicalEventType
    account_id: str | None = None
    reference: str | None = None  # provider ref / mandate / call id
    amount: Decimal | None = None
    return_code: str | None = None
    occurred_at: datetime | None = None
    detail: dict = field(default_factory=dict)
