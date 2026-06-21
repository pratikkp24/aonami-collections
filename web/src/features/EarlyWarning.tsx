import { Chip, Eyebrow, KpiCard } from '../components/primitives';
import { inr, pct } from '../lib/format';
import { BackendNote, PageHeader } from './phaseKit';

// Phase 3B — Early Warning System (pre-due). Real console UI; representative data until the pre-due
// label/feature view + scoring cadence land (reuses Phase-3 training/serving/explainability).

const WATCHLIST = [
  { acc: 'AC-2026611', name: 'P. Menon', due: '2026-06-25', risk: 0.78, amt: 31000, reasons: ['AA inflow ↓ 42%', 'Prior bounce'] },
  { acc: 'AC-2026703', name: 'D. Shah', due: '2026-06-26', risk: 0.71, amt: 19500, reasons: ['Bureau DPD on other loan', 'Salary delay'] },
  { acc: 'AC-2026588', name: 'N. Reddy', due: '2026-06-24', risk: 0.66, amt: 72000, reasons: ['Utilisation spike', 'New enquiry'] },
  { acc: 'AC-2026640', name: 'T. Joseph', due: '2026-06-27', risk: 0.61, amt: 8800, reasons: ['First-time risk uptick'] },
];

export function EarlyWarning() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Predictive"
        title="Early warning system"
        intro="Predict delinquency before the due date and intervene early. Reuses the Phase-3 pipeline on pre-due features (incl. Account-Aggregator cash-flow and bureau signals via 2C) to build a watchlist with reason codes and to measure rolls prevented vs a control group."
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <KpiCard label="Pre-due watchlist" value="146" sub="next 7 days" live />
        <KpiCard label="High risk (>0.7)" value="38" sub="₹11.4L at risk" />
        <KpiCard label="Rolls prevented (MTD)" value="64" sub="vs control cohort" />
        <KpiCard label="Intervention cost / save" value={inr(180)} sub="blended" />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="card flex flex-col gap-2">
          <Eyebrow muted>Intervention impact</Eyebrow>
          <div className="kpi-num text-ink">+19 pts</div>
          <div className="text-sub text-muted">
            Pre-due nudge cohort cured before due at <span className="text-ink">61%</span> vs control{' '}
            <span className="text-ink">42%</span>.
          </div>
        </div>
        <div className="card-flat lg:col-span-2">
          <div className="px-6 pt-6">
            <Eyebrow muted>Pre-due watchlist — likely to miss the next due date</Eyebrow>
          </div>
          <table className="tbl mt-3">
            <thead>
              <tr>
                <th>Account</th>
                <th>Due</th>
                <th className="right">Amount</th>
                <th className="right">Risk</th>
                <th>Top reasons</th>
              </tr>
            </thead>
            <tbody>
              {WATCHLIST.map((w) => (
                <tr key={w.acc}>
                  <td className="text-ink">
                    {w.name}
                    <span className="ml-2 mono text-mini text-muted">{w.acc}</span>
                  </td>
                  <td className="mono text-mini text-muted">{w.due}</td>
                  <td className="right mono">{inr(w.amt)}</td>
                  <td className="right mono text-ink">{pct(w.risk)}</td>
                  <td>
                    <span className="flex flex-wrap gap-1">
                      {w.reasons.map((r) => (
                        <Chip key={r} tone="grey">
                          {r}
                        </Chip>
                      ))}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <BackendNote
        promptPath="files_coll/phase3b_early_warning_system_prompt.md"
        hints={[
          'Add a pre_due label + feature view in app/ml (point-in-time correct, < as_of only); reuse training/serving.',
          'Score on a pre-due cadence; persist scores + reason codes to the registry and 2B audit (ml_scored).',
          'Consume 2C Account-Aggregator / bureau connectors for cash-flow and external-default features.',
          'Intervention impact needs a holdout/control split — mirror the Phase-3 champion/challenger pattern.',
          'Run the fairness report on pre-due features too (excluded-feature assertion + disparity check).',
        ]}
      />
    </div>
  );
}
