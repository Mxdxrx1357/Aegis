"use client";

import { useEffect, useState } from "react";

import AppHeader from "@/components/AppHeader";
import SignInCard from "@/components/SignInCard";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";
import { listWorkspaces } from "@/features/strategies/api";
import type { Workspace } from "@/features/strategies/types";

import { listAlerts, listAuditEvents, resolveAlert } from "./api";
import type { AlertStatusFilter, AuditEvent, WorkspaceAlert } from "./types";

function kindLabel(kind: string): string {
  if (kind === "risk_limit") return "Risk limit";
  if (kind === "link_failure") return "Link failure";
  return kind;
}

export default function OperationsPage() {
  const session = useSession();
  const { user, checking } = session;
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [alerts, setAlerts] = useState<WorkspaceAlert[]>([]);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [alertFilter, setAlertFilter] = useState<AlertStatusFilter>("open");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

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
    setAlerts([]);
    setEvents([]);
    if (!user || !workspaceId) return;
    let active = true;
    setLoadError(null);
    Promise.all([listAlerts(workspaceId, alertFilter), listAuditEvents(workspaceId)])
      .then(([alertList, eventList]) => {
        if (!active) return;
        setAlerts(alertList);
        setEvents(eventList);
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, alertFilter]);

  async function handleResolve(alertId: string) {
    if (!workspaceId) return;
    setBusy(alertId);
    setActionError(null);
    try {
      await resolveAlert(workspaceId, alertId);
      const [alertList, eventList] = await Promise.all([
        listAlerts(workspaceId, alertFilter),
        listAuditEvents(workspaceId),
      ]);
      setAlerts(alertList);
      setEvents(eventList);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="page">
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
              <div className="field">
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
            </div>
            {workspaces.length === 0 ? (
              <p className="muted">
                You are not a member of any workspace yet. Create one on the
                Strategies page first.
              </p>
            ) : null}
          </section>

          {workspaceId ? (
            <>
              <section className="card">
                <h2>Alerts</h2>
                <p className="muted">
                  Risk limit blocks and strategy link failures create alerts.
                  A later successful run resolves the alert for that link.
                </p>
                {alerts.length === 0 ? (
                  <p className="muted">No alerts match this filter.</p>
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
                        {alerts.map((alert) => (
                          <tr key={alert.id}>
                            <td>{new Date(alert.created_at).toLocaleString()}</td>
                            <td>{kindLabel(alert.kind)}</td>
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
                <h2>Audit log</h2>
                <p className="muted">
                  Latest 100 workspace events, newest first.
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
            </>
          ) : null}
        </>
      )}
    </main>
  );
}
