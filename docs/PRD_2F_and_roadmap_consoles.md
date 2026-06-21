# PRD — Phase 2F (Comms & Campaigns) + Roadmap Consoles

**Product:** Aonami Collections — AI-enabled debt-collections platform for Indian lenders (NBFC / fintech / bank).
**Audience:** the engineering team picking up this branch.
**Branch:** `phase-2f-comms-campaigns`
**Status:** 2F shipped full-stack (backend + frontend + tests). Seven roadmap consoles shipped **frontend-only** with representative data and backend-pickup notes.

---

## 1. Why this exists

Two things landed in this branch:

1. **Phase 2F — Communications compliance + campaign management** (full-stack, production-shaped). Makes outbound comms legally deliverable in India: DLT/TRAI enforcement for SMS, WhatsApp template approval, versioned multilingual templates, and consent-checked A/B campaigns. This is the last hard dependency before a **pilot-able / first-revenue** milestone.

2. **Seven roadmap consoles** (frontend-only): the full intended UI for the remaining phases, rendered on representative client-side data so the whole platform is demoable now and each screen is a concrete spec for its backend. Phases: 2D, 2E, 2A-addendum, 3B, 3C, 4A, 4B.

The platform constitution still holds everywhere: **the 2B compliance gate has final say on any borrower contact**, **2A regulatory SMA/NPA floors are hard**, and **everything is audited** (actor + human-readable reason).

---

## 2. Phase 2F — shipped, full-stack

### 2.1 Scope delivered
- **DLT/TRAI hard gate at send.** SMS is sendable only when its DLT *template id* **and** *header* are both registered. Unregistered → blocked at dispatch (not a warning) and audited.
- **WhatsApp approval lifecycle.** `draft → submitted → approved → active` (+ `paused` / `rejected`); illegal transitions rejected.
- **First-class versioned templates.** New versions supersede the prior current version (immutable history); multilingual via `language`; scoped by `bucket` / `purpose`.
- **Campaigns.** Segment the loan book → split recipients into A/B variants by a **deterministic** weighted hash (an account always lands in the same arm; re-assignment idempotent) → dispatch through the mock provider with a logical throttle.
- **Consent re-checked at send.** A withdrawal between assign and run drops that recipient (`suppressed`, never sent).
- **A/B analytics.** Per-arm delivery / engagement / conversion, winner by conversion then engagement; outcomes persisted for 2A analytics + Phase-3 NBA features.

### 2.2 Architecture
- New bounded Postgres schema **`comms`** (5 tables): `templates`, `dlt_registrations`, `campaigns`, `campaign_variants`, `campaign_recipients`. Migration `69567611e3f7`.
- Pure services in `api/app/comms/`: `dlt.py`, `templates.py` (`is_sendable` is the single send authority), `campaigns.py` (`run_campaign`, `ab_results`), `router.py` (role-gated `/comms`).
- Reads require `CAP_VIEW_AUDIT`, writes require `CAP_CONFIGURE_POLICY` (2B RBAC via `X-Actor-User`).
- Sim (`app/sim/harness.py`) seeds DLT + two approved WhatsApp templates and runs an A/B campaign over SMA-0, surfacing the winner.

### 2.3 Tests (all green: 109 backend incl. 5 new in `api/tests/test_comms.py`)
- Unregistered SMS template blocked at send → registered → passes.
- WhatsApp approval gate.
- Illegal lifecycle transition rejected.
- Stable / weighted A/B split; idempotent re-assignment.
- Campaign run produces metrics; consent withdrawal removes a recipient mid-campaign; measurable winner.

### 2.4 Frontend — `/comms` (role-gated)
Template studio (create + advance lifecycle, doubles as approval queue), DLT registry (register header/template → unlocks SMS), campaign builder (segment + two sendable arms), A/B analytics with winner highlighted. Wired entirely to the endpoints above — nothing faked client-side.

### 2.5 Known sandbox seams (intentional)
- DLT/Meta registration auto-approves in sandbox → wire real submission + async status poll.
- Sends use the keyless mock provider → wire to the 2C telephony/WhatsApp connectors.
- Throttle is logical only (no real backpressure); runs are synchronous → move to a background job for large segments.

