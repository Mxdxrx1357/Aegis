"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import SsoSignInButton from "@/components/SsoSignInButton";
import { getWorkspaceSsoSettings, listWorkspaces } from "@/features/strategies/api";
import type { Session } from "@/hooks/useSession";
import type { Workspace } from "@/features/strategies/types";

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
  const buttonRef = useRef<HTMLDivElement | null>(null);
  const isSignup = mode === "signup";

  useEffect(() => {
    listWorkspaces().then(setWorkspaces).catch(() => setWorkspaces([]));
  }, []);

  useEffect(() => {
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
  }, [workspaceSlug, workspaces]);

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
      <section className="card">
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
    <section className="card">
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
        <div className="field">
          <label htmlFor="workspace-slug">Workspace slug for SSO</label>
          <input
            id="workspace-slug"
            value={workspaceSlug}
            onChange={(event) => setWorkspaceSlug(event.target.value)}
          />
          {provider === "microsoft" || provider === "oidc" || provider === "okta" ? (
            <SsoSignInButton workspaceSlug={workspaceSlug} provider={provider} />
          ) : null}
          <div ref={buttonRef} />
        </div>
      ) : null}
    </section>
  );
}