"""Tamper-evident, append-only audit log (Phase 2B §8).

Each entry is hash-chained per lender: entry_hash = SHA256(prev_hash + canonical_payload).
Mutating any entry breaks `verify()` from that point on. The collections side writes here through
`app.services.audit.audit` (a thin bridge), so every gate evaluation, outbound action, unmask,
consent change, policy change, grievance transition, RBAC change, and erasure lands in the chain.

Single-process append is serialized by the natural ordering of `flush`; a production multi-writer
deployment would take a per-lender advisory lock before reading the head (documented seam).
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AuditEntry

GENESIS = "0" * 64


def _canonical(
    lender_id: int | None,
    actor_id: int | None,
    event_type: str,
    target_type: str | None,
    target_id: str | None,
    detail: dict,
) -> str:
    payload = {
        "lender_id": lender_id,
        "actor_id": actor_id,
        "event_type": event_type,
        "target_type": target_type,
        "target_id": target_id,
        "detail": detail,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _hash(prev_hash: str, canonical: str) -> str:
    return hashlib.sha256(f"{prev_hash}{canonical}".encode()).hexdigest()


def _head(db: Session, lender_id: int | None) -> str:
    last = db.scalar(
        select(AuditEntry)
        .where(AuditEntry.lender_id == lender_id)
        .order_by(AuditEntry.id.desc())
        .limit(1)
    )
    return last.entry_hash if last else GENESIS


def append(
    db: Session,
    *,
    lender_id: int | None,
    event_type: str,
    actor_id: int | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    detail: dict | None = None,
) -> AuditEntry:
    # Normalise detail to JSON-native types so the stored value hashes identically on verify.
    detail = json.loads(json.dumps(detail or {}, default=str))
    prev = _head(db, lender_id)
    canonical = _canonical(lender_id, actor_id, event_type, target_type, target_id, detail)
    entry = AuditEntry(
        lender_id=lender_id,
        actor_id=actor_id,
        event_type=event_type,
        target_type=target_type,
        target_id=target_id,
        detail=detail,
        prev_hash=prev,
        entry_hash=_hash(prev, canonical),
    )
    db.add(entry)
    db.flush()
    return entry


def verify(db: Session, lender_id: int | None) -> dict:
    """Re-walk the chain; report the first broken link (if any)."""
    rows = db.scalars(
        select(AuditEntry).where(AuditEntry.lender_id == lender_id).order_by(AuditEntry.id)
    ).all()
    prev = GENESIS
    for r in rows:
        canonical = _canonical(
            r.lender_id, r.actor_id, r.event_type, r.target_type, r.target_id, r.detail
        )
        expected = _hash(prev, canonical)
        if r.prev_hash != prev or r.entry_hash != expected:
            return {"ok": False, "broken_at": r.id, "verified": True, "count": len(rows)}
        prev = r.entry_hash
    return {"ok": True, "count": len(rows), "head": prev}
