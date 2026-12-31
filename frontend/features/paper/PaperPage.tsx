"use client";

import Page from "@/components/Page";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";

import AppHeader from "@/components/AppHeader";
import AccountTools from "./AccountTools";
import PriceChart, { formatPrice } from "./PriceChart";
import type { ChartLevel, ChartLevelTone } from "./PriceChart";
import SignInCard from "@/components/SignInCard";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";
import { listAllInstruments } from "@/features/backtesting/api";
import type { Instrument } from "@/features/backtesting/types";
import {
  listStrategies,
  listVersions,
  listWorkspaces,
} from "@/features/strategies/api";
import type {
  Strategy,
  StrategyVersion,
  Workspace,
} from "@/features/strategies/types";
import { listBrokerConnections } from "@/features/brokers/api";
import type { BrokerConnection } from "@/features/brokers/types";

import {
  cancelOrder,
  createAccount,
  createStrategyLink,
  deleteStrategyLink,
  getAccount,
  getAccountReconciliation,
  getAccountRisk,
  getEquityHistory,
  getLinkPerformance,
  getPaperControl,
  getPortfolio,
  getWorkspaceRisk,
  listAccounts,
  listCandles,
  listOrders,
  listStrategyLinks,
  paperAccountStreamUrl,
  placeOrder,
  setAccountControl,
  setPaperControl,
  simulateRebalance,
  updateAccountRiskLimits,
  updatePortfolio,
  updateStrategyLink,
} from "./api";
import type {
  AccountReconciliation,
  AccountRisk,
  Candle,
  EquityHistoryPoint,
  LinkPerformance,
  PaperAccount,
  PaperAccountDetail,
  PaperOrder,
  PaperPosition,
  PaperStrategyLink,
  PortfolioSnapshot,
  RebalanceSimulation,
  RebalanceTarget,
  WorkspaceRisk,
} from "./types";

const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1mo"];

const PORTFOLIO_FIELDS = [
  {
    key: "max_gross_exposure",
    id: "portfolio-gross",
    label: "Max gross exposure",
  },
  { key: "max_net_exposure", id: "portfolio-net", label: "Max net exposure" },
  {
    key: "max_instrument_exposure",
    id: "portfolio-instrument",
    label: "Max instrument exposure",
  },
  {
    key: "max_account_exposure",
    id: "portfolio-account",
    label: "Max account exposure",
  },
  { key: "max_link_exposure", id: "portfolio-link", label: "Max link exposure" },
  { key: "max_daily_loss", id: "portfolio-loss", label: "Max daily loss" },
] as const;

type PortfolioKey = (typeof PORTFOLIO_FIELDS)[number]["key"];

const EMPTY_PORTFOLIO_FORM: Record<PortfolioKey, string> = {
  max_gross_exposure: "",
  max_net_exposure: "",
  max_instrument_exposure: "",
  max_account_exposure: "",
  max_link_exposure: "",
  max_daily_loss: "",
};

function amount(value: string | undefined | null): string {
  if (value === null || value === undefined) return "—";
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(2) : value;
}

function inputAmount(value: string | null | undefined): string {
  if (!value) return "";
  const number = Number(value);
  return Number.isFinite(number) ? String(number) : value;
}

