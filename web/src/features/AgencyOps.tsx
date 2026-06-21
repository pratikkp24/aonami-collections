import { useState } from 'react';
import { Chip, Eyebrow, KpiCard } from '../components/primitives';
import { inr, pct } from '../lib/format';
import { BackendNote, PageHeader } from './phaseKit';

// Phase 2D — Agency & field operations. Real console UI; data is representative until the `agency`
// backend lands (allocation, dispositions, field receipts, commissions).

const AGENCIES = [
  { name: 'Pinnacle Recovery', region: 'West', agents: 14, allocated: 320, recovered: 1840000, dra: 'valid', kept: 0.62 },
  { name: 'Sentinel Collections', region: 'North', agents: 9, allocated: 210, recovered: 990000, dra: 'expiring', kept: 0.54 },
  { name: 'In-house desk', region: 'All', agents: 22, allocated: 540, recovered: 3120000, dra: 'valid', kept: 0.71 },
];

const QUEUE = [
  { acc: 'AC-2026114', name: 'R. Khanna', bucket: 'sma_1', dpd: 38, amt: 24500, score: 0.81, last: 'No answer' },
  { acc: 'AC-2026098', name: 'S. Iyer', bucket: 'sma_0', dpd: 12, amt: 8200, score: 0.74, last: 'PTP broken' },
  { acc: 'AC-2026203', name: 'M. Das', bucket: 'sma_2', dpd: 71, amt: 156000, score: 0.69, last: 'Callback 4pm' },
  { acc: 'AC-2026077', name: 'A. Pillai', bucket: 'sma_1', dpd: 45, amt: 41000, score: 0.66, last: 'Wrong number' },
];

const DISPOSITIONS = ['PTP', 'Callback', 'No answer', 'Wrong number', 'Refused', 'Paid', 'Dispute'];

const TABS = ['Allocation', 'Telecaller workspace', 'Scorecards'] as const;
type Tab = (typeof TABS)[number];

export function AgencyOps() {
  const [tab, setTab] = useState<Tab>('Allocation');
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Field operations"
        title="Agency & field ops"
        intro="Allocate accounts to in-house and external agencies, work a prioritised telecaller queue fed by the dialer, and track agency performance. Agencies see only allocated, PII-masked cases; every disposition is audited."
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <KpiCard label="Allocated accounts" value="1,070" sub="across 3 agencies" />
        <KpiCard label="Active agents" value="45" sub="9 on field today" />
        <KpiCard label="PTP kept rate" value="64%" sub="rolling 30 days" />
        <KpiCard label="Recovered (MTD)" value={inr(5950000)} live />
      </div>
      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button key={t} className={`chip-btn ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>
      {tab === 'Allocation' && <Allocation />}
      {tab === 'Telecaller workspace' && <Telecaller />}
      {tab === 'Scorecards' && <Scorecards />}
      <BackendNote
        promptPath="files_coll/phase2d_agency_field_operations_prompt.md"
        hints={[
          'New bounded schema (agency): agencies, agency_users, allocations, dispositions, field_receipts, commissions.',
          'Telecaller queue = accounts ordered by Phase-3 score; screen-pop consumes the 2C dialer connector.',
          'PTP/disposition writes update 2A account states and audit via app/services/audit.py.',
          'RBAC: agency-scoped capability + row-level filter so an agency sees only allocated, PII-masked cases.',
        ]}
      />
    </div>
  );
}

function Allocation() {
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>Allocation by agency</Eyebrow>
      </div>
      <table className="tbl mt-3">
        <thead>
          <tr>
            <th>Agency</th>
            <th>Region</th>
            <th className="right">Agents</th>
            <th className="right">Allocated</th>
            <th className="right">Recovered</th>
            <th>DRA cert</th>
            <th className="right">PTP kept</th>
          </tr>
        </thead>
        <tbody>
          {AGENCIES.map((a) => (
            <tr key={a.name}>
              <td className="text-ink">{a.name}</td>
              <td className="text-sub text-muted">{a.region}</td>
              <td className="right mono">{a.agents}</td>
              <td className="right mono">{a.allocated}</td>
              <td className="right mono">{inr(a.recovered)}</td>
              <td>
                <Chip tone={a.dra === 'valid' ? 'success' : 'warning'}>
                  {a.dra === 'valid' ? 'Valid' : 'Expiring'}
                </Chip>
              </td>
              <td className="right mono text-ink">{pct(a.kept)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Telecaller() {
  const [active, setActive] = useState(QUEUE[0].acc);
  const current = QUEUE.find((q) => q.acc === active) ?? QUEUE[0];
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1.2fr_1fr]">
      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Work queue — prioritised by risk score</Eyebrow>
        </div>
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>Account</th>
              <th>Bucket</th>
              <th className="right">DPD</th>
              <th className="right">Amount</th>
              <th className="right">Score</th>
            </tr>
          </thead>
          <tbody>
            {QUEUE.map((q) => (
              <tr
                key={q.acc}
                className={`list-row ${active === q.acc ? 'row-active' : ''}`}
                onClick={() => setActive(q.acc)}
              >
                <td className="mono text-ink">{q.acc}</td>
                <td>
                  <Chip tone="grey">{q.bucket.toUpperCase()}</Chip>
                </td>
                <td className="right mono">{q.dpd}</td>
                <td className="right mono">{inr(q.amt)}</td>
                <td className="right mono text-ink">{q.score.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card flex flex-col gap-4">
        <Eyebrow muted>Screen-pop · {current.acc}</Eyebrow>
        <div className="text-lead text-ink">{current.name}</div>
        <div className="grid grid-cols-2 gap-3 text-sub">
          <Info label="Outstanding" value={inr(current.amt)} />
          <Info label="DPD" value={String(current.dpd)} />
          <Info label="Bucket" value={current.bucket.toUpperCase()} />
          <Info label="Last outcome" value={current.last} />
        </div>
        <div>
          <div className="eyebrow-muted mb-2">Disposition</div>
          <div className="flex flex-wrap gap-2">
            {DISPOSITIONS.map((d) => (
              <button key={d} className="chip-btn">
                {d}
              </button>
            ))}
          </div>
        </div>
        <div className="flex gap-2">
          <button className="btn btn-primary">Save & next account</button>
          <button className="btn btn-outline">Schedule callback</button>
        </div>
      </div>
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col">
      <span className="eyebrow-muted">{label}</span>
      <span className="mono text-ink">{value}</span>
    </div>
  );
}

function Scorecards() {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
      {AGENCIES.map((a) => (
        <div key={a.name} className="card flex flex-col gap-3">
          <div className="font-medium text-ink">{a.name}</div>
          <div className="flex items-center justify-between text-sub">
            <span className="text-muted">PTP kept</span>
            <span className="mono text-ink">{pct(a.kept)}</span>
          </div>
          <div className="flex items-center justify-between text-sub">
            <span className="text-muted">Recovered</span>
            <span className="mono text-ink">{inr(a.recovered)}</span>
          </div>
          <div className="flex items-center justify-between text-sub">
            <span className="text-muted">Per agent</span>
            <span className="mono text-ink">{inr(Math.round(a.recovered / a.agents))}</span>
          </div>
          <Chip tone={a.kept > 0.6 ? 'success' : 'warning'}>
            {a.kept > 0.6 ? 'On target' : 'Below target'}
          </Chip>
        </div>
      ))}
    </div>
  );
}
