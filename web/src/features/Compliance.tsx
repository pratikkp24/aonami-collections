import { useEffect, useState } from 'react';
import { Chip, ErrorBanner, Eyebrow, Loading } from '../components/primitives';
import {
  getActorId,
  setActorId,
  useAudit,
  useAuditVerify,
  useComplianceHolds,
  useDemoUsers,
  useGrievances,
  usePolicy,
  useReport,
  useResolveGrievance,
  useUpdatePolicy,
  useUsers,
} from '../lib/api';
import { absDate, titleCase } from '../lib/format';

const TABS = ['Monitor', 'Grievances', 'Policy', 'RBAC', 'Audit', 'Reports'] as const;
type Tab = (typeof TABS)[number];

export function Compliance() {
  const demoUsers = useDemoUsers();
  const [tab, setTab] = useState<Tab>('Monitor');
  const [actorRole, setActorRole] = useState<string>('');

  // Default the actor to the compliance_officer once the demo users load.
  useEffect(() => {
    if (demoUsers.data && !getActorId()) {
      const id = demoUsers.data.users['compliance_officer'];
      if (id) {
        setActorId(String(id));
        setActorRole('compliance_officer');
      }
    } else if (demoUsers.data && getActorId()) {
      const found = Object.entries(demoUsers.data.users).find(
        ([, id]) => String(id) === getActorId(),
      );
      if (found) setActorRole(found[0]);
    }
  }, [demoUsers.data]);

  const onActor = (role: string) => {
    const id = demoUsers.data?.users[role];
    if (id) {
      setActorId(String(id));
      setActorRole(role);
      window.location.reload(); // re-fetch all role-gated panels with the new actor
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Compliance &amp; audit</Eyebrow>
          <h1 className="h-page mt-1 text-ink">Compliance console</h1>
        </div>
        <div className="flex items-center gap-3">
          <ChainBadge />
          <label className="flex items-center gap-2 text-sub text-muted">
            Acting as
            <select
              className="pill-input"
              value={actorRole}
              onChange={(e) => onActor(e.target.value)}
            >
              {demoUsers.data &&
                Object.keys(demoUsers.data.users).map((r) => (
                  <option key={r} value={r}>
                    {titleCase(r)}
                  </option>
                ))}
            </select>
          </label>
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

      {tab === 'Monitor' && <Monitor />}
      {tab === 'Grievances' && <Grievances />}
      {tab === 'Policy' && <Policy />}
      {tab === 'RBAC' && <Rbac />}
      {tab === 'Audit' && <AuditExplorer />}
      {tab === 'Reports' && <Reports />}
    </div>
  );
}

function ChainBadge() {
  const v = useAuditVerify();
  if (v.isLoading) return <span className="chip chip-grey">Verifying chain…</span>;
  if (!v.data) return null;
  return v.data.ok ? (
    <span className="chip chip-success">✓ Audit chain intact · {v.data.count}</span>
  ) : (
    <span className="chip chip-error">⚠ Chain broken at #{v.data.broken_at}</span>
  );
}

function Forbidden() {
  return (
    <div className="card text-sub text-muted">
      Your role doesn't have access to this panel (separation of duties). Switch the actor above.
    </div>
  );
}

function Monitor() {
  const holds = useComplianceHolds();
  if (holds.isLoading) return <Loading />;
  if (holds.error) return <ErrorBanner message={(holds.error as Error).message} />;
  const items = holds.data?.items ?? [];
  return (
    <div className="card-flat">
      <div className="flex items-center justify-between px-6 pt-6">
        <Eyebrow muted>Gate exceptions — deferred &amp; blocked</Eyebrow>
        <span className="text-mini text-muted">{items.length} held</span>
      </div>
      {items.length === 0 ? (
        <div className="p-6 text-sub text-muted">No compliance holds.</div>
      ) : (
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
            {items.slice(0, 80).map((h, i) => (
              <tr key={i}>
                <td className="mono text-ink">{h.account_id}</td>
                <td>
                  <Chip tone={h.block === 'grievance_hold' ? 'error' : 'warning'}>
                    {titleCase(h.block)}
                  </Chip>
                </td>
                <td className="text-sub text-muted">{h.reason}</td>
                <td className="mono text-mini text-muted">{absDate(h.run_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Grievances() {
  const g = useGrievances();
  const resolve = useResolveGrievance();
  if (g.isLoading) return <Loading />;
  if (g.error) return <Forbidden />;
  const items = g.data?.items ?? [];
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>Grievance queue — holds &amp; SLA</Eyebrow>
      </div>
      {items.length === 0 ? (
        <div className="p-6 text-sub text-muted">No grievances.</div>
      ) : (
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>ID</th>
              <th>Borrower</th>
              <th>Category</th>
              <th>Status</th>
              <th>Hold</th>
              <th>SLA due</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {items.map((it) => (
              <tr key={it.id}>
                <td className="mono">{it.id}</td>
                <td className="mono text-muted">#{it.borrower_id}</td>
                <td className="text-sub">{titleCase(it.category)}</td>
                <td>
                  <Chip tone={it.status === 'resolved' ? 'success' : 'warning'}>
                    {titleCase(it.status)}
                  </Chip>
                </td>
                <td>
                  <Chip tone={it.hold_active ? 'error' : 'grey'}>
                    {it.hold_active ? 'Active' : 'Lifted'}
                  </Chip>
                </td>
                <td className="mono text-mini text-muted">{absDate(it.sla_due_at)}</td>
                <td className="right">
                  {it.status !== 'resolved' && (
                    <button
                      className="btn btn-outline btn-sm"
                      disabled={resolve.isPending}
                      onClick={() => resolve.mutate(it.id)}
                    >
                      Resolve →
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Policy() {
  const p = usePolicy();
  const update = useUpdatePolicy();
  if (p.isLoading) return <Loading />;
  if (p.error) return <Forbidden />;
  if (!p.data) return null;
  const d = p.data;
  return (
    <div className="card flex flex-col gap-4">
      <Eyebrow muted>Compliance policy</Eyebrow>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Toggle
          label="Female-agent rule"
          on={d.female_agent_rule}
          onChange={(v) => update.mutate({ female_agent_rule: v })}
        />
        <Toggle
          label="Grievance blocks escalation"
          on={d.grievance_blocks_escalation}
          onChange={(v) => update.mutate({ grievance_blocks_escalation: v })}
        />
        <Toggle
          label="Third-party contact allowed"
          on={d.third_party_contact_allowed}
          onChange={(v) => update.mutate({ third_party_contact_allowed: v })}
        />
      </div>
      <div className="text-sub text-muted">
        Calling window <span className="mono text-ink">{d.calling_window_start}</span>–
        <span className="mono text-ink">{d.calling_window_end}</span> · quiet dates{' '}
        <span className="mono text-ink">{d.quiet_dates.length}</span>
      </div>
      {update.isSuccess && <div className="text-mini text-success">Policy updated &amp; audited.</div>}
    </div>
  );
}

function Toggle({
  label,
  on,
  onChange,
}: {
  label: string;
  on: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between rounded-control border border-line px-4 py-3">
      <span className="text-sub text-ink">{label}</span>
      <button
        className={`chip-btn ${on ? 'active' : ''}`}
        onClick={() => onChange(!on)}
      >
        {on ? 'On' : 'Off'}
      </button>
    </div>
  );
}

function Rbac() {
  const u = useUsers();
  if (u.isLoading) return <Loading />;
  if (u.error) return <Forbidden />;
  const items = u.data?.items ?? [];
  return (
    <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>Users &amp; roles</Eyebrow>
      </div>
      <table className="tbl mt-3">
        <thead>
          <tr>
            <th>Name</th>
            <th>Email</th>
            <th>Roles</th>
          </tr>
        </thead>
        <tbody>
          {items.map((it) => (
            <tr key={it.id}>
              <td className="text-ink">{it.name}</td>
              <td className="mono text-mini text-muted">{it.email}</td>
              <td>
                {it.roles.map((r) => (
                  <Chip key={r} tone="blue">
                    {titleCase(r)}
                  </Chip>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AuditExplorer() {
  const audit = useAudit();
  if (audit.isLoading) return <Loading />;
  if (audit.error) return <ErrorBanner message={(audit.error as Error).message} />;
  const items = audit.data?.items ?? [];
  return (
    <div className="card-flat">
      <div className="flex items-center justify-between px-6 pt-6">
        <Eyebrow muted>Tamper-evident audit log</Eyebrow>
        <ChainBadge />
      </div>
      <table className="tbl mt-3">
        <thead>
          <tr>
            <th>When</th>
            <th>Actor</th>
            <th>Event</th>
            <th>Target</th>
            <th>Hash</th>
          </tr>
        </thead>
        <tbody>
          {items.slice(0, 100).map((a) => (
            <tr key={a.id}>
              <td className="mono text-mini text-muted">{absDate(a.at)}</td>
              <td>
                <Chip tone={a.actor_id ? 'blue' : 'grey'}>{a.actor ?? 'system'}</Chip>
              </td>
              <td className="text-sub font-medium text-ink">{titleCase(a.event)}</td>
              <td className="mono text-sub text-muted">{a.account_id ?? '—'}</td>
              <td className="mono text-mini text-muted">{a.entry_hash}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Reports() {
  const from = new Date(Date.now() - 40 * 86400000).toISOString();
  const to = new Date(Date.now() + 86400000).toISOString();
  const [run, setRun] = useState(false);
  const rbi = useReport('rbi-pack', from, to, run);
  const exc = useReport('exception', from, to, run);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <button className="btn btn-blue" onClick={() => setRun(true)}>
          Generate RBI pack &amp; exception report →
        </button>
        <span className="text-mini text-muted">last 40 days</span>
      </div>
      {run && (rbi.error || exc.error) && <Forbidden />}
      {run && rbi.data && (
        <div className="card">
          <Eyebrow muted>RBI audit pack</Eyebrow>
          <pre className="mono mt-3 overflow-auto text-mini text-ink">
            {JSON.stringify(rbi.data, null, 2)}
          </pre>
        </div>
      )}
      {run && exc.data && (
        <div className="card">
          <Eyebrow muted>Exception report</Eyebrow>
          <pre className="mono mt-3 overflow-auto text-mini text-ink">
            {JSON.stringify(exc.data, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}