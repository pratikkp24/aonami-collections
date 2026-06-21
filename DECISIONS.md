# DECISIONS.md — Aonami Collections MVP

Running log of every locked choice, assumption, and stub. Append-only.

## Locked stack

| Area | Choice | Why |
|---|---|---|
| Backend | Python 3.12 (runs on 3.13), FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2 | Per spec §3. |
| DB | PostgreSQL 16 | Per spec §3. |
| Scheduler / async | **APScheduler (in-process), Postgres as source of truth, no Redis** | Per spec §3 we must pick one and justify. APScheduler runs the decision cycle in the worker process with zero broker infra, so a clean clone needs only Postgres in docker. The simulation harness (§11) calls the *same* pure cycle function directly with a virtual clock — no queue round-trip — which keeps `make simulate` deterministic and fast. The `decisions`/`attempts`/`audit_log` rows are the durable outbox; re-running a cycle is idempotent. Celery+Redis would add a broker and worker topology we don't need at MVP scale and would make the time-accelerated sim harder to drive deterministically. Seam left to swap in Celery later: the cycle is a pure service function (`run_cycle`) invoked by whatever scheduler. |
| Frontend | React + TypeScript + Vite, Tailwind, TanStack Query, React Router, Recharts | Per spec §3. |
| Backend tooling | ruff + black + mypy + pytest | Per spec §3. |
| Frontend tooling | eslint + prettier + tsc + Playwright | Per spec §3. |
| Run | `docker compose` (postgres only) + `make dev/seed/simulate` | Per spec §3/§4. |

## Repo location

Created at `/Users/pratikkumar/Desktop/aonami-collections`, alongside the other Aonami
projects (`aonami-crate`, `Aonami-Agents`, …). The build prompt was pasted from the trav
marketing workspace but this is an Aonami product, so it lives in the Aonami neighbourhood.

## Design system

- Source of truth read in full from `/Users/pratikkumar/Desktop/Aonami-Agents/aonami-design-system.md`
  (the spec referenced this path; the design doc's own §13 lists `/Users/pratikkumar/Downloads/...`
  as a mirror — we used the Aonami-Agents copy as instructed).
- All tokens reproduced in `web/src/design/tokens.ts` + mirrored into `web/tailwind.config.ts` theme.
- A raw-literal lint check (`web/scripts/check-no-raw-literals.mjs`, wired into `npm run lint`)
  fails the build on hardcoded hex / px font-size / arbitrary spacing in `web/src/**`.

## Engine spec

- `collections_orchestration_engine.py` was **not** present in the working dir or on disk
  (searched Desktop + Downloads). Implemented §6 of the build prompt verbatim instead.
  The engine is pure (`api/app/engine/decision.py`) — no DB, no network, fully unit-tested.

## Assumptions (chosen defaults — change freely)

1. **Risk-bucket thresholds** (`assign_bucket`, the ML seam) — rule-based MVP:
   - `outstanding`/ticket bands: small `< ₹25,000`, large `≥ ₹2,00,000`.
   - `willful`: explicitly flagged willful (ingest `willful=true`) OR large ticket with
     `bounce_count >= 2` and `dpd >= 30` (capacity-to-pay proxy).
   - `self_cure`: `dpd <= 7` and small ticket and `bounce_count == 0`.
   - `low`: `dpd <= 15`.
   - `medium`: `dpd <= 45`.
   - `high`: everything else (`dpd > 45`) not already willful.
   - Order: willful flag → self_cure → low → medium → high, evaluated against DPD ascending.
2. **Daily contact cap** counts only *contactful* channels (whatsapp/sms/voicebot/agent_call);
   legal notices and `wait`/`stop` never consume the cap.
3. **`contacts_today`** resets at local (lender-region) midnight. MVP treats the clock as a single
   `now` passed into the cycle; reset is handled by the cycle service when the date rolls.
4. **PTP back-off** (§6.C rule 6) fires when the *most recent* attempt has `promised=true` and no PTP
   date was captured; if a PTP date exists, rule 2 takes precedence.
