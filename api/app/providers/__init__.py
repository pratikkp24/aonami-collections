"""Provider factory — selects mock vs real via PROVIDER_MODE."""

from __future__ import annotations

import random

from app.core.config import settings

from .base import ChannelProvider, Message, SendResult
from .messages import build_message
from .mock import MockProvider
from .real import RealProvider


def get_provider(rng: random.Random | None = None) -> ChannelProvider:
    if settings.provider_mode == "real":
        return RealProvider()
    return MockProvider(rng=rng)


__all__ = [
    "ChannelProvider",
    "Message",
    "SendResult",
    "MockProvider",
    "RealProvider",
    "get_provider",
    "build_message",
]
