import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowDownWideNarrow,
  ArrowRight,
  ArrowUpWideNarrow,
  RefreshCw,
  Scale,
  Sparkles,
  Target,
} from "lucide-react";
import {
  ApiError,
  formatCurrency,
  formatDateTime,
  formatNumber,
  getLongTermIndustryOutlook,
  getLongTermMutualFunds,
  getLongTermScreen,
  refreshLongTermIndustryOutlook,
  refreshLongTermMutualFunds,
  refreshLongTermScreen,
} from "../api";
import type {
  LongTermCategory,
  LongTermIndustryOutlook,
  LongTermMutualFundScreen,
  LongTermScreen,
  LongTermStock,
} from "../types";
import {
  EmptyState,
  ErrorBanner,
  Loading,
  Notice,
  RiskPill,
  SectionHeader,
} from "../components/ui";

type SortKey =
  | "score"
  | "roe"
  | "roce"
  | "pe"
  | "revenue_growth_3y"
  | "profit_growth_3y"
  | "market_cap_crore"
  | "valuation_gap_pct";

const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: "score", label: "Fundamental score" },
  { value: "roe", label: "ROE" },
  { value: "roce", label: "ROCE" },
  { value: "pe", label: "P/E" },
  { value: "revenue_growth_3y", label: "Revenue growth (3y)" },
  { value: "profit_growth_3y", label: "Profit growth (3y)" },
  { value: "market_cap_crore", label: "Market cap" },
  { value: "valuation_gap_pct", label: "Upside to fair value" },
];

const TAB_META: Record<LongTermCategory, { label: string; hint: string }> = {
  large: { label: "Large-Cap", hint: "Top 100 by full market cap (validate against AMFI)." },
  mid: { label: "Mid-Cap", hint: "Rank 101-250 by full market cap (validate against AMFI)." },
  small: { label: "Small-Cap", hint: "Rank 251+ above the configured small-cap floor." },
};

function formatMarketCap(crore: number | null): string {
  if (crore === null || Number.isNaN(crore)) return "—";
  if (crore >= 100000) return `₹${(crore / 100000).toFixed(2)} lakh cr`;
  if (crore >= 1000) return `₹${(crore / 1000).toFixed(1)}k cr`;
  return `₹${crore.toFixed(0)} cr`;
}

function pct(value: number | null, digits = 1): string {
  return value === null || Number.isNaN(value) ? "—" : `${value.toFixed(digits)}%`;
}