5. **Agency/legal overrides** route *through* the compliance gate, but legal notices are exempt from
   DND and quiet-hours blocks (they are notices, not calls) — per §6.D.
6. **Quiet hours** compared against `now` in the lender's local wall-clock (naive local time in MVP;
   real tz handling is a TODO seam in `compliance.py`).
7. **Masking**: name → first 3 chars + `***`; phone → `+91 98****3210` (country+first2 … last4).
   Full values only via `/unmask`, which writes `audit_log`.

## Stubs / TODOs (not built, seams left)

- Real provider adapters (`providers/real.py`) raise `NotImplementedError` with the intended
  vendor named: WhatsApp→Gupshup/Meta Cloud, SMS→Kaleyra/Twilio, voice→Exotel/Ozonetel,
  payments→Razorpay/Cashfree. Selected by `PROVIDER_MODE=mock|real`.
- ML risk scoring — `assign_bucket()` is the single swap point.
- Auth/SSO, data-residency infra, field-agent app, legal e-court/SARFAESI — out of scope (§16).
- Multi-tenant isolation is `lender_id` scoping only.

---

## Phase 2A — Indian delinquency regime + flow analytics

Locked choices and assumptions (branch `phase-2a-delinquency-analytics`).

1. **Delinquency regime** — RBI SMA/NPA: `current(0) · sma_0(1-30) · sma_1(31-60) · sma_2(61-90)
   · npa(>90)`. NPA sub-class by time-in-NPA: `sub_standard(<12mo) · doubtful(≥12mo) · loss`.
   Thresholds are per-product (`product_config`), default 30/60/90. Pure logic in
   `engine/delinquency.py`; the legacy `risk_bucket` is retained as a secondary propensity signal
   that still feeds `assign_bucket` (the ML seam).
2. **DPD basis** — measured from `delinquency_since` (the oldest-unpaid-due anchor), computed at
   day-end as `snapshot_date - delinquency_since`. Set at ingest to `today - dpd`; advanced ~30d on
   a partial cure; cleared on full payment. (A full amortization schedule is a later seam.)
3. **Borrower-level classification** — accounts belong to a `borrower` (grouped at ingest by
   `borrower_ref`, else by phone). The day-end stamps every facility with the borrower's WORST
   facility bucket; `borrower.worst_bucket` holds the rollup.
4. **Cure asymmetry** — `recompute_bucket` is the fixpoint: SMA de-escalates with DPD; an NPA
   upgrades to current ONLY on full clearance (`outstanding == 0`); a partial payment never
   upgrades an NPA; `written_off` is sticky.
5. **Day-end job** (`services/dayend.py`) — idempotent (recompute is a fixpoint; snapshot is
   delete-by-date then insert). It does NOT reset the per-day flags (`paid_today`/`contacted_today`)
   — those reset at the next calendar day's first cycle — so re-running a date is identical.
   Classification is an EOD batch whose buckets feed the *next* day's cycles (a realistic 1-day lag).
6. **Ladder selection now keys off `delinquency_bucket`** (not `risk_bucket`). DB-driven via
   `strategy_rungs.delinquency_bucket`. Default intensity: current/sma_0 digital → sma_1 + voice/call
   → sma_2 field + pre-legal → npa agent/agency/legal (digital suppressed). The pure engine signature
   is unchanged; only the resolver/cycle pick the ladder by bucket.
7. **`account_state_daily`** is the analytics spine and future ML training set — one row per account
   per day. All flow metrics derive from comparing snapshots.
