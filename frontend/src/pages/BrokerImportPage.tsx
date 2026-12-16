import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Download, FileSpreadsheet, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import {
  ApiError,
  commitBrokerImport,
  downloadFile,
  formatCurrency,
  formatDate,
  formatDateTime,
  formatNumber,
  getBrokerAccounts,
  getBrokerImport,
  getBrokerImportHistory,
  getBrokers,
  previewBrokerImport,
} from "../api";
import type {
  BrokerAccount,
  BrokerImportRecord,
  BrokerImportResult,
  BrokerInfo,
  BrokerMFDraft,
  BrokerPreview,
  StockDraft,
} from "../types";
import { EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { FormField, FormGrid, MetricGrid, MetricTile } from "../components/forms";

function toNum(value: number | string | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function s(value: number | string | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function statusTone(status: string): string {
  if (status === "new") return "green";
  if (status === "existing" || status === "updated") return "blue";
  if (status === "invalid") return "red";
  return "amber";
}

export default function BrokerImportPage() {
  const [brokers, setBrokers] = useState<BrokerInfo[]>([]);
  const [accounts, setAccounts] = useState<BrokerAccount[]>([]);
  const [history, setHistory] = useState<BrokerImportRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const [brokerCode, setBrokerCode] = useState("icici");
  const [investmentType, setInvestmentType] = useState("both");
  const [accountLabel, setAccountLabel] = useState("Primary");
  const [accountIdentifier, setAccountIdentifier] = useState("");
  const [statementDate, setStatementDate] = useState(today());
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<BrokerPreview | null>(null);
  const [previewFilename, setPreviewFilename] = useState("");
  const [previewIdentifier, setPreviewIdentifier] = useState<string | null>(null);
  const [closeMissing, setCloseMissing] = useState(false);
  const [allowDuplicate, setAllowDuplicate] = useState(false);
  const [result, setResult] = useState<BrokerImportResult | null>(null);
  const [uploadKey, setUploadKey] = useState(0);
  const [historyDetail, setHistoryDetail] = useState<BrokerImportRecord | null>(null);

  async function loadMeta() {
    try {
      const [brokerResult, accountResult, historyResult] = await Promise.all([
        getBrokers(),
        getBrokerAccounts(),
        getBrokerImportHistory(),
      ]);
      setBrokers(brokerResult.brokers);
      setAccounts(accountResult.accounts);
      setHistory(historyResult.imports);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load broker settings and import history.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadMeta();
  }, []);

  const selectedBroker = brokers.find((item) => item.code === brokerCode) || null;
  const suggestedAccounts = accounts.filter((item) => item.broker_code === brokerCode);

  function chooseBroker(code: string) {
    setBrokerCode(code);
    setPreview(null);
    setResult(null);
    setCloseMissing(false);
    const first = accounts.find((item) => item.broker_code === code);
    setAccountLabel(first?.account_label || "Primary");
  }

  async function handlePreview(event: FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("Choose a broker statement file first.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    setResult(null);
    try {
      const fields: Record<string, string> = {
        broker: brokerCode,
        investment_type: investmentType,
        statement_date: statementDate,
        broker_account_label: accountLabel.trim() || "Primary",
      };
      if (accountIdentifier.trim()) fields.broker_account_identifier = accountIdentifier.trim();
      const response = await previewBrokerImport(file, fields);
      setPreview(response);
      setPreviewFilename(file.name);
      setPreviewIdentifier(accountIdentifier.trim() || null);
      setCloseMissing(false);
      setAllowDuplicate(false);
      setMessage(
        response.duplicate_statement
          ? "This exact statement was already imported for this broker account. Review the warning below before doing anything else."
          : "Preview ready. Nothing has been saved — review every row and missing-position warning before confirming.",
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not parse the statement.");
    } finally {
      setBusy(false);
      setUploadKey((value) => value + 1);
    }
  }

  function discardPreview() {
    setPreview(null);
    setPreviewFilename("");
    setPreviewIdentifier(null);
    setCloseMissing(false);
    setAllowDuplicate(false);
    setFile(null);
    setError(null);
    setMessage(null);
    setUploadKey((value) => value + 1);
  }

  function updateStock(index: number, field: keyof StockDraft, value: number | string | boolean | null) {
    setPreview((current) => current ? {
      ...current,
      stock_drafts: current.stock_drafts.map((draft, i) => (i === index ? { ...draft, [field]: value } : draft)),
    } : current);
  }

  function updateMf(index: number, field: keyof BrokerMFDraft, value: number | string | null) {
    setPreview((current) => current ? {
      ...current,
      mf_drafts: current.mf_drafts.map((draft, i) => (i === index ? { ...draft, [field]: value } : draft)),
    } : current);
  }

  function updateTx(index: number, field: string, value: number | string | null) {
    setPreview((current) => current ? {
      ...current,
      transaction_drafts: current.transaction_drafts.map((draft, i) => (i === index ? { ...draft, [field]: value } : draft)),
    } : current);
  }

  function removeTx(index: number) {
    setPreview((current) => current ? { ...current, transaction_drafts: current.transaction_drafts.filter((_, i) => i !== index) } : current);
  }

  function removeStock(index: number) {
    setPreview((current) => current ? { ...current, stock_drafts: current.stock_drafts.filter((_, i) => i !== index) } : current);
  }

  function removeMf(index: number) {
    setPreview((current) => current ? { ...current, mf_drafts: current.mf_drafts.filter((_, i) => i !== index) } : current);
  }

  async function commit() {
    if (!preview) return;
    if (preview.duplicate_statement && !allowDuplicate) {
      setError("This exact statement was already imported. Tick the re-import override or change the file or account before importing.");
      return;
    }
    if (preview.duplicate_statement && allowDuplicate) {
      const confirmed = window.confirm(
        "This statement was already imported for this broker account. Re-import it and overwrite matching holdings?",
      );
      if (!confirmed) return;
    }
    if (closeMissing && preview.missing_from_statement.length) {
      const confirmed = window.confirm(
        "You are confirming this statement is a complete snapshot. Existing holdings absent from it will be closed. Continue?",
      );
      if (!confirmed) return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const response = await commitBrokerImport({
        broker: preview.broker.code,
        investment_type: preview.investment_type,
        broker_account_label: preview.broker_account.label,
        broker_account_identifier: previewIdentifier,
        statement_date: preview.statement_date,
        file_hash: preview.file_hash,
        filename: previewFilename,
        detected_format: preview.detected_format,
        stock_drafts: preview.stock_drafts,
        mf_drafts: preview.mf_drafts,
        transaction_drafts: preview.transaction_drafts,
        warnings: preview.warnings,
        close_missing: closeMissing && preview.missing_from_statement.length > 0,
        allow_duplicate: preview.duplicate_statement && allowDuplicate,
      });
      setResult(response);
      setPreview(null);
      setFile(null);
      setPreviewFilename("");
      setPreviewIdentifier(null);
      setCloseMissing(false);
      setAllowDuplicate(false);
      setMessage("Statement imported. Broker-wise holdings and consolidated views have been updated.");
      setUploadKey((value) => value + 1);
      await loadMeta();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not commit the import.");
    } finally {
      setBusy(false);
    }
  }

  async function openHistoryDetail(importId: string) {
    if (historyDetail?.id === importId) {
      setHistoryDetail(null);
      return;
    }
    setError(null);
    try {
      const detail = await getBrokerImport(importId);
      setHistoryDetail(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the import detail.");
    }
  }

  async function downloadOriginal(importId: string, filename: string) {
    setError(null);
    try {
      await downloadFile(`/api/broker-imports/${importId}/original`, filename || "statement");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not download the original statement.");
    }
  }

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Multi-broker import</span>
          <h2>Import Broker Statements</h2>
          <p>
            Upload a stock or mutual-fund statement from ICICI Direct, Zerodha, Groww, Angel One,
            Upstox, HDFC Securities or another broker. Parse and review before saving: broker-wise
            holdings stay separate, duplicate statements are blocked, and missing positions are
            never assumed to be sold.
          </p>
        </div>
        <div className="form-actions">
          <Link className="button secondary" to="/broker-portfolio">Consolidated portfolio <ArrowUpRight size={16} /></Link>
        </div>
      </section>

      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}
      {loading ? <Loading label="Loading brokers and accounts…" /> : null}

      <section className="panel">
        <SectionHeader
          title="1. Select broker and statement"
          subtitle="CSV, Excel, TXT or PDF. For ICICI Direct choose Equity for the stock export and Mutual funds for the MF statement. The format is previewed and never auto-committed."
          action={<Upload size={18} />}
        />
        <form onSubmit={handlePreview}>
          <FormGrid>
            <FormField label="Broker *">
              <select value={brokerCode} onChange={(e) => chooseBroker(e.target.value)} disabled={Boolean(preview) || busy}>
                {brokers.map((broker) => (
                  <option key={broker.code} value={broker.code}>
                    {broker.name}{broker.format_verified ? " · verified format" : " · best-effort format"}
                  </option>
                ))}
              </select>
            </FormField>
            <FormField label="Investment type *">
              <select value={investmentType} onChange={(e) => setInvestmentType(e.target.value)} disabled={Boolean(preview) || busy}>
                <option value="both">Stocks + mutual funds</option>
                <option value="equity">Equity / stocks only</option>
                <option value="mutual_funds">Mutual funds only</option>
              </select>
            </FormField>
            <FormField label="Broker account label" hint="Use a different label for each demat / folio group. Same label + same file is treated as a duplicate import.">
              <input
                list="broker-account-suggestions"
                value={accountLabel}
                onChange={(e) => setAccountLabel(e.target.value)}
                disabled={Boolean(preview) || busy}
                placeholder="Primary"
              />
              <datalist id="broker-account-suggestions">
                {suggestedAccounts.map((account) => <option key={account.id} value={account.account_label} />)}
              </datalist>
            </FormField>
            <FormField label="Account identifier (optional)" hint="Client code / demat / folio. Stored masked and hashed.">
              <input value={accountIdentifier} onChange={(e) => setAccountIdentifier(e.target.value)} disabled={Boolean(preview) || busy} placeholder="e.g. MFK166" />
            </FormField>
            <FormField label="Statement date">
              <input type="date" value={statementDate} onChange={(e) => setStatementDate(e.target.value)} disabled={Boolean(preview) || busy} />
            </FormField>
            <FormField label="Statement file *" hint="Maximum 10 MB. Supported: .csv, .xlsx, .xls, .txt, .pdf. Files use the selected broker's parser; PDF support is best-effort.">
              <input
                key={uploadKey}
                type="file"
                accept=".csv,.xlsx,.xls,.txt,.pdf"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                disabled={Boolean(preview) || busy}
              />
            </FormField>
          </FormGrid>
          {selectedBroker ? (
            <p className="small-muted">
              <strong>{selectedBroker.name}</strong> — {selectedBroker.notes || "Format support is labelled as verified or best-effort."}{" "}
              Supported: {selectedBroker.supported_types.replace(/,/g, " / ")}.
            </p>
          ) : null}
          {!preview ? (
            <div className="form-actions">
              <button className="button" type="submit" disabled={!file || busy}>
                <FileSpreadsheet size={16} /> {busy ? "Parsing…" : "Preview statement"}
              </button>
              {history.length ? (
                <button className="button ghost" type="button" onClick={loadMeta} disabled={busy}>
                  <RefreshCw size={15} /> Refresh history
                </button>
              ) : null}
            </div>
          ) : null}
        </form>
        {accounts.length ? (
          <p className="tiny">
            Known accounts: {accounts.map((account) => `${account.broker_name} / ${account.account_label}${account.account_identifier_masked ? ` (${account.account_identifier_masked})` : ""}`).join(" · ")}
          </p>
        ) : null}
      </section>

      {result ? (
        <section className="panel">
          <SectionHeader
            title="Import complete"
            subtitle={`${result.broker.name} · ${result.broker_account.label} · ${result.investment_type.replace("_", " ")} · statement ${formatDate(result.statement_date)} · import ${result.import_id}`}
          />
          <MetricGrid>
            <MetricTile label="New holdings" value={result.summary.new_holdings} tone="green" />
            <MetricTile label="Updated holdings" value={result.summary.existing_holdings} tone="blue" />
            <MetricTile label="Quantities increased" value={result.summary.increased} />
            <MetricTile label="Quantities reduced" value={result.summary.reduced} />
            <MetricTile label="Unchanged" value={result.summary.unchanged} />
            <MetricTile label="Closed (confirmed)" value={result.summary.closed_positions} tone={result.summary.closed_positions ? "amber" : "green"} />
            <MetricTile label="Missing, kept open" value={result.summary.missing_from_statement} tone={result.summary.missing_from_statement ? "amber" : "green"} />
            <MetricTile label="Skipped invalid / duplicate" value={`${result.summary.skipped_invalid} / ${result.summary.skipped_duplicate}`} />
          </MetricGrid>
          <div className="form-actions">
            <Link className="button secondary" to="/broker-portfolio">Open consolidated portfolio <ArrowUpRight size={16} /></Link>
            <Link className="button ghost" to="/properties">Properties & real estate</Link>
          </div>
          {result.summary.skipped_older_statement ? (
            <Notice tone="warn">{result.summary.skipped_older_statement} row(s) were skipped because the statement is older than the last imported snapshot for that holding.</Notice>
          ) : null}
          {result.reconciliation.missing_from_statement.length ? (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Missing from this statement</th><th>Kind</th><th>Status</th></tr></thead>
                <tbody>
                  {result.reconciliation.missing_from_statement.map((row, index) => (
                    <tr key={index}>
                      <td>{row.symbol || row.scheme_name || "Unknown"}{row.company_name ? ` · ${row.company_name}` : ""}</td>
                      <td>{row.kind.replace("_", " ")}</td>
                      <td><span className={`badge tone-${row.status === "closed" ? "amber" : "blue"}`}>{row.status || "not closed"}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : null}

      {preview ? (
        <>
          <section className="panel">
            <SectionHeader
              title="2. Review extracted rows"
              subtitle={`${preview.broker.name} · ${preview.detected_format || "detected format"}${preview.sheets.length ? ` · sheets: ${preview.sheets.join(", ")}` : ""} · file: ${previewFilename}`}
              action={<button className="button ghost small" type="button" onClick={discardPreview} disabled={busy}>Discard preview</button>}
            />
            <MetricGrid>
              <MetricTile label="Stock rows" value={preview.summary.stock_records} />
              <MetricTile label="MF rows" value={preview.summary.mf_records} />
              <MetricTile label="New holdings" value={preview.summary.new_holdings} tone="green" />
              <MetricTile label="Existing holdings" value={preview.summary.existing_holdings} tone="blue" />
              <MetricTile label="Invalid rows" value={preview.summary.invalid_records} tone={preview.summary.invalid_records ? "red" : "green"} />
              <MetricTile label="Duplicates in file / statement" value={`${preview.summary.duplicate_in_file} / ${preview.summary.duplicate_statement ? "yes" : "no"}`} tone={preview.duplicate_statement ? "red" : "green"} />
              <MetricTile label="Missing from statement" value={preview.summary.missing_from_statement} tone={preview.summary.missing_from_statement ? "amber" : "green"} />
              <MetricTile label="Unrecognized rows" value={preview.summary.unrecognized_rows} />
            </MetricGrid>
            {preview.duplicate_statement ? (
              <>
                <Notice tone="warn">
                  This exact statement was already imported{preview.previous_import ? ` on ${formatDateTime(preview.previous_import.uploaded_at)} (${preview.previous_import.filename})` : ""}. Commit is blocked to prevent duplicates. If you have deleted the earlier holdings and want to restore them, tick the re-import override below; otherwise download a fresh statement from the broker and re-upload.
                </Notice>
                <label className="checkbox-row" style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10 }}>
                  <input
                    type="checkbox"
                    checked={allowDuplicate}
                    onChange={(e) => setAllowDuplicate(e.target.checked)}
                    disabled={busy}
                  />
                  <span>I have removed the earlier records and want to re-import this exact statement.</span>
                </label>
              </>
            ) : null}
            {preview.warnings.map((warning) => <Notice key={warning} tone="warn">{warning}</Notice>)}
            {preview.errors.map((item) => <Notice key={item} tone="warn">{item}</Notice>)}
            <p className="small-muted">{preview.note}</p>
          </section>

          {preview.stock_drafts.length ? (
            <section className="panel">
              <SectionHeader title="Stock / equity drafts" subtitle="Edit values before committing. ICICI rows use the statement price and value as the valuation." />
              <div className="table-wrap">
                <table className="draft-table">
                  <thead>
                    <tr>
                      <th>Status</th><th>Symbol</th><th>Company</th><th>ISIN</th><th>Exchange</th><th>Sector</th><th>Qty</th><th>Avg price</th>
                      <th>Statement price</th><th>Statement value</th><th>Statement date</th><th>Use statement valuation</th><th>Errors</th><th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.stock_drafts.map((draft, index) => (
                      <tr key={`${draft.symbol}-${draft.dedupe_key || index}`}>
                        <td><span className={`badge tone-${statusTone(draft.status)}`}>{draft.status}</span></td>
                        <td><input value={draft.symbol || ""} onChange={(e) => updateStock(index, "symbol", e.target.value)} /></td>
                        <td><input value={draft.company_name || ""} onChange={(e) => updateStock(index, "company_name", e.target.value)} /></td>
                        <td><input value={draft.isin || ""} onChange={(e) => updateStock(index, "isin", e.target.value)} /></td>
                        <td>
                          <select value={draft.exchange || "NSE"} onChange={(e) => updateStock(index, "exchange", e.target.value)}>
                            <option value="NSE">NSE</option><option value="BSE">BSE</option>
                          </select>
                        </td>
                        <td><input value={draft.sector || ""} onChange={(e) => updateStock(index, "sector", e.target.value)} placeholder="Sector" /></td>
                        <td><input type="number" step="any" value={s(draft.quantity)} onChange={(e) => updateStock(index, "quantity", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.avg_price)} onChange={(e) => updateStock(index, "avg_price", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.statement_price)} onChange={(e) => updateStock(index, "statement_price", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.statement_value)} onChange={(e) => updateStock(index, "statement_value", toNum(e.target.value))} /></td>
                        <td><input type="date" value={draft.statement_date || ""} onChange={(e) => updateStock(index, "statement_date", e.target.value || null)} /></td>
                        <td><input type="checkbox" checked={Boolean(draft.use_statement_valuation)} onChange={(e) => updateStock(index, "use_statement_valuation", e.target.checked)} title="Use statement price/value for valuation" /></td>
                        <td className="small-muted">{draft.validation_errors.join(" ")}</td>
                        <td><button className="icon-button danger" title="Remove row" onClick={() => removeStock(index)}><Trash2 size={15} /></button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          {preview.mf_drafts.length ? (
            <section className="panel">
              <SectionHeader title="Mutual fund drafts" subtitle="Scheme code and current NAV may come from MFAPI enrichment; the original statement row is preserved in the source row." />
              <div className="table-wrap">
                <table className="draft-table">
                  <thead>
                    <tr>
                      <th>Status</th><th>Scheme</th><th>AMC</th><th>ISIN</th><th>Code</th><th>Folio</th><th>Units</th>
                      <th>Avg NAV</th><th>Current NAV</th><th>Invested</th><th>Current</th><th>Category</th>
                      <th>Plan / option</th><th>XIRR %</th><th>Expense %</th><th>Statement date</th><th>Notes</th><th>Errors</th><th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.mf_drafts.map((draft, index) => (
                      <tr key={`${draft.scheme_name}-${draft.dedupe_key || index}`}>
                        <td><span className={`badge tone-${statusTone(draft.status)}`}>{draft.status}</span></td>
                        <td><input value={draft.scheme_name || ""} onChange={(e) => updateMf(index, "scheme_name", e.target.value)} /></td>
                        <td><input value={draft.amc || ""} onChange={(e) => updateMf(index, "amc", e.target.value)} placeholder="AMC" /></td>
                        <td><input value={draft.isin || ""} onChange={(e) => updateMf(index, "isin", e.target.value)} /></td>
                        <td><input value={draft.scheme_code || ""} onChange={(e) => updateMf(index, "scheme_code", e.target.value)} /></td>
                        <td><input value={draft.folio_masked || ""} onChange={(e) => updateMf(index, "folio_masked", e.target.value)} /></td>
                        <td><input type="number" step="any" value={s(draft.units)} onChange={(e) => updateMf(index, "units", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.avg_nav)} onChange={(e) => updateMf(index, "avg_nav", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.current_nav)} onChange={(e) => updateMf(index, "current_nav", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.invested_amount)} onChange={(e) => updateMf(index, "invested_amount", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.current_value)} onChange={(e) => updateMf(index, "current_value", toNum(e.target.value))} /></td>
                        <td><input value={draft.category || ""} onChange={(e) => updateMf(index, "category", e.target.value)} /></td>
                        <td><input value={draft.plan_type || ""} onChange={(e) => updateMf(index, "plan_type", e.target.value)} placeholder="Plan" /><input value={draft.option_type || ""} onChange={(e) => updateMf(index, "option_type", e.target.value)} placeholder="Option" /></td>
                        <td><input type="number" step="any" value={s(draft.reported_xirr)} onChange={(e) => updateMf(index, "reported_xirr", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(draft.expense_ratio)} onChange={(e) => updateMf(index, "expense_ratio", toNum(e.target.value))} /></td>
                        <td><input type="date" value={draft.statement_date || ""} onChange={(e) => updateMf(index, "statement_date", e.target.value || null)} /></td>
                        <td><input value={draft.notes || ""} onChange={(e) => updateMf(index, "notes", e.target.value)} placeholder="Notes" /></td>
                        <td className="small-muted">{draft.validation_errors.join(" ")}</td>
                        <td><button className="icon-button danger" title="Remove row" onClick={() => removeMf(index)}><Trash2 size={15} /></button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          {preview.transaction_drafts.length ? (
            <section className="panel">
              <SectionHeader title="Transaction rows detected" subtitle={`${preview.transaction_drafts.length} transaction row(s) will be recorded separately from holdings. All fields are editable before commit.`} />
              <div className="table-wrap">
                <table className="draft-table">
                  <thead><tr><th>Date</th><th>Type</th><th>Symbol</th><th>ISIN</th><th>Quantity</th><th>Price</th><th>Amount</th><th>Charges</th><th>Notes</th><th></th></tr></thead>
                  <tbody>
                    {preview.transaction_drafts.map((tx, index) => (
                      <tr key={index}>
                        <td><input type="date" value={tx.transaction_date || ""} onChange={(e) => updateTx(index, "transaction_date", e.target.value || null)} /></td>
                        <td><input value={tx.transaction_type || ""} onChange={(e) => updateTx(index, "transaction_type", e.target.value)} placeholder="buy / sell / dividend" /></td>
                        <td><input value={tx.symbol || ""} onChange={(e) => updateTx(index, "symbol", e.target.value)} /></td>
                        <td><input value={tx.isin || ""} onChange={(e) => updateTx(index, "isin", e.target.value)} /></td>
                        <td><input type="number" step="any" value={s(tx.quantity)} onChange={(e) => updateTx(index, "quantity", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(tx.price)} onChange={(e) => updateTx(index, "price", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(tx.amount)} onChange={(e) => updateTx(index, "amount", toNum(e.target.value))} /></td>
                        <td><input type="number" step="any" value={s(tx.charges)} onChange={(e) => updateTx(index, "charges", toNum(e.target.value))} /></td>
                        <td><input value={tx.notes || ""} onChange={(e) => updateTx(index, "notes", e.target.value)} /></td>
                        <td><button className="icon-button danger" title="Remove transaction row" onClick={() => removeTx(index)}><Trash2 size={15} /></button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          <section className="panel">
            <SectionHeader title="3. Confirm import" subtitle="Broker-wise records remain separate. The consolidated stock and scheme views are reporting views only. The original uploaded statement is preserved privately and can be downloaded by you from import history." />
            {preview.missing_from_statement.length ? (
              <>
                <Notice tone="warn">
                  {preview.missing_from_statement.length} existing holding(s) in this broker account are absent from this statement. They will be kept open and flagged as missing, not treated as sold. Only close them if you confirm this is a complete snapshot.
                </Notice>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Missing position</th><th>Kind</th><th className="right">Quantity / units</th><th>Last statement</th></tr></thead>
                    <tbody>
                      {preview.missing_from_statement.map((row, index) => (
                        <tr key={index}>
                          <td>{row.symbol || row.scheme_name || "Unknown"}{row.company_name ? ` · ${row.company_name}` : ""}</td>
                          <td>{row.kind.replace("_", " ")}</td>
                          <td className="right">{formatNumber(row.kind === "stock" ? row.quantity : row.units, 4)}</td>
                          <td>{formatDate(row.statement_date)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <label className="checkbox-row" style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10 }}>
                  <input type="checkbox" checked={closeMissing} onChange={(e) => setCloseMissing(e.target.checked)} disabled={busy} />
                  <span>I confirm this statement is a complete snapshot; close positions absent from it.</span>
                </label>
              </>
            ) : null}
            <div className="form-actions">
              <button className="button primary" type="button" onClick={commit} disabled={busy || (preview.duplicate_statement && !allowDuplicate) || (!preview.stock_drafts.length && !preview.mf_drafts.length)}>
                {busy ? "Saving…" : closeMissing && preview.missing_from_statement.length ? "Commit import and close missing positions" : "Commit reviewed import"}
              </button>
              <button className="button ghost" type="button" onClick={discardPreview} disabled={busy}>Discard</button>
            </div>
          </section>
        </>
      ) : null}

      <section className="panel">
        <SectionHeader
          title="Import history"
          subtitle="Every committed statement is kept with its reconciliation. Click View to inspect what changed."
          action={<button className="button ghost small" type="button" onClick={loadMeta} disabled={busy}><RefreshCw size={14} /> Refresh</button>}
        />
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Uploaded</th><th>Broker / account</th><th>Type</th><th>Statement</th><th>File</th><th className="right">New</th><th className="right">Updated</th><th className="right">Missing</th><th className="right">Closed</th><th></th></tr>
            </thead>
            <tbody>
              {history.map((item) => (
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
                  <td>
                    <button className="icon-button" title="View import detail" onClick={() => openHistoryDetail(item.id)}><Search size={15} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!history.length ? <EmptyState title="No imports yet" detail="Upload a broker statement above to create the first import." /> : null}
        </div>
        {historyDetail ? (
          <div style={{ marginTop: 16 }}>
            <div className="row-between" style={{ flexWrap: "wrap", marginBottom: 8 }}>
              <h3>Import detail · {historyDetail.broker_name} / {historyDetail.broker_account_label} · {historyDetail.filename}</h3>
              {historyDetail.has_original_file ? (
                <button className="button ghost small" type="button" onClick={() => downloadOriginal(historyDetail.id, historyDetail.filename)}>
                  <Download size={14} /> Download original statement
                </button>
              ) : null}
            </div>
            <NotificationList warnings={historyDetail.warnings || []} />
            <div className="lt-detail-grid">
              <div>
                <h3>Stock reconciliation</h3>
                <ReconciliationTable rows={historyDetail.reconciliation?.stock || []} />
              </div>
              <div>
                <h3>Mutual fund reconciliation</h3>
                <ReconciliationTable rows={historyDetail.reconciliation?.mutual_funds || []} />
              </div>
            </div>
            {(historyDetail.reconciliation?.missing_from_statement || []).length ? (
              <>
                <h3>Missing / closed positions</h3>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Position</th><th>Kind</th><th>Status</th></tr></thead>
                    <tbody>
                      {(historyDetail.reconciliation?.missing_from_statement || []).map((row, index) => (
                        <tr key={index}>
                          <td>{row.symbol || row.scheme_name || "Unknown"}</td>
                          <td>{row.kind.replace("_", " ")}</td>
                          <td><span className={`badge tone-${row.status === "closed" ? "amber" : "blue"}`}>{row.status || "not closed"}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : null}
          </div>
        ) : null}
      </section>
    </div>
  );
}

function NotificationList({ warnings }: { warnings: string[] }) {
  if (!warnings.length) return null;
  return <>{warnings.map((warning) => <Notice key={warning} tone="warn">{warning}</Notice>)}</>;
}

function ReconciliationTable({ rows }: { rows: any[] }) {
  if (!rows.length) return <p className="small-muted">No rows in this section.</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Holding</th><th>Status</th><th className="right">Old / new</th><th>Broker account</th></tr></thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              <td>{row.symbol || row.scheme_name || "Unknown"}</td>
              <td><span className={`badge tone-${statusTone(row.status)}`}>{row.status}</span></td>
              <td className="right">
                {row.old_quantity !== undefined ? `${row.old_quantity ?? "—"} → ${row.new_quantity ?? "—"}` : `${row.old_units ?? "—"} → ${row.new_units ?? "—"}`}
                {row.delta_quantity !== undefined ? <small className="cell-sub">{row.delta_quantity > 0 ? "+" : ""}{formatNumber(row.delta_quantity, 4)}</small> : null}
                {row.delta_units !== undefined ? <small className="cell-sub">{row.delta_units > 0 ? "+" : ""}{formatNumber(row.delta_units, 4)}</small> : null}
              </td>
              <td>{row.broker_account_label || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
