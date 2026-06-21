"""Day-end classification tests (Phase 2A §8): idempotency, borrower worst-stamping, NPA cure."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.engine.enums import DelinquencyBucket, RiskBucket, Status
from app.models import Account, AccountStateDaily, Borrower, Lender
from app.services.dayend import run_day_end

AS_OF = date(2026, 6, 1)


def _lender(db) -> int:
    lender = Lender(name="DayEnd NBFC")
    db.add(lender)
    db.flush()
    return lender.id


def _borrower(db, lender_id: int) -> int:
    b = Borrower(lender_id=lender_id, name="Test Borrower", phone_e164="+919800000001")
    db.add(b)
    db.flush()
    return b.id


def _account(db, lender_id, borrower_id, acc_id, dpd, outstanding) -> Account:
    a = Account(
        account_id=acc_id,
        lender_id=lender_id,
        borrower_id=borrower_id,
        borrower_name="Test Borrower",
        phone_e164="+919800000001",
        risk_bucket=RiskBucket.medium,
        status=Status.active,
        outstanding=Decimal(outstanding),
        delinquency_since=(AS_OF - timedelta(days=dpd)) if dpd > 0 else None,
        opened_on=AS_OF - timedelta(days=600),
    )
    db.add(a)
    db.flush()
    return a


def test_day_end_idempotent(db):
    lid = _lender(db)
    bid = _borrower(db, lid)
    _account(db, lid, bid, "D-1", dpd=40, outstanding=50000)
    db.commit()

    run_day_end(db, AS_OF, lender_id=lid)
    db.expire_all()
    a1 = db.get(Account, "D-1")
    bucket_1, dpd_1 = a1.delinquency_bucket, a1.dpd
    snaps_1 = db.query(AccountStateDaily).filter(AccountStateDaily.account_id == "D-1").count()

    # Re-run the same date -> identical state, no duplicate snapshot rows.
    run_day_end(db, AS_OF, lender_id=lid)
    db.expire_all()
    a2 = db.get(Account, "D-1")
    snaps_2 = db.query(AccountStateDaily).filter(AccountStateDaily.account_id == "D-1").count()

    assert a2.delinquency_bucket == bucket_1 == DelinquencyBucket.sma_1
    assert a2.dpd == dpd_1 == 40
    assert snaps_1 == snaps_2 == 1


def test_borrower_worst_status_stamps_all_facilities(db):
    lid = _lender(db)
    bid = _borrower(db, lid)
    _account(db, lid, bid, "F-current", dpd=0, outstanding=10000)
    _account(db, lid, bid, "F-npa", dpd=120, outstanding=80000)  # past 90 -> NPA
    db.commit()

    run_day_end(db, AS_OF, lender_id=lid)
    db.expire_all()

    # Both facilities stamped with the borrower's worst (NPA), though their own buckets differ.
    assert db.get(Account, "F-current").facility_bucket == DelinquencyBucket.current
    assert db.get(Account, "F-npa").facility_bucket == DelinquencyBucket.npa
    assert db.get(Account, "F-current").delinquency_bucket == DelinquencyBucket.npa
    assert db.get(Account, "F-npa").delinquency_bucket == DelinquencyBucket.npa
    assert db.get(Borrower, bid).worst_bucket == DelinquencyBucket.npa


def test_npa_partial_payment_does_not_upgrade(db):
    lid = _lender(db)
    bid = _borrower(db, lid)
    a = _account(db, lid, bid, "N-1", dpd=120, outstanding=100000)
    db.commit()
    run_day_end(db, AS_OF, lender_id=lid)
    db.expire_all()
    assert db.get(Account, "N-1").facility_bucket == DelinquencyBucket.npa

    # Partial payment (outstanding still > 0): DPD even drops, but stays NPA.
    a = db.get(Account, "N-1")
    a.outstanding = Decimal("40000")
    a.delinquency_since = AS_OF - timedelta(days=20)  # DPD would map to SMA-0
    db.commit()
    run_day_end(db, AS_OF, lender_id=lid)
    db.expire_all()
    assert db.get(Account, "N-1").facility_bucket == DelinquencyBucket.npa

    # Full clearance upgrades to current.
    a = db.get(Account, "N-1")
    a.outstanding = Decimal("0")
    a.delinquency_since = None
    db.commit()
    run_day_end(db, AS_OF, lender_id=lid)
    db.expire_all()
    assert db.get(Account, "N-1").facility_bucket == DelinquencyBucket.current
