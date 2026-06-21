import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type {
  AccountDetail,
  AccountList,
  AuditItem,
  AccountMlScores,
  CampaignItem,
  CampaignResults,
  ChampionChallenger,
  CohortRow,
  ComplianceHold,
  ConnectorCatalogue,
  DlqEntry,
  DltItem,
  Fairness,
  GrievanceItem,
  ImportanceItem,
  Metrics,
  MlRegistryItem,
  NpaFormation,
  Operational,
  PolicyConfigFull,
  PresentationItem,
  RecoveryRow,
  RollRates,
  Strategy,
  SyncRunItem,
  TemplateItem,
  TransitionMatrix,
  UserItem,
  WebhookEventItem,
} from './types';

/** Single-tenant demo: the seeder creates lender id 1. */
export const LENDER_ID = 1;

const BASE = '/api';

/** Minimal actor identity (Phase 2B): the selected demo user id, sent as X-Actor-User. */
export function getActorId(): string | null {
  return localStorage.getItem('actorUserId');
}
export function setActorId(id: string | null): void {
  if (id) localStorage.setItem('actorUserId', id);
  else localStorage.removeItem('actorUserId');
}

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const actor = getActorId();
  const res = await fetch(`${BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(actor ? { 'X-Actor-User': actor } : {}),
    },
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
  delinquency_bucket?: string;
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

export function useRollRates() {
  return useQuery({
    queryKey: ['roll-rates', LENDER_ID],
    queryFn: () => http<RollRates>(`/analytics/${LENDER_ID}/roll-rates`),
  });
}

export function useTransitionMatrix() {
  return useQuery({
    queryKey: ['transition', LENDER_ID],
    queryFn: () => http<TransitionMatrix>(`/analytics/${LENDER_ID}/transition-matrix`),
  });
}

export function useNpaFormation() {
  return useQuery({
    queryKey: ['npa-formation', LENDER_ID],
    queryFn: () => http<NpaFormation>(`/analytics/${LENDER_ID}/npa-formation`),
  });
}

export function useRecoveryByBucket() {
  return useQuery({
    queryKey: ['recovery', LENDER_ID],
    queryFn: () => http<{ rows: RecoveryRow[] }>(`/analytics/${LENDER_ID}/recovery-by-bucket`),
  });
}

export function useOperational() {
  return useQuery({
    queryKey: ['operational', LENDER_ID],
    queryFn: () => http<Operational>(`/analytics/${LENDER_ID}/operational`),
  });
}

export function useCohorts() {
  return useQuery({
    queryKey: ['cohorts', LENDER_ID],
    queryFn: () => http<{ as_of: string; rows: CohortRow[] }>(`/analytics/${LENDER_ID}/cohorts`),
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

// --- Phase 2B compliance console ---
export function useAuditVerify() {
  return useQuery({
    queryKey: ['audit-verify', LENDER_ID],
    queryFn: () => http<{ ok: boolean; count: number; broken_at?: number }>(
      `/audit/verify?lender_id=${LENDER_ID}`,
    ),
  });
}

export function useDemoUsers() {
  return useQuery({
    queryKey: ['demo-users', LENDER_ID],
    queryFn: () => http<{ users: Record<string, number> }>(
      `/compliance/users/seed/${LENDER_ID}`,
      { method: 'POST' },
    ),
  });
}

export function useGrievances() {
  return useQuery({
    queryKey: ['grievances', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: GrievanceItem[] }>(`/compliance/grievances/${LENDER_ID}`),
    retry: false,
  });
}

export function useResolveGrievance() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      http(`/compliance/grievances/${id}/resolve`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['grievances'] }),
  });
}

export function usePolicy() {
  return useQuery({
    queryKey: ['policy', LENDER_ID, getActorId()],
    queryFn: () => http<PolicyConfigFull>(`/compliance/policy/${LENDER_ID}`),
    retry: false,
  });
}

export function useUpdatePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<PolicyConfigFull>) =>
      http(`/compliance/policy/${LENDER_ID}`, { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policy'] }),
  });
}

export function useUsers() {
  return useQuery({
    queryKey: ['users', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: UserItem[] }>(`/compliance/users/${LENDER_ID}`),
    retry: false,
  });
}

export function useConnectorCatalogue() {
  return useQuery({
    queryKey: ['connectors', LENDER_ID, getActorId()],
    queryFn: () => http<ConnectorCatalogue>(`/connectors/${LENDER_ID}`),
    retry: false,
  });
}
export function usePresentations() {
  return useQuery({
    queryKey: ['presentations', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: PresentationItem[] }>(`/connectors/${LENDER_ID}/presentations`),
    retry: false,
  });
}
export function useSyncRuns() {
  return useQuery({
    queryKey: ['sync-runs', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: SyncRunItem[] }>(`/connectors/${LENDER_ID}/sync-runs`),
    retry: false,
  });
}
export function useWebhookEvents() {
  return useQuery({
    queryKey: ['webhook-events', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: WebhookEventItem[] }>(`/connectors/${LENDER_ID}/webhook-events`),
    retry: false,
  });
}
export function useDlq() {
  return useQuery({
    queryKey: ['dlq', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: DlqEntry[] }>(`/connectors/${LENDER_ID}/dlq`),
    retry: false,
  });
}

export function useMlRegistry() {
  return useQuery({
    queryKey: ['ml-registry', getActorId()],
    queryFn: () => http<{ items: MlRegistryItem[] }>('/ml/registry'),
    retry: false,
  });
}
export function useChampionChallenger() {
  return useQuery({
    queryKey: ['ml-cc', LENDER_ID, getActorId()],
    queryFn: () => http<ChampionChallenger>(`/ml/champion-challenger/${LENDER_ID}`),
    retry: false,
  });
}
export function useFairness() {
  return useQuery({
    queryKey: ['ml-fairness', LENDER_ID, getActorId()],
    queryFn: () => http<Fairness>(`/ml/fairness/${LENDER_ID}`),
    retry: false,
  });
}
export function useImportance(model: string) {
  return useQuery({
    queryKey: ['ml-importance', model, getActorId()],
    queryFn: () => http<{ importance: ImportanceItem[] }>(`/ml/importance/${model}`),
    retry: false,
  });
}
export function useAccountScores(accountId: string | undefined) {
  return useQuery({
    queryKey: ['ml-scores', accountId, getActorId()],
    queryFn: () => http<AccountMlScores>(`/ml/scores/${accountId}`),
    enabled: !!accountId,
    retry: false,
  });
}

export function useReport(kind: 'rbi-pack' | 'exception', from: string, to: string, enabled: boolean) {
  return useQuery({
    queryKey: ['report', kind, LENDER_ID, getActorId()],
    queryFn: () =>
      http<Record<string, unknown>>(
        `/compliance/reports/${LENDER_ID}/${kind}?date_from=${from}&date_to=${to}`,
      ),
    enabled,
    retry: false,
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

// --- Phase 2F comms console ---
export function useTemplates() {
  return useQuery({
    queryKey: ['comms-templates', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: TemplateItem[] }>(`/comms/${LENDER_ID}/templates`),
    retry: false,
  });
}
export function useCreateTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      template_key: string;
      channel: string;
      language: string;
      name: string;
      body: string;
      bucket?: string | null;
      dlt_template_id?: string | null;
      dlt_header?: string | null;
    }) => http(`/comms/${LENDER_ID}/templates`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['comms-templates'] }),
  });
}
export function useTransitionTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, to }: { id: number; to: string }) =>
      http(`/comms/templates/${id}/transition`, {
        method: 'POST',
        body: JSON.stringify({ to }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['comms-templates'] }),
  });
}
export function useDlt() {
  return useQuery({
    queryKey: ['comms-dlt', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: DltItem[] }>(`/comms/${LENDER_ID}/dlt`),
    retry: false,
  });
}
export function useRegisterDlt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { kind: string; identifier: string }) =>
      http(`/comms/${LENDER_ID}/dlt/register`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['comms-dlt'] });
      qc.invalidateQueries({ queryKey: ['comms-templates'] });
    },
  });
}
export function useCreateCampaign() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      name: string;
      channel: string;
      segment: Record<string, unknown>;
      variants: { label: string; template_id: number; weight: number }[];
    }) => http(`/comms/${LENDER_ID}/campaigns`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['comms-campaigns'] }),
  });
}
export function useCampaigns() {
  return useQuery({
    queryKey: ['comms-campaigns', LENDER_ID, getActorId()],
    queryFn: () => http<{ items: CampaignItem[] }>(`/comms/${LENDER_ID}/campaigns`),
    retry: false,
  });
}
export function useCampaignResults(id: number | undefined) {
  return useQuery({
    queryKey: ['comms-results', id, getActorId()],
    queryFn: () => http<CampaignResults>(`/comms/campaigns/${id}/results`),
    enabled: !!id,
    retry: false,
  });
}
export function useRunCampaign() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await http(`/comms/campaigns/${id}/assign`, { method: 'POST' });
      return http<Record<string, number>>(`/comms/campaigns/${id}/run`, { method: 'POST' });
    },
    onSuccess: (_d, id) => {
      qc.invalidateQueries({ queryKey: ['comms-campaigns'] });
      qc.invalidateQueries({ queryKey: ['comms-results', id] });
    },
  });
}