---

## 3. Roadmap consoles — shipped frontend-only

Each page lives in `web/src/features/`, is wired into nav + routes, renders on representative in-file data, and carries an expandable **"backend pickup"** note (shared component `phaseKit.tsx → BackendNote`) that names the schema, services, and which built phases to reuse. The data is the only placeholder.

| Phase | Route | Console | Depends on | Build-unblocked? |
|------|-------|---------|-----------|------------------|
| **2D** Agency & field ops | `/agency` | Allocation table, telecaller workspace (screen-pop + dispositions), scorecards | 2B, 2C ✅ | Yes |
| **2E** Settlement & fees | `/settlement` | OTS approval queue, receipting, suspense workbench, penal-charges policy | 2A, 2B ✅ | Yes |
| **2A-add** Co-lending & FLDG | `/co-lending` | Arrangements + FLDG-cap, dual bank/NBFC classification | 2A ✅ | Yes |
| **3B** Early warning | `/early-warning` | Pre-due watchlist + reason codes, intervention impact | 2A, 3, 2C ✅ | Yes |
| **3C** What-if simulator | `/what-if` | Scenario builder, baseline-vs-scenario deltas, promote-to-live | 2A ✅ | Yes |
| **4A** Legal cases | `/legal` | Case console, hearing calendar, lawyer panel | 2B ✅ + **2E** | After 2E |
| **4B** Borrower portal | `/portal` | Dues, pay flow, mandate, dispute, consent centre | 2B, 2C ✅ + **2E** | After 2E |

**Recommended build order** (dependency-sorted): **2D → 2E → 2A-addendum → 4A → 4B → 3B → 3C**, with platform hardening (**H**) layered in once a real pilot is near.

---

## 4. How a dev turns a console into a real feature

For each phase, the pattern mirrors what 2B/2C/3/2F already do:

1. Read the spec: `Downloads/files_coll/<phase>_prompt.md` (path is printed in each page's backend note).
2. Build the backend: new bounded schema + Alembic migration (reuse the `create_type=False` enum pattern for shared PG enums), pure service module(s), a role-gated router, and wire it into `app/main.py` + `alembic/env.py` + `conftest.py`.
3. Add `api.ts` hooks (React Query) following the existing `useTemplates` / `useCampaigns` style; send `X-Actor-User`.
4. Replace the in-file mock arrays in the feature page with the hooks; keep the layout.
5. Add tests (`api/tests/test_<phase>.py`) for the regulatory invariants of that phase.
6. Update `DECISIONS.md` and `README.md` (every prior phase has a section).

**Non-negotiables for every phase:** route mutations through the 2B compliance gate where a borrower contact is implied; never cross the 2A DPD floors; audit every state change via `app/services/audit.py`; enforce RBAC + least privilege (and row-level scoping for agency/portal surfaces); treat all inbound webhook/synced/borrower payloads as untrusted; never put credentials/PII in URLs or logs.

---

## 5. Run / verify

```bash
make up            # postgres
make migrate       # apply migrations (incl. comms 69567611e3f7)
make seed          # lender 1 + ~200 accounts + RBAC demo users
make simulate      # time-accelerated run; also seeds + runs the 2F A/B campaign
make api           # uvicorn :8000
cd web && npm run dev   # vite :5173

make test          # backend pytest (109 passing) + frontend lint
cd web && npm run build # tsc + raw-literal check + production build
```

Demo path: **/comms** (create template → approve → register DLT → build A/B → assign+run → winner), then walk the roadmap consoles `/agency … /portal`.

---

## 6. Acceptance — what "done" means for 2F

- [x] Unregistered SMS blocked at send; approved + registered passes.
- [x] WhatsApp template approval lifecycle enforced.
- [x] A/B split deterministic, stable, weighted; re-assignment idempotent.
- [x] Campaign run produces delivery/engagement/conversion metrics.
- [x] Consent withdrawal removes a recipient mid-campaign.
- [x] Sim runs an A/B campaign and surfaces the winner.
- [x] Console role-gated; lint / tsc / raw-literal / build / 109 tests green.
