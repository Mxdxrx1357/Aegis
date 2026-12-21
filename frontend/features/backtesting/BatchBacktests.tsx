"use client";

import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import { errorMessage } from "@/lib/api";

import {
  createBacktestSweep,
  createPortfolioBacktest,
  listBacktestBatches,
  listPortfolioBacktests,
} from "./api";
import type { BacktestBatch, PortfolioBacktest } from "./types";

type Props = {
  workspaceId: string;
  strategyId: string;
  versionId: string;
  instrumentId: string;
  timeframe: string;
  start: string;
  end: string;
  initialCapital: string;
  feeRate: string;
  slippageBps: string;
};

export default function BatchBacktests(props: Props) {
  const {
    workspaceId,
    strategyId,
    versionId,
    instrumentId,
    timeframe,
    start,
    end,
    initialCapital,
    feeRate,
    slippageBps,
  } = props;
  const [batches, setBatches] = useState<BacktestBatch[]>([]);
  const [portfolios, setPortfolios] = useState<PortfolioBacktest[]>([]);
  const [gridText, setGridText] = useState('{"threshold": [1, 2, 3]}');
  const [trainBars, setTrainBars] = useState("60");
  const [testBars, setTestBars] = useState("20");
  const [portfolioName, setPortfolioName] = useState("Two-leg portfolio");
  const [legsText, setLegsText] = useState("[]");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const [batchList, portfolioList] = await Promise.all([
        listBacktestBatches(workspaceId),
        listPortfolioBacktests(workspaceId),
      ]);
      setBatches(batchList);
      setPortfolios(portfolioList);
    } catch (loadError) {
      setError(errorMessage(loadError));
    }
  }, [workspaceId]);

  useEffect(() => {
    setBatches([]);
    setPortfolios([]);
    setMessage(null);
    setError(null);
    void load();
  }, [load]);

  function parseGrid(): Record<string, unknown[]> {
    const parsed: unknown = JSON.parse(gridText);
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("Parameter grid must be a JSON object.");
    }
    return parsed as Record<string, unknown[]>;
  }

  async function submitStudy(kind: "sweep" | "walkforward") {
    if (!strategyId || !versionId || !instrumentId) {
      setError("Choose a strategy version and instrument in the form above first.");
      return;
    }
    setBusy(kind);
    setError(null);
    setMessage(null);
    try {
      const base = {
        strategy_id: strategyId,
        version_id: versionId,
        instrument_id: instrumentId,
        timeframe,
        start: new Date(start).toISOString(),
        end: new Date(end).toISOString(),
        initial_capital: initialCapital,
        fee_rate: feeRate,
        slippage_bps: slippageBps,
        parameter_grid: parseGrid(),
      };
      await createBacktestSweep(
        workspaceId,
        kind === "walkforward"
          ? {
              ...base,
              kind: "walkforward",
              train_bars: Number(trainBars),
              test_bars: Number(testBars),
            }
          : base,
      );
      setMessage(
        kind === "walkforward"
          ? "Walk-forward study queued."
          : "Parameter sweep queued.",
      );
      await load();
    } catch (submitError) {
      setError(errorMessage(submitError));
    } finally {
      setBusy(null);
    }
  }

  async function handlePortfolio(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("portfolio");
    setError(null);
    setMessage(null);
    try {
      const parsed: unknown = JSON.parse(legsText);
      if (!Array.isArray(parsed)) throw new Error("Portfolio legs must be a JSON array.");
      await createPortfolioBacktest(workspaceId, {
        name: portfolioName,
        timeframe,
        start: new Date(start).toISOString(),
        end: new Date(end).toISOString(),
        initial_capital: initialCapital,
        fee_rate: feeRate,
        slippage_bps: slippageBps,
        legs: parsed as { version_id: string; instrument_id: string; weight?: string }[],
      });
      setMessage("Portfolio backtest queued.");
      await load();
    } catch (portfolioError) {
      setError(errorMessage(portfolioError));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="muted" role="status">{message}</p> : null}

      <section className="card">
        <h2>Sweeps and walk-forward</h2>
        <p className="muted">
          Uses the strategy version, instrument, dates and costs from the form above.
        </p>
        <div className="field">
          <label htmlFor="parameter-grid">Parameter grid (JSON)</label>
          <input
            id="parameter-grid"
            value={gridText}
            onChange={(event) => setGridText(event.target.value)}
          />
        </div>
        <p>
          <button
            type="button"
            disabled={busy === "sweep"}
            onClick={() => void submitStudy("sweep")}
          >
            Run parameter sweep
          </button>{" "}
          <button
            type="button"
            className="secondary"
            disabled={busy === "walkforward"}
            onClick={() => void submitStudy("walkforward")}
          >
            Run walk-forward
          </button>
        </p>
        <div className="field">
          <label htmlFor="train-bars">Walk-forward train bars</label>
          <input
            id="train-bars"
            type="number"
            value={trainBars}
            onChange={(event) => setTrainBars(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="test-bars">Walk-forward test bars</label>
          <input
            id="test-bars"
            type="number"
            value={testBars}
            onChange={(event) => setTestBars(event.target.value)}
          />
        </div>
        {batches.length > 0 ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>Created</th><th>Kind</th><th>Status</th><th>Runs</th><th>Best return</th></tr>
              </thead>
              <tbody>
                {batches.map((batch) => (
                  <tr key={batch.id}>
                    <td>{new Date(batch.created_at).toLocaleString()}</td>
                    <td>{batch.kind}</td>
                    <td>{batch.status}</td>
                    <td>{batch.completed_runs}/{batch.total_runs}</td>
                    <td>{batch.metrics.best_total_return ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      <section className="card">
        <h2>Portfolio backtest</h2>
        <form onSubmit={handlePortfolio}>
          <div className="field">
            <label htmlFor="portfolio-name">Portfolio name</label>
            <input
              id="portfolio-name"
              value={portfolioName}
              onChange={(event) => setPortfolioName(event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="portfolio-legs">Portfolio legs (JSON array)</label>
            <input
              id="portfolio-legs"
              value={legsText}
              onChange={(event) => setLegsText(event.target.value)}
              placeholder='[{"version_id":"...","instrument_id":"...","weight":"1"}]'
            />
          </div>
          <button type="submit" disabled={busy === "portfolio"}>Run portfolio backtest</button>
        </form>
        {portfolios.length > 0 ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>Created</th><th>Name</th><th>Status</th><th>Final equity</th><th>Return</th></tr>
              </thead>
              <tbody>
                {portfolios.map((portfolio) => (
                  <tr key={portfolio.id}>
                    <td>{new Date(portfolio.created_at).toLocaleString()}</td>
                    <td>{portfolio.name || "Portfolio"}</td>
                    <td>{portfolio.status}</td>
                    <td>{portfolio.metrics.final_equity ?? "—"}</td>
                    <td>{portfolio.metrics.total_return ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
    </>
  );
}
