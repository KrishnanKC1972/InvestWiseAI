import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  ApiError,
  calculateRetirement,
  deletePension,
  formatCurrency,
  formatNumber,
  formatPercent,
  getRetirement,
  savePension,
  saveRetirementProfile,
} from "../api";
import type { PensionScheme, RetirementPlan, RetirementProfile, RetirementResponse, RetirementScenario } from "../types";
import { EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { FormField, FormGrid, MetricGrid, MetricTile } from "../components/forms";

const PENSION_TYPES = [
  { value: "eps", label: "EPF pension (EPS)" },
  { value: "nps", label: "National Pension System (NPS)" },
  { value: "government", label: "Government pension" },
  { value: "employer", label: "Employer-sponsored pension" },
  { value: "annuity", label: "Annuity / private pension" },
  { value: "apy", label: "Atal Pension Yojana (APY)" },
  { value: "other", label: "Other pension scheme" },
];

interface RetirementForm {
  current_age: string;
  retirement_age: string;
  monthly_income: string;
  income_growth_pct: string;
  monthly_expenses: string;
  retirement_monthly_expenses: string;
  current_retirement_savings: string;
  monthly_retirement_contribution: string;
  spouse_monthly_income: string;
  spouse_income_growth_pct: string;
  spouse_income_in_retirement: boolean;
  spouse_income_inflation_adjusted: boolean;
  spouse_income_duration_years: string;
  life_expectancy: string;
  dependants: string;
  desired_lifestyle: string;
  inflation_pct: string;
  pre_retirement_return_pct: string;
  post_retirement_return_pct: string;
  withdrawal_rate_pct: string;
}

const DEFAULT_FORM: RetirementForm = {
  current_age: "35", retirement_age: "60", monthly_income: "100000", income_growth_pct: "6",
  monthly_expenses: "60000", retirement_monthly_expenses: "45000", current_retirement_savings: "0",
  monthly_retirement_contribution: "0", spouse_monthly_income: "0", spouse_income_growth_pct: "6",
  spouse_income_in_retirement: false, spouse_income_inflation_adjusted: true, spouse_income_duration_years: "",
  life_expectancy: "85", dependants: "0",
  desired_lifestyle: "Comfortable", inflation_pct: "5", pre_retirement_return_pct: "10",
  post_retirement_return_pct: "7", withdrawal_rate_pct: "4",
};

interface PensionForm {
  scheme_type: string;
  name: string;
  provider: string;
  identifier: string;
  current_balance: string;
  monthly_contribution: string;
  employer_contribution: string;
  commencement_date: string;
  expected_monthly_pension: string;
  pension_type: string;
  inflation_adjusted: boolean;
  annuity_options: string;
  expected_lumpsum: string;
  notes: string;
}

const EMPTY_PENSION: PensionForm = {
  scheme_type: "nps", name: "", provider: "", identifier: "", current_balance: "", monthly_contribution: "",
  employer_contribution: "", commencement_date: "", expected_monthly_pension: "", pension_type: "variable",
  inflation_adjusted: false, annuity_options: "", expected_lumpsum: "", notes: "",
};

function toNum(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function fromProfile(profile: RetirementProfile): RetirementForm {
  const v = (value: number | null | undefined, fallback = 0) => String(value ?? fallback);
  return {
    current_age: v(profile.current_age),
    retirement_age: v(profile.retirement_age),
    monthly_income: v(profile.monthly_income),
    income_growth_pct: v(profile.income_growth_pct),
    monthly_expenses: v(profile.monthly_expenses),
    retirement_monthly_expenses: v(profile.retirement_monthly_expenses ?? profile.monthly_expenses),
    current_retirement_savings: v(profile.current_retirement_savings),
    monthly_retirement_contribution: v(profile.monthly_retirement_contribution),
    spouse_monthly_income: v(profile.spouse_monthly_income),
    spouse_income_growth_pct: v(profile.spouse_income_growth_pct, 6),
    spouse_income_in_retirement: Boolean(profile.spouse_income_in_retirement),
    spouse_income_inflation_adjusted: profile.spouse_income_inflation_adjusted ?? true,
    spouse_income_duration_years: profile.spouse_income_duration_years === null || profile.spouse_income_duration_years === undefined
      ? "" : String(profile.spouse_income_duration_years),
    life_expectancy: v(profile.life_expectancy),
    dependants: v(profile.dependants),
    desired_lifestyle: profile.desired_lifestyle || "Comfortable",
    inflation_pct: v(profile.inflation_pct),
    pre_retirement_return_pct: v(profile.pre_retirement_return_pct),
    post_retirement_return_pct: v(profile.post_retirement_return_pct),
    withdrawal_rate_pct: v(profile.withdrawal_rate_pct),
  };
}

function toPayload(form: RetirementForm): RetirementProfile {
  return {
    current_age: Math.round(toNum(form.current_age) ?? 35),
    retirement_age: Math.round(toNum(form.retirement_age) ?? 60),
    monthly_income: toNum(form.monthly_income) ?? 0,
    income_growth_pct: toNum(form.income_growth_pct) ?? 6,
    monthly_expenses: toNum(form.monthly_expenses) ?? 0,
    retirement_monthly_expenses: toNum(form.retirement_monthly_expenses),
    current_retirement_savings: toNum(form.current_retirement_savings) ?? 0,
    monthly_retirement_contribution: toNum(form.monthly_retirement_contribution) ?? 0,
    spouse_monthly_income: toNum(form.spouse_monthly_income) ?? 0,
    spouse_income_growth_pct: toNum(form.spouse_income_growth_pct) ?? 6,
    spouse_income_in_retirement: form.spouse_income_in_retirement,
    spouse_income_inflation_adjusted: form.spouse_income_inflation_adjusted,
    spouse_income_duration_years: toNum(form.spouse_income_duration_years) === null
      ? null : Math.round(toNum(form.spouse_income_duration_years) as number),
    life_expectancy: Math.round(toNum(form.life_expectancy) ?? 85),
    dependants: Math.round(toNum(form.dependants) ?? 0),
    desired_lifestyle: form.desired_lifestyle,
    inflation_pct: toNum(form.inflation_pct) ?? 5,
    pre_retirement_return_pct: toNum(form.pre_retirement_return_pct) ?? 10,
    post_retirement_return_pct: toNum(form.post_retirement_return_pct) ?? 7,
    withdrawal_rate_pct: toNum(form.withdrawal_rate_pct) ?? 4,
  };
}

function ScenarioCard({ scenario, highlight }: { scenario: RetirementScenario; highlight?: boolean }) {
  return (
    <div className="metric-tile" style={highlight ? { borderColor: "var(--accent)" } : undefined}>
      <span>{scenario.label}{highlight ? " · base case" : ""}</span>
      <strong>{formatCurrency(scenario.projected_corpus)} projected</strong>
      <small>Required: {formatCurrency(scenario.required_corpus)}</small>
      <small>Gap: {formatCurrency(scenario.corpus_gap)}</small>
      <small>Monthly investment required: {formatCurrency(scenario.monthly_investment_required)}</small>
      <small>Future monthly expense: {formatCurrency(scenario.future_monthly_expenses)}</small>
      <small>Depletion age: {scenario.corpus_depletion_age ?? "not depleted within plan horizon"}</small>
      <small>Assumptions: inflation {scenario.assumptions.inflation_pct}% · pre {scenario.assumptions.pre_retirement_return_pct}% · post {scenario.assumptions.post_retirement_return_pct}%</small>
    </div>
  );
}

export default function RetirementPage() {
  const [data, setData] = useState<RetirementResponse | null>(null);
  const [plan, setPlan] = useState<RetirementPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [form, setForm] = useState<RetirementForm>(DEFAULT_FORM);
  const [pensionForm, setPensionForm] = useState<PensionForm>(EMPTY_PENSION);
  const [editPensionId, setEditPensionId] = useState<string | null>(null);
  const [showPensionForm, setShowPensionForm] = useState(false);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const result = await getRetirement();
      setData(result);
      setPlan(result.plan);
      if (result.profile) setForm(fromProfile(result.profile));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load retirement planning data.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  function setField<K extends keyof RetirementForm>(key: K, value: RetirementForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function saveProfile(event?: FormEvent) {
    event?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await saveRetirementProfile(toPayload(form));
      setData(result);
      setPlan(result.plan);
      setMessage("Retirement profile saved and projections recalculated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the retirement profile.");
    } finally {
      setBusy(false);
    }
  }

  async function runWhatIf() {
    setBusy(true);
    setError(null);
    try {
      const result = await calculateRetirement(toPayload(form));
      setPlan(result.plan);
      setMessage("What-if calculated from the current form values. Save the profile to persist these assumptions.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not calculate the what-if scenario.");
    } finally {
      setBusy(false);
    }
  }

  function openPensionEdit(pension: PensionScheme) {
    setPensionForm({
      scheme_type: pension.scheme_type, name: pension.name, provider: pension.provider || "", identifier: "",
      current_balance: pension.current_balance === null ? "" : String(pension.current_balance),
      monthly_contribution: pension.monthly_contribution === null ? "" : String(pension.monthly_contribution),
      employer_contribution: pension.employer_contribution === null ? "" : String(pension.employer_contribution),
      commencement_date: pension.commencement_date || "",
      expected_monthly_pension: pension.expected_monthly_pension === null ? "" : String(pension.expected_monthly_pension),
      pension_type: pension.pension_type || "unknown", inflation_adjusted: pension.inflation_adjusted,
      annuity_options: pension.annuity_options || "", expected_lumpsum: pension.expected_lumpsum === null ? "" : String(pension.expected_lumpsum),
      notes: pension.notes || "",
    });
    setEditPensionId(pension.id);
    setShowPensionForm(true);
  }

  async function submitPension(event: FormEvent) {
    event.preventDefault();
    if (!pensionForm.name.trim()) {
      setError("Pension scheme name is required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const payload = {
        scheme_type: pensionForm.scheme_type,
        name: pensionForm.name.trim(),
        provider: pensionForm.provider || null,
        identifier: pensionForm.identifier || null,
        current_balance: toNum(pensionForm.current_balance),
        monthly_contribution: toNum(pensionForm.monthly_contribution),
        employer_contribution: toNum(pensionForm.employer_contribution),
        commencement_date: pensionForm.commencement_date || null,
        expected_monthly_pension: toNum(pensionForm.expected_monthly_pension),
        pension_type: pensionForm.pension_type,
        inflation_adjusted: pensionForm.inflation_adjusted,
        annuity_options: pensionForm.annuity_options || null,
        expected_lumpsum: toNum(pensionForm.expected_lumpsum),
        notes: pensionForm.notes || null,
      };
      const result = await savePension(payload, editPensionId || undefined);
      setData(result.plan);
      setPlan(result.plan.plan);
      setPensionForm(EMPTY_PENSION);
      setEditPensionId(null);
      setShowPensionForm(false);
      setMessage(editPensionId ? "Pension scheme updated." : "Pension scheme saved and plan recalculated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the pension scheme.");
    } finally {
      setBusy(false);
    }
  }

  async function removePension(id: string) {
    if (!window.confirm("Delete this pension scheme?")) return;
    setBusy(true);
    try {
      const result = await deletePension(id);
      setData(result.plan);
      setPlan(result.plan.plan);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the pension scheme.");
    } finally {
      setBusy(false);
    }
  }

  const chartData = plan
    ? (["conservative", "moderate", "optimistic"] as const).map((key) => ({
        name: plan.scenarios[key].label,
        required: plan.scenarios[key].required_corpus,
        projected: plan.scenarios[key].projected_corpus,
      }))
    : [];

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Retirement</span>
          <h2>Retirement Planning & Pension Calculator</h2>
          <p>
            Project your retirement corpus under conservative, moderate and optimistic assumptions.
            Guaranteed pension income is shown separately from estimated investment returns.
          </p>
        </div>
        <div className="form-actions">
          <button className="button secondary" onClick={runWhatIf} disabled={busy || loading}><RefreshCw size={16} /> Calculate what-if</button>
          <button className="button" onClick={() => saveProfile()} disabled={busy || loading}>Save profile & recalculate</button>
        </div>
      </section>

      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}
      {loading ? <Loading label="Building retirement projections…" /> : null}

      {data ? (
        <>
          {data.profile === null ? (
            <Notice tone="warn">
              No retirement profile is saved yet. The form is prefilled with example numbers; adjust them and choose
              “Save profile & recalculate”. PF and pension balances recorded in the other modules are included automatically.
            </Notice>
          ) : null}
          <section className="panel">
            <SectionHeader title="Retirement profile & assumptions" subtitle="All projections use these inputs. Modify them to test scenarios." />
            <form onSubmit={saveProfile}>
              <FormGrid>
                <FormField label="Current age *"><input type="number" value={form.current_age} onChange={(e) => setField("current_age", e.target.value)} /></FormField>
                <FormField label="Retirement age *" hint="Set this equal to your current age if you are already retired."><input type="number" value={form.retirement_age} onChange={(e) => setField("retirement_age", e.target.value)} /></FormField>
                <FormField label="Current monthly income *" hint="Your own income; enter spouse income separately below."><input type="number" value={form.monthly_income} onChange={(e) => setField("monthly_income", e.target.value)} /></FormField>
                <FormField label="Annual income growth (%)"><input type="number" step="any" value={form.income_growth_pct} onChange={(e) => setField("income_growth_pct", e.target.value)} /></FormField>
                <FormField label="Spouse / partner monthly income" hint="Salary or professional income. Enter the amount actually set aside as additional monthly investment separately."><input type="number" value={form.spouse_monthly_income} onChange={(e) => setField("spouse_monthly_income", e.target.value)} /></FormField>
                <FormField label="Spouse income growth (%)" hint="Used to project the spouse income to your retirement date."><input type="number" step="any" value={form.spouse_income_growth_pct} onChange={(e) => setField("spouse_income_growth_pct", e.target.value)} /></FormField>
                <FormField label="Spouse income continues after your retirement?">
                  <input type="checkbox" checked={form.spouse_income_in_retirement} onChange={(e) => setField("spouse_income_in_retirement", e.target.checked)} />
                </FormField>
                <FormField label="Spouse retirement income grows with inflation?">
                  <input type="checkbox" checked={form.spouse_income_inflation_adjusted} onChange={(e) => setField("spouse_income_inflation_adjusted", e.target.checked)} />
                </FormField>
                <FormField label="Spouse income duration after retirement (years)" hint="How many years after your retirement the spouse/partner income is assumed to continue. Leave blank to assume through the full plan horizon.">
                  <input type="number" min="1" step="1" value={form.spouse_income_duration_years} onChange={(e) => setField("spouse_income_duration_years", e.target.value)} placeholder="e.g. 20 (blank = full horizon)" />
                </FormField>
                <FormField label="Current monthly expenses *"><input type="number" value={form.monthly_expenses} onChange={(e) => setField("monthly_expenses", e.target.value)} /></FormField>
                <FormField label="Expected monthly retirement expenses" hint="Leave as needed; defaults to current expenses if omitted."><input type="number" value={form.retirement_monthly_expenses} onChange={(e) => setField("retirement_monthly_expenses", e.target.value)} /></FormField>
                <FormField label="Additional retirement savings" hint="Excludes EPF/PPF/VPF and pension balances already recorded in the modules."><input type="number" value={form.current_retirement_savings} onChange={(e) => setField("current_retirement_savings", e.target.value)} /></FormField>
                <FormField label="Additional monthly retirement investment" hint="Excludes PF/pension contributions already recorded."><input type="number" value={form.monthly_retirement_contribution} onChange={(e) => setField("monthly_retirement_contribution", e.target.value)} /></FormField>
                <FormField label="Life expectancy for planning"><input type="number" value={form.life_expectancy} onChange={(e) => setField("life_expectancy", e.target.value)} /></FormField>
                <FormField label="Dependants"><input type="number" value={form.dependants} onChange={(e) => setField("dependants", e.target.value)} /></FormField>
                <FormField label="Desired retirement lifestyle"><input value={form.desired_lifestyle} onChange={(e) => setField("desired_lifestyle", e.target.value)} /></FormField>
                <FormField label="Inflation assumption (%)"><input type="number" step="any" value={form.inflation_pct} onChange={(e) => setField("inflation_pct", e.target.value)} /></FormField>
                <FormField label="Pre-retirement return (%)"><input type="number" step="any" value={form.pre_retirement_return_pct} onChange={(e) => setField("pre_retirement_return_pct", e.target.value)} /></FormField>
                <FormField label="Post-retirement return (%)"><input type="number" step="any" value={form.post_retirement_return_pct} onChange={(e) => setField("post_retirement_return_pct", e.target.value)} /></FormField>
                <FormField label="Withdrawal rate (%)" hint="Reference for safe-withdrawal discussion; the projection uses the return/inflation assumptions above."><input type="number" step="any" value={form.withdrawal_rate_pct} onChange={(e) => setField("withdrawal_rate_pct", e.target.value)} /></FormField>
              </FormGrid>
              <div className="form-actions">
                <button className="button" type="submit" disabled={busy}>Save profile & recalculate</button>
                <button className="button ghost" type="button" onClick={runWhatIf} disabled={busy}>What-if without saving</button>
              </div>
            </form>
          </section>

          <section className="panel">
            <SectionHeader title="Pension schemes & expected retirement income" subtitle="EPF pension, NPS, government/employer pension, annuities and APY." action={<button className="button small" onClick={() => { setPensionForm(EMPTY_PENSION); setEditPensionId(null); setShowPensionForm(true); }}><Plus size={15} /> Add pension</button>} />
            <div className="table-wrap">
              <table>
                <thead><tr><th>Type</th><th>Name / provider</th><th>Identifier</th><th>Balance</th><th>Monthly contribution</th><th>Expected monthly pension</th><th>Basis</th><th></th></tr></thead>
                <tbody>
                  {data.pensions.map((pension) => (
                    <tr key={pension.id}>
                      <td>{pension.scheme_label}</td>
                      <td><strong>{pension.name}</strong><small className="cell-sub">{pension.provider || "—"}</small></td>
                      <td>{pension.identifier_masked || "—"}</td>
                      <td>{formatCurrency(pension.current_balance)}</td>
                      <td>{formatCurrency((pension.monthly_contribution || 0) + (pension.employer_contribution || 0))}</td>
                      <td>{formatCurrency(pension.expected_monthly_pension)}</td>
                      <td>{pension.pension_type}<small className="cell-sub">{pension.inflation_adjusted ? "inflation-adjusted" : "not inflation-adjusted"}</small></td>
                      <td>
                        <div className="row-gap">
                          <button className="icon-button" title="Edit" onClick={() => openPensionEdit(pension)}><Pencil size={15} /></button>
                          <button className="icon-button" title="Delete" onClick={() => removePension(pension.id)}><Trash2 size={15} /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!data.pensions.length ? <EmptyState title="No pension schemes recorded" detail="Add NPS, EPS, government/employer pension or an annuity to include expected retirement income." /> : null}
            </div>
            {data.module_inputs && typeof data.module_inputs === "object" ? (
              <MetricGrid>
                <MetricTile label="EPF/PPF/VPF balance" value={formatCurrency(Number(data.module_inputs.pf_balance || 0))} />
                <MetricTile label="Pension balance" value={formatCurrency(Number(data.module_inputs.pension_balance || 0))} />
                <MetricTile label="PF monthly contribution" value={formatCurrency(Number(data.module_inputs.pf_monthly || 0))} />
                <MetricTile label="Pension monthly contribution" value={formatCurrency(Number(data.module_inputs.pension_monthly || 0))} />
                <MetricTile label="Guaranteed monthly pension" value={formatCurrency(Number(data.module_inputs.pension_income_guaranteed || 0))} tone="green" />
                <MetricTile label="Variable/estimated monthly pension" value={formatCurrency(Number(data.module_inputs.pension_income_variable || 0))} tone="amber" />
              </MetricGrid>
            ) : null}
          </section>

          {showPensionForm ? (
            <section className="panel">
              <SectionHeader title={editPensionId ? "Edit pension scheme" : "Add pension scheme"} subtitle="Enter the expected pension manually; do not treat variable pension as guaranteed." action={<button className="button ghost small" onClick={() => { setShowPensionForm(false); setEditPensionId(null); }}>Close</button>} />
              <form onSubmit={submitPension}>
                <FormGrid>
                  <FormField label="Scheme type *"><select value={pensionForm.scheme_type} onChange={(e) => setPensionForm({ ...pensionForm, scheme_type: e.target.value })}>{PENSION_TYPES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></FormField>
                  <FormField label="Name *"><input required value={pensionForm.name} onChange={(e) => setPensionForm({ ...pensionForm, name: e.target.value })} /></FormField>
                  <FormField label="Provider"><input value={pensionForm.provider} onChange={(e) => setPensionForm({ ...pensionForm, provider: e.target.value })} /></FormField>
                  <FormField label="Account / policy number" hint="Masked and hashed on save."><input value={pensionForm.identifier} onChange={(e) => setPensionForm({ ...pensionForm, identifier: e.target.value })} /></FormField>
                  <FormField label="Current accumulated balance"><input type="number" value={pensionForm.current_balance} onChange={(e) => setPensionForm({ ...pensionForm, current_balance: e.target.value })} /></FormField>
                  <FormField label="Monthly contribution"><input type="number" value={pensionForm.monthly_contribution} onChange={(e) => setPensionForm({ ...pensionForm, monthly_contribution: e.target.value })} /></FormField>
                  <FormField label="Employer monthly contribution"><input type="number" value={pensionForm.employer_contribution} onChange={(e) => setPensionForm({ ...pensionForm, employer_contribution: e.target.value })} /></FormField>
                  <FormField label="Expected monthly pension"><input type="number" value={pensionForm.expected_monthly_pension} onChange={(e) => setPensionForm({ ...pensionForm, expected_monthly_pension: e.target.value })} /></FormField>
                  <FormField label="Pension basis"><select value={pensionForm.pension_type} onChange={(e) => setPensionForm({ ...pensionForm, pension_type: e.target.value })}><option value="guaranteed">Guaranteed</option><option value="variable">Variable / estimated</option><option value="unknown">Unknown</option></select></FormField>
                  <FormField label="Inflation adjusted?"><input type="checkbox" checked={pensionForm.inflation_adjusted} onChange={(e) => setPensionForm({ ...pensionForm, inflation_adjusted: e.target.checked })} /></FormField>
                  <FormField label="Expected lump-sum benefit"><input type="number" value={pensionForm.expected_lumpsum} onChange={(e) => setPensionForm({ ...pensionForm, expected_lumpsum: e.target.value })} /></FormField>
                  <FormField label="Annuity options"><input value={pensionForm.annuity_options} onChange={(e) => setPensionForm({ ...pensionForm, annuity_options: e.target.value })} /></FormField>
                  <FormField label="Expected commencement date"><input type="date" value={pensionForm.commencement_date} onChange={(e) => setPensionForm({ ...pensionForm, commencement_date: e.target.value })} /></FormField>
                  <FormField label="Notes"><input value={pensionForm.notes} onChange={(e) => setPensionForm({ ...pensionForm, notes: e.target.value })} /></FormField>
                </FormGrid>
                <div className="form-actions">
                  <button className="button" type="submit" disabled={busy}>{editPensionId ? "Update pension" : "Save pension"}</button>
                  <button className="button ghost" type="button" onClick={() => { setShowPensionForm(false); setEditPensionId(null); }}>Cancel</button>
                </div>
              </form>
            </section>
          ) : null}

          {plan ? (
            <>
              <section className="panel">
                <SectionHeader title="Retirement corpus projection" subtitle="Three deterministic scenarios with explicit assumptions. Projected returns are not guaranteed." />
                <MetricGrid>
                  <MetricTile label="Current retirement savings" value={formatCurrency(plan.inputs.current_retirement_savings)} />
                  <MetricTile label="Monthly retirement contribution" value={formatCurrency(plan.inputs.monthly_retirement_contribution)} />
                  <MetricTile label="Retirement income / month" value={formatCurrency(plan.inputs.monthly_retirement_income)} hint="Pension plus spouse income assumed to continue" />
                  <MetricTile label="Spouse income at retirement / month" value={formatCurrency(plan.inputs.spouse_income_at_retirement_monthly)} />
                  <MetricTile label="Spouse income duration assumed" value={`${formatNumber(Number(plan.inputs.spouse_income_years_assumed || 0), 1)} years`} hint="After your retirement; blank input uses full plan horizon" />
                  <MetricTile label="Years to retirement" value={formatNumber(plan.inputs.years_to_retirement, 1)} />
                  <MetricTile label="5-year projected corpus" value={formatCurrency(plan.five_year_corpus)} />
                  <MetricTile label="10-year projected corpus" value={formatCurrency(plan.ten_year_corpus)} />
                </MetricGrid>
                {plan.spouse_income ? (
                  <Notice tone="warn">
                    <strong>Spouse/partner income sensitivity:</strong> assuming {formatCurrency(plan.spouse_income.monthly_income_at_retirement)} per month at retirement {plan.spouse_income.duration_text || "through the plan horizon"}, the moderate scenario needs {formatCurrency(plan.spouse_income.required_corpus_without_spouse_income)} without that income, with a gap of {formatCurrency(plan.spouse_income.corpus_gap_without_spouse_income)}. Corpus depletion age without spouse income: {plan.spouse_income.depletion_age_without_spouse_income ?? "not within the plan horizon"}. {plan.spouse_income.note}
                  </Notice>
                ) : null}
                <div style={{ width: "100%", height: 280 }}>
                  <ResponsiveContainer>
                    <BarChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                      <XAxis dataKey="name" stroke="#8ba4bc" />
                      <YAxis stroke="#8ba4bc" tickFormatter={(value) => `${Math.round(Number(value) / 10000000)}Cr`} />
                      <Tooltip formatter={(value) => formatCurrency(Number(value))} />
                      <Legend />
                      <Bar dataKey="required" name="Required corpus" fill="#fbbf24" />
                      <Bar dataKey="projected" name="Projected corpus" fill="#4fd1c5" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="metric-grid">
                  <ScenarioCard scenario={plan.scenarios.conservative} />
                  <ScenarioCard scenario={plan.scenarios.moderate} highlight />
                  <ScenarioCard scenario={plan.scenarios.optimistic} />
                </div>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Scenario</th><th>Inflation</th><th>Pre / post return</th><th>Future monthly expense</th><th>Income gap / month</th><th>Required corpus</th><th>Projected corpus</th><th>Gap</th><th>Monthly investment required</th><th>Depletion age</th></tr></thead>
                    <tbody>
                      {(["conservative", "moderate", "optimistic"] as const).map((key) => {
                        const sc = plan.scenarios[key];
                        return (
                          <tr key={key}>
                            <td>{sc.label}</td>
                            <td>{sc.assumptions.inflation_pct}%</td>
                            <td>{sc.assumptions.pre_retirement_return_pct}% / {sc.assumptions.post_retirement_return_pct}%</td>
                            <td>{formatCurrency(sc.future_monthly_expenses)}</td>
                            <td>{formatCurrency(sc.income_gap_monthly)}</td>
                            <td>{formatCurrency(sc.required_corpus)}</td>
                            <td>{formatCurrency(sc.projected_corpus)}</td>
                            <td>{formatCurrency(sc.corpus_gap)}</td>
                            <td>{formatCurrency(sc.monthly_investment_required)}</td>
                            <td>{sc.corpus_depletion_age ?? "Not depleted"}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <p className="tiny">{plan.disclaimer}</p>
              </section>

              <section className="panel">
                <SectionHeader title={`Age-based planning guidance · ${plan.age_guidance.stage}`} subtitle="Broad planning stages; actual actions depend on your full financial situation." />
                <ul className="tight-list">{plan.age_guidance.actions.map((action) => <li key={action}>{action}</li>)}</ul>
                <ul className="tight-list">{plan.notes.map((note) => <li key={note}>{note}</li>)}</ul>
              </section>
            </>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
