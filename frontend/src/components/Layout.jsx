
import { useEffect, useState, useCallback } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  LayoutDashboard,
  AlertTriangle,
  RefreshCw,
  Waves,
} from "lucide-react";

import { checkHealth } from "../api/client";

function BackendStatusIndicator() {
  const [state, setState] = useState({
    status: "loading",
    error: null,
  });

  const verify = useCallback(async () => {
    setState({ status: "loading", error: null });

    try {
      const data = await checkHealth();

      if (data && data.status === "ok") {
        setState({ status: "connected", error: null });
      } else {
        setState({
          status: "disconnected",
          error: "Unexpected health response",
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

  const connected = state.status === "connected";
  const loading = state.status === "loading";

  return (
    <button
      type="button"
      onClick={verify}
      title={state.error || "Click to check backend connection"}
      className="flex w-full items-center gap-2.5 border border-border px-3 py-2.5 text-left transition-colors hover:bg-surface-muted"
    >
      <span
        className={`h-2 w-2 shrink-0 rounded-full ${
          connected
            ? "bg-success"
            : loading
              ? "bg-muted"
              : "bg-danger"
        }`}
      />

      <span className="min-w-0 flex-1">
        <span className="block text-xs font-medium text-ink">
          {connected
            ? "Backend connected"
            : loading
              ? "Checking backend..."
              : "Backend disconnected"}
        </span>
        <span className="mt-0.5 block text-[11px] text-muted">
          {connected ? "API operational" : "Click to recheck"}
        </span>
      </span>

      {!connected && !loading && (
        <RefreshCw size={13} className="text-muted" />
      )}
    </button>
  );
}

export default function Layout() {
  const navItems = [
    {
      label: "Dashboard",
      path: "/",
      icon: LayoutDashboard,
      end: true,
    },
    {
      label: "Incidents",
      path: "/incidents",
      icon: AlertTriangle,
    },
  ];

  return (
    <div className="flex min-h-screen bg-bg text-text">
      <aside className="flex w-60 shrink-0 flex-col border-r border-border bg-surface">
        {/* Brand */}
        <div className="flex h-16 items-center gap-3 border-b border-border px-5">
          <Waves size={21} strokeWidth={1.8} className="text-accent" />

          <div>
            <h1 className="text-[17px] font-semibold tracking-tight text-ink">
              RootWave
            </h1>
            <p className="text-[9px] font-medium uppercase tracking-[0.13em] text-muted">
              Operations Platform
            </p>
          </div>
        </div>

        {/* Navigation */}
        <div className="px-3 pt-7">
          <p className="mb-3 px-3 text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">
            Workspace
          </p>

          <nav className="space-y-1" aria-label="Main navigation">
            {navItems.map((item) => {
              const Icon = item.icon;

              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end={item.end}
                  className={({ isActive }) =>
                    `relative flex items-center gap-3 border-l-2 px-3 py-2.5 text-[13px] transition-colors ${
                      isActive
                        ? "border-accent bg-surface-muted font-semibold text-ink"
                        : "border-transparent text-muted hover:bg-surface-muted hover:text-ink"
                    }`
                  }
                >
                  <Icon size={16} strokeWidth={1.8} />
                  {item.label}
                </NavLink>
              );
            })}
          </nav>
        </div>

        {/* System status */}
        <div className="mt-auto border-t border-border p-4">
          <div className="mb-3 flex items-center gap-2 px-1">
            <Activity size={14} className="text-muted" />
            <span className="text-[11px] font-semibold uppercase tracking-wider text-muted">
              System status
            </span>
          </div>

          <BackendStatusIndicator />

          <p className="mt-4 px-1 text-[10px] text-muted">
            RootWave AI
          </p>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center justify-between border-b border-border bg-surface px-7">
          <p className="text-xs text-muted">
            Enterprise Operations <span className="mx-1.5">/</span> SRE
          </p>

          <div className="flex items-center gap-2 text-[11px] font-medium text-muted">
            <span className="h-1.5 w-1.5 rounded-full bg-success" />
            Operations Console
          </div>
        </header>

        <main className="w-full flex-1 px-7 py-7">
          <div className="mx-auto max-w-[1400px]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
