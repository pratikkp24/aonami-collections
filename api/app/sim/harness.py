"""Time-accelerated simulation (§11 `make simulate`).

Advances a virtual clock over N days, running the decision cycle at each tick against the mock
provider. DPD ages daily for unresolved accounts so DPD-driven agency/legal jumps occur. Persists
everything so the dashboard visibly shows accounts climbing the ladder.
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
from app.engine.enums import TERMINAL_STATUSES, Status
from app.models import Account, DecisionRow
from app.providers.mock import MockProvider
from app.services.cycle import CycleSummary, run_cycle

log = get_logger("sim")

TICKS_PER_DAY = 4  # every 6 virtual hours
TICK = timedelta(hours=24 // TICKS_PER_DAY)


def _age_dpd(db: Session) -> None:
    """+1 DPD for every non-terminal account (one virtual day)."""
    db.execute(
        update(Account)
        .where(Account.status.notin_(list(TERMINAL_STATUSES)))
        .values(dpd=Account.dpd + 1)
    )


def run_simulation(db: Session, days: int = 30) -> dict:
    rng = random.Random(settings.mock_seed)
    provider = MockProvider(rng=rng)

    # End the virtual window at "now" so the dashboard shows fresh data.
    end = datetime.now().replace(microsecond=0)
    start = end - timedelta(days=days)

    total = CycleSummary(now=start)
    ticks = 0
    now = start
    last_day = now.date()

    while now <= end:
        if now.date() != last_day:
            _age_dpd(db)
            db.commit()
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

    # Final portfolio snapshot.
    snapshot = _snapshot(db)
    result = {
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
    return result


def _snapshot(db: Session) -> dict:
    accounts = db.scalars(select(Account)).all()
    by_status: dict[str, int] = {}
    for a in accounts:
        by_status[a.status.value] = by_status.get(a.status.value, 0) + 1
    legal = db.scalar(
        select(DecisionRow.account_id)
        .where(DecisionRow.channel == "legal")
        .limit(1)
    )
    return {
        "accounts_total": len(accounts),
        "by_status": by_status,
        "resolved": by_status.get(Status.paid.value, 0) + by_status.get(Status.settled.value, 0),
        "reached_legal": bool(legal),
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
    print("\n=== Aonami Collections — simulation summary ===")
    print(f"Virtual days: {result['days']}  ·  ticks: {result['ticks']}")
    print(f"Accounts: {s['accounts_total']}  ·  resolved: {s['resolved']}")
    print(f"Dispatched: {s['dispatched']}  ·  waited: {s['waited']}  ·  "
          f"compliance-deferred: {s['deferred_blocked']}  ·  stopped: {s['stopped']}")
    print("By channel:", s["by_channel"])
    print("By status:", s["by_status"])
    print(f"Reached legal: {s['reached_legal']}")


if __name__ == "__main__":
    main()