function growth(value: number | null, digits = 1): string {
  return value === null || Number.isNaN(value) ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(digits)}%`;
}

function capLabel(value: string | null): string {
  if (!value) return "—";
  const lower = value.toLowerCase();
  return lower === "large" ? "Large Cap" : lower === "mid" ? "Mid Cap" : lower === "small" ? "Small Cap" : value;
}

function outlookTone(value: string): string {
  if (value === "Positive") return "green";
  if (value === "Negative") return "red";
  return "amber";
}

function matchesMarketCap(crore: number | null, filter: string): boolean {
  if (filter === "all") return true;
  if (crore === null || Number.isNaN(crore)) return false;
  if (filter === "above_100k") return crore >= 100000;
  if (filter === "20k_100k") return crore >= 20000 && crore < 100000;
  if (filter === "2k_20k") return crore >= 2000 && crore < 20000;
  if (filter === "below_2k") return crore < 2000;
  return true;
}

function ViewPill({ value }: { value: string }) {
  const tone =
    value === "Strong Buy" ? "green" : value === "Buy" ? "blue" : value === "Hold" ? "amber" : "red";
  return <span className={`pill tone-${tone}`}>{value}</span>;
}

function highlightClass(stock: LongTermStock): string {
  if (stock.highlight === "undervalued") return "lt-row-undervalued";
  if (stock.highlight === "deteriorating") return "lt-row-deteriorating";
  if (stock.highlight === "governance") return "lt-row-governance";
  return "";
}

export default function LongTermPage() {
  const [data, setData] = useState<LongTermScreen | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mfData, setMfData] = useState<LongTermMutualFundScreen | null>(null);
  const [mfLoading, setMfLoading] = useState(true);
  const [mfRefreshing, setMfRefreshing] = useState(false);
  const [mfError, setMfError] = useState<string | null>(null);
  const [industryData, setIndustryData] = useState<LongTermIndustryOutlook | null>(null);
  const [industryLoading, setIndustryLoading] = useState(true);
  const [industryRefreshing, setIndustryRefreshing] = useState(false);
  const [industryError, setIndustryError] = useState<string | null>(null);
  const [expandedIndustry, setExpandedIndustry] = useState<string | null>(null);
  const [industryFilter, setIndustryFilter] = useState("all");
  const [industryCapFilter, setIndustryCapFilter] = useState("all");
  const [industryOutlookFilter, setIndustryOutlookFilter] = useState("all");
  const [industryMarketCapFilter, setIndustryMarketCapFilter] = useState("all");
  const [activeTab, setActiveTab] = useState<LongTermCategory>("large");
  const [sortKey, setSortKey] = useState<SortKey>("score");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [sector, setSector] = useState("all");
  const [view, setView] = useState("all");
  const [riskLevel, setRiskLevel] = useState("all");
  const [valuation, setValuation] = useState("all");
  const [minScore, setMinScore] = useState(0);
  const [onlyUndervalued, setOnlyUndervalued] = useState(false);
  const [compare, setCompare] = useState<string[]>([]);
  const [detailSymbol, setDetailSymbol] = useState<string | null>(null);

  async function load(force = false) {
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const result = force ? await refreshLongTermScreen() : await getLongTermScreen();
      setData(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the long-term screen.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }

  async function loadMutualFunds(force = false) {
    if (force) setMfRefreshing(true);
    else setMfLoading(true);
    setMfError(null);
    try {
      const result = force ? await refreshLongTermMutualFunds() : await getLongTermMutualFunds();
      setMfData(result);
    } catch (err) {
      setMfError(err instanceof ApiError ? err.message : "Could not load the mutual-fund screen.");
    } finally {
      setMfLoading(false);
      setMfRefreshing(false);
    }
  }

  async function loadIndustryOutlook(force = false) {
    if (force) setIndustryRefreshing(true);
    else setIndustryLoading(true);
    setIndustryError(null);
    try {
      const result = force ? await refreshLongTermIndustryOutlook() : await getLongTermIndustryOutlook();
      setIndustryData(result);
      setExpandedIndustry((current) => current ?? result.industries?.[0]?.id ?? null);
    } catch (err) {
      setIndustryError(err instanceof ApiError ? err.message : "Could not load the industry outlook.");
    } finally {
      setIndustryLoading(false);
      setIndustryRefreshing(false);
    }
  }

  useEffect(() => {
    void load();
    void loadMutualFunds();
    void loadIndustryOutlook();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activeList = data?.categories[activeTab] ?? [];
  const sectors = useMemo(
    () => Array.from(new Set(activeList.map((s) => s.sector).filter(Boolean))).sort(),
    [activeList],
  );

  const filtered = useMemo(() => {
    const items = activeList.filter((stock) => {
      if (sector !== "all" && stock.sector !== sector) return false;
      if (view !== "all" && stock.investment_view !== view) return false;
      if (riskLevel !== "all" && stock.risk_level !== riskLevel) return false;
      if (valuation !== "all" && stock.valuation_status !== valuation) return false;
      if ((stock.score ?? 0) < minScore) return false;
      if (onlyUndervalued && stock.valuation_status !== "Undervalued") return false;
      return true;
    });
    items.sort((a, b) => {
      const av = a[sortKey] as number | string | null;
      const bv = b[sortKey] as number | string | null;
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      if (typeof av === "number" && typeof bv === "number") {
        return sortDir === "asc" ? av - bv : bv - av;
      }
      return sortDir === "asc"
        ? String(av).localeCompare(String(bv))
        : String(bv).localeCompare(String(av));
    });
    return items;
  }, [activeList, sector, view, riskLevel, valuation, minScore, onlyUndervalued, sortKey, sortDir]);

  const detail = activeList.find((stock) => stock.symbol === detailSymbol) || null;
  const compareStocks = activeList.filter((stock) => compare.includes(stock.symbol));
  const visibleIndustries = (industryData?.industries || []).filter(
    (industry) => industryFilter === "all" || industry.id === industryFilter,
  );
  const industryCompanies = (industryId: string) => {
    const industry = industryData?.industries.find((item) => item.id === industryId);
    if (!industry) return [];
    return industry.companies.filter((company) => {
      if (industryCapFilter !== "all" && (company.cap_classification || "").toLowerCase() !== industryCapFilter) return false;
      if (industryOutlookFilter !== "all" && company.long_term_outlook !== industryOutlookFilter) return false;
      if (!matchesMarketCap(company.market_cap_crore, industryMarketCapFilter)) return false;
      return true;
    });
  };

  function changeTab(tab: LongTermCategory) {
    setActiveTab(tab);
    setSector("all");
    setCompare([]);
    setDetailSymbol(null);
  }

  function toggleCompare(symbol: string) {
    setCompare((current) => {
      if (current.includes(symbol)) return current.filter((item) => item !== symbol);
      if (current.length >= 4) return current;
      return [...current, symbol];
    });
  }

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Long-term fundamental screen</span>
          <h2>Top 30 Fundamentally Strong Stocks</h2>
          <p>
            10 Large-Cap · 10 Mid-Cap · 10 Small-Cap businesses screened for a 5-10 year horizon.
            The model prioritises durable growth, returns on capital, balance-sheet strength and
            reasonable valuation — not recent price returns.
          </p>
          <div className="hero-badges">
            <span className="badge tone-blue">Universe {data?.universe_size ?? "—"}</span>
            <span className="badge tone-green">Selected {data?.selected_total ?? "—"}</span>
            <span className="badge tone-slate">
              Generated {data ? formatDateTime(data.generated_at) : "—"}
            </span>
            <span className="badge tone-amber">Research, not advice</span>
          </div>
        </div>
        <button
          className="button secondary"
          onClick={() => { void load(true); void loadMutualFunds(true); void loadIndustryOutlook(true); }}
          disabled={refreshing || loading || mfRefreshing || mfLoading || industryRefreshing || industryLoading}
        >
          <RefreshCw size={16} className={(refreshing || mfRefreshing || industryRefreshing) ? "spin" : ""} />
          {(refreshing || mfRefreshing || industryRefreshing) ? "Refreshing…" : "Refresh recommendations"}
        </button>
      </section>

      <Notice tone="warn">
        <strong>This is a fundamental research shortlist, not personalised advice.</strong>{" "}
        Fair value and entry prices are transparent model outputs with stated assumptions, not price
        targets. Provider data may be delayed and incomplete. Verify every figure with the latest
        audited filing and consult a SEBI-registered adviser before investing.
      </Notice>

      {refreshing ? (
        <Notice tone="info">
          Re-scoring {data?.universe_size ?? "the"} symbols from the live provider. The first refresh
          can take 1-2 minutes; later loads use the cache.
        </Notice>
      ) : null}
      {data && !loading && data.universe_size === 0 ? (
        <Notice tone="warn">
          <strong>No universe symbols were loaded.</strong>{" "}
          {data.data_status.note || "Check the long-term universe file and refresh."}
        </Notice>
      ) : null}
      {data && !loading && data.data_status.timed_out ? (
        <Notice tone="warn">
          Partial screen returned within the {data.data_status.build_timeout_seconds ?? 60}s time budget
          ({data.data_status.screened_count ?? data.scored_count} of {data.universe_size} symbols processed).
          Press Refresh recommendations to continue; cached provider data will make the next pass faster.
        </Notice>
      ) : null}
      <ErrorBanner message={error} />
      {loading ? <Loading label="Scoring the fundamental universe…" /> : null}

      {data && !loading ? (
        <>
          <section className="panel">
            <SectionHeader
              title="Screening controls"
              subtitle="Tabs select the market-cap bucket; filters and sorting apply to the active list."
            />
            <div className="lt-tabs">
              {(Object.keys(TAB_META) as LongTermCategory[]).map((tab) => (
                <button
                  key={tab}
                  className={`lt-tab ${activeTab === tab ? "active" : ""}`}
                  onClick={() => changeTab(tab)}
                >
                  {TAB_META[tab].label}
                  <span>{data.counts[tab]}</span>
                </button>
              ))}
            </div>
            <p className="tiny">{TAB_META[activeTab].hint}</p>

            <div className="filter-bar lt-filter-bar">
              <select value={sector} onChange={(event) => setSector(event.target.value)}>
                <option value="all">All sectors</option>
                {sectors.map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
              <select value={view} onChange={(event) => setView(event.target.value)}>
                <option value="all">All views</option>
                {["Strong Buy", "Buy", "Hold"].map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
              <select value={riskLevel} onChange={(event) => setRiskLevel(event.target.value)}>
                <option value="all">All risk levels</option>
                {["Low", "Moderate", "High"].map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
              <select value={valuation} onChange={(event) => setValuation(event.target.value)}>
                <option value="all">All valuations</option>
                {["Undervalued", "Fair", "Overvalued", "Unavailable"].map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
              <label className="lt-inline-field">
                Min score
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={minScore}
                  onChange={(event) => setMinScore(Number(event.target.value) || 0)}
                />
              </label>
              <label className="lt-inline-field">
                <input
                  type="checkbox"
                  checked={onlyUndervalued}
                  onChange={(event) => setOnlyUndervalued(event.target.checked)}
                />
                Undervalued only
              </label>
              <select value={sortKey} onChange={(event) => setSortKey(event.target.value as SortKey)}>
                {SORT_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
              <button
                className="button ghost small"
                onClick={() => setSortDir(sortDir === "asc" ? "desc" : "asc")}
                title="Toggle sort direction"
              >
                {sortDir === "asc" ? <ArrowUpWideNarrow size={15} /> : <ArrowDownWideNarrow size={15} />}
                {sortDir === "asc" ? "Asc" : "Desc"}
              </button>
              <span className="filter-count">{filtered.length} shown</span>
            </div>

            <div className="lt-legend">
              <span className="badge tone-green">Green: undervalued Buy/Strong Buy</span>
              <span className="badge tone-amber">Amber: deteriorating fundamentals</span>
              <span className="badge tone-red">Red: governance/regulatory concern</span>
            </div>
            {data.selection_notes[activeTab] ? (
              <Notice tone="warn">{data.selection_notes[activeTab]}</Notice>
            ) : null}
          </section>

          <section className="panel">
            <SectionHeader
              title={`${TAB_META[activeTab].label} shortlist`}
              subtitle="Select up to four names to compare. Open Details for rationale, risks, scenarios and the accumulation plan."
            />
            <div className="table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>Compare</th>
                    <th>Stock</th>
                    <th>Market cap</th>
                    <th>Price</th>
                    <th>Rev 3y / 5y</th>
                    <th>Profit 3y / 5y</th>
                    <th>ROE</th>
                    <th>ROCE</th>
                    <th>D/E</th>
                    <th>EPS 3y</th>
                    <th>P/E</th>
                    <th>Promoter</th>
                    <th>Inst.</th>
                    <th>Fair value</th>
                    <th>Entry zone</th>
                    <th>View</th>
                    <th>Risk</th>
                    <th>Score</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((stock) => (
                    <tr key={stock.symbol} className={highlightClass(stock)}>
                      <td>
                        <input
                          type="checkbox"
                          checked={compare.includes(stock.symbol)}
                          onChange={() => toggleCompare(stock.symbol)}
                          aria-label={`Compare ${stock.symbol}`}
                        />
                      </td>
                      <td>
                        <Link className="stock-link" to={`/stock/${stock.symbol}?exchange=${stock.exchange}`}>
                          {stock.symbol}
                        </Link>
                        <small className="cell-sub">{stock.company_name}</small>
                        <small className="cell-sub">{stock.industry}</small>
                      </td>
                      <td>
                        {formatMarketCap(stock.market_cap_crore)}
                        <small className="cell-sub">{stock.category}</small>
                      </td>
                      <td>{formatCurrency(stock.price)}</td>
                      <td>{growth(stock.revenue_growth_3y)} / {growth(stock.revenue_growth_5y)}</td>
                      <td>{growth(stock.profit_growth_3y)} / {growth(stock.profit_growth_5y)}</td>
                      <td>{pct(stock.roe)}</td>
                      <td>{pct(stock.roce)}</td>
                      <td>{stock.debt_to_equity === null ? "—" : `${stock.debt_to_equity.toFixed(2)}x`}</td>
                      <td>{growth(stock.eps_growth_3y)}</td>
                      <td>{stock.pe === null ? "—" : `${stock.pe.toFixed(1)}x`}</td>
                      <td>{pct(stock.promoter_holding_pct)}</td>
                      <td>{pct(stock.institutional_holding_pct)}</td>
                      <td>{formatCurrency(stock.fair_value)}</td>
                      <td>{formatCurrency(stock.entry_price)}</td>
                      <td><ViewPill value={stock.investment_view} /></td>
                      <td><RiskPill value={stock.risk_level} /></td>
                      <td>
                        {stock.score === null ? "—" : stock.score.toFixed(1)}
                        <small className="cell-sub">coverage {stock.data_coverage_pct.toFixed(0)}%</small>
                      </td>
                      <td>
                        <button
                          className="button ghost small"
                          onClick={() => setDetailSymbol(detailSymbol === stock.symbol ? null : stock.symbol)}
                        >
                          {detailSymbol === stock.symbol ? "Hide" : "Details"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!filtered.length ? (
                <EmptyState
                  title="No stocks match these filters"
                  detail="Try clearing filters or refreshing the screen after new filings."
                />
              ) : null}
            </div>
          </section>

          <section className="panel">
            <SectionHeader
              title="Best 10 Mutual Funds"
              subtitle="Direct-plan growth schemes ranked by risk-adjusted long-term NAV performance from MFAPI / AMFI data."
              action={
                <span className="badge tone-blue">
                  {mfData?.selected_total ?? 10} of {mfData?.universe_size ?? "—"} funds
                </span>
              }
            />
            {mfLoading ? <Loading label="Scoring mutual funds from MFAPI / AMFI NAV history…" /> : null}
            <ErrorBanner message={mfError} />
            {mfData && !mfLoading ? (
              <>
                <Notice tone="info">
                  Ranked by 3Y/5Y NAV CAGR, Sharpe, Sortino, maximum drawdown and rolling 3-year consistency.
                  Verified: {mfData.data_status.verified_count} · unavailable/excluded: {mfData.data_status.unavailable_count}
                  {mfData.generated_at ? ` · generated ${formatDateTime(mfData.generated_at)}` : ""}.
                </Notice>
                {mfData.funds.length ? (
                  <div className="table-wrap">
                    <table className="lt-table">
                      <thead>
                        <tr>
                          <th>Rank</th>
                          <th>Mutual fund</th>
                          <th>Category</th>
                          <th>Risk</th>
                          <th className="right">Latest NAV</th>
                          <th className="right">3Y CAGR</th>
                          <th className="right">5Y CAGR</th>
                          <th className="right">Volatility</th>
                          <th className="right">Sharpe</th>
                          <th className="right">Sortino</th>
                          <th className="right">Max drawdown</th>
                          <th>Research label</th>
                          <th className="right">Score</th>
                        </tr>
                      </thead>
                      <tbody>
                        {mfData.funds.map((fund) => {
                          const tone =
                            fund.research_label === "Top pick" ? "green" :
                              fund.research_label === "Consider" ? "blue" :
                                fund.research_label === "Review" ? "amber" : "red";
                          return (
                            <tr key={fund.scheme_code}>
                              <td><span className="badge tone-slate">#{fund.rank ?? "—"}</span></td>
                              <td>
                                <strong>{fund.scheme_name}</strong>
                                <small className="cell-sub">{fund.plan_type} plan · {fund.option_type} · code {fund.scheme_code}</small>
                                {fund.rationale?.[0] ? <small className="cell-sub">{fund.rationale[0]}</small> : null}
                              </td>
                              <td>{fund.category}</td>
                              <td><RiskPill value={fund.risk_level === "Low" || fund.risk_level === "Low to Moderate" ? "Low" : fund.risk_level === "Moderate" ? "Moderate" : "High"} /></td>
                              <td className="right">
                                {fund.latest_nav === null ? "—" : formatNumber(fund.latest_nav, 3)}
                                <small className="cell-sub">{fund.latest_nav_date || "—"}</small>
                              </td>
                              <td className="right">{growth(fund.cagr_3y)}</td>
                              <td className="right">{growth(fund.cagr_5y)}</td>
                              <td className="right">{pct(fund.volatility_pct)}</td>
                              <td className="right">{fund.sharpe === null ? "—" : fund.sharpe.toFixed(2)}</td>
                              <td className="right">{fund.sortino === null ? "—" : fund.sortino.toFixed(2)}</td>
                              <td className="right">{pct(fund.max_drawdown_pct)}</td>
                              <td><span className={`pill tone-${tone}`}>{fund.research_label}</span></td>
                              <td className="right">
                                {fund.score === null ? "—" : fund.score.toFixed(1)}
                                <small className="cell-sub">coverage {fund.data_coverage_pct.toFixed(0)}%</small>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <EmptyState
                    title="No mutual funds could be scored"
                    detail="MFAPI NAV history was unavailable for the tracked mutual-fund universe. Try refreshing later."
                  />
                )}
                <ul className="tight-list">
                  {mfData.data_status.notes.map((note) => <li key={note}>{note}</li>)}
                </ul>
                <p className="tiny">{mfData.disclaimer}</p>
              </>
            ) : null}
          </section>

          <section className="panel" id="industry-outlook">
            <SectionHeader
              title="Long-Term Industry Outlook & Top Companies"
              subtitle="Six strategic Indian-market themes evaluated on policy, demand, technology, infrastructure and global opportunity, with the top listed companies ranked inside each theme."
              action={
                <div className="row-gap">
                  <span className="badge tone-blue">
                    {industryData?.industry_count ?? 6} industries · {industryData?.company_count ?? 60} companies
                  </span>
                  <button
                    className="button secondary small"
                    type="button"
                    onClick={() => void loadIndustryOutlook(true)}
                    disabled={industryRefreshing || industryLoading}
                  >
                    <RefreshCw size={14} className={industryRefreshing ? "spin" : ""} />
                    {industryRefreshing ? "Refreshing…" : "Refresh industry outlook"}
                  </button>
                </div>
              }
            />
            {industryLoading ? <Loading label="Evaluating industries and scoring leading companies…" /> : null}
            <ErrorBanner message={industryError} />
            {industryData && !industryLoading ? (
              <>
                <Notice tone="info">
                  Last updated {formatDateTime(industryData.generated_at)} · Financial data: provider-sourced with source/period labels.
                  Business overviews, competitive advantages, opportunities, risks and long-term outlook are AI/rule-based thematic views,
                  not company guidance or investment advice.
                </Notice>
                <div className="filter-bar lt-filter-bar">
                  <select
                    value={industryFilter}
                    onChange={(event) => {
                      setIndustryFilter(event.target.value);
                      if (event.target.value !== "all") setExpandedIndustry(event.target.value);
                    }}
                  >
                    <option value="all">All industries</option>
                    {industryData.industries.map((industry) => (
                      <option key={industry.id} value={industry.id}>{industry.name}</option>
                    ))}
                  </select>
                  <select value={industryCapFilter} onChange={(event) => setIndustryCapFilter(event.target.value)}>
                    <option value="all">All cap sizes</option>
                    <option value="large">Large Cap</option>
                    <option value="mid">Mid Cap</option>
                    <option value="small">Small Cap</option>
                  </select>
                  <select value={industryOutlookFilter} onChange={(event) => setIndustryOutlookFilter(event.target.value)}>
                    <option value="all">All outlooks</option>
                    <option value="Positive">Positive</option>
                    <option value="Neutral">Neutral</option>
                    <option value="Negative">Negative</option>
                  </select>
                  <select value={industryMarketCapFilter} onChange={(event) => setIndustryMarketCapFilter(event.target.value)}>
                    <option value="all">All market cap ranges</option>
                    <option value="above_100k">₹1 lakh cr+</option>
                    <option value="20k_100k">₹20k–₹1 lakh cr</option>
                    <option value="2k_20k">₹2k–₹20k cr</option>
                    <option value="below_2k">Below ₹2k cr</option>
                  </select>
                  <span className="filter-count">{visibleIndustries.length} industries shown</span>
                </div>

                <div className="page-stack">
                  {visibleIndustries.map((industry) => {
                    const companies = industryCompanies(industry.id);
                    const isExpanded = expandedIndustry === industry.id || industryFilter === industry.id;
                    return (
                      <div className="panel" key={industry.id} style={{ padding: 14 }}>
                        <div className="lt-industry-head">
                          <div>
                            <span className="eyebrow">
                              Industry #{industry.rank} · Selection score {industry.selection_score}/100 · Outlook {industry.outlook}
                            </span>
                            <h3 style={{ margin: "4px 0" }}>{industry.name}</h3>
                            <p className="small-muted">{industry.description}</p>
                            <div className="admin-chip-wrap">
                              {Object.entries(industry.evaluation_factors || {}).map(([key, value]) => (
                                <span className="admin-chip" key={key}>
                                  {key.replace(/_/g, " ")}: {value}/100
                                </span>
                              ))}
                            </div>
                            {industry.ai_rationale ? (
                              <p className="small-muted" style={{ marginTop: 8 }}>
                                <strong>AI industry view ({industry.analysis_provider}):</strong> {industry.ai_rationale}
                              </p>
                            ) : null}
                            <div className="lt-industry-drivers">
                              <small><strong>Policy:</strong> {industry.policy_drivers.join("; ") || "—"}</small>
                              <small><strong>Growth:</strong> {industry.growth_drivers.join("; ") || "—"}</small>
                              <small><strong>Risks:</strong> {industry.risks.join("; ") || "—"}</small>
                            </div>
                          </div>
                          <button
                            className="button secondary small"
                            type="button"
                            onClick={() => setExpandedIndustry(isExpanded ? null : industry.id)}
                          >
                            {isExpanded ? "Collapse" : `View top ${industry.company_count} companies`}
                          </button>
                        </div>
                        {isExpanded ? (
                          companies.length ? (
                            <div className="lt-industry-grid">
                              {companies.map((company) => (
                                <article className="lt-company-card" key={`${industry.id}-${company.symbol}`}>
                                  <div className="lt-company-head">
                                    <div>
                                      <span className="badge tone-slate">#{company.rank}</span>{" "}
                                      <Link className="stock-link" to={`/stock/${company.symbol}?exchange=${company.exchange}`}>
                                        {company.symbol} <ArrowRight size={12} />
                                      </Link>
                                      <div><strong>{company.company_name}</strong></div>
                                      <small className="cell-sub">{company.sector || "Sector unavailable"} · {company.industry || "Industry unavailable"}</small>
                                    </div>
                                    <div className="row-gap" style={{ justifyContent: "flex-end", flexWrap: "wrap" }}>
                                      <span className="badge tone-blue">{capLabel(company.cap_classification)}</span>
                                      <span className={`badge tone-${outlookTone(company.long_term_outlook)}`}>{company.long_term_outlook}</span>
                                      <span className="badge tone-slate">Provider data + AI/rule view</span>
                                    </div>
                                  </div>
                                  <div className="lt-company-metrics">
                                    <div><span>Market cap</span><strong>{formatMarketCap(company.market_cap_crore)}</strong></div>
                                    <div><span>Current price</span><strong>{formatCurrency(company.current_price)}</strong></div>
                                    <div><span>Revenue growth</span><strong>{growth(company.revenue_growth)}</strong></div>
                                    <div><span>EBITDA growth</span><strong>{growth(company.ebitda_growth)}</strong></div>
                                    <div><span>ROE</span><strong>{pct(company.roe)}</strong></div>
                                    <div><span>ROCE</span><strong>{pct(company.roce)}</strong></div>
                                    <div><span>Debt / equity</span><strong>{company.debt_to_equity === null ? "—" : `${company.debt_to_equity.toFixed(2)}x`}</strong></div>
                                    <div><span>Fundamental score</span><strong>{company.fundamental_score === null ? "—" : company.fundamental_score.toFixed(1)}</strong></div>
                                  </div>
                                  <div className="lt-company-sections">
                                    <p><strong>Business overview (thematic):</strong> {company.business_overview}</p>
                                    <p><strong>Profitability &amp; financial strength (provider data):</strong> {company.profitability_financial_strength}</p>
                                    <p><strong>Competitive advantage / market position (AI/rule-based view):</strong> {company.competitive_advantage}</p>
                                    <p><strong>Future growth opportunities (AI/rule-based view):</strong> {company.future_growth_opportunities}</p>
                                    <p><strong>Key business risks:</strong> {(company.key_business_risks || []).join("; ") || "Review filings and risk disclosures."}</p>
                                    <p><strong>Long-term outlook:</strong> {company.long_term_outlook} — {company.outlook_note}</p>
                                  </div>
                                  <div className="lt-company-foot">
                                    <span>Period: {company.period || "—"}</span>
                                    <span>Source: {company.fundamentals_source || company.source || "Unavailable"}</span>
                                    <span>Quote: {company.quote_source || "Unavailable"} ({company.quote_data_type || "unknown"})</span>
                                    <span>Data coverage: {company.data_coverage_pct?.toFixed(0) ?? 0}%</span>
                                    {!company.eligible ? <span className="badge tone-amber">Insufficient verified data</span> : null}
                                    {company.issues?.length ? <span>{company.issues.join(" ")}</span> : null}
                                  </div>
                                </article>
                              ))}
                            </div>
                          ) : (
                            <EmptyState
                              title="No companies match the filters"
                              detail="Clear the cap, outlook or market-cap filter to see this industry's top companies."
                            />
                          )
                        ) : null}
                      </div>
                    );
                  })}
                </div>
                <div className="panel" style={{ padding: 12, marginTop: 12 }}>
                  <h3>Methodology & data honesty</h3>
                  <p className="small-muted">{industryData.methodology}</p>
                  <p className="small-muted"><strong>Financial data vs AI-generated analysis:</strong> {industryData.analysis_disclosure}</p>
                  <ul className="tight-list">
                    {industryData.data_status.notes.map((note) => <li key={note}>{note}</li>)}
                  </ul>
                  <p className="tiny">{industryData.disclaimer}</p>
                </div>
              </>
            ) : null}
          </section>

          {compareStocks.length >= 2 ? (
            <section className="panel">
              <SectionHeader
                title="Stock comparison"
                subtitle="Side-by-side fundamentals for the selected names."
                action={<Scale size={18} />}
              />
              <div className="table-wrap">
                <table className="lt-table lt-compare">
                  <thead>
                    <tr>
                      <th>Metric</th>
                      {compareStocks.map((stock) => (
                        <th key={stock.symbol}>{stock.symbol}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      ["Market cap", (s: LongTermStock) => formatMarketCap(s.market_cap_crore)],
                      ["Price", (s: LongTermStock) => formatCurrency(s.price)],
                      ["Fair value", (s: LongTermStock) => formatCurrency(s.fair_value)],
                      ["Entry zone", (s: LongTermStock) => formatCurrency(s.entry_price)],
                      ["Revenue 3y CAGR", (s: LongTermStock) => growth(s.revenue_growth_3y)],
                      ["Profit 3y CAGR", (s: LongTermStock) => growth(s.profit_growth_3y)],
                      ["ROE", (s: LongTermStock) => pct(s.roe)],
                      ["ROCE", (s: LongTermStock) => pct(s.roce)],
                      ["Debt / equity", (s: LongTermStock) => (s.debt_to_equity === null ? "—" : `${s.debt_to_equity.toFixed(2)}x`)],
                      ["P/E", (s: LongTermStock) => (s.pe === null ? "—" : `${s.pe.toFixed(1)}x`)],
                      ["Promoter holding", (s: LongTermStock) => pct(s.promoter_holding_pct)],
                      ["Institutional (proxy)", (s: LongTermStock) => pct(s.institutional_holding_pct)],
                      ["Score", (s: LongTermStock) => (s.score === null ? "—" : s.score.toFixed(1))],
                      ["View", (s: LongTermStock) => s.investment_view],
                      ["Risk", (s: LongTermStock) => s.risk_level],
                    ].map(([label, render]) => (
                      <tr key={label as string}>
                        <th>{label as string}</th>
                        {compareStocks.map((stock) => (
                          <td key={stock.symbol}>{(render as (s: LongTermStock) => string)(stock)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          {detail ? (
            <section className="panel lt-detail">
              <SectionHeader
                title={`${detail.symbol} · ${detail.company_name}`}
                subtitle={`${detail.industry} · ${TAB_META[activeTab].label} · ${detail.investment_view}`}
                action={
                  detail.highlight ? (
                    <span className={`badge tone-${detail.highlight === "undervalued" ? "green" : detail.highlight === "governance" ? "red" : "amber"}`}>
                      {detail.highlight}
                    </span>
                  ) : <Target size={18} />
                }
              />
              <div className="lt-detail-head">
                <div><span>Fundamental score</span><strong>{detail.score === null ? "—" : detail.score.toFixed(1)}</strong></div>
                <div><span>Coverage</span><strong>{detail.data_coverage_pct.toFixed(0)}%</strong></div>
                <div><span>Risk</span><strong>{detail.risk_level}</strong></div>
                <div><span>Valuation</span><strong>{detail.valuation_status}</strong></div>
                <div><span>View</span><strong>{detail.investment_view}</strong></div>
              </div>

              <div className="lt-detail-grid">
                <div>
                  <h3>Why it qualifies</h3>
                  <ul className="tight-list">
                    {detail.rationale.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                  <h3>Key risks</h3>
                  <ul className="tight-list">
                    {detail.key_risks.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </div>
                <div>
                  <h3>Accumulation plan</h3>
                  <ul className="tight-list">
                    <li>{detail.strategy.timing}</li>
                    <li>{detail.strategy.accumulation}</li>
                    <li>Suggested entry zone: {formatCurrency(detail.strategy.suggested_entry_price)}</li>
                    <li>Holding period: {detail.strategy.holding_period}</li>
                    <li>{detail.strategy.buy_immediately ? "Current price is inside the entry zone." : "Wait for a correction toward the entry zone."}</li>
                  </ul>
                  <h3>Quarterly monitoring</h3>
                  <ul className="tight-list">
                    {detail.strategy.quarterly_monitoring.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </div>
              </div>

              <div className="lt-detail-grid">
                <div>
                  <h3>Fair-value scenarios</h3>
                  {detail.scenarios ? (
                    <table className="lt-table">
                      <thead><tr><th>Scenario</th><th>Value</th><th>Assumptions</th></tr></thead>
                      <tbody>
                        {(["optimistic", "base", "pessimistic"] as const).map((key) => (
                          <tr key={key}>
                            <td className="capitalize">{key}</td>
                            <td>{formatCurrency(detail.scenarios?.[key]?.value ?? null)}</td>
                            <td className="tiny">{detail.scenarios?.[key]?.assumptions}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <p className="muted">Insufficient EPS/growth data to build scenarios.</p>
                  )}
                  <p className="tiny">
                    Fair value = EPS x quality/growth-adjusted P/E. Entry zone = 15% margin of safety.
                    These are model outputs, not price targets.
                  </p>
                </div>
                <div>
                  <h3>Score contributions</h3>
                  <table className="lt-table">
                    <thead><tr><th>Factor</th><th>Detail</th><th>Points</th></tr></thead>
                    <tbody>
                      {detail.score_components.map((component) => (
                        <tr key={component.key}>
                          <td>{component.label}</td>
                          <td className="tiny">{component.detail}</td>
                          <td>{component.points === null ? "n/a" : `${component.points}/${component.max}`}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="lt-detail-foot">
                <span>Period: {detail.period || "—"}</span>
                <span>Source: {detail.source || "—"}</span>
                <span>Market-cap bucket: {detail.category} (provider estimate; validate against AMFI)</span>
                <span>Governance: {detail.governance_status.replace(/_/g, " ")}</span>
                <span>Industry P/E: {detail.industry_pe === null ? "requires peer dataset" : `${detail.industry_pe}x`}</span>
                <span>{detail.fii_dii_note}</span>
              </div>
              {detail.issues.length ? <Notice tone="warn">{detail.issues.join(" ")}</Notice> : null}
            </section>
          ) : null}

          <section className="panel">
            <SectionHeader
              title="Methodology & data notes"
              subtitle="Every screen carries source, period and coverage. Missing data is never estimated."
              action={<Sparkles size={18} />}
            />
            <p>{data.methodology}</p>
            <div className="lt-detail-grid">
              <div>
                <h3>Screening criteria</h3>
                <ul className="tight-list">
                  <li>Revenue and net-profit growth: 3-year and 5-year CAGR.</li>
                  <li>ROE above 15% and ROCE above 15% preferred.</li>
                  <li>Debt-to-equity below 0.5 preferred; lenders use sector-adjusted rules.</li>
                  <li>EPS growth, operating-margin trend, operating cash flow and free cash flow.</li>
                  <li>Promoter holding and institutional participation (provider proxies) with pledging caveats.</li>
                  <li>Valuation versus a transparent fair-value model; P/E and P/B shown.</li>
                  <li>Governance flagged from risk categories; annual-report review still required.</li>
                </ul>
              </div>
              <div>
                <h3>Selection & ranking</h3>
                <ul className="tight-list">
                  <li>Ranked by fundamental score, then data coverage and ROE.</li>
                  <li>No weight for recent price returns or momentum.</li>
                  <li>Only verified provider/licensed/user-supplied fundamentals are eligible.</li>
                  <li>Illustrative/unavailable names are excluded, not estimated.</li>
                  <li>Market-cap buckets use provider full market cap; validate against AMFI.</li>
                  <li>Views are research labels: Strong Buy / Buy / Hold / Avoid.</li>
                </ul>
              </div>
            </div>
            <ul className="tight-list">
              {data.data_status.notes.map((note) => <li key={note}>{note}</li>)}
            </ul>
            <p className="tiny">{data.disclaimer}</p>
          </section>
        </>
      ) : null}
    </div>
  );
}
