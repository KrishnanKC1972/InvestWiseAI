import { useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Clock,
  Database,
  Gauge,
  RefreshCw,
  Server,
  ShieldCheck,
  Workflow,
  XCircle,
} from "lucide-react";
import { ApiError, formatDateTime, getAdminDashboard } from "../api";
import { ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { MetricGrid, MetricTile } from "../components/forms";

interface AdminDashboardData {
  generated_at: string;
  metrics: {
    accuracy_pct: number | null;
    success_rate_pct: number | null;
    avg_latency_ms: number | null;
    golden_cases: number;
    golden_assertions: number;
    passed_assertions: number;
    failed_assertions: number;
  };
  observability: {
    provider: string;
    enabled: boolean;
    status: string;
    project: string;
    endpoint: string;
    dataset: string;
    experiment_prefix?: string;
    tracing_active: boolean;
    trace_spans: string[];
    traced_components: string[];
    local_logging: string[];
    langsmith: {
      status: string;
      detail?: string;
      dataset_examples?: number | null;
      dataset_description?: string | null;
      experiment?: {
        name: string;
        id?: string;
        created_at?: string | null;
        run_count?: number | null;
        feedback_stats?: Record<string, any> | null;
      } | null;
      experiments?: {
        name: string;
        created_at?: string | null;
        run_count?: number | null;
        feedback_stats?: Record<string, any> | null;
      }[];
      api_error?: string | null;
    };
  };
  evaluation: {
    framework: string;
    method: string;
    live_evaluation: {
      status: string;
      executed_at?: string;
      passed: number;
      failed: number;
      total_assertions: number;
      accuracy?: number | null;
      success_rate_pct?: number | null;
      cases?: number;
      duration_ms?: number;
      avg_latency_ms?: number | null;
      latency_basis?: string;
      failures?: string[];
      categories?: { category: string; cases: number }[];
      error?: string;
      note?: string;
    };
  };
  golden_dataset: {
    file: string;
    version: string;
    description: string;
    curation: string;
    labeling: string;
    total_cases: number;
    total_cases_with_hallucination_checks: number;
    total_assertions: number;
    labeled_examples: number;
    categories: Record<string, number>;
  };
  disclaimer?: string;
}

function fmtMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (value >= 1000) return `${(value / 1000).toFixed(2)} s`;
  return `${value.toFixed(1)} ms`;
}

const CATEGORY_LABELS: Record<string, string> = {
  risk_cases: "Risk classification",
  ratio_cases: "Financial ratios",
  news_cases: "News sentiment",
  recommendation_cases: "Recommendations",
  scheme_cases: "Scheme suitability",
  rag_section_cases: "RAG section tagging",
  citation_cases: "Report citations",
  freshness_cases: "Data freshness",
  guard_cases: "Guardrails",
  hallucination_cases: "Hallucination prevention",
};

