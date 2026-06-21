// Comms & campaigns console (Phase 2F). Template studio + approval queue + DLT registry + A/B
// campaign builder/analytics. All UI here is fully wired to existing endpoints in
// api/app/comms/router.py — nothing on this screen is faked client-side.
//
// BACKEND PICKUP (sandbox seams left for the dev — UI already calls these, just swap the impl):
//   1. DLT/Meta registration is auto-approved in sandbox (api/app/comms/dlt.py::register). Replace
//      with a real DLT/TRAI + Meta WhatsApp submission + async status poll; the registry table and
//      this UI already model pending/rejected states.
//   2. Campaign send uses the keyless mock provider (api/app/comms/campaigns.py::run_campaign).
//      Wire to the real telephony/WhatsApp connectors (api/app/connectors) for live delivery.
//   3. Throttle (throttle_per_min) is modelled logically only — no real rate-limit backpressure yet.
//   4. Campaign runs are synchronous here; for large segments move run_campaign to a background job
//      and stream progress (the status field already supports running/completed).
import { useEffect, useState } from 'react';
import { Chip, Eyebrow, Loading } from '../components/primitives';
import type { Tone } from '../lib/format';
import {
  getActorId,
  setActorId,
  useCampaignResults,
  useCampaigns,
  useCreateCampaign,
  useCreateTemplate,
  useDemoUsers,
  useDlt,
  useRegisterDlt,
  useRunCampaign,
  useTemplates,
  useTransitionTemplate,
} from '../lib/api';
import type { TemplateItem } from '../lib/types';
import { pct, titleCase } from '../lib/format';

const TABS = ['Templates', 'DLT registry', 'Campaigns'] as const;
type Tab = (typeof TABS)[number];

// Forward lifecycle actions per current template status (mirrors comms/templates.py _TRANSITIONS).
const NEXT: Record<string, { to: string; label: string; tone: string }[]> = {
  draft: [{ to: 'submitted', label: 'Submit', tone: 'btn-blue' }],
  submitted: [
    { to: 'approved', label: 'Approve', tone: 'btn-primary' },
    { to: 'rejected', label: 'Reject', tone: 'btn-danger' },
  ],
  approved: [{ to: 'active', label: 'Activate', tone: 'btn-primary' }],
  active: [{ to: 'paused', label: 'Pause', tone: 'btn-outline' }],
  paused: [{ to: 'active', label: 'Resume', tone: 'btn-primary' }],
};

const STATUS_TONE: Record<string, Tone> = {
  draft: 'grey',
  submitted: 'warning',
  approved: 'blue',
  active: 'success',
  paused: 'warning',
  rejected: 'error',
};

export function Comms() {
  const demoUsers = useDemoUsers();
  const [tab, setTab] = useState<Tab>('Templates');
  const [actorRole, setActorRole] = useState<string>('');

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
      window.location.reload();
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Communications</Eyebrow>
          <h1 className="h-page mt-1 text-ink">Comms &amp; campaigns</h1>
          <div className="mt-1 text-sub text-muted">
            DLT-gated SMS · WhatsApp template approval · consent-checked A/B campaigns
          </div>
        </div>
        <label className="flex items-center gap-2 text-sub text-muted">
          Acting as
          <select className="pill-input" value={actorRole} onChange={(e) => onActor(e.target.value)}>
            {demoUsers.data &&
              Object.keys(demoUsers.data.users).map((r) => (
                <option key={r} value={r}>
                  {titleCase(r)}
                </option>
              ))}
          </select>
        </label>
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

      {tab === 'Templates' && <Templates />}
      {tab === 'DLT registry' && <Dlt />}
      {tab === 'Campaigns' && <Campaigns />}
    </div>
  );
}

function Forbidden() {
  return <div className="card text-sub text-muted">Comms console requires admin / compliance-officer.</div>;
}

