import { apiFetch } from "@/lib/api";

import type { AlertStatusFilter, AuditEvent, WorkspaceAlert } from "./types";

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
