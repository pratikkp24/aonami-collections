"""Connectors API (§11) — signed webhook ingress + role-gated admin. Credentials are write-only:
they are encrypted on the way in and NEVER returned to the client or logged."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.compliance.enums import CAP_CONFIGURE_POLICY, CAP_VIEW_AUDIT
from app.compliance.rbac import Actor, require
from app.core.db import get_db
from app.models import Account, PaymentSource
from app.services.audit import audit
from app.services.payments import record_payment

from . import lms_service, nach_service
from .base import get_connector, list_connectors
from .canonical import CanonicalEventType
from .crypto import encrypt
from .models import (
    ConnectorCall,
    ConnectorConfig,
    ConnectorCredential,
    DlqItem,
    Mandate,
    NachPresentation,
    SyncRun,
    WebhookEvent,
)

router = APIRouter(prefix="/connectors", tags=["connectors"])

DEFAULT_WEBHOOK_SECRET = "sandbox-webhook-secret"


# --- Webhook ingress (external; signature-verified, idempotent) ------------------------
@router.post("/webhooks/{connector_type}/{vendor}")
async def webhook(
    connector_type: str, vendor: str, request: Request, db: Session = Depends(get_db)
) -> dict:
    raw = await request.body()
    signature = request.headers.get("X-Signature", "")
    conn = get_connector(connector_type, vendor)
    if conn is None:
        raise HTTPException(404, "unknown connector")

    secret = DEFAULT_WEBHOOK_SECRET  # sandbox; live resolves the per-lender webhook secret
    if not conn.verify_signature(raw, signature, secret):
        raise HTTPException(400, "invalid or missing signature")

    # Untrusted payload — parse defensively, never execute anything inside it.
    try:
        payload = json.loads(raw.decode() or "{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "malformed payload") from None
    event_id = str(payload.get("event_id", ""))
    if not event_id:
        raise HTTPException(400, "missing event_id")

    # Idempotency: dedupe by (vendor, event_id).
    existing = db.scalar(
        select(WebhookEvent).where(WebhookEvent.vendor == vendor, WebhookEvent.event_id == event_id)
    )
    if existing:
        return {"ok": True, "duplicate": True}

    db.add(
        WebhookEvent(
            vendor=vendor, event_id=event_id, signature_valid=True, processed=True, payload=payload
        )
    )

    event = conn.normalise(payload)
    now = datetime.now()
    handled = "ignored"
    if event.type == CanonicalEventType.payment_success and event.account_id and event.amount:
        account = db.get(Account, event.account_id)
        if account:
            record_payment(
                db, account, amount=Decimal(event.amount), source=PaymentSource.pay_link, now=now
            )
            handled = "payment_reconciled"
    db.commit()
    return {"ok": True, "handled": handled}


# --- Admin (role-gated) ----------------------------------------------------------------
@router.get("/{lender_id}")
def catalogue(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    configs = db.scalars(
        select(ConnectorConfig).where(ConnectorConfig.lender_id == lender_id)
    ).all()
    return {
        "available": list_connectors(),
        "configured": [
            {
                "id": c.id,
                "connector_type": c.connector_type,
                "vendor": c.vendor,
                "mode": c.mode,
                "enabled": c.enabled,
                "health": c.health,
                "has_credentials": db.scalar(
                    select(ConnectorCredential.id).where(
                        ConnectorCredential.connector_config_id == c.id
                    )
                )
                is not None,
            }
            for c in configs
        ],
    }


class ConfigBody(BaseModel):
    connector_type: str
    vendor: str
    mode: str = "sandbox"
    enabled: bool = True
    config: dict = {}


@router.post("/{lender_id}/config")
def upsert_config(
    lender_id: int,
    body: ConfigBody,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    cfg = db.scalar(
        select(ConnectorConfig).where(
            ConnectorConfig.lender_id == lender_id,
            ConnectorConfig.connector_type == body.connector_type,
            ConnectorConfig.vendor == body.vendor,
        )
    )
    if cfg is None:
        cfg = ConnectorConfig(
            lender_id=lender_id, connector_type=body.connector_type, vendor=body.vendor
        )
        db.add(cfg)
    cfg.mode = body.mode
    cfg.enabled = body.enabled
    cfg.config = body.config
    cfg.health = "ok"
    db.flush()
    audit(
        db,
        event="connector_configured",
        lender_id=lender_id,
        actor_id=actor.id,
        detail={"type": body.connector_type, "vendor": body.vendor, "mode": body.mode},
    )
    db.commit()
    return {"id": cfg.id}


class CredentialBody(BaseModel):
    secrets: dict  # write-only; encrypted at rest, never echoed back


@router.post("/{lender_id}/config/{config_id}/credentials")
def set_credentials(
    lender_id: int,
    config_id: int,
    body: CredentialBody,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    cfg = db.get(ConnectorConfig, config_id)
    if cfg is None or cfg.lender_id != lender_id:
        raise HTTPException(404, "connector config not found")
    db.add(ConnectorCredential(connector_config_id=config_id, ciphertext=encrypt(body.secrets)))
    audit(
        db,
        event="connector_credentials_set",
        lender_id=lender_id,
        actor_id=actor.id,
        detail={"config_id": config_id, "keys": sorted(body.secrets.keys())},
    )  # keys only, no values
    db.commit()
    return {"ok": True}  # secret is never returned


@router.get("/{lender_id}/mandates")
def mandates(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(select(Mandate).where(Mandate.lender_id == lender_id).limit(200)).all()
    return {
        "items": [
            {"id": m.id, "account_id": m.account_id, "umrn": m.umrn, "status": m.status}
            for m in rows
        ]
    }


@router.get("/{lender_id}/presentations")
def presentations(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(
        select(NachPresentation)
        .where(NachPresentation.lender_id == lender_id)
        .order_by(NachPresentation.id.desc())
        .limit(200)
    ).all()
    return {
        "items": [
            {
                "id": p.id,
                "account_id": p.account_id,
                "amount": str(p.amount),
                "present_date": str(p.present_date),
                "status": p.status,
                "return_code": p.return_code,
                "classification": p.classification,
                "attempt_no": p.attempt_no,
            }
            for p in rows
        ]
    }


@router.get("/{lender_id}/sync-runs")
def sync_runs(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(
        select(SyncRun).where(SyncRun.lender_id == lender_id).order_by(SyncRun.id.desc()).limit(50)
    ).all()
    return {
        "items": [
            {
                "id": s.id,
                "direction": s.direction,
                "kind": s.kind,
                "counts": s.counts,
                "status": s.status,
                "at": s.started_at,
            }
            for s in rows
        ]
    }


@router.get("/{lender_id}/dlq")
def dlq(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(select(DlqItem).order_by(DlqItem.id.desc()).limit(50)).all()
    return {
        "items": [
            {"id": d.id, "vendor": d.vendor, "kind": d.kind, "error": d.error, "retried": d.retried}
            for d in rows
        ]
    }


@router.get("/{lender_id}/webhook-events")
def webhook_events(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(select(WebhookEvent).order_by(WebhookEvent.id.desc()).limit(50)).all()
    return {
        "items": [
            {
                "id": w.id,
                "vendor": w.vendor,
                "event_id": w.event_id,
                "signature_valid": w.signature_valid,
                "at": w.received_at,
            }
            for w in rows
        ]
    }


@router.get("/{lender_id}/calls")
def calls(
    lender_id: int, db: Session = Depends(get_db), _: Actor = Depends(require(CAP_VIEW_AUDIT))
) -> dict:
    rows = db.scalars(
        select(ConnectorCall)
        .where(ConnectorCall.lender_id == lender_id)
        .order_by(ConnectorCall.id.desc())
        .limit(50)
    ).all()
    return {
        "items": [
            {
                "id": c.id,
                "vendor": c.vendor,
                "action": c.action,
                "status": c.status,
                "attempts": c.attempts,
            }
            for c in rows
        ]
    }


@router.post("/{lender_id}/nach/present/{account_id}")
def trigger_nach(
    lender_id: int,
    account_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(404, "account not found")
    now = datetime.now()
    nach_service.seed_return_codes(db)
    mandate = nach_service.ensure_mandate(db, account, now)
    nach_service.schedule_present(db, account, mandate, now.date(), attempt_no=1)
    db.commit()
    return nach_service.run_due_presentations(db, now, lender_id=lender_id)


@router.post("/{lender_id}/lms/sync")
def lms_sync(
    lender_id: int,
    direction: str = "pull",
    kind: str = "delta",
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(CAP_CONFIGURE_POLICY)),
) -> dict:
    return lms_service.run_sync(db, lender_id, direction=direction, kind=kind, now=datetime.now())
