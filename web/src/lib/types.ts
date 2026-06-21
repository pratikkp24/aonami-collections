export type RiskBucket = 'self_cure' | 'low' | 'medium' | 'high' | 'willful';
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

export interface AccountDetail {
  account_id: string;
  borrower_name: string;
  phone_e164: string;
  email: string | null;
  language: string;
  region: string;
  risk_bucket: RiskBucket;
  status: Status;
  dpd: number;
  outstanding: string;
  consent_whatsapp: boolean;
  dnd: boolean;
  ptp_date: string | null;
  contacts_today: number;
  next_run_at: string | null;
  next_action_channel: Channel | null;
  timeline: TimelineEvent[];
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
  event: string;
  account_id: string | null;
  detail: Record<string, unknown>;
}

export interface ComplianceHold {
  account_id: string;
  at: string;
  block: string;
  reason: string;
  run_at: string;
}
