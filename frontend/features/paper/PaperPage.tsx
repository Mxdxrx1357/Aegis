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
    setAccount(detail);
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
        setAccount(detail);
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
        setAccount((current) =>
          current && current.id === payload.id ? payload : current,
        );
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
      return;
    }
    let active = true;
    setChartLoading(true);
    setChartError(null);
    listCandles(chartInstrumentId, chartTimeframe, CHART_CANDLE_LIMIT)
      .then((list) => {
        if (!active) return;
        setChartCandles(list);
      })
      .catch((error) => {
        if (!active) return;
        setChartCandles([]);
        setChartError(errorMessage(error));
      })
      .finally(() => {
        if (active) setChartLoading(false);
      });
    return () => {
      active = false;
    };
  }, [user, chartInstrumentId, chartTimeframe]);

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

          <section className="card">
            <div className="row">
              <div className="field grow">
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
            </div>
            {workspaces.length === 0 ? (
              <p className="muted">
                You are not a member of any workspace yet. Create one through the
                workspaces API, then reload this page.
              </p>
            ) : null}
          </section>

          {workspaceId ? (
            <>
              {actionError ? (
                <p className="error" role="alert">
                  {actionError}
                </p>
              ) : null}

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

              {account ? (
                <>
                  <section className="card">
                    <h2>{account.name}</h2>
                    {account.auto_paused ? (
                      <p className="error" role="alert">
                        Safety pause: {account.auto_pause_reason || "Safety rule triggered."}
                      </p>
                    ) : null}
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

                    <h3>Positions</h3>
                    {account.positions.length === 0 ? (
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
                            {account.positions.map((position) => (
                              <tr key={position.instrument_id}>
                                <td>
                                  {position.exchange}:{position.symbol}
                                </td>
                                <td>{Number(position.quantity) < 0 ? "Short" : "Long"}</td>
                                <td>{position.quantity}</td>
                                <td>{amount(position.average_cost)}</td>
                                <td>{amount(position.market_price)}</td>
                                <td>{amount(position.market_value)}</td>
                                <td>{amount(position.unrealized_pnl)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>

                  <section className="card">
                    <h2>Price chart</h2>
                    <div className="pchart-controls">
                      <div className="field grow">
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
                              {item.exchange}:{item.symbol}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor="chart-timeframe">Chart timeframe</label>
                        <select
                          id="chart-timeframe"
                          value={chartTimeframe}
                          onChange={(event) => setChartTimeframe(event.target.value)}
                        >
                          {TIMEFRAMES.map((item) => (
                            <option key={item} value={item}>
                              {item}
                            </option>
                          ))}
                        </select>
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
                      emptyMessage={`No candles stored for ${chartInstrument?.symbol ?? "this instrument"} (${chartTimeframe}). Pick another timeframe or fetch market data first.`}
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
                    <p className="muted">
                      Entry is the position&apos;s average cost. TP and SL are read
                      from resting orders on this instrument: a sell limit above a
                      long entry is a take-profit and a sell stop below it is a
                      stop-loss (buy orders are reversed for shorts). Place them
                      under Place order with Limit or Stop; the percentage on each
                      chip is its distance from the last close.
                    </p>
                  </section>

                  <section className="card">
                    <h2>Place order</h2>
                    <form onSubmit={handlePlaceOrder}>
                      <div className="grid">
                        <div className="field">
                          <label htmlFor="order-instrument">Instrument</label>
                          <select
                            id="order-instrument"
                            value={instrumentId}
                            onChange={(event) => setInstrumentId(event.target.value)}
                          >
                            {instruments.length === 0 ? (
                              <option value="">No instruments</option>
                            ) : null}
                            {instruments.map((item) => (
                              <option key={item.id} value={item.id}>
                                {item.exchange}:{item.symbol}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="field">
                          <label htmlFor="order-side">Side</label>
                          <select
                            id="order-side"
                            value={side}
                            onChange={(event) => setSide(event.target.value)}
                          >
                            <option value="buy">Buy</option>
                            <option value="sell">Sell</option>
                          </select>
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
                          />
                        </div>
                        {orderType === "limit" ? (
                          <div className="field">
                            <label htmlFor="order-limit">Limit price</label>
                            <input
                              id="order-limit"
                              value={limitPrice}
                              onChange={(event) => setLimitPrice(event.target.value)}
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
                            />
                          </div>
                        ) : null}
                      </div>
                      <p className="muted">
                        A sell stop below a long entry acts as a stop-loss; a sell
                        limit above it acts as a take-profit (buy orders are
                        reversed for shorts). Resting orders appear on the chart
                        above with their prices.
                      </p>
                      <button type="submit" disabled={busy === "order" || !instrumentId}>
                        {busy === "order" ? "Placing…" : "Place order"}
                      </button>
                    </form>
                  </section>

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

                  <section className="card">
                    <h2>Orders</h2>
                    {orders.length === 0 ? (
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
                                  {order.limit_price ? ` @ ${amount(order.limit_price)}` : ""}
                                </td>
                                <td>{order.quantity}</td>
                                <td>
                                  {order.status}
                                  {order.reject_reason ? ` — ${order.reject_reason}` : ""}
                                </td>
                                <td>
                                  {order.fills.length === 0
                                    ? "—"
                                    : order.fills
                                        .map(
                                          (fill) =>
                                            `${amount(fill.quantity)} @ ${amount(fill.price)} (fee ${amount(fill.fee)})`,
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
                  </section>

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
              ) : null}
            </>
          ) : null}
        </>
      )}
    </Page>
  );
}
