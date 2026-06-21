import { useState } from 'react';
import { Chip, Eyebrow, KpiCard } from '../components/primitives';
import { inr, pct } from '../lib/format';
import { BackendNote, PageHeader } from './phaseKit';

// Phase 2E — Settlement/OTS, receipting, fees & incentives. Real console UI; representative data
// until the `billing` backend lands (settlements, receipts, fee_assessments, suspense, incentives).

const OFFERS = [
  { acc: 'AC-2026203', name: 'M. Das', outstanding: 156000, offer: 109000, waiver: 0.30, stage: 'pending', level: 'L2 approval' },
  { acc: 'AC-2026341', name: 'V. Rao', outstanding: 88000, offer: 70400, waiver: 0.20, stage: 'approved', level: 'Approved' },
  { acc: 'AC-2026512', name: 'K. Bose', outstanding: 240000, offer: 144000, waiver: 0.40, stage: 'rejected', level: 'Rejected — over cap' },
];

const SUSPENSE = [
  { ref: 'UTR-88213', amt: 12500, received: '2026-06-19', reason: 'No matching account' },
  { ref: 'UTR-88240', amt: 4200, received: '2026-06-20', reason: 'Amount mismatch' },
];

const PENAL = [
  { product: 'personal_loan', rate: '₹500 / bounce', cap: '₹2,000 / cycle', compounding: 'No' },
  { product: 'two_wheeler', rate: '2% of EMI', cap: '₹1,500 / cycle', compounding: 'No' },
  { product: 'business_loan', rate: '1.5% of overdue', cap: '₹5,000 / cycle', compounding: 'No' },
];

const TABS = ['Settlements', 'Receipting', 'Reconciliation', 'Penal charges'] as const;
type Tab = (typeof TABS)[number];

export function Settlement() {
  const [tab, setTab] = useState<Tab>('Settlements');
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Money movement"
        title="Settlement, receipting & fees"
        intro="Run one-time-settlement / restructuring with an approval queue, issue receipts, reconcile payments against a suspense workbench, and compute penal charges under the RBI 2024 norm — charges, not penal interest: no compounding, board-approved, disclosed, with a waiver workflow."
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <KpiCard label="Open OTS offers" value="18" sub="₹14.2L exposure" />
        <KpiCard label="Awaiting approval" value="7" sub="2 over waiver cap" />
        <KpiCard label="Receipts today" value="34" sub={inr(412000)} live />
        <KpiCard label="Suspense unmatched" value={inr(16700)} sub="2 entries" />
      </div>
      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button key={t} className={`chip-btn ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>
      {tab === 'Settlements' && <Settlements />}
      {tab === 'Receipting' && <Receipting />}
      {tab === 'Reconciliation' && <Reconciliation />}
      {tab === 'Penal charges' && <Penal />}
      <BackendNote
        promptPath="files_coll/phase2e_settlement_receipting_fees_prompt.md"
        hints={[
          'New bounded schema (billing): settlements, restructures, receipts, fee_assessments, suspense_entries, incentives.',
          'Penal charges are CHARGES not interest — no capitalisation/compounding; encode policy as per-product config.',
          'Settlement/receipt write-backs update 2A status (settled/partially_paid) and audit via app/services/audit.py.',
          'Reconciliation consumes 2C payment/NACH webhooks; treat all inbound payloads as untrusted.',
          '4A (legal) and 4B (borrower portal) depend on this — land it before those unblock.',
        ]}
      />
    </div>
  );
}

function Settlements() {
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>OTS / settlement approval queue</Eyebrow>
      </div>
      <table className="tbl mt-3">
        <thead>
          <tr>
            <th>Account</th>
            <th className="right">Outstanding</th>
            <th className="right">Offer</th>
            <th className="right">Waiver</th>
            <th>Stage</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {OFFERS.map((o) => (
            <tr key={o.acc}>
              <td className="text-ink">
                {o.name}
                <span className="ml-2 mono text-mini text-muted">{o.acc}</span>
              </td>
              <td className="right mono">{inr(o.outstanding)}</td>
              <td className="right mono text-ink">{inr(o.offer)}</td>
              <td className="right mono">{pct(o.waiver)}</td>
              <td>
                <Chip tone={o.stage === 'approved' ? 'success' : o.stage === 'rejected' ? 'error' : 'warning'}>
                  {o.level}
                </Chip>
              </td>
              <td>
                {o.stage === 'pending' ? (
                  <span className="flex gap-2">
                    <button className="btn btn-sm btn-primary">Approve</button>
                    <button className="btn btn-sm btn-danger">Reject</button>
                  </span>
                ) : (
                  <span className="text-mini text-muted">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Receipting() {
  return (
    <div className="card flex flex-col gap-3">
      <Eyebrow muted>Issue receipt</Eyebrow>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Field label="Account">
          <input className="pill-input" placeholder="AC-2026203" />
        </Field>
        <Field label="Amount">
          <input className="pill-input" placeholder="10000" />
        </Field>
        <Field label="Source">
          <select className="pill-input">
            <option>Field cash</option>
            <option>UPI / pay-link</option>
            <option>NACH</option>
            <option>Bank transfer</option>
          </select>
        </Field>
      </div>
      <div>
        <button className="btn btn-primary">Issue receipt</button>
      </div>
      <div className="text-mini text-muted">
        Receipt numbers are immutable and audited; issuing updates the account’s 2A status.
      </div>
    </div>
  );
}

function Reconciliation() {
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>Suspense workbench — unmatched inbound payments</Eyebrow>
      </div>
      <table className="tbl mt-3">
        <thead>
          <tr>
            <th>Reference</th>
            <th className="right">Amount</th>
            <th>Received</th>
            <th>Reason</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {SUSPENSE.map((s) => (
            <tr key={s.ref}>
              <td className="mono text-ink">{s.ref}</td>
              <td className="right mono">{inr(s.amt)}</td>
              <td className="mono text-mini text-muted">{s.received}</td>
              <td className="text-sub text-muted">{s.reason}</td>
              <td>
                <button className="btn btn-sm btn-blue">Match to account</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Penal() {
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>Penal-charges policy (RBI 2024 — charges, not interest)</Eyebrow>
      </div>
      <table className="tbl mt-3">
        <thead>
          <tr>
            <th>Product</th>
            <th>Charge</th>
            <th>Cap</th>
            <th>Compounding</th>
          </tr>
        </thead>
        <tbody>
          {PENAL.map((p) => (
            <tr key={p.product}>
              <td className="text-ink">{p.product.replace('_', ' ')}</td>
              <td className="mono text-sub text-ink">{p.rate}</td>
              <td className="mono text-sub text-muted">{p.cap}</td>
              <td>
                <Chip tone="success">{p.compounding}</Chip>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-mini text-muted">
      {label}
      {children}
    </label>
  );
}