function percent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${(value * 100).toFixed(2)}%`;
}

function portfolioFormFrom(snapshot: PortfolioSnapshot): Record<PortfolioKey, string> {
  return {
    max_gross_exposure: inputAmount(snapshot.limits.max_gross_exposure),
    max_net_exposure: inputAmount(snapshot.limits.max_net_exposure),
    max_instrument_exposure: inputAmount(snapshot.limits.max_instrument_exposure),
    max_account_exposure: inputAmount(snapshot.limits.max_account_exposure),
    max_link_exposure: inputAmount(snapshot.limits.max_link_exposure),
    max_daily_loss: inputAmount(snapshot.limits.max_daily_loss),
  };
}

function signalLabel(value: number | null): string {
  if (value === 1) return "Long";
  if (value === 0) return "Flat";
  if (value === -1) return "Short";
  return "—";
}

const CHART_CANDLE_LIMIT = 500;
const RESTING_ORDER_STATUSES = ["pending", "partially_filled"];
const CHART_TIMEFRAMES = ["5m", "15m", "1h", "4h", "1d"];
// The chart asks the backend to pull fresh candles on every poll; the server
// throttles provider calls, so polling faster than this is pointless.
const CHART_REFRESH_MS = 15000;

const EXTRA_SECTIONS = [
  {
    id: "account",
    title: "Account details",
    summary: "Equity, P&L, value at risk, equity history and risk limits",
    keywords:
      "account details equity cash value at risk var stress loss currency slippage intraday pnl risk limits max order value max position daily loss equity history",
  },
  {
    id: "portfolio",
    title: "Portfolio limits & exposures",
    summary: "Workspace exposure limits, risk analytics and current exposure",
    keywords:
      "portfolio limits exposures gross net instrument account link daily loss risk analytics exposure",
  },
  {
    id: "kill",
    title: "Kill switches",
    summary: "Pause automatic strategy links or a single paper account",
    keywords:
      "kill switch pause resume stop automatic trading links account emergency",
  },
  {
    id: "accounts",
    title: "Paper accounts",
    summary: "Open a new paper account with its own cash, fees and slippage",
    keywords: "paper accounts new create open account cash fee rate slippage bps",
  },
  {
    id: "links",
    title: "Strategy links",
    summary: "Run a strategy version automatically on closed candles",
    keywords:
      "strategy links link version automation run closed candles binance stream",
  },
  {
    id: "performance",
    title: "Link performance",
    summary: "Fills, fees, slippage and drawdown per linked strategy",
    keywords:
      "link performance fees slippage cost drawdown fills strategy return",
  },
  {
    id: "rebalance",
    title: "Rebalance simulation",
    summary: "Test target weights against workspace risk limits without trading",
    keywords:
      "rebalance simulation target weights simulate drift allocation portfolio",
  },
  {
    id: "reconcile",
    title: "Cash reconciliation",
    summary: "Check stored cash against order and fill history",
    keywords: "cash reconciliation ledger audit stored fills lifecycle history",
  },
  {
    id: "tools",
    title: "Account tools",
    summary:
      "Execution settings, cash adjustments, clone, archive, reset and incidents",
    keywords:
      "account tools execution settings spread fill delay volume limit adjust cash clone archive restore reset incident timeline backtest drift",
  },
  {
    id: "help",
    title: "Help",
    summary: "How the chart, take-profit and stop-loss orders work",
    keywords: "help chart take profit stop loss order type limit market support",
  },
] as const;

function formatQuantity(value: string): string {
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  return number.toLocaleString("en-US", { maximumFractionDigits: 8 });
}

// TP and SL are not separate order fields in paper trading. They are read from
// resting exit orders on the charted instrument: a long position takes profit
// with a sell limit above its entry and stops out with a sell stop below it;
// a short position does the reverse with buy orders. Any other resting order
// is still drawn, just labelled as a plain buy/sell order.
function buildChartLevels(
  position: PaperPosition | undefined,
  orders: PaperOrder[],
  instrumentId: string,
): ChartLevel[] {
  const levels: ChartLevel[] = [];
  const entry = position ? Number(position.average_cost) : NaN;
  const positionQuantity = position ? Number(position.quantity) : 0;
  const hasPosition =
    Number.isFinite(entry) &&
    entry > 0 &&
    Number.isFinite(positionQuantity) &&
    positionQuantity !== 0;
  const isLong = hasPosition && positionQuantity > 0;
  if (hasPosition && position) {
    levels.push({
      price: entry,
      label: `Entry · ${isLong ? "Long" : "Short"} ${formatQuantity(position.quantity)}`,
      tone: "entry",
    });
  }
  for (const order of orders) {
    if (order.instrument_id !== instrumentId) continue;
    if (!RESTING_ORDER_STATUSES.includes(order.status)) continue;
    const price = Number(
      order.order_type === "stop" ? order.stop_price : order.limit_price,
    );
    if (!Number.isFinite(price) || price <= 0) continue;
    const side = order.side.toLowerCase();
    const kind = order.order_type.toLowerCase();
    let tone: ChartLevelTone = side === "buy" ? "buy" : "sell";
    let prefix = "";
    if (hasPosition) {
      const exiting = (isLong && side === "sell") || (!isLong && side === "buy");
      const above = price > entry;
      if (exiting && kind === "limit" && (isLong ? above : !above)) {
        prefix = "TP";
        tone = "tp";
      } else if (exiting && kind === "stop" && (isLong ? !above : above)) {
        prefix = "SL";
        tone = "sl";
      }
    }
    const verb = side === "buy" ? "Buy" : "Sell";
    const body = `${verb} ${kind} ${formatQuantity(order.quantity)}`;
    levels.push({ price, label: prefix ? `${prefix} · ${body}` : body, tone });
  }
  return levels;
}

function EquityHistoryChart({ points }: { points: EquityHistoryPoint[] }) {
  if (points.length === 0) {
    return (
      <p className="muted">
        No equity history yet. A daily snapshot is stored for each active account.
      </p>
    );
  }
  if (points.length === 1) {
    return (
      <p className="muted">
        {points[0].recorded_for}: equity {amount(points[0].equity)} (more days
        will draw a chart).
      </p>
    );
  }
  const values = points.map((point) => Number(point.equity));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const width = 720;
  const height = 200;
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
        aria-label="Equity history"
        preserveAspectRatio="none"
      >
        <polyline
          fill="none"
          stroke="var(--accent)"
          strokeWidth="2"
          points={coords.join(" ")}
        />
      </svg>
      <div className="chart-labels muted">
        <span>Start: {points[0].recorded_for}</span>
        <span>Low: {min.toFixed(2)}</span>
        <span>High: {max.toFixed(2)}</span>
        <span>End: {points[points.length - 1].recorded_for}</span>
      </div>
    </div>
  );
}

export default function PaperPage() {
  const session = useSession();
  const { user, checking } = session;
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [instrumentId, setInstrumentId] = useState("");
  const [accounts, setAccounts] = useState<PaperAccount[]>([]);
  const [accountId, setAccountId] = useState("");
  const [account, setAccount] = useState<PaperAccountDetail | null>(null);
  const [equityHistory, setEquityHistory] = useState<EquityHistoryPoint[]>([]);
  const [orders, setOrders] = useState<PaperOrder[]>([]);
  const [links, setLinks] = useState<PaperStrategyLink[]>([]);
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("");
  const [versions, setVersions] = useState<StrategyVersion[]>([]);
  const [versionId, setVersionId] = useState("");
  const [linkInstrumentId, setLinkInstrumentId] = useState("");
  const [linkTimeframe, setLinkTimeframe] = useState("1h");
  const [linkQuantity, setLinkQuantity] = useState("1");
  const [linkRoute, setLinkRoute] = useState("paper");
  const [linkBrokerId, setLinkBrokerId] = useState("");
  const [brokerConnections, setBrokerConnections] = useState<BrokerConnection[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [controlPaused, setControlPaused] = useState(false);
  const [maxOrderValue, setMaxOrderValue] = useState("");
  const [maxPositionValue, setMaxPositionValue] = useState("");
  const [dailyLossLimit, setDailyLossLimit] = useState("");
  const [portfolio, setPortfolio] = useState<PortfolioSnapshot | null>(null);
  const [workspaceRisk, setWorkspaceRisk] = useState<WorkspaceRisk | null>(null);
  const [accountRisk, setAccountRisk] = useState<AccountRisk | null>(null);
  const [reconciliation, setReconciliation] =
    useState<AccountReconciliation | null>(null);
  const [portfolioForm, setPortfolioForm] = useState(EMPTY_PORTFOLIO_FORM);
  const [portfolioMessage, setPortfolioMessage] = useState<string | null>(null);
  const [rebalanceTargets, setRebalanceTargets] = useState<RebalanceTarget[]>([]);
  const [rebalanceInstrumentId, setRebalanceInstrumentId] = useState("");
  const [rebalanceWeight, setRebalanceWeight] = useState("10");
  const [rebalance, setRebalance] = useState<RebalanceSimulation | null>(null);
  const [performance, setPerformance] = useState<Record<string, LinkPerformance>>({});

  const [accountName, setAccountName] = useState("Paper account");
  const [initialCash, setInitialCash] = useState("10000");
  const [feeRate, setFeeRate] = useState("0.001");
  const [slippageBps, setSlippageBps] = useState("0");

  const [side, setSide] = useState("buy");
  const [orderType, setOrderType] = useState("market");
  const [quantity, setQuantity] = useState("1");
  const [limitPrice, setLimitPrice] = useState("");
  const [stopPrice, setStopPrice] = useState("");
  const [chartInstrumentId, setChartInstrumentId] = useState("");
  const [chartTimeframe, setChartTimeframe] = useState("1h");
  const [chartCandles, setChartCandles] = useState<Candle[]>([]);
  const [chartLoading, setChartLoading] = useState(false);
  const [chartError, setChartError] = useState<string | null>(null);
  const chartPickedRef = useRef(false);
  // The stream snapshot carries intraday P&L; the detail endpoint does not.
  // Keep the latest snapshot so a detail load never drops today's P&L.
  const intradayRef = useRef<{
    accountId: string;
    intraday: NonNullable<PaperAccountDetail["intraday"]>;
  } | null>(null);
  const [chartLiveAt, setChartLiveAt] = useState<Date | null>(null);
  const [chartLiveState, setChartLiveState] = useState<"idle" | "live" | "stale">(
    "idle",
  );
  const [panelTab, setPanelTab] = useState<"positions" | "orders">("positions");
  const [extraOpen, setExtraOpen] = useState(false);
  const [extraQuery, setExtraQuery] = useState("");
  const [extraSection, setExtraSection] = useState<string | null>(null);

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
    listAllInstruments()
      .then((list) => {
        if (!active) return;
        setInstruments(list);
        setInstrumentId((current) =>
          list.some((item) => item.id === current) ? current : (list[0]?.id ?? ""),
        );
        setLinkInstrumentId((current) =>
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
    setBrokerConnections([]);
    setLinkBrokerId("");
    if (!user || !workspaceId) return;
    let active = true;
    listBrokerConnections(workspaceId)
      .then((list) => {
        if (!active) return;
        setBrokerConnections(list);
        setLinkBrokerId((current) =>
          list.some((item) => item.id === current && item.is_active)
            ? current
            : (list.find((item) => item.is_active)?.id ?? ""),
        );
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [user, workspaceId]);

  function withSnapshotIntraday(detail: PaperAccountDetail): PaperAccountDetail {
    if (detail.intraday) return detail;
    const snapshot = intradayRef.current;
    return snapshot && snapshot.accountId === detail.id
      ? { ...detail, intraday: snapshot.intraday }
      : detail;
  }

  async function refreshAccounts(targetWorkspace: string, preferId?: string) {
    const list = await listAccounts(targetWorkspace);
    setAccounts(list);
    setAccountId((current) => {
      if (preferId && list.some((item) => item.id === preferId)) return preferId;
      if (list.some((item) => item.id === current)) return current;
      return list[0]?.id ?? "";
    });
  }

  useEffect(() => {
    setAccounts([]);
    setAccountId("");
    setAccount(null);
    setOrders([]);
    if (!user || !workspaceId) return;
    let active = true;
    setLoadError(null);
    refreshAccounts(workspaceId).catch((error) => {
      if (active) setLoadError(errorMessage(error));
    });
    return () => {
      active = false;
    };
  }, [user, workspaceId]);

  async function refreshPerformance(
    targetWorkspace: string,
    targetAccount: string,
    linkList: PaperStrategyLink[],
  ) {
    if (linkList.length === 0) {
      setPerformance({});
      return;
    }
    const entries = await Promise.all(
      linkList.map(async (link) => {
        try {
          const value = await getLinkPerformance(
            targetWorkspace,
            targetAccount,
            link.id,
          );
          return [link.id, value] as const;
        } catch {
          return [link.id, null] as const;
        }
      }),
    );
    const next: Record<string, LinkPerformance> = {};
    for (const [linkId, value] of entries) {
      if (value) next[linkId] = value;
    }
    setPerformance(next);
  }

  async function refreshAccountDetail(targetWorkspace: string, targetAccount: string) {
    const [detail, orderList, linkList, history] = await Promise.all([
      getAccount(targetWorkspace, targetAccount),
      listOrders(targetWorkspace, targetAccount),
      listStrategyLinks(targetWorkspace, targetAccount),
      getEquityHistory(targetWorkspace, targetAccount),
    ]);
    setAccount(withSnapshotIntraday(detail));
    setOrders(orderList);
    setLinks(linkList);
    setEquityHistory(history);
    await refreshPerformance(targetWorkspace, targetAccount, linkList);
    await refreshAccounts(targetWorkspace, targetAccount);
  }

  useEffect(() => {
    setStrategies([]);
    setStrategyId("");
    setVersions([]);
    setVersionId("");
    if (!user || !workspaceId) return;
    let active = true;
    listStrategies(workspaceId)
      .then((list) => {
        if (!active) return;
        setStrategies(list);
        setStrategyId((current) =>
          list.some((item) => item.id === current) ? current : (list[0]?.id ?? ""),
        );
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
        setVersionId((current) =>
          list.some((item) => item.id === current) ? current : (list[0]?.id ?? ""),
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, strategyId]);

  useEffect(() => {
    setPortfolio(null);
    setWorkspaceRisk(null);
    setPortfolioMessage(null);
    setPortfolioForm(EMPTY_PORTFOLIO_FORM);
    setRebalanceTargets([]);
    setRebalance(null);
    if (!user || !workspaceId) return;
    let active = true;
    getPortfolio(workspaceId)
      .then((snapshot) => {
        if (!active) return;
        setPortfolio(snapshot);
        setPortfolioForm(portfolioFormFrom(snapshot));
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    getWorkspaceRisk(workspaceId)
      .then((risk) => {
        if (active) setWorkspaceRisk(risk);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [user, workspaceId]);

  useEffect(() => {
    setControlPaused(false);
    if (!user || !workspaceId) return;
    let active = true;
    getPaperControl(workspaceId)
      .then((control) => {
        if (active) setControlPaused(control.auto_trading_paused);
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId]);

  useEffect(() => {
    if (!account) return;
    setMaxOrderValue(inputAmount(account.max_order_value));
    setMaxPositionValue(inputAmount(account.max_position_value));
    setDailyLossLimit(inputAmount(account.daily_loss_limit));
    // Only reset the form when a different account is selected.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [account?.id]);

  useEffect(() => {
    setAccount(null);
    setAccountRisk(null);
    setOrders([]);
    setLinks([]);
    setEquityHistory([]);
    setPerformance({});
    if (!user || !workspaceId || !accountId) return;
    let active = true;
    Promise.all([
      getAccount(workspaceId, accountId),
      listOrders(workspaceId, accountId),
      listStrategyLinks(workspaceId, accountId),
      getEquityHistory(workspaceId, accountId),
      getAccountRisk(workspaceId, accountId).catch(() => null),
      getAccountReconciliation(workspaceId, accountId).catch(() => null),
    ])
      .then(([detail, orderList, linkList, history, risk, rec]) => {
        if (!active) return;
        setAccount(withSnapshotIntraday(detail));
        setAccountRisk(risk);
        setReconciliation(rec);
        setOrders(orderList);
        setLinks(linkList);
        setEquityHistory(history);
        void refreshPerformance(workspaceId, accountId, linkList);
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, accountId]);

  useEffect(() => {
    if (!user || !workspaceId || !accountId) return;
    const source = new EventSource(
      paperAccountStreamUrl(workspaceId, accountId),
    );
    source.addEventListener("snapshot", (event) => {
      try {
        const payload = JSON.parse(
          (event as MessageEvent).data,
        ) as PaperAccountDetail;
        if (payload.intraday) {
          intradayRef.current = {
            accountId: payload.id,
            intraday: payload.intraday,
          };
        }
        setAccount((current) => {
          if (!current || current.id !== payload.id) return current;
          return payload.intraday
            ? payload
            : { ...payload, intraday: current.intraday };
        });
        setAccounts((current) =>
          current.map((item) =>
            item.id === payload.id
              ? {
                  ...item,
                  cash: payload.cash,
                  positions_value: payload.positions_value,
                  equity: payload.equity,
                }
              : item,
          ),
        );
      } catch {
        // Ignore a malformed event and wait for the next one.
      }
    });
    return () => {
      source.close();
    };
  }, [user, workspaceId, accountId]);

  // The chart follows the account: it prefers the instrument of an open
  // position, then a resting order, then whatever the order form points at,
  // until the user picks an instrument by hand.
  const chartDefaultInstrument = useMemo(() => {
    const position = account?.positions.find(
      (item) => item.instrument_id && item.quantity !== "0",
    );
    if (position) return position.instrument_id;
    const resting = orders.find((order) =>
      RESTING_ORDER_STATUSES.includes(order.status),
    );
    if (resting) return resting.instrument_id;
    return instrumentId || instruments[0]?.id || "";
  }, [account, orders, instrumentId, instruments]);

  useEffect(() => {
    if (!chartDefaultInstrument) return;
    if (chartPickedRef.current && chartInstrumentId) return;
    setChartInstrumentId((current) =>
      current === chartDefaultInstrument ? current : chartDefaultInstrument,
    );
  }, [chartDefaultInstrument, chartInstrumentId]);

  useEffect(() => {
    if (!user || !chartInstrumentId) {
      setChartCandles([]);
      setChartError(null);
      setChartLoading(false);
      setChartLiveAt(null);
      setChartLiveState("idle");
      return;
    }
    let active = true;
    setChartCandles([]);
    setChartError(null);
    setChartLoading(true);
    setChartLiveAt(null);
    setChartLiveState("idle");

    // The first load and every poll ask the backend to refresh the newest
    // candles from the market data provider. The server throttles those
    // provider calls, and a failed poll keeps the last candles on screen.
    const load = (initial: boolean) => {
      listCandles(chartInstrumentId, chartTimeframe, CHART_CANDLE_LIMIT, {
        refresh: true,
      })
        .then((list) => {
          if (!active) return;
          setChartCandles(list);
          setChartError(null);
          setChartLiveAt(new Date());
          setChartLiveState("live");
        })
        .catch((error) => {
          if (!active) return;
          setChartLiveState("stale");
          if (initial) {
            setChartCandles([]);
            setChartError(errorMessage(error));
          }
        })
        .finally(() => {
          if (active && initial) setChartLoading(false);
        });
    };

    load(true);
    const timer = window.setInterval(() => {
      if (!document.hidden) load(false);
    }, CHART_REFRESH_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [user, chartInstrumentId, chartTimeframe]);

  // The order ticket follows the chart, so the symbol and price on screen are
  // the ones an order is placed for.
  useEffect(() => {
    if (chartInstrumentId) setInstrumentId(chartInstrumentId);
  }, [chartInstrumentId]);

  useEffect(() => {
    if (!extraOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setExtraOpen(false);
        setExtraQuery("");
        setExtraSection(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [extraOpen]);

  async function handleCreateAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("account");
    setActionError(null);
    try {
      const created = await createAccount(workspaceId, {
        name: accountName,
        initial_cash: initialCash,
        fee_rate: feeRate,
        slippage_bps: slippageBps,
      });
      await refreshAccounts(workspaceId, created.id);
      setAccountId(created.id);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handlePlaceOrder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accountId) return;
    setBusy("order");
    setActionError(null);
    try {
      await placeOrder(workspaceId, accountId, {
        instrument_id: instrumentId,
        side,
        order_type: orderType,
        quantity,
        ...(orderType === "limit" ? { limit_price: limitPrice } : {}),
        ...(orderType === "stop" ? { stop_price: stopPrice } : {}),
      });
      await refreshAccountDetail(workspaceId, accountId);
      setPanelTab("orders");
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleCancelOrder(orderId: string) {
    if (!accountId) return;
    setBusy(`cancel-${orderId}`);
    setActionError(null);
    try {
      await cancelOrder(workspaceId, accountId, orderId);
      await refreshAccountDetail(workspaceId, accountId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateLink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accountId || !versionId || !linkInstrumentId) return;
    setBusy("link");
    setActionError(null);
    try {
      await createStrategyLink(workspaceId, accountId, {
        version_id: versionId,
        instrument_id: linkInstrumentId,
        timeframe: linkTimeframe,
        quantity: linkQuantity,
        route: linkRoute,
        ...(linkRoute === "broker"
          ? { broker_connection_id: linkBrokerId }
          : {}),
      });
      await refreshAccountDetail(workspaceId, accountId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveLimits(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accountId) return;
    setBusy("limits");
    setActionError(null);
    try {
      await updateAccountRiskLimits(workspaceId, accountId, {
        max_order_value: maxOrderValue.trim() || null,
        max_position_value: maxPositionValue.trim() || null,
        daily_loss_limit: dailyLossLimit.trim() || null,
      });
      await refreshAccountDetail(workspaceId, accountId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSavePortfolio(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId) return;
    setBusy("portfolio");
    setActionError(null);
    setPortfolioMessage(null);
    try {
      const updated = await updatePortfolio(workspaceId, {
        max_gross_exposure: portfolioForm.max_gross_exposure.trim() || null,
        max_net_exposure: portfolioForm.max_net_exposure.trim() || null,
        max_instrument_exposure:
          portfolioForm.max_instrument_exposure.trim() || null,
        max_account_exposure: portfolioForm.max_account_exposure.trim() || null,
        max_link_exposure: portfolioForm.max_link_exposure.trim() || null,
        max_daily_loss: portfolioForm.max_daily_loss.trim() || null,
      });
      setPortfolio(updated);
      setPortfolioForm(portfolioFormFrom(updated));
      setPortfolioMessage("Portfolio limits saved.");
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  function handleAddRebalanceTarget() {
    if (!rebalanceInstrumentId) return;
    const weight = Number(rebalanceWeight);
    if (!Number.isFinite(weight) || weight < 0 || weight > 100) return;
    setRebalanceTargets((current) => [
      ...current.filter((item) => item.instrument_id !== rebalanceInstrumentId),
      {
        instrument_id: rebalanceInstrumentId,
        target_weight: (weight / 100).toFixed(6),
      },
    ]);
  }

  async function handleSimulateRebalance() {
    if (!workspaceId || rebalanceTargets.length === 0) return;
    setBusy("rebalance");
    setActionError(null);
    try {
      setRebalance(await simulateRebalance(workspaceId, rebalanceTargets));
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleAccountControl() {
    if (!workspaceId || !accountId || !account) return;
    setBusy("account-control");
    setActionError(null);
    try {
      const paused = account.trading_paused || account.auto_paused;
      await setAccountControl(workspaceId, accountId, !paused);
      await refreshAccountDetail(workspaceId, accountId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleToggleControl() {
    if (!workspaceId) return;
    setBusy("control");
    setActionError(null);
    try {
      const control = await setPaperControl(workspaceId, !controlPaused);
      setControlPaused(control.auto_trading_paused);
      if (accountId) await refreshAccountDetail(workspaceId, accountId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function runLinkAction(key: string, action: () => Promise<unknown>) {
    if (!accountId) return;
    setBusy(key);
    setActionError(null);
    try {
      await action();
      await refreshAccountDetail(workspaceId, accountId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  function handleToggleLink(link: PaperStrategyLink) {
    const nextActive = !link.is_active || link.auto_paused;
    void runLinkAction(`link-${link.id}`, () =>
      updateStrategyLink(workspaceId, accountId, link.id, {
        is_active: nextActive,
      }),
    );
  }

  function handleDeleteLink(linkId: string) {
    void runLinkAction(`link-${linkId}`, () =>
      deleteStrategyLink(workspaceId, accountId, linkId),
    );
  }

  const chartInstrument = instruments.find(
    (item) => item.id === chartInstrumentId,
  );
  const chartPosition = account?.positions.find(
    (item) => item.instrument_id === chartInstrumentId,
  );
  const chartLevels = buildChartLevels(chartPosition, orders, chartInstrumentId);
  const latestCandle = chartCandles[chartCandles.length - 1];
  const chartLastClose = latestCandle ? Number(latestCandle.close) : null;

  const orderInstrument =
    instruments.find((item) => item.id === instrumentId) ?? chartInstrument;
  const ticketPosition = account?.positions.find(
    (item) => item.instrument_id === instrumentId,
  );
  const ticketPrice =
    chartInstrumentId === instrumentId && chartLastClose !== null && chartLastClose > 0
      ? chartLastClose
      : ticketPosition
        ? Number(ticketPosition.market_price)
        : null;
  const quantityNumber = Number(quantity);
  const estimatedTotal =
    ticketPrice !== null && Number.isFinite(quantityNumber) && quantityNumber > 0
      ? ticketPrice * quantityNumber
      : null;
  const intraday = account?.intraday;
  const intradayPnl = intraday ? Number(intraday.daily_pnl) : null;
  const accountPaused = Boolean(
    account && (account.trading_paused || account.auto_paused),
  );

  const extraMatches = useMemo(() => {
    const tokens = extraQuery.toLowerCase().split(/\s+/).filter(Boolean);
    if (tokens.length === 0) return [];
    return EXTRA_SECTIONS.filter((section) => {
      const haystack =
        section.title + " " + section.summary + " " + section.keywords;
      const lower = haystack.toLowerCase();
      return tokens.every((token) => lower.includes(token));
    });
  }, [extraQuery]);

  function closeExtra() {
    setExtraOpen(false);
    setExtraQuery("");
    setExtraSection(null);
  }

  function applyQuickQuantity(fraction: number) {
    if (ticketPrice === null || ticketPrice <= 0) return;
    let size = 0;
    if (side === "sell") {
      const held = Math.abs(Number(ticketPosition?.quantity ?? 0));
      size = held * fraction;
    } else {
      const cash = Number(account?.cash ?? 0);
      const fee = Number(account?.fee_rate ?? 0);
      size = (cash * fraction) / (ticketPrice * (1 + (Number.isFinite(fee) ? fee : 0)));
    }
    if (!Number.isFinite(size) || size <= 0) return;
    const digits = size >= 1 ? 4 : 6;
    setQuantity(size.toFixed(digits).replace(/\.?0+$/, "") || "0");
  }

  function renderExtraSection(sectionId: string) {
    switch (sectionId) {
      case "account":
        return (
          <section className="card">
            <h2>Account details</h2>
            {account ? (
              <>
                    <div className="metrics">
                      <div className="metric">
                        <span className="muted">Cash</span>
                        <strong>{amount(account.cash)}</strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Positions value</span>
                        <strong>{amount(account.positions_value)}</strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Equity</span>
                        <strong>{amount(account.equity)}</strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Intraday P&amp;L</span>
                        <strong>
                          {account.intraday
                            ? `${amount(account.intraday.daily_pnl)} (${(account.intraday.daily_return * 100).toFixed(2)}%)`
                            : "—"}
                        </strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Value at risk (95%)</span>
                        <strong>
                          {accountRisk && accountRisk.var !== null
                            ? amount(accountRisk.var)
                            : "—"}
                        </strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Stress loss (-10%)</span>
                        <strong>
                          {accountRisk ? amount(accountRisk.stress_loss) : "—"}
                        </strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Currency</span>
                        <strong>{account.base_currency}</strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Slippage</span>
                        <strong>{Number(account.slippage_bps ?? 0)} bps</strong>
                      </div>
                    </div>

                    <h3>Equity history</h3>
                    <EquityHistoryChart points={equityHistory} />

                    <h3>Risk limits</h3>
                    <form onSubmit={handleSaveLimits} className="row">
                      <div className="field grow">
                        <label htmlFor="limit-order">Max order value</label>
                        <input
                          id="limit-order"
                          value={maxOrderValue}
                          onChange={(event) => setMaxOrderValue(event.target.value)}
                          placeholder="No limit"
                        />
                      </div>
                      <div className="field grow">
                        <label htmlFor="limit-position">Max position value per instrument</label>
                        <input
                          id="limit-position"
                          value={maxPositionValue}
                          onChange={(event) => setMaxPositionValue(event.target.value)}
                          placeholder="No limit"
                        />
                      </div>
                      <div className="field grow">
                        <label htmlFor="limit-loss">Daily loss limit</label>
                        <input
                          id="limit-loss"
                          value={dailyLossLimit}
                          onChange={(event) => setDailyLossLimit(event.target.value)}
                          placeholder="No limit"
                        />
                      </div>
                      <div className="field">
                        <button type="submit" disabled={busy === "limits"}>
                          {busy === "limits" ? "Saving…" : "Save limits"}
                        </button>
                      </div>
                    </form>
                    <p className="muted">
                      Leave a field empty for no limit. The daily loss limit is
                      measured from UTC day-start equity and blocks orders that
                      increase position risk in either direction.
                    </p>
              </>
            ) : (
              <p className="muted">Select a paper account to see its details.</p>
            )}
          </section>
        );
      case "portfolio":
        return (
              <section className="card">
                <h2>Portfolio limits and exposures</h2>
                <p className="muted">
                  Workspace limits apply to every paper account and strategy
                  link. Leave a field empty for no limit. Orders that reduce
                  risk still pass.
                </p>
                {portfolioMessage ? (
                  <p className="muted" role="status">
                    {portfolioMessage}
                  </p>
                ) : null}
                <form onSubmit={handleSavePortfolio}>
                  <div className="grid">
                    {PORTFOLIO_FIELDS.map((field) => (
                      <div className="field" key={field.key}>
                        <label htmlFor={field.id}>{field.label}</label>
                        <input
                          id={field.id}
                          value={portfolioForm[field.key]}
                          onChange={(event) =>
                            setPortfolioForm((current) => ({
                              ...current,
                              [field.key]: event.target.value,
                            }))
                          }
                          placeholder="No limit"
                        />
                      </div>
                    ))}
                  </div>
                  <button type="submit" disabled={busy === "portfolio"}>
                    {busy === "portfolio"
                      ? "Saving…"
                      : "Save portfolio limits"}
                  </button>
                </form>
                {workspaceRisk ? (
                  <>
                    <h3>Risk analytics</h3>
                    <div className="metrics">
                      <div className="metric">
                        <span className="muted">Value at risk (95%)</span>
                        <strong>
                          {workspaceRisk.total_var !== null
                            ? amount(workspaceRisk.total_var)
                            : "Not enough history"}
                        </strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Stress loss (-10% shock)</span>
                        <strong>{amount(workspaceRisk.total_stress_loss)}</strong>
                      </div>
                    </div>
                  </>
                ) : null}
                {portfolio ? (
                  <>
                    <h3>Current exposures</h3>
                    <div className="metrics">
                      <div className="metric">
                        <span className="muted">Gross exposure</span>
                        <strong>{amount(portfolio.exposure.gross)}</strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Net exposure</span>
                        <strong>{amount(portfolio.exposure.net)}</strong>
                      </div>
                    </div>
                    {portfolio.exposure.instruments.length > 0 ? (
                      <>
                        <h3>Instrument exposure</h3>
                        <div className="table-wrap">
                          <table className="table">
                            <thead>
                              <tr>
                                <th>Instrument</th>
                                <th>Exposure</th>
                              </tr>
                            </thead>
                            <tbody>
                              {portfolio.exposure.instruments.map((item) => (
                                <tr key={item.instrument_id}>
                                  <td>{item.symbol || item.instrument_id}</td>
                                  <td>{amount(item.exposure)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </>
                    ) : null}
                    {portfolio.exposure.accounts.length > 0 ? (
                      <>
                        <h3>Account exposure</h3>
                        <div className="table-wrap">
                          <table className="table">
                            <thead>
                              <tr>
                                <th>Account</th>
                                <th>Exposure</th>
                              </tr>
                            </thead>
                            <tbody>
                              {portfolio.exposure.accounts.map((item) => (
                                <tr key={item.account_id}>
                                  <td>{item.name || item.account_id}</td>
                                  <td>{amount(item.exposure)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </>
                    ) : null}
                    {portfolio.exposure.links.length > 0 ? (
                      <>
                        <h3>Link exposure</h3>
                        <div className="table-wrap">
                          <table className="table">
                            <thead>
                              <tr>
                                <th>Link</th>
                                <th>Instrument</th>
                                <th>Exposure</th>
                              </tr>
                            </thead>
                            <tbody>
                              {portfolio.exposure.links.map((item) => (
                                <tr key={item.link_id}>
                                  <td>{item.strategy_name || item.link_id}</td>
                                  <td>{item.instrument_symbol || "—"}</td>
                                  <td>{amount(item.exposure)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </>
                    ) : null}
                  </>
                ) : null}
              </section>
        );
      case "kill":
        return (
          <>
              <section className="card">
                <h2>Automatic trading</h2>
                <p className="muted">
                  {controlPaused
                    ? "Kill switch is on. All automatic strategy links in this workspace are paused."
                    : "Kill switch is off. Automatic strategy links can place orders when closed candles arrive from the real-time stream or catch-up."}
                </p>
                <button
                  type="button"
                  className={controlPaused ? undefined : "secondary"}
                  onClick={handleToggleControl}
                  disabled={busy === "control"}
                >
                  {busy === "control"
                    ? "Updating…"
                    : controlPaused
                      ? "Resume all automatic links"
                      : "Pause all automatic links"}
                </button>
              </section>
            <section className="card">
              <h2>Account kill switch</h2>
              {account ? (
                <>
                  {account.trading_paused ? (
                    <p className="error" role="alert">
                      Account kill switch is on. New risk is blocked until you resume the account.
                    </p>
                  ) : null}
                  <p className="muted">
                    {account.trading_paused || account.auto_paused
                      ? "This account is paused. Risk-reducing orders can still close positions."
                      : "This account is active. Use the kill switch to pause new risk."}
                  </p>
                  <button
                    type="button"
                    className={
                      account.trading_paused || account.auto_paused
                        ? undefined
                        : "secondary"
                    }
                    onClick={handleAccountControl}
                    disabled={busy === "account-control"}
                  >
                    {busy === "account-control"
                      ? "Updating…"
                      : account.trading_paused || account.auto_paused
                        ? "Resume account"
                        : "Pause account"}
                  </button>
                </>
              ) : (
                <p className="muted">
                  Select a paper account to pause or resume it.
                </p>
              )}
            </section>
          </>
        );
      case "accounts":
        return (
              <section className="card">
                <h2>Accounts</h2>
                {accounts.length === 0 ? (
                  <p className="muted">No paper accounts in this workspace yet.</p>
                ) : (
                  accounts.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={`list-item${item.id === accountId ? " selected" : ""}`}
                      onClick={() => setAccountId(item.id)}
                    >
                      <strong>{item.name}</strong>{" "}
                      <span className="muted">
                        — cash {amount(item.cash)} {item.base_currency}, equity{" "}
                        {amount(item.equity)}
                      </span>
                    </button>
                  ))
                )}

                <h3>New account</h3>
                <form onSubmit={handleCreateAccount} className="row">
                  <div className="field grow">
                    <label htmlFor="account-name">Name</label>
                    <input
                      id="account-name"
                      value={accountName}
                      onChange={(event) => setAccountName(event.target.value)}
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="account-cash">Initial cash</label>
                    <input
                      id="account-cash"
                      value={initialCash}
                      onChange={(event) => setInitialCash(event.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="account-fee">Fee rate</label>
                    <input
                      id="account-fee"
                      value={feeRate}
                      onChange={(event) => setFeeRate(event.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="account-slippage">Slippage (bps)</label>
                    <input
                      id="account-slippage"
                      value={slippageBps}
                      onChange={(event) => setSlippageBps(event.target.value)}
                    />
                  </div>
                  <div className="field">
                    <button type="submit" disabled={busy === "account"}>
                      {busy === "account" ? "Creating…" : "Create account"}
                    </button>
                  </div>
                </form>
              </section>
        );
      case "links":
        return (
                  <section className="card">
                    <h2>Strategy links</h2>
                    <p className="muted">
                      An active link runs its strategy version when a closed
                      candle arrives from the real-time Binance stream (or
                      catch-up) and places market orders in this account. A
                      signal of 1 targets a long position, 0 targets flat and -1
                      targets a short position of the link quantity.
                    </p>
                    {controlPaused ? (
                      <p className="error" role="alert">
                        Automatic trading is paused by the workspace kill switch.
                      </p>
                    ) : null}
                    {links.length === 0 ? (
                      <p className="muted">No strategy versions linked to this account.</p>
                    ) : (
                      <div className="table-wrap">
                        <table className="table">
                          <thead>
                            <tr>
                              <th>Strategy</th>
                              <th>Route</th>
                              <th>Version</th>
                              <th>Instrument</th>
                              <th>Timeframe</th>
                              <th>Quantity</th>
                              <th>Status</th>
                              <th>Last candle</th>
                              <th>Last signal</th>
                              <th>Last error</th>
                              <th>Actions</th>
                            </tr>
                          </thead>
                          <tbody>
                            {links.map((link) => (
                              <tr key={link.id}>
                                <td>{link.strategy_name}</td>
                                <td>
                                  {link.route === "broker"
                                    ? `Broker: ${link.broker_connection_name ?? "unknown"}`
                                    : "Paper account"}
                                </td>
                                <td>v{link.version_number}</td>
                                <td>
                                  {link.instrument_exchange}:{link.instrument_symbol}
                                </td>
                                <td>{link.timeframe}</td>
                                <td>{link.quantity}</td>
                                <td>
                                  {link.auto_paused
                                    ? `Auto-paused: ${link.auto_pause_reason || "Safety rule triggered."}`
                                    : link.is_active
                                      ? "Active"
                                      : "Paused"}
                                </td>
                                <td>
                                  {link.last_candle_at
                                    ? new Date(link.last_candle_at).toLocaleString()
                                    : "—"}
                                </td>
                                <td>{signalLabel(link.last_signal)}</td>
                                <td>{link.last_error || "—"}</td>
                                <td>
                                  <button
                                    type="button"
                                    className="secondary"
                                    onClick={() => handleToggleLink(link)}
                                    disabled={busy === `link-${link.id}`}
                                  >
                                    {link.auto_paused
                                      ? "Resume"
                                      : link.is_active
                                        ? "Pause"
                                        : "Activate"}
                                  </button>{" "}
                                  <button
                                    type="button"
                                    className="secondary"
                                    onClick={() => handleDeleteLink(link.id)}
                                    disabled={busy === `link-${link.id}`}
                                  >
                                    Delete
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}

                    <h3>Link a strategy version</h3>
                    {strategies.length === 0 ? (
                      <p className="muted">
                        This workspace has no strategies yet. Create a strategy and
                        a version first.
                      </p>
                    ) : (
                      <form onSubmit={handleCreateLink}>
                        <div className="grid">
                          <div className="field">
                            <label htmlFor="link-strategy">Strategy</label>
                            <select
                              id="link-strategy"
                              value={strategyId}
                              onChange={(event) => setStrategyId(event.target.value)}
                            >
                              {strategies.map((item) => (
                                <option key={item.id} value={item.id}>
                                  {item.name}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="field">
                            <label htmlFor="link-version">Version</label>
                            <select
                              id="link-version"
                              value={versionId}
                              onChange={(event) => setVersionId(event.target.value)}
                            >
                              {versions.length === 0 ? (
                                <option value="">No versions</option>
                              ) : null}
                              {versions.map((item) => (
                                <option key={item.id} value={item.id}>
                                  v{item.version}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="field">
                            <label htmlFor="link-instrument">Instrument</label>
                            <select
                              id="link-instrument"
                              value={linkInstrumentId}
                              onChange={(event) => setLinkInstrumentId(event.target.value)}
                            >
                              {instruments.length === 0 ? (
                                <option value="">No instruments</option>
                              ) : null}
                              <option value="">Select instrument</option>
                              {instruments.map((item) => (
                                <option key={item.id} value={item.id}>
                                  {item.exchange}:{item.symbol}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="field">
                            <label htmlFor="link-timeframe">Timeframe</label>
                            <select
                              id="link-timeframe"
                              value={linkTimeframe}
                              onChange={(event) => setLinkTimeframe(event.target.value)}
                            >
                              {TIMEFRAMES.map((item) => (
                                <option key={item} value={item}>
                                  {item}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="field">
                            <label htmlFor="link-quantity">Quantity</label>
                            <input
                              id="link-quantity"
                              value={linkQuantity}
                              onChange={(event) => setLinkQuantity(event.target.value)}
                            />
                          </div>
                          <div className="field">
                            <label htmlFor="link-route">Execution</label>
                            <select
                              id="link-route"
                              value={linkRoute}
                              onChange={(event) => setLinkRoute(event.target.value)}
                            >
                              <option value="paper">Paper account</option>
                              <option value="broker">Broker connection</option>
                            </select>
                          </div>
                          {linkRoute === "broker" ? (
                            <div className="field">
                              <label htmlFor="link-broker">Broker connection</label>
                              <select
                                id="link-broker"
                                value={linkBrokerId}
                                onChange={(event) => setLinkBrokerId(event.target.value)}
                              >
                                {brokerConnections.length === 0 ? (
                                  <option value="">No broker connections</option>
                                ) : null}
                                {brokerConnections.map((item) => (
                                  <option key={item.id} value={item.id}>
                                    {item.name} — {item.provider} ({item.mode})
                                  </option>
                                ))}
                              </select>
                            </div>
                          ) : null}
                        </div>
                        <button
                          type="submit"
                          disabled={
                            busy === "link" ||
                            !versionId ||
                            !linkInstrumentId ||
                            (linkRoute === "broker" && !linkBrokerId)
                          }
                        >
                          {busy === "link" ? "Linking…" : "Link strategy version"}
                        </button>
                      </form>
                    )}
                  </section>
        );
      case "performance":
        return (
                  <section className="card">
                    <h2>Link performance</h2>
                    <p className="muted">
                      Paper results use only fills from each link. The matching
                      backtest uses the same strategy version, instrument,
                      timeframe, parameters, fees and slippage.
                    </p>
                    {links.length === 0 ? (
                      <p className="muted">
                        No strategy links to show performance for yet.
                      </p>
                    ) : (
                      links.map((link) => {
                        const result = performance[link.id];
                        if (!result) {
                          return (
                            <p key={link.id} className="muted">
                              Loading performance for {link.strategy_name}…
                            </p>
                          );
                        }
                        const paper = result.paper;
                        const backtest = result.backtest;
                        const differences = result.comparison.differences;
                        return (
                          <div key={link.id} className="version-card">
                            <h3>
                              {link.strategy_name} v{link.version_number} —{" "}
                              {link.instrument_exchange}:{link.instrument_symbol}{" "}
                              ({link.timeframe})
                            </h3>
                            <div className="metrics">
                              <div className="metric">
                                <span className="muted">Fees</span>
                                <strong>{amount(paper.fees)}</strong>
                              </div>
                              <div className="metric">
                                <span className="muted">Slippage cost</span>
                                <strong>{amount(paper.slippage_cost)}</strong>
                              </div>
                              <div className="metric">
                                <span className="muted">Max drawdown</span>
                                <strong>{percent(paper.max_drawdown)}</strong>
                              </div>
                              <div className="metric">
                                <span className="muted">Total return</span>
                                <strong>{percent(paper.total_return)}</strong>
                              </div>
                              <div className="metric">
                                <span className="muted">Final P&amp;L</span>
                                <strong>{amount(paper.final_pnl)}</strong>
                              </div>
                              <div className="metric">
                                <span className="muted">Trades</span>
                                <strong>{paper.trade_count}</strong>
                              </div>
                            </div>
                            {result.comparison.matched &&
                            backtest &&
                            differences ? (
                              <div className="table-wrap">
                                <table className="table">
                                  <thead>
                                    <tr>
                                      <th>Metric</th>
                                      <th>Paper</th>
                                      <th>Backtest</th>
                                      <th>Difference</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    <tr>
                                      <td>Total return</td>
                                      <td>{percent(paper.total_return)}</td>
                                      <td>
                                        {percent(backtest.metrics.total_return)}
                                      </td>
                                      <td>{percent(differences.total_return)}</td>
                                    </tr>
                                    <tr>
                                      <td>Max drawdown</td>
                                      <td>{percent(paper.max_drawdown)}</td>
                                      <td>
                                        {percent(backtest.metrics.max_drawdown)}
                                      </td>
                                      <td>{percent(differences.max_drawdown)}</td>
                                    </tr>
                                    <tr>
                                      <td>Fees</td>
                                      <td>{amount(paper.fees)}</td>
                                      <td>{amount(backtest.metrics.fees)}</td>
                                      <td>{amount(differences.fees)}</td>
                                    </tr>
                                    <tr>
                                      <td>Slippage cost</td>
                                      <td>{amount(paper.slippage_cost)}</td>
                                      <td>
                                        {amount(backtest.metrics.slippage_cost)}
                                      </td>
                                      <td>
                                        {amount(differences.slippage_cost)}
                                      </td>
                                    </tr>
                                    <tr>
                                      <td>Trades</td>
                                      <td>{paper.trade_count}</td>
                                      <td>{backtest.metrics.trade_count}</td>
                                      <td>{differences.trade_count}</td>
                                    </tr>
                                  </tbody>
                                </table>
                              </div>
                            ) : (
                              <p className="muted">
                                No matching backtest yet. Run a completed backtest
                                with the same version, instrument, timeframe,
                                parameters, fees and slippage.
                              </p>
                            )}
                          </div>
                        );
                      })
                    )}
                  </section>
        );
      case "rebalance":
        return (
              <section className="card">
                <h2>Rebalance simulation</h2>
                <p className="muted">
                  Simulate target weights and check workspace risk limits. This
                  does not place orders.
                </p>
                <div className="row">
                  <div className="field grow">
                    <label htmlFor="rebalance-instrument">Instrument</label>
                    <select
                      id="rebalance-instrument"
                      value={rebalanceInstrumentId}
                      onChange={(event) => setRebalanceInstrumentId(event.target.value)}
                    >
                      <option value="">Select instrument</option>
                      {instruments.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.symbol} ({item.exchange})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="rebalance-weight">Target weight %</label>
                    <input
                      id="rebalance-weight"
                      value={rebalanceWeight}
                      onChange={(event) => setRebalanceWeight(event.target.value)}
                    />
                  </div>
                  <button type="button" className="secondary" onClick={handleAddRebalanceTarget}>
                    Add target
                  </button>
                </div>
                {rebalanceTargets.length > 0 ? (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr><th>Instrument</th><th>Target weight</th><th>Action</th></tr>
                      </thead>
                      <tbody>
                        {rebalanceTargets.map((target) => (
                          <tr key={target.instrument_id}>
                            <td>
                              {instruments.find((item) => item.id === target.instrument_id)?.symbol ||
                                target.instrument_id}
                            </td>
                            <td>{(Number(target.target_weight) * 100).toFixed(2)}%</td>
                            <td>
                              <button
                                type="button"
                                className="secondary"
                                onClick={() =>
                                  setRebalanceTargets((current) =>
                                    current.filter((item) => item.instrument_id !== target.instrument_id),
                                  )
                                }
                              >
                                Remove
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
                <button
                  type="button"
                  disabled={busy === "rebalance" || rebalanceTargets.length === 0}
                  onClick={handleSimulateRebalance}
                >
                  {busy === "rebalance" ? "Simulating…" : "Run simulation"}
                </button>
                {rebalance ? (
                  <>
                    <div className="metrics">
                      <div className="metric">
                        <span className="muted">Workspace equity</span>
                        <strong>{amount(rebalance.equity)}</strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Simulated gross exposure</span>
                        <strong>{amount(rebalance.simulated.gross)}</strong>
                      </div>
                      <div className="metric">
                        <span className="muted">Simulated net exposure</span>
                        <strong>{amount(rebalance.simulated.net)}</strong>
                      </div>
                    </div>
                    <p className={rebalance.within_limits ? "muted" : "error"} role="status">
                      {rebalance.within_limits
                        ? "The simulated portfolio is within workspace limits."
                        : `The simulated portfolio breaks ${rebalance.breaches.length} workspace limit(s).`}
                    </p>
                    {rebalance.breaches.length > 0 ? (
                      <div className="table-wrap">
                        <table className="table">
                          <thead>
                            <tr><th>Limit</th><th>Simulated value</th><th>Limit value</th></tr>
                          </thead>
                          <tbody>
                            {rebalance.breaches.map((breach) => (
                              <tr key={breach.code}>
                                <td>
                                  {breach.limit}
                                  {breach.symbol ? ` (${breach.symbol})` : ""}
                                  {breach.name ? ` (${breach.name})` : ""}
                                </td>
                                <td>{amount(breach.value)}</td>
                                <td>{amount(breach.limit_value)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : null}
                    <h3>Simulated trades</h3>
                    <div className="table-wrap">
                      <table className="table">
                        <thead>
                          <tr><th>Symbol</th><th>Side</th><th>Delta quantity</th><th>Notional</th></tr>
                        </thead>
                        <tbody>
                          {rebalance.trades.map((trade) => (
                            <tr key={trade.instrument_id}>
                              <td>{trade.symbol}</td>
                              <td>{trade.side}</td>
                              <td>{trade.delta_quantity}</td>
                              <td>{amount(trade.notional)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                ) : null}
              </section>
        );
      case "reconcile":
        return (
                  <section className="card">
                    <h2>Cash reconciliation</h2>
                    {reconciliation ? (
                      <>
                        <p className={reconciliation.ok ? "muted" : "error"}>
                          {reconciliation.ok
                            ? "Stored cash, orders and fills match their lifecycle history."
                            : `Issues: ${reconciliation.issues.join(", ")}`}
                        </p>
                        <div className="grid">
                          <div className="metric">
                            <span className="muted">Stored cash</span>
                            <strong>{reconciliation.stored_cash}</strong>
                          </div>
                          <div className="metric">
                            <span className="muted">Computed cash</span>
                            <strong>{reconciliation.computed_cash}</strong>
                          </div>
                          <div className="metric">
                            <span className="muted">Difference</span>
                            <strong>{reconciliation.cash_difference}</strong>
                          </div>
                          <div className="metric">
                            <span className="muted">Fills</span>
                            <strong>
                              {reconciliation.fill_count} ({reconciliation.buy_count} buys /{" "}
                              {reconciliation.sell_count} sells)
                            </strong>
                          </div>
                        </div>
                      </>
                    ) : (
                      <p className="muted">No reconciliation data.</p>
                    )}
                  </section>
        );
      case "tools":
        return account ? (
          <>
                  <AccountTools
                    workspaceId={workspaceId}
                    account={account}
                    links={links}
                    onChanged={async () => {
                      if (accountId) await refreshAccountDetail(workspaceId, accountId);
                      await refreshAccounts(workspaceId, accountId);
                    }}
                  />
          </>
        ) : (
          <section className="card">
            <h2>Account tools</h2>
            <p className="muted">Select a paper account to use account tools.</p>
          </section>
        );
      case "help":
        return (
          <section className="card">
            <h2>Help</h2>
            <p className="muted">
              The chart shows real market candles from the instrument&apos;s data
              provider. It refreshes on its own every few seconds while this page
              is open, and the dot above the chart turns amber while it is
              reconnecting. Pick 5m to 1d bars with the timeframe buttons.
            </p>
            <p className="muted">
              Take-profit and stop-loss are resting orders on the charted
              instrument: a sell limit above a long entry is a take-profit and a
              sell stop below it is a stop-loss (buy orders are reversed for
              shorts). Place them with Limit or Stop in the order ticket; each
              chip under the chart shows its distance from the last close.
            </p>
            <p className="muted">
              &ldquo;Extra options&rdquo; holds the advanced workspace settings:
              risk limits, portfolio exposures, kill switches, strategy links,
              rebalancing, reconciliation and account tools. Use the search box
              to jump straight to one.
            </p>
          </section>
        );
      default:
        return null;
    }
  }

  return (
    <Page>
      <AppHeader
        title="Paper trading"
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

          <div className="terminal">
            <div className="terminal-bar">
              <div className="terminal-bar-row">
                <div className="terminal-workspace">
                  <label htmlFor="workspace">Workspace</label>
                  <select
                    id="workspace"
                    value={workspaceId}
                    onChange={(event) => setWorkspaceId(event.target.value)}
                  >
                    {workspaces.map((workspace) => (
                      <option key={workspace.id} value={workspace.id}>
                        {workspace.name} ({workspace.role})
                      </option>
                    ))}
                  </select>
                </div>
                {accounts.length > 0 ? (
                  <div
                    className="account-pills"
                    role="group"
                    aria-label="Paper accounts"
                  >
                    {accounts.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        className={`account-pill${item.id === accountId ? " selected" : ""}`}
                        aria-pressed={item.id === accountId}
                        onClick={() => setAccountId(item.id)}
                      >
                        <i
                          className={`pill-dot${item.trading_paused || item.auto_paused ? " is-paused" : ""}`}
                          aria-hidden="true"
                        />
                        {item.name}
                      </button>
                    ))}
                  </div>
                ) : null}
                <button
                  type="button"
                  className="ghost extra-trigger"
                  onClick={() => setExtraOpen(true)}
                >
                  Extra options
                </button>
              </div>
              {account ? (
                <div className="terminal-stats">
                  <div className="tstat">
                    <span>Equity</span>
                    <strong>
                      {amount(account.equity)} <em>{account.base_currency}</em>
                    </strong>
                  </div>
                  <div className="tstat">
                    <span>Cash</span>
                    <strong>{amount(account.cash)}</strong>
                  </div>
                  <div className="tstat">
                    <span>Positions</span>
                    <strong>{amount(account.positions_value)}</strong>
                  </div>
                  <div className="tstat">
                    <span>Today P&amp;L</span>
                    <strong
                      className={
                        intradayPnl === null
                          ? undefined
                          : intradayPnl >= 0
                            ? "up"
                            : "down"
                      }
                    >
                      {intraday
                        ? `${intradayPnl !== null && intradayPnl > 0 ? "+" : ""}${amount(intraday.daily_pnl)} (${(intraday.daily_return * 100).toFixed(2)}%)`
                        : "—"}
                    </strong>
                  </div>
                  {accountPaused ? (
                    <span className="status-badge">Paused</span>
                  ) : null}
                </div>
              ) : null}
            </div>

            {workspaces.length === 0 ? (
              <p className="muted">
                You are not a member of any workspace yet. Create one through the
                workspaces API, then reload this page.
              </p>
            ) : null}

            {workspaceId ? (
              <>
                {actionError ? (
                  <p className="error" role="alert">
                    {actionError}
                  </p>
                ) : null}
                {account?.auto_paused ? (
                  <p className="error" role="alert">
                    Safety pause: {account.auto_pause_reason || "Safety rule triggered."}
                  </p>
                ) : null}

                <div className="trade-layout">
                  <section className="chart-panel" aria-label="Price chart">
                    <div className="chart-toolbar">
                      <div className="chart-symbol">
                        <label htmlFor="chart-instrument">Chart instrument</label>
                        <select
                          id="chart-instrument"
                          value={chartInstrumentId}
                          onChange={(event) => {
                            chartPickedRef.current = true;
                            setChartInstrumentId(event.target.value);
                          }}
                        >
                          {instruments.length === 0 ? (
                            <option value="">No instruments</option>
                          ) : null}
                          {instruments.map((item) => (
                            <option key={item.id} value={item.id}>
                              {item.symbol} · {item.exchange}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="tf-group" role="group" aria-label="Timeframe">
                        {CHART_TIMEFRAMES.map((item) => (
                          <button
                            key={item}
                            type="button"
                            className={chartTimeframe === item ? "selected" : ""}
                            aria-pressed={chartTimeframe === item}
                            onClick={() => setChartTimeframe(item)}
                          >
                            {item}
                          </button>
                        ))}
                      </div>
                      <div className="chart-live" data-state={chartLiveState} role="status">
                        <i aria-hidden="true" />
                        <span>
                          {chartLiveState === "live"
                            ? "Live"
                            : chartLiveState === "stale"
                              ? "Reconnecting…"
                              : "Loading…"}
                        </span>
                        {chartLiveAt ? (
                          <time className="chart-live-time" suppressHydrationWarning>
                            {chartLiveAt.toLocaleTimeString()}
                          </time>
                        ) : null}
                      </div>
                    </div>
                    {chartError ? (
                      <p className="error" role="alert">
                        {chartError}
                      </p>
                    ) : null}
                    <PriceChart
                      symbol={chartInstrument?.symbol ?? ""}
                      timeframe={chartTimeframe}
                      candles={chartCandles}
                      levels={chartLevels}
                      loading={chartLoading}
                      emptyMessage={`No candles stored for ${chartInstrument?.symbol ?? "this instrument"} (${chartTimeframe}). Pick another timeframe or use Extra options → Help to check how market data is loaded.`}
                    />
                    {chartLevels.length > 0 ? (
                      <div className="pchart-chips">
                        {chartLevels.map((level, index) => {
                          const distance =
                            chartLastClose && chartLastClose > 0
                              ? ((level.price - chartLastClose) / chartLastClose) * 100
                              : null;
                          return (
                            <span
                              key={`${level.tone}-${level.price}-${index}`}
                              className={`pchart-chip tone-${level.tone}`}
                            >
                              <i />
                              {level.label}
                              <strong>{formatPrice(level.price)}</strong>
                              {distance !== null ? (
                                <em>
                                  {distance >= 0 ? "+" : ""}
                                  {distance.toFixed(2)}%
                                </em>
                              ) : null}
                            </span>
                          );
                        })}
                      </div>
                    ) : null}
                  </section>

                  <form
                    className="ticket"
                    onSubmit={handlePlaceOrder}
                    aria-label="Order ticket"
                  >
                    <div className="ticket-head">
                      <div>
                        <span className="ticket-eyebrow">Trade</span>
                        <strong className="ticket-symbol">
                          {orderInstrument ? orderInstrument.symbol : "No instrument"}
                        </strong>
                        {orderInstrument ? (
                          <span className="ticket-exchange">
                            {orderInstrument.exchange}
                            {orderInstrument.name ? ` · ${orderInstrument.name}` : ""}
                          </span>
                        ) : null}
                      </div>
                      {ticketPrice !== null ? (
                        <div className="ticket-price">
                          <strong>{formatPrice(ticketPrice)}</strong>
                          <span className="muted">{chartTimeframe} close</span>
                        </div>
                      ) : null}
                    </div>

                    <div className="side-toggle" role="group" aria-label="Order side">
                      <button
                        type="button"
                        className={`side-buy${side === "buy" ? " selected" : ""}`}
                        aria-pressed={side === "buy"}
                        onClick={() => setSide("buy")}
                      >
                        Buy
                      </button>
                      <button
                        type="button"
                        className={`side-sell${side === "sell" ? " selected" : ""}`}
                        aria-pressed={side === "sell"}
                        onClick={() => setSide("sell")}
                      >
                        Sell
                      </button>
                    </div>

                    <div className="field">
                      <label htmlFor="order-type">Order type</label>
                      <select
                        id="order-type"
                        value={orderType}
                        onChange={(event) => setOrderType(event.target.value)}
                      >
                        <option value="market">Market</option>
                        <option value="limit">Limit</option>
                        <option value="stop">Stop</option>
                      </select>
                    </div>

                    <div className="field">
                      <label htmlFor="order-quantity">Quantity</label>
                      <input
                        id="order-quantity"
                        value={quantity}
                        onChange={(event) => setQuantity(event.target.value)}
                        inputMode="decimal"
                        autoComplete="off"
                      />
                    </div>
                    <div className="quick-group" role="group" aria-label="Quick quantity">
                      {[0.25, 0.5, 1].map((fraction) => (
                        <button
                          key={fraction}
                          type="button"
                          className="quick-btn"
                          onClick={() => applyQuickQuantity(fraction)}
                          disabled={ticketPrice === null || ticketPrice <= 0}
                        >
                          {`${fraction * 100}%`}
                        </button>
                      ))}
                    </div>

                    {orderType === "limit" ? (
                      <div className="field">
                        <label htmlFor="order-limit">Limit price</label>
                        <input
                          id="order-limit"
                          value={limitPrice}
                          onChange={(event) => setLimitPrice(event.target.value)}
                          inputMode="decimal"
                          autoComplete="off"
                          placeholder={ticketPrice !== null ? formatPrice(ticketPrice) : undefined}
                        />
                      </div>
                    ) : null}
                    {orderType === "stop" ? (
                      <div className="field">
                        <label htmlFor="order-stop">Stop price</label>
                        <input
                          id="order-stop"
                          value={stopPrice}
                          onChange={(event) => setStopPrice(event.target.value)}
                          inputMode="decimal"
                          autoComplete="off"
                          placeholder={ticketPrice !== null ? formatPrice(ticketPrice) : undefined}
                        />
                      </div>
                    ) : null}

                    <div className="ticket-estimate">
                      <span className="muted">Estimated total</span>
                      <strong>
                        {estimatedTotal !== null
                          ? `${amount(String(estimatedTotal))} ${orderInstrument?.quote_currency ?? account?.base_currency ?? ""}`.trim()
                          : "—"}
                      </strong>
                    </div>

                    <button
                      type="submit"
                      className={`ticket-submit${side === "sell" ? " is-sell" : ""}`}
                      disabled={busy === "order" || !instrumentId || !accountId}
                    >
                      {busy === "order"
                        ? "Placing…"
                        : `${side === "buy" ? "Buy" : "Sell"} ${orderInstrument?.symbol ?? "order"}`}
                    </button>
                    {!accountId ? (
                      <p className="muted ticket-note">
                        Select a paper account above, or open one in Extra
                        options → Paper accounts, to place orders.
                      </p>
                    ) : null}
                  </form>
                </div>

                <section className="card terminal-panel">
                  <div
                    className="panel-tabs"
                    role="tablist"
                    aria-label="Account activity"
                  >
                    <button
                      id="panel-tab-positions"
                      type="button"
                      role="tab"
                      aria-selected={panelTab === "positions"}
                      aria-controls="panel-body"
                      className={panelTab === "positions" ? "selected" : ""}
                      onClick={() => setPanelTab("positions")}
                    >
                      Positions
                      <span className="tab-count">
                        {account ? account.positions.length : 0}
                      </span>
                    </button>
                    <button
                      id="panel-tab-orders"
                      type="button"
                      role="tab"
                      aria-selected={panelTab === "orders"}
                      aria-controls="panel-body"
                      className={panelTab === "orders" ? "selected" : ""}
                      onClick={() => setPanelTab("orders")}
                    >
                      Orders
                      <span className="tab-count">{orders.length}</span>
                    </button>
                  </div>
                  <div
                    id="panel-body"
                    role="tabpanel"
                    aria-labelledby={
                      panelTab === "positions"
                        ? "panel-tab-positions"
                        : "panel-tab-orders"
                    }
                  >
                    {panelTab === "positions" ? (
                      !account ? (
                        <p className="muted">
                          Select a paper account to see its positions.
                        </p>
                      ) : account.positions.length === 0 ? (
                        <p className="muted">No open positions.</p>
                      ) : (
                        <div className="table-wrap">
                          <table className="table">
                            <thead>
                              <tr>
                                <th>Instrument</th>
                                <th>Side</th>
                                <th>Quantity</th>
                                <th>Average cost</th>
                                <th>Market price</th>
                                <th>Market value</th>
                                <th>Unrealized P&amp;L</th>
                              </tr>
                            </thead>
                            <tbody>
                              {account.positions.map((position) => {
                                const pnl = Number(position.unrealized_pnl);
                                return (
                                  <tr key={position.instrument_id}>
                                    <td>
                                      {position.exchange}:{position.symbol}
                                    </td>
                                    <td>
                                      {Number(position.quantity) < 0 ? "Short" : "Long"}
                                    </td>
                                    <td>{formatQuantity(position.quantity)}</td>
                                    <td>{amount(position.average_cost)}</td>
                                    <td>{amount(position.market_price)}</td>
                                    <td>{amount(position.market_value)}</td>
                                    <td
                                      className={
                                        Number.isFinite(pnl)
                                          ? pnl >= 0
                                            ? "pnl-up"
                                            : "pnl-down"
                                          : undefined
                                      }
                                    >
                                      {amount(position.unrealized_pnl)}
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )
                    ) : orders.length === 0 ? (
                      <p className="muted">No orders yet.</p>
                    ) : (
                      <div className="table-wrap">
                        <table className="table">
                          <thead>
                            <tr>
                              <th>Time</th>
                              <th>Instrument</th>
                              <th>Side</th>
                              <th>Type</th>
                              <th>Quantity</th>
                              <th>Status</th>
                              <th>Fill</th>
                              <th>Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {orders.map((order) => (
                              <tr key={order.id}>
                                <td>{new Date(order.created_at).toLocaleString()}</td>
                                <td>{order.instrument_symbol}</td>
                                <td>{order.side}</td>
                                <td>
                                  {order.order_type}
                                  {order.limit_price
                                    ? ` @ ${amount(order.limit_price)}`
                                    : ""}
                                  {order.stop_price
                                    ? ` @ ${amount(order.stop_price)}`
                                    : ""}
                                </td>
                                <td>{formatQuantity(order.quantity)}</td>
                                <td>
                                  {order.status}
                                  {order.reject_reason
                                    ? ` — ${order.reject_reason}`
                                    : ""}
                                </td>
                                <td>
                                  {order.fills.length === 0
                                    ? "—"
                                    : order.fills
                                        .map(
                                          (fill) =>
                                            `${formatQuantity(fill.quantity)} @ ${amount(fill.price)} (fee ${amount(fill.fee)})`,
                                        )
                                        .join(", ")}
                                </td>
                                <td>
                                  {order.status === "pending" ? (
                                    <button
                                      type="button"
                                      className="secondary"
                                      onClick={() => handleCancelOrder(order.id)}
                                      disabled={busy === `cancel-${order.id}`}
                                    >
                                      Cancel
                                    </button>
                                  ) : (
                                    "—"
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </section>
              </>
            ) : null}
          </div>

          {extraOpen ? (
            <div
              className="extra-backdrop"
              role="presentation"
              onMouseDown={(event) => {
                if (event.target === event.currentTarget) closeExtra();
              }}
            >
              <aside
                className="extra-drawer"
                role="dialog"
                aria-modal="true"
                aria-labelledby="extra-title"
              >
                <div className="extra-head">
                  <div>
                    <h2 id="extra-title">Extra options</h2>
                    <p className="muted">
                      Risk settings, strategy links and account tools. Search to
                      jump straight to one.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="ghost"
                    onClick={closeExtra}
                    aria-label="Close extra options"
                  >
                    Close
                  </button>
                </div>
                <div className="extra-search">
                  <input
                    id="extra-search"
                    type="search"
                    value={extraQuery}
                    onChange={(event) => setExtraQuery(event.target.value)}
                    placeholder="Search extra options…"
                    aria-label="Search extra options"
                    autoComplete="off"
                    autoFocus
                  />
                </div>
                <div className="extra-content">
                  {extraQuery.trim() === "" && !extraSection ? (
                    <div className="extra-list">
                      {EXTRA_SECTIONS.map((section) => (
                        <button
                          key={section.id}
                          type="button"
                          className="extra-item"
                          onClick={() => setExtraSection(section.id)}
                        >
                          <span className="extra-item-text">
                            <strong>{section.title}</strong>
                            <span className="muted">{section.summary}</span>
                          </span>
                          <span className="extra-item-arrow" aria-hidden="true">
                            ›
                          </span>
                        </button>
                      ))}
                    </div>
                  ) : extraQuery.trim() === "" && extraSection ? (
                    <>
                      <button
                        type="button"
                        className="ghost extra-back"
                        onClick={() => setExtraSection(null)}
                      >
                        ← All extra options
                      </button>
                      {renderExtraSection(extraSection)}
                    </>
                  ) : extraMatches.length === 0 ? (
                    <p className="muted">
                      No extra option matches “{extraQuery.trim()}”. Try “risk”,
                      “kill switch”, “cash” or “account”.
                    </p>
                  ) : extraMatches.length === 1 ? (
                    renderExtraSection(extraMatches[0].id)
                  ) : (
                    extraMatches.map((section) => (
                      <div key={section.id} className="extra-result">
                        <h3 className="extra-result-title">{section.title}</h3>
                        {renderExtraSection(section.id)}
                      </div>
                    ))
                  )}
                </div>
              </aside>
            </div>
          ) : null}
        </>
      )}
    </Page>
  );
}
