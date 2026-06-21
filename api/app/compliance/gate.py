"""ComplianceGate — the single authority on whether a borrower interaction may occur (§4).

The engine/cycle call `evaluate(...)`; they never read compliance tables directly. Every
evaluation (allow / defer / block) is written to the hash-chained audit log. Checks run in the
order mandated by RBI Fair Practices + the 1 July 2026 directions and the DPDP Act.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.compliance import next_calling_window, within_calling_window
from app.engine.enums import Channel
from app.engine.types import ComplianceConfig

from . import audit
from .enums import ConsentState, GateOutcome, GrievanceStatus
from .models import ConsentEntry, Grievance, PolicyConfig

CALL_CHANNELS = frozenset({Channel.voicebot, Channel.agent_call})
# Escalation to recovery agents / field — blocked while a grievance hold is active.
AGENT_FIELD_CHANNELS = frozenset({Channel.agent_call, Channel.agency})
# Channels that DPDP treats as opt-in (need an explicit granted consent entry).
OPT_IN_CHANNELS = frozenset({Channel.whatsapp, Channel.email})
CAP_HOLD_HOURS = 12


@dataclass(frozen=True)
class GateResult:
    outcome: GateOutcome
    reason: str
    code: str
    deferred_until: datetime | None = None

    @property
    def allowed(self) -> bool:
        return self.outcome == GateOutcome.allow


def _parse(hhmm: str) -> time:
    h, m = hhmm.split(":")
    return time(int(h), int(m))


class ComplianceGate:
    """Per-lender gate. Construct once per cycle sweep and reuse."""

    def __init__(self, db: Session, lender_id: int) -> None:
        self.db = db
        self.lender_id = lender_id
        self.policy = db.get(PolicyConfig, lender_id) or PolicyConfig(lender_id=lender_id)

    # --- consent (routed through the interface; never read the ledger elsewhere) ---
    def has_consent(self, borrower_id: int | None, channel: Channel, account=None) -> bool:
        if borrower_id is not None:
            entry = self.db.scalar(
                select(ConsentEntry)
                .where(
                    ConsentEntry.borrower_id == borrower_id,
                    ConsentEntry.channel == channel,
                    ConsentEntry.purpose == "collections",
                )
                .order_by(ConsentEntry.id.desc())
                .limit(1)
            )
            if entry is not None:
                return entry.state == ConsentState.granted
        # No explicit ledger entry: bridge to the Phase-1 flag for WhatsApp; opt-in else off;
        # transactional channels (sms/voice/agent/agency/legal) allowed by default.
        if channel == Channel.whatsapp:
            return bool(getattr(account, "consent_whatsapp", False)) if account else False
        return channel not in OPT_IN_CHANNELS

    def _grievance_hold(self, borrower_id: int | None) -> bool:
        if borrower_id is None or not self.policy.grievance_blocks_escalation:
            return False
        g = self.db.scalar(
            select(Grievance).where(
                Grievance.borrower_id == borrower_id,
                Grievance.hold_active.is_(True),
                Grievance.status != GrievanceStatus.resolved,
            )
        )
        return g is not None

    def _config(self) -> ComplianceConfig:
        return ComplianceConfig(
            quiet_start=self.policy.calling_window_start,
            quiet_end=self.policy.calling_window_end,
        )

    def evaluate(
        self,
        *,
        channel: Channel,
        borrower_id: int | None,
        now: datetime,
        account=None,
        contacts_today: int = 0,
        female_borrower: bool = False,
        female_agent_available: bool = True,
        target_is_third_party: bool = False,
    ) -> GateResult:
        result = self._evaluate_inner(
            channel=channel,
            borrower_id=borrower_id,
            now=now,
            account=account,
            contacts_today=contacts_today,
            female_borrower=female_borrower,
            female_agent_available=female_agent_available,
            target_is_third_party=target_is_third_party,
        )
        # Every evaluation is audited regardless of outcome (the compliance story).
        audit.append(
            self.db,
            lender_id=self.lender_id,
            event_type="gate_eval",
            target_type="borrower",
            target_id=str(borrower_id) if borrower_id is not None else None,
            detail={
                "channel": channel.value,
                "outcome": result.outcome.value,
                "code": result.code,
                "reason": result.reason,
            },
        )
        return result

    def _evaluate_inner(
        self,
        *,
        channel: Channel,
        borrower_id: int | None,
        now: datetime,
        account,
        contacts_today: int,
        female_borrower: bool,
        female_agent_available: bool,
        target_is_third_party: bool,
    ) -> GateResult:
        # 6. third-party prohibition (checked early — never contact a non-borrower number).
        if target_is_third_party and not self.policy.third_party_contact_allowed:
            return GateResult(
                GateOutcome.block, "Third-party contact prohibited (RBI)", "third_party"
            )

        # 1. consent (DPDP) — opt-in channels require a granted, not-withdrawn consent.
        if not self.has_consent(borrower_id, channel, account):
            return GateResult(
                GateOutcome.block,
                f"No active {channel.value} consent (DPDP)",
                "consent_absent",
            )

        # 2. DND — blocks sms/voice/agent (not legal/agency/whatsapp).
        if getattr(account, "dnd", False) and channel in {
            Channel.sms,
            Channel.voicebot,
            Channel.agent_call,
        }:
            return GateResult(GateOutcome.block, f"DND active — {channel.value} suppressed", "dnd")

        # 8. quiet dates (festivals / bereavement) — block all contact.
        if now.strftime("%Y-%m-%d") in (self.policy.quiet_dates or []):
            return GateResult(
                GateOutcome.block, f"Quiet date {now:%d %b} — contact suppressed", "quiet_date"
            )

        # 3. calling window — voice only inside the window; otherwise defer.
        if channel in CALL_CHANNELS and not within_calling_window(now, self._config()):
            nxt = next_calling_window(now, self._config())
            return GateResult(
                GateOutcome.defer,
                f"Outside calling hours — deferred to {nxt:%d %b %H:%M}",
                "calling_window",
                deferred_until=nxt,
            )

        # 7. grievance hold — block escalation to recovery agents / field (RBI 1 Jul 2026).
        if channel in AGENT_FIELD_CHANNELS and self._grievance_hold(borrower_id):
            return GateResult(
                GateOutcome.block,
                "Open grievance hold — agent/field escalation blocked (digital still allowed)",
                "grievance_hold",
            )

        # 5. female-borrower rule — voice/field to a female borrower needs a female agent.
        if (
            self.policy.female_agent_rule
            and female_borrower
            and channel in AGENT_FIELD_CHANNELS | CALL_CHANNELS
            and not female_agent_available
        ):
            return GateResult(
                GateOutcome.block,
                "Female-borrower rule — requires a female agent; redirecting",
                "female_agent",
            )

        # 4. frequency cap (per channel per day).
        caps = self.policy.per_channel_daily_caps or {}
        cap = caps.get(channel.value)
        if cap is not None and contacts_today >= cap:
            return GateResult(
                GateOutcome.defer,
                f"{channel.value} daily cap ({cap}) reached — holding {CAP_HOLD_HOURS}h",
                "frequency_cap",
                deferred_until=now + timedelta(hours=CAP_HOLD_HOURS),
            )

        return GateResult(GateOutcome.allow, "Cleared by compliance gate", "ok")
