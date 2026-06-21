/** Recharts-based charts, isolated here so they can be lazy-loaded (keeps recharts out of the
 * initial bundle — resolves the Phase-1 bundle-size warning). */
import {
  Bar,
  BarChart,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { colors } from '../design/tokens';
import type { CohortRow } from '../lib/types';

const AXIS = { fontSize: 11, fill: colors.muted };

export function BarMini({
  data,
  fillByKey,
}: {
  data: { name: string; value: number; key?: string }[];
  fillByKey?: Record<string, string>;
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data}>
        <XAxis dataKey="name" tick={AXIS} axisLine={{ stroke: colors.line }} tickLine={false} />
        <YAxis tick={AXIS} axisLine={false} tickLine={false} width={28} />
        <Tooltip cursor={{ fill: colors.cloud }} />
        <Bar dataKey="value" radius={[6, 6, 0, 0]} fill={colors.blue}>
          {fillByKey &&
            data.map((d) => <Cell key={d.key ?? d.name} fill={fillByKey[d.key ?? ''] ?? colors.blue} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function CohortChart({ rows }: { rows: CohortRow[] }) {
  const data = rows.map((r) => ({
    name: r.vintage,
    Delinquent: Math.round(r.delinquent_pct * 100),
    NPA: Math.round(r.npa_pct * 100),
  }));
  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data}>
        <XAxis dataKey="name" tick={AXIS} axisLine={{ stroke: colors.line }} tickLine={false} />
        <YAxis tick={AXIS} axisLine={false} tickLine={false} width={32} unit="%" />
        <Tooltip />
        <Line type="monotone" dataKey="Delinquent" stroke={colors.warning} strokeWidth={2} dot={false} />
        <Line type="monotone" dataKey="NPA" stroke={colors.error} strokeWidth={2} dot={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}
