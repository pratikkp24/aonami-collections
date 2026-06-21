"""Canonical enums — the single source of truth shared by the pure engine and the ORM models.

Kept in the engine package (which has no I/O dependencies) so the engine stays importable
without SQLAlchemy. Models import these and bind them to native Postgres enums.
"""

from __future__ import annotations

from enum import Enum


class RiskBucket(str, Enum):
    self_cure = "self_cure"
    low = "low"
    medium = "medium"
    high = "high"
    willful = "willful"


class Status(str, Enum):
    active = "active"
    promise_to_pay = "promise_to_pay"
    partially_paid = "partially_paid"
    paid = "paid"
    settled = "settled"
    disputed = "disputed"
    in_legal = "in_legal"
    written_off = "written_off"


class Channel(str, Enum):
    whatsapp = "whatsapp"
    sms = "sms"
    email = "email"
    voicebot = "voicebot"
    agent_call = "agent_call"
    agency = "agency"
    legal = "legal"
    wait = "wait"
    stop = "stop"


class Outcome(str, Enum):
    planned = "planned"
    executed = "executed"
    deferred = "deferred"
    skipped = "skipped"
    blocked = "blocked"


class DelinquencyBucket(str, Enum):
    """RBI SMA/NPA delinquency regime (Phase 2A). Ordered worst-last for comparison."""

    current = "current"
    sma_0 = "sma_0"
    sma_1 = "sma_1"
    sma_2 = "sma_2"
    npa = "npa"
    written_off = "written_off"


class NpaClass(str, Enum):
    """Sub-classification within NPA, by time-in-NPA."""

    sub_standard = "sub_standard"  # NPA up to 12 months
    doubtful = "doubtful"  # 12+ months
    loss = "loss"  # identified as loss


class LifecycleState(str, Enum):
    """Orthogonal lifecycle events — NOT folded into the delinquency bucket."""

    penal_charged = "penal_charged"
    ptp_open = "ptp_open"
    ptp_kept = "ptp_kept"
    ptp_broken = "ptp_broken"
    restructured = "restructured"
    ots_offered = "ots_offered"
    ots_settled = "ots_settled"


# Severity order for worst-status stamping (index = severity; higher is worse).
DELINQUENCY_SEVERITY: dict[DelinquencyBucket, int] = {
    DelinquencyBucket.current: 0,
    DelinquencyBucket.sma_0: 1,
    DelinquencyBucket.sma_1: 2,
    DelinquencyBucket.sma_2: 3,
    DelinquencyBucket.npa: 4,
    DelinquencyBucket.written_off: 5,
}

# Buckets where routine digital nudging is suppressed (legal/settlement/agency path).
NPA_FAMILY: frozenset[DelinquencyBucket] = frozenset(
    {DelinquencyBucket.npa, DelinquencyBucket.written_off}
)


# Channels that actually place a direct borrower contact (consume the daily contact cap).
CONTACTFUL_CHANNELS: frozenset[Channel] = frozenset(
    {Channel.whatsapp, Channel.sms, Channel.voicebot, Channel.agent_call}
)

# Channels handled by an outbound *call* — subject to quiet-hours.
CALL_CHANNELS: frozenset[Channel] = frozenset({Channel.voicebot, Channel.agent_call})

# Statuses from which no further action is taken.
TERMINAL_STATUSES: frozenset[Status] = frozenset(
    {Status.paid, Status.settled, Status.written_off}
)
