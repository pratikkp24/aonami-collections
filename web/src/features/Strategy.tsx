import { useEffect, useState } from 'react';
import { Icon } from '../components/Icon';
import { Chip, ErrorBanner, Eyebrow, Loading } from '../components/primitives';
import { useStrategy, useUpdateStrategy } from '../lib/api';
import type { ComplianceConfig, RungOut } from '../lib/types';
import { channelLabel, delinquencyLabel, delinquencyTone } from '../lib/format';

const BUCKET_ORDER = ['current', 'sma_0', 'sma_1', 'sma_2', 'npa', 'written_off'];

export function Strategy() {
  const { data, isLoading, error } = useStrategy();
  const update = useUpdateStrategy();
  const [config, setConfig] = useState<ComplianceConfig | null>(null);
  const [ladders, setLadders] = useState<Record<string, RungOut[]>>({});

  useEffect(() => {
    if (data) {
      setConfig(data.compliance);
      setLadders(data.ladders);
    }
  }, [data]);

  if (isLoading) return <Loading label="Loading strategy" />;
  if (error) return <ErrorBanner message={(error as Error).message} />;
  if (!config) return null;

  const setWait = (bucket: string, idx: number, value: number) => {
    setLadders((prev) => ({
      ...prev,
      [bucket]: prev[bucket].map((r, i) => (i === idx ? { ...r, wait_hours: value } : r)),
    }));
  };

  const save = () => {
    const ladderPayload: Record<string, { rung_index: number; channel: string; wait_hours: number }[]> =
      {};
    for (const [b, rungs] of Object.entries(ladders)) {
      ladderPayload[b] = rungs.map((r) => ({
        rung_index: r.rung_index,
        channel: r.channel,
        wait_hours: r.wait_hours,
      }));
    }
    update.mutate({ compliance: config, ladders: ladderPayload });
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between">
        <div>
          <Eyebrow>Strategy</Eyebrow>
          <h1 className="h-page mt-1 text-ink">Escalation ladders &amp; compliance</h1>
        </div>
        <button className="btn btn-blue" onClick={save} disabled={update.isPending}>
          {update.isPending ? 'Saving…' : 'Save changes →'}
        </button>
      </div>
      {update.isSuccess && <div className="text-sub text-success">Strategy saved.</div>}

      {/* Compliance config */}
      <div className="card">
        <Eyebrow muted>Compliance envelope</Eyebrow>
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Calling window opens">
            <input
              className="pill-input mono w-full"
              value={config.quiet_start}
              onChange={(e) => setConfig({ ...config, quiet_start: e.target.value })}
            />
          </Field>
          <Field label="Calling window closes">
            <input
              className="pill-input mono w-full"
              value={config.quiet_end}
              onChange={(e) => setConfig({ ...config, quiet_end: e.target.value })}
            />
          </Field>
          <Field label="Daily contact cap">
            <NumberInput
              value={config.daily_contact_cap}
              onChange={(v) => setConfig({ ...config, daily_contact_cap: v })}
            />
          </Field>
          <Field label="DPD → agency threshold">
            <NumberInput
              value={config.dpd_agency_threshold}
              onChange={(v) => setConfig({ ...config, dpd_agency_threshold: v })}
            />
          </Field>
          <Field label="DPD → legal threshold">
            <NumberInput
              value={config.dpd_legal_threshold}
              onChange={(v) => setConfig({ ...config, dpd_legal_threshold: v })}
            />
          </Field>
        </div>
        <div className="mt-4 flex items-center gap-2 text-mini text-muted">
          <Icon name="shield" size={16} />
          RBI fair-practice calling hours · DND honoured on calls/SMS · cap applies to direct
          contact only.
        </div>
      </div>

      {/* Ladders */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {BUCKET_ORDER.filter((b) => ladders[b]).map((bucket) => (
          <div key={bucket} className="card">
            <div className="flex items-center gap-2">
              <Chip tone={delinquencyTone(bucket as never)}>
                {delinquencyLabel(bucket as never)}
              </Chip>
              <span className="text-mini text-muted">{ladders[bucket].length} rungs</span>
            </div>
            <div className="mt-4 flex flex-col gap-2">
              {ladders[bucket].map((rung, idx) => (
                <div key={idx} className="flex items-center gap-3">
                  <span className="mono flex h-7 w-7 items-center justify-center rounded-full bg-cloud text-mini text-muted">
                    {idx}
                  </span>
                  <span className="flex-1 text-sub font-medium text-ink">
                    {channelLabel(rung.channel)}
                  </span>
                  <span className="text-mini text-muted">wait</span>
                  <NumberInput value={rung.wait_hours} onChange={(v) => setWait(bucket, idx, v)} small />
                  <span className="text-mini text-muted">h</span>
                  {idx < ladders[bucket].length - 1 && (
                    <span className="text-muted">
                      <Icon name="chevronRight" size={14} />
                    </span>
                  )}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="eyebrow-muted">{label}</span>
      {children}
    </label>
  );
}

function NumberInput({
  value,
  onChange,
  small,
}: {
  value: number;
  onChange: (v: number) => void;
  small?: boolean;
}) {
  return (
    <input
      type="number"
      className={`pill-input mono ${small ? 'w-16 text-center' : 'w-full'}`}
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
    />
  );
}
