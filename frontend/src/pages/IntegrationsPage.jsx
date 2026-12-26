import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  FileUp,
  GitBranch,
  MessageSquare,
  RefreshCw,
  Server,
  Ticket,
  WifiOff,
} from "lucide-react";
import { checkHealth } from "../api/client";
import { ErrorBanner } from "../components/StateFeedback";
import { WorkflowStatusBadge } from "../components/StatusBadge";

const PLANNED_CONNECTORS = [
  {
    name: "Jira",
    icon: Ticket,
    uploadSupport: "Supported via JSON / JSONL upload",
    connectorStatus: "Coming Soon",
    description:
      "Ingests hotfix tickets, audit records, and peer-review bypass changelogs.",
  },
  {
    name: "Slack",
    icon: MessageSquare,
    uploadSupport: "Supported via JSON / JSONL upload",
    connectorStatus: "Coming Soon",
    description:
      "Ingests on-call incident channel threads, timeline messages, and alert bot updates.",
  },
  {
    name: "Kubernetes & Application Logs",
    icon: Server,
    uploadSupport: "Supported via JSON / JSONL / .log / .txt upload",
    connectorStatus: "Coming Soon",
    description:
      "Ingests pod events, CrashLoopBackOff / OOMKill records, and container logs.",
  },
  {
    name: "Prometheus & Datadog Metrics",
    icon: GitBranch,
    uploadSupport: "Supported via CSV / JSON / JSONL upload",
    connectorStatus: "Coming Soon",
    description:
      "Ingests time-series latency, HTTP 5xx spikes, memory, and connection pool metrics.",
  },
];

export default function IntegrationsPage() {
  const [health, setHealth] = useState({ status: "loading", error: null });

  const verify = useCallback(async () => {
    setHealth({ status: "loading", error: null });
    try {
      const res = await checkHealth();
      if (res?.status === "ok") {
        setHealth({ status: "connected", error: null });
      } else {
        setHealth({
          status: "disconnected",
          error: "Unexpected backend health response",
        });
      }
    } catch (err) {
      setHealth({
        status: "disconnected",
        error: err.message || "Backend unreachable",
      });
    }
  }, []);

  useEffect(() => {
    verify();
  }, [verify]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="rw-display text-[24px] font-semibold text-ink tracking-tight">
            Integrations
          </h1>
          <p className="text-[13.5px] text-muted mt-1">
            View active telemetry ingestion channels and planned live data-source connectors.
          </p>
        </div>

        <button
          type="button"
          onClick={verify}
          disabled={health.status === "loading"}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-surface border border-border hover:border-border-strong text-[13px] font-medium text-ink disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw
            size={14}
            className={health.status === "loading" ? "animate-spin" : ""}
          />
          <span>Recheck Connectivity</span>
        </button>
      </div>

      {health.error && <ErrorBanner error={health.error} onRetry={verify} />}

      {/* Active Ingestion Channel */}
      <section className="rw-card rounded-[14px] p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3.5">
          <span
            className={`w-10 h-10 rounded-[10px] flex items-center justify-center shrink-0 ${
              health.status === "connected"
                ? "bg-success-bg text-success"
                : "bg-danger-bg text-danger"
            }`}
          >
            {health.status === "connected" ? (
              <FileUp size={18} />
            ) : (
              <WifiOff size={18} />
            )}
          </span>
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[15px] font-semibold text-ink">
                Multi-File Telemetry Ingestion API
              </h2>
              {health.status === "connected" ? (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-success-bg text-success border border-success-border text-[11px] font-medium">
                  <CheckCircle2 size={12} />
                  <span>Connected</span>
                </span>
              ) : health.status === "loading" ? (
                <WorkflowStatusBadge status="Running" />
              ) : (
                <WorkflowStatusBadge status="Failed" />
              )}
            </div>
            <p className="text-[13px] text-muted">
              Active endpoint{" "}
              <span className="font-mono text-ink">
                POST /api/incidents/&#123;id&#125;/evidence
              </span>{" "}
              accepts .json, .jsonl, .csv, .log, and .txt files with SHA deduplication.
            </p>
          </div>
        </div>

        <Link
          to="/evidence"
          className="inline-flex items-center px-3.5 py-2 rounded-[9px] bg-accent hover:bg-accent-hover text-white text-[13px] font-semibold transition-colors"
        >
          Open Evidence Explorer
        </Link>
      </section>

      {/* Supported Sources & Planned Live Connectors */}
      <section className="space-y-3">
        <h2 className="text-[15px] font-semibold text-ink">
          Telemetry Sources & Live Connectors
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {PLANNED_CONNECTORS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.name}
                className="rw-card rounded-[14px] p-5 space-y-3"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <span className="w-9 h-9 rounded-[9px] bg-accent-soft text-accent flex items-center justify-center shrink-0">
                      <Icon size={17} />
                    </span>
                    <div>
                      <h3 className="text-[14.5px] font-semibold text-ink">
                        {item.name}
                      </h3>
                      <div className="text-[12px] text-success font-medium">
                        {item.uploadSupport}
                      </div>
                    </div>
                  </div>
                  <WorkflowStatusBadge status={item.connectorStatus} />
                </div>

                <p className="text-[13px] text-muted leading-relaxed">
                  {item.description}
                </p>

                <div className="pt-2 border-t border-border text-[12px] text-muted">
                  Direct OAuth / webhook sync is not yet implemented; upload exported files via any investigation's Evidence tab.
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
