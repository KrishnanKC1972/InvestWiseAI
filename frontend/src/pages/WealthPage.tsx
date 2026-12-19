import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowUpRight,
  Brain,
  Camera,
  Download,
  Pencil,
  RefreshCw,
  Save,
  Scale,
  Target,
  Wallet,
  X,
} from "lucide-react";
import {
  ApiError,
  createWealthSnapshot,
  downloadFile,
  formatCurrency,
  formatDate,
  formatDateTime,
  formatNumber,
  formatPercent,
  generateAIPlan,
  getWealthHealth,
  getWealthSnapshots,
  http,
} from "../api";
import type { AIPlan, ProfileResponse, RiskQuestion, WealthHealth, WealthRatio, WealthSnapshot } from "../types";
import { EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { MetricGrid, MetricTile } from "../components/forms";

const COLORS = ["#4fd1c5", "#60a5fa", "#a78bfa", "#fbbf24", "#f472b6", "#34d399", "#f87171", "#38bdf8", "#c084fc", "#facc15", "#94a3b8"];

function assessmentTone(assessment: string): string {
  if (assessment === "Healthy") return "green";
  if (assessment === "Needs Attention") return "amber";
  if (assessment === "High Risk") return "red";
  return "slate";
}

function priorityTone(priority: string): string {
  if (priority === "High") return "red";
  if (priority === "Medium") return "amber";
  return "green";
}

function allocationStatusTone(status: string): string {
  if (status === "On track") return "green";
  if (status === "Review") return "amber";
  if (status === "Rebalance needed") return "red";
  return "slate";
}

function formatRatio(ratio: WealthRatio): string {
  if (ratio.value === null || ratio.value === undefined) return "—";
  if (ratio.unit === "%") return `${ratio.value.toFixed(2)}%`;
  if (ratio.unit.includes("months")) return `${ratio.value.toFixed(1)} ${ratio.unit}`;
  return `${ratio.value.toFixed(2)} ${ratio.unit}`;
}

interface RiskProfileFormState {
  age: string;
  annual_income: string;
  investable_surplus: string;
  goals: string;
  horizon_years: string;
  emergency_fund_months: string;
  obligations: string;
  existing_investments: string;
  liabilities: string;
  experience: string;
  liquidity_need: string;
}

const RISK_DEFAULTS: RiskProfileFormState = {
  age: "35",
  annual_income: "1500000",
  investable_surplus: "300000",
  goals: "Retirement, Long-term wealth creation",
  horizon_years: "7",
  emergency_fund_months: "6",
  obligations: "low",
  existing_investments: "0",
  liabilities: "0",
  experience: "beginner",
  liquidity_need: "medium",
};

export default function WealthPage() {
  const [health, setHealth] = useState<WealthHealth | null>(null);
  const [snapshots, setSnapshots] = useState<WealthSnapshot[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [aiPlan, setAiPlan] = useState<AIPlan | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [riskOpen, setRiskOpen] = useState(false);
  const [riskLoading, setRiskLoading] = useState(false);
  const [riskBusy, setRiskBusy] = useState(false);
  const [riskError, setRiskError] = useState<string | null>(null);
  const [riskQuestionnaire, setRiskQuestionnaire] = useState<RiskQuestion[]>([]);
  const [riskForm, setRiskForm] = useState<RiskProfileFormState>(RISK_DEFAULTS);
  const [riskAnswers, setRiskAnswers] = useState<Record<string, number>>({});

  async function load(showLoader = true) {
    if (showLoader) setLoading(true);
    setError(null);
    try {
      const [healthResult, snapshotResult] = await Promise.all([getWealthHealth(), getWealthSnapshots()]);
      setHealth(healthResult);
      setSnapshots(snapshotResult.snapshots);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not build the financial health dashboard.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function openRiskProfile() {
    setRiskOpen(true);
    setRiskLoading(true);
    setRiskError(null);
    try {
      const response = await http.get<ProfileResponse>("/api/profile");
      setRiskQuestionnaire(response.questionnaire || []);
      const profile = response.profile;
      if (profile) {
        setRiskForm({
          age: String(profile.age),
          annual_income: String(profile.annual_income),
          investable_surplus: String(profile.investable_surplus),
          goals: (profile.goals || []).join(", "),
          horizon_years: String(profile.horizon_years),
          emergency_fund_months: String(profile.emergency_fund_months),
          obligations: profile.obligations,
          existing_investments: String(profile.existing_investments),
          liabilities: String(profile.liabilities),
          experience: profile.experience,
          liquidity_need: profile.liquidity_need,
        });
        setRiskAnswers(profile.risk_answers || {});
      } else {
        setRiskForm(RISK_DEFAULTS);
        setRiskAnswers({});
      }
    } catch (err) {
      setRiskError(err instanceof ApiError ? err.message : "Could not load your risk profile.");
    } finally {
      setRiskLoading(false);
    }
  }

  async function saveRiskProfile(event: FormEvent) {
    event.preventDefault();
    setRiskBusy(true);
    setRiskError(null);
    try {
      const response = await http.put<ProfileResponse>("/api/profile", {
        age: Number(riskForm.age),
        annual_income: Number(riskForm.annual_income),
        investable_surplus: Number(riskForm.investable_surplus),
        goals: riskForm.goals.split(",").map((goal) => goal.trim()).filter(Boolean),
        horizon_years: Number(riskForm.horizon_years),
        emergency_fund_months: Number(riskForm.emergency_fund_months),
        obligations: riskForm.obligations,
        existing_investments: Number(riskForm.existing_investments || 0),
        liabilities: Number(riskForm.liabilities || 0),
        experience: riskForm.experience,
        liquidity_need: riskForm.liquidity_need,
        risk_answers: riskAnswers,
      });
      setRiskOpen(false);
      setMessage(`Risk profile updated — ${response.assessment?.risk_category ?? "saved"}. Financial health recalculated.`);
      await load(false);
    } catch (err) {
      setRiskError(err instanceof ApiError ? err.message : "Could not save your risk profile.");
    } finally {
      setRiskBusy(false);
    }
  }

  function updateRiskForm(key: keyof RiskProfileFormState, value: string) {
    setRiskForm((current) => ({ ...current, [key]: value }));
  }

  async function saveSnapshot() {
    setBusy(true);
    setError(null);
    try {
      const result = await createWealthSnapshot();
      setSnapshots(result.snapshots);
      setMessage("Net-worth snapshot saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the snapshot.");
    } finally {
      setBusy(false);
    }
  }

  async function downloadReport(kind: "pdf" | "excel") {
    setBusy(true);
    setError(null);
    try {
      const date = new Date().toISOString().slice(0, 10);
      await downloadFile(`/api/wealth/report/${kind}`, `financial-plan-${date}.${kind === "pdf" ? "pdf" : "xlsx"}`);
      setMessage(`Financial planning ${kind.toUpperCase()} report downloaded.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not generate the report.");
    } finally {
      setBusy(false);
    }
  }

  async function generateAI() {
    setAiBusy(true);
    setError(null);
    try {
      setAiPlan(await generateAIPlan(true));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not generate AI commentary.");
    } finally {
      setAiBusy(false);
    }
  }

  const allocationData = useMemo(
    () => (health?.allocation.detailed || []).filter((item) => item.value > 0),
    [health],
  );
  const comparisonData = health?.allocation.comparison || [];
  const snapshotData = useMemo(
    () => [...snapshots].reverse().map((snapshot) => ({
      date: new Date(snapshot.created_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short" }),
      netWorth: snapshot.net_worth,
    })),
    [snapshots],
  );

  if (loading) {
    return <div className="page-stack"><Loading label="Consolidating your wealth position…" /></div>;
  }

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Consolidated view</span>
          <h2>My Financial Health & Wealth Management Dashboard</h2>
          <p>
            One view of equity, mutual funds, deposits, provident funds, ULIPs, pension, real estate
            and loans — with net worth, financial health ratios, target allocation, retirement
            readiness and a priority action plan.
          </p>
          <div className="hero-badges">
            {health ? (
              <>
                <span className="badge tone-blue">Risk profile: {health.investor.risk_category}</span>
                <span className="badge tone-slate">
                  Tolerance {health.investor.tolerance_score ?? "—"} / Capacity {health.investor.capacity_score ?? "—"}
                </span>
                <span className={`badge tone-${health.health_grade === "Strong" ? "green" : health.health_grade === "Fair" ? "amber" : "red"}`}>
                  Health: {health.health_score ?? "—"} · {health.health_grade}
                </span>
                <span className="badge tone-slate">Updated {formatDateTime(health.as_of)}</span>
                <span className="badge tone-amber">Decision support, not advice</span>
              </>
            ) : null}
          </div>
        </div>
        <div className="form-actions">
          <button className="button secondary" onClick={openRiskProfile} disabled={busy || riskLoading}>
            <Pencil size={16} /> Update risk profile
          </button>
          <button className="button secondary" onClick={() => load()} disabled={busy}><RefreshCw size={16} /> Refresh</button>
          <button className="button ghost" onClick={saveSnapshot} disabled={busy}><Camera size={16} /> Save snapshot</button>
          <button className="button ghost" onClick={() => downloadReport("pdf")} disabled={busy}><Download size={16} /> PDF</button>
          <button className="button ghost" onClick={() => downloadReport("excel")} disabled={busy}><Download size={16} /> Excel</button>
        </div>
      </section>

      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}

      {!health ? (
        <EmptyState title="Financial health is unavailable" detail="Refresh or complete your profile and records." />
      ) : (
        <>
          {health.executive_summary ? (
            <section className="panel">
              <SectionHeader
                title="Overall summary, common opinion & recommendation"
                subtitle="Complete analysis across assets, liabilities, cash flow, insurance, retirement readiness and financial ratios."
                action={<span className="badge tone-blue">Top-of-page view</span>}
              />
              <div className="alert alert-info" style={{ display: "block" }}>
                <h3 style={{ marginTop: 0 }}>Overall summary & common opinion</h3>
                {health.executive_summary.allocation_bullets?.length ? (
                  <>
                    <p style={{ marginBottom: 8 }}>
                      <strong>Common opinion:</strong> {health.executive_summary.allocation_opinion}
                    </p>
                    <p className="tiny" style={{ marginBottom: 8 }}>
                      Allocation analysis:{" "}
                      {health.executive_summary.allocation_used_llm
                        ? `Agentic LLM (${health.executive_summary.allocation_provider})`
                        : "Deterministic fallback (LLM unavailable)"}
                      {health.executive_summary.allocation_llm_error ? ` · ${health.executive_summary.allocation_llm_error}` : ""}
                    </p>
                    <ul className="tight-list" style={{ marginBottom: 12 }}>
                      {health.executive_summary.allocation_bullets.map((bullet) => (
                        <li key={bullet.asset_class}>
                          <strong>{bullet.asset_class}:</strong>{" "}
                          <span className={`badge tone-${allocationStatusTone(bullet.status)}`}>{bullet.status}</span>{" "}
                          <small className="cell-sub">
                            Current {bullet.current_pct.toFixed(1)}% · Target {bullet.target_pct.toFixed(1)}% · Drift{" "}
                            {bullet.drift_pct >= 0 ? "+" : ""}{bullet.drift_pct.toFixed(1)} pp
                          </small>
                          <div>{bullet.commentary}</div>
                        </li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <p style={{ marginBottom: 12 }}>{health.executive_summary.overall_summary}</p>
                )}
                {(health.executive_summary.gold?.value ?? 0) > 0 ? (
                  <p style={{ marginBottom: 12 }}>
                    <span className="badge tone-amber">
                      Gold holding (shown separately): {formatCurrency(health.executive_summary.gold?.value)} · {(health.executive_summary.gold?.weight_pct ?? 0).toFixed(1)}% of total assets
                    </span>
                  </p>
                ) : null}
                <h3>Recommendation</h3>
                <p style={{ marginBottom: 0 }}>{health.executive_summary.recommendation}</p>
              </div>
              <p className="tiny">{health.executive_summary.basis} This is educational decision support, not personalised advice; verify primary documents before acting.</p>
            </section>
          ) : null}

          <MetricGrid>
            <MetricTile label="Total net worth" value={formatCurrency(health.net_worth.net_worth)} tone={health.net_worth.net_worth >= 0 ? "green" : "red"} />
            <MetricTile label="Total assets" value={formatCurrency(health.net_worth.total_assets)} tone="blue" />
            <MetricTile label="Total liabilities" value={formatCurrency(health.net_worth.total_liabilities)} tone={health.net_worth.total_liabilities > 0 ? "amber" : "green"} />
            <MetricTile label="Total investments" value={formatCurrency(health.net_worth.total_investments)} />
            <MetricTile label="Liquid assets" value={formatCurrency(health.net_worth.liquid_assets)} hint="Savings + FDs + liquid funds" />
            <MetricTile label="Financial assets" value={formatCurrency(health.net_worth.financial_assets)} />
            <MetricTile label="Non-financial assets" value={formatCurrency(health.net_worth.non_financial_assets)} hint="Real estate and property" />
            <div className="metric-tile">
              <span>Monthly income</span>
              <strong>{formatCurrency(health.net_worth.monthly_income)}</strong>
              <small>
                Own {formatCurrency(health.net_worth.own_monthly_income ?? 0)} · Spouse {formatCurrency(health.net_worth.spouse_monthly_income ?? 0)}
              </small>
              <span className="badge tone-green" style={{ marginTop: 6, width: "fit-content" }}>
                Rough stock dividend: {formatCurrency(health.net_worth.estimated_monthly_dividend ?? 0)} / month
                {" "}(~{(health.net_worth.estimated_dividend_yield_pct ?? 0).toFixed(2)}% p.a.)
              </span>
              <small>
                {formatCurrency(health.net_worth.estimated_annual_dividend ?? 0)} annual ·{" "}
                {(health.net_worth.dividend_yield_coverage_pct ?? 0).toFixed(0)}% of equity value uses cached yields
              </small>
            </div>
            <MetricTile label="Monthly expenses" value={formatCurrency(health.net_worth.monthly_expenses)} />
            <MetricTile label="Monthly savings" value={formatCurrency(health.net_worth.monthly_savings)} tone={health.net_worth.monthly_savings >= 0 ? "green" : "red"} />
            <MetricTile label="Monthly EMI" value={formatCurrency(health.net_worth.monthly_emi)} />
            <MetricTile label="Monthly passive income" value={formatCurrency(health.net_worth.monthly_passive_income)} hint="Rent + pension + FD interest + rough dividends (estimated)" tone="blue" />
          </MetricGrid>

          {health.investor.cashflow_source === "investor_profile_estimate" ? (
            <Notice tone="warn">
              Monthly expenses were estimated from your investor profile because the retirement profile is incomplete.
              Complete Retirement Planning for accurate cash-flow and savings ratios.
            </Notice>
          ) : null}
          {!health.investor.profile_complete ? (
            <Notice tone="warn">
              Your risk profile is incomplete.{" "}
              <button type="button" className="button ghost small" onClick={openRiskProfile}>
                Complete the questionnaire
              </button>{" "}
              for suitability-aware allocation.
            </Notice>
          ) : null}

          <section className="grid-2">
            <div className="panel">
              <SectionHeader title="Asset allocation" subtitle="Current allocation across all recorded assets." action={<Wallet size={18} />} />
              <div style={{ width: "100%", height: 300 }}>
                <ResponsiveContainer>
                  <PieChart>
                    <Pie data={allocationData} dataKey="value" nameKey="name" innerRadius={60} outerRadius={105} paddingAngle={2}>
                      {allocationData.map((entry, index) => <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />)}
                    </Pie>
                    <Tooltip formatter={(value) => formatCurrency(Number(value))} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Asset class</th><th className="right">Value</th><th className="right">Weight</th></tr></thead>
                  <tbody>
                    {health.allocation.detailed.map((row) => (
                      <tr key={row.name}><td>{row.name}</td><td className="right">{formatCurrency(row.value)}</td><td className="right">{row.weight_pct.toFixed(1)}%</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="panel">
              <SectionHeader title="Current vs target allocation" subtitle="Target is based on age, risk profile, liquidity and liabilities." action={<Target size={18} />} />
              <div style={{ width: "100%", height: 280 }}>
                <ResponsiveContainer>
                  <BarChart data={comparisonData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="group" stroke="#8ba4bc" />
                    <YAxis stroke="#8ba4bc" tickFormatter={(value) => `${value}%`} />
                    <Tooltip formatter={(value) => `${Number(value).toFixed(1)}%`} />
                    <Legend />
                    <Bar dataKey="current_pct" name="Current %" fill="#60a5fa" />
                    <Bar dataKey="target_pct" name="Target %" fill="#4fd1c5" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <ul className="tight-list">
                {health.allocation.target.notes.map((note) => <li key={note}>{note}</li>)}
              </ul>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Group</th><th className="right">Current</th><th className="right">Target</th><th className="right">Drift</th></tr></thead>
                  <tbody>
                    {health.allocation.comparison.map((row) => (
                      <tr key={row.group}>
                        <td className="capitalize">{row.group}</td>
                        <td className="right">{row.current_pct.toFixed(1)}%</td>
                        <td className="right">{row.target_pct.toFixed(1)}%</td>
                        <td className={`right ${Math.abs(row.drift_pct) >= 10 ? "negative" : ""}`}>{row.drift_pct > 0 ? "+" : ""}{row.drift_pct.toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <section className="panel">
            <SectionHeader title="Financial health ratios" subtitle="Reference ranges are established planning guidelines, not regulatory limits." action={<Scale size={18} />} />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Ratio</th><th>Current</th><th>Reference</th><th>Assessment</th><th>Explanation</th><th>Corrective action</th></tr>
                </thead>
                <tbody>
                  {health.ratios.map((ratio) => (
                    <tr key={ratio.key}>
                      <td><strong>{ratio.label}</strong></td>
                      <td>{formatRatio(ratio)}</td>
                      <td className="small-muted">{ratio.reference_range}</td>
                      <td><span className={`badge tone-${assessmentTone(ratio.assessment)}`}>{ratio.assessment}</span></td>
                      <td className="small-muted">{ratio.explanation}</td>
                      <td>{ratio.recommended_action}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <SectionHeader title="Recommended actions" subtitle="Priority-wise, with tax and exit-charge considerations. No trades are executed." action={<ArrowUpRight size={18} />} />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Priority</th><th>Timeframe</th><th>Action</th><th>Existing investment</th><th>Current</th><th>Recommended</th><th>Reason</th><th>Tax impact</th><th>Exit charges</th></tr>
                </thead>
                <tbody>
                  {health.recommendations.map((rec, index) => (
                    <tr key={`${rec.action}-${rec.existing_investment}-${index}`}>
                      <td><span className={`badge tone-${priorityTone(rec.priority)}`}>{rec.priority}</span></td>
                      <td>{rec.timeframe}</td>
                      <td><strong>{rec.action}</strong></td>
                      <td>{rec.existing_investment}</td>
                      <td>{rec.current_allocation}</td>
                      <td>{rec.recommended_allocation}</td>
                      <td className="small-muted">{rec.reason}</td>
                      <td className="small-muted">{rec.tax_impact}</td>
                      <td className="small-muted">{rec.exit_charges}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="grid-2">
            <div className="panel">
              <SectionHeader title="Retirement readiness" subtitle="Base scenario from the Retirement Planning module." action={<Link className="button ghost small" to="/retirement">Open calculator</Link>} />
              {health.retirement.base_case ? (
                <>
                  <MetricGrid>
                    <MetricTile label="Required corpus" value={formatCurrency(health.retirement.base_case.required_corpus)} tone="amber" />
                    <MetricTile label="Projected corpus" value={formatCurrency(health.retirement.base_case.projected_corpus)} tone="green" />
                    <MetricTile label="Corpus gap" value={formatCurrency(health.retirement.base_case.corpus_gap)} tone={health.retirement.base_case.corpus_gap > 0 ? "red" : "green"} />
                    <MetricTile label="Monthly investment required" value={formatCurrency(health.retirement.base_case.monthly_investment_required)} />
                    <MetricTile label="Guaranteed monthly pension" value={formatCurrency(health.retirement.guaranteed_monthly_pension)} tone="green" />
                    <MetricTile label="Variable/estimated pension" value={formatCurrency(health.retirement.variable_monthly_pension)} tone="amber" />
                  </MetricGrid>
                  <p className="small-muted">
                    Corpus depletion age: {health.retirement.base_case.corpus_depletion_age ?? "not depleted within the plan horizon"}.
                    Projected returns are estimates, not guarantees.
                  </p>
                </>
              ) : (
                <EmptyState title="Retirement profile not complete" detail="Open the calculator to enter age, expenses and assumptions." />
              )}
            </div>
            <div className="panel">
              <SectionHeader title="Age-based planning guidance" subtitle={health.age_guidance.stage} action={<Brain size={18} />} />
              <ul className="tight-list">{health.age_guidance.actions.map((action) => <li key={action}>{action}</li>)}</ul>
              <h3>5-year and 10-year wealth projection</h3>
              <MetricGrid>
                <MetricTile label="5-year financial wealth" value={formatCurrency(health.projections.five_year)} />
                <MetricTile label="10-year financial wealth" value={formatCurrency(health.projections.ten_year)} />
                <MetricTile label="Return assumption" value={`${health.projections.expected_return_pct.toFixed(1)}%`} />
                <MetricTile label="Monthly investment assumed" value={formatCurrency(health.projections.monthly_investment)} />
              </MetricGrid>
              <p className="tiny">{health.projections.assumptions}</p>
            </div>
          </section>

          <section className="panel">
            <SectionHeader title="Net-worth history" subtitle="Snapshots you save appear here." />
            {snapshotData.length >= 2 ? (
              <div style={{ width: "100%", height: 240 }}>
                <ResponsiveContainer>
                  <LineChart data={snapshotData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="date" stroke="#8ba4bc" />
                    <YAxis stroke="#8ba4bc" tickFormatter={(value) => `${Math.round(Number(value) / 100000)}L`} />
                    <Tooltip formatter={(value) => formatCurrency(Number(value))} />
                    <Line type="monotone" dataKey="netWorth" name="Net worth" stroke="#4fd1c5" strokeWidth={2} dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : null}
            <div className="table-wrap">
              <table>
                <thead><tr><th>Saved at</th><th className="right">Net worth</th><th className="right">Assets</th><th className="right">Liabilities</th><th className="right">Investments</th></tr></thead>
                <tbody>
                  {snapshots.slice(0, 8).map((snapshot) => (
                    <tr key={snapshot.id}>
                      <td>{formatDateTime(snapshot.created_at)}</td>
                      <td className="right">{formatCurrency(snapshot.net_worth)}</td>
                      <td className="right">{formatCurrency(snapshot.total_assets)}</td>
                      <td className="right">{formatCurrency(snapshot.total_liabilities)}</td>
                      <td className="right">{formatCurrency(snapshot.total_investments)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!snapshots.length ? <EmptyState title="No snapshots yet" detail="Use “Save snapshot” to track net worth over time." /> : null}
            </div>
          </section>

          <section className="panel">
            <SectionHeader
              title="Properties & real estate"
              subtitle="Net worth uses your attributable share (current value × ownership %). Property values are estimates based on your last valuation."
              action={<Link className="button ghost small" to="/properties">Open properties</Link>}
            />
            {health.properties?.count ? (
              <>
                <MetricGrid>
                  <MetricTile label="Properties recorded" value={health.properties.count} />
                  <MetricTile label="Total property value" value={formatCurrency(health.properties.totals.total_current_value)} />
                  <MetricTile label="Attributable value in net worth" value={formatCurrency(health.properties.totals.attributable_current_value)} tone="blue" />
                  <MetricTile label="Attributable net equity" value={formatCurrency(health.properties.totals.attributable_net_equity)} />
                  <MetricTile label="Monthly rent" value={formatCurrency(health.properties.totals.monthly_rent)} />
                  <MetricTile label="Net annual rental income" value={formatCurrency(health.properties.totals.net_annual_rental_income)} />
                </MetricGrid>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Property</th><th>Type</th><th className="right">Ownership</th><th className="right">Current value</th><th className="right">Attributable</th><th>Occupancy</th><th className="right">Monthly rent</th></tr></thead>
                    <tbody>
                      {health.properties.properties.map((item) => (
                        <tr key={item.id}>
                          <td><strong>{item.name}</strong><small className="cell-sub">{item.location || "Location not set"}</small></td>
                          <td>{item.property_type_label}</td>
                          <td className="right">{item.ownership_pct.toFixed(1)}%</td>
                          <td className="right">{formatCurrency(item.current_value)}</td>
                          <td className="right">{formatCurrency(item.attributable_value)}</td>
                          <td>{item.occupancy_label}</td>
                          <td className="right">{formatCurrency(item.monthly_rent)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <EmptyState title="No properties recorded" detail="Add your home, land or commercial property in the Properties module to include real estate in net worth." />
            )}
          </section>

          {health.insurance ? (
            <section className="panel">
              <SectionHeader
                title="Insurance policies & investments"
                subtitle="Health/term cover is protection only and excluded from net worth. Insurance investment policies (ULIP, endowment, money-back, annuity) include their current value in net worth."
                action={<Link className="button ghost small" to="/assets">Manage in Other Assets</Link>}
              />
              <MetricGrid>
                <MetricTile label="Policies recorded" value={health.insurance.count} />
                <MetricTile label="Health cover (medical only)" value={formatCurrency(health.insurance.totals.total_health_sum_insured ?? health.insurance.totals.total_sum_insured)} tone="green" />
                <MetricTile label="Life insurance cover" value={formatCurrency(health.insurance.totals.total_life_sum_insured ?? 0)} tone="blue" />
                <MetricTile label="Annual premium" value={formatCurrency(health.insurance.totals.total_annual_premium)} />
                <MetricTile label="Insurance investment value" value={formatCurrency(health.insurance.totals.total_current_value ?? 0)} tone="blue" />
                <MetricTile label={`Life policies at ${health.insurance.totals.life_insurance_assumed_return_pct ?? 7}% assumed`} value={formatCurrency(health.insurance.totals.total_illustrative_maturity_value ?? 0)} />
              </MetricGrid>
              {health.insurance.policies.length ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr><th>Policy / plan</th><th>Provider</th><th>Insured members</th><th className="right">Sum insured</th><th className="right">Investment value</th><th className="right">Premium</th><th>Renewal / maturity</th><th>Notes</th></tr>
                    </thead>
                    <tbody>
                      {health.insurance.policies.map((policy) => (
                        <tr key={policy.id}>
                          <td><strong>{policy.name}</strong><small className="cell-sub">{policy.policy_type_label || policy.policy_type}</small></td>
                          <td>{policy.provider || "—"}</td>
                          <td>{policy.insured_members?.length ? policy.insured_members.join(", ") : "—"}</td>
                          <td className="right">{formatCurrency(policy.insured_amount)}</td>
                          <td className="right">
                            {policy.is_investment_policy || policy.current_value || policy.invested_amount ? (
                              <>
                                {formatCurrency(policy.current_value)}
                                <small className="cell-sub">invested {formatCurrency(policy.invested_amount)}</small>
                                {policy.illustrative_maturity_value ? <small className="cell-sub">at {policy.assumed_return_pct ?? 7}%: {formatCurrency(policy.illustrative_maturity_value)}</small> : null}
                              </>
                            ) : (
                              <span className="badge tone-slate">Protection only · no return</span>
                            )}
                          </td>
                          <td className="right">{formatCurrency(policy.annual_premium ?? policy.premium_amount)}<small className="cell-sub">paid {formatCurrency(policy.premium_amount)} {policy.premium_frequency}</small></td>
                          <td>
                            {formatDate(policy.renewal_date)}
                            {policy.renewal_due_soon ? <span className="badge tone-amber">Due</span> : null}
                            {policy.maturity_date ? <small className="cell-sub">Maturity {formatDate(policy.maturity_date)}</small> : null}
                          </td>
                          <td className="small-muted">{policy.notes || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <EmptyState title="No insurance policies recorded" detail="Record provider, sum insured and premium in Other Assets → Health insurance." />
              )}
            </section>
          ) : null}

          <section className="panel">
            <SectionHeader title="AI financial-planning commentary" subtitle="Uses the existing LLM integration when configured; deterministic summary otherwise. Calculations stay in Python." action={<button className="button small" onClick={generateAI} disabled={aiBusy}>{aiBusy ? "Generating…" : "Generate commentary"}</button>} />
            {aiPlan ? (
              <>
                <p className="small-muted">Provider: {aiPlan.provider} · {aiPlan.used_llm ? "LLM wording" : "Deterministic summary"}</p>
                <div className="markdown-body"><ReactMarkdown>{aiPlan.commentary}</ReactMarkdown></div>
                <p className="tiny">{aiPlan.disclaimer}</p>
              </>
            ) : (
              <p className="small-muted">Generate a plain-language explanation of your position, ratios, risks and priorities. It never invents numbers and does not execute trades.</p>
            )}
          </section>

          <section className="panel">
            <SectionHeader title="Continue the review" subtitle="Drill into the underlying modules." />
            <div className="wealth-cta-grid">
              <Link className="wealth-link-card" to="/mutual-funds"><strong>Mutual Fund Portfolio & Analysis</strong><span>{health.mutual_funds.count} funds · {formatCurrency(health.mutual_funds.summary.current_value)}</span></Link>
              <Link className="wealth-link-card" to="/broker-import"><strong>Import Broker Statements</strong><span>ICICI Direct, Zerodha and other brokers · review before commit</span></Link>
              <Link className="wealth-link-card" to="/broker-portfolio"><strong>Consolidated Portfolio</strong><span>Broker-wise and scheme-wise stock / MF views</span></Link>
              <Link className="wealth-link-card" to="/properties"><strong>Properties & Real Estate</strong><span>{health.properties.count} properties · {formatCurrency(health.properties.totals.attributable_current_value)} attributable</span></Link>
              <Link className="wealth-link-card" to="/assets"><strong>Other Investments & Assets</strong><span>{health.assets.count} assets{health.ulip?.summary.policy_count ? `, ${health.ulip.summary.policy_count} ULIP policies` : ""} - {formatCurrency(health.assets.totals.total_current_value + (health.insurance?.totals.total_current_value ?? 0) + (health.ulip?.summary.total_current_value ?? 0))} (incl. ULIP & insurance investments)</span></Link>
              <Link className="wealth-link-card" to="/loans"><strong>Loans & Financial Liabilities</strong><span>{health.loans.count} loans · {formatCurrency(health.loans.summary.total_outstanding)} outstanding</span></Link>
              <Link className="wealth-link-card" to="/retirement"><strong>Retirement Planning & Pension</strong><span>{health.pensions.length} pension schemes recorded</span></Link>
              <Link className="wealth-link-card" to="/dashboard"><strong>Equity Portfolio</strong><span>{formatNumber(Number(health.equity.summary.holdings_count || 0), 0)} holdings · {formatCurrency(Number(health.equity.summary.total_market_value || 0))} · add holdings on Equity Portfolio</span></Link>
              <Link className="wealth-link-card" to="/long-term"><strong>Top 30 Long-Term Stocks</strong><span>Large / Mid / Small-cap fundamental screen</span></Link>
            </div>
          </section>

          <section className="panel">
            <SectionHeader title="Data sources, assumptions and limitations" subtitle="What this assessment uses and what it does not." />
            <ul className="tight-list">{health.notes.map((note) => <li key={note}>{note}</li>)}</ul>
            <p className="small-muted">Reference assumptions: {Object.entries(health.data_sources.reference_rates || {}).map(([key, value]) => `${key.replace(/_/g, " ")} ${value}`).join(" · ")}</p>
            <p className="tiny">{health.disclaimer}</p>
          </section>
        </>
      )}

      {riskOpen ? (
        <div className="modal-backdrop" onClick={() => setRiskOpen(false)}>
          <div
            className="modal"
            style={{ maxWidth: 920, width: "94vw", maxHeight: "88vh", overflowY: "auto" }}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="modal-head">
              <div>
                <span className="eyebrow">Risk profile</span>
                <h3>Update risk profile</h3>
                <p>Update your financial profile and questionnaire answers. The classification and financial health dashboard will be recalculated.</p>
              </div>
              <button className="icon-button" onClick={() => setRiskOpen(false)} aria-label="Close">
                <X size={18} />
              </button>
            </div>
            {riskError ? <div className="alert alert-error">{riskError}</div> : null}
            {riskLoading ? (
              <Loading label="Loading your risk profile…" />
            ) : (
              <form className="form-stack" onSubmit={saveRiskProfile}>
                <div className="form-grid">
                  <label>
                    <span>Age</span>
                    <input type="number" min="18" max="100" value={riskForm.age} onChange={(event) => updateRiskForm("age", event.target.value)} required />
                  </label>
                  <label>
                    <span>Annual income (INR)</span>
                    <input type="number" min="0" step="1000" value={riskForm.annual_income} onChange={(event) => updateRiskForm("annual_income", event.target.value)} required />
                  </label>
                  <label>
                    <span>Investable surplus / year (INR)</span>
                    <input type="number" min="0" step="1000" value={riskForm.investable_surplus} onChange={(event) => updateRiskForm("investable_surplus", event.target.value)} required />
                  </label>
                  <label>
                    <span>Investment horizon (years)</span>
                    <input type="number" min="0" max="60" step="0.5" value={riskForm.horizon_years} onChange={(event) => updateRiskForm("horizon_years", event.target.value)} required />
                  </label>
                  <label>
                    <span>Emergency fund (months of expenses)</span>
                    <input type="number" min="0" max="60" step="0.5" value={riskForm.emergency_fund_months} onChange={(event) => updateRiskForm("emergency_fund_months", event.target.value)} required />
                  </label>
                  <label>
                    <span>Financial obligations</span>
                    <select value={riskForm.obligations} onChange={(event) => updateRiskForm("obligations", event.target.value)}>
                      <option value="none">None</option>
                      <option value="low">Low</option>
                      <option value="moderate">Moderate</option>
                      <option value="high">High</option>
                      <option value="very_high">Very high</option>
                    </select>
                  </label>
                  <label>
                    <span>Liabilities (INR)</span>
                    <input type="number" min="0" value={riskForm.liabilities} onChange={(event) => updateRiskForm("liabilities", event.target.value)} />
                  </label>
                  <label>
                    <span>Investment experience</span>
                    <select value={riskForm.experience} onChange={(event) => updateRiskForm("experience", event.target.value)}>
                      <option value="none">None</option>
                      <option value="beginner">Beginner</option>
                      <option value="intermediate">Intermediate</option>
                      <option value="advanced">Advanced</option>
                    </select>
                  </label>
                  <label>
                    <span>Liquidity requirement</span>
                    <select value={riskForm.liquidity_need} onChange={(event) => updateRiskForm("liquidity_need", event.target.value)}>
                      <option value="low">Low</option>
                      <option value="medium">Medium</option>
                      <option value="high">High</option>
                    </select>
                  </label>
                  <label>
                    <span>Existing investments (INR)</span>
                    <input type="number" min="0" value={riskForm.existing_investments} onChange={(event) => updateRiskForm("existing_investments", event.target.value)} />
                  </label>
                  <label className="span-2">
                    <span>Goals (comma separated)</span>
                    <input value={riskForm.goals} onChange={(event) => updateRiskForm("goals", event.target.value)} />
                  </label>
                </div>
                <SectionHeader
                  title="Risk tolerance questionnaire"
                  subtitle={`${Object.keys(riskAnswers).length}/${riskQuestionnaire.length} answered. At least four are required for a classification.`}
                />
                <div className="question-list">
                  {riskQuestionnaire.map((question, index) => (
                    <div className="question" key={question.id}>
                      <div className="question-head">
                        <span>{String(index + 1).padStart(2, "0")}</span>
                        <p>{question.prompt}</p>
                        {riskAnswers[question.id] !== undefined ? <span className="badge tone-green">Answered</span> : null}
                      </div>
                      <div className="option-grid">
                        {question.options.map((option) => (
                          <button
                            type="button"
                            key={option.label}
                            className={`option-button ${riskAnswers[question.id] === option.score ? "selected" : ""}`}
                            onClick={() => setRiskAnswers((current) => ({ ...current, [question.id]: option.score }))}
                          >
                            <span>{option.label}</span>
                            <small>{option.score}/4</small>
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
                <div className="form-actions">
                  <button type="button" className="button ghost" onClick={() => setRiskOpen(false)}>Cancel</button>
                  <button type="submit" className="button primary" disabled={riskBusy}>
                    <Save size={16} /> {riskBusy ? "Saving…" : "Save & recalculate"}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
