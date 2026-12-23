"use client";

import Link from "next/link";
import { useState } from "react";

import type { Session } from "@/hooks/useSession";

export default function SignInCard({ session }: { session: Session }) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [googleToken, setGoogleToken] = useState("");
  const [googleWorkspace, setGoogleWorkspace] = useState("");
  const isSignup = mode === "signup";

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
        <div className="field">
          <label htmlFor="google-token">Google ID token</label>
          <input
            id="google-token"
            value={googleToken}
            onChange={(event) => setGoogleToken(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="google-workspace">Workspace slug</label>
          <input
            id="google-workspace"
            value={googleWorkspace}
            onChange={(event) => setGoogleWorkspace(event.target.value)}
          />
        </div>
        <button
          type="button"
          onClick={() => session.handleGoogleLogin(googleToken, googleWorkspace)}
          disabled={session.busy === "google"}
        >
          {session.busy === "google" ? "Signing in…" : "Sign in with Google"}
        </button>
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
    </section>
  );
}
