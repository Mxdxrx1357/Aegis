import { apiFetch } from "@/lib/api";

import type {
  AlertDelivery,
  AlertStatusFilter,
  AuditEvent,
  ApiToken,
  InvitationDetails,
  MarketQuality,
  NotificationSettings,
  QualityIncident,
  RunnerHealth,
  ScheduledReport,
  SsoSettings,
  Severity,
  SystemHealth,
  WorkspaceAlert,
  WorkspaceInvitation,
  WorkspaceMember,
  WorkspaceUsage,
} from "./types";

export function listAlerts(
  workspaceId: string,
  status: AlertStatusFilter = "open",
): Promise<WorkspaceAlert[]> {
  return apiFetch<WorkspaceAlert[]>(
    `/workspaces/${workspaceId}/alerts/?status=${encodeURIComponent(status)}`,
  );
}

export function resolveAlert(
  workspaceId: string,
  alertId: string,
): Promise<WorkspaceAlert> {
  return apiFetch<WorkspaceAlert>(
    `/workspaces/${workspaceId}/alerts/${alertId}/resolve/`,
    { method: "POST" },
  );
}

export function markAlertRead(
  workspaceId: string,
  alertId: string,
): Promise<WorkspaceAlert> {
  return apiFetch<WorkspaceAlert>(
    `/workspaces/${workspaceId}/alerts/${alertId}/read/`,
    { method: "POST" },
  );
}

export function markAllAlertsRead(
  workspaceId: string,
): Promise<{ marked: number; unread_count: number }> {
  return apiFetch<{ marked: number; unread_count: number }>(
    `/workspaces/${workspaceId}/alerts/read-all/`,
    { method: "POST" },
  );
}

export type AuditFilters = {
  action?: string;
  q?: string;
  actor?: string;
  targetType?: string;
  start?: string;
  end?: string;
};

export function listAuditEvents(
  workspaceId: string,
  filters: AuditFilters = {},
  limit = 100,
): Promise<AuditEvent[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (filters.action) params.set("action", filters.action);
  if (filters.q) params.set("q", filters.q);
  if (filters.actor) params.set("actor", filters.actor);
  if (filters.targetType) params.set("target_type", filters.targetType);
  if (filters.start) params.set("start", filters.start);
  if (filters.end) params.set("end", filters.end);
  return apiFetch<AuditEvent[]>(
    `/workspaces/${workspaceId}/audit/?${params.toString()}`,
  );
}

export function getNotificationSettings(
  workspaceId: string,
): Promise<NotificationSettings> {
  return apiFetch<NotificationSettings>(
    `/workspaces/${workspaceId}/notifications/`,
  );
}

export type NotificationSettingsInput = {
  email_enabled: boolean;
  webhook_url: string;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  email_min_severity: Severity;
  webhook_min_severity: Severity;
};

export function updateNotificationSettings(
  workspaceId: string,
  input: NotificationSettingsInput,
): Promise<NotificationSettings> {
  return apiFetch<NotificationSettings>(
    `/workspaces/${workspaceId}/notifications/`,
    { method: "PATCH", body: JSON.stringify(input) },
  );
}

export function sendTestAlert(workspaceId: string): Promise<{
  deliveries: AlertDelivery[];
}> {
  return apiFetch<{ deliveries: AlertDelivery[] }>(
    `/workspaces/${workspaceId}/notifications/test/`,
    { method: "POST" },
  );
}

export function listAlertDeliveries(
  workspaceId: string,
  status = "attention",
): Promise<AlertDelivery[]> {
  return apiFetch<AlertDelivery[]>(
    `/workspaces/${workspaceId}/notifications/deliveries/?status=${encodeURIComponent(status)}`,
  );
}

export function getRunnerHealth(workspaceId: string): Promise<RunnerHealth> {
  return apiFetch<RunnerHealth>(
    `/workspaces/${workspaceId}/runner-health/`,
  );
}

export function getMarketQuality(): Promise<MarketQuality> {
  return apiFetch<MarketQuality>("/instruments/quality/");
}

