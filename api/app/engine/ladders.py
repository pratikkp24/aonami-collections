"""Seed defaults for the per-bucket escalation ladders (§6.B).

DB-driven at runtime (the `strategy_rungs` table); these are the values the seeder writes and
the simulation/engine tests use directly. Each rung is (channel, wait_hours-to-await-response).
"""

from __future__ import annotations

from .enums import Channel, DelinquencyBucket, RiskBucket
from .types import LadderRung

# Raw (channel, wait_hours) ladders, exactly per §6.B.
_RAW: dict[RiskBucket, list[tuple[Channel, int]]] = {
    RiskBucket.self_cure: [
        (Channel.whatsapp, 72),
        (Channel.sms, 48),
    ],
    RiskBucket.low: [
        (Channel.whatsapp, 48),
        (Channel.sms, 24),
        (Channel.voicebot, 24),
        (Channel.agent_call, 48),
    ],
    RiskBucket.medium: [
        (Channel.whatsapp, 36),
        (Channel.sms, 24),
        (Channel.voicebot, 24),
        (Channel.agent_call, 36),
        (Channel.agency, 120),
    ],
    RiskBucket.high: [
        (Channel.whatsapp, 24),
        (Channel.sms, 12),
        (Channel.agent_call, 24),
        (Channel.agency, 96),
    ],
    RiskBucket.willful: [
        (Channel.whatsapp, 12),
        (Channel.agent_call, 24),
        (Channel.agency, 72),
    ],
}


def default_ladder(bucket: RiskBucket) -> list[LadderRung]:
    """Return the ordered ladder for a (legacy risk) bucket as LadderRung objects."""
    return [
        LadderRung(rung_index=i, channel=ch, wait_hours=wh)
        for i, (ch, wh) in enumerate(_RAW[bucket])
    ]


def all_default_ladders() -> dict[RiskBucket, list[LadderRung]]:
    return {bucket: default_ladder(bucket) for bucket in RiskBucket}


# --- Phase 2A: ladders keyed by the RBI delinquency bucket (intensity per §3) -----------
# current / sma_0 -> digital self-cure; sma_1 -> intensified; sma_2 -> field + pre-legal;
# npa -> legal / settlement / agency (routine digital nudges suppressed).
_DELINQUENCY_RAW: dict[DelinquencyBucket, list[tuple[Channel, int]]] = {
    DelinquencyBucket.current: [
        (Channel.whatsapp, 96),
        (Channel.sms, 72),
    ],
    DelinquencyBucket.sma_0: [
        (Channel.whatsapp, 72),
        (Channel.sms, 48),
        (Channel.voicebot, 48),
    ],
    DelinquencyBucket.sma_1: [
        (Channel.whatsapp, 36),
        (Channel.sms, 24),
        (Channel.voicebot, 24),
        (Channel.agent_call, 36),
    ],
    DelinquencyBucket.sma_2: [
        (Channel.whatsapp, 24),
        (Channel.agent_call, 24),
        (Channel.agency, 96),
        (Channel.legal, 120),
    ],
    DelinquencyBucket.npa: [
        (Channel.agent_call, 24),
        (Channel.agency, 72),
        (Channel.legal, 120),
    ],
    DelinquencyBucket.written_off: [
        (Channel.legal, 240),
    ],
}


def default_delinquency_ladder(bucket: DelinquencyBucket) -> list[LadderRung]:
    return [
        LadderRung(rung_index=i, channel=ch, wait_hours=wh)
        for i, (ch, wh) in enumerate(_DELINQUENCY_RAW[bucket])
    ]


def all_default_delinquency_ladders() -> dict[DelinquencyBucket, list[LadderRung]]:
    return {b: default_delinquency_ladder(b) for b in DelinquencyBucket}
