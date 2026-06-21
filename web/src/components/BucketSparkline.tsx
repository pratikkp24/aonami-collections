/** Pure-SVG daily bucket-history sparkline (no chart lib). Severity drives bar height + color. */
import type { BucketHistoryPoint, DelinquencyBucket } from '../lib/types';
import { colors } from '../design/tokens';

const SEVERITY: Record<DelinquencyBucket, number> = {
  current: 0,
  sma_0: 1,
  sma_1: 2,
  sma_2: 3,
  npa: 4,
  written_off: 5,
};

const FILL: Record<DelinquencyBucket, string> = {
  current: colors.success,
  sma_0: colors.lightBlue,
  sma_1: colors.warning,
  sma_2: colors.warning,
  npa: colors.error,
  written_off: colors.ink,
};

export function BucketSparkline({ history }: { history: BucketHistoryPoint[] }) {
  if (!history.length) return <span className="text-mini text-muted">No history</span>;
  const w = 220;
  const h = 36;
  const n = history.length;
  const bw = w / n;
  const maxSev = 5;
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Bucket history">
      {history.map((p, i) => {
        const sev = SEVERITY[p.bucket];
        const barH = 4 + (sev / maxSev) * (h - 6);
        return (
          <rect
            key={i}
            x={i * bw}
            y={h - barH}
            width={Math.max(1, bw - 1)}
            height={barH}
            rx={1}
            fill={FILL[p.bucket]}
            opacity={0.9}
          />
        );
      })}
    </svg>
  );
}
