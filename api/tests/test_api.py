"""API contract tests on the main endpoints (§9)."""

from __future__ import annotations


def _create_lender(client) -> int:
    r = client.post("/lenders", json={"name": "Test NBFC"})
    assert r.status_code == 201
    return r.json()["id"]


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_lender_lifecycle_and_strategy_seeded(client):
    lid = _create_lender(client)
    s = client.get(f"/strategy/{lid}").json()
    # Seeded ladders for all five buckets + default compliance.
    assert set(s["ladders"].keys()) >= {"self_cure", "low", "medium", "high", "willful"}
    assert s["compliance"]["dpd_legal_threshold"] == 90


def test_ingest_list_detail_mask_unmask(client):
    lid = _create_lender(client)
    payload = {
        "accounts": [
            {
                "account_id": "T-1",
                "borrower_name": "Rahul Sharma",
                "phone_e164": "+919876543210",
                "dpd": 12,
                "outstanding": 40000,
            }
        ]
    }
    r = client.post(f"/lenders/{lid}/accounts/ingest", json=payload)
    assert r.json()["created"] == 1

    lst = client.get(f"/accounts?lender_id={lid}").json()
    item = next(i for i in lst["items"] if i["account_id"] == "T-1")
    assert item["borrower_name"] == "Rah***"  # masked
    assert "****" in item["phone_e164"]
    assert item["risk_bucket"] == "low"

    detail = client.get("/accounts/T-1").json()
    assert detail["borrower_name"] == "Rah***"

    un = client.post("/accounts/T-1/unmask").json()
    assert un["borrower_name"] == "Rahul Sharma"
    assert un["phone_e164"] == "+919876543210"

    audit = client.get(f"/audit?lender_id={lid}&account_id=T-1").json()
    assert any(a["event"] == "pii_unmasked" for a in audit["items"])


def test_payment_reconciles_to_paid(client):
    lid = _create_lender(client)
    client.post(
        f"/lenders/{lid}/accounts/ingest",
        json={
            "accounts": [
                {
                    "account_id": "T-PAY",
                    "borrower_name": "Priya Patel",
                    "phone_e164": "+919812345678",
                    "dpd": 20,
                    "outstanding": 10000,
                }
            ]
        },
    )
    r = client.post("/accounts/T-PAY/payments", json={"amount": 10000, "source": "upi"})
    assert r.status_code == 200
    detail = client.get("/accounts/T-PAY").json()
    assert detail["status"] == "paid"
    assert float(detail["outstanding"]) == 0.0


def test_manual_action_requires_confirm(client):
    lid = _create_lender(client)
    client.post(
        f"/lenders/{lid}/accounts/ingest",
        json={
            "accounts": [
                {
                    "account_id": "T-ACT",
                    "borrower_name": "Amit Kumar",
                    "phone_e164": "+919800000000",
                    "dpd": 5,
                    "outstanding": 5000,
                }
            ]
        },
    )
    # Without confirm -> 400
    no_confirm = client.post("/accounts/T-ACT/actions", json={"action": "mark_settled"})
    assert no_confirm.status_code == 400
    # With confirm -> ok
    ok = client.post(
        "/accounts/T-ACT/actions", json={"action": "mark_settled", "confirm": True}
    )
    assert ok.json()["ok"] is True
    assert client.get("/accounts/T-ACT").json()["status"] == "settled"


def test_metrics_shape(client):
    lid = _create_lender(client)
    client.post(
        f"/lenders/{lid}/accounts/ingest",
        json={
            "accounts": [
                {
                    "account_id": "T-M1",
                    "borrower_name": "Neha Roy",
                    "phone_e164": "+919811111111",
                    "dpd": 95,
                    "outstanding": 200000,
                }
            ]
        },
    )
    m = client.get(f"/metrics/{lid}").json()
    assert m["accounts_total"] >= 1
    assert "dpd_bands" in m and "accounts_by_bucket" in m


def test_error_envelope_on_404(client):
    r = client.get("/accounts/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == 404
