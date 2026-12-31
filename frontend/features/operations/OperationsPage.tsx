"use client";

import Page from "@/components/Page";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";

import AppHeader from "@/components/AppHeader";
import ExtraOptions from "@/components/ExtraOptions";
import type { ExtraOptionSection } from "@/components/ExtraOptions";
import AccountSecurity from "@/features/accounts/AccountSecurity";
import AdvancedOperations from "./AdvancedOperations";
import SignInCard from "@/components/SignInCard";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";
import { listWorkspaces } from "@/features/strategies/api";
import type { Workspace } from "@/features/strategies/types";

import type { AuditFilters } from "./api";
import {
  getMarketQuality,
  getNotificationSettings,
  getRunnerHealth,
  getWorkspaceUsage,
  getSystemHealth,
  updateWorkspaceUsage,
  listAlertDeliveries,
  listAlerts,
  listAuditEvents,
  resolveAlert,
  sendTestAlert,
  updateNotificationSettings,
} from "./api";
import type {
  AlertDelivery,
  AlertStatusFilter,
  AuditEvent,
  MarketQuality,
  NotificationSettings,
  RunnerHealth,
  WorkspaceUsage,
  SystemHealth,
  Severity,
  WorkspaceAlert,
} from "./types";

function kindLabel(kind: string): string {
  if (kind === "risk_limit") return "Risk limit";
  if (kind === "link_failure") return "Link failure";
  if (kind === "data_quality") return "Data quality";
  if (kind === "safety_pause") return "Safety pause";
  if (kind === "execution_anomaly") return "Execution anomaly";
  if (kind === "test") return "Test alert";
  return kind;
}

type UsageWarning = { level: "warning" | "critical"; text: string };

function usageWarnings(usage: WorkspaceUsage): UsageWarning[] {
  const items: UsageWarning[] = [];
  const check = (label: string, used: number, limit: number | null) => {
    if (!limit || limit <= 0) return;
    const ratio = used / limit;
    if (ratio >= 1) {
      items.push({
        level: "critical",
        text: `${label} usage has reached its limit (${used} of ${limit}).`,
      });
    } else if (ratio >= USAGE_WARNING_THRESHOLD) {
      items.push({
        level: "warning",
        text: `${label} usage is near its limit (${used} of ${limit}, ${Math.round(
          ratio * 100,
        )}%).`,
      });
    }
  };
  check("Backtests", usage.backtests_used, usage.backtests_limit);
  check("Paper orders", usage.paper_orders_used, usage.paper_orders_limit);
  check("API requests", usage.api_requests_used, usage.api_requests_limit);
  return items;
}

const USAGE_WARNING_THRESHOLD = 0.8;

const SEVERITIES: Severity[] = ["info", "warning", "critical"];

function severityLabel(value: string): string {
  if (value === "info") return "Info";
  if (value === "warning") return "Warning";
  if (value === "critical") return "Critical";
  return value;
}

