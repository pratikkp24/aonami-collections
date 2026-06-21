"""Integration test — one account through a full journey via the decision cycle."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from app.engine.enums import Channel, Status
from app.models import Account, Attempt, DecisionRow, PaymentSource
from app.providers.base import SendResult
from app.services.cycle import run_cycle
from app.services.payments import record_payment


class _NoEngageProvider:
    """Deterministic: delivers but the borrower never responds — forces escalation."""

    _n = 0

    def send(self, account, message) -> SendResult:
        self._n += 1
        return SendResult(provider_ref=f"test-{self._n}", delivered=True, engaged=False)


def _setup_lender(client) -> int:
    return client.post("/lenders", json={"name": "Journey NBFC"}).json()["id"]


def test_full_journey_ingest_escalate_pay_terminal(client, db):
    lid = _setup_lender(client)
    client.post(
        f"/lenders/{lid}/accounts/ingest",
        json={
            "accounts": [
                {
                    "account_id": "J-1",
                    "borrower_name": "Vikram Rao",
                    "phone_e164": "+919800001111",
                    "dpd": 95,  # past legal threshold
                    "outstanding": 150000,
                }
            ]
        },
    )

    now = datetime(2026, 6, 1, 12, 0)
    provider = _NoEngageProvider()

    # First cycle: DPD >= legal threshold -> legal decision + attempt.
    run_cycle(db, provider, now, lender_id=lid)
    db.expire_all()
    acct = db.get(Account, "J-1")
    decisions = db.query(DecisionRow).filter(DecisionRow.account_id == "J-1").all()
    attempts = db.query(Attempt).filter(Attempt.account_id == "J-1").all()
    assert any(d.channel == Channel.legal for d in decisions)
    assert any(a.channel == Channel.legal for a in attempts)
    assert acct.status == Status.active

    # A payment lands and reconciles to paid.
    record_payment(db, acct, amount=Decimal("150000"), source=PaymentSource.upi, now=now)
    db.commit()
    db.expire_all()
    acct = db.get(Account, "J-1")
    assert acct.status == Status.paid
    assert acct.outstanding == Decimal("0.00")

    # Next cycle: terminal account is not swept -> no further attempts.
    before = db.query(Attempt).filter(Attempt.account_id == "J-1").count()
    run_cycle(db, provider, now + timedelta(days=11), lender_id=lid)
    after = db.query(Attempt).filter(Attempt.account_id == "J-1").count()
    assert after == before


def test_escalation_climbs_ladder(client, db):
    """A mid-bucket account with no response should climb whatsapp -> sms over time."""
    lid = _setup_lender(client)
    client.post(
        f"/lenders/{lid}/accounts/ingest",
        json={
            "accounts": [
                {
                    "account_id": "J-2",
                    "borrower_name": "Sneha Iyer",
                    "phone_e164": "+919800002222",
                    "dpd": 20,  # medium-ish, below agency threshold
                    "outstanding": 60000,
                }
            ]
        },
    )
    provider = _NoEngageProvider()
    start = datetime(2026, 6, 1, 10, 0)

    # Sweep every 6h for several days; ladder waits force escalation across rungs.
    now = start
    for _ in range(40):
        run_cycle(db, provider, now, lender_id=lid)
        now += timedelta(hours=6)

    db.expire_all()
    channels = {
        a.channel for a in db.query(Attempt).filter(Attempt.account_id == "J-2").all()
    }
    # Should have moved past the first rung.
    assert Channel.whatsapp in channels
    assert len(channels) >= 2
