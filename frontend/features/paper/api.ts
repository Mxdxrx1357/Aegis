import { apiFetch } from "@/lib/api";

import type {
  AccountReconciliation,
  AccountRisk,
  Candle,
  EquityHistoryPoint,
  LinkPerformance,
  PaperAccount,
  PaperAccountControl,
  PaperAccountDetail,
  PaperOrder,
  PaperStrategyLink,
  PaperTradingControl,
  PortfolioLimits,
  PortfolioSnapshot,
  RebalanceSimulation,
  RebalanceTarget,
  WorkspaceRisk,
} from "./types";

export type CreateAccountInput = {
  name: string;
  initial_cash: string;
  base_currency?: string;
  fee_rate: string;
  slippage_bps?: string;
};

export type CreateOrderInput = {
  instrument_id: string;
  side: string;
  order_type: string;
  quantity: string;
  limit_price?: string;
  stop_price?: string;
};

export type CreateStrategyLinkInput = {
  version_id: string;
  instrument_id: string;
  timeframe: string;
  quantity: string;
  parameters?: Record<string, unknown>;
  route?: string;
  broker_connection_id?: string | null;
};

export type UpdateStrategyLinkInput = {
  is_active?: boolean;
  quantity?: string;
  parameters?: Record<string, unknown>;
};

export type UpdateRiskLimitsInput = {
  max_order_value?: string | null;
  max_position_value?: string | null;
  daily_loss_limit?: string | null;
  spread_bps?: string;
  fill_delay_seconds?: number;
  volume_limit_pct?: string;
};

export type UpdatePortfolioLimitsInput = {
  max_gross_exposure?: string | null;
  max_net_exposure?: string | null;
  max_instrument_exposure?: string | null;
  max_account_exposure?: string | null;
  max_link_exposure?: string | null;
  max_daily_loss?: string | null;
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

export function paperAccountStreamUrl(
  workspaceId: string,
  accountId: string,
): string {
  return `/api/v1/workspaces/${workspaceId}/paper/accounts/${accountId}/stream/`;
}

export function getEquityHistory(
  workspaceId: string,
  accountId: string,
): Promise<EquityHistoryPoint[]> {
  return apiFetch<EquityHistoryPoint[]>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/equity-history/`,
  );
}

export function updateAccountRiskLimits(
  workspaceId: string,
  accountId: string,
  input: UpdateRiskLimitsInput,
): Promise<PaperAccountDetail> {
  return apiFetch<PaperAccountDetail>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    },
  );
}

export function getPaperControl(workspaceId: string): Promise<PaperTradingControl> {
  return apiFetch<PaperTradingControl>(
    `/workspaces/${workspaceId}/paper/control/`,
  );
}

export function setAccountControl(
  workspaceId: string,
  accountId: string,
  tradingPaused: boolean,
): Promise<PaperAccountControl> {
  return apiFetch<PaperAccountControl>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/control/`,
    {
      method: "POST",
      body: JSON.stringify({ trading_paused: tradingPaused }),
    },
  );
}

export function getPortfolio(workspaceId: string): Promise<PortfolioSnapshot> {
  return apiFetch<PortfolioSnapshot>(
    `/workspaces/${workspaceId}/paper/portfolio/`,
  );
}

export function getWorkspaceRisk(workspaceId: string): Promise<WorkspaceRisk> {
  return apiFetch<WorkspaceRisk>(
    `/workspaces/${workspaceId}/paper/portfolio/risk/`,
  );
}

export function getAccountReconciliation(
  workspaceId: string,
  accountId: string,
): Promise<AccountReconciliation> {
  return apiFetch<AccountReconciliation>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/reconciliation/`,
  );
}

export function getAccountRisk(
  workspaceId: string,
  accountId: string,
): Promise<AccountRisk> {
  return apiFetch<AccountRisk>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/risk/`,
  );
}

export function updatePortfolio(
  workspaceId: string,
  input: UpdatePortfolioLimitsInput,
): Promise<PortfolioSnapshot> {
  return apiFetch<PortfolioSnapshot>(
    `/workspaces/${workspaceId}/paper/portfolio/`,
    { method: "PATCH", body: JSON.stringify(input) },
  );
}

export function simulateRebalance(
  workspaceId: string,
  targets: RebalanceTarget[],
): Promise<RebalanceSimulation> {
  return apiFetch<RebalanceSimulation>(
    `/workspaces/${workspaceId}/paper/portfolio/simulate/`,
    { method: "POST", body: JSON.stringify({ targets }) },
  );
}

export function getLinkPerformance(
  workspaceId: string,
  accountId: string,
  linkId: string,
): Promise<LinkPerformance> {
  return apiFetch<LinkPerformance>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/strategies/${linkId}/performance/`,
  );
}

export function setPaperControl(
  workspaceId: string,
  paused: boolean,
): Promise<PaperTradingControl> {
  return apiFetch<PaperTradingControl>(
    `/workspaces/${workspaceId}/paper/control/`,
    {
      method: "POST",
      body: JSON.stringify({ auto_trading_paused: paused }),
    },
  );
}

export function listCandles(
  instrumentId: string,
  timeframe: string,
  limit = 500,
  options?: { refresh?: boolean },
): Promise<Candle[]> {
  const params = new URLSearchParams({
    timeframe,
    limit: String(limit),
    latest: "true",
  });
  if (options?.refresh) params.set("refresh", "true");
  return apiFetch<Candle[]>(
    `/instruments/${instrumentId}/candles/?${params.toString()}`,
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

export function listStrategyLinks(
  workspaceId: string,
  accountId: string,
): Promise<PaperStrategyLink[]> {
  return apiFetch<PaperStrategyLink[]>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/strategies/`,
  );
}

export function createStrategyLink(
  workspaceId: string,
  accountId: string,
  input: CreateStrategyLinkInput,
): Promise<PaperStrategyLink> {
  return apiFetch<PaperStrategyLink>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/strategies/`,
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
}

export function updateStrategyLink(
  workspaceId: string,
  accountId: string,
  linkId: string,
  input: UpdateStrategyLinkInput,
): Promise<PaperStrategyLink> {
  return apiFetch<PaperStrategyLink>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/strategies/${linkId}/`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    },
  );
}

export function deleteStrategyLink(
  workspaceId: string,
  accountId: string,
  linkId: string,
): Promise<void> {
  return apiFetch<void>(
    `/workspaces/${workspaceId}/paper/accounts/${accountId}/strategies/${linkId}/`,
    { method: "DELETE" },
  );
}
