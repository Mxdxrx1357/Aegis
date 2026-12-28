export type WorkspaceUsage = {
  backtests_used: number;
  paper_orders_used: number;
  api_requests_used: number;
  backtests_limit: number | null;
  paper_orders_limit: number | null;
  api_requests_limit: number | null;
};

export type WorkspaceAlert = {
  id: string;
  kind:
    | "risk_limit"
    | "link_failure"
    | "data_quality"
    | "safety_pause"
    | "execution_anomaly"
    | "service_health"
    | "backtest_drift"
    | "test"
    | string;
  severity?: Severity;
  summary: string;
  detail: string;
  source_type: string;
  source_id: string;
  is_resolved: boolean;
  is_read?: boolean;
  resolved_at: string | null;
  acknowledged_at?: string | null;
  acknowledged_by_email?: string | null;
  snoozed_until?: string | null;
  assigned_to?: string | null;
  assigned_to_email?: string | null;
  escalated_at?: string | null;
  created_at: string;
  updated_at: string;
};

export type SystemHealth = {
  checked_at: string;
  status: string;
  services: {
    service: string;
    status: string;
    last_seen: string | null;
    age_seconds: number | null;
    stale_after_seconds: number;
  }[];
  queue: {
    status: string;
    pending_backtests_old: number;
    due_alert_deliveries_old: number;
  };
  jobs_status?: string;
  dead_letter_jobs?: number;
  jobs?: {
    name: string;
    status: string;
    attempt: number;
    started_at: string;
    heartbeat_at: string;
    lease_expires_at: string;
    finished_at: string | null;
    next_retry_at: string | null;
    error: string;
    result: Record<string, unknown>;
    stale: boolean;
    recent_runs: {
      id: string;
      status: string;
      attempt: number;
      started_at: string;
      finished_at: string | null;
      error: string;
    }[];
  }[];
  event_transport?: {
    configured: boolean;
    mode: string;
    degraded: boolean;
    publish_failures: number;
    listener_connected: boolean;
    last_error: string;
    last_error_at: string | null;
    realtime_wakes: boolean;
  };
};

export type QualityIncident = {
  id: string;
  symbol: string;
  timeframe: string;
  reason: string;
  status: string;
  summary: string;
  opened_at: string;
  resolved_at: string | null;
  muted_until: string | null;
  muted_by_email?: string | null;
  triage_note?: string;
};

export type WorkspaceMember = {
  id: number;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
};

export type WorkspaceInvitation = {
  id: string;
  workspace_id: string;
  email: string;
  role: string;
  status: string;
  invited_by_email?: string | null;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
};

export type InvitationDetails = {
  workspace_id: string;
  workspace_name: string;
  workspace_slug: string;
  email: string;
  role: string;
  expires_at: string;
};

export type ApiToken = {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  status?: string;
  token?: string;
  created_by_email?: string | null;
  last_used_at: string | null;
  request_count?: number;
  error_count?: number;
  rate_limit_per_minute?: number | null;
  expires_at: string | null;
  expiry_reminder_sent_at?: string | null;
  revoked_at: string | null;
  created_at: string;
};

export type SsoSettings = {
  provider: string;
  domain: string;
  client_id: string;
  tenant_id: string;
  issuer: string;
  has_client_secret: boolean;
};

export type ScheduledReport = {
  id: string;
  name: string;
  frequency: string;
  hour_utc: number;
  weekday: number;
  recipients: string[];
  sections: string[];
  is_active: boolean;
  last_sent_at: string | null;
  next_run_at: string | null;
};

export type AuditEvent = {
  id: number;
  action: string;
  actor_email: string | null;
  target_type: string;
  target_id: string;
  metadata: Record<string, unknown>;
  created_at: string;
};

export type AlertStatusFilter = "open" | "resolved" | "all" | "unread";

export type Severity = "info" | "warning" | "critical";

export type NotificationSettings = {
  email_enabled: boolean;
  webhook_url: string;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  email_min_severity: Severity;
  webhook_min_severity: Severity;
  escalation_minutes?: number;
  webhook_format?: string;
  updated_at: string;
};

export type AlertDelivery = {
  id: string;
  alert_id: string;
  alert_summary: string;
  alert_kind: string;
  alert_severity: Severity | string;
  channel: "email" | "webhook" | string;
  event: string;
  recipient: string;
  status: "pending" | "sent" | "retrying" | "deferred" | "failed" | string;
  error: string;
  attempt_count: number;
  last_attempt_at: string | null;
  next_attempt_at: string | null;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
};

export type RunnerHealth = {
  checked_at: string;
  status: "ok" | "warning" | "error" | string;
  mode: "service" | "direct" | string;
  service_configured: boolean;
  service_url: string;
  service_reachable: boolean | null;
  last_24_hours: {
    succeeded: number;
    failed: number;
    denied: number;
    running: number;
  };
  recent_runs: {
    id: string;
    status: string;
    error: string;
    started_at: string;
    finished_at: string | null;
  }[];
  limits: {
    max_concurrent_runs_per_workspace: number;
    max_runs_per_minute: number;
    max_concurrent_runs: number;
  };
};

export type MarketQualityInstrument = {
  instrument_id: string;
  symbol: string;
  exchange: string;
  market: string;
  status: "ok" | "warning" | "error" | string;
  warnings: string[];
  timeframes: {
    timeframe: string;
    status: string;
    warnings: string[];
  }[];
};

export type MarketQuality = {
  checked_at: string;
  status: "ok" | "warning" | "error" | string;
  markets: {
    market: string;
    status: string;
    instrument_count: number;
    ok_count: number;
    warning_count: number;
    error_count: number;
    instruments: MarketQualityInstrument[];
  }[];
};
