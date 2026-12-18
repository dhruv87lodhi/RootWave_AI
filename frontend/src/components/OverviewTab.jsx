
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
  return (
    <div className="space-y-4">
      <section className="bg-surface border border-border rounded-[8px] p-4 space-y-2">
        <h2 className="text-[13px] font-semibold text-ink">Incident Description</h2>
        <p className="text-[13px] text-text whitespace-pre-wrap leading-relaxed">
          {incident.original_text}
        </p>
      </section>

      <section className="bg-surface border border-border rounded-[8px] overflow-hidden">
        <div className="px-4 py-2.5 border-b border-border bg-surface-muted">
          <h2 className="text-[13px] font-semibold text-ink">
            Incident Details
          </h2>
        </div>
        <table className="w-full border-collapse text-[13px]">
          <tbody className="divide-y divide-border">
            <tr>
              <th className="w-44 py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                Incident ID
              </th>
              <td className="py-2 px-4">
                <IdPill id={incident.incident_id} />
              </td>
              <th className="w-44 py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                Affected Service
              </th>
              <td className="py-2 px-4 font-mono text-[12px] text-ink">
                {incident.affected_service || "—"}
              </td>
            </tr>
            <tr>
              <th className="py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                Severity Level
              </th>
              <td className="py-2 px-4">
                <SeverityBadge severity={incident.severity} />
              </td>
              <th className="py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                Current Status
              </th>
              <td className="py-2 px-4">
                <IncidentStatusBadge status={incident.status} />
              </td>
            </tr>
            <tr>
              <th className="py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                Start Time
              </th>
              <td className="py-2 px-4 font-mono text-[12px] text-muted">
                {formatDateTime(incident.started_at)}
              </td>
              <th className="py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                End Time
              </th>
              <td className="py-2 px-4 font-mono text-[12px] text-muted">
                {formatDateTime(incident.ended_at)}
              </td>
            </tr>
            <tr>
              <th className="py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                Date Created
              </th>
              <td className="py-2 px-4 font-mono text-[12px] text-muted">
                {formatDateTime(incident.created_at)}
              </td>
              <th className="py-2 px-4 text-left text-[12px] font-medium text-muted bg-surface-muted">
                Last Updated
              </th>
              <td className="py-2 px-4 font-mono text-[12px] text-muted">
                {formatDateTime(incident.updated_at)}
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="bg-surface border border-border rounded-[8px] p-4 space-y-2">
        <h2 className="text-[13px] font-semibold text-ink">Investigation Workflow</h2>

        {stateLoading ? (
          <LoadingState message="Loading investigation status..." />
        ) : stateError ? (
          <ErrorBanner error={stateError} onRetry={onRefreshState} />
        ) : stateData ? (
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-muted">
            <div className="inline-flex items-center gap-2">
              <span>Workflow Status:</span>
              <WorkflowStatusBadge status={stateData.status} />
            </div>
            {stateData.orchestration_status && (
              <div className="inline-flex items-center gap-2">
                <span>Orchestration:</span>
                <WorkflowStatusBadge status={stateData.orchestration_status} />
              </div>
            )}
            {stateData.aggregation_status && (
              <div className="inline-flex items-center gap-2">
                <span>Aggregation:</span>
                <WorkflowStatusBadge status={stateData.aggregation_status} />
              </div>
            )}
            <div className="inline-flex items-center gap-1.5">
              <span>Thread ID:</span>
              <IdPill id={stateData.thread_id} short={false} />
            </div>
            <div>
              <span>Evidence Items: </span>
              <span className="font-mono text-ink">
                {stateData.evidence_count ?? 0}
              </span>
            </div>
            <div>
              <span>Checkpointer: </span>
              <span className="text-ink">
                {stateData.checkpointer_active ? "Active" : "Inactive"}
              </span>
            </div>
            {stateData.checkpoint_id && (
              <div className="inline-flex items-center gap-1.5">
                <span>Checkpoint ID:</span>
                <IdPill id={stateData.checkpoint_id} />
              </div>
            )}
            <div>
              <span>State Snapshot: </span>
              <span className="text-ink">
                {stateData.state_snapshot ? "Persisted" : "Not yet available"}
              </span>
            </div>
          </div>
        ) : (
          <p className="text-[13px] text-muted">No investigation state is available yet.</p>
        )}

        {Array.isArray(stateData?.api_limit_warnings) &&
          stateData.api_limit_warnings.length > 0 && (
            <ErrorBanner
              error={`API Limit Reached: ${stateData.api_limit_warnings.join(" | ")}`}
            />
          )}
        {stateData?.errors && stateData.errors.length > 0 && (
          <ErrorBanner error={stateData.errors.join("; ")} />
        )}
      </section>
    </div>
  );
}
