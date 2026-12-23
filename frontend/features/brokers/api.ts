import { apiFetch } from "@/lib/api";

import type {
  BrokerConnection,
  BrokerOrder,
  BrokerSnapshot,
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
