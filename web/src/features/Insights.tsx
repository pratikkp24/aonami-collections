import { Chip, Eyebrow, KpiCard, Loading } from '../components/primitives';
import {
  useChampionChallenger,
  useFairness,
  useImportance,
  useMlRegistry,
} from '../lib/api';
import { inr, pct, titleCase } from '../lib/format';

export function Insights() {
  const reg = useMlRegistry();
  const cc = useChampionChallenger();
  const fair = useFairness();
  const imp = useImportance('p2p');

  if (reg.isLoading) return <Loading label="Loading models" />;
  if (reg.error)
    return (
      <div className="card text-sub text-muted">
        Model insights require admin / compliance-officer / supervisor. Run{' '}
        <span className="mono">make train</span> first.
      </div>
    );

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Eyebrow>Models &amp; insights</Eyebrow>
        <h1 className="h-page mt-1 text-ink">Risk models &amp; governance</h1>
        <div className="mt-1 text-sub text-muted">
          ML drives propensity/strategy only — never the regulatory bucket or the compliance gate.
        </div>
      </div>

      {/* Champion / challenger */}
      {cc.data && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
          <KpiCard
            label="Self-cure cohort"
            value={<span className="mono">{cc.data.self_cure_cohort.accounts}</span>}
            sub={`cure ${pct(cc.data.self_cure_cohort.cure_rate)} · ${cc.data.self_cure_cohort.avg_contacts} contacts avg`}
          />
          <KpiCard
            label="Projected contacts saved"
            value={<span className="mono">{cc.data.self_cure_cohort.projected_contacts_saved}</span>}
            sub={`${pct(cc.data.uplift.cohort_cost_reduction_pct)} cost reduction`}
          />
          <KpiCard
            label="Challenger (ML)"
            value={<span className="mono">{pct(cc.data.challenger_ml.resolution_rate)}</span>}
            sub={`${cc.data.challenger_ml.accounts} accts · ${cc.data.challenger_ml.avg_contacts} contacts`}
          />
          <KpiCard
            label="Champion (rule)"
            value={<span className="mono">{pct(cc.data.champion_rule.resolution_rate)}</span>}
            sub={`${cc.data.champion_rule.accounts} accts · ${cc.data.champion_rule.avg_contacts} contacts`}
          />
        </div>
      )}

      {/* Model registry */}
      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Model registry</Eyebrow>
        </div>
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>Model</th>
              <th>Version</th>
              <th>Task</th>
              <th className="right">Metric</th>
              <th className="right">Rows</th>
              <th>Champion</th>
              <th>Trained on</th>
            </tr>
          </thead>
          <tbody>
            {(reg.data?.items ?? []).map((m) => (
              <tr key={`${m.model}-${m.version}`}>
                <td className="font-medium text-ink">{titleCase(m.model)}</td>
                <td className="mono">v{m.version}</td>
                <td className="text-sub text-muted">{m.task}</td>
                <td className="right mono">
                  {m.metrics.auc !== undefined
                    ? `AUC ${m.metrics.auc}`
                    : m.metrics.mae !== undefined
                      ? `MAE ${inr(m.metrics.mae)}`
                      : '—'}
                </td>
                <td className="right mono text-muted">{m.metrics.n ?? '—'}</td>
                <td>
                  {m.is_champion ? <Chip tone="blue">Champion</Chip> : <span className="text-muted">—</span>}
                </td>
                <td className="mono text-mini text-muted">
                  {m.train_window.from} → {m.train_window.to}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Feature importance */}
        <div className="card">
          <Eyebrow muted>Feature importance — propensity-to-pay</Eyebrow>
          <div className="mt-4 flex flex-col gap-2">
            {(imp.data?.importance ?? []).slice(0, 8).map((f) => {
              const max = Math.max(...(imp.data?.importance ?? []).map((i) => Math.abs(i.weight)), 0.0001);
              return (
                <div key={f.feature} className="flex items-center gap-3">
                  <span className="w-40 text-sub text-ink">{titleCase(f.feature.replace(/_/g, ' '))}</span>
                  <div className="relative h-3 flex-1 rounded-sm bg-cloud">
                    <div
                      className="absolute inset-y-0 left-0 rounded-sm bg-blue"
                      style={{ width: `${(Math.abs(f.weight) / max) * 100}%` }}
                    />
                  </div>
                  <span className="mono text-mini text-muted">{f.weight.toFixed(3)}</span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Fairness */}
        <div className="card">
          <div className="flex items-center justify-between">
            <Eyebrow muted>Fairness / bias check</Eyebrow>
            {fair.data && (
              <Chip tone={fair.data.ok ? 'success' : 'error'}>
                {fair.data.ok ? '✓ within threshold' : '⚠ disparity flagged'}
              </Chip>
            )}
          </div>
          {fair.data && (
            <div className="mt-4 flex flex-col gap-3 text-sub">
              {Object.entries(fair.data.segments).map(([seg, v]) => (
                <div key={seg} className="flex items-center justify-between">
                  <span className="text-ink">{titleCase(seg)} disparity</span>
                  <span className={`mono ${v.flagged ? 'text-error' : 'text-success'}`}>
                    {v.disparity}× {v.flagged ? '(flag)' : ''}
                  </span>
                </div>
              ))}
              <div className="mt-2 text-mini text-muted">
                Excluded (never modelled): {fair.data.excluded_features.join(', ')}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
