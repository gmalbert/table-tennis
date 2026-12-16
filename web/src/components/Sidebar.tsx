/** App sidebar: logo (non-Home pages), nav list, and page-registered widgets. */

import { createContext, useCallback, useContext, useMemo, useState, ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { createPortal } from "react-dom";

export interface NavItem {
  path: string;
  icon: string;
  title: string;
}

export const NAV_ITEMS: NavItem[] = [
  { path: "/", icon: "🏓", title: "Home" },
  { path: "/upcoming", icon: "📅", title: "Upcoming Matches" },
  { path: "/player-stats", icon: "👤", title: "Player Stats" },
  { path: "/head-to-head", icon: "⚔️", title: "Head to Head" },
  { path: "/tournaments", icon: "🏆", title: "Tournaments" },
  { path: "/predict", icon: "🔮", title: "Predict" },
  { path: "/recent-matches", icon: "📡", title: "Recent Matches" },
  { path: "/backtesting", icon: "📈", title: "Backtesting" },
  { path: "/world-rankings", icon: "🌍", title: "World Rankings" },
  { path: "/betting-tools", icon: "🧰", title: "Betting Tools" },
  { path: "/model-lab", icon: "🧪", title: "Model Lab" },
  { path: "/data-quality", icon: "🛡️", title: "Data Quality" },
];

interface SidebarCtx {
  node: HTMLElement | null;
  setNode: (el: HTMLElement | null) => void;
}

const SidebarWidgetsContext = createContext<SidebarCtx>({ node: null, setNode: () => {} });

/** Holds the sidebar widget host node; must wrap both Sidebar and the routed pages. */
export function SidebarWidgetsProvider({ children }: { children: ReactNode }) {
  const [node, setNode] = useState<HTMLElement | null>(null);
  const setNodeCb = useCallback((el: HTMLElement | null) => {
    if (el) setNode(el);
  }, []);
  const value = useMemo(() => ({ node, setNode: setNodeCb }), [node, setNodeCb]);
  return <SidebarWidgetsContext.Provider value={value}>{children}</SidebarWidgetsContext.Provider>;
}

/** Pages portal their sidebar widgets (e.g. Upcoming filters) into this hook. */
export function useSidebarWidgets() {
  return useContext(SidebarWidgetsContext);
}

export function SidebarWidgetPortal({ children }: { children: ReactNode }) {
  const { node } = useSidebarWidgets();
  if (!node) return null;
  return createPortal(children, node);
}

export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const location = useLocation();
  const { setNode } = useSidebarWidgets();
  const isHome = location.pathname === "/";

  return (
    <>
      <aside className={`st-sidebar${collapsed ? " collapsed" : ""}`}>
        <div className="st-sidebar-content">
          {!isHome && (
            <div className="sidebar-logo">
              <img src="/logo.png" alt="Pong Odds logo" />
            </div>
          )}
          <nav className="st-sidebar-nav">
            <ul>
              {NAV_ITEMS.map((item) => (
                <li key={item.path}>
                  <NavLink
                    to={item.path}
                    end={item.path === "/"}
                    className={({ isActive }) => (isActive ? "active" : "")}
                  >
                    <span>{item.icon}</span>
                    <span>{item.title}</span>
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <div className="sidebar-widgets" ref={setNode} />
        </div>
      </aside>
      <button
        type="button"
        className="collapse-btn"
        title="Toggle sidebar"
        style={{ position: "fixed", top: 16, left: collapsed ? 8 : 308, zIndex: 40, transition: "left 0.2s ease" }}
        onClick={onToggle}
      >
        {collapsed ? "»" : "«"}
      </button>
    </>
  );
}