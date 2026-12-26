import { apiFetch } from "@/lib/api";

import type {
  BrokerConnection,
  BrokerIncident,
  BrokerKillSwitchStatus,
  BrokerOrder,
  BrokerReadiness,
  BrokerReconciliationReport,
  BrokerSnapshot,
  BrokerStrategyLink,
} from "./types";

export type CreateBrokerConnectionInput = {
  name: string;
  provider: string;
  mode: string;
  base_url?: string;
  credentials?: Record<string, string>;
};

export type PlaceBrokerOrderInput = {
  symbol: string;
  side: string;
  order_type: string;
  quantity: string;
  limit_price?: string;
};

export type CreateBrokerStrategyLinkInput = {
  strategy_version_id: string;
  instrument_id: string;
  timeframe: string;
  quantity: string;
  parameters?: Record<string, unknown>;
};

function base(workspaceId: string): string {
  return `/workspaces/${workspaceId}/brokers`;
}

export function listBrokerConnections(
  workspaceId: string,
): Promise<BrokerConnection[]> {
  return apiFetch<BrokerConnection[]>(`${base(workspaceId)}/`);
}

export function createBrokerConnection(
  workspaceId: string,
  input: CreateBrokerConnectionInput,
): Promise<BrokerConnection> {
  return apiFetch<BrokerConnection>(`${base(workspaceId)}/`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function updateBrokerConnection(
  workspaceId: string,
  connectionId: string,
  input: { name?: string; symbol_map?: Record<string, string> },
): Promise<BrokerConnection> {
  return apiFetch<BrokerConnection>(
    `${base(workspaceId)}/${connectionId}/`,
    { method: "PATCH", body: JSON.stringify(input) },
  );
}

export function brokerLiveApprovalAction(
  workspaceId: string,
  connectionId: string,
  action: "request" | "approve" | "reject",
  input: { accept_risk?: boolean; reason?: string } = {},
): Promise<BrokerConnection> {
  return apiFetch<BrokerConnection>(
    `${base(workspaceId)}/${connectionId}/live-approval/${action}/`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export function listBrokerReconciliations(
  workspaceId: string,
  connectionId: string,
): Promise<BrokerReconciliationReport[]> {
  return apiFetch<BrokerReconciliationReport[]>(
    `${base(workspaceId)}/${connectionId}/reconciliation/`,
  );
}

export function runBrokerReconciliation(
  workspaceId: string,
  connectionId: string,
  autoFix: boolean = false,
): Promise<BrokerReconciliationReport> {
  return apiFetch<BrokerReconciliationReport>(
    `${base(workspaceId)}/${connectionId}/reconciliation/`,
    { method: "POST", body: JSON.stringify({ auto_fix: autoFix }) },
  );
}

export function listBrokerIncidents(
  workspaceId: string,
  connectionId: string,
): Promise<BrokerIncident[]> {
  return apiFetch<BrokerIncident[]>(
    `${base(workspaceId)}/${connectionId}/incidents/`,
  );
}

export function brokerIncidentAction(
  workspaceId: string,
  incidentId: string,
  action: "acknowledge" | "resolve",
): Promise<BrokerIncident> {
  return apiFetch<BrokerIncident>(
    `${base(workspaceId)}/incidents/${incidentId}/${action}/`,
    { method: "POST" },
  );
}

export function verifyBrokerConnection(
  workspaceId: string,
  connectionId: string,
): Promise<BrokerConnection> {
  return apiFetch<BrokerConnection>(
    `${base(workspaceId)}/${connectionId}/verify/`,
    { method: "POST" },
  );
}

export function disableBrokerConnection(
  workspaceId: string,
  connectionId: string,
): Promise<BrokerConnection> {
  return apiFetch<BrokerConnection>(
    `${base(workspaceId)}/${connectionId}/disable/`,
    { method: "POST" },
  );
}

export function getBrokerKillSwitch(
  workspaceId: string,
): Promise<BrokerKillSwitchStatus> {
  return apiFetch<BrokerKillSwitchStatus>(`${base(workspaceId)}/kill-switch/`);
}

export function setBrokerKillSwitch(
  workspaceId: string,
  action: "pause" | "resume",
  reason = "",
): Promise<BrokerKillSwitchStatus> {
  return apiFetch<BrokerKillSwitchStatus>(`${base(workspaceId)}/kill-switch/`, {
    method: "POST",
    body: JSON.stringify({ action, reason }),
  });
}

export function brokerStreamUrl(
  workspaceId: string,
  connectionId: string,
): string {
  return `/api/v1${base(workspaceId)}/${connectionId}/stream/`;
}

export function getBrokerSnapshot(
  workspaceId: string,
  connectionId: string,
): Promise<BrokerSnapshot> {
  return apiFetch<BrokerSnapshot>(
    `${base(workspaceId)}/${connectionId}/account/`,
  );
}

export function listBrokerOrders(
  workspaceId: string,
  connectionId: string,
): Promise<BrokerOrder[]> {
  return apiFetch<BrokerOrder[]>(
    `${base(workspaceId)}/${connectionId}/orders/`,
  );
}

export function placeBrokerOrder(
  workspaceId: string,
  connectionId: string,
  input: PlaceBrokerOrderInput,
): Promise<BrokerOrder> {
  return apiFetch<BrokerOrder>(
    `${base(workspaceId)}/${connectionId}/orders/`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export function cancelBrokerOrder(
  workspaceId: string,
  connectionId: string,
  orderId: string,
): Promise<BrokerOrder> {
  return apiFetch<BrokerOrder>(
    `${base(workspaceId)}/${connectionId}/orders/${orderId}/cancel/`,
    { method: "POST" },
  );
}

export function syncBrokerOrders(
  workspaceId: string,
  connectionId: string,
): Promise<{ checked: number; updated: number; errors: number }> {
  return apiFetch(`${base(workspaceId)}/${connectionId}/orders/sync/`, {
    method: "POST",
  });
}

export function listBrokerStrategyLinks(
  workspaceId: string,
  connectionId: string,
): Promise<BrokerStrategyLink[]> {
  return apiFetch<BrokerStrategyLink[]>(
    `${base(workspaceId)}/${connectionId}/strategies/`,
  );
}

export function createBrokerStrategyLink(
  workspaceId: string,
  connectionId: string,
  input: CreateBrokerStrategyLinkInput,
): Promise<BrokerStrategyLink> {
  return apiFetch<BrokerStrategyLink>(
    `${base(workspaceId)}/${connectionId}/strategies/`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export function updateBrokerStrategyLink(
  workspaceId: string,
  connectionId: string,
  linkId: string,
  input: { is_active?: boolean; quantity?: string },
): Promise<BrokerStrategyLink> {
  return apiFetch<BrokerStrategyLink>(
    `${base(workspaceId)}/${connectionId}/strategies/${linkId}/`,
    { method: "PATCH", body: JSON.stringify(input) },
  );
}

export function getBrokerReadiness(
  workspaceId: string,
  connectionId: string,
  strategyVersionId?: string,
): Promise<BrokerReadiness> {
  const query = strategyVersionId
    ? `?strategy_version_id=${encodeURIComponent(strategyVersionId)}`
    : "";
  return apiFetch<BrokerReadiness>(
    `${base(workspaceId)}/${connectionId}/promotion-checklist/${query}`,
  );
}

export function deleteBrokerStrategyLink(
  workspaceId: string,
  connectionId: string,
  linkId: string,
): Promise<void> {
  return apiFetch<void>(
    `${base(workspaceId)}/${connectionId}/strategies/${linkId}/`,
    { method: "DELETE" },
  );
}
