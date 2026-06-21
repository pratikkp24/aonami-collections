"""Vendor adapters (§4-8). Each ships a SANDBOX implementation so the system runs keyless; the
`live` branch reads resolved credentials and is left as a clearly-marked TODO per vendor.

Untrusted-input rule: `normalise()` validates + maps raw webhook payloads to canonical events and
never executes anything encoded in them.
"""

from __future__ import annotations

from decimal import Decimal

from .base import RetryableError, TerminalError, register, verify_hmac_signature
from .canonical import CanonicalEvent, CanonicalEventType


def _ref(prefix: str, payload: dict) -> str:
    return f"{prefix}-{abs(hash(str(sorted(payload.items())))) % 10_000_000:07d}"


# --- Telephony (Exotel default; Ozonetel/Knowlarity/Tata alternates) -------------------
class TelephonyAdapter:
    connector_type = "telephony"
    vendor = "exotel"

    def capabilities(self) -> list[str]:
        return ["click_to_call", "ivr", "number_masking", "call_recording"]

    def execute(self, action: str, payload: dict, *, sandbox: bool, creds: dict | None) -> dict:
        if not sandbox:
            raise NotImplementedError(
                "TODO: live Exotel — place call via virtual exophone (number masking), "
                "enable recording, return call SID. Alternates: Ozonetel/Knowlarity/Tata Tele."
            )
        # Sandbox: simulate a connected call with a recording reference + masked exophone.
        call_id = _ref("call", payload)
        return {
            "call_id": call_id,
            "disposition": "connected",
            "talk_time_s": 92,
            "recording_ref": f"s3://recordings/{call_id}.mp3",
            "exophone": "+918047100000",  # virtual number — agents never see the borrower's
        }

    def normalise(self, payload: dict) -> CanonicalEvent:
        mapping = {
            "connected": CanonicalEventType.connected,
            "no-answer": CanonicalEventType.no_answer,
            "busy": CanonicalEventType.busy,
            "rnr": CanonicalEventType.rnr,
        }
        return CanonicalEvent(
            type=mapping.get(str(payload.get("disposition")), CanonicalEventType.rnr),
            account_id=str(payload.get("account_id")) if payload.get("account_id") else None,
            reference=str(payload.get("call_id", "")),
            detail={
                "talk_time_s": payload.get("talk_time_s"),
                "recording_ref": payload.get("recording_ref"),
            },
        )

    def verify_signature(self, raw: bytes, signature: str, secret: str) -> bool:
        return verify_hmac_signature(raw, signature, secret)


# --- NACH / e-mandate (Razorpay default; Cashfree/Digio/NPCI alternates) ---------------
class NachAdapter:
    connector_type = "nach"
    vendor = "razorpay"

    def capabilities(self) -> list[str]:
        return ["mandate_register", "present_debit"]

    def execute(self, action: str, payload: dict, *, sandbox: bool, creds: dict | None) -> dict:
        if not sandbox:
            raise NotImplementedError(
                "TODO: live NACH via Razorpay/Cashfree/Digio/NPCI — register e-mandate, present "
                "debit per NPCI cycles + cut-off, ingest return codes by webhook."
            )
        if action == "mandate_register":
            return {"umrn": _ref("UMRN", payload), "status": "active"}
        if action == "present_debit":
            # Deterministic sandbox path for the demo: the FIRST presentation bounces with
            # insufficient funds (retriable); a re-presentation on a later date SUCCEEDS.
            attempt_no = int(payload.get("attempt_no", 1))
            ref = _ref("nach", payload)
            if attempt_no >= 2:
                return {"provider_ref": ref, "status": "success", "return_code": None}
            return {"provider_ref": ref, "status": "returned", "return_code": "INSUFFICIENT_FUNDS"}
        raise TerminalError(f"unknown nach action {action}")

    def normalise(self, payload: dict) -> CanonicalEvent:
        status = str(payload.get("status"))
        etype = (
            CanonicalEventType.debit_success
            if status == "success"
            else CanonicalEventType.debit_returned
        )
        amount = payload.get("amount")
        return CanonicalEvent(
            type=etype,
            account_id=str(payload.get("account_id")) if payload.get("account_id") else None,
            reference=str(payload.get("provider_ref", "")),
            amount=Decimal(str(amount)) if amount is not None else None,
            return_code=payload.get("return_code"),
        )

    def verify_signature(self, raw: bytes, signature: str, secret: str) -> bool:
        return verify_hmac_signature(raw, signature, secret)


