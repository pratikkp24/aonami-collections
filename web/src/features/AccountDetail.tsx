import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Icon } from '../components/Icon';
import {
  Chip,
  ErrorBanner,
  Eyebrow,
  Loading,
  StatusDot,
} from '../components/primitives';
import {
  useAccount,
  useAccountScores,
  useManualAction,
  useRecordPayment,
  useUnmask,
} from '../lib/api';
import type { TimelineEvent } from '../lib/types';
import { BucketSparkline } from '../components/BucketSparkline';
import {
  absDate,
  channelLabel,
  delinquencyLabel,
  delinquencyTone,
  dpdTone,
  inr,
  relDate,
  statusLabel,
  statusTone,
  titleCase,
  toneText,
} from '../lib/format';

function TimelineRow({ e }: { e: TimelineEvent }) {
  const tone =
    e.kind === 'payment'
      ? 'success'
      : e.compliance_block
        ? 'warning'
        : e.channel === 'legal'
          ? 'error'
          : e.channel === 'agency'
            ? 'warning'
            : 'blue';
  return (
    <div className="relative pl-6">
      <span className="absolute left-0 top-1.5">
        <StatusDot tone={tone} />
      </span>
      <div className="border-l border-line pb-5 pl-4">
        <div className="flex flex-wrap items-center gap-2">
          {e.channel && e.channel !== 'wait' && e.channel !== 'stop' && (
            <Chip tone={tone}>{channelLabel(e.channel)}</Chip>
          )}
          <span className="text-sub font-medium text-ink">{e.title}</span>
          {e.compliance_block && (
            <Chip tone="warning">{titleCase(e.compliance_block)}</Chip>
          )}
          <span className="mono text-mini text-muted">{absDate(e.at)}</span>
        </div>
        {e.reason && <div className="mt-1 text-sub text-muted">{e.reason}</div>}
        {e.outcome && (
          <div className="mt-1 text-mini text-muted">Outcome: {titleCase(e.outcome)}</div>
        )}
      </div>
    </div>
  );
}

