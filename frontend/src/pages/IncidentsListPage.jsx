import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ChevronLeft,
  ChevronRight,
  Plus,
  RefreshCw,
  Search,
} from "lucide-react";
import { listIncidents } from "../api/client";
import IdPill from "../components/IdPill";
import {
  IncidentStatusBadge,
  SeverityBadge,
} from "../components/StatusBadge";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/StateFeedback";
import { formatDateTime } from "../utils/format";

const PAGE_LIMIT = 50;
const SEVERITY_OPTIONS = ["ALL", "SEV1", "SEV2", "SEV3", "SEV4", "UNKNOWN"];
const STATUS_OPTIONS = ["ALL", "OPEN", "INVESTIGATING", "RESOLVED", "CLOSED"];

export default function IncidentsListPage() {
  const navigate = useNavigate();
  const [incidents, setIncidents] = useState([]);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [severityFilter, setSeverityFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");

  const fetchPage = useCallback(async (targetOffset) => {
    setLoading(true);
    setError(null);
    try {
      const data = await listIncidents({
        limit: PAGE_LIMIT,
        offset: targetOffset,
      });
      setIncidents(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Unable to load incident records");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchPage(offset);
  }, [fetchPage, offset]);

  const filteredIncidents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return incidents.filter((item) => {
      if (severityFilter !== "ALL" && item.severity !== severityFilter) {
        return false;
      }
      if (statusFilter !== "ALL" && item.status !== statusFilter) {
        return false;
      }
      if (!q) return true;
      const title = (item.title || "").toLowerCase();
      const service = (item.affected_service || "").toLowerCase();
      const id = (item.incident_id || "").toLowerCase();
      return title.includes(q) || service.includes(q) || id.includes(q);
    });
  }, [incidents, searchQuery, severityFilter, statusFilter]);

  const hasFilters =
    searchQuery.trim() !== "" ||
    severityFilter !== "ALL" ||
    statusFilter !== "ALL";

  const hasPrev = offset > 0;
  const hasNext = incidents.length === PAGE_LIMIT;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="rw-display text-[24px] font-semibold text-ink tracking-tight">
            Investigations
          </h1>
          <p className="text-[13.5px] text-muted mt-1">
            Browse all tracked incidents, filter by severity or status, and open any record to inspect evidence and workflow progress.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => fetchPage(offset)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[13px] font-medium text-ink disabled:opacity-50 cursor-pointer transition-colors"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            <span>Refresh</span>
          </button>

          <Link
            to="/incidents/new"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[9px] bg-accent hover:bg-accent-hover text-white text-[13.5px] font-semibold shadow-[0_4px_12px_rgba(65,109,255,0.28)] transition-colors"
          >
            <Plus size={16} />
            <span>New Investigation</span>
          </Link>
        </div>
      </div>

      {/* Search & Filters */}
      <div className="rw-card rounded-[12px] p-3 flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[220px]">
          <Search
            size={15}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-muted pointer-events-none"
          />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by incident ID, title, or affected service..."
            aria-label="Search incidents"
            className="w-full pl-9 pr-3 py-2 text-[13px] bg-surface-muted border border-border rounded-[8px] text-ink placeholder:text-muted focus:outline-none focus:border-accent"
          />
        </div>

        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          aria-label="Filter by severity"
          className="px-3 py-2 text-[13px] bg-surface-muted border border-border rounded-[8px] text-ink focus:outline-none focus:border-accent"
        >
          {SEVERITY_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              {opt === "ALL" ? "All Severities" : opt}
            </option>
          ))}
        </select>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
          className="px-3 py-2 text-[13px] bg-surface-muted border border-border rounded-[8px] text-ink focus:outline-none focus:border-accent"
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              {opt === "ALL" ? "All Statuses" : opt}
            </option>
          ))}
        </select>

        {hasFilters && (
          <button
            type="button"
            onClick={() => {
              setSearchQuery("");
              setSeverityFilter("ALL");
              setStatusFilter("ALL");
            }}
            className="px-3 py-2 text-[12.5px] font-medium text-muted hover:text-ink cursor-pointer transition-colors"
          >
            Clear Filters
          </button>
        )}
      </div>

      {error && <ErrorBanner error={error} onRetry={() => fetchPage(offset)} />}

      {loading ? (
        <LoadingState message="Loading investigations..." />
      ) : incidents.length === 0 && !error ? (
        <EmptyState
          title="No investigations found"
          description="There are no incident records yet. Start a new investigation to attach evidence and run the workflow."
          action={
            <Link
              to="/incidents/new"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[9px] bg-accent hover:bg-accent-hover text-white text-[13px] font-semibold"
            >
              <Plus size={15} />
              <span>New Investigation</span>
            </Link>
          }
        />
      ) : filteredIncidents.length === 0 ? (
        <EmptyState
          title="No matching investigations"
          description="Try updating your search query or adjusting the severity and status filters."
        />
      ) : (
        <div className="rw-card rounded-[14px] overflow-hidden">
          <table className="w-full border-collapse text-left table-fixed">
            <thead>
              <tr className="border-b border-border bg-surface-muted text-[11.5px] font-semibold uppercase tracking-wider text-muted">
                <th className="py-3 px-4 w-28">ID</th>
                <th className="py-3 px-4">Incident Title</th>
                <th className="py-3 px-4 w-24">Severity</th>
                <th className="py-3 px-4 w-40 hidden md:table-cell">Service</th>
                <th className="py-3 px-4 w-32">Status</th>
                <th className="py-3 px-4 w-44 hidden sm:table-cell">Last Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-[13.5px]">
              {filteredIncidents.map((inc) => (
                <tr
                  key={inc.incident_id}
                  onClick={() => navigate(`/incidents/${inc.incident_id}`)}
                  className="hover:bg-accent-soft/45 cursor-pointer transition-colors"
                >
                  <td className="py-3.5 px-4 align-middle">
                    <IdPill id={inc.incident_id} />
                  </td>
                  <td className="py-3.5 px-4 align-middle">
                    <Link
                      to={`/incidents/${inc.incident_id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="font-medium text-ink hover:text-accent block truncate"
                      title={inc.title}
                    >
                      {inc.title}
                    </Link>
                    <div className="text-[11.5px] font-mono text-muted mt-0.5 md:hidden truncate">
                      {inc.affected_service || "—"}
                    </div>
                  </td>
                  <td className="py-3.5 px-4 align-middle">
                    <SeverityBadge severity={inc.severity} />
                  </td>
                  <td className="py-3.5 px-4 align-middle text-text font-mono text-[12px] truncate hidden md:table-cell">
                    {inc.affected_service || "—"}
                  </td>
                  <td className="py-3.5 px-4 align-middle">
                    <IncidentStatusBadge status={inc.status} />
                  </td>
                  <td className="py-3.5 px-4 align-middle font-mono text-[12px] text-muted whitespace-nowrap hidden sm:table-cell">
                    {formatDateTime(inc.updated_at || inc.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="flex items-center justify-between px-4 py-3 border-t border-border bg-surface-muted text-[12px] text-muted">
            <span>
              Showing {filteredIncidents.length} of {incidents.length} loaded
              {offset > 0 ? ` (offset ${offset})` : ""}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!hasPrev}
                onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[8px] bg-surface border border-border text-ink disabled:opacity-40 disabled:cursor-not-allowed hover:border-border-strong cursor-pointer transition-colors"
              >
                <ChevronLeft size={14} />
                <span>Previous</span>
              </button>
              <button
                type="button"
                disabled={!hasNext}
                onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[8px] bg-surface border border-border text-ink disabled:opacity-40 disabled:cursor-not-allowed hover:border-border-strong cursor-pointer transition-colors"
              >
                <span>Next</span>
                <ChevronRight size={14} />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
