import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Circle, Loader2, Play, XCircle } from "lucide-react";
import { getInvestigationState, runInvestigation } from "../api/client";
import { ErrorBanner } from "./StateFeedback";
import { WorkflowStatusBadge } from "./StatusBadge";
import { formatDateTime } from "../utils/format";

const GRAPH_NODES = [
  {
    id: "receive_incident",
    label: "Receive Incident",
    description: "Check the incident details and identifier.",
  },
  {
    id: "validate_incident",
    label: "Validate Incident",
    description: "Check incident fields and timestamps.",
  },
  {
    id: "prepare_investigation",
    label: "Prepare Investigation",
    description: "Preprocess telemetry, chunk logs/metrics, and index RAG embeddings.",
  },
  {
    id: "mark_ready",
    label: "Mark Ready",
    description: "Mark the investigation as ready and record its completion time.",
  },
  {
    id: "generate_context_summary",
    label: "Generate Context Summary",
    description: "Summarize incident context and check investigation readiness.",
  },
  {
    id: "orchestrate_tasks",
    label: "Orchestrate Tasks",
    description: "Divide the investigation into dynamic specialist tasks.",
  },
  {
    id: "dispatch_tasks",
    label: "Dispatch Batches",
    description: "Schedule up to 3 concurrent tasks per batch.",
  },
  {
    id: "hypothesis_agent_execution",
    label: "Hypothesis Generation",
    description: "Run parallel RAG-backed Hypothesis Agents on assigned tasks.",
  },
  {
    id: "merge_findings",
    label: "Merge Batch Findings",
    description: "Collect completed and failed task outputs across batches.",
  },
  {
    id: "findings_aggregator",
    label: "Result Aggregation",
    description: "Synthesize all hypothesis findings into a consolidated RCA report.",
  },
];

const PLANNED_STAGES = ["Validation and Contradiction Checks"];

const STATUS_STAGE_ORDER = {
  received: 1,
  validated: 2,
  prepared: 3,
  READY: 4,
};

