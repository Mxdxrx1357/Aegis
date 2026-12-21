export type WorkspaceAlert = {
  id: string;
  kind:
    | "risk_limit"
    | "link_failure"
    | "data_quality"
    | "safety_pause"
    | "test"
    | string;
  summary: string;
  detail: string;
  source_type: string;
  source_id: string;
  is_resolved: boolean;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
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

export type AlertStatusFilter = "open" | "resolved" | "all";

export type Severity = "info" | "warning" | "critical";

export type NotificationSettings = {
  email_enabled: boolean;
  webhook_url: string;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  email_min_severity: Severity;
  webhook_min_severity: Severity;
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
