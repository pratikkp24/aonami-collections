import { useState } from 'react';
import { Chip, Eyebrow, Loading } from '../components/primitives';
import {
  useConnectorCatalogue,
  useDlq,
  usePresentations,
  useSyncRuns,
  useWebhookEvents,
} from '../lib/api';
import { absDate, inr, titleCase } from '../lib/format';

const TABS = ['Catalogue', 'NACH', 'Activity'] as const;
type Tab = (typeof TABS)[number];

export function Connectors() {
  const [tab, setTab] = useState<Tab>('Catalogue');
  return (
    <div className="flex flex-col gap-6">
      <div>
        <Eyebrow>Integrations</Eyebrow>
        <h1 className="h-page mt-1 text-ink">Connectors</h1>
        <div className="mt-1 text-sub text-muted">
          Sandbox by default · credentials are write-only · live mode per-lender
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button
            key={t}
            className={`chip-btn ${tab === t ? 'active' : ''}`}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === 'Catalogue' && <Catalogue />}
      {tab === 'NACH' && <Nach />}
      {tab === 'Activity' && <Activity />}
    </div>
  );
}

function Forbidden() {
  return <div className="card text-sub text-muted">Connectors admin requires admin / compliance-officer.</div>;
}

function Catalogue() {
  const cat = useConnectorCatalogue();
  if (cat.isLoading) return <Loading />;
  if (cat.error) return <Forbidden />;
  if (!cat.data) return null;
  const configured = new Map(cat.data.configured.map((c) => [`${c.connector_type}:${c.vendor}`, c]));
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>Connector catalogue</Eyebrow>
      </div>
      <table className="tbl mt-3">
        <thead>
          <tr>
            <th>Type</th>
            <th>Vendor</th>
            <th>Capabilities</th>
            <th>Mode</th>
            <th>Credentials</th>
            <th>Health</th>
          </tr>
        </thead>
        <tbody>
          {cat.data.available.map((a) => {
            const c = configured.get(`${a.connector_type}:${a.vendor}`);
            return (
              <tr key={`${a.connector_type}:${a.vendor}`}>
                <td className="text-ink">{titleCase(a.connector_type)}</td>
                <td className="text-sub text-ink">{titleCase(a.vendor)}</td>
                <td className="text-mini text-muted">{a.capabilities.join(' · ')}</td>
                <td>
                  <Chip tone={c?.mode === 'live' ? 'blue' : 'grey'}>{c?.mode ?? 'sandbox'}</Chip>
                </td>
                <td>
                  <Chip tone={c?.has_credentials ? 'success' : 'grey'}>
                    {c?.has_credentials ? 'Set' : 'None'}
                  </Chip>
                </td>
                <td>
                  <Chip tone={c?.health === 'ok' ? 'success' : 'grey'}>{c?.health ?? 'unknown'}</Chip>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Nach() {
  const p = usePresentations();
  if (p.isLoading) return <Loading />;
  if (p.error) return <Forbidden />;
  const items = p.data?.items ?? [];
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>NACH mandate presentations — bounce → re-present → cure</Eyebrow>
      </div>
      {items.length === 0 ? (
        <div className="p-6 text-sub text-muted">No presentations. Run the simulation.</div>
      ) : (
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>Account</th>
              <th className="right">Amount</th>
              <th>Date</th>
              <th>Attempt</th>
              <th>Status</th>
              <th>Return</th>
            </tr>
          </thead>
          <tbody>
            {items.slice(0, 100).map((it) => (
              <tr key={it.id}>
                <td className="mono text-ink">{it.account_id}</td>
                <td className="right mono">{inr(it.amount)}</td>
                <td className="mono text-mini text-muted">{it.present_date}</td>
                <td className="mono">#{it.attempt_no}</td>
                <td>
                  <Chip
                    tone={
                      it.status === 'success' ? 'success' : it.status === 'returned' ? 'warning' : 'grey'
                    }
                  >
                    {titleCase(it.status)}
                  </Chip>
                </td>
                <td className="text-mini text-muted">
                  {it.return_code ? `${it.return_code} (${it.classification})` : '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Activity() {
  const sync = useSyncRuns();
  const hooks = useWebhookEvents();
  const dlq = useDlq();
  if (sync.error || hooks.error || dlq.error) return <Forbidden />;
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <Panel title="LMS sync runs">
        {(sync.data?.items ?? []).map((s) => (
          <Row key={s.id} left={`${titleCase(s.direction)} · ${s.kind}`} right={absDate(s.at)} />
        ))}
        {(sync.data?.items?.length ?? 0) === 0 && <Empty />}
      </Panel>
      <Panel title="Webhook events">
        {(hooks.data?.items ?? []).map((w) => (
          <Row
            key={w.id}
            left={`${titleCase(w.vendor)} · ${w.event_id}`}
            right={w.signature_valid ? '✓ signed' : '⚠ unsigned'}
          />
        ))}
        {(hooks.data?.items?.length ?? 0) === 0 && <Empty />}
      </Panel>
      <Panel title="Dead-letter queue">
        {(dlq.data?.items ?? []).map((d) => (
          <Row key={d.id} left={`${titleCase(d.vendor)} · ${d.kind}`} right={d.error} />
        ))}
        {(dlq.data?.items?.length ?? 0) === 0 && <Empty />}
      </Panel>
    </div>
  );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="card">
      <Eyebrow muted>{title}</Eyebrow>
      <div className="mt-3 flex flex-col gap-2">{children}</div>
    </div>
  );
}
function Row({ left, right }: { left: string; right: string }) {
  return (
    <div className="flex items-center justify-between border-b border-line pb-2 text-sub last:border-none">
      <span className="text-ink">{left}</span>
      <span className="mono text-mini text-muted">{right}</span>
    </div>
  );
}
function Empty() {
  return <div className="text-sub text-muted">None.</div>;
}
