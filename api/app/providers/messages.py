"""Channel message templates. Plain, India-first collections copy — no jargon."""

from __future__ import annotations

from decimal import Decimal

from app.engine.enums import Channel

from .base import Message


def _inr(amount: Decimal) -> str:
    return f"₹{amount:,.0f}"


_TEMPLATES: dict[Channel, str] = {
    Channel.whatsapp: (
        "Hi {name}, your loan EMI of {amt} is overdue by {dpd} days. "
        "Tap to pay securely: {link}. Reply STOP to opt out."
    ),
    Channel.sms: "{name}, EMI {amt} overdue ({dpd}d). Pay now: {link} -Aonami",
    Channel.email: (
        "Dear {name}, your outstanding EMI of {amt} is {dpd} days overdue. "
        "Please clear it at {link}."
    ),
    Channel.voicebot: "Automated reminder: EMI of {amt} overdue by {dpd} days.",
    Channel.agent_call: "Agent call script: discuss {amt} overdue ({dpd}d), capture PTP.",
    Channel.agency: "Hand-off to recovery agency: {amt} overdue, {dpd} DPD.",
    Channel.legal: "Pre-legal notice: {amt} overdue {dpd} days. Respond within 7 days.",
}


def build_message(account, channel: Channel) -> Message:
    template = _TEMPLATES.get(channel, _TEMPLATES[Channel.sms])
    body = template.format(
        name=account.borrower_name.split(" ")[0],
        amt=_inr(account.outstanding),
        dpd=account.dpd,
        link="https://pay.aonami.example/abc",
    )
    return Message(
        channel=channel,
        template=channel.value,
        body=body,
        language=getattr(account, "language", "en"),
    )
