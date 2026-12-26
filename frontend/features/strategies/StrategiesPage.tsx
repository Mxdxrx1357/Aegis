"use client";

import Page from "@/components/Page";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import AppHeader from "@/components/AppHeader";
import CommentsPanel from "@/features/collaboration/CommentsPanel";
import SignInCard from "@/components/SignInCard";
import { useSession } from "@/hooks/useSession";
import { errorMessage } from "@/lib/api";
import { runResearch } from "@/features/operations/api";

import {
  checkStrategyCode,
  type StrategyCheckResult,
  createStrategy,
  createStrategyFromTemplate,
  listStrategyTemplates,
  approveVersionLiveApproval,
  createVersion,
  createWorkspace,
  listStrategies,
  getRollbackImpact,
  getVersionDiff,
  getStrategyParameterSchema,
  rollbackVersion,
  listVersions,
  listWorkspaces,
  rejectVersionLiveApproval,
  requestVersionLiveApproval,
  runVersion,
} from "./api";
import type {
  Strategy,
  StrategyParameterField,
  StrategyTemplate,
  StrategyParameterSchema,
  StrategyVersion,
  Workspace,
} from "./types";

function approvalStatusLabel(status?: string): string {
  switch ((status || "").toLowerCase()) {
    case "pending":
      return "Pending approval";
    case "approved":
      return "Approved for live trading";
    case "rejected":
      return "Rejected";
    case "not_requested":
    case "":
      return "Not requested";
    default:
      return status || "Not requested";
  }
}

const SAMPLE_CODE =
  "def generate_signals(prices, parameters):\n    return [0] * len(prices)\n";

function parseObject(raw: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(raw);
  if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Parameters must be a JSON object.");
  }
  return parsed as Record<string, unknown>;
}

