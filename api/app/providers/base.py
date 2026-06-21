"""Channel provider seam (§7). The engine never touches telephony/messaging — only this."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.engine.enums import Channel


@dataclass(frozen=True)
class Message:
    """What we want to say on a channel."""

    channel: Channel
    template: str
    body: str
    language: str = "en"


@dataclass(frozen=True)
class SendResult:
    """Outcome of a send. `provider_ref` + `delivered` are the real contract; the remaining
    fields are simulated borrower responses populated only by the mock adapter."""

    provider_ref: str
    delivered: bool
    engaged: bool = False
    promised: bool = False
    paid: bool = False
    pay_fraction: float = 0.0  # fraction of outstanding paid when paid=True
    detail: dict = field(default_factory=dict)


class ChannelProvider(Protocol):
    """Adapter interface: one provider can serve one or more channels."""

    def send(self, account, message: Message) -> SendResult: ...
