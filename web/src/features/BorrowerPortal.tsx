import { useState } from 'react';
import { Chip, Eyebrow, KpiCard } from '../components/primitives';
import { inr } from '../lib/format';
import { BackendNote, PageHeader } from './phaseKit';

// Phase 4B — Borrower self-service portal. Real preview of the borrower-facing surface on the same
// token system; representative data until the portal backend + separate borrower auth land.
// Depends on 2E (pay/receipting) — flagged in the backend note.

const CONSENTS = [
  { channel: 'WhatsApp', on: true },
  { channel: 'SMS', on: true },
  { channel: 'Voice call', on: false },
  { channel: 'Email', on: true },
];

export function BorrowerPortal() {
  const [consents, setConsents] = useState(CONSENTS);
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Borrower surface · preview"
        title="Borrower self-service portal"
        intro="A distinct borrower-facing surface on the same token system: see dues, pay, manage NACH mandates, raise and track disputes, and manage channel consent. Self-service deflects contact cost and lifts cure rates — every action respects 2B consent + audit."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard label="Amount due" value={inr(24500)} sub="EMI overdue 8 days" />
        <KpiCard label="Pay by" value="25 Jun" sub="avoid further charges" live />
        <KpiCard label="Loan status" value="Active" sub="Personal loan · AC-2026114" />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="card flex flex-col gap-3">
          <Eyebrow muted>Pay now</Eyebrow>
          <div className="kpi-num text-ink">{inr(24500)}</div>
          <div className="text-sub text-muted">Pay full or part. Instant receipt.</div>
          <div className="flex gap-2">
            <button className="btn btn-primary">Pay full</button>
            <button className="btn btn-outline">Pay part</button>
          </div>
        </div>

        <div className="card flex flex-col gap-3">
          <Eyebrow muted>Auto-pay mandate</Eyebrow>
          <div className="flex items-center gap-2">
            <Chip tone="success">Active</Chip>
            <span className="text-sub text-muted">NACH · HDFC ••4821</span>
          </div>
          <div className="text-sub text-muted">Next debit on the 5th.</div>
          <div className="flex gap-2">
            <button className="btn btn-outline">Update</button>
            <button className="btn btn-ghost">Cancel</button>
          </div>
        </div>

        <div className="card flex flex-col gap-3">
          <Eyebrow muted>Raise a dispute</Eyebrow>
          <div className="text-sub text-muted">
            Wrong amount, already paid, or harassment? Tell us — it routes to the grievance desk.
          </div>
          <div>
            <button className="btn btn-blue">New dispute</button>
          </div>
          <div className="text-mini text-muted">Open: 0 · Resolved: 2</div>
        </div>
      </div>

      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Consent centre — you control how we reach you</Eyebrow>
        </div>
        <div className="flex flex-col">
          {consents.map((c, i) => (
            <div
              key={c.channel}
              className="flex items-center justify-between border-b border-line px-6 py-4 last:border-none"
            >
              <span className="text-ink">{c.channel}</span>
              <button
                className={`btn btn-sm ${c.on ? 'btn-outline' : 'btn-primary'}`}
                onClick={() =>
                  setConsents((cs) => cs.map((x, j) => (j === i ? { ...x, on: !x.on } : x)))
                }
              >
                {c.on ? 'Withdraw' : 'Allow'}
              </button>
            </div>
          ))}
        </div>
      </div>

      <BackendNote
        promptPath="files_coll/phase4b_borrower_portal_prompt.md"
        hints={[
          'Depends on 2E: pay flow needs receipting/settlement — build Settlement first.',
          'Separate auth surface (borrower identity ≠ staff RBAC); never expose staff endpoints to this origin.',
          'Pay + mandate flows reuse 2C connectors; disputes create 2B grievances; consent writes the 2B consent ledger.',
          'Treat the portal as an untrusted client: server-side authorise every action against the borrower’s own account only.',
          'Platform prohibited-action rules still apply — no credential entry, no irreversible action without explicit confirm.',
        ]}
      />
    </div>
  );
}
