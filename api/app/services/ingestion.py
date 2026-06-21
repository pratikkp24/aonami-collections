"""Loan-book ingestion (§9 /accounts/ingest) — bulk upsert, borrower linking, classification."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import DelinquencyConfig, assign_bucket, recompute_bucket
from app.models import Account, Borrower

from .audit import audit

_CFG = DelinquencyConfig()


def _find_or_create_borrower(db: Session, lender_id: int, row: dict) -> Borrower:
    """Group facilities into a borrower by an explicit borrower_ref (matched on name), else by
    phone number — so two facilities sharing a phone roll up to one borrower."""
    if row.get("borrower_ref"):
        query = select(Borrower).where(
            Borrower.lender_id == lender_id, Borrower.name == row["borrower_name"]
        )
    else:
        query = select(Borrower).where(
            Borrower.lender_id == lender_id, Borrower.phone_e164 == row["phone_e164"]
        )
    borrower = db.scalar(query)
    if borrower is None:
        borrower = Borrower(
            lender_id=lender_id,
            name=row["borrower_name"],
            phone_e164=row["phone_e164"],
            email=row.get("email"),
            region=row.get("region", ""),
        )
        db.add(borrower)
        db.flush()
    return borrower


def ingest_accounts(db: Session, lender_id: int, rows: list[dict]) -> dict:
    """Upsert accounts for a lender. Assigns the propensity risk bucket, links a borrower, and
    seeds the delinquency state (oldest-unpaid-due anchor + opening bucket)."""
    created = 0
    updated = 0
    today = date.today()

    for row in rows:
        account_id = str(row["account_id"])
        outstanding = Decimal(str(row.get("outstanding", 0)))
        dpd = int(row.get("dpd", 0))
        bounce_count = int(row.get("bounce_count", 0))
        risk = assign_bucket(
            dpd=dpd,
            outstanding=outstanding,
            bounce_count=bounce_count,
            flagged_willful=bool(row.get("flagged_willful", False)),
        )

        # Resolve the borrower first (this may flush) before the account is added half-built.
        borrower = _find_or_create_borrower(db, lender_id, row)

        account = db.get(Account, account_id)
        if account is None:
            account = Account(account_id=account_id, lender_id=lender_id)
            db.add(account)
            created += 1
        else:
            updated += 1

        account.lender_id = lender_id
        account.borrower_id = borrower.id
        account.borrower_name = row["borrower_name"]
        account.phone_e164 = row["phone_e164"]
        account.email = row.get("email")
        account.language = row.get("language", "en")
        account.region = row.get("region", "")
        account.product = row.get("product", "personal_loan")
        account.risk_bucket = risk
        account.dpd = dpd
        account.outstanding = outstanding
        account.consent_whatsapp = bool(row.get("consent_whatsapp", True))
        account.dnd = bool(row.get("dnd", False))
        account.bounce_count = bounce_count

        # Delinquency anchors. delinquency_since fixed at (today - dpd) so DPD grows naturally as
        # the (virtual) clock advances; opened_on from vintage.
        account.delinquency_since = (today - timedelta(days=dpd)) if dpd > 0 else None
        vintage = int(row.get("vintage_months", 12))
        account.opened_on = today - timedelta(days=vintage * 30)
        opening = recompute_bucket(dpd, outstanding, None, _CFG)
        account.facility_bucket = opening
        account.delinquency_bucket = opening
        account.next_run_at = None

    audit(
        db,
        event="loan_book_ingested",
        lender_id=lender_id,
        detail={"created": created, "updated": updated, "total": len(rows)},
    )
    db.commit()
    return {"created": created, "updated": updated, "total": len(rows)}
