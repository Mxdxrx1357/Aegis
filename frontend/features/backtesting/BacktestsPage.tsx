"use client";

import Page from "@/components/Page";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import AppHeader from "@/components/AppHeader";
import ExtraOptions from "@/components/ExtraOptions";
import type { ExtraOptionSection } from "@/components/ExtraOptions";
import CommentsPanel from "@/features/collaboration/CommentsPanel";
import ShareLinkButton from "@/features/collaboration/ShareLinkButton";
import BatchBacktests from "./BatchBacktests";
import ExperimentsPanel from "./ExperimentsPanel";
import SignInCard from "@/components/SignInCard";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";
import { listStrategies, listVersions, listWorkspaces } from "@/features/strategies/api";
import type { Strategy, StrategyVersion, Workspace } from "@/features/strategies/types";

import {
  compareBacktests,
  createBacktest,
  getBacktest,
  getBacktestCandleRange,
  getBacktestDataQuality,
  listAllInstruments,
  listBacktests,
  listCorporateActions,
  verifyBacktest,
} from "./api";
import type {
  BacktestCandleRange,
  BacktestDataQuality,
  BacktestRun,
  BacktestRunSummary,
  BacktestVerifyResult,
  CorporateAction,
  EquityPoint,
  Instrument,
} from "./types";

const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1mo"];

function toIso(local: string): string {
  if (!local) {
    throw new Error("Enter a start and end date.");
  }
  const date = new Date(local);
  if (Number.isNaN(date.getTime())) {
    throw new Error("Enter valid start and end dates.");
  }
  return date.toISOString();
}

