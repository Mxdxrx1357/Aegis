"use client";

import { useEffect, useState } from "react";

import { errorMessage } from "@/lib/api";

import {
  createBacktestShareLink,
  listShareLinks,
  revokeShareLink,
} from "./api";
import type { ShareLink } from "./types";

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
  const [links, setLinks] = useState<ShareLink[]>([]);
  const [url, setUrl] = useState<string | null>(null);
  const [urlLinkId, setUrlLinkId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!workspaceId || !backtestRunId) return;
    let active = true;
    listShareLinks(workspaceId, backtestRunId)
      .then((list) => {
        if (active) setLinks(list);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [workspaceId, backtestRunId]);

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
      setLinks((current) => [
        link,
        ...current.filter((item) => item.id !== link.id),
      ]);
      setUrl(link.path ? `${window.location.origin}${link.path}` : null);
      setUrlLinkId(link.id);
    } catch (err) {
      setError(errorMessage(err));
      setUrl(null);
      setUrlLinkId(null);
    } finally {
      setBusy(false);
    }
  }

  async function handleRevoke(linkId: string) {
    setError(null);
    try {
      await revokeShareLink(workspaceId, linkId);
      setLinks((current) => current.filter((item) => item.id !== linkId));
      if (urlLinkId === linkId) {
        setUrl(null);
        setUrlLinkId(null);
      }
    } catch (err) {
      setError(errorMessage(err));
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
      {links.length > 0 ? (
        <ul className="share-link-list">
          {links.map((link) => (
            <li key={link.id}>
              <span className="muted">
                {link.section || "Backtest run"} · expires{" "}
                {new Date(link.expires_at).toLocaleString()}
              </span>{" "}
              {url && urlLinkId === link.id ? (
                <button
                  type="button"
                  className="secondary"
                  onClick={handleCopy}
                >
                  {copied ? "Copied" : "Copy"}
                </button>
              ) : null}{" "}
              <button
                type="button"
                className="secondary"
                onClick={() => handleRevoke(link.id)}
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
