"""PII masking (§2 constraint) — borrower name and phone are masked by default.

Full values are only returned by the /unmask endpoint, which writes an audit_log row.
"""

from __future__ import annotations


def mask_name(name: str) -> str:
    """`Rahul Sharma` -> `Rah***`."""
    name = (name or "").strip()
    if not name:
        return "***"
    head = name[:3]
    return f"{head}***"


def mask_phone(phone_e164: str) -> str:
    """`+919876543210` -> `+91 98****3210` (country + first 2 ... last 4)."""
    p = (phone_e164 or "").strip()
    if p.startswith("+91") and len(p) >= 13:
        rest = p[3:]  # 10 digits
        return f"+91 {rest[:2]}****{rest[-4:]}"
    # Generic fallback: keep last 4.
    if len(p) >= 4:
        return f"{'*' * max(0, len(p) - 4)}{p[-4:]}"
    return "****"


def mask_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    head = local[:2]
    return f"{head}{'*' * max(1, len(local) - 2)}@{domain}"
