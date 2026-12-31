"use client";

import Page from "@/components/Page";
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import AppHeader from "@/components/AppHeader";
import ExtraOptions from "@/components/ExtraOptions";
import type { ExtraOptionSection } from "@/components/ExtraOptions";
import SignInCard from "@/components/SignInCard";
import { listAllInstruments } from "@/features/backtesting/api";
import type { Instrument } from "@/features/backtesting/types";
import { listStrategies, listVersions, listWorkspaces } from "@/features/strategies/api";
import type {
  Strategy,
  StrategyVersion,
  Workspace,
} from "@/features/strategies/types";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";

import {
  brokerIncidentAction,
  brokerLiveApprovalAction,
  brokerStreamUrl,
  cancelBrokerOrder,
  createBrokerConnection,
  createBrokerStrategyLink,
  deleteBrokerStrategyLink,
  disableBrokerConnection,
  getBrokerKillSwitch,
  getBrokerReadiness,
  getBrokerSnapshot,
  listBrokerConnections,
  listBrokerIncidents,
  listBrokerOrders,
  listBrokerReconciliations,
  listBrokerStrategyLinks,
  placeBrokerOrder,
  runBrokerReconciliation,
  setBrokerKillSwitch,
  syncBrokerOrders,
  updateBrokerConnection,
  updateBrokerStrategyLink,
  verifyBrokerConnection,
} from "./api";
import type {
  BrokerConnection,
  BrokerIncident,
  BrokerKillSwitchStatus,
  BrokerOrder,
  BrokerReadiness,
  BrokerReconciliationReport,
  BrokerSnapshot,
  BrokerStrategyLink,
} from "./types";

const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1mo"];

const EXTRA_SECTIONS: ExtraOptionSection[] = [
  {
    id: "kill",
    title: "Live trading kill switch",
    summary: "Pause live broker trading and cancel open broker orders",
    keywords: "live kill switch pause resume emergency cancel open orders",
  },
  {
    id: "connections",
    title: "Manage connections",
    summary: "Check, disable or enable a connection and approve live mode",
    keywords:
      "connections manage verify disable enable approve live approval status",
  },
  {
    id: "add",
    title: "Add broker connection",
    summary: "Connect a simulated, paper or live broker account",
    keywords:
      "add new broker connection provider simulated coinbase alpaca binance interactive brokers mt5 api key secret token cash",
  },
  {
    id: "account",
    title: "Account & positions",
    summary: "Equity, cash, buying power and open positions",
    keywords: "account positions equity cash buying power balance holdings",
  },
  {
    id: "symbols",
    title: "Symbol mapping",
    summary: "Map workspace symbols to broker symbols",
    keywords: "symbol mapping map ticker broker json",
  },
  {
    id: "recon",
    title: "Reconciliation and incidents",
    summary: "Compare orders with the broker, auto-fix and review incidents",
    keywords:
      "reconciliation incidents auto-fix mismatch reports acknowledge resolve",
  },
  {
    id: "links",
    title: "Automatic strategies",
    summary: "Run a strategy automatically on this broker account",
    keywords:
      "automatic strategies links auto trade strategy link pause resume remove",
  },
  {
    id: "readiness",
    title: "Live readiness",
    summary: "Checks that must pass before a live link can start",
    keywords: "live readiness checks preflight pass fail",
  },
];

