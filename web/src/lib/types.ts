export type RiskBucket = 'self_cure' | 'low' | 'medium' | 'high' | 'willful';
export type DelinquencyBucket = 'current' | 'sma_0' | 'sma_1' | 'sma_2' | 'npa' | 'written_off';
export type NpaClass = 'sub_standard' | 'doubtful' | 'loss';
export type LifecycleState =
  | 'penal_charged'
  | 'ptp_open'
  | 'ptp_kept'
  | 'ptp_broken'
  | 'restructured'
  | 'ots_offered'
  | 'ots_settled';
export type Status =
  | 'active'
  | 'promise_to_pay'
  | 'partially_paid'
  | 'paid'
  | 'settled'
  | 'disputed'
  | 'in_legal'
  | 'written_off';
export type Channel =
  | 'whatsapp'
  | 'sms'
  | 'email'
  | 'voicebot'
  | 'agent_call'
  | 'agency'
  | 'legal'
  | 'wait'
  | 'stop';

export interface AccountListItem {
  account_id: string;
  borrower_name: string;
  phone_e164: string;
  risk_bucket: RiskBucket;
  delinquency_bucket: DelinquencyBucket;
  product: string;
  status: Status;
  dpd: number;
  outstanding: string;
  next_action_channel: Channel | null;
  next_run_at: string | null;
}

