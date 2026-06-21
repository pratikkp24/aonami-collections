"""Phase 2B compliance API + integration tests (§13)."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from app.compliance import audit
from app.compliance.gate import ComplianceGate
from app.compliance.models import AuditEntry
from app.engine.enums import Channel
from app.models import Account


def _bootstrap(client) -> tuple[int, dict]:
    lid = client.post("/lenders", json={"name": "Cmp NBFC"}).json()["id"]
    users = client.post(f"/compliance/users/seed/{lid}").json()["users"]
    return lid, users


def _h(uid: int) -> dict:
    return {"X-Actor-User": str(uid)}


def _ingest_one(client, lid, acc_id, phone="+919800000010") -> None:
    client.post(
        f"/lenders/{lid}/accounts/ingest",
        json={
            "accounts": [
                {
                    "account_id": acc_id,
                    "borrower_name": "Rahul Sharma",
                    "phone_e164": phone,
                    "dpd": 10,
                    "outstanding": 5000,
                }
            ]
        },
    )


def _borrower_id(db, acc_id) -> int:
    return db.scalar(select(Account).where(Account.account_id == acc_id)).borrower_id


def test_rbac_separation_of_duties(client):
    lid, users = _bootstrap(client)
    body = {"female_agent_rule": False}
    # A sender (telecaller) cannot modify policy.
    assert (
        client.put(
            f"/compliance/policy/{lid}", json=body, headers=_h(users["telecaller"])
        ).status_code
        == 403
    )
    # No actor -> denied.
    assert client.put(f"/compliance/policy/{lid}", json=body).status_code == 403
    # A compliance_officer can.
    assert (
        client.put(
            f"/compliance/policy/{lid}", json=body, headers=_h(users["compliance_officer"])
        ).status_code
        == 200
    )
    # And a telecaller cannot manage RBAC.
    assert (
        client.get(f"/compliance/users/{lid}", headers=_h(users["telecaller"])).status_code == 403
    )


def test_consent_withdrawal_blocks_channel_immediately(client, db):
    lid, users = _bootstrap(client)
    _ingest_one(client, lid, "CW-1")
    bid = _borrower_id(db, "CW-1")
    officer = users["compliance_officer"]

    # Capture WhatsApp consent -> gate allows.
    client.post(
        f"/compliance/consent/{bid}/capture",
        json={"channel": "whatsapp", "lender_id": lid},
        headers=_h(officer),
    )
    db.expire_all()
    gate = ComplianceGate(db, lid)
    assert gate.has_consent(bid, Channel.whatsapp) is True

    # Withdraw -> effective immediately.
    client.post(
        f"/compliance/consent/{bid}/withdraw",
        json={"channel": "whatsapp", "lender_id": lid},
        headers=_h(officer),
    )
    db.expire_all()
    gate = ComplianceGate(db, lid)
    assert gate.has_consent(bid, Channel.whatsapp) is False


def test_grievance_autohold_blocks_then_resolve_lifts(client, db):
    lid, users = _bootstrap(client)
    _ingest_one(client, lid, "GR-1", phone="+919800000011")
    bid = _borrower_id(db, "GR-1")
    officer = users["compliance_officer"]

    gid = client.post(
        "/compliance/grievances",
        json={"lender_id": lid, "borrower_id": bid},
        headers=_h(officer),
    ).json()["id"]

    db.expire_all()
    gate = ComplianceGate(db, lid)
    now = datetime(2026, 6, 21, 12, 0)
    blocked = gate.evaluate(channel=Channel.agency, borrower_id=bid, now=now)
    assert blocked.code == "grievance_hold"
    # Digital still allowed during the hold.
    assert gate.evaluate(
        channel=Channel.whatsapp,
        borrower_id=bid,
        now=now,
        account=type("A", (), {"consent_whatsapp": True})(),
    ).allowed

    # Resolve -> hold lifts.
    client.post(f"/compliance/grievances/{gid}/resolve", headers=_h(officer))
    db.expire_all()
    gate = ComplianceGate(db, lid)
    assert gate.evaluate(channel=Channel.agency, borrower_id=bid, now=now).allowed


def test_erasure_redacts_pii_and_chain_stays_valid(client, db):
    lid, users = _bootstrap(client)
    _ingest_one(client, lid, "ER-1", phone="+919800000012")
    bid = _borrower_id(db, "ER-1")

    r = client.post(
        f"/compliance/dpdp/{bid}/erasure",
        json={"lender_id": lid, "execute": True},
        headers=_h(users["compliance_officer"]),
    )
    assert r.json()["executed"] is True
    db.expire_all()
    acc = db.scalar(select(Account).where(Account.account_id == "ER-1"))
    assert acc.borrower_name == "[erased]" and acc.phone_e164 == "[erased]"
    # The audit chain remains intact (erasure recorded, audit rows never mutated).
    assert audit.verify(db, lid)["ok"] is True


def test_audit_chain_tamper_is_detected(client, db):
    lid, users = _bootstrap(client)
    # Generate a few entries.
    client.put(
        f"/compliance/policy/{lid}",
        json={"female_agent_rule": False},
        headers=_h(users["compliance_officer"]),
    )
    assert audit.verify(db, lid)["ok"] is True

    # Tamper: mutate an entry's detail.
    entry = db.scalar(select(AuditEntry).where(AuditEntry.lender_id == lid).order_by(AuditEntry.id))
    entry.detail = {"tampered": True}
    db.commit()
    result = audit.verify(db, lid)
    assert result["ok"] is False and result["broken_at"] == entry.id


def test_reports_render(client, db):
    lid, users = _bootstrap(client)
    _ingest_one(client, lid, "RP-1", phone="+919800000013")
    officer = users["compliance_officer"]
    frm = (datetime.now() - timedelta(days=40)).isoformat()
    to = (datetime.now() + timedelta(days=1)).isoformat()
    pack = client.get(
        f"/compliance/reports/{lid}/rbi-pack",
        params={"date_from": frm, "date_to": to},
        headers=_h(officer),
    )
    assert pack.status_code == 200 and "grievance_register" in pack.json()
    exc = client.get(
        f"/compliance/reports/{lid}/exception",
        params={"date_from": frm, "date_to": to},
        headers=_h(officer),
    )
    assert exc.status_code == 200 and "by_reason" in exc.json()
    # A telecaller cannot run reports.
    assert (
        client.get(
            f"/compliance/reports/{lid}/rbi-pack",
            params={"date_from": frm, "date_to": to},
            headers=_h(users["telecaller"]),
        ).status_code
        == 403
    )


def test_audit_verify_endpoint(client, db):
    lid, _ = _bootstrap(client)
    r = client.get(f"/audit/verify?lender_id={lid}")
    assert r.status_code == 200 and r.json()["ok"] is True