function getNodeReport(nodeId, resultObj, aggregatedReport) {
  if (!resultObj || typeof resultObj !== "object") return null;

  const nodeMap =
    resultObj.node_results || resultObj.nodes || resultObj.step_results;
  if (nodeMap && typeof nodeMap === "object" && nodeMap[nodeId]) {
    const entry = nodeMap[nodeId];
    return typeof entry === "string"
      ? { status: entry }
      : {
        status: entry.status,
        detail: entry.message || entry.summary || null,
      };
  }

  const stageProgress = STATUS_STAGE_ORDER[resultObj.status] || 0;
  if (nodeId === "receive_incident" && stageProgress >= 1) {
    return { status: "Done" };
  }
  if (nodeId === "validate_incident" && stageProgress >= 2) {
    return { status: "Done" };
  }
  if (nodeId === "prepare_investigation" && stageProgress >= 3) {
    const chunks = resultObj.chunks_count;
    return {
      status: "Done",
      detail: typeof chunks === "number" ? `${chunks} chunks indexed` : null,
    };
  }
  if (nodeId === "mark_ready" && stageProgress >= 4) {
    return {
      status: "READY",
      detail: resultObj.completed_at
        ? `Ready at ${formatDateTime(resultObj.completed_at)}`
        : null,
    };
  }

  if (nodeId === "generate_context_summary" && resultObj.context_summary) {
    const cs = resultObj.context_summary;
    const rawVerdict = cs.readiness_verdict || cs.verdict || cs.status;
    const verdict =
      typeof rawVerdict === "object" && rawVerdict !== null
        ? rawVerdict.status || "Done"
        : rawVerdict;
    const warnings = Array.isArray(rawVerdict?.quality_warnings)
      ? rawVerdict.quality_warnings
      : [];
    const obsCount = Array.isArray(cs.key_observations)
      ? cs.key_observations.length
      : 0;
    const detailParts = [];
    if (verdict) detailParts.push(`Verdict: ${verdict}`);
    detailParts.push(`${obsCount} observations`);
    if (warnings.length > 0) {
      detailParts.push(`Note: ${warnings[0]}`);
    }
    return {
      status: verdict || "Done",
      detail: detailParts.join(" · "),
    };
  }

  if (
    nodeId === "orchestrate_tasks" &&
    (resultObj.orchestrator_plan?.tasks ||
      resultObj.orchestration_tasks ||
      resultObj.tasks ||
      resultObj.orchestration_status === "BLOCKED")
  ) {
    const tasks =
      resultObj.orchestrator_plan?.tasks ||
      resultObj.orchestration_tasks ||
      resultObj.tasks;
    const hasTasks = Array.isArray(tasks) && tasks.length > 0;
    return {
      status:
        resultObj.orchestration_status === "BLOCKED"
          ? "BLOCKED"
          : hasTasks
            ? "GENERATED"
            : resultObj.orchestration_status === "FAILED"
              ? "FAILED"
              : "GENERATED",
      detail: hasTasks
        ? `${tasks.length} tasks generated`
        : resultObj.orchestration_error || null,
    };
  }

  const runningTasks = Array.isArray(resultObj.running_tasks)
    ? resultObj.running_tasks
    : [];
  const pendingTasks = Array.isArray(resultObj.pending_tasks)
    ? resultObj.pending_tasks
    : [];
  const completedTasks = Array.isArray(resultObj.completed_tasks)
    ? resultObj.completed_tasks
    : [];
  const failedTasks = Array.isArray(resultObj.failed_tasks)
    ? resultObj.failed_tasks
    : [];
  const findings = Array.isArray(resultObj.hypothesis_findings)
    ? resultObj.hypothesis_findings
    : [];
  const totalPlanned = Array.isArray(resultObj.orchestrator_plan?.tasks)
    ? resultObj.orchestrator_plan.tasks.length
    : 0;

  if (nodeId === "dispatch_tasks" && (resultObj.current_batch || totalPlanned > 0)) {
    if (runningTasks.length > 0) {
      return {
        status: "RUNNING",
        detail: `Batch ${resultObj.current_batch || 1}: ${runningTasks.length} running, ${pendingTasks.length} queued`,
      };
    }
    if (completedTasks.length + failedTasks.length > 0) {
      return {
        status: "Completed",
        detail: `${resultObj.current_batch || 1} batch(es) dispatched`,
      };
    }
  }

  if (nodeId === "hypothesis_agent_execution") {
    if (findings.length > 0) {
      const okCount = findings.filter((f) => f?.status !== "FAILED").length;
      const failCount = findings.length - okCount;
      const isStillRunning = runningTasks.length > 0 || pendingTasks.length > 0;
      return {
        status: isStillRunning
          ? "RUNNING"
          : okCount > 0
            ? failCount > 0
              ? "PARTIAL"
              : "COMPLETED"
            : "FAILED",
        detail: `${okCount}/${totalPlanned || findings.length} completed${failCount ? `, ${failCount} failed` : ""}`,
      };
    }
    if (runningTasks.length > 0) {
      return {
        status: "RUNNING",
        detail: `Investigating ${runningTasks.length} task(s) in parallel...`,
      };
    }
  }

  if (nodeId === "merge_findings" && (completedTasks.length > 0 || failedTasks.length > 0)) {
    const done = pendingTasks.length === 0 && runningTasks.length === 0;
    return {
      status: done ? "COMPLETED" : "IN_PROGRESS",
      detail: `${completedTasks.length} completed, ${failedTasks.length} failed, ${pendingTasks.length} pending`,
    };
  }

  if (nodeId === "findings_aggregator") {
    const aggStatus = resultObj.aggregation_status;
    if (aggStatus) {
      const hyps = Array.isArray(aggregatedReport?.consolidated_hypotheses)
        ? aggregatedReport.consolidated_hypotheses.length
        : 0;
      return {
        status: aggStatus === "completed" ? "COMPLETED" : "FAILED",
        detail:
          aggStatus === "completed"
            ? hyps
              ? `${hyps} consolidated hypotheses saved`
              : "Consolidated RCA report saved"
            : resultObj.aggregation_error || "Aggregation failed — check backend logs",
      };
    }
  }

  return null;
}

