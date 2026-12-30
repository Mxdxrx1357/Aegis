"use client";

import { useCallback, useEffect, useState } from "react";
import type { CSSProperties } from "react";

import { errorMessage } from "@/lib/api";

import {
  listExperimentVerifications,
  listExperiments,
  verifyExperiment,
} from "./api";
import type { Experiment, ExperimentVerification } from "./types";

function badgeStyle(tone: "muted" | "ok" | "danger"): CSSProperties {
  const colors = {
    muted: { color: "var(--muted)", background: "var(--code-bg)", border: "var(--border)" },
    ok: { color: "var(--ok)", background: "var(--ok-bg)", border: "var(--ok-border)" },
    danger: { color: "var(--danger)", background: "var(--danger-bg)", border: "var(--danger-border)" },
  }[tone];
  return {
    display: "inline-block",
    padding: "2px 8px",
    borderRadius: 999,
    border: `1px solid ${colors.border}`,
    background: colors.background,
    color: colors.color,
    fontSize: "0.78rem",
    fontWeight: 600,
    whiteSpace: "nowrap",
  };
}

function ReproducibilityBadge({
  verification,
}: {
  verification: ExperimentVerification | null;
}) {
  if (!verification) {
    return <span style={badgeStyle("muted")}>Not verified</span>;
  }
  if (verification.reproducible) {
    return <span style={badgeStyle("ok")}>Reproducible</span>;
  }
  return <span style={badgeStyle("danger")}>Drift detected</span>;
}

