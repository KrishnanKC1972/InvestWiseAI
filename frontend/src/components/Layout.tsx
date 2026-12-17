import { useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import {
  BookOpen,
  Building2,
  Gauge,
  CreditCard,
  HeartPulse,
  Home,
  LayoutDashboard,
  Layers,
  Landmark,
  LogOut,
  Menu,
  MessageSquare,
  Network,
  PieChart,
  PiggyBank,
  Shield,
  Sparkles,
  Target,
  Upload,
  X,
} from "lucide-react";
import { useAuth } from "../auth";
import FloatingAdvisor from "./FloatingAdvisor";

const NAV = [
  { to: "/wealth", label: "Financial Health", icon: HeartPulse },
  { to: "/broker-import", label: "Portfolio Import", icon: Upload },
  { to: "/dashboard", label: "Equity Portfolio", icon: LayoutDashboard },
  { to: "/mutual-funds", label: "Mutual Funds Portfolio", icon: PieChart },
  { to: "/broker-portfolio", label: "Consolidated Portfolio", icon: Layers },
  { to: "/properties", label: "Properties", icon: Home },
  { to: "/assets", label: "Other Assets", icon: Building2 },
  { to: "/loans", label: "Loans", icon: CreditCard },
  { to: "/retirement", label: "Retirement Planning", icon: PiggyBank },
  { to: "/long-term", label: "Long-Term 30", icon: Target },
  { to: "/chat", label: "Advisory Chat", icon: MessageSquare },
  { to: "/profile", label: "Risk Profile", icon: Shield },
  { to: "/schemes", label: "Schemes", icon: Landmark },
  { to: "/architecture", label: "Architecture", icon: Network },
];

const TITLES: Record<string, string> = {
  "/dashboard": "Equity Portfolio",
  "/wealth": "My Financial Health & Wealth Management Dashboard",
  "/broker-import": "Portfolio Import",
  "/broker-portfolio": "Broker-wise & consolidated portfolio",
  "/mutual-funds": "Mutual Funds Portfolio",
  "/properties": "Properties & real estate",
  "/assets": "Other Investments & Assets",
  "/loans": "Loans & Financial Liabilities",
  "/retirement": "Retirement Planning",
  "/long-term": "Top 30 long-term fundamental screen",
  "/chat": "Grounded advisory chat",
  "/profile": "Investor risk profile",
  "/schemes": "Scheme comparison",
  "/architecture": "Technical architecture",
  "/admin": "Admin Dashboard",
};

export default function Layout() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const title = location.pathname.startsWith("/stock/")
    ? "Stock intelligence"
    : TITLES[location.pathname] || "InvestWise AI";
  const initials = (user?.name || "IN")
    .split(" ")
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <div className="app-shell">
      <div className={`sidebar-backdrop ${open ? "visible" : ""}`} onClick={() => setOpen(false)} />
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">
            <Sparkles size={19} />
          </div>
          <div>
            <strong>InvestWise AI</strong>
            <span>Portfolio intelligence</span>
          </div>
          <button className="icon-button mobile-only" onClick={() => setOpen(false)} aria-label="Close menu">
            <X size={18} />
          </button>
        </div>

        <nav className="nav">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
              onClick={() => setOpen(false)}
            >
              <item.icon size={18} />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-note">
          <Shield size={17} />
          <div>
            <strong>Research only</strong>
            <p>No trade execution. No guaranteed returns. Every figure carries a source and freshness label.</p>
          </div>
        </div>

        <div className="sidebar-user">
          <div className="avatar">{initials}</div>
          <div>
            <strong>{user?.name}</strong>
            <span>{user?.email}</span>
          </div>
          <button className="icon-button" onClick={logout} aria-label="Sign out" title="Sign out">
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <button className="icon-button mobile-only" onClick={() => setOpen(true)} aria-label="Open menu">
            <Menu size={20} />
          </button>
          <div className="topbar-title">
            <h1>{title}</h1>
            <span>
              NSE/BSE · delayed or clearly-labelled data · AI research classifications
            </span>
          </div>
          <div className="topbar-actions">
            <span className="status-pill">
              <span className="dot" /> Research mode
            </span>
            <Link className="button ghost small architecture-link" to="/admin" title="Admin dashboard">
              <Gauge size={15} /> <span className="arch-link-text">Admin Dashboard</span>
            </Link>
            <Link className="button ghost small architecture-link" to="/architecture" title="Technical architecture">
              <BookOpen size={15} /> <span className="arch-link-text">Architecture</span>
            </Link>
            <button className="button ghost small" onClick={logout}>
              <LogOut size={15} /> Sign out
            </button>
          </div>
        </header>
        <main className="content">
          <Outlet />
        </main>
        <footer className="footer">
          InvestWise AI provides educational research, not personalised investment advice. Markets involve risk,
          including loss of principal. Verify figures against primary filings. The system never executes trades.
        </footer>
      </div>
      <FloatingAdvisor />
    </div>
  );
}
