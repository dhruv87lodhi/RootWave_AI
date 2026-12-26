import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, FileBarChart2, RefreshCw, Sparkles } from "lucide-react";
import { getInvestigationState, listIncidents } from "../api/client";
import IdPill from "../components/IdPill";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/StateFeedback";
import {
  IncidentStatusBadge,
  SeverityBadge,
  WorkflowStatusBadge,
} from "../components/StatusBadge";
import { formatDateTime } from "../utils/format";

export default function ReportsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [incidents, setIncidents] = useState([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState(null);

  const [selectedIncidentId, setSelectedIncidentId] = useState(
    searchParams.get("incidentId") || ""
  );
  const [stateData, setStateData] = useState(null);
  const [stateLoading, setStateLoading] = useState(false);
  const [stateError, setStateError] = useState(null);

  const loadIncidents = useCallback(async () => {
    setLoadingList(true);
    setListError(null);
    try {
      const list = await listIncidents({ limit: 100, offset: 0 });
      const arr = Array.isArray(list) ? list : [];
      setIncidents(arr);
      if (arr.length > 0) {
        setSelectedIncidentId((prev) =>
          prev && arr.some((i) => i.incident_id === prev)
            ? prev
            : arr[0].incident_id
        );
      }
    } catch (err) {
      setListError(err.message || "Unable to load incidents");
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    loadIncidents();
  }, [loadIncidents]);

  const loadState = useCallback(async (id = selectedIncidentId) => {
    if (!id) return;
    setStateLoading(true);
    setStateError(null);
    try {
      const res = await getInvestigationState(id);
      setStateData(res);
    } catch (err) {
      setStateError(err.message || "Unable to load report state");
    } finally {
      setStateLoading(false);
    }
  }, [selectedIncidentId]);

  useEffect(() => {
    if (selectedIncidentId) {
      loadState(selectedIncidentId);
    }
  }, [selectedIncidentId, loadState]);

  const selectedIncident =
    incidents.find((i) => i.incident_id === selectedIncidentId) || null;
  const snapshot = stateData?.state_snapshot || null;
  const contextSummary = snapshot?.context_summary || null;
  const plan = snapshot?.orchestrator_plan || null;
  const observations = Array.isArray(contextSummary?.key_observations)
    ? contextSummary.key_observations
    : [];
  const gaps = Array.isArray(contextSummary?.evidence_gaps)
    ? contextSummary.evidence_gaps
    : [];
  const tasks = Array.isArray(plan?.tasks) ? plan.tasks : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="rw-display text-[24px] font-semibold text-ink tracking-tight">
              Investigation Reports
            </h1>
            <WorkflowStatusBadge status="In Development" />
          </div>
          <p className="text-[13.5px] text-muted mt-1">
            Review verified context summaries and orchestration outputs persisted by the investigation workflow.
          </p>
        </div>

        {selectedIncidentId && (
          <Link
            to={`/incidents/${selectedIncidentId}?tab=state`}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[13px] font-medium text-ink transition-colors"
          >
            <span>Open Findings Tab</span>
            <ArrowRight size={14} />
          </Link>
        )}
      </div>

      {listError && <ErrorBanner error={listError} onRetry={loadIncidents} />}

      {/* Selector */}
      <div className="rw-card rounded-[14px] p-4 flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[240px]">
          <label
            htmlFor="report-incident-select"
            className="block text-[12px] font-semibold text-muted mb-1"
          >
            Select Investigation
          </label>
          <select
            id="report-incident-select"
            value={selectedIncidentId}
            disabled={loadingList || incidents.length === 0}
            onChange={(e) => {
              const id = e.target.value;
              setSelectedIncidentId(id);
              setSearchParams(id ? { incidentId: id } : {}, { replace: true });
            }}
            className="w-full px-3 py-2 text-[13.5px] bg-surface-muted border border-border rounded-[9px] text-ink focus:outline-none focus:border-accent"
          >
            {incidents.length === 0 ? (
              <option value="">No incidents available</option>
            ) : (
              incidents.map((inc) => (
                <option key={inc.incident_id} value={inc.incident_id}>
                  [{inc.severity}] {inc.title}
                </option>
              ))
            )}
          </select>
        </div>

        <button
          type="button"
          onClick={() => selectedIncidentId && loadState(selectedIncidentId)}
          disabled={stateLoading || !selectedIncidentId}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[13px] font-medium text-ink disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw size={14} className={stateLoading ? "animate-spin" : ""} />
          <span>Refresh Report</span>
        </button>
      </div>

      {stateError && (
        <ErrorBanner
          error={stateError}
          onRetry={() => selectedIncidentId && loadState(selectedIncidentId)}
        />
      )}

      {loadingList || (stateLoading && !stateData) ? (
        <LoadingState message="Loading investigation output..." />
      ) : !selectedIncident ? (
        <EmptyState
          title="No incidents available"
          description="Register an incident and run the workflow to view investigation outputs."
        />
      ) : (
        <div className="space-y-5">
          {/* Report Header Summary */}
          <section className="rw-card rounded-[14px] p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <FileBarChart2 size={18} className="text-accent" />
                <h2 className="text-[16px] font-semibold text-ink">
                  {selectedIncident.title}
                </h2>
              </div>
              <div className="flex items-center gap-2">
                <SeverityBadge severity={selectedIncident.severity} />
                <IncidentStatusBadge status={selectedIncident.status} />
              </div>
            </div>
            <p className="text-[13.5px] text-text leading-relaxed">
              {selectedIncident.original_text}
            </p>
            <div className="flex flex-wrap items-center gap-4 pt-2 border-t border-border text-[12px] text-muted">
              <span>
                Incident ID: <IdPill id={selectedIncident.incident_id} />
              </span>
              <span>
                Service:{" "}
                <span className="font-mono text-ink">
                  {selectedIncident.affected_service || "—"}
                </span>
              </span>
              <span>
                Evidence Count:{" "}
                <span className="font-mono text-ink">
                  {stateData?.evidence_count ?? 0}
                </span>
              </span>
              <span>
                Last Checkpoint:{" "}
                <span className="font-mono text-ink">
                  {formatDateTime(snapshot?.completed_at)}
                </span>
              </span>
            </div>
          </section>

          {!snapshot ? (
            <EmptyState
              title="No workflow output generated yet"
              description="Run the investigation workflow first to populate Context Summary and Orchestrator findings."
              action={
                <Link
                  to={`/workflow?incidentId=${selectedIncident.incident_id}`}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[9px] bg-accent hover:bg-accent-hover text-white text-[13px] font-semibold"
                >
                  <span>Go to Workflow</span>
                  <ArrowRight size={14} />
                </Link>
              }
            />
          ) : (
            <>
              {contextSummary && (
                <section className="rw-card rounded-[14px] p-5 space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[14.5px] font-semibold text-ink">
                      Context Summary Output
                    </h3>
                    <WorkflowStatusBadge
                      status={
                        contextSummary.readiness_verdict?.status || "Completed"
                      }
                    />
                  </div>

                  {observations.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[12px] font-semibold uppercase tracking-wider text-muted">
                        Verified Observations ({observations.length})
                      </div>
                      <ul className="space-y-2">
                        {observations.map((obs, i) => (
                          <li
                            key={i}
                            className="rounded-[9px] border border-border bg-surface-muted p-3 text-[13px] flex flex-wrap items-center justify-between gap-2"
                          >
                            <span className="text-ink">
                              {typeof obs === "string"
                                ? obs
                                : obs.observation || JSON.stringify(obs)}
                            </span>
                            {obs.evidence_id && (
                              <IdPill id={obs.evidence_id} short={false} />
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {gaps.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[12px] font-semibold uppercase tracking-wider text-muted">
                        Evidence Gaps ({gaps.length})
                      </div>
                      <ul className="space-y-1.5 text-[13px] text-text list-disc pl-5">
                        {gaps.map((g, i) => (
                          <li key={i}>{String(g)}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </section>
              )}

              {tasks.length > 0 && (
                <section className="rw-card rounded-[14px] p-5 space-y-3">
                  <h3 className="text-[14.5px] font-semibold text-ink">
                    Planned Specialist Investigation Tasks ({tasks.length})
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {tasks.map((t, i) => (
                      <div
                        key={t.task_id || i}
                        className="rounded-[10px] border border-border bg-surface-muted p-3.5 space-y-1"
                      >
                        <div className="text-[12px] font-semibold text-accent">
                          {t.agent_role?.role_name || `Task ${i + 1}`}
                        </div>
                        <div className="text-[13.5px] font-medium text-ink">
                          {t.task?.title || t.title}
                        </div>
                        {t.task?.objective && (
                          <div className="text-[12.5px] text-muted">
                            {t.task.objective}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}

          {/* Planned Export / Final RCA Report Notice */}
          <section className="rw-card rounded-[14px] p-5 flex flex-wrap items-center justify-between gap-4 border-dashed border-border-strong">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <Sparkles size={16} className="text-accent" />
                <h3 className="text-[14px] font-semibold text-ink">
                  Exportable RCA Postmortem & Final Causal Report
                </h3>
              </div>
              <p className="text-[12.5px] text-muted">
                Automated root-cause synthesis, remediation recommendations, and Markdown/PDF report exports are not yet implemented.
              </p>
            </div>
            <WorkflowStatusBadge status="Coming Soon" />
          </section>
        </div>
      )}
    </div>
  );
}
