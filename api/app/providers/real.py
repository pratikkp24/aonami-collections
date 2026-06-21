"""Real provider stubs (§7). Read env keys and raise NotImplementedError with a TODO naming the
intended vendor. Wire these when integrating for production; selected via PROVIDER_MODE=real."""

from __future__ import annotations

import os

from app.engine.enums import Channel

from .base import ChannelProvider, Message, SendResult

# Intended vendors per channel (see §7).
_VENDORS = {
    Channel.whatsapp: "Gupshup / Meta WhatsApp Cloud API",
    Channel.sms: "Kaleyra / Twilio",
    Channel.voicebot: "Exotel / Ozonetel",
    Channel.agent_call: "Exotel / Ozonetel dialer",
    Channel.agency: "Agency hand-off API (partner-specific)",
    Channel.legal: "Legal-notice / e-court vendor",
    Channel.email: "Amazon SES / Postmark",
}


class RealProvider(ChannelProvider):
    """Production adapter — intentionally unimplemented in the MVP."""

    def __init__(self) -> None:
        # TODO: load and validate provider credentials from the environment, e.g.:
        #   GUPSHUP_API_KEY, KALEYRA_SID, EXOTEL_TOKEN, RAZORPAY_KEY_ID, ...
        self._keys = {k: v for k, v in os.environ.items() if k.endswith("_API_KEY")}

    def send(self, account, message: Message) -> SendResult:
        vendor = _VENDORS.get(message.channel, "unknown vendor")
        raise NotImplementedError(
            f"Real {message.channel.value} adapter not implemented. "
            f"TODO: integrate {vendor}. Set PROVIDER_MODE=mock for the demo."
        )
