import { useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Loader2,
  Play,
  XCircle,
} from "lucide-react";
import { runInvestigation } from "../api/client";
import { ErrorBanner } from "./StateFeedback";
import { WorkflowStatusBadge } from "./StatusBadge";
import { formatDateTime } from "../utils/format";

export const SIX_WORKFLOW_NODES = [
  {
    id: "receive_incident",
    step: 1,
    label: "Receive Incident",
    summary: "Loads the incident payload and verifies its unique identifier.",
  },
  {
    id: "validate_incident",
    step: 2,
    label: "Validate Incident",
    summary: "Checks required incident fields, severity, and time window.",
  },
  {
    id: "prepare_investigation",
    step: 3,
    label: "Prepare Investigation",
    summary: "Organizes attached evidence and prepares searchable chunks.",
  },
  {
    id: "mark_ready",
    step: 4,
    label: "Mark Ready",
    summary: "Confirms preparation is complete and records completion time.",
  },
  {
    id: "generate_context_summary",
    step: 5,
    label: "Generate Context Summary",
    summary: "Synthesizes incident context and evaluates evidence readiness.",
  },
  {
    id: "orchestrate_tasks",
    step: 6,
    label: "Orchestrate Tasks",
    summary: "Plans focused investigation tasks based on the Context Summary.",
  },
];

const UPCOMING_STAGES = [
  {
    name: "Hypothesis Generation & Execution",
    status: "In Development",
    detail: "Parallel specialist reasoning over prepared evidence chunks.",
  },
  {
    name: "Validation & Contradiction Checks",
    status: "Coming Soon",
    detail: "Cross-checks hypotheses against raw telemetry and timelines.",
  },
  {
    name: "Final Root-Cause Report",
    status: "Coming Soon",
    detail: "Synthesizes ranked root causes and remediation recommendations.",
  },
];

function extractReadinessVerdict(cs) {
  if (!cs || typeof cs !== "object") return null;
  const raw = cs.readiness_verdict || cs.verdict || cs.status;
  if (typeof raw === "object" && raw !== null) {
    return raw.status || null;
  }
  return raw || null;
}

export function getSimpleNodeState(nodeId, activeResult, { running, isFailed, isDone }) {
  if (running) {
    return { status: "Running", detail: "Workflow execution in progress..." };
  }

  if (!activeResult || typeof activeResult !== "object") {
    return { status: "Pending", detail: "Waiting for investigation run" };
  }

  const cs = activeResult.context_summary;
  const planTasks = activeResult.orchestrator_plan?.tasks;
  const errors = Array.isArray(activeResult.errors) ? activeResult.errors : [];

  switch (nodeId) {
    case "receive_incident":
      return activeResult.incident_id
        ? { status: "Completed", detail: "Incident payload received" }
        : isFailed
          ? { status: "Failed", detail: "Incident data missing" }
          : { status: "Pending", detail: "Waiting for investigation run" };

    case "validate_incident":
      if (isFailed && !activeResult.completed_at && activeResult.status === "failed") {
        return { status: "Failed", detail: errors[0] || "Validation failed" };
      }
      return isDone || activeResult.completed_at
        ? { status: "Completed", detail: "Incident fields and timestamps verified" }
        : { status: "Pending", detail: "Waiting for validation" };

    case "prepare_investigation":
      if (activeResult.chunks_count !== undefined) {
        return {
          status: "Completed",
          detail: `${activeResult.chunks_count} evidence chunks prepared`,
        };
      }
      if (isDone || activeResult.completed_at) {
        return { status: "Completed", detail: "Evidence preparation completed" };
      }
      return isFailed
        ? { status: "Failed", detail: "Preparation halted" }
        : { status: "Pending", detail: "Waiting for evidence preparation" };

    case "mark_ready":
      if (activeResult.completed_at) {
        return {
          status: "Completed",
          detail: `Ready at ${formatDateTime(activeResult.completed_at)}`,
        };
      }
      return isFailed
        ? { status: "Failed", detail: "Did not reach ready state" }
        : { status: "Pending", detail: "Waiting for readiness gate" };

    case "generate_context_summary": {
      const summaryErr = errors.find((e) =>
        String(e).toLowerCase().includes("context summary")
      );
      if (summaryErr) {
        return { status: "Failed", detail: summaryErr };
      }
      if (cs) {
        const verdict = extractReadinessVerdict(cs);
        return {
          status: verdict === "BLOCKED" ? "Failed" : "Completed",
          detail: verdict
            ? `Readiness verdict: ${verdict}`
            : "Context summary generated",
        };
      }
      return isFailed
        ? { status: "Failed", detail: "Context summary was not generated" }
        : { status: "Pending", detail: "Waiting for context summary" };
    }

    case "orchestrate_tasks": {
      const orchStatus = activeResult.orchestration_status;
      if (orchStatus === "BLOCKED" || orchStatus === "FAILED") {
        return {
          status: "Failed",
          detail:
            activeResult.orchestration_error ||
            `Task orchestration ${orchStatus.toLowerCase()}`,
        };
      }
      if (Array.isArray(planTasks)) {
        return {
          status: "Completed",
          detail: `${planTasks.length} investigation ${
            planTasks.length === 1 ? "task" : "tasks"
          } planned`,
        };
      }
      return { status: "Pending", detail: "Waiting for task planning" };
    }

    default:
      return { status: "Pending", detail: null };
  }
}

