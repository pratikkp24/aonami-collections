# Aonami Collections

> AI-enabled debt-collections platform for Indian lenders. A multi-tenant SaaS whose defensible
> core is a **channel-orchestration engine** that decides, per borrower per cycle, the single next
> collections action — cascading WhatsApp → SMS → voicebot → agent dialer → agency → legal,
> escalating on non-response, honouring promises-to-pay, and enforcing Indian collections
> compliance on every action.

India-first: INR (₹), `+91` E.164 phones, RBI fair-practice calling hours, DPDP-Act PII handling.
The whole thing runs and demos **without any third-party API keys** via mock provider adapters and
a time-accelerated simulation.

---

## Quick start (clean clone)

Prereqs: Docker, Python 3.12+, Node 20+.

```bash
make db          # start Postgres (docker compose)
make venv        # python venv + install api (editable)
make web-install # npm install
make migrate     # alembic upgrade head
make seed        # 1 lender + ladders + ~200 synthetic accounts
make simulate    # advance a 30-day virtual clock; persists escalations/PTPs/payments
make dev         # api :8000 + worker + web :5173
```

Then open **http://localhost:5173**. (API docs at **http://localhost:8000/docs**.)

> `make simulate` is the thing to watch: it drives the engine over 30 virtual days and you'll see
> accounts climb the ladder, hit promises-to-pay, defer during quiet hours, fall back WhatsApp→SMS
> on missing consent, and jump to legal on DPD — all visible on the dashboard.

---

## Architecture

```
┌────────────┐   builds EngineAccount    ┌──────────────────────┐
│  Postgres  │◀─────────┐                │  Pure engine (§6)    │
│  (source   │          │  services/     │  decide_next_action  │  ← no DB, no network,
│  of truth) │   ORM    │  cycle.py      │  buckets · ladders   │    fully unit-tested
└────────────┘          ▼                │  compliance gate     │
     ▲          ┌──────────────┐  calls  └──────────────────────┘
     │          │  Scheduler   │────────────────┘
     │          │ (APScheduler)│  per active account, each cycle
     │          └──────────────┘
     │                 │ dispatch
     │                 ▼
     │          ┌──────────────┐   mock | real (stubs)
     │          │  Providers   │   WhatsApp/SMS/voice/agency/legal
     │          └──────────────┘
     │
┌────┴───────┐   REST (FastAPI)   ┌──────────────────────────────┐
│  /api      │◀───────────────────│  React + Vite web (token UI) │
└────────────┘                    └──────────────────────────────┘
```

- **The engine is pure** (`api/app/engine/`): `decide_next_action(account, now, config, ladder)`
  is deterministic, has zero I/O, and is covered branch-by-branch by `tests/test_engine.py`.
  Services adapt it to persistence and dispatch — keeping the crown jewel trivially testable and
  leaving a clean seam to swap in ML later (`engine/buckets.py::assign_bucket`).
- **Compliance is load-bearing**, not a flag: every contactful action passes the gate
  (`engine/compliance.py`), and **every decision is persisted with a human-readable `reason`** to
  the `decisions` table — that string is the compliance story.
- **Auditability**: given any account, `GET /accounts/{id}` reconstructs exactly what we did, when,
  through which channel, and why (attempts ∪ decisions ∪ payments, interleaved).
- **PII masking** by default (`Rah***`, `+91 98****3210`); full values only via `/unmask`, which
  writes `audit_log`.

### Engine rules (canonical, §6)

**Risk buckets** (rule-based MVP, the ML seam): `self_cure · low · medium · high · willful`,
assigned at ingestion from DPD + outstanding + bounce flags.

**Escalation ladders** (per bucket, DB-driven, seeded from defaults):

| Bucket | Ladder (channel → wait-hours) |
|---|---|
| self_cure | whatsapp 72 → sms 48 |
| low | whatsapp 48 → sms 24 → voicebot 24 → agent_call 48 |
| medium | whatsapp 36 → sms 24 → voicebot 24 → agent_call 36 → agency 120 |
| high | whatsapp 24 → sms 12 → agent_call 24 → agency 96 |
| willful | whatsapp 12 → agent_call 24 → agency 72 |

**Decision precedence** (first match wins): terminal→stop · active PTP→wait · DPD≥legal→legal ·
DPD≥agency (no prior agency)→agency · no prior attempt→rung 0 · last promised→24h back-off ·
inside wait window→wait · window closed→next rung · ladder exhausted→agency, else legal.

**Compliance gate** (every contactful action): WhatsApp without consent→fall back to SMS ·
DND blocks sms/voicebot/agent_call (not legal) · calls outside calling hours→defer to next window ·
daily contact cap reached→hold ~12h. Legal notices and agency hand-offs bypass DND/quiet/cap
(they are not direct borrower contact).

---

## Where real providers / ML plug in

- **Channel providers** — `api/app/providers/`. `PROVIDER_MODE=mock` (default) uses
  `mock.py` (probabilistic engagement). `PROVIDER_MODE=real` uses `real.py`, whose adapters raise
  `NotImplementedError` with a TODO naming the intended vendor: WhatsApp→Gupshup/Meta Cloud,
  SMS→Kaleyra/Twilio, voice/dialer→Exotel/Ozonetel, payments→Razorpay/Cashfree.
- **ML risk scoring** — replace the body of `engine/buckets.py::assign_bucket`. The signature is
  the contract; nothing else changes.
