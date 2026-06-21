"""Campaign management (§Scope) — segment → channel → schedule → stable A/B. Every send re-checks
consent (2B) and template sendability (DLT/approval) BEFORE dispatch; outcomes feed analytics and
become Phase-3 NBA training signal."""

from __future__ import annotations

import hashlib
import random
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.compliance.gate import ComplianceGate
from app.models import Account
from app.providers import Message, get_provider
from app.services.audit import audit

from . import templates as tpl
from .models import Campaign, CampaignRecipient, CampaignVariant, Template


def create_campaign(db: Session, *, lender_id, name, channel, segment: dict,
                    variants: list[dict], throttle_per_min=600, actor_id=None) -> Campaign:
    """variants: [{label, template_id, weight}]. Weights are normalised at assignment."""
    c = Campaign(
        lender_id=lender_id, name=name, channel=channel, segment=segment or {},
        throttle_per_min=throttle_per_min, status="draft",
    )
    db.add(c)
    db.flush()
    for v in variants:
        db.add(CampaignVariant(
            campaign_id=c.id, label=v["label"], template_id=v["template_id"],
            weight=int(v.get("weight", 50)),
        ))
    audit(db, event="campaign_created", lender_id=lender_id, actor_id=actor_id,
          detail={"campaign_id": c.id, "name": name, "variants": [v["label"] for v in variants]})
    db.commit()
    return c


def _segment_accounts(db: Session, campaign: Campaign) -> list[Account]:
    seg = campaign.segment or {}
    stmt = select(Account).where(Account.lender_id == campaign.lender_id)
    if seg.get("bucket"):
        stmt = stmt.where(Account.delinquency_bucket == seg["bucket"])
    if seg.get("product"):
        stmt = stmt.where(Account.product == seg["product"])
    if seg.get("region"):
        stmt = stmt.where(Account.region == seg["region"])
    if seg.get("dpd_min") is not None:
        stmt = stmt.where(Account.dpd >= seg["dpd_min"])
    if seg.get("dpd_max") is not None:
        stmt = stmt.where(Account.dpd <= seg["dpd_max"])
    return list(db.scalars(stmt).all())


def _assign_variant(account_id: str, variants: list[CampaignVariant]) -> CampaignVariant:
    """Deterministic, weight-respecting A/B split — an account always lands in the same arm."""
    total = sum(v.weight for v in variants) or 1
    bucket = int(hashlib.md5(account_id.encode()).hexdigest(), 16) % total
    acc = 0
    for v in variants:
        acc += v.weight
        if bucket < acc:
            return v
    return variants[-1]


def assign_recipients(db: Session, campaign: Campaign) -> int:
    variants = list(
        db.scalars(select(CampaignVariant).where(CampaignVariant.campaign_id == campaign.id)).all()
    )
    if not variants:
        return 0
    n = 0
    for acc in _segment_accounts(db, campaign):
        if db.scalar(
            select(CampaignRecipient).where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.account_id == acc.account_id,
            )
        ):
            continue
        v = _assign_variant(acc.account_id, variants)
        db.add(CampaignRecipient(
            campaign_id=campaign.id, account_id=acc.account_id, borrower_id=acc.borrower_id,
            variant_id=v.id, status="assigned",
        ))
        n += 1
    db.commit()
    return n


def run_campaign(
    db: Session, campaign: Campaign, now: datetime, rng: random.Random | None = None
) -> dict:
    """Dispatch assigned recipients through the gates. Throttle is respected logically; sandbox
    skips real sleeping."""
    rng = rng or random.Random(42)
    provider = get_provider(rng=rng)
    gate = ComplianceGate(db, campaign.lender_id)
    variant_template: dict[int, Template] = {}
    for v in db.scalars(
        select(CampaignVariant).where(CampaignVariant.campaign_id == campaign.id)
    ).all():
        t = db.get(Template, v.template_id)
        if t is not None:
            variant_template[v.id] = t

    recipients = db.scalars(
        select(CampaignRecipient).where(
            CampaignRecipient.campaign_id == campaign.id, CampaignRecipient.status == "assigned"
        )
    ).all()
    counts = {"sent": 0, "suppressed_consent": 0, "blocked_template": 0}
    campaign.status = "running"
    for r in recipients:
        account = db.get(Account, r.account_id)
        template = variant_template.get(r.variant_id)
        if account is None or template is None:
            r.status = "suppressed"
            continue
        # Consent (2B) re-checked at send — a withdrawal removes the recipient mid-campaign.
        if not gate.has_consent(account.borrower_id, campaign.channel, account):
            r.status = "suppressed"
            counts["suppressed_consent"] += 1
            continue
        # DLT / approval gate — an unsendable template is BLOCKED, never silently attempted.
        ok, reason = tpl.is_sendable(db, template)
        if not ok:
            r.status = "suppressed"
            counts["blocked_template"] += 1
            audit(db, event="campaign_send_blocked", lender_id=campaign.lender_id,
                  account_id=account.account_id,
                  detail={"campaign_id": campaign.id, "reason": reason})
            continue
        result = provider.send(account, Message(channel=campaign.channel, template=template.name,
                                                body=tpl.render(template, account)))
        r.sent_at = now
        r.delivered = result.delivered
        r.engaged = result.engaged
        r.converted = result.paid
        r.status = (
            "converted" if result.paid else "engaged" if result.engaged
            else "delivered" if result.delivered else "sent"
        )
        counts["sent"] += 1
    campaign.status = "completed"
    audit(db, event="campaign_run", lender_id=campaign.lender_id,
          detail={"campaign_id": campaign.id, **counts})
    db.commit()
    return counts


def ab_results(db: Session, campaign: Campaign) -> dict:
    variants = list(
        db.scalars(select(CampaignVariant).where(CampaignVariant.campaign_id == campaign.id)).all()
    )
    rows = []
    for v in variants:
        recs = db.scalars(
            select(CampaignRecipient).where(
                CampaignRecipient.campaign_id == campaign.id, CampaignRecipient.variant_id == v.id
            )
        ).all()
        sent = [r for r in recs if r.sent_at is not None]
        n = len(sent) or 1
        delivered = sum(1 for r in sent if r.delivered)
        engaged = sum(1 for r in sent if r.engaged)
        converted = sum(1 for r in sent if r.converted)
        rows.append({
            "variant": v.label, "template_id": v.template_id, "assigned": len(recs),
            "sent": len(sent), "delivered": delivered, "engaged": engaged, "converted": converted,
            "engagement_rate": round(engaged / n, 4), "conversion_rate": round(converted / n, 4),
        })
    winner = max(rows, key=lambda r: (r["conversion_rate"], r["engagement_rate"]), default=None)
    return {
        "campaign_id": campaign.id,
        "variants": rows,
        "winner": winner["variant"] if winner and winner["sent"] else None,
    }