function NodeIcon({ status }) {
  if (status === "Running") {
    return <Loader2 size={18} className="animate-spin text-accent" />;
  }
  if (status === "Completed") {
    return <CheckCircle2 size={18} className="text-success" />;
  }
  if (status === "Failed") {
    return <XCircle size={18} className="text-danger" />;
  }
  return <Circle size={18} className="text-muted" />;
}

export default function PipelineTab({
  incidentId,
  stateData,
  onInvestigationComplete,
}) {
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState(null);
  const [runSuccess, setRunSuccess] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [selectedNodeId, setSelectedNodeId] = useState("orchestrate_tasks");
  const [showTechnical, setShowTechnical] = useState(false);

  const activeResult = lastResult || stateData?.state_snapshot || null;
  const activeErrors =
    lastResult?.errors?.length > 0
      ? lastResult.errors
      : stateData?.errors?.length > 0
        ? stateData.errors
        : [];
  const effectiveStatus = lastResult?.status || stateData?.status || null;
  const completedAt =
    lastResult?.completed_at || stateData?.state_snapshot?.completed_at || null;

  const isFailed =
    Boolean(runError) ||
    effectiveStatus === "failed" ||
    effectiveStatus === "BLOCKED" ||
    activeErrors.length > 0;

  const isDone =
    !running &&
    !isFailed &&
    (effectiveStatus === "READY" || effectiveStatus === "PARTIALLY_READY");

  const handleRun = async () => {
    setRunning(true);
    setRunError(null);
    setRunSuccess(null);
    setLastResult(null);
    try {
      const result = await runInvestigation(incidentId);
      setLastResult(result);

      if (
        result?.status === "failed" ||
        (Array.isArray(result?.errors) && result.errors.length > 0)
      ) {
        const msg = `HTTP 200: ${JSON.stringify(result)}`;
        console.error("Investigation workflow reported failure:", result);
        setRunError(msg);
      } else {
        setRunSuccess({
          status: result?.status || "Completed",
          completed_at: result?.completed_at || null,
        });
      }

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
      const fullMessage = bodyPart.startsWith("HTTP ")
        ? bodyPart
        : `${statusPart}: ${bodyPart}`;
      setRunError(fullMessage);
    } finally {
      setRunning(false);
    }
  };

  const nodeStates = useMemo(() => {
    const map = {};
    for (const node of SIX_WORKFLOW_NODES) {
      map[node.id] = getSimpleNodeState(node.id, activeResult, {
        running,
        isFailed,
        isDone,
      });
    }
    return map;
  }, [activeResult, running, isFailed, isDone]);

  const selectedNode =
    SIX_WORKFLOW_NODES.find((n) => n.id === selectedNodeId) ||
    SIX_WORKFLOW_NODES[0];
  const selectedState = nodeStates[selectedNode.id];
  const plannedTasks = Array.isArray(activeResult?.orchestrator_plan?.tasks)
    ? activeResult.orchestrator_plan.tasks
    : [];

  return (
    <div className="space-y-5">
      {/* Header Bar */}
      <div className="rw-card rounded-[14px] p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[15px] font-semibold text-ink">
              Investigation Workflow
            </h2>
            {running ? (
              <WorkflowStatusBadge status="Running" />
            ) : isFailed ? (
              <WorkflowStatusBadge status="Failed" />
            ) : isDone ? (
              <WorkflowStatusBadge status="Completed" />
            ) : (
              <WorkflowStatusBadge status="Pending" />
            )}
          </div>
          <p className="text-[12.5px] text-muted">
            {completedAt
              ? `Last preparation completed ${formatDateTime(completedAt)}`
              : "Run the 6-stage investigation workflow for this incident."}
          </p>
        </div>

        <button
          type="button"
          onClick={handleRun}
          disabled={running}
          className="inline-flex items-center gap-2 px-4 py-2 text-[13.5px] font-semibold text-white bg-accent hover:bg-accent-hover rounded-[9px] shadow-[0_4px_12px_rgba(65,109,255,0.28)] disabled:opacity-60 disabled:cursor-not-allowed cursor-pointer transition-colors"
        >
          {running ? (
            <Loader2 size={15} className="animate-spin" />
          ) : (
            <Play size={15} />
          )}
          <span>{running ? "Running Workflow..." : "Start Investigation"}</span>
        </button>
      </div>

      {running && (
        <div className="flex items-center gap-2.5 px-4 py-3 bg-accent-soft border border-accent-border rounded-[10px] text-[13px] text-accent font-medium">
          <Loader2 size={16} className="animate-spin" />
          <span>Running investigation stages. Please wait for completion...</span>
        </div>
      )}

      {runSuccess && !runError && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 bg-success-bg border border-success-border rounded-[10px] text-[13px] text-success font-medium">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} />
            <span>
              Workflow completed with status{" "}
              <span className="font-mono font-semibold">{runSuccess.status}</span>
            </span>
          </div>
          {runSuccess.completed_at && (
            <span className="font-mono text-[12px]">
              {formatDateTime(runSuccess.completed_at)}
            </span>
          )}
        </div>
      )}

      {runError && <ErrorBanner error={runError} />}
      {!runError && activeErrors.length > 0 && (
        <ErrorBanner error={activeErrors.join("; ")} />
      )}

      {/* 6-Node Connected Workflow (Reference 2 Inspired) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-7 rw-dot-grid border border-border rounded-[14px] p-5 sm:p-6">
          <div className="flex items-center justify-between gap-2 pb-4 mb-5 border-b border-border">
            <span className="text-[12px] font-semibold uppercase tracking-wider text-muted">
              6-Stage Investigation Flow
            </span>
            <span className="text-[12px] text-muted">
              Select a stage to view details
            </span>
          </div>

          <div className="flex flex-col items-center">
            {SIX_WORKFLOW_NODES.map((node, idx) => {
              const st = nodeStates[node.id];
              const isSelected = selectedNodeId === node.id;
              const borderClass =
                st.status === "Running"
                  ? "border-accent ring-2 ring-accent/20"
                  : st.status === "Completed"
                    ? "border-success-border"
                    : st.status === "Failed"
                      ? "border-danger-border"
                      : "border-border";

              return (
                <div key={node.id} className="w-full flex flex-col items-center">
                  <button
                    type="button"
                    onClick={() => setSelectedNodeId(node.id)}
                    className={`w-full max-w-md text-left bg-surface rounded-[12px] border px-4 py-3.5 shadow-xs hover:border-accent transition-all cursor-pointer ${borderClass} ${
                      isSelected ? "ring-2 ring-accent/25 border-accent" : ""
                    }`}
                  >
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <NodeIcon status={st.status} />
                        <div className="min-w-0">
                          <div className="text-[13.5px] font-semibold text-ink truncate">
                            {node.step}. {node.label}
                          </div>
                          <div className="text-[12px] text-muted truncate">
                            {st.detail || node.summary}
                          </div>
                        </div>
                      </div>

                      <div className="shrink-0">
                        <WorkflowStatusBadge status={st.status} />
                      </div>
                    </div>
                  </button>

                  {idx < SIX_WORKFLOW_NODES.length - 1 && (
                    <div className="flex flex-col items-center py-1" aria-hidden="true">
                      <div className="w-px h-4 bg-border-strong" />
                      <div className="w-2 h-2 rounded-full bg-border-strong" />
                      <div className="w-px h-4 bg-border-strong" />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Right Column: Selected Stage Details + Upcoming Stages */}
        <div className="lg:col-span-5 space-y-5">
          <div className="rw-card rounded-[14px] p-5 space-y-4">
            <div className="flex items-start justify-between gap-3 pb-3 border-b border-border">
              <div>
                <div className="text-[11.5px] font-semibold uppercase tracking-wider text-accent">
                  Stage {selectedNode.step} of 6
                </div>
                <h3 className="mt-0.5 text-[16px] font-semibold text-ink">
                  {selectedNode.label}
                </h3>
              </div>
              <WorkflowStatusBadge status={selectedState.status} />
            </div>

            <p className="text-[13.5px] text-text leading-relaxed">
              {selectedNode.summary}
            </p>

            {selectedState.detail && (
              <div
                className={`rounded-[10px] border px-3.5 py-2.5 text-[12.5px] ${
                  selectedState.status === "Failed"
                    ? "bg-danger-bg border-danger-border text-danger"
                    : selectedState.status === "Completed"
                      ? "bg-success-bg border-success-border text-success"
                      : "bg-surface-muted border-border text-muted"
                }`}
              >
                {selectedState.detail}
              </div>
            )}

            {selectedNode.id === "orchestrate_tasks" &&
              activeResult?.orchestration_error && (
                <div className="flex items-start gap-2 rounded-[10px] border border-danger-border bg-danger-bg p-3 text-[12.5px] text-danger">
                  <AlertCircle size={15} className="shrink-0 mt-0.5" />
                  <span>{activeResult.orchestration_error}</span>
                </div>
              )}

            {selectedNode.id === "orchestrate_tasks" && plannedTasks.length > 0 && (
              <div className="space-y-2">
                <div className="text-[12px] font-semibold text-ink">
                  Planned Tasks ({plannedTasks.length})
                </div>
                <div className="space-y-2 max-h-52 overflow-y-auto pr-1">
                  {plannedTasks.map((t, i) => (
                    <div
                      key={t.task_id || i}
                      className="rounded-[9px] border border-border bg-surface-muted p-2.5"
                    >
                      <div className="text-[11.5px] font-semibold text-accent">
                        {t.agent_role?.role_name || t.role_name || `Task ${i + 1}`}
                      </div>
                      <div className="text-[12.5px] text-ink mt-0.5">
                        {t.task?.title || t.task_title || t.title || t.task_id}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <button
              type="button"
              onClick={() => setShowTechnical((v) => !v)}
              className="w-full flex items-center justify-between pt-3 border-t border-border text-[12.5px] font-medium text-muted hover:text-ink cursor-pointer"
            >
              <span>Technical Node Identifier</span>
              {showTechnical ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
            </button>

            {showTechnical && (
              <div className="rounded-[9px] bg-surface-muted border border-border p-3 font-mono text-[12px] text-ink space-y-1">
                <div>node_id: {selectedNode.id}</div>
                {stateData?.thread_id && <div>thread_id: {stateData.thread_id}</div>}
                {activeResult?.chunks_count !== undefined && (
                  <div>chunks_count: {activeResult.chunks_count}</div>
                )}
              </div>
            )}
          </div>

          <div className="rw-card rounded-[14px] overflow-hidden">
            <div className="px-4 py-3 border-b border-border bg-surface-muted flex items-center justify-between">
              <span className="text-[13px] font-semibold text-ink">
                Upcoming Capabilities
              </span>
              <span className="text-[11.5px] text-muted">Roadmap</span>
            </div>
            <div className="divide-y divide-border">
              {UPCOMING_STAGES.map((stage) => (
                <div key={stage.name} className="p-4 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-medium text-ink">
                      {stage.name}
                    </span>
                    <WorkflowStatusBadge status={stage.status} />
                  </div>
                  <p className="text-[12px] text-muted">{stage.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