function Templates() {
  const tpls = useTemplates();
  const transition = useTransitionTemplate();
  if (tpls.isLoading) return <Loading />;
  if (tpls.error) return <Forbidden />;
  const items = tpls.data?.items ?? [];
  return (
    <div className="flex flex-col gap-4">
      <CreateTemplate />
      <div className="card-flat">
      <div className="px-6 pt-6">
        <Eyebrow muted>Template studio — versioned, multilingual, approval-gated</Eyebrow>
        <div className="mt-1 text-mini text-muted">
          A template can be sent only when its lifecycle and registration gates pass. The action
          column doubles as the approval queue.
        </div>
      </div>
      {items.length === 0 ? (
        <div className="p-6 text-sub text-muted">No templates yet. Run the simulation to seed an A/B campaign.</div>
      ) : (
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>Name</th>
              <th>Channel</th>
              <th>Lang</th>
              <th>Status</th>
              <th>Sendable</th>
              <th>Lifecycle</th>
            </tr>
          </thead>
          <tbody>
            {items.map((t) => (
              <TemplateRow key={t.id} t={t} onTransition={(to) => transition.mutate({ id: t.id, to })} />
            ))}
          </tbody>
        </table>
      )}
      </div>
    </div>
  );
}

function CreateTemplate() {
  const create = useCreateTemplate();
  const [open, setOpen] = useState(false);
  const [channel, setChannel] = useState('whatsapp');
  const [name, setName] = useState('');
  const [key, setKey] = useState('');
  const [language, setLanguage] = useState('en');
  const [body, setBody] = useState('');
  const [dltTemplate, setDltTemplate] = useState('');
  const [dltHeader, setDltHeader] = useState('');

  const submit = () => {
    create.mutate(
      {
        template_key: key,
        channel,
        language,
        name,
        body,
        // SMS needs both DLT ids to ever become sendable (enforced server-side at send).
        dlt_template_id: channel === 'sms' ? dltTemplate || null : null,
        dlt_header: channel === 'sms' ? dltHeader || null : null,
      },
      {
        onSuccess: () => {
          setName('');
          setKey('');
          setBody('');
          setDltTemplate('');
          setDltHeader('');
          setOpen(false);
        },
      },
    );
  };

  if (!open) {
    return (
      <div className="card flex items-center justify-between">
        <span className="text-sub text-muted">Draft a new template — it starts in draft and walks the approval lifecycle.</span>
        <button className="btn btn-primary" onClick={() => setOpen(true)}>
          New template
        </button>
      </div>
    );
  }
  return (
    <div className="card flex flex-col gap-3">
      <Eyebrow muted>New template</Eyebrow>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Channel">
          <select className="pill-input" value={channel} onChange={(e) => setChannel(e.target.value)}>
            <option value="whatsapp">WhatsApp</option>
            <option value="sms">SMS</option>
          </select>
        </Field>
        <Field label="Language">
          <input className="pill-input" value={language} onChange={(e) => setLanguage(e.target.value)} />
        </Field>
        <Field label="Name">
          <input
            className="pill-input"
            placeholder="Gentle reminder"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        <Field label="Template key">
          <input
            className="pill-input"
            placeholder="sma0-reminder"
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
        </Field>
      </div>
      <Field label="Body — use {name} {amt} {dpd} {link}">
        <textarea
          className="pill-input"
          rows={2}
          placeholder="Hi {name}, your EMI {amt} is due. Pay easily: {link}"
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
      </Field>
      {channel === 'sms' && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="DLT template id">
            <input className="pill-input" value={dltTemplate} onChange={(e) => setDltTemplate(e.target.value)} />
          </Field>
          <Field label="DLT header (sender id)">
            <input className="pill-input" value={dltHeader} onChange={(e) => setDltHeader(e.target.value)} />
          </Field>
        </div>
      )}
      <div className="flex gap-2">
        <button
          className="btn btn-primary"
          disabled={!name || !key || !body || create.isPending}
          onClick={submit}
        >
          {create.isPending ? 'Creating…' : 'Create draft'}
        </button>
        <button className="btn btn-ghost" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-mini text-muted">
      {label}
      {children}
    </label>
  );
}

function TemplateRow({ t, onTransition }: { t: TemplateItem; onTransition: (to: string) => void }) {
  return (
    <tr>
      <td className="text-ink">
        {t.name}
        <span className="ml-2 mono text-mini text-muted">
          {t.template_key} v{t.version}
        </span>
      </td>
      <td>
        <Chip tone={t.channel === 'sms' ? 'blue' : 'grey'}>{titleCase(t.channel)}</Chip>
      </td>
      <td className="mono text-mini text-muted">{t.language}</td>
      <td>
        <Chip tone={STATUS_TONE[t.status] ?? 'grey'}>{titleCase(t.status)}</Chip>
      </td>
      <td>
        {t.sendable ? (
          <Chip tone="success">Sendable</Chip>
        ) : (
          <span className="flex items-center gap-2">
            <Chip tone="error">Blocked</Chip>
            <span className="text-mini text-muted">{t.block_reason}</span>
          </span>
        )}
      </td>
      <td>
        <span className="flex gap-2">
          {(NEXT[t.status] ?? []).map((a) => (
            <button key={a.to} className={`btn btn-sm ${a.tone}`} onClick={() => onTransition(a.to)}>
              {a.label}
            </button>
          ))}
          {(NEXT[t.status] ?? []).length === 0 && <span className="text-mini text-muted">—</span>}
        </span>
      </td>
    </tr>
  );
}