- **Scheduler** — `services/worker.py` (APScheduler). The cycle is a pure `run_cycle(db, provider,
  now)` so a Celery/Redis worker can call the same function later.

See `DECISIONS.md` for every locked choice, assumption, and stub.

---

## ML models (Phase 3)

`make train` (after `make simulate`) trains gradient-boosted models on the synthetic history and
batch-scores every account. **ML drives propensity/strategy only** — it never classifies the
regulatory SMA/NPA bucket, never authorises a contact the compliance gate would block, and never
escalates before the regulatory DPD floor. Every score carries SHAP-style **reason codes** written
to the audit log; if a model is missing the engine falls back to rule-based `assign_bucket`.

| Model | Task | Use |
|---|---|---|
| self_cure | classification | suppress spend on accounts that will pay anyway (cost lever) |
| p2p | classification | core prioritisation (pay vs roll-forward) |
| broken_ptp | classification | trust vs keep pressure on an open PTP |
| expected_recovery | regression | legal vs settlement vs write-off for SMA-2/NPA |

Governance: feature importance, a **fairness/bias report** (disparity check + excluded-feature
assertion), drift, and **champion (rule) vs challenger (ML)** holdout uplift — all on the
**Models & insights** console (`/insights`, role-gated). Models are versioned in a registry with
metrics, training window, feature list, and a data hash; promotion/rollback is audited.

## Communications & campaigns (Phase 2F)

Makes outbound comms legally deliverable in India. The bounded `comms` schema adds first-class
**versioned, multilingual templates**, a **DLT/TRAI registry**, and **A/B campaigns** — every send
still passes the 2B compliance gate and is audited.

- **DLT is a hard gate at send.** An SMS template is sendable only when its DLT template id *and*
  header are registered; an unregistered template is **blocked at dispatch** (not warned) and the
  block is audited. WhatsApp requires Meta-style template `approved`/`active` status.
- **Template lifecycle** `draft → submitted → approved → active` (+ `paused`/`rejected`); illegal
  transitions are rejected. New versions supersede the prior current version (immutable history).
- **Campaigns** segment the loan book, split recipients into variants by a **deterministic** weighted
  hash (an account always lands in the same arm), then dispatch through the mock provider with a
  logical throttle. **Consent is re-checked per recipient at send**, so a withdrawal between assign
  and run drops that recipient (`suppressed`, never sent).
- **A/B analytics** report per-arm delivery/engagement/conversion and a winner (conversion, then
  engagement). The **Comms & campaigns** console (`/comms`, role-gated) is the template studio +
  approval queue + DLT registry + campaign analytics. The sim seeds and runs an A/B WhatsApp campaign
  over the SMA-0 segment and surfaces the winning arm.

## Testing

```bash
make test          # backend pytest + frontend lint
make test-engine   # just the pure-engine unit tests (fast, no DB)
cd web && npm run e2e   # Playwright happy-path (needs servers + seed; npx playwright install chromium)
```

- `tests/test_engine.py` — every §6.C precedence branch + every §6.D gate branch (pure, fast).
- `tests/test_api.py` — contract tests on the main endpoints (isolated `*_test` database).
- `tests/test_integration.py` — one account through ingest → escalate → pay → terminal, plus a
  ladder-climb test.
- `tests/test_comms.py` — unregistered SMS template blocked at send (registered → passes), WhatsApp
  approval gate, stable/weighted A/B split, campaign metrics, and consent withdrawal removing a
  recipient mid-campaign with a measurable winner.
- `web/e2e/happy-path.spec.ts` — dashboard renders → open an account → timeline shows escalation.

CI (`.github/workflows/ci.yml`) runs ruff + mypy + alembic + pytest (backend) and the raw-literal
check + eslint + tsc + build (frontend).

---

## Design system

The UI is built strictly on the **Aonami design system** token layer
(`web/src/design/tokens.ts` → CSS variables in `index.css` → Tailwind theme). No component
hardcodes a color hex, font-size, or spacing value — `web/scripts/check-no-raw-literals.mjs`
(wired into `npm run lint`) fails the build if one slips in. Visit `/showcase` for the token board.

---

## Project layout

```
api/                 FastAPI backend
  app/engine/        pure engine (§6) — enums, types, ladders, buckets, compliance, decision
  app/models/        SQLAlchemy models (§5)
  app/providers/     channel adapters: interface + mock + real stubs (§7)
  app/compliance/    bounded compliance & audit service (2B) — gate, hash-chained audit, RBAC
  app/connectors/    connector framework + telephony/NACH/pay-link/LMS (2C)
  app/ml/            ML risk & next-best-action — features, training, scoring, governance (3)
  app/comms/         comms compliance + campaigns (2F) — templates, DLT gate, A/B runner
  app/services/      strategy loader, ingestion, decision cycle, payments, worker, audit
  app/api/           FastAPI routers (§9)
  app/sim/           seed + time-accelerated simulation (§11)
  alembic/           migrations
  tests/             engine + api + integration tests
web/                 React + TS + Vite frontend
  src/design/        design tokens (single source of truth)
  src/components/    primitives bound to tokens + app shell
  src/features/      dashboard, accounts, account-detail, strategy, compliance, showcase
  src/lib/           api client, formatting (INR, masking, dates)
```

---

## Out of scope (stubbed, §16)

Real telephony/messaging/payments; ML scoring (rule-based buckets only); field-agent app; legal
e-court/SARFAESI integration; production auth/SSO; data-residency infra. Each has a clearly
commented seam.
