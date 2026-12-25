"use client";

import Page from "@/components/Page";
import Link from "next/link";
import { useState } from "react";
import type { FormEvent } from "react";

import AppHeader from "@/components/AppHeader";
import { confirmPasswordReset, requestPasswordReset } from "@/features/strategies/api";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";

type Props = {
  uid: string;
  token: string;
};

export default function ResetPasswordPage({ uid, token }: Props) {
  const session = useSession();
  const hasToken = Boolean(uid && token);
  const [email, setEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);

  async function handleRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await requestPasswordReset(email);
      setMessage(result.detail);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await confirmPasswordReset(uid, token, newPassword);
      setMessage(result.detail);
      setNewPassword("");
      setConfirmed(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Page>
      <AppHeader
        title="Reset password"
        user={session.user}
        onSignOut={session.handleLogout}
        signingOut={session.busy === "logout"}
      />
      <section className="card">
        <h2>{hasToken ? "Set a new password" : "Forgot password"}</h2>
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
        {hasToken ? (
          confirmed ? null : (
            <form onSubmit={handleConfirm}>
              <div className="field">
                <label htmlFor="reset-password">New password</label>
                <input
                  id="reset-password"
                  type="password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  autoComplete="new-password"
                  required
                />
              </div>
              <button type="submit" disabled={busy}>
                {busy ? "Saving…" : "Set new password"}
              </button>
            </form>
          )
        ) : (
          <form onSubmit={handleRequest}>
            <p className="muted">
              Enter your account email. We will send a link to set a new
              password.
            </p>
            <div className="field">
              <label htmlFor="reset-email">Email</label>
              <input
                id="reset-email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
                required
              />
            </div>
            <button type="submit" disabled={busy}>
              {busy ? "Sending…" : "Send reset link"}
            </button>
          </form>
        )}
        <p className="muted">
          <Link href="/">Back to sign in</Link>
        </p>
      </section>
    </Page>
  );
}
