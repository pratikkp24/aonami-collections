"""Phase 2F comms tests: DLT gate, approval, stable A/B split, consent suppression, metrics."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select

from app.comms import campaigns as camp
from app.comms import dlt
from app.comms import templates as tpl
from app.comms.models import CampaignRecipient
from app.compliance.enums import ConsentState
from app.compliance.models import ConsentEntry
from app.engine.enums import Channel
from app.models import Account, Lender


def _lender(db) -> int:
    li = Lender(name="Comms NBFC")
    db.add(li)
    db.flush()
    return li.id


def _approve(db, t):
    tpl.transition(db, t, "submitted")
    tpl.transition(db, t, "approved")
    tpl.transition(db, t, "active")
    db.flush()


def _wa_template(db, lid, key, name):
    """Create + approve a sendable WhatsApp template."""
    t = tpl.create_template(
        db, lender_id=lid, template_key=key, channel=Channel.whatsapp, name=name,
        body=f"{name} {{name}} {{amt}} {{link}}",
    )
    _approve(db, t)
    return t


def test_unregistered_sms_template_is_blocked_then_registered_passes(db):
    lid = _lender(db)
    t = tpl.create_template(
        db, lender_id=lid, template_key="sms-rem", channel=Channel.sms, name="SMS reminder",
        body="{name}, EMI {amt} overdue.", dlt_template_id="DLT-1001", dlt_header="AONAMI",
    )
    _approve(db, t)
    ok, reason = tpl.is_sendable(db, t)
    assert ok is False and "DLT" in reason  # registered status but not DLT-registered -> blocked

    dlt.register(db, lender_id=lid, kind="template", identifier="DLT-1001")
    dlt.register(db, lender_id=lid, kind="header", identifier="AONAMI")
    db.flush()
    ok, _ = tpl.is_sendable(db, t)
    assert ok is True


def test_whatsapp_needs_approval(db):
    lid = _lender(db)
    t = tpl.create_template(
        db, lender_id=lid, template_key="wa-rem", channel=Channel.whatsapp, name="WA reminder",
        body="Hi {name}, pay {amt}: {link}",
    )
    assert tpl.is_sendable(db, t)[0] is False  # draft
    _approve(db, t)
    assert tpl.is_sendable(db, t)[0] is True


def test_illegal_transition_rejected(db):
    lid = _lender(db)
    t = tpl.create_template(
        db, lender_id=lid, template_key="x", channel=Channel.whatsapp, name="x", body="x",
    )
    with pytest.raises(ValueError):
        tpl.transition(db, t, "active")  # draft -> active is illegal


def _seed_accounts(client, lid, n=12):
    rows = [
        {"account_id": f"CM-{i}", "borrower_name": f"User{i}", "phone_e164": f"+9198000000{i:02d}",
         "dpd": 20, "outstanding": 5000}
        for i in range(n)
    ]
    client.post(f"/lenders/{lid}/accounts/ingest", json={"accounts": rows})


def test_ab_split_is_stable_and_weighted(client, db):
    lid = client.post("/lenders", json={"name": "AB NBFC"}).json()["id"]
    _seed_accounts(client, lid, 30)
    ta = _wa_template(db, lid, "a", "A")
    tb = _wa_template(db, lid, "b", "B")
    db.commit()
    c = camp.create_campaign(
        db, lender_id=lid, name="AB", channel=Channel.whatsapp, segment={},
        variants=[{"label": "A", "template_id": ta.id, "weight": 50},
                  {"label": "B", "template_id": tb.id, "weight": 50}],
    )
    n1 = camp.assign_recipients(db, c)
    assign1 = {r.account_id: r.variant_id for r in db.scalars(
        select(CampaignRecipient).where(CampaignRecipient.campaign_id == c.id)).all()}
    # Re-running assignment is idempotent (no duplicates) and stable.
    camp.assign_recipients(db, c)
    assign2 = {r.account_id: r.variant_id for r in db.scalars(
        select(CampaignRecipient).where(CampaignRecipient.campaign_id == c.id)).all()}
    assert n1 == 30 and assign1 == assign2
    assert len(set(assign1.values())) == 2  # both arms used


def test_campaign_run_metrics_consent_suppression_and_winner(client, db):
    lid = client.post("/lenders", json={"name": "Run NBFC"}).json()["id"]
    _seed_accounts(client, lid, 16)
    ta = _wa_template(db, lid, "ra", "A")
    tb = _wa_template(db, lid, "rb", "B")
    db.commit()

    # Withdraw WhatsApp consent for one borrower -> they must drop out at send.
    acc0 = db.get(Account, "CM-0")
    db.add(ConsentEntry(borrower_id=acc0.borrower_id, channel=Channel.whatsapp,
                        purpose="collections", state=ConsentState.withdrawn))
    db.commit()

    c = camp.create_campaign(
        db, lender_id=lid, name="Run", channel=Channel.whatsapp, segment={},
        variants=[{"label": "A", "template_id": ta.id, "weight": 50},
                  {"label": "B", "template_id": tb.id, "weight": 50}],
    )
    camp.assign_recipients(db, c)
    counts = camp.run_campaign(db, c, datetime(2026, 6, 21, 12, 0))
    assert counts["sent"] >= 1
    assert counts["suppressed_consent"] >= 1  # the withdrawn borrower dropped out

    res = camp.ab_results(db, c)
    assert {r["variant"] for r in res["variants"]} == {"A", "B"}
    assert res["winner"] in {"A", "B"}
    # The suppressed recipient was never sent.
    sup = db.scalar(select(CampaignRecipient).where(
        CampaignRecipient.campaign_id == c.id, CampaignRecipient.account_id == "CM-0"))
    assert sup.status == "suppressed" and sup.sent_at is None