export default function BrokersPage() {
  const session = useSession();
  const { user, checking } = session;

  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [connections, setConnections] = useState<BrokerConnection[]>([]);
  const [connectionId, setConnectionId] = useState("");
  const [snapshot, setSnapshot] = useState<BrokerSnapshot | null>(null);
  const [orders, setOrders] = useState<BrokerOrder[]>([]);
  const [links, setLinks] = useState<BrokerStrategyLink[]>([]);
  const [reconciliations, setReconciliations] = useState<
    BrokerReconciliationReport[]
  >([]);
  const [incidents, setIncidents] = useState<BrokerIncident[]>([]);
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("");
  const [versions, setVersions] = useState<StrategyVersion[]>([]);
  const [versionId, setVersionId] = useState("");
  const [linkInstrumentId, setLinkInstrumentId] = useState("");
  const [linkTimeframe, setLinkTimeframe] = useState("1h");
  const [linkQuantity, setLinkQuantity] = useState("1");
  const [readiness, setReadiness] = useState<BrokerReadiness | null>(null);
  const [extraOpen, setExtraOpen] = useState(false);
  const [extraSectionHint, setExtraSectionHint] = useState<string | null>(
    null,
  );

  const [name, setName] = useState("My broker");
  const [provider, setProvider] = useState("simulated");
  const [mode, setMode] = useState("paper");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [ibAccountId, setIbAccountId] = useState("");
  const [startingCash, setStartingCash] = useState("100000");
  const [symbolMapText, setSymbolMapText] = useState("{}");

  const [symbol, setSymbol] = useState("");
  const [side, setSide] = useState("buy");
  const [orderType, setOrderType] = useState("market");
  const [quantity, setQuantity] = useState("1");
  const [limitPrice, setLimitPrice] = useState("");

  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [killSwitch, setKillSwitch] = useState<BrokerKillSwitchStatus | null>(null);
  const [pauseReason, setPauseReason] = useState("");

  const selected =
    connections.find((item) => item.id === connectionId) ?? null;
  const selectedSymbolMap = JSON.stringify(selected?.symbol_map ?? {});

  useEffect(() => {
    setSymbolMapText(selectedSymbolMap);
  }, [selected?.id, selectedSymbolMap]);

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
          list.some((item) => item.id === current)
            ? current
            : (list[0]?.id ?? ""),
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    listAllInstruments()
      .then((list) => {
        if (!active) return;
        setInstruments(list);
        setSymbol((current) => current || list[0]?.symbol || "");
        setLinkInstrumentId((current) => current || list[0]?.id || "");
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user]);

  const refreshConnections = useCallback(
    async (targetWorkspace: string) => {
      const list = await listBrokerConnections(targetWorkspace);
      setConnections(list);
      setConnectionId((current) => {
        if (list.some((item) => item.id === current)) return current;
        return (
          list.find((item) => item.is_active)?.id ?? list[0]?.id ?? ""
        );
      });
    },
    [],
  );

  useEffect(() => {
    setConnections([]);
    setConnectionId("");
    setSnapshot(null);
    setOrders([]);
    setLinks([]);
    if (!user || !workspaceId) return;
    setLoadError(null);
    refreshConnections(workspaceId).catch((error) =>
      setLoadError(errorMessage(error)),
    );
  }, [user, workspaceId, refreshConnections]);

  useEffect(() => {
    setKillSwitch(null);
    setPauseReason("");
    if (!user || !workspaceId) return;
    let active = true;
    getBrokerKillSwitch(workspaceId)
      .then((status) => {
        if (active) setKillSwitch(status);
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId]);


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
          list.some((item) => item.id === current)
            ? current
            : (list[0]?.id ?? ""),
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
          list.some((item) => item.id === current)
            ? current
            : (list[0]?.id ?? ""),
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, strategyId]);

  const refreshDetail = useCallback(
    async (targetWorkspace: string, targetConnection: string) => {
      const [nextSnapshot, nextOrders, nextLinks] = await Promise.all([
        getBrokerSnapshot(targetWorkspace, targetConnection),
        listBrokerOrders(targetWorkspace, targetConnection),
        listBrokerStrategyLinks(targetWorkspace, targetConnection),
      ]);
      setSnapshot(nextSnapshot);
      setOrders(nextOrders);
      setLinks(nextLinks);
    },
    [],
  );

  useEffect(() => {
    setSnapshot(null);
    setOrders([]);
    setLinks([]);
    setReconciliations([]);
    setIncidents([]);
    if (!workspaceId || !connectionId) return;
    let active = true;
    refreshDetail(workspaceId, connectionId).catch((error) => {
      if (active) setActionError(errorMessage(error));
    });
    listBrokerReconciliations(workspaceId, connectionId)
      .then((list) => {
        if (active) setReconciliations(list);
      })
      .catch(() => undefined);
    listBrokerIncidents(workspaceId, connectionId)
      .then((list) => {
        if (active) setIncidents(list);
      })
      .catch(() => undefined);
    // Live positions and orders arrive over one server-sent event stream.
    const source = new EventSource(brokerStreamUrl(workspaceId, connectionId));
    source.addEventListener("snapshot", (event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data) as {
          snapshot: BrokerSnapshot;
          orders: BrokerOrder[];
        };
        setSnapshot(payload.snapshot);
        setOrders(payload.orders);
      } catch {
        // Ignore a malformed event and wait for the next one.
      }
    });
    return () => {
      active = false;
      source.close();
    };
  }, [workspaceId, connectionId, refreshDetail]);

  async function handleKillSwitch(action: "pause" | "resume") {
    setBusy("kill-switch");
    setActionError(null);
    setMessage(null);
    try {
      const result = await setBrokerKillSwitch(
        workspaceId,
        action,
        action === "pause" ? pauseReason.trim() : "",
      );
      setKillSwitch(result);
      setPauseReason("");
      if (action === "pause") {
        const canceled = result.canceled_order_ids?.length ?? 0;
        const failed = result.failed_cancellations?.length ?? 0;
        setMessage(
          `Live trading paused. Canceled ${canceled} open order(s).` +
            (failed > 0
              ? ` ${failed} order(s) could not be canceled. Check the orders list.`
              : ""),
        );
      } else {
        setMessage("Live trading resumed.");
      }
      await refreshConnections(workspaceId);
      if (connectionId) {
        const nextOrders = await listBrokerOrders(workspaceId, connectionId);
        setOrders(nextOrders);
      }
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("create");
    setActionError(null);
    setMessage(null);
    try {
      const credentials: Record<string, string> = {};
      if (provider === "simulated" || provider === "coinbase") {
        credentials.starting_cash = startingCash;
      } else if (provider === "alpaca" || provider === "binance") {
        credentials.api_key = apiKey;
        credentials.api_secret = apiSecret;
      } else if (provider === "interactive_brokers") {
        credentials.account_id = ibAccountId;
        if (apiKey.trim()) credentials.token = apiKey;
      } else if (provider === "mt5_bridge") {
        if (apiKey.trim()) credentials.token = apiKey;
      }
      const created = await createBrokerConnection(workspaceId, {
        name: name.trim(),
        provider,
        mode,
        ...(baseUrl.trim() ? { base_url: baseUrl.trim() } : {}),
        credentials,
      });
      setMessage("Broker connection saved.");
      await refreshConnections(workspaceId);
      setConnectionId(created.id);
      setApiKey("");
      setApiSecret("");
      setIbAccountId("");
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleVerify() {
    if (!connectionId) return;
    setBusy("verify");
    setActionError(null);
    setMessage(null);
    try {
      await verifyBrokerConnection(workspaceId, connectionId);
      await refreshConnections(workspaceId);
      await refreshDetail(workspaceId, connectionId);
      setMessage("Broker connection verified.");
    } catch (error) {
      await refreshConnections(workspaceId).catch(() => undefined);
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleDisable() {
    if (!connectionId) return;
    setBusy("disable");
    setActionError(null);
    try {
      await disableBrokerConnection(workspaceId, connectionId);
      await refreshConnections(workspaceId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handlePlaceOrder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!connectionId || !symbol.trim()) return;
    setBusy("order");
    setActionError(null);
    setMessage(null);
    try {
      const order = await placeBrokerOrder(workspaceId, connectionId, {
        symbol: symbol.trim().toUpperCase(),
        side,
        order_type: orderType,
        quantity,
        ...(orderType === "limit" ? { limit_price: limitPrice } : {}),
      });
      setMessage(`Order ${order.status}.`);
      await refreshDetail(workspaceId, connectionId);
    } catch (error) {
      setActionError(errorMessage(error));
      await refreshDetail(workspaceId, connectionId).catch(() => undefined);
    } finally {
      setBusy(null);
    }
  }

  async function handleCancel(orderId: string) {
    if (!connectionId) return;
    setBusy(`cancel-${orderId}`);
    setActionError(null);
    try {
      await cancelBrokerOrder(workspaceId, connectionId, orderId);
      await refreshDetail(workspaceId, connectionId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveSymbolMap() {
    if (!connectionId) return;
    setBusy("symbol-map");
    setActionError(null);
    setMessage(null);
    try {
      const parsed = JSON.parse(symbolMapText || "{}") as Record<string, string>;
      await updateBrokerConnection(workspaceId, connectionId, {
        symbol_map: parsed,
      });
      await refreshConnections(workspaceId);
      setMessage("Symbol map saved.");
    } catch (error) {
      setActionError(
        error instanceof SyntaxError
          ? "Symbol map must be valid JSON."
          : errorMessage(error),
      );
    } finally {
      setBusy(null);
    }
  }

  async function handleLiveAction(action: "request" | "approve" | "reject") {
    if (!connectionId) return;
    setBusy(`live-${action}`);
    setActionError(null);
    setMessage(null);
    try {
      await brokerLiveApprovalAction(workspaceId, connectionId, action, {
        ...(action === "approve" ? { accept_risk: true } : {}),
      });
      await refreshConnections(workspaceId);
      setMessage(
        action === "approve"
          ? "Live trading approved."
          : action === "reject"
            ? "Live trading rejected."
            : "Live approval requested.",
      );
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSyncOrders() {
    if (!connectionId) return;
    setBusy("sync-orders");
    setActionError(null);
    setMessage(null);
    try {
      const result = await syncBrokerOrders(workspaceId, connectionId);
      setOrders(await listBrokerOrders(workspaceId, connectionId));
      setMessage(
        `Order sync checked ${result.checked} open order(s) and updated ${result.updated}.` +
          (result.errors > 0 ? ` ${result.errors} failed.` : ""),
      );
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleReconcile(autoFix: boolean = false) {
    if (!connectionId) return;
    setBusy("reconcile");
    setActionError(null);
    setMessage(null);
    try {
      const report = await runBrokerReconciliation(workspaceId, connectionId, autoFix);
      setReconciliations((current) => [report, ...current].slice(0, 20));
      const nextIncidents = await listBrokerIncidents(workspaceId, connectionId);
      setIncidents(nextIncidents);
      setMessage(`Reconciliation finished: ${report.status}.`);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleIncidentAction(
    incidentId: string,
    action: "acknowledge" | "resolve",
  ) {
    setBusy(`incident-${incidentId}`);
    setActionError(null);
    try {
      const updated = await brokerIncidentAction(workspaceId, incidentId, action);
      setIncidents((current) =>
        current.map((item) => (item.id === incidentId ? updated : item)),
      );
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  useEffect(() => {
    if (!user || !workspaceId || !connectionId) {
      setReadiness(null);
      return;
    }
    let active = true;
    getBrokerReadiness(workspaceId, connectionId, versionId || undefined)
      .then((result) => {
        if (active) setReadiness(result);
      })
      .catch(() => {
        if (active) setReadiness(null);
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, connectionId, versionId]);

  async function handleCreateLink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!connectionId || !versionId || !linkInstrumentId) return;
    setBusy("link");
    setActionError(null);
    setMessage(null);
    try {
      await createBrokerStrategyLink(workspaceId, connectionId, {
        strategy_version_id: versionId,
        instrument_id: linkInstrumentId,
        timeframe: linkTimeframe,
        quantity: linkQuantity,
      });
      setMessage("Strategy linked to this broker account.");
      await refreshDetail(workspaceId, connectionId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleToggleLink(link: BrokerStrategyLink) {
    if (!connectionId) return;
    setBusy(`link-${link.id}`);
    setActionError(null);
    try {
      await updateBrokerStrategyLink(workspaceId, connectionId, link.id, {
        is_active: !link.is_active,
      });
      await refreshDetail(workspaceId, connectionId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleDeleteLink(linkId: string) {
    if (!connectionId) return;
    setBusy(`delete-link-${linkId}`);
    setActionError(null);
    try {
      await deleteBrokerStrategyLink(workspaceId, connectionId, linkId);
      await refreshDetail(workspaceId, connectionId);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  function openExtra(section: string | null = null) {
    setExtraSectionHint(section);
    setExtraOpen(true);
  }

  const notActive = (
    <section className="card">
      <p className="muted">
        Turn this connection on first (Extra options → Manage connections).
      </p>
    </section>
  );

  function renderExtraSection(sectionId: string) {
    switch (sectionId) {
      case "kill":
        return (
          <section className="card">
            <h2>Live trading kill switch</h2>
            <p className="muted">
              Pause live broker trading for this workspace. Pausing also
              cancels all open broker orders. Paper accounts keep working.
            </p>
            {killSwitch?.paused ? (
              <p role="status">
                Live trading is paused
                {killSwitch.paused_by_email
                  ? ` by ${killSwitch.paused_by_email}`
                  : ""}
                {killSwitch.reason ? `: ${killSwitch.reason}` : "."}{" "}
                Open orders: {killSwitch.open_order_count}.
              </p>
            ) : (
              <p className="muted">Live trading is not paused for this workspace.</p>
            )}
            {!killSwitch?.paused ? (
              <div className="field">
                <label htmlFor="kill-switch-reason">Reason (optional)</label>
                <input
                  id="kill-switch-reason"
                  value={pauseReason}
                  onChange={(event) => setPauseReason(event.target.value)}
                  maxLength={300}
                />
              </div>
            ) : null}
            <button
              type="button"
              className={killSwitch?.paused ? "secondary" : undefined}
              disabled={busy === "kill-switch"}
              onClick={() =>
                handleKillSwitch(killSwitch?.paused ? "resume" : "pause")
              }
            >
              {busy === "kill-switch"
                ? "Working…"
                : killSwitch?.paused
                  ? "Resume live trading"
                  : "Pause live trading and cancel open orders"}
            </button>
          </section>
        );
      case "add":
        return (
          <section className="card">
            <h2>Add broker connection</h2>
            <form onSubmit={handleCreateConnection}>
              <div className="grid">
                <div className="field">
                  <label htmlFor="broker-name">Name</label>
                  <input
                    id="broker-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="broker-provider">Provider</label>
                  <select
                    id="broker-provider"
                    value={provider}
                    onChange={(event) => setProvider(event.target.value)}
                  >
                    <option value="simulated">Simulated (local)</option>
                    <option value="coinbase">Coinbase (paper)</option>
                    <option value="alpaca">Alpaca</option>
                    <option value="binance">Binance Spot</option>
                    <option value="interactive_brokers">
                      Interactive Brokers
                    </option>
                    <option value="mt5_bridge">MT5 bridge</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="broker-mode">Mode</label>
                  <select
                    id="broker-mode"
                    value={mode}
                    onChange={(event) => setMode(event.target.value)}
                  >
                    <option value="paper">Paper</option>
                    <option value="live">Live</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="broker-base-url">
                    Base URL (optional)
                  </label>
                  <input
                    id="broker-base-url"
                    value={baseUrl}
                    onChange={(event) => setBaseUrl(event.target.value)}
                    placeholder="Provider default"
                  />
                </div>
                {provider === "simulated" ? (
                  <div className="field">
                    <label htmlFor="broker-cash">Starting cash</label>
                    <input
                      id="broker-cash"
                      value={startingCash}
                      onChange={(event) =>
                        setStartingCash(event.target.value)
                      }
                    />
                  </div>
                ) : provider === "alpaca" || provider === "binance" ? (
                  <>
                    <div className="field">
                      <label htmlFor="broker-key">
                        {provider === "binance" ? "Binance" : "Alpaca"} API key
                      </label>
                      <input
                        id="broker-key"
                        value={apiKey}
                        onChange={(event) => setApiKey(event.target.value)}
                        autoComplete="off"
                        required
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="broker-secret">
                        API secret (trade-only key, no withdrawals)
                      </label>
                      <input
                        id="broker-secret"
                        type="password"
                        value={apiSecret}
                        onChange={(event) =>
                          setApiSecret(event.target.value)
                        }
                        autoComplete="off"
                        required
                      />
                    </div>
                  </>
                ) : provider === "interactive_brokers" ? (
                  <>
                    <div className="field">
                      <label htmlFor="broker-account-id">
                        Interactive Brokers account id
                      </label>
                      <input
                        id="broker-account-id"
                        value={ibAccountId}
                        onChange={(event) =>
                          setIbAccountId(event.target.value)
                        }
                        autoComplete="off"
                        required
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="broker-token">
                        Gateway token (optional)
                      </label>
                      <input
                        id="broker-token"
                        type="password"
                        value={apiKey}
                        onChange={(event) => setApiKey(event.target.value)}
                        autoComplete="off"
                      />
                    </div>
                  </>
                ) : (
                  <div className="field">
                    <label htmlFor="broker-token">Bridge token</label>
                    <input
                      id="broker-token"
                      type="password"
                      value={apiKey}
                      onChange={(event) => setApiKey(event.target.value)}
                      autoComplete="off"
                    />
                  </div>
                )}
              </div>
              <button type="submit" disabled={busy === "create"}>
                {busy === "create" ? "Saving…" : "Add connection"}
              </button>
            </form>
          </section>
        );
      case "connections":
        return (
          <section className="card">
            <h2>Broker connections</h2>
            {connections.length === 0 ? (
              <p className="muted">No broker connections yet.</p>
            ) : (
              <>
                <div className="row">
                  <div className="field grow">
                    <label htmlFor="broker-connection">Connection</label>
                    <select
                      id="broker-connection"
                      value={connectionId}
                      onChange={(event) =>
                        setConnectionId(event.target.value)
                      }
                    >
                      {connections.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name} — {item.provider} ({item.mode}) —{" "}
                          {item.is_active ? item.status : "disabled"}
                        </option>
                      ))}
                    </select>
                  </div>
                  {selected?.is_active ? (
                    <>
                      <button
                        type="button"
                        onClick={handleVerify}
                        disabled={busy === "verify"}
                      >
                        {busy === "verify" ? "Checking…" : "Verify"}
                      </button>{" "}
                      <button
                        type="button"
                        className="secondary"
                        onClick={handleDisable}
                        disabled={busy === "disable"}
                      >
                        Disable
                      </button>
                    </>
                  ) : null}
                </div>
                {selected?.last_error ? (
                  <p className="error" role="alert">
                    {selected.last_error}
                  </p>
                ) : null}
                {selected?.is_active && selected.mode === "live" ? (
                  <div className="row">
                    <p className="muted grow">
                      Live approval: {selected.live_approval_status}
                      {selected.live_approved_by_email
                        ? ` (by ${selected.live_approved_by_email})`
                        : ""}
                      . A second workspace member must approve live mode.
                    </p>
                    {selected.live_approval_status === "pending" ? (
                      <>
                        <button
                          type="button"
                          onClick={() => handleLiveAction("approve")}
                          disabled={busy === "live-approve"}
                        >
                          Approve live
                        </button>{" "}
                        <button
                          type="button"
                          className="secondary"
                          onClick={() => handleLiveAction("reject")}
                          disabled={busy === "live-reject"}
                        >
                          Reject
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => handleLiveAction("request")}
                        disabled={busy === "live-request"}
                      >
                        Request approval
                      </button>
                    )}
                  </div>
                ) : null}
              </>
            )}
          </section>
        );
      case "account":
        if (!selected?.is_active) return notActive;
        return (
          <section className="card">
            <h2>Account</h2>
            {snapshot ? (
              <>
                <div className="metrics">
                  <div className="metric">
                    <span className="muted">Equity</span>
                    <strong>{snapshot.account.equity}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Cash</span>
                    <strong>{snapshot.account.cash}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Buying power</span>
                    <strong>{snapshot.account.buying_power}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Status</span>
                    <strong>{snapshot.account.status}</strong>
                  </div>
                </div>
                <h3>Positions</h3>
                {snapshot.positions.length === 0 ? (
                  <p className="muted">No open positions.</p>
                ) : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Symbol</th>
                          <th>Qty</th>
                          <th>Avg price</th>
                          <th>Market value</th>
                          <th>Unrealized P/L</th>
                        </tr>
                      </thead>
                      <tbody>
                        {snapshot.positions.map((position) => (
                          <tr key={position.symbol}>
                            <td>{position.symbol}</td>
                            <td>{position.qty}</td>
                            <td>{position.avg_entry_price}</td>
                            <td>{position.market_value}</td>
                            <td>{position.unrealized_pl}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            ) : (
              <p className="muted">Loading account…</p>
            )}
          </section>
        );
      case "symbols":
        if (!selected?.is_active) return notActive;
        return (
          <section className="card">
            <h2>Symbol mapping</h2>
            <p className="muted">
              Map workspace symbols to broker symbols as a JSON object,
              for example AAPL to AAPL.US. Orders use the mapped symbol
              at the broker.
            </p>
            <div className="row">
              <div className="field grow">
                <label htmlFor="broker-symbol-map">Symbol map</label>
                <input
                  id="broker-symbol-map"
                  value={symbolMapText}
                  onChange={(event) =>
                    setSymbolMapText(event.target.value)
                  }
                />
              </div>
              <button
                type="button"
                onClick={handleSaveSymbolMap}
                disabled={busy === "symbol-map"}
              >
                {busy === "symbol-map" ? "Saving…" : "Save map"}
              </button>
            </div>
          </section>
        );
      case "recon":
        if (!selected?.is_active) return notActive;
        return (
          <section className="card">
            <h2>Reconciliation and incidents</h2>
            <p className="muted">
              Reconciliation compares local broker orders with the
              broker account and opens an incident when a quantity
              differs. The server also runs checks and reconciliation
              on a schedule.
            </p>
            <button
              type="button"
              onClick={() => handleReconcile()}
              disabled={busy === "reconcile"}
            >
              {busy === "reconcile"
                ? "Running…"
                : "Run reconciliation now"}
            </button>
            <button
              type="button"
              onClick={() => handleReconcile(true)}
              disabled={busy === "reconcile"}
            >
              {busy === "reconcile"
                ? "Running…"
                : "Run reconciliation and auto-fix"}
            </button>
            <h3>Recent reports</h3>
            {reconciliations.length === 0 ? (
              <p className="muted">No reconciliation reports yet.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Status</th>
                      <th>Mismatches</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reconciliations.map((report) => (
                      <tr key={report.id}>
                        <td>{report.created_at}</td>
                        <td>
                          {report.status}
                          {report.error ? ` — ${report.error}` : ""}
                        </td>
                        <td>{report.mismatch_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <h3>Incidents</h3>
            {incidents.length === 0 ? (
              <p className="muted">No incidents for this connection.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Kind</th>
                      <th>Summary</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {incidents.map((incident) => (
                      <tr key={incident.id}>
                        <td>{incident.kind}</td>
                        <td>{incident.summary}</td>
                        <td>{incident.status}</td>
                        <td>
                          {incident.status === "open" ? (
                            <button
                              type="button"
                              className="secondary"
                              disabled={
                                busy === `incident-${incident.id}`
                              }
                              onClick={() =>
                                handleIncidentAction(
                                  incident.id,
                                  "acknowledge",
                                )
                              }
                            >
                              Acknowledge
                            </button>
                          ) : null}{" "}
                          {incident.status !== "resolved" ? (
                            <button
                              type="button"
                              className="secondary"
                              disabled={
                                busy === `incident-${incident.id}`
                              }
                              onClick={() =>
                                handleIncidentAction(
                                  incident.id,
                                  "resolve",
                                )
                              }
                            >
                              Resolve
                            </button>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      case "links":
        if (!selected?.is_active) return notActive;
        return (
          <section className="card">
            <h2>Automatic strategies</h2>
            <p className="muted">
              A link runs its strategy on each new candle and sends the
              target position to this broker account as a market order.
              New links start from the latest stored candle. Live links
              need the server live-trading flag.
            </p>
            <form onSubmit={handleCreateLink}>
              <div className="grid">
                <div className="field">
                  <label htmlFor="broker-link-strategy">Strategy</label>
                  <select
                    id="broker-link-strategy"
                    value={strategyId}
                    onChange={(event) =>
                      setStrategyId(event.target.value)
                    }
                  >
                    {strategies.length === 0 ? (
                      <option value="">No strategies</option>
                    ) : null}
                    {strategies.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="broker-link-version">Version</label>
                  <select
                    id="broker-link-version"
                    value={versionId}
                    onChange={(event) =>
                      setVersionId(event.target.value)
                    }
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
                  <label htmlFor="broker-link-instrument">
                    Instrument
                  </label>
                  <select
                    id="broker-link-instrument"
                    value={linkInstrumentId}
                    onChange={(event) =>
                      setLinkInstrumentId(event.target.value)
                    }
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
                  <label htmlFor="broker-link-timeframe">
                    Timeframe
                  </label>
                  <select
                    id="broker-link-timeframe"
                    value={linkTimeframe}
                    onChange={(event) =>
                      setLinkTimeframe(event.target.value)
                    }
                  >
                    {TIMEFRAMES.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="broker-link-quantity">Quantity</label>
                  <input
                    id="broker-link-quantity"
                    value={linkQuantity}
                    onChange={(event) =>
                      setLinkQuantity(event.target.value)
                    }
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={
                  busy === "link" ||
                  !versionId ||
                  !linkInstrumentId
                }
              >
                {busy === "link" ? "Linking…" : "Link strategy"}
              </button>
            </form>
            <h3>Active links</h3>
            {links.length === 0 ? (
              <p className="muted">
                No automatic strategies linked to this account.
              </p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Strategy</th>
                      <th>Symbol</th>
                      <th>Timeframe</th>
                      <th>Qty</th>
                      <th>Last signal</th>
                      <th>Last candle</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {links.map((link) => (
                      <tr key={link.id}>
                        <td>{link.strategy_name}</td>
                        <td>{link.symbol}</td>
                        <td>{link.timeframe}</td>
                        <td>{link.quantity}</td>
                        <td>
                          {link.last_signal === null
                            ? "—"
                            : link.last_signal}
                        </td>
                        <td>{link.last_candle_at ?? "—"}</td>
                        <td>
                          {link.is_active ? "active" : "paused"}
                          {link.last_error
                            ? ` — ${link.last_error}`
                            : ""}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === `link-${link.id}`}
                            onClick={() => handleToggleLink(link)}
                          >
                            {link.is_active ? "Pause" : "Resume"}
                          </button>{" "}
                          <button
                            type="button"
                            className="secondary"
                            disabled={
                              busy === `delete-link-${link.id}`
                            }
                            onClick={() => handleDeleteLink(link.id)}
                          >
                            Remove
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      case "readiness":
        if (!selected?.is_active) return notActive;
        return (
          <section className="card">
            {readiness ? (
              <>
                <h2>Live readiness</h2>
                <p className="muted">
                  {readiness.ready
                    ? "All live readiness checks passed."
                    : "Some live readiness checks are not met yet. A live link cannot start until all checks pass."}
                </p>
                <ul>
                  {readiness.checks.map((check) => (
                    <li key={check.key}>
                      <strong>{check.ok ? "Pass" : "Fail"}</strong>{" "}
                      {check.key}: {check.detail}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="muted">Loading live readiness…</p>
            )}
          </section>
        );
      default:
        return null;
    }
  }

  return (
    <Page>
      <AppHeader
        title="Brokers"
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
                  <label htmlFor="broker-workspace">Workspace</label>
                  <select
                    id="broker-workspace"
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
                <strong>Brokers</strong>
              )}
              {connections.length > 0 ? (
                <div className="terminal-workspace">
                  <label htmlFor="broker-connection">Connection</label>
                  <select
                    id="broker-connection"
                    value={connectionId}
                    onChange={(event) => setConnectionId(event.target.value)}
                  >
                    {connections.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} — {item.provider} ({item.mode}) —{" "}
                        {item.is_active ? item.status : "disabled"}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}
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
              {actionError ? (
                <p className="error" role="alert">
                  {actionError}
                </p>
              ) : null}
              {message ? (
                <p className="muted" role="status">
                  {message}
                </p>
              ) : null}

              {connections.length === 0 ? (
                <section className="card">
                  <h2>Connect a broker</h2>
                  <p className="lead muted">
                    A broker connection lets you follow your account, place
                    orders and run automatic strategies. Start with a simulated
                    paper account — no real money is involved.
                  </p>
                  <button type="button" onClick={() => openExtra("add")}>
                    Add broker connection
                  </button>
                </section>
              ) : !selected?.is_active ? (
                <section className="card">
                  <h2>Connection is off</h2>
                  <p className="lead muted">
                    This connection is disabled or still being set up. Turn it
                    back on or check its details to see the account and orders.
                  </p>
                  {selected?.last_error ? (
                    <p className="error" role="alert">
                      {selected.last_error}
                    </p>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => openExtra("connections")}
                  >
                    Manage connections
                  </button>
                </section>
              ) : (
                <>
                  {selected.last_error ? (
                    <p className="error" role="alert">
                      {selected.last_error}
                    </p>
                  ) : null}
                  {killSwitch?.paused ? (
                    <p className="notice" role="status">
                      Live broker trading is paused for this workspace. Paper
                      accounts keep working.
                    </p>
                  ) : null}
          <section className="card">
            <h2>Account</h2>
            {snapshot ? (
              <>
                <div className="metrics">
                  <div className="metric">
                    <span className="muted">Equity</span>
                    <strong>{snapshot.account.equity}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Cash</span>
                    <strong>{snapshot.account.cash}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Buying power</span>
                    <strong>{snapshot.account.buying_power}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Status</span>
                    <strong>{snapshot.account.status}</strong>
                  </div>
                </div>
                <h3>Positions</h3>
                {snapshot.positions.length === 0 ? (
                  <p className="muted">No open positions.</p>
                ) : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Symbol</th>
                          <th>Qty</th>
                          <th>Avg price</th>
                          <th>Market value</th>
                          <th>Unrealized P/L</th>
                        </tr>
                      </thead>
                      <tbody>
                        {snapshot.positions.map((position) => (
                          <tr key={position.symbol}>
                            <td>{position.symbol}</td>
                            <td>{position.qty}</td>
                            <td>{position.avg_entry_price}</td>
                            <td>{position.market_value}</td>
                            <td>{position.unrealized_pl}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            ) : (
              <p className="muted">Loading account…</p>
            )}
          </section>
          <section className="card">
            <h2>Order ticket</h2>
            <form onSubmit={handlePlaceOrder}>
              <div className="grid">
                <div className="field">
                  <label htmlFor="broker-symbol">Symbol</label>
                  <input
                    id="broker-symbol"
                    list="broker-symbol-options"
                    value={symbol}
                    onChange={(event) => setSymbol(event.target.value)}
                    required
                  />
                  <datalist id="broker-symbol-options">
                    {instruments.map((instrument) => (
                      <option
                        key={instrument.id}
                        value={instrument.symbol}
                      />
                    ))}
                  </datalist>
                </div>
                <div className="field">
                  <label htmlFor="broker-side">Side</label>
                  <select
                    id="broker-side"
                    value={side}
                    onChange={(event) => setSide(event.target.value)}
                  >
                    <option value="buy">Buy</option>
                    <option value="sell">Sell</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="broker-order-type">Type</label>
                  <select
                    id="broker-order-type"
                    value={orderType}
                    onChange={(event) =>
                      setOrderType(event.target.value)
                    }
                  >
                    <option value="market">Market</option>
                    <option value="limit">Limit</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="broker-quantity">Quantity</label>
                  <input
                    id="broker-quantity"
                    value={quantity}
                    onChange={(event) =>
                      setQuantity(event.target.value)
                    }
                    required
                  />
                </div>
                {orderType === "limit" ? (
                  <div className="field">
                    <label htmlFor="broker-limit">Limit price</label>
                    <input
                      id="broker-limit"
                      value={limitPrice}
                      onChange={(event) =>
                        setLimitPrice(event.target.value)
                      }
                      required
                    />
                  </div>
                ) : null}
              </div>
              <button type="submit" disabled={busy === "order"}>
                {busy === "order" ? "Sending…" : "Send order"}
              </button>
            </form>
          </section>
          <section className="card">
            <h2>Orders</h2>
            <p className="muted">
              Order sync checks open orders at the broker and stores
              fills and cancels. The server also syncs every minute.
            </p>
            <button
              type="button"
              className="secondary"
              onClick={handleSyncOrders}
              disabled={busy === "sync-orders"}
            >
              {busy === "sync-orders" ? "Syncing…" : "Sync open orders"}
            </button>
            {orders.length === 0 ? (
              <p className="muted">No broker orders yet.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Side</th>
                      <th>Type</th>
                      <th>Qty</th>
                      <th>Filled</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((order) => (
                      <tr key={order.id}>
                        <td>{order.symbol}</td>
                        <td>{order.side}</td>
                        <td>{order.order_type}</td>
                        <td>{order.quantity}</td>
                        <td>
                          {order.filled_quantity}
                          {order.filled_price
                            ? ` @ ${order.filled_price}`
                            : ""}
                        </td>
                        <td>
                          {order.status}
                          {order.error ? ` — ${order.error}` : ""}
                        </td>
                        <td>
                          {order.status === "submitted" ? (
                            <button
                              type="button"
                              className="secondary"
                              disabled={busy === `cancel-${order.id}`}
                              onClick={() => handleCancel(order.id)}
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
                </>
              )}
            </>
          ) : null}

          <ExtraOptions
            open={extraOpen}
            onClose={() => setExtraOpen(false)}
            sections={EXTRA_SECTIONS}
            renderSection={renderExtraSection}
            initialSection={extraSectionHint}
            subtitle="Connections, kill switch, symbol mapping and automatic strategies. Search to jump straight to one."
            emptyHint={'Try "kill switch", "connection", "symbol" or "links".'}
          />
        </>
      )}
    </Page>
  );
}