export default function PipelineTab({
  incidentId,
  stateData,
  onInvestigationComplete,
}) {
  const [running, setRunning] = useState(Boolean(stateData?.is_running));
  const [runError, setRunError] = useState(stateData?.run_error || null);
  const [runSuccess, setRunSuccess] = useState(null);
  const [liveStateData, setLiveStateData] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [activeRunId, setActiveRunId] = useState(stateData?.run_id || null);

  // While a new run is active, ignore pre-run stateData so old results never flash.
  const effectiveStateData = running ? liveStateData : (liveStateData || stateData);
  const activeResult = lastResult || effectiveStateData?.state_snapshot || null;

  const orchStatus =
    activeResult?.orchestration_status ||
    effectiveStateData?.orchestration_status ||
    null;
  const aggStatus =
    activeResult?.aggregation_status ||
    effectiveStateData?.aggregation_status ||
    null;
  const hasSnapshot = Boolean(activeResult);
  const aggregatedReport =
    !hasSnapshot || aggStatus === "completed"
      ? lastResult?.aggregated_report || effectiveStateData?.aggregated_report || null
      : null;
  const orchError =
    activeResult?.orchestration_error ||
    effectiveStateData?.orchestration_error ||
    null;
  const aggError =
    activeResult?.aggregation_error ||
    effectiveStateData?.aggregation_error ||
    null;

  const activeErrors = [
    ...(Array.isArray(lastResult?.errors) ? lastResult.errors : []),
    ...(Array.isArray(effectiveStateData?.errors) ? effectiveStateData.errors : []),
    ...(orchError ? [orchError] : []),
    ...(aggError ? [aggError] : []),
  ].filter((v, idx, arr) => Boolean(v) && arr.indexOf(v) === idx);

  const apiLimitWarnings = (() => {
    const collected = [
      ...(Array.isArray(activeResult?.api_limit_warnings)
        ? activeResult.api_limit_warnings
        : []),
      ...(Array.isArray(effectiveStateData?.api_limit_warnings)
        ? effectiveStateData.api_limit_warnings
        : []),
    ];
    const limitPattern =
      /(429|413|rate[_ ]limit|tokens per minute|tokens per day|tpm|tpd|rpd|quota|too large for model)/i;
    for (const msg of [runError, orchError, aggError, ...activeErrors]) {
      if (msg && limitPattern.test(msg)) {
        collected.push(msg);
      }
    }
    const qw = activeResult?.context_summary?.readiness_verdict?.quality_warnings;
    if (Array.isArray(qw)) {
      for (const w of qw) {
        if (w && limitPattern.test(w)) collected.push(w);
      }
    }
    const findingsList = Array.isArray(activeResult?.hypothesis_findings)
      ? activeResult.hypothesis_findings
      : [];
    for (const f of findingsList) {
      if (f?.status === "FAILED" && Array.isArray(f?.errors)) {
        for (const errText of f.errors) {
          if (errText && limitPattern.test(errText)) {
            collected.push(`[${f.task_id || "Hypothesis Agent"}] ${errText}`);
          }
        }
      }
    }
    return collected.filter((v, idx, arr) => Boolean(v) && arr.indexOf(v) === idx);
  })();

  const effectiveStatus = lastResult?.status || effectiveStateData?.status || null;
  const completedAt =
    lastResult?.completed_at ||
    effectiveStateData?.state_snapshot?.completed_at ||
    null;

  const isFailed =
    Boolean(runError) ||
    effectiveStatus === "failed" ||
    effectiveStatus === "BLOCKED" ||
    orchStatus === "FAILED" ||
    orchStatus === "BLOCKED" ||
    aggStatus === "failed" ||
    activeErrors.length > 0;

  const isDone =
    !running &&
    !isFailed &&
    (aggStatus === "completed" ||
      effectiveStatus === "READY" ||
      effectiveStatus === "PARTIALLY_READY");

  // Reset transient UI state when switching incidents
  useEffect(() => {
    setLiveStateData(null);
    setLastResult(null);
    setRunSuccess(null);
    setRunError(stateData?.run_error || null);
    setRunning(Boolean(stateData?.is_running));
    setActiveRunId(stateData?.run_id || null);
  }, [incidentId]);

  // Sync if initial stateData reports an active background run
  useEffect(() => {
    if (stateData?.is_running && !running) {
      setRunning(true);
      if (stateData?.run_id) {
        setActiveRunId(stateData.run_id);
      }
    }
  }, [stateData?.is_running, stateData?.run_id, running]);

  // Poll /state every 1.5s while background investigation is running
  useEffect(() => {
    if (!running) return;
    let cancelled = false;

    const pollOnce = async () => {
      try {
        const fresh = await getInvestigationState(incidentId);
        if (cancelled) return;

        // Ignore snapshots that still belong to an older run_id while new run is booting
        if (
          fresh?.is_running &&
          activeRunId &&
          fresh?.run_id &&
          fresh.run_id !== activeRunId
        ) {
          return;
        }

        setLiveStateData(fresh);

        if (!fresh?.is_running) {
          setRunning(false);
          const snap = fresh?.state_snapshot || {};
          const failedRun =
            Boolean(fresh?.run_error) ||
            fresh?.status === "failed" ||
            fresh?.status === "BLOCKED" ||
            fresh?.orchestration_status === "FAILED" ||
            fresh?.orchestration_status === "BLOCKED" ||
            fresh?.aggregation_status === "failed" ||
            (Array.isArray(fresh?.errors) && fresh.errors.length > 0);

          if (fresh?.run_error) {
            setRunError(fresh.run_error);
          } else if (!failedRun) {
            setRunSuccess({
              status: snap?.aggregation_status === "completed" ? "COMPLETED" : fresh?.status || "Completed",
              completed_at: snap?.completed_at || null,
            });
          }
          if (onInvestigationComplete) {
            await onInvestigationComplete();
          }
        }
      } catch (err) {
        if (!cancelled) {
          console.warn("Polling investigation state failed:", err);
        }
      }
    };

    pollOnce();
    const timer = setInterval(pollOnce, 1500);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [running, incidentId, activeRunId, onInvestigationComplete]);

  const handleRun = async () => {
    setRunning(true);
    setRunError(null);
    setRunSuccess(null);
    setLastResult(null);
    setLiveStateData(null);
    setActiveRunId(null);
    try {
      const result = await runInvestigation(incidentId, { background: true });
      if (result?.is_running) {
        if (result?.run_id) {
          setActiveRunId(result.run_id);
        }
        // Background thread started; polling effect will update progress live.
        return;
      }

      setLastResult(result);
      if (
        result?.status === "failed" ||
        (Array.isArray(result?.errors) && result.errors.length > 0)
      ) {
        setRunError(`HTTP 200: ${JSON.stringify(result)}`);
      } else {
        setRunSuccess({
          status: result?.status || "Completed",
          completed_at: result?.completed_at || null,
        });
      }
      setRunning(false);
      if (onInvestigationComplete) {
        await onInvestigationComplete();
      }
    } catch (err) {
      console.error("Run investigation request failed:", err);
      const statusPart = err?.status ? `HTTP ${err.status}` : "Request error";
      const bodyPart =
        err?.rawText && err.rawText.trim()
          ? err.rawText.trim()
          : err?.message || "Unknown error";
      setRunError(
        bodyPart.startsWith("HTTP ") ? bodyPart : `${statusPart}: ${bodyPart}`
      );
      setRunning(false);
    }
  };

  const hypothesisFindings = Array.isArray(activeResult?.hypothesis_findings)
    ? activeResult.hypothesis_findings
    : [];

  return (
    <div className="space-y-4">
      <div className="bg-surface border border-border rounded-[8px] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <h2 className="text-[13px] font-semibold text-ink">
              Investigation Workflow
            </h2>
            {running ? (
              <WorkflowStatusBadge status="Running" />
            ) : isFailed ? (
              <WorkflowStatusBadge
                status={effectiveStatus === "BLOCKED" ? "BLOCKED" : "Failed"}
              />
            ) : isDone ? (
              <WorkflowStatusBadge status={effectiveStatus} />
            ) : (
              <WorkflowStatusBadge status="Not run" />
            )}
          </div>
          <p className="text-[12px] text-muted">
            {running
              ? "Running workflow steps in background (auto-refreshing every 3s)..."
              : completedAt
                ? `Completed at ${formatDateTime(completedAt)}`
                : "Run the investigation workflow for this incident."}
          </p>
        </div>

        <button
          type="button"
          onClick={handleRun}
          disabled={running}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[13px] font-medium text-accent-contrast bg-accent hover:bg-accent-hover rounded-[5px] disabled:opacity-60 disabled:cursor-not-allowed cursor-pointer"
        >
          {running ? (
            <Loader2 size={16} className="animate-spin" />
          ) : (
            <Play size={16} />
          )}
          <span>{running ? "Running..." : "Start Investigation"}</span>
        </button>
      </div>

      {running && (
        <div className="flex items-center gap-2 px-3 py-2.5 bg-surface border border-border rounded-[6px] text-[13px] text-muted">
          <Loader2 size={16} className="animate-spin text-accent" />
          <span>
            Investigation workflow is running in the background. Completed steps
            appear below as checkpoints save...
          </span>
        </div>
      )}

      {runSuccess && !runError && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 bg-success-bg border border-success-border rounded-[6px] text-[13px] text-success">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} />
            <span>
              Investigation readiness:{" "}
              <span className="font-mono font-medium">{runSuccess.status}</span>
            </span>
          </div>
          {runSuccess.completed_at && (
            <span className="font-mono text-[12px]">
              completed_at: {formatDateTime(runSuccess.completed_at)}
            </span>
          )}
        </div>
      )}

      {apiLimitWarnings.length > 0 && (
        <div className="px-3.5 py-3 bg-warning-bg border border-warning-border rounded-[6px] text-[13px] text-warning space-y-1">
          <div className="flex items-center gap-2 font-semibold">
            <AlertTriangle size={16} />
            <span>Groq API Rate / Token Limit Reached</span>
          </div>
          <p className="text-[12px]">
            One or more stages hit the Groq API rate/token limit. Wait ~60 seconds, switch to a lighter model, or check your keys in <span className="font-mono">backend/.env</span>.
          </p>
          <ul className="list-disc pl-5 text-[12px] font-mono space-y-0.5">
            {apiLimitWarnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {runError && <ErrorBanner error={runError} />}
      {!runError && activeErrors.length > 0 && (
        <ErrorBanner error={activeErrors.join("; ")} />
      )}

      <div className="bg-surface border border-border rounded-[8px] overflow-hidden">
        <div className="px-3 py-2 border-b border-border bg-surface-muted text-[12px] font-medium text-muted">
          Workflow Steps
        </div>
        <div className="divide-y divide-border">
          {GRAPH_NODES.map((node, index) => {
            const perNode = getNodeReport(node.id, activeResult, aggregatedReport);
            let icon = <Circle size={16} className="text-muted" />;
            let badge = <WorkflowStatusBadge status="Not run" />;

            if (perNode?.status) {
              const s = perNode.status;
              const upper = s.toUpperCase();
              if (upper === "PARTIAL") {
                icon = <AlertTriangle size={16} className="text-warning" />;
              } else if (upper === "FAILED" || upper === "BLOCKED") {
                icon = <XCircle size={16} className="text-danger" />;
              } else if (upper === "RUNNING" || upper === "IN_PROGRESS") {
                icon = <Loader2 size={16} className="animate-spin text-accent" />;
              } else if (
                upper === "READY" ||
                upper === "PARTIALLY_READY" ||
                upper === "DONE" ||
                upper === "COMPLETED" ||
                upper === "SCHEDULED" ||
                upper === "GENERATED"
              ) {
                icon = <CheckCircle2 size={16} className="text-success" />;
              }
              badge = <WorkflowStatusBadge status={s} />;
            } else if (running) {
              icon = <Circle size={16} className="text-muted" />;
              badge = <WorkflowStatusBadge status="Not run" />;
            } else if (isFailed) {
              icon = <XCircle size={16} className="text-danger" />;
              badge = <WorkflowStatusBadge status="Failed" />;
            }

            return (
              <div
                key={node.id}
                className="flex items-center justify-between gap-4 px-3 py-2.5"
              >
                <div className="flex items-center gap-3 min-w-0">
                  {icon}
                  <span className="font-mono text-[12px] text-muted w-5">
                    {index + 1}
                  </span>
                  <div className="min-w-0">
                    <div className="font-mono text-[12px] font-medium text-ink">
                      {node.label}
                    </div>
                    <div className="text-[12px] text-muted truncate">
                      {perNode?.detail || node.description}
                    </div>
                  </div>
                </div>
                <div className="shrink-0">{badge}</div>
              </div>
            );
          })}
        </div>
      </div>

      {hypothesisFindings.length > 0 && (
        <div className="bg-surface border border-border rounded-[8px] overflow-hidden">
          <div className="px-3 py-2 border-b border-border bg-surface-muted flex items-center justify-between text-[12px] font-medium text-muted">
            <span>Hypothesis Findings ({hypothesisFindings.length})</span>
            <span className="font-mono">
              {hypothesisFindings.filter((f) => f?.status !== "FAILED").length} completed
            </span>
          </div>
          <div className="divide-y divide-border">
            {hypothesisFindings.map((f, idx) => (
              <div key={f?.task_id || idx} className="p-3 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[12px] font-semibold text-ink">
                      {f?.task_id || `TASK-${idx + 1}`}
                    </span>
                    {f?.role_name && (
                      <span className="text-[12px] text-muted">
                        · {f.role_name}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    {typeof f?.confidence === "number" && (
                      <span className="font-mono text-[11px] text-muted">
                        conf: {f.confidence}
                      </span>
                    )}
                    <WorkflowStatusBadge status={f?.status || "COMPLETED"} />
                  </div>
                </div>
                {f?.hypothesis && (
                  <p className="text-[13px] text-ink leading-snug">
                    {f.hypothesis}
                  </p>
                )}
                {Array.isArray(f?.errors) && f.errors.length > 0 && (
                  <p className="text-[12px] text-danger">
                    {f.errors.join("; ")}
                  </p>
                )}
                <div className="flex flex-wrap gap-3 text-[11px] font-mono text-muted">
                  <span>
                    supporting:{" "}
                    {Array.isArray(f?.supporting_evidence)
                      ? f.supporting_evidence.length
                      : 0}
                  </span>
                  <span>
                    contradicting:{" "}
                    {Array.isArray(f?.contradicting_evidence)
                      ? f.contradicting_evidence.length
                      : 0}
                  </span>
                  <span>
                    gaps:{" "}
                    {Array.isArray(f?.evidence_gaps)
                      ? f.evidence_gaps.length
                      : 0}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {aggregatedReport && (
        <div className="bg-surface border border-border rounded-[8px] overflow-hidden">
          <div className="px-3 py-2 border-b border-border bg-surface-muted flex items-center justify-between text-[12px] font-medium text-muted">
            <span>Consolidated RCA Report</span>
            <WorkflowStatusBadge status="COMPLETED" />
          </div>
          <div className="p-4 space-y-3">
            {aggregatedReport.investigation_summary && (
              <div className="space-y-1">
                <div className="text-[12px] font-medium text-muted">
                  Investigation Summary
                </div>
                <p className="text-[13px] text-ink leading-relaxed">
                  {aggregatedReport.investigation_summary}
                </p>
              </div>
            )}

            {Array.isArray(aggregatedReport.consolidated_hypotheses) &&
              aggregatedReport.consolidated_hypotheses.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[12px] font-medium text-muted">
                    Consolidated Hypotheses (
                    {aggregatedReport.consolidated_hypotheses.length})
                  </div>
                  <div className="space-y-2">
                    {aggregatedReport.consolidated_hypotheses.map((h, i) => (
                      <div
                        key={h?.hypothesis_id || i}
                        className="p-2.5 bg-surface-muted border border-border rounded-[6px] space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2 text-[12px]">
                          <span className="font-mono font-semibold text-ink">
                            {h?.hypothesis_id || `HYP-${i + 1}`}
                          </span>
                          {Array.isArray(h?.source_task_ids) && (
                            <span className="font-mono text-[11px] text-muted">
                              {h.source_task_ids.join(", ")}
                            </span>
                          )}
                        </div>
                        <p className="text-[13px] text-ink">{h?.hypothesis}</p>
                        {h?.reasoning && (
                          <p className="text-[12px] text-muted">{h.reasoning}</p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
          </div>
        </div>
      )}

      <div className="bg-surface border border-border rounded-[8px] overflow-hidden">
        <div className="px-3 py-2 border-b border-border bg-surface-muted text-[12px] font-medium text-muted">
          Upcoming Stages
        </div>
        <div className="divide-y divide-border">
          {PLANNED_STAGES.map((stage) => (
            <div
              key={stage}
              className="flex items-center justify-between gap-4 px-3 py-2.5 text-muted"
            >
              <div className="flex items-center gap-3">
                <Circle size={16} className="text-border-strong" />
                <span className="text-[13px] text-muted">{stage}</span>
              </div>
              <WorkflowStatusBadge status="Not yet implemented" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
