import { useCallback, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { getIncident, getInvestigationState } from "../api/client";
import EvidenceTab from "../components/EvidenceTab";
import IdPill from "../components/IdPill";
import OverviewTab from "../components/OverviewTab";
import PipelineTab from "../components/PipelineTab";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/StateFeedback";
import StateTab from "../components/StateTab";
import {
  IncidentStatusBadge,
  SeverityBadge,
} from "../components/StatusBadge";
import { formatDateTime } from "../utils/format";

const TABS = [
  { id: "overview", label: "Incident Summary" },
  { id: "evidence", label: "Evidence" },
  { id: "pipeline", label: "Investigation Progress" },
  { id: "state", label: "Findings" },
];

export default function IncidentDetailPage() {
  const { id } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = TABS.some((t) => t.id === searchParams.get("tab"))
    ? searchParams.get("tab")
    : "overview";

  const [incident, setIncident] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [stateData, setStateData] = useState(null);
  const [stateLoading, setStateLoading] = useState(true);
  const [stateError, setStateError] = useState(null);

  const loadIncident = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getIncident(id);
      setIncident(data);
    } catch (err) {
      setError(err.message || "Unable to load incident details");
      setIncident(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  const loadState = useCallback(async () => {
    setStateLoading(true);
    setStateError(null);
    try {
      const data = await getInvestigationState(id);
      setStateData(data);
    } catch (err) {
      setStateError(err.message || "Unable to load investigation state");
    } finally {
      setStateLoading(false);
    }
  }, [id]);

  useEffect(() => {
    loadIncident();
    loadState();
  }, [loadIncident, loadState]);

  const setTab = (tabId) => {
    setSearchParams({ tab: tabId }, { replace: true });
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-muted hover:text-ink transition-colors"
        >
          <ArrowLeft size={15} />
          <span>Back to Investigations</span>
        </Link>
        <LoadingState message="Loading incident details..." />
      </div>
    );
  }

  if (error || !incident) {
    return (
      <div className="space-y-4">
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-muted hover:text-ink transition-colors"
        >
          <ArrowLeft size={15} />
          <span>Back to Investigations</span>
        </Link>
        {error ? (
          <ErrorBanner error={error} onRetry={loadIncident} />
        ) : (
          <EmptyState
            title="Incident not found"
            description="This incident record could not be found."
          />
        )}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div>
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-muted hover:text-ink transition-colors"
        >
          <ArrowLeft size={15} />
          <span>All Investigations</span>
        </Link>

        <div className="mt-2.5 rw-card rounded-[14px] p-5 space-y-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <IdPill id={incident.incident_id} />
            <h1 className="rw-display text-[20px] font-semibold text-ink tracking-tight">
              {incident.title}
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[12.5px] text-muted">
            <div className="inline-flex items-center gap-2">
              <span>Severity</span>
              <SeverityBadge severity={incident.severity} />
            </div>
            <div className="inline-flex items-center gap-2">
              <span>Status</span>
              <IncidentStatusBadge status={incident.status} />
            </div>
            <div>
              <span>Affected Service </span>
              <span className="font-mono text-ink font-medium">
                {incident.affected_service || "—"}
              </span>
            </div>
            <div>
              <span>Started </span>
              <span className="font-mono text-ink">
                {formatDateTime(incident.started_at)}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="border-b border-border flex items-center gap-6 overflow-x-auto">
        {TABS.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setTab(tab.id)}
              className={`pb-3 text-[13.5px] font-medium border-b-2 -mb-px whitespace-nowrap cursor-pointer transition-colors ${
                isActive
                  ? "border-accent text-accent font-semibold"
                  : "border-transparent text-muted hover:text-ink"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === "overview" && (
        <OverviewTab
          incident={incident}
          stateData={stateData}
          stateLoading={stateLoading}
          stateError={stateError}
          onRefreshState={loadState}
        />
      )}

      {activeTab === "evidence" && (
        <EvidenceTab
          incidentId={incident.incident_id}
          onEvidenceUploaded={loadState}
        />
      )}

      {activeTab === "pipeline" && (
        <PipelineTab
          incidentId={incident.incident_id}
          stateData={stateData}
          onInvestigationComplete={loadState}
        />
      )}

      {activeTab === "state" && (
        <StateTab
          incidentId={incident.incident_id}
          stateData={stateData}
          loading={stateLoading}
          error={stateError}
          onRefresh={loadState}
        />
      )}
    </div>
  );
}