export function getSystemHealth(workspaceId: string): Promise<SystemHealth> {
  return apiFetch<SystemHealth>(`/workspaces/${workspaceId}/system-health/`);
}

export function acknowledgeAlert(workspaceId: string, alertId: string) {
  return apiFetch<WorkspaceAlert>(
    `/workspaces/${workspaceId}/alerts/${alertId}/acknowledge/`,
    { method: "POST" },
  );
}

export function snoozeAlert(workspaceId: string, alertId: string, snoozedUntil: string) {
  return apiFetch<WorkspaceAlert>(
    `/workspaces/${workspaceId}/alerts/${alertId}/snooze/`,
    { method: "POST", body: JSON.stringify({ snoozed_until: snoozedUntil }) },
  );
}

export function assignAlert(workspaceId: string, alertId: string, assignedTo: string | null) {
  return apiFetch<WorkspaceAlert>(
    `/workspaces/${workspaceId}/alerts/${alertId}/assign/`,
    { method: "POST", body: JSON.stringify({ assigned_to: assignedTo }) },
  );
}

export function listQualityIncidents(status = "open"): Promise<QualityIncident[]> {
  return apiFetch<QualityIncident[]>(`/instruments/quality/incidents/?status=${status}`);
}

export function resolveQualityIncident(
  incidentId: string,
  note = "",
): Promise<QualityIncident> {
  return apiFetch<QualityIncident>(
    `/instruments/quality/incidents/${incidentId}/resolve/`,
    { method: "POST", body: JSON.stringify({ note }) },
  );
}

export function muteQualityIncident(
  incidentId: string,
  minutes: number,
  note = "",
): Promise<QualityIncident> {
  return apiFetch<QualityIncident>(
    `/instruments/quality/incidents/${incidentId}/mute/`,
    { method: "POST", body: JSON.stringify({ minutes, note }) },
  );
}

export function listWorkspaceMembers(
  workspaceId: string,
): Promise<WorkspaceMember[]> {
  return apiFetch<WorkspaceMember[]>(`/workspaces/${workspaceId}/members/`);
}

export function updateWorkspaceMemberRole(
  workspaceId: string,
  membershipId: number,
  role: string,
): Promise<WorkspaceMember> {
  return apiFetch<WorkspaceMember>(
    `/workspaces/${workspaceId}/members/${membershipId}/`,
    { method: "PATCH", body: JSON.stringify({ role }) },
  );
}

export function removeWorkspaceMember(
  workspaceId: string,
  membershipId: number,
): Promise<void> {
  return apiFetch<void>(`/workspaces/${workspaceId}/members/${membershipId}/`, {
    method: "DELETE",
  });
}

export function listWorkspaceInvitations(
  workspaceId: string,
): Promise<WorkspaceInvitation[]> {
  return apiFetch<WorkspaceInvitation[]>(
    `/workspaces/${workspaceId}/invitations/`,
  );
}

export function createWorkspaceInvitation(
  workspaceId: string,
  email: string,
  role: string,
): Promise<WorkspaceInvitation> {
  return apiFetch<WorkspaceInvitation>(
    `/workspaces/${workspaceId}/invitations/`,
    { method: "POST", body: JSON.stringify({ email, role }) },
  );
}

export function revokeWorkspaceInvitation(
  workspaceId: string,
  invitationId: string,
): Promise<void> {
  return apiFetch<void>(
    `/workspaces/${workspaceId}/invitations/${invitationId}/`,
    { method: "DELETE" },
  );
}

export function lookupWorkspaceInvitation(
  token: string,
): Promise<InvitationDetails> {
  const params = new URLSearchParams({ token });
  return apiFetch<InvitationDetails>(
    `/workspaces/invitations/lookup/?${params.toString()}`,
  );
}