function Dlt() {
  const dlt = useDlt();
  const register = useRegisterDlt();
  const [kind, setKind] = useState('header');
  const [identifier, setIdentifier] = useState('');
  if (dlt.isLoading) return <Loading />;
  if (dlt.error) return <Forbidden />;
  const items = dlt.data?.items ?? [];
  return (
    <div className="flex flex-col gap-4">
      <div className="card">
        <Eyebrow muted>Register a DLT / TRAI entity — unlocks SMS sendability</Eyebrow>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-mini text-muted">
            Kind
            <select className="pill-input" value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="header">Header (sender ID)</option>
              <option value="template">Template ID</option>
              <option value="pe_tm">PE / TM</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-mini text-muted">
            Identifier
            <input
              className="pill-input"
              placeholder="AONAMI or DLT-1001"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
            />
          </label>
          <button
            className="btn btn-primary"
            disabled={!identifier || register.isPending}
            onClick={() => {
              register.mutate({ kind, identifier });
              setIdentifier('');
            }}
          >
            Register
          </button>
        </div>
      </div>
      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Registered entities</Eyebrow>
        </div>
        {items.length === 0 ? (
          <div className="p-6 text-sub text-muted">Nothing registered yet — SMS sends are blocked.</div>
        ) : (
          <table className="tbl mt-3">
            <thead>
              <tr>
                <th>Kind</th>
                <th>Identifier</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.map((d) => (
                <tr key={d.id}>
                  <td className="text-ink">{titleCase(d.kind)}</td>
                  <td className="mono text-sub text-ink">{d.identifier}</td>
                  <td>
                    <Chip tone={d.status === 'registered' ? 'success' : 'warning'}>
                      {titleCase(d.status)}
                    </Chip>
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

function Campaigns() {
  const camps = useCampaigns();
  const [selected, setSelected] = useState<number | undefined>();
  if (camps.isLoading) return <Loading />;
  if (camps.error) return <Forbidden />;
  const items = camps.data?.items ?? [];
  return (
    <div className="flex flex-col gap-4">
      <CampaignBuilder />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_1.4fr]">
      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Campaigns</Eyebrow>
        </div>
        {items.length === 0 ? (
          <div className="p-6 text-sub text-muted">No campaigns. Run the simulation to seed an A/B campaign.</div>
        ) : (
          <table className="tbl mt-3">
            <thead>
              <tr>
                <th>Name</th>
                <th>Channel</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr
                  key={c.id}
                  className={`list-row ${selected === c.id ? 'row-active' : ''}`}
                  onClick={() => setSelected(c.id)}
                >
                  <td className="text-ink">{c.name}</td>
                  <td>
                    <Chip tone="grey">{titleCase(c.channel)}</Chip>
                  </td>
                  <td>
                    <Chip tone={c.status === 'completed' ? 'success' : 'grey'}>
                      {titleCase(c.status)}
                    </Chip>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <CampaignDetail id={selected} />
      </div>
    </div>
  );
}

function CampaignBuilder() {
  const tpls = useTemplates();
  const create = useCreateCampaign();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [channel, setChannel] = useState('whatsapp');
  const [bucket, setBucket] = useState('');
  const [armA, setArmA] = useState<number | ''>('');
  const [armB, setArmB] = useState<number | ''>('');

  // Only active+sendable templates of the chosen channel can be a campaign arm.
  const eligible = (tpls.data?.items ?? []).filter((t) => t.channel === channel && t.sendable);

  const submit = () => {
    const variants = [
      armA !== '' && { label: 'A', template_id: Number(armA), weight: 50 },
      armB !== '' && { label: 'B', template_id: Number(armB), weight: 50 },
    ].filter(Boolean) as { label: string; template_id: number; weight: number }[];
    create.mutate(
      {
        name,
        channel,
        segment: bucket ? { bucket } : {},
        variants,
      },
      {
        onSuccess: () => {
          setName('');
          setBucket('');
          setArmA('');
          setArmB('');
          setOpen(false);
        },
      },
    );
  };

  if (!open) {
    return (
      <div className="card flex items-center justify-between">
        <span className="text-sub text-muted">
          Build an A/B campaign — pick a segment and two sendable templates, then assign + run.
        </span>
        <button className="btn btn-primary" onClick={() => setOpen(true)}>
          New campaign
        </button>
      </div>
    );
  }
  return (
    <div className="card flex flex-col gap-3">
      <Eyebrow muted>New A/B campaign</Eyebrow>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Field label="Name">
          <input className="pill-input" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Channel">
          <select className="pill-input" value={channel} onChange={(e) => setChannel(e.target.value)}>
            <option value="whatsapp">WhatsApp</option>
            <option value="sms">SMS</option>
          </select>
        </Field>
        <Field label="Segment — delinquency bucket">
          <select className="pill-input" value={bucket} onChange={(e) => setBucket(e.target.value)}>
            <option value="">All accounts</option>
            <option value="sma_0">SMA-0</option>
            <option value="sma_1">SMA-1</option>
            <option value="sma_2">SMA-2</option>
            <option value="npa">NPA</option>
          </select>
        </Field>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Arm A template">
          <ArmSelect value={armA} onChange={setArmA} options={eligible} />
        </Field>
        <Field label="Arm B template">
          <ArmSelect value={armB} onChange={setArmB} options={eligible} />
        </Field>
      </div>
      {eligible.length < 2 && (
        <div className="text-mini text-muted">
          Need at least two active, sendable {titleCase(channel)} templates to run an A/B — approve
          some in the Templates tab first.
        </div>
      )}
      <div className="flex gap-2">
        <button
          className="btn btn-primary"
          disabled={!name || armA === '' || armB === '' || armA === armB || create.isPending}
          onClick={submit}
        >
          {create.isPending ? 'Creating…' : 'Create campaign'}
        </button>
        <button className="btn btn-ghost" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function ArmSelect({
  value,
  onChange,
  options,
}: {
  value: number | '';
  onChange: (v: number | '') => void;
  options: TemplateItem[];
}) {
  return (
    <select
      className="pill-input"
      value={value}
      onChange={(e) => onChange(e.target.value ? Number(e.target.value) : '')}
    >
      <option value="">Select template…</option>
      {options.map((t) => (
        <option key={t.id} value={t.id}>
          {t.name} ({t.template_key} v{t.version})
        </option>
      ))}
    </select>
  );
}

function CampaignDetail({ id }: { id: number | undefined }) {
  const results = useCampaignResults(id);
  const run = useRunCampaign();
  if (!id) {
    return <div className="card text-sub text-muted">Select a campaign to see its A/B analytics.</div>;
  }
  const data = results.data;
  return (
    <div className="card flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <Eyebrow muted>A/B analytics</Eyebrow>
        <button className="btn btn-sm btn-blue" disabled={run.isPending} onClick={() => run.mutate(id)}>
          {run.isPending ? 'Running…' : 'Assign + run'}
        </button>
      </div>
      {results.isLoading || !data ? (
        <Loading />
      ) : data.variants.length === 0 ? (
        <div className="text-sub text-muted">No recipients yet. Assign + run to dispatch.</div>
      ) : (
        <>
          <table className="tbl">
            <thead>
              <tr>
                <th>Arm</th>
                <th className="right">Sent</th>
                <th className="right">Delivered</th>
                <th className="right">Engaged</th>
                <th className="right">Converted</th>
                <th className="right">Conv. rate</th>
              </tr>
            </thead>
            <tbody>
              {data.variants.map((v) => (
                <tr key={v.variant} className={data.winner === v.variant ? 'row-active' : ''}>
                  <td className="text-ink">
                    {v.variant}
                    {data.winner === v.variant && <Chip tone="success">Winner</Chip>}
                  </td>
                  <td className="right mono">{v.sent}</td>
                  <td className="right mono">{v.delivered}</td>
                  <td className="right mono">{v.engaged}</td>
                  <td className="right mono">{v.converted}</td>
                  <td className="right mono text-ink">{pct(v.conversion_rate, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="text-mini text-muted">
            Winner is chosen by conversion rate, then engagement. A/B split is deterministic per
            account; consent withdrawals drop recipients at send.
          </div>
        </>
      )}
    </div>
  );
}
