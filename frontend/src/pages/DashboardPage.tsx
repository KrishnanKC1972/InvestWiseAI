import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  Banknote,
  BellRing,
  CircleAlert,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Wallet,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ApiError,
  formatCurrency,
  formatDateTime,
  formatPercent,
  http,
  metricLabel,
} from "../api";
import {
  DataBadge,
  EmptyState,
  ErrorBanner,
  Loading,
  Notice,
  RecommendationPill,
  RiskPill,
  SectionHeader,
  SentimentPill,
  SeverityPill,
  Stat,
} from "../components/ui";
import type { Dashboard, DashboardHolding } from "../types";

const SECTOR_COLORS = ["#4fd1c5", "#60a5fa", "#fbbf24", "#a78bfa", "#f472b6", "#34d399", "#fb923c"];

export default function DashboardPage() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stockFilter, setStockFilter] = useState("");
  const [sectorFilter, setSectorFilter] = useState("all");
  const [riskFilter, setRiskFilter] = useState("all");
  const [recFilter, setRecFilter] = useState("all");
  const [periodFilter, setPeriodFilter] = useState("all");

  async function load(isRefresh = false) {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      setData(await http.get<Dashboard>("/api/dashboard"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your dashboard.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const sectors = useMemo(
    () => Array.from(new Set((data?.holdings || []).map((h) => h.sector))).sort(),
    [data],
  );

  const periods = useMemo(
    () =>
      Array.from(
        new Set((data?.financial_indicators || []).map((item) => item.period).filter(Boolean)),
      ) as string[],
    [data],
  );

  const filteredIndicators = useMemo(
    () =>
      (data?.financial_indicators || []).filter(
        (item) => periodFilter === "all" || item.period === periodFilter,
      ),
    [data, periodFilter],
  );

  const filteredHoldings = useMemo(() => {
    if (!data) return [];
    return data.holdings.filter((holding) => {
      if (stockFilter && !holding.symbol.toLowerCase().includes(stockFilter.toLowerCase())) return false;
      if (sectorFilter !== "all" && holding.sector !== sectorFilter) return false;
      if (riskFilter !== "all" && holding.risk_classification !== riskFilter) return false;
      if (recFilter !== "all" && holding.recommendation !== recFilter) return false;
      return true;
    });
  }, [data, stockFilter, sectorFilter, riskFilter, recFilter]);

  if (loading) return <Loading label="Building your portfolio intelligence…" />;
  if (error) return <ErrorBanner message={error} />;
  if (!data) return null;

  const { kpis, investor } = data;
  const positive = (kpis.unrealized_pnl || 0) >= 0;
  const sectorData = data.allocation.by_sector.map((s) => ({
    name: s.sector || "Unclassified",
    value: s.weight_pct || 0,
  }));
  const riskOrder = ["Low", "Medium", "High", "Critical", "Unknown"];
  const riskData = Object.entries(data.risk_distribution)
    .map(([name, value]) => ({ name, value }))
    .sort((a, b) => riskOrder.indexOf(a.name) - riskOrder.indexOf(b.name));

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Investor cockpit</span>
          <h2>Good to see you, {investor.name?.split(" ")[0] || "investor"}.</h2>
          <p>
            Your portfolio is assessed against evidence — not price noise. Data refreshed{" "}
            {formatDateTime(data.as_of)}.
          </p>
          <div className="hero-badges">
            {investor.risk_category ? (
              <span className="badge tone-blue">Risk profile: {investor.risk_category}</span>
            ) : (
              <Link className="badge tone-amber" to="/profile">Complete risk profile</Link>
            )}
            <span className="badge tone-slate">Tolerance {investor.tolerance_score ?? "—"} / Capacity {investor.capacity_score ?? "—"}</span>
            {data.data_status.simulated_count ? (
              <span className="badge tone-amber">{data.data_status.simulated_count} simulated prices</span>
            ) : null}
            {data.data_status.stale_count ? (
              <span className="badge tone-red">{data.data_status.stale_count} stale prices</span>
            ) : null}
          </div>
        </div>
        <button className="button secondary" onClick={() => load(true)} disabled={refreshing}>
          <RefreshCw size={16} className={refreshing ? "spin" : ""} />
          {refreshing ? "Refreshing…" : "Refresh data"}
        </button>
      </section>

      {data.data_status.coverage?.warnings?.length ? (
        <section className="panel">
          <SectionHeader
            title="Data coverage warning"
            subtitle="Research labels are withheld when verified data is missing."
            action={<CircleAlert size={18} />}
          />
          <ul className="tight-list">
            {data.data_status.coverage.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
          <small>
            Providers — market: {data.data_status.coverage.provider_modes.market} · fundamentals:{" "}
            {data.data_status.coverage.provider_modes.fundamentals} · news:{" "}
            {data.data_status.coverage.provider_modes.news}
          </small>
        </section>
      ) : null}

      <Link className="panel lt-cta-banner" to="/long-term">
        <div>
          <span className="eyebrow">New · Long-term fundamental research</span>
          <h2>Top 30 Fundamentally Strong Stocks for Long-Term Investment</h2>
          <p>
            10 Large-Cap, 10 Mid-Cap and 10 Small-Cap businesses screened for durable growth,
            ROE/ROCE, low leverage, cash flow and reasonable valuation over a 5-10 year horizon.
            Tabs, filters, sorting, comparison and a transparent refresh are included.
          </p>
          <div className="badge-row">
            <span className="badge tone-green">Large-Cap</span>
            <span className="badge tone-blue">Mid-Cap</span>
            <span className="badge tone-purple">Small-Cap</span>
            <span className="badge tone-amber">Research, not advice</span>
          </div>
        </div>
        <span className="button secondary">
          Open long-term screen <ArrowUpRight size={16} />
        </span>
      </Link>

      <section className="panel">
        <SectionHeader
          title="Personal Financial Planning & Wealth Management"
          subtitle="Consolidate mutual funds, deposits, provident funds, ULIPs, property and loans with your equity portfolio."
        />
        <div className="wealth-cta-grid">
          <Link className="wealth-link-card" to="/wealth">
            <strong>My Financial Health Dashboard</strong>
            <span>Net worth, asset allocation, 10 health ratios, recommendations, PDF/Excel reports</span>
          </Link>
          <Link className="wealth-link-card" to="/broker-import">
            <strong>Import Broker Statements</strong>
            <span>ICICI Direct, Zerodha, Groww, Angel One, Upstox, HDFC Securities — preview, reconcile and commit</span>
          </Link>
          <Link className="wealth-link-card" to="/broker-portfolio">
            <strong>Consolidated Portfolio</strong>
            <span>Broker-wise holdings and scheme-wise consolidation across platforms</span>
          </Link>
          <Link className="wealth-link-card" to="/mutual-funds">
            <strong>Mutual Fund Portfolio & Analysis</strong>
            <span>Upload CSV/Excel/PDF, review rows, XIRR, risk metrics, overlap and actions</span>
          </Link>
          <Link className="wealth-link-card" to="/properties">
            <strong>Properties & Real Estate</strong>
            <span>Multiple residential, commercial and agricultural properties with valuation history</span>
          </Link>
          <Link className="wealth-link-card" to="/assets">
            <strong>Other Investments & Assets</strong>
            <span>FDs, bank savings, EPF/PPF/VPF, ULIPs and other financial assets</span>
          </Link>
          <Link className="wealth-link-card" to="/loans">
            <strong>Loans & Financial Liabilities</strong>
            <span>Amortisation, EMI-to-income, debt ratios and prepayment priorities</span>
          </Link>
          <Link className="wealth-link-card" to="/retirement">
            <strong>Retirement Planning & Pension</strong>
            <span>Corpus projections, pension income, gap and monthly investment required</span>
          </Link>
        </div>
      </section>

      {!kpis.holdings_count ? (
        <div className="panel">
          <EmptyState
            title="Your portfolio is empty"
            detail="Add holdings manually or import a CSV to unlock portfolio intelligence."
          />
          <div className="center-actions">
            <Link className="button primary" to="/portfolio">Add your first holding</Link>
            <Link className="button secondary" to="/profile">Complete risk profile</Link>
          </div>
        </div>
      ) : null}

      <section className="stat-grid">
        <Stat
          label="Portfolio value"
          value={formatCurrency(kpis.total_market_value)}
          sub={`${kpis.priced_count}/${kpis.holdings_count} holdings priced · ${kpis.coverage_pct}% coverage`}
          icon={<Wallet size={18} />}
        />
        <Stat
          label="Invested capital"
          value={formatCurrency(kpis.total_invested)}
          sub={`${formatCurrency(kpis.realized_pnl)} realised P/L`}
          icon={<Banknote size={18} />}
        />
        <Stat
          label="Unrealised P/L"
          value={formatCurrency(kpis.unrealized_pnl)}
          sub={formatPercent(kpis.unrealized_pnl_pct)}
          tone={positive ? "positive" : "negative"}
          icon={positive ? <TrendingUp size={18} /> : <TrendingDown size={18} />}
        />
        <Stat
          label="Review required"
          value={String(kpis.review_required_count)}
          sub={`${kpis.high_risk_count} high-risk · ${kpis.negative_news_count} negative headlines`}
          tone={kpis.review_required_count ? "warn" : "default"}
          icon={<CircleAlert size={18} />}
        />
        <Stat
          label="Buy candidates"
          value={String(kpis.buy_candidate_count)}
          sub={`${kpis.hold_count} hold assessments`}
          icon={<Sparkles size={18} />}
        />
        <Stat
          label="Concentration"
          value={data.concentration.level}
          sub={`HHI ${data.concentration.hhi ?? "—"} · top ${data.concentration.top_holding_pct ?? "—"}%`}
          tone={data.concentration.level === "High" ? "warn" : "default"}
          icon={<ShieldAlert size={18} />}
        />
      </section>

      <section className="index-strip">
        {data.market_indices.map((index) => (
          <div className="index-chip" key={index.symbol}>
            <div>
              <span>{index.name}</span>
              <small>{index.data_type === "simulated" ? "Simulated" : "Delayed"}</small>
            </div>
            <strong>{index.price !== null ? index.price.toLocaleString("en-IN") : "—"}</strong>
            <span className={(index.change_pct || 0) >= 0 ? "up" : "down"}>
              {formatPercent(index.change_pct)}
            </span>
          </div>
        ))}
      </section>

      <section className="grid-2">
        <div className="panel">
          <SectionHeader
            title="Sector allocation"
            subtitle={data.allocation.note}
            action={<span className="badge tone-slate">Market value weights</span>}
          />
          {sectorData.length ? (
            <div className="chart-row">
              <div className="chart-box">
                <ResponsiveContainer width="100%" height={250}>
                  <PieChart>
                    <Pie
                      data={sectorData}
                      dataKey="value"
                      nameKey="name"
                      innerRadius={62}
                      outerRadius={95}
                      paddingAngle={3}
                      stroke="none"
                    >
                      {sectorData.map((entry, index) => (
                        <Cell key={entry.name} fill={SECTOR_COLORS[index % SECTOR_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip
                      formatter={(value) => [`${Number(value).toFixed(1)}%`, "Weight"]}
                      contentStyle={{ background: "#0b1a2c", border: "1px solid #223a55", borderRadius: 12 }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="legend-list">
                {data.allocation.by_sector.map((sector, index) => (
                  <div key={sector.sector} className="legend-item">
                    <span
                      className="legend-dot"
                      style={{ background: SECTOR_COLORS[index % SECTOR_COLORS.length] }}
                    />
                    <span>{sector.sector}</span>
                    <strong>{formatPercent(sector.weight_pct, 1)}</strong>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <EmptyState title="No priced holdings" detail="Sector weights need at least one available quote." />
          )}
        </div>

        <div className="panel">
          <SectionHeader
            title="Risk distribution"
            subtitle="Threshold-based stock risk across current holdings."
            action={<RiskPill value={data.concentration.level === "High" ? "High" : "Moderate"} />}
          />
          {riskData.length ? (
            <div className="chart-box">
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={riskData} layout="vertical" margin={{ left: 12, right: 24 }}>
                  <CartesianGrid stroke="#1d3249" horizontal={false} strokeDasharray="4 4" />
                  <XAxis type="number" allowDecimals={false} stroke="#68819b" />
                  <YAxis type="category" dataKey="name" stroke="#a9bdd2" width={78} />
                  <Tooltip
                    contentStyle={{ background: "#0b1a2c", border: "1px solid #223a55", borderRadius: 12 }}
                  />
                  <Bar dataKey="value" radius={[0, 8, 8, 0]}>
                    {riskData.map((entry) => (
                      <Cell
                        key={entry.name}
                        fill={
                          entry.name === "Critical" || entry.name === "High"
                            ? "#f87171"
                            : entry.name === "Medium"
                              ? "#fbbf24"
                              : "#4fd1c5"
                        }
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : null}
          {data.concentration.warnings.length ? (
            <Notice tone="warn">
              <strong>Concentration notes</strong>
              <ul className="tight-list">
                {data.concentration.warnings.map((warning) => <li key={warning}>{warning}</li>)}
              </ul>
            </Notice>
          ) : null}
        </div>
      </section>

      <section className="panel">
        <SectionHeader
          title="Holdings under review"
          subtitle="Prioritised by risk score, research label, negative news and concentration."
          action={<span className="badge tone-amber">{data.review_required.length} flagged</span>}
        />
        {data.review_required.length ? (
          <div className="review-grid">
            {data.review_required.slice(0, 6).map((holding) => (
              <ReviewCard key={holding.symbol} holding={holding} />
            ))}
          </div>
        ) : (
          <EmptyState title="Nothing urgent" detail="No holding crossed the review thresholds." />
        )}
      </section>

      <section className="panel">
        <SectionHeader
          title="Holdings"
          subtitle="Filter by stock, sector, risk or research classification."
        />
        <div className="filter-bar">
          <input
            placeholder="Search symbol"
            value={stockFilter}
            onChange={(event) => setStockFilter(event.target.value)}
          />
          <select value={sectorFilter} onChange={(event) => setSectorFilter(event.target.value)}>
            <option value="all">All sectors</option>
            {sectors.map((sector) => <option key={sector} value={sector}>{sector}</option>)}
          </select>
          <select value={riskFilter} onChange={(event) => setRiskFilter(event.target.value)}>
            <option value="all">All risk levels</option>
            {["Low", "Medium", "High", "Critical", "Unknown"].map((risk) => (
              <option key={risk} value={risk}>{risk}</option>
            ))}
          </select>
          <select value={recFilter} onChange={(event) => setRecFilter(event.target.value)}>
            <option value="all">All research labels</option>
            {["Buy candidate", "Hold", "Review", "Avoid / watchlist"].map((label) => (
              <option key={label} value={label}>{label}</option>
            ))}
          </select>
          <span className="filter-count">{filteredHoldings.length} shown</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Stock</th>
                <th>Sector</th>
                <th className="right">Weight</th>
                <th className="right">Value</th>
                <th className="right">P/L</th>
                <th>Risk</th>
                <th>Research</th>
                <th>Data</th>
              </tr>
            </thead>
            <tbody>
              {filteredHoldings.map((holding) => (
                <tr key={holding.symbol}>
                  <td>
                    <Link className="stock-link" to={`/stock/${holding.symbol}?exchange=${holding.exchange}`}>
                      {holding.symbol}
                      <ArrowUpRight size={13} />
                    </Link>
                    <small className="cell-sub">{holding.period || "Period unavailable"}</small>
                  </td>
                  <td>{holding.sector}</td>
                  <td className="right">{formatPercent(holding.weight_pct, 1)}</td>
                  <td className="right">{formatCurrency(holding.market_value)}</td>
                  <td className={`right ${(holding.unrealized_pnl_pct || 0) >= 0 ? "positive" : "negative"}`}>
                    {formatPercent(holding.unrealized_pnl_pct)}
                  </td>
                  <td><RiskPill value={holding.risk_classification} /></td>
                  <td title={holding.summary || undefined}><RecommendationPill value={holding.recommendation} /></td>
                  <td>
                    <DataBadge dataType={holding.quote_data_type} />
                    <small className="cell-sub">{holding.fundamentals_data_type}</small>
                    {holding.data_quality?.status === "insufficient" ? (
                      <span
                        className="badge tone-red"
                        title={(holding.data_quality.issues || []).join(" ")}
                      >
                        Insufficient data
                      </span>
                    ) : null}
                    {holding.symbol_status && holding.symbol_status !== "ok" ? (
                      <span className="badge tone-amber" title={`Successors: ${(holding.successors || []).join(", ") || "unknown"}`}>
                        {holding.symbol_status}
                      </span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!filteredHoldings.length ? <EmptyState title="No holdings match those filters" /> : null}
        </div>
      </section>

      <section className="grid-2">
        <div className="panel">
          <SectionHeader
            title="Buy candidates & holds"
            subtitle="Research classifications, not instructions. Confidence depends on data quality."
          />
          <div className="opinion-columns">
            <div>
              <h4><Sparkles size={15} /> Buy candidates</h4>
              {data.buy_candidates.length ? data.buy_candidates.map((holding) => (
                <CompactOpinion key={holding.symbol} holding={holding} />
              )) : <p className="muted">None pass the evidence and confidence thresholds.</p>}
            </div>
            <div>
              <h4><ShieldAlert size={15} /> Hold assessments</h4>
              {data.hold_assessments.length ? data.hold_assessments.map((holding) => (
                <CompactOpinion key={holding.symbol} holding={holding} />
              )) : <p className="muted">No hold classifications right now.</p>}
            </div>
          </div>
        </div>

        <div className="panel">
          <SectionHeader
            title="News requiring review"
            subtitle="Headlines are classified, deduplicated and not treated as verified facts."
            action={<span className="badge tone-red">{data.news.negative_count} negative</span>}
          />
          <div className="news-list">
            {data.news.items.slice(0, 6).map((item, index) => (
              <article className="news-item" key={`${item.symbol}-${index}`}>
                <div className="news-top">
                  <span className="badge tone-slate">{item.symbol}</span>
                  <SentimentPill value={item.sentiment} />
                  <SeverityPill value={item.severity} />
                  <small>{formatDateTime(item.published_at)}</small>
                </div>
                <strong>{item.title}</strong>
                <p>{item.impact}</p>
                <div className="news-meta">
                  <span>{item.source}</span>
                  {item.url ? (
                    <a href={item.url} target="_blank" rel="noreferrer">Open source <ArrowUpRight size={12} /></a>
                  ) : <span className="muted">Source link unavailable</span>}
                </div>
              </article>
            ))}
            {!data.news.items.length ? (
              <EmptyState title="No recent news returned" detail="No article has been invented to fill this space." />
            ) : null}
          </div>
        </div>
      </section>

      <section className="panel">
        <SectionHeader
          title="Financial indicators"
          subtitle="Figures retain their provider source and reporting period. Missing values stay blank."
          action={
            <select value={periodFilter} onChange={(event) => setPeriodFilter(event.target.value)}>
              <option value="all">All reporting periods</option>
              {periods.map((period) => (
                <option key={period} value={period}>{period}</option>
              ))}
            </select>
          }
        />
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Stock</th>
                <th>Period</th>
                {["revenue_growth", "roe", "roce", "ebitda_margin", "debt_to_equity", "pe"].map((key) => (
                  <th className="right" key={key}>{metricLabel(key)}</th>
                ))}
                <th>Data</th>
              </tr>
            </thead>
            <tbody>
              {filteredIndicators.map((indicator) => (
                <tr key={indicator.symbol}>
                  <td><Link className="stock-link" to={`/stock/${indicator.symbol}`}>{indicator.symbol}</Link></td>
                  <td>{indicator.period || "—"}</td>
                  {["revenue_growth", "roe", "roce", "ebitda_margin", "debt_to_equity", "pe"].map((key) => (
                    <td className="right" key={key}>
                      {indicator.values[key] === null || indicator.values[key] === undefined
                        ? "—"
                        : indicator.values[key]?.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                    </td>
                  ))}
                  <td><DataBadge dataType={indicator.data_type} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <SectionHeader
          title="Scheme comparison"
          subtitle={data.scheme_comparison.methodology}
          action={<Link className="button ghost small" to="/schemes">Open comparison</Link>}
        />
        <div className="scheme-grid">
          {data.scheme_comparison.schemes.map((scheme) => (
            <div className="scheme-card" key={scheme.id}>
              <div className="scheme-top">
                <div>
                  <strong>{scheme.name}</strong>
                  <span>{scheme.category}</span>
                </div>
                <span className={`badge ${scheme.suitability_label === "Strong fit" ? "tone-green" : scheme.suitability_label === "Consider" ? "tone-amber" : "tone-red"}`}>
                  {scheme.suitability_label}
                </span>
              </div>
              <p className="rate">{scheme.return_range}</p>
              <small>{scheme.return_type}</small>
              <div className="meter">
                <span style={{ width: `${scheme.suitability_score}%` }} />
              </div>
              <small>{scheme.suitability_score}/100 suitability · {scheme.liquidity}</small>
            </div>
          ))}
        </div>
      </section>

      <section className="panel">
        <SectionHeader title="Data freshness & source status" subtitle={data.data_status.quote_policy} />
        <div className="source-grid">
          {data.data_status.sources.map((source) => (
            <div className="source-item" key={source.name}>
              <div>
                <strong>{source.name}</strong>
                <span className={`pill tone-${source.status === "ok" ? "green" : source.status === "degraded" ? "red" : "amber"}`}>
                  {source.status}
                </span>
              </div>
              <p>{source.detail}</p>
            </div>
          ))}
        </div>
        <div className="freshness-row">
          <span>Checked {formatDateTime(data.data_status.checked_at)}</span>
          <span>{data.data_status.priced_count} priced</span>
          <span>{data.data_status.unavailable_count} unavailable</span>
          <span>{data.data_status.stale_count} stale</span>
          <span>{data.data_status.simulated_count} simulated</span>
          <DataBadge dataType="calculated" />
        </div>
      </section>

      <div className="disclaimer-box">
        <BellRing size={16} />
        <p>{data.disclaimer}</p>
      </div>
    </div>
  );
}

function ReviewCard({ holding }: { holding: DashboardHolding }) {
  return (
    <article className="review-card">
      <div className="review-head">
        <Link className="stock-link" to={`/stock/${holding.symbol}?exchange=${holding.exchange}`}>
          {holding.symbol} <ArrowUpRight size={14} />
        </Link>
        <RiskPill value={holding.risk_classification} />
      </div>
      <RecommendationPill value={holding.recommendation} />
      <ul className="tight-list">
        {(holding.review_reasons || []).map((reason) => <li key={reason}>{reason}</li>)}
      </ul>
      <p>{holding.suitability}</p>
      <DataBadge dataType={holding.fundamentals_data_type} />
    </article>
  );
}

function CompactOpinion({ holding }: { holding: DashboardHolding }) {
  return (
    <Link className="compact-opinion" to={`/stock/${holding.symbol}?exchange=${holding.exchange}`}>
      <div>
        <strong>{holding.symbol}</strong>
        <RecommendationPill value={holding.recommendation} />
      </div>
      <p>{holding.rationale.slice(0, 2).join(" ")}</p>
      <small>Confidence: {holding.confidence} · Risk: {holding.risk_classification}</small>
    </Link>
  );
}
