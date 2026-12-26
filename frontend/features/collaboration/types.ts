export type CommentTargetType = "backtest_run" | "strategy_version";

export type Comment = {
  id: string;
  author_email: string | null;
  target_type: CommentTargetType;
  target_id: string;
  body: string;
  created_at: string;
  updated_at: string;
};

export type ShareLink = {
  id: string;
  backtest_run_id: string | null;
  section: string;
  expires_at: string;
  revoked_at: string | null;
  created_at: string;
  token?: string;
  path?: string;
};