export function AccountDetail() {
  const { accountId = '' } = useParams();
  const { data, isLoading, error, refetch } = useAccount(accountId);
  const unmask = useUnmask(accountId);
  const action = useManualAction(accountId);
  const pay = useRecordPayment(accountId);
  const mlScores = useAccountScores(accountId);
  const [payAmount, setPayAmount] = useState('');
  const [confirming, setConfirming] = useState<string | null>(null);

  if (isLoading) return <Loading label="Loading account" />;
  if (error) return <ErrorBanner message={(error as Error).message} />;
  if (!data) return null;

  const pii = unmask.data;

  const runAction = (body: Record<string, unknown>) => {
    action.mutate({ ...body, confirm: true }, { onSuccess: () => setConfirming(null) });
  };

  return (
    <div className="flex flex-col gap-6">
      <Link to="/accounts" className="flex w-fit items-center gap-1 text-sub text-muted hover:text-ink">
        <span className="rotate-180">
          <Icon name="chevronRight" size={16} />
        </span>
        All accounts
      </Link>

      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Eyebrow>{data.account_id}</Eyebrow>
          <h1 className="h-page mt-1 text-ink">{pii ? pii.borrower_name : data.borrower_name}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Chip tone={delinquencyTone(data.delinquency_bucket)}>
              {delinquencyLabel(data.delinquency_bucket)}
              {data.npa_class ? ` · ${titleCase(data.npa_class)}` : ''}
            </Chip>
            <span className="chip chip-grey">{titleCase(data.product)}</span>
            <span className="inline-flex items-center gap-2">
              <StatusDot tone={statusTone(data.status)} />
              <span className="text-sub text-ink">{statusLabel(data.status)}</span>
            </span>
            <span className="mono text-sub text-muted">
              {pii ? pii.phone_e164 : data.phone_e164} · {data.region}
            </span>
          </div>
        </div>
        <button
          className="btn btn-outline btn-sm"
          onClick={() => unmask.mutate()}
          disabled={!!pii || unmask.isPending}
        >
          <Icon name="eye" size={14} />
          {pii ? 'Unmasked (audit-logged)' : 'Unmask PII →'}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.4fr_1fr]">
        {/* Timeline */}
        <div className="card">
          <Eyebrow muted>Decision &amp; contact timeline</Eyebrow>
          <div className="mt-4">
            {data.timeline.length === 0 ? (
              <div className="text-sub text-muted">No activity yet.</div>
            ) : (
              [...data.timeline].reverse().map((e, i) => <TimelineRow key={i} e={e} />)
            )}
          </div>
        </div>

        {/* Right rail */}
        <div className="flex flex-col gap-4">
          {/* Snapshot */}
          <div className="card">
            <Eyebrow muted>Current state</Eyebrow>
            <dl className="mt-4 flex flex-col gap-3 text-sub">
              <Row label="Outstanding">
                <span className="mono text-ink">{inr(data.outstanding)}</span>
              </Row>
              <Row label="DPD">
                <span className={`mono ${toneText(dpdTone(data.dpd))}`}>{data.dpd} days</span>
              </Row>
              <Row label="Next action">
                <span className="text-ink">
                  {data.next_action_channel ? channelLabel(data.next_action_channel) : '—'}
                  {data.next_run_at && (
                    <span className="text-muted"> · {relDate(data.next_run_at)}</span>
                  )}
                </span>
              </Row>
              <Row label="PTP date">
                <span className="text-ink">{data.ptp_date ? absDate(data.ptp_date) : '—'}</span>
              </Row>
              <Row label="WhatsApp consent">
                <Chip tone={data.consent_whatsapp ? 'success' : 'grey'}>
                  {data.consent_whatsapp ? 'Yes' : 'No'}
                </Chip>
              </Row>
              <Row label="DND">
                <Chip tone={data.dnd ? 'error' : 'grey'}>{data.dnd ? 'On' : 'Off'}</Chip>
              </Row>
              <Row label="Contacts today">
                <span className="mono text-ink">{data.contacts_today}</span>
              </Row>
              {data.lifecycle_state && (
                <Row label="Lifecycle">
                  <span className="text-ink">{titleCase(data.lifecycle_state)}</span>
                </Row>
              )}
            </dl>
            <div className="mt-4 border-t border-line pt-4">
              <div className="eyebrow-muted">Daily bucket history</div>
              <div className="mt-2">
                <BucketSparkline history={data.bucket_history} />
              </div>
            </div>
          </div>

          {/* ML scores + reason codes (Phase 3) */}
          {mlScores.data && Object.keys(mlScores.data.scores).length > 0 && (
            <div className="card">
              <Eyebrow muted>Model scores &amp; reasons</Eyebrow>
              <div className="mt-3 flex flex-col gap-3">
                {Object.entries(mlScores.data.scores).map(([model, s]) => (
                  <div key={model}>
                    <div className="flex items-center justify-between text-sub">
                      <span className="text-ink">{titleCase(model)}</span>
                      <span className="mono text-ink">
                        {model === 'expected_recovery' ? inr(s.score) : `${Math.round(s.score * 100)}%`}
                      </span>
                    </div>
                    {s.reason_codes.slice(0, 2).map((r, i) => (
                      <div key={i} className="text-mini text-muted">
                        {r.direction === 'raises' ? '↑' : '↓'} {r.label}
                      </div>
                    ))}
                  </div>
                ))}
              </div>
              <div className="mt-2 text-mini text-muted">
                Propensity only — never overrides the regulatory bucket or compliance gate.
              </div>
            </div>
          )}

          {/* Borrower rollup across facilities */}
          {data.facilities.length > 1 && (
            <div className="card">
              <div className="flex items-center justify-between">
                <Eyebrow muted>Borrower — {data.facilities.length} facilities</Eyebrow>
                {data.borrower_worst_bucket && (
                  <Chip tone={delinquencyTone(data.borrower_worst_bucket)}>
                    worst · {delinquencyLabel(data.borrower_worst_bucket)}
                  </Chip>
                )}
              </div>
              <div className="mt-3 flex flex-col gap-2">
                {data.facilities.map((f) => (
                  <div key={f.account_id} className="flex items-center justify-between text-sub">
                    <span className="mono text-muted">{f.account_id}</span>
                    <span className="text-ink">{titleCase(f.product)}</span>
                    <Chip tone={delinquencyTone(f.facility_bucket)}>
                      {delinquencyLabel(f.facility_bucket)}
                    </Chip>
                    <span className="mono text-ink">{inr(f.outstanding)}</span>
                  </div>
                ))}
              </div>
              <div className="mt-2 text-mini text-muted">
                All facilities are classified at the borrower's worst status (RBI borrower-level).
              </div>
            </div>
          )}

          {/* Manual override (confirm-gated) */}
          <div className="card">
            <Eyebrow muted>Manual override</Eyebrow>
            {action.isError && (
              <div className="mt-2 text-mini text-error">{(action.error as Error).message}</div>
            )}
            {action.data && <div className="mt-2 text-mini text-success">{action.data.message}</div>}
            <div className="mt-4 flex flex-col gap-2">
              {[
                { key: 'record_ptp', label: 'Record promise-to-pay' },
                { key: 'mark_settled', label: 'Mark settled' },
                { key: 'mark_disputed', label: 'Mark disputed' },
                { key: 'reset', label: 'Reset to active' },
              ].map((a) =>
                confirming === a.key ? (
                  <div key={a.key} className="flex items-center gap-2">
                    <span className="flex-1 text-sub text-ink">Confirm: {a.label}?</span>
                    <button className="btn btn-blue btn-sm" onClick={() => runAction({ action: a.key })}>
                      Confirm →
                    </button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setConfirming(null)}>
                      Cancel
                    </button>
                  </div>
                ) : (
                  <button
                    key={a.key}
                    className="btn btn-outline btn-sm justify-start"
                    onClick={() => setConfirming(a.key)}
                  >
                    {a.label}
                  </button>
                ),
              )}
            </div>

            {/* Record payment */}
            <div className="mt-4 border-t border-line pt-4">
              <div className="eyebrow-muted">Record payment</div>
              <div className="mt-2 flex items-center gap-2">
                <input
                  className="pill-input mono flex-1"
                  placeholder="Amount ₹"
                  inputMode="numeric"
                  value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)}
                />
                <button
                  className="btn btn-primary btn-sm"
                  disabled={!payAmount || pay.isPending}
                  onClick={() =>
                    pay.mutate(
                      { amount: Number(payAmount), source: 'pay_link' },
                      { onSuccess: () => { setPayAmount(''); refetch(); } },
                    )
                  }
                >
                  Apply →
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <dt className="text-muted">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
