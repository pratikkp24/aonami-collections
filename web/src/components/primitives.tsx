import type { ReactNode } from 'react';
import type { Tone } from '../lib/format';
import { Icon } from './Icon';

const TONE_CHIP: Record<Tone, string> = {
  blue: 'chip-blue',
  success: 'chip-success',
  warning: 'chip-warning',
  error: 'chip-error',
  grey: 'chip-grey',
};

const TONE_DOT: Record<Tone, string> = {
  blue: 'dot-blue',
  success: 'dot-green',
  warning: 'dot-amber',
  error: 'dot-red',
  grey: 'dot-grey',
};

export function Chip({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`chip ${TONE_CHIP[tone]}`}>{children}</span>;
}

export function StatusDot({ tone }: { tone: Tone }) {
  return <span className={`dot ${TONE_DOT[tone]}`} />;
}

export function Eyebrow({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return <div className={muted ? 'eyebrow-muted' : 'eyebrow'}>{children}</div>;
}

export function KpiCard({
  label,
  value,
  sub,
  live,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  live?: boolean;
}) {
  return (
    <div className="card card-hover">
      <div className="flex items-center justify-between">
        <div className="eyebrow-muted">{label}</div>
        {live && (
          <span className="chip chip-blue">
            <span className="live-dot live-dot-pulse" /> Live
          </span>
        )}
      </div>
      <div className="kpi-num mt-3 text-ink">{value}</div>
      {sub && <div className="mt-2 text-sub text-muted">{sub}</div>}
    </div>
  );
}

export function EmptyState({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="card flex flex-col items-center justify-center py-12 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-full bg-cloud text-muted">
        <Icon name="activity" size={22} />
      </div>
      <div className="h-card mt-4 text-ink">{title}</div>
      {hint && <div className="mt-2 max-w-sm text-sub text-muted">{hint}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 p-6 text-sub text-muted">
      <span className="live-dot live-dot-pulse" />
      {label}…
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div className="card flex items-center gap-3" style={{ borderColor: 'var(--error)' }}>
      <span className="text-error">
        <Icon name="alert" size={18} />
      </span>
      <div className="text-sub text-ink">{message}</div>
    </div>
  );
}
