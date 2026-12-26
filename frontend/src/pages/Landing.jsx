import { Link } from "react-router-dom";
import {
  ArrowRight,
  Cpu,
  Database,
  FileSearch,
  GitBranch,
  Layers,
  ShieldAlert,
} from "lucide-react";
import { BrandMark } from "../components/Layout";

const CAPABILITIES = [
  {
    stage: "01",
    icon: ShieldAlert,
    title: "Structured Incident Intake",
    status: "Active",
    detail:
      "Register production failures with SEV1–SEV4 severity classification, affected service metadata, and precise incident windows.",
  },
  {
    stage: "02",
    icon: FileSearch,
    title: "Tolerant Evidence Ingestion",
    status: "Active",
    detail:
      "Upload .json, .jsonl, .csv, .log, and .txt telemetry from Jira, Slack, Kubernetes, Prometheus, and Datadog with content-hash deduplication.",
  },
  {
    stage: "03",
    icon: GitBranch,
    title: "LangGraph Investigation Pipeline",
    status: "Active",
    detail:
      "Deterministic 6-stage preparation and orchestration pipeline builds Context Summaries, plans investigation tasks, and tracks checkpoints.",
  },
  {
    stage: "04",
    icon: Cpu,
    title: "Hypothesis & Validation Agents",
    status: "In Development",
    detail:
      "Parallel hypothesis reasoning, contradiction checks, and automated causal synthesis with full evidence traceability.",
  },
];

const ARCHITECTURE_LAYERS = [
  {
    label: "MULTI-SOURCE TELEMETRY",
    detail: "Jira • Slack • Kubernetes Logs • Prometheus • Datadog",
    active: true,
  },
  {
    label: "EVIDENCE & RAG PREPARATION",
    detail: "Normalization • Clustering • Chunking • PostgresSaver",
    active: true,
  },
  {
    label: "LANGGRAPH ORCHESTRATOR",
    detail: "Context Summary • Task Planning • Batch Dispatch",
    active: true,
  },
  {
    label: "CAUSAL SYNTHESIS & REPORTS",
    detail: "Hypothesis reasoning & contradiction checks — Coming Soon",
    active: false,
  },
];

