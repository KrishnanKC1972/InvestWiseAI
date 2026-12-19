import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import {
  ApiError,
  deleteAsset,
  deleteInsurance,
  formatCurrency,
  formatDate,
  formatNumber,
  formatPercent,
  getAssets,
  getGoldRate,
  getInsurance,
  getUlipSummary,
  saveAsset,
  saveInsurance,
} from "../api";
import type { GoldRateInfo, InsurancePolicy, InsuranceSummary, OtherAssetRecord, OtherAssetSummary, UlipSummaryResponse } from "../types";
import { EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { FormField, FormGrid, MetricGrid, MetricTile } from "../components/forms";
import UlipManager from "../components/UlipManager";

const ASSET_TABS: { value: string; label: string }[] = [
  { value: "fd", label: "Post Office FD" },
  { value: "online_fd", label: "Online Platform FD" },
  { value: "savings", label: "FD & Other Bank Savings" },
  { value: "epf", label: "EPF" },
  { value: "ppf", label: "PPF" },
  { value: "vpf", label: "VPF" },
  { value: "ulip", label: "ULIPs" },
  { value: "gold", label: "Gold" },
  { value: "unlisted_shares", label: "Unlisted shares" },
  { value: "commercial_investment", label: "Commercial investments" },
  { value: "other", label: "Other" },
];

interface DetailSpec {
  key: string;
  label: string;
  type?: "text" | "number" | "date" | "select" | "checkbox";
  options?: string[];
  hint?: string;
}

const BUSINESS_INVESTMENT_SPECS: DetailSpec[] = [
  { key: "business_type", label: "Entity / business type", type: "select", options: ["private_company", "partnership", "llp", "proprietorship", "other"] },
  { key: "ownership_pct", label: "Ownership / profit share (%)", type: "number" },
  { key: "annual_profit_share", label: "Annual profit share / dividend", type: "number" },
  { key: "valuation_date", label: "Latest valuation date", type: "date" },
  { key: "valuation_basis", label: "Valuation basis", hint: "e.g. audited accounts, recent transaction, agreed valuation." },
  { key: "agreement_notes", label: "Agreement / shareholder notes" },
  { key: "notes", label: "Other notes" },
];

const FD_SPECS: DetailSpec[] = [
  { key: "principal", label: "Principal amount", type: "number" },
  { key: "current_value", label: "Current accumulated value", type: "number" },
  { key: "interest_rate", label: "Interest rate (%)", type: "number" },
  { key: "compounding", label: "Compounding", type: "select", options: ["quarterly", "monthly", "half-yearly", "annual"] },
  { key: "deposit_date", label: "Deposit date", type: "date" },
  { key: "maturity_date", label: "Maturity date", type: "date" },
  { key: "payout_frequency", label: "Interest payout frequency" },
  { key: "cumulative", label: "Cumulative FD", type: "checkbox" },
  { key: "premature_withdrawal", label: "Premature withdrawal conditions" },
  { key: "tax_treatment", label: "Tax treatment", hint: "Interest is generally taxable at slab rates; verify." },
];

const DETAIL_SPECS: Record<string, DetailSpec[]> = {
  fd: FD_SPECS,
  online_fd: [
    { key: "platform_name", label: "Platform / issuer name", hint: "e.g. Wint Wealth, Grip Invest, Jiraaf; enter issuer name if known." },
    ...FD_SPECS,
  ],
  savings: [
    { key: "current_balance", label: "Current balance", type: "number" },
    { key: "interest_rate", label: "Interest rate (%)", type: "number" },
    { key: "account_type", label: "Account type" },
  ],
  epf: [
    { key: "current_balance", label: "Current balance", type: "number" },
    { key: "monthly_contribution", label: "Monthly employee contribution", type: "number" },
    { key: "employer_contribution", label: "Monthly employer contribution", type: "number" },
    { key: "interest_rate", label: "Interest rate (%)", type: "number", hint: "Reference; verify current EPFO rate." },
    { key: "maturity_date", label: "Expected maturity date", type: "date" },
    { key: "withdrawal_eligibility", label: "Withdrawal eligibility" },
  ],
  ppf: [
    { key: "current_balance", label: "Current balance", type: "number" },
    { key: "monthly_contribution", label: "Monthly contribution", type: "number" },
    { key: "interest_rate", label: "Interest rate (%)", type: "number", hint: "Reference; verify current PPF rate." },
    { key: "maturity_date", label: "Maturity date (15 years from opening)", type: "date" },
    { key: "withdrawal_eligibility", label: "Withdrawal eligibility" },
  ],
  vpf: [
    { key: "current_balance", label: "Current balance", type: "number" },
    { key: "monthly_contribution", label: "Monthly contribution", type: "number" },
    { key: "employer_contribution", label: "Employer contribution", type: "number" },
    { key: "interest_rate", label: "Interest rate (%)", type: "number" },
    { key: "maturity_date", label: "Maturity date", type: "date" },
  ],
  ulip: [
    { key: "fund_value", label: "Current fund value", type: "number" },
    { key: "premium_amount", label: "Premium amount", type: "number" },
    { key: "premium_frequency", label: "Premium frequency", type: "select", options: ["monthly", "quarterly", "half-yearly", "annual"] },
    { key: "sum_assured", label: "Sum assured", type: "number" },
    { key: "commencement_date", label: "Commencement date", type: "date" },
    { key: "maturity_date", label: "Maturity date", type: "date" },
    { key: "premium_term_years", label: "Premium payment term (years)", type: "number" },
    { key: "premiums_paid", label: "Premiums paid to date", type: "number", hint: "Optional; otherwise estimated from commencement date." },
    { key: "surrender_value", label: "Surrender value", type: "number" },
    { key: "lock_in_years", label: "Lock-in period (years)", type: "number" },
    { key: "equity_allocation_pct", label: "Equity fund allocation (%)", type: "number" },
    { key: "debt_allocation_pct", label: "Debt fund allocation (%)", type: "number" },
    { key: "charges_pct", label: "Applicable charges (%)", type: "number" },
  ],
  gold: [
    { key: "carat", label: "Purity (carat)", type: "select", options: ["24", "22", "18", "14", "12", "10", "9"] },
    { key: "weight_grams", label: "Weight (grams)", type: "number" },
    { key: "market_rate_per_gram", label: "Current market rate (INR per gram for selected purity)", type: "number", hint: "Auto-fetched from current market data/LLM when you select purity; you can also enter your local bullion rate. Value = weight × rate." },
    { key: "form", label: "Form", type: "select", options: ["jewellery", "coins", "bars", "digital_gold", "other"] },
    { key: "rate_date", label: "Rate date", type: "date" },
    { key: "hallmark", label: "Hallmark / purity certificate" },
    { key: "notes", label: "Notes" },
  ],
  unlisted_shares: [
    { key: "number_of_shares", label: "Number of shares", type: "number" },
    { key: "purchase_price_per_share", label: "Purchase price per share", type: "number" },
    { key: "current_price_per_share", label: "Current / latest price per share", type: "number" },
    { key: "ownership_pct", label: "Ownership (%)", type: "number" },
    { key: "annual_dividend", label: "Annual dividend received", type: "number" },
    { key: "valuation_date", label: "Latest valuation date", type: "date" },
    { key: "valuation_basis", label: "Valuation basis", hint: "e.g. last funding round, audited book value, valuer report." },
    { key: "transferability", label: "Transfer / lock-in conditions" },
    { key: "notes", label: "Other notes" },
  ],
  hospital_investment: BUSINESS_INVESTMENT_SPECS,
  commercial_investment: BUSINESS_INVESTMENT_SPECS,
  other: [
    { key: "description", label: "Description" },
    { key: "current_value", label: "Current value", type: "number" },
  ],
};

const INSURANCE_TYPES = [
  { value: "health", label: "Health insurance (medical cover only)" },
  { value: "family_floater", label: "Family floater health cover (medical cover only)" },
  { value: "critical_illness", label: "Critical illness cover (protection only)" },
  { value: "personal_accident", label: "Personal accident cover (protection only)" },
  { value: "term_life", label: "Term life insurance (protection only)" },
  { value: "whole_life", label: "Whole life / savings life insurance" },
  { value: "ulip", label: "ULIP / investment-linked insurance" },
  { value: "endowment", label: "Endowment / savings life insurance" },
  { value: "money_back", label: "Money-back life policy" },
  { value: "annuity", label: "Annuity / pension policy" },
  { value: "other", label: "Other insurance policy" },
];
const HEALTH_POLICY_TYPES = new Set(["health", "family_floater", "critical_illness", "personal_accident"]);
const PROTECTION_POLICY_TYPES = new Set(["health", "family_floater", "critical_illness", "personal_accident", "term_life"]);

const INSURANCE_PROVIDERS = [
  "LIC of India", "ICICI Prudential Life", "Tata AIA Life", "HDFC Life", "SBI Life",
  "Max Life", "Bajaj Allianz Life", "Kotak Mahindra Life", "Aditya Birla Sun Life Insurance",
  "PNB MetLife", "Reliance Nippon Life", "Nippon India Life", "Canara HSBC Life",
  "Star Health", "Niva Bupa", "Care Health Insurance", "HDFC Ergo", "ICICI Lombard",
  "Bajaj Allianz General", "Tata AIG General", "New India Assurance", "National Insurance",
  "Oriental Insurance", "United India Insurance", "Other",
];

interface InsuranceForm {
  policy_type: string;
  name: string;
  provider: string;
  identifier: string;
  insured_amount: string;
  premium_amount: string;
  premium_frequency: string;
  invested_amount: string;
  current_value: string;
  maturity_value: string;
  maturity_date: string;
  insured_members: string;
  start_date: string;
  renewal_date: string;
  notes: string;
  waiting_period: string;
  room_rent_limit: string;
  copay_pct: string;
  network_hospitals: string;
  cashless: boolean;
  claim_notes: string;
}

const EMPTY_INSURANCE_FORM: InsuranceForm = {
  policy_type: "health", name: "", provider: "", identifier: "", insured_amount: "", premium_amount: "",
  premium_frequency: "annual", invested_amount: "", current_value: "", maturity_value: "", maturity_date: "",
  insured_members: "", start_date: "", renewal_date: "", notes: "",
  waiting_period: "", room_rent_limit: "", copay_pct: "", network_hospitals: "", cashless: true, claim_notes: "",
};

interface AssetForm {
  asset_type: string;
  name: string;
  institution: string;
  identifier: string;
  invested_amount: string;
  current_value: string;
  details: Record<string, any>;
}

function emptyForm(assetType: string): AssetForm {
  const details: Record<string, any> = {};
  for (const field of DETAIL_SPECS[assetType] || []) {
    details[field.key] = field.type === "checkbox" ? false : "";
  }
  if (assetType === "gold") details.carat = "22";
  return { asset_type: assetType, name: "", institution: "", identifier: "", invested_amount: "", current_value: "", details };
}

function toNum(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function detailText(details: Record<string, any>, key: string): string {
  const value = details?.[key];
  return value === null || value === undefined ? "" : String(value);
}

function analyticsSummary(asset: OtherAssetRecord): string {
  const a = asset.analytics || {};
  if (["fd", "online_fd"].includes(asset.asset_type)) {
    return `Rate ${formatPercent(a.interest_rate)} · Real return ${formatPercent(a.real_return_vs_inflation_pct)} · Maturity ${formatCurrency(a.projected_maturity_value)}`;
  }
  if (asset.asset_type === "ulip") {
    return `Return ${formatPercent(a.return_pct)} · Lock-in ${a.lock_in_active ? "active" : "over"} · Coverage ${a.coverage_multiple ?? "—"}x`;
  }
  if (["epf", "ppf", "vpf"].includes(asset.asset_type)) {
    return `Rate ${formatPercent(a.interest_rate)} · Projected maturity ${formatCurrency(a.projected_maturity_value)}`;
  }
  if (asset.asset_type === "savings") {
    return `Rate ${formatPercent(a.interest_rate)} · Liquid asset`;
  }
  if (asset.asset_type === "gold") {
    return `${a.carat ?? "—"}K · ${formatNumber(a.weight_grams, 2)} g · Rate ${formatCurrency(a.market_rate_per_gram)}/g · Value ${formatCurrency(a.current_value)}`;
  }
  if (["unlisted_shares", "commercial_investment"].includes(asset.asset_type)) {
    const parts: string[] = [];
    if (a.unrealized_gain !== undefined && a.unrealized_gain !== null) {
      parts.push(`Gain ${formatCurrency(a.unrealized_gain)} (${formatPercent(a.return_pct)})`);
    }
    if (a.ownership_pct !== undefined && a.ownership_pct !== null) {
      parts.push(`Ownership ${formatNumber(a.ownership_pct, 1)}%`);
    }
    if (a.annual_income) parts.push(`Annual income ${formatCurrency(a.annual_income)}`);
    if (a.valuation_basis) parts.push(String(a.valuation_basis));
    return parts.join(" · ");
  }
  return "";
}

export default function AssetsPage() {
  const [data, setData] = useState<OtherAssetSummary | null>(null);
  const [insurance, setInsurance] = useState<InsuranceSummary | null>(null);
  const [ulip, setUlip] = useState<UlipSummaryResponse | null>(null);
  const [ulipOpenSignal, setUlipOpenSignal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [activeType, setActiveType] = useState("fd");
  const [form, setForm] = useState<AssetForm>(emptyForm("fd"));
  const [editId, setEditId] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [insuranceForm, setInsuranceForm] = useState<InsuranceForm>(EMPTY_INSURANCE_FORM);
  const [editInsuranceId, setEditInsuranceId] = useState<string | null>(null);
  const [showInsuranceForm, setShowInsuranceForm] = useState(false);
  const [goldRateInfo, setGoldRateInfo] = useState<GoldRateInfo | null>(null);
  const [goldRateLoading, setGoldRateLoading] = useState(false);
  const [goldRateError, setGoldRateError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [assetsResult, insuranceResult, ulipResult] = await Promise.all([
        getAssets(),
        getInsurance(),
        getUlipSummary(),
      ]);
      setData(assetsResult);
      setInsurance(insuranceResult);
      setUlip(ulipResult);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load assets.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function populateGoldRate(caratValue?: string, force = false) {
    const carat = Number(caratValue || "22");
    if (!Number.isFinite(carat) || carat <= 0) return;
    setGoldRateLoading(true);
    setGoldRateError(null);
    try {
      const result = await getGoldRate(carat, force);
      setGoldRateInfo(result);
      setForm((current) => {
        if (current.asset_type !== "gold") return current;
        const details: Record<string, any> = {
          ...current.details,
          market_rate_per_gram: result.rate_per_gram,
          rate_date: result.rate_date,
        };
        const weight = toNum(String(details.weight_grams ?? "")) ?? 0;
        const currentValue = weight > 0
          ? String(Math.round(weight * result.rate_per_gram * 100) / 100)
          : current.current_value;
        return { ...current, details, current_value: currentValue };
      });
    } catch (err) {
      setGoldRateError(err instanceof ApiError ? err.message : "Could not fetch the current gold rate.");
    } finally {
      setGoldRateLoading(false);
    }
  }

  function startNew(assetType: string) {
    setActiveType(assetType);
    setForm(emptyForm(assetType));
    setEditId(null);
    setShowForm(true);
    setShowInsuranceForm(false);
    setGoldRateInfo(null);
    setGoldRateError(null);
    if (assetType === "gold") void populateGoldRate("22");
  }

  function startNewInsurance(group: "health" | "life") {
    setActiveType(group === "health" ? "health_insurance" : "life_insurance");
    setInsuranceForm({
      ...EMPTY_INSURANCE_FORM,
      policy_type: group === "health" ? "health" : "endowment",
    });
    setEditInsuranceId(null);
    setShowForm(false);
    setShowInsuranceForm(true);
  }

  function openInsuranceEdit(policy: InsurancePolicy) {
    const details = policy.details || {};
    setActiveType(HEALTH_POLICY_TYPES.has(policy.policy_type) ? "health_insurance" : "life_insurance");
    setInsuranceForm({
      policy_type: policy.policy_type || "health",
      name: policy.name || "",
      provider: policy.provider || "",
      identifier: "",
      insured_amount: String(policy.insured_amount ?? ""),
      premium_amount: String(policy.premium_amount ?? ""),
      premium_frequency: policy.premium_frequency || "annual",
      invested_amount: String(policy.invested_amount ?? ""),
      current_value: String(policy.current_value ?? ""),
      maturity_value: policy.maturity_value !== null && policy.maturity_value !== undefined ? String(policy.maturity_value) : "",
      maturity_date: policy.maturity_date || "",
      insured_members: (policy.insured_members || []).join(", "),
      start_date: policy.start_date || "",
      renewal_date: policy.renewal_date || "",
      notes: policy.notes || "",
      waiting_period: details.waiting_period ? String(details.waiting_period) : "",
      room_rent_limit: details.room_rent_limit ? String(details.room_rent_limit) : "",
      copay_pct: details.copay_pct !== null && details.copay_pct !== undefined ? String(details.copay_pct) : "",
      network_hospitals: details.network_hospitals ? String(details.network_hospitals) : "",
      cashless: details.cashless !== undefined ? Boolean(details.cashless) : true,
      claim_notes: details.claim_notes ? String(details.claim_notes) : "",
    });
    setEditInsuranceId(policy.id);
    setShowForm(false);
    setShowInsuranceForm(true);
  }

  async function submitInsurance(event: FormEvent) {
    event.preventDefault();
    if (!insuranceForm.name.trim()) {
      setError("Policy / plan name is required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const payload = {
        policy_type: insuranceForm.policy_type,
        name: insuranceForm.name.trim(),
        provider: insuranceForm.provider || null,
        identifier: insuranceForm.identifier || null,
        insured_amount: toNum(insuranceForm.insured_amount) ?? 0,
        premium_amount: toNum(insuranceForm.premium_amount) ?? 0,
        premium_frequency: insuranceForm.premium_frequency,
        invested_amount: toNum(insuranceForm.invested_amount) ?? 0,
        current_value: toNum(insuranceForm.current_value) ?? 0,
        maturity_value: toNum(insuranceForm.maturity_value),
        maturity_date: insuranceForm.maturity_date || null,
        insured_members: insuranceForm.insured_members.split(",").map((item) => item.trim()).filter(Boolean),
        start_date: insuranceForm.start_date || null,
        renewal_date: insuranceForm.renewal_date || null,
        notes: insuranceForm.notes || null,
        details: {
          waiting_period: insuranceForm.waiting_period || null,
          room_rent_limit: insuranceForm.room_rent_limit || null,
          copay_pct: toNum(insuranceForm.copay_pct),
          network_hospitals: insuranceForm.network_hospitals || null,
          cashless: insuranceForm.cashless,
          claim_notes: insuranceForm.claim_notes || null,
        },
      };
      const result = await saveInsurance(payload, editInsuranceId || undefined);
      setInsurance(result.summary);
      setMessage(editInsuranceId ? "Insurance policy updated." : "Insurance policy saved.");
      setShowInsuranceForm(false);
      setEditInsuranceId(null);
      setInsuranceForm(EMPTY_INSURANCE_FORM);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the insurance policy.");
    } finally {
      setBusy(false);
    }
  }

  async function removeInsurance(id: string) {
    if (!window.confirm("Delete this insurance policy? This cannot be undone.")) return;
    setBusy(true);
    setError(null);
    try {
      const result = await deleteInsurance(id);
      setInsurance(result.summary);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the insurance policy.");
    } finally {
      setBusy(false);
    }
  }

  function setDetail(key: string, value: any) {
    setForm((current) => {
      const details: Record<string, any> = { ...current.details, [key]: value };
      if (current.asset_type === "gold") {
        const weight = toNum(String(details.weight_grams ?? "")) ?? 0;
        const rate = toNum(String(details.market_rate_per_gram ?? "")) ?? 0;
        if (weight > 0 && rate > 0) {
          const calculated = weight * rate;
          return { ...current, details, current_value: String(Math.round(calculated * 100) / 100) };
        }
      }
      return { ...current, details };
    });
  }

  function openEdit(asset: OtherAssetRecord) {
    setActiveType(asset.asset_type);
    setGoldRateInfo(null);
    setGoldRateError(null);
    setForm({
      asset_type: asset.asset_type,
      name: asset.name,
      institution: asset.institution || "",
      identifier: "",
      invested_amount: asset.invested_amount === null ? "" : String(asset.invested_amount),
      current_value: asset.current_value === null ? "" : String(asset.current_value),
      details: { ...(asset.details || {}) },
    });
    setEditId(asset.id);
    setShowForm(true);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!form.name.trim()) {
      setError("Asset name is required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const payload = {
        asset_type: form.asset_type,
        name: form.name.trim(),
        institution: form.institution || null,
        identifier: form.identifier || null,
        invested_amount: toNum(form.invested_amount),
        current_value: toNum(form.current_value),
        details: form.details,
      };
      await saveAsset(payload, editId || undefined);
      setMessage(editId ? "Asset updated." : "Asset saved. Duplicate type/name/account rows update the existing record.");
      setShowForm(false);
      setEditId(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the asset.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    if (!window.confirm("Delete this asset? This cannot be undone.")) return;
    setBusy(true);
    try {
      const result = await deleteAsset(id);
      setData(result.summary);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the asset.");
    } finally {
      setBusy(false);
    }
  }

  const typeTotals = data?.totals || {};
  const insuranceInvestmentValue = insurance?.totals.total_current_value || 0;
  const trackedUlipValue = ulip?.summary.total_current_value || 0;
  const ulipTotalValue = trackedUlipValue + (typeTotals.ulip || 0);
  const totalOtherAssets = (typeTotals.total_current_value || 0) + insuranceInvestmentValue + trackedUlipValue;
  const filtered = (data?.assets || []).filter((asset) =>
    activeType === "commercial_investment"
      ? ["commercial_investment", "hospital_investment"].includes(asset.asset_type)
      : asset.asset_type === activeType,
  );
  const specs = DETAIL_SPECS[form.asset_type] || [];
  const healthPolicies = (insurance?.policies || []).filter((policy) => HEALTH_POLICY_TYPES.has(policy.policy_type));
  const lifePolicies = (insurance?.policies || []).filter((policy) => !HEALTH_POLICY_TYPES.has(policy.policy_type));
  const isHealthTab = activeType === "health_insurance";
  const isLifeTab = activeType === "life_insurance";
  const isUlipTab = activeType === "ulip";
  const isHealthForm = HEALTH_POLICY_TYPES.has(insuranceForm.policy_type);
  const isProtectionLifeForm = PROTECTION_POLICY_TYPES.has(insuranceForm.policy_type);
  const availableInsuranceTypes = INSURANCE_TYPES.filter((item) =>
    isHealthTab ? HEALTH_POLICY_TYPES.has(item.value) : !HEALTH_POLICY_TYPES.has(item.value),
  );

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Other investments</span>
          <h2>Other Investments & Assets</h2>
          <p>
            Record Post Office FDs, online platform FDs (such as Wint Wealth, Grip Invest or Jiraaf),
            FD & Other Bank Savings, EPF/PPF/VPF, ULIPs, gold, unlisted shares, commercial business investments,
            health/term cover and insurance investments from providers such as LIC, Tata AIA and
            ICICI Prudential Life. Gold value is calculated from carat, weight and the current market
            rate you enter. Account and policy numbers are stored only as masked identifiers and
            hashes. Real estate is managed separately in the Properties module.
          </p>
        </div>
        <div className="form-actions">
          <Link className="button secondary" to="/properties">Properties & real estate</Link>
          <button
            className="button"
            onClick={() => {
              if (isHealthTab) startNewInsurance("health");
              else if (isLifeTab) startNewInsurance("life");
              else if (isUlipTab) {
                setShowForm(false);
                setEditId(null);
                setUlipOpenSignal((current) => current + 1);
              } else startNew(activeType);
            }}
          >
            <Plus size={16} /> Add {isHealthTab ? "health insurance" : isLifeTab ? "life insurance" : isUlipTab ? "ULIP policy" : ASSET_TABS.find((tab) => tab.value === activeType)?.label.toLowerCase()}
          </button>
        </div>
      </section>

      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}
      {loading ? <Loading label="Loading assets…" /> : null}

      {data && !loading ? (
        <>
          <MetricGrid>
            <MetricTile
              label="Total other assets"
              value={formatCurrency(totalOtherAssets)}
              hint={`Includes tracked ULIPs of ${formatCurrency(trackedUlipValue)} and insurance investment value of ${formatCurrency(insuranceInvestmentValue)}`}
              tone="blue"
            />
            <MetricTile label="Post Office FD" value={formatCurrency(typeTotals.fd)} />
            <MetricTile label="Online Platform FD" value={formatCurrency(typeTotals.online_fd)} hint="Wint Wealth, Grip Invest, Jiraaf, etc." />
            <MetricTile label="Provident funds" value={formatCurrency(typeTotals.provident_fund)} />
            <MetricTile
              label="ULIPs"
              value={formatCurrency(ulipTotalValue)}
              hint={`${ulip?.summary.policy_count || 0} policy(ies), ${ulip?.summary.fund_count || 0} fund(s)`}
            />
            <MetricTile label="FD & Other Bank Savings" value={formatCurrency(typeTotals.savings)} />
            <MetricTile label="Gold" value={formatCurrency(typeTotals.gold)} />
            <MetricTile label="Unlisted shares" value={formatCurrency(typeTotals.unlisted_shares)} />
            <MetricTile label="Commercial investments" value={formatCurrency((typeTotals.commercial_investment || 0) + (typeTotals.hospital_investment || 0))} />
            <MetricTile label="Other" value={formatCurrency(typeTotals.other)} />
            <MetricTile label="Health cover (medical only)" value={formatCurrency(insurance?.totals.total_health_sum_insured)} tone="green" />
            <MetricTile label="Life insurance cover" value={formatCurrency(insurance?.totals.total_life_sum_insured)} tone="blue" />
            <MetricTile label="Annual insurance premium" value={formatCurrency(insurance?.totals.total_annual_premium)} />
            <MetricTile label="Insurance investment value" value={formatCurrency(insurance?.totals.total_current_value)} tone="blue" />
            <MetricTile label={`Life policies at ${insurance?.totals.life_insurance_assumed_return_pct ?? 7}% assumed`} value={formatCurrency(insurance?.totals.total_illustrative_maturity_value)} hint="Illustrative maturity value on invested amount; not guaranteed" />
          </MetricGrid>
          <Notice tone="warn">
            {data.notes.join(" ")} {insurance?.notes.join(" ")} Property values, rental yields and ULIP returns are not guaranteed; do not surrender a ULIP without checking penalties, tax and insurance cover.{" "}
            <Link to="/properties">Manage real estate in Properties</Link>.
          </Notice>

          <section className="panel">
            <SectionHeader title="Asset register" subtitle="Select a category, add records, and review type-specific analysis." />
            <div className="tab-row">
              {ASSET_TABS.map((tab) => (
                <button
                  key={tab.value}
                  className={`tab-button ${activeType === tab.value ? "active" : ""}`}
                  onClick={() => {
                    setActiveType(tab.value);
                    setShowInsuranceForm(false);
                    setShowForm(false);
                    setEditId(null);
                  }}
                >
                  {tab.label}
                </button>
              ))}
              <button
                className={`tab-button ${isHealthTab ? "active" : ""}`}
                onClick={() => { setActiveType("health_insurance"); setShowForm(false); setShowInsuranceForm(false); }}
              >
                Health insurance
              </button>
              <button
                className={`tab-button ${isLifeTab ? "active" : ""}`}
                onClick={() => { setActiveType("life_insurance"); setShowForm(false); setShowInsuranceForm(false); }}
              >
                Life insurance
              </button>
            </div>
            {isUlipTab ? (
              <UlipManager
                summary={ulip}
                onSummaryChange={setUlip}
                openNewPolicySignal={ulipOpenSignal}
              />
            ) : isHealthTab ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Health policy / plan</th><th>Provider</th><th>Insured members</th><th className="right">Sum insured</th><th className="right">Premium</th><th>Renewal</th><th>Cover notes</th><th></th></tr>
                  </thead>
                  <tbody>
                    {healthPolicies.map((policy) => (
                      <tr key={policy.id}>
                        <td>
                          <strong>{policy.name}</strong>
                          <small className="cell-sub">{policy.policy_type_label || policy.policy_type}{policy.identifier_masked ? ` · ${policy.identifier_masked}` : ""}</small>
                        </td>
                        <td>{policy.provider || "—"}</td>
                        <td>{policy.insured_members?.length ? policy.insured_members.join(", ") : "—"}</td>
                        <td className="right">{formatCurrency(policy.insured_amount)}</td>
                        <td className="right">
                          {formatCurrency(policy.annual_premium ?? policy.premium_amount)}
                          <small className="cell-sub">{policy.premium_frequency} · paid {formatCurrency(policy.premium_amount)}</small>
                        </td>
                        <td>{formatDate(policy.renewal_date)}{policy.renewal_due_soon ? <span className="badge tone-amber">Due</span> : null}</td>
                        <td className="small-muted">
                          <span className="badge tone-slate">Medical cover only · no return</span>
                          {policy.details?.waiting_period ? ` ${policy.details.waiting_period}.` : ""}
                          {policy.details?.room_rent_limit ? ` Room rent: ${policy.details.room_rent_limit}.` : ""}
                          {policy.details?.copay_pct !== null && policy.details?.copay_pct !== undefined ? ` Co-pay: ${policy.details.copay_pct}%.` : ""}
                          {policy.notes ? ` ${policy.notes}` : ""}
                        </td>
                        <td>
                          <div className="row-gap">
                            <button className="icon-button" title="Edit" onClick={() => openInsuranceEdit(policy)}><Pencil size={15} /></button>
                            <button className="icon-button" title="Delete" onClick={() => removeInsurance(policy.id)}><Trash2 size={15} /></button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!healthPolicies.length ? <EmptyState title="No health insurance policies recorded" detail="Use Add health insurance to record provider, sum insured, premium and medical cover details." /> : null}
              </div>
            ) : isLifeTab ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Life policy / plan</th><th>Provider</th><th>Insured members</th><th className="right">Life cover</th><th className="right">Invested</th><th className="right">Current value</th><th className="right">Premium</th><th>Renewal / maturity</th><th>Notes</th><th></th></tr>
                  </thead>
                  <tbody>
                    {lifePolicies.map((policy) => (
                      <tr key={policy.id}>
                        <td>
                          <strong>{policy.name}</strong>
                          <small className="cell-sub">{policy.policy_type_label || policy.policy_type}{policy.identifier_masked ? ` · ${policy.identifier_masked}` : ""}</small>
                        </td>
                        <td>{policy.provider || "—"}</td>
                        <td>{policy.insured_members?.length ? policy.insured_members.join(", ") : "—"}</td>
                        <td className="right">{formatCurrency(policy.insured_amount)}</td>
                        <td className="right">{policy.is_investment_policy ? formatCurrency(policy.invested_amount) : "—"}</td>
                        <td className="right">
                          {policy.is_investment_policy ? (
                            <>
                              {formatCurrency(policy.current_value)}
                              <small className="cell-sub">gain {formatCurrency(policy.unrealized_gain)}</small>
                              {policy.illustrative_maturity_value ? (
                                <small className="cell-sub">at {policy.assumed_return_pct ?? 7}% assumed: {formatCurrency(policy.illustrative_maturity_value)}</small>
                              ) : null}
                            </>
                          ) : (
                            <span className="badge tone-slate">Term protection only · no return</span>
                          )}
                        </td>
                        <td className="right">
                          {formatCurrency(policy.annual_premium ?? policy.premium_amount)}
                          <small className="cell-sub">{policy.premium_frequency} · paid {formatCurrency(policy.premium_amount)}</small>
                        </td>
                        <td>
                          {formatDate(policy.renewal_date)}
                          {policy.renewal_due_soon ? <span className="badge tone-amber">Due</span> : null}
                          {policy.maturity_date ? <small className="cell-sub">Maturity {formatDate(policy.maturity_date)}{policy.maturity_value ? ` · ${formatCurrency(policy.maturity_value)}` : ""}</small> : null}
                        </td>
                        <td className="small-muted">{policy.notes || "—"}</td>
                        <td>
                          <div className="row-gap">
                            <button className="icon-button" title="Edit" onClick={() => openInsuranceEdit(policy)}><Pencil size={15} /></button>
                            <button className="icon-button" title="Delete" onClick={() => removeInsurance(policy.id)}><Trash2 size={15} /></button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!lifePolicies.length ? <EmptyState title="No life insurance policies recorded" detail="Use Add life insurance to record term cover or life investment policies (ULIP, endowment, money-back, whole life, annuity)." /> : null}
              </div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Name</th><th>Institution</th><th>Identifier</th><th>Invested</th><th>Current value</th><th>Analysis</th><th></th></tr>
                  </thead>
                  <tbody>
                    {filtered.map((asset) => (
                      <tr key={asset.id}>
                        <td><strong>{asset.name}</strong><small className="cell-sub">{ASSET_TABS.find((tab) => tab.value === asset.asset_type)?.label || (asset.asset_type === "hospital_investment" ? "Commercial investments" : asset.asset_type.replace(/_/g, " "))}</small></td>
                        <td>{asset.institution || "—"}</td>
                        <td>{asset.identifier_masked || "—"}</td>
                        <td>{formatCurrency(asset.invested_amount)}</td>
                        <td>{formatCurrency(asset.current_value)}</td>
                        <td className="small-muted">{analyticsSummary(asset)}</td>
                        <td>
                          <div className="row-gap">
                            <button className="icon-button" title="Edit" onClick={() => openEdit(asset)}><Pencil size={15} /></button>
                            <button className="icon-button" title="Delete" onClick={() => remove(asset.id)}><Trash2 size={15} /></button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!filtered.length ? <EmptyState title={`No ${ASSET_TABS.find((tab) => tab.value === activeType)?.label.toLowerCase()} recorded`} detail="Use the Add button to record one." /> : null}
              </div>
            )}
          </section>

          {showForm && !isUlipTab ? (
            <section className="panel">
              <SectionHeader
                title={editId ? "Edit asset" : `Add ${ASSET_TABS.find((tab) => tab.value === form.asset_type)?.label.toLowerCase()}`}
                subtitle="Provide the values you know. Missing fields are shown as unavailable, not estimated."
                action={<button className="button ghost small" onClick={() => { setShowForm(false); setEditId(null); }}>Close</button>}
              />
              <form onSubmit={submit}>
                <FormGrid>
                  <FormField label="Asset type">
                    <select
                      value={form.asset_type}
                      onChange={(e) => {
                        const nextType = e.target.value;
                        setActiveType(nextType);
                        setForm(emptyForm(nextType));
                        setEditId(null);
                        setGoldRateInfo(null);
                        setGoldRateError(null);
                        if (nextType === "gold") void populateGoldRate("22");
                      }}
                      disabled={Boolean(editId)}
                    >
                      {ASSET_TABS.map((tab) => <option key={tab.value} value={tab.value}>{tab.label}</option>)}
                    </select>
                  </FormField>
                  <FormField label="Name *"><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></FormField>
                  <FormField label="Institution / provider"><input value={form.institution} onChange={(e) => setForm({ ...form, institution: e.target.value })} /></FormField>
                  <FormField label="Account / policy / folio number" hint="Masked and hashed on save; full number is not stored."><input value={form.identifier} onChange={(e) => setForm({ ...form, identifier: e.target.value })} /></FormField>
                  <FormField label="Invested amount" hint="Optional; may be derived from details."><input type="number" step="any" value={form.invested_amount} onChange={(e) => setForm({ ...form, invested_amount: e.target.value })} /></FormField>
                  <FormField
                    label="Current value"
                    hint={form.asset_type === "gold"
                      ? "Auto-calculated as weight × current market rate per gram for the selected purity."
                      : "Optional; may be derived from details."}
                  >
                    <input type="number" step="any" value={form.current_value} onChange={(e) => setForm({ ...form, current_value: e.target.value })} />
                  </FormField>
                </FormGrid>
                <h3>Type-specific details</h3>
                <FormGrid>
                  {specs.map((spec) => (
                    <FormField key={spec.key} label={spec.label} hint={spec.hint}>
                      {spec.type === "select" ? (
                        <select
                          value={form.details[spec.key] ?? ""}
                          onChange={(e) => {
                            const nextValue = e.target.value;
                            setDetail(spec.key, nextValue);
                            if (form.asset_type === "gold" && spec.key === "carat") {
                              void populateGoldRate(nextValue);
                            }
                          }}
                        >
                          <option value="">Select</option>
                          {(spec.options || []).map((option) => <option key={option} value={option}>{option.replace(/_/g, " ")}</option>)}
                        </select>
                      ) : spec.type === "checkbox" ? (
                        <input type="checkbox" checked={Boolean(form.details[spec.key])} onChange={(e) => setDetail(spec.key, e.target.checked)} />
                      ) : (
                        <input
                          type={spec.type || "text"}
                          step={spec.type === "number" ? "any" : undefined}
                          value={form.details[spec.key] ?? ""}
                          onChange={(e) => setDetail(spec.key, spec.type === "number" ? toNum(e.target.value) : e.target.value)}
                        />
                      )}
                    </FormField>
                  ))}
                </FormGrid>
                {form.asset_type === "gold" ? (
                  <div className="form-actions" style={{ justifyContent: "flex-start", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                    <button
                      type="button"
                      className="button secondary small"
                      onClick={() => void populateGoldRate(String(form.details.carat || "22"), true)}
                      disabled={goldRateLoading || busy}
                    >
                      <RefreshCw size={14} /> {goldRateLoading ? "Fetching current rate..." : "Fetch current market rate"}
                    </button>
                    {goldRateInfo ? (
                      <span className="badge tone-green">
                        {goldRateInfo.source} · {formatDate(goldRateInfo.rate_date)}
                      </span>
                    ) : null}
                    {goldRateInfo?.used_llm ? <span className="badge tone-blue">LLM: {goldRateInfo.llm_provider}</span> : null}
                    {goldRateInfo?.is_fallback ? <span className="badge tone-amber">Fallback reference rate</span> : null}
                    {goldRateError ? <span className="small-muted">{goldRateError}</span> : null}
                  </div>
                ) : null}
                {form.asset_type === "gold" && goldRateInfo?.note ? <p className="tiny">{goldRateInfo.note}</p> : null}
                <div className="form-actions">
                  <button className="button" type="submit" disabled={busy}>{editId ? "Update asset" : "Save asset"}</button>
                  <button className="button ghost" type="button" onClick={() => { setShowForm(false); setEditId(null); }}>Cancel</button>
                </div>
              </form>
            </section>
          ) : null}

          {showInsuranceForm ? (
            <section className="panel">
              <SectionHeader
                title={editInsuranceId
                  ? (isHealthForm ? "Edit health insurance policy" : "Edit life insurance policy")
                  : (isHealthForm ? "Add health insurance policy" : "Add life insurance policy")}
                subtitle={isHealthForm
                  ? "Health insurance provides medical benefits only — no investment return. Record provider, sum insured, premium and medical cover terms. Policy numbers are stored masked and hashed."
                  : "Life insurance combines life cover with protection or investments (term, ULIP, endowment, money-back, whole life, annuity). Record provider, sum assured, premium and, for savings policies, invested/current values. Policy numbers are stored masked and hashed."}
                action={<button className="button ghost small" onClick={() => { setShowInsuranceForm(false); setEditInsuranceId(null); }}>Close</button>}
              />
              <form onSubmit={submitInsurance}>
                <FormGrid>
                  <FormField label="Policy / plan name *"><input required value={insuranceForm.name} onChange={(e) => setInsuranceForm({ ...insuranceForm, name: e.target.value })} placeholder={isHealthForm ? "e.g. Family Health Optima" : "e.g. Tata AIA Wealth Max / LIC Jeevan Anand"} /></FormField>
                  <FormField label="Policy type" hint={isHealthForm ? "Health-related policies only." : "Life insurance / investment policies only."}>
                    <select value={insuranceForm.policy_type} onChange={(e) => setInsuranceForm({ ...insuranceForm, policy_type: e.target.value })}>
                      {availableInsuranceTypes.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                    </select>
                  </FormField>
                  <FormField label="Insurance provider / insurer" hint={isHealthForm ? "e.g. Star Health, Niva Bupa, Care Health, HDFC Ergo, ICICI Lombard." : "Select or type: LIC, Tata AIA, ICICI Prudential Life, HDFC Life, SBI Life, Max Life, etc."}>
                    <input
                      list="insurance-provider-suggestions"
                      value={insuranceForm.provider}
                      onChange={(e) => setInsuranceForm({ ...insuranceForm, provider: e.target.value })}
                      placeholder={isHealthForm ? "e.g. Star Health / Niva Bupa" : "e.g. Tata AIA Life / ICICI Prudential Life"}
                    />
                    <datalist id="insurance-provider-suggestions">
                      {INSURANCE_PROVIDERS.map((provider) => <option key={provider} value={provider} />)}
                    </datalist>
                  </FormField>
                  <FormField label="Policy number" hint="Masked and hashed on save; full number is not stored."><input value={insuranceForm.identifier} onChange={(e) => setInsuranceForm({ ...insuranceForm, identifier: e.target.value })} /></FormField>
                  <FormField label={isHealthForm ? "Sum insured (INR) *" : "Life cover / sum assured (INR) *"}>
                    <input required type="number" step="any" min="0" value={insuranceForm.insured_amount} onChange={(e) => setInsuranceForm({ ...insuranceForm, insured_amount: e.target.value })} />
                  </FormField>
                  <FormField label="Premium paid (INR)"><input type="number" step="any" min="0" value={insuranceForm.premium_amount} onChange={(e) => setInsuranceForm({ ...insuranceForm, premium_amount: e.target.value })} /></FormField>
                  <FormField label="Premium frequency">
                    <select value={insuranceForm.premium_frequency} onChange={(e) => setInsuranceForm({ ...insuranceForm, premium_frequency: e.target.value })}>
                      <option value="annual">Annual</option>
                      <option value="half-yearly">Half-yearly</option>
                      <option value="quarterly">Quarterly</option>
                      <option value="monthly">Monthly</option>
                    </select>
                  </FormField>
                  <FormField label="Insured members" hint="Comma separated: Self, Spouse, Children, Parents."><input value={insuranceForm.insured_members} onChange={(e) => setInsuranceForm({ ...insuranceForm, insured_members: e.target.value })} /></FormField>
                  <FormField label="Policy start date"><input type="date" value={insuranceForm.start_date} onChange={(e) => setInsuranceForm({ ...insuranceForm, start_date: e.target.value })} /></FormField>
                  <FormField label={isHealthForm ? "Renewal / next premium date" : "Next premium / renewal date"}><input type="date" value={insuranceForm.renewal_date} onChange={(e) => setInsuranceForm({ ...insuranceForm, renewal_date: e.target.value })} /></FormField>
                  <FormField label="Other notes"><input value={insuranceForm.notes} onChange={(e) => setInsuranceForm({ ...insuranceForm, notes: e.target.value })} /></FormField>
                </FormGrid>
                {isHealthForm ? (
                  <>
                    <h3>Health cover terms</h3>
                    <FormGrid>
                      <FormField label="Waiting period" hint="e.g. 30 days initial, 2 years pre-existing."><input value={insuranceForm.waiting_period} onChange={(e) => setInsuranceForm({ ...insuranceForm, waiting_period: e.target.value })} /></FormField>
                      <FormField label="Room rent limit"><input value={insuranceForm.room_rent_limit} onChange={(e) => setInsuranceForm({ ...insuranceForm, room_rent_limit: e.target.value })} placeholder="e.g. 1% of sum insured / no limit" /></FormField>
                      <FormField label="Co-pay (%)"><input type="number" step="any" min="0" value={insuranceForm.copay_pct} onChange={(e) => setInsuranceForm({ ...insuranceForm, copay_pct: e.target.value })} /></FormField>
                      <FormField label="Network hospitals"><input value={insuranceForm.network_hospitals} onChange={(e) => setInsuranceForm({ ...insuranceForm, network_hospitals: e.target.value })} placeholder="e.g. Cashless network across India" /></FormField>
                      <FormField label="Cashless facility available?">
                        <input type="checkbox" checked={insuranceForm.cashless} onChange={(e) => setInsuranceForm({ ...insuranceForm, cashless: e.target.checked })} />
                      </FormField>
                      <FormField label="Claim notes / conditions"><input value={insuranceForm.claim_notes} onChange={(e) => setInsuranceForm({ ...insuranceForm, claim_notes: e.target.value })} /></FormField>
                    </FormGrid>
                    <Notice tone="warn">
                      <strong>Health insurance:</strong> provides medical benefits only. There is no maturity or investment return, so investment/current values are not recorded and nothing is added to net worth.
                    </Notice>
                  </>
                ) : isProtectionLifeForm ? (
                  <Notice tone="warn">
                    <strong>Term life insurance:</strong> provides life cover only with no maturity or investment return. The sum assured is tracked as life cover; no investment value is added to net worth.
                  </Notice>
                ) : (
                  <>
                    <h3>Life insurance investment values (coverage + assumed return)</h3>
                    <p className="small-muted">
                      Life insurance savings/investment policies provide life cover and build value. Current value is included in net worth and total investments;
                      illustrative maturity value uses the configured <strong>{insurance?.totals.life_insurance_assumed_return_pct ?? 7}% p.a.</strong> assumed average return on the invested amount. Actual returns are not guaranteed.
                    </p>
                    <FormGrid>
                      <FormField label="Capital invested (INR)" hint="Premiums/amount invested in the policy."><input type="number" step="any" min="0" value={insuranceForm.invested_amount} onChange={(e) => setInsuranceForm({ ...insuranceForm, invested_amount: e.target.value })} /></FormField>
                      <FormField label="Current policy / fund value (INR)" hint="ULIP fund value or surrender/accumulated value. Included in net worth when entered."><input type="number" step="any" min="0" value={insuranceForm.current_value} onChange={(e) => setInsuranceForm({ ...insuranceForm, current_value: e.target.value })} /></FormField>
                      <FormField label="Maturity / sum assured payout (INR)"><input type="number" step="any" min="0" value={insuranceForm.maturity_value} onChange={(e) => setInsuranceForm({ ...insuranceForm, maturity_value: e.target.value })} /></FormField>
                      <FormField label="Maturity date" hint="Used with the policy start date to estimate the illustrative maturity value."><input type="date" value={insuranceForm.maturity_date} onChange={(e) => setInsuranceForm({ ...insuranceForm, maturity_date: e.target.value })} /></FormField>
                    </FormGrid>
                  </>
                )}
                <div className="form-actions">
                  <button className="button" type="submit" disabled={busy}>{editInsuranceId ? "Update policy" : "Save policy"}</button>
                  <button className="button ghost" type="button" onClick={() => { setShowInsuranceForm(false); setEditInsuranceId(null); }}>Cancel</button>
                </div>
              </form>
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
