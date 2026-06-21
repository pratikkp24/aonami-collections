"""Compliance gate (§6.D) — runs on every action that would actually contact the borrower.

Pure. Given a *proposed* contactful channel, it returns either a cleared Decision (channel may
have been changed, e.g. WhatsApp->SMS fallback) or a blocked/deferred `wait` Decision carrying a
`compliance_block` reason. Legal notices and agency hand-offs are NOT direct borrower contact and
bypass DND / quiet-hours / the daily cap (see DECISIONS.md).
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from .enums import CALL_CHANNELS, CONTACTFUL_CHANNELS, Channel, Outcome
from .types import ComplianceConfig, Decision

# How long to hold when the daily contact cap is hit (§6.D).
CAP_HOLD_HOURS = 12


def _parse_hhmm(value: str) -> time:
    hh, mm = value.split(":")
    return time(int(hh), int(mm))


def within_calling_window(now: datetime, config: ComplianceConfig) -> bool:
    """True if `now` is inside [quiet_start, quiet_end) — the allowed calling window."""
    start = _parse_hhmm(config.quiet_start)
    end = _parse_hhmm(config.quiet_end)
    return start <= now.time() < end


def next_calling_window(now: datetime, config: ComplianceConfig) -> datetime:
    """The next datetime at which calling is allowed."""
    start = _parse_hhmm(config.quiet_start)
    today_open = now.replace(
        hour=start.hour, minute=start.minute, second=0, microsecond=0
    )
    if now.time() < start:
        return today_open
    # Past today's window (or inside it but caller already decided to defer) -> tomorrow's open.
    return today_open + timedelta(days=1)


def apply_gate(
    *,
    channel: Channel,
    account,  # EngineAccount — annotated loosely to avoid a circular import
    now: datetime,
    config: ComplianceConfig,
    base_reason: str,
    rung_index: int | None = None,
) -> Decision:
    """Run the compliance gate on a proposed contactful action."""
    reason = base_reason

    # --- WhatsApp consent fallback -> SMS (recorded in the reason) ---
    if channel == Channel.whatsapp and not account.consent_whatsapp:
        channel = Channel.sms
        reason = f"{reason}; WhatsApp blocked (no consent) — fell back to SMS"

    # --- DND blocks sms / voicebot / agent_call (not whatsapp, not legal/agency) ---
    if account.dnd and channel in {Channel.sms, Channel.voicebot, Channel.agent_call}:
        return Decision(
            channel=Channel.wait,
            reason=f"{reason}; DND active — {channel.value} suppressed, holding {CAP_HOLD_HOURS}h",
            run_at=now + timedelta(hours=CAP_HOLD_HOURS),
            outcome=Outcome.deferred,
            compliance_block="dnd",
        )

    # --- Quiet hours: calls deferred to the next calling window ---
    if channel in CALL_CHANNELS and not within_calling_window(now, config):
        nxt = next_calling_window(now, config)
        return Decision(
            channel=Channel.wait,
            reason=(
                f"{reason}; outside calling hours "
                f"({config.quiet_start}-{config.quiet_end}) — deferred to "
                f"{nxt.strftime('%d %b %H:%M')}"
            ),
            run_at=nxt,
            outcome=Outcome.deferred,
            compliance_block="quiet_hours",
        )

    # --- Daily contact cap (only direct contacts count) ---
    if channel in CONTACTFUL_CHANNELS and account.contacts_today >= config.daily_contact_cap:
        return Decision(
            channel=Channel.wait,
            reason=(
                f"{reason}; daily contact cap ({config.daily_contact_cap}) reached — "
                f"holding {CAP_HOLD_HOURS}h"
            ),
            run_at=now + timedelta(hours=CAP_HOLD_HOURS),
            outcome=Outcome.deferred,
            compliance_block="daily_cap",
        )

    # --- Cleared ---
    return Decision(
        channel=channel,
        reason=reason,
        run_at=now,
        outcome=Outcome.planned,
        compliance_block=None,
        rung_index=rung_index,
    )
