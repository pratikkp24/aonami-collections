"""Analytics correctness on a hand-built snapshot fixture (Phase 2A §8)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.engine.enums import DelinquencyBucket, RiskBucket, Status
from app.models import Account, AccountStateDaily, Lender
from app.services import analytics

D1 = date(2026, 6, 1)
D2 = date(2026, 6, 2)
B = DelinquencyBucket


def _setup(db) -> int:
    lender = Lender(name="Analytics NBFC")
    db.add(lender)
    db.flush()
    lid = lender.id

    # Four accounts. D1 -> D2 movements:
    #   A1 current -> sma_0   (roll forward)
    #   A2 sma_0   -> sma_0   (stable)
    #   A3 sma_1   -> current (cure)
    #   A4 npa     -> npa     (stable)
    plan = {
        "A1": (B.current, B.sma_0, Decimal("10000")),
        "A2": (B.sma_0, B.sma_0, Decimal("20000")),
        "A3": (B.sma_1, B.current, Decimal("30000")),
        "A4": (B.npa, B.npa, Decimal("40000")),
    }
    for key, (b1, b2, val) in plan.items():
        acc_id = f"{lid}-{key}"  # unique per lender (test DB persists across tests)
        db.add(
            Account(
                account_id=acc_id,
                lender_id=lid,
                borrower_name="x",
                phone_e164="+910000000000",
                risk_bucket=RiskBucket.medium,
                status=Status.active,
                outstanding=val,
            )
        )
        for d, b in ((D1, b1), (D2, b2)):
            db.add(
                AccountStateDaily(
                    snapshot_date=d,
                    account_id=acc_id,
                    lender_id=lid,
                    product="personal_loan",
                    region="Mumbai",
                    delinquency_bucket=b,
                    dpd=0,
                    outstanding=val,
                    status=Status.active,
                    vintage_months=12,
                    is_contacted_today=False,
                    ptp_open=False,
                    paid_today=False,
                )
            )
    db.commit()
    return lid


def test_transition_matrix(db):
    lid = _setup(db)
    tm = analytics.transition_matrix(db, lid, D1, D2)
    labels = tm["labels"]
    m = tm["matrix"]
    idx = {lab: i for i, lab in enumerate(labels)}
    assert m[idx["current"]][idx["sma_0"]] == 1  # A1
    assert m[idx["sma_0"]][idx["sma_0"]] == 1  # A2
    assert m[idx["sma_1"]][idx["current"]] == 1  # A3
    assert m[idx["npa"]][idx["npa"]] == 1  # A4


def test_roll_and_cure_rates(db):
    lid = _setup(db)
    rr = analytics.roll_rates(db, lid, D1, D2)
    by = {r["bucket"]: r for r in rr["rows"]}
    assert by["current"]["roll_forward_pct"] == 1.0  # A1 rolled
    assert by["current"]["cure_pct"] == 0.0
    assert by["sma_0"]["roll_forward_pct"] == 0.0  # A2 stable
    assert by["sma_1"]["cure_pct"] == 1.0  # A3 cured
    assert by["npa"]["roll_forward_pct"] == 0.0


def test_npa_formation_and_gnpa(db):
    lid = _setup(db)
    nf = analytics.npa_formation(db, lid, D1, D2)
    # No new NPA crossings (A4 was already NPA at D1) -> formation 0.
    assert nf["npa_formation_rate"] == 0.0
    # GNPA at D2 = npa value / total = 40000 / 100000 = 0.40.
    assert nf["gnpa_ratio"] == 0.4
    assert nf["nnpa_ratio"] == 0.2  # 50% provision coverage


def test_cohorts(db):
    lid = _setup(db)
    co = analytics.cohorts(db, lid, D2)
    band = {r["vintage"]: r for r in co["rows"]}
    # All four accounts are vintage 12 -> in the 7-12 band; 3 of 4 delinquent at D2.
    assert band["7-12"]["accounts"] == 4
    assert band["7-12"]["delinquent_pct"] == 0.75


def test_analytics_endpoints_contract(client, db):
    lid = _setup(db)
    for path in [
        "roll-rates",
        "transition-matrix",
        "cure-rates",
        "npa-formation",
        "recovery-by-bucket",
        "operational",
        "cohorts",
    ]:
        r = client.get(f"/analytics/{lid}/{path}")
        assert r.status_code == 200, path
    assert client.get("/analytics/999999/roll-rates").status_code == 404
