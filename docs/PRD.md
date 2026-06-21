# Aonami Collections — Product Requirements Document

**Product:** Aonami Collections
**Category:** AI-enabled, compliance-first debt-collections platform for Indian lenders (NBFCs, fintech lenders, banks, co-lending arrangements)
**Document type:** Complete product PRD (vision → scope → architecture → roadmap)
**Owner:** Aonami Technologies
**Status:** Phases 0/1, 2A, 2B, 2C, 3, 2F shipped full-stack. Phases 2D, 2E, 2A-addendum, 3B, 3C, 4A, 4B specified with shipped frontends. Platform hardening (H) continuous.

---

## 1. Vision

Collections is the most regulated, most reputationally dangerous, and most operationally messy part of lending in India — and the least modernised. Aonami Collections is a single platform that runs the **entire post-disbursal recovery lifecycle** — from the day an account first slips, through digital nudges, human and agency outreach, settlement, and legal action — with **regulatory compliance and auditability built into the core, not bolted on**.

The thesis: a lender should be able to recover more, at lower cost, with **provable** adherence to RBI / TRAI / DPDP rules — and never have to choose between recovery performance and compliance. Aonami makes the compliant path the default path.

---

## 2. Problem & market context

Indian retail credit is growing fast and so is early-bucket delinquency. Lenders collect through a patchwork of spreadsheets, dialer vendors, agency WhatsApp groups, and manual legal trackers. This creates four structural problems:

1. **Compliance exposure.** RBI's Fair Practices Code and the 2022 outsourcing/recovery-agent directions, TRAI's DLT regime for SMS, the RBI 2024 penal-charges norm, and the DPDP Act 2023 all impose hard rules on *when, how, and through whom* a borrower may be contacted — and on data handling. Most stacks can't prove adherence.
2. **Fragmentation.** Delinquency state, comms, agency allocation, payments, settlement, and legal live in separate tools that don't share a system of record, so nothing is reconciled and nothing is auditable end-to-end.
3. **Blunt strategy.** Everyone gets the same dunning ladder regardless of whether they'll self-cure, can't pay, or won't pay — wasting spend on the wrong accounts and over-contacting the wrong people.
4. **Co-lending complexity.** Bank–NBFC co-lending and FLDG (now table-stakes under the RBI Digital Lending Directions) require **per-partner** NPA classification and recovery reconciliation that legacy systems collapse.

**Target customers:** NBFCs, fintech lenders, small finance banks, and co-lending partnerships in India managing retail unsecured and secured books.

---

## 3. Goals & non-goals

### Goals
- One system of record for the full delinquency → recovery lifecycle.
- **Compliance as an enforced gate**, not a report: no contact, escalation, or send happens unless it is legally permitted, and every action is audited.
- Differentiated, ML-informed strategy that optimises **within** regulatory bounds.
- Operational surfaces for every actor: collections head, supervisor, compliance officer, telecaller, field agent, agency, auditor — and the borrower.
- Deployable in a keyless sandbox for evaluation; production connectors swap in without code changes to the core.

### Non-goals
- Origination, underwriting, or loan servicing/LMS of record (Aonami *integrates* with the LMS; it is not the LMS).
- Being a telephony/SMS/payment provider (Aonami orchestrates licensed providers via connectors).
- Personalised financial advice to borrowers.
- Replacing legal counsel (it manages the legal *workflow*, not legal judgement).

---

## 4. Product principles (the platform constitution)

These are invariants. Every module, current and future, obeys them.

