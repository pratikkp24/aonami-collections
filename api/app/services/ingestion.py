"""Loan-book ingestion (§9 /accounts/ingest) — bulk upsert + risk-bucket assignment."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.engine import assign_bucket
from app.models import Account

from .audit import audit


def ingest_accounts(db: Session, lender_id: int, rows: list[dict]) -> dict:
    """Upsert accounts for a lender. Each row carries the raw loan fields; we assign the bucket.

    Returns counts of created / updated.
    """
    created = 0
    updated = 0

    for row in rows:
        account_id = str(row["account_id"])
        outstanding = Decimal(str(row.get("outstanding", 0)))
        dpd = int(row.get("dpd", 0))
        bounce_count = int(row.get("bounce_count", 0))
        bucket = assign_bucket(
            dpd=dpd,
            outstanding=outstanding,
            bounce_count=bounce_count,
            flagged_willful=bool(row.get("flagged_willful", False)),
        )

        account = db.get(Account, account_id)
        if account is None:
            account = Account(account_id=account_id, lender_id=lender_id)
            db.add(account)
            created += 1
        else:
            updated += 1

        account.lender_id = lender_id
        account.borrower_name = row["borrower_name"]
        account.phone_e164 = row["phone_e164"]
        account.email = row.get("email")
        account.language = row.get("language", "en")
        account.region = row.get("region", "")
        account.risk_bucket = bucket
        account.dpd = dpd
        account.outstanding = outstanding
        account.consent_whatsapp = bool(row.get("consent_whatsapp", True))
        account.dnd = bool(row.get("dnd", False))
        account.bounce_count = bounce_count
        # Fresh ingest -> eligible for the next cycle sweep.
        account.next_run_at = None

    audit(
        db,
        event="loan_book_ingested",
        lender_id=lender_id,
        detail={"created": created, "updated": updated, "total": len(rows)},
    )
    db.commit()
    return {"created": created, "updated": updated, "total": len(rows)}
