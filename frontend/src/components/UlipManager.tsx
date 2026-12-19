import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { ChevronDown, ChevronUp, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import {
  ApiError,
  deleteUlipFund,
  deleteUlipPolicy,
  formatCurrency,
  formatDate,
  formatDateTime,
  formatNumber,
  formatPercent,
  loadUlipSampleData,
  refreshUlipNav,
  saveUlipFund,
  saveUlipPolicy,
} from "../api";
import type {
  UlipFund,
  UlipPolicy,
  UlipRefreshResponse,
  UlipSummaryResponse,
} from "../types";
import { EmptyState, ErrorBanner, Notice, SectionHeader } from "../components/ui";
import { FormField, FormGrid, MetricGrid, MetricTile } from "../components/forms";

const COLORS = ["#4fd1c5", "#60a5fa", "#a78bfa", "#fbbf24", "#f472b6", "#34d399", "#f87171", "#38bdf8", "#c084fc", "#facc15", "#94a3b8"];
const INSURERS = [
  "ICICI Prudential Life Insurance",
  "LIC of India",
  "HDFC Life",
  "SBI Life",
  "Tata AIA Life",
  "Max Life",
  "Bajaj Allianz Life",
  "Kotak Mahindra Life",
  "Aditya Birla Sun Life Insurance",
  "Other",
];

interface PolicyFormState {
  provider: string;
  policy_name: string;
  policy_number: string;
  start_date: string;
  maturity_date: string;
  premium_amount: string;
  premium_frequency: string;
  total_invested_amount: string;
  policy_status: string;
  notes: string;
}

interface FundFormState {
  fund_name: string;
  fund_code: string;
  scheme_identifier: string;
  nav: string;
  nav_date: string;
  units: string;
  investment_amount: string;
}

const EMPTY_POLICY_FORM: PolicyFormState = {
  provider: "",
  policy_name: "",
  policy_number: "",
  start_date: "",
  maturity_date: "",
  premium_amount: "",
  premium_frequency: "annual",
  total_invested_amount: "",
  policy_status: "Active",
  notes: "",
};

function todayText(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyFundForm(): FundFormState {
  return {
    fund_name: "",
    fund_code: "",
    scheme_identifier: "",
    nav: "",
    nav_date: todayText(),
    units: "",
    investment_amount: "",
  };
}

function toNum(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function textOrNull(value: string): string | null {
  const cleaned = value.trim();
  return cleaned ? cleaned : null;
}

function navBadge(fund: UlipFund): { label: string; className: string } {
  if (fund.data_source === "sample_provided") {
    return { label: "Sample NAV - verify", className: "badge tone-amber" };
  }
  if (fund.verification_required) {
    return { label: "Verification required", className: "badge tone-amber" };
  }
  if (fund.nav_status === "verified") {
    return { label: "Verified", className: "badge tone-green" };
  }
  if (fund.nav_status === "manual") {
    return { label: "Manual NAV", className: "badge tone-blue" };
  }
  return { label: fund.nav_status.replace(/_/g, " "), className: "badge tone-slate" };
}

function statusTone(status: string): string {
  if (status === "Active") return "tone-green";
  if (status === "Surrendered") return "tone-red";
  return "tone-blue";
}

export default function UlipManager({
  summary,
  onSummaryChange,
  openNewPolicySignal,
}: {
  summary: UlipSummaryResponse | null;
  onSummaryChange: (summary: UlipSummaryResponse) => void;
  openNewPolicySignal: number;
}) {
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [showPolicyForm, setShowPolicyForm] = useState(false);
  const [editPolicyId, setEditPolicyId] = useState<string | null>(null);
  const [policyForm, setPolicyForm] = useState<PolicyFormState>(EMPTY_POLICY_FORM);
  const [fundPolicyId, setFundPolicyId] = useState<string | null>(null);
  const [editFundId, setEditFundId] = useState<string | null>(null);
  const [fundForm, setFundForm] = useState<FundFormState>(emptyFundForm());
  const [showFundForm, setShowFundForm] = useState(false);
  const [refreshResult, setRefreshResult] = useState<UlipRefreshResponse | null>(null);

  function startNewPolicy() {
    setPolicyForm(EMPTY_POLICY_FORM);
    setEditPolicyId(null);
    setShowPolicyForm(true);
    setShowFundForm(false);
    setFundPolicyId(null);
    setEditFundId(null);
    setMessage(null);
  }

  useEffect(() => {
    if (openNewPolicySignal > 0) {
      startNewPolicy();
    }
  }, [openNewPolicySignal]);

  function openEditPolicy(policy: UlipPolicy) {
    setPolicyForm({
      provider: policy.provider || "",
      policy_name: policy.policy_name || "",
      policy_number: "",
      start_date: policy.start_date || "",
      maturity_date: policy.maturity_date || "",
      premium_amount: policy.premium_amount === null ? "" : String(policy.premium_amount),
      premium_frequency: policy.premium_frequency || "annual",
      total_invested_amount: policy.total_invested_amount === null ? "" : String(policy.total_invested_amount),
      policy_status: policy.policy_status || "Active",
      notes: policy.notes || "",
    });
    setEditPolicyId(policy.id);
    setShowPolicyForm(true);
    setShowFundForm(false);
    setFundPolicyId(null);
    setEditFundId(null);
    setMessage(null);
  }

  async function submitPolicy(event: FormEvent) {
    event.preventDefault();
    if (!policyForm.provider.trim() || !policyForm.policy_name.trim()) {
      setError("Insurance company and policy name are required.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await saveUlipPolicy(
        {
          provider: policyForm.provider.trim(),
          policy_name: policyForm.policy_name.trim(),
          policy_number: textOrNull(policyForm.policy_number),
          start_date: textOrNull(policyForm.start_date),
          maturity_date: textOrNull(policyForm.maturity_date),
          premium_amount: toNum(policyForm.premium_amount),
          premium_frequency: policyForm.premium_frequency,
          total_invested_amount: toNum(policyForm.total_invested_amount),
          policy_status: policyForm.policy_status,
          notes: textOrNull(policyForm.notes),
        },
        editPolicyId || undefined,
      );
      onSummaryChange(result.summary);
      setMessage(editPolicyId ? "ULIP policy updated." : "ULIP policy added. Add its underlying funds next.");
      setShowPolicyForm(false);
      setEditPolicyId(null);
      setPolicyForm(EMPTY_POLICY_FORM);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the ULIP policy.");
    } finally {
      setBusy(false);
    }
  }

  function startNewFund(policy: UlipPolicy) {
    setFundPolicyId(policy.id);
    setEditFundId(null);
    setFundForm(emptyFundForm());
    setShowFundForm(true);
    setShowPolicyForm(false);
    setMessage(null);
  }

  function openEditFund(policy: UlipPolicy, fund: UlipFund) {
    setFundPolicyId(policy.id);
    setEditFundId(fund.id);
    setFundForm({
      fund_name: fund.fund_name || "",
      fund_code: fund.fund_code || "",
      scheme_identifier: fund.scheme_identifier || "",
      nav: fund.nav === null ? "" : String(fund.nav),
      nav_date: fund.nav_date || todayText(),
      units: String(fund.units ?? ""),
      investment_amount: fund.investment_amount === null ? "" : String(fund.investment_amount),
    });
    setShowFundForm(true);
    setShowPolicyForm(false);
    setMessage(null);
  }

  async function submitFund(event: FormEvent) {
    event.preventDefault();
    if (!fundPolicyId) return;
    if (!fundForm.fund_name.trim()) {
      setError("Fund name is required.");
      return;
    }
    if (!fundForm.units.trim() || toNum(fundForm.units) === null) {
      setError("Units are required and must be a non-negative number.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await saveUlipFund(
        fundPolicyId,
        {
          fund_name: fundForm.fund_name.trim(),
          fund_code: textOrNull(fundForm.fund_code),
          scheme_identifier: textOrNull(fundForm.scheme_identifier),
          nav: toNum(fundForm.nav),
          nav_date: textOrNull(fundForm.nav_date),
          units: toNum(fundForm.units) ?? 0,
          investment_amount: toNum(fundForm.investment_amount),
        },
        editFundId || undefined,
      );
      onSummaryChange(result.summary);
      setMessage(
        editFundId
          ? "Fund details updated and policy value recalculated."
          : "Fund added and policy value recalculated.",
      );
      setShowFundForm(false);
      setFundPolicyId(null);
      setEditFundId(null);
      setFundForm(emptyFundForm());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the ULIP fund.");
    } finally {
      setBusy(false);
    }
  }

  async function removePolicy(policy: UlipPolicy) {
    if (!window.confirm(`Delete policy "${policy.policy_name}" and all ${policy.fund_count} fund(s)? This cannot be undone.`)) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await deleteUlipPolicy(policy.id);
      onSummaryChange(result.summary);
      setMessage("ULIP policy deleted.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the ULIP policy.");
    } finally {
      setBusy(false);
    }
  }

  async function removeFund(policy: UlipPolicy, fund: UlipFund) {
    if (!window.confirm(`Delete fund "${fund.fund_name}" from this policy?`)) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await deleteUlipFund(policy.id, fund.id);
      onSummaryChange(result.summary);
      setMessage("ULIP fund deleted and policy allocation recalculated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the ULIP fund.");
    } finally {
      setBusy(false);
    }
  }

  async function refreshNav(policyId?: string) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await refreshUlipNav(policyId);
      onSummaryChange(result.summary);
      setRefreshResult(result);
      setMessage(result.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not refresh ULIP NAVs.");
    } finally {
      setBusy(false);
    }
  }

  async function loadSamples() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await loadUlipSampleData();
      onSummaryChange(result.summary);
      setMessage(result.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the sample ULIP policies.");
    } finally {
      setBusy(false);
    }
  }

  const totalValue = summary?.summary.total_current_value || 0;
  const allocationRows = (summary?.consolidated_by_fund || [])
    .filter((item) => (item.current_value || 0) > 0)
    .map((item) => ({ name: item.fund_name, value: item.current_value }));
  const policies = summary?.policies || [];

  return (
    <div className="page-stack">
      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}

      <div className="form-actions" style={{ justifyContent: "flex-start", flexWrap: "wrap" }}>
        <button className="button" type="button" onClick={startNewPolicy} disabled={busy}>
          <Plus size={16} /> Add ULIP policy
        </button>
        <button
          className="button secondary"
          type="button"
          onClick={() => void refreshNav()}
          disabled={busy || !policies.length}
        >
          <RefreshCw size={15} /> {busy ? "Working..." : "Refresh ULIP NAVs"}
        </button>
        {!summary?.summary.sample_policy_count ? (
          <button
            className="button secondary"
            type="button"
            onClick={() => void loadSamples()}
            disabled={busy}
          >
            Load sample ICICI policies
          </button>
        ) : null}
      </div>

      {summary ? (
        <>
          <MetricGrid>
            <MetricTile
              label="Total ULIP value"
              value={formatCurrency(summary.summary.total_current_value)}
              hint={`${summary.summary.policy_count} policy(ies), ${summary.summary.fund_count} fund(s)`}
              tone="blue"
            />
            <MetricTile
              label="Total invested"
              value={formatCurrency(summary.summary.total_invested_amount)}
              hint={summary.summary.total_unrealized_gain === null ? "Enter invested amounts to see gain" : `Gain ${formatCurrency(summary.summary.total_unrealized_gain)}`}
            />
            <MetricTile
              label="Latest NAV date"
              value={summary.summary.last_nav_date ? formatDate(summary.summary.last_nav_date) : "Unavailable"}
              hint={`${summary.summary.verification_required_count} fund(s) need NAV verification`}
              tone={summary.summary.verification_required_count ? "amber" : "green"}
            />
            <MetricTile
              label="Active policies"
              value={`${summary.summary.active_policy_count} / ${summary.summary.policy_count}`}
              hint={`${summary.summary.provider_count} insurer(s)`}
            />
          </MetricGrid>

          <Notice tone={summary.nav_provider.configured ? "info" : "warn"}>
            {summary.nav_provider.note}
          </Notice>

          <div className="grid-2">
            <div className="panel">
              <SectionHeader
                title="Fund allocation across ULIP policies"
                subtitle="Consolidated current value by exact fund code/SFIN or fund name."
              />
              {allocationRows.length ? (
                <div>
                  <div style={{ width: "100%", height: 250 }}>
                    <ResponsiveContainer>
                      <PieChart>
                        <Pie
                          data={allocationRows}
                          dataKey="value"
                          nameKey="name"
                          cx="50%"
                          cy="50%"
                          innerRadius={55}
                          outerRadius={88}
                          paddingAngle={2}
                        >
                          {allocationRows.map((entry, index) => (
                            <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip formatter={(value) => formatCurrency(Number(value))} />
                        <Legend wrapperStyle={{ fontSize: 11 }} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="allocation-bars">
                    {summary.consolidated_by_fund.map((item) => (
                      <div key={`${item.fund_code || item.scheme_identifier || item.fund_name}-bar`} className="allocation-row">
                        <div className="row-between">
                          <span>{item.fund_name}</span>
                          <span>{formatCurrency(item.current_value)} ({formatNumber(item.weight_pct, 1)}%)</span>
                        </div>
                        <div className="bar-track">
                          <div className="bar-fill" style={{ width: `${Math.min(100, Math.max(0, item.weight_pct))}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <EmptyState
                  title="No ULIP allocation yet"
                  detail="Add a policy and its underlying fund units/NAV to see the allocation chart."
                />
              )}
            </div>
            <div className="panel">
              <SectionHeader
                title="Consolidated ULIP summary"
                subtitle="Same funds across policies are aggregated without duplicating the underlying units."
              />
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Fund</th>
                      <th className="right">Units</th>
                      <th className="right">Latest NAV</th>
                      <th className="right">Current value</th>
                      <th className="right">Weight</th>
                      <th>Policies</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(summary.consolidated_by_fund || []).map((fund) => (
                      <tr key={`${fund.fund_code || fund.scheme_identifier || fund.fund_name}-consolidated`}>
                        <td>
                          <strong>{fund.fund_name}</strong>
                          <small className="cell-sub">
                            {fund.fund_code || "No code"}{fund.scheme_identifier ? ` - ${fund.scheme_identifier}` : ""}
                          </small>
                        </td>
                        <td className="right">{formatNumber(fund.total_units, 4)}</td>
                        <td className="right">
                          {formatNumber(fund.nav, 4)}
                          <small className="cell-sub">{formatDate(fund.nav_date)}</small>
                        </td>
                        <td className="right">{formatCurrency(fund.current_value)}</td>
                        <td className="right">{formatNumber(fund.weight_pct, 2)}%</td>
                        <td>
                          {fund.policy_count}
                          {fund.verification_required ? <span className="badge tone-amber">Verify NAV</span> : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!summary.consolidated_by_fund?.length ? (
                  <EmptyState title="No funds recorded" detail="Add funds under a policy to build the consolidated view." />
                ) : null}
              </div>
            </div>
          </div>

          {refreshResult && refreshResult.results.length ? (
            <section className="panel">
              <SectionHeader
                title="Last NAV refresh results"
                subtitle={`${refreshResult.refreshed_count} verified, ${refreshResult.failed_count} unchanged/flagged. Existing stored NAVs are preserved when no exact match is found.`}
                action={<button className="button ghost small" type="button" onClick={() => setRefreshResult(null)}>Close</button>}
              />
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Fund</th><th>Result</th><th>Message</th><th className="right">NAV retained / applied</th></tr>
                  </thead>
                  <tbody>
                    {refreshResult.results.map((item) => (
                      <tr key={`${item.fund_id}-refresh`}>
                        <td><strong>{item.fund_name}</strong><small className="cell-sub">{item.fund_code || "No code"}</small></td>
                        <td><span className={`badge ${item.status === "verified" ? "tone-green" : "tone-amber"}`}>{item.status.replace(/_/g, " ")}</span></td>
                        <td className="small-muted">{item.message}</td>
                        <td className="right">{formatNumber(item.nav_applied ?? item.nav_preserved, 4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}
        </>
      ) : null}

      {!policies.length ? (
        <section className="panel">
          <EmptyState
            title="No ULIP policies recorded"
            detail="Add a policy with its underlying funds, units and NAV, or load the sample ICICI Life LifeTime Pension Maxima data to validate the workflow."
          />
        </section>
      ) : null}

      {policies.map((policy) => {
        const isCollapsed = Boolean(collapsed[policy.id]);
        return (
          <section className="panel ulip-policy-card" key={policy.id}>
            <div className="row-between" style={{ alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
              <div>
                <div className="badge-row">
                  <span className={`badge ${statusTone(policy.policy_status)}`}>{policy.policy_status}</span>
                  {policy.data_source === "sample_provided" ? <span className="badge tone-amber">Sample data</span> : null}
                  {policy.verification_required_count ? (
                    <span className="badge tone-amber">{policy.verification_required_count} NAV(s) need verification</span>
                  ) : <span className="badge tone-green">NAVs verified/manual</span>}
                </div>
                <h3 style={{ marginBottom: 2 }}>{policy.policy_name}</h3>
                <p className="small-muted" style={{ margin: 0 }}>
                  {policy.provider}
                  {policy.policy_number_masked ? ` - Policy ${policy.policy_number_masked}` : ""}
                  {policy.start_date ? ` - Start ${formatDate(policy.start_date)}` : ""}
                  {policy.maturity_date ? ` - Maturity ${formatDate(policy.maturity_date)}` : ""}
                </p>
              </div>
              <div className="form-actions" style={{ flexWrap: "wrap" }}>
                <button className="button secondary small" type="button" onClick={() => startNewFund(policy)} disabled={busy}>
                  <Plus size={14} /> Add fund
                </button>
                <button className="button secondary small" type="button" onClick={() => void refreshNav(policy.id)} disabled={busy}>
                  <RefreshCw size={14} /> Refresh NAVs
                </button>
                <button className="button ghost small" type="button" onClick={() => openEditPolicy(policy)} disabled={busy}>
                  <Pencil size={14} /> Edit policy
                </button>
                <button className="button ghost small" type="button" onClick={() => void removePolicy(policy)} disabled={busy}>
                  <Trash2 size={14} /> Delete
                </button>
                <button
                  className="button ghost small"
                  type="button"
                  onClick={() => setCollapsed((current) => ({ ...current, [policy.id]: !current[policy.id] }))}
                >
                  {isCollapsed ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
                  {isCollapsed ? "Expand" : "Collapse"}
                </button>
              </div>
            </div>

            <MetricGrid>
              <MetricTile label="Policy current value" value={formatCurrency(policy.total_current_value)} hint={`${policy.fund_count} fund(s)`} tone="blue" />
              <MetricTile label="Total invested" value={formatCurrency(policy.total_invested_amount)} hint={policy.unrealized_gain === null ? "Not recorded" : `Gain ${formatCurrency(policy.unrealized_gain)} (${formatPercent(policy.unrealized_gain_pct)})`} />
              <MetricTile label="Total units" value={formatNumber(policy.total_units, 4)} />
              <MetricTile label="Premium" value={formatCurrency(policy.premium_amount)} hint={`${policy.premium_frequency.replace(/_/g, " ")}${policy.last_nav_date ? ` - Latest NAV ${formatDate(policy.last_nav_date)}` : ""}`} />
            </MetricGrid>
            {policy.notes ? <p className="small-muted">{policy.notes}</p> : null}

            {!isCollapsed ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Underlying fund</th>
                      <th className="right">NAV / date</th>
                      <th className="right">Units</th>
                      <th className="right">Invested</th>
                      <th className="right">Current value</th>
                      <th className="right">Allocation</th>
                      <th>Source / status</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {policy.funds.map((fund) => {
                      const badge = navBadge(fund);
                      return (
                        <tr key={fund.id}>
                          <td>
                            <strong>{fund.fund_name}</strong>
                            <small className="cell-sub">
                              Code: {fund.fund_code || "not recorded"}
                              {fund.scheme_identifier ? ` - SFIN/ID: ${fund.scheme_identifier}` : ""}
                            </small>
                          </td>
                          <td className="right">
                            {formatNumber(fund.nav, 4)}
                            <small className="cell-sub">{fund.nav_date ? formatDate(fund.nav_date) : "NAV date unavailable"}</small>
                          </td>
                          <td className="right">{formatNumber(fund.units, 4)}</td>
                          <td className="right">{formatCurrency(fund.investment_amount)}</td>
                          <td className="right">{formatCurrency(fund.current_fund_value)}</td>
                          <td className="right">{formatNumber(fund.allocation_pct, 2)}%</td>
                          <td>
                            <span className={badge.className}>{badge.label}</span>
                            <small className="cell-sub">Source: {fund.data_source.replace(/_/g, " ")}</small>
                            {fund.nav_last_updated_at ? <small className="cell-sub">Updated {formatDateTime(fund.nav_last_updated_at)}</small> : null}
                          </td>
                          <td>
                            <div className="row-gap">
                              <button className="icon-button" title="Edit fund / update NAV manually" onClick={() => openEditFund(policy, fund)} disabled={busy}>
                                <Pencil size={15} />
                              </button>
                              <button className="icon-button" title="Delete fund" onClick={() => void removeFund(policy, fund)} disabled={busy}>
                                <Trash2 size={15} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {!policy.funds.length ? (
                  <EmptyState title="No underlying funds recorded" detail="Use Add fund to record the ULIP fund name/code, units, NAV and NAV date." />
                ) : null}
              </div>
            ) : null}
          </section>
        );
      })}

      {showPolicyForm ? (
        <section className="panel">
          <SectionHeader
            title={editPolicyId ? "Edit ULIP policy" : "Add ULIP policy"}
            subtitle="Policy numbers are stored only as a masked identifier and hash. Multiple policies from the same insurer are supported."
            action={<button className="button ghost small" type="button" onClick={() => { setShowPolicyForm(false); setEditPolicyId(null); }}>Close</button>}
          />
          <form onSubmit={submitPolicy}>
            <FormGrid>
              <FormField label="Insurance company / provider *">
                <input
                  list="ulip-insurer-suggestions"
                  required
                  value={policyForm.provider}
                  onChange={(event) => setPolicyForm({ ...policyForm, provider: event.target.value })}
                  placeholder="e.g. ICICI Prudential Life Insurance"
                />
                <datalist id="ulip-insurer-suggestions">
                  {INSURERS.map((insurer) => <option key={insurer} value={insurer} />)}
                </datalist>
              </FormField>
              <FormField label="Policy / plan name *">
                <input
                  required
                  value={policyForm.policy_name}
                  onChange={(event) => setPolicyForm({ ...policyForm, policy_name: event.target.value })}
                  placeholder="e.g. ICICI Life LifeTime Pension Maxima"
                />
              </FormField>
              <FormField label="Policy number" hint={editPolicyId ? "Leave blank to keep the existing masked policy number." : "Masked and hashed on save; the full number is never stored."}>
                <input value={policyForm.policy_number} onChange={(event) => setPolicyForm({ ...policyForm, policy_number: event.target.value })} />
              </FormField>
              <FormField label="Policy status">
                <select value={policyForm.policy_status} onChange={(event) => setPolicyForm({ ...policyForm, policy_status: event.target.value })}>
                  <option value="Active">Active</option>
                  <option value="Matured">Matured</option>
                  <option value="Surrendered">Surrendered</option>
                </select>
              </FormField>
              <FormField label="Policy start date"><input type="date" value={policyForm.start_date} onChange={(event) => setPolicyForm({ ...policyForm, start_date: event.target.value })} /></FormField>
              <FormField label="Maturity date"><input type="date" value={policyForm.maturity_date} onChange={(event) => setPolicyForm({ ...policyForm, maturity_date: event.target.value })} /></FormField>
              <FormField label="Premium amount (INR)"><input type="number" step="any" min="0" value={policyForm.premium_amount} onChange={(event) => setPolicyForm({ ...policyForm, premium_amount: event.target.value })} /></FormField>
              <FormField label="Premium frequency">
                <select value={policyForm.premium_frequency} onChange={(event) => setPolicyForm({ ...policyForm, premium_frequency: event.target.value })}>
                  <option value="monthly">Monthly</option>
                  <option value="quarterly">Quarterly</option>
                  <option value="half-yearly">Half-yearly</option>
                  <option value="annual">Annual</option>
                  <option value="single">Single premium</option>
                </select>
              </FormField>
              <FormField label="Total invested amount (INR)" hint="Optional; if blank, the sum of fund-level invested amounts is used when available.">
                <input type="number" step="any" min="0" value={policyForm.total_invested_amount} onChange={(event) => setPolicyForm({ ...policyForm, total_invested_amount: event.target.value })} />
              </FormField>
              <FormField label="Notes"><input value={policyForm.notes} onChange={(event) => setPolicyForm({ ...policyForm, notes: event.target.value })} /></FormField>
            </FormGrid>
            <div className="form-actions">
              <button className="button" type="submit" disabled={busy}>{editPolicyId ? "Update policy" : "Save policy"}</button>
              <button className="button ghost" type="button" onClick={() => { setShowPolicyForm(false); setEditPolicyId(null); }}>Cancel</button>
            </div>
          </form>
        </section>
      ) : null}

      {showFundForm && fundPolicyId ? (
        <section className="panel">
          <SectionHeader
            title={editFundId ? "Edit ULIP fund / update NAV" : "Add ULIP underlying fund"}
            subtitle="Enter fund and scheme details, units and the latest NAV. Current value is calculated as units x NAV; blank or unmatched NAVs are flagged for verification."
            action={<button className="button ghost small" type="button" onClick={() => { setShowFundForm(false); setFundPolicyId(null); setEditFundId(null); }}>Close</button>}
          />
          <form onSubmit={submitFund}>
            <FormGrid>
              <FormField label="Fund name *">
                <input
                  required
                  value={fundForm.fund_name}
                  onChange={(event) => setFundForm({ ...fundForm, fund_name: event.target.value })}
                  placeholder="e.g. Pension Multi Cap Growth Fund"
                />
              </FormField>
              <FormField label="Fund code" hint="Exact insurer fund code (e.g. 091); used first for NAV matching.">
                <input value={fundForm.fund_code} onChange={(event) => setFundForm({ ...fundForm, fund_code: event.target.value })} placeholder="e.g. 091" />
              </FormField>
              <FormField label="Scheme identifier / SFIN" hint="Optional SFIN or scheme identifier; exact codes are matched before fund names.">
                <input value={fundForm.scheme_identifier} onChange={(event) => setFundForm({ ...fundForm, scheme_identifier: event.target.value })} placeholder="e.g. ULIF 091 11/01/10 PMCapGro 105" />
              </FormField>
              <FormField label="Latest NAV (INR per unit)" hint="Manual NAV update; leave blank only if you will refresh or verify later.">
                <input type="number" step="any" min="0" value={fundForm.nav} onChange={(event) => setFundForm({ ...fundForm, nav: event.target.value })} />
              </FormField>
              <FormField label="NAV date"><input type="date" value={fundForm.nav_date} onChange={(event) => setFundForm({ ...fundForm, nav_date: event.target.value })} /></FormField>
              <FormField label="Units *"><input required type="number" step="any" min="0" value={fundForm.units} onChange={(event) => setFundForm({ ...fundForm, units: event.target.value })} /></FormField>
              <FormField label="Investment amount in this fund (INR)" hint="Optional; used for policy/fund gain calculations.">
                <input type="number" step="any" min="0" value={fundForm.investment_amount} onChange={(event) => setFundForm({ ...fundForm, investment_amount: event.target.value })} />
              </FormField>
            </FormGrid>
            <div className="form-actions">
              <button className="button" type="submit" disabled={busy}>{editFundId ? "Update fund" : "Save fund"}</button>
              <button className="button ghost" type="button" onClick={() => { setShowFundForm(false); setFundPolicyId(null); setEditFundId(null); }}>Cancel</button>
            </div>
          </form>
        </section>
      ) : null}

      {summary?.notes?.length ? (
        <p className="tiny">
          {summary.notes.slice(0, 2).join(" ")} {summary.notes[summary.notes.length - 1]}
        </p>
      ) : null}
    </div>
  );
}
