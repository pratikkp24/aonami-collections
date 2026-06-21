"""The decision cycle (§8) — sweeps due accounts, runs the pure engine, persists decisions/
attempts/audit, dispatches via the provider, and schedules the next run. Idempotent: gated on
`next_run_at` so re-running a cycle never double-acts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.compliance.enums import GateOutcome
from app.compliance.gate import ComplianceGate
from app.core.logging import get_logger, new_correlation_id
from app.engine import Channel, EngineAccount, EngineAttempt, Outcome, decide_next_action
from app.engine.decision import (
    DEFAULT_AGENCY_WAIT_HOURS,
    DEFAULT_CONTACT_WAIT_HOURS,
    DEFAULT_LEGAL_WAIT_HOURS,
)
from app.engine.enums import CALL_CHANNELS, CONTACTFUL_CHANNELS, Status
from app.models import Account, Attempt, DecisionRow, PaymentSource
from app.providers import ChannelProvider, build_message

from .audit import audit
from .payments import record_payment
from .strategy import StrategyResolver

log = get_logger("cycle")

PTP_DEFAULT_DAYS = 3
GATE_HOLD_HOURS = 12
SWEEPABLE = (Status.active, Status.promise_to_pay, Status.partially_paid)

# Lightweight female-name heuristic for the female-borrower rule (real systems carry gender).
_FEMALE_FIRST = frozenset(
    {
        "priya",
        "sneha",
        "anjali",
        "pooja",
        "kavya",
        "divya",
        "meera",
        "ananya",
        "ritu",
        "neha",
        "shreya",
        "isha",
        "swati",
        "tanvi",
        "komal",
        "nisha",
        "payal",
        "sunita",
        "bhavna",
        "lakshmi",
    }
)


def is_female_borrower(name: str) -> bool:
    return (name or "").strip().split(" ")[0].lower() in _FEMALE_FIRST


@dataclass
class CycleSummary:
    now: datetime
    considered: int = 0
    dispatched: int = 0
    waited: int = 0
    deferred_blocked: int = 0
    stopped: int = 0
    by_channel: dict[str, int] = field(default_factory=dict)

    def bump(self, key: str) -> None:
        self.by_channel[key] = self.by_channel.get(key, 0) + 1

    def bump_by(self, key: str, n: int) -> None:
        self.by_channel[key] = self.by_channel.get(key, 0) + n


def to_engine_account(account: Account, consent_whatsapp: bool | None = None) -> EngineAccount:
    return EngineAccount(
        account_id=account.account_id,
        risk_bucket=account.risk_bucket,
        delinquency_bucket=account.delinquency_bucket,
        dpd=account.dpd,
        outstanding=account.outstanding or Decimal(0),
        status=account.status,
        consent_whatsapp=(
            account.consent_whatsapp if consent_whatsapp is None else consent_whatsapp
        ),
        dnd=account.dnd,
        ptp_date=account.ptp_date,
        contacts_today=account.contacts_today,
        attempts=tuple(
            EngineAttempt(
                channel=a.channel,
                sent_at=a.sent_at,
                delivered=a.delivered,
                engaged=a.engaged,
                promised=a.promised,
            )
            for a in account.attempts
        ),
    )


def _dispatch_wait_hours(decision, ladder) -> int:
    if decision.rung_index is not None and 0 <= decision.rung_index < len(ladder):
        return ladder[decision.rung_index].wait_hours
    if decision.channel == Channel.agency:
        return DEFAULT_AGENCY_WAIT_HOURS
    if decision.channel == Channel.legal:
        return DEFAULT_LEGAL_WAIT_HOURS
    return DEFAULT_CONTACT_WAIT_HOURS


def _reset_cap_if_new_day(account: Account, now: datetime) -> None:
    last = account.contacts_reset_on
    if last is None or last.date() < now.date():
        account.contacts_today = 0
        account.contacts_reset_on = now
        # Per-day analytics flags reset at the new calendar day (the prior day's values were
        # already captured by the day-end snapshot).
        account.contacted_today = False
        account.paid_today = False


def process_account(
    db: Session,
    account: Account,
    resolver: StrategyResolver,
    gate: ComplianceGate,
    provider: ChannelProvider,
    now: datetime,
    summary: CycleSummary,
) -> None:
    _reset_cap_if_new_day(account, now)

    # ML self-cure suppression (Phase 3) — leave high-self-cure accounts alone (lighter touch).
    # Strictly bounded: only early buckets, only below the regulatory escalation floor, and only
    # REDUCES contact (the compliance gate + regulatory floors still apply to everything else).
    try:
        from app.ml import scoring as ml_scoring

        suppress, info = ml_scoring.should_suppress(
            db, account, agency_threshold=resolver.config.dpd_agency_threshold
        )
    except Exception:  # noqa: BLE001 — ML optional; never break the cycle
        suppress, info = False, None
    if suppress:
        db.add(
            DecisionRow(
                account_id=account.account_id,
                decided_at=now,
                channel=Channel.wait,
                reason="ML self-cure suppression — high self-cure propensity, lighter touch",
                run_at=now + timedelta(hours=96),
                outcome=Outcome.deferred,
                compliance_block=None,
                rung_index=None,
            )
        )
        account.next_run_at = now + timedelta(hours=96)
        summary.considered += 1
        summary.waited += 1
        audit(
            db,
            event="ml_self_cure_suppressed",
            lender_id=account.lender_id,
            account_id=account.account_id,
            detail=info or {},
        )
        return

    ladder = resolver.ladder(account.delinquency_bucket)
    # Consent is sourced through the compliance interface, not the loan table.
    wa_consent = gate.has_consent(account.borrower_id, Channel.whatsapp, account)
    eng = to_engine_account(account, consent_whatsapp=wa_consent)
    decision = decide_next_action(eng, now, resolver.config, ladder)
    summary.considered += 1

    # Always persist the decision (the audit trail).
    drow = DecisionRow(
        account_id=account.account_id,
        decided_at=now,
        channel=decision.channel,
        reason=decision.reason,
        run_at=decision.run_at,
        outcome=decision.outcome,
        compliance_block=decision.compliance_block,
        rung_index=decision.rung_index,
    )
    db.add(drow)

    # --- stop ---
    if decision.channel == Channel.stop:
        account.next_run_at = None
        summary.stopped += 1
        return

    # --- wait / deferred / blocked (no contact) ---
    if not decision.is_immediate:
        account.next_run_at = decision.run_at if decision.run_at > now else now + timedelta(hours=1)
        if decision.compliance_block:
            summary.deferred_blocked += 1
            audit(
                db,
                event="action_deferred",
                lender_id=account.lender_id,
                account_id=account.account_id,
                detail={"block": decision.compliance_block, "reason": decision.reason},
            )
        else:
            summary.waited += 1
        return

    # --- authoritative compliance gate (Phase 2B) — the single authority before any dispatch ---
    verdict = gate.evaluate(
        channel=decision.channel,
        borrower_id=account.borrower_id,
        now=now,
        account=account,
        contacts_today=account.contacts_today,
        female_borrower=is_female_borrower(account.borrower_name),
        female_agent_available=True,  # the dialer routes to a female agent (sim assumption)
    )
    if verdict.outcome != GateOutcome.allow:
        drow.outcome = Outcome.deferred if verdict.outcome == GateOutcome.defer else Outcome.blocked
        drow.compliance_block = verdict.code
        drow.reason = f"{decision.reason}; gate: {verdict.reason}"
        account.next_run_at = (
            verdict.deferred_until
            if verdict.deferred_until and verdict.deferred_until > now
            else now + timedelta(hours=GATE_HOLD_HOURS)
        )
        summary.deferred_blocked += 1
        audit(
            db,
            event="action_blocked" if verdict.outcome == GateOutcome.block else "action_deferred",
            lender_id=account.lender_id,
            account_id=account.account_id,
            detail={
                "block": verdict.code,
                "reason": verdict.reason,
                "channel": decision.channel.value,
            },
        )
        return

    # --- immediate, contactful action -> dispatch via provider ---
    message = build_message(account, decision.channel)
    result = provider.send(account, message)

    attempt = Attempt(
        account_id=account.account_id,
        channel=decision.channel,
        sent_at=now,
        delivered=result.delivered,
        engaged=result.engaged,
        promised=result.promised,
        provider_ref=result.provider_ref,
        payload={"body": message.body, **result.detail},
    )
    db.add(attempt)
    drow.outcome = Outcome.executed
    summary.dispatched += 1
    summary.bump(decision.channel.value)

    # Voice channels: place the call via the telephony connector and push the recording pointer
    # to the compliance recordings table (regulatory — mandatory).
    if decision.channel in CALL_CHANNELS:
        from app.connectors import telephony_service

        db.flush()  # materialise attempt.id for the recording link
        telephony_service.place_voice_call(
            db, account=account, channel=decision.channel, attempt_id=attempt.id, now=now
        )

    if decision.channel in CONTACTFUL_CHANNELS:
        account.contacts_today += 1
        account.contacted_today = True

    audit(
        db,
        event="outbound_action",
        lender_id=account.lender_id,
        account_id=account.account_id,
        detail={
            "channel": decision.channel.value,
            "delivered": result.delivered,
            "engaged": result.engaged,
            "provider_ref": result.provider_ref,
            "reason": decision.reason,
        },
    )

    # --- apply simulated borrower response ---
    if result.paid:
        pay_amount = (account.outstanding or Decimal(0)) * Decimal(str(result.pay_fraction))
        record_payment(db, account, amount=pay_amount, source=PaymentSource.pay_link, now=now)
    elif result.promised:
        account.status = Status.promise_to_pay
        account.ptp_date = now + timedelta(days=PTP_DEFAULT_DAYS)

    # --- schedule next run ---
    if account.status in (Status.paid, Status.settled, Status.written_off):
        account.next_run_at = None
    elif account.status == Status.promise_to_pay and account.ptp_date:
        account.next_run_at = account.ptp_date
    else:
        account.next_run_at = now + timedelta(hours=_dispatch_wait_hours(decision, ladder))


def run_cycle(
    db: Session,
    provider: ChannelProvider,
    now: datetime,
    lender_id: int | None = None,
) -> CycleSummary:
    """One sweep over all due accounts. Returns a summary."""
    cid = new_correlation_id()
    summary = CycleSummary(now=now)

    stmt = select(Account).where(
        Account.status.in_(SWEEPABLE),
        or_(Account.next_run_at.is_(None), Account.next_run_at <= now),
    )
    if lender_id is not None:
        stmt = stmt.where(Account.lender_id == lender_id)

    accounts = db.scalars(stmt).all()

    # Group resolvers + compliance gates per lender to avoid reloading per account.
    resolvers: dict[int, StrategyResolver] = {}
    gates: dict[int, ComplianceGate] = {}
    for account in accounts:
        resolver = resolvers.get(account.lender_id)
        if resolver is None:
            resolver = StrategyResolver(db, account.lender_id)
            resolvers[account.lender_id] = resolver
        gate = gates.get(account.lender_id)
        if gate is None:
            gate = ComplianceGate(db, account.lender_id)
            gates[account.lender_id] = gate
        process_account(db, account, resolver, gate, provider, now, summary)

    db.commit()
    log.info(
        "cycle complete",
        extra={
            "extra_fields": {
                "cid": cid,
                "considered": summary.considered,
                "dispatched": summary.dispatched,
                "waited": summary.waited,
                "deferred_blocked": summary.deferred_blocked,
                "stopped": summary.stopped,
                "by_channel": summary.by_channel,
            }
        },
    )
    return summary
