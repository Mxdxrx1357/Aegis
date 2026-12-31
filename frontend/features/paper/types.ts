export type Candle = {
  instrument_id: string;
  timeframe: string;
  timestamp: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  source?: string;
  revision?: number;
};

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
  stop_price?: string | null;
  not_before?: string | null;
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
  spread_bps?: string;
  fill_delay_seconds?: number;
  volume_limit_pct?: string;
  max_order_value: string | null;
  max_position_value: string | null;
  daily_loss_limit: string | null;
  is_active: boolean;
  archived_at?: string | null;
  trading_paused: boolean;
  paused_at: string | null;
  auto_paused: boolean;
  auto_pause_reason: string;
  auto_paused_at: string | null;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  positions_value?: string;
  equity?: string;
  position_count?: number;
};

export type PaperIntradayPnl = {
  as_of: string;
  equity: string;
  day_start_equity: string;
  daily_pnl: string;
  daily_return: number;
};

export type PaperAccountDetail = PaperAccount & {
  positions_value: string;
  equity: string;
  positions: PaperPosition[];
  intraday?: PaperIntradayPnl;
};

export type PaperAccountControl = {
  trading_paused: boolean;
  paused_at: string | null;
  auto_paused: boolean;
  auto_pause_reason: string;
  auto_paused_at: string | null;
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
  route: string;
  broker_connection_id: string | null;
  broker_connection_name: string | null;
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
  auto_paused: boolean;
  auto_pause_reason: string;
  auto_paused_at: string | null;
  last_signal: number | null;
  last_candle_at: string | null;
  last_drift_checked_at?: string | null;
  last_drift_status?: string;
  last_drift_return_gap?: string | null;
  last_drift_drawdown_gap?: string | null;
  last_error: string;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
};

export type PortfolioLimits = {
  max_gross_exposure: string | null;
  max_net_exposure: string | null;
  max_instrument_exposure: string | null;
  max_account_exposure: string | null;
  max_link_exposure: string | null;
  max_daily_loss: string | null;
};

export type PortfolioExposure = {
  gross: string;
  net: string;
  instruments: {
    instrument_id: string;
    symbol: string;
    exposure: string;
  }[];
  accounts: {
    account_id: string;
    name: string;
    exposure: string;
  }[];
  links: {
    link_id: string;
    strategy_name: string;
    instrument_symbol: string;
    exposure: string;
  }[];
};

export type PortfolioSnapshot = {
  limits: PortfolioLimits;
  exposure: PortfolioExposure;
};

export type AccountReconciliation = {
  account_id: string;
  name: string;
  stored_cash: string;
  computed_cash: string;
  cash_difference: string;
  initial_cash: string;
  total_fees: string;
  fill_count: number;
  buy_count: number;
  sell_count: number;
  pending_orders: number;
  rejected_orders: number;
  cancelled_orders: number;
  positions: {
    instrument_id: string;
    symbol: string;
    exchange: string;
    quantity: string;
    average_cost: string;
    market_price: string | null;
    market_value: string | null;
    unrealized_pnl: string | null;
  }[];
  issues: string[];
  ok: boolean;
};

export type AccountRisk = {
  account_id: string;
  equity: string;
  cash: string;
  positions_value: string;
  confidence: string;
  var: string | null;
  var_returns_used: number;
  shock_pct: string;
  stressed_equity: string;
  stress_loss: string;
};

export type WorkspaceRisk = {
  workspace_id: string;
  account_count: number;
  confidence: string;
  shock_pct: string;
  total_equity: string;
  total_cash: string;
  total_positions_value: string;
  total_var: string | null;
  total_stress_loss: string;
  accounts: AccountRisk[];
};

export type RebalanceTarget = {
  instrument_id: string;
  target_weight: string;
};

export type RebalanceSimulation = {
  equity: string;
  cash: string;
  cash_weight: string;
  current: PortfolioExposure;
  simulated: PortfolioExposure;
  trades: {
    instrument_id: string;
    symbol: string;
    account_id: string | null;
    target_weight: string;
    current_quantity: string;
    target_quantity: string;
    delta_quantity: string;
    side: string;
    price: string;
    notional: string;
  }[];
  breaches: {
    limit: string;
    code: string;
    value: string;
    limit_value: string;
    symbol?: string;
    name?: string;
  }[];
  within_limits: boolean;
  limits: PortfolioLimits;
};

export type LinkPerformancePaper = {
  link_id: string;
  account_id: string;
  strategy_name: string;
  version_number: number;
  instrument_symbol: string;
  timeframe: string;
  start: string | null;
  end: string | null;
  capital_base: string;
  final_pnl: string;
  final_equity: string;
  total_return: number;
  max_drawdown: number;
  fees: string;
  slippage_cost: string;
  trade_count: number;
  turnover: number;
};

export type LinkPerformanceSummary = {
  total_return: number | null;
  max_drawdown: number | null;
  fees: string;
  slippage_cost: string;
  trade_count: number;
};

export type LinkPerformance = {
  paper: LinkPerformancePaper;
  backtest: {
    backtest_id: string;
    start: string | null;
    end: string | null;
    metrics: LinkPerformanceSummary;
  } | null;
  comparison: {
    matched: boolean;
    backtest_id: string | null;
    metrics: LinkPerformanceSummary | null;
    differences: {
      total_return: number | null;
      max_drawdown: number | null;
      fees: string;
      slippage_cost: string;
      trade_count: number;
    } | null;
  };
};