function formatWhen(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export default function ExperimentsPanel({ workspaceId }: { workspaceId: string }) {
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [history, setHistory] = useState<ExperimentVerification[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifyMessage, setVerifyMessage] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [verifyBusy, setVerifyBusy] = useState(false);

  const loadExperiments = useCallback(
    async (preferred?: string) => {
      if (!workspaceId) return;
      try {
        const rows = await listExperiments(workspaceId);
        setExperiments(rows);
        setLoadError(null);
        setSelectedId((current) => {
          const wanted = preferred ?? current;
          if (wanted && rows.some((row) => row.id === wanted)) return wanted;
          return rows[0]?.id ?? "";
        });
      } catch (error) {
        setLoadError(errorMessage(error));
      }
    },
    [workspaceId],
  );

  useEffect(() => {
    setSelectedId("");
    setHistory([]);
    setVerifyMessage(null);
    setVerifyError(null);
    setLoadError(null);
    void loadExperiments("");
  }, [loadExperiments]);

  useEffect(() => {
    if (!workspaceId || !selectedId) {
      setHistory([]);
      return;
    }
    let cancelled = false;
    setHistoryLoading(true);
    listExperimentVerifications(workspaceId, selectedId)
      .then((rows) => {
        if (!cancelled) {
          setHistory(rows);
          setHistoryError(null);
        }
      })
      .catch((error) => {
        if (!cancelled) setHistoryError(errorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [workspaceId, selectedId]);

  if (!workspaceId) {
    return null;
  }

  const selected = experiments.find((item) => item.id === selectedId) ?? null;
  const exportBase = selected
    ? `/api/v1/workspaces/${workspaceId}/backtests/experiments/${selected.id}/export/`
    : "";
  const metricsEntries = selected ? Object.entries(selected.metrics ?? {}) : [];

  async function handleVerify() {
    if (!selected) return;
    setVerifyBusy(true);
    setVerifyError(null);
    setVerifyMessage(null);
    try {
      const result = await verifyExperiment(workspaceId, selected.id);
      setVerifyMessage(
        result.reproducible
          ? "Pinned result reproduced."
          : `Drift detected${result.reason ? `: ${result.reason}` : "."}`,
      );
      await loadExperiments(selected.id);
      const rows = await listExperimentVerifications(workspaceId, selected.id);
      setHistory(rows);
      setHistoryError(null);
    } catch (error) {
      setVerifyError(errorMessage(error));
    } finally {
      setVerifyBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Research experiments</h2>
      {loadError ? (
        <p className="error" role="alert">
          {loadError}
        </p>
      ) : null}
      {experiments.length === 0 ? (
        <p className="muted">
          No registered experiments in this workspace yet.
        </p>
      ) : (
        experiments.map((experiment) => (
          <button
            key={experiment.id}
            type="button"
            className={`list-item${selectedId === experiment.id ? " selected" : ""}`}
            onClick={() => {
              setSelectedId(experiment.id);
              setVerifyMessage(null);
              setVerifyError(null);
            }}
          >
            <span
              style={{
                display: "flex",
                justifyContent: "space-between",
                gap: 8,
                alignItems: "center",
                flexWrap: "wrap",
              }}
            >
              <strong>
                {experiment.name ||
                  `${experiment.kind} ${experiment.fingerprint.slice(0, 12)}`}
              </strong>
              <ReproducibilityBadge
                verification={experiment.last_verification}
              />
            </span>{" "}
            <span className="muted">
              {experiment.kind} / {experiment.state} / fingerprint{" "}
              {experiment.fingerprint.slice(0, 12)}
            </span>
          </button>
        ))
      )}

      {selected ? (
        <>
          <h3>{selected.name || "Experiment"}</h3>
          {selected.hypothesis ? (
            <p className="muted">{selected.hypothesis}</p>
          ) : null}
          <p className="muted">
            Kind: {selected.kind} / State: {selected.state} / Engine:{" "}
            {selected.engine_version || "unknown"} / Data hash:{" "}
            {selected.data_hash || "unknown"}
          </p>
          <p className="muted">
            Fingerprint: <code>{selected.fingerprint}</code>
          </p>
          {metricsEntries.length > 0 ? (
            <pre
              style={{
                overflowX: "auto",
                background: "var(--code-bg)",
                padding: 8,
                borderRadius: 6,
                fontSize: "0.8rem",
              }}
            >
              {JSON.stringify(selected.metrics, null, 2)}
            </pre>
          ) : (
            <p className="muted">No result metrics pinned yet.</p>
          )}

          <div className="row">
            <button
              type="button"
              onClick={handleVerify}
              disabled={verifyBusy}
            >
              {verifyBusy ? "Rerunning and verifying..." : "Rerun and verify"}
            </button>
            <a href={exportBase} download>
              Export JSON bundle
            </a>
            <a href={`${exportBase}?format=csv`} download>
              Export runs CSV
            </a>
          </div>
          {verifyError ? (
            <p className="error" role="alert">
              {verifyError}
            </p>
          ) : null}
          {verifyMessage ? (
            <div
              className={selected.last_verification?.reproducible ? "notice" : "error"}
              role="status"
            >
              {verifyMessage}
            </div>
          ) : null}

          <h3>Verification history</h3>
          {historyError ? (
            <p className="error" role="alert">
              {historyError}
            </p>
          ) : null}
          {historyLoading && history.length === 0 ? (
            <p className="muted">Loading verification history...</p>
          ) : history.length === 0 ? (
            <p className="muted">
              This experiment has not been verified yet. Run a verification to
              store its first report.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Verified at</th>
                    <th>Result</th>
                    <th>Changed fields</th>
                    <th>Data / engine</th>
                    <th>Verified by</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {history.map((row) => (
                    <tr key={row.id}>
                      <td>{formatWhen(row.created_at)}</td>
                      <td>
                        <span
                          style={badgeStyle(row.reproducible ? "ok" : "danger")}
                        >
                          {row.reproducible ? "Reproducible" : "Drift detected"}
                        </span>
                      </td>
                      <td>
                        {row.changed_fields.length > 0
                          ? row.changed_fields.join(", ")
                          : "-"}
                      </td>
                      <td>
                        {row.data_changed ? "data changed" : "data ok"};{" "}
                        {row.engine_changed ? "engine changed" : "engine ok"}
                      </td>
                      <td>
                        {row.verified_by_id
                          ? row.verified_by_id.slice(0, 8)
                          : "system"}
                      </td>
                      <td>{row.report.reason || "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}