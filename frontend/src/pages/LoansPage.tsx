import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  ApiError,
  deleteLoan,
  formatCurrency,
  formatNumber,
  formatPercent,
  getLoans,
  saveLoan,
} from "../api";
import type { LoanRecord, LoanSummaryResponse } from "../types";
import { EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { FormField, FormGrid, MetricGrid, MetricTile } from "../components/forms";

const LOAN_TYPES = [
  { value: "home", label: "Home loan" },
  { value: "personal", label: "Personal loan" },
  { value: "vehicle", label: "Vehicle loan" },
  { value: "education", label: "Education loan" },
  { value: "business", label: "Business loan" },
  { value: "other", label: "Other loan" },
];

interface LoanForm {
  loan_type: string;
  lender: string;
  loan_account: string;
  original_amount: string;
  outstanding_principal: string;
  interest_rate: string;
  rate_type: string;
  start_date: string;
  maturity_date: string;
  remaining_tenure_months: string;
  emi_amount: string;
  emi_frequency: string;
  prepayment_terms: string;
  foreclosure_charges: string;
  collateral: string;
}

const EMPTY_FORM: LoanForm = {
  loan_type: "home", lender: "", loan_account: "", original_amount: "", outstanding_principal: "",
  interest_rate: "", rate_type: "floating", start_date: "", maturity_date: "",
  remaining_tenure_months: "", emi_amount: "", emi_frequency: "monthly",
  prepayment_terms: "", foreclosure_charges: "", collateral: "",
};

function toNum(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function s(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

export default function LoansPage() {
  const [data, setData] = useState<LoanSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [form, setForm] = useState<LoanForm>(EMPTY_FORM);
  const [editId, setEditId] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setData(await getLoans());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load loans.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  function startNew() {
    setForm(EMPTY_FORM);
    setEditId(null);
    setShowForm(true);
  }

  function openEdit(loan: LoanRecord) {
    setForm({
      loan_type: loan.loan_type,
      lender: loan.lender || "",
      loan_account: "",
      original_amount: s(loan.original_amount),
      outstanding_principal: s(loan.outstanding_principal),
      interest_rate: s(loan.interest_rate),
      rate_type: loan.rate_type || "unknown",
      start_date: loan.start_date || "",
      maturity_date: loan.maturity_date || "",
      remaining_tenure_months: s(loan.remaining_tenure_months),
      emi_amount: s(loan.emi_amount),
      emi_frequency: loan.emi_frequency || "monthly",
      prepayment_terms: loan.prepayment_terms || "",
      foreclosure_charges: loan.foreclosure_charges || "",
      collateral: loan.collateral || "",
    });
    setEditId(loan.id);
    setShowForm(true);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const outstanding = toNum(form.outstanding_principal);
    const rate = toNum(form.interest_rate);
    if (outstanding === null || rate === null) {
      setError("Outstanding principal and interest rate are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const payload = {
        loan_type: form.loan_type,
        lender: form.lender || null,
        loan_account: form.loan_account || null,
        original_amount: toNum(form.original_amount),
        outstanding_principal: outstanding,
        interest_rate: rate,
        rate_type: form.rate_type,
        start_date: form.start_date || null,
        maturity_date: form.maturity_date || null,
        remaining_tenure_months: toNum(form.remaining_tenure_months),
        emi_amount: toNum(form.emi_amount),
        emi_frequency: form.emi_frequency,
        prepayment_terms: form.prepayment_terms || null,
        foreclosure_charges: form.foreclosure_charges || null,
        collateral: form.collateral || null,
      };
      const result = await saveLoan(payload, editId || undefined);
      setData(result.summary);
      setMessage(editId ? "Loan updated." : "Loan saved.");
      setShowForm(false);
      setEditId(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the loan.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    if (!window.confirm("Delete this loan? This cannot be undone.")) return;
    setBusy(true);
    try {
      const result = await deleteLoan(id);
      setData(result.summary);
      if (selectedId === id) setSelectedId(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the loan.");
    } finally {
      setBusy(false);
    }
  }

  const summary = data?.summary;
  const selected = data?.loans.find((loan) => loan.id === selectedId) || null;

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Liabilities</span>
          <h2>Loans & Financial Liabilities</h2>
          <p>
            Record every loan, review amortisation and ratios, and prioritise high-cost debt without
            using retirement savings for low-interest secured loans. Loan account numbers are masked.
          </p>
        </div>
        <button className="button" onClick={startNew}><Plus size={16} /> Add loan</button>
      </section>

      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}
      {loading ? <Loading label="Analysing loans…" /> : null}

      {data && !loading ? (
        <>
          <MetricGrid>
            <MetricTile label="Total outstanding" value={formatCurrency(summary?.total_outstanding)} tone="red" />
            <MetricTile label="Monthly EMI" value={formatCurrency(summary?.total_monthly_emi)} />
            <MetricTile label="Weighted average rate" value={formatPercent(summary?.weighted_average_rate_pct)} />
            <MetricTile label="Estimated total interest" value={formatCurrency(summary?.total_estimated_interest)} />
            <MetricTile label="EMI-to-income" value={formatPercent(summary?.emi_to_income_pct)} hint="Healthy <= 30% · High risk > 40%" tone={(summary?.emi_to_income_pct || 0) > 40 ? "red" : (summary?.emi_to_income_pct || 0) > 30 ? "amber" : "green"} />
            <MetricTile label="Debt-to-income" value={summary?.debt_to_income_ratio === null || summary?.debt_to_income_ratio === undefined ? "—" : `${summary.debt_to_income_ratio.toFixed(2)}x`} hint="Outstanding / annual income" />
            <MetricTile label="Debt-to-asset" value={formatPercent(summary?.debt_to_asset_pct)} hint="Available on the Financial Health dashboard" />
          </MetricGrid>

          <section className="panel">
            <SectionHeader title="Loan register" subtitle="Select a loan to see its repayment schedule." />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Lender / Type</th><th>Account</th><th>Outstanding</th><th>Rate</th><th>EMI</th><th>Months left</th><th>Est. interest</th><th></th></tr>
                </thead>
                <tbody>
                  {data.loans.map((loan) => (
                    <tr key={loan.id}>
                      <td><strong>{loan.lender || "Lender not specified"}</strong><small className="cell-sub">{loan.loan_label}</small></td>
                      <td>{loan.loan_account_masked || "—"}</td>
                      <td>{formatCurrency(loan.outstanding_principal)}</td>
                      <td>{formatPercent(loan.interest_rate)}<small className="cell-sub">{loan.rate_type}</small></td>
                      <td>{formatCurrency(loan.emi_used)}</td>
                      <td>{loan.remaining_months ?? "—"}</td>
                      <td>{formatCurrency(loan.total_interest_payable)}</td>
                      <td>
                        <div className="row-gap">
                          <button className="button ghost small" onClick={() => setSelectedId(selectedId === loan.id ? null : loan.id)}>{selectedId === loan.id ? "Hide" : "Schedule"}</button>
                          <button className="icon-button" title="Edit" onClick={() => openEdit(loan)}><Pencil size={15} /></button>
                          <button className="icon-button" title="Delete" onClick={() => remove(loan.id)}><Trash2 size={15} /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!data.loans.length ? <EmptyState title="No loans recorded" detail="Add a loan to see EMI, interest and payoff analysis." /> : null}
            </div>
          </section>

          {selected ? (
            <section className="panel">
              <SectionHeader
                title={`Repayment schedule · ${selected.lender || selected.loan_label}`}
                subtitle={`EMI ${formatCurrency(selected.emi_used)} · ${selected.remaining_months ?? "—"} months remaining · total interest ${formatCurrency(selected.total_interest_payable)}`}
              />
              {selected.amortization && selected.amortization.length ? (
                <>
                  <div style={{ width: "100%", height: 260 }}>
                    <ResponsiveContainer>
                      <BarChart data={selected.amortization}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                        <XAxis dataKey="year" stroke="#8ba4bc" />
                        <YAxis stroke="#8ba4bc" tickFormatter={(value) => `${Math.round(Number(value) / 100000)}L`} />
                        <Tooltip formatter={(value) => formatCurrency(Number(value))} />
                        <Legend />
                        <Bar dataKey="principal" name="Principal" fill="#4fd1c5" />
                        <Bar dataKey="interest" name="Interest" fill="#fbbf24" />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>Year</th><th>Principal repaid</th><th>Interest paid</th><th>Balance</th></tr></thead>
                      <tbody>
                        {selected.amortization.map((row) => (
                          <tr key={row.year}>
                            <td>{row.year}</td>
                            <td>{formatCurrency(row.principal)}</td>
                            <td>{formatCurrency(row.interest)}</td>
                            <td>{formatCurrency(row.balance)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              ) : <EmptyState title="Schedule unavailable" detail="Provide remaining tenure or maturity date plus EMI." />}
            </section>
          ) : null}

          {data.recommendations.length ? (
            <section className="panel">
              <SectionHeader title="Loan management recommendations" subtitle="Guidelines, not personalised advice. Compare prepayment against expected after-tax returns." />
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Priority</th><th>Action</th><th>Reason</th><th>Detail</th><th>Tax impact</th><th>Timeframe</th></tr></thead>
                  <tbody>
                    {data.recommendations.map((rec) => (
                      <tr key={`${rec.action}-${rec.timeframe}`}>
                        <td><span className={`badge tone-${rec.priority === "High" ? "red" : rec.priority === "Medium" ? "amber" : "green"}`}>{rec.priority}</span></td>
                        <td><strong>{rec.action}</strong></td>
                        <td>{rec.reason}</td>
                        <td>{rec.detail}</td>
                        <td>{rec.tax_impact}</td>
                        <td>{rec.timeframe}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          {showForm ? (
            <section className="panel">
              <SectionHeader
                title={editId ? "Edit loan" : "Add loan"}
                subtitle="Provide outstanding principal, rate and either maturity date, remaining months or EMI."
                action={<button className="button ghost small" onClick={() => { setShowForm(false); setEditId(null); }}>Close</button>}
              />
              <form onSubmit={submit}>
                <FormGrid>
                  <FormField label="Loan type *"><select value={form.loan_type} onChange={(e) => setForm({ ...form, loan_type: e.target.value })}>{LOAN_TYPES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></FormField>
                  <FormField label="Bank / institution"><input value={form.lender} onChange={(e) => setForm({ ...form, lender: e.target.value })} /></FormField>
                  <FormField label="Loan account number" hint="Masked and hashed on save."><input value={form.loan_account} onChange={(e) => setForm({ ...form, loan_account: e.target.value })} /></FormField>
                  <FormField label="Original loan amount"><input type="number" step="any" value={form.original_amount} onChange={(e) => setForm({ ...form, original_amount: e.target.value })} /></FormField>
                  <FormField label="Outstanding principal *"><input required type="number" step="any" value={form.outstanding_principal} onChange={(e) => setForm({ ...form, outstanding_principal: e.target.value })} /></FormField>
                  <FormField label="Interest rate (%) *"><input required type="number" step="any" value={form.interest_rate} onChange={(e) => setForm({ ...form, interest_rate: e.target.value })} /></FormField>
                  <FormField label="Rate type"><select value={form.rate_type} onChange={(e) => setForm({ ...form, rate_type: e.target.value })}><option value="fixed">Fixed</option><option value="floating">Floating</option><option value="unknown">Unknown</option></select></FormField>
                  <FormField label="Commencement date"><input type="date" value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} /></FormField>
                  <FormField label="Maturity date"><input type="date" value={form.maturity_date} onChange={(e) => setForm({ ...form, maturity_date: e.target.value })} /></FormField>
                  <FormField label="Remaining tenure (months)"><input type="number" value={form.remaining_tenure_months} onChange={(e) => setForm({ ...form, remaining_tenure_months: e.target.value })} /></FormField>
                  <FormField label="EMI amount"><input type="number" step="any" value={form.emi_amount} onChange={(e) => setForm({ ...form, emi_amount: e.target.value })} /></FormField>
                  <FormField label="EMI frequency"><select value={form.emi_frequency} onChange={(e) => setForm({ ...form, emi_frequency: e.target.value })}><option>monthly</option><option>quarterly</option><option>annual</option></select></FormField>
                  <FormField label="Prepayment conditions"><input value={form.prepayment_terms} onChange={(e) => setForm({ ...form, prepayment_terms: e.target.value })} /></FormField>
                  <FormField label="Foreclosure charges"><input value={form.foreclosure_charges} onChange={(e) => setForm({ ...form, foreclosure_charges: e.target.value })} /></FormField>
                  <FormField label="Collateral / security"><input value={form.collateral} onChange={(e) => setForm({ ...form, collateral: e.target.value })} /></FormField>
                </FormGrid>
                <div className="form-actions">
                  <button className="button" type="submit" disabled={busy}>{editId ? "Update loan" : "Save loan"}</button>
                  <button className="button ghost" type="button" onClick={() => { setShowForm(false); setEditId(null); }}>Cancel</button>
                </div>
              </form>
            </section>
          ) : null}

          <section className="panel">
            <SectionHeader title="Notes" subtitle="How loan analysis is calculated." />
            <ul className="tight-list">{data.notes.map((note) => <li key={note}>{note}</li>)}</ul>
            <p className="tiny">Reference ranges are planning guidelines, not regulatory limits. Verify tax and prepayment terms with your lender and tax adviser.</p>
          </section>
        </>
      ) : null}
    </div>
  );
}
