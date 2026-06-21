"""Template lifecycle + the sendability gate (§Scope). SMS is sendable only against a DLT-registered
template id + header; WhatsApp needs Meta approval; both need an approved/active template status."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.engine.enums import Channel
from app.services.audit import audit

from . import dlt
from .models import Template

# allowed status transitions (approval workflow)
_TRANSITIONS = {
    "draft": {"submitted"},
    "submitted": {"approved", "rejected"},
    "approved": {"active", "paused"},
    "active": {"paused"},
    "paused": {"active"},
    "rejected": {"draft"},
}


def create_template(db: Session, *, lender_id, template_key, channel: Channel, language="en",
                    bucket=None, purpose="collections", name, body, variables=None,
                    category="service_implicit", dlt_template_id=None, dlt_header=None,
                    actor_id=None) -> Template:
    # New version supersedes any current one for this key.
    db.execute(
        update(Template).where(Template.template_key == template_key).values(is_current=False)
    )
    last = db.scalar(
        select(Template.version).where(Template.template_key == template_key)
        .order_by(Template.version.desc()).limit(1)
    )
    t = Template(
        lender_id=lender_id, template_key=template_key, version=(last or 0) + 1, is_current=True,
        channel=channel, language=language, bucket=bucket, purpose=purpose, name=name, body=body,
        variables=variables or [], status="draft", category=category,
        dlt_template_id=dlt_template_id, dlt_header=dlt_header,
    )
    db.add(t)
    db.flush()
    audit(db, event="template_created", lender_id=lender_id, actor_id=actor_id,
          detail={"key": template_key, "version": t.version, "channel": channel.value})
    return t


def transition(db: Session, template: Template, to: str, actor_id=None) -> Template:
    if to not in _TRANSITIONS.get(template.status, set()):
        raise ValueError(f"illegal template transition {template.status} -> {to}")
    frm = template.status
    template.status = to
    audit(db, event="template_status_changed", lender_id=template.lender_id, actor_id=actor_id,
          detail={"key": template.template_key, "from": frm, "to": to})
    db.flush()
    return template


def is_sendable(db: Session, template: Template) -> tuple[bool, str]:
    """The gate connectors honour: an unsendable template is BLOCKED at send (not warned)."""
    if template.status not in ("approved", "active"):
        return False, f"template not approved (status={template.status})"
    if template.channel == Channel.sms:
        if not dlt.is_registered(db, template.lender_id, "template", template.dlt_template_id):
            return False, "SMS template not DLT-registered — would not deliver"
        if not dlt.is_registered(db, template.lender_id, "header", template.dlt_header):
            return False, "SMS sender header not DLT-registered"
        return True, "ok"
    if template.channel == Channel.whatsapp:
        # Meta approval is encoded in the template status (approved/active) for the MVP.
        return True, "ok"
    return True, "ok"


def render(template: Template, account) -> str:
    first = (account.borrower_name or "").split(" ")[0] if account else ""
    return template.body.format(
        name=first,
        amt=f"₹{Decimal(account.outstanding or 0):,.0f}" if account else "",
        dpd=getattr(account, "dpd", "") if account else "",
        link="https://pay.aonami.example/abc",
    )
