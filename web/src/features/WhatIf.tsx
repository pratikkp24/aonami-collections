import { useState } from 'react';
import { Chip, Eyebrow, KpiCard } from '../components/primitives';
import { inr, pct } from '../lib/format';
import { BackendNote, PageHeader } from './phaseKit';

// Phase 3C — Strategy what-if simulator. Real console UI; the replay numbers are illustrative until
// the deterministic replay engine over account_state_daily lands.

const METRICS: {
  metric: string;
  base: number;
  scenario: number;
  better: 'up' | 'down';
  fmt: 'pct' | 'num' | 'inr';
}[] = [
  { metric: 'Recovery rate', base: 0.58, scenario: 0.63, better: 'up', fmt: 'pct' },
  { metric: 'Contacts / account', base: 4.2, scenario: 3.1, better: 'down', fmt: 'num' },
  { metric: 'Cost / account', base: 142, scenario: 118, better: 'down', fmt: 'inr' },
  { metric: 'NPA formation', base: 0.094, scenario: 0.081, better: 'down', fmt: 'pct' },
];

export function WhatIf() {
  const [wait, setWait] = useState(24);
  const [sma1, setSma1] = useState(45);
  const [ran, setRan] = useState(true);
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Strategy"
        title="What-if simulator"
        intro="Test a strategy change — different ladders, wait windows, DPD/bucket thresholds, allocation rules — against the historical book before deploying it, then compare outcomes. Deterministic replay on the daily fact table yields stable, hand-verifiable numbers."
        actions={
          <button className="btn btn-primary" onClick={() => setRan(true)}>
            Replay scenario
          </button>
        }
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_1.6fr]">
        <div className="card flex flex-col gap-4">
          <Eyebrow muted>Scenario builder</Eyebrow>
          <Slider label={`First-contact wait — ${wait}h`} min={0} max={72} value={wait} onChange={setWait} />
          <Slider label={`SMA-1 escalation DPD — ${sma1}`} min={30} max={60} value={sma1} onChange={setSma1} />
          <div className="flex flex-col gap-1 text-mini text-muted">
            Allocation rule
            <select className="pill-input">
              <option>Score-ranked (Phase 3)</option>
              <option>Round-robin</option>
              <option>Amount-weighted</option>
            </select>
          </div>
          <div className="text-mini text-muted">
            Compliance gate (2B) and regulatory DPD floors (2A) still bound every simulated action.
          </div>
        </div>

        <div className="card-flat">
          <div className="px-6 pt-6">
            <Eyebrow muted>Baseline vs scenario — replay over 30-day history</Eyebrow>
          </div>
          {!ran ? (
            <div className="p-6 text-sub text-muted">Adjust the scenario and run a replay.</div>
          ) : (
            <table className="tbl mt-3">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th className="right">Baseline</th>
                  <th className="right">Scenario</th>
                  <th className="right">Delta</th>
                </tr>
              </thead>
              <tbody>
                {METRICS.map((m) => {
                  const fmt = (v: number) =>
                    m.fmt === 'inr' ? inr(v) : m.fmt === 'num' ? v.toFixed(1) : pct(v, 1);
                  const delta = m.scenario - m.base;
                  const good = m.better === 'up' ? delta > 0 : delta < 0;
                  return (
                    <tr key={m.metric}>
                      <td className="text-ink">{m.metric}</td>
                      <td className="right mono text-muted">{fmt(m.base)}</td>
                      <td className="right mono text-ink">{fmt(m.scenario)}</td>
                      <td className="right">
                        <Chip tone={good ? 'success' : 'error'}>
                          {delta > 0 ? '+' : ''}
                          {m.fmt === 'inr' ? inr(delta) : m.fmt === 'num' ? delta.toFixed(1) : pct(delta, 1)}
                        </Chip>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          {ran && (
            <div className="flex items-center justify-between border-t border-line px-6 py-4">
              <span className="text-sub text-muted">Scenario beats baseline on 4 / 4 metrics.</span>
              <button className="btn btn-blue">Promote to live config</button>
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard label="Projected recovery lift" value="+5 pts" sub="58% → 63%" />
        <KpiCard label="Contacts saved" value="-26%" sub="lower borrower fatigue" />
        <KpiCard label="Cost saved / account" value={inr(24)} sub="at book scale ≈ ₹4.8L/mo" />
      </div>

      <BackendNote
        promptPath="files_coll/phase3c_strategy_whatif_simulator_prompt.md"
        hints={[
          'Replay engine reuses the PURE engine (app/engine) over account_state_daily — deterministic, no side effects.',
          'Scenario = a config overlay applied in-memory; never mutate live StrategyRung/config during replay.',
          'Use a fixed history fixture so numbers are hand-verifiable; extend the sim to diff two ladder configs.',
          'Promotion edits live config and audits via app/services/audit.py (actor + reason).',
        ]}
      />
    </div>
  );
}

function Slider({
  label,
  min,
  max,
  value,
  onChange,
}: {
  label: string;
  min: number;
  max: number;
  value: number;
  onChange: (v: number) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-mini text-muted">
      {label}
      <input
        type="range"
        min={min}
        max={max}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </label>
  );
}
