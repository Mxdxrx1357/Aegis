"use client";

import type { Session } from "@/hooks/useSession";

export default function SignInCard({ session }: { session: Session }) {
  return (
    <section className="card">
      <h2>Sign in</h2>
      <form onSubmit={session.handleLogin}>
        {session.authError ? (
          <p className="error" role="alert">
            {session.authError}
          </p>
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
            autoComplete="current-password"
            required
          />
        </div>
        <button type="submit" disabled={session.busy === "login"}>
          {session.busy === "login" ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </section>
  );
}
