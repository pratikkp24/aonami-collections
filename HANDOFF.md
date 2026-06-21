# Aonami Collections — Build Handoff

Status as of the initial build (2026-06-21). Everything below is implemented, committed, and
verified unless explicitly marked **STUB** or **NOT DONE**.

---

## 1. What it is

Multi-tenant SaaS for Indian lenders to recover delinquent loans. The defensible core is a **pure
channel-orchestration engine** that decides, per borrower per cycle, the single next action —
cascading WhatsApp → SMS → voicebot → agent_call → agency → legal, escalating on non-response,
honouring promises-to-pay, and enforcing Indian compliance on every action. Runs end-to-end with
**no third-party keys** via mock adapters + a time-accelerated simulation.

---

## 2. Status snapshot

| Area | State | Evidence |
|---|---|---|
| Pure engine (§6) | ✅ Done | 30 unit tests, every precedence + gate branch |
| Models + migrations (§5) | ✅ Done | Alembic `7a4e9dbeac3e` initial schema applied |
| Mock providers + real stubs (§7) | ✅ Done | `PROVIDER_MODE=mock|real` |
| Decision cycle / scheduler (§8) | ✅ Done | APScheduler worker + `run_cycle` |
| API (§9) | ✅ Done | FastAPI, masking, audit, error envelope, `/docs` |
| Seed + 30-day simulation (§11) | ✅ Done | 200 accounts, 95 resolved, full ladder exercised |
| Frontend 5 screens (§10) | ✅ Done | On token layer, raw-literal lint passes |
| Tests + e2e + README (§12) | ✅ Done | 39 backend tests, 1 Playwright happy-path |
| CI skeleton | ✅ Done | `.github/workflows/ci.yml` |

**Quality gates green:** 39 backend tests · ruff · mypy (38 files) · web build · tsc · eslint ·
raw-literal check.

---

## 2b. Phase 2A additions (delinquency regime + flow analytics)

Branch `phase-2a-delinquency-analytics`. Builds on everything above.

- **RBI delinquency engine** (`engine/delinquency.py`, pure): SMA/NPA buckets, DPD from the
  oldest-unpaid-due anchor, NPA cure asymmetry, borrower worst-status stamping. 21 unit tests.
- **New tables**: `borrowers`, `product_config`, **`account_state_daily`** (the analytics spine —
  one row per account per day). `accounts` gained delinquency/lifecycle columns. Migration
  `b79e48227c6b`.
- **Day-end job** (`services/dayend.py`): idempotent EOD classification + snapshot; borrower-level
  worst-stamp; PTP kept/broken lifecycle.
- **Ladders now key off `delinquency_bucket`** (not `risk_bucket`), DB-driven + editable.
- **Flow analytics** (`services/analytics.py` + `/analytics/{lender}/…`): roll rates, transition
  matrix, cure rates, NPA formation, recovery by bucket, operational (contact + PTP), cohorts,
  GNPA/NNPA. New **Flow analytics** UI page (funnel, heatmap, cohort curves, bucket KPIs with
  benchmark flags). Charts are code-split (main bundle 605kB → 233kB).
- **Verified**: `make seed && make simulate` populates 31 days of snapshots with real roll-forward,
  cure, and ~8% NPA formation / ~16% GNPA; borrower NPA stamping visible in the UI. 68 backend
  tests green; ruff + mypy + web build/lint clean.

Phase 2A out of scope (seams left): compliance/audit hardening (2B), real connectors/telephony/
NACH/LMS (2C), ML scoring (3). `account_state_daily` is the designated ML training feed.

## 2c. Phases 2B / 2C / 3 (compliance, connectors, ML)

- **2B — Compliance & Audit** (`api/app/compliance/`, own `compliance` schema): `ComplianceGate` is
  the single authority every dispatch passes (consent ledger, DND, calling window, cap, female-agent,
  third-party, grievance hold, quiet dates); a **tamper-evident hash-chained audit log**
  (`/audit/verify`); minimal RBAC (`X-Actor-User`) enforcing separation of duties; consent /
  grievance / DPDP-erasure / reports; a role-gated **Compliance console** UI.
