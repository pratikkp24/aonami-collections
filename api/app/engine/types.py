"""Pure value types consumed by the engine.

These are deliberately decoupled from SQLAlchemy: services build them from ORM rows and
feed them in, so the engine itself never touches the DB or network. Everything here is an
immutable dataclass — trivially constructable in unit tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from .enums import Channel, DelinquencyBucket, Outcome, RiskBucket, Status


@dataclass(frozen=True)
class EngineAttempt:
    """A past outbound attempt, as the engine needs to see it."""

    channel: Channel
    sent_at: datetime
    delivered: bool = False
    engaged: bool = False
    promised: bool = False


@dataclass(frozen=True)
class LadderRung:
    """One step on a bucket's escalation ladder."""

    rung_index: int
    channel: Channel
    wait_hours: int


@dataclass(frozen=True)
class ComplianceConfig:
    """Per-lender compliance envelope. Times are local wall-clock 'HH:MM' strings."""

    quiet_start: str = "08:00"  # calling window opens (RBI fair-practice)
    quiet_end: str = "19:00"  # calling window closes
    daily_contact_cap: int = 3
    dpd_agency_threshold: int = 60
    dpd_legal_threshold: int = 90


@dataclass(frozen=True)
class EngineAccount:
    """Snapshot of an account at decision time."""

    account_id: str
    risk_bucket: RiskBucket
    dpd: int
    outstanding: Decimal
    status: Status
    consent_whatsapp: bool = True
    dnd: bool = False
    ptp_date: datetime | None = None
    contacts_today: int = 0
    attempts: tuple[EngineAttempt, ...] = field(default_factory=tuple)
    # Phase 2A: the RBI delinquency bucket now drives ladder selection (when set).
    # risk_bucket remains a secondary propensity signal. Optional so Phase-1 callers/tests
    # that only set risk_bucket keep working unchanged.
    delinquency_bucket: DelinquencyBucket | None = None


@dataclass(frozen=True)
class Decision:
    """The single next action. `channel` may be wait/stop. `run_at` is when to act next."""

    channel: Channel
    reason: str
    run_at: datetime
    outcome: Outcome
    compliance_block: str | None = None
    # The rung this decision corresponds to (None for overrides / wait / stop).
    rung_index: int | None = None

    @property
    def is_contactful(self) -> bool:
        return self.channel in (
            Channel.whatsapp,
            Channel.sms,
            Channel.voicebot,
            Channel.agent_call,
        )

    @property
    def is_immediate(self) -> bool:
        """An action the cycle should dispatch now (vs. schedule for the future)."""
        return self.outcome == Outcome.planned and self.channel not in (
            Channel.wait,
            Channel.stop,
        )
