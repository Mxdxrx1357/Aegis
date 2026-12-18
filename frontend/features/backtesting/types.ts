export type Instrument = {
  id: string;
  symbol: string;
  name: string;
  market: string;
  exchange: string;
  base_currency: string;
  quote_currency: string;
  is_active: boolean;
};

export type BacktestMetrics = {
  periods_per_year: number;
  initial_capital: string;
  final_equity: string;
  total_return: number;
  annualized_return: number | null;
  annualized_volatility: number | null;
  max_drawdown: number;
  sharpe_ratio: number | null;
  sortino_ratio: number | null;
  calmar_ratio: number | null;
  number_of_trades: number;
  buy_and_hold_return: number | null;
  win_rate: number | null;
  exposure: number;
  turnover: number;
};

export type EquityPoint = {
  timestamp: string;
  equity: string;
};

export type BacktestTrade = {
  timestamp: string;
  side: string;
  quantity: string;
  price: string;
  fee: string;
};

export type BacktestRunSummary = {
  id: string;
  workspace_id: string;
  strategy_id: string;
  strategy_name: string;
  version_id: string;
  version: number;
  instrument_id: string;
  instrument_symbol: string;
  timeframe: string;
  start: string;
  end: string;
  initial_capital: string;
  fee_rate: string;
  slippage_bps: string;
  parameters: Record<string, unknown>;
  status: string;
  error_message: string;
  metrics: Partial<BacktestMetrics>;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
};

export type BacktestRun = BacktestRunSummary & {
  equity_curve: EquityPoint[];
  trades: BacktestTrade[];
};

export type CreateBacktestInput = {
  strategy_id: string;
  version_id: string;
  instrument_id: string;
  timeframe: string;
  start: string;
  end: string;
  initial_capital: string;
  fee_rate: string;
  slippage_bps: string;
  parameters?: Record<string, unknown>;
};
