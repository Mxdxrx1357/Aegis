import { apiFetch } from "@/lib/api";

import type {
  RunResult,
  Strategy,
  StrategyVersion,
  User,
  Workspace,
} from "./types";

export function getMe(): Promise<User> {
  return apiFetch<User>("/auth/me/");
}

export function login(email: string, password: string): Promise<User> {
  return apiFetch<User>("/auth/login/", {
    method: "POST",
    body: JSON.stringify({ email, password }),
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

export function listWorkspaces(): Promise<Workspace[]> {
  return apiFetch<Workspace[]>("/workspaces/");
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
