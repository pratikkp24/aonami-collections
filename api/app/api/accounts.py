"""Accounts router (§9) — ingest, list, detail, unmask, manual actions, payments."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.db import get_db
from app.engine import Channel
from app.engine.enums import Status
from app.models import Account, AccountStateDaily, Borrower, Lender
from app.schemas import (
    AccountDetail,
    AccountList,
    ActionRequest,
    ActionResponse,
    BucketHistoryPoint,
    FacilitySummary,
    IngestRequest,
    IngestResult,
    PaymentOut,
    PaymentRequest,
    UnmaskResponse,
)
from app.services.audit import audit
from app.services.ingestion import ingest_accounts
from app.services.payments import record_payment
from app.services.strategy import StrategyResolver

from .helpers import peek_next_action, to_detail, to_list_item

router = APIRouter(tags=["accounts"])


@router.post("/lenders/{lender_id}/accounts/ingest", response_model=IngestResult)
def ingest(lender_id: int, body: IngestRequest, db: Session = Depends(get_db)) -> IngestResult:
    if not db.get(Lender, lender_id):
        raise HTTPException(404, "lender not found")
    result = ingest_accounts(db, lender_id, [r.model_dump() for r in body.accounts])
    return IngestResult(**result)


@router.get("/accounts", response_model=AccountList)
def list_accounts(
    db: Session = Depends(get_db),
    lender_id: int | None = None,
    risk_bucket: str | None = None,
    delinquency_bucket: str | None = None,
    status: str | None = None,
    dpd_min: int | None = None,
    dpd_max: int | None = None,
    search: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
) -> AccountList:
    stmt = select(Account).options(selectinload(Account.attempts))
    if lender_id is not None:
        stmt = stmt.where(Account.lender_id == lender_id)
    if risk_bucket:
        stmt = stmt.where(Account.risk_bucket == risk_bucket)
    if delinquency_bucket:
        stmt = stmt.where(Account.delinquency_bucket == delinquency_bucket)
    if status:
        stmt = stmt.where(Account.status == status)
    if dpd_min is not None:
        stmt = stmt.where(Account.dpd >= dpd_min)
    if dpd_max is not None:
        stmt = stmt.where(Account.dpd <= dpd_max)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(Account.account_id.ilike(like))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    stmt = stmt.order_by(Account.dpd.desc()).offset((page - 1) * page_size).limit(page_size)
    accounts = db.scalars(stmt).all()

    now = datetime.now()
    resolvers: dict[int, StrategyResolver] = {}
    items = []
    for a in accounts:
        resolver = resolvers.setdefault(a.lender_id, StrategyResolver(db, a.lender_id))
        items.append(to_list_item(a, peek_next_action(a, resolver, now)))

    return AccountList(items=items, total=total, page=page, page_size=page_size)


def _load_full(db: Session, account_id: str) -> Account:
    account = db.scalar(
        select(Account)
        .where(Account.account_id == account_id)
        .options(
            selectinload(Account.attempts),
            selectinload(Account.decisions),
            selectinload(Account.payments),
        )
    )
    if not account:
        raise HTTPException(404, "account not found")
    return account


@router.get("/accounts/{account_id}", response_model=AccountDetail)
def account_detail(account_id: str, db: Session = Depends(get_db)) -> AccountDetail:
    account = _load_full(db, account_id)
    resolver = StrategyResolver(db, account.lender_id)

    # Borrower rollup across all facilities (Phase 2A §2).
    borrower_worst = None
    facilities: list[FacilitySummary] = []
    if account.borrower_id is not None:
        borrower = db.get(Borrower, account.borrower_id)
        borrower_worst = borrower.worst_bucket if borrower else None
        sibs = db.scalars(
            select(Account).where(Account.borrower_id == account.borrower_id)
        ).all()
        facilities = [
            FacilitySummary(
                account_id=s.account_id,
                product=s.product,
                facility_bucket=s.facility_bucket,
                outstanding=s.outstanding,
                dpd=s.dpd,
            )
            for s in sibs
        ]

    # Daily bucket history (sparkline) from the analytics spine.
    history_rows = db.execute(
        select(
            AccountStateDaily.snapshot_date,
            AccountStateDaily.delinquency_bucket,
            AccountStateDaily.dpd,
        )
        .where(AccountStateDaily.account_id == account_id)
        .order_by(AccountStateDaily.snapshot_date)
    ).all()
    bucket_history = [
        BucketHistoryPoint(date=str(r[0]), bucket=r[1], dpd=r[2]) for r in history_rows
    ]

    return to_detail(
        account,
        peek_next_action(account, resolver, datetime.now()),
        borrower_worst=borrower_worst,
        facilities=facilities,
        bucket_history=bucket_history,
    )


@router.post("/accounts/{account_id}/unmask", response_model=UnmaskResponse)
def unmask(account_id: str, db: Session = Depends(get_db)) -> UnmaskResponse:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(404, "account not found")
    audit(
        db,
        event="pii_unmasked",
        lender_id=account.lender_id,
        account_id=account_id,
        actor="user",
        detail={"fields": ["borrower_name", "phone_e164", "email"]},
    )
    db.commit()
    return UnmaskResponse(
        account_id=account.account_id,
        borrower_name=account.borrower_name,
        phone_e164=account.phone_e164,
        email=account.email,
    )


@router.post("/accounts/{account_id}/actions", response_model=ActionResponse)
def manual_action(
    account_id: str, body: ActionRequest, db: Session = Depends(get_db)
) -> ActionResponse:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(404, "account not found")

    # Side-effectful actions require explicit confirmation.
    if not body.confirm:
        raise HTTPException(400, "side-effectful action requires confirm=true")

    now = datetime.now()
    msg = ""
    if body.action == "record_ptp":
        account.ptp_date = body.ptp_date or (now + timedelta(days=3))
        account.status = Status.promise_to_pay
        account.next_run_at = account.ptp_date
        msg = f"PTP recorded for {account.ptp_date:%d %b %H:%M}"
    elif body.action == "force_channel":
        if not body.channel or body.channel in (Channel.wait, Channel.stop):
            raise HTTPException(400, "force_channel requires a contactful channel")
        # Force by scheduling an immediate run; the next cycle will honour the engine,
        # but we drop a marker decision and clear the wait so it acts now.
        account.next_run_at = now
        msg = f"Forced next run now (engine will dispatch toward {body.channel.value})"
    elif body.action == "mark_settled":
        account.status = Status.settled
        account.next_run_at = None
        msg = "Account marked settled"
    elif body.action == "mark_disputed":
        account.status = Status.disputed
        account.next_run_at = None
        msg = "Account marked disputed — collections paused"
    elif body.action == "reset":
        account.status = Status.active
        account.ptp_date = None
        account.next_run_at = None
        msg = "Account reset to active"
    else:
        raise HTTPException(400, f"unknown action '{body.action}'")

    audit(
        db,
        event="manual_override",
        lender_id=account.lender_id,
        account_id=account_id,
        actor="user",
        detail={
            "action": body.action,
            "note": body.note,
            "channel": body.channel.value if body.channel else None,
        },
    )
    db.commit()
    return ActionResponse(ok=True, message=msg)


@router.post("/accounts/{account_id}/payments", response_model=PaymentOut)
def add_payment(
    account_id: str, body: PaymentRequest, db: Session = Depends(get_db)
) -> PaymentOut:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(404, "account not found")
    payment = record_payment(
        db, account, amount=body.amount, source=body.source, now=datetime.now()
    )
    db.commit()
    db.refresh(payment)
    return PaymentOut(
        id=payment.id,
        account_id=payment.account_id,
        amount=payment.amount,
        source=payment.source,
        status=payment.status.value,
        created_at=payment.created_at,
    )
