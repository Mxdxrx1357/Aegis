import { apiFetch } from "@/lib/api";

import type {
  RunResult,
  StrategyParameterSchema,
  SsoDiscovery,
  Strategy,
  StrategyRollbackImpact,
  StrategyTemplate,
  StrategyVersion,
  User,
  Workspace,
} from "./types";

export function getMe(): Promise<User> {
  return apiFetch<User>("/auth/me/");
}

export type LoginResult =
  | User
  | { two_factor_required: true; challenge: string };

export function login(email: string, password: string): Promise<LoginResult> {
  return apiFetch<LoginResult>("/auth/login/", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function loginTwoFactor(challenge: string, code: string): Promise<User> {
  return apiFetch<User>("/auth/2fa/login/", {
    method: "POST",
    body: JSON.stringify({ challenge, code }),
  });
}

export function verifyEmail(token: string): Promise<{ detail: string }> {
  return apiFetch<{ detail: string }>("/auth/verify-email/", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export function resendEmailVerification(): Promise<{ detail: string }> {
  return apiFetch<{ detail: string }>("/auth/verify-email/resend/", { method: "POST" });
}

export function setupTwoFactor(): Promise<{ secret: string; otpauth_uri: string }> {
  return apiFetch<{ secret: string; otpauth_uri: string }>("/auth/2fa/setup/", {
    method: "POST",
  });
}

export function enableTwoFactor(code: string): Promise<{ recovery_codes: string[] }> {
  return apiFetch<{ recovery_codes: string[] }>("/auth/2fa/enable/", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
}

export function disableTwoFactor(password: string): Promise<{ two_factor_enabled: boolean }> {
  return apiFetch<{ two_factor_enabled: boolean }>("/auth/2fa/disable/", {
    method: "POST",
    body: JSON.stringify({ password }),
  });
}

export function signup(
  email: string,
  password: string,
  fullName: string,
): Promise<User> {
  return apiFetch<User>("/auth/signup/", {
    method: "POST",
    body: JSON.stringify({ email, password, full_name: fullName }),
  });
}

export function loginGoogle(
  idToken: string,
  workspaceSlug: string,
): Promise<User> {
  return apiFetch<User>("/auth/sso/google/", {
    method: "POST",
    body: JSON.stringify({ id_token: idToken, workspace_slug: workspaceSlug }),
  });
}

export function logout(): Promise<void> {
  return apiFetch<void>("/auth/logout/", { method: "POST" });
}

export function requestPasswordReset(email: string): Promise<{ detail: string }> {
  return apiFetch<{ detail: string }>("/auth/password-reset/", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function confirmPasswordReset(
  uid: string,
  token: string,
  newPassword: string,
): Promise<{ detail: string }> {
  return apiFetch<{ detail: string }>("/auth/password-reset/confirm/", {
    method: "POST",
    body: JSON.stringify({ uid, token, new_password: newPassword }),
  });
}

export function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<{ detail: string }> {
  return apiFetch<{ detail: string }>("/auth/password/change/", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
}

export function listWorkspaces(): Promise<Workspace[]> {
  return apiFetch<Workspace[]>("/workspaces/");
}

export function getWorkspaceSsoSettings(workspaceId: string): Promise<{
  provider: string;
  client_id: string;
  domain: string;
  tenant_id?: string;
  issuer?: string;
  has_client_secret?: boolean;
}> {
  return apiFetch<{
    provider: string;
    client_id: string;
    domain: string;
    tenant_id?: string;
    issuer?: string;
    has_client_secret?: boolean;
  }>(`/workspaces/${workspaceId}/sso/`);
}

export function discoverSso(email: string): Promise<SsoDiscovery> {
  const params = new URLSearchParams({ email });
  return apiFetch<SsoDiscovery>(`/auth/sso/discover/?${params.toString()}`);
}

export function getSsoAuthorizeUrl(
  workspaceSlug: string,
  redirectUri: string,
): Promise<{ authorize_url: string; state: string }> {
  const params = new URLSearchParams({
    workspace_slug: workspaceSlug,
    redirect_uri: redirectUri,
  });
  return apiFetch<{ authorize_url: string; state: string }>(
    `/auth/sso/authorize/?${params.toString()}`,
  );
}

export function completeSsoCallback(
  code: string,
  state: string,
): Promise<User> {
  return apiFetch<User>("/auth/sso/callback/", {
    method: "POST",
    body: JSON.stringify({ code, state }),
  });
}

export function createWorkspace(name: string): Promise<Workspace> {
  return apiFetch<Workspace>("/workspaces/", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function listStrategies(workspaceId: string): Promise<Strategy[]> {
  return apiFetch<Strategy[]>(
    `/workspaces/${workspaceId}/strategies/`,
  );
}

export function createStrategy(
  workspaceId: string,
  name: string,
  description: string,
): Promise<Strategy> {
  return apiFetch<Strategy>(`/workspaces/${workspaceId}/strategies/`, {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });
}

export function listStrategyTemplates(): Promise<StrategyTemplate[]> {
  return apiFetch<StrategyTemplate[]>("/strategy-templates/");
}

export function createStrategyFromTemplate(
  workspaceId: string,
  templateId: string,
  name: string,
): Promise<Strategy> {
  return apiFetch<Strategy>(
    `/workspaces/${workspaceId}/strategies/from-template/`,
    { method: "POST", body: JSON.stringify({ template_id: templateId, name }) },
  );
}

export type StrategyCheckResult = {
  valid: boolean;
  errors: { line: number; message: string }[];
  warnings: { line: number; message: string }[];
};

export function checkStrategyCode(
  workspaceId: string,
  code: string,
): Promise<StrategyCheckResult> {
  return apiFetch<StrategyCheckResult>(`/workspaces/${workspaceId}/strategies/check-code/`, {
    method: "POST",
    body: JSON.stringify({ code }),
  });
}

export function listVersions(
  workspaceId: string,
  strategyId: string,
): Promise<StrategyVersion[]> {
  return apiFetch<StrategyVersion[]>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/`,
  );
}

export function createVersion(
  workspaceId: string,
  strategyId: string,
  code: string,
  parameters: Record<string, unknown>,
): Promise<StrategyVersion> {
  return apiFetch<StrategyVersion>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/`,
    {
      method: "POST",
      body: JSON.stringify({ code, parameters }),
    },
  );
}

export function runVersion(
  workspaceId: string,
  strategyId: string,
  versionId: string,
  prices: number[],
  parameters?: Record<string, unknown>,
): Promise<RunResult> {
  const body: Record<string, unknown> = { prices };
  if (parameters !== undefined) {
    body.parameters = parameters;
  }
  return apiFetch<RunResult>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/run/`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export function getStrategyParameterSchema(
  workspaceId: string,
  strategyId: string,
  versionId: string,
): Promise<StrategyParameterSchema> {
  return apiFetch<StrategyParameterSchema>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/parameters/`,
  );
}

export function getVersionDiff(
  workspaceId: string,
  strategyId: string,
  versionId: string,
  against?: string,
): Promise<{
  code_diff: string;
  parameters_diff: string;
  summary: string;
  code_changed: boolean;
  parameters_changed: boolean;
}> {
  const params = against ? `?against=${encodeURIComponent(against)}` : "";
  return apiFetch(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/diff/${params}`,
  );
}

export function getRollbackImpact(
  workspaceId: string,
  strategyId: string,
  versionId: string,
): Promise<StrategyRollbackImpact> {
  return apiFetch<StrategyRollbackImpact>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/rollback/`,
  );
}

export function rollbackVersion(
  workspaceId: string,
  strategyId: string,
  versionId: string,
): Promise<StrategyVersion> {
  return apiFetch<StrategyVersion>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/rollback/`,
    { method: "POST" },
  );
}

export function requestVersionLiveApproval(
  workspaceId: string,
  strategyId: string,
  versionId: string,
): Promise<StrategyVersion> {
  return apiFetch<StrategyVersion>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/live-approval/request/`,
    { method: "POST" },
  );
}

export function approveVersionLiveApproval(
  workspaceId: string,
  strategyId: string,
  versionId: string,
  confirmReview: boolean,
): Promise<StrategyVersion> {
  return apiFetch<StrategyVersion>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/live-approval/approve/`,
    { method: "POST", body: JSON.stringify({ confirm_review: confirmReview }) },
  );
}

export function rejectVersionLiveApproval(
  workspaceId: string,
  strategyId: string,
  versionId: string,
  reason: string,
): Promise<StrategyVersion> {
  return apiFetch<StrategyVersion>(
    `/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/live-approval/reject/`,
    { method: "POST", body: JSON.stringify({ reason }) },
  );
}

// Account sessions
export type ActiveSession = {
  id: string;
  device: string;
  user_agent: string;
  ip_address: string;
  created_at: string;
  last_seen_at: string;
  is_current: boolean;
};

export function listSessions(): Promise<ActiveSession[]> {
  return apiFetch<ActiveSession[]>("/auth/sessions/");
}

export function revokeSession(sessionId: string): Promise<void> {
  return apiFetch<void>(`/auth/sessions/${sessionId}/`, { method: "DELETE" });
}

export function revokeOtherSessions(): Promise<{ revoked: number }> {
  return apiFetch<{ revoked: number }>("/auth/sessions/revoke-others/", {
    method: "POST",
  });
}
