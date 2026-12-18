export type WorkspaceAlert = {
  id: string;
  kind: "risk_limit" | "link_failure" | string;
  summary: string;
  detail: string;
  source_type: string;
  source_id: string;
  is_resolved: boolean;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
};

export type AuditEvent = {
  id: number;
  action: string;
  actor_email: string | null;
  target_type: string;
  target_id: string;
  metadata: Record<string, unknown>;
  created_at: string;
};

export type AlertStatusFilter = "open" | "resolved" | "all";
