"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import SsoSignInButton from "@/components/SsoSignInButton";
import {
  discoverSso,
  getWorkspaceSsoSettings,
  listWorkspaces,
} from "@/features/strategies/api";
import type { Session } from "@/hooks/useSession";
import type {
  SsoDiscoveryMatch,
  Workspace,
} from "@/features/strategies/types";
import { errorMessage } from "@/lib/api";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (options: Record<string, unknown>) => void;
          renderButton: (element: HTMLElement, options: Record<string, unknown>) => void;
        };
      };
    };
  }
}

export default function SignInCard({ session }: { session: Session }) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [workspaceSlug, setWorkspaceSlug] = useState("");
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [clientId, setClientId] = useState("");
  const [provider, setProvider] = useState<string>("");
  const [ssoMatches, setSsoMatches] = useState<SsoDiscoveryMatch[]>([]);
  const [ssoMessage, setSsoMessage] = useState<string | null>(null);
  const [ssoBusy, setSsoBusy] = useState(false);
  const buttonRef = useRef<HTMLDivElement | null>(null);
  const isSignup = mode === "signup";

  useEffect(() => {
    listWorkspaces().then(setWorkspaces).catch(() => setWorkspaces([]));
  }, []);

  useEffect(() => {
    const match = ssoMatches.find((item) => item.workspace_slug === workspaceSlug);
    if (match) {
      setProvider(match.provider || "");
      setClientId(match.provider === "google" ? match.client_id || "" : "");
      return;
    }
    const workspace = workspaces.find((item) => item.slug === workspaceSlug);
    if (!workspace) {
      setClientId("");
      setProvider("");
      return;
    }
    getWorkspaceSsoSettings(workspace.id)
      .then((settings) => {
        setProvider(settings.provider || "");
        setClientId(settings.provider === "google" ? settings.client_id || "" : "");
      })
      .catch(() => {
        setProvider("");
        setClientId("");
      });
  }, [workspaceSlug, workspaces, ssoMatches]);

  async function handleDiscoverSso() {
    setSsoBusy(true);
    setSsoMessage(null);
    try {
      const result = await discoverSso(session.email);
      setSsoMatches(result.matches);
      if (result.matches.length === 0) {
        setSsoMessage(`No workspace single sign-on uses ${result.domain}.`);
        return;
      }
      setWorkspaceSlug(result.matches[0].workspace_slug);
      setSsoMessage(
        result.matches.length > 1
          ? `Found ${result.matches.length} workspaces for ${result.domain}. Select one below.`
          : `Found single sign-on for ${result.domain}.`,
      );
    } catch (caught) {
      setSsoMatches([]);
      setSsoMessage(errorMessage(caught));
    } finally {
      setSsoBusy(false);
    }
  }

  useEffect(() => {
    if (!clientId || provider !== "google" || !buttonRef.current) return;
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => {
      window.google?.accounts.id.initialize({
        client_id: clientId,
        callback: (response: { credential?: string }) => {
          if (response.credential) {
            session.handleGoogleLogin(response.credential, workspaceSlug);
          }
        },
      });
      if (buttonRef.current) {
        window.google?.accounts.id.renderButton(buttonRef.current, {
          theme: "outline",
          size: "large",
          text: "signin_with",
        });
      }
    };
    document.head.appendChild(script);
    return () => {
      script.remove();
    };
  }, [clientId, provider, workspaceSlug, session]);

  if (session.twoFactorChallenge) {
    return (
      <section className="card auth-card">
        <h2>Two-factor login</h2>
        <form onSubmit={session.handleTwoFactorLogin}>
          {session.authError ? (
            <p className="error" role="alert">
              {session.authError}
            </p>
          ) : null}
          <p className="muted">Enter the 6-digit code from your authenticator app or a recovery code.</p>
          <div className="field">
            <label htmlFor="two-factor-code">Authentication code</label>
            <input
              id="two-factor-code"
              value={session.twoFactorCode}
              onChange={(event) => session.setTwoFactorCode(event.target.value)}
              autoComplete="one-time-code"
              required
            />
          </div>
          <button type="submit" disabled={session.busy === "login"}>
            {session.busy === "login" ? "Checking code…" : "Verify and sign in"}
          </button>
        </form>
      </section>
    );
  }

  return (
    <section className="card auth-card">
      <h2>{isSignup ? "Create account" : "Sign in"}</h2>
      <form onSubmit={isSignup ? session.handleSignup : session.handleLogin}>
        {session.authError ? (
          <p className="error" role="alert">
            {session.authError}
          </p>
        ) : null}
        {isSignup ? (
          <div className="field">
            <label htmlFor="full-name">Full name (optional)</label>
            <input
              id="full-name"
              value={session.fullName}
              onChange={(event) => session.setFullName(event.target.value)}
              autoComplete="name"
            />
          </div>
        ) : null}
        <div className="field">
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            value={session.email}
            onChange={(event) => session.setEmail(event.target.value)}
            autoComplete="email"
            required
          />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            value={session.password}
            onChange={(event) => session.setPassword(event.target.value)}
            autoComplete={isSignup ? "new-password" : "current-password"}
            required
          />
        </div>
        <button type="submit" disabled={session.busy === "login" || session.busy === "signup"}>
          {isSignup
            ? session.busy === "signup"
              ? "Creating account…"
              : "Create account"
            : session.busy === "login"
              ? "Signing in…"
              : "Sign in"}
        </button>{" "}
        <button
          type="button"
          className="secondary"
          onClick={() => setMode(isSignup ? "login" : "signup")}
        >
          {isSignup ? "I already have an account" : "Create a new account"}
        </button>
        {!isSignup ? (
          <p className="muted">
            <Link href="/reset-password">Forgot password?</Link>
          </p>
        ) : null}
      </form>
      {!isSignup ? (
        <details className="auth-sso">
          <summary>Sign in with single sign-on (for teams)</summary>
          <p className="field-hint">
            Used when your team signs in through its own identity provider.
            Ask your workspace admin for the workspace name.
          </p>
          <div className="field">
          <label htmlFor="workspace-slug">Workspace name or slug</label>
          <input
            id="workspace-slug"
            value={workspaceSlug}
            onChange={(event) => setWorkspaceSlug(event.target.value)}
          />
          <button
            type="button"
            className="secondary"
            onClick={handleDiscoverSso}
            disabled={ssoBusy || !session.email.includes("@")}
          >
            {ssoBusy ? "Finding single sign-on…" : "Find single sign-on for my email"}
          </button>
          {ssoMatches.length > 1 ? (
            <div className="field">
              <label htmlFor="sso-workspace-match">Workspace</label>
              <select
                id="sso-workspace-match"
                value={workspaceSlug}
                onChange={(event) => setWorkspaceSlug(event.target.value)}
              >
                {ssoMatches.map((match) => (
                  <option key={match.workspace_id} value={match.workspace_slug}>
                    {match.workspace_name} ({match.provider})
                  </option>
                ))}
              </select>
            </div>
          ) : null}
          {ssoMessage ? (
            <p className="muted" role="status">
              {ssoMessage}
            </p>
          ) : null}
          {provider === "microsoft" || provider === "oidc" || provider === "okta" ? (
            <SsoSignInButton workspaceSlug={workspaceSlug} provider={provider} />
          ) : null}
          <div ref={buttonRef} />
          </div>
        </details>
      ) : null}
    </section>
  );
}