1. **The compliance gate (2B) has final say on any borrower contact.** ML and strategy can only choose among actions the gate allows.
2. **Regulatory delinquency floors (2A) are hard.** No module escalates before the regulatory DPD threshold or reclassifies around SMA/NPA rules.
3. **Audit everything.** Every state change, override, config edit, and outbound action writes to a tamper-evident, hash-chained audit log with an actor and a human-readable reason.
4. **RBAC + least privilege.** Every screen and action is capability-gated; senders can never edit policy (separation of duties); PII is masked by default and unmasking is itself audited.
5. **Untrusted input is data, not instructions.** All inbound webhooks, synced LMS payloads, and borrower-portal actions are treated as untrusted and authorised server-side.
6. **No secrets in the wrong place.** Credentials are encrypted at rest, never returned to clients or logged; no PII/credentials in URLs or logs.
7. **Keyless by default.** Sandbox mocks every external provider so the platform is fully demoable without live keys.

---

## 5. Users & roles

RBAC roles (capability sets enforced via `X-Actor-User`):

| Role | Primary surface | Can | Cannot |
|------|-----------------|-----|--------|
| **admin** | All | Configure policy, manage RBAC, everything | — |
| **compliance_officer** | Compliance, comms, reports | Configure policy, handle grievances, manage consent, DPDP erasure/access, run reports, unmask PII | — |
| **supervisor** | Ops, agency | Send comms, handle grievances, view audit, unmask PII | Edit policy/config |
| **telecaller** | Telecaller workspace | Send approved comms, capture dispositions/PTP | Edit policy, unmask freely |
| **field_agent** | Field app | Send approved comms, capture field receipts | Edit policy |
| **auditor** | Read-only | View audit, run reports | Any mutation |
| **borrower** (4B) | Borrower portal | Pay, manage own mandate/consent, raise disputes | Anything outside their own account |

---

## 6. System architecture

```
api/   FastAPI backend (Python 3.13, SQLAlchemy 2.x, Alembic, Postgres)
  app/engine/        PURE decision engine — no I/O: bucketing, ladders, next-action, delinquency
  app/models/        core SQLAlchemy models (accounts, borrowers, states, strategy)
  app/compliance/    2B — ComplianceGate (contact authority), hash-chained audit, RBAC, consent, grievance, DPDP
  app/connectors/    2C — connector gateway + telephony / NACH / pay-link / LMS adapters + credential store
  app/ml/            3  — point-in-time features, labels, training, scoring, reason codes, governance
  app/comms/         2F — templates, DLT registry, campaigns, A/B runner (schema: comms)
  app/services/      ingestion, decision cycle, day-end job, payments, audit bridge
  app/sim/           seed + time-accelerated simulation harness
  alembic/           forward migrations (one bounded schema per service)
web/   React + TypeScript + Vite, token-driven design system (no raw literals)
  src/features/      one console per domain; src/lib/ api client + formatting; src/components/ primitives
```

**Design tenets:**
- **Pure engine + bounded services.** The engine is deterministic and side-effect-free; services persist and orchestrate. Each phase is its own Postgres schema (`public`, `compliance`, `connectors`, `ml`, `comms`) — a bounded context with its own models, migration, and router.
- **Connector abstraction.** Every external system (dialer, NACH/UPI, LMS, WhatsApp) is a mock-or-real adapter behind a gateway; sandbox vs live is per-lender config, not a code change.
- **Multi-tenant.** All data keyed by `lender_id`; co-lending adds per-partner views.

---

## 7. Functional scope

### 7.1 Phase 0/1 — Core platform (shipped)
The system of record and decision loop. Account/borrower ingestion from the LMS; the **pure engine** classifies status (`active`, `promise_to_pay`, `partially_paid`, `paid`, `settled`, `disputed`, `in_legal`, `written_off`) and risk bucket (`self_cure`, `low`, `medium`, `high`, `willful`), and picks the next action along a configurable **strategy ladder** across channels (`whatsapp`, `sms`, `email`, `voicebot`, `agent_call`, `agency`, `legal`, plus `wait`/`stop`). A scheduled **decision cycle** runs the ladder against providers; payments cure accounts. Dashboard, accounts list, account detail with timeline, and strategy editor.

