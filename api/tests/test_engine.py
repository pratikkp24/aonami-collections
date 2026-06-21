"""Engine unit tests (§12) — pure, fast, no DB. Cover every §6.C precedence branch and
every §6.D compliance-gate branch."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.engine import (
    Channel,
    ComplianceConfig,
    EngineAccount,
    EngineAttempt,
    RiskBucket,
    Status,
    assign_bucket,
    decide_next_action,
    default_ladder,
)

CFG = ComplianceConfig()  # defaults: 08:00-19:00, cap 3, agency 60, legal 90
NOON = datetime(2026, 6, 21, 12, 0)  # inside calling window


def acct(**kw) -> EngineAccount:
    base = dict(
        account_id="ACC-1",
        risk_bucket=RiskBucket.low,
        dpd=10,
        outstanding=Decimal("50000"),
        status=Status.active,
        consent_whatsapp=True,
        dnd=False,
        ptp_date=None,
        contacts_today=0,
        attempts=(),
    )
    base.update(kw)
    return EngineAccount(**base)


def ladder(bucket=RiskBucket.low):
    return default_ladder(bucket)


# ---------------------------------------------------------------------------------------
# §6.A — risk bucket assignment
# ---------------------------------------------------------------------------------------
class TestBuckets:
    def test_self_cure_fresh_small_clean(self):
        assert assign_bucket(dpd=3, outstanding=Decimal("9000")) == RiskBucket.self_cure

    def test_low(self):
        assert assign_bucket(dpd=12, outstanding=Decimal("50000")) == RiskBucket.low

    def test_medium(self):
        assert assign_bucket(dpd=40, outstanding=Decimal("80000")) == RiskBucket.medium

    def test_high(self):
        assert assign_bucket(dpd=70, outstanding=Decimal("80000")) == RiskBucket.high

    def test_willful_flagged(self):
        assert (
            assign_bucket(dpd=5, outstanding=Decimal("9000"), flagged_willful=True)
            == RiskBucket.willful
        )

    def test_willful_large_ticket_repeat_bounce(self):
        assert (
            assign_bucket(dpd=35, outstanding=Decimal("500000"), bounce_count=3)
            == RiskBucket.willful
        )

    def test_small_but_dirty_is_not_self_cure(self):
        # bounce -> not self_cure even if fresh + small
        assert assign_bucket(dpd=3, outstanding=Decimal("9000"), bounce_count=1) == RiskBucket.low


# ---------------------------------------------------------------------------------------
# §6.C — precedence
# ---------------------------------------------------------------------------------------
class TestPrecedence:
    def test_terminal_stops(self):
        d = decide_next_action(acct(status=Status.paid), NOON, CFG, ladder())
        assert d.channel == Channel.stop

    def test_settled_stops(self):
        d = decide_next_action(acct(status=Status.settled), NOON, CFG, ladder())
        assert d.channel == Channel.stop

    def test_ptp_holds_until_date(self):
        ptp = NOON + timedelta(days=3)
        d = decide_next_action(
            acct(status=Status.promise_to_pay, ptp_date=ptp), NOON, CFG, ladder()
        )
        assert d.channel == Channel.wait
        assert d.run_at == ptp

    def test_ptp_expired_resumes(self):
        ptp = NOON - timedelta(hours=1)
        d = decide_next_action(acct(ptp_date=ptp), NOON, CFG, ladder())
        # PTP in the past -> not held by rule 2; first touch instead
        assert d.channel == Channel.whatsapp

    def test_first_touch_picks_rung_zero(self):
        d = decide_next_action(acct(risk_bucket=RiskBucket.low), NOON, CFG, ladder())
        assert d.channel == Channel.whatsapp  # low rung 0
        assert d.rung_index == 0
        assert "rung 0" in d.reason

    def test_wait_inside_window(self):
        # whatsapp sent 10h ago, low rung0 wait is 48h -> still inside window
        a = acct(
            attempts=(EngineAttempt(Channel.whatsapp, NOON - timedelta(hours=10)),),
        )
        d = decide_next_action(a, NOON, CFG, ladder())
        assert d.channel == Channel.wait
        assert "Awaiting response" in d.reason

    def test_engaged_within_window_reason(self):
        a = acct(
            attempts=(EngineAttempt(Channel.whatsapp, NOON - timedelta(hours=10), engaged=True),),
        )
        d = decide_next_action(a, NOON, CFG, ladder())
        assert d.channel == Channel.wait
        assert "Engaged within window" in d.reason

    def test_escalates_after_window_closes(self):
        # whatsapp sent 50h ago (>48h low rung0) -> escalate to sms (rung 1)
        a = acct(
            attempts=(EngineAttempt(Channel.whatsapp, NOON - timedelta(hours=50)),),
        )
        d = decide_next_action(a, NOON, CFG, ladder())
        assert d.channel == Channel.sms
        assert d.rung_index == 1

    def test_promise_backoff_24h(self):
        a = acct(
            attempts=(
                EngineAttempt(Channel.whatsapp, NOON - timedelta(hours=2), promised=True),
            ),
        )
        d = decide_next_action(a, NOON, CFG, ladder())
        assert d.channel == Channel.wait
        assert "promised to pay" in d.reason.lower()
        assert d.run_at == NOON - timedelta(hours=2) + timedelta(hours=24)

    def test_promise_backoff_expires(self):
        # promised 30h ago, low rung0 window 48h still open -> rule 7 wait (not escalate)
        a = acct(
            attempts=(
                EngineAttempt(Channel.whatsapp, NOON - timedelta(hours=30), promised=True),
            ),
        )
        d = decide_next_action(a, NOON, CFG, ladder())
        assert d.channel == Channel.wait
        assert "Awaiting response" in d.reason or "Engaged" in d.reason

    def test_dpd_legal_override(self):
        d = decide_next_action(acct(dpd=95), NOON, CFG, ladder())
        assert d.channel == Channel.legal
        assert "legal threshold" in d.reason

    def test_legal_not_respammed(self):
        a = acct(dpd=95, attempts=(EngineAttempt(Channel.legal, NOON - timedelta(hours=1)),))
        d = decide_next_action(a, NOON, CFG, ladder())
        assert d.channel == Channel.wait

    def test_dpd_agency_override(self):
        d = decide_next_action(acct(dpd=65), NOON, CFG, ladder())
        assert d.channel == Channel.agency
        assert "agency threshold" in d.reason

    def test_agency_not_repeated_after_attempt(self):
        # dpd 65 but agency already attempted -> falls through to ladder logic, not agency again
        a = acct(
            dpd=65,
            attempts=(EngineAttempt(Channel.agency, NOON - timedelta(hours=200)),),
        )
        d = decide_next_action(a, NOON, CFG, ladder(RiskBucket.medium))
        assert d.channel != Channel.agency

    def test_ladder_exhaustion_to_agency_then_legal(self):
        # self_cure ladder = [whatsapp 72, sms 48]; after both windows closed -> agency
        a = acct(
            risk_bucket=RiskBucket.self_cure,
            dpd=20,
            attempts=(
                EngineAttempt(Channel.whatsapp, NOON - timedelta(hours=200)),
                EngineAttempt(Channel.sms, NOON - timedelta(hours=100)),
            ),
        )
        d = decide_next_action(a, NOON, CFG, ladder(RiskBucket.self_cure))
        assert d.channel == Channel.agency
        # now with an agency attempt already, exhausted again -> legal
        a2 = acct(
            risk_bucket=RiskBucket.self_cure,
            dpd=20,
            attempts=a.attempts + (EngineAttempt(Channel.agency, NOON - timedelta(hours=200)),),
        )
        d2 = decide_next_action(a2, NOON, CFG, ladder(RiskBucket.self_cure))
        assert d2.channel == Channel.legal


# ---------------------------------------------------------------------------------------
# §6.D — compliance gate
# ---------------------------------------------------------------------------------------
class TestComplianceGate:
    def test_whatsapp_without_consent_falls_back_to_sms(self):
        d = decide_next_action(acct(consent_whatsapp=False), NOON, CFG, ladder())
        assert d.channel == Channel.sms
        assert "fell back to SMS" in d.reason

    def test_dnd_blocks_sms_call_not_legal(self):
        # First touch on low is whatsapp; force a state where next action is a call.
        # Use high bucket where rung2 is agent_call after windows close.
        a = acct(
            risk_bucket=RiskBucket.high,
            dpd=30,
            dnd=True,
            attempts=(
                EngineAttempt(Channel.whatsapp, NOON - timedelta(hours=30)),
                EngineAttempt(Channel.sms, NOON - timedelta(hours=20)),
            ),
        )
        d = decide_next_action(a, NOON, CFG, ladder(RiskBucket.high))
        # next rung is agent_call -> blocked by DND
        assert d.channel == Channel.wait
        assert d.compliance_block == "dnd"

    def test_dnd_does_not_block_legal(self):
        d = decide_next_action(acct(dpd=95, dnd=True), NOON, CFG, ladder())
        assert d.channel == Channel.legal

    def test_call_outside_quiet_hours_defers(self):
        early = datetime(2026, 6, 21, 6, 0)  # before 08:00
        a = acct(
            risk_bucket=RiskBucket.high,
            dpd=30,
            attempts=(
                EngineAttempt(Channel.whatsapp, early - timedelta(hours=30)),
                EngineAttempt(Channel.sms, early - timedelta(hours=20)),
            ),
        )
        d = decide_next_action(a, early, CFG, ladder(RiskBucket.high))
        assert d.channel == Channel.wait
        assert d.compliance_block == "quiet_hours"
        assert d.run_at.hour == 8

    def test_call_after_hours_defers_to_tomorrow(self):
        late = datetime(2026, 6, 21, 21, 0)  # after 19:00
        a = acct(
            risk_bucket=RiskBucket.high,
            dpd=30,
            attempts=(
                EngineAttempt(Channel.whatsapp, late - timedelta(hours=30)),
                EngineAttempt(Channel.sms, late - timedelta(hours=20)),
            ),
        )
        d = decide_next_action(a, late, CFG, ladder(RiskBucket.high))
        assert d.compliance_block == "quiet_hours"
        assert d.run_at.day == 22 and d.run_at.hour == 8

    def test_daily_cap_holds(self):
        a = acct(contacts_today=3)  # cap is 3
        d = decide_next_action(a, NOON, CFG, ladder())
        assert d.channel == Channel.wait
        assert d.compliance_block == "daily_cap"

    def test_cap_does_not_block_legal(self):
        d = decide_next_action(acct(dpd=95, contacts_today=9), NOON, CFG, ladder())
        assert d.channel == Channel.legal


class TestDecisionShape:
    def test_every_decision_has_reason(self):
        for a in [
            acct(),
            acct(status=Status.paid),
            acct(dpd=95),
            acct(dpd=65),
            acct(contacts_today=3),
        ]:
            d = decide_next_action(a, NOON, CFG, ladder())
            assert d.reason and isinstance(d.reason, str)
            assert d.run_at is not None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
