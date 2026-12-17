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

export function logout(): Promise<void> {
  return apiFetch<void>("/auth/logout/", { method: "POST" });
}

export function listWorkspaces(): Promise<Workspace[]> {
  return apiFetch<Workspace[]>("/workspaces/");
}

export function listStrategies(workspaceId: string): Promise<Strategy[]> {
  return apiFetch<Strategy[]>(
    `/workspaces/${workspaceId}/strategies/`,
  );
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
