"""ComplianceGate matrix (Phase 2B §13). DB-backed; each test uses a distinct lender/borrower id
because the test DB persists across tests."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from app.compliance.enums import ConsentState, GateOutcome, GrievanceStatus
from app.compliance.gate import ComplianceGate
from app.compliance.models import ConsentEntry, Grievance, PolicyConfig
from app.engine.enums import Channel

NOON = datetime(2026, 6, 21, 12, 0)
EARLY = datetime(2026, 6, 21, 6, 0)


def _gate(db, lender_id, **policy) -> ComplianceGate:
    db.add(PolicyConfig(lender_id=lender_id, **policy))
    db.commit()
    return ComplianceGate(db, lender_id)


def _acc(consent_whatsapp=True, dnd=False, name="Rahul Sharma"):
    return SimpleNamespace(consent_whatsapp=consent_whatsapp, dnd=dnd, borrower_name=name)


def test_allow_whatsapp_with_consent(db):
    g = _gate(db, 101)
    r = g.evaluate(channel=Channel.whatsapp, borrower_id=101, now=NOON, account=_acc())
    assert r.outcome == GateOutcome.allow


def test_block_whatsapp_without_consent(db):
    g = _gate(db, 102)
    r = g.evaluate(
        channel=Channel.whatsapp, borrower_id=102, now=NOON, account=_acc(consent_whatsapp=False)
    )
    assert r.outcome == GateOutcome.block and r.code == "consent_absent"


def test_consent_withdrawal_blocks_immediately(db):
    db.add(
        ConsentEntry(
            borrower_id=103, channel=Channel.whatsapp, purpose="collections",
            state=ConsentState.withdrawn,
        )
    )
    g = _gate(db, 103)
    # account flag still True, but the ledger withdrawal is authoritative.
    r = g.evaluate(channel=Channel.whatsapp, borrower_id=103, now=NOON, account=_acc())
    assert r.outcome == GateOutcome.block and r.code == "consent_absent"


def test_dnd_blocks_sms(db):
    g = _gate(db, 104)
    r = g.evaluate(channel=Channel.sms, borrower_id=104, now=NOON, account=_acc(dnd=True))
    assert r.outcome == GateOutcome.block and r.code == "dnd"


def test_voice_outside_hours_defers(db):
    g = _gate(db, 105)
    r = g.evaluate(channel=Channel.agent_call, borrower_id=105, now=EARLY, account=_acc())
    assert r.outcome == GateOutcome.defer and r.code == "calling_window"
    assert r.deferred_until is not None


def test_frequency_cap_defers(db):
    g = _gate(db, 106, per_channel_daily_caps={"sms": 3})
    r = g.evaluate(
        channel=Channel.sms, borrower_id=106, now=NOON, account=_acc(), contacts_today=3
    )
    assert r.outcome == GateOutcome.defer and r.code == "frequency_cap"


def test_female_agent_rule_blocks_without_female_agent(db):
    g = _gate(db, 107, female_agent_rule=True)
    r = g.evaluate(
        channel=Channel.agent_call,
        borrower_id=107,
        now=NOON,
        account=_acc(name="Priya Sharma"),
        female_borrower=True,
        female_agent_available=False,
    )
    assert r.outcome == GateOutcome.block and r.code == "female_agent"


def test_third_party_blocked(db):
    g = _gate(db, 108)
    r = g.evaluate(
        channel=Channel.sms, borrower_id=108, now=NOON, account=_acc(), target_is_third_party=True
    )
    assert r.outcome == GateOutcome.block and r.code == "third_party"


def test_grievance_hold_blocks_agent_allows_digital(db):
    db.add(
        Grievance(
            borrower_id=109, lender_id=109, status=GrievanceStatus.open, hold_active=True
        )
    )
    g = _gate(db, 109)
    blocked = g.evaluate(channel=Channel.agency, borrower_id=109, now=NOON, account=_acc())
    assert blocked.outcome == GateOutcome.block and blocked.code == "grievance_hold"
    # Gentle digital is still allowed during a grievance hold.
    allowed = g.evaluate(channel=Channel.whatsapp, borrower_id=109, now=NOON, account=_acc())
    assert allowed.outcome == GateOutcome.allow


def test_quiet_date_blocks(db):
    g = _gate(db, 110, quiet_dates=["2026-06-21"])
    r = g.evaluate(channel=Channel.whatsapp, borrower_id=110, now=NOON, account=_acc())
    assert r.outcome == GateOutcome.block and r.code == "quiet_date"


def test_every_eval_is_audited(db):
    from app.compliance.models import AuditEntry

    g = _gate(db, 111)
    before = db.query(AuditEntry).filter(AuditEntry.lender_id == 111).count()
    g.evaluate(channel=Channel.whatsapp, borrower_id=111, now=NOON, account=_acc())
    db.commit()
    after = db.query(AuditEntry).filter(AuditEntry.lender_id == 111).count()
    assert after == before + 1
