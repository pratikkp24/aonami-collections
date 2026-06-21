"""The decision cycle (§8) — sweeps due accounts, runs the pure engine, persists decisions/
attempts/audit, dispatches via the provider, and schedules the next run. Idempotent: gated on
`next_run_at` so re-running a cycle never double-acts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger, new_correlation_id
from app.engine import Channel, EngineAccount, EngineAttempt, Outcome, decide_next_action
from app.engine.decision import (
    DEFAULT_AGENCY_WAIT_HOURS,
    DEFAULT_CONTACT_WAIT_HOURS,
    DEFAULT_LEGAL_WAIT_HOURS,
)
from app.engine.enums import CONTACTFUL_CHANNELS, Status
from app.models import Account, Attempt, DecisionRow, PaymentSource
from app.providers import ChannelProvider, build_message

from .audit import audit
from .payments import record_payment
from .strategy import StrategyResolver

log = get_logger("cycle")

PTP_DEFAULT_DAYS = 3
SWEEPABLE = (Status.active, Status.promise_to_pay, Status.partially_paid)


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


def to_engine_account(account: Account) -> EngineAccount:
    return EngineAccount(
        account_id=account.account_id,
        risk_bucket=account.risk_bucket,
        delinquency_bucket=account.delinquency_bucket,
        dpd=account.dpd,
        outstanding=account.outstanding or Decimal(0),
        status=account.status,
        consent_whatsapp=account.consent_whatsapp,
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
    provider: ChannelProvider,
    now: datetime,
    summary: CycleSummary,
) -> None:
    _reset_cap_if_new_day(account, now)

    ladder = resolver.ladder(account.delinquency_bucket)
    decision = decide_next_action(to_engine_account(account), now, resolver.config, ladder)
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
        record_payment(
            db, account, amount=pay_amount, source=PaymentSource.pay_link, now=now
        )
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

    # Group resolvers per lender to avoid reloading strategy each account.
    resolvers: dict[int, StrategyResolver] = {}
    for account in accounts:
        resolver = resolvers.get(account.lender_id)
        if resolver is None:
            resolver = StrategyResolver(db, account.lender_id)
            resolvers[account.lender_id] = resolver
        process_account(db, account, resolver, provider, now, summary)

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
