import { useState } from "react";
import { NavLink } from "react-router-dom";
import { NimbusMark } from "./CloudMotif";
import { ServerList } from "./ServerList";
const links = [["/", "Overview"], ["/servers", "Servers"], ["/deployments", "Deployments"], ["/activity", "Activity"], ["/settings", "Settings"]];
export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  return <aside className={`console-sidebar ${collapsed ? "is-collapsed" : ""}`}><NavLink to="/" className="flex items-center gap-3 px-3 py-5 text-xl font-semibold text-sky-800"><NimbusMark size={30} />{!collapsed && <span className="rounded-lg border border-border-strong bg-surface-2 px-2 py-1 font-bold text-sky-800">NimbusOps</span>}</NavLink><button className="mb-8 px-3 text-xs text-ink-400" aria-expanded={!collapsed} onClick={() => setCollapsed(v => !v)}>{collapsed ? "Expand" : "Collapse sidebar"}</button><nav aria-label="Primary" className="space-y-2">{links.map(([path, label], i) => <NavLink key={path} to={path} end={path === "/"} title={label} aria-label={label} className={({ isActive }) => `flex items-center gap-3 rounded-xl px-4 py-3 text-sm font-medium ${isActive ? "bg-sky-100 text-sky-700" : "text-ink-300 hover:bg-sky-50 hover:text-ink-100"}`}><svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5"><rect x="3" y="3" width="14" height="14" rx={i === 4 ? 7 : 3}/><path d={i === 2 ? "M7 6l6 4-6 4Z" : "M6 8h8M6 12h5"}/></svg>{!collapsed && label}</NavLink>)}{!collapsed && <ServerList />}</nav><div className="mt-auto px-3 py-6 text-xs text-ink-400">{collapsed ? "RC2" : "Infrastructure console · RC2"}</div></aside>;
}
