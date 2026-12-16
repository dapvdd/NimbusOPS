import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { api } from "../api/client";
import type { HealthResponse } from "../api/types";
import { formatTimestamp } from "../lib/format";
import { displayBuild, frontendVersion } from "../lib/buildInfo";
import { NimbusMark, CloudBackdrop } from "./CloudMotif";
import { Sidebar } from "./Sidebar";
import { useSession } from '../auth/Session';

/**
 * Top bar with brand, health indicator, and primary navigation. Health is
 * polled so "API unavailable" is honest and immediate, not assumed.
 */

type ConnState = "checking" | "ok" | "degraded" | "down";

function HealthDot({ state }: { state: ConnState }) {
  if (state === "ok") {
    return <span className="inline-block h-2 w-2 rounded-full bg-signal-ok" aria-label="API online" />;
  }
  if (state === "degraded") {
    return <span className="inline-block h-2 w-2 rounded-full bg-signal-warn" aria-label="API degraded" />;
  }
  if (state === "down") {
    return <span className="inline-block h-2 w-2 rounded-full bg-signal-bad" aria-label="API unreachable" />;
  }
  return <span className="inline-block h-2 w-2 rounded-full bg-sky-400 animate-pulse" aria-label="Checking API" />;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const session = useSession();
  const [logoutError,setLogoutError] = useState('');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [conn, setConn] = useState<ConnState>("checking");

  useEffect(() => {
    let alive = true;
    let controller: AbortController | null = null;
    const check = async () => {
      controller?.abort();
      controller = new AbortController();
      try {
        const h = await api.health({ signal: controller.signal });
        if (!alive) return;
        setHealth(h);
        // RC2 F12: "reachable" is not "healthy". A degraded dependency keeps
        // the shell honest instead of showing a green dot.
        setConn(h.status === "ok" ? "ok" : "degraded");
      } catch {
        if (!alive) return;
        setHealth(null);
        setConn("down");
      }
    };
    check();
    const id = window.setInterval(check, 10_000);
    return () => {
      alive = false;
      controller?.abort();
      window.clearInterval(id);
    };
  }, []);

  return (
    <div className="console-layout">
      <a href="#main-content" className="skip-link">Skip to main content</a>
      <Sidebar />
      <div className="min-w-0 flex min-h-screen flex-col">
      <CloudBackdrop />
      <header className="relative z-10 border-b border-border-strong bg-surface-1/90 backdrop-blur sticky top-0 shadow-[0_2px_12px_rgba(14,165,233,0.06)]">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 h-14 flex items-center gap-6">
          <NavLink to="/" className="flex items-center gap-2.5 shrink-0">
            <NimbusMark size={28} />
            <span className="rounded-lg border border-border-strong bg-surface-2 px-2 py-1 font-bold tracking-tight text-sky-800">NimbusOps</span>
            <span className="hidden sm:inline text-[11px] uppercase tracking-widest text-sky-700 border border-border-subtle bg-sky-50 rounded-full px-2 py-0.5">
              RC2
            </span>
          </NavLink>
          <nav className="hidden">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `px-3 py-1.5 rounded-md transition-colors ${
                  isActive ? "bg-sky-100 text-sky-700" : "text-ink-300 hover:text-ink-100 hover:bg-sky-50"
                }`
              }
            >
              Overview
            </NavLink>
            <NavLink
              to="/applications"
              className={({ isActive }) =>
                `px-3 py-1.5 rounded-md transition-colors ${
                  isActive ? "bg-sky-100 text-sky-700" : "text-ink-300 hover:text-ink-100 hover:bg-sky-50"
                }`
              }
            >
              Applications
            </NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-4 text-xs text-ink-300">
            {session?.user && <><span>{session.user.username} · {session.user.role}</span><button onClick={() => { void session.logout().catch(()=>setLogoutError('Logout failed. Please retry.')); }}>Log out</button>{logoutError && <span role="alert">{logoutError}</span>}</>}
            {conn === "ok" && health ? (
              <span className="flex items-center gap-2">
                <HealthDot state={conn} />
                <span className="hidden sm:inline">API online</span>
                <span className="hidden sm:inline" title={`build ${displayBuild(health.build, health.branch)}`}>
                  v{health.version} · {displayBuild(health.build, health.branch)}
                </span>
              </span>
            ) : conn === "degraded" && health ? (
              <span className="flex items-center gap-2 text-amber-800">
                <HealthDot state={conn} />
                <span>
                  API degraded
                  {health.database !== "ok" ? " (database)" : ""}
                </span>
              </span>
            ) : (
              <span className="flex items-center gap-2 text-red-700">
                <HealthDot state={conn} />
                <span>{conn === "down" ? "API unavailable" : "Checking API…"}</span>
              </span>
            )}
            {health && (
              <span className="hidden md:inline font-mono text-[11px] text-ink-400" title="Server time (UTC + WIB)">
                {formatTimestamp(health.server_time)}
              </span>
            )}
          </div>
        </div>
      </header>
      <main id="main-content" tabIndex={-1} className="relative z-[1] flex-1 mx-auto w-full max-w-7xl px-4 sm:px-6 py-6">{children}</main>
      <footer className="relative z-[1] border-t border-border-strong bg-surface-1/80 text-xs text-ink-400 backdrop-blur">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 h-10 flex items-center justify-between">
          <span>NimbusOps — infrastructure console · frontend v{frontendVersion}</span>
          <span>Timestamps in UTC (WIB in parentheses)</span>
        </div>
      </footer>
      </div>
    </div>
  );
}
