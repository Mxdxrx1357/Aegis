export type User = {
  id: string;
  email: string;
  full_name: string;
  email_verified?: boolean;
  two_factor_enabled?: boolean;
};

export type Workspace = {
  id: string;
  name: string;
  slug: string;
  role: string;
  is_active: boolean;
};

export type SsoDiscoveryMatch = {
  workspace_id: string;
  workspace_name: string;
  workspace_slug: string;
  provider: string;
  client_id: string;
};

export type SsoDiscovery = {
  domain: string;
  matches: SsoDiscoveryMatch[];
};

export type Strategy = {
  id: string;
  workspace_id: string;
  name: string;
  description: string;
  created_by_id: string | null;
  version_count?: number;
  created_at: string;
  updated_at: string;
};

export type StrategyTemplate = {
  id: string;
  name: string;
  description: string;
  code: string;
  parameters: Record<string, unknown>;
};

export type StrategyRollbackImpact = {
  version_id: string;
  backtest_runs: number;
  paper_strategy_links: number;
  broker_strategy_links: number;
  alerts: number;
  total: number;
  breaking_changes?: string[];
  has_breaking_changes?: boolean;
};

export type StrategyVersion = {
  id: string;
  strategy_id: string;
  version: number;
  code: string;
  parameters: Record<string, unknown>;
  created_by_id: string | null;
  created_at: string;
  content_hash?: string;
  live_approval_status?: string;
  live_approval_requested_by_email?: string | null;
  live_approval_requested_at?: string | null;
  live_approval_approved_by_email?: string | null;
  live_approval_approved_at?: string | null;
  live_approval_rejection_reason?: string;
};

export type StrategyParameterField = {
  name: string;
  type: string;
  default: unknown;
  required?: boolean;
};

export type StrategyParameterSchema = {
  strategy_id: string;
  version_id: string;
  fields: StrategyParameterField[];
};

export type RunResult = {
  signals: number[];
};
