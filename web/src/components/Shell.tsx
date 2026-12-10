import { useEffect, useState, type ReactNode } from "react";
import { BookOpen, History, LayoutDashboard, Menu, MessageSquare, PanelLeftClose, PanelLeftOpen, Settings, Wrench, X, LogOut } from "lucide-react";
import type { ViewId } from "../App";

const NAV: { id: ViewId; label: string; icon: typeof MessageSquare }[] = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "chat", label: "Chat", icon: MessageSquare },
  { id: "kb", label: "Knowledge Base", icon: BookOpen },
  { id: "tools", label: "Tools", icon: Wrench },
  { id: "history", label: "History", icon: History },
  { id: "settings", label: "Settings", icon: Settings },
];

const COLLAPSED_KEY = "docpilot.sidebarCollapsed";

interface ShellProps {
  view: ViewId;
  onNavigate: (view: ViewId) => void;
  onSignOut: () => void;
  children: ReactNode;
}

export function Shell({ view, onNavigate, onSignOut, children }: ShellProps) {
  const [collapsed, setCollapsed] = useState<boolean>(() => localStorage.getItem(COLLAPSED_KEY) === "1");
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    localStorage.setItem(COLLAPSED_KEY, collapsed ? "1" : "0");
  }, [collapsed]);

  // Close the mobile drawer whenever the view changes.
  useEffect(() => {
    setDrawerOpen(false);
  }, [view]);

  const current = NAV.find((n) => n.id === view);

  return (
    <div className={"shell" + (collapsed ? " shell--collapsed" : "")}>
      <aside className={"sidebar" + (drawerOpen ? " sidebar--open" : "")} aria-label="Primary">
        <div className="sidebar__brand">
          <div className="brand-mark" aria-hidden="true">D</div>
          {!collapsed && (
            <div className="brand-text">
              <div className="brand-name">DocPilot</div>
              <div className="brand-sub">Grounded answers from your documents</div>
            </div>
          )}
        </div>
        <nav className="sidebar__nav">
          {NAV.map((item) => {
            const Icon = item.icon;
            const active = item.id === view;
            return (
              <button
                key={item.id}
                type="button"
                className={"nav-item" + (active ? " nav-item--active" : "")}
                aria-current={active ? "page" : undefined}
                data-tip={item.label}
                onClick={() => onNavigate(item.id)}
              >
                <Icon size={18} aria-hidden="true" />
                {!collapsed && <span>{item.label}</span>}
              </button>
            );
          })}
        </nav>
        <div className="sidebar__foot">
          <button type="button" className="nav-item" data-tip="Sign out" onClick={onSignOut}>
            <LogOut size={18} aria-hidden="true" />
            {!collapsed && <span>Sign out</span>}
          </button>
          <button
            type="button"
            className="nav-item nav-item--collapse"
            data-tip={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((c) => !c)}
          >
            {collapsed ? <PanelLeftOpen size={18} aria-hidden="true" /> : <PanelLeftClose size={18} aria-hidden="true" />}
            {!collapsed && <span>Collapse</span>}
          </button>
        </div>
      </aside>
      {drawerOpen && <div className="drawer-backdrop" onClick={() => setDrawerOpen(false)} aria-hidden="true" />}
      <div className="main">
        <header className="topbar">
          <button
            type="button"
            className="icon-btn topbar__menu"
            aria-label="Open navigation"
            onClick={() => setDrawerOpen(true)}
          >
            <Menu size={20} aria-hidden="true" />
          </button>
          <div className="topbar__title">{current?.label ?? "DocPilot"}</div>
          {drawerOpen && (
            <button type="button" className="icon-btn" aria-label="Close navigation" onClick={() => setDrawerOpen(false)}>
              <X size={20} aria-hidden="true" />
            </button>
          )}
        </header>
        <div className="content">{children}</div>
      </div>
    </div>
  );
}
