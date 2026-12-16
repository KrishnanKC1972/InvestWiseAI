import type { ReactNode } from "react";
import { AlertCircle, Inbox, Loader2, ShieldAlert } from "lucide-react";

export function Loading({ label = "Loading intelligence…" }: { label?: string }) {
  return (
    <div className="loading-block">
      <Loader2 className="spin" size={22} />
      <span>{label}</span>
    </div>
  );
}

export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="alert alert-error" role="alert">
      <AlertCircle size={17} />
      <span>{message}</span>
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" }) {
  return (
    <div className={`alert alert-${tone}`}>
      {tone === "warn" ? <ShieldAlert size={17} /> : <AlertCircle size={17} />}
      <div>{children}</div>
    </div>
  );
}

export function EmptyState({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="empty">
      <Inbox size={26} />
      <strong>{title}</strong>
      {detail ? <span>{detail}</span> : null}
    </div>
  );
}

const DATA_LABELS: Record<string, { label: string; tone: string }> = {
  delayed: { label: "Delayed", tone: "blue" },
  simulated: { label: "Simulated", tone: "amber" },
  illustrative_demo: { label: "Illustrative", tone: "amber" },
  provider_aggregated: { label: "Provider data", tone: "blue" },
  provider_news: { label: "Provider news", tone: "blue" },
  user_supplied_document: { label: "User PDF", tone: "purple" },
  calculated: { label: "Calculated", tone: "green" },
  historical: { label: "Historical", tone: "slate" },
  unavailable: { label: "Unavailable", tone: "red" },
};

export function DataBadge({
  dataType,
  isStale,
  isSimulated,
}: {
  dataType?: string | null;
  isStale?: boolean;
  isSimulated?: boolean;
}) {
  const entry = DATA_LABELS[dataType || ""] || {
    label: dataType ? dataType.replace(/_/g, " ") : "Unknown",
    tone: "slate",
  };
  return (
    <span className="badge-row">
      <span className={`badge tone-${entry.tone}`}>{entry.label}</span>
      {isStale && dataType !== "unavailable" ? <span className="badge tone-red">Stale</span> : null}
      {isSimulated && dataType !== "unavailable" ? <span className="badge tone-amber">Not market data</span> : null}
    </span>
  );
}

const RISK_TONES: Record<string, string> = {
  Low: "green",
  Medium: "amber",
  Moderate: "amber",
  High: "red",
  Critical: "red",
  Unknown: "slate",
};

export function RiskPill({ value }: { value: string }) {
  return <span className={`pill tone-${RISK_TONES[value] || "slate"}`}>{value}</span>;
}

const REC_TONES: Record<string, string> = {
  "Buy candidate": "green",
  Hold: "blue",
  Review: "amber",
  "Avoid / watchlist": "red",
};

export function RecommendationPill({ value }: { value: string }) {
  return <span className={`pill tone-${REC_TONES[value] || "slate"}`}>{value}</span>;
}

const SEVERITY_TONES: Record<string, string> = {
  high: "red",
  medium: "amber",
  low: "blue",
  monitor: "slate",
};

export function SeverityPill({ value }: { value: string }) {
  return <span className={`pill tone-${SEVERITY_TONES[value] || "slate"}`}>{value}</span>;
}

export function SentimentPill({ value }: { value: string }) {
  const tone = value === "positive" ? "green" : value === "negative" ? "red" : "slate";
  return <span className={`pill tone-${tone}`}>{value}</span>;
}

export function SectionHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
}) {
  return (
    <div className="section-header">
      <div>
        <h2>{title}</h2>
        {subtitle ? <p>{subtitle}</p> : null}
      </div>
      {action ? <div className="section-action">{action}</div> : null}
    </div>
  );
}

export function Stat({
  label,
  value,
  sub,
  tone = "default",
  icon,
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: "default" | "positive" | "negative" | "warn";
  icon?: ReactNode;
}) {
  return (
    <div className={`stat-card stat-${tone}`}>
      <div className="stat-top">
        <span>{label}</span>
        {icon}
      </div>
      <strong>{value}</strong>
      {sub ? <small>{sub}</small> : null}
    </div>
  );
}
