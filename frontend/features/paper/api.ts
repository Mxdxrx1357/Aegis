import { apiFetch } from "@/lib/api";

import type {
  PaperAccount,
  PaperAccountDetail,
  PaperOrder,
} from "./types";

export type CreateAccountInput = {
  name: string;
  initial_cash: string;
  base_currency?: string;
  fee_rate: string;
};

export type CreateOrderInput = {
  instrument_id: string;
  side: string;
  order_type: string;
  quantity: string;
  limit_price?: string;
};

export function listAccounts(workspaceId: string): Promise<PaperAccount[]> {
  return apiFetch<PaperAccount[]>(`/workspaces/${workspaceId}/paper/accounts/`);
}

export function createAccount(
  workspaceId: string,
  input: CreateAccountInput,
): Promise<PaperAccount> {
  return apiFetch<PaperAccount>(`/workspaces/${workspaceId}/paper/accounts/`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getAccount(
  workspaceId: string,
  accountId: string,
): Promise<PaperAccountDetail> {
  return apiFetch<PaperAccountDetail>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/`,
  );
}

export function listOrders(
  workspaceId: string,
  accountId: string,
): Promise<PaperOrder[]> {
  return apiFetch<PaperOrder[]>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/orders/`,
  );
}

export function placeOrder(
  workspaceId: string,
  accountId: string,
  input: CreateOrderInput,
): Promise<PaperOrder> {
  return apiFetch<PaperOrder>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/orders/`,
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
}

export function cancelOrder(
  workspaceId: string,
  accountId: string,
  orderId: string,
): Promise<PaperOrder> {
  return apiFetch<PaperOrder>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/orders/${orderId}/cancel/`,
    { method: "POST" },
  );
}
