"use client";

import { Fragment, useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import { errorMessage } from "@/lib/api";

import {
  acknowledgeAlert,
  assignAlert,
  createApiToken,
  createScheduledReport,
  createWorkspaceInvitation,
  getSsoSettings,
  getSystemHealth,
  listApiTokens,
  listQualityIncidents,
  listWorkspaceInvitations,
  listWorkspaceMembers,
  markAlertRead,
  markAllAlertsRead,
  removeWorkspaceMember,
  revokeWorkspaceInvitation,
  listScheduledReports,
  muteQualityIncident,
  resolveQualityIncident,
  revokeApiToken,
  runScheduledReport,
  snoozeAlert,
  updateApiTokenExpiry,
  updateSsoSettings,
  updateWorkspaceMemberRole,
} from "./api";
import type {
  ApiToken,
  QualityIncident,
  ScheduledReport,
  SsoSettings,
  SystemHealth,
  WorkspaceAlert,
  WorkspaceInvitation,
  WorkspaceMember,
} from "./types";

type Props = {
  workspaceId: string;
  workspaceRole: string;
  userId: string;
  alerts: WorkspaceAlert[];
  onAlertsChanged: () => void | Promise<void>;
  /** Render only this section; omit to render every section. */
  section?: string;
};

export default function AdvancedOperations({
  workspaceId,
  workspaceRole,
  userId,
  alerts,
  onAlertsChanged,
  section,
}: Props) {
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [services, setServices] = useState<QualityIncident[]>([]);
  const [members, setMembers] = useState<WorkspaceMember[]>([]);
  const [invitations, setInvitations] = useState<WorkspaceInvitation[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("member");
  const [tokens, setTokens] = useState<ApiToken[]>([]);
  const [reports, setReports] = useState<ScheduledReport[]>([]);
  const [newToken, setNewToken] = useState<ApiToken | null>(null);
  const [tokenName, setTokenName] = useState("");
  const [tokenScope, setTokenScope] = useState("read");
  const [tokenExpiresAt, setTokenExpiresAt] = useState("");
  const [sso, setSso] = useState<SsoSettings | null>(null);
  const [ssoProvider, setSsoProvider] = useState("none");
  const [ssoDomain, setSsoDomain] = useState("");
  const [ssoClientId, setSsoClientId] = useState("");
  const [ssoTenantId, setSsoTenantId] = useState("");
  const [ssoIssuer, setSsoIssuer] = useState("");
  const [ssoClientSecret, setSsoClientSecret] = useState("");
  const [reportName, setReportName] = useState("");
  const [reportFrequency, setReportFrequency] = useState("daily");
  const [reportRecipients, setReportRecipients] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const [
        healthData,
        incidentData,
        tokenData,
        reportData,
        ssoData,
        memberData,
        invitationData,
      ] = await Promise.all([
        getSystemHealth(workspaceId),
        listQualityIncidents("open"),
        listApiTokens(workspaceId),
        listScheduledReports(workspaceId),
        getSsoSettings(workspaceId),
        listWorkspaceMembers(workspaceId),
        listWorkspaceInvitations(workspaceId),
      ]);
      setHealth(healthData);
      setServices(incidentData);
      setTokens(tokenData);
      setReports(reportData);
      setMembers(memberData);
      setInvitations(invitationData);
      setSso(ssoData);
      setSsoProvider(ssoData.provider);
      setSsoDomain(ssoData.domain);
      setSsoClientId(ssoData.client_id);
      setSsoTenantId(ssoData.tenant_id);
      setSsoIssuer(ssoData.issuer);
      setSsoClientSecret("");
    } catch (loadError) {
      setError(errorMessage(loadError));
    }
  }, [workspaceId]);

  useEffect(() => {
    setHealth(null);
    setServices([]);
    setMembers([]);
    setInvitations([]);
    setInviteEmail("");
    setInviteRole("member");
    setTokens([]);
    setReports([]);
    setSso(null);
    setNewToken(null);
    setMessage(null);
    setError(null);
    void load();
  }, [load]);

  async function handleAlertAction(
    alertId: string,
    action: "ack" | "snooze" | "assign",
  ) {
    setBusy(alertId);
    setError(null);
    try {
      if (action === "ack") {
        await acknowledgeAlert(workspaceId, alertId);
      } else if (action === "snooze") {
        await snoozeAlert(
          workspaceId,
          alertId,
          new Date(Date.now() + 60 * 60 * 1000).toISOString(),
        );
      } else {
        await assignAlert(workspaceId, alertId, userId);
      }
      await onAlertsChanged();
    } catch (actionError) {
      setError(errorMessage(actionError));
    } finally {
      setBusy(null);
    }
  }

  async function handleMarkRead(alertId?: string) {
    setBusy(alertId ?? "all-alerts");
    setError(null);
    try {
      if (alertId) {
        await markAlertRead(workspaceId, alertId);
      } else {
        await markAllAlertsRead(workspaceId);
      }
      await onAlertsChanged();
    } catch (actionError) {
      setError(errorMessage(actionError));
    } finally {
      setBusy(null);
    }
  }

  const canManageMembers = workspaceRole === "owner" || workspaceRole === "admin";

  async function refreshMembers() {
    const [memberData, invitationData] = await Promise.all([
      listWorkspaceMembers(workspaceId),
      listWorkspaceInvitations(workspaceId),
    ]);
    setMembers(memberData);
    setInvitations(invitationData);
  }

  async function handleInviteMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!inviteEmail.trim()) return;
    setBusy("invite-member");
    setError(null);
    setMessage(null);
    try {
      await createWorkspaceInvitation(workspaceId, inviteEmail.trim(), inviteRole);
      setInviteEmail("");
      setInviteRole("member");
      await refreshMembers();
      setMessage("Invitation sent.");
    } catch (inviteError) {
      setError(errorMessage(inviteError));
    } finally {
      setBusy(null);
    }
  }

  async function handleMemberRole(membershipId: number, role: string) {
    setBusy(`member-${membershipId}`);
    setError(null);
    setMessage(null);
    try {
      await updateWorkspaceMemberRole(workspaceId, membershipId, role);
      await refreshMembers();
      setMessage("Member role updated.");
    } catch (roleError) {
      setError(errorMessage(roleError));
    } finally {
      setBusy(null);
    }
  }

  async function handleRemoveMember(membershipId: number) {
    setBusy(`member-${membershipId}`);
    setError(null);
    setMessage(null);
    try {
      await removeWorkspaceMember(workspaceId, membershipId);
      await refreshMembers();
      setMessage("Member removed.");
    } catch (removeError) {
      setError(errorMessage(removeError));
    } finally {
      setBusy(null);
    }
  }

  async function handleResendInvitation(invitation: WorkspaceInvitation) {
    setBusy(`resend-${invitation.id}`);
    setError(null);
    setMessage(null);
    try {
      await createWorkspaceInvitation(
        workspaceId,
        invitation.email,
        invitation.role,
      );
      await refreshMembers();
      setMessage("Invitation sent again.");
    } catch (resendError) {
      setError(errorMessage(resendError));
    } finally {
      setBusy(null);
    }
  }

  async function handleRevokeInvitation(invitationId: string) {
    setBusy(`invite-${invitationId}`);
    setError(null);
    setMessage(null);
    try {
      await revokeWorkspaceInvitation(workspaceId, invitationId);
      await refreshMembers();
      setMessage("Invitation revoked.");
    } catch (revokeError) {
      setError(errorMessage(revokeError));
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateToken(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokenName.trim()) return;
    setBusy("token");
    setError(null);
    try {
      const scopes = tokenScope === "write" ? ["read", "write"] : ["read"];
      const created = await createApiToken(
        workspaceId,
        tokenName.trim(),
        scopes,
        tokenExpiresAt ? new Date(tokenExpiresAt).toISOString() : null,
      );
      setNewToken(created);
      setTokenName("");
      setTokenScope("read");
      setTokenExpiresAt("");
      setTokens(await listApiTokens(workspaceId));
    } catch (tokenError) {
      setError(errorMessage(tokenError));
    } finally {
      setBusy(null);
    }
  }

  async function handleUpdateTokenExpiry(tokenId: string, expiresAt: string | null) {
    setBusy(tokenId);
    setError(null);
    try {
      await updateApiTokenExpiry(workspaceId, tokenId, expiresAt);
      setTokens(await listApiTokens(workspaceId));
    } catch (tokenError) {
      setError(errorMessage(tokenError));
    } finally {
      setBusy(null);
    }
  }

  async function handleIncidentAction(
    incidentId: string,
    action: "resolve" | "mute1h" | "mute24h",
  ) {
    setBusy(incidentId);
    setError(null);
    try {
      if (action === "resolve") {
        await resolveQualityIncident(incidentId);
        setMessage("Incident closed.");
      } else {
        await muteQualityIncident(incidentId, action === "mute1h" ? 60 : 1440);
        setMessage("Incident muted.");
      }
      setServices(await listQualityIncidents("open"));
    } catch (incidentError) {
      setError(errorMessage(incidentError));
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveSso(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("sso");
    setError(null);
    setMessage(null);
    try {
      const updated = await updateSsoSettings(workspaceId, {
        provider: ssoProvider,
        domain: ssoDomain.trim(),
        client_id: ssoClientId.trim(),
        tenant_id: ssoTenantId.trim(),
        issuer: ssoIssuer.trim(),
        ...(ssoClientSecret.trim() ? { client_secret: ssoClientSecret.trim() } : {}),
      });
      setSso(updated);
      setSsoClientSecret("");
      setMessage("Single sign-on settings saved.");
    } catch (ssoError) {
      setError(errorMessage(ssoError));
    } finally {
      setBusy(null);
    }
  }

  async function handleRevokeToken(tokenId: string) {
    setBusy(tokenId);
    try {
      await revokeApiToken(workspaceId, tokenId);
      setTokens(await listApiTokens(workspaceId));
    } catch (tokenError) {
      setError(errorMessage(tokenError));
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateReport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!reportName.trim()) return;
    setBusy("report");
    setError(null);
    setMessage(null);
    try {
      await createScheduledReport(workspaceId, {
        name: reportName.trim(),
        frequency: reportFrequency,
        hour_utc: 8,
        weekday: 0,
        recipients: reportRecipients
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean),
      });
      setReportName("");
      setMessage("Scheduled report saved.");
      setReports(await listScheduledReports(workspaceId));
    } catch (reportError) {
      setError(errorMessage(reportError));
    } finally {
      setBusy(null);
    }
  }

  async function handleRunReport(reportId: string) {
    setBusy(reportId);
    setError(null);
    try {
      await runScheduledReport(workspaceId, reportId);
      setMessage("Report sent.");
      setReports(await listScheduledReports(workspaceId));
    } catch (reportError) {
      setError(errorMessage(reportError));
    } finally {
      setBusy(null);
    }
  }

  const openAlerts = alerts.filter((alert) => !alert.is_resolved);

  function renderSection(sectionId: string) {
    switch (sectionId) {
      case "service-health":
        return (
          <section className="card">
            <h2>Service health</h2>
            {health ? (
              <>
                <p className="muted">
                  Overall status: <strong>{health.status}</strong>. Queue: {health.queue.status}
                  {health.queue.pending_backtests_old || health.queue.due_alert_deliveries_old
                    ? ` (${health.queue.pending_backtests_old} old backtests, ${health.queue.due_alert_deliveries_old} old deliveries)`
                    : ""}
                </p>
                {health.event_transport ? (
                  <p className="muted">
                    Event wakes:{" "}
                    <strong>
                      {health.event_transport.degraded
                        ? "degraded"
                        : health.event_transport.mode === "redis"
                          ? "Redis"
                          : "Local only"}
                    </strong>
                    {health.event_transport.degraded
                      ? ` — cross-process wakes paused, streams poll.${
                          health.event_transport.last_error
                            ? ` Last error: ${health.event_transport.last_error}`
                            : ""
                        }`
                      : health.event_transport.mode === "local"
                        ? " — cross-process wakes are off."
                        : " — cross-process wakes are active."}
                  </p>
                ) : null}
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr><th>Service</th><th>Status</th><th>Last seen</th><th>Age (seconds)</th></tr>
                    </thead>
                    <tbody>
                      {health.services.map((item) => (
                        <tr key={item.service}>
                          <td>{item.service}</td>
                          <td>{item.status}</td>
                          <td>{item.last_seen ? new Date(item.last_seen).toLocaleString() : "Never"}</td>
                          <td>{item.age_seconds ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <p className="muted">Loading service health…</p>
            )}
          </section>
        );
      case "alert-actions":
        return (
          <section className="card">
            <h2>Alert actions</h2>
            <button
              type="button"
              className="secondary"
              disabled={busy === "all-alerts"}
              onClick={() => handleMarkRead()}
            >
              Mark all as read
            </button>
            {openAlerts.length === 0 ? (
              <p className="muted">No open alerts to acknowledge, snooze or assign.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr><th>Summary</th><th>Status</th><th>Owner</th><th>Actions</th></tr>
                  </thead>
                  <tbody>
                    {openAlerts.map((alert) => (
                      <tr key={alert.id}>
                        <td>{alert.summary}</td>
                        <td>
                          {alert.is_read === false ? "Unread · " : ""}
                          {alert.acknowledged_at ? "Acknowledged" : "Open"}
                          {alert.snoozed_until
                            ? `, snoozed to ${new Date(alert.snoozed_until).toLocaleTimeString()}`
                            : ""}
                        </td>
                        <td>{alert.assigned_to_email ?? "Unassigned"}</td>
                        <td>
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === alert.id || Boolean(alert.acknowledged_at)}
                            onClick={() => handleAlertAction(alert.id, "ack")}
                          >
                            Acknowledge
                          </button>{" "}
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === alert.id}
                            onClick={() => handleAlertAction(alert.id, "snooze")}
                          >
                            Snooze 1h
                          </button>{" "}
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === alert.id}
                            onClick={() => handleAlertAction(alert.id, "assign")}
                          >
                            Assign to me
                          </button>{" "}
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === alert.id || alert.is_read === true}
                            onClick={() => handleMarkRead(alert.id)}
                          >
                            Mark read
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
      case "incidents":
        return (
          <section className="card">
            <h2>Market data incidents</h2>
            <p className="muted">
              Close an incident when the data is fixed. Mute an incident to hide it
              for a set time while you investigate.
            </p>
            {services.length === 0 ? (
              <p className="muted">No open market quality incidents.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr><th>Symbol</th><th>Timeframe</th><th>Reason</th><th>Status</th><th>Opened</th><th>Actions</th></tr>
                  </thead>
                  <tbody>
                    {services.map((incident) => (
                      <tr key={incident.id}>
                        <td>{incident.symbol}</td>
                        <td>{incident.timeframe}</td>
                        <td>{incident.reason}</td>
                        <td>
                          {incident.status === "muted" && incident.muted_until
                            ? `Muted to ${new Date(incident.muted_until).toLocaleString()}`
                            : incident.status}
                        </td>
                        <td>{new Date(incident.opened_at).toLocaleString()}</td>
                        <td>
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === incident.id}
                            onClick={() => handleIncidentAction(incident.id, "resolve")}
                          >
                            Close
                          </button>{" "}
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === incident.id}
                            onClick={() => handleIncidentAction(incident.id, "mute1h")}
                          >
                            Mute 1h
                          </button>{" "}
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === incident.id}
                            onClick={() => handleIncidentAction(incident.id, "mute24h")}
                          >
                            Mute 24h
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
      case "members":
        return (
          <section className="card">
            <h2>Members</h2>
            <p className="muted">
              Owners and admins invite members by email. Members can trade and
              change data. Viewers can only read.
            </p>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Email</th>
                    <th>Name</th>
                    <th>Role</th>
                    <th>Joined</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {members.map((member) => (
                    <tr key={member.id}>
                      <td>{member.email}</td>
                      <td>{member.full_name || "—"}</td>
                      <td>
                        <select
                          aria-label={`Role for ${member.email}`}
                          value={member.role}
                          disabled={!canManageMembers || busy === `member-${member.id}`}
                          style={{ minWidth: "7rem" }}
                          onChange={(event) =>
                            handleMemberRole(member.id, event.target.value)
                          }
                        >
                          <option value="owner">Owner</option>
                          <option value="admin">Admin</option>
                          <option value="member">Member</option>
                          <option value="viewer">Viewer</option>
                        </select>
                      </td>
                      <td>{new Date(member.created_at).toLocaleDateString()}</td>
                      <td>
                        {canManageMembers && member.user_id !== userId ? (
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === `member-${member.id}`}
                            onClick={() => handleRemoveMember(member.id)}
                          >
                            Remove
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
            {invitations.length > 0 ? (
              <>
                <h3>Pending invitations</h3>
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Email</th>
                        <th>Role</th>
                        <th>Expires</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {invitations.map((invitation) => (
                        <tr key={invitation.id}>
                          <td>{invitation.email}</td>
                          <td style={{ textTransform: "capitalize" }}>
                            {invitation.role}
                          </td>
                          <td>{new Date(invitation.expires_at).toLocaleString()}</td>
                          <td>
                            {canManageMembers ? (
                              <div style={{ display: "flex", gap: "0.5rem" }}>
                                <button
                                  type="button"
                                  className="secondary"
                                  disabled={
                                    busy === `resend-${invitation.id}` ||
                                    busy === `invite-${invitation.id}`
                                  }
                                  onClick={() => handleResendInvitation(invitation)}
                                >
                                  {busy === `resend-${invitation.id}`
                                    ? "Sending…"
                                    : "Resend"}
                                </button>
                                <button
                                  type="button"
                                  className="secondary"
                                  disabled={
                                    busy === `resend-${invitation.id}` ||
                                    busy === `invite-${invitation.id}`
                                  }
                                  onClick={() => handleRevokeInvitation(invitation.id)}
                                >
                                  Revoke
                                </button>
                              </div>
                            ) : (
                              "—"
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : null}
            {canManageMembers ? (
              <form onSubmit={handleInviteMember}>
                <h3>Invite a member</h3>
                <div className="grid">
                  <div className="field">
                    <label htmlFor="invite-email">Email</label>
                    <input
                      id="invite-email"
                      type="email"
                      value={inviteEmail}
                      onChange={(event) => setInviteEmail(event.target.value)}
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="invite-role">Role</label>
                    <select
                      id="invite-role"
                      value={inviteRole}
                      onChange={(event) => setInviteRole(event.target.value)}
                    >
                      <option value="member">Member</option>
                      <option value="viewer">Viewer</option>
                      <option value="admin">Admin</option>
                      {workspaceRole === "owner" ? (
                        <option value="owner">Owner</option>
                      ) : null}
                    </select>
                  </div>
                </div>
                <button type="submit" disabled={busy === "invite-member"}>
                  {busy === "invite-member" ? "Sending…" : "Send invitation"}
                </button>
              </form>
            ) : null}
          </section>
        );
      case "sso":
        return (
          <section className="card">
            <h2>Single sign-on</h2>
            <p className="muted">
              Google uses an ID token in the browser. Microsoft and generic OpenID
              Connect use the authorization code redirect flow. The client secret is
              stored on the server and is never shown again.
            </p>
            <form onSubmit={handleSaveSso}>
              <div className="grid">
                <div className="field">
                  <label htmlFor="sso-provider">Provider</label>
                  <select
                    id="sso-provider"
                    value={ssoProvider}
                    onChange={(event) => setSsoProvider(event.target.value)}
                  >
                    <option value="none">None</option>
                    <option value="google">Google</option>
                    <option value="microsoft">Microsoft</option>
                    <option value="oidc">Generic OpenID Connect</option>
                    <option value="okta">Okta (OpenID Connect)</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="sso-domain">Allowed email domain</label>
                  <input
                    id="sso-domain"
                    value={ssoDomain}
                    onChange={(event) => setSsoDomain(event.target.value)}
                    placeholder="example.com"
                  />
                </div>
                <div className="field">
                  <label htmlFor="sso-client-id">Client ID</label>
                  <input
                    id="sso-client-id"
                    value={ssoClientId}
                    onChange={(event) => setSsoClientId(event.target.value)}
                  />
                </div>
                {ssoProvider === "microsoft" ? (
                  <div className="field">
                    <label htmlFor="sso-tenant-id">Microsoft tenant ID</label>
                    <input
                      id="sso-tenant-id"
                      value={ssoTenantId}
                      onChange={(event) => setSsoTenantId(event.target.value)}
                      placeholder="common"
                    />
                  </div>
                ) : null}
                {ssoProvider === "oidc" || ssoProvider === "okta" ? (
                  <div className="field">
                    <label htmlFor="sso-issuer">Issuer URL</label>
                    <input
                      id="sso-issuer"
                      value={ssoIssuer}
                      onChange={(event) => setSsoIssuer(event.target.value)}
                      placeholder="https://idp.example.com"
                    />
                  </div>
                ) : null}
                {ssoProvider === "microsoft" || ssoProvider === "oidc" || ssoProvider === "okta" ? (
                  <div className="field">
                    <label htmlFor="sso-client-secret">Client secret</label>
                    <input
                      id="sso-client-secret"
                      type="password"
                      value={ssoClientSecret}
                      onChange={(event) => setSsoClientSecret(event.target.value)}
                      placeholder={sso?.has_client_secret ? "Saved. Leave blank to keep." : "Optional"}
                      autoComplete="new-password"
                    />
                  </div>
                ) : null}
              </div>
              <button type="submit" disabled={busy === "sso"}>
                {busy === "sso" ? "Saving…" : "Save single sign-on settings"}
              </button>
            </form>
          </section>
        );
      case "api-tokens":
        return (
          <section className="card">
            <h2>API tokens</h2>
            <p className="muted">Bearer tokens work in one workspace. Read tokens can only read. Write tokens can also change data. Workspace owners get one email 7 days before a token expires.</p>
            <form onSubmit={handleCreateToken}>
              <div className="field">
                <label htmlFor="api-token-name">Token name</label>
                <input
                  id="api-token-name"
                  value={tokenName}
                  onChange={(event) => setTokenName(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="api-token-scope">Access</label>
                <select
                  id="api-token-scope"
                  value={tokenScope}
                  onChange={(event) => setTokenScope(event.target.value)}
                >
                  <option value="read">Read only</option>
                  <option value="write">Read and write</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="api-token-expires">Expires (optional)</label>
                <input
                  id="api-token-expires"
                  type="datetime-local"
                  value={tokenExpiresAt}
                  onChange={(event) => setTokenExpiresAt(event.target.value)}
                />
              </div>
              <button type="submit" disabled={busy === "token"}>Create token</button>
            </form>
            {newToken?.token ? (
              <p className="muted" role="status">
                Copy this token now. It will not be shown again: <code>{newToken.token}</code>
              </p>
            ) : null}
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Name</th><th>Prefix</th><th>Access</th><th>Status</th><th>Expires</th><th>Last used</th><th>Usage</th><th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {tokens.map((token) => {
                    const expired =
                      !token.revoked_at &&
                      Boolean(token.expires_at) &&
                      new Date(token.expires_at as string).getTime() <= Date.now();
                    const statusLabel = token.revoked_at
                      ? "Revoked"
                      : expired || token.status === "expired"
                        ? "Expired"
                        : "Active";
                    return (
                      <tr key={token.id}>
                        <td>{token.name}</td>
                        <td>{token.prefix}</td>
                        <td>{token.scopes.join(", ")}</td>
                        <td>{statusLabel}</td>
                        <td>
                          {token.expires_at
                            ? new Date(token.expires_at).toLocaleString()
                            : "Never"}
                          {token.expiry_reminder_sent_at ? (
                            <div className="muted">Reminder sent</div>
                          ) : null}
                        </td>
                        <td>{token.last_used_at ? new Date(token.last_used_at).toLocaleString() : "Never"}</td>
                        <td>
                          {token.request_count ?? 0} requests
                          {token.error_count ? `, ${token.error_count} errors` : ""}
                          <div className="muted">
                            {token.rate_limit_per_minute
                              ? `${token.rate_limit_per_minute}/min limit`
                              : "Default limit"}
                          </div>
                        </td>
                        <td>
                          {token.revoked_at ? "—" : (
                            <>
                              <button
                                type="button"
                                className="secondary"
                                disabled={busy === token.id}
                                onClick={() =>
                                  handleUpdateTokenExpiry(
                                    token.id,
                                    new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString(),
                                  )
                                }
                              >
                                Extend 30 days
                              </button>{" "}
                              {token.expires_at ? (
                                <button
                                  type="button"
                                  className="secondary"
                                  disabled={busy === token.id}
                                  onClick={() => handleUpdateTokenExpiry(token.id, null)}
                                >
                                  Clear expiry
                                </button>
                              ) : null}{" "}
                              <button
                                type="button"
                                className="secondary"
                                disabled={busy === token.id}
                                onClick={() => handleRevokeToken(token.id)}
                              >
                                Revoke
                              </button>
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        );
      case "scheduled-reports":
        return (
          <section className="card">
            <h2>Scheduled reports</h2>
            <p>
              Exports:{" "}
                                <a href={`/api/v1/workspaces/${workspaceId}/reports/export/performance/`}>performance CSV</a>,{" "}
                      <a href={`/api/v1/workspaces/${workspaceId}/reports/export/trades/`}>trades CSV</a>,{" "}
                      <a href={`/api/v1/workspaces/${workspaceId}/reports/export/alerts/`}>alerts CSV</a>,{" "}
                      <a href={`/api/v1/workspaces/${workspaceId}/reports/export/performance/?export=json`}>performance JSON</a>,{" "}
                      <a href={`/api/v1/workspaces/${workspaceId}/reports/export/digest/?export=json`}>digest JSON</a>{" "}
              <button type="button" onClick={() => window.print()}>Print this page</button>
            </p>
            <form onSubmit={handleCreateReport}>
              <div className="field">
                <label htmlFor="report-name">Report name</label>
                <input id="report-name" value={reportName} onChange={(event) => setReportName(event.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="report-frequency">Report frequency</label>
                <select
                  id="report-frequency"
                  value={reportFrequency}
                  onChange={(event) => setReportFrequency(event.target.value)}
                >
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="report-recipients">Report recipients (comma separated)</label>
                <input
                  id="report-recipients"
                  value={reportRecipients}
                  onChange={(event) => setReportRecipients(event.target.value)}
                />
              </div>
              <button type="submit" disabled={busy === "report"}>Add scheduled report</button>
            </form>
            {reports.length > 0 ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Name</th><th>Frequency</th><th>Next run</th><th>Action</th></tr></thead>
                  <tbody>
                    {reports.map((report) => (
                      <tr key={report.id}>
                        <td>{report.name}</td>
                        <td>{report.frequency}</td>
                        <td>{report.next_run_at ? new Date(report.next_run_at).toLocaleString() : "—"}</td>
                        <td>
                          <button
                            type="button"
                            className="secondary"
                            disabled={busy === report.id}
                            onClick={() => handleRunReport(report.id)}
                          >
                            Send now
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </section>
        );
      default:
        return null;
    }
  }

  const sectionIds = [
    "service-health",
    "alert-actions",
    "incidents",
    "members",
    "sso",
    "api-tokens",
    "scheduled-reports",
  ];

  return (
    <>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {message ? (
        <p className="muted" role="status">
          {message}
        </p>
      ) : null}
      {section
        ? renderSection(section)
        : sectionIds.map((id) => (
            <Fragment key={id}>{renderSection(id)}</Fragment>
          ))}
    </>
  );
}
