export type Instrument = {
  id: string;
  symbol: string;
  name: string;
  market: string;
  exchange: string;
  base_currency: string;
  quote_currency: string;
  is_active: boolean;
  /** Timeframes a market data provider can serve; empty when none can. */
  available_timeframes?: string[];
};

export type CorporateAction = {
  id: string;
  instrument_id: string;
  action_type: string;
  status: string;
  ex_date: string;
  record_date: string | null;
  pay_date: string | null;
  amount: string | null;
  ratio: string | null;
  currency: string;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type BacktestDataQuality = {
  instrument_id: string;
  timeframe: string;
  start: string;
  end: string;
  candle_count: number;
  expected_count: number;
  missing_count: number;
  gaps: { start: string; end: string; missing: number }[];
  first_timestamp: string | null;
  last_timestamp: string | null;
  stale: boolean;
};

export type BacktestCandleRange = {
  instrument_id: string;
  timeframe: string;
  candle_count: number;
  first_timestamp: string | null;
  last_timestamp: string | null;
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
  engine_version?: string;
  data_hash?: string;
  status: string;
  cached?: boolean;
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

export type BacktestVerifyResult = {
  run_id: string;
  matched: boolean;
  changed_fields: string[];
  data_changed: boolean;
  engine_changed: boolean;
  stored_engine_version: string;
  current_engine_version: string;
  stored_data_hash: string;
  current_data_hash: string;
};

export type BacktestBatch = {
  id: string;
  kind: string;
  status: string;
  parameters: Record<string, unknown>;
  total_runs: number;
  completed_runs: number;
  metrics: {
    run_count?: number;
    completed_count?: number;
    best_run_id?: string | null;
    best_total_return?: string | null;
    best_parameters?: Record<string, unknown> | null;
    fold_count?: number;
    runs?: unknown[];
  };
  error_message: string;
  created_at: string;
};

export type PortfolioBacktest = {
  id: string;
  name: string;
  status: string;
  timeframe: string;
  start: string;
  end: string;
  metrics: {
    final_equity?: string;
    total_return?: string;
    max_drawdown?: string;
    completed_count?: number;
    failed_count?: number;
  };
  leg_results: unknown[];
  error_message: string;
  created_at: string;
};

export type ExperimentVerification = {
  id: number;
  experiment_id: string;
  kind: string;
  reproducible: boolean;
  run_available: boolean;
  definition_changed: boolean;
  matched: boolean;
  data_changed: boolean;
  engine_changed: boolean;
  changed_fields: string[];
  report: Record<string, unknown> & { reason?: string };
  verified_by_id: string | null;
  created_at: string;
};

export type Experiment = {
  id: string;
  workspace_id: string;
  kind: "run" | "batch";
  state: "pre_registered" | "registered";
  name: string;
  hypothesis: string;
  fingerprint: string;
  definition: Record<string, unknown>;
  data_hash: string;
  engine_version: string;
  run_id: string | null;
  batch_id: string | null;
  metrics: Record<string, unknown>;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  last_verification: ExperimentVerification | null;
};

export type ExperimentVerifyResult = {
  experiment_id: string;
  fingerprint: string;
  reproducible: boolean;
  run_available: boolean;
  definition_changed: boolean;
  matched: boolean;
  changed_fields: string[];
  data_changed: boolean;
  engine_changed: boolean;
  reason: string;
  kind: string;
  verification_id: number;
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
  limit_offset_bps?: string;
  parameters?: Record<string, unknown>;
};