# --- Payments / pay-link (Razorpay/Cashfree) -------------------------------------------
class PaymentAdapter:
    connector_type = "payment"
    vendor = "razorpay"

    def capabilities(self) -> list[str]:
        return ["pay_link", "upi_collect"]

    def execute(self, action: str, payload: dict, *, sandbox: bool, creds: dict | None) -> dict:
        if not sandbox:
            raise NotImplementedError(
                "TODO: live Razorpay/Cashfree pay-link + UPI; status webhook -> record_payment."
            )
        ref = _ref("pl", payload)
        return {"payment_link": f"https://rzp.io/i/{ref}", "reference": ref}

    def normalise(self, payload: dict) -> CanonicalEvent:
        ok = str(payload.get("status")) == "paid"
        amount = payload.get("amount")
        return CanonicalEvent(
            type=CanonicalEventType.payment_success if ok else CanonicalEventType.payment_failed,
            account_id=str(payload.get("account_id")) if payload.get("account_id") else None,
            reference=str(payload.get("reference", "")),
            amount=Decimal(str(amount)) if amount is not None else None,
        )

    def verify_signature(self, raw: bytes, signature: str, secret: str) -> bool:
        return verify_hmac_signature(raw, signature, secret)


# --- LMS / LOS (M2P Finflux default + generic SFTP/CSV+REST fallback) ------------------
class FinfluxLmsAdapter:
    connector_type = "lms"
    vendor = "finflux"

    def capabilities(self) -> list[str]:
        return ["pull_loanbook", "pull_payments", "push_disposition", "delta_sync"]

    def execute(self, action: str, payload: dict, *, sandbox: bool, creds: dict | None) -> dict:
        if not sandbox:
            raise NotImplementedError(
                "TODO: live M2P Finflux — map loan/borrower/payment/day-end objects to canonical; "
                "incremental delta + full reconciliation; honour source-of-truth precedence."
            )
        return {"ok": True, "action": action}

    def normalise(self, payload: dict) -> CanonicalEvent:
        return CanonicalEvent(type=CanonicalEventType.payment_success, detail=payload)

    def verify_signature(self, raw: bytes, signature: str, secret: str) -> bool:
        return verify_hmac_signature(raw, signature, secret)


# --- Bureau + Account Aggregator (framework-ready, mocked) ------------------------------
class BureauAdapter:
    connector_type = "bureau"
    vendor = "cibil"

    def capabilities(self) -> list[str]:
        return ["report_dpd", "pull_obligations"]

    def execute(self, action: str, payload: dict, *, sandbox: bool, creds: dict | None) -> dict:
        if not sandbox:
            raise NotImplementedError(
                "TODO: live bureau (CIBIL/TransUnion, CRIF High Mark, Equifax, Experian) — "
                "DPD reporting out + obligation/stress pull in."
            )
        return {"ok": True, "sandbox_score": 720}

    def normalise(self, payload: dict) -> CanonicalEvent:  # pragma: no cover - stub
        raise RetryableError("bureau webhooks not implemented in MVP")

    def verify_signature(self, raw: bytes, signature: str, secret: str) -> bool:
        return verify_hmac_signature(raw, signature, secret)


class AccountAggregatorAdapter:
    connector_type = "account_aggregator"
    vendor = "sahamati"

    def capabilities(self) -> list[str]:
        return ["consented_statement_pull"]

    def execute(self, action: str, payload: dict, *, sandbox: bool, creds: dict | None) -> dict:
        if not sandbox:
            raise NotImplementedError(
                "TODO: live Account Aggregator — consented bank-statement pull for "
                "ability-to-pay / best-time-to-collect; consent flows route through the 2B ledger."
            )
        return {"ok": True, "sandbox_inflow_day": 1}

    def normalise(self, payload: dict) -> CanonicalEvent:  # pragma: no cover - stub
        raise RetryableError("AA webhooks not implemented in MVP")

    def verify_signature(self, raw: bytes, signature: str, secret: str) -> bool:
        return verify_hmac_signature(raw, signature, secret)


def bootstrap_registry() -> None:
    """Register all built-in adapters. Idempotent."""
    for adapter in (
        TelephonyAdapter(),
        NachAdapter(),
        PaymentAdapter(),
        FinfluxLmsAdapter(),
        BureauAdapter(),
        AccountAggregatorAdapter(),
    ):
        register(adapter)


bootstrap_registry()
