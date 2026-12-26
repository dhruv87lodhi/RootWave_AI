import { useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import IdPill from "./IdPill";
import JsonViewer from "./JsonViewer";
import { EmptyState, ErrorBanner, LoadingState } from "./StateFeedback";
import { WorkflowStatusBadge } from "./StatusBadge";

export default function StateTab({
  incidentId,
  stateData,
  loading,
  error,
  onRefresh,
}) {
  const [showRaw, setShowRaw] = useState(false);

  const snapshot = stateData?.state_snapshot || null;
  const contextSummary = snapshot?.context_summary || null;
  const orchestratorPlan = snapshot?.orchestrator_plan || null;
  const observations = Array.isArray(contextSummary?.key_observations)
    ? contextSummary.key_observations
    : [];
  const gaps = Array.isArray(contextSummary?.evidence_gaps)
    ? contextSummary.evidence_gaps
    : [];
  const tasks = Array.isArray(orchestratorPlan?.tasks)
    ? orchestratorPlan.tasks
    : [];
  const findings = Array.isArray(snapshot?.hypothesis_findings)
    ? snapshot.hypothesis_findings
    : [];

  return (
    <div className="space-y-5">
      <div className="rw-card rounded-[14px] px-4 py-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="text-[13px] text-muted">
          {snapshot === null
            ? "No investigation outputs are saved yet. Run the workflow in Investigation Progress to generate findings."
            : "Verified outputs and checkpoint state for this investigation."}
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[12.5px] font-medium text-ink bg-surface border border-border hover:border-border-strong rounded-[8px] disabled:opacity-50 cursor-pointer transition-colors"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          <span>Refresh</span>
        </button>
      </div>

      {error && <ErrorBanner error={error} onRetry={onRefresh} />}

      {loading && !stateData ? (
        <LoadingState message="Loading investigation findings..." />
      ) : !stateData && !error ? (
        <EmptyState
          title="No Findings Available"
          description="Investigation state could not be loaded for this incident."
        />
      ) : stateData ? (
        <div className="space-y-5">
          {/* Context Summary Observations & Evidence Gaps */}
          {contextSummary && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <section className="rw-card rounded-[14px] p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-[14.5px] font-semibold text-ink">
                    Key Observations
                  </h2>
                  <WorkflowStatusBadge
                    status={
                      contextSummary.readiness_verdict?.status || "Completed"
                    }
                  />
                </div>

                {observations.length === 0 ? (
                  <p className="text-[13px] text-muted">
                    No observations synthesized yet (offline minimal fallback or empty summary).
                  </p>
                ) : (
                  <ul className="space-y-2.5">
                    {observations.map((obs, idx) => (
                      <li
                        key={idx}
                        className="rounded-[10px] border border-border bg-surface-muted p-3 space-y-1 text-[13px]"
                      >
                        <div className="flex items-center justify-between gap-2 text-[11.5px] font-mono text-muted">
                          <span>{obs.timestamp || "Observed"}</span>
                          {obs.evidence_id && (
                            <IdPill id={obs.evidence_id} short={false} />
                          )}
                        </div>
                        <p className="text-ink">
                          {typeof obs === "string"
                            ? obs
                            : obs.observation || JSON.stringify(obs)}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="rw-card rounded-[14px] p-5 space-y-3">
                <h2 className="text-[14.5px] font-semibold text-ink">
                  Identified Evidence Gaps
                </h2>
                {gaps.length === 0 ? (
                  <p className="text-[13px] text-muted">
                    No evidence gaps reported.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {gaps.map((gap, idx) => (
                      <li
                        key={idx}
                        className="rounded-[10px] border border-warning-border bg-warning-bg px-3.5 py-2.5 text-[13px] text-ink"
                      >
                        {typeof gap === "string" ? gap : JSON.stringify(gap)}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          )}

          {/* Orchestrator Tasks & Hypothesis Slot Findings */}
          {(orchestratorPlan || snapshot?.orchestration_error || findings.length > 0) && (
            <section className="rw-card rounded-[14px] p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-[14.5px] font-semibold text-ink">
                  Planned Investigation Tasks & Execution Outputs
                </h2>
                <WorkflowStatusBadge
                  status={snapshot?.orchestration_status || "Pending"}
                />
              </div>

              {snapshot?.orchestration_error && (
                <ErrorBanner error={snapshot.orchestration_error} />
              )}

              {orchestratorPlan?.investigation_strategy?.overview && (
                <p className="text-[13.5px] text-text bg-surface-muted border border-border rounded-[10px] p-3.5">
                  {orchestratorPlan.investigation_strategy.overview}
                </p>
              )}

              {tasks.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {tasks.map((t, i) => (
                    <div
                      key={t.task_id || i}
                      className="rounded-[10px] border border-border bg-surface-muted p-3.5 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[12px] font-semibold text-accent">
                          {t.agent_role?.role_name || `Specialist ${i + 1}`}
                        </span>
                        <IdPill id={t.task_id} />
                      </div>
                      <div className="text-[13.5px] font-semibold text-ink">
                        {t.task?.title || t.title}
                      </div>
                      {t.task?.investigation_question && (
                        <p className="text-[12.5px] text-muted">
                          {t.task.investigation_question}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {findings.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-border">
                  <div className="flex items-center justify-between">
                    <span className="text-[13px] font-semibold text-ink">
                      Hypothesis Slot Outputs
                    </span>
                    <WorkflowStatusBadge status="In Development" />
                  </div>
                  <div className="space-y-2">
                    {findings.map((f, i) => (
                      <div
                        key={f.task_id || i}
                        className="rounded-[10px] border border-border bg-surface-muted p-3 text-[12.5px]"
                      >
                        <div className="font-semibold text-ink">
                          {f.task_title || f.task_id}
                        </div>
                        <div className="text-muted mt-0.5">{f.summary}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>
          )}

          {/* Upcoming Final Synthesis Notice */}
          <section className="rw-card rounded-[14px] p-5 flex flex-wrap items-center justify-between gap-4 border-dashed border-border-strong">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <Sparkles size={16} className="text-accent" />
                <h2 className="text-[14px] font-semibold text-ink">
                  Automated Root-Cause Synthesis & Contradiction Verification
                </h2>
              </div>
              <p className="text-[12.5px] text-muted">
                Ranked causal explanations, confidence scoring, and remediation playbooks are currently in development.
              </p>
            </div>
            <WorkflowStatusBadge status="Coming Soon" />
          </section>

          {/* Collapsible Raw Checkpoint JSON */}
          <div className="space-y-3">
            <button
              type="button"
              onClick={() => setShowRaw((v) => !v)}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[12.5px] font-medium text-ink cursor-pointer transition-colors"
            >
              {showRaw ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
              <span>
                {showRaw
                  ? "Hide Raw Checkpoint JSON"
                  : "Inspect Raw Checkpoint JSON"}
              </span>
            </button>

            {showRaw && (
              <JsonViewer
                data={stateData}
                label={`GET /api/incidents/${incidentId.slice(0, 8)}.../state`}
              />
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