### 7.2 Phase 2A — Delinquency model + flow analytics (shipped)
RBI-aligned delinquency regime: DPD → buckets `current / SMA-0 / SMA-1 / SMA-2 / NPA` with NPA sub-classification (`sub_standard` …), borrower-level worst-status stamping, and a daily **`account_state_daily` fact table**. A **day-end job** snapshots every account each virtual day. Analytics: roll-rates, transition matrix (heatmap), NPA formation, recovery-by-bucket, cohorts. These regulatory floors are hard inputs to the engine.

### 7.3 Phase 2B — Compliance & audit service (shipped)
The compliance authority. **ComplianceGate** evaluates every proposed contact and returns `allow / defer / block` based on consent (`granted`/`withdrawn`), DND, quiet-hours/frequency caps, grievance holds, and policy. **Hash-chained tamper-evident audit log** records every evaluation and state change with actor + reason. **RBAC** with separation of duties. **Consent ledger**, **grievance workflow** (`open → in_progress → resolved`), **DPDP** data-subject requests (erasure/access), and regulatory **reports** (RBI pack, exception report). Console with chain-verify badge and "acting as" role switch.

### 7.4 Phase 2C — Connector framework (shipped)
The integration layer. A connector **gateway** with a canonical schema, a write-only encrypted **credential store**, retries, and a dead-letter queue. Adapters: **telephony** (click-to-call/dialer), **NACH** (e-mandate + presentation with bounce → re-present → cure), **pay-link** (UPI/links), **LMS** (sync). Mock by default; live per-lender. Admin console: catalogue, NACH presentations, sync/webhook/DLQ activity. Inbound payloads treated as untrusted.

### 7.5 Phase 3 — ML risk & next-best-action (shipped)
Optimises strategy **within** the gate's bounds. **Point-in-time-correct** feature pipeline (only data `< as_of`), label windows (self-cure, p2p, broken-PTP, expected-recovery), gradient-boosted models, batch scoring with **SHAP-style reason codes** persisted and audited. The engine consumes a risk tier and self-cure suppression but never sets the regulatory bucket or overrides the gate/floors. **Governance:** feature importance, fairness/bias report (excluded-feature assertion + disparity check — region flagged), drift (PSI), and **champion (rule) vs challenger (ML)** holdout uplift. Versioned registry with audited promotion/rollback. Cold-start falls back to rules. Console at `/insights`.

### 7.6 Phase 2F — Communications compliance + campaigns (shipped)
Makes outbound comms legally deliverable. **DLT/TRAI hard gate**: SMS is sendable only when its DLT template id **and** header are registered — unregistered is blocked at dispatch and audited. **WhatsApp template approval lifecycle** (`draft → submitted → approved → active`, + `paused`/`rejected`). **First-class versioned, multilingual templates** (new versions supersede; immutable history). **Campaigns**: segment the book → deterministic weighted **A/B split** (stable per account) → dispatch with logical throttle → **consent re-checked at send** (withdrawal drops the recipient) → **per-arm analytics + winner**. Console: template studio + approval queue + DLT registry + campaign builder + A/B analytics. Bounded schema `comms`; new tests; sim runs an A/B campaign and surfaces the winner.

### 7.7 Phase 2D — Agency & human field operations (specified; frontend shipped)
Allocate accounts to in-house/external agencies (tenants-within-tenant, least-privilege, masked PII); **telecaller workspace** with dialer screen-pop, disposition codes, PTP capture (feeds 2A), callbacks, next-account flow; **field app** (responsive, offline-capable); commission/payout; scorecards. PTP/dispositions update 2A state and audit; agents send only approved 2F templates.

### 7.8 Phase 2E — Settlement / OTS, receipting, fees & incentives (specified; frontend shipped)
OTS/restructuring with multi-level **approval queue**; **receipting** (immutable receipt numbers) updating 2A status; **reconciliation & suspense workbench** consuming 2C payment/NACH webhooks; **penal-charges engine** per the RBI 2024 norm — charges, *not* penal interest: no compounding, board-approved per-product policy, disclosed, with a waiver workflow; incentive config/payout. **Unblocks 4A and 4B.**

