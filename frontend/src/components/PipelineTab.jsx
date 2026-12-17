
import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Loader2,
  Play,
  XCircle,
} from "lucide-react";
import { runInvestigation } from "../api/client";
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
    description: "Prepare incident details and evidence for investigation.",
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
    description: "Divide the investigation into smaller tasks.",
  },
  {
  id: "hypothesis_agent_execution",
  label: "Hypothesis Generation",
  description: "Generate possible explanations for the incident.",
},
{
  id: "findings_aggregator",
  label: "Result Aggregation",
  description: "Collect and consolidate investigation findings.",
},
];

const PLANNED_STAGES = [
  "Validation and Contradiction Checks",
];

function getNodeReport(nodeId, resultObj) {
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
    if (
    nodeId === "hypothesis_agent_execution" &&
    Array.isArray(resultObj.hypothesis_findings)
  ) {
    const findings = resultObj.hypothesis_findings;
    const completed = findings.filter(
      (item) => item.status?.toUpperCase() === "COMPLETED"
    ).length;
    const failed = findings.filter(
      (item) => item.status?.toUpperCase() === "FAILED"
    ).length;

    return {
      status:
        failed > 0
          ? completed > 0
            ? "PARTIAL"
            : "FAILED"
          : completed > 0
            ? "COMPLETED"
            : "Not run",
      detail: `${completed} completed, ${failed} failed`,
    };
  }

  if (nodeId === "findings_aggregator" && resultObj.aggregation_status) {
    return {
      status: resultObj.aggregation_status.toUpperCase(),
      detail: "Investigation findings aggregation",
    };
  }

  if (nodeId === "orchestrate_tasks" && resultObj.orchestration_status) {
    return {
      status: resultObj.orchestration_status,
      detail: resultObj.orchestration_error || null,
    };
  }

  if (nodeId === "generate_context_summary" && resultObj.context_summary) {
    const cs = resultObj.context_summary;
    const rawVerdict = cs.readiness_verdict || cs.verdict || cs.status;
    const verdict =
      typeof rawVerdict === "object" && rawVerdict !== null
        ? rawVerdict.status || "Done"
        : rawVerdict;
    return {
      status: verdict || "Done",
      detail: verdict ? `Verdict: ${verdict}` : null,
    };
  }

  if (
    nodeId === "orchestrate_tasks" &&
    (resultObj.orchestrator_plan?.tasks ||
      resultObj.orchestration_tasks ||
      resultObj.tasks)
  ) {
    const tasks =
      resultObj.orchestrator_plan?.tasks ||
      resultObj.orchestration_tasks ||
      resultObj.tasks;
    return {
      status: resultObj.orchestration_status || "Done",
      detail: Array.isArray(tasks) ? `${tasks.length} tasks` : null,
    };
  }

  return null;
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
            {completedAt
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
          <span>Investigation workflow is running...</span>
        </div>
      )}

      {runSuccess && !runError && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 bg-success-bg border border-success-border rounded-[6px] text-[13px] text-success">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} />
            <span>
              Investigation completed with status{" "}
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
            const perNode = getNodeReport(node.id, activeResult);
            let icon = <Circle size={16} className="text-muted" />;
            let badge = <WorkflowStatusBadge status="Not run" />;

            if (running) {
              icon = <Circle size={16} className="text-muted" />;
              badge = <WorkflowStatusBadge status="Running" />;
            } else if (perNode?.status) {
              const s = perNode.status;
         const upper = s.toUpperCase();

    if (upper === "PARTIAL") {
  icon = <AlertTriangle size={16} className="text-warning" />;
} else if (upper === "FAILED" || upper === "BLOCKED") {
  icon = <XCircle size={16} className="text-danger" />;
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
                  <span className="font-mono text-[12px] text-muted w-4">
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
