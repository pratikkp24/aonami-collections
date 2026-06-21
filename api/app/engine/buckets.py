"""Risk-bucket assignment (§6.A) — the rule-based MVP and the single ML seam.

When an ML scorer arrives, replace the body of `assign_bucket` (or branch on a feature flag);
the signature is the contract the rest of the system depends on.
"""

from __future__ import annotations

from decimal import Decimal

from .enums import RiskBucket

# Ticket-size bands (INR). Documented in DECISIONS.md.
SMALL_TICKET = Decimal("25000")
LARGE_TICKET = Decimal("200000")


def assign_bucket(
    *,
    dpd: int,
    outstanding: Decimal,
    bounce_count: int = 0,
    flagged_willful: bool = False,
) -> RiskBucket:
    """Assign a risk bucket from delinquency signals.

    Order of evaluation (first match wins):
      1. Explicitly flagged willful, or a large ticket showing repeated bounces while already
         delinquent (capacity-to-pay but non-paying) -> willful.
      2. Fresh + small + clean -> self_cure.
      3. DPD <= 15 -> low.
      4. DPD <= 45 -> medium.
      5. Otherwise -> high.
    """
    outstanding = Decimal(outstanding)

    if flagged_willful or (
        outstanding >= LARGE_TICKET and bounce_count >= 2 and dpd >= 30
    ):
        return RiskBucket.willful

    if dpd <= 7 and outstanding < SMALL_TICKET and bounce_count == 0:
        return RiskBucket.self_cure

    if dpd <= 15:
        return RiskBucket.low

    if dpd <= 45:
        return RiskBucket.medium

    return RiskBucket.high