- **2C — Connectors** (`api/app/connectors/`, own `connectors` schema): a connector framework
  (registry + integration **gateway** with idempotency/retry/DLQ/circuit-breaker, encrypted
  write-only credentials, signed webhook ingress, canonical schema). Real-shaped sandbox adapters:
  **telephony** (recording → compliance), **NACH** (mandate + return-code classification +
  re-presentation → the **bounce→re-present→cure** centerpiece), **pay-link**, **LMS** (Finflux +
  CSV/REST fallback, source-of-truth precedence), bureau/AA stubs. A **Connectors admin** UI.
- **3 — ML** (`api/app/ml/`, own `ml` schema): point-in-time features (leakage-safe, no protected
  attributes), labels/windows, temporal split, a model **registry** + `make train` (sklearn GBT for
  self_cure/p2p/broken_ptp/expected_recovery), batch **scoring** with **reason codes** → audit log,
  **governance** (fairness/drift/champion-challenger), engine **self-cure suppression** (bounded —
  ML never crosses the compliance gate or regulatory DPD floor), and a **Models & insights** console.

All four phases are on their own branches off each other (`phase-2a` → `phase-2b` → `phase-2c` →
`phase-3-ml`); none merged to `main`. 104 backend tests; ruff + mypy + web build/lint all clean.
Run: `make db venv web-install migrate seed simulate train dev`.

## 3. Repo map

```
aonami-collections/
  README.md            architecture + run instructions
  DECISIONS.md         every locked choice, assumption, stub  ← read this
  HANDOFF.md           this file
  docker-compose.yml   postgres:16 on host port 5433
  Makefile             db/venv/web-install/migrate/seed/simulate/dev/test/lint
  api/
    app/engine/        PURE engine — enums, types, ladders, buckets, compliance, decision
    app/models/        SQLAlchemy (§5)
    app/providers/     base interface + mock + real stubs + message templates
    app/services/      strategy loader, ingestion, cycle, payments, worker, audit
    app/api/           routers: lenders, accounts, metrics, sim + helpers
    app/sim/           seed.py, harness.py, names.py
    alembic/           migrations
    tests/             test_engine / test_api / test_integration + conftest
  web/
    src/design/        tokens.ts  ← single source of truth for visuals
    src/components/     Icon, primitives, Shell
    src/features/       Dashboard, Accounts, AccountDetail, Strategy, Compliance, Showcase
    src/lib/            api.ts (TanStack Query), format.ts, types.ts
    scripts/check-no-raw-literals.mjs   raw-literal guard
    e2e/                happy-path.spec.ts
```

---

## 4. The engine (where the value + the extension seams are)

`api/app/engine/decision.py::decide_next_action(account, now, config, ladder) -> Decision` — pure,
deterministic, no I/O. Precedence (first match wins): terminal→stop · active PTP→wait · DPD≥legal→
legal · DPD≥agency (no prior agency)→agency · no attempt→rung 0 · last promised→24h back-off ·
inside wait window→wait · window closed→next rung · ladder exhausted→agency, else legal.

**Seams to extend later:**
- **ML risk scoring** → replace body of `engine/buckets.py::assign_bucket` (signature is the contract).
- **Ladders / thresholds** are DB-driven (`strategy_rungs` + `compliance_config`), editable live in
  the Strategy screen; defaults live in `engine/ladders.py`.
- **New channels / compliance rules** → `engine/enums.py` + `engine/compliance.py`.

Compliance gate (`engine/compliance.py`): WhatsApp-without-consent→SMS fallback · DND blocks
sms/voicebot/agent_call (not legal/agency) · calls outside calling hours→defer · daily cap→hold 12h.

---

## 5. Data model (Postgres, `api/app/models/entities.py`)