export function acceptWorkspaceInvitation(token: string): Promise<{
  workspace: { id: string; name: string; slug: string };
  membership: WorkspaceMember;
  joined: boolean;
}> {
  return apiFetch("/workspaces/invitations/accept/", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export function listApiTokens(workspaceId: string): Promise<ApiToken[]> {
  return apiFetch<ApiToken[]>(`/workspaces/${workspaceId}/api-tokens/`);
}

export function createApiToken(
  workspaceId: string,
  name: string,
  scopes: string[] = ["read"],
  expiresAt: string | null = null,
): Promise<ApiToken> {
  return apiFetch<ApiToken>(`/workspaces/${workspaceId}/api-tokens/`, {
    method: "POST", body: JSON.stringify({ name, scopes, expires_at: expiresAt }),
  });
}

export function updateApiTokenExpiry(
  workspaceId: string,
  tokenId: string,
  expiresAt: string | null,
): Promise<ApiToken> {
  return apiFetch<ApiToken>(`/workspaces/${workspaceId}/api-tokens/${tokenId}/`, {
    method: "PATCH", body: JSON.stringify({ expires_at: expiresAt }),
  });
}

export function revokeApiToken(workspaceId: string, tokenId: string) {
  return apiFetch<ApiToken>(
    `/workspaces/${workspaceId}/api-tokens/${tokenId}/revoke/`,
    { method: "POST" },
  );
}

export function getSsoSettings(workspaceId: string): Promise<SsoSettings> {
  return apiFetch<SsoSettings>(`/workspaces/${workspaceId}/sso/`);
}

export type SsoSettingsInput = {
  provider: string;
  domain: string;
  client_id: string;
  tenant_id: string;
  issuer: string;
  client_secret?: string;
};

export function updateSsoSettings(
  workspaceId: string,
  input: SsoSettingsInput,
): Promise<SsoSettings> {
  return apiFetch<SsoSettings>(`/workspaces/${workspaceId}/sso/`, {
    method: "PATCH", body: JSON.stringify(input),
  });
}

export function listScheduledReports(workspaceId: string): Promise<ScheduledReport[]> {
  return apiFetch<ScheduledReport[]>(`/workspaces/${workspaceId}/reports/`);
}

export function createScheduledReport(
  workspaceId: string,
  input: { name: string; frequency: string; hour_utc: number; weekday: number; recipients: string[] },
): Promise<ScheduledReport> {
  return apiFetch<ScheduledReport>(`/workspaces/${workspaceId}/reports/`, {
    method: "POST", body: JSON.stringify(input),
  });
}

export function runScheduledReport(workspaceId: string, reportId: string) {
  return apiFetch<ScheduledReport>(
    `/workspaces/${workspaceId}/reports/${reportId}/run/`,
    { method: "POST" },
  );
}

export function getWorkspaceUsage(workspaceId: string): Promise<WorkspaceUsage> {
  return apiFetch<WorkspaceUsage>(`/workspaces/${workspaceId}/usage/`);
}

export type ResearchResult = {
  momentum: number | null;
  realized_volatility: number | null;
  trend_strength: number | null;
  autocorrelation: number | null;
  mean_reversion_signal: number | null;
  regime: string | null;
  momentum_error?: string;
  realized_volatility_error?: string;
  trend_strength_error?: string;
  autocorrelation_error?: string;
  mean_reversion_signal_error?: string;
  regime_error?: string;
};

export function runResearch(
  workspaceId: string,
  prices: number[],
  lookback = 20,
  volatilityWindow = 20,
): Promise<ResearchResult> {
  return apiFetch<ResearchResult>(`/workspaces/${workspaceId}/research/`, {
    method: "POST",
    body: JSON.stringify({
      prices,
      lookback,
      volatility_window: volatilityWindow,
    }),
  });
}

export function getAlertInbox(
  workspaceId: string,
): Promise<{ unread_count: number; alerts: WorkspaceAlert[] }> {
  return apiFetch<{ unread_count: number; alerts: WorkspaceAlert[] }>(
    `/workspaces/${workspaceId}/alerts/inbox/`,
  );
}

export function updateWorkspaceUsage(
  workspaceId: string,
  input: {
    backtests_limit: number | null;
    paper_orders_limit: number | null;
    api_requests_limit: number | null;
  },
): Promise<WorkspaceUsage> {
  return apiFetch<WorkspaceUsage>(`/workspaces/${workspaceId}/usage/`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}
