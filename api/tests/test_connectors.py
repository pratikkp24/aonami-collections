"""Connector framework + NACH tests (Phase 2C §13)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.connectors import gateway, nach_service
from app.connectors.base import RetryableError, TerminalError, verify_hmac_signature
from app.connectors.models import ConnectorCall, DlqItem, NachPresentation
from app.engine.enums import Status
from app.models import Account, Lender

NOW = datetime(2026, 6, 1, 12, 0)


# --- fixtures helpers ------------------------------------------------------------------
class _OkConnector:
    connector_type = "test"
    vendor = "okvendor"
    calls = 0

    def capabilities(self):
        return ["x"]

    def execute(self, action, payload, *, sandbox, creds):
        type(self).calls += 1
        return {"ok": True, "n": type(self).calls}

    def normalise(self, payload):
        raise NotImplementedError


class _FlakyConnector:
    connector_type = "test"
    vendor = "flaky"

    def capabilities(self):
        return ["x"]

    def execute(self, action, payload, *, sandbox, creds):
        raise RetryableError("temporary")

    def normalise(self, payload):
        raise NotImplementedError


def _lender(db) -> int:
    li = Lender(name="Conn NBFC")
    db.add(li)
    db.flush()
    return li.id


def _account(db, lid, acc_id, outstanding=10000, dpd=40) -> Account:
    from app.engine.enums import RiskBucket

    a = Account(
        account_id=acc_id,
        lender_id=lid,
        borrower_name="x",
        phone_e164="+910000000000",
        risk_bucket=RiskBucket.medium,
        status=Status.active,
        outstanding=Decimal(outstanding),
        delinquency_since=date(2026, 5, 1),
    )
    db.add(a)
    db.flush()
    return a


# --- gateway ---------------------------------------------------------------------------
def test_gateway_idempotency_returns_cached(db):
    lid = _lender(db)
    conn = _OkConnector()
    _OkConnector.calls = 0
    r1 = gateway.call(
        db, connector=conn, action="a", payload={"x": 1}, idempotency_key=f"k-{lid}", lender_id=lid
    )
    r2 = gateway.call(
        db, connector=conn, action="a", payload={"x": 1}, idempotency_key=f"k-{lid}", lender_id=lid
    )
    db.commit()
    assert r1 == r2
    assert _OkConnector.calls == 1  # second call served from cache, connector not re-invoked


def test_gateway_retry_then_dead_letter(db):
    lid = _lender(db)
    gateway.reset_circuit("flaky")
    conn = _FlakyConnector()
    with pytest.raises(TerminalError):
        gateway.call(
            db,
            connector=conn,
            action="a",
            payload={"y": 1},
            idempotency_key=f"dlq-{lid}",
            lender_id=lid,
            max_attempts=3,
        )
    db.commit()
    rec = db.scalar(select(ConnectorCall).where(ConnectorCall.idempotency_key == f"dlq-{lid}"))
    assert rec.status == "dead" and rec.attempts == 3
    assert db.scalar(select(DlqItem).where(DlqItem.vendor == "flaky")) is not None


def test_gateway_circuit_breaker_opens(db):
    import contextlib

    gateway.reset_circuit("flaky")
    conn = _FlakyConnector()
    for i in range(6):
        with contextlib.suppress(TerminalError):
            gateway.call(
                db,
                connector=conn,
                action="a",
                payload={},
                idempotency_key=f"cb-{i}",
                max_attempts=1,
            )
    assert gateway.circuit_open("flaky") is True
    gateway.reset_circuit("flaky")


def test_webhook_signature_verification():
    raw = b'{"event":"x"}'
    import hashlib
    import hmac

    secret = "shh"
    good = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    assert verify_hmac_signature(raw, good, secret) is True
    assert verify_hmac_signature(raw, "deadbeef", secret) is False


# --- NACH: the bounce -> re-present -> cure centerpiece --------------------------------
def test_nach_return_code_classification(db):
    nach_service.seed_return_codes(db)
    db.commit()
    assert nach_service.classify(db, "INSUFFICIENT_FUNDS") == "retriable"
    assert nach_service.classify(db, "ACCOUNT_CLOSED") == "terminal"
    assert nach_service.classify(db, "UNKNOWN_CODE") == "retriable"  # conservative default
    assert nach_service.classify(db, None) == "terminal"


def test_nach_bounce_then_represent_then_cure(db):
    nach_service.seed_return_codes(db)
    lid = _lender(db)
    acc = _account(db, lid, "NACH-1", outstanding=10000)
    mandate = nach_service.ensure_mandate(db, acc, NOW)
    nach_service.schedule_present(db, acc, mandate, NOW.date(), attempt_no=1)
    db.commit()

    # Day 1: first presentation bounces (insufficient funds) -> reschedules attempt 2.
    c1 = nach_service.run_due_presentations(db, NOW, lender_id=lid)
    assert c1["returned"] == 1 and c1["rescheduled"] == 1
    p1 = db.scalar(
        select(NachPresentation).where(
            NachPresentation.account_id == "NACH-1", NachPresentation.attempt_no == 1
        )
    )
    assert p1.status == "returned" and p1.classification == "retriable"

    # Day 6: the re-presentation on the salary-cycle date SUCCEEDS -> cures the account.
    later = NOW + timedelta(days=6)
    c2 = nach_service.run_due_presentations(db, later, lender_id=lid)
    assert c2["success"] == 1
    db.expire_all()
    acc = db.get(Account, "NACH-1")
    assert acc.status == Status.paid and acc.outstanding == Decimal("0.00")


def test_nach_terminal_code_does_not_represent(db, monkeypatch):
    nach_service.seed_return_codes(db)
    lid = _lender(db)
    acc = _account(db, lid, "NACH-T", outstanding=5000)
    mandate = nach_service.ensure_mandate(db, acc, NOW)
    p = nach_service.schedule_present(db, acc, mandate, NOW.date(), attempt_no=1)
    db.commit()

    # Force a terminal return code from the adapter.
    from app.connectors import adapters

    def _terminal(self, action, payload, *, sandbox, creds):
        return {"provider_ref": "x", "status": "returned", "return_code": "ACCOUNT_CLOSED"}

    monkeypatch.setattr(adapters.NachAdapter, "execute", _terminal)
    nach_service.attempt_presentation(db, p, NOW)
    db.commit()
    assert p.classification == "terminal"
    # No re-presentation scheduled.
    scheduled = db.scalars(
        select(NachPresentation).where(
            NachPresentation.account_id == "NACH-T", NachPresentation.status == "scheduled"
        )
    ).all()
    assert scheduled == []


# --- LMS source-of-truth precedence ----------------------------------------------------
def test_lms_stale_push_does_not_overwrite_balance(db):
    from app.connectors.lms_service import apply_loan_update

    acc = type("A", (), {"outstanding": Decimal("5000")})()
    # Newer local record -> stale LMS push is rejected.
    applied = apply_loan_update(
        acc,
        lms_outstanding=Decimal("9999"),
        lms_updated_at=NOW - timedelta(hours=2),
        local_updated_at=NOW,
    )
    assert applied is False and acc.outstanding == Decimal("5000")
    # Fresh LMS push (authoritative for balances) is applied.
    applied = apply_loan_update(
        acc,
        lms_outstanding=Decimal("4000"),
        lms_updated_at=NOW,
        local_updated_at=NOW - timedelta(hours=2),
    )
    assert applied is True and acc.outstanding == Decimal("4000")


# --- webhook ingress (signature + idempotency + pay-link reconcile) --------------------
def _sign(raw: bytes) -> str:
    import hashlib
    import hmac

    return hmac.new(b"sandbox-webhook-secret", raw, hashlib.sha256).hexdigest()


def _seed_lender_account(client):
    lid = client.post("/lenders", json={"name": "Hook NBFC"}).json()["id"]
    client.post(
        f"/lenders/{lid}/accounts/ingest",
        json={
            "accounts": [
                {
                    "account_id": "HK-1",
                    "borrower_name": "x",
                    "phone_e164": "+919800000099",
                    "dpd": 20,
                    "outstanding": 8000,
                }
            ]
        },
    )
    return lid


def test_webhook_signature_idempotency_and_reconcile(client, db):
    _seed_lender_account(client)
    body = json.dumps(
        {
            "event_id": "evt-1",
            "status": "paid",
            "account_id": "HK-1",
            "amount": "8000",
            "reference": "pl-9",
        }
    ).encode()

    # Bad signature rejected.
    assert (
        client.post(
            "/connectors/webhooks/payment/razorpay", content=body, headers={"X-Signature": "bad"}
        ).status_code
        == 400
    )

    # Valid signature -> reconciles the payment.
    ok = client.post(
        "/connectors/webhooks/payment/razorpay", content=body, headers={"X-Signature": _sign(body)}
    )
    assert ok.json()["handled"] == "payment_reconciled"
    db.expire_all()
    assert db.get(Account, "HK-1").status == Status.paid

    # Duplicate event id -> idempotent, no double processing.
    dup = client.post(
        "/connectors/webhooks/payment/razorpay", content=body, headers={"X-Signature": _sign(body)}
    )
    assert dup.json()["duplicate"] is True


def test_credentials_are_write_only(client, db):
    lid = client.post("/lenders", json={"name": "Cred NBFC"}).json()["id"]
    users = client.post(f"/compliance/users/seed/{lid}").json()["users"]
    h = {"X-Actor-User": str(users["admin"])}
    cfg = client.post(
        f"/connectors/{lid}/config",
        json={"connector_type": "nach", "vendor": "razorpay", "mode": "live"},
        headers=h,
    ).json()["id"]
    client.post(
        f"/connectors/{lid}/config/{cfg}/credentials",
        json={"secrets": {"api_key": "SECRET123"}},
        headers=h,
    )
    cat = client.get(f"/connectors/{lid}", headers=h).json()
    blob = json.dumps(cat)
    assert "SECRET123" not in blob  # secret never returned
    assert any(c["has_credentials"] for c in cat["configured"])
