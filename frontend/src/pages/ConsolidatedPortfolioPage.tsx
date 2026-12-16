import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Briefcase, PieChart, RefreshCw, Search, Upload } from "lucide-react";
import {
  ApiError,
  formatCurrency,
  formatDate,
  formatDateTime,
  formatNumber,
  formatPercent,
  getBrokerPortfolio,
} from "../api";
import type { BrokerPortfolio, ConsolidatedMutualFundScheme, ConsolidatedStockGroup } from "../types";
import { DataBadge, EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { MetricGrid, MetricTile } from "../components/forms";

type ViewMode = "consolidated" | "brokerwise";

export default function ConsolidatedPortfolioPage() {
  const [data, setData] = useState<BrokerPortfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<ViewMode>("consolidated");
  const [expandedStock, setExpandedStock] = useState<string | null>(null);
  const [expandedScheme, setExpandedScheme] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setData(await getBrokerPortfolio());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the consolidated portfolio.");
    } finally {
      setLoading(false);
      setBusy(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const summary = data?.summary;
  const stocks = data?.consolidated_stocks || [];
  const brokerStocks = data?.brokerwise_stocks || [];
  const mf = data?.mutual_funds;
  const schemes = mf?.consolidated_by_scheme || [];
  const funds = mf?.funds || [];
  const distribution = data?.broker_distribution || [];
  const noHoldings = data && !brokerStocks.length && !funds.length;

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Multi-broker portfolio</span>
          <h2>Consolidated Portfolio</h2>
          <p>
            Broker-wise holdings remain separate records, while consolidated views group the same
            stock by ISIN and mutual-fund schemes by normalized scheme name across platforms.
            Nothing here merges or overwrites your underlying broker records.
          </p>
          <div className="hero-badges">
            {data ? (
              <>
                <span className="badge tone-blue">{summary?.broker_count ?? 0} broker / account group(s)</span>
                <span className="badge tone-slate">Updated {formatDateTime(data.as_of)}</span>
                <span className="badge tone-amber">Imported values are labelled by source</span>
              </>
            ) : null}
          </div>
        </div>
        <div className="form-actions">
          <button className="button secondary" onClick={load} disabled={busy || loading}><RefreshCw size={16} /> Refresh</button>
          <Link className="button" to="/broker-import"><Upload size={16} /> Import statement</Link>
        </div>
      </section>

      <ErrorBanner message={error} />
      {loading ? <Loading label="Consolidating broker-wise holdings…" /> : null}

      {data && !loading ? (
        <>
          <MetricGrid>
            <MetricTile label="Total broker investments" value={formatCurrency(summary?.total_broker_investments_current)} tone="blue" />
            <MetricTile label="Total invested" value={formatCurrency(summary?.total_broker_investments_invested)} />
            <MetricTile label="Total unrealised P/L" value={formatCurrency((summary?.total_stock_unrealized_pnl || 0) + (summary?.total_mf_unrealized_pnl || 0))} tone={((summary?.total_stock_unrealized_pnl || 0) + (summary?.total_mf_unrealized_pnl || 0)) >= 0 ? "green" : "red"} />
            <MetricTile label="Stock market value" value={formatCurrency(summary?.total_stock_market_value)} />
            <MetricTile label="Mutual fund value" value={formatCurrency(summary?.total_mf_current_value)} />
            <MetricTile label="Stock rows / consolidated stocks" value={`${summary?.stock_holding_rows ?? 0} / ${summary?.consolidated_stock_count ?? 0}`} hint="Broker rows → grouped by ISIN" />
            <MetricTile label="MF holdings / consolidated schemes" value={`${summary?.mf_fund_count ?? 0} / ${summary?.consolidated_mf_scheme_count ?? 0}`} hint="Broker rows → grouped by scheme" />
          </MetricGrid>

          {noHoldings ? (
            <section className="panel">
              <EmptyState
                title="No broker holdings imported yet"
                detail="Import an ICICI Direct, Zerodha or other broker statement to see broker-wise and consolidated views."
              />
              <div className="form-actions" style={{ justifyContent: "center" }}>
                <Link className="button primary" to="/broker-import"><Upload size={16} /> Import a statement</Link>
                <Link className="button secondary" to="/dashboard">Add holdings on Equity Portfolio</Link>
              </div>
            </section>
          ) : null}

          <Notice tone="info">{data.notes.join(" ")}</Notice>

          <section className="panel">
            <SectionHeader title="Broker-wise distribution" subtitle="Stock and mutual-fund values per broker account. Each account remains a separate source of truth." />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Broker / account</th>
                    <th className="right">Stock holdings</th>
                    <th className="right">Stock value</th>
                    <th className="right">MF holdings</th>
                    <th className="right">MF value</th>
                    <th className="right">Total invested</th>
                    <th className="right">Total current</th>
                  </tr>
                </thead>
                <tbody>
                  {distribution.map((row) => (
                    <tr key={`${row.broker}-${row.broker_account_label}`}>
                      <td><strong>{row.broker}</strong><small className="cell-sub">{row.broker_account_label}</small></td>
                      <td className="right">{row.stock_holdings}</td>
                      <td className="right">{formatCurrency(row.stock_market_value)}</td>
                      <td className="right">{row.mf_holdings}</td>
                      <td className="right">{formatCurrency(row.mf_current_value)}</td>
                      <td className="right">{formatCurrency(row.total_invested)}</td>
                      <td className="right">{formatCurrency(row.total_current_value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!distribution.length ? <EmptyState title="No broker distribution yet" /> : null}
            </div>
          </section>

          <section className="panel">
            <SectionHeader
              title="Portfolio views"
              subtitle="Switch between the consolidated reporting view and the broker-wise records."
              action={
                <div className="tab-row" style={{ margin: 0 }}>
                  <button className={`tab-button ${view === "consolidated" ? "active" : ""}`} onClick={() => setView("consolidated")}>Consolidated view</button>
                  <button className={`tab-button ${view === "brokerwise" ? "active" : ""}`} onClick={() => setView("brokerwise")}>Broker-wise view</button>
                </div>
              }
            />

            {view === "consolidated" ? (
              <>
                <h3><Briefcase size={16} /> Consolidated stocks <span className="small-muted">({stocks.length} grouped by ISIN)</span></h3>
                <div className="table-wrap">
                  <table className="lt-table">
                    <thead>
                      <tr>
                        <th>Stock</th><th>ISIN / Sector</th><th className="right">Quantity</th><th className="right">Weighted avg</th>
                        <th className="right">Invested</th><th className="right">Market value</th><th className="right">Unrealised P/L</th>
                        <th className="right">Weight</th><th>Brokers</th><th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {stocks.map((group) => (
                        <Fragment key={group.key}>
                          <tr>
                            <td>
                              <strong>{group.symbol}</strong>
                              <small className="cell-sub">{group.company_name || "Company name unavailable"} · {group.exchange}</small>
                            </td>
                            <td>{group.isin || "—"}<small className="cell-sub">{group.sector || "Sector unavailable"}</small></td>
                            <td className="right">{formatNumber(group.quantity, 4)}</td>
                            <td className="right">{formatNumber(group.weighted_avg_price, 2)}</td>
                            <td className="right">{formatCurrency(group.invested)}</td>
                            <td className="right">{formatCurrency(group.market_value)}</td>
                            <td className={`right ${group.unrealized_pnl >= 0 ? "positive" : "negative"}`}>{formatCurrency(group.unrealized_pnl)}</td>
                            <td className="right">{group.weight_pct.toFixed(1)}%</td>
                            <td><span className={`badge tone-${group.broker_count > 1 ? "purple" : "slate"}`}>{group.broker_count} broker{group.broker_count === 1 ? "" : "s"}</span></td>
                            <td>
                              <button className="icon-button" title="Broker breakdown" onClick={() => setExpandedStock(expandedStock === group.key ? null : group.key)}><Search size={15} /></button>
                            </td>
                          </tr>
                          {expandedStock === group.key ? (
                            <tr>
                              <td colSpan={10}>
                                <BrokerStockBreakdown group={group} />
                              </td>
                            </tr>
                          ) : null}
                        </Fragment>
                      ))}
                    </tbody>
                  </table>
                  {!stocks.length ? <EmptyState title="No consolidated stock holdings" detail="Equity statements imported from a broker will appear here." /> : null}
                </div>

                <h3 style={{ marginTop: 22 }}><PieChart size={16} /> Consolidated mutual fund schemes <span className="small-muted">({schemes.length} grouped by scheme name)</span></h3>
                <div className="table-wrap">
                  <table className="lt-table">
                    <thead>
                      <tr>
                        <th>Scheme</th><th>Category / plans</th><th className="right">Units</th><th className="right">Weighted avg NAV</th>
                        <th className="right">Invested</th><th className="right">Current value</th><th className="right">Unrealised P/L</th>
                        <th className="right">XIRR</th><th>Brokers</th><th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {schemes.map((group) => (
                        <Fragment key={group.scheme_key}>
                          <tr>
                            <td>
                              <strong>{group.scheme_label}</strong>
                              <small className="cell-sub">{group.scheme_codes.length ? `Scheme codes: ${group.scheme_codes.join(", ")}` : "No MFAPI scheme code matched"}</small>
                            </td>
                            <td>{(group.categories || []).join(", ") || "—"}<small className="cell-sub">{(group.plans || []).join(", ") || "Plan not specified"}</small></td>
                            <td className="right">{formatNumber(group.units, 3)}</td>
                            <td className="right">{formatNumber(group.weighted_avg_nav, 2)}</td>
                            <td className="right">{formatCurrency(group.invested_amount)}</td>
                            <td className="right">{formatCurrency(group.current_value)}</td>
                            <td className={`right ${group.unrealized_pnl >= 0 ? "positive" : "negative"}`}>{formatCurrency(group.unrealized_pnl)}</td>
                            <td className="right">{formatPercent(group.xirr_pct)}</td>
                            <td><span className={`badge tone-${group.broker_count > 1 ? "purple" : "slate"}`}>{group.broker_count} broker{group.broker_count === 1 ? "" : "s"} · {group.holding_count} row{group.holding_count === 1 ? "" : "s"}</span></td>
                            <td>
                              <button className="icon-button" title="Broker breakdown" onClick={() => setExpandedScheme(expandedScheme === group.scheme_key ? null : group.scheme_key)}><Search size={15} /></button>
                            </td>
                          </tr>
                          {expandedScheme === group.scheme_key ? (
                            <tr>
                              <td colSpan={10}>
                                <SchemeBreakdown group={group} />
                              </td>
                            </tr>
                          ) : null}
                        </Fragment>
                      ))}
                    </tbody>
                  </table>
                  {!schemes.length ? <EmptyState title="No consolidated mutual fund schemes" detail="Mutual fund statements imported from a broker, or manual mutual fund holdings, will appear here." /> : null}
                </div>
              </>
            ) : (
              <>
                <h3><Briefcase size={16} /> Broker-wise stock holdings <span className="small-muted">({brokerStocks.length} rows)</span></h3>
                <div className="table-wrap">
                  <table className="lt-table">
                    <thead>
                      <tr>
                        <th>Broker / account</th><th>Stock</th><th>ISIN / Sector</th><th className="right">Quantity</th>
                        <th className="right">Avg price</th><th className="right">Price</th><th className="right">Market value</th>
                        <th className="right">Unrealised P/L</th><th className="right">Weight</th><th>Valuation data</th>
                      </tr>
                    </thead>
                    <tbody>
                      {brokerStocks.map((item) => (
                        <tr key={item.id}>
                          <td><strong>{item.broker}</strong><small className="cell-sub">{item.broker_account_label || "—"}</small></td>
                          <td><strong>{item.symbol}</strong><small className="cell-sub">{item.company_name || "Company name unavailable"}</small></td>
                          <td>{item.isin || "—"}<small className="cell-sub">{item.sector}</small></td>
                          <td className="right">{formatNumber(item.quantity, 4)}</td>
                          <td className="right">{formatNumber(item.avg_price, 2)}</td>
                          <td className="right">{formatNumber(item.price, 2)}</td>
                          <td className="right">{formatCurrency(item.market_value)}</td>
                          <td className={`right ${(item.unrealized_pnl || 0) >= 0 ? "positive" : "negative"}`}>{formatCurrency(item.unrealized_pnl)}<small className="cell-sub">{formatPercent(item.unrealized_pnl_pct)}</small></td>
                          <td className="right">{item.weight_pct === null ? "—" : `${item.weight_pct.toFixed(1)}%`}</td>
                          <td>
                            <DataBadge dataType={item.quote?.data_type} isSimulated={item.quote?.is_simulated} isStale={item.quote?.is_stale} />
                            <small className="cell-sub">{item.statement_date ? `Statement ${formatDate(item.statement_date)}` : item.quote?.source}</small>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {!brokerStocks.length ? <EmptyState title="No broker-wise stock holdings" /> : null}
                </div>

                <h3 style={{ marginTop: 22 }}><PieChart size={16} /> Broker-wise mutual fund holdings <span className="small-muted">({funds.length} rows)</span></h3>
                <div className="table-wrap">
                  <table className="lt-table">
                    <thead>
                      <tr>
                        <th>Broker / account</th><th>Scheme</th><th>Folio (masked)</th><th>Plan / option</th>
                        <th className="right">Units</th><th className="right">Avg / current NAV</th><th className="right">Invested</th>
                        <th className="right">Current value</th><th className="right">P/L</th><th className="right">XIRR</th><th>Statement</th>
                      </tr>
                    </thead>
                    <tbody>
                      {funds.map((fund) => (
                        <tr key={fund.id}>
                          <td><strong>{fund.broker}</strong><small className="cell-sub">{fund.broker_account_label || "—"}</small></td>
                          <td><strong>{fund.scheme_name}</strong><small className="cell-sub">{fund.amc || "AMC unavailable"}</small></td>
                          <td>{fund.folio_masked || "—"}</td>
                          <td>{fund.plan_type || "—"}<small className="cell-sub">{fund.option_type || "—"}</small></td>
                          <td className="right">{formatNumber(fund.units, 3)}</td>
                          <td className="right">{formatNumber(fund.avg_nav, 2)} / {formatNumber(fund.current_nav, 2)}</td>
                          <td className="right">{formatCurrency(fund.invested_amount)}</td>
                          <td className="right">{formatCurrency(fund.current_value)}</td>
                          <td className={`right ${(fund.unrealized_pnl || 0) >= 0 ? "positive" : "negative"}`}>{formatCurrency(fund.unrealized_pnl)}<small className="cell-sub">{formatPercent(fund.absolute_return_pct)}</small></td>
                          <td className="right">{formatPercent(fund.xirr_pct)}<small className="cell-sub">{fund.reported_xirr !== null ? "Statement XIRR" : "Calculated"}</small></td>
                          <td>{fund.statement_date ? formatDate(fund.statement_date) : "—"}<small className="cell-sub">{fund.source || "—"}</small></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {!funds.length ? <EmptyState title="No broker-wise mutual fund holdings" /> : null}
                </div>
              </>
            )}
          </section>

          <section className="panel">
            <SectionHeader
              title="Import history"
              subtitle="Recent statements and their reconciliation summaries."
              action={<Link className="button ghost small" to="/broker-import">Open broker import <ArrowUpRight size={14} /></Link>}
            />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Uploaded</th><th>Broker / account</th><th>Type</th><th>Statement</th><th>File</th><th className="right">New</th><th className="right">Updated</th><th className="right">Missing</th><th className="right">Closed</th></tr>
                </thead>
                <tbody>
                  {data.import_history.map((item) => (
                    <tr key={item.id}>
                      <td>{formatDateTime(item.uploaded_at)}</td>
                      <td><strong>{item.broker_name}</strong><small className="cell-sub">{item.broker_account_label || "—"}</small></td>
                      <td>{item.investment_type.replace("_", " ")}</td>
                      <td>{formatDate(item.statement_date)}</td>
                      <td>{item.filename}</td>
                      <td className="right">{item.summary?.new_holdings ?? "—"}</td>
                      <td className="right">{item.summary?.existing_holdings ?? "—"}</td>
                      <td className="right">{item.summary?.missing_from_statement ?? "—"}</td>
                      <td className="right">{item.summary?.closed_positions ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!data.import_history.length ? <EmptyState title="No imports yet" detail="Import a broker statement to populate this history." /> : null}
            </div>
          </section>

          <section className="panel">
            <SectionHeader title="Continue the review" subtitle="Drill into the underlying modules." />
            <div className="wealth-cta-grid">
              <Link className="wealth-link-card" to="/broker-import"><strong>Import broker statement</strong><span>ICICI Direct, Zerodha, Groww, Angel One, Upstox, HDFC Securities</span></Link>
              <Link className="wealth-link-card" to="/dashboard"><strong>Equity Portfolio & manual holdings</strong><span>Add holdings manually, track realised gains and view portfolio KPIs</span></Link>
              <Link className="wealth-link-card" to="/mutual-funds"><strong>Mutual Fund Portfolio & Analysis</strong><span>{mf?.count ?? 0} fund rows across {(mf?.allocation.by_broker || []).length} broker/platform group(s)</span></Link>
              <Link className="wealth-link-card" to="/properties"><strong>Properties & Real Estate</strong><span>Multiple properties, ownership shares, valuation history and land details</span></Link>
              <Link className="wealth-link-card" to="/wealth"><strong>Financial Health Dashboard</strong><span>Net worth, allocation, ratios, reports and projections</span></Link>
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}

function BrokerStockBreakdown({ group }: { group: ConsolidatedStockGroup }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr><th>Broker / account</th><th>Broker symbol</th><th className="right">Quantity</th><th className="right">Avg price</th><th className="right">Invested</th><th className="right">Market value</th><th>Valuation</th><th>Statement date</th></tr>
        </thead>
        <tbody>
          {group.brokers.map((row) => (
            <tr key={row.id}>
              <td>{row.broker}<small className="cell-sub">{row.broker_account_label || "—"}</small></td>
              <td>{row.symbol || "—"}</td>
              <td className="right">{formatNumber(row.quantity, 4)}</td>
              <td className="right">{formatNumber(row.avg_price, 2)}</td>
              <td className="right">{formatCurrency(row.invested)}</td>
              <td className="right">{formatCurrency(row.market_value)}</td>
              <td>{row.valuation_source || row.data_type || "—"}</td>
              <td>{row.statement_date ? formatDate(row.statement_date) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SchemeBreakdown({ group }: { group: ConsolidatedMutualFundScheme }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr><th>Broker / account</th><th>Scheme name in record</th><th>Folio</th><th>Plan / option</th><th className="right">Units</th><th className="right">Invested</th><th className="right">Current value</th><th className="right">XIRR</th><th>Statement</th></tr>
        </thead>
        <tbody>
          {group.brokers.map((row) => (
            <tr key={row.fund_id}>
              <td>{row.broker}<small className="cell-sub">{row.broker_account_label || "—"}</small></td>
              <td>{row.scheme_name}</td>
              <td>{row.folio_masked || "—"}</td>
              <td>{row.plan_type || "—"}<small className="cell-sub">{row.option_type || "—"}</small></td>
              <td className="right">{formatNumber(row.units, 3)}</td>
              <td className="right">{formatCurrency(row.invested_amount)}</td>
              <td className="right">{formatCurrency(row.current_value)}</td>
              <td className="right">{formatPercent(row.xirr_pct)}</td>
              <td>{row.statement_date ? formatDate(row.statement_date) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
