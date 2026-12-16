
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, Plus, Search } from "lucide-react";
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

function NewIncidentButton() {
  return (
    <Link
      to="/incidents/new"
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        gap: "8px",
        padding: "10px 16px",
        backgroundColor: "#263e5b",
        color: "#ffffff",
        fontSize: "13px",
        fontWeight: 600,
        borderRadius: "5px",
        textDecoration: "none",
        minWidth: "140px",
        position: "relative",
        zIndex: 10,
      }}
    >
      <Plus size={16} color="#ffffff" />
      <span
        style={{
          color: "#ffffff",
          display: "inline-block",
          visibility: "visible",
          opacity: 1,
        }}
      >
        New Incident
      </span>
    </Link>
  );
}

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
    <div className="space-y-4">
      {/* Page heading */}
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="rw-serif text-[22px] font-normal text-ink tracking-tight">
            Incident Records
          </h1>

          <p className="mt-0.5 text-[12px] text-muted">
            View and manage active and previous incidents
          </p>
        </div>

        <NewIncidentButton />
      </div>

      {/* Search and filters */}
      <div className="flex flex-wrap items-center gap-2 rounded-[8px] border border-border bg-surface p-2">
        <div className="relative min-w-[220px] flex-1">
          <Search
            size={16}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
          />

          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by incident, service, or ID..."
            aria-label="Search incidents"
            className="w-full rounded-[4px] border border-border bg-bg py-1.5 pl-8 pr-3 text-[13px] text-text placeholder:text-muted focus:border-accent focus:outline-none"
          />
        </div>

        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          aria-label="Filter by severity"
          className="rounded-[4px] border border-border bg-bg px-2.5 py-1.5 text-[13px] text-text focus:border-accent focus:outline-none"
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
          className="rounded-[4px] border border-border bg-bg px-2.5 py-1.5 text-[13px] text-text focus:border-accent focus:outline-none"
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
            className="cursor-pointer px-2.5 py-1.5 text-[12px] text-muted hover:text-ink"
          >
            Clear Filters
          </button>
        )}
      </div>

      {error && (
        <ErrorBanner error={error} onRetry={() => fetchPage(offset)} />
      )}

      {loading ? (
        <LoadingState message="Loading incident records..." />
      ) : incidents.length === 0 && !error ? (
        <EmptyState
          title="No incidents found"
          description="There are no incident records yet. Create a new incident to add details and upload supporting evidence."
          action={<NewIncidentButton />}
        />
      ) : filteredIncidents.length === 0 ? (
        <EmptyState
          title="No matching records"
          description="Try changing your search or adjusting the severity and status filters."
        />
      ) : (
        <div className="overflow-hidden rounded-[8px] border border-border bg-surface">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-border bg-surface-muted text-[12px] font-medium text-muted">
                  <th className="px-3 py-2">Incident</th>
                  <th className="w-36 px-3 py-2">Affected Service</th>
                  <th className="w-24 px-3 py-2">Severity</th>
                  <th className="w-28 px-3 py-2">Status</th>
                  <th className="w-40 px-3 py-2">Start Time</th>
                  <th className="w-40 px-3 py-2">Date Created</th>
                </tr>
              </thead>

              <tbody className="divide-y divide-border text-[13px]">
                {filteredIncidents.map((inc) => (
                  <tr
                    key={inc.incident_id}
                    onClick={() => navigate(`/incidents/${inc.incident_id}`)}
                    className="cursor-pointer hover:bg-bg"
                  >
                    <td className="px-3 py-2">
                      <div className="flex min-w-0 items-center gap-2">
                        <IdPill id={inc.incident_id} />

                        <Link
                          to={`/incidents/${inc.incident_id}`}
                          onClick={(e) => e.stopPropagation()}
                          className="truncate font-medium text-ink hover:text-accent"
                        >
                          {inc.title}
                        </Link>
                      </div>
                    </td>

                    <td className="max-w-[160px] truncate px-3 py-2 font-mono text-[12px] text-muted">
                      {inc.affected_service || "—"}
                    </td>

                    <td className="px-3 py-2">
                      <SeverityBadge severity={inc.severity} />
                    </td>

                    <td className="px-3 py-2">
                      <IncidentStatusBadge status={inc.status} />
                    </td>

                    <td className="whitespace-nowrap px-3 py-2 font-mono text-[12px] text-muted">
                      {formatDateTime(inc.started_at)}
                    </td>

                    <td className="whitespace-nowrap px-3 py-2 font-mono text-[12px] text-muted">
                      {formatDateTime(inc.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between border-t border-border bg-surface-muted px-3 py-2 text-[12px] text-muted">
            <span>
              Showing {filteredIncidents.length} of {incidents.length} loaded
              {offset > 0 ? ` (offset ${offset})` : ""}
            </span>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={!hasPrev}
                onClick={() =>
                  setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))
                }
                className="inline-flex cursor-pointer items-center gap-1 rounded-[4px] border border-border bg-surface px-2 py-1 text-ink hover:bg-neutral-bg disabled:cursor-not-allowed disabled:opacity-40"
              >
                <ChevronLeft size={16} />
                <span>Previous</span>
              </button>

              <button
                type="button"
                disabled={!hasNext}
                onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
                className="inline-flex cursor-pointer items-center gap-1 rounded-[4px] border border-border bg-surface px-2 py-1 text-ink hover:bg-neutral-bg disabled:cursor-not-allowed disabled:opacity-40"
              >
                <span>Next</span>
                <ChevronRight size={16} />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
