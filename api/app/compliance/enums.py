"""Compliance domain enums."""

from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    telecaller = "telecaller"
    field_agent = "field_agent"
    supervisor = "supervisor"
    compliance_officer = "compliance_officer"
    admin = "admin"
    auditor = "auditor"  # read-only


class ConsentState(str, Enum):
    granted = "granted"
    withdrawn = "withdrawn"


class GrievanceStatus(str, Enum):
    open = "open"
    in_progress = "in_progress"
    resolved = "resolved"


class GateOutcome(str, Enum):
    allow = "allow"
    defer = "defer"
    block = "block"


class DsrType(str, Enum):
    erasure = "erasure"
    access = "access"


class DsrStatus(str, Enum):
    pending = "pending"
    completed = "completed"


# --- Permissions: which roles may perform which privileged capability (separation of duties) ---
# A capability maps to the set of roles allowed. Senders (telecaller/field_agent) can never
# configure policy or touch the audit log.
CAP_SEND_COMMS = frozenset({Role.telecaller, Role.field_agent, Role.supervisor, Role.admin})
CAP_CONFIGURE_POLICY = frozenset({Role.compliance_officer, Role.admin})
CAP_HANDLE_GRIEVANCE = frozenset({Role.compliance_officer, Role.supervisor, Role.admin})
CAP_MANAGE_CONSENT = frozenset({Role.compliance_officer, Role.admin})
CAP_DPDP = frozenset({Role.compliance_officer, Role.admin})
CAP_MANAGE_RBAC = frozenset({Role.admin})
CAP_VIEW_AUDIT = frozenset(
    {Role.compliance_officer, Role.admin, Role.auditor, Role.supervisor}
)
CAP_RUN_REPORTS = frozenset({Role.compliance_officer, Role.admin, Role.auditor})
CAP_UNMASK_PII = frozenset({Role.compliance_officer, Role.admin, Role.supervisor})