const EXTRA_SECTIONS: ExtraOptionSection[] = [
  {
    id: "account-security",
    title: "Account security",
    summary: "Two-factor login, password and active sessions",
    keywords:
      "account security two-factor 2fa totp password sessions recovery sign in",
  },
  {
    id: "alert-settings",
    title: "Alert settings",
    summary: "Where alerts go, quiet hours and which severities reach each channel",
    keywords:
      "alert settings notifications email webhook quiet hours severity test alert",
  },
  {
    id: "alert-deliveries",
    title: "Alert deliveries",
    summary: "Delivery history and retries for each alert",
    keywords: "alert deliveries history failed retrying sent deferred filter",
  },
  {
    id: "runner-health",
    title: "Runner health",
    summary: "Whether the scheduled job runner is running",
    keywords: "runner health worker scheduled job heartbeat runs",
  },
  {
    id: "market-quality",
    title: "Market data quality",
    summary: "Data gaps and staleness per market",
    keywords: "market data quality stale gaps crypto equities candles",
  },
  {
    id: "audit",
    title: "Audit log",
    summary: "Workspace events with filters",
    keywords: "audit log events history filter action actor target date",
  },
  {
    id: "usage",
    title: "Usage and quotas",
    summary: "Backtests, paper orders and API request limits",
    keywords: "usage quotas limits backtests paper orders api requests",
  },
  {
    id: "service-health",
    title: "Service health",
    summary: "Overall service status, queue and dependencies",
    keywords: "service health status queue worker redis database dependencies",
  },
  {
    id: "alert-actions",
    title: "Alert actions",
    summary: "Mark alerts read, snooze or assign them to a teammate",
    keywords: "alert actions mark read snooze assign",
  },
  {
    id: "incidents",
    title: "Market data incidents",
    summary: "Close or mute data quality incidents",
    keywords: "market data incidents mute resolve close",
  },
  {
    id: "members",
    title: "Members",
    summary: "Invite people, change roles or remove members",
    keywords: "members invite team roles pending invitations resend revoke",
  },
  {
    id: "sso",
    title: "Single sign-on",
    summary: "Google, Microsoft or OpenID Connect login for your team",
    keywords:
      "single sign-on sso google microsoft openid connect oauth client secret tenant issuer domain",
  },
  {
    id: "api-tokens",
    title: "API tokens",
    summary: "Bearer tokens for scripts and integrations",
    keywords: "api tokens bearer create revoke expiry scope",
  },
  {
    id: "scheduled-reports",
    title: "Scheduled reports",
    summary: "Email performance and trade exports on a schedule",
    keywords: "scheduled reports email export performance trades recipients frequency",
  },
];

