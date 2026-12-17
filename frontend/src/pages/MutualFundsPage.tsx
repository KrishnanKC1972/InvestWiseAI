import { Fragment, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { Pencil, Plus, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import {
  ApiError,
  bulkDeleteMutualFunds,
  commitMutualFundImport,
  deleteMutualFund,
  formatCurrency,
  formatNumber,
  formatPercent,
  getMutualFunds,
  previewMutualFundImport,
  refreshMutualFundNav,
  saveMutualFund,
  searchMutualFunds,
} from "../api";
import type { MutualFundAnalysis, MutualFundDraft, MutualFundSummaryResponse } from "../types";
import { EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { FormField, FormGrid, MetricGrid, MetricTile } from "../components/forms";

interface FundForm {
  scheme_code: string;
  scheme_name: string;
  amc: string;
  category: string;
  plan_type: string;
  option_type: string;
  folio: string;
  units: string;
  avg_nav: string;
  current_nav: string;
  invested_amount: string;
  current_value: string;
  sip_amount: string;
  sip_frequency: string;
  purchase_date: string;
  expense_ratio: string;
  benchmark: string;
  fund_manager: string;
  exit_load_pct: string;
  holdings: string;
  notes: string;
}

const EMPTY_FORM: FundForm = {
  scheme_code: "", scheme_name: "", amc: "", category: "", plan_type: "", option_type: "",
  folio: "", units: "", avg_nav: "", current_nav: "", invested_amount: "", current_value: "",
  sip_amount: "", sip_frequency: "monthly", purchase_date: "", expense_ratio: "", benchmark: "",
  fund_manager: "", exit_load_pct: "", holdings: "", notes: "",
};

function toNum(value: string): number | null {
  if (value.trim() === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function s(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

function actionTone(action: string): string {
  if (action === "Continue" || action === "Increase SIP") return "green";
  if (action === "Reduce exposure" || action === "Switch/Review") return "red";
  return "amber";
}

export default function MutualFundsPage() {
  const [data, setData] = useState<MutualFundSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<MutualFundDraft[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [uploadKey, setUploadKey] = useState(0);
  const [form, setForm] = useState<FundForm>(EMPTY_FORM);
  const [editId, setEditId] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<{ scheme_code: string; scheme_name: string }[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const payload = await getMutualFunds();
      setData(payload);
      setSelected((current) => {
        const valid = new Set(payload.funds.map((fund) => fund.id));
        const next = new Set([...current].filter((id) => valid.has(id)));
        return next.size === current.size ? current : next;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load mutual funds.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  function setField<K extends keyof FundForm>(key: K, value: FundForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function handleFile(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await previewMutualFundImport(file);
      setDrafts(result.drafts);
      setWarnings(result.warnings || []);
      setMessage(`${result.count} row(s) extracted. Review and correct them before committing.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not parse the statement.");
    } finally {
      setBusy(false);
      setUploadKey((value) => value + 1);
    }
  }

  function updateDraft(index: number, field: keyof MutualFundDraft, value: string | number | null) {
    setDrafts((current) => current.map((draft, i) => (i === index ? { ...draft, [field]: value } : draft)));
  }

  function removeDraft(index: number) {
    setDrafts((current) => current.filter((_, i) => i !== index));
  }

  async function commitDrafts() {
    if (!drafts.length) return;
    setBusy(true);
    setError(null);
    try {
      const result = await commitMutualFundImport(drafts);
      setData(result.summary);
      setMessage(`Saved: ${result.created} created, ${result.updated} updated, ${result.skipped} skipped. Duplicate rows update the existing holding.`);
      setDrafts([]);
      setWarnings([]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the reviewed rows.");
    } finally {
      setBusy(false);
    }
  }

  function resetForm() {
    setForm(EMPTY_FORM);
    setEditId(null);
    setSearchResults([]);
    setSearchQuery("");
  }

  function openEdit(fund: MutualFundAnalysis) {
    setForm({
      scheme_code: fund.scheme_code || "", scheme_name: fund.scheme_name, amc: fund.amc || "",
      category: fund.category || "", plan_type: fund.plan_type || "", option_type: fund.option_type || "",
      folio: "", units: s(fund.units), avg_nav: s(fund.avg_nav), current_nav: s(fund.current_nav),
      invested_amount: s(fund.invested_amount), current_value: s(fund.current_value),
      sip_amount: s(fund.sip_amount), sip_frequency: fund.sip_frequency || "monthly",
      purchase_date: "", expense_ratio: s(fund.expense_ratio), benchmark: fund.benchmark || "",
      fund_manager: fund.fund_manager || "", exit_load_pct: s(fund.exit_load_pct), holdings: "", notes: "",
    });
    setEditId(fund.id);
    setShowForm(true);
  }

  async function submitForm(event: FormEvent) {
    event.preventDefault();
    if (!form.scheme_name.trim()) {
      setError("Scheme name is required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const payload = {
        scheme_code: form.scheme_code || null,
        scheme_name: form.scheme_name.trim(),
        amc: form.amc || null,
        category: form.category || null,
        plan_type: form.plan_type || null,
        option_type: form.option_type || null,
        folio: form.folio || null,
        units: toNum(form.units),
        avg_nav: toNum(form.avg_nav),
        current_nav: toNum(form.current_nav),
        invested_amount: toNum(form.invested_amount),
        current_value: toNum(form.current_value),
        sip_amount: toNum(form.sip_amount),
        sip_frequency: form.sip_frequency || null,
        purchase_date: form.purchase_date || null,
        expense_ratio: toNum(form.expense_ratio),
        benchmark: form.benchmark || null,
        fund_manager: form.fund_manager || null,
        exit_load_pct: toNum(form.exit_load_pct),
        holdings: form.holdings ? form.holdings.split(",").map((item) => item.trim()).filter(Boolean) : [],
        notes: form.notes || null,
      };
      await saveMutualFund(payload, editId || undefined);
      setMessage(editId ? "Holding updated." : "Holding saved. Duplicate scheme/folio rows update the existing holding.");
      resetForm();
      setShowForm(false);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the holding.");
    } finally {
      setBusy(false);
    }
  }

  async function removeFund(id: string) {
    if (!window.confirm("Delete this mutual fund holding? This cannot be undone.")) return;
    setBusy(true);
    try {
      await deleteMutualFund(id);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the holding.");
    } finally {
      setBusy(false);
    }
  }

  function fundIdsFor(fund: MutualFundAnalysis): string[] {
    return fund.fund_ids && fund.fund_ids.length ? fund.fund_ids : [fund.id];
  }

  function toggleSelected(fund: MutualFundAnalysis) {
    const ids = fundIdsFor(fund);
    setSelected((current) => {
      const next = new Set(current);
      const allOn = ids.every((id) => next.has(id));
      ids.forEach((id) => (allOn ? next.delete(id) : next.add(id)));
      return next;
    });
  }

  async function removeFundGroup(fund: MutualFundAnalysis) {
    const ids = fundIdsFor(fund);
    if (!window.confirm(`Delete all ${ids.length} broker/platform rows for ${fund.scheme_name}? This cannot be undone.`)) return;
    setBusy(true);
    try {
      await bulkDeleteMutualFunds(ids);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the holdings.");
    } finally {
      setBusy(false);
    }
  }

  const allSelected = Boolean(data && data.funds.length > 0 && data.funds.every((fund) => selected.has(fund.id)));

  function toggleAll() {
    if (!data?.funds.length) return;
    setSelected(allSelected ? new Set() : new Set(data.funds.map((fund) => fund.id)));
  }

  async function removeSelectedFunds() {
    const ids = Array.from(selected);
    if (!ids.length) return;
    if (!window.confirm(`Delete ${ids.length} selected mutual fund holding(s)? This cannot be undone.`)) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await bulkDeleteMutualFunds(ids);
      setMessage(result.message);
      setSelected(new Set());
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the selected holdings.");
    } finally {
      setBusy(false);
    }
  }

  async function refreshNav() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await refreshMutualFundNav();
      setData(result.summary);
      setMessage(`NAV refresh complete: ${result.updated} updated, ${result.failed} could not be refreshed (scheme code or MFAPI unavailable).`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not refresh NAVs.");
    } finally {
      setBusy(false);
    }
  }

  async function runSearch() {
    if (searchQuery.trim().length < 2) return;
    try {
      const result = await searchMutualFunds(searchQuery.trim());
      setSearchResults(result.results);
      if (!result.results.length) setMessage("No schemes found. Enter the scheme manually or try a different name.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Scheme search failed.");
    }
  }

  const summary = data?.summary;
  const uniqueFunds = data?.consolidated_funds ?? data?.funds ?? [];
  const rawFundById = new Map((data?.funds || []).map((fund) => [fund.id, fund]));

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Mutual funds</span>
          <h2>Mutual Funds Portfolio</h2>
          <p>
            Upload a CSV, Excel or PDF/CAS statement, review every extracted row, then analyse
            performance, expense ratios, overlap and suitability. Duplicate rows update the existing
            holding instead of creating a second record.
          </p>
        </div>
        <div className="form-actions">
          <Link className="button secondary" to="/broker-import">Import broker statement</Link>
          <button className="button secondary" onClick={refreshNav} disabled={busy || loading}>
            <RefreshCw size={16} /> Refresh NAVs
          </button>
          <button className="button" onClick={() => { resetForm(); setShowForm(true); }}>
            <Plus size={16} /> Add holding
          </button>
        </div>
      </section>

      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}
      {loading ? <Loading label="Analysing your mutual fund portfolio…" /> : null}

      {data && !loading ? (
        <>
          <MetricGrid>
            <MetricTile label="Total invested" value={formatCurrency(summary?.total_invested)} />
            <MetricTile label="Current value" value={formatCurrency(summary?.current_value)} tone="blue" />
            <MetricTile label="Unrealised P/L" value={formatCurrency(summary?.unrealized_pnl)} tone={(summary?.unrealized_pnl || 0) >= 0 ? "green" : "red"} />
            <MetricTile label="Absolute return" value={formatPercent(summary?.absolute_return_pct)} />
            <MetricTile label="XIRR" value={formatPercent(summary?.xirr_pct)} hint="Single invested amount at purchase date" />
            <MetricTile label="Monthly SIP" value={formatCurrency(summary?.sip_monthly)} />
            <MetricTile label="High-expense funds" value={summary?.high_expense_count ?? 0} tone={(summary?.high_expense_count || 0) > 0 ? "amber" : "green"} />
            <MetricTile label="Overlap flags" value={summary?.overlap_count ?? 0} tone={(summary?.overlap_count || 0) > 0 ? "amber" : "green"} />
            <MetricTile label="Without NAV history" value={summary?.nav_history_unavailable_count ?? 0} hint="Add a scheme code to fetch MFAPI/AMFI history" />
          </MetricGrid>

          <section className="panel">
            <SectionHeader title="Portfolio allocation" subtitle="By scheme category and plan type." />
            <div className="lt-detail-grid">
              <div>
                <h3>By category</h3>
                {data.allocation.by_category.map((item) => (
                  <div key={item.name} style={{ marginBottom: 10 }}>
                    <div className="row-between"><span>{item.name}</span><strong>{item.weight_pct.toFixed(1)}%</strong></div>
                    <div className="progress-bar"><span style={{ width: `${Math.min(100, item.weight_pct)}%` }} /></div>
                    <small className="small-muted">{formatCurrency(item.value)}</small>
                  </div>
                ))}
              </div>
              <div>
                <h3>Equity / debt / hybrid</h3>
                <MetricGrid>
                  <MetricTile label="Equity" value={`${data.allocation.equity_pct.toFixed(1)}%`} />
                  <MetricTile label="Debt / liquid" value={`${data.allocation.debt_pct.toFixed(1)}%`} />
                  <MetricTile label="Hybrid" value={`${data.allocation.hybrid_pct.toFixed(1)}%`} />
                  <MetricTile label="Other" value={`${data.allocation.other_pct.toFixed(1)}%`} />
                </MetricGrid>
                <h3>By plan</h3>
                {data.allocation.by_plan.map((item) => (
                  <div key={item.name} className="row-between"><span>{item.name}</span><strong>{item.weight_pct.toFixed(1)}%</strong></div>
                ))}
                <h3>By broker / platform</h3>
                {(data.allocation.by_broker || []).map((item) => (
                  <div key={item.name} className="row-between"><span>{item.name}</span><strong>{item.weight_pct.toFixed(1)}%</strong></div>
                ))}
                {(data.allocation.by_platform || []).filter((item) => item.name && item.name !== "Unknown").length ? (
                  <>
                    <h3>By broker account</h3>
                    {(data.allocation.by_platform || []).map((item) => (
                      <div key={item.name} className="row-between"><span>{item.name}</span><strong>{item.weight_pct.toFixed(1)}%</strong></div>
                    ))}
                  </>
                ) : null}
              </div>
            </div>
          </section>

          <section className="panel">
            <SectionHeader
              title="Upload mutual fund statement"
              subtitle="CSV, Excel or PDF/CAS — including Zerodha mutual-fund exports (Symbol, ISIN, Instrument Type, Quantity, Average Price, Previous Closing Price). Scheme codes are matched via MFAPI using the ISIN. Nothing is saved until you review and commit."
              action={<Upload size={18} />}
            />
            <input
              key={uploadKey}
              type="file"
              accept=".csv,.xlsx,.xls,.pdf"
              onChange={(event) => handleFile(event.target.files?.[0])}
              disabled={busy}
            />
            {busy ? <Loading label="Parsing statement…" /> : null}
            {warnings.map((warning) => <Notice key={warning} tone="warn">{warning}</Notice>)}
            {drafts.length ? (
              <>
                <div className="table-wrap">
                  <table className="draft-table">
                    <thead>
                      <tr>
                        <th>Status</th><th>Scheme name</th><th>ISIN</th><th>Scheme code</th><th>Folio (masked)</th><th>Units</th><th>Avg NAV</th>
                        <th>Current NAV</th><th>Invested</th><th>Current value</th><th>Category</th><th>Plan</th>
                        <th>Option</th><th>Purchase date</th><th>Expense %</th><th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {drafts.map((draft, index) => (
                        <tr key={`${draft.scheme_name}-${index}`}>
                          <td><span className={`badge tone-${draft.status === "new" ? "green" : "amber"}`}>{draft.status || "new"}</span></td>
                          <td><input value={draft.scheme_name || ""} onChange={(e) => updateDraft(index, "scheme_name", e.target.value)} /></td>
                          <td><input value={draft.isin || ""} onChange={(e) => updateDraft(index, "isin", e.target.value)} /></td>
                          <td><input value={draft.scheme_code || ""} onChange={(e) => updateDraft(index, "scheme_code", e.target.value)} placeholder="MFAPI code" /></td>
                          <td><input value={draft.folio_masked || ""} onChange={(e) => updateDraft(index, "folio_masked", e.target.value)} /></td>
                          <td><input type="number" value={s(draft.units)} onChange={(e) => updateDraft(index, "units", toNum(e.target.value))} /></td>
                          <td><input type="number" value={s(draft.avg_nav)} onChange={(e) => updateDraft(index, "avg_nav", toNum(e.target.value))} /></td>
                          <td><input type="number" value={s(draft.current_nav)} onChange={(e) => updateDraft(index, "current_nav", toNum(e.target.value))} /></td>
                          <td><input type="number" value={s(draft.invested_amount)} onChange={(e) => updateDraft(index, "invested_amount", toNum(e.target.value))} /></td>
                          <td><input type="number" value={s(draft.current_value)} onChange={(e) => updateDraft(index, "current_value", toNum(e.target.value))} /></td>
                          <td><input value={draft.category || ""} onChange={(e) => updateDraft(index, "category", e.target.value)} /></td>
                          <td><input value={draft.plan_type || ""} onChange={(e) => updateDraft(index, "plan_type", e.target.value)} /></td>
                          <td><input value={draft.option_type || ""} onChange={(e) => updateDraft(index, "option_type", e.target.value)} /></td>
                          <td><input value={draft.purchase_date || ""} onChange={(e) => updateDraft(index, "purchase_date", e.target.value)} placeholder="YYYY-MM-DD" /></td>
                          <td><input type="number" value={s(draft.expense_ratio)} onChange={(e) => updateDraft(index, "expense_ratio", toNum(e.target.value))} /></td>
                          <td><button className="icon-button" onClick={() => removeDraft(index)} title="Remove row"><Trash2 size={15} /></button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="form-actions">
                  <button className="button" onClick={commitDrafts} disabled={busy}>Save reviewed rows</button>
                  <button className="button ghost" onClick={() => { setDrafts([]); setWarnings([]); }} disabled={busy}>Discard</button>
                </div>
              </>
            ) : null}
          </section>

          {showForm ? (
            <section className="panel">
              <SectionHeader
                title={editId ? "Edit mutual fund holding" : "Add mutual fund holding"}
                subtitle="Leave a field blank if unavailable. A scheme code enables MFAPI/AMFI NAV history."
                action={<button className="button ghost small" onClick={() => { resetForm(); setShowForm(false); }}>Close</button>}
              />
              <form onSubmit={submitForm}>
                <FormGrid>
                  <FormField label="Search scheme (MFAPI)" hint="Optional; fills scheme code and name.">
                    <div className="row-gap">
                      <input value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="e.g. HDFC Flexi Cap" />
                      <button type="button" className="button ghost small" onClick={runSearch}><Search size={14} /></button>
                    </div>
                  </FormField>
                  <FormField label="Scheme code"><input value={form.scheme_code} onChange={(e) => setField("scheme_code", e.target.value)} /></FormField>
                  <FormField label="Scheme name *"><input required value={form.scheme_name} onChange={(e) => setField("scheme_name", e.target.value)} /></FormField>
                  <FormField label="AMC / fund house"><input value={form.amc} onChange={(e) => setField("amc", e.target.value)} /></FormField>
                  <FormField label="Category"><input value={form.category} onChange={(e) => setField("category", e.target.value)} placeholder="Large Cap / Flexi Cap / Debt..." /></FormField>
                  <FormField label="Plan"><select value={form.plan_type} onChange={(e) => setField("plan_type", e.target.value)}><option value="">Auto-detect</option><option>Direct</option><option>Regular</option></select></FormField>
                  <FormField label="Option"><select value={form.option_type} onChange={(e) => setField("option_type", e.target.value)}><option value="">Auto-detect</option><option>Growth</option><option>IDCW</option></select></FormField>
                  <FormField label="Folio number" hint="Stored masked + hashed; never stored in full."><input value={form.folio} onChange={(e) => setField("folio", e.target.value)} /></FormField>
                  <FormField label="Units"><input type="number" step="any" value={form.units} onChange={(e) => setField("units", e.target.value)} /></FormField>
                  <FormField label="Average purchase NAV"><input type="number" step="any" value={form.avg_nav} onChange={(e) => setField("avg_nav", e.target.value)} /></FormField>
                  <FormField label="Current NAV"><input type="number" step="any" value={form.current_nav} onChange={(e) => setField("current_nav", e.target.value)} /></FormField>
                  <FormField label="Invested amount"><input type="number" step="any" value={form.invested_amount} onChange={(e) => setField("invested_amount", e.target.value)} /></FormField>
                  <FormField label="Current value"><input type="number" step="any" value={form.current_value} onChange={(e) => setField("current_value", e.target.value)} /></FormField>
                  <FormField label="SIP amount"><input type="number" step="any" value={form.sip_amount} onChange={(e) => setField("sip_amount", e.target.value)} /></FormField>
                  <FormField label="SIP frequency"><select value={form.sip_frequency} onChange={(e) => setField("sip_frequency", e.target.value)}><option>monthly</option><option>quarterly</option><option>annual</option></select></FormField>
                  <FormField label="Purchase / SIP start date"><input type="date" value={form.purchase_date} onChange={(e) => setField("purchase_date", e.target.value)} /></FormField>
                  <FormField label="Expense ratio (%)"><input type="number" step="any" value={form.expense_ratio} onChange={(e) => setField("expense_ratio", e.target.value)} /></FormField>
                  <FormField label="Exit load (%)"><input type="number" step="any" value={form.exit_load_pct} onChange={(e) => setField("exit_load_pct", e.target.value)} /></FormField>
                  <FormField label="Benchmark"><input value={form.benchmark} onChange={(e) => setField("benchmark", e.target.value)} /></FormField>
                  <FormField label="Fund manager"><input value={form.fund_manager} onChange={(e) => setField("fund_manager", e.target.value)} /></FormField>
                  <FormField label="Top holdings (comma separated)" hint="Used only for overlap checks when provided."><input value={form.holdings} onChange={(e) => setField("holdings", e.target.value)} /></FormField>
                  <FormField label="Notes"><input value={form.notes} onChange={(e) => setField("notes", e.target.value)} /></FormField>
                </FormGrid>
                {searchResults.length ? (
                  <div className="row-gap" style={{ flexWrap: "wrap", marginBottom: 10 }}>
                    {searchResults.map((result) => (
                      <button
                        type="button"
                        key={result.scheme_code}
                        className="button ghost small"
                        onClick={() => { setField("scheme_code", result.scheme_code); setField("scheme_name", result.scheme_name); setSearchResults([]); }}
                      >
                        {result.scheme_code} · {result.scheme_name}
                      </button>
                    ))}
                  </div>
                ) : null}
                <div className="form-actions">
                  <button className="button" type="submit" disabled={busy}>{editId ? "Update holding" : "Save holding"}</button>
                  <button className="button ghost" type="button" onClick={() => { resetForm(); setShowForm(false); }}>Cancel</button>
                </div>
              </form>
            </section>
          ) : null}

          <section className="panel">
            <SectionHeader
              title="Holdings & analysis"
              subtitle="Unique schemes across broker/platform rows. Expand a scheme to view or edit its individual broker positions."
              action={
                <div className="row-gap">
                  {selected.size ? (
                    <button className="button danger small" onClick={removeSelectedFunds} disabled={busy}>
                      <Trash2 size={14} /> Delete selected ({selected.size})
                    </button>
                  ) : null}
                  <span className="badge tone-slate">
                    {uniqueFunds.length} unique fund(s) · {data.funds.length} broker row(s)
                  </span>
                </div>
              }
            />
            <div className="table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>
                      <input
                        type="checkbox"
                        checked={allSelected}
                        onChange={toggleAll}
                        aria-label="Select all mutual fund holdings"
                      />
                    </th>
                    <th>Scheme</th><th>Category / Plan</th><th>Units</th><th>Avg / Current NAV</th>
                    <th>Invested</th><th>Current</th><th>P/L</th><th>XIRR</th><th>3Y</th>
                    <th>Expense</th><th>Action</th><th></th>
                  </tr>
                </thead>
                <tbody>
                  {uniqueFunds.map((fund) => (
                    <Fragment key={fund.id}>
                      <tr>
                        <td>
                          <input
                            type="checkbox"
                            checked={fundIdsFor(fund).every((id) => selected.has(id))}
                            onChange={() => toggleSelected(fund)}
                            aria-label={`Select ${fund.scheme_name}`}
                          />
                        </td>
                        <td>
                          <strong>{fund.scheme_name}</strong>
                          <small className="cell-sub">
                            {(fund.broker_count && fund.broker_count > 1)
                              ? `${fund.broker_count} brokers/platforms · ${(fund.broker_rows || []).length} rows`
                              : `${fund.broker || "Manual"}${fund.broker_account_label ? ` / ${fund.broker_account_label}` : ""} · Folio ${fund.folio_masked || "—"}`}
                            {" "}· {fund.amc || "AMC unavailable"}
                          </small>
                          {(fund.broker_rows?.length || 0) > 1 ? (
                            <small className="cell-sub">
                              {fund.broker_rows?.map((row) => `${row.broker}${row.broker_account_label ? ` / ${row.broker_account_label}` : ""} (${formatNumber(row.units, 2)}u)`).join(" · ")}
                            </small>
                          ) : null}
                        </td>
                        <td>
                          <strong>{fund.scheme_name}</strong>
                          <small className="cell-sub">{fund.broker || "Manual"}{fund.broker_account_label ? ` / ${fund.broker_account_label}` : ""} · {fund.amc || "AMC unavailable"} · Folio {fund.folio_masked || "—"}</small>
                        </td>
                        <td>{fund.category || "—"}<small className="cell-sub">{fund.plan_type || "—"} · {fund.option_type || "—"}</small></td>
                        <td>{formatNumber(fund.units, 3)}</td>
                        <td>{formatNumber(fund.avg_nav, 2)} / {formatNumber(fund.current_nav, 2)}</td>
                        <td>{formatCurrency(fund.invested_amount)}</td>
                        <td>{formatCurrency(fund.current_value)}</td>
                        <td className={(fund.unrealized_pnl || 0) >= 0 ? "positive" : "negative"}>{formatCurrency(fund.unrealized_pnl)}<small className="cell-sub">{formatPercent(fund.absolute_return_pct)}</small></td>
                        <td>{formatPercent(fund.xirr_pct)}</td>
                        <td>{formatPercent(fund.returns["3y"])}</td>
                        <td>{fund.expense_ratio === null ? "—" : `${fund.expense_ratio.toFixed(2)}%`}{fund.expense_flag ? <span className="badge tone-amber">High</span> : null}</td>
                        <td><span className={`badge tone-${actionTone(fund.action)}`}>{fund.action}</span></td>
                        <td>
                          <div className="row-gap">
                            <button className="icon-button" title="Details" onClick={() => setExpandedId(expandedId === fund.id ? null : fund.id)}><Search size={15} /></button>
                            {fundIdsFor(fund).length === 1 ? (
                              <button className="icon-button" title="Edit" onClick={() => openEdit(fund)}><Pencil size={15} /></button>
                            ) : null}
                            {fundIdsFor(fund).length === 1 ? (
                              <button className="icon-button" title="Delete" onClick={() => removeFund(fund.id)}><Trash2 size={15} /></button>
                            ) : (
                              <button className="icon-button danger" title="Delete all broker rows for this scheme" onClick={() => removeFundGroup(fund)}><Trash2 size={15} /></button>
                            )}
                          </div>
                        </td>
                      </tr>
                      {expandedId === fund.id ? (
                        <tr>
                          <td colSpan={13}>
                            <div className="lt-detail-grid">
                              <div>
                                <h3>Why this action</h3>
                                <ul className="tight-list">{fund.rationale.map((item) => <li key={item}>{item}</li>)}</ul>
                                <p><strong>SIP:</strong> {fund.sip_action}</p>
                                <p><strong>Redemption:</strong> {fund.redemption_action}</p>
                                <p className="tiny">{fund.tax_note}</p>
                                {fund.overlaps.length ? <Notice tone="warn">Overlap: {fund.overlaps.join("; ")}</Notice> : null}
                                {(fund.broker_rows?.length || 0) > 0 ? (
                                  <>
                                    <h3>Broker / platform positions</h3>
                                    <div className="table-wrap">
                                      <table>
                                        <thead><tr><th>Broker / folio</th><th>Plan</th><th className="right">Units</th><th className="right">Invested</th><th className="right">Current</th><th /></tr></thead>
                                        <tbody>
                                          {fund.broker_rows?.map((row) => {
                                            const raw = rawFundById.get(row.fund_id);
                                            return (
                                              <tr key={row.fund_id}>
                                                <td>
                                                  <strong>{row.broker}{row.broker_account_label ? ` / ${row.broker_account_label}` : ""}</strong>
                                                  <small className="cell-sub">Folio {row.folio_masked || "—"}{row.statement_date ? ` · ${row.statement_date}` : ""}</small>
                                                </td>
                                                <td>{row.plan_type || "—"} / {row.option_type || "—"}</td>
                                                <td className="right">{formatNumber(row.units, 3)}</td>
                                                <td className="right">{formatCurrency(row.invested_amount)}</td>
                                                <td className="right">{formatCurrency(row.current_value)}</td>
                                                <td>
                                                  {raw ? (
                                                    <div className="row-gap">
                                                      <button className="icon-button" title="Edit broker row" onClick={() => openEdit(raw)}><Pencil size={14} /></button>
                                                      <button className="icon-button danger" title="Delete broker row" onClick={() => removeFund(raw.id)}><Trash2 size={14} /></button>
                                                    </div>
                                                  ) : null}
                                                </td>
                                              </tr>
                                            );
                                          })}
                                        </tbody>
                                      </table>
                                    </div>
                                  </>
                                ) : null}
                              </div>
                              <div>
                                <h3>Risk & data</h3>
                                <ul className="tight-list">
                                  <li>Suitability: {fund.suitability}</li>
                                  <li>Broker / platform: {fund.broker || "Manual"}{fund.broker_account_label ? ` / ${fund.broker_account_label}` : ""}{fund.statement_date ? ` · statement ${fund.statement_date}` : ""}</li>
                                  <li>NAV source: {fund.nav_source}</li>
                                  <li>XIRR basis: {fund.xirr_basis}{fund.reported_xirr !== null ? ` (statement XIRR: ${formatPercent(fund.reported_xirr)})` : ""}</li>
                                  <li>Volatility: {formatPercent(fund.risk_metrics.volatility_pct)} | Sharpe: {formatNumber(fund.risk_metrics.sharpe, 2)} | Sortino: {formatNumber(fund.risk_metrics.sortino, 2)}</li>
                                  <li>Max drawdown: {formatPercent(fund.risk_metrics.max_drawdown_pct)} | Rolling 3Y avg: {formatPercent(fund.risk_metrics.rolling_3y_avg)}</li>
                                  <li>Returns 1Y / 3Y / 5Y / 10Y: {formatPercent(fund.returns["1y"])} / {formatPercent(fund.returns["3y"])} / {formatPercent(fund.returns["5y"])} / {formatPercent(fund.returns["10y"])}</li>
                                  <li>{fund.benchmark_note}</li>
                                </ul>
                              </div>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  ))}
                </tbody>
              </table>
              {!uniqueFunds.length ? <EmptyState title="No mutual fund holdings yet" detail="Upload a statement or add a holding manually." /> : null}
            </div>
          </section>

          {data.consolidated_by_scheme?.length ? (
            <section className="panel">
              <SectionHeader
                title="Scheme-wise consolidated view"
                subtitle="The same scheme held through different brokers/platforms is grouped for reporting only; broker-wise and folio records remain separate."
                action={<Link className="button ghost small" to="/broker-portfolio">Open consolidated portfolio</Link>}
              />
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Scheme</th><th>Brokers</th><th className="right">Units</th><th className="right">Invested</th><th className="right">Current value</th><th className="right">Unrealised P/L</th><th className="right">XIRR</th></tr>
                  </thead>
                  <tbody>
                    {data.consolidated_by_scheme.map((group) => (
                      <tr key={group.scheme_key}>
                        <td><strong>{group.scheme_label}</strong><small className="cell-sub">{group.categories.join(", ") || "Category unavailable"}</small></td>
                        <td>{group.brokers.map((row) => `${row.broker}${row.broker_account_label ? ` / ${row.broker_account_label}` : ""}`).filter((value, index, array) => array.indexOf(value) === index).join(" · ")}</td>
                        <td className="right">{formatNumber(group.units, 3)}</td>
                        <td className="right">{formatCurrency(group.invested_amount)}</td>
                        <td className="right">{formatCurrency(group.current_value)}</td>
                        <td className={`right ${group.unrealized_pnl >= 0 ? "positive" : "negative"}`}>{formatCurrency(group.unrealized_pnl)}</td>
                        <td className="right">{formatPercent(group.xirr_pct)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          {data.recommendations.length ? (
            <section className="panel">
              <SectionHeader title="Recommendations" subtitle="Stopping a SIP and redeeming existing units are separate decisions." />
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Scheme</th><th>Action</th><th>Future SIP</th><th>Existing units</th><th>Reason</th></tr></thead>
                  <tbody>
                    {data.recommendations.map((rec) => (
                      <tr key={rec.id}>
                        <td>{rec.scheme_name}</td>
                        <td><span className={`badge tone-${actionTone(rec.action)}`}>{rec.action}</span></td>
                        <td>{rec.sip_action}</td>
                        <td>{rec.redemption_action}</td>
                        <td>{rec.rationale.slice(0, 2).join(" ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          <section className="panel">
            <SectionHeader title="Methodology & notes" subtitle="How the mutual fund analysis is produced." />
            <ul className="tight-list">{data.notes.map((note) => <li key={note}>{note}</li>)}</ul>
            <p className="tiny">{data.disclaimer}</p>
          </section>
        </>
      ) : null}
    </div>
  );
}