export interface AccountList {
  items: AccountListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface TimelineEvent {
  kind: 'decision' | 'attempt' | 'payment';
  at: string;
  channel: Channel | null;
  title: string;
  reason: string | null;
  outcome: string | null;
  compliance_block: string | null;
  detail: Record<string, unknown>;
}

export interface BucketHistoryPoint {
  date: string;
  bucket: DelinquencyBucket;
  dpd: number;
}

export interface FacilitySummary {
  account_id: string;
  product: string;
  facility_bucket: DelinquencyBucket;
  outstanding: string;
  dpd: number;
}

export interface AccountDetail {
  account_id: string;
  borrower_name: string;
  phone_e164: string;
  email: string | null;
  language: string;
  region: string;
  product: string;
  risk_bucket: RiskBucket;
  delinquency_bucket: DelinquencyBucket;
  facility_bucket: DelinquencyBucket;
  npa_class: NpaClass | null;
  lifecycle_state: LifecycleState | null;
  status: Status;
  dpd: number;
  outstanding: string;
  consent_whatsapp: boolean;
  dnd: boolean;
  ptp_date: string | null;
  contacts_today: number;
  next_run_at: string | null;
  next_action_channel: Channel | null;
  borrower_worst_bucket: DelinquencyBucket | null;
  facilities: FacilitySummary[];
  bucket_history: BucketHistoryPoint[];
  timeline: TimelineEvent[];
}

// --- Analytics ---
export interface RollRateRow {
  bucket: DelinquencyBucket;
  opening_count: number;
  opening_value: string;
  roll_forward_pct: number;
  roll_forward_value_pct: number;
  cure_pct: number;
  cure_value_pct: number;
}
export interface RollRates {
  from: string;
  to: string;
  rows: RollRateRow[];
}
export interface TransitionMatrix {
  from: string;
  to: string;
  labels: DelinquencyBucket[];
  matrix: number[][];
}
export interface NpaFormation {
  from: string;
  to: string;
  npa_formation_value: string;
  npa_formation_rate: number;
  gnpa_ratio: number;
  nnpa_ratio: number;
  provision_coverage_assumed: number;
}
export interface RecoveryRow {
  bucket: DelinquencyBucket;
  opening_value: string;
  recovered_value: string;
  recovery_pct: number;
}
export interface Operational {
  from: string;
  to: string;
  accounts: number;
  contact_rate: number;
  ptp_open: number;
  ptp_kept: number;
  ptp_broken: number;
  ptp_fulfilment_rate: number;
  broken_ptp_rate: number;
}
export interface CohortRow {
  vintage: string;
  accounts: number;
  delinquent_pct: number;
  npa_pct: number;
}

export interface Metrics {
  lender_id: number;
  total_outstanding: string;
  accounts_total: number;
  resolution_rate: number;
  accounts_by_bucket: Record<string, number>;
  accounts_by_status: Record<string, number>;
  dpd_bands: Record<string, number>;
  channel_performance: Record<string, Record<string, number>>;
  recent_escalations: TimelineEvent[];
  cost_to_collect_proxy: string;
}

export interface RungOut {
  risk_bucket: RiskBucket;
  rung_index: number;
  channel: Channel;
  wait_hours: number;
}

export interface ComplianceConfig {
  quiet_start: string;
  quiet_end: string;
  daily_contact_cap: number;
  dpd_agency_threshold: number;
  dpd_legal_threshold: number;
}

export interface Strategy {
  lender_id: number;
  compliance: ComplianceConfig;
  ladders: Record<string, RungOut[]>;
}

export interface AuditItem {
  id: number;
  at: string;
  actor: string;
  actor_id?: number | null;
  event: string;
  account_id: string | null;
  detail: Record<string, unknown>;
  entry_hash?: string;
}

export interface ComplianceHold {
  account_id: string;
  at: string;
  block: string;
  reason: string;
  run_at: string;
}

// --- Phase 2B compliance console ---
export interface GrievanceItem {
  id: number;
  borrower_id: number;
  status: 'open' | 'in_progress' | 'resolved';
  category: string;
  hold_active: boolean;
  raised_at: string;
  sla_due_at: string | null;
  resolved_at: string | null;
}

export interface PolicyConfigFull {
  lender_id: number;
  calling_window_start: string;
  calling_window_end: string;
  per_channel_daily_caps: Record<string, number>;
  female_agent_rule: boolean;
  third_party_contact_allowed: boolean;
  quiet_dates: string[];
  grievance_blocks_escalation: boolean;
}

export interface UserItem {
  id: number;
  name: string;
  email: string;
  roles: string[];
}

// --- Phase 2C connectors admin ---
export interface ConnectorCatalogue {
  available: { connector_type: string; vendor: string; capabilities: string[] }[];
  configured: {
    id: number;
    connector_type: string;
    vendor: string;
    mode: string;
    enabled: boolean;
    health: string;
    has_credentials: boolean;
  }[];
}
export interface PresentationItem {
  id: number;
  account_id: string;
  amount: string;
  present_date: string;
  status: string;
  return_code: string | null;
  classification: string | null;
  attempt_no: number;
}
export interface SyncRunItem {
  id: number;
  direction: string;
  kind: string;
  counts: Record<string, number>;
  status: string;
  at: string;
}
export interface WebhookEventItem {
  id: number;
  vendor: string;
  event_id: string;
  signature_valid: boolean;
  at: string;
}
export interface DlqEntry {
  id: number;
  vendor: string;
  kind: string;
  error: string;
  retried: boolean;
}

// --- Phase 3 ML ---
export interface MlRegistryItem {
  model: string;
  version: number;
  task: string;
  metrics: { auc?: number; mae?: number; base_rate?: number; n?: number };
  data_hash: string;
  is_champion: boolean;
  promoted: boolean;
  train_window: { from?: string; to?: string };
}
export interface ChampionChallenger {
  holdout_pct: number;
  cohort: string;
  challenger_ml: { accounts: number; resolution_rate: number; avg_contacts: number; recovery: string };
  champion_rule: { accounts: number; resolution_rate: number; avg_contacts: number; recovery: string };
  self_cure_cohort: {
    accounts: number;
    cure_rate: number;
    avg_contacts: number;
    projected_contacts_saved: number;
  };
  uplift: {
    resolution_rate_delta: number;
    contacts_saved_per_account: number;
    cohort_cost_reduction_pct: number;
  };
}
export interface Fairness {
  model: string;
  ok: boolean;
  threshold: number;
  segments: Record<string, { means: Record<string, number>; disparity: number | null; flagged: boolean }>;
  excluded_features: string[];
}
export interface ImportanceItem {
  feature: string;
  weight: number;
}
export interface ReasonCode {
  feature: string;
  label: string;
  direction: string;
  weight: number;
}
export interface AccountMlScores {
  account_id: string;
  scores: Record<string, { score: number; version: number; reason_codes: ReasonCode[] }>;
}

// --- Phase 2F comms ---
export interface TemplateItem {
  id: number;
  template_key: string;
  version: number;
  channel: string;
  language: string;
  bucket: string | null;
  name: string;
  status: string;
  category: string;
  dlt_template_id: string | null;
  sendable: boolean;
  block_reason: string | null;
}
export interface DltItem {
  id: number;
  kind: string;
  identifier: string;
  category: string;
  status: string;
}
export interface CampaignItem {
  id: number;
  name: string;
  channel: string;
  status: string;
  segment: Record<string, unknown>;
}
export interface VariantResult {
  variant: string;
  sent: number;
  delivered: number;
  engaged: number;
  converted: number;
  delivery_rate: number;
  engagement_rate: number;
  conversion_rate: number;
}
export interface CampaignResults {
  campaign_id: number;
  variants: VariantResult[];
  winner: string | null;
}
