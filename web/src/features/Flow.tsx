import { useState } from 'react';
import { CohortChart } from '../components/charts';
import { Icon } from '../components/Icon';
import { Chip, ErrorBanner, Eyebrow, KpiCard, Loading } from '../components/primitives';
import { colors } from '../design/tokens';
import {
  useCohorts,
  useNpaFormation,
  useOperational,
  useRecoveryByBucket,
  useRollRates,
  useTransitionMatrix,
} from '../lib/api';
import { delinquencyLabel, delinquencyTone, inr, pct } from '../lib/format';
import type { DelinquencyBucket, RollRateRow } from '../lib/types';

const FLOW_ORDER: DelinquencyBucket[] = ['current', 'sma_0', 'sma_1', 'sma_2', 'npa'];

export function Flow() {
  const roll = useRollRates();
  const tm = useTransitionMatrix();
  const npa = useNpaFormation();
  const op = useOperational();
  const rec = useRecoveryByBucket();
  const cohorts = useCohorts();
  const [mode, setMode] = useState<'count' | 'value'>('count');

  if (roll.isLoading || npa.isLoading || op.isLoading)
    return <Loading label="Loading flow analytics" />;
  if (roll.error) return <ErrorBanner message={(roll.error as Error).message} />;
  if (!roll.data || !npa.data || !op.data) return null;

  const byBucket: Record<string, RollRateRow> = {};
  roll.data.rows.forEach((r) => (byBucket[r.bucket] = r));
  const recByBucket: Record<string, number> = {};
  rec.data?.rows.forEach((r) => (recByBucket[r.bucket] = r.recovery_pct));

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between">
        <div>
          <Eyebrow>Collections flow</Eyebrow>
          <h1 className="h-page mt-1 text-ink">Roll rates, formation &amp; recovery</h1>
          <div className="mt-1 text-sub text-muted">
            {roll.data.from} → {roll.data.to}
          </div>
        </div>
        <div className="flex gap-2">
          <button
            className={`chip-btn ${mode === 'count' ? 'active' : ''}`}
            onClick={() => setMode('count')}
          >
            Count
          </button>
          <button
            className={`chip-btn ${mode === 'value' ? 'active' : ''}`}
            onClick={() => setMode('value')}
          >
            Value
          </button>
        </div>
      </div>

      {/* KPI strip with benchmark flags */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Gross NPA"
          value={<span className="mono">{pct(npa.data.gnpa_ratio, 1)}</span>}
          sub={<Flag ok={npa.data.gnpa_ratio < 0.08}>benchmark &lt; 8%</Flag>}
        />
        <KpiCard
          label="NPA formation"
          value={<span className="mono">{pct(npa.data.npa_formation_rate, 1)}</span>}
          sub={`${inr(npa.data.npa_formation_value)} new NPA`}
        />
        <KpiCard
          label="Contact rate"
          value={<span className="mono">{pct(op.data.contact_rate)}</span>}
          sub={<Flag ok={op.data.contact_rate >= 0.6}>benchmark ≥ 60%</Flag>}
        />
        <KpiCard
          label="PTP fulfilment"
          value={<span className="mono">{pct(op.data.ptp_fulfilment_rate)}</span>}
          sub={<Flag ok={op.data.ptp_fulfilment_rate >= 0.5}>benchmark ≥ 50%</Flag>}
        />
      </div>

      {/* Flow board */}
      <div className="card">
        <Eyebrow muted>Flow board — roll-forward &amp; cure</Eyebrow>
        <div className="mt-6 flex flex-wrap items-stretch gap-2">
          {FLOW_ORDER.map((b, i) => {
            const row = byBucket[b];
            const count = row?.opening_count ?? 0;
            const value = Number(row?.opening_value ?? 0);
            return (
              <div key={b} className="flex items-stretch gap-2">
                <div className="flex w-32 flex-col items-center justify-center rounded-card border border-line bg-cloud px-4 py-3">
                  <Chip tone={delinquencyTone(b)}>{delinquencyLabel(b)}</Chip>
                  <div className="mono mt-2 text-lead text-ink">
                    {mode === 'count' ? count : inr(value)}
                  </div>
                </div>
                {i < FLOW_ORDER.length - 1 && (
                  <div className="flex flex-col items-center justify-center px-1">
                    <span className="text-mini text-error">
                      ▸ {pct(byBucket[b]?.roll_forward_pct ?? 0)}
                    </span>
                    <span className="text-muted">
                      <Icon name="arrowRight" size={16} />
                    </span>
                    <span className="text-mini text-success">
                      ◂ {pct(byBucket[FLOW_ORDER[i + 1]]?.cure_pct ?? 0)}
                    </span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
        <div className="mt-3 flex gap-4 text-mini text-muted">
          <span className="text-error">▸ roll-forward</span>
          <span className="text-success">◂ cure (back-flow)</span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Transition matrix heatmap */}
        <div className="card">
          <Eyebrow muted>Bucket transition matrix</Eyebrow>
          {tm.data && <Heatmap labels={tm.data.labels} matrix={tm.data.matrix} />}
        </div>

        {/* Cohort curves */}
        <div className="card">
          <Eyebrow muted>Vintage cohort curves</Eyebrow>
          <div className="mt-4 h-56">
            {cohorts.data && cohorts.data.rows.length > 0 ? (
              <CohortChart rows={cohorts.data.rows} />
            ) : (
              <div className="text-sub text-muted">No cohort data.</div>
            )}
          </div>
          <div className="mt-2 flex gap-4 text-mini text-muted">
            <span className="text-warning">— delinquent %</span>
            <span className="text-error">— NPA %</span>
          </div>
        </div>
      </div>

      {/* Bucket KPI table */}
      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Bucket performance</Eyebrow>
        </div>
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>Bucket</th>
              <th className="right">Opening</th>
              <th className="right">Value</th>
              <th className="right">Roll-out</th>
              <th className="right">Cure</th>
              <th className="right">Recovery</th>
            </tr>
          </thead>
          <tbody>
            {FLOW_ORDER.map((b) => {
              const r = byBucket[b];
              if (!r) return null;
              return (
                <tr key={b}>
                  <td>
                    <Chip tone={delinquencyTone(b)}>{delinquencyLabel(b)}</Chip>
                  </td>
                  <td className="right mono">{r.opening_count}</td>
                  <td className="right mono">{inr(r.opening_value)}</td>
                  <td className="right mono text-error">{pct(r.roll_forward_pct)}</td>
                  <td className="right mono text-success">{pct(r.cure_pct)}</td>
                  <td className="right mono text-ink">{pct(recByBucket[b] ?? 0)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Flag({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <span className={ok ? 'text-success' : 'text-error'}>
      {ok ? '✓ ' : '⚠ '}
      {children}
    </span>
  );
}

function Heatmap({ labels, matrix }: { labels: DelinquencyBucket[]; matrix: number[][] }) {
  const max = Math.max(1, ...matrix.flat());
  return (
    <div className="mt-4 overflow-x-auto">
      <table className="border-collapse">
        <thead>
          <tr>
            <th className="p-1 text-mini text-muted" />
            {labels.map((l) => (
              <th key={l} className="p-1 text-mini text-muted">
                {delinquencyLabel(l)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.map((row, i) => (
            <tr key={labels[i]}>
              <td className="p-1 text-right text-mini text-muted">{delinquencyLabel(labels[i])}</td>
              {row.map((cell, j) => (
                <td key={j} className="p-1">
                  <div className="relative h-9 w-12 rounded-sm bg-cloud">
                    <div
                      className="absolute inset-0 rounded-sm"
                      style={{ background: colors.blue, opacity: (cell / max) * 0.9 }}
                    />
                    <div className="absolute inset-0 flex items-center justify-center text-mini text-ink">
                      {cell || ''}
                    </div>
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
