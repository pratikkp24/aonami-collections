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
