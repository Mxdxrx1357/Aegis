import { apiFetch } from "@/lib/api";

import type {
  BacktestRun,
  BacktestRunSummary,
  CreateBacktestInput,
  Instrument,
} from "./types";

type Paginated<T> = {
  count: number;
  next: string | null;
  results: T[];
};

export async function listAllInstruments(): Promise<Instrument[]> {
  const instruments: Instrument[] = [];
  for (let page = 1; page <= 20; page += 1) {
    const data = await apiFetch<Paginated<Instrument>>(`/instruments/?page=${page}`);
    instruments.push(...data.results);
    if (!data.next) break;
  }
  return instruments;
}

export function listBacktests(workspaceId: string): Promise<BacktestRunSummary[]> {
  return apiFetch<BacktestRunSummary[]>(`/workspaces/${workspaceId}/backtests/`);
}

export function getBacktest(workspaceId: string, runId: string): Promise<BacktestRun> {
  return apiFetch<BacktestRun>(`/workspaces/${workspaceId}/backtests/${runId}/`);
}

export function createBacktest(
  workspaceId: string,
  input: CreateBacktestInput,
): Promise<BacktestRun> {
  return apiFetch<BacktestRun>(`/workspaces/${workspaceId}/backtests/`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
