import {
  Clock,
  Database,
  FileText,
  GitBranch,
  ShieldCheck,
} from "lucide-react";
import IdPill from "./IdPill";
import {
  IncidentStatusBadge,
  SeverityBadge,
  WorkflowStatusBadge,
} from "./StatusBadge";
import { ErrorBanner, LoadingState } from "./StateFeedback";
import { formatDateTime } from "../utils/format";

export default function OverviewTab({
  incident,
  stateData,
  stateLoading,
  stateError,
  onRefreshState,
}) {
  const snapshot = stateData?.state_snapshot || null;
  const contextSummary = snapshot?.context_summary || null;

  const rawReadiness =
    contextSummary?.readiness_verdict?.status ||
    contextSummary?.readiness_verdict ||
    contextSummary?.verdict ||
    contextSummary?.status;

  const timelineEvents = [
    {
      label: "Incident Started",
      time: incident.started_at,
      tag: incident.severity || "UNKNOWN",
    },
    {
      label: "Record Created",
      time: incident.created_at,
      tag: incident.status || "OPEN",
    },
    {
      label: "Preparation Completed",
      time: snapshot?.completed_at || null,
      tag: snapshot?.completed_at ? "Completed" : "Pending",
    },
    {
      label: "Incident Ended",
      time: incident.ended_at,
      tag: incident.ended_at ? "Ended" : "Active / Unset",
    },
  ];

  return (
    <div className="space-y-5">
      {stateError && <ErrorBanner error={stateError} onRetry={onRefreshState} />}

      {stateLoading ? (
        <LoadingState message="Loading investigation summary..." />
      ) : (
        <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="rw-card rounded-[14px] p-5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[13px] font-medium text-muted">
                Workflow Status
              </span>
              <span className="w-8 h-8 rounded-[9px] bg-accent-soft text-accent flex items-center justify-center">
                <GitBranch size={16} />
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 pt-1">
              <WorkflowStatusBadge status={stateData?.status || "Not run"} />
              <span className="text-[12px] text-muted">
                {stateData?.checkpointer_active
                  ? "PostgreSQL saved"
                  : "In-memory session"}
              </span>
            </div>
          </div>

          <div className="rw-card rounded-[14px] p-5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[13px] font-medium text-muted">
                Supporting Evidence
              </span>
              <span className="w-8 h-8 rounded-[9px] bg-success-bg text-success flex items-center justify-center">
                <Database size={16} />
              </span>
            </div>
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-[26px] font-semibold text-ink tabular-nums leading-none">
                {stateData?.evidence_count ?? 0}
              </span>
              <span className="text-[12px] font-mono text-muted">
                {snapshot?.chunks_count !== undefined
                  ? `${snapshot.chunks_count} chunks prepared`
                  : "Chunks not prepared"}
              </span>
            </div>
          </div>

          <div className="rw-card rounded-[14px] p-5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[13px] font-medium text-muted">
                Context Readiness
              </span>
              <span className="w-8 h-8 rounded-[9px] bg-warning-bg text-warning flex items-center justify-center">
                <ShieldCheck size={16} />
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 pt-1">
              <WorkflowStatusBadge status={rawReadiness || "Pending"} />
              <span className="text-[12px] text-muted">
                {stateData?.orchestration_status
                  ? `Tasks: ${stateData.orchestration_status}`
                  : "Tasks not planned"}
              </span>
            </div>
          </div>
        </section>
      )}

      {stateData?.errors && stateData.errors.length > 0 && (
        <ErrorBanner error={stateData.errors.join("; ")} />
      )}

      {/* Incident Description */}
      <section className="rw-card rounded-[14px] p-5 space-y-2.5">
        <div className="flex items-center gap-2">
          <FileText size={16} className="text-accent" />
          <h2 className="text-[14.5px] font-semibold text-ink">
            Incident Description
          </h2>
        </div>
        <p className="text-[14px] text-text whitespace-pre-wrap leading-relaxed">
          {incident.original_text}
        </p>
      </section>

      {/* Lifecycle Timeline */}
      <section className="rw-card rounded-[14px] p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Clock size={16} className="text-accent" />
            <h2 className="text-[14.5px] font-semibold text-ink">
              Incident Timeline
            </h2>
          </div>
          <span className="text-[12px] font-mono text-muted">
            Last updated {formatDateTime(incident.updated_at)}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {timelineEvents.map((ev) => (
            <div
              key={ev.label}
              className="rounded-[10px] border border-border bg-surface-muted px-3.5 py-3 space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] font-medium text-muted">
                  {ev.label}
                </span>
                <span className="text-[11px] font-medium text-ink">
                  {ev.tag}
                </span>
              </div>
              <div className="font-mono text-[12px] text-ink">
                {formatDateTime(ev.time)}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Metadata Table */}
      <section className="rw-card rounded-[14px] overflow-hidden">
        <div className="px-5 py-3 border-b border-border bg-surface-muted">
          <h2 className="text-[14px] font-semibold text-ink">
            Incident Details & Traceability
          </h2>
        </div>
        <table className="w-full border-collapse text-[13.5px]">
          <tbody className="divide-y divide-border">
            <tr>
              <th className="w-44 py-2.5 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted">
                Incident ID
              </th>
              <td className="py-2.5 px-5">
                <IdPill id={incident.incident_id} short={false} />
              </td>
              <th className="w-44 py-2.5 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted hidden md:table-cell">
                Affected Service
              </th>
              <td className="py-2.5 px-5 font-mono text-[12.5px] text-ink hidden md:table-cell">
                {incident.affected_service || "—"}
              </td>
            </tr>
            <tr className="md:hidden">
              <th className="py-2.5 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted">
                Affected Service
              </th>
              <td className="py-2.5 px-5 font-mono text-[12.5px] text-ink">
                {incident.affected_service || "—"}
              </td>
            </tr>
            <tr>
              <th className="py-2.5 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted">
                Severity
              </th>
              <td className="py-2.5 px-5">
                <SeverityBadge severity={incident.severity} />
              </td>
              <th className="py-2.5 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted hidden md:table-cell">
                Status
              </th>
              <td className="py-2.5 px-5 hidden md:table-cell">
                <IncidentStatusBadge status={incident.status} />
              </td>
            </tr>
            <tr>
              <th className="py-2.5 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted">
                Workflow Thread ID
              </th>
              <td className="py-2.5 px-5" colSpan={3}>
                <IdPill id={stateData?.thread_id} short={false} />
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  );
}
