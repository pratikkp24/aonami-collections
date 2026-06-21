"""Telephony wiring (§4). A dispatched voice action goes through the connector gateway; the call
recording's metadata/pointer is pushed to the compliance `recordings` table (regulatory — mandatory
wiring, not optional). The compliance gate has already approved the action before we get here."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.compliance.models import Recording
from app.core.config import settings
from app.engine.enums import Channel

from . import gateway
from .base import get_connector

RECORDING_RETENTION_DAYS = 365 * 5  # 5-year retention (regulatory)


def place_voice_call(
    db: Session, *, account, channel: Channel, attempt_id: int | None, now: datetime
) -> dict:
    """Place a click-to-call / IVR via the telephony connector and persist the recording pointer."""
    conn = get_connector("telephony", "exotel")
    if conn is None:
        return {}
    sandbox = settings.connector_mode != "live"
    result = gateway.call(
        db,
        connector=conn,
        action="ivr" if channel == Channel.voicebot else "click_to_call",
        payload={"account_id": account.account_id, "channel": channel.value},
        idempotency_key=f"call-{account.account_id}-{now.isoformat()}",
        lender_id=account.lender_id,
        sandbox=sandbox,
    )
    rec_ref = result.get("recording_ref")
    if rec_ref:
        db.add(
            Recording(
                attempt_id=attempt_id,
                lender_id=account.lender_id,
                channel=channel,
                storage_ref=rec_ref,
                retention_until=(now + timedelta(days=RECORDING_RETENTION_DAYS)).date(),
            )
        )
    return result
