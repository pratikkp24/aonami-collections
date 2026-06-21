import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Link } from 'react-router-dom';
import { Icon } from '../components/Icon';
import {
  Chip,
  EmptyState,
  Eyebrow,
  KpiCard,
  Loading,
  ErrorBanner,
} from '../components/primitives';
import { colors } from '../design/tokens';
import { useMetrics } from '../lib/api';
import { absDate, channelLabel, inr, titleCase } from '../lib/format';

const BUCKET_ORDER = ['self_cure', 'low', 'medium', 'high', 'willful'];
const BUCKET_FILL: Record<string, string> = {
  self_cure: colors.success,
  low: colors.lightBlue,
  medium: colors.warning,
  high: colors.error,
  willful: colors.ink,
};

export function Dashboard() {
  const { data, isLoading, error } = useMetrics();

  if (isLoading) return <Loading label="Loading portfolio" />;
  if (error) return <ErrorBanner message={(error as Error).message} />;
  if (!data) return <EmptyState title="No data yet" hint="Run make seed && make simulate." />;

  const bucketData = BUCKET_ORDER.filter((b) => data.accounts_by_bucket[b]).map((b) => ({
    name: titleCase(b),
    key: b,
    value: data.accounts_by_bucket[b] ?? 0,
  }));
  const dpdData = Object.entries(data.dpd_bands).map(([name, value]) => ({ name, value }));

  const active =
    (data.accounts_by_status['active'] ?? 0) +
    (data.accounts_by_status['promise_to_pay'] ?? 0) +
    (data.accounts_by_status['partially_paid'] ?? 0);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Eyebrow>Portfolio</Eyebrow>
        <h1 className="h-page mt-1 text-ink">
          {data.accounts_total} accounts · {active} in active recovery
        </h1>
      </div>

      {/* KPI strip */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <KpiCard label="Total outstanding" value={<span className="mono">{inr(data.total_outstanding)}</span>} live />
        <KpiCard
          label="Resolution rate"
          value={<span className="mono">{Math.round(data.resolution_rate * 100)}%</span>}
          sub={`${data.accounts_by_status['paid'] ?? 0} paid · ${data.accounts_by_status['settled'] ?? 0} settled`}
        />
        <KpiCard label="Active accounts" value={<span className="mono">{active}</span>} />
        <KpiCard
          label="Cost to collect"
          value={<span className="mono">{inr(data.cost_to_collect_proxy)}</span>}
          sub="proxy · channel-weighted"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="card">
          <Eyebrow muted>Accounts by risk bucket</Eyebrow>
          <div className="mt-4 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bucketData}>
                <XAxis dataKey="name" tick={{ fontSize: 11, fill: colors.muted }} axisLine={{ stroke: colors.line }} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: colors.muted }} axisLine={false} tickLine={false} width={28} />
                <Tooltip cursor={{ fill: colors.cloud }} />
                <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                  {bucketData.map((d) => (
                    <Cell key={d.key} fill={BUCKET_FILL[d.key] ?? colors.blue} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <Eyebrow muted>DPD band distribution</Eyebrow>
          <div className="mt-4 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={dpdData}>
                <XAxis dataKey="name" tick={{ fontSize: 11, fill: colors.muted }} axisLine={{ stroke: colors.line }} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: colors.muted }} axisLine={false} tickLine={false} width={28} />
                <Tooltip cursor={{ fill: colors.cloud }} />
                <Bar dataKey="value" fill={colors.blue} radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Channel performance */}
        <div className="card-flat">
          <div className="px-6 pt-6">
            <Eyebrow muted>Channel performance</Eyebrow>
          </div>
          <table className="tbl mt-3">
            <thead>
              <tr>
                <th>Channel</th>
                <th className="right">Sent</th>
                <th className="right">Delivered</th>
                <th className="right">Engaged</th>
                <th className="right">Promised</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.channel_performance).map(([ch, p]) => (
                <tr key={ch}>
                  <td className="font-medium text-ink">{channelLabel(ch as never)}</td>
                  <td className="right mono">{p.sent ?? 0}</td>
                  <td className="right mono">{p.delivered ?? 0}</td>
                  <td className="right mono">{p.engaged ?? 0}</td>
                  <td className="right mono">{p.promised ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Recent escalations */}
        <div className="card-flat">
          <div className="px-6 pt-6">
            <Eyebrow muted>Recent escalations</Eyebrow>
          </div>
          {data.recent_escalations.length === 0 ? (
            <div className="p-6 text-sub text-muted">No agency/legal escalations yet.</div>
          ) : (
            <div className="mt-2 flex flex-col">
              {data.recent_escalations.map((e, i) => (
                <Link
                  key={i}
                  to={`/accounts/${e.title.split(' ')[0]}`}
                  className="flex items-center gap-3 border-b border-line px-6 py-3 last:border-none hover:bg-cloud"
                >
                  <Chip tone={e.channel === 'legal' ? 'error' : 'warning'}>
                    {channelLabel(e.channel)}
                  </Chip>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sub text-ink">{e.reason}</div>
                    <div className="text-mini text-muted">{absDate(e.at)}</div>
                  </div>
                  <span className="text-muted">
                    <Icon name="chevronRight" size={16} />
                  </span>
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