### 7.9 Phase 2A-addendum — Co-lending & FLDG (specified; frontend shipped)
Bank–NBFC co-lending and FLDG. **Dual NPA classification** — each partner classifies the same exposure on its own timeline; the day-end job computes each partner's view and divergence is represented, not collapsed. Recovery reconciliation by arrangement split; **FLDG utilisation** with cap alerts; per-partner regulatory reporting.

### 7.10 Phase 3B — Early Warning System (specified; frontend shipped)
Pre-due delinquency prediction reusing the Phase-3 pipeline on pre-due features (incl. Account-Aggregator cash-flow and bureau signals via 2C). Watchlist with reason codes; intervention-impact measured vs a control cohort. Fairness applies to pre-due features too.

### 7.11 Phase 3C — Strategy what-if simulator (specified; frontend shipped)
Replay a candidate strategy (ladders, wait windows, thresholds, allocation rules) against the historical fact table **before deploying**, using the pure engine deterministically over `account_state_daily`. Scenario compare with deltas; promote-to-live edits config and audits. Gate + floors still bound every simulated action.

### 7.12 Phase 4A — Legal case management (specified; frontend shipped; depends on 2E)
Cases by type/stage (Sec 138, arbitration, SARFAESI, Lok Adalat); notice studio (reuses 2F approval pattern); hearing calendar; lawyer-panel admin; per-case documents (least-privilege). Stage machine audited.

### 7.13 Phase 4B — Borrower self-service portal (specified; frontend shipped; depends on 2E)
A distinct borrower surface on the same design system: dues dashboard, pay flow (2C + 2E receipt), mandate manager, dispute form/tracker (routes to 2B grievance), request forms, document centre, and a **consent centre** writing straight to the 2B ledger. Separate auth; treated as an untrusted client; prohibited-action rules apply.

### 7.14 Phase H — Platform hardening (continuous)
Security review, load/perf, observability, SLOs, backups/DR, tenant isolation tests — layered in from the moment a real pilot is on the horizon.

---

## 8. Data model (overview)

- **Core (`public`):** `lenders`, `borrowers`, `accounts`, `account_state_daily`, `strategy_rung`, `product_config`, `audit_log`.
- **`compliance`:** `policy_config`, `consent_entry`, `grievance`, `data_subject_request`, `recording`, `audit_entry` (hash-chained), users/roles.
- **`connectors`:** `connector_config`, `connector_call`, `mandate`, `nach_presentation`, `sync_run` (+ DLQ/webhook events).
- **`ml`:** feature/label/dataset tables, `model_registry`, scores with reason codes.
- **`comms`:** `templates`, `dlt_registrations`, `campaigns`, `campaign_variants`, `campaign_recipients`.
- **Planned:** `agency` (2D), `billing` (2E), co-lending extensions (2A-add), `legal` (4A), portal/borrower-auth (4B).

Each schema is a bounded context with its own models, Alembic migration, and router; shared PG enums reused via `create_type=False`.

---

## 9. Compliance & regulatory mapping

| Regulation | Where enforced |
|------------|----------------|
| RBI Fair Practices / recovery-agent directions (contact rules, quiet hours, harassment) | 2B ComplianceGate + grievance holds |
| TRAI DLT / template registration for SMS | 2F hard gate at send (id + header registered) |
| WhatsApp Business template approval | 2F lifecycle (`approved`/`active` required) |
| RBI penal charges 2024 (charges not interest, no compounding, disclosed) | 2E penal-charges engine (per-product policy) |
| RBI asset classification (SMA/NPA, sub-classes) | 2A delinquency model (hard floors) |
| RBI Digital Lending / co-lending + FLDG | 2A-addendum (dual classification, FLDG caps) |
| DPDP Act 2023 (consent, erasure/access, data minimisation) | 2B consent ledger + DSR workflow; PII masking |

