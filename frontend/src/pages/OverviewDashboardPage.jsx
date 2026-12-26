import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FolderSearch,
  GitBranch,
  Layers,
  Plus,
  RefreshCw,
} from "lucide-react";
import { listIncidents } from "../api/client";
import IdPill from "../components/IdPill";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/StateFeedback";
import {
  IncidentStatusBadge,
  SeverityBadge,
} from "../components/StatusBadge";
import { formatDateTime } from "../utils/format";

const PAGE_LIMIT = 100;

export default function OverviewDashboardPage() {
  const [incidents, setIncidents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadIncidents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listIncidents({ limit: PAGE_LIMIT, offset: 0 });
      setIncidents(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Unable to load investigation overview");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadIncidents();
  }, [loadIncidents]);

  const metrics = useMemo(() => {
    const statusCounts = {
      OPEN: 0,
      INVESTIGATING: 0,
      RESOLVED: 0,
      CLOSED: 0,
    };
    const activeList = [];
    const attentionList = [];

    for (const inc of incidents) {
      const st = inc.status || "OPEN";
      if (statusCounts[st] !== undefined) {
        statusCounts[st] += 1;
      }

      const isActive = st === "OPEN" || st === "INVESTIGATING";
      if (isActive) {
        activeList.push(inc);
      }

      if (
        isActive &&
        (inc.severity === "SEV1" || inc.severity === "SEV2")
      ) {
        attentionList.push(inc);
      }
    }

    const recentList = [...incidents].sort((a, b) => {
      const ta = new Date(a.updated_at || a.created_at || 0).getTime();
      const tb = new Date(b.updated_at || b.created_at || 0).getTime();
      return tb - ta;
    });

    const total = incidents.length || 1;
    const statusBreakdown = [
      {
        key: "OPEN",
        label: "Open",
        count: statusCounts.OPEN,
        pct: Math.round((statusCounts.OPEN / total) * 100),
        barClass: "bg-accent",
      },
      {
        key: "INVESTIGATING",
        label: "Investigating",
        count: statusCounts.INVESTIGATING,
        pct: Math.round((statusCounts.INVESTIGATING / total) * 100),
        barClass: "bg-warning",
      },
      {
        key: "RESOLVED",
        label: "Resolved",
        count: statusCounts.RESOLVED,
        pct: Math.round((statusCounts.RESOLVED / total) * 100),
        barClass: "bg-success",
      },
      {
        key: "CLOSED",
        label: "Closed",
        count: statusCounts.CLOSED,
        pct: Math.round((statusCounts.CLOSED / total) * 100),
        barClass: "bg-muted",
      },
    ];

    return {
      total: incidents.length,
      activeCount: activeList.length,
      attentionCount: attentionList.length,
      resolvedCount: statusCounts.RESOLVED + statusCounts.CLOSED,
      activeList,
      attentionList,
      recentList: recentList.slice(0, 6),
      statusBreakdown,
    };
  }, [incidents]);

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="rw-display text-[24px] font-semibold text-ink tracking-tight">
            Investigation Overview
          </h1>
          <p className="text-[13.5px] text-muted mt-1">
            Monitor active production incidents, review evidence readiness, and launch root-cause investigations.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={loadIncidents}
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

      {error && <ErrorBanner error={error} onRetry={loadIncidents} />}

      {/* Summary Cards (Real Backend Data Only) */}
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="rw-card rounded-[14px] p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <span className="text-[13px] font-medium text-muted">
              Total Incidents
            </span>
            <span className="w-8 h-8 rounded-[9px] bg-accent-soft text-accent flex items-center justify-center">
              <Layers size={16} />
            </span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[28px] font-semibold text-ink tabular-nums leading-none">
              {loading ? "—" : metrics.total}
            </span>
            <Link
              to="/incidents"
              className="text-[12px] font-medium text-accent hover:underline"
            >
              View all
            </Link>
          </div>
        </div>

        <div className="rw-card rounded-[14px] p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <span className="text-[13px] font-medium text-muted">
              Active Investigations
            </span>
            <span className="w-8 h-8 rounded-[9px] bg-warning-bg text-warning flex items-center justify-center">
              <Clock size={16} />
            </span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[28px] font-semibold text-ink tabular-nums leading-none">
              {loading ? "—" : metrics.activeCount}
            </span>
            <span className="text-[12px] text-muted">
              Open or Investigating
            </span>
          </div>
        </div>

        <div className="rw-card rounded-[14px] p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <span className="text-[13px] font-medium text-muted">
              Requiring Attention
            </span>
            <span className="w-8 h-8 rounded-[9px] bg-danger-bg text-danger flex items-center justify-center">
              <AlertTriangle size={16} />
            </span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[28px] font-semibold text-ink tabular-nums leading-none">
              {loading ? "—" : metrics.attentionCount}
            </span>
            <span className="text-[12px] text-muted">Active SEV1 / SEV2</span>
          </div>
        </div>

        <div className="rw-card rounded-[14px] p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <span className="text-[13px] font-medium text-muted">
              Resolved / Closed
            </span>
            <span className="w-8 h-8 rounded-[9px] bg-success-bg text-success flex items-center justify-center">
              <CheckCircle2 size={16} />
            </span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[28px] font-semibold text-ink tabular-nums leading-none">
              {loading ? "—" : metrics.resolvedCount}
            </span>
            <span className="text-[12px] text-muted">Completed records</span>
          </div>
        </div>
      </section>

      {loading ? (
        <LoadingState message="Loading investigation overview..." />
      ) : incidents.length === 0 && !error ? (
        <EmptyState
          title="No incidents recorded yet"
          description="Create your first incident investigation to upload logs, metrics, Jira tickets, or Slack threads and run the LangGraph workflow."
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
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left 8 Columns: Incidents Requiring Attention + Recent Investigations */}
          <div className="lg:col-span-8 space-y-6">
            {/* Incidents Requiring Attention */}
            <section className="rw-card rounded-[14px] overflow-hidden">
              <div className="px-5 py-3.5 border-b border-border flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <AlertTriangle size={16} className="text-danger" />
                  <h2 className="text-[14.5px] font-semibold text-ink">
                    Incidents Requiring Attention
                  </h2>
                </div>
                <span className="text-[12px] text-muted">
                  Active SEV1 & SEV2 incidents
                </span>
              </div>

              {metrics.attentionList.length === 0 ? (
                <div className="px-5 py-6 text-[13px] text-muted">
                  No active SEV1 or SEV2 incidents currently require immediate attention.
                </div>
              ) : (
                <div className="divide-y divide-border">
                  {metrics.attentionList.slice(0, 4).map((inc) => (
                    <Link
                      key={inc.incident_id}
                      to={`/incidents/${inc.incident_id}`}
                      className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 hover:bg-surface-muted transition-colors"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center gap-2 min-w-0">
                          <SeverityBadge severity={inc.severity} />
                          <span className="text-[13.5px] font-semibold text-ink truncate">
                            {inc.title}
                          </span>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-muted">
                          <IdPill id={inc.incident_id} />
                          <span>
                            Service:{" "}
                            <span className="font-mono text-ink">
                              {inc.affected_service || "—"}
                            </span>
                          </span>
                          <span>
                            Started: {formatDateTime(inc.started_at)}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-2.5 shrink-0">
                        <IncidentStatusBadge status={inc.status} />
                        <ArrowRight size={15} className="text-muted" />
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </section>

            {/* Recent Investigations */}
            <section className="rw-card rounded-[14px] overflow-hidden">
              <div className="px-5 py-3.5 border-b border-border flex items-center justify-between gap-3">
                <h2 className="text-[14.5px] font-semibold text-ink">
                  Recent Investigations
                </h2>
                <Link
                  to="/incidents"
                  className="inline-flex items-center gap-1 text-[12.5px] font-medium text-accent hover:underline"
                >
                  <span>All investigations</span>
                  <ArrowRight size={14} />
                </Link>
              </div>

              <div className="divide-y divide-border">
                {metrics.recentList.map((inc) => (
                  <Link
                    key={inc.incident_id}
                    to={`/incidents/${inc.incident_id}`}
                    className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 hover:bg-surface-muted transition-colors"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex items-center gap-2 min-w-0">
                        <IdPill id={inc.incident_id} />
                        <span className="text-[13.5px] font-medium text-ink truncate">
                          {inc.title}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-muted">
                        <span className="font-mono">
                          {inc.affected_service || "unassigned-service"}
                        </span>
                        <span>•</span>
                        <span>Updated {formatDateTime(inc.updated_at)}</span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <SeverityBadge severity={inc.severity} />
                      <IncidentStatusBadge status={inc.status} />
                    </div>
                  </Link>
                ))}
              </div>
            </section>
          </div>

          {/* Right 4 Columns: Status Overview + Active Queue + Quick Actions */}
          <div className="lg:col-span-4 space-y-6">
            {/* Investigation Status Overview */}
            <section className="rw-card rounded-[14px] p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-[14.5px] font-semibold text-ink">
                  Investigation Status Overview
                </h2>
                <span className="text-[12px] text-muted">
                  {metrics.total} loaded
                </span>
              </div>

              <div className="space-y-3">
                {metrics.statusBreakdown.map((item) => (
                  <div key={item.key} className="space-y-1.5">
                    <div className="flex items-center justify-between text-[12.5px]">
                      <span className="font-medium text-ink">{item.label}</span>
                      <span className="font-mono text-muted">
                        {item.count} ({item.pct}%)
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-surface-2 overflow-hidden">
                      <div
                        style={{ width: `${item.pct}%` }}
                        className={`h-full rounded-full ${item.barClass}`}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {/* Active Investigations List */}
            <section className="rw-card rounded-[14px] overflow-hidden">
              <div className="px-5 py-3.5 border-b border-border flex items-center justify-between">
                <h2 className="text-[14.5px] font-semibold text-ink">
                  Active Queue
                </h2>
                <span className="text-[12px] font-mono text-muted">
                  {metrics.activeCount}
                </span>
              </div>

              {metrics.activeList.length === 0 ? (
                <div className="px-5 py-5 text-[13px] text-muted">
                  No open or active investigations.
                </div>
              ) : (
                <div className="divide-y divide-border">
                  {metrics.activeList.slice(0, 5).map((inc) => (
                    <Link
                      key={inc.incident_id}
                      to={`/incidents/${inc.incident_id}`}
                      className="block px-5 py-3 hover:bg-surface-muted transition-colors space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[13px] font-medium text-ink truncate">
                          {inc.title}
                        </span>
                        <SeverityBadge severity={inc.severity} />
                      </div>
                      <div className="text-[11.5px] font-mono text-muted truncate">
                        {inc.affected_service || inc.incident_id}
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </section>

            {/* Quick Workspace Links */}
            <section className="rw-card rounded-[14px] p-5 space-y-3">
              <h2 className="text-[14px] font-semibold text-ink">
                Workspace Shortcuts
              </h2>
              <div className="space-y-2">
                <Link
                  to="/evidence"
                  className="flex items-center justify-between px-3.5 py-2.5 rounded-[10px] border border-border hover:border-accent-border hover:bg-accent-soft/50 text-[13px] font-medium text-ink transition-colors"
                >
                  <span className="inline-flex items-center gap-2.5">
                    <FolderSearch size={16} className="text-accent" />
                    <span>Open Evidence Explorer</span>
                  </span>
                  <ArrowRight size={14} className="text-muted" />
                </Link>

                <Link
                  to="/workflow"
                  className="flex items-center justify-between px-3.5 py-2.5 rounded-[10px] border border-border hover:border-accent-border hover:bg-accent-soft/50 text-[13px] font-medium text-ink transition-colors"
                >
                  <span className="inline-flex items-center gap-2.5">
                    <GitBranch size={16} className="text-accent" />
                    <span>Inspect Investigation Workflow</span>
                  </span>
                  <ArrowRight size={14} className="text-muted" />
                </Link>
              </div>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
