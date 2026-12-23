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
  side: string;
  order_type: string;
  quantity: string;
  limit_price: string | null;
  status: string;
  broker_order_id: string;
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
