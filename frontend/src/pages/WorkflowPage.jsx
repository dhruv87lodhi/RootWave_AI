import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, RefreshCw } from "lucide-react";
import { getInvestigationState, listIncidents } from "../api/client";
import PipelineTab from "../components/PipelineTab";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/StateFeedback";

export default function WorkflowPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [incidents, setIncidents] = useState([]);
  const [incidentsLoading, setIncidentsLoading] = useState(true);
  const [incidentsError, setIncidentsError] = useState(null);

  const [selectedIncidentId, setSelectedIncidentId] = useState(
    searchParams.get("incidentId") || ""
  );

  const [stateData, setStateData] = useState(null);
  const [stateLoading, setStateLoading] = useState(false);
  const [stateError, setStateError] = useState(null);

  const loadIncidents = useCallback(async () => {
    setIncidentsLoading(true);
    setIncidentsError(null);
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
      setIncidentsError(err.message || "Unable to load incidents");
    } finally {
      setIncidentsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadIncidents();
  }, [loadIncidents]);

  const loadState = useCallback(async (incidentId = selectedIncidentId) => {
    if (!incidentId) return;
    setStateLoading(true);
    setStateError(null);
    try {
      const data = await getInvestigationState(incidentId);
      setStateData(data);
    } catch (err) {
      setStateError(err.message || "Unable to load workflow state");
    } finally {
      setStateLoading(false);
    }
  }, [selectedIncidentId]);

  useEffect(() => {
    if (selectedIncidentId) {
      loadState(selectedIncidentId);
    }
  }, [selectedIncidentId, loadState]);

  const handleSelectIncident = (id) => {
    setSelectedIncidentId(id);
    setSearchParams(id ? { incidentId: id } : {}, { replace: true });
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="rw-display text-[24px] font-semibold text-ink tracking-tight">
            Investigation Workflow
          </h1>
          <p className="text-[13.5px] text-muted mt-1">
            Monitor and run the 6-stage investigation workflow for any tracked incident.
          </p>
        </div>

        {selectedIncidentId && (
          <Link
            to={`/incidents/${selectedIncidentId}`}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[13px] font-medium text-ink transition-colors"
          >
            <span>Open Incident Details</span>
            <ArrowRight size={14} />
          </Link>
        )}
      </div>

      {incidentsError && (
        <ErrorBanner error={incidentsError} onRetry={loadIncidents} />
      )}

      {/* Incident Selector */}
      <div className="rw-card rounded-[14px] p-4 flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[240px]">
          <label
            htmlFor="workflow-incident-select"
            className="block text-[12px] font-semibold text-muted mb-1"
          >
            Select Incident
          </label>
          <select
            id="workflow-incident-select"
            value={selectedIncidentId}
            disabled={incidentsLoading || incidents.length === 0}
            onChange={(e) => handleSelectIncident(e.target.value)}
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
          <span>Refresh State</span>
        </button>
      </div>

      {stateError && (
        <ErrorBanner
          error={stateError}
          onRetry={() => selectedIncidentId && loadState(selectedIncidentId)}
        />
      )}

      {incidentsLoading || (stateLoading && !stateData) ? (
        <LoadingState message="Loading workflow state..." />
      ) : incidents.length === 0 ? (
        <EmptyState
          title="No incidents available"
          description="Create an incident first to run and inspect the 6-stage investigation workflow."
        />
      ) : selectedIncidentId ? (
        <PipelineTab
          incidentId={selectedIncidentId}
          stateData={stateData}
          onInvestigationComplete={() => loadState(selectedIncidentId)}
        />
      ) : null}
    </div>
  );
}
