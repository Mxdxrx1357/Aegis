"use client";

import { useState } from "react";

import { errorMessage } from "@/lib/api";

import { createBacktestShareLink } from "./api";

const EXPIRY_OPTIONS = [
  { days: 1, label: "1 day" },
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
];

type Props = {
  workspaceId: string;
  backtestRunId: string;
};

export default function ShareLinkButton({ workspaceId, backtestRunId }: Props) {
  const [expiresInDays, setExpiresInDays] = useState(7);
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  async function handleCreate() {
    setBusy(true);
    setError(null);
    setCopied(false);
    try {
      const link = await createBacktestShareLink(
        workspaceId,
        backtestRunId,
        expiresInDays,
      );
      setUrl(link.path ? `${window.location.origin}${link.path}` : null);
    } catch (err) {
      setError(errorMessage(err));
      setUrl(null);
    } finally {
      setBusy(false);
    }
  }

  async function handleCopy() {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="share-link">
      <div className="row">
        <div className="field">
          <label htmlFor={`share-expiry-${backtestRunId}`}>Link expires in</label>
          <select
            id={`share-expiry-${backtestRunId}`}
            value={expiresInDays}
            onChange={(event) => setExpiresInDays(Number(event.target.value))}
          >
            {EXPIRY_OPTIONS.map((option) => (
              <option key={option.days} value={option.days}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <button type="button" onClick={handleCreate} disabled={busy}>
            {busy ? "Creating…" : "Share link"}
          </button>
        </div>
      </div>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {url ? (
        <div className="row">
          <input
            aria-label="Share link"
            readOnly
            value={url}
            id={`share-url-${backtestRunId}`}
          />
          <button type="button" className="secondary" onClick={handleCopy}>
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      ) : null}
    </div>
  );
}
