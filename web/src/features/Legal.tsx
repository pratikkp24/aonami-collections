import { useState } from 'react';
import { Chip, Eyebrow, KpiCard } from '../components/primitives';
import { inr } from '../lib/format';
import { BackendNote, PageHeader } from './phaseKit';

// Phase 4A — Legal case management. Real console UI; representative data until the `legal` backend
// lands. Depends on 2E (settlement/dues) — flagged in the backend note.

const CASES = [
  { id: 'LC-1042', acc: 'AC-2026203', name: 'M. Das', type: 'Sec 138', stage: 'Hearing', amt: 156000, lawyer: 'Rao & Co', next: '2026-07-02' },
  { id: 'LC-1039', acc: 'AC-2026512', name: 'K. Bose', type: 'SARFAESI', stage: 'Notice sent', amt: 240000, lawyer: 'Mehta Legal', next: '2026-06-30' },
  { id: 'LC-1051', acc: 'AC-2026714', name: 'J. Nair', type: 'Arbitration', stage: 'Filed', amt: 88000, lawyer: 'Rao & Co', next: '2026-07-08' },
  { id: 'LC-1033', acc: 'AC-2026190', name: 'B. Singh', type: 'Lok Adalat', stage: 'Settled', amt: 54000, lawyer: 'Panel — Verma', next: '—' },
];

const STAGE_TONE: Record<string, 'grey' | 'warning' | 'blue' | 'success'> = {
  Filed: 'grey',
  'Notice sent': 'warning',
  Hearing: 'blue',
  Settled: 'success',
};

const TABS = ['Case console', 'Hearing calendar', 'Lawyer panel'] as const;
type Tab = (typeof TABS)[number];

export function Legal() {
  const [tab, setTab] = useState<Tab>('Case console');
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Recovery — legal"
        title="Legal case management"
        intro="Manage the legal recovery track: open and progress cases by type and stage (Sec 138, arbitration, SARFAESI, Lok Adalat), generate notices, schedule hearings, and administer the lawyer panel — all gated and audited."
        actions={<button className="btn btn-primary">Open notice studio</button>}
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <KpiCard label="Open cases" value="31" sub="₹42.6L under legal" />
        <KpiCard label="Hearings this week" value="6" sub="2 adjournment risk" live />
        <KpiCard label="Notices pending" value="9" sub="awaiting dispatch" />
        <KpiCard label="Recovered via legal (YTD)" value={inr(3840000)} />
      </div>
      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button key={t} className={`chip-btn ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>

      {tab === 'Case console' && (
        <div className="card-flat">
          <div className="px-6 pt-6">
            <Eyebrow muted>Cases by type and stage</Eyebrow>
          </div>
          <table className="tbl mt-3">
            <thead>
              <tr>
                <th>Case</th>
                <th>Borrower</th>
                <th>Type</th>
                <th className="right">Amount</th>
                <th>Stage</th>
                <th>Lawyer</th>
                <th>Next date</th>
              </tr>
            </thead>
            <tbody>
              {CASES.map((c) => (
                <tr key={c.id}>
                  <td className="mono text-ink">{c.id}</td>
                  <td className="text-sub text-ink">
                    {c.name}
                    <span className="ml-2 mono text-mini text-muted">{c.acc}</span>
                  </td>
                  <td className="text-sub text-muted">{c.type}</td>
                  <td className="right mono">{inr(c.amt)}</td>
                  <td>
                    <Chip tone={STAGE_TONE[c.stage]}>{c.stage}</Chip>
                  </td>
                  <td className="text-sub text-muted">{c.lawyer}</td>
                  <td className="mono text-mini text-muted">{c.next}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'Hearing calendar' && (
        <div className="card-flat">
          <div className="px-6 pt-6">
            <Eyebrow muted>Upcoming hearings</Eyebrow>
          </div>
          <div className="flex flex-col">
            {CASES.filter((c) => c.next !== '—').map((c) => (
              <div
                key={c.id}
                className="flex items-center justify-between border-b border-line px-6 py-4 last:border-none"
              >
                <span className="text-ink">
                  {c.next} · <span className="text-muted">{c.type}</span>
                </span>
                <span className="mono text-mini text-muted">
                  {c.id} · {c.lawyer}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'Lawyer panel' && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {['Rao & Co', 'Mehta Legal', 'Panel — Verma'].map((l) => {
            const cnt = CASES.filter((c) => c.lawyer === l).length;
            return (
              <div key={l} className="card flex flex-col gap-2">
                <div className="font-medium text-ink">{l}</div>
                <div className="text-sub text-muted">{cnt} active case(s)</div>
                <Chip tone="success">Empanelled</Chip>
              </div>
            );
          })}
        </div>
      )}

      <BackendNote
        promptPath="files_coll/phase4a_legal_case_management_prompt.md"
        hints={[
          'Depends on 2E: legal cases reference settlement/dues state — build Settlement first.',
          'New bounded schema (legal): legal_cases, notices, hearings, lawyer_panel, case_documents.',
          'Stage transitions validated by a state machine (like 2F templates) and audited (actor + reason).',
          'Notice generation reuses the 2F template/approval pattern; documents stored by reference, access-controlled.',
          'RBAC: a legal-officer capability set; PII masked for panel lawyers outside their assigned cases.',
        ]}
      />
    </div>
  );
}