export default function OperationsPage() {
  const session = useSession();
  const { user, checking } = session;
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [alerts, setAlerts] = useState<WorkspaceAlert[]>([]);
  const groupedAlerts = useMemo(() => {
    const groups = new Map<string, WorkspaceAlert & { count: number }>();
    const sorted = [...alerts].sort(
      (a, b) =>
        new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
    );
    for (const alert of sorted) {
      const key = `${alert.kind}|${alert.source_type}|${alert.source_id}|${alert.is_resolved}`;
      const existing = groups.get(key);
      if (existing) {
        existing.count += 1;
      } else {
        groups.set(key, { ...alert, count: 1 });
      }
    }
    return Array.from(groups.values());
  }, [alerts]);
  const knownAlertIds = useRef<Set<string>>(new Set());
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [alertFilter, setAlertFilter] = useState<AlertStatusFilter>("open");
  const [deliveries, setDeliveries] = useState<AlertDelivery[]>([]);
  const [deliveryFilter, setDeliveryFilter] = useState("attention");
  const [auditDraft, setAuditDraft] = useState({
    action: "",
    q: "",
    actor: "",
    targetType: "",
    start: "",
    end: "",
  });
  const [auditQuery, setAuditQuery] = useState<AuditFilters>({});
  const [runnerHealth, setRunnerHealth] = useState<RunnerHealth | null>(null);
  const [marketQuality, setMarketQuality] = useState<MarketQuality | null>(
    null,
  );
  const [settings, setSettings] = useState<NotificationSettings | null>(null);
  const [usage, setUsage] = useState<WorkspaceUsage | null>(null);
  const [systemHealth, setSystemHealth] = useState<SystemHealth | null>(null);
  const [usageLimits, setUsageLimits] = useState({
    backtests_limit: "",
    paper_orders_limit: "",
    api_requests_limit: "",
  });
  const [emailEnabled, setEmailEnabled] = useState(true);
  const [webhookUrl, setWebhookUrl] = useState("");
  const [quietStart, setQuietStart] = useState("");
  const [quietEnd, setQuietEnd] = useState("");
  const [emailSeverity, setEmailSeverity] = useState<Severity>("info");
  const [webhookSeverity, setWebhookSeverity] = useState<Severity>("info");
  const [settingsMessage, setSettingsMessage] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [extraOpen, setExtraOpen] = useState(false);
  const [extraSectionHint, setExtraSectionHint] = useState<string | null>(
    null,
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
    getMarketQuality()
      .then((quality) => {
        if (active) setMarketQuality(quality);
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => {
    knownAlertIds.current = new Set();
    setAlerts([]);
    setEvents([]);
    setDeliveries([]);
    setRunnerHealth(null);
    setSettings(null);
    setUsage(null);
    setSystemHealth(null);
    if (!user || !workspaceId) return;
    let active = true;
    setLoadError(null);
    Promise.all([
      listAlerts(workspaceId, alertFilter),
      listAuditEvents(workspaceId, auditQuery),
      listAlertDeliveries(workspaceId, deliveryFilter),
      getRunnerHealth(workspaceId),
      getNotificationSettings(workspaceId),
      getWorkspaceUsage(workspaceId),
      getSystemHealth(workspaceId),
    ])
      .then(([alertList, eventList, deliveryList, health, notification, usageData, systemHealthData]) => {
        if (!active) return;
        const newAlerts = alertList.filter(
          (alert) => !knownAlertIds.current.has(alert.id),
        );

        knownAlertIds.current = new Set(alertList.map((alert) => alert.id));
        setAlerts(alertList);
        setEvents(eventList);
        setDeliveries(deliveryList);
        setRunnerHealth(health);
        setSettings(notification);
        setUsage(usageData);
        setSystemHealth(systemHealthData);
        setUsageLimits({
          backtests_limit:
            usageData.backtests_limit === null ? "" : String(usageData.backtests_limit),
          paper_orders_limit:
            usageData.paper_orders_limit === null ? "" : String(usageData.paper_orders_limit),
          api_requests_limit:
            usageData.api_requests_limit === null ? "" : String(usageData.api_requests_limit),
        });
        setEmailEnabled(notification.email_enabled);
        setWebhookUrl(notification.webhook_url);
        setQuietStart(notification.quiet_hours_start ?? "");
        setQuietEnd(notification.quiet_hours_end ?? "");
        setEmailSeverity(notification.email_min_severity);
        setWebhookSeverity(notification.webhook_min_severity);
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, alertFilter, deliveryFilter, auditQuery]);

  async function refreshDeliveriesAndEvents() {
    if (!workspaceId) return;
    const [deliveryList, eventList] = await Promise.all([
      listAlertDeliveries(workspaceId, deliveryFilter),
      listAuditEvents(workspaceId, auditQuery),
    ]);
    setDeliveries(deliveryList);
    setEvents(eventList);
  }

  async function handleResolve(alertId: string) {
    if (!workspaceId) return;
    setBusy(alertId);
    setActionError(null);
    try {
      await resolveAlert(workspaceId, alertId);
      const [alertList] = await Promise.all([
        listAlerts(workspaceId, alertFilter),
        refreshDeliveriesAndEvents(),
      ]);
      setAlerts(alertList);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveSettings(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId) return;
    setBusy("settings");
    setActionError(null);
    setSettingsMessage(null);
    try {
      const updated = await updateNotificationSettings(workspaceId, {
        email_enabled: emailEnabled,
        webhook_url: webhookUrl.trim(),
        quiet_hours_start: quietStart || null,
        quiet_hours_end: quietEnd || null,
        email_min_severity: emailSeverity,
        webhook_min_severity: webhookSeverity,
      });
      setSettings(updated);
      setQuietStart(updated.quiet_hours_start ?? "");
      setQuietEnd(updated.quiet_hours_end ?? "");
      setSettingsMessage("Alert settings saved.");
      await refreshDeliveriesAndEvents();
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveUsage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId) return;
    setBusy("usage");
    setActionError(null);
    try {
      const updated = await updateWorkspaceUsage(workspaceId, {
        backtests_limit: usageLimits.backtests_limit ? Number(usageLimits.backtests_limit) : null,
        paper_orders_limit: usageLimits.paper_orders_limit ? Number(usageLimits.paper_orders_limit) : null,
        api_requests_limit: usageLimits.api_requests_limit ? Number(usageLimits.api_requests_limit) : null,
      });
      setUsage(updated);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleTestSend() {
    if (!workspaceId) return;
    setBusy("test");
    setActionError(null);
    setSettingsMessage(null);
    try {
      await sendTestAlert(workspaceId);
      setSettingsMessage("Test alert sent.");
      await refreshDeliveriesAndEvents();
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

  const workspaceRole =
    workspaces.find((item) => item.id === workspaceId)?.role ?? "";

  function renderExtraSection(sectionId: string) {
    if (sectionId === "account-security") {
      return <AccountSecurity enabled={Boolean(user?.two_factor_enabled)} />;
    }
    if (!workspaceId) {
      return (
        <section className="card">
          <p className="muted">Pick a workspace first.</p>
        </section>
      );
    }
    switch (sectionId) {
      case "alert-settings":
        return (
          <section className="card">
            <h2>Alert settings</h2>
            <p className="muted">
              Email goes to workspace owners and admins. Quiet hours use UTC
              and defer info and warning alerts until the end time. Critical
              alerts still send. Severity routing filters each channel.
            </p>
            {settingsMessage ? (
              <p className="muted" role="status">
                {settingsMessage}
              </p>
            ) : null}
            <form onSubmit={handleSaveSettings}>
              <div className="grid">
                <div className="field">
                  <label htmlFor="notify-email">Email alerts enabled</label>
                  <input
                    id="notify-email"
                    type="checkbox"
                    checked={emailEnabled}
                    onChange={(event) =>
                      setEmailEnabled(event.target.checked)
                    }
                    style={{ width: 20, height: 20 }}
                  />
                </div>
                <div className="field grow">
                  <label htmlFor="notify-webhook">Webhook URL</label>
                  <input
                    id="notify-webhook"
                    value={webhookUrl}
                    onChange={(event) => setWebhookUrl(event.target.value)}
                    placeholder="https://hooks.example.test/aegis"
                  />
                </div>
                <div className="field">
                  <label htmlFor="notify-quiet-start">
                    Quiet hours start (UTC)
                  </label>
                  <input
                    id="notify-quiet-start"
                    type="time"
                    value={quietStart}
                    onChange={(event) => setQuietStart(event.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="notify-quiet-end">
                    Quiet hours end (UTC)
                  </label>
                  <input
                    id="notify-quiet-end"
                    type="time"
                    value={quietEnd}
                    onChange={(event) => setQuietEnd(event.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="notify-email-severity">
                    Email minimum severity
                  </label>
                  <select
                    id="notify-email-severity"
                    value={emailSeverity}
                    onChange={(event) =>
                      setEmailSeverity(event.target.value as Severity)
                    }
                  >
                    {SEVERITIES.map((item) => (
                      <option key={item} value={item}>
                        {severityLabel(item)}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="notify-webhook-severity">
                    Webhook minimum severity
                  </label>
                  <select
                    id="notify-webhook-severity"
                    value={webhookSeverity}
                    onChange={(event) =>
                      setWebhookSeverity(event.target.value as Severity)
                    }
                  >
                    {SEVERITIES.map((item) => (
                      <option key={item} value={item}>
                        {severityLabel(item)}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="row">
                <button type="submit" disabled={busy === "settings"}>
                  {busy === "settings" ? "Saving…" : "Save alert settings"}
                </button>{" "}
                <button
                  type="button"
                  className="secondary"
                  onClick={handleTestSend}
                  disabled={busy === "test"}
                >
                  {busy === "test" ? "Sending…" : "Send test alert"}
                </button>
              </div>
            </form>
            {settings ? (
              <p className="muted">
                Last updated {new Date(settings.updated_at).toLocaleString()}.
              </p>
            ) : null}
          </section>
        );
      case "alert-deliveries":
        return (
          <section className="card">
            <h2>Alert deliveries</h2>
            <div className="row">
              <div className="field">
                <label htmlFor="delivery-filter">Delivery filter</label>
                <select
                  id="delivery-filter"
                  value={deliveryFilter}
                  onChange={(event) => setDeliveryFilter(event.target.value)}
                >
                  <option value="attention">Failed, retrying or deferred</option>
                  <option value="failed">Failed</option>
                  <option value="retrying">Retrying</option>
                  <option value="deferred">Deferred</option>
                  <option value="sent">Sent</option>
                  <option value="all">All</option>
                </select>
              </div>
            </div>
            <p className="muted">
              Failed deliveries retry with backoff. Deferred deliveries wait
              for quiet hours to end.
            </p>
            {deliveries.length === 0 ? (
              <p className="muted">No alert deliveries match this filter.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Alert</th>
                      <th>Event</th>
                      <th>Channel</th>
                      <th>Recipient</th>
                      <th>Status</th>
                      <th>Attempts</th>
                      <th>Next attempt</th>
                      <th>Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {deliveries.map((delivery) => (
                      <tr key={delivery.id}>
                        <td>{new Date(delivery.created_at).toLocaleString()}</td>
                        <td>
                          {delivery.alert_summary} ({severityLabel(delivery.alert_severity)})
                        </td>
                        <td>{delivery.event}</td>
                        <td>{delivery.channel}</td>
                        <td>{delivery.recipient}</td>
                        <td>{delivery.status}</td>
                        <td>{delivery.attempt_count}</td>
                        <td>
                          {delivery.next_attempt_at
                            ? new Date(delivery.next_attempt_at).toLocaleString()
                            : "—"}
                        </td>
                        <td>{delivery.error || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      case "runner-health":
        return (
          <section className="card">
            <h2>Runner health</h2>
            {runnerHealth ? (
              <>
                <div className="metrics">
                  <div className="metric">
                    <span className="muted">Status</span>
                    <strong>{runnerHealth.status}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Mode</span>
                    <strong>
                      {runnerHealth.mode === "service"
                        ? "Runner service"
                        : runnerHealth.mode === "local"
                          ? "Desktop runner"
                          : "Direct Docker runner"}
                    </strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Service reachable</span>
                    <strong>
                      {runnerHealth.service_reachable === null
                        ? "Not used"
                        : runnerHealth.service_reachable
                          ? "Yes"
                          : "No"}
                    </strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Runs last 24h</span>
                    <strong>
                      {runnerHealth.last_24_hours.succeeded} ok,{" "}
                      {runnerHealth.last_24_hours.failed} failed
                    </strong>
                  </div>
                </div>
                <p className="muted">
                  Quotas: {runnerHealth.limits.max_concurrent_runs_per_workspace}{" "}
                  concurrent per workspace,{" "}
                  {runnerHealth.limits.max_runs_per_minute} per minute,{" "}
                  {runnerHealth.limits.max_concurrent_runs} total.
                </p>
                {runnerHealth.recent_runs.length === 0 ? (
                  <p className="muted">No sandbox runs yet.</p>
                ) : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Started</th>
                          <th>Status</th>
                          <th>Error</th>
                        </tr>
                      </thead>
                      <tbody>
                        {runnerHealth.recent_runs.slice(0, 5).map((run) => (
                          <tr key={run.id}>
                            <td>{new Date(run.started_at).toLocaleString()}</td>
                            <td>{run.status}</td>
                            <td>{run.error || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            ) : (
              <p className="muted">Loading runner health…</p>
            )}
          </section>
        );
      case "market-quality":
        return (
          <section className="card">
            <h2>Market data quality</h2>
            {marketQuality ? (
              <>
                <div className="metrics">
                  <div className="metric">
                    <span className="muted">Overall</span>
                    <strong>{marketQuality.status}</strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Checked</span>
                    <strong>
                      {new Date(marketQuality.checked_at).toLocaleString()}
                    </strong>
                  </div>
                </div>
                {marketQuality.markets.length === 0 ? (
                  <p className="muted">No active instruments yet.</p>
                ) : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Market</th>
                          <th>Status</th>
                          <th>Instruments</th>
                          <th>Warnings</th>
                        </tr>
                      </thead>
                      <tbody>
                        {marketQuality.markets.map((market) => (
                          <tr key={market.market}>
                            <td>{market.market}</td>
                            <td>{market.status}</td>
                            <td>
                              {market.instrument_count} total, {market.ok_count} ok,{" "}
                              {market.warning_count} warning,{" "}
                              {market.error_count} error
                            </td>
                            <td>
                              {market.instruments
                                .map((instrument) => {
                                  const detail = instrument.warnings[0];
                                  return detail
                                    ? `${instrument.symbol}: ${detail}`
                                    : `${instrument.symbol}: ${instrument.status}`;
                                })
                                .join(" | ")}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            ) : (
              <p className="muted">Loading market data quality…</p>
            )}
          </section>
        );
      case "audit":
        return (
          <section className="card">
            <h2>Audit log</h2>
            <p className="muted">
              Latest 100 workspace events, newest first. Filter by action,
              actor, target, date range or free text.
            </p>
            <form
              className="grid"
              onSubmit={(event) => {
                event.preventDefault();
                setAuditQuery({
                  action: auditDraft.action.trim() || undefined,
                  q: auditDraft.q.trim() || undefined,
                  actor: auditDraft.actor.trim() || undefined,
                  targetType: auditDraft.targetType.trim() || undefined,
                  start: auditDraft.start || undefined,
                  end: auditDraft.end || undefined,
                });
              }}
            >
              <div className="field">
                <label htmlFor="audit-action">Action</label>
                <input
                  id="audit-action"
                  value={auditDraft.action}
                  onChange={(event) =>
                    setAuditDraft((current) => ({
                      ...current,
                      action: event.target.value,
                    }))
                  }
                  placeholder="paper_order.filled"
                />
              </div>
              <div className="field grow">
                <label htmlFor="audit-search">Search</label>
                <input
                  id="audit-search"
                  value={auditDraft.q}
                  onChange={(event) =>
                    setAuditDraft((current) => ({
                      ...current,
                      q: event.target.value,
                    }))
                  }
                  placeholder="text in action, actor, target or metadata"
                />
              </div>
              <div className="field">
                <label htmlFor="audit-actor">Actor</label>
                <input
                  id="audit-actor"
                  value={auditDraft.actor}
                  onChange={(event) =>
                    setAuditDraft((current) => ({
                      ...current,
                      actor: event.target.value,
                    }))
                  }
                  placeholder="email"
                />
              </div>
              <div className="field">
                <label htmlFor="audit-target">Target type</label>
                <input
                  id="audit-target"
                  value={auditDraft.targetType}
                  onChange={(event) =>
                    setAuditDraft((current) => ({
                      ...current,
                      targetType: event.target.value,
                    }))
                  }
                  placeholder="paper_order"
                />
              </div>
              <div className="field">
                <label htmlFor="audit-start">From</label>
                <input
                  id="audit-start"
                  type="date"
                  value={auditDraft.start}
                  onChange={(event) =>
                    setAuditDraft((current) => ({
                      ...current,
                      start: event.target.value,
                    }))
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="audit-end">To</label>
                <input
                  id="audit-end"
                  type="date"
                  value={auditDraft.end}
                  onChange={(event) =>
                    setAuditDraft((current) => ({
                      ...current,
                      end: event.target.value,
                    }))
                  }
                />
              </div>
              <div className="row">
                <button type="submit">Apply filters</button>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    setAuditDraft({
                      action: "",
                      q: "",
                      actor: "",
                      targetType: "",
                      start: "",
                      end: "",
                    });
                    setAuditQuery({});
                  }}
                >
                  Clear
                </button>
              </div>
            </form>
            <p>
              <a
                href={`/api/v1/workspaces/${workspaceId}/audit/export/?${(() => {
                  const params = new URLSearchParams();
                  if (auditQuery.action) params.set("action", auditQuery.action);
                  if (auditQuery.q) params.set("q", auditQuery.q);
                  if (auditQuery.actor) params.set("actor", auditQuery.actor);
                  if (auditQuery.targetType) params.set("target_type", auditQuery.targetType);
                  if (auditQuery.start) params.set("start", auditQuery.start);
                  if (auditQuery.end) params.set("end", auditQuery.end);
                  return params.toString();
                })()}`}
              >
                Export CSV
              </a>
            </p>
            {events.length === 0 ? (
              <p className="muted">No audit events in this workspace yet.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Action</th>
                      <th>Actor</th>
                      <th>Target</th>
                      <th>Metadata</th>
                    </tr>
                  </thead>
                  <tbody>
                    {events.map((event) => (
                      <tr key={event.id}>
                        <td>{new Date(event.created_at).toLocaleString()}</td>
                        <td>{event.action}</td>
                        <td>{event.actor_email ?? "System"}</td>
                        <td>
                          {event.target_type
                            ? `${event.target_type} ${event.target_id}`
                            : "—"}
                        </td>
                        <td>{JSON.stringify(event.metadata)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      case "usage":
        return (
          <section className="card">
            <h2>Usage and quotas</h2>
            {usage ? (
              <>
                {usageWarnings(usage).map((item) => (
                  <p
                    key={item.text}
                    className={item.level === "critical" ? "error" : "warning"}
                    role="alert"
                  >
                    {item.text}
                  </p>
                ))}
                <div className="metrics">
                  <div className="metric">
                    <span className="muted">Backtests</span>
                    <strong>
                      {usage.backtests_used} / {usage.backtests_limit ?? "∞"}
                    </strong>
                  </div>
                  <div className="metric">
                    <span className="muted">Paper orders</span>
                    <strong>
                      {usage.paper_orders_used} / {usage.paper_orders_limit ?? "∞"}
                    </strong>
                  </div>
                  <div className="metric">
                    <span className="muted">API requests</span>
                    <strong>
                      {usage.api_requests_used} / {usage.api_requests_limit ?? "∞"}
                    </strong>
                  </div>
                </div>
                <form onSubmit={handleSaveUsage}>
                  <div className="grid">
                    <div className="field">
                      <label>Backtest limit</label>
                      <input
                        value={usageLimits.backtests_limit}
                        onChange={(event) =>
                          setUsageLimits((current) => ({
                            ...current,
                            backtests_limit: event.target.value,
                          }))
                        }
                        placeholder="Leave empty for no limit"
                      />
                    </div>
                    <div className="field">
                      <label>Paper order limit</label>
                      <input
                        value={usageLimits.paper_orders_limit}
                        onChange={(event) =>
                          setUsageLimits((current) => ({
                            ...current,
                            paper_orders_limit: event.target.value,
                          }))
                        }
                        placeholder="Leave empty for no limit"
                      />
                    </div>
                    <div className="field">
                      <label>API request limit</label>
                      <input
                        value={usageLimits.api_requests_limit}
                        onChange={(event) =>
                          setUsageLimits((current) => ({
                            ...current,
                            api_requests_limit: event.target.value,
                          }))
                        }
                        placeholder="Leave empty for no limit"
                      />
                    </div>
                  </div>
                  <button type="submit" disabled={busy === "usage"}>
                    {busy === "usage" ? "Saving…" : "Save usage limits"}
                  </button>
                </form>
              </>
            ) : (
              <p className="muted">Loading usage…</p>
            )}
          </section>
        );
      case "service-health":
      case "alert-actions":
      case "incidents":
      case "members":
      case "sso":
      case "api-tokens":
      case "scheduled-reports":
        return (
          <AdvancedOperations
            workspaceId={workspaceId}
            workspaceRole={workspaceRole}
            userId={user?.id ?? ""}
            alerts={alerts}
            onAlertsChanged={async () => {
              setAlerts(await listAlerts(workspaceId, alertFilter));
              await refreshDeliveriesAndEvents();
            }}
            section={sectionId}
          />
        );
      default:
        return null;
    }
  }

  return (
    <Page>
      <AppHeader
        title="Operations"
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
          {actionError ? (
            <p className="error" role="alert">
              {actionError}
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
                <strong>Operations</strong>
              )}
              {workspaces.length > 0 ? (
                <div className="terminal-workspace">
                  <label htmlFor="alert-filter">Alerts</label>
                  <select
                    id="alert-filter"
                    value={alertFilter}
                    onChange={(event) =>
                      setAlertFilter(event.target.value as AlertStatusFilter)
                    }
                  >
                    <option value="open">Open</option>
                    <option value="resolved">Resolved</option>
                    <option value="all">All</option>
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
                the Strategies page first.
              </p>
            </section>
          ) : null}

          {workspaceId ? (
            <>
          <section className="card">
            <h2>Alerts</h2>
            <p className="lead muted">
              Things that need your attention, newest first. Risk blocks, data
              problems, safety pauses and failed strategies show up here.
              Resolve an alert once you have handled it.
            </p>
            {alerts.length === 0 ? (
              <p className="muted">All clear — no alerts match this filter.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Kind</th>
                      <th>Summary</th>
                      <th>Detail</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {groupedAlerts.map((alert) => (
                      <tr key={alert.id}>
                        <td>{new Date(alert.created_at).toLocaleString()}</td>
                        <td>
                          {kindLabel(alert.kind)}
                          {alert.count > 1 ? ` (${alert.count})` : ""}
                        </td>
                        <td>{alert.summary}</td>
                        <td>{alert.detail || "—"}</td>
                        <td>{alert.is_resolved ? "Resolved" : "Open"}</td>
                        <td>
                          {alert.is_resolved ? (
                            "—"
                          ) : (
                            <button
                              type="button"
                              className="secondary"
                              onClick={() => handleResolve(alert.id)}
                              disabled={busy === alert.id}
                            >
                              {busy === alert.id ? "Resolving…" : "Resolve"}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          <section className="card">
            <h2>System status</h2>
            <p className="lead muted">
              Whether the services behind your workspace are running normally.
            </p>
            <div className="metrics">
              <div className="metric">
                <span className="muted">Open alerts</span>
                <strong>{alerts.filter((a) => !a.resolved_at).length}</strong>
              </div>
              {(systemHealth?.services ?? []).map((svc) => (
                <div className="metric" key={svc.service}>
                  <span className="muted">{svc.service}</span>
                  <strong style={{ color: svc.status === "error" ? "var(--danger)" : undefined }}>
                    {svc.status === "error" ? "Stale" : "Healthy"}
                  </strong>
                </div>
              ))}
            </div>
            {!systemHealth && <p className="muted">Loading summary…</p>}
          </section>
            </>
          ) : null}

          <ExtraOptions
            open={extraOpen}
            onClose={() => setExtraOpen(false)}
            sections={EXTRA_SECTIONS}
            renderSection={renderExtraSection}
            initialSection={extraSectionHint}
            subtitle="Account security, notifications, audit log, members and service health. Search to jump straight to one."
            emptyHint={'Try "security", "alert", "audit", "members" or "tokens".'}
          />
        </>
      )}
    </Page>
  );
}
