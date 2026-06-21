"""Decision-cycle worker (§8). APScheduler runs run_cycle on an interval against wall-clock now.

Run with: `python -m app.services.worker` (or `make worker`).
"""

from __future__ import annotations

from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.logging import configure_logging, get_logger
from app.providers import get_provider

log = get_logger("worker")


def tick() -> None:
    from app.services.cycle import run_cycle

    db = SessionLocal()
    try:
        run_cycle(db, get_provider(), datetime.now())
    except Exception:  # noqa: BLE001 — worker must survive a bad tick
        log.exception("cycle tick failed")
        db.rollback()
    finally:
        db.close()


def main() -> None:
    configure_logging()
    log.info(
        "worker starting",
        extra={"extra_fields": {"interval_min": settings.cycle_interval_minutes}},
    )
    scheduler = BlockingScheduler()
    scheduler.add_job(
        tick,
        "interval",
        minutes=settings.cycle_interval_minutes,
        next_run_time=datetime.now(),  # run once immediately
        id="decision_cycle",
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("worker stopped")


if __name__ == "__main__":
    main()
