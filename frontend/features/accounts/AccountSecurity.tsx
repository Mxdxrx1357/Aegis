"use client";

import { useState } from "react";
import type { FormEvent } from "react";

import { errorMessage } from "@/lib/api";
import {
  changePassword,
  disableTwoFactor,
  enableTwoFactor,
  setupTwoFactor,
} from "@/features/strategies/api";

type SetupData = {
  secret: string;
  otpauth_uri: string;
};

export default function AccountSecurity({
  enabled: initialEnabled,
}: {
  enabled: boolean;
}) {
  const [enabled, setEnabled] = useState(initialEnabled);
  const [setup, setSetup] = useState<SetupData | null>(null);
  const [code, setCode] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [password, setPassword] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function handleStart() {
    setBusy("start");
    setError(null);
    setMessage(null);
    setRecoveryCodes([]);
    try {
      const data = await setupTwoFactor();
      setSetup(data);
    } catch (startError) {
      setError(errorMessage(startError));
    } finally {
      setBusy(null);
    }
  }

  async function handleConfirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("confirm");
    setError(null);
    setMessage(null);
    try {
      const result = await enableTwoFactor(code.trim());
      setRecoveryCodes(result.recovery_codes);
      setEnabled(true);
      setSetup(null);
      setCode("");
      setMessage("Two-factor login is enabled. Save your recovery codes now.");
    } catch (confirmError) {
      setError(errorMessage(confirmError));
    } finally {
      setBusy(null);
    }
  }

  async function handleDisable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("disable");
    setError(null);
    setMessage(null);
    try {
      await disableTwoFactor(password);
      setEnabled(false);
      setSetup(null);
      setRecoveryCodes([]);
      setPassword("");
      setMessage("Two-factor login is disabled.");
    } catch (disableError) {
      setError(errorMessage(disableError));
    } finally {
      setBusy(null);
    }
  }

  async function handleChangePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    if (newPassword !== confirmPassword) {
      setError("The new passwords do not match.");
      return;
    }
    setBusy("change-password");
    try {
      await changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setMessage("Password changed. Your session stays signed in.");
    } catch (changeError) {
      setError(errorMessage(changeError));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="card">
      <h2>Account security</h2>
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

      {!enabled ? (
        <>
          <p className="muted">
            Two-factor login adds a 6-digit code from an authenticator app to
            your password.
          </p>
          {!setup ? (
            <button type="button" onClick={handleStart} disabled={busy === "start"}>
              {busy === "start" ? "Starting setup…" : "Start 2FA setup"}
            </button>
          ) : (
            <>
              <p>
                Secret: <code data-testid="totp-secret">{setup.secret}</code>
              </p>
              <p>
                Authenticator URI:{" "}
                <code data-testid="totp-uri">{setup.otpauth_uri}</code>
              </p>
              <form onSubmit={handleConfirm}>
                <div className="field">
                  <label htmlFor="security-code">Authentication code</label>
                  <input
                    id="security-code"
                    value={code}
                    onChange={(event) => setCode(event.target.value)}
                    autoComplete="one-time-code"
                    required
                  />
                </div>
                <button type="submit" disabled={busy === "confirm"}>
                  {busy === "confirm" ? "Checking code…" : "Confirm and enable 2FA"}
                </button>
              </form>
            </>
          )}
        </>
      ) : (
        <>
          <p className="muted">Two-factor login is enabled for your account.</p>
          <form onSubmit={handleDisable}>
            <div className="field">
              <label htmlFor="security-password">Current password</label>
              <input
                id="security-password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                required
              />
            </div>
            <button type="submit" disabled={busy === "disable"}>
              {busy === "disable" ? "Disabling…" : "Disable 2FA"}
            </button>
          </form>
        </>
      )}

      <h3>Change password</h3>
      <form onSubmit={handleChangePassword}>
        <div className="field">
          <label htmlFor="change-current-password">Current password</label>
          <input
            id="change-current-password"
            type="password"
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
            autoComplete="current-password"
            required
          />
        </div>
        <div className="field">
          <label htmlFor="change-new-password">New password</label>
          <input
            id="change-new-password"
            type="password"
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
            autoComplete="new-password"
            required
          />
        </div>
        <div className="field">
          <label htmlFor="change-confirm-password">Confirm new password</label>
          <input
            id="change-confirm-password"
            type="password"
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            autoComplete="new-password"
            required
          />
        </div>
        <button type="submit" disabled={busy === "change-password"}>
          {busy === "change-password" ? "Changing…" : "Change password"}
        </button>
      </form>

      {recoveryCodes.length > 0 ? (
        <div>
          <h3>Recovery codes</h3>
          <p className="muted">
            Save these recovery codes now. Each code works once if you lose your
            authenticator app.
          </p>
          <ul data-testid="recovery-codes">
            {recoveryCodes.map((item) => (
              <li key={item}>
                <code>{item}</code>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
