import { apiFetch } from "@/lib/api";

import type {
  BacktestBatch,
  BacktestCandleRange,
  BacktestDataQuality,
  BacktestRun,
  BacktestRunSummary,
  BacktestVerifyResult,
  CorporateAction,
  CreateBacktestInput,
  Experiment,
  ExperimentVerification,
  ExperimentVerifyResult,
  Instrument,
  PortfolioBacktest,
} from "./types";

type Paginated<T> = {
  count: number;
  next: string | null;
  results: T[];
};

export async function listCorporateActions(
  instrumentId: string,
): Promise<CorporateAction[]> {
  const actions: CorporateAction[] = [];
  for (let page = 1; page <= 20; page += 1) {
    const data = await apiFetch<CorporateAction[] | Paginated<CorporateAction>>(
      `/instruments/${instrumentId}/corporate-actions/?page=${page}`,
    );
    if (Array.isArray(data)) {
      actions.push(...data);
      break;
    }
    actions.push(...data.results);
    if (!data.next) break;
  }
  return actions;
}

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

export function compareBacktests(
  workspaceId: string,
  runIds: string[],
): Promise<{ runs: BacktestRun[] }> {
  const ids = encodeURIComponent(runIds.join(","));
  return apiFetch<{ runs: BacktestRun[] }>(
    `/workspaces/${workspaceId}/backtests/compare/?ids=${ids}`,
  );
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

export function getBacktestDataQuality(
  workspaceId: string,
  instrumentId: string,
  timeframe: string,
  start: string,
  end: string,
): Promise<BacktestDataQuality> {
  const params = new URLSearchParams({
    instrument_id: instrumentId,
    timeframe,
    start,
    end,
  });
  return apiFetch<BacktestDataQuality>(
    `/workspaces/${workspaceId}/backtests/data-quality/?${params.toString()}`,
  );
}

export function getBacktestCandleRange(
  workspaceId: string,
  instrumentId: string,
  timeframe: string,
): Promise<BacktestCandleRange> {
  const params = new URLSearchParams({ instrument_id: instrumentId, timeframe });
  return apiFetch<BacktestCandleRange>(
    `/workspaces/${workspaceId}/backtests/candle-range/?${params.toString()}`,
  );
}

export function verifyBacktest(
  workspaceId: string,
  runId: string,
): Promise<BacktestVerifyResult> {
  return apiFetch<BacktestVerifyResult>(
    `/workspaces/${workspaceId}/backtests/${runId}/verify/`,
    { method: "POST" },
  );
}

export function listExperiments(workspaceId: string): Promise<Experiment[]> {
  return apiFetch<Experiment[]>(`/workspaces/${workspaceId}/backtests/experiments/`);
}

export function verifyExperiment(
  workspaceId: string,
  experimentId: string,
): Promise<ExperimentVerifyResult> {
  return apiFetch<ExperimentVerifyResult>(
    `/workspaces/${workspaceId}/backtests/experiments/${experimentId}/verify/`,
    { method: "POST" },
  );
}

export function listExperimentVerifications(
  workspaceId: string,
  experimentId: string,
): Promise<ExperimentVerification[]> {
  return apiFetch<ExperimentVerification[]>(
    `/workspaces/${workspaceId}/backtests/experiments/${experimentId}/verifications/`,
  );
}

export function listBacktestBatches(workspaceId: string): Promise<BacktestBatch[]> {
  return apiFetch<BacktestBatch[]>(`/workspaces/${workspaceId}/backtests/sweeps/`);
}

export function createBacktestSweep(
  workspaceId: string,
  input: CreateBacktestInput & {
    parameter_grid: Record<string, unknown[]>;
    kind?: "sweep" | "walkforward";
    train_bars?: number;
    test_bars?: number;
  },
): Promise<BacktestBatch> {
  return apiFetch<BacktestBatch>(`/workspaces/${workspaceId}/backtests/sweeps/`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function listPortfolioBacktests(workspaceId: string): Promise<PortfolioBacktest[]> {
  return apiFetch<PortfolioBacktest[]>(`/workspaces/${workspaceId}/backtests/portfolio/`);
}

export function createPortfolioBacktest(
  workspaceId: string,
  input: {
    name: string;
    timeframe: string;
    start: string;
    end: string;
    initial_capital: string;
    fee_rate: string;
    slippage_bps: string;
    legs: { version_id: string; instrument_id: string; weight?: string }[];
  },
): Promise<PortfolioBacktest> {
  return apiFetch<PortfolioBacktest>(`/workspaces/${workspaceId}/backtests/portfolio/`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
