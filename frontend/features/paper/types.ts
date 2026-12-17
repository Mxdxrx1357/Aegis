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
