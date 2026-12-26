import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Server } from "lucide-react";
import { checkHealth } from "../api/client";
import { API_BASE_URL } from "../config";
import { ErrorBanner } from "../components/StateFeedback";
import { WorkflowStatusBadge } from "../components/StatusBadge";

const UPCOMING_SETTINGS = [
  {
    name: "LLM Provider & Orchestrator Model Configuration",
    status: "In Development",
    detail:
      "Configured via backend environment variables (GROQ_API_KEY, GROQ_MODEL). UI configuration is not yet implemented.",
  },
  {
    name: "PostgreSQL Checkpointer & Retention Settings",
    status: "Coming Soon",
    detail:
      "Checkpoint storage is managed by the backend DATABASE_URL configuration.",
  },
  {
    name: "Notification & Escalation Rules",
    status: "Coming Soon",
    detail: "Workspace alert routing preferences will be added in a future release.",
  },
];

export default function SettingsPage() {
  const [healthData, setHealthData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await checkHealth();
      setHealthData(data);
    } catch (err) {
      setError(err.message || "Unable to reach backend /health");
      setHealthData(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="rw-display text-[24px] font-semibold text-ink tracking-tight">
              Settings
            </h1>
            <WorkflowStatusBadge status="In Development" />
          </div>
          <p className="text-[13.5px] text-muted mt-1">
            Inspect active frontend-to-backend runtime connectivity and upcoming workspace configuration options.
          </p>
        </div>

        <button
          type="button"
          onClick={loadHealth}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[13px] font-medium text-ink disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          <span>Recheck Status</span>
        </button>
      </div>

      {error && <ErrorBanner error={error} onRetry={loadHealth} />}

      <section className="rw-card rounded-[14px] overflow-hidden">
        <div className="px-5 py-3.5 border-b border-border bg-surface-muted flex items-center gap-2">
          <Server size={16} className="text-accent" />
          <h2 className="text-[14px] font-semibold text-ink">
            Backend Runtime Connection
          </h2>
        </div>

        <table className="w-full border-collapse text-[13.5px]">
          <tbody className="divide-y divide-border">
            <tr>
              <th className="w-52 py-3 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted">
                Health Endpoint Status
              </th>
              <td className="py-3 px-5">
                {loading ? (
                  <WorkflowStatusBadge status="Running" />
                ) : healthData?.status === "ok" ? (
                  <WorkflowStatusBadge status="Completed" />
                ) : (
                  <WorkflowStatusBadge status="Failed" />
                )}
              </td>
            </tr>
            <tr>
              <th className="py-3 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted">
                Backend Environment
              </th>
              <td className="py-3 px-5 font-mono text-[12.5px] text-ink">
                {healthData?.environment || "—"}
              </td>
            </tr>
            <tr>
              <th className="py-3 px-5 text-left text-[12.5px] font-medium text-muted bg-surface-muted">
                API Target
              </th>
              <td className="py-3 px-5 font-mono text-[12.5px] text-ink">
                {API_BASE_URL || "Same-origin Vite proxy (/api, /health → http://localhost:8000)"}
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="rw-card rounded-[14px] overflow-hidden">
        <div className="px-5 py-3.5 border-b border-border bg-surface-muted">
          <h2 className="text-[14px] font-semibold text-ink">
            Workspace Configuration Roadmap
          </h2>
        </div>
        <div className="divide-y divide-border">
          {UPCOMING_SETTINGS.map((item) => (
            <div
              key={item.name}
              className="p-5 flex flex-wrap items-start justify-between gap-3"
            >
              <div className="space-y-1 max-w-xl">
                <div className="text-[13.5px] font-semibold text-ink">
                  {item.name}
                </div>
                <p className="text-[12.5px] text-muted">{item.detail}</p>
              </div>
              <WorkflowStatusBadge status={item.status} />
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
