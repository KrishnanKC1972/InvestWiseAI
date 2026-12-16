import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  Download,
  FileSpreadsheet,
  Plus,
  RefreshCw,
  Scissors,
  Trash2,
  X,
} from "lucide-react";
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import {
  ApiError,
  bulkDeleteHoldings,
  formatCurrency,
  formatDate,
  formatPercent,
  http,
} from "../api";
import {
  DataBadge,
  EmptyState,
  ErrorBanner,
  Loading,
  Notice,
  SectionHeader,
  Stat,
} from "../components/ui";
import type { HoldingItem, Portfolio } from "../types";

const COLORS = ["#4fd1c5", "#60a5fa", "#fbbf24", "#a78bfa", "#f472b6", "#34d399", "#fb923c", "#f87171"];

const EMPTY_FORM = {
  symbol: "",
  exchange: "NSE",
  quantity: "",
  avg_price: "",
  purchase_date: new Date().toISOString().slice(0, 10),
  sector: "",
};

export default function PortfolioPage() {
  const [data, setData] = useState<Portfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [busy, setBusy] = useState(false);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [replaceExisting, setReplaceExisting] = useState(true);
  const [sellHolding, setSellHolding] = useState<HoldingItem | null>(null);
  const [sellForm, setSellForm] = useState({ quantity: "", sale_price: "", sale_date: new Date().toISOString().slice(0, 10) });
  const [selected, setSelected] = useState<Set<string>>(new Set());

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const payload = await http.get<Portfolio>("/api/portfolio");
      setData(payload);
      setSelected((current) => {
        const valid = new Set(payload.items.map((item) => item.id));
        const next = new Set([...current].filter((id) => valid.has(id)));
        return next.size === current.size ? current : next;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load portfolio.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const stockAllocation = useMemo(() => {
    return (data?.items || [])
      .filter((item) => item.market_value !== null)
      .map((item) => ({ name: item.symbol, value: item.market_value || 0 }))
      .sort((a, b) => b.value - a.value);
  }, [data]);

  async function addHolding(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await http.post("/api/portfolio/holdings", {
        symbol: form.symbol,
        exchange: form.exchange,
        quantity: Number(form.quantity),
        avg_price: Number(form.avg_price),
        purchase_date: form.purchase_date || undefined,
        sector: form.sector || undefined,
      });
      setNotice(`${form.symbol.toUpperCase()} added to your portfolio.`);
      setForm({ ...EMPTY_FORM, exchange: form.exchange });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add the holding.");
    } finally {
      setBusy(false);
    }
  }

  async function importCsv(event: FormEvent) {
    event.preventDefault();
    if (!importFile) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await http.upload<
        Portfolio & {
          import_summary: {
            created: number;
            updated?: number;
            merged: number;
            skipped?: number;
            sheet?: string | null;
            mode?: string;
            warnings?: string[];
          };
        }
      >("/api/portfolio/import", importFile, {
        replace_existing: String(replaceExisting),
      });
      const summary = result.import_summary;
      setNotice(
        [
          `Import complete${summary.sheet ? ` from '${summary.sheet}'` : ""}: ` +
            `${summary.created} created, ${summary.updated || 0} updated, ${summary.merged} merged` +
            (summary.skipped ? `, ${summary.skipped} skipped` : "") + ".",
          ...(summary.warnings || []),
        ].join(" "),
      );
      setImportFile(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not import the file.");
    } finally {
      setBusy(false);
    }
  }

  async function removeHolding(holding: HoldingItem) {
    if (!window.confirm(`Remove ${holding.symbol} from your portfolio?`)) return;
    setError(null);
    try {
      await http.delete(`/api/portfolio/holdings/${holding.id}`);
      setNotice(`${holding.symbol} removed.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not remove the holding.");
    }
  }

  function toggleSelected(id: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const allSelected = Boolean(data && data.items.length > 0 && data.items.every((item) => selected.has(item.id)));

  function toggleAll() {
    if (!data?.items.length) return;
    setSelected(allSelected ? new Set() : new Set(data.items.map((item) => item.id)));
  }

  async function removeSelectedHoldings() {
    const ids = Array.from(selected);
    if (!ids.length) return;
    if (!window.confirm(`Delete ${ids.length} selected holding(s)? This cannot be undone.`)) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await bulkDeleteHoldings(ids);
      setNotice(result.message);
      setSelected(new Set());
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the selected holdings.");
    } finally {
      setBusy(false);
    }
  }

  async function submitSale(event: FormEvent) {
    event.preventDefault();
    if (!sellHolding) return;
    setBusy(true);
    setError(null);
    try {
      const result = await http.post<{ realized_gain: { realized_pnl: number }; remaining_quantity: number }>(
        `/api/portfolio/holdings/${sellHolding.id}/sell`,
        {
          quantity: Number(sellForm.quantity),
          sale_price: Number(sellForm.sale_price),
          sale_date: sellForm.sale_date || undefined,
        },
      );
      setNotice(
        `Sale recorded: realised P/L ${formatCurrency(result.realized_gain.realized_pnl)}. ` +
        `Remaining quantity: ${result.remaining_quantity}. No trade was executed.`,
      );
      setSellHolding(null);
      setSellForm({ quantity: "", sale_price: "", sale_date: new Date().toISOString().slice(0, 10) });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not record the sale.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <Loading label="Valuing your holdings…" />;
  if (!data) return <ErrorBanner message={error || "Portfolio unavailable"} />;

  return (
    <div className="page-stack">
      <ErrorBanner message={error} />
      {notice ? <div className="alert alert-success">{notice}</div> : null}

      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Portfolio ledger</span>
          <h2>Holdings, cost basis and risk concentration.</h2>
          <p>Market values use labelled quotes; unpriced holdings are excluded from totals rather than estimated.</p>
        </div>
        <div className="form-actions">
          <Link className="button" to="/broker-import">Import broker statement</Link>
          <Link className="button secondary" to="/broker-portfolio">Consolidated portfolio</Link>
          <button className="button ghost" onClick={load}>
            <RefreshCw size={16} /> Refresh
          </button>
        </div>
      </section>

      <section className="stat-grid">
        <Stat label="Market value" value={formatCurrency(data.summary.total_market_value)} sub={`${data.summary.coverage_pct}% price coverage`} />
        <Stat label="Invested" value={formatCurrency(data.summary.total_invested)} sub={`${data.summary.holdings_count} holdings`} />
        <Stat
          label="Unrealised P/L"
          value={formatCurrency(data.summary.unrealized_pnl)}
          sub={formatPercent(data.summary.unrealized_pnl_pct)}
          tone={(data.summary.unrealized_pnl || 0) >= 0 ? "positive" : "negative"}
        />
        <Stat
          label="Realised P/L"
          value={formatCurrency(data.summary.realized_pnl || 0)}
          sub={`Total P/L ${formatCurrency(data.summary.total_pnl)}`}
        />
        <Stat label="Day change" value={formatCurrency(data.summary.day_change_value)} sub="Based on available quote changes" />
        <Stat
          label="Concentration"
          value={data.concentration.level}
          sub={`HHI ${data.concentration.hhi ?? "—"} · top ${data.concentration.top_holding_pct ?? "—"}%`}
          tone={data.concentration.level === "High" ? "warn" : "default"}
        />
      </section>

      {data.concentration.warnings.length ? (
        <Notice tone="warn">
          <strong>Concentration warnings</strong>
          <ul className="tight-list">
            {data.concentration.warnings.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
        </Notice>
      ) : null}

      <section className="grid-2">
        <div className="panel">
          <SectionHeader title="Add a holding" subtitle="Manual entry. No trade is executed." />
          <form className="form-grid" onSubmit={addHolding}>
            <label>
              <span>Symbol</span>
              <input
                value={form.symbol}
                onChange={(event) => setForm({ ...form, symbol: event.target.value.toUpperCase() })}
                placeholder="RELIANCE"
                required
              />
            </label>
            <label>
              <span>Exchange</span>
              <select value={form.exchange} onChange={(event) => setForm({ ...form, exchange: event.target.value })}>
                <option value="NSE">NSE</option>
                <option value="BSE">BSE</option>
              </select>
            </label>
            <label>
              <span>Quantity</span>
              <input
                type="number"
                min="0.0001"
                step="any"
                value={form.quantity}
                onChange={(event) => setForm({ ...form, quantity: event.target.value })}
                required
              />
            </label>
            <label>
              <span>Average price (INR)</span>
              <input
                type="number"
                min="0.01"
                step="any"
                value={form.avg_price}
                onChange={(event) => setForm({ ...form, avg_price: event.target.value })}
                required
              />
            </label>
            <label>
              <span>Purchase date</span>
              <input
                type="date"
                value={form.purchase_date}
                onChange={(event) => setForm({ ...form, purchase_date: event.target.value })}
              />
            </label>
            <label>
              <span>Sector (optional)</span>
              <input
                value={form.sector}
                onChange={(event) => setForm({ ...form, sector: event.target.value })}
                placeholder="Auto-detected"
              />
            </label>
            <div className="form-actions span-2">
              <button className="button primary" type="submit" disabled={busy}>
                <Plus size={16} /> Add holding
              </button>
            </div>
          </form>

          <div className="divider"><span>bulk import</span></div>
          <form className="form-stack" onSubmit={importCsv}>
            <label className="file-drop">
              <FileSpreadsheet size={20} />
              <span>{importFile ? importFile.name : "Choose CSV or Zerodha Excel holdings file"}</span>
              <input
                type="file"
                accept=".csv,.xlsx,.xls"
                onChange={(event) => setImportFile(event.target.files?.[0] || null)}
              />
            </label>
            <p className="muted tiny">
              Zerodha supported: the <strong>Equity</strong> sheet or a <strong>Combined</strong> sheet with
              columns Symbol, Quantity Available and Average Price. Standard CSVs use symbol, quantity and
              avg_price (or purchase_price). Mutual-fund and hybrid rows are skipped.
            </p>
            <label className="check-row">
              <input
                type="checkbox"
                checked={replaceExisting}
                onChange={(event) => setReplaceExisting(event.target.checked)}
              />
              <span>Replace matching holdings with this snapshot (recommended for broker exports)</span>
            </label>
            <p className="muted tiny">
              Unchecked, matching symbols are merged at weighted-average cost, which is useful for a file of
              additional purchases but can double quantities if you re-upload the same snapshot.
            </p>
            <button className="button secondary" type="submit" disabled={!importFile || busy}>
              <Download size={16} /> Import holdings
            </button>
          </form>
        </div>

        <div className="panel">
          <SectionHeader title="Allocation" subtitle={data.allocation.note} />
          {stockAllocation.length ? (
            <div className="chart-row">
              <div className="chart-box">
                <ResponsiveContainer width="100%" height={250}>
                  <PieChart>
                    <Pie data={stockAllocation} dataKey="value" nameKey="name" innerRadius={54} outerRadius={92} paddingAngle={2} stroke="none">
                      {stockAllocation.map((entry, index) => (
                        <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip
                      formatter={(value) => formatCurrency(Number(value))}
                      contentStyle={{ background: "#0b1a2c", border: "1px solid #223a55", borderRadius: 12 }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="legend-list">
                {data.allocation.by_sector.map((sector, index) => (
                  <div className="legend-item" key={sector.sector}>
                    <span className="legend-dot" style={{ background: COLORS[index % COLORS.length] }} />
                    <span>{sector.sector}</span>
                    <strong>{formatPercent(sector.weight_pct, 1)}</strong>
                  </div>
                ))}
              </div>
            </div>
          ) : <EmptyState title="No priced holdings yet" />}

          <div className="benchmark-box">
            <div>
              <span>Benchmark context</span>
              <strong>{data.benchmark.benchmark || "NIFTY 50"}</strong>
            </div>
            {data.benchmark.available ? (
              <>
                <div><span>1Y benchmark</span><strong>{formatPercent(data.benchmark.benchmark_return_pct)}</strong></div>
                <div><span>Your unrealised return</span><strong>{formatPercent(data.benchmark.portfolio_return_pct)}</strong></div>
                <div><span>Difference</span><strong>{formatPercent(data.benchmark.difference_pct)}</strong></div>
              </>
            ) : <p className="muted">Benchmark unavailable.</p>}
            <p className="muted tiny">{data.benchmark.note}</p>
            {data.benchmark.is_simulated ? <DataBadge dataType="simulated" /> : null}
          </div>
        </div>
      </section>

      <section className="panel">
        <SectionHeader
          title="Holdings"
          subtitle="Click a symbol for fundamentals, risk findings and research evidence."
          action={
            <div className="row-gap">
              {selected.size ? (
                <button className="button danger small" onClick={removeSelectedHoldings} disabled={busy}>
                  <Trash2 size={14} /> Delete selected ({selected.size})
                </button>
              ) : null}
              <span className="badge tone-slate">{data.items.length} positions</span>
            </div>
          }
        />
        {data.items.length ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>
                    <input
                      type="checkbox"
                      checked={allSelected}
                      onChange={toggleAll}
                      aria-label="Select all holdings"
                    />
                  </th>
                  <th>Stock</th>
                  <th>Sector</th>
                  <th className="right">Qty</th>
                  <th className="right">Avg cost</th>
                  <th className="right">Price</th>
                  <th className="right">Value</th>
                  <th className="right">P/L</th>
                  <th>Data</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.items.map((holding) => (
                  <tr key={holding.id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={selected.has(holding.id)}
                        onChange={() => toggleSelected(holding.id)}
                        aria-label={`Select ${holding.symbol}`}
                      />
                    </td>
                    <td>
                      <Link className="stock-link" to={`/stock/${holding.symbol}?exchange=${holding.exchange}`}>
                        {holding.symbol} <ArrowUpRight size={13} />
                      </Link>
                      <small className="cell-sub">{holding.company_name ? `${holding.company_name} · ` : ""}{holding.broker || "Manual"}{holding.broker_account_label ? ` / ${holding.broker_account_label}` : ""}{holding.statement_date ? ` · statement ${formatDate(holding.statement_date)}` : ""}</small>
                    </td>
                    <td>{holding.sector}</td>
                    <td className="right">{holding.quantity.toLocaleString("en-IN")}</td>
                    <td className="right">{formatCurrency(holding.avg_price)}</td>
                    <td className="right">{holding.price !== null ? formatCurrency(holding.price) : "—"}</td>
                    <td className="right">{formatCurrency(holding.market_value)}</td>
                    <td className={`right ${(holding.unrealized_pnl_pct || 0) >= 0 ? "positive" : "negative"}`}>
                      {formatPercent(holding.unrealized_pnl_pct)}
                      <small className="cell-sub">{formatCurrency(holding.unrealized_pnl)}</small>
                    </td>
                    <td><DataBadge dataType={holding.quote.data_type} isStale={holding.quote.is_stale} /></td>
                    <td>
                      <div className="row-actions">
                        <button className="icon-button" onClick={() => setSellHolding(holding)} title="Record a sale">
                          <Scissors size={15} />
                        </button>
                        <button className="icon-button danger" onClick={() => removeHolding(holding)} title="Delete holding">
                          <Trash2 size={15} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No holdings yet" detail="Add a holding above or import a file." />
        )}
      </section>

      <section className="panel">
        <SectionHeader
          title="Realised gains"
          subtitle="User-confirmed sale records. The application never executes trades."
          action={<span className="badge tone-slate">{data.realized_gains?.length || 0} records</span>}
        />
        {data.realized_gains?.length ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Stock</th><th>Sale date</th><th className="right">Qty</th>
                  <th className="right">Cost</th><th className="right">Sale price</th><th className="right">Realised P/L</th>
                </tr>
              </thead>
              <tbody>
                {data.realized_gains.map((gain) => (
                  <tr key={gain.id}>
                    <td>{gain.symbol}</td>
                    <td>{formatDate(gain.sale_date)}</td>
                    <td className="right">{gain.quantity}</td>
                    <td className="right">{formatCurrency(gain.avg_price)}</td>
                    <td className="right">{formatCurrency(gain.sale_price)}</td>
                    <td className={`right ${gain.realized_pnl >= 0 ? "positive" : "negative"}`}>
                      {formatCurrency(gain.realized_pnl)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title="No realised gains recorded" />}
      </section>

      {sellHolding ? (
        <div className="modal-backdrop" onClick={() => setSellHolding(null)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-head">
              <div>
                <span className="eyebrow">Record a sale</span>
                <h3>{sellHolding.symbol}</h3>
                <p>Holding: {sellHolding.quantity} shares at {formatCurrency(sellHolding.avg_price)} average cost.</p>
              </div>
              <button className="icon-button" onClick={() => setSellHolding(null)}><X size={18} /></button>
            </div>
            <form className="form-stack" onSubmit={submitSale}>
              <label>
                <span>Quantity sold</span>
                <input
                  type="number" min="0.0001" max={sellHolding.quantity} step="any"
                  value={sellForm.quantity}
                  onChange={(event) => setSellForm({ ...sellForm, quantity: event.target.value })}
                  required
                />
              </label>
              <label>
                <span>Sale price (INR)</span>
                <input
                  type="number" min="0.01" step="any"
                  value={sellForm.sale_price}
                  onChange={(event) => setSellForm({ ...sellForm, sale_price: event.target.value })}
                  required
                />
              </label>
              <label>
                <span>Sale date</span>
                <input
                  type="date" value={sellForm.sale_date}
                  onChange={(event) => setSellForm({ ...sellForm, sale_date: event.target.value })}
                />
              </label>
              <div className="alert alert-warn">
                This only records a transaction you already completed with your broker. It does not place an order.
              </div>
              <div className="form-actions">
                <button type="button" className="button ghost" onClick={() => setSellHolding(null)}>Cancel</button>
                <button type="submit" className="button primary" disabled={busy}>Record sale</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  );
}
