import { apiFetch } from "@/lib/api";

import type {
  AlertDelivery,
  AlertStatusFilter,
  AuditEvent,
  MarketQuality,
  NotificationSettings,
  RunnerHealth,
  Severity,
  WorkspaceAlert,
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

export function listAuditEvents(
  workspaceId: string,
  limit = 100,
): Promise<AuditEvent[]> {
  return apiFetch<AuditEvent[]>(
    `/workspaces/${workspaceId}/audit/?limit=${limit}`,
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
