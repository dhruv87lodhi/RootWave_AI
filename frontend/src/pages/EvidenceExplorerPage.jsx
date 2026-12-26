import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  FolderSearch,
  RefreshCw,
  Search,
} from "lucide-react";
import { listEvidence, listIncidents } from "../api/client";
import EvidenceDrawer from "../components/EvidenceDrawer";
import IdPill from "../components/IdPill";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/StateFeedback";
import { formatDateTime, formatScore } from "../utils/format";

const CATEGORIES = [
  { id: "ALL", label: "All Sources" },
  { id: "JIRA", label: "Jira" },
  { id: "SLACK", label: "Slack" },
  { id: "LOGS", label: "Logs" },
  { id: "METRICS", label: "Metrics" },
];

function classifyEvidenceCategory(item) {
  const type = String(item.evidence_type || "").toLowerCase();
  const source = String(item.source_name || "").toLowerCase();
  const combined = `${type} ${source}`;

  if (
    combined.includes("jira") ||
    combined.includes("ticket") ||
    combined.includes("hotfix") ||
    combined.includes("issue")
  ) {
    return "JIRA";
  }
  if (
    combined.includes("slack") ||
    combined.includes("chat") ||
    combined.includes("message")
  ) {
    return "SLACK";
  }
  if (
    combined.includes("metric") ||
    combined.includes("prometheus") ||
    combined.includes("datadog")
  ) {
    return "METRICS";
  }
  if (
    combined.includes("log") ||
    combined.includes("k8s") ||
    combined.includes("kubernetes") ||
    combined.includes("crashloop") ||
    combined.includes("oom") ||
    combined.includes("tls")
  ) {
    return "LOGS";
  }
  return "OTHER";
}