export default function AdminDashboardPage() {
  const [data, setData] = useState<AdminDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load(refresh = false) {
    if (refresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      setData(await getAdminDashboard(refresh));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the admin dashboard.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  if (loading) return <Loading label="Loading observability, evaluation and golden dataset metrics…" />;
  if (!data) return <ErrorBanner message={error || "Admin dashboard unavailable"} />;

  const { metrics, observability, evaluation, golden_dataset: golden } = data;
  const live = evaluation.live_evaluation;
  const passed = live.passed ?? 0;
  const failed = live.failed ?? 0;
  const langsmith = observability.langsmith || {};
  const categories = Object.entries(golden.categories || {});

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Administration · quality & observability</span>
          <h2>Admin Dashboard</h2>
          <p>
            Live observability, evaluation framework, golden dataset and agent quality metrics for InvestWise AI.
            Generated {formatDateTime(data.generated_at)}.
          </p>
        </div>
        <button className="button secondary" onClick={() => load(true)} disabled={refreshing}>
          <RefreshCw size={16} className={refreshing ? "spin" : ""} />
          {refreshing ? "Refreshing…" : "Refresh evaluation"}
        </button>
      </section>

      <ErrorBanner message={error} />

      <MetricGrid>
        <MetricTile
          label="Accuracy / Success Rate"
          value={metrics.success_rate_pct !== null ? `${metrics.success_rate_pct}%` : "—"}
          hint={`${metrics.passed_assertions}/${metrics.golden_assertions} golden assertions passed`}
          tone={metrics.failed_assertions === 0 ? "green" : "red"}
        />
        <MetricTile
          label="Avg. Latency"
          value={fmtMs(metrics.avg_latency_ms)}
          hint="Average time per golden case in the latest evaluator run"
          tone="blue"
        />
        <MetricTile
          label="Golden Test Cases"
          value={String(metrics.golden_cases)}
          hint={`${golden.total_cases} curated cases + 2 hallucination scenarios`}
        />
        <MetricTile
          label="Passed / Failed"
          value={`${passed} / ${failed}`}
          hint={`${live.cases ?? metrics.golden_cases} cases · ${live.duration_ms ?? "—"} ms total`}
          tone={failed === 0 ? "green" : "amber"}
        />
        <MetricTile
          label="Observability"
          value={observability.enabled ? "LangSmith" : "Not configured"}
          hint={observability.enabled ? `Project: ${observability.project}` : "Local logs only"}
          tone={observability.enabled ? "green" : "amber"}
        />
        <MetricTile
          label="Evaluation Framework"
          value="Deterministic + LangSmith"
          hint="Golden assertions + experiment feedback"
          tone="blue"
        />
      </MetricGrid>

      <section className="panel">
        <SectionHeader
          title="Observability — tracing & logging"
          subtitle="LangSmith traces the advisory agent, tools, LLM calls and AgenticRAG; local logs and audit trail cover requests and actions."
          action={<span className={`badge tone-${observability.enabled ? "green" : "amber"}`}>{langsmith.status || (observability.enabled ? "configured" : "not configured")}</span>}
        />
        <div className="admin-kv-grid">
          <div className="admin-kv"><span>Tool</span><strong>LangSmith</strong><small>SDK langsmith 0.16.2</small></div>
          <div className="admin-kv"><span>Project</span><strong>{observability.project}</strong><small>{langsmith.detail || "Tracing project"}</small></div>
          <div className="admin-kv"><span>Endpoint</span><strong>{observability.endpoint}</strong><small>Server-side API key configured</small></div>
          <div className="admin-kv"><span>Dataset</span><strong>{observability.dataset}</strong><small>{langsmith.dataset_examples ?? golden.total_cases_with_hallucination_checks} examples</small></div>
          <div className="admin-kv"><span>Latest experiment</span><strong>{langsmith.experiment?.name || "No experiment fetched"}</strong><small>{langsmith.experiment?.created_at ? formatDateTime(langsmith.experiment.created_at) : observability.experiment_prefix}</small></div>
          <div className="admin-kv"><span>Remote API status</span><strong>{langsmith.status}</strong><small>{langsmith.api_error || "LangSmith API metadata available"}</small></div>
        </div>
        <div className="admin-chip-wrap">
          {observability.trace_spans.map((span) => <span className="admin-chip" key={span}>{span}</span>)}
        </div>
        <div className="grid-2" style={{ marginTop: 14 }}>
          <div>
            <h4><Workflow size={15} /> Traced components</h4>
            <ul className="admin-list">{observability.traced_components.map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
          <div>
            <h4><Server size={15} /> Local logging</h4>
            <ul className="admin-list">{observability.local_logging.map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
        </div>
        {langsmith.experiments && langsmith.experiments.length > 0 ? (
          <div className="table-wrap" style={{ marginTop: 14 }}>
            <table>
              <thead><tr><th>Experiment</th><th>Created</th><th className="right">Runs</th><th>Feedback</th></tr></thead>
              <tbody>
                {langsmith.experiments.slice(0, 5).map((experiment) => (
                  <tr key={experiment.name}>
                    <td><strong>{experiment.name}</strong></td>
                    <td>{experiment.created_at ? formatDateTime(experiment.created_at) : "—"}</td>
                    <td className="right">{experiment.run_count ?? "—"}</td>
                    <td>{experiment.feedback_stats ? JSON.stringify(experiment.feedback_stats).slice(0, 120) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      <section className="panel">
        <SectionHeader
          title="Evaluation — method & framework"
          subtitle={evaluation.framework}
          action={<span className={`badge tone-${live.failed === 0 ? "green" : "red"}`}>live: {live.status}</span>}
        />
        <p className="small-muted">{evaluation.method}</p>
        <div className="admin-kv-grid" style={{ marginTop: 12 }}>
          <div className="admin-kv"><span>Accuracy / Success rate</span><strong>{metrics.success_rate_pct ?? "—"}%</strong><small>{passed} passed / {failed} failed</small></div>
          <div className="admin-kv"><span>Avg. latency</span><strong>{fmtMs(metrics.avg_latency_ms)}</strong><small>{live.latency_basis || "Per golden case"}</small></div>
          <div className="admin-kv"><span>Golden test cases</span><strong>{metrics.golden_cases}</strong><small>{golden.total_assertions} labeled assertions</small></div>
          <div className="admin-kv"><span>Total evaluator duration</span><strong>{fmtMs(live.duration_ms)}</strong><small>{live.cases ?? 0} cases in latest run</small></div>
          <div className="admin-kv"><span>Evaluator framework</span><strong>Deterministic rules + LangSmith</strong><small>No LLM judge for deterministic assertions</small></div>
          <div className="admin-kv"><span>Last evaluated</span><strong>{live.executed_at ? formatDateTime(live.executed_at) : "—"}</strong><small>Refresh to re-run live evaluation</small></div>
        </div>
        {live.failures && live.failures.length > 0 ? (
          <Notice tone="warn">
            <strong>Evaluation failures</strong>
            <ul className="tight-list">{live.failures.map((failure) => <li key={failure}>{failure}</li>)}</ul>
          </Notice>
        ) : (
          <Notice tone="info">
            <CheckCircle2 size={15} /> All {passed} deterministic assertions passed in the latest evaluator run.
            {live.note ? ` ${live.note}` : ""}
          </Notice>
        )}
        {live.error ? <Notice tone="warn">{live.error}</Notice> : null}
      </section>

      <section className="panel">
        <SectionHeader
          title="Golden Dataset — size, curation & labeling"
          subtitle={`Version ${golden.version} · ${golden.file}`}
          action={<span className="badge tone-blue">{golden.total_cases_with_hallucination_checks} examples · {golden.total_assertions} assertions</span>}
        />
        <div className="admin-kv-grid">
          <div className="admin-kv"><span>Size</span><strong>{golden.total_cases_with_hallucination_checks} examples</strong><small>{golden.total_cases} curated cases + 2 hallucination scenarios</small></div>
          <div className="admin-kv"><span>Assertions</span><strong>{golden.total_assertions}</strong><small>Explicit expected labels</small></div>
          <div className="admin-kv"><span>Labeled categories</span><strong>{categories.length}</strong><small>Risk, ratios, news, recommendations, schemes, RAG, citations, freshness, guardrails</small></div>
          <div className="admin-kv"><span>LangSmith dataset</span><strong>{observability.dataset}</strong><small>{langsmith.dataset_examples ?? "—"} examples synced/available</small></div>
        </div>
        <div className="grid-2" style={{ marginTop: 14 }}>
          <div>
            <h4><Database size={15} /> Category breakdown</h4>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Category</th><th className="right">Cases</th></tr></thead>
                <tbody>
                  {categories.map(([key, count]) => (
                    <tr key={key}><td>{CATEGORY_LABELS[key] || key.replace(/_/g, " ")}</td><td className="right">{count}</td></tr>
                  ))}
                  <tr><td><strong>Total</strong></td><td className="right"><strong>{golden.total_cases_with_hallucination_checks}</strong></td></tr>
                </tbody>
              </table>
            </div>
          </div>
          <div>
            <h4><ShieldCheck size={15} /> How it was curated & labeled</h4>
            <ul className="admin-list">
              <li><strong>Curation:</strong> {golden.curation}</li>
              <li><strong>Labeling:</strong> {golden.labeling}</li>
              <li><strong>Description:</strong> {golden.description}</li>
            </ul>
          </div>
        </div>
      </section>

      <section className="panel">
        <SectionHeader
          title="Evaluation parameters — all checks"
          subtitle="Summary of the scoring parameters used to score agent outputs and deterministic services."
          action={<BarChart3 size={18} />}
        />
        <div className="admin-kv-grid">
          <div className="admin-kv"><span>Accuracy / Success Rate</span><strong>{metrics.accuracy_pct ?? "—"}%</strong><small>{metrics.passed_assertions} of {metrics.golden_assertions} assertions</small></div>
          <div className="admin-kv"><span>Avg. Latency</span><strong>{fmtMs(metrics.avg_latency_ms)}</strong><small>Evaluator per-case average</small></div>
          <div className="admin-kv"><span>Golden Test Cases</span><strong>{metrics.golden_cases}</strong><small>{golden.total_cases} curated + 2 hallucination</small></div>
          <div className="admin-kv"><span>Golden Assertions</span><strong>{metrics.golden_assertions}</strong><small>Risk, ratios, news, recommendations, schemes, RAG, citations, freshness, guardrails</small></div>
          <div className="admin-kv"><span>Observability tool</span><strong>LangSmith</strong><small>Project {observability.project}</small></div>
          <div className="admin-kv"><span>Evaluation framework</span><strong>Deterministic + LangSmith</strong><small>golden_pass · assertion_accuracy</small></div>
        </div>
        <div className="admin-chip-wrap">
          <span className="admin-chip"><Gauge size={12} /> accuracy / success rate</span>
          <span className="admin-chip"><Clock size={12} /> avg. latency</span>
          <span className="admin-chip"><Database size={12} /> golden dataset</span>
          <span className="admin-chip"><Activity size={12} /> tracing spans</span>
          <span className="admin-chip"><XCircle size={12} /> failed assertions {failed}</span>
        </div>
        <p className="tiny">{data.disclaimer}</p>
      </section>
    </div>
  );
}
