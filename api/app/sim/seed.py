"""Seed one lender + config + delinquency ladders + product configs + ~200 synthetic accounts
across borrowers (some multi-facility, to exercise borrower-level NPA stamping). §11 / Phase 2A."""

from __future__ import annotations

import random

from sqlalchemy import delete

from app.compliance.models import (
    AuditEntry,
    ConsentEntry,
    DataSubjectRequest,
    Grievance,
    PolicyConfig,
    Recording,
)
from app.compliance.rbac import seed_users
from app.connectors.models import (
    ConnectorCall,
    ConnectorConfig,
    Mandate,
    NachPresentation,
    SyncRun,
)
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.logging import configure_logging, get_logger
from app.engine import DelinquencyBucket
from app.engine.ladders import default_delinquency_ladder
from app.models import (
    Account,
    AccountStateDaily,
    AuditLog,
    Borrower,
    ComplianceConfigRow,
    Lender,
    ProductConfig,
    StrategyRung,
)
from app.services.ingestion import ingest_accounts

from .names import CITIES, FIRST_NAMES, LANGUAGES, LAST_NAMES

log = get_logger("seed")

LENDER_NAME = "Aarambh Finance"
N_BORROWERS = 170  # -> ~200 accounts after multi-facility expansion
PRODUCTS = ["personal_loan", "two_wheeler", "business_loan", "credit_card"]


def _phone(rng: random.Random) -> str:
    return "+91" + str(rng.choice([6, 7, 8, 9])) + "".join(str(rng.randint(0, 9)) for _ in range(9))


def _facility(
    rng: random.Random, acc_id: int, name: str, phone: str, region: str, lang: str
) -> dict:
    band = rng.random()
    if band < 0.34:
        dpd = rng.randint(0, 15)
    elif band < 0.58:
        dpd = rng.randint(16, 45)
    elif band < 0.80:
        dpd = rng.randint(46, 75)
    else:
        dpd = rng.randint(76, 130)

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
        "account_id": f"AC-{2026000 + acc_id}",
        "borrower_name": name,
        "phone_e164": phone,  # shared phone => same borrower
        "email": f"{name.split()[0].lower()}.{acc_id}@example.in",
        "language": lang,
        "region": region,
        "product": rng.choice(PRODUCTS),
        "vintage_months": rng.randint(2, 48),
        "dpd": dpd,
        "outstanding": outstanding,
        "consent_whatsapp": rng.random() < 0.78,
        "dnd": rng.random() < 0.12,
        "bounce_count": bounce,
        "flagged_willful": flagged_willful,
    }


def _synth_rows(rng: random.Random) -> list[dict]:
    rows: list[dict] = []
    acc_id = 0
    for _ in range(N_BORROWERS):
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        phone = _phone(rng)
        region = rng.choice(CITIES)
        lang = rng.choice(LANGUAGES)
        n_facilities = 2 if rng.random() < 0.18 else 1
        for _f in range(n_facilities):
            rows.append(_facility(rng, acc_id, name, phone, region, lang))
            acc_id += 1
    return rows


def _wipe_children(db, lender_id: int) -> None:
    """Wipe a lender's data but KEEP the Lender row so its id stays stable (the UI targets it)."""
    db.execute(delete(AuditLog).where(AuditLog.lender_id == lender_id))
    db.execute(delete(AccountStateDaily).where(AccountStateDaily.lender_id == lender_id))
    db.execute(delete(Account).where(Account.lender_id == lender_id))
    db.execute(delete(Borrower).where(Borrower.lender_id == lender_id))
    db.execute(delete(StrategyRung).where(StrategyRung.lender_id == lender_id))
    db.execute(delete(ProductConfig).where(ProductConfig.lender_id == lender_id))
    db.execute(delete(ComplianceConfigRow).where(ComplianceConfigRow.lender_id == lender_id))
    # Phase 2B compliance data (own schema).
    db.execute(delete(AuditEntry).where(AuditEntry.lender_id == lender_id))
    db.execute(delete(Grievance).where(Grievance.lender_id == lender_id))
    db.execute(delete(DataSubjectRequest).where(DataSubjectRequest.lender_id == lender_id))
    db.execute(delete(Recording).where(Recording.lender_id == lender_id))
    db.execute(delete(PolicyConfig).where(PolicyConfig.lender_id == lender_id))
    # consent is keyed by borrower; clear all for this lender's borrowers via subquery.
    borrower_ids = [b.id for b in db.query(Borrower).filter(Borrower.lender_id == lender_id).all()]
    if borrower_ids:
        db.execute(delete(ConsentEntry).where(ConsentEntry.borrower_id.in_(borrower_ids)))
    # Phase 2C connector data.
    db.execute(delete(NachPresentation).where(NachPresentation.lender_id == lender_id))
    db.execute(delete(Mandate).where(Mandate.lender_id == lender_id))
    db.execute(delete(ConnectorCall).where(ConnectorCall.lender_id == lender_id))
    db.execute(delete(ConnectorConfig).where(ConnectorConfig.lender_id == lender_id))
    db.execute(delete(SyncRun).where(SyncRun.lender_id == lender_id))
    db.commit()


def seed(reset: bool = True) -> int:
    rng = random.Random(settings.mock_seed)
    db = SessionLocal()
    try:
        lender = db.query(Lender).filter(Lender.name == LENDER_NAME).one_or_none()
        if lender and reset:
            _wipe_children(db, lender.id)
        if lender is None:
            lender = Lender(name=LENDER_NAME)
            db.add(lender)
            db.flush()
        db.add(ComplianceConfigRow(lender_id=lender.id))
        for bucket in DelinquencyBucket:
            for rung in default_delinquency_ladder(bucket):
                db.add(
                    StrategyRung(
                        lender_id=lender.id,
                        delinquency_bucket=bucket,
                        rung_index=rung.rung_index,
                        channel=rung.channel,
                        wait_hours=rung.wait_hours,
                    )
                )
        for product in PRODUCTS:
            db.add(ProductConfig(lender_id=lender.id, product=product))
        db.add(PolicyConfig(lender_id=lender.id))  # Phase 2B default policy
        db.commit()
        seed_users(db, lender.id)  # one demo user per role (RBAC)
        db.commit()

        rows = _synth_rows(rng)
        result = ingest_accounts(db, lender.id, rows)
        log.info("seed complete", extra={"extra_fields": {"lender_id": lender.id, **result}})
        print(
            f"Seeded lender {lender.id} '{LENDER_NAME}': {result['created']} accounts "
            f"across {N_BORROWERS} borrowers."
        )
        return lender.id
    finally:
        db.close()


if __name__ == "__main__":
    configure_logging()
    seed()