export default function EvidenceExplorerPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [incidents, setIncidents] = useState([]);
  const [incidentsLoading, setIncidentsLoading] = useState(true);
  const [incidentsError, setIncidentsError] = useState(null);

  const [selectedIncidentId, setSelectedIncidentId] = useState(
    searchParams.get("incidentId") || ""
  );

  const [evidence, setEvidence] = useState([]);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState(null);

  const [category, setCategory] = useState("ALL");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedItem, setSelectedItem] = useState(null);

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

  const loadEvidence = useCallback(async (incidentId) => {
    if (!incidentId) return;
    setEvidenceLoading(true);
    setEvidenceError(null);
    try {
      const items = await listEvidence(incidentId, { limit: 200, offset: 0 });
      setEvidence(Array.isArray(items) ? items : []);
    } catch (err) {
      setEvidenceError(err.message || "Unable to load evidence");
      setEvidence([]);
    } finally {
      setEvidenceLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedIncidentId) {
      loadEvidence(selectedIncidentId);
    }
  }, [selectedIncidentId, loadEvidence]);

  const categoryCounts = useMemo(() => {
    const counts = { ALL: evidence.length, JIRA: 0, SLACK: 0, LOGS: 0, METRICS: 0 };
    for (const item of evidence) {
      const cat = classifyEvidenceCategory(item);
      if (counts[cat] !== undefined) counts[cat] += 1;
    }
    return counts;
  }, [evidence]);

  const filteredEvidence = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return evidence.filter((item) => {
      if (category !== "ALL" && classifyEvidenceCategory(item) !== category) {
        return false;
      }
      if (!q) return true;
      return (
        String(item.evidence_id || "").toLowerCase().includes(q) ||
        String(item.source_name || "").toLowerCase().includes(q) ||
        String(item.evidence_type || "").toLowerCase().includes(q) ||
        String(item.source_record_id || "").toLowerCase().includes(q) ||
        String(item.original_ref || "").toLowerCase().includes(q) ||
        String(item.excerpt || "").toLowerCase().includes(q)
      );
    });
  }, [evidence, category, searchQuery]);

  const handleSelectIncident = (id) => {
    setSelectedIncidentId(id);
    setCategory("ALL");
    setSearchParams(id ? { incidentId: id } : {}, { replace: true });
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="rw-display text-[24px] font-semibold text-ink tracking-tight">
            Evidence Explorer
          </h1>
          <p className="text-[13.5px] text-muted mt-1">
            Inspect normalized evidence across Jira, Slack, logs, and metrics with full source traceability.
          </p>
        </div>

        {selectedIncidentId && (
          <Link
            to={`/incidents/${selectedIncidentId}?tab=evidence`}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-accent hover:bg-accent-hover text-white text-[13px] font-semibold transition-colors"
          >
            <span>Upload More Evidence</span>
            <ArrowRight size={15} />
          </Link>
        )}
      </div>

      {incidentsError && (
        <ErrorBanner error={incidentsError} onRetry={loadIncidents} />
      )}

      {/* Incident Selector & Search Toolbar */}
      <div className="rw-card rounded-[14px] p-4 space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center">
          <div className="md:col-span-6">
            <label
              htmlFor="evidence-incident-select"
              className="block text-[12px] font-semibold text-muted mb-1"
            >
              Investigation Incident
            </label>
            <select
              id="evidence-incident-select"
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

          <div className="md:col-span-5">
            <label
              htmlFor="evidence-search"
              className="block text-[12px] font-semibold text-muted mb-1"
            >
              Search Evidence
            </label>
            <div className="relative">
              <Search
                size={15}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-muted pointer-events-none"
              />
              <input
                id="evidence-search"
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search source, ref ID, excerpt, or UUID..."
                className="w-full pl-9 pr-3 py-2 text-[13.5px] bg-surface-muted border border-border rounded-[9px] text-ink placeholder:text-muted focus:outline-none focus:border-accent"
              />
            </div>
          </div>

          <div className="md:col-span-1 flex md:justify-end md:pt-5">
            <button
              type="button"
              onClick={() => selectedIncidentId && loadEvidence(selectedIncidentId)}
              disabled={evidenceLoading || !selectedIncidentId}
              className="w-full md:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[13px] font-medium text-ink disabled:opacity-50 cursor-pointer"
              title="Refresh evidence"
            >
              <RefreshCw
                size={14}
                className={evidenceLoading ? "animate-spin" : ""}
              />
              <span className="md:hidden">Refresh</span>
            </button>
          </div>
        </div>

        {/* Category Filter Chips */}
        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-border">
          {CATEGORIES.map((cat) => {
            const active = category === cat.id;
            return (
              <button
                key={cat.id}
                type="button"
                onClick={() => setCategory(cat.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12.5px] font-medium border cursor-pointer transition-colors ${
                  active
                    ? "bg-accent text-white border-accent"
                    : "bg-surface-muted text-text border-border hover:border-border-strong"
                }`}
              >
                <span>{cat.label}</span>
                <span
                  className={`font-mono text-[11px] px-1.5 py-0.2 rounded-full ${
                    active ? "bg-white/20 text-white" : "bg-surface text-muted"
                  }`}
                >
                  {categoryCounts[cat.id]}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {evidenceError && (
        <ErrorBanner
          error={evidenceError}
          onRetry={() => selectedIncidentId && loadEvidence(selectedIncidentId)}
        />
      )}

      {incidentsLoading || evidenceLoading ? (
        <LoadingState message="Loading evidence records..." />
      ) : incidents.length === 0 ? (
        <EmptyState
          title="No incidents available"
          description="Create an incident first to upload and explore telemetry evidence."
        />
      ) : evidence.length === 0 ? (
        <EmptyState
          title="No evidence attached to this incident"
          description="Upload .json, .jsonl, .csv, .log, or .txt telemetry files in the incident Evidence tab."
          action={
            <Link
              to={`/incidents/${selectedIncidentId}?tab=evidence`}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[9px] bg-accent hover:bg-accent-hover text-white text-[13px] font-semibold"
            >
              <FolderSearch size={15} />
              <span>Attach Evidence</span>
            </Link>
          }
        />
      ) : filteredEvidence.length === 0 ? (
        <EmptyState
          title="No matching evidence"
          description="Try switching the source category or clearing your search query."
        />
      ) : (
        <div className="rw-card rounded-[14px] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-border bg-surface-muted text-[11.5px] font-semibold uppercase tracking-wider text-muted">
                  <th className="py-3 px-4 w-28">ID</th>
                  <th className="py-3 px-4 w-40">Source</th>
                  <th className="py-3 px-4 w-32">Type</th>
                  <th className="py-3 px-4 w-36">Original Ref</th>
                  <th className="py-3 px-4 w-40">Timestamp</th>
                  <th className="py-3 px-4">Excerpt</th>
                  <th className="py-3 px-4 w-24 text-right">Reliability</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-[13px]">
                {filteredEvidence.map((item) => (
                  <tr
                    key={item.evidence_id}
                    onClick={() => setSelectedItem(item)}
                    className="hover:bg-accent-soft/45 cursor-pointer transition-colors"
                  >
                    <td className="py-3 px-4">
                      <IdPill id={item.evidence_id} />
                    </td>
                    <td className="py-3 px-4 font-medium text-ink truncate max-w-[170px]">
                      {item.source_name || item.source_type || "—"}
                    </td>
                    <td className="py-3 px-4 font-mono text-[12px] text-muted whitespace-nowrap">
                      {item.evidence_type}
                    </td>
                    <td className="py-3 px-4">
                      {item.source_record_id ? (
                        <IdPill id={item.source_record_id} short={false} />
                      ) : item.original_ref ? (
                        <IdPill id={item.original_ref} />
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                    <td className="py-3 px-4 font-mono text-[12px] text-muted whitespace-nowrap">
                      {formatDateTime(item.event_time)}
                    </td>
                    <td className="py-3 px-4 text-text max-w-md truncate">
                      {item.excerpt || "—"}
                    </td>
                    <td className="py-3 px-4 font-mono text-[12px] text-accent font-medium text-right">
                      {formatScore(item.reliability_score)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <EvidenceDrawer
        item={selectedItem}
        onClose={() => setSelectedItem(null)}
      />
    </div>
  );
}
