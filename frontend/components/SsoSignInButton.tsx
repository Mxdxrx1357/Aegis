"use client";

import { useState } from "react";

import { getSsoAuthorizeUrl } from "@/features/strategies/api";
import { errorMessage } from "@/lib/api";

export default function SsoSignInButton({
  workspaceSlug,
  provider,
}: {
  workspaceSlug: string;
  provider: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const label =
    provider === "microsoft" ? "Sign in with Microsoft" : "Sign in with single sign-on";

  async function handleClick() {
    setBusy(true);
    setError(null);
    try {
      const redirectUri = `${window.location.origin}/sso/callback`;
      const result = await getSsoAuthorizeUrl(workspaceSlug, redirectUri);
      window.location.assign(result.authorize_url);
    } catch (caught) {
      setError(errorMessage(caught));
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" className="secondary" onClick={handleClick} disabled={busy}>
        {busy ? "Redirecting…" : label}
      </button>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
    </>
  );
}
