"use client";

import Page from "@/components/Page";
import Link from "next/link";
import { useEffect, useState } from "react";

import {
  acceptWorkspaceInvitation,
  lookupWorkspaceInvitation,
} from "@/features/operations/api";
import type { InvitationDetails } from "@/features/operations/types";
import { getMe } from "@/features/strategies/api";
import { errorMessage } from "@/lib/api";

export default function AcceptInvitePage() {
  const [token, setToken] = useState("");
  const [details, setDetails] = useState<InvitationDetails | null>(null);
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [joined, setJoined] = useState<string | null>(null);
  const [message, setMessage] = useState("Checking invitation…");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const value = new URLSearchParams(window.location.search).get("token") ?? "";
    setToken(value);
    if (!value) {
      setError("This invitation link has no token.");
      setMessage("");
      return;
    }
    lookupWorkspaceInvitation(value)
      .then((invitation) => {
        setDetails(invitation);
        setMessage("");
        window.sessionStorage.setItem("aegisPendingInviteToken", value);
      })
      .catch((caught) => {
        window.sessionStorage.removeItem("aegisPendingInviteToken");
        setError(errorMessage(caught));
        setMessage("");
      });
    getMe()
      .then(() => setSignedIn(true))
      .catch(() => setSignedIn(false));
  }, []);

  async function handleAccept() {
    setBusy(true);
    setError(null);
    try {
      const result = await acceptWorkspaceInvitation(token);
      window.sessionStorage.removeItem("aegisPendingInviteToken");
      setJoined(result.workspace.name);
      setMessage(
        `You joined ${result.workspace.name} as ${result.membership.role.charAt(0).toUpperCase()}${result.membership.role.slice(1)}.`,
      );
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Page>
      <section className="card auth-card">
        <h2>Workspace invitation</h2>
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
        {details && !joined ? (
          <>
            <p>
              <strong>{details.workspace_name}</strong> invited{" "}
              <strong>{details.email}</strong> to join as{" "}
              <strong>
                {details.role.charAt(0).toUpperCase() + details.role.slice(1)}
              </strong>
              .
            </p>
            <p className="muted">
              The invitation expires{" "}
              {new Date(details.expires_at).toLocaleString()}.
            </p>
            {signedIn === false ? (
              <p>
                Sign in or create an account with{" "}
                <strong>{details.email}</strong>, then open this invitation
                link again. <Link href="/">Go to sign in</Link>
              </p>
            ) : null}
            {signedIn === true ? (
              <button type="button" onClick={handleAccept} disabled={busy}>
                {busy ? "Joining…" : "Accept invitation"}
              </button>
            ) : null}
          </>
        ) : null}
        {joined ? (
          <p>
            <Link href="/operations">Open workspace operations</Link>
          </p>
        ) : (
          <p>
            <Link href="/">
              {signedIn === true ? "Back to Aegis" : "Back to sign in"}
            </Link>
          </p>
        )}
      </section>
    </Page>
  );
}
