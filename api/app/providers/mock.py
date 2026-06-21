"""Mock channel adapters — simulate delivery + probabilistic engagement/promise/payment so the
simulation produces realistic escalation and resolutions. No real APIs, no keys."""

from __future__ import annotations

import random

from app.engine.enums import Channel

from .base import ChannelProvider, Message, SendResult

# Per-channel response model. Conditional probabilities:
#   deliver  — P(delivered)
#   engage   — P(borrower engages | delivered)
#   promise  — P(promise-to-pay | engaged)
#   pay      — P(pays now | engaged)
# Heavier-touch channels resolve more. Tuned so a ~30-day sim resolves a realistic fraction.
RATES: dict[Channel, dict[str, float]] = {
    Channel.whatsapp: {"deliver": 0.95, "engage": 0.34, "promise": 0.30, "pay": 0.16},
    Channel.sms: {"deliver": 0.98, "engage": 0.20, "promise": 0.22, "pay": 0.12},
    Channel.voicebot: {"deliver": 0.85, "engage": 0.32, "promise": 0.34, "pay": 0.14},
    Channel.agent_call: {"deliver": 0.82, "engage": 0.58, "promise": 0.42, "pay": 0.30},
    Channel.agency: {"deliver": 0.90, "engage": 0.55, "promise": 0.45, "pay": 0.40},
    Channel.legal: {"deliver": 0.99, "engage": 0.48, "promise": 0.50, "pay": 0.42},
}

# Email is a soft, low-resolution nudge.
RATES[Channel.email] = {"deliver": 0.92, "engage": 0.10, "promise": 0.20, "pay": 0.06}


class MockProvider(ChannelProvider):
    """Serves every channel. Deterministic given the injected RNG."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._counter = 0

    def send(self, account, message: Message) -> SendResult:
        self._counter += 1
        ref = f"mock-{message.channel.value}-{self._counter:06d}"
        rates = RATES.get(message.channel, RATES[Channel.sms])

        delivered = self._rng.random() < rates["deliver"]
        engaged = delivered and self._rng.random() < rates["engage"]
        promised = False
        paid = False
        pay_fraction = 0.0

        if engaged:
            # A given engaged borrower may promise, pay now, or both/neither.
            paid = self._rng.random() < rates["pay"]
            promised = (not paid) and self._rng.random() < rates["promise"]
            if paid:
                # Most payers clear in full; some pay a partial.
                pay_fraction = 1.0 if self._rng.random() < 0.7 else self._rng.uniform(0.3, 0.7)

        return SendResult(
            provider_ref=ref,
            delivered=delivered,
            engaged=engaged,
            promised=promised,
            paid=paid,
            pay_fraction=pay_fraction,
            detail={"mode": "mock", "channel": message.channel.value},
        )