**Auditability:** the hash-chained log makes every contact, override, and config change provable and tamper-evident — the core differentiator vs spreadsheet/vendor stacks.

---

## 10. Security & privacy

- Credentials encrypted at rest, write-only via API, never returned/logged.
- PII masked by default; unmask is capability-gated and audited.
- No PII/credentials in URLs or logs.
- All inbound webhook/synced/borrower payloads authorised server-side; borrower portal scoped to the borrower's own account only.
- Prohibited actions (no credential entry on behalf of users, no irreversible action without explicit confirmation) enforced at the product layer.

---

## 11. Metrics & success criteria

**Product/business KPIs:**
- Recovery rate and roll-rate (forward vs cure) by bucket.
- NPA formation rate and time-to-cure.
- Contacts per account / cost per account (efficiency).
- % recovery attributable to digital vs telecaller vs agency vs legal.
- Compliance: gate block/defer rate, grievance resolution SLA, audit-chain integrity (must be 100%).

**ML/strategy KPIs:**
- Self-cure suppression precision (spend avoided on accounts that pay anyway).
- Champion-vs-challenger uplift; fairness disparity within threshold.
- EWS (3B) rolls-prevented vs control.

**Engineering:** all tests green (currently 109 backend), lint/typecheck/build clean, deterministic sim reproducibility.

---

## 12. Roadmap & milestones

| Milestone | Phases | Status |
|-----------|--------|--------|
| **M1 — System of record + compliant decisioning** | 0/1, 2A, 2B | ✅ shipped |
| **M2 — Channels + intelligence** | 2C, 3 | ✅ shipped |
| **M3 — Pilot-able / first revenue (legal comms)** | 2F | ✅ shipped |
| **M4 — Full human ops + money movement** | 2D, 2E | specified, frontends shipped |
| **M5 — Co-lending + recovery depth** | 2A-add, 4A, 4B | specified (4A/4B after 2E) |
| **M6 — Predictive + optimisation** | 3B, 3C | specified, frontends shipped |
| **Continuous** | H | ongoing |

**Recommended build order:** 2D → 2E → 2A-addendum → 4A → 4B → 3B → 3C, with H from first pilot.

---

## 13. Release status

- **Shipped full-stack (backend + frontend + tests):** 0/1, 2A, 2B, 2C, 3, 2F.
- **Frontend shipped, backend specified:** 2D, 2E, 2A-addendum, 3B, 3C, 4A, 4B — each console renders on representative data with an in-app "backend pickup" note (schema, services, reused phases) and a pointer to its spec.
- **Verification:** 109 backend tests passing; ruff + mypy clean; frontend tsc + eslint + raw-literal check + production build clean; keyless sandbox demoable end-to-end.

---

## 14. Open questions & risks

- **Provider certifications.** Live DLT/Meta/NACH onboarding has external approval timelines; sandbox auto-approves — sequence pilot accordingly.
- **Region as an ML feature.** Currently flagged by the fairness report (high disparity on synthetic data); production must drop/mitigate or justify — policy decision.
- **Co-lending reporting standards** vary by partner bank; the per-partner pack needs validation against each partner's format.
- **Throttling/scale.** 2F throttle is logical; large campaigns need a background job + real rate-limit backpressure before production volume.
- **Borrower auth (4B)** is a separate trust surface — needs its own security review under Phase H.

---

## 15. Appendix — references

- Engineering handover & 2F detail: `docs/PRD_2F_and_roadmap_consoles.md`
- Decisions log: `DECISIONS.md` (per-phase rationale)
- Run/verify & layout: `README.md`
- Phase specs: `Downloads/files_coll/<phase>_prompt.md` and `MASTER_ROADMAP.md`
