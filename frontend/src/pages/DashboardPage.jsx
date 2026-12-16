
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock3,
  Plus,
  RefreshCw,
  ArrowUpRight,
} from "lucide-react";

import { listIncidents } from "../api/client";
import { SeverityBadge, IncidentStatusBadge } from "../components/StatusBadge";

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";

  return date.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function MetricCard({ label, value, description, icon: Icon }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-5">
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted">{label}</p>
        <Icon size={18} className="text-muted" />
      </div>
      <p className="mt-3 text-3xl font-semibold tracking-tight text-ink">
        {value}
      </p>
      <p className="mt-1 text-xs text-muted">{description}</p>
    </div>
  );
}

function NewIncidentButton({ children = "New Incident", className = "" }) {
  return (
    <Link
      to="/incidents/new"
      className={className}
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        gap: "8px",
        minHeight: "40px",
        padding: "0 16px",
        backgroundColor: "#263e5b",
        color: "#ffffff",
        fontSize: "13px",
        fontWeight: 600,
        lineHeight: "1.5",
        borderRadius: "6px",
        textDecoration: "none",
        whiteSpace: "nowrap",
      }}
    >
      <Plus size={16} color="#ffffff" />
      <span
        style={{
          color: "#ffffff",
          display: "inline",
          visibility: "visible",
          opacity: 1,
        }}
      >
        {children}
      </span>
    </Link>
  );
}

export default function DashboardPage() {
  const [incidents, setIncidents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadIncidents = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const data = await listIncidents({ limit: 100, offset: 0 });
      setIncidents(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Unable to load incidents.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadIncidents();
  }, [loadIncidents]);

  const metrics = useMemo(() => ({
    total: incidents.length,
    open: incidents.filter((item) => item.status === "OPEN").length,
    investigating: incidents.filter(
      (item) => item.status === "INVESTIGATING"
    ).length,
    resolved: incidents.filter(
      (item) => item.status === "RESOLVED" || item.status === "CLOSED"
    ).length,
  }), [incidents]);

  const recentIncidents = [...incidents]
    .sort((a, b) => {
      return new Date(b.created_at || 0) - new Date(a.created_at || 0);
    })
    .slice(0, 5);

  return (
    <div className="space-y-7">
      <section className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">
            Operations
          </p>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-ink">
            Dashboard
          </h1>
          <p className="mt-1 text-sm text-muted">
            Monitor production incidents and investigation activity.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadIncidents}
            disabled={loading}
            className="inline-flex h-10 items-center gap-2 rounded-md border border-border bg-surface px-3 text-sm font-medium text-ink hover:bg-surface-muted disabled:opacity-50"
          >
            <RefreshCw size={15} />
            Refresh
          </button>

          <NewIncidentButton />
        </div>
      </section>

      {error && (
        <div className="flex items-start gap-3 rounded-lg border border-danger-border bg-danger-bg p-4 text-sm text-danger">
          <AlertCircle size={18} className="mt-0.5 shrink-0" />
          <div>
            <p className="font-semibold">Unable to load dashboard data</p>
            <p className="mt-1">{error}</p>
            <button
              type="button"
              onClick={loadIncidents}
              className="mt-2 font-semibold underline"
            >
              Try again
            </button>
          </div>
        </div>
      )}

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Total incidents"
          value={loading ? "—" : metrics.total}
          description="Incidents recorded"
          icon={Activity}
        />
        <MetricCard
          label="Open incidents"
          value={loading ? "—" : metrics.open}
          description="Awaiting investigation"
          icon={AlertCircle}
        />
        <MetricCard
          label="Investigating"
          value={loading ? "—" : metrics.investigating}
          description="Currently being investigated"
          icon={Clock3}
        />
        <MetricCard
          label="Resolved / Closed"
          value={loading ? "—" : metrics.resolved}
          description="Completed incidents"
          icon={CheckCircle2}
        />
      </section>

      <section className="overflow-hidden rounded-lg border border-border bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4">
          <div>
            <h2 className="font-semibold text-ink">Recent incidents</h2>
            <p className="mt-1 text-xs text-muted">
              Latest production incidents from your records
            </p>
          </div>

          <Link
            to="/incidents"
            className="inline-flex items-center gap-1 text-sm font-medium text-accent hover:underline"
          >
            View all incidents
            <ArrowUpRight size={15} />
          </Link>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-muted">
            Loading incident records...
          </div>
        ) : recentIncidents.length === 0 ? (
          <div className="px-5 py-12 text-center">
            <Activity size={26} className="mx-auto text-muted" />
            <h3 className="mt-3 font-semibold text-ink">
              No incidents recorded yet
            </h3>
            <p className="mt-1 text-sm text-muted">
              Create an incident to begin your first investigation.
            </p>
            <NewIncidentButton
              className="mt-4"
              children="Create incident"
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-surface-muted text-xs text-muted">
                <tr>
                  <th className="px-5 py-3 font-medium">Incident</th>
                  <th className="px-5 py-3 font-medium">Service</th>
                  <th className="px-5 py-3 font-medium">Severity</th>
                  <th className="px-5 py-3 font-medium">Status</th>
                  <th className="px-5 py-3 font-medium">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {recentIncidents.map((incident) => (
                  <tr
                    key={incident.incident_id}
                    className="hover:bg-surface-muted/60"
                  >
                    <td className="px-5 py-4">
                      <Link
                        to={`/incidents/${incident.incident_id}`}
                        className="font-medium text-ink hover:text-accent"
                      >
                        {incident.title || "Untitled incident"}
                      </Link>
                      <p className="mt-1 font-mono text-xs text-muted">
                        {incident.incident_id}
                      </p>
                    </td>
                    <td className="px-5 py-4 text-muted">
                      {incident.affected_service || "—"}
                    </td>
                    <td className="px-5 py-4">
                      <SeverityBadge severity={incident.severity} />
                    </td>
                    <td className="px-5 py-4">
                      <IncidentStatusBadge status={incident.status} />
                    </td>
                    <td className="px-5 py-4 text-xs text-muted">
                      {formatDate(incident.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
