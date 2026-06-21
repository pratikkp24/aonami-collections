import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type {
  AccountDetail,
  AccountList,
  AuditItem,
  ComplianceHold,
  Metrics,
  Strategy,
} from './types';

/** Single-tenant demo: the seeder creates lender id 1. */
export const LENDER_ID = 1;

const BASE = '/api';

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = body?.error?.message ?? message;
    } catch {
      /* ignore */
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export interface AccountFilters {
  risk_bucket?: string;
  status?: string;
  dpd_min?: number;
  dpd_max?: number;
  search?: string;
  page?: number;
  page_size?: number;
}

function qs(params: Record<string, unknown>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') u.set(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : '';
}

export function useMetrics() {
  return useQuery({
    queryKey: ['metrics', LENDER_ID],
    queryFn: () => http<Metrics>(`/metrics/${LENDER_ID}`),
  });
}

export function useAccounts(filters: AccountFilters) {
  return useQuery({
    queryKey: ['accounts', filters],
    queryFn: () => http<AccountList>(`/accounts${qs({ lender_id: LENDER_ID, ...filters })}`),
  });
}

export function useAccount(accountId: string | undefined) {
  return useQuery({
    queryKey: ['account', accountId],
    queryFn: () => http<AccountDetail>(`/accounts/${accountId}`),
    enabled: !!accountId,
  });
}

export function useStrategy() {
  return useQuery({
    queryKey: ['strategy', LENDER_ID],
    queryFn: () => http<Strategy>(`/strategy/${LENDER_ID}`),
  });
}

export function useAudit(accountId?: string) {
  return useQuery({
    queryKey: ['audit', LENDER_ID, accountId],
    queryFn: () =>
      http<{ items: AuditItem[] }>(`/audit${qs({ lender_id: LENDER_ID, account_id: accountId })}`),
  });
}

export function useComplianceHolds() {
  return useQuery({
    queryKey: ['compliance', LENDER_ID],
    queryFn: () => http<{ items: ComplianceHold[] }>(`/compliance/${LENDER_ID}`),
  });
}

export function useUnmask(accountId: string) {
  return useMutation({
    mutationFn: () =>
      http<{ borrower_name: string; phone_e164: string; email: string | null }>(
        `/accounts/${accountId}/unmask`,
        { method: 'POST' },
      ),
  });
}

export function useManualAction(accountId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      http<{ ok: boolean; message: string }>(`/accounts/${accountId}/actions`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['account', accountId] });
      qc.invalidateQueries({ queryKey: ['accounts'] });
    },
  });
}

export function useRecordPayment(accountId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { amount: number; source?: string }) =>
      http(`/accounts/${accountId}/payments`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['account', accountId] });
      qc.invalidateQueries({ queryKey: ['metrics'] });
    },
  });
}

export function useUpdateStrategy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      http<Strategy>(`/strategy/${LENDER_ID}`, {
        method: 'PUT',
        body: JSON.stringify(body),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['strategy', LENDER_ID] }),
  });
}
