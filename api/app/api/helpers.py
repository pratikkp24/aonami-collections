"""Shared helpers for the API layer — masking, next-action peek, timeline, metrics."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.masking import mask_email, mask_name, mask_phone
from app.engine import Channel, decide_next_action
from app.engine.enums import Status
from app.models import Account, Attempt, DecisionRow
from app.schemas import AccountDetail, AccountListItem, TimelineEvent
from app.services.cycle import to_engine_account
from app.services.strategy import StrategyResolver

# Nominal per-touch cost (INR) for the cost-to-collect proxy.
CHANNEL_COST: dict[str, Decimal] = {
    "whatsapp": Decimal("1"),
    "sms": Decimal("0.5"),
    "email": Decimal("0.2"),
    "voicebot": Decimal("3"),
    "agent_call": Decimal("15"),
    "agency": Decimal("50"),
    "legal": Decimal("200"),
}


def peek_next_action(account: Account, resolver: StrategyResolver, now: datetime) -> Channel | None:
    """Read-only: what channel would we act on next? (Runs the pure engine, persists nothing.)"""
    at = account.next_run_at or now
    if at < now:
        at = now
    decision = decide_next_action(
        to_engine_account(account), at, resolver.config, resolver.ladder(account.delinquency_bucket)
    )
    if decision.channel in (Channel.wait, Channel.stop):
        return None
    return decision.channel


def to_list_item(account: Account, next_channel: Channel | None) -> AccountListItem:
    return AccountListItem(
        account_id=account.account_id,
        borrower_name=mask_name(account.borrower_name),
        phone_e164=mask_phone(account.phone_e164),
        risk_bucket=account.risk_bucket,
        delinquency_bucket=account.delinquency_bucket,
        product=account.product,
        status=account.status,
        dpd=account.dpd,
        outstanding=account.outstanding,
        next_action_channel=next_channel,
        next_run_at=account.next_run_at,
    )


def build_timeline(account: Account) -> list[TimelineEvent]:
    events: list[TimelineEvent] = []
    for a in account.attempts:
        events.append(
            TimelineEvent(
                kind="attempt",
                at=a.sent_at,
                channel=a.channel,
                title=f"{a.channel.value} sent",
                outcome="delivered" if a.delivered else "not delivered",
                detail={
                    "engaged": a.engaged,
                    "promised": a.promised,
                    "provider_ref": a.provider_ref,
                },
            )
        )
    for d in account.decisions:
        events.append(
            TimelineEvent(
                kind="decision",
                at=d.decided_at,
                channel=d.channel,
                title=f"Decision: {d.channel.value}",
                reason=d.reason,
                outcome=d.outcome.value,
                compliance_block=d.compliance_block,
                detail={"rung_index": d.rung_index},
            )
        )
    for p in account.payments:
        events.append(
            TimelineEvent(
                kind="payment",
                at=p.created_at,
                title=f"Payment ₹{p.amount:,.0f}",
                outcome=p.status.value,
                detail={"source": p.source.value},
            )
        )
    events.sort(key=lambda e: e.at)
    return events


def to_detail(
    account: Account,
    next_channel: Channel | None,
    *,
    borrower_worst=None,
    facilities=None,
    bucket_history=None,
) -> AccountDetail:
    return AccountDetail(
        account_id=account.account_id,
        borrower_name=mask_name(account.borrower_name),
        phone_e164=mask_phone(account.phone_e164),
        email=mask_email(account.email),
        language=account.language,
        region=account.region,
        product=account.product,
        risk_bucket=account.risk_bucket,
        delinquency_bucket=account.delinquency_bucket,
        facility_bucket=account.facility_bucket,
        npa_class=account.npa_class,
        lifecycle_state=account.lifecycle_state,
        status=account.status,
        dpd=account.dpd,
        outstanding=account.outstanding,
        consent_whatsapp=account.consent_whatsapp,
        dnd=account.dnd,
        ptp_date=account.ptp_date,
        contacts_today=account.contacts_today,
        next_run_at=account.next_run_at,
        next_action_channel=next_channel,
        borrower_worst_bucket=borrower_worst,
        facilities=facilities or [],
        bucket_history=bucket_history or [],
        timeline=build_timeline(account),
    )


def compute_metrics(db: Session, lender_id: int) -> dict:
    accounts = db.scalars(select(Account).where(Account.lender_id == lender_id)).all()
    total = len(accounts)
    total_outstanding = sum((a.outstanding or Decimal(0) for a in accounts), Decimal(0))
    resolved = sum(1 for a in accounts if a.status in (Status.paid, Status.settled))

    by_bucket: dict[str, int] = {}
    by_status: dict[str, int] = {}
    dpd_bands = {"0-30": 0, "31-60": 0, "61-90": 0, "90+": 0}
    for a in accounts:
        by_bucket[a.risk_bucket.value] = by_bucket.get(a.risk_bucket.value, 0) + 1
        by_status[a.status.value] = by_status.get(a.status.value, 0) + 1
        if a.dpd <= 30:
            dpd_bands["0-30"] += 1
        elif a.dpd <= 60:
            dpd_bands["31-60"] += 1
        elif a.dpd <= 90:
            dpd_bands["61-90"] += 1
        else:
            dpd_bands["90+"] += 1

    # Channel performance from attempts (aggregated in Python for portability).
    perf: dict[str, dict[str, int]] = {}
    attempts = db.scalars(
        select(Attempt).join(Account).where(Account.lender_id == lender_id)
    ).all()
    cost = Decimal(0)
    for at in attempts:
        ch = at.channel.value
        slot = perf.setdefault(ch, {"sent": 0, "delivered": 0, "engaged": 0, "promised": 0})
        slot["sent"] += 1
        slot["delivered"] += int(at.delivered)
        slot["engaged"] += int(at.engaged)
        slot["promised"] += int(at.promised)
        cost += CHANNEL_COST.get(ch, Decimal(0))

    # Recent escalations: last agency/legal decisions.
    esc = db.scalars(
        select(DecisionRow)
        .join(Account)
        .where(
            Account.lender_id == lender_id,
            DecisionRow.channel.in_([Channel.agency, Channel.legal]),
        )
        .order_by(DecisionRow.decided_at.desc())
        .limit(12)
    ).all()
    recent = [
        TimelineEvent(
            kind="decision",
            at=d.decided_at,
            channel=d.channel,
            title=f"{d.account_id} → {d.channel.value}",
            reason=d.reason,
            outcome=d.outcome.value,
        )
        for d in esc
    ]

    return {
        "lender_id": lender_id,
        "total_outstanding": total_outstanding,
        "accounts_total": total,
        "resolution_rate": round(resolved / total, 4) if total else 0.0,
        "accounts_by_bucket": by_bucket,
        "accounts_by_status": by_status,
        "dpd_bands": dpd_bands,
        "channel_performance": perf,
        "recent_escalations": recent,
        "cost_to_collect_proxy": cost,
    }
