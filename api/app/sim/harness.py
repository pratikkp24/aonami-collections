"""Time-accelerated simulation (§11 / Phase 2A §7).

Advances a virtual clock over N days. Each calendar day: the EOD job classifies DPD + buckets and
writes the `account_state_daily` snapshot; within the day, the decision cycle runs against the mock
provider. DPD grows naturally because the oldest-unpaid-due anchor (`delinquency_since`) is fixed
while the snapshot date advances — so accounts roll forward when unpaid and cure when they pay
(NPA only on full clearance). Produces realistic bucket movement for the analytics.
"""

from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.logging import configure_logging, get_logger
from app.engine.enums import DelinquencyBucket, Status
from app.models import Account, AccountStateDaily
from app.providers.mock import MockProvider
from app.services.cycle import CycleSummary, run_cycle
from app.services.dayend import run_day_end

log = get_logger("sim")

TICKS_PER_DAY = 4
TICK = timedelta(hours=24 // TICKS_PER_DAY)


def run_simulation(db: Session, days: int = 30) -> dict:
    rng = random.Random(settings.mock_seed)
    provider = MockProvider(rng=rng)

    end = datetime.now().replace(microsecond=0)
    start = end - timedelta(days=days)

    total = CycleSummary(now=start)
    ticks = 0
    now = start
    last_day = now.date()

    # Replay from a clean start: clear the ingest-time opening buckets so the first day-end
    # classifies non-stickily from each account's DPD as-of the simulation start. Accounts then
    # genuinely roll forward (and NPA stickiness develops naturally), producing real formation.
    db.execute(
        update(Account).values(
            facility_bucket=DelinquencyBucket.current,
            delinquency_bucket=DelinquencyBucket.current,
            npa_since=None,
            npa_class=None,
        )
    )
    db.commit()

    # Opening classification so the first day's cycles see correct buckets.
    run_day_end(db, last_day)

    while now <= end:
        if now.date() != last_day:
            # Snapshot the day that just completed (captures its end-of-day flags + classification).
            run_day_end(db, last_day)
            last_day = now.date()

        summary = run_cycle(db, provider, now)
        ticks += 1
        total.considered += summary.considered
        total.dispatched += summary.dispatched
        total.waited += summary.waited
        total.deferred_blocked += summary.deferred_blocked
        total.stopped += summary.stopped
        for k, v in summary.by_channel.items():
            total.bump_by(k, v)

        now += TICK

    run_day_end(db, last_day)  # final day snapshot

    snapshot = _snapshot(db)
    return {
        "days": days,
        "ticks": ticks,
        "summary": {
            "dispatched": total.dispatched,
            "waited": total.waited,
            "deferred_blocked": total.deferred_blocked,
            "stopped": total.stopped,
            "by_channel": total.by_channel,
            **snapshot,
        },
    }


def _snapshot(db: Session) -> dict:
    accounts = db.scalars(select(Account)).all()
    by_status: dict[str, int] = {}
    by_bucket: dict[str, int] = {}
    for a in accounts:
        by_status[a.status.value] = by_status.get(a.status.value, 0) + 1
        by_bucket[a.delinquency_bucket.value] = by_bucket.get(a.delinquency_bucket.value, 0) + 1
    snap_rows = db.scalar(select(AccountStateDaily).limit(1))
    return {
        "accounts_total": len(accounts),
        "by_status": by_status,
        "by_bucket": by_bucket,
        "resolved": by_status.get(Status.paid.value, 0) + by_status.get(Status.settled.value, 0),
        "has_snapshots": snap_rows is not None,
    }


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()

    db = SessionLocal()
    try:
        result = run_simulation(db, days=args.days)
    finally:
        db.close()

    s = result["summary"]
    print("\n=== Aonami Collections — simulation summary (Phase 2A) ===")
    print(f"Virtual days: {result['days']}  ·  ticks: {result['ticks']}")
    print(f"Accounts: {s['accounts_total']}  ·  resolved: {s['resolved']}")
    print(
        f"Dispatched: {s['dispatched']}  ·  waited: {s['waited']}  ·  "
        f"compliance-deferred: {s['deferred_blocked']}"
    )
    print("By delinquency bucket:", s["by_bucket"])
    print("By status:", s["by_status"])
    print("Snapshots written:", s["has_snapshots"])


if __name__ == "__main__":
    main()
