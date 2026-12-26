export type BrokerReadinessCheck = {
  key: string;
  ok: boolean;
  detail: string;
};

export type BrokerReadiness = {
  connection_id: string;
  strategy_version_id?: string | null;
  link_id?: string;
  ready: boolean;
  checks: BrokerReadinessCheck[];
};

export type BrokerKillSwitchStatus = {
  paused: boolean;
  paused_at: string | null;
  paused_by_email: string | null;
  reason: string;
  open_order_count: number;
  canceled_order_ids?: string[];
  failed_cancellations?: {
    order_id: string;
    connection_id: string;
    error: string;
  }[];
};

export type BrokerConnection = {
  id: string;
  workspace_id: string;
  name: string;
  provider: string;
  mode: string;
  base_url: string;
  status: string;
  last_error: string;
  last_checked_at: string | null;
  is_active: boolean;
  symbol_map: Record<string, string>;
  live_approval_status: string;
  live_requested_by_email?: string | null;
  live_approval_requested_at?: string | null;
  live_approved_by_email?: string | null;
  live_approved_at?: string | null;
  live_rejection_reason?: string;
  created_by_email?: string | null;
  created_at: string;
  updated_at: string;
};

export type BrokerAccount = {
  id: string;
  cash: string;
  equity: string;
  buying_power: string;
  currency: string;
  status: string;
  mode: string;
};

export type BrokerPosition = {
  symbol: string;
  qty: string;
  avg_entry_price: string;
  market_value: string;
  unrealized_pl: string;
};

export type BrokerSnapshot = {
  connection_id: string;
  provider: string;
  mode: string;
  account: BrokerAccount;
  positions: BrokerPosition[];
};

export type BrokerOrder = {
  id: string;
  connection_id: string;
  instrument_id: string | null;
  symbol: string;
  broker_symbol: string;
  side: string;
  order_type: string;
  quantity: string;
  limit_price: string | null;
  status: string;
  broker_order_id: string;
  client_order_id: string;
  replayed?: boolean;
  filled_quantity: string;
  filled_price: string | null;
  error: string;
  submitted_at: string | null;
  filled_at: string | null;
  canceled_at: string | null;
  created_at: string;
  updated_at: string;
};

export type BrokerStrategyLink = {
  id: string;
  connection_id: string;
  strategy_version_id: string;
  strategy_id: string;
  strategy_name: string;
  instrument_id: string;
  symbol: string;
  timeframe: string;
  quantity: string;
  parameters: Record<string, unknown>;
  is_active: boolean;
  last_signal: number | null;
  last_candle_at: string | null;
  last_error: string;
  created_at: string;
  updated_at: string;
};

export type BrokerReconciliationReport = {
  id: string;
  connection_id: string;
  status: string;
  mismatch_count: number;
  summary: {
    account?: BrokerAccount;
    positions?: {
      symbol: string;
      local_qty: string;
      broker_qty: string;
      difference: string;
    }[];
    open_orders?: number;
  };
  error: string;
  created_at: string;
};

export type BrokerIncident = {
  id: string;
  connection_id: string;
  connection_name: string;
  kind: string;
  severity: string;
  status: string;
  summary: string;
  detail: string;
  metadata: Record<string, unknown>;
  opened_at: string;
  last_seen_at: string;
  acknowledged_by_email?: string | null;
  acknowledged_at?: string | null;
  resolved_by_email?: string | null;
  resolved_at?: string | null;
};
