"""Lender + strategy routers (§9). Phase 2A: ladders keyed by delinquency bucket."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.compliance.models import PolicyConfig
from app.core.db import get_db
from app.engine import DelinquencyBucket
from app.engine.ladders import default_delinquency_ladder
from app.models import ComplianceConfigRow, Lender, ProductConfig, StrategyRung
from app.schemas import (
    ComplianceConfigOut,
    LenderCreate,
    LenderOut,
    RungOut,
    StrategyOut,
    StrategyUpdate,
)
from app.services.audit import audit

router = APIRouter(tags=["lenders"])

# Products provisioned with default thresholds for a fresh lender.
DEFAULT_PRODUCTS = ["personal_loan", "two_wheeler", "business_loan", "credit_card"]


def _seed_strategy(db: Session, lender_id: int) -> None:
    for bucket in DelinquencyBucket:
        for rung in default_delinquency_ladder(bucket):
            db.add(
                StrategyRung(
                    lender_id=lender_id,
                    delinquency_bucket=bucket,
                    rung_index=rung.rung_index,
                    channel=rung.channel,
                    wait_hours=rung.wait_hours,
                )
            )
    for product in DEFAULT_PRODUCTS:
        db.add(ProductConfig(lender_id=lender_id, product=product))
    # Phase 2B: default compliance policy (the gate falls back to defaults if absent).
    if db.get(PolicyConfig, lender_id) is None:
        db.add(PolicyConfig(lender_id=lender_id))


@router.post("/lenders", response_model=LenderOut, status_code=201)
def create_lender(body: LenderCreate, db: Session = Depends(get_db)) -> Lender:
    lender = Lender(name=body.name)
    db.add(lender)
    db.flush()
    db.add(ComplianceConfigRow(lender_id=lender.id))
    _seed_strategy(db, lender.id)
    audit(db, event="lender_created", lender_id=lender.id, detail={"name": body.name})
    db.commit()
    db.refresh(lender)
    return lender


@router.get("/lenders/{lender_id}", response_model=LenderOut)
def get_lender(lender_id: int, db: Session = Depends(get_db)) -> Lender:
    lender = db.get(Lender, lender_id)
    if not lender:
        raise HTTPException(404, "lender not found")
    return lender


@router.get("/strategy/{lender_id}", response_model=StrategyOut)
def get_strategy(lender_id: int, db: Session = Depends(get_db)) -> StrategyOut:
    lender = db.get(Lender, lender_id)
    if not lender:
        raise HTTPException(404, "lender not found")
    cfg = db.get(ComplianceConfigRow, lender_id) or ComplianceConfigRow(lender_id=lender_id)
    rungs = db.scalars(
        select(StrategyRung)
        .where(StrategyRung.lender_id == lender_id, StrategyRung.delinquency_bucket.is_not(None))
        .order_by(StrategyRung.delinquency_bucket, StrategyRung.rung_index)
    ).all()
    ladders: dict[str, list[RungOut]] = {}
    for r in rungs:
        if r.delinquency_bucket is None:
            continue
        ladders.setdefault(r.delinquency_bucket.value, []).append(
            RungOut(
                delinquency_bucket=r.delinquency_bucket,
                rung_index=r.rung_index,
                channel=r.channel,
                wait_hours=r.wait_hours,
            )
        )
    return StrategyOut(
        lender_id=lender_id,
        compliance=ComplianceConfigOut.model_validate(cfg),
        ladders=ladders,
    )


@router.put("/strategy/{lender_id}", response_model=StrategyOut)
def update_strategy(
    lender_id: int, body: StrategyUpdate, db: Session = Depends(get_db)
) -> StrategyOut:
    lender = db.get(Lender, lender_id)
    if not lender:
        raise HTTPException(404, "lender not found")

    if body.compliance is not None:
        cfg = db.get(ComplianceConfigRow, lender_id)
        if not cfg:
            cfg = ComplianceConfigRow(lender_id=lender_id)
            db.add(cfg)
        cfg.quiet_start = body.compliance.quiet_start
        cfg.quiet_end = body.compliance.quiet_end
        cfg.daily_contact_cap = body.compliance.daily_contact_cap
        cfg.dpd_agency_threshold = body.compliance.dpd_agency_threshold
        cfg.dpd_legal_threshold = body.compliance.dpd_legal_threshold

    if body.ladders is not None:
        for bucket, rungs in body.ladders.items():
            db.execute(
                delete(StrategyRung).where(
                    StrategyRung.lender_id == lender_id,
                    StrategyRung.delinquency_bucket == bucket,
                )
            )
            for r in rungs:
                db.add(
                    StrategyRung(
                        lender_id=lender_id,
                        delinquency_bucket=bucket,
                        rung_index=r.rung_index,
                        channel=r.channel,
                        wait_hours=r.wait_hours,
                    )
                )

    audit(
        db,
        event="strategy_updated",
        lender_id=lender_id,
        actor="user",
        detail={
            "changed_compliance": body.compliance is not None,
            "changed_ladders": [b.value for b in (body.ladders or {})],
        },
    )
    db.commit()
    return get_strategy(lender_id, db)