export default function Landing() {
  return (
    <div className="min-h-screen bg-[#0B1224] text-slate-200 flex flex-col">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-white/10 bg-[#0B1224]/85 backdrop-blur-md">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="hover:opacity-90 transition-opacity">
            <BrandMark />
          </Link>

          <nav className="flex items-center gap-5" aria-label="Landing">
            <Link
              to="/overview"
              className="text-[13.5px] font-medium text-slate-300 hover:text-white transition-colors"
            >
              Overview
            </Link>
            <Link
              to="/incidents"
              className="hidden sm:inline-block text-[13.5px] font-medium text-slate-300 hover:text-white transition-colors"
            >
              Investigations
            </Link>
            <Link
              to="/overview"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[8px] bg-white text-[#111B33] hover:bg-slate-100 text-[13px] font-semibold transition-colors"
            >
              <span>Open Workspace</span>
              <ArrowRight size={15} />
            </Link>
          </nav>
        </div>
      </header>

      {/* Hero Section (Reference 1: Dark Navy + Electric Blue Gradient) */}
      <main className="flex-1">
        <section className="rw-hero-backdrop border-b border-white/10">
          <div className="max-w-6xl mx-auto px-6 py-16 lg:py-24 grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">
            <div className="lg:col-span-7 space-y-6">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-[#416DFF]/40 bg-[#416DFF]/15 text-[11.5px] font-mono text-blue-300 tracking-wide uppercase">
                <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
                <span>AI-Powered Multi-Agent RCA Platform</span>
              </div>

              <h1 className="rw-display text-[40px] sm:text-[52px] leading-[1.08] font-semibold text-white tracking-tight">
                Investigate production incidents{" "}
                <span className="bg-gradient-to-r from-white via-blue-300 to-[#416DFF] bg-clip-text text-transparent">
                  with evidence-backed clarity.
                </span>
              </h1>

              <p className="text-[16px] leading-relaxed text-slate-300 max-w-2xl">
                RootWave helps SRE and engineering teams organize Jira tickets,
                Slack threads, logs, and metrics, build structured investigation
                context, and coordinate root-cause workflows through LangGraph.
              </p>

              <div className="pt-2 flex flex-wrap items-center gap-3.5">
                <Link
                  to="/overview"
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-[10px] bg-[#416DFF] hover:bg-[#325AE0] text-white text-[14px] font-semibold shadow-[0_8px_28px_-6px_rgba(65,109,255,0.65)] transition-all"
                >
                  <span>Open Dashboard</span>
                  <ArrowRight size={16} />
                </Link>

                <Link
                  to="/incidents/new"
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-[10px] bg-white/5 border border-white/15 hover:border-blue-400/50 text-white text-[14px] font-medium transition-colors"
                >
                  <span>New Investigation</span>
                </Link>
              </div>
            </div>

            {/* Technical Architecture Visual (Reference 1) */}
            <div className="lg:col-span-5">
              <div className="relative rounded-[20px] border border-blue-400/25 bg-[#0F172E]/90 p-6 shadow-[0_24px_64px_-16px_rgba(65,109,255,0.35)] overflow-hidden">
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute -top-20 -right-20 w-56 h-56 rounded-full bg-[#416DFF]/25 blur-3xl"
                />

                <div className="relative flex items-center justify-between pb-4 mb-4 border-b border-white/10">
                  <div className="flex items-center gap-2">
                    <Layers size={15} className="text-blue-400" />
                    <span className="font-mono text-[11px] text-white uppercase tracking-wider">
                      Investigation Pipeline
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-blue-300">
                    LangGraph Engine
                  </span>
                </div>

                <div className="relative space-y-2.5">
                  {ARCHITECTURE_LAYERS.map((layer, index) => (
                    <div
                      key={layer.label}
                      className={`rounded-[12px] border px-3.5 py-3 ${
                        layer.active
                          ? "border-blue-400/30 bg-[#152242]/85"
                          : "border-white/10 bg-[#0B1224]/70 opacity-85"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-semibold text-white tracking-wide">
                          0{index + 1} // {layer.label}
                        </span>
                        <span
                          className={`font-mono text-[10px] px-2 py-0.5 rounded-[5px] border ${
                            layer.active
                              ? "bg-[#416DFF]/20 text-blue-300 border-blue-400/35"
                              : "bg-amber-500/15 text-amber-300 border-amber-400/30"
                          }`}
                        >
                          {layer.active ? "READY" : "COMING SOON"}
                        </span>
                      </div>
                      <p className="mt-1 text-[12px] text-slate-300">
                        {layer.detail}
                      </p>
                    </div>
                  ))}
                </div>

                <div className="relative mt-4 pt-3 border-t border-white/10 flex items-center justify-between text-[11px] font-mono text-slate-400">
                  <span className="inline-flex items-center gap-1.5">
                    <Database size={13} className="text-blue-400" />
                    <span>PostgreSQL Checkpointer</span>
                  </span>
                  <span>FastAPI Connected</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Capabilities Section */}
        <section className="max-w-6xl mx-auto px-6 py-16 space-y-8">
          <div className="max-w-2xl space-y-2">
            <div className="font-mono text-[11px] uppercase tracking-wider text-blue-400">
              Built for SRE & Engineering Teams
            </div>
            <h2 className="rw-display text-[28px] sm:text-[32px] font-semibold text-white leading-tight">
              Structured telemetry, traceable workflows,{" "}
              <span className="text-blue-400">zero guesswork.</span>
            </h2>
            <p className="text-[14px] text-slate-300">
              From incident intake and multi-file ingestion to checkpointed
              workflow orchestration, every step preserves direct traceability
              back to your source evidence.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {CAPABILITIES.map((item) => {
              const Icon = item.icon;
              const isUpcoming = item.status !== "Active";
              return (
                <div
                  key={item.stage}
                  className="rounded-[16px] border border-white/10 bg-[#111B33]/80 p-6 space-y-3"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <span className="w-9 h-9 rounded-[10px] bg-[#416DFF]/15 border border-blue-400/30 flex items-center justify-center text-blue-300">
                        <Icon size={17} />
                      </span>
                      <div>
                        <span className="font-mono text-[11px] text-slate-400">
                          STAGE {item.stage}
                        </span>
                        <h3 className="text-[15px] font-semibold text-white">
                          {item.title}
                        </h3>
                      </div>
                    </div>

                    <span
                      className={`font-mono text-[11px] px-2.5 py-0.5 rounded-[6px] border ${
                        isUpcoming
                          ? "bg-amber-500/15 text-amber-300 border-amber-400/30"
                          : "bg-emerald-500/15 text-emerald-300 border-emerald-400/30"
                      }`}
                    >
                      {item.status}
                    </span>
                  </div>

                  <p className="text-[13.5px] text-slate-300 leading-relaxed">
                    {item.detail}
                  </p>
                </div>
              );
            })}
          </div>
        </section>
      </main>

      <footer className="border-t border-white/10 bg-[#090F1E]">
        <div className="max-w-6xl mx-auto px-6 py-5 flex flex-wrap items-center justify-between gap-3 text-[12px] text-slate-400">
          <span>RootWave — AI-Powered Root-Cause Investigation Platform</span>
          <div className="flex items-center gap-4 font-mono">
            <Link to="/overview" className="hover:text-white transition-colors">
              /overview
            </Link>
            <Link to="/incidents" className="hover:text-white transition-colors">
              /incidents
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
