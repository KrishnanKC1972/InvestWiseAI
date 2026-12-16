import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpenCheck,
  Download,
  FileText,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Trash2,
  UploadCloud,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ApiError,
  downloadFile,
  formatCurrency,
  formatDate,
  formatDateTime,
  formatPercent,
  http,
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
} from "../components/ui";
import type { Analysis, NewsItem, ReportItem } from "../types";

const METRIC_ORDER = [
  "revenue", "revenue_growth", "ebitda", "ebitda_margin", "operating_profit",
  "net_profit", "net_margin", "roe", "roce", "eps", "pe", "pb",
  "debt_to_equity", "interest_coverage", "cfo", "fcf", "dividend_yield",
  "current_ratio", "beta", "week52_high", "week52_low",
];

const PERIODS = ["1mo", "3mo", "6mo", "1y", "2y"];

function currentFinancialYear(): string {
  const now = new Date();
  return `FY${now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1}`;
}

interface ReportSearchResult {
  score: number;
  text: string;
  page: number;
  report_id: string;
  symbol: string;
  financial_year: string;
  source_url: string | null;
  citation: string;
}

function displayMetric(key: string, value: number | null, unit: string): string {
  if (value === null || value === undefined) return "—";
  if (unit === "%") return `${value.toFixed(2)}%`;
  if (unit === "INR crore") return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 1 })} Cr`;
  if (unit === "INR/share") return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  if (unit === "INR") return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  if (unit === "x") return `${value.toFixed(2)}x`;
  return value.toLocaleString("en-IN", { maximumFractionDigits: 2 });
}

export default function StockDetailPage() {
  const { symbol = "" } = useParams();
  const [params] = useSearchParams();
  const exchange = params.get("exchange") || "NSE";
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [history, setHistory] = useState<{ points: { date: string; close: number }[]; data_type: string; note: string; source: string } | null>(null);
  const [actions, setActions] = useState<{ actions: { date: string; dividend_per_share: number | null; stock_split: number | null }[]; note: string } | null>(null);
  const [period, setPeriod] = useState("1y");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<ReportItem[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<ReportSearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [financialYear, setFinancialYear] = useState(currentFinancialYear);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadNote, setUploadNote] = useState<string | null>(null);

  async function loadAll() {
    setLoading(true);
    setError(null);
    try {
      const [detail, repo] = await Promise.all([
        http.get<Analysis>(`/api/analysis/${symbol}?exchange=${exchange}`),
        http.get<{ reports: ReportItem[] }>(`/api/reports/${symbol}`),
      ]);
      setAnalysis(detail);
      setReports(repo.reports);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load stock intelligence.");
    } finally {
      setLoading(false);
    }
  }

  async function loadHistory(nextPeriod: string) {
    try {
      setHistory(await http.get(`/api/market/history/${symbol}?period=${nextPeriod}`));
    } catch {
      setHistory(null);
    }
  }

  useEffect(() => {
    void loadAll();
  }, [symbol, exchange]);

  useEffect(() => {
    void loadHistory(period);
  }, [symbol, period]);

  useEffect(() => {
    let active = true;
    http
      .get<{ actions: { date: string; dividend_per_share: number | null; stock_split: number | null }[]; note: string }>(
        `/api/market/actions/${symbol}?exchange=${exchange}`,
      )
      .then((result) => { if (active) setActions(result); })
      .catch(() => { if (active) setActions(null); });
    return () => { active = false; };
  }, [symbol, exchange]);

  const trendData = useMemo(() => {
    if (!analysis?.fundamentals.trends?.length) return [];
    return analysis.fundamentals.trends.map((trend) => ({
      period: trend.period.replace("FY ending ", ""),
      revenue: trend.revenue_crore,
      profit: trend.net_profit_crore,
    }));
  }, [analysis]);

  async function uploadReport(event: FormEvent) {
    event.preventDefault();
    if (!uploadFile) return;
    setUploadBusy(true);
    setError(null);
    setUploadNote(null);
    try {
      const result = await http.upload<{ cached: boolean; report: ReportItem; message: string }>(
        `/api/reports/${symbol}/upload`,
        uploadFile,
        { financial_year: financialYear, exchange },
      );
      setUploadNote(result.message);
      setUploadFile(null);
      const repo = await http.get<{ reports: ReportItem[] }>(`/api/reports/${symbol}`);
      setReports(repo.reports);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not process the report.");
    } finally {
      setUploadBusy(false);
    }
  }

  async function searchReports(event: FormEvent) {
    event.preventDefault();
    if (!searchQuery.trim()) return;
    setSearching(true);
    setError(null);
    try {
      const result = await http.get<{ results: ReportSearchResult[] }>(
        `/api/reports/search?q=${encodeURIComponent(searchQuery)}&symbol=${symbol}`,
      );
      setSearchResults(result.results);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Report search failed.");
    } finally {
      setSearching(false);
    }
  }

  async function saveCachedReport(report: ReportItem) {
    setError(null);
    try {
      await downloadFile(`/api/reports/download/${report.id}`, report.filename);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not download the cached report.");
    }
  }

  async function deleteReport(report: ReportItem) {
    if (!window.confirm(`Delete the cached ${report.symbol} ${report.financial_year} report?`)) return;
    try {
      await http.delete(`/api/reports/${report.id}`);
      setReports((current) => current.filter((item) => item.id !== report.id));
      setSearchResults((current) => current.filter((item) => item.report_id !== report.id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the report.");
    }
  }

  if (loading) return <Loading label={`Retrieving evidence for ${symbol}…`} />;
  if (error && !analysis) return <ErrorBanner message={error} />;
  if (!analysis) return <EmptyState title="No analysis available" />;

  const { quote, fundamentals, risk, recommendation, news } = analysis;
  const positive = (quote.change_pct || 0) >= 0;
  const metricKeys = METRIC_ORDER.filter((key) => key in fundamentals.metric_details);

  return (
    <div className="page-stack">
      <div className="back-row">
            <Link to="/dashboard" className="button ghost small"><ArrowLeft size={15} /> Equity Portfolio</Link>
        <span className="muted">NSE/BSE · evidence-linked research</span>
      </div>
      <ErrorBanner message={error} />
      {uploadNote ? <div className="alert alert-success">{uploadNote}</div> : null}

      <section className="stock-hero">
        <div className="stock-hero-main">
          <div>
            <span className="eyebrow">{analysis.sector} · {exchange}</span>
            <h2>{analysis.company_name}</h2>
            <div className="stock-symbol-row">
              <span className="symbol-chip">{analysis.symbol}</span>
              <DataBadge dataType={quote.data_type} isStale={quote.is_stale} isSimulated={quote.is_simulated} />
              <span className="muted tiny">As of {formatDateTime(quote.as_of)}</span>
            </div>
          </div>
          <div className="price-block">
            <strong>{quote.price !== null ? formatCurrency(quote.price) : "Price unavailable"}</strong>
            <span className={positive ? "positive" : "negative"}>
              {formatPercent(quote.change_pct)} · {formatCurrency(quote.change)}
            </span>
            <small>{quote.source}</small>
            <small>Volume {quote.volume !== null ? quote.volume.toLocaleString("en-IN") : "—"}</small>
          </div>
        </div>
        <div className="stock-hero-actions">
          <RecommendationPill value={recommendation.classification} />
          <RiskPill value={risk.risk_classification} />
          <span className="badge tone-slate">Score {recommendation.score}/100</span>
          <button className="button secondary small" onClick={loadAll}><RefreshCw size={15} /> Refresh</button>
        </div>
      </section>

      <section className="grid-2 stock-grid">
        <div className="panel">
          <SectionHeader
            title="Price history"
            subtitle={history?.note || "Historical prices are not a current quote."}
            action={
              <div className="segmented">
                {PERIODS.map((item) => (
                  <button key={item} className={period === item ? "active" : ""} onClick={() => setPeriod(item)}>
                    {item}
                  </button>
                ))}
              </div>
            }
          />
          {history?.points?.length ? (
            <div className="chart-box tall">
              <ResponsiveContainer width="100%" height={290}>
                <AreaChart data={history.points}>
                  <defs>
                    <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#4fd1c5" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#4fd1c5" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="#1d3249" strokeDasharray="4 4" />
                  <XAxis dataKey="date" stroke="#68819b" tick={{ fontSize: 11 }} minTickGap={36} />
                  <YAxis stroke="#68819b" tick={{ fontSize: 11 }} domain={["auto", "auto"]} width={64} />
                  <Tooltip
                    formatter={(value) => formatCurrency(Number(value))}
                    contentStyle={{ background: "#0b1a2c", border: "1px solid #223a55", borderRadius: 12 }}
                  />
                  <Area type="monotone" dataKey="close" stroke="#4fd1c5" fill="url(#priceFill)" strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : <EmptyState title="No history available" detail="No synthetic series is generated when the provider has no history." />}
          {history ? (
            <div className="freshness-row">
              <DataBadge dataType={history.data_type} />
              <span>{history.source}</span>
            </div>
          ) : null}
          {actions?.actions?.length ? (
            <div className="corporate-actions">
              <span className="badge tone-slate">Corporate actions</span>
              {actions.actions.slice(0, 4).map((action) => (
                <span key={action.date}>
                  {formatDate(action.date)}
                  {action.dividend_per_share ? ` · Dividend ₹${action.dividend_per_share}` : ""}
                  {action.stock_split ? ` · Split ${action.stock_split}` : ""}
                </span>
              ))}
            </div>
          ) : actions?.note ? <p className="muted tiny">{actions.note}</p> : null}
        </div>

        <div className="panel recommendation-panel">
          <SectionHeader
            title="Research assessment"
            subtitle="A classification, not a guarantee or an order."
            action={<DataBadge dataType={recommendation.fundamental_analysis.data_type} />}
          />
          {recommendation.data_quality && recommendation.data_quality.status !== "verified" ? (
            <div className="rec-suitability">
              <ShieldAlert size={16} />
              <div>
                <strong>
                  Data quality: {recommendation.data_quality.status}
                  {recommendation.data_quality.symbol_status !== "ok"
                    ? ` · symbol ${recommendation.data_quality.symbol_status}`
                    : ""}
                </strong>
                <ul className="tight-list">
                  {recommendation.data_quality.issues.map((issue) => <li key={issue}>{issue}</li>)}
                </ul>
              </div>
            </div>
          ) : null}
          {recommendation.summary ? <p className="muted">{recommendation.summary}</p> : null}
          <div className="rec-headline">
            <div>
              <span>Research label</span>
              <strong>{recommendation.classification}</strong>
              {recommendation.classification_meaning ? (
                <small>{recommendation.classification_meaning}</small>
              ) : null}
            </div>
            <div>
              <span>Confidence</span>
              <strong className="capitalize">{recommendation.confidence}</strong>
            </div>
            <div>
              <span>Risk</span>
              <strong>{risk.risk_classification}{risk.risk_score !== null ? ` (${risk.risk_score})` : ""}</strong>
            </div>
          </div>
          <ul className="evidence-list">
            {recommendation.rationale.map((reason) => <li key={reason}>{reason}</li>)}
          </ul>
          {recommendation.score_components?.length ? (
            <div className="monitor-block">
              <strong>Score contributions</strong>
              <ul className="tight-list">
                {recommendation.score_components.map((component, index) => (
                  <li key={`${component.reason}-${index}`}>
                    {component.points >= 0 ? "+" : ""}{component.points} · {component.reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {recommendation.caveats?.length ? (
            <div className="monitor-block">
              <strong>Caveats</strong>
              <ul className="tight-list">
                {recommendation.caveats.map((caveat) => <li key={caveat}>{caveat}</li>)}
              </ul>
            </div>
          ) : null}
          <div className="rec-suitability">
            <ShieldAlert size={16} />
            <div>
              <strong>Investor-profile suitability</strong>
              <p>{recommendation.investor_suitability}</p>
            </div>
          </div>
          <div className="monitor-block">
            <strong>Monitoring conditions</strong>
            <ul className="tight-list">
              {recommendation.monitoring_conditions.map((condition) => <li key={condition}>{condition}</li>)}
            </ul>
          </div>
          <div className="freshness-row">
            <span>Period: {recommendation.fundamental_analysis.period || "—"}</span>
            <span>Quote: {recommendation.data_freshness.quote_data_type as string}</span>
          </div>
        </div>
      </section>

      <section className="panel">
        <SectionHeader
          title="Fundamentals"
          subtitle={`${fundamentals.source} · ${fundamentals.period || "period unavailable"}`}
          action={<DataBadge dataType={fundamentals.data_type} />}
        />
        <div className="metric-grid">
          {metricKeys.map((key) => {
            const detail = fundamentals.metric_details[key];
            const value = fundamentals.values[key];
            return (
              <div className={`metric-cell ${value === null ? "missing" : ""}`} key={key}>
                <span>{detail.label}</span>
                <strong>{displayMetric(key, value, detail.unit)}</strong>
                <small>{value === null ? "Not disclosed / not calculable" : detail.unit}</small>
              </div>
            );
          })}
        </div>
        <div className="fundamental-notes">
          {fundamentals.notes.map((note) => <span key={note}>{note}</span>)}
        </div>
        {trendData.length >= 2 ? (
          <>
            <SectionHeader title="Reported trend" subtitle="Annual reported figures, INR crore." />
            <div className="chart-box">
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={trendData}>
                  <CartesianGrid stroke="#1d3249" strokeDasharray="4 4" />
                  <XAxis dataKey="period" stroke="#68819b" tick={{ fontSize: 11 }} />
                  <YAxis stroke="#68819b" tick={{ fontSize: 11 }} width={70} />
                  <Tooltip
                    formatter={(value) => formatCurrency(Number(value))}
                    contentStyle={{ background: "#0b1a2c", border: "1px solid #223a55", borderRadius: 12 }}
                  />
                  <Bar dataKey="revenue" name="Revenue" fill="#60a5fa" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="profit" name="Net profit" fill="#4fd1c5" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        ) : null}
      </section>

      <section className="grid-2">
        <div className="panel">
          <SectionHeader
            title="Risk findings"
            subtitle="Each finding includes evidence, source, period and a monitoring action."
            action={<RiskPill value={risk.risk_classification} />}
          />
          <div className="risk-list">
            {risk.risks.map((item) => (
              <article className="risk-item" key={item.id}>
                <div className="risk-item-head">
                  <SeverityPill value={item.severity} />
                  <span className="badge tone-slate">{item.category}</span>
                </div>
                <strong>{item.description}</strong>
                <p>{item.evidence}</p>
                <dl>
                  <div><dt>Source</dt><dd>{item.source}</dd></div>
                  <div><dt>Period</dt><dd>{item.period || "—"}</dd></div>
                  <div><dt>Potential impact</dt><dd>{item.potential_impact}</dd></div>
                  <div><dt>Monitor</dt><dd>{item.monitoring_action}</dd></div>
                </dl>
              </article>
            ))}
          </div>
        </div>

        <div className="panel">
          <SectionHeader
            title="News intelligence"
            subtitle={`${news.negative_count} negative · ${news.count} articles · classified, not verified`}
            action={<DataBadge dataType={news.items[0]?.data_type || "provider_news"} />}
          />
          <div className="news-list">
            {news.items.slice(0, 8).map((item, index) => (
              <NewsArticle key={`${item.title}-${index}`} item={item} />
            ))}
            {!news.items.length ? (
              <EmptyState title="No articles returned" detail="The system does not invent news to fill the feed." />
            ) : null}
          </div>
          {news.note ? <p className="muted tiny">{news.note}</p> : null}
        </div>
      </section>

      <section className="panel">
        <SectionHeader
          title="Annual report cache & RAG"
          subtitle="Only user-supplied or authorized PDFs are stored. Reports are hashed, deduplicated and indexed locally."
          action={<span className="badge tone-purple">{reports.length} cached</span>}
        />
        <div className="grid-2 report-grid">
          <form className="form-stack" onSubmit={uploadReport}>
            <label className="file-drop">
              <UploadCloud size={22} />
              <span>{uploadFile ? uploadFile.name : "Choose the authorized annual report PDF"}</span>
              <input
                type="file" accept=".pdf"
                onChange={(event) => setUploadFile(event.target.files?.[0] || null)}
              />
            </label>
            <label>
              <span>Financial year</span>
              <input value={financialYear} onChange={(event) => setFinancialYear(event.target.value)} placeholder="FY2025" />
            </label>
            <p className="muted tiny">
              Expected cache path: data/users/&lt;user&gt;/portfolios/reports/{symbol}/{financialYear}/.
              Duplicate files are detected by SHA-256 and reused.
            </p>
            <button className="button primary" type="submit" disabled={!uploadFile || uploadBusy}>
              <FileText size={16} /> {uploadBusy ? "Extracting…" : "Upload, extract & index"}
            </button>
          </form>

          <div className="form-stack">
            <form className="search-row" onSubmit={searchReports}>
              <input
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search risk factors, auditor observations, segments…"
              />
              <button className="button secondary" type="submit" disabled={searching}>
                <Search size={16} /> {searching ? "Searching…" : "Search"}
              </button>
            </form>
            {searchResults.length ? (
              <div className="search-results">
                {searchResults.map((result) => (
                  <article key={`${result.report_id}-${result.page}-${result.score}`} className="search-result">
                    <div>
                      <span className="badge tone-purple">{result.citation}</span>
                      <span className="badge tone-slate">score {result.score}</span>
                    </div>
                    <p>{result.text}</p>
                    {result.source_url ? (
                      <a href={result.source_url} target="_blank" rel="noreferrer">Source <ArrowUpRight size={12} /></a>
                    ) : null}
                  </article>
                ))}
              </div>
            ) : (
              <p className="muted small">
                {searchQuery ? "No passage matched yet. Upload a report and search again." : "Passages cite the report, financial year and page."}
              </p>
            )}
          </div>
        </div>

        <div className="report-list">
          {reports.map((report) => (
            <div className="report-item" key={report.id}>
              <div className="report-icon"><BookOpenCheck size={17} /></div>
              <div className="report-info">
                <strong>{report.financial_year} · {report.filename}</strong>
                <span>
                  {report.extracted_chars.toLocaleString("en-IN")} chars · SHA {report.sha256.slice(0, 12)} ·{" "}
                  {formatDate(report.uploaded_at)} · cache {report.cache_status}
                </span>
              </div>
              <div className="row-actions">
                <button className="icon-button" onClick={() => saveCachedReport(report)} title="Download cached PDF">
                  <Download size={15} />
                </button>
                <button className="icon-button danger" onClick={() => deleteReport(report)} title="Delete report">
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
          ))}
          {!reports.length ? (
            <EmptyState title="No annual report cached" detail="Uploading is preferred; automatic downloads are disabled unless explicitly authorized." />
          ) : null}
        </div>
      </section>

      <section className="panel">
        <SectionHeader title="Sources & limitations" />
        <ul className="tight-list">
          {recommendation.sources.map((source) => <li key={source}>{source}</li>)}
        </ul>
        <Notice>
          <p>{recommendation.disclaimer}</p>
          <p className="tiny">Trade execution: {recommendation.trade_execution}. Research classification: {String(recommendation.is_research_classification)}.</p>
        </Notice>
        <div className="freshness-row">
          <span>Quote: {formatDateTime(recommendation.data_freshness.quote_as_of as string | null)}</span>
          <span>Fundamentals fetched: {formatDateTime(recommendation.data_freshness.fundamentals_fetched_at as string | null)}</span>
          <span>News fetched: {formatDateTime(recommendation.data_freshness.news_fetched_at as string | null)}</span>
        </div>
      </section>
    </div>
  );
}

function NewsArticle({ item }: { item: NewsItem }) {
  return (
    <article className="news-item">
      <div className="news-top">
        <SentimentPill value={item.sentiment} />
        <SeverityPill value={item.severity} />
        <small>{formatDateTime(item.published_at)}</small>
      </div>
      <strong>{item.title}</strong>
      {item.summary ? <p>{item.summary}</p> : null}
      <p className="news-impact">{item.impact}</p>
      <div className="news-meta">
        <span>{item.source}</span>
        {item.url ? <a href={item.url} target="_blank" rel="noreferrer">Open source <ArrowUpRight size={12} /></a> : null}
      </div>
    </article>
  );
}
