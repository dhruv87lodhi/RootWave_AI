import { useEffect, useState, useCallback } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  FileBarChart2,
  FolderSearch,
  GitBranch,
  LayoutDashboard,
  ListChecks,
  Menu,
  Plug,
  Plus,
  RefreshCw,
  Settings,
  X,
} from "lucide-react";
import { checkHealth } from "../api/client";

function BackendStatusIndicator() {
  const [state, setState] = useState({
    status: "loading",
    error: null,
  });

  const verify = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "loading", error: null }));
    try {
      const data = await checkHealth();
      if (data && data.status === "ok") {
        setState({ status: "connected", error: null });
      } else {
        setState({
          status: "disconnected",
          error: `Unexpected health response: ${JSON.stringify(data)}`,
        });
      }
    } catch (err) {
      setState({
        status: "disconnected",
        error: err.message || "Backend unreachable",
      });
    }
  }, []);

  useEffect(() => {
    verify();
  }, [verify]);

  const isConnected = state.status === "connected";
  const isLoading = state.status === "loading";

  const dotClass = isConnected
    ? "bg-success"
    : isLoading
      ? "bg-muted"
      : "bg-danger";

  const badgeClass = isConnected
    ? "border-success-border bg-success-bg text-success"
    : isLoading
      ? "border-border bg-surface-muted text-muted"
      : "border-danger-border bg-danger-bg text-danger";

  const label = isConnected
    ? "Backend Connected"
    : isLoading
      ? "Checking Backend..."
      : "Backend Offline";

  return (
    <button
      type="button"
      onClick={verify}
      title={
        state.error
          ? `Error: ${state.error} (click to recheck)`
          : "Click to recheck /health"
      }
      className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full border text-[12px] font-medium cursor-pointer transition-colors ${badgeClass}`}
    >
      <span className={`w-2 h-2 rounded-full ${dotClass}`} />
      <span>{label}</span>
      {!isConnected && !isLoading && <RefreshCw size={13} />}
    </button>
  );
}

export function BrandMark({ light = false }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <span className="w-8 h-8 rounded-[9px] bg-accent flex items-center justify-center shadow-[0_4px_12px_rgba(65,109,255,0.35)]">
        <Activity size={16} className="text-white" />
      </span>
      <span className="flex flex-col leading-none">
        <span
          className={`rw-display text-[16px] font-semibold tracking-tight ${
            light ? "text-ink" : "text-white"
          }`}
        >
          RootWave
        </span>
        <span
          className={`text-[10.5px] font-medium mt-0.5 ${
            light ? "text-muted" : "text-sidebar-muted"
          }`}
        >
          RCA Platform
        </span>
      </span>
    </span>
  );
}

const SIDEBAR_ITEMS = [
  { to: "/overview", label: "Overview", icon: LayoutDashboard },
  { to: "/incidents", label: "Investigations", icon: ListChecks, end: true },
  { to: "/incidents/new", label: "New Investigation", icon: Plus, isPrimary: true },
  { to: "/evidence", label: "Evidence Explorer", icon: FolderSearch },
  { to: "/workflow", label: "Workflow", icon: GitBranch },
  { to: "/reports", label: "Reports", icon: FileBarChart2, tag: "Soon" },
  { to: "/integrations", label: "Integrations", icon: Plug },
  { to: "/settings", label: "Settings", icon: Settings, tag: "Soon" },
];

export default function Layout() {
  const [mobileOpen, setMobileOpen] = useState(false);

  const renderNavItems = () => (
    <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto" aria-label="Sidebar">
      {SIDEBAR_ITEMS.map((item) => {
        const Icon = item.icon;
        if (item.isPrimary) {
          return (
            <div key={item.to} className="py-2">
              <NavLink
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `w-full flex items-center justify-center gap-2 px-3.5 py-2.5 rounded-[10px] text-[13.5px] font-semibold transition-colors ${
                    isActive
                      ? "bg-accent-hover text-white ring-2 ring-white/25"
                      : "bg-accent hover:bg-accent-hover text-white shadow-[0_6px_16px_-4px_rgba(65,109,255,0.55)]"
                  }`
                }
              >
                <Icon size={16} />
                <span>{item.label}</span>
              </NavLink>
            </div>
          );
        }

        return (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              `flex items-center justify-between gap-2.5 px-3 py-2.5 rounded-[9px] text-[13.5px] font-medium transition-colors ${
                isActive
                  ? "bg-sidebar-active text-white border border-accent/35"
                  : "text-sidebar-text hover:bg-sidebar-hover hover:text-white border border-transparent"
              }`
            }
          >
            <span className="flex items-center gap-3 min-w-0">
              <Icon size={17} className="shrink-0 opacity-90" />
              <span className="truncate">{item.label}</span>
            </span>
            {item.tag && (
              <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-white/10 text-sidebar-muted shrink-0">
                {item.tag}
              </span>
            )}
          </NavLink>
        );
      })}
    </nav>
  );

  return (
    <div className="min-h-screen bg-bg text-text flex">
      {/* Desktop Dark Navy Sidebar */}
      <aside className="hidden lg:flex lg:flex-col lg:w-64 lg:fixed lg:inset-y-0 bg-sidebar border-r border-sidebar-border z-30">
        <div className="h-16 px-5 flex items-center border-b border-sidebar-border">
          <NavLink to="/" className="hover:opacity-90 transition-opacity">
            <BrandMark />
          </NavLink>
        </div>

        {renderNavItems()}

        <div className="px-4 py-3.5 border-t border-sidebar-border text-[11.5px] text-sidebar-muted">
          <div className="font-medium text-sidebar-text">
            Incident Workspace
          </div>
          <div className="mt-0.5">FastAPI + LangGraph Engine</div>
        </div>
      </aside>

      {/* Mobile Sidebar Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0"
            style={{ backgroundColor: "var(--rw-scrim)" }}
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-64 max-w-[82vw] bg-sidebar text-sidebar-text h-full flex flex-col border-r border-sidebar-border">
            <div className="h-16 px-5 flex items-center justify-between border-b border-sidebar-border">
              <NavLink
                to="/"
                onClick={() => setMobileOpen(false)}
                className="hover:opacity-90"
              >
                <BrandMark />
              </NavLink>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation"
                className="p-1.5 rounded-[8px] text-sidebar-muted hover:text-white hover:bg-sidebar-hover cursor-pointer"
              >
                <X size={18} />
              </button>
            </div>
            {renderNavItems()}
          </aside>
        </div>
      )}

      {/* Main Light Workspace */}
      <div className="flex-1 lg:pl-64 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 h-16 bg-surface/95 backdrop-blur-sm border-b border-border px-4 sm:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              className="lg:hidden p-2 rounded-[8px] border border-border bg-surface text-ink hover:bg-surface-muted cursor-pointer"
            >
              <Menu size={18} />
            </button>
            <div className="hidden sm:flex items-center gap-2 text-[13px] text-muted">
              <span className="font-semibold text-ink">RootWave Console</span>
              <span>/</span>
              <span>Multi-Agent Root-Cause Investigation</span>
            </div>
          </div>

          <BackendStatusIndicator />
        </header>

        <main className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-8 py-7">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
