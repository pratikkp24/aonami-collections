"""Minimal RBAC + actor identity (Phase 2B §7).

Full SSO is out of scope; this provides enough actor identity that every privileged action carries
an `actor_id` for the audit chain, and enforces separation of duties: the roles that send
communications cannot configure policy or touch the audit log.

Actor identity is carried by an `X-Actor-User` header (a trusted minimal stub; a real deployment
swaps this for an authenticated session / IdP). A request with no/unknown actor has no roles and is
denied every privileged capability.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db

from .enums import Role
from .models import RoleAssignment, User


@dataclass
class Actor:
    user: User | None
    roles: frozenset[Role] = field(default_factory=frozenset)

    @property
    def id(self) -> int | None:
        return self.user.id if self.user else None

    def has(self, cap: frozenset[Role]) -> bool:
        return bool(self.roles & cap)


def load_actor(db: Session, user_id: int | None) -> Actor:
    if user_id is None:
        return Actor(user=None)
    user = db.get(User, user_id)
    if user is None or not user.active:
        return Actor(user=None)
    roles = frozenset(
        db.scalars(select(RoleAssignment.role).where(RoleAssignment.user_id == user_id)).all()
    )
    return Actor(user=user, roles=roles)


def get_actor(
    db: Session = Depends(get_db),
    x_actor_user: int | None = Header(default=None, alias="X-Actor-User"),
) -> Actor:
    return load_actor(db, x_actor_user)


def require(cap: frozenset[Role]):
    """Dependency factory: 403 unless the actor holds a role in `cap`."""

    def _dep(actor: Actor = Depends(get_actor)) -> Actor:
        if not actor.has(cap):
            raise HTTPException(
                403,
                "forbidden: this action requires one of " + ", ".join(sorted(r.value for r in cap)),
            )
        return actor

    return _dep


# --- bootstrap: one user per role for a lender (demo / minimal identity) ---
def seed_users(db: Session, lender_id: int) -> dict[str, int]:
    """Create one demo user per role (idempotent by email). Returns {role: user_id}."""
    out: dict[str, int] = {}
    for role in Role:
        email = f"{role.value}@aarambh.example"
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(lender_id=lender_id, name=role.value.replace("_", " ").title(), email=email)
            db.add(user)
            db.flush()
            db.add(RoleAssignment(user_id=user.id, role=role))
        out[role.value] = user.id
    return out
