import type { Channel, DelinquencyBucket, RiskBucket, Status } from './types';

/** ₹ with Indian digit grouping (e.g. ₹12,34,567). */
export function inr(value: string | number): string {
  const n = typeof value === 'string' ? Number(value) : value;
  if (Number.isNaN(n)) return '₹0';
  return '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: 0 });
}

export function absDate(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

export function relDate(iso: string | null): string {
  if (!iso) return '—';
  const diff = new Date(iso).getTime() - Date.now();
  const abs = Math.abs(diff);
  const mins = Math.round(abs / 60000);
  const hrs = Math.round(abs / 3600000);
  const days = Math.round(abs / 86400000);
  const future = diff > 0;
  let label: string;
  if (mins < 60) label = `${mins}m`;
  else if (hrs < 24) label = `${hrs}h`;
  else label = `${days}d`;
  return future ? `in ${label}` : `${label} ago`;
}

const CHANNEL_LABELS: Record<string, string> = {
  whatsapp: 'WhatsApp',
  sms: 'SMS',
  email: 'Email',
  voicebot: 'Voicebot',
  agent_call: 'Agent call',
  agency: 'Agency',
  legal: 'Legal',
  wait: 'Wait',
  stop: 'Stop',
};

export function channelLabel(c: Channel | null | undefined): string {
  if (!c) return '—';
  return CHANNEL_LABELS[c] ?? c;
}

const STATUS_LABELS: Record<Status, string> = {
  active: 'Active',
  promise_to_pay: 'Promise to pay',
  partially_paid: 'Partially paid',
  paid: 'Paid',
  settled: 'Settled',
  disputed: 'Disputed',
  in_legal: 'In legal',
  written_off: 'Written off',
};

export function statusLabel(s: Status): string {
  return STATUS_LABELS[s] ?? s;
}

export type Tone = 'blue' | 'success' | 'warning' | 'error' | 'grey';

export function bucketTone(b: RiskBucket): Tone {
  switch (b) {
    case 'self_cure':
    case 'low':
      return 'success';
    case 'medium':
      return 'warning';
    case 'high':
    case 'willful':
      return 'error';
    default:
      return 'grey';
  }
}

export function statusTone(s: Status): Tone {
  switch (s) {
    case 'paid':
    case 'settled':
      return 'success';
    case 'promise_to_pay':
    case 'partially_paid':
      return 'blue';
    case 'in_legal':
    case 'disputed':
    case 'written_off':
      return 'error';
    default:
      return 'grey';
  }
}

const DELINQUENCY_LABELS: Record<DelinquencyBucket, string> = {
  current: 'Current',
  sma_0: 'SMA-0',
  sma_1: 'SMA-1',
  sma_2: 'SMA-2',
  npa: 'NPA',
  written_off: 'Written off',
};

export function delinquencyLabel(b: DelinquencyBucket): string {
  return DELINQUENCY_LABELS[b] ?? b;
}

export function delinquencyTone(b: DelinquencyBucket): Tone {
  switch (b) {
    case 'current':
      return 'success';
    case 'sma_0':
      return 'blue';
    case 'sma_1':
    case 'sma_2':
      return 'warning';
    case 'npa':
      return 'error';
    default:
      return 'grey';
  }
}

export function pct(n: number, digits = 0): string {
  return `${(n * 100).toFixed(digits)}%`;
}

export function dpdTone(dpd: number): Tone {
  if (dpd <= 30) return 'success';
  if (dpd <= 60) return 'warning';
  return 'error';
}

export function titleCase(s: string): string {
  return s.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase());
}

/** Static Tailwind text-color class per tone (literals so Tailwind keeps them). */
export function toneText(tone: Tone): string {
  switch (tone) {
    case 'success':
      return 'text-success';
    case 'warning':
      return 'text-warning';
    case 'error':
      return 'text-error';
    case 'blue':
      return 'text-blue';
    default:
      return 'text-ink';
  }
}