function toLocalInput(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function rangeFromCoverage(range: BacktestCandleRange): {
  start: string;
  end: string;
} | null {
  if (range.candle_count < 2 || !range.first_timestamp || !range.last_timestamp) {
    return null;
  }
  const start = toLocalInput(range.first_timestamp);
  const end = toLocalInput(range.last_timestamp);
  return start && end ? { start, end } : null;
}

function percent(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${(value * 100).toFixed(digits)}%`;
}

function ratio(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return value.toFixed(2);
}

function money(value: string | undefined): string {
  if (!value) return "—";
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(2) : value;
}

function EquityChart({ points }: { points: EquityPoint[] }) {
  if (points.length < 2) {
    return <p className="muted">No equity curve data.</p>;
  }
  const values = points.map((point) => Number(point.equity));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const width = 720;
  const height = 210;
  const pad = 12;
  const coords = values.map((value, index) => {
    const x = pad + (index / (values.length - 1)) * (width - pad * 2);
    const y = height - pad - ((value - min) / span) * (height - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  return (
    <div className="chart">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Equity curve"
        preserveAspectRatio="none"
      >
        <polyline fill="none" stroke="var(--accent)" strokeWidth="2" points={coords.join(" ")} />
      </svg>
      <div className="chart-labels muted">
        <span>Start: {points[0].timestamp.slice(0, 10)}</span>
        <span>Low: {min.toFixed(2)}</span>
        <span>High: {max.toFixed(2)}</span>
        <span>End: {points[points.length - 1].timestamp.slice(0, 10)}</span>
      </div>
    </div>
  );
}

async function waitForBacktest(
  workspaceId: string,
  runId: string,
): Promise<BacktestRun> {
  const deadline = Date.now() + 120000;
  let run = await getBacktest(workspaceId, runId);
  while (
    (run.status === "pending" || run.status === "running") &&
    Date.now() < deadline
  ) {
    await new Promise((resolve) => setTimeout(resolve, 1000));
    run = await getBacktest(workspaceId, runId);
  }
  return run;
}

const EXTRA_SECTIONS: ExtraOptionSection[] = [
  {
    id: "costs",
    title: "Costs & parameters",
    summary:
      "Starting capital, fee rate, slippage, limit offset and parameter overrides",
    keywords:
      "costs capital fee slippage limit offset parameters json settings advanced",
  },
  {
    id: "quality",
    title: "Data quality check",
    summary: "Check the stored candles cover the chosen dates without gaps",
    keywords: "data quality check candles gaps missing stale coverage",
  },
  {
    id: "sweeps",
    title: "Sweeps and walk-forward",
    summary:
      "Run a parameter sweep, a walk-forward study or a portfolio backtest",
    keywords:
      "sweeps walk forward walkforward parameter grid portfolio batch legs train test bars",
  },
  {
    id: "experiments",
    title: "Experiments",
    summary: "Pre-registered experiments and research notes",
    keywords: "experiments research pre-registered registry",
  },
  {
    id: "compare",
    title: "Compare runs",
    summary: "Compare two to five runs side by side with equity curves",
    keywords: "compare comparison side by side runs equity curves",
  },
  {
    id: "corporate",
    title: "Corporate actions",
    summary: "Splits, dividends and other corporate actions for the instrument",
    keywords: "corporate actions splits dividends ex date ratio amount",
  },
  {
    id: "verify",
    title: "Verify this run",
    summary: "Rerun the selected backtest and check the results still match",
    keywords: "verify rerun reproducibility engine data hash check",
  },
  {
    id: "comments",
    title: "Comments",
    summary: "Discussion notes on the selected run",
    keywords: "comments discussion notes team messages",
  },
];

export default function BacktestsPage() {
  const session = useSession();
  const { user, checking } = session;
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("");
  const [versions, setVersions] = useState<StrategyVersion[]>([]);
  const [versionId, setVersionId] = useState("");
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [instrumentId, setInstrumentId] = useState("");
  const [corporateActions, setCorporateActions] = useState<CorporateAction[]>([]);
  const [runs, setRuns] = useState<BacktestRunSummary[]>([]);
  const [selectedRun, setSelectedRun] = useState<BacktestRun | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [comparison, setComparison] = useState<BacktestRun[] | null>(null);
  const [compareError, setCompareError] = useState<string | null>(null);
  const [compareBusy, setCompareBusy] = useState(false);
  const [verification, setVerification] =
    useState<BacktestVerifyResult | null>(null);
  const [verifyBusy, setVerifyBusy] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);

  const [timeframe, setTimeframe] = useState("1h");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const datesEditedRef = useRef(false);
  const [candleRange, setCandleRange] = useState<BacktestCandleRange | null>(null);
  const [candleRangeError, setCandleRangeError] = useState<string | null>(null);
  const [initialCapital, setInitialCapital] = useState("10000");
  const [feeRate, setFeeRate] = useState("0.001");
  const [slippageBps, setSlippageBps] = useState("0");
  const [limitOffsetBps, setLimitOffsetBps] = useState("");
  const [parametersText, setParametersText] = useState("");
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [dataQuality, setDataQuality] = useState<BacktestDataQuality | null>(null);
  const [dataQualityError, setDataQualityError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [extraOpen, setExtraOpen] = useState(false);
  const [extraSectionHint, setExtraSectionHint] = useState<string | null>(
    null,
  );

  function toggleCompare(id: string) {
    setCompareIds((current) => {
      if (current.includes(id)) return current.filter((item) => item !== id);
      if (current.length >= 5) return current;
      return [...current, id];
    });
  }

  async function handleCompare() {
    if (compareIds.length < 2 || compareIds.length > 5 || !workspaceId) return;
    setCompareBusy(true);
    setCompareError(null);
    try {
      const data = await compareBacktests(workspaceId, compareIds);
      setComparison(data.runs);
    } catch (error) {
      setCompareError(errorMessage(error));
      setComparison(null);
    } finally {
      setCompareBusy(false);
    }
  }

  const selectedRunId = selectedRun?.id;
  const selectedIsActive =
    selectedRun?.status === "pending" || selectedRun?.status === "running";
  const hasActiveRuns = runs.some(
    (run) => run.status === "pending" || run.status === "running",
  );

  useEffect(() => {
    if (!user) {
      setWorkspaces([]);
      setWorkspaceId("");
      return;
    }
    let active = true;
    listWorkspaces()
      .then((list) => {
        if (!active) return;
        setWorkspaces(list);
        setWorkspaceId((current) =>
          list.some((item) => item.id === current) ? current : (list[0]?.id ?? ""),
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => {
    datesEditedRef.current = false;
    setStrategies([]);
    setStrategyId("");
    setVersions([]);
    setVersionId("");
    setInstruments([]);
    setInstrumentId("");
    setRuns([]);
    setSelectedRun(null);
    if (!user || !workspaceId) return;
    let active = true;
    setLoadError(null);
    listStrategies(workspaceId)
      .then((list) => {
        if (!active) return;
        setStrategies(list);
        // Prefer a strategy that already has a version; a brand-new strategy
        // with no versions cannot be backtested.
        setStrategyId(
          list.find((item) => (item.version_count ?? 0) > 0)?.id ??
            list[0]?.id ??
            "",
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    listAllInstruments()
      .then((list) => {
        if (!active) return;
        setInstruments(list);
        setInstrumentId(list[0]?.id ?? "");
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    listBacktests(workspaceId)
      .then((list) => {
        if (active) setRuns(list);
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId]);

  useEffect(() => {
    setVersions([]);
    setVersionId("");
    if (!user || !workspaceId || !strategyId) return;
    let active = true;
    listVersions(workspaceId, strategyId)
      .then((list) => {
        if (!active) return;
        setVersions(list);
        setVersionId(list[0]?.id ?? "");
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, strategyId]);

  useEffect(() => {
    setCorporateActions([]);
    if (!user || !instrumentId) return;
    let active = true;
    listCorporateActions(instrumentId)
      .then((list) => {
        if (active) setCorporateActions(list);
      })
      .catch(() => {
        if (active) setCorporateActions([]);
      });
    return () => {
      active = false;
    };
  }, [user, instrumentId]);

  useEffect(() => {
    setCandleRange(null);
    setCandleRangeError(null);
    if (!user || !workspaceId || !instrumentId) return;
    let active = true;
    getBacktestCandleRange(workspaceId, instrumentId, timeframe)
      .then((range) => {
        if (!active) return;
        setCandleRange(range);
        const covered = rangeFromCoverage(range);
        if (covered && !datesEditedRef.current) {
          setStart(covered.start);
          setEnd(covered.end);
        }
      })
      .catch((error) => {
        if (active) setCandleRangeError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, instrumentId, timeframe]);

  function applyCoverageRange() {
    if (!candleRange) return;
    const covered = rangeFromCoverage(candleRange);
    if (!covered) return;
    datesEditedRef.current = false;
    setStart(covered.start);
    setEnd(covered.end);
    setDataQuality(null);
    setDataQualityError(null);
  }

  useEffect(() => {
    if (!user || !workspaceId || (!hasActiveRuns && !selectedIsActive)) return;
    let active = true;
    let timer: number | undefined;
    async function poll() {
      try {
        const list = await listBacktests(workspaceId);
        if (!active) return;
        setRuns(list);
        if (selectedRunId) {
          const fresh = await getBacktest(workspaceId, selectedRunId);
          if (active) setSelectedRun(fresh);
        }
      } catch (error) {
        if (active) setLoadError(errorMessage(error));
      } finally {
        if (active) timer = window.setTimeout(poll, 2000);
      }
    }
    timer = window.setTimeout(poll, 2000);
    return () => {
      active = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [user, workspaceId, hasActiveRuns, selectedIsActive, selectedRunId]);

  async function handleDataQuality() {
    if (!workspaceId || !instrumentId) return;
    setDataQualityError(null);
    try {
      const report = await getBacktestDataQuality(
        workspaceId,
        instrumentId,
        timeframe,
        toIso(start),
        toIso(end),
      );
      setDataQuality(report);
    } catch (error) {
      setDataQuality(null);
      setDataQualityError(errorMessage(error));
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId || !strategyId || !versionId || !instrumentId) {
      setSubmitError("Choose a workspace, strategy version and instrument first.");
      return;
    }
    setBusy("submit");
    setSubmitError(null);
    try {
      let parameters: Record<string, unknown> | undefined;
      if (parametersText.trim()) {
        const parsed: unknown = JSON.parse(parametersText);
        if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("Parameters must be a JSON object.");
        }
        parameters = parsed as Record<string, unknown>;
      }
      const run = await createBacktest(workspaceId, {
        strategy_id: strategyId,
        version_id: versionId,
        instrument_id: instrumentId,
        timeframe,
        start: toIso(start),
        end: toIso(end),
        initial_capital: initialCapital,
        fee_rate: feeRate,
        slippage_bps: slippageBps,
        limit_offset_bps: limitOffsetBps.trim() ? limitOffsetBps : undefined,
        parameters,
      });
      const finalRun = await waitForBacktest(workspaceId, run.id);
      // A cached run (or one the poll already fetched) is already in the list;
      // move it to the top instead of adding a duplicate row with the same key.
      setRuns((current) => [
        finalRun,
        ...current.filter((item) => item.id !== finalRun.id),
      ]);
      setSelectedRun(finalRun);

    } catch (error) {
      setSubmitError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSelectRun(runId: string) {
    if (!workspaceId) return;
    setBusy("detail");
    setSubmitError(null);
    setVerification(null);
    setVerifyError(null);
    try {
      const run = await getBacktest(workspaceId, runId);
      setSelectedRun(run);
    } catch (error) {
      setSubmitError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleVerifySelected() {
    if (!workspaceId || !selectedRun) return;
    setVerifyBusy(true);
    setVerifyError(null);
    try {
      const result = await verifyBacktest(workspaceId, selectedRun.id);
      setVerification(result);
    } catch (error) {
      setVerifyError(errorMessage(error));
      setVerification(null);
    } finally {
      setVerifyBusy(false);
    }
  }

  function openExtra(section: string | null = null) {
    setExtraSectionHint(section);
    setExtraOpen(true);
  }

  const pickRunFirst = (
    <section className="card">
      <p className="muted">Open a backtest run on the page first.</p>
    </section>
  );

  function renderExtraSection(sectionId: string) {
    if (!workspaceId) {
      return (
        <section className="card">
          <p className="muted">Pick a workspace first.</p>
        </section>
      );
    }
    switch (sectionId) {
      case "costs":
        return (
          <section className="card">
            <h2>Costs &amp; parameters</h2>
            <p className="muted">
              These apply to the next backtest you run. The defaults suit most
              tests: 10,000 starting capital, 0.1% fee per trade, no slippage.
            </p>
            <div className="grid">
              <div className="field">
                <label htmlFor="bt-capital">Initial capital</label>
                <input
                  id="bt-capital"
                  value={initialCapital}
                  onChange={(event) => setInitialCapital(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="bt-fee">Fee rate (0.001 = 0.1%)</label>
                <input
                  id="bt-fee"
                  value={feeRate}
                  onChange={(event) => setFeeRate(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="bt-slippage">Slippage (basis points)</label>
                <input
                  id="bt-slippage"
                  value={slippageBps}
                  onChange={(event) => setSlippageBps(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="bt-limit-offset">
                  Limit offset (basis points, optional)
                </label>
                <input
                  id="bt-limit-offset"
                  value={limitOffsetBps}
                  onChange={(event) => setLimitOffsetBps(event.target.value)}
                  placeholder="market orders if blank"
                />
              </div>
              <div className="field">
                <label htmlFor="bt-parameters">
                  Parameters (JSON, optional)
                </label>
                <input
                  id="bt-parameters"
                  value={parametersText}
                  onChange={(event) => setParametersText(event.target.value)}
                  placeholder="{}"
                />
              </div>
            </div>
          </section>
        );
      case "quality":
        return (
          <section className="card">
            <h2>Data quality check</h2>
            <p className="muted">
              Check that stored candles cover the chosen dates without gaps.
            </p>
            <button type="button" onClick={handleDataQuality}>
              Check data quality
            </button>
            {dataQualityError ? (
              <p className="error" role="alert">
                {dataQualityError}
              </p>
            ) : null}
            {dataQuality ? (
              <p className="muted">
                Candles: {dataQuality.candle_count}/{dataQuality.expected_count};
                missing {dataQuality.missing_count}; gaps{" "}
                {dataQuality.gaps.length};
                {dataQuality.stale
                  ? " data ends before requested end."
                  : ""}
              </p>
            ) : null}
          </section>
        );
      case "sweeps":
        return (
          <BatchBacktests
            workspaceId={workspaceId}
            strategyId={strategyId}
            versionId={versionId}
            instrumentId={instrumentId}
            timeframe={timeframe}
            start={start}
            end={end}
            initialCapital={initialCapital}
            feeRate={feeRate}
            slippageBps={slippageBps}
          />
        );
      case "experiments":
        return <ExperimentsPanel workspaceId={workspaceId} />;
      case "compare":
        return (
          <>
            <section className="card">
              <h2>Compare runs</h2>
              <p className="muted">
                Tick two to five runs to compare their results side by side.
              </p>
              {runs.length === 0 ? (
                <p className="muted">No backtest runs yet.</p>
              ) : (
                <div className="pick-list">
                  {runs.map((run) => (
                    <label key={run.id} className="compare-row">
                      <input
                        type="checkbox"
                        checked={compareIds.includes(run.id)}
                        onChange={() => toggleCompare(run.id)}
                        disabled={
                          !compareIds.includes(run.id) &&
                          compareIds.length >= 5
                        }
                      />
                      <span>
                        <strong>
                          {run.strategy_name} v{run.version} on{" "}
                          {run.instrument_symbol} ({run.timeframe})
                        </strong>{" "}
                        <span className="muted">
                          {run.status}
                          {typeof run.metrics.total_return === "number"
                            ? `, return ${percent(run.metrics.total_return)}`
                            : ""}
                        </span>
                      </span>
                    </label>
                  ))}
                </div>
              )}
              <div style={{ marginTop: 12 }}>
                <button
                  type="button"
                  disabled={compareIds.length < 2 || compareBusy}
                  onClick={handleCompare}
                >
                  {compareBusy
                    ? "Comparing…"
                    : `Compare selected (${compareIds.length}/5)`}
                </button>
              </div>
            </section>
            {compareError ? (
              <p className="error" role="alert">
                {compareError}
              </p>
            ) : null}
            {comparison ? (
              <section className="card">
                <h2>Backtest comparison</h2>
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Metric</th>
                        {comparison.map((run) => (
                          <th key={run.id}>
                            {run.strategy_name} v{run.version} (
                            {run.instrument_symbol})
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {[
                        [
                          "Total return",
                          (run: BacktestRun) => percent(run.metrics.total_return),
                        ],
                        [
                          "Sharpe",
                          (run: BacktestRun) => ratio(run.metrics.sharpe_ratio),
                        ],
                        [
                          "Max drawdown",
                          (run: BacktestRun) => percent(run.metrics.max_drawdown),
                        ],
                        [
                          "Trades",
                          (run: BacktestRun) =>
                            String(run.metrics.number_of_trades ?? 0),
                        ],
                        [
                          "Win rate",
                          (run: BacktestRun) =>
                            percent(run.metrics.win_rate, 1),
                        ],
                        [
                          "Parameters",
                          (run: BacktestRun) =>
                            JSON.stringify(run.parameters ?? {}),
                        ],
                      ].map(([label, value]) => (
                        <tr key={String(label)}>
                          <td>{String(label)}</td>
                          {comparison.map((run) => (
                            <td key={run.id}>
                              {(value as (run: BacktestRun) => string)(run)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <h3>Equity curves</h3>
                {comparison.map((run) => (
                  <div key={run.id} style={{ marginBottom: 12 }}>
                    <strong>
                      {run.strategy_name} v{run.version} ({run.instrument_symbol})
                    </strong>
                    <EquityChart points={run.equity_curve} />
                  </div>
                ))}
              </section>
            ) : null}
          </>
        );
      case "corporate":
        return (
          <section className="card">
            <h2>Corporate actions</h2>
            {corporateActions.length === 0 ? (
              <p className="muted">
                No corporate actions for the selected instrument.
              </p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Type</th>
                      <th>Status</th>
                      <th>Ex date</th>
                      <th>Amount</th>
                      <th>Ratio</th>
                    </tr>
                  </thead>
                  <tbody>
                    {corporateActions.map((action) => (
                      <tr key={action.id}>
                        <td>{action.action_type}</td>
                        <td>{action.status}</td>
                        <td>{action.ex_date}</td>
                        <td>{action.amount ?? "—"}</td>
                        <td>{action.ratio ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      case "verify":
        if (!selectedRun) return pickRunFirst;
        return (
          <section className="card">
            <h2>Verify this run</h2>
            <p className="muted">
              Rerun the same settings and check the results still match the
              stored run.
            </p>
            <p className="muted">
              Engine: {selectedRun.engine_version || "unknown"} · Data hash:{" "}
              {selectedRun.data_hash || "unknown"}
            </p>
            <button
              type="button"
              onClick={handleVerifySelected}
              disabled={verifyBusy}
            >
              {verifyBusy ? "Rerunning and verifying…" : "Rerun and verify"}
            </button>
            {verifyError ? (
              <p className="error" role="alert">
                {verifyError}
              </p>
            ) : null}
            {verification ? (
              <div
                className={verification.matched ? "notice" : "error"}
                role="status"
              >
                {verification.matched
                  ? "Results match the stored run."
                  : `Results changed: ${verification.changed_fields.join(", ")}.`}
                {verification.data_changed
                  ? " Market data changed since this run."
                  : ""}
                {verification.engine_changed
                  ? " Engine version changed since this run."
                  : ""}
              </div>
            ) : null}
          </section>
        );
      case "comments":
        if (!selectedRun) return pickRunFirst;
        return (
          <section className="card">
            <CommentsPanel
              workspaceId={selectedRun.workspace_id}
              targetType="backtest_run"
              targetId={selectedRun.id}
            />
          </section>
        );
      default:
        return null;
    }
  }

  return (
    <Page>
      <AppHeader
        title="Backtests"
        user={user}
        onSignOut={session.handleLogout}
        signingOut={session.busy === "logout"}
      />

      {checking ? (
        <p className="muted">Checking session…</p>
      ) : !user ? (
        <SignInCard session={session} />
      ) : (
        <>
          {loadError ? (
            <p className="error" role="alert">
              {loadError}
            </p>
          ) : null}

          <div className="terminal-bar">
            <div className="terminal-bar-row">
              {workspaces.length > 0 ? (
                <div className="terminal-workspace">
                  <label htmlFor="workspace">Workspace</label>
                  <select
                    id="workspace"
                    value={workspaceId}
                    onChange={(event) => setWorkspaceId(event.target.value)}
                  >
                    {workspaces.map((workspace) => (
                      <option key={workspace.id} value={workspace.id}>
                        {workspace.name}
                      </option>
                    ))}
                  </select>
                </div>
              ) : (
                <strong>Backtests</strong>
              )}
              <button
                type="button"
                className="ghost extra-trigger"
                onClick={() => openExtra(null)}
              >
                Extra options
              </button>
            </div>
          </div>

          {workspaces.length === 0 ? (
            <section className="card">
              <p className="muted">
                You are not a member of any workspace yet. Create a workspace on
                the Strategies page, then come back here.
              </p>
            </section>
          ) : null}

          {workspaceId ? (
            <>
              <section className="card">
                <h2>1. Set up a backtest</h2>
                <p className="lead muted">
                  A backtest replays a strategy on past prices so you can see
                  how it would have done. Nothing is bought or sold.
                </p>
                <form onSubmit={handleSubmit}>
                  {submitError ? (
                    <p className="error" role="alert">
                      {submitError}
                    </p>
                  ) : null}
                  <div className="grid">
                    <div className="field">
                      <label htmlFor="bt-strategy">Strategy</label>
                      <select
                        id="bt-strategy"
                        value={strategyId}
                        onChange={(event) => setStrategyId(event.target.value)}
                      >
                        {strategies.length === 0 ? (
                          <option value="">No strategies</option>
                        ) : null}
                        {strategies.map((strategy) => (
                          <option key={strategy.id} value={strategy.id}>
                            {strategy.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor="bt-version">Version</label>
                      <select
                        id="bt-version"
                        value={versionId}
                        onChange={(event) => setVersionId(event.target.value)}
                      >
                        {versions.length === 0 ? (
                          <option value="">No versions</option>
                        ) : null}
                        {versions.map((version) => (
                          <option key={version.id} value={version.id}>
                            Version {version.version}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor="bt-instrument">Instrument</label>
                      <select
                        id="bt-instrument"
                        value={instrumentId}
                        onChange={(event) => setInstrumentId(event.target.value)}
                      >
                        {instruments.length === 0 ? (
                          <option value="">No instruments</option>
                        ) : null}
                        {instruments.map((instrument) => (
                          <option key={instrument.id} value={instrument.id}>
                            {instrument.exchange}:{instrument.symbol}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor="bt-timeframe">Timeframe</label>
                      <select
                        id="bt-timeframe"
                        value={timeframe}
                        onChange={(event) => setTimeframe(event.target.value)}
                      >
                        {TIMEFRAMES.map((item) => (
                          <option key={item} value={item}>
                            {item}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor="bt-start">Start (local time)</label>
                      <input
                        id="bt-start"
                        type="datetime-local"
                        value={start}
                        onChange={(event) => {
                          datesEditedRef.current = true;
                          setStart(event.target.value);
                        }}
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="bt-end">End (local time)</label>
                      <input
                        id="bt-end"
                        type="datetime-local"
                        value={end}
                        onChange={(event) => {
                          datesEditedRef.current = true;
                          setEnd(event.target.value);
                        }}
                      />
                    </div>
                  </div>
                  {candleRange ? (
                    rangeFromCoverage(candleRange) ? (
                      <div
                        style={{
                          display: "flex",
                          gap: 8,
                          flexWrap: "wrap",
                          alignItems: "center",
                        }}
                      >
                        <p className="muted" style={{ margin: 0 }}>
                          Data available:{" "}
                          {formatTimestamp(candleRange.first_timestamp as string)}{" "}
                          →{" "}
                          {formatTimestamp(candleRange.last_timestamp as string)}{" "}
                          ({candleRange.candle_count} candles at{" "}
                          {candleRange.timeframe})
                        </p>
                        <button
                          type="button"
                          className="ghost"
                          onClick={applyCoverageRange}
                        >
                          Use available range
                        </button>
                      </div>
                    ) : (
                      <p className="muted">
                        {candleRange.candle_count === 0
                          ? "No price history is stored for this instrument and timeframe yet. Pick another timeframe or load market data first."
                          : "Only one candle is stored for this instrument and timeframe; at least two are needed."}
                      </p>
                    )
                  ) : null}
                  {candleRangeError ? (
                    <p className="muted">
                      Could not load the available data range:{" "}
                      {candleRangeError}
                    </p>
                  ) : null}
                  <p className="muted">
                    Costs and strategy settings come from Extra options →
                    Costs &amp; parameters (defaults: 10,000 capital, 0.1% fee).
                  </p>
                  <button type="submit" disabled={busy === "submit"}>
                    {busy === "submit"
                      ? "Running backtest…"
                      : "Run backtest"}
                  </button>
                </form>
              </section>

              <section className="card">
                <h2>2. Backtest runs</h2>
                <p className="lead muted">
                  Pick a run to see how the strategy did.
                </p>
                {hasActiveRuns ? (
                  <p className="muted">
                    Some runs are still waiting. They need a Celery worker, or
                    the backend started with
                    AEGIS_CELERY_TASK_ALWAYS_EAGER=true to run backtests inline.
                  </p>
                ) : null}
                {runs.length === 0 ? (
                  <p className="muted">
                    No backtest runs in this workspace yet. Run one above to get
                    started.
                  </p>
                ) : (
                  <div className="pick-list">
                    {runs.map((run) => (
                      <button
                        key={run.id}
                        type="button"
                        className={`pick-item${
                          selectedRun?.id === run.id ? " selected" : ""
                        }`}
                        onClick={() => handleSelectRun(run.id)}
                      >
                        <span className="pick-item-text">
                          <strong>
                            {run.strategy_name} v{run.version} on{" "}
                            {run.instrument_symbol} ({run.timeframe})
                          </strong>
                          <span className="muted">
                            {run.status}
                            {run.cached ? ", cached" : ""}
                            {typeof run.metrics.total_return === "number"
                              ? `, return ${percent(run.metrics.total_return)}`
                              : ""}
                          </span>
                        </span>
                        <span className="pick-item-side">
                          {selectedRun?.id === run.id ? "Showing" : "View"}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </section>

              {selectedRun ? (
                <section className="card">
                  <div className="card-head">
                    <div>
                      <h2>
                        {selectedRun.strategy_name} v{selectedRun.version} on{" "}
                        {selectedRun.instrument_symbol}
                        {selectedRun.cached ? " (cached result)" : ""}
                      </h2>
                      <p className="muted">
                        {selectedRun.timeframe} ·{" "}
                        {formatTimestamp(selectedRun.start)} →{" "}
                        {formatTimestamp(selectedRun.end)}
                      </p>
                    </div>
                    <ShareLinkButton
                      workspaceId={selectedRun.workspace_id}
                      backtestRunId={selectedRun.id}
                    />
                  </div>
                  {selectedRun.status === "pending" ||
                  selectedRun.status === "running" ? (
                    <p className="muted">
                      Backtest is{" "}
                      {selectedRun.status === "pending" ? "queued" : "running"}
                      … This page updates automatically.
                    </p>
                  ) : selectedRun.status === "failed" ? (
                    <p className="error" role="alert">
                      {selectedRun.error_message || "The backtest failed."}
                    </p>
                  ) : (
                    <>
                      <div className="metrics">
                        <div className="metric">
                          <span className="muted">Total return</span>
                          <strong>
                            {percent(selectedRun.metrics.total_return)}
                          </strong>
                        </div>
                        <div className="metric">
                          <span className="muted">Final equity</span>
                          <strong>{money(selectedRun.metrics.final_equity)}</strong>
                        </div>
                        <div className="metric">
                          <span className="muted">Buy and hold</span>
                          <strong>
                            {percent(selectedRun.metrics.buy_and_hold_return)}
                          </strong>
                        </div>
                        <div className="metric">
                          <span className="muted">Max drawdown</span>
                          <strong>
                            {percent(selectedRun.metrics.max_drawdown)}
                          </strong>
                        </div>
                        <div className="metric">
                          <span className="muted">Win rate</span>
                          <strong>
                            {percent(selectedRun.metrics.win_rate, 1)}
                          </strong>
                        </div>
                        <div className="metric">
                          <span className="muted">Trades</span>
                          <strong>
                            {selectedRun.metrics.number_of_trades ?? 0}
                          </strong>
                        </div>
                      </div>

                      <div className="metric-strip" aria-label="More statistics">
                        <div>
                          <span>Annualized return</span>
                          <strong>
                            {percent(selectedRun.metrics.annualized_return)}
                          </strong>
                        </div>
                        <div>
                          <span>Volatility</span>
                          <strong>
                            {percent(
                              selectedRun.metrics.annualized_volatility,
                            )}
                          </strong>
                        </div>
                        <div>
                          <span>Sharpe ratio</span>
                          <strong>
                            {ratio(selectedRun.metrics.sharpe_ratio)}
                          </strong>
                        </div>
                        <div>
                          <span>Sortino ratio</span>
                          <strong>
                            {ratio(selectedRun.metrics.sortino_ratio)}
                          </strong>
                        </div>
                        <div>
                          <span>Calmar ratio</span>
                          <strong>
                            {ratio(selectedRun.metrics.calmar_ratio)}
                          </strong>
                        </div>
                        <div>
                          <span>Exposure</span>
                          <strong>{percent(selectedRun.metrics.exposure)}</strong>
                        </div>
                        <div>
                          <span>Turnover</span>
                          <strong>
                            {ratio(selectedRun.metrics.turnover)}x
                          </strong>
                        </div>
                      </div>

                      <h3>Equity curve</h3>
                      <EquityChart points={selectedRun.equity_curve} />

                      <h3>Trades</h3>
                      <p>
                        <a
                          href={`/api/v1/workspaces/${selectedRun.workspace_id}/backtests/${selectedRun.id}/trades.csv/`}
                        >
                          Download trades CSV
                        </a>
                      </p>
                      {selectedRun.trades.length === 0 ? (
                        <p className="muted">No trades.</p>
                      ) : (
                        <div className="table-wrap">
                          <table className="table">
                            <thead>
                              <tr>
                                <th>Time</th>
                                <th>Side</th>
                                <th>Quantity</th>
                                <th>Price</th>
                                <th>Fee</th>
                              </tr>
                            </thead>
                            <tbody>
                              {selectedRun.trades.map((trade, index) => (
                                <tr key={`${trade.timestamp}-${index}`}>
                                  <td>{trade.timestamp}</td>
                                  <td>{trade.side}</td>
                                  <td>{trade.quantity}</td>
                                  <td>{trade.price}</td>
                                  <td>{trade.fee}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </>
                  )}
                </section>
              ) : null}
            </>
          ) : null}

          <ExtraOptions
            open={extraOpen}
            onClose={() => setExtraOpen(false)}
            sections={EXTRA_SECTIONS}
            renderSection={renderExtraSection}
            initialSection={extraSectionHint}
            subtitle="Costs, sweeps, experiments, comparison and verification. Search to jump straight to one."
            emptyHint={'Try "sweep", "costs", "compare", "experiment" or "verify".'}
          />
        </>
      )}
    </Page>
  );
}