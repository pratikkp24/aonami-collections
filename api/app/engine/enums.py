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
