"""Pure delinquency-classification tests (Phase 2A §8) — no DB."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.engine import (
    DelinquencyBucket,
    DelinquencyConfig,
    bucket_for_dpd,
    dpd_from,
    npa_class_for,
    recompute_bucket,
    worst_bucket,
)
from app.engine.enums import NpaClass

CFG = DelinquencyConfig()


class TestDpdBasis:
    def test_dpd_from_oldest_unpaid_due(self):
        assert dpd_from(date(2026, 5, 1), date(2026, 6, 1), Decimal("1000")) == 31

    def test_no_delinquency_since_is_zero(self):
        assert dpd_from(None, date(2026, 6, 1), Decimal("1000")) == 0

    def test_cleared_outstanding_is_zero(self):
        assert dpd_from(date(2026, 5, 1), date(2026, 6, 1), Decimal("0")) == 0


class TestBucketBoundaries:
    def test_current(self):
        assert bucket_for_dpd(0) == DelinquencyBucket.current

    def test_sma0_edges(self):
        assert bucket_for_dpd(1) == DelinquencyBucket.sma_0
        assert bucket_for_dpd(30) == DelinquencyBucket.sma_0

    def test_sma1_edges(self):
        assert bucket_for_dpd(31) == DelinquencyBucket.sma_1
        assert bucket_for_dpd(60) == DelinquencyBucket.sma_1

    def test_sma2_edges(self):
        assert bucket_for_dpd(61) == DelinquencyBucket.sma_2
        assert bucket_for_dpd(90) == DelinquencyBucket.sma_2

    def test_npa_above_90(self):
        assert bucket_for_dpd(91) == DelinquencyBucket.npa
        assert bucket_for_dpd(400) == DelinquencyBucket.npa


class TestCureAsymmetry:
    def test_npa_partial_payment_does_not_upgrade(self):
        # Was NPA, DPD even drops, but outstanding still > 0 -> stays NPA.
        b = recompute_bucket(
            dpd=40, outstanding=Decimal("5000"), prior_bucket=DelinquencyBucket.npa, config=CFG
        )
        assert b == DelinquencyBucket.npa

    def test_npa_full_clearance_upgrades_to_current(self):
        b = recompute_bucket(
            dpd=0, outstanding=Decimal("0"), prior_bucket=DelinquencyBucket.npa, config=CFG
        )
        assert b == DelinquencyBucket.current

    def test_sma_de_escalates_with_dpd(self):
        # Was SMA-2, partial cure dropped DPD into the SMA-1 band -> de-escalates.
        b = recompute_bucket(
            dpd=45, outstanding=Decimal("3000"), prior_bucket=DelinquencyBucket.sma_2, config=CFG
        )
        assert b == DelinquencyBucket.sma_1

    def test_sma_rolls_forward(self):
        b = recompute_bucket(
            dpd=65, outstanding=Decimal("3000"), prior_bucket=DelinquencyBucket.sma_1, config=CFG
        )
        assert b == DelinquencyBucket.sma_2

    def test_standard_full_payment_is_current(self):
        b = recompute_bucket(
            dpd=20, outstanding=Decimal("0"), prior_bucket=DelinquencyBucket.sma_0, config=CFG
        )
        assert b == DelinquencyBucket.current

    def test_written_off_is_sticky(self):
        b = recompute_bucket(
            dpd=200,
            outstanding=Decimal("9000"),
            prior_bucket=DelinquencyBucket.written_off,
            config=CFG,
        )
        assert b == DelinquencyBucket.written_off

    def test_fresh_account_no_prior(self):
        b = recompute_bucket(dpd=10, outstanding=Decimal("5000"), prior_bucket=None, config=CFG)
        assert b == DelinquencyBucket.sma_0


class TestNpaClass:
    def test_sub_standard_under_12_months(self):
        assert npa_class_for(date(2026, 1, 1), date(2026, 6, 1)) == NpaClass.sub_standard

    def test_doubtful_after_12_months(self):
        assert npa_class_for(date(2025, 1, 1), date(2026, 6, 1)) == NpaClass.doubtful

    def test_none_when_not_npa(self):
        assert npa_class_for(None, date(2026, 6, 1)) is None


class TestWorstStamping:
    def test_worst_picks_most_severe(self):
        buckets = [
            DelinquencyBucket.current,
            DelinquencyBucket.sma_1,
            DelinquencyBucket.npa,
            DelinquencyBucket.sma_0,
        ]
        assert worst_bucket(buckets) == DelinquencyBucket.npa

    def test_worst_all_current(self):
        assert worst_bucket([DelinquencyBucket.current]) == DelinquencyBucket.current

    def test_worst_empty(self):
        assert worst_bucket([]) == DelinquencyBucket.current