function buildRunParameters(
  fields: StrategyParameterField[],
  values: Record<string, string>,
): Record<string, unknown> | undefined {
  const result: Record<string, unknown> = {};
  let hasValue = false;
  for (const field of fields) {
    const raw = (values[field.name] ?? "").trim();
    if (!raw) continue;
    hasValue = true;
    if (field.type === "boolean") {
      result[field.name] = raw === "true";
    } else if (field.type === "integer") {
      result[field.name] = Number.parseInt(raw, 10);
    } else if (field.type === "number") {
      result[field.name] = Number(raw);
    } else if (field.type === "json") {
      result[field.name] = JSON.parse(raw);
    } else {
      result[field.name] = raw;
    }
  }
  return hasValue ? result : undefined;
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
  const [templates, setTemplates] = useState<StrategyTemplate[]>([]);
  const [templateId, setTemplateId] = useState("");
  const [templateName, setTemplateName] = useState("");
  const [versions, setVersions] = useState<StrategyVersion[]>([]);
  const [versionId, setVersionId] = useState("");
  const [loadError, setLoadError] = useState<string | null>(null);

  const [code, setCode] = useState(SAMPLE_CODE);
  const [parametersText, setParametersText] = useState("{}");
  const [createError, setCreateError] = useState<string | null>(null);
  const [checkResult, setCheckResult] = useState<StrategyCheckResult | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [checkBusy, setCheckBusy] = useState(false);
  const [workspaceName, setWorkspaceName] = useState("");
  const [strategyName, setStrategyName] = useState("");
  const [strategyDescription, setStrategyDescription] = useState("");

  const [pricesText, setPricesText] = useState("100, 101, 102, 103, 104");
  const [researchResult, setResearchResult] = useState<{
    momentum: number | null;
    realized_volatility: number | null;
    trend_strength: number | null;
    autocorrelation: number | null;
    mean_reversion_signal: number | null;
    regime: string | null;
  } | null>(null);
  const [researchError, setResearchError] = useState<string | null>(null);
  const [researchBusy, setResearchBusy] = useState(false);
  const [parameterSchema, setParameterSchema] =
    useState<StrategyParameterSchema | null>(null);
  const [parameterValues, setParameterValues] = useState<
    Record<string, string>
  >({});
  const [runError, setRunError] = useState<string | null>(null);
  const [signals, setSignals] = useState<number[] | null>(null);
  const [baseVersionId, setBaseVersionId] = useState("");
  const [diffText, setDiffText] = useState<string | null>(null);
  const [diffError, setDiffError] = useState<string | null>(null);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [approvalBusy, setApprovalBusy] = useState<string | null>(null);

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
    if (!user) {
      setTemplates([]);
      return;
    }
    let active = true;
    listStrategyTemplates()
      .then((list) => {
        if (!active) return;
        setTemplates(list);
        setTemplateId((current) =>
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

  useEffect(() => {
    setParameterSchema(null);
    setParameterValues({});
    if (!user || !workspaceId || !strategyId || !versionId) return;
    let active = true;
    getStrategyParameterSchema(workspaceId, strategyId, versionId)
      .then((schema) => {
        if (!active) return;
        setParameterSchema(schema);
        const defaults: Record<string, string> = {};
        for (const field of schema.fields) {
          if (field.default !== null && field.default !== undefined) {
            defaults[field.name] =
              typeof field.default === "object"
                ? JSON.stringify(field.default)
                : String(field.default);
          }
        }
        setParameterValues(defaults);
      })
      .catch(() => {
        if (active) setParameterSchema(null);
      });
    return () => {
      active = false;
    };
  }, [user, workspaceId, strategyId, versionId]);

  useEffect(() => {
    if (!user || !workspaceId || !strategyId || !versionId) return;
    const url = `/api/v1/workspaces/${workspaceId}/strategies/${strategyId}/versions/${versionId}/live-approval/stream/`;
    const source = new EventSource(url);
    const applySnapshot = (event: MessageEvent) => {
      try {
        const data = JSON.parse(event.data) as {
          status?: string;
          requested_by?: string | null;
          approved_by?: string | null;
          rejection_reason?: string;
        };
        setVersions((current) =>
          current.map((item) =>
            item.id === versionId
              ? {
                  ...item,
                  live_approval_status:
                    data.status === "not_requested" ? "" : data.status,
                  live_approval_requested_by_email: data.requested_by ?? null,
                  live_approval_approved_by_email: data.approved_by ?? null,
                  live_approval_rejection_reason: data.rejection_reason ?? "",
                }
              : item,
          ),
        );
      } catch {
        // Ignore malformed stream events.
      }
    };
    source.addEventListener("snapshot", applySnapshot as EventListener);
    return () => source.close();
  }, [user, workspaceId, strategyId, versionId]);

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

  async function handleCloneTemplate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId || !templateId || !templateName.trim()) return;
    setBusy("template");
    setLoadError(null);
    try {
      const created = await createStrategyFromTemplate(
        workspaceId,
        templateId,
        templateName.trim(),
      );
      setStrategies((current) => [...current, created]);
      setStrategyId(created.id);
      setTemplateName("");
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleResearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId) return;
    setResearchBusy(true);
    setResearchError(null);
    setResearchResult(null);
    try {
      const prices = parsePrices(pricesText);
      setResearchResult(await runResearch(workspaceId, prices));
    } catch (error) {
      setResearchError(errorMessage(error));
    } finally {
      setResearchBusy(false);
    }
  }

  async function handleCheckCode() {
    if (!workspaceId) return;
    setCheckBusy(true);
    setCheckError(null);
    setCheckResult(null);
    try {
      setCheckResult(await checkStrategyCode(workspaceId, code));
    } catch (error) {
      setCheckError(errorMessage(error));
    } finally {
      setCheckBusy(false);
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
      const parameters = buildRunParameters(
        parameterSchema?.fields ?? [],
        parameterValues,
      );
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

  async function handleLoadDiff() {
    if (!workspaceId || !strategyId || !versionId || !baseVersionId) return;
    setDiffError(null);
    setDiffText(null);
    setBusy("diff");
    try {
      const result = await getVersionDiff(
        workspaceId,
        strategyId,
        versionId,
        baseVersionId,
      );
      setDiffText(`${result.code_diff}

${result.parameters_diff}`);
    } catch (error) {
      setDiffError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }


  async function handleRollback() {
    if (!workspaceId || !strategyId || !versionId) return;
    setDiffError(null);
    try {
      const impact = await getRollbackImpact(workspaceId, strategyId, versionId);
      if (
        impact.total > 0 &&
        !window.confirm(
          `This version is used by ${impact.backtest_runs} backtest runs, ${impact.paper_strategy_links} paper links, ${impact.broker_strategy_links} broker links and ${impact.alerts} alerts. Rollback anyway?`,
        )
      ) {
        return;
      }
    } catch (error) {
      setDiffError(errorMessage(error));
      return;
    }
    setBusy("rollback");
    try {
      const created = await rollbackVersion(workspaceId, strategyId, versionId);
      const refreshed = await listVersions(workspaceId, strategyId);
      setVersions(refreshed);
      setVersionId(created.id);
    } catch (error) {
      setDiffError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleRequestApproval() {
    if (!workspaceId || !strategyId || !versionId) return;
    setApprovalError(null);
    setApprovalBusy("request");
    try {
      const updated = await requestVersionLiveApproval(
        workspaceId,
        strategyId,
        versionId,
      );
      setVersions((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
    } catch (error) {
      setApprovalError(errorMessage(error));
    } finally {
      setApprovalBusy(null);
    }
  }

  async function handleApproveApproval() {
    if (!workspaceId || !strategyId || !versionId) return;
    setApprovalError(null);
    setApprovalBusy("approve");
    try {
      const updated = await approveVersionLiveApproval(
        workspaceId,
        strategyId,
        versionId,
        true,
      );
      setVersions((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
    } catch (error) {
      setApprovalError(errorMessage(error));
    } finally {
      setApprovalBusy(null);
    }
  }

  async function handleRejectApproval() {
    if (!workspaceId || !strategyId || !versionId) return;
    setApprovalError(null);
    setApprovalBusy("reject");
    try {
      const updated = await rejectVersionLiveApproval(
        workspaceId,
        strategyId,
        versionId,
        "Rejected from strategy page",
      );
      setVersions((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
    } catch (error) {
      setApprovalError(errorMessage(error));
    } finally {
      setApprovalBusy(null);
    }
  }

  const selectedStrategy = strategies.find((item) => item.id === strategyId);
  const selectedVersion = versions.find((item) => item.id === versionId);

  return (
    <Page>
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
                <h2>Strategy templates</h2>
                <form onSubmit={handleCloneTemplate} className="row">
                  <div className="field grow">
                    <label htmlFor="template-select">Template</label>
                    <select
                      id="template-select"
                      value={templateId}
                      onChange={(event) => setTemplateId(event.target.value)}
                    >
                      {templates.map((template) => (
                        <option key={template.id} value={template.id}>
                          {template.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field grow">
                    <label htmlFor="template-name">New strategy name</label>
                    <input
                      id="template-name"
                      value={templateName}
                      onChange={(event) => setTemplateName(event.target.value)}
                      required
                    />
                  </div>
                  <div className="field">
                    <button type="submit" disabled={busy === "template" || !templateId}>
                      {busy === "template" ? "Cloning…" : "Clone template"}
                    </button>
                  </div>
                </form>
                {templates.length > 0 ? (
                  <p className="muted">
                    {
                      templates.find((item) => item.id === templateId)
                        ?.description
                    }
                  </p>
                ) : null}
              </section>

              <section className="card">
                <h2>Research helpers</h2>
                <form onSubmit={handleResearch} className="row">
                  <div className="field grow">
                    <label htmlFor="research-prices">Prices</label>
                    <input
                      id="research-prices"
                      value={pricesText}
                      onChange={(event) => setPricesText(event.target.value)}
                    />
                  </div>
                  <div className="field">
                    <button type="submit" disabled={researchBusy}>
                      {researchBusy ? "Analyzing…" : "Analyze"}
                    </button>
                  </div>
                </form>
                {researchError ? (
                  <p className="error" role="alert">
                    {researchError}
                  </p>
                ) : null}
                {researchResult ? (
                  <div className="metrics">
                    <div className="metric">
                      <span className="muted">Regime</span>
                      <strong>{researchResult.regime ?? "—"}</strong>
                    </div>
                    <div className="metric">
                      <span className="muted">Momentum</span>
                      <strong>{researchResult.momentum?.toFixed(4) ?? "—"}</strong>
                    </div>
                    <div className="metric">
                      <span className="muted">Volatility</span>
                      <strong>
                        {researchResult.realized_volatility?.toFixed(4) ?? "—"}
                      </strong>
                    </div>
                    <div className="metric">
                      <span className="muted">Trend strength</span>
                      <strong>
                        {researchResult.trend_strength?.toFixed(4) ?? "—"}
                      </strong>
                    </div>
                    <div className="metric">
                      <span className="muted">Autocorrelation</span>
                      <strong>
                        {researchResult.autocorrelation?.toFixed(4) ?? "—"}
                      </strong>
                    </div>
                    <div className="metric">
                      <span className="muted">Mean reversion</span>
                      <strong>
                        {researchResult.mean_reversion_signal?.toFixed(4) ?? "—"}
                      </strong>
                    </div>
                  </div>
                ) : null}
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
                      </button>{" "}
                      <button
                        type="button"
                        className="secondary"
                        disabled={checkBusy || !workspaceId}
                        onClick={handleCheckCode}
                      >
                        {checkBusy ? "Checking…" : "Check code"}
                      </button>
                      {checkError ? (
                        <p className="error" role="alert">{checkError}</p>
                      ) : null}
                      {checkResult ? (
                        <div role="status">
                          {checkResult.valid ? (
                            <p className="muted">Code check passed.</p>
                          ) : null}
                          {checkResult.errors.map((item, index) => (
                            <p className="error" key={`err-${index}`}>
                              Line {item.line}: {item.message}
                            </p>
                          ))}
                          {checkResult.warnings.map((item, index) => (
                            <p className="muted" key={`warn-${index}`}>
                              Line {item.line}: {item.message}
                            </p>
                          ))}
                        </div>
                      ) : null}
                    </form>
                  </section>

                  {selectedVersion ? (
                    <>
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
                            Run parameters
                          </label>
                          {parameterSchema && parameterSchema.fields.length > 0 ? (
                            parameterSchema.fields.map((field) => (
                              <div className="field" key={field.name}>
                                <label htmlFor={`param-${field.name}`}>
                                  {field.name} ({field.type})
                                </label>
                                <input
                                  id={`param-${field.name}`}
                                  value={parameterValues[field.name] ?? ""}
                                  onChange={(event) =>
                                    setParameterValues((current) => ({
                                      ...current,
                                      [field.name]: event.target.value,
                                    }))
                                  }
                                  placeholder={
                                    field.default === null
                                      ? ""
                                      : String(field.default)
                                  }
                                />
                              </div>
                            ))
                          ) : (
                            <p className="muted">
                              This version has no parameters.
                            </p>
                          )}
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

                    <section className="card">
                      <h2>Version approval and diff</h2>
                      {approvalError ? (
                        <p className="error" role="alert">
                          {approvalError}
                        </p>
                      ) : null}
                      <p className="muted">
                        Live approval status:{" "}
                        <strong>
                          {approvalStatusLabel(selectedVersion.live_approval_status)}
                        </strong>
                      </p>
                      {selectedVersion.live_approval_rejection_reason ? (
                        <p className="muted">
                          Reason: {selectedVersion.live_approval_rejection_reason}
                        </p>
                      ) : null}
                      {selectedVersion.live_approval_requested_by_email ? (
                        <p className="muted">
                          Requested by{" "}
                          {selectedVersion.live_approval_requested_by_email}
                        </p>
                      ) : null}
                      {selectedVersion.live_approval_approved_by_email ? (
                        <p className="muted">
                          Approved by{" "}
                          {selectedVersion.live_approval_approved_by_email}
                        </p>
                      ) : null}
                      <div className="row">
                        <button
                          type="button"
                          onClick={handleRequestApproval}
                          disabled={approvalBusy === "request"}
                        >
                          {approvalBusy === "request"
                            ? "Requesting…"
                            : "Request live approval"}
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          onClick={handleApproveApproval}
                          disabled={approvalBusy === "approve"}
                        >
                          {approvalBusy === "approve"
                            ? "Approving…"
                            : "Approve"}
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          onClick={handleRejectApproval}
                          disabled={approvalBusy === "reject"}
                        >
                          {approvalBusy === "reject"
                            ? "Rejecting…"
                            : "Reject"}
                        </button>
                      </div>

                      <div className="field">
                        <label htmlFor="base-version">Compare to version</label>
                        <select
                          id="base-version"
                          value={baseVersionId}
                          onChange={(event) =>
                            setBaseVersionId(event.target.value)
                          }
                        >
                          <option value="">Select a version</option>
                          {versions
                            .filter((item) => item.id !== versionId)
                            .map((item) => (
                              <option key={item.id} value={item.id}>
                                Version {item.version}
                              </option>
                            ))}
                        </select>
                      </div>
                      <button
                        type="button"
                        onClick={handleLoadDiff}
                        disabled={
                          busy === "diff" || !baseVersionId
                        }
                      >
                        {busy === "diff" ? "Loading…" : "Show diff"}
                      </button>
                      <button
                        type="button"
                        onClick={handleRollback}
                        disabled={busy === "rollback"}
                      >
                        {busy === "rollback" ? "Rolling back…" : "Rollback to this version"}
                      </button>
                      {diffError ? (
                        <p className="error" role="alert">
                          {diffError}
                        </p>
                      ) : null}
                      {diffText ? (
                        <pre className="code-block">{diffText}</pre>
                      ) : null}
                    </section>

                    <section className="card">
                      <CommentsPanel
                        workspaceId={workspaceId}
                        targetType="strategy_version"
                        targetId={selectedVersion.id}
                      />
                    </section>
                    </>
                  ) : null}
                </>
              ) : null}
            </>
          )}
        </>
      )}
    </Page>
  );
}
