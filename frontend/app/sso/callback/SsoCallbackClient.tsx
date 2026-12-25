"use client";

import Page from "@/components/Page";
import { useEffect, useState } from "react";

import { completeSsoCallback } from "@/features/strategies/api";
import { errorMessage } from "@/lib/api";

export default function SsoCallbackClient() {
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const providerError = params.get("error_description") || params.get("error");
    if (providerError) {
      setError(`The identity provider rejected the sign-in: ${providerError}`);
      return;
    }
    const code = params.get("code") || "";
    const state = params.get("state") || "";
    if (!code || !state) {
      setError("The sign-in response is missing a code or state.");
      return;
    }
    completeSsoCallback(code, state)
      .then(() => {
        window.location.replace("/");
      })
      .catch((caught) => setError(errorMessage(caught)));
  }, []);

  return (
    <Page>
      <section className="card">
        <h2>Single sign-on</h2>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : (
          <p className="muted">Completing sign-in…</p>
        )}
        <p>
          <a href="/">Back to sign in</a>
        </p>
      </section>
    </Page>
  );
}
