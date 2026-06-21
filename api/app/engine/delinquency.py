"""RBI delinquency classification (Phase 2A) — pure, deterministic, no I/O.

Encodes the SMA/NPA regime and the crucial cure asymmetry: SMA buckets de-escalate as overdues
clear, but an NPA upgrades to standard ONLY on full clearance of all arrears — a partial payment
must never upgrade an NPA. All functions are total and unit-tested.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .enums import DelinquencyBucket, NpaClass


@dataclass(frozen=True)
class DelinquencyConfig:
    """Product-level thresholds. Default to the RBI 30/60/90 regime."""

    sma_0_max: int = 30  # 1..30 DPD
    sma_1_max: int = 60  # 31..60 DPD
    sma_2_max: int = 90  # 61..90 DPD; > sma_2_max -> NPA
    npa_doubtful_months: int = 12  # months-in-NPA before doubtful


def dpd_from(delinquency_since: date | None, as_of: date, outstanding: Decimal) -> int:
    """DPD measured from the oldest unpaid due date. Zero when nothing is overdue."""
    if delinquency_since is None or Decimal(outstanding) <= 0:
        return 0
    return max(0, (as_of - delinquency_since).days)


def bucket_for_dpd(dpd: int, config: DelinquencyConfig = DelinquencyConfig()) -> DelinquencyBucket:
    """Map a DPD count to a bucket by the standard boundaries (no stickiness)."""
    if dpd <= 0:
        return DelinquencyBucket.current
    if dpd <= config.sma_0_max:
        return DelinquencyBucket.sma_0
    if dpd <= config.sma_1_max:
        return DelinquencyBucket.sma_1
    if dpd <= config.sma_2_max:
        return DelinquencyBucket.sma_2
    return DelinquencyBucket.npa


def recompute_bucket(
    dpd: int,
    outstanding: Decimal,
    prior_bucket: DelinquencyBucket | None,
    config: DelinquencyConfig = DelinquencyConfig(),
) -> DelinquencyBucket:
    """Recompute a facility's own bucket honouring NPA stickiness.

    - Full clearance (outstanding <= 0) -> current, from any bucket.
    - written_off is terminal and sticky.
    - NPA stays NPA on any partial state; only full clearance upgrades it.
    - SMA / standard buckets follow DPD directly (de-escalate as overdues clear).
    """
    outstanding = Decimal(outstanding)

    if prior_bucket == DelinquencyBucket.written_off:
        return DelinquencyBucket.written_off

    if outstanding <= 0:
        return DelinquencyBucket.current

    if prior_bucket == DelinquencyBucket.npa:
        # Sticky: a partial payment or a DPD drop does NOT upgrade an NPA.
        return DelinquencyBucket.npa

    return bucket_for_dpd(dpd, config)


def npa_class_for(
    npa_since: date | None, as_of: date, config: DelinquencyConfig = DelinquencyConfig()
) -> NpaClass | None:
    """Sub-classify an NPA by time-in-NPA. None when not (yet) NPA."""
    if npa_since is None:
        return None
    months = (as_of.year - npa_since.year) * 12 + (as_of.month - npa_since.month)
    if months >= config.npa_doubtful_months:
        return NpaClass.doubtful
    return NpaClass.sub_standard


def worst_bucket(buckets: list[DelinquencyBucket]) -> DelinquencyBucket:
    """The worst (most severe) bucket — used to stamp every facility of a borrower."""
    from .enums import DELINQUENCY_SEVERITY

    if not buckets:
        return DelinquencyBucket.current
    return max(buckets, key=lambda b: DELINQUENCY_SEVERITY[b])
