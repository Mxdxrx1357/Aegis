"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import AppHeader from "@/components/AppHeader";
import SignInCard from "@/components/SignInCard";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";

import {
  createStrategy,
  createVersion,
  createWorkspace,
  listStrategies,
  listVersions,
  listWorkspaces,
  runVersion,
} from "./api";
import type { Strategy, StrategyVersion, Workspace } from "./types";

const SAMPLE_CODE =
  "def generate_signals(prices, parameters):\n    return [0] * len(prices)\n";

function parseObject(raw: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(raw);
  if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Parameters must be a JSON object.");
  }
  return parsed as Record<string, unknown>;
}

function parsePrices(raw: string): number[] {
  const parts = raw.split(/[\s,]+/).filter(Boolean);
  const prices = parts.map(Number);
  if (prices.length === 0 || prices.some((value) => !Number.isFinite(value))) {
    throw new Error("Enter a comma-separated list of numbers.");
  }
  return prices;
}

export default function StrategiesPage() {
  const session = useSession();
  const { user, checking: checkingSession } = session;
  const [busy, setBusy] = useState<string | null>(null);

  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("");
  const [versions, setVersions] = useState<StrategyVersion[]>([]);
  const [versionId, setVersionId] = useState("");
  const [loadError, setLoadError] = useState<string | null>(null);

  const [code, setCode] = useState(SAMPLE_CODE);
  const [parametersText, setParametersText] = useState("{}");
  const [createError, setCreateError] = useState<string | null>(null);
  const [workspaceName, setWorkspaceName] = useState("");
  const [strategyName, setStrategyName] = useState("");
  const [strategyDescription, setStrategyDescription] = useState("");

  const [pricesText, setPricesText] = useState("100, 101, 102, 103, 104");
  const [runParametersText, setRunParametersText] = useState("");
  const [runError, setRunError] = useState<string | null>(null);
  const [signals, setSignals] = useState<number[] | null>(null);

  useEffect(() => {
    if (!user) {
      setWorkspaces([]);
      setWorkspaceId("");
      return;
    }
    let active = true;
    setLoadError(null);
    listWorkspaces()
      .then((list) => {
        if (!active) return;
        setWorkspaces(list);
        setWorkspaceId((current) =>
          list.some((item) => item.id === current)
            ? current
            : (list[0]?.id ?? ""),
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => {
    setStrategies([]);
    setStrategyId("");
    if (!user || !workspaceId) return;
    let active = true;
    listStrategies(workspaceId)
      .then((list) => {
        if (!active) return;
        setStrategies(list);
        setStrategyId((current) =>
          list.some((item) => item.id === current)
            ? current
            : (list[0]?.id ?? ""),
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId]);

  useEffect(() => {
    setVersions([]);
    setVersionId("");
    setSignals(null);
    setRunError(null);
    if (!user || !workspaceId || !strategyId) return;
    let active = true;
    listVersions(workspaceId, strategyId)
      .then((list) => {
        if (!active) return;
        setVersions(list);
        setVersionId((current) =>
          list.some((item) => item.id === current)
            ? current
            : (list[0]?.id ?? ""),
        );
      })
      .catch((error) => {
        if (active) setLoadError(errorMessage(error));
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, strategyId]);

  async function handleCreateWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceName.trim()) return;
    setBusy("workspace");
    setLoadError(null);
    try {
      const created = await createWorkspace(workspaceName.trim());
      setWorkspaces((current) => [...current, created]);
      setWorkspaceId(created.id);
      setWorkspaceName("");
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateStrategy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId || !strategyName.trim()) return;
    setBusy("strategy");
    setLoadError(null);
    try {
      const created = await createStrategy(
        workspaceId,
        strategyName.trim(),
        strategyDescription.trim(),
      );
      setStrategies((current) => [...current, created]);
      setStrategyId(created.id);
      setStrategyName("");
      setStrategyDescription("");
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("create");
    setCreateError(null);
    try {
      const parameters = parseObject(parametersText);
      const created = await createVersion(
        workspaceId,
        strategyId,
        code,
        parameters,
      );
      setVersions((current) => [created, ...current]);
      setVersionId(created.id);
      setSignals(null);
      setRunError(null);
    } catch (error) {
      setCreateError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!versionId) return;
    setBusy("run");
    setRunError(null);
    setSignals(null);
    try {
      const prices = parsePrices(pricesText);
      const parameters = runParametersText.trim()
        ? parseObject(runParametersText)
        : undefined;
      const result = await runVersion(
        workspaceId,
        strategyId,
        versionId,
        prices,
        parameters,
      );
      setSignals(result.signals);
    } catch (error) {
      setRunError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  const selectedStrategy = strategies.find((item) => item.id === strategyId);
  const selectedVersion = versions.find((item) => item.id === versionId);

  return (
    <main className="page">
      <AppHeader
        title="Strategies"
        user={user}
        onSignOut={session.handleLogout}
        signingOut={session.busy === "logout"}
      />

      {checkingSession ? (
        <p className="muted">Checking session…</p>
      ) : !user ? (
        <SignInCard session={session} />
      ) : (
        <>
          {loadError ? (
            <p className="error" role="alert">
              {loadError}
            </p>
          ) : null}
          <section className="card">
            <h2>New workspace</h2>
            <form onSubmit={handleCreateWorkspace} className="row">
              <div className="field grow">
                <label htmlFor="workspace-name">Workspace name</label>
                <input
                  id="workspace-name"
                  value={workspaceName}
                  onChange={(event) => setWorkspaceName(event.target.value)}
                  required
                />
              </div>
              <div className="field">
                <button type="submit" disabled={busy === "workspace"}>
                  {busy === "workspace" ? "Creating…" : "Create workspace"}
                </button>
              </div>
            </form>
          </section>

          {workspaces.length === 0 ? (
            <section className="card">
              <p className="muted">
                Create your first workspace above to add strategies.
              </p>
            </section>
          ) : (
            <>
              <section className="card">
                <div className="field">
                  <label htmlFor="workspace">Workspace</label>
                  <select
                    id="workspace"
                    value={workspaceId}
                    onChange={(event) => setWorkspaceId(event.target.value)}
                  >
                    {workspaces.map((workspace) => (
                      <option key={workspace.id} value={workspace.id}>
                        {workspace.name} ({workspace.role})
                      </option>
                    ))}
                  </select>
                </div>
              </section>

              <section className="card">
                <h2>Strategies</h2>
                <form onSubmit={handleCreateStrategy} className="row">
                  <div className="field grow">
                    <label htmlFor="strategy-name">New strategy name</label>
                    <input
                      id="strategy-name"
                      value={strategyName}
                      onChange={(event) => setStrategyName(event.target.value)}
                      required
                    />
                  </div>
                  <div className="field grow">
                    <label htmlFor="strategy-description">
                      Description (optional)
                    </label>
                    <input
                      id="strategy-description"
                      value={strategyDescription}
                      onChange={(event) =>
                        setStrategyDescription(event.target.value)
                      }
                    />
                  </div>
                  <div className="field">
                    <button type="submit" disabled={busy === "strategy"}>
                      {busy === "strategy" ? "Creating…" : "Create strategy"}
                    </button>
                  </div>
                </form>
                {strategies.length === 0 ? (
                  <p className="muted">
                    No strategies in this workspace yet.
                  </p>
                ) : (
                  strategies.map((strategy) => (
                    <button
                      key={strategy.id}
                      type="button"
                      className={`list-item${
                        strategy.id === strategyId ? " selected" : ""
                      }`}
                      onClick={() => setStrategyId(strategy.id)}
                    >
                      <strong>{strategy.name}</strong>
                      {strategy.description ? (
                        <span className="muted"> — {strategy.description}</span>
                      ) : null}
                    </button>
                  ))
                )}
              </section>

              {selectedStrategy ? (
                <>
                  <section className="card">
                    <h2>Versions</h2>
                    {versions.length === 0 ? (
                      <p className="muted">
                        No versions yet. Create the first version below.
                      </p>
                    ) : (
                      versions.map((version) => (
                        <div
                          key={version.id}
                          className={`version-card${
                            version.id === versionId ? " selected" : ""
                          }`}
                        >
                          <div className="version-head">
                            <strong>Version {version.version}</strong>
                            <button
                              type="button"
                              className="secondary"
                              onClick={() => {
                                setVersionId(version.id);
                                setSignals(null);
                                setRunError(null);
                              }}
                            >
                              {version.id === versionId
                                ? "Selected for run"
                                : "Select for run"}
                            </button>
                          </div>
                          <p className="muted">
                            Created{" "}
                            {new Date(version.created_at).toLocaleString()}
                          </p>
                          <pre>{version.code}</pre>
                          <p className="muted">
                            Parameters: {JSON.stringify(version.parameters)}
                          </p>
                        </div>
                      ))
                    )}
                  </section>

                  <section className="card">
                    <h2>New version</h2>
                    <form onSubmit={handleCreateVersion}>
                      {createError ? (
                        <p className="error" role="alert">
                          {createError}
                        </p>
                      ) : null}
                      <div className="field">
                        <label htmlFor="code">Code</label>
                        <textarea
                          id="code"
                          rows={7}
                          value={code}
                          onChange={(event) => setCode(event.target.value)}
                          spellCheck={false}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="parameters">
                          Parameters (JSON object)
                        </label>
                        <textarea
                          id="parameters"
                          rows={3}
                          value={parametersText}
                          onChange={(event) =>
                            setParametersText(event.target.value)
                          }
                          spellCheck={false}
                        />
                      </div>
                      <button type="submit" disabled={busy === "create"}>
                        {busy === "create"
                          ? "Creating…"
                          : "Create version"}
                      </button>
                    </form>
                  </section>

                  {selectedVersion ? (
                    <section className="card">
                      <h2>Run version {selectedVersion.version}</h2>
                      <form onSubmit={handleRun}>
                        {runError ? (
                          <p className="error" role="alert">
                            {runError}
                          </p>
                        ) : null}
                        <div className="field">
                          <label htmlFor="prices">
                            Prices (comma-separated numbers)
                          </label>
                          <input
                            id="prices"
                            value={pricesText}
                            onChange={(event) =>
                              setPricesText(event.target.value)
                            }
                          />
                        </div>
                        <div className="field">
                          <label htmlFor="run-parameters">
                            Run parameters (JSON object, optional)
                          </label>
                          <input
                            id="run-parameters"
                            value={runParametersText}
                            onChange={(event) =>
                              setRunParametersText(event.target.value)
                            }
                            placeholder="{}"
                          />
                        </div>
                        <button type="submit" disabled={busy === "run"}>
                          {busy === "run" ? "Running…" : "Run version"}
                        </button>
                      </form>
                      {signals !== null ? (
                        <div>
                          <p className="muted">Signals:</p>
                          <div className="signals">
                            {signals.map((signal, index) => (
                              <span
                                key={index}
                                className={`signal${
                                  signal > 0
                                    ? " long"
                                    : signal < 0
                                      ? " short"
                                      : ""
                                }`}
                              >
                                {signal}
                              </span>
                            ))}
                          </div>
                        </div>
                      ) : null}
                    </section>
                  ) : null}
                </>
              ) : null}
            </>
          )}
        </>
      )}
    </main>
  );
}
