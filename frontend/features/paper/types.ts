export type PaperFill = {
  id: string;
  quantity: string;
  price: string;
  fee: string;
  filled_at: string;
};

export type PaperOrder = {
  id: string;
  account_id: string;
  instrument_id: string;
  instrument_symbol: string;
  side: string;
  order_type: string;
  quantity: string;
  limit_price: string | null;
  status: string;
  reject_reason: string;
  filled_at: string | null;
  fills: PaperFill[];
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
};

export type PaperPosition = {
  instrument_id: string;
  symbol: string;
  exchange: string;
  quantity: string;
  average_cost: string;
  market_price: string | null;
  market_value: string | null;
  unrealized_pnl: string | null;
};

export type PaperAccount = {
  id: string;
  workspace_id: string;
  name: string;
  base_currency: string;
  initial_cash: string;
  cash: string;
  fee_rate: string;
  slippage_bps: string;
  max_order_value: string | null;
  max_position_value: string | null;
  daily_loss_limit: string | null;
  is_active: boolean;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  positions_value?: string;
  equity?: string;
  position_count?: number;
};

export type PaperAccountDetail = PaperAccount & {
  positions_value: string;
  equity: string;
  positions: PaperPosition[];
};

export type EquityHistoryPoint = {
  recorded_for: string;
  cash: string;
  positions_value: string;
  equity: string;
};

export type PaperTradingControl = {
  auto_trading_paused: boolean;
  paused_at: string | null;
};

export type PaperStrategyLink = {
  id: string;
  account_id: string;
  strategy_id: string;
  strategy_name: string;
  version_id: string;
  version_number: number;
  instrument_id: string;
  instrument_symbol: string;
  instrument_exchange: string;
  timeframe: string;
  quantity: string;
  parameters: Record<string, unknown>;
  is_active: boolean;
  last_signal: number | null;
  last_candle_at: string | null;
  last_error: string;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
};
