"""Flow-analytics router (Phase 2A §5)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Lender
from app.services import analytics
from app.services.analytics import Filters

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _filters(product: str | None, region: str | None, vintage_min: int | None,
             vintage_max: int | None) -> Filters:
    return Filters(
        product=product, region=region, vintage_min=vintage_min, vintage_max=vintage_max
    )


def _check_lender(db: Session, lender_id: int) -> None:
    if not db.get(Lender, lender_id):
        raise HTTPException(404, "lender not found")


def _common(
    db: Session = Depends(get_db),
    from_date: date | None = None,
    to_date: date | None = None,
    product: str | None = None,
    region: str | None = None,
    vintage_min: int | None = None,
    vintage_max: int | None = None,
):
    return {
        "db": db,
        "from_date": from_date,
        "to_date": to_date,
        "f": _filters(product, region, vintage_min, vintage_max),
    }


@router.get("/{lender_id}/roll-rates")
def roll_rates(lender_id: int, common: dict = Depends(_common)) -> dict:
    _check_lender(common["db"], lender_id)
    return analytics.roll_rates(
        common["db"], lender_id, common["from_date"], common["to_date"], common["f"]
    )


@router.get("/{lender_id}/transition-matrix")
def transition_matrix(lender_id: int, common: dict = Depends(_common)) -> dict:
    _check_lender(common["db"], lender_id)
    return analytics.transition_matrix(
        common["db"], lender_id, common["from_date"], common["to_date"], common["f"]
    )


@router.get("/{lender_id}/cure-rates")
def cure_rates(lender_id: int, common: dict = Depends(_common)) -> dict:
    _check_lender(common["db"], lender_id)
    return analytics.cure_rates(
        common["db"], lender_id, common["from_date"], common["to_date"], common["f"]
    )


@router.get("/{lender_id}/npa-formation")
def npa_formation(lender_id: int, common: dict = Depends(_common)) -> dict:
    _check_lender(common["db"], lender_id)
    return analytics.npa_formation(
        common["db"], lender_id, common["from_date"], common["to_date"], common["f"]
    )


@router.get("/{lender_id}/recovery-by-bucket")
def recovery_by_bucket(lender_id: int, common: dict = Depends(_common)) -> dict:
    _check_lender(common["db"], lender_id)
    return analytics.recovery_by_bucket(
        common["db"], lender_id, common["from_date"], common["to_date"], common["f"]
    )


@router.get("/{lender_id}/operational")
def operational(lender_id: int, common: dict = Depends(_common)) -> dict:
    _check_lender(common["db"], lender_id)
    return analytics.operational(
        common["db"], lender_id, common["from_date"], common["to_date"], common["f"]
    )


@router.get("/{lender_id}/cohorts")
def cohorts(
    lender_id: int,
    db: Session = Depends(get_db),
    as_of: date | None = None,
    product: str | None = None,
    region: str | None = None,
) -> dict:
    _check_lender(db, lender_id)
    return analytics.cohorts(db, lender_id, as_of, _filters(product, region, None, None))
