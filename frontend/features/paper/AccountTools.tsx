"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { apiFetch, errorMessage } from "@/lib/api";

import { updateAccountRiskLimits } from "./api";
import type { PaperAccountDetail, PaperStrategyLink } from "./types";

type TimelineItem = {
  type: string;
  id: string;
  event: string;
  summary: string;
  status: string;
  created_at: string;
};

type Props = {
  workspaceId: string;
  account: PaperAccountDetail | null;
  links: PaperStrategyLink[];
  onChanged: () => Promise<void> | void;
};

export default function AccountTools({ workspaceId, account, links, onChanged }: Props) {
  const [spread, setSpread] = useState("0");
  const [delay, setDelay] = useState("0");
  const [volumeLimit, setVolumeLimit] = useState("0");
  const [cashAmount, setCashAmount] = useState("");
  const [cashReason, setCashReason] = useState("");
  const [cloneName, setCloneName] = useState("");
  const [timeline, setTimeline] = useState<TimelineItem[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const accountId = account?.id ?? "";

  useEffect(() => {
    setSpread(account?.spread_bps ?? "0");
    setDelay(String(account?.fill_delay_seconds ?? 0));
    setVolumeLimit(account?.volume_limit_pct ?? "0");
    setMessage(null);
    setError(null);
    setTimeline([]);
    if (!workspaceId || !accountId) return;
    let active = true;
    apiFetch<TimelineItem[]>(
      `/workspaces/${workspaceId}/paper/incidents/?account_id=${accountId}`,
    )
      .then((items) => {
        if (active) setTimeline(items);
      })
      .catch(() => {
        if (active) setTimeline([]);
      });
    return () => {
      active = false;
    };
  }, [workspaceId, accountId, account?.spread_bps, account?.fill_delay_seconds, account?.volume_limit_pct]);

  async function run(label: string, action: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    setMessage(null);
    try {
      await action();
      await onChanged();
      const refreshed = await apiFetch<TimelineItem[]>(
        `/workspaces/${workspaceId}/paper/incidents/?account_id=${accountId}`,
      );
      setTimeline(refreshed);
    } catch (actionError) {
      setError(errorMessage(actionError));
    } finally {
      setBusy(null);
    }
  }

  async function handleExecution(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accountId) return;
    await run("execution", () =>
      updateAccountRiskLimits(workspaceId, accountId, {
        spread_bps: spread,
        fill_delay_seconds: Number(delay) || 0,
        volume_limit_pct: volumeLimit,
      }),
    );
    setMessage("Execution settings saved.");
  }

  async function handleCash(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accountId) return;
    await run("cash", () =>
      apiFetch(`/workspaces/${workspaceId}/paper/accounts/${accountId}/cash-adjustment/`, {
        method: "POST",
        body: JSON.stringify({ amount: cashAmount, reason: cashReason }),
      }),
    );
    setCashAmount("");
    setCashReason("");
    setMessage("Cash adjusted.");
  }

  async function handleClone() {
    if (!accountId) return;
    await run("clone", () =>
      apiFetch(`/workspaces/${workspaceId}/paper/accounts/${accountId}/clone/`, {
        method: "POST",
        body: JSON.stringify(cloneName.trim() ? { name: cloneName.trim() } : {}),
      }),
    );
    setCloneName("");
    setMessage("Account cloned.");
  }

  return (
    <>
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="muted" role="status">{message}</p> : null}

      <section className="card">
        <h2>Account controls</h2>
        {account ? (
          <>
            <p className="muted">
              {account.name} — {account.archived_at ? "Archived" : "Active"}
            </p>
            <form onSubmit={handleExecution}>
              <h3>Execution settings</h3>
              <div className="field">
                <label htmlFor="spread-bps">Spread (bps)</label>
                <input id="spread-bps" value={spread} onChange={(event) => setSpread(event.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="fill-delay">Fill delay (seconds)</label>
                <input id="fill-delay" type="number" value={delay} onChange={(event) => setDelay(event.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="volume-limit">Volume limit (% of candle)</label>
                <input id="volume-limit" value={volumeLimit} onChange={(event) => setVolumeLimit(event.target.value)} />
              </div>
              <button type="submit" disabled={busy === "execution"}>Save execution settings</button>
            </form>

            <form onSubmit={handleCash}>
              <h3>Cash adjustment</h3>
              <div className="field">
                <label htmlFor="cash-amount">Cash amount</label>
                <input id="cash-amount" value={cashAmount} onChange={(event) => setCashAmount(event.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="cash-reason">Cash reason</label>
                <input id="cash-reason" value={cashReason} onChange={(event) => setCashReason(event.target.value)} />
              </div>
              <button type="submit" disabled={busy === "cash"}>Adjust cash</button>
            </form>

            <div className="field">
              <label htmlFor="clone-name">Clone account name (optional)</label>
              <input id="clone-name" value={cloneName} onChange={(event) => setCloneName(event.target.value)} />
            </div>
            <p>
              <button type="button" className="secondary" disabled={busy === "clone"} onClick={handleClone}>
                Clone account
              </button>{" "}
              <button
                type="button"
                className="secondary"
                disabled={busy === "archive"}
                onClick={() =>
                  void run("archive", () =>
                    apiFetch(`/workspaces/${workspaceId}/paper/accounts/${accountId}/archive/`, {
                      method: "POST",
                      body: JSON.stringify({ archived: !account.archived_at }),
                    }),
                  )
                }
              >
                {account.archived_at ? "Restore account" : "Archive account"}
              </button>{" "}
              <button
                type="button"
                className="secondary"
                disabled={busy === "reset"}
                onClick={() =>
                  void run("reset", () =>
                    apiFetch(`/workspaces/${workspaceId}/paper/accounts/${accountId}/reset/`, {
                      method: "POST",
                    }),
                  )
                }
              >
                Reset account
              </button>
            </p>
          </>
        ) : (
          <p className="muted">Select an account to change its execution settings.</p>
        )}
        <p>
          <button
            type="button"
            className="secondary"
            disabled={busy === "bulk-pause"}
            onClick={() =>
              void run("bulk-pause", () =>
                apiFetch(`/workspaces/${workspaceId}/paper/bulk-control/`, {
                  method: "POST",
                  body: JSON.stringify({ action: "pause", scope: "all" }),
                }),
              )
            }
          >
            Pause all accounts and links
          </button>{" "}
          <button
            type="button"
            className="secondary"
            disabled={busy === "bulk-resume"}
            onClick={() =>
              void run("bulk-resume", () =>
                apiFetch(`/workspaces/${workspaceId}/paper/bulk-control/`, {
                  method: "POST",
                  body: JSON.stringify({ action: "resume", scope: "all" }),
                }),
              )
            }
          >
            Resume all accounts and links
          </button>
        </p>
      </section>

      <section className="card">
        <h2>Backtest drift</h2>
        {links.length === 0 ? (
          <p className="muted">No strategy links.</p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Strategy</th><th>Instrument</th><th>Drift status</th><th>Return gap</th><th>Drawdown gap</th></tr></thead>
              <tbody>
                {links.map((link) => (
                  <tr key={link.id}>
                    <td>{link.strategy_name}</td>
                    <td>{link.instrument_symbol} {link.timeframe}</td>
                    <td>{link.last_drift_status || "Not checked"}</td>
                    <td>{link.last_drift_return_gap ?? "—"}</td>
                    <td>{link.last_drift_drawdown_gap ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Incident timeline</h2>
        {timeline.length === 0 ? (
          <p className="muted">No recent paper incidents.</p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Time</th><th>Type</th><th>Event</th><th>Status</th></tr></thead>
              <tbody>
                {timeline.slice(0, 25).map((item) => (
                  <tr key={`${item.type}-${item.id}-${item.event}`}>
                    <td>{new Date(item.created_at).toLocaleString()}</td>
                    <td>{item.type}</td>
                    <td>{item.summary || item.event}</td>
                    <td>{item.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
