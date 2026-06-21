import { useState } from 'react';
import { Chip, ErrorBanner, Eyebrow, Loading } from '../components/primitives';
import { useAudit, useComplianceHolds } from '../lib/api';
import { absDate, titleCase } from '../lib/format';

export function Compliance() {
  const holds = useComplianceHolds();
  const [eventFilter, setEventFilter] = useState('');
  const audit = useAudit();

  const items = (audit.data?.items ?? []).filter(
    (a) => !eventFilter || a.event.includes(eventFilter),
  );

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Eyebrow>Compliance &amp; audit</Eyebrow>
        <h1 className="h-page mt-1 text-ink">Every action, reconstructable</h1>
      </div>

      {/* Deferred / blocked actions */}
      <div className="card-flat">
        <div className="flex items-center justify-between px-6 pt-6">
          <Eyebrow muted>Deferred &amp; blocked actions</Eyebrow>
          {holds.data && <span className="text-mini text-muted">{holds.data.items.length} held</span>}
        </div>
        {holds.isLoading && <Loading />}
        {holds.error && <ErrorBanner message={(holds.error as Error).message} />}
        {holds.data && holds.data.items.length === 0 && (
          <div className="p-6 text-sub text-muted">No compliance holds — clean run.</div>
        )}
        {holds.data && holds.data.items.length > 0 && (
          <table className="tbl mt-3">
            <thead>
              <tr>
                <th>Account</th>
                <th>Block</th>
                <th>Reason</th>
                <th>Retry</th>
              </tr>
            </thead>
            <tbody>
              {holds.data.items.slice(0, 50).map((h, i) => (
                <tr key={i}>
                  <td className="mono text-ink">{h.account_id}</td>
                  <td>
                    <Chip tone={h.block === 'dnd' ? 'error' : 'warning'}>{titleCase(h.block)}</Chip>
                  </td>
                  <td className="text-sub text-muted">{h.reason}</td>
                  <td className="mono text-mini text-muted">{absDate(h.run_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Audit log */}
      <div className="card-flat">
        <div className="flex flex-wrap items-center justify-between gap-2 px-6 pt-6">
          <Eyebrow muted>Audit log</Eyebrow>
          <div className="flex flex-wrap gap-2">
            {['', 'outbound_action', 'pii_unmasked', 'manual_override', 'payment_reconciled', 'strategy_updated'].map(
              (ev) => (
                <button
                  key={ev || 'all'}
                  className={`chip-btn ${eventFilter === ev ? 'active' : ''}`}
                  onClick={() => setEventFilter(ev)}
                >
                  {ev ? titleCase(ev) : 'All events'}
                </button>
              ),
            )}
          </div>
        </div>
        {audit.isLoading && <Loading />}
        {audit.error && <ErrorBanner message={(audit.error as Error).message} />}
        {audit.data && (
          <table className="tbl mt-3">
            <thead>
              <tr>
                <th>When</th>
                <th>Actor</th>
                <th>Event</th>
                <th>Account</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {items.slice(0, 100).map((a) => (
                <tr key={a.id}>
                  <td className="mono text-mini text-muted">{absDate(a.at)}</td>
                  <td>
                    <Chip tone={a.actor === 'user' ? 'blue' : 'grey'}>{a.actor}</Chip>
                  </td>
                  <td className="text-sub font-medium text-ink">{titleCase(a.event)}</td>
                  <td className="mono text-sub text-muted">{a.account_id ?? '—'}</td>
                  <td className="mono text-mini text-muted">
                    {Object.entries(a.detail)
                      .slice(0, 3)
                      .map(([k, v]) => `${k}=${String(v)}`)
                      .join(' · ')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
