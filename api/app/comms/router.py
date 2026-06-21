"""Communications API (§Frontend). Role-gated via the 2B RBAC."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.compliance.enums import CAP_CONFIGURE_POLICY, CAP_VIEW_AUDIT
from app.compliance.rbac import Actor, require
from app.core.db import get_db
from app.engine.enums import Channel

from . import campaigns as camp
from . import dlt
from . import templates as tpl
from .models import Campaign, DltRegistration, Template

router = APIRouter(prefix="/comms", tags=["comms"])


def _template_out(db: Session, t: Template) -> dict:
    ok, reason = tpl.is_sendable(db, t)
    return {
        "id": t.id, "template_key": t.template_key, "version": t.version,
        "channel": t.channel.value, "language": t.language, "bucket": t.bucket,
        "name": t.name, "status": t.status,
        "category": t.category, "dlt_template_id": t.dlt_template_id, "sendable": ok,
        "block_reason": None if ok else reason,
    }


@router.get("/{lender_id}/templates")
def list_templates(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(
        select(Template).where(Template.lender_id == lender_id, Template.is_current.is_(True))
        .order_by(Template.channel, Template.template_key)
    ).all()
    return {"items": [_template_out(db, t) for t in rows]}


class TemplateBody(BaseModel):
    template_key: str
    channel: Channel
    language: str = "en"
    bucket: str | None = None
    name: str
    body: str
    variables: list[str] = []
    category: str = "service_implicit"
    dlt_template_id: str | None = None
    dlt_header: str | None = None


@router.post("/{lender_id}/templates")
def create_template(
    lender_id: int, body: TemplateBody, db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    t = tpl.create_template(
        db, lender_id=lender_id, template_key=body.template_key, channel=body.channel,
        language=body.language, bucket=body.bucket, name=body.name, body=body.body,
        variables=body.variables, category=body.category, dlt_template_id=body.dlt_template_id,
        dlt_header=body.dlt_header, actor_id=actor.id,
    )
    db.commit()
    return {"id": t.id, "version": t.version}


class TransitionBody(BaseModel):
    to: str


@router.post("/templates/{template_id}/transition")
def transition_template(
    template_id: int, body: TransitionBody, db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    t = db.get(Template, template_id)
    if t is None:
        raise HTTPException(404, "template not found")
    try:
        tpl.transition(db, t, body.to, actor_id=actor.id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    db.commit()
    return {"id": t.id, "status": t.status}


class DltBody(BaseModel):
    kind: str  # header | template | pe_tm
    identifier: str
    category: str = "service_implicit"


@router.get("/{lender_id}/dlt")
def list_dlt(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(select(DltRegistration).where(DltRegistration.lender_id == lender_id)).all()
    return {"items": [
        {"id": r.id, "kind": r.kind, "identifier": r.identifier, "category": r.category,
         "status": r.status} for r in rows
    ]}


@router.post("/{lender_id}/dlt/register")
def register_dlt(
    lender_id: int, body: DltBody, db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    reg = dlt.register(db, lender_id=lender_id, kind=body.kind, identifier=body.identifier,
                       category=body.category, actor_id=actor.id)
    db.commit()
    return {"id": reg.id, "status": reg.status}


class VariantIn(BaseModel):
    label: str
    template_id: int
    weight: int = 50


class CampaignBody(BaseModel):
    name: str
    channel: Channel
    segment: dict = {}
    variants: list[VariantIn]
    throttle_per_min: int = 600


@router.get("/{lender_id}/campaigns")
def list_campaigns(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(
        select(Campaign).where(Campaign.lender_id == lender_id).order_by(Campaign.id.desc())
    ).all()
    return {"items": [
        {"id": c.id, "name": c.name, "channel": c.channel.value, "status": c.status,
         "segment": c.segment} for c in rows
    ]}


@router.post("/{lender_id}/campaigns")
def create_campaign(
    lender_id: int, body: CampaignBody, db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    c = camp.create_campaign(
        db, lender_id=lender_id, name=body.name, channel=body.channel, segment=body.segment,
        variants=[v.model_dump() for v in body.variants], throttle_per_min=body.throttle_per_min,
        actor_id=actor.id,
    )
    return {"id": c.id}


@router.post("/campaigns/{campaign_id}/assign")
def assign(
    campaign_id: int, db: Session = Depends(get_db),
    _: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    c = db.get(Campaign, campaign_id)
    if c is None:
        raise HTTPException(404, "campaign not found")
    return {"assigned": camp.assign_recipients(db, c)}


@router.post("/campaigns/{campaign_id}/run")
def run(
    campaign_id: int, db: Session = Depends(get_db),
    _: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    c = db.get(Campaign, campaign_id)
    if c is None:
        raise HTTPException(404, "campaign not found")
    return camp.run_campaign(db, c, datetime.now())


@router.get("/campaigns/{campaign_id}/results")
def results(
    campaign_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    c = db.get(Campaign, campaign_id)
    if c is None:
        raise HTTPException(404, "campaign not found")
    return camp.ab_results(db, c)