`lenders` · `compliance_config` · `strategy_rungs` · `accounts` · `attempts` · `decisions`
(the audit trail, every decision persisted with a human-readable `reason`) · `payments` ·
`audit_log` (append-only: unmask, overrides, config changes, every outbound action).

PII (`borrower_name`, `phone_e164`, `email`) masked by default; full values only via `/unmask`,
which writes `audit_log`.

---

## 6. API surface (FastAPI, `:8000`, see `/docs`)

`POST /lenders` · `GET /lenders/{id}` · `POST /lenders/{id}/accounts/ingest` · `GET /accounts`
(filters: bucket/status/dpd/search, paginated, masked) · `GET /accounts/{id}` (full timeline +
next action) · `POST /accounts/{id}/unmask` · `POST /accounts/{id}/actions` (confirm-gated
overrides) · `POST /accounts/{id}/payments` · `GET|PUT /strategy/{lender_id}` ·
`GET /metrics/{lender_id}` · `GET /audit` · `GET /compliance/{lender_id}` · `POST /sim/run` ·
`GET /health`.

---

## 7. Frontend (React + Vite, `:5173`)

Built strictly on `src/design/tokens.ts` → CSS variables → Tailwind theme. Screens: **Dashboard**
(KPIs + bucket/DPD charts + channel perf + escalations feed), **Accounts** (filters + masked table
+ pagination), **Account detail** (interleaved decision/contact timeline + unmask + confirm-gated
overrides + record-payment), **Strategy** (ladder + compliance editor), **Compliance & audit**
(holds + searchable audit log), **Showcase** (token board at `/showcase`). Single-tenant demo:
`LENDER_ID = 1` in `src/lib/api.ts`.

---

## 8. How to run

```bash
make db && make venv && make web-install
make migrate && make seed && make simulate
make dev        # api :8000 + worker + web :5173
```

Test: `make test` (or `make test-engine` for the fast pure tests).
Switch to real providers: `PROVIDER_MODE=real` (adapters raise NotImplementedError per vendor).

---

## 9. STUBS / NOT DONE (the seams, per §16)

- **Real telephony/messaging/payments** — `providers/real.py` raises `NotImplementedError` naming
  the vendor (WhatsApp→Gupshup/Meta, SMS→Kaleyra/Twilio, voice→Exotel/Ozonetel, pay→Razorpay/Cashfree).
- **ML risk scoring** — rule-based only; seam at `assign_bucket`.
- **Auth / SSO** — none. Every endpoint is open; no user model. Multi-tenant isolation is
  `lender_id` scoping only (no row-level security).
- **Real timezone handling** — engine compares against naive local wall-clock; `now` is passed in.
- **Field-agent app, legal e-court/SARFAESI, data-residency infra** — out of scope.
- **Frontend single-tenant** — lender id hardcoded; no lender switcher/login.
- **Charts bundle** — Recharts pushes the JS bundle >500kB (build warns); not code-split.

---

## 10. Suggested next parts (rough priority)

1. **Auth + real multi-tenancy** — user/session model, login screen (design system has a canonical
   login pattern), lender scoping enforced server-side, lender switcher in the UI.
2. **Wire one real channel** — implement the WhatsApp (Gupshup/Meta) adapter behind the existing
   interface; add delivery/engagement webhooks that write `attempts`.
3. **Payments integration** — Razorpay pay-link generation + webhook → `record_payment` (the
   reconciliation path already exists).
4. **ML bucketing** — swap `assign_bucket` for a model; keep the rule-based as fallback.
5. **Ops hardening** — move the cycle to Celery/Redis if you need horizontal workers; real tz per
   lender; code-split charts; observability/metrics export.
6. **Strategy editor depth** — add/remove/reorder rungs (currently edits wait-hours + compliance);
   per-channel message-template editing.

Start from a clean clone with the `make` commands above; the simulation is the fastest way to see
the engine behave before touching anything.