8. **Analytics assumptions** — NPA-formation is summed across *consecutive* snapshots (counts each
   account's first NPA crossing once), not just first-vs-last. **Net NPA** uses an assumed provision
   coverage ratio of **50%** (`DEFAULT_PROVISION_COVERAGE`), documented in `analytics.py`. PTP
   fulfilment is computed from the `lifecycle_state` (kept vs broken) resolved across days, not a
   single snapshot row.
9. **Simulation replays from a clean start** — the harness clears ingest-time opening buckets before
   the first day-end so accounts classify non-stickily from their start-date DPD and genuinely roll
   forward (producing real NPA formation), rather than being locked NPA by the back-dated seed.
10. **Seeder reuses a stable lender id** (keeps the Lender row on re-seed) so the UI's hardcoded
    `LENDER_ID = 1` keeps working.

Phase 2A out-of-scope (later phases, seams left): compliance/audit hardening (2B), real
connectors/telephony/NACH/LMS (2C), ML scoring (3). The `account_state_daily` table is the
designated feed for the future ML model; `assign_bucket` remains the swap point.

---

## Phase 2B — Bounded Compliance & Audit service

Branch `phase-2b-compliance-audit`.

1. **Bounded service** — new `api/app/compliance/` package with its own `compliance` Postgres
   schema, own router, own interface (`ComplianceGate`). The engine/cycle never read compliance
   tables directly; they call `ComplianceGate.evaluate(...)` and `has_consent(...)`. This is the
   extraction seam and the separation-of-duties boundary.
2. **ComplianceGate is the authority.** The pure engine keeps its fast pre-filter (for parity with
   Phase-1 tests), but the cycle calls the DB-backed gate before *every* dispatch and enforces its
   verdict (allow/defer/block). Checks (§4 order): third-party, consent (ledger), DND, quiet-date,
   calling window, grievance hold, female-agent, frequency cap. **Every evaluation is audited.**
3. **Consent** is sourced through the gate interface. The gate reads the consent *ledger* (latest
   entry per borrower+channel+purpose); with no ledger entry it bridges to the Phase-1
   `consent_whatsapp` flag (WhatsApp) / opt-in-off (email) / transactional-on (sms/voice/legal).
   A WhatsApp withdrawal makes the engine fall back to SMS (not a hard block) — per spec.
4. **Tamper-evident audit log** — `compliance.audit_log`, append-only, per-lender hash chain
   (`entry_hash = SHA256(prev_hash + canonical_payload)`). `services/audit.py` bridges all Phase-1
   call sites into it; the Phase-1 `public.audit_log` rows were migrated into the chain by the
   migration. `GET /audit/verify` re-walks and reports the first broken link. Single-process append
   is serialized by flush ordering; a multi-writer deploy would take a per-lender advisory lock
   before reading the head (seam).
5. **RBAC / actor identity** — minimal: an `X-Actor-User` header carries the user id (full SSO is a
   later seam). Roles → capability sets enforce separation of duties: senders
   (`telecaller`/`field_agent`) can never configure policy, manage RBAC, or run reports.
6. **DPDP** — erasure redacts borrower/account PII in place while the audit chain stays valid (we
   record THAT an erasure happened, never mutate audit rows). Access export dumps the borrower's
   data + history. Data-localization (India region) is asserted in config/README; breach workflow
   is a 72h-timer stub.
7. **Female-borrower rule** — gender isn't in the loan data, so the cycle derives a pseudo-gender
   from the first name and passes `female_agent_available=True` (the dialer routes to a female
   agent); the rule's block path is exercised by the gate tests. Real gender is a data seam.
8. **Reports** — RBI audit pack, exception report, per-account timeline; JSON (printable/PDF view
   on the console). Quiet-date calendar is manual config (auto-sourcing is out of scope).

Phase 2B out-of-scope (seams): real recording storage/transcription (pointers only), full SSO/IdP,
real connectors + real breach delivery (Phase 2C), auto festival/quiet-date calendar.

---

## Phase 2C — Connector framework + telephony / NACH / LMS

Branch `phase-2c-connectors`.

1. **Framework** — `api/app/connectors/` with its own `connectors` Postgres schema: a `Connector`
   protocol + registry keyed by `(connector_type, vendor)`, an integration **gateway** (idempotency
   via `connector_calls.idempotency_key`, retry → dead-letter, per-vendor in-memory circuit breaker,
   correlation-id logging), an encrypted **credential store** (Fernet key derived from
   `CONNECTOR_SECRET_KEY`; secrets are write-only, never returned/logged), and a signed **webhook
   ingress** (HMAC-SHA256, dedupe by `(vendor,event_id)`).
2. **Canonical schema** — `CanonicalLoan/Borrower/Payment/Event`; adapters map vendor payloads
   to/from these so the engine/compliance/analytics never see vendor specifics. **Source-of-truth
   precedence**: LMS owns balances/schedules/classification; the platform owns dispositions/PTPs/
   settlements — a stale push never overwrites a newer balance (`lms_service.apply_loan_update`).
3. **Keyless by default** — `CONNECTOR_MODE=sandbox|live`. Every adapter ships a sandbox impl; the
   `live` branch raises `NotImplementedError` naming the vendor. Sandbox NACH is **deterministic**
   for the demo: attempt 1 bounces `INSUFFICIENT_FUNDS` (retriable), the re-presentation succeeds.
4. **NACH (the centerpiece)** — mandate registry + table-driven return-code classification
   (`nach_return_codes`, retriable vs terminal) + re-presentation scheduling on a salary-cycle date
   (`SALARY_OFFSET_DAYS=5`, capped at `MAX_REPRESENT=2`); a successful debit reconciles via
   `record_payment` (source `nach`) → Phase-2A cure. Driven by a daily NACH pass in the sim/cycle
   rather than woven into the contact ladder (no new `Channel` enum value — documented seam).
5. **Telephony** wired into the cycle: a dispatched voice action goes through the gateway and pushes
   the call recording's pointer to `compliance.recordings` (mandatory). Number masking via a virtual
   exophone (sandbox value). The compliance gate (2B) approves before any dispatch.
6. **Pay-link** webhook → `record_payment`. **LMS** Finflux sandbox + a generic CSV/REST fallback
   (the universal on-ramp) with delta/full sync runs logged. **Bureau + AA** are interface + sandbox
   stubs with vendor TODOs.
7. **Security** — webhooks reject unsigned/invalid; inbound payloads are treated as untrusted data
   (validated/normalised, never executed); credentials/PII never in URLs or logs.

Phase 2C out-of-scope (seams): full bureau/AA, more LMS adapters, real-time streaming sync,
recording storage/transcription, ML scoring (Phase 3) — but the canonical event/payment stream is
kept clean for training.

---

## Phase 3 — ML risk & next-best-action

Branch `phase-3-ml`. `api/app/ml/` package, own `ml` Postgres schema.

1. **Hard boundaries (structural, not comments).** ML drives the PROPENSITY/strategy layer only.
   The regulatory SMA/NPA bucket (2A) stays deterministic; the compliance gate (2B) always has
   final say; ML can only *reduce* contact (self-cure suppression) or re-tier `risk_bucket` — it
   can never authorise a blocked contact or escalate before the DPD floor. `should_suppress` is
   bounded to early buckets below the agency threshold; tests assert it.
2. **Library** — scikit-learn `HistGradientBoosting` (GBT) instead of LightGBM/XGBoost to keep the
   stack keyless/lightweight; drop-in later. **Reason codes** are a SHAP-style attribution
   (global permutation importance × per-account feature deviation from the training mean); real
   SHAP is a documented swap. Reason codes persist with the score and are written to the 2B audit
   log (`ml_scored` event) so every treatment is explainable.
3. **No protected features.** `EXCLUDED_FEATURES` (gender/religion/caste + proxies + PII) are
   asserted absent from `FEATURE_COLUMNS` (`assert_no_protected_features`, tested). Region IS a
   feature but the fairness report flags it (it shows 2.3× disparity on the synthetic data → the
   bias check correctly fails; a real pipeline would drop/mitigate it — config seam).
4. **Point-in-time correctness.** `features.py` uses only data dated `< as_of`; `labels.py` uses a
   future window `>= as_of`. A leakage test asserts a future snapshot never changes as-of features.
   Temporal (time-based) train/val split, never random.
5. **Label windows** — self_cure: cured (`current`) within 21d with ≤1 contact; p2p: paid within
   14d; broken_ptp: open-PTP not honoured within 14d; expected_recovery: amount recovered over 21d.
6. **Registry** — small custom table (`model_registry`) + pickled artefacts (instead of MLflow) with
   metrics, training window, feature list, and a data hash; `promoted`/`is_champion` flags; every
   promotion audited. `MIN_ROWS=40` data-sufficiency floor; below it (or no model) the engine falls
   back to rule-based `assign_bucket` (cold-start, also the permanent challenger baseline).
7. **Champion/challenger** — a deterministic holdout split (configurable, default 20% control) plus
   the demonstrable lever: the self-cure cohort's high cure rate at low contact → projected
   contact-cost reduction. The holdout A/B on the *uniform* historical sim is near-noise and labelled
   retrospective; a true online A/B (strategy branched per group during the sim) is a seam.
8. **Drift** — mechanism in place (`drift_report`, PSI proxy vs training means); a scheduled job
   would populate current population means (seam).
9. **Models** — self_cure, p2p, broken_ptp (classification), expected_recovery (regression) are
   trained; NBA channel/time is framed as response-propensity derived from p2p + engagement features
   and the compliance-permitted channel set (full per-channel uplift/bandit is a Phase-3+ seam).

Phase 3 out-of-scope (seams): deep learning/LLM, managed feature platform, auto-retraining triggers,
online bandits, causal treatment-effect modelling beyond the holdout.

## Phase 2F — Communications compliance + campaign management

Goal: make outbound comms legally deliverable in India and run consent-checked A/B campaigns. New
bounded `comms` schema (5 tables); every send still passes the 2B ComplianceGate and is audited.

1. **DLT/TRAI is a hard gate, enforced at send.** `comms/templates.py::is_sendable` is the single
   authority: an SMS template is sendable only when its DLT *template id* AND *header* are both
   registered (`dlt_registrations`, `is_registered`). An unregistered SMS template is blocked at
   `run_campaign` time and the block is audited (`comms_blocked`) — never a soft warning. WhatsApp
   requires lifecycle status `approved`/`active` (Meta template approval), not DLT.
2. **First-class versioned templates.** `templates` carries `(template_key, version, is_current)`;
   `create_template` supersedes the prior current version rather than mutating it, so history is
   immutable. Multilingual via `language`; `bucket`/`purpose` scope reuse. Lifecycle
   `draft→submitted→approved→active` (+`paused`/`rejected`) validated by `_TRANSITIONS`; illegal
   transitions raise. The approval queue is just templates in `submitted` — the console's lifecycle
   action column doubles as that queue.
3. **Campaigns = segment + variants + recipients.** `_segment_accounts` filters the Account book
   (bucket/product/region/dpd range); each recipient is assigned a variant by a **deterministic**
   weighted split (`md5(account_id) % total_weight`) so an account always lands in the same arm and
   re-assignment is idempotent. `assign` and `run` are separate steps.
4. **Consent re-checked at send.** `run_campaign` re-evaluates `ComplianceGate.has_consent` per
   recipient at dispatch — a withdrawal between assignment and run drops the recipient
   (`status=suppressed`, never sent), demonstrated in the sim and tests. Counts returned:
   `{sent, suppressed_consent, blocked_template}`.
5. **A/B outcomes feed analytics.** `ab_results` reports per-arm delivery/engagement/conversion and
   picks a winner by conversion rate, then engagement. Outcomes are persisted on recipients so the
   data is available to 2A analytics and the Phase-3 NBA response-propensity features.
6. **Sandbox sends.** Dispatch uses the keyless mock `providers.get_provider`; throttle
   (`throttle_per_min`) is modelled logically, no real sleeping, no real SMS/WhatsApp keys.

Phase 2F seams: real DLT/Meta API submission + status polling (sandbox auto-registers), per-locale
template rendering library, true online throttling/rate-limit backpressure, send-time-optimisation
and per-channel uplift bandits (framed in Phase 3).
