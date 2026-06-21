"""Seed one lender + config + ladders + ~200 synthetic accounts (§11 `make seed`)."""

from __future__ import annotations

import random

from sqlalchemy import delete

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.logging import configure_logging, get_logger
from app.engine import RiskBucket
from app.engine.ladders import default_ladder
from app.models import (
    Account,
    AuditLog,
    ComplianceConfigRow,
    Lender,
    StrategyRung,
)
from app.services.ingestion import ingest_accounts

from .names import CITIES, FIRST_NAMES, LANGUAGES, LAST_NAMES

log = get_logger("seed")

LENDER_NAME = "Aarambh Finance"
N_ACCOUNTS = 200


def _phone(rng: random.Random) -> str:
    return "+91" + str(rng.choice([6, 7, 8, 9])) + "".join(str(rng.randint(0, 9)) for _ in range(9))


def _synth_account(rng: random.Random, i: int) -> dict:
    name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
    # Spread DPD across bands so we exercise self_cure..high + agency/legal thresholds.
    band = rng.random()
    if band < 0.30:
        dpd = rng.randint(1, 15)
    elif band < 0.55:
        dpd = rng.randint(16, 45)
    elif band < 0.78:
        dpd = rng.randint(46, 75)
    else:
        dpd = rng.randint(76, 120)

    # Ticket size: mostly small/medium, some large.
    roll = rng.random()
    if roll < 0.55:
        outstanding = rng.randint(5_000, 50_000)
    elif roll < 0.88:
        outstanding = rng.randint(50_000, 200_000)
    else:
        outstanding = rng.randint(200_000, 1_200_000)

    bounce = rng.choices([0, 1, 2, 3], weights=[60, 22, 12, 6])[0]
    flagged_willful = outstanding > 400_000 and bounce >= 2 and rng.random() < 0.5

    return {
        "account_id": f"AC-{2026000 + i}",
        "borrower_name": name,
        "phone_e164": _phone(rng),
        "email": f"{name.split()[0].lower()}.{i}@example.in",
        "language": rng.choice(LANGUAGES),
        "region": rng.choice(CITIES),
        "dpd": dpd,
        "outstanding": outstanding,
        "consent_whatsapp": rng.random() < 0.78,  # ~22% no consent -> SMS fallback
        "dnd": rng.random() < 0.12,  # ~12% DND
        "bounce_count": bounce,
        "flagged_willful": flagged_willful,
    }


def seed(reset: bool = True) -> int:
    rng = random.Random(settings.mock_seed)
    db = SessionLocal()
    try:
        lender = db.query(Lender).filter(Lender.name == LENDER_NAME).one_or_none()
        if lender and reset:
            # Wipe this lender's data for a clean re-seed. Accounts cascade to
            # attempts/decisions/payments via DB ON DELETE CASCADE; audit has no FK.
            db.execute(delete(AuditLog).where(AuditLog.lender_id == lender.id))
            db.execute(delete(Account).where(Account.lender_id == lender.id))
            db.execute(delete(StrategyRung).where(StrategyRung.lender_id == lender.id))
            db.execute(
                delete(ComplianceConfigRow).where(ComplianceConfigRow.lender_id == lender.id)
            )
            db.execute(delete(Lender).where(Lender.id == lender.id))
            db.commit()

        lender = Lender(name=LENDER_NAME)
        db.add(lender)
        db.flush()
        db.add(ComplianceConfigRow(lender_id=lender.id))
        for bucket in RiskBucket:
            for rung in default_ladder(bucket):
                db.add(
                    StrategyRung(
                        lender_id=lender.id,
                        risk_bucket=bucket,
                        rung_index=rung.rung_index,
                        channel=rung.channel,
                        wait_hours=rung.wait_hours,
                    )
                )
        db.commit()

        rows = [_synth_account(rng, i) for i in range(N_ACCOUNTS)]
        result = ingest_accounts(db, lender.id, rows)
        log.info(
            "seed complete",
            extra={"extra_fields": {"lender_id": lender.id, **result}},
        )
        print(
            f"Seeded lender {lender.id} '{LENDER_NAME}' with {result['created']} accounts."
        )
        return lender.id
    finally:
        db.close()


if __name__ == "__main__":
    configure_logging()
    seed()
