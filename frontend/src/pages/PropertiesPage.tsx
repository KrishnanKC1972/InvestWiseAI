import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Building2, Eye, History, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import {
  ApiError,
  deleteProperty,
  formatCurrency,
  formatDate,
  formatNumber,
  formatPercent,
  getLoans,
  getProperties,
  getPropertyValuations,
  saveProperty,
} from "../api";
import type { LoanRecord, PropertyRecord, PropertySummary, PropertyValuation } from "../types";
import { EmptyState, ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import { FormField, FormGrid, MetricGrid, MetricTile } from "../components/forms";

const PROPERTY_TYPES = [
  { code: "primary_residence", label: "Primary residence" },
  { code: "second_home", label: "Second residential property" },
  { code: "residential_apartment", label: "Apartment / Flat" },
  { code: "commercial", label: "Commercial property" },
  { code: "agricultural_land", label: "Agricultural land" },
  { code: "paddy_field", label: "Paddy field" },
  { code: "plantation", label: "Coconut / Mango plantation" },
  { code: "vacant_land", label: "Vacant land" },
  { code: "plot", label: "Plot" },
  { code: "other", label: "Other property" },
];
const OWNERSHIP_TYPES = [
  { code: "self", label: "Self" },
  { code: "spouse", label: "Spouse" },
  { code: "joint", label: "Joint" },
  { code: "family", label: "Family" },
  { code: "other", label: "Other" },
];
const OCCUPANCY_TYPES = [
  { code: "self_occupied", label: "Self-occupied" },
  { code: "rented", label: "Rented" },
  { code: "vacant", label: "Vacant" },
  { code: "agriculture", label: "Agricultural use" },
];
const LAND_UNITS = ["acre", "cent", "hectare", "sq_ft", "sq_m", "guntha", "other"];
const LAND_UNIT_LABELS: Record<string, string> = {
  acre: "Acre",
  cent: "Cent",
  hectare: "Hectare",
  sq_ft: "Square feet",
  sq_m: "Square metre",
  guntha: "Guntha",
  other: "Other",
};

function landUnitLabel(unit: string): string {
  return LAND_UNIT_LABELS[unit] || unit.replace(/_/g, " ");
}

interface PropertyForm {
  name: string;
  property_type: string;
  location: string;
  address: string;
  ownership_type: string;
  ownership_pct: string;
  purchase_date: string;
  purchase_price: string;
  acquisition_costs: string;
  current_value: string;
  valuation_date: string;
  valuation_source: string;
  valuation_notes: string;
  occupancy: string;
  monthly_rent: string;
  annual_maintenance: string;
  outstanding_loan: string;
  linked_loan_id: string;
  notes: string;
  land_area: string;
  land_unit: string;
  land_classification: string;
  irrigation: string;
  current_usage: string;
  value_per_unit: string;
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyForm(): PropertyForm {
  return {
    name: "",
    property_type: "primary_residence",
    location: "",
    address: "",
    ownership_type: "self",
    ownership_pct: "100",
    purchase_date: "",
    purchase_price: "",
    acquisition_costs: "",
    current_value: "",
    valuation_date: today(),
    valuation_source: "Manual estimate",
    valuation_notes: "",
    occupancy: "self_occupied",
    monthly_rent: "",
    annual_maintenance: "",
    outstanding_loan: "",
    linked_loan_id: "",
    notes: "",
    land_area: "",
    land_unit: "",
    land_classification: "",
    irrigation: "",
    current_usage: "",
    value_per_unit: "",
  };
}

function formFromProperty(item: PropertyRecord): PropertyForm {
  const s = (value: number | string | null | undefined) => (value === null || value === undefined ? "" : String(value));
  return {
    name: item.name,
    property_type: item.property_type,
    location: item.location || "",
    address: item.address || "",
    ownership_type: item.ownership_type || "self",
    ownership_pct: s(item.ownership_pct),
    purchase_date: item.purchase_date || "",
    purchase_price: s(item.purchase_price),
    acquisition_costs: s(item.acquisition_costs),
    current_value: s(item.current_value),
    valuation_date: item.valuation_date || today(),
    valuation_source: item.valuation_source || "",
    valuation_notes: "",
    occupancy: item.occupancy || "self_occupied",
    monthly_rent: s(item.monthly_rent),
    annual_maintenance: s(item.annual_maintenance),
    outstanding_loan: s(item.manual_outstanding_loan ?? item.outstanding_loan),
    linked_loan_id: item.linked_loan_id || "",
    notes: item.notes || "",
    land_area: s(item.land_area),
    land_unit: item.land_unit || "",
    land_classification: item.land_classification || "",
    irrigation: item.irrigation || "",
    current_usage: item.current_usage || "",
    value_per_unit: s(item.value_per_unit),
  };
}

function toNum(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export default function PropertiesPage() {
  const [data, setData] = useState<PropertySummary | null>(null);
  const [loans, setLoans] = useState<LoanRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [form, setForm] = useState<PropertyForm>(emptyForm());
  const [editId, setEditId] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [detailsId, setDetailsId] = useState<string | null>(null);
  const [historyId, setHistoryId] = useState<string | null>(null);
  const [valuations, setValuations] = useState<Record<string, PropertyValuation[]>>({});
  const [filters, setFilters] = useState({ property_type: "", location: "", ownership_type: "" });
  const formRef = useRef<HTMLElement | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [propertiesResult, loansResult] = await Promise.allSettled([getProperties(), getLoans()]);
      if (propertiesResult.status === "rejected") throw propertiesResult.reason;
      setData(propertiesResult.value);
      if (loansResult.status === "fulfilled") {
        setLoans(loansResult.value.loans || []);
      } else {
        setLoans([]);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load properties.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (showForm) {
      formRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [showForm, editId]);

  const propertyTypes = data?.property_types?.length ? data.property_types : PROPERTY_TYPES;
  const ownershipTypes = data?.ownership_types?.length ? data.ownership_types : OWNERSHIP_TYPES;
  const occupancyTypes = data?.occupancy_types?.length ? data.occupancy_types : OCCUPANCY_TYPES;
  const landUnits = data?.land_units?.length ? data.land_units : LAND_UNITS;
  const loanOptions = loans.map((loan) => ({
    id: loan.id,
    label: `${loan.loan_label || loan.loan_type}${loan.lender ? ` · ${loan.lender}` : ""}${loan.loan_account_masked ? ` (${loan.loan_account_masked})` : ""} · outstanding ${formatCurrency(loan.outstanding_principal)}`,
  }));
  const locations = useMemo(() => {
    if (data?.locations?.length) return data.locations;
    return Array.from(new Set((data?.properties || []).map((item) => item.location).filter(Boolean) as string[])).sort();
  }, [data]);

  const filteredProperties = useMemo(() => {
    return (data?.properties || []).filter((item) => {
      if (filters.property_type && item.property_type !== filters.property_type) return false;
      if (filters.location && (item.location || "") !== filters.location) return false;
      if (filters.ownership_type && item.ownership_type !== filters.ownership_type) return false;
      return true;
    });
  }, [data, filters]);

  const hasFilters = Boolean(filters.property_type || filters.location || filters.ownership_type);
  const linkedLoan = loans.find((loan) => loan.id === form.linked_loan_id) || null;

  function setField<K extends keyof PropertyForm>(key: K, value: PropertyForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function startNew() {
    setForm(emptyForm());
    setEditId(null);
    setError(null);
    setMessage(null);
    setShowForm(true);
  }

  function openEdit(item: PropertyRecord) {
    setForm(formFromProperty(item));
    setEditId(item.id);
    setError(null);
    setMessage(null);
    setShowForm(true);
  }

  function closeForm() {
    setShowForm(false);
    setEditId(null);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!form.name.trim()) {
      setError("Property name is required.");
      return;
    }
    const ownership = toNum(form.ownership_pct);
    if (ownership === null || ownership < 0 || ownership > 100) {
      setError("Ownership percentage must be a number between 0 and 100.");
      return;
    }
    const currentValue = toNum(form.current_value);
    const landArea = toNum(form.land_area);
    const valuePerUnit = toNum(form.value_per_unit);
    if (currentValue === null && !(landArea !== null && valuePerUnit !== null)) {
      setError("Enter the current market value, or enter land area and value per unit to calculate it.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const payload = {
        name: form.name.trim(),
        property_type: form.property_type,
        location: form.location.trim() || null,
        address: form.address.trim() || null,
        ownership_type: form.ownership_type,
        ownership_pct: ownership,
        purchase_date: form.purchase_date || null,
        purchase_price: toNum(form.purchase_price),
        acquisition_costs: toNum(form.acquisition_costs),
        current_value: currentValue,
        valuation_date: form.valuation_date || null,
        valuation_source: form.valuation_source.trim() || null,
        valuation_notes: form.valuation_notes.trim() || null,
        occupancy: form.occupancy,
        monthly_rent: toNum(form.monthly_rent),
        annual_maintenance: toNum(form.annual_maintenance),
        outstanding_loan: toNum(form.outstanding_loan),
        linked_loan_id: form.linked_loan_id || null,
        notes: form.notes.trim() || null,
        land_area: landArea,
        land_unit: form.land_unit || null,
        land_classification: form.land_classification.trim() || null,
        irrigation: form.irrigation.trim() || null,
        current_usage: form.current_usage.trim() || null,
        value_per_unit: valuePerUnit,
      };
      const result = await saveProperty(payload, editId || undefined);
      setData(result.summary);
      setMessage(
        editId
          ? `"${result.property.name}" updated. Previous and new valuations are retained in the valuation history.`
          : `"${result.property.name}" added and included in net worth at your ownership share.`,
      );
      const savedId = result.property.id;
      setShowForm(false);
      setEditId(null);
      if (historyId === savedId) {
        await loadHistory(savedId);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the property.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(item: PropertyRecord) {
    if (!window.confirm(`Delete "${item.name}" (ID ${item.id})? Its valuation history will also be removed. This cannot be undone.`)) return;
    setBusy(true);
    setError(null);
    try {
      const result = await deleteProperty(item.id);
      setData(result.summary);
      setMessage(`"${item.name}" deleted.`);
      if (detailsId === item.id) setDetailsId(null);
      if (historyId === item.id) setHistoryId(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the property.");
    } finally {
      setBusy(false);
    }
  }

  async function loadHistory(propertyId: string) {
    try {
      const result = await getPropertyValuations(propertyId);
      setValuations((current) => ({ ...current, [propertyId]: result.valuations }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load valuation history.");
    }
  }

  async function toggleHistory(propertyId: string) {
    if (historyId === propertyId) {
      setHistoryId(null);
      return;
    }
    setHistoryId(propertyId);
    await loadHistory(propertyId);
  }

  function toggleDetails(propertyId: string) {
    setDetailsId(detailsId === propertyId ? null : propertyId);
  }

  const totals = data?.totals;
  const byType = data?.by_type || [];

  return (
    <div className="page-stack">
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Wealth management · Real estate & property</span>
          <h2>Properties & Real Estate</h2>
          <p>
            Add and independently maintain homes, apartments, commercial property, agricultural land,
            paddy fields, plantations and plots. Every field can be edited later, valuations are
            preserved as history, and net worth uses only your attributable ownership share.
          </p>
        </div>
        <div className="form-actions">
          <button className="button secondary" onClick={load} disabled={busy || loading}>
            <RefreshCw size={16} /> Refresh
          </button>
          <button className="button" onClick={startNew}><Plus size={16} /> Add Property</button>
        </div>
      </section>

      <ErrorBanner message={error} />
      {message ? <Notice tone="info">{message}</Notice> : null}
      {loading ? <Loading label="Loading properties…" /> : null}

      {data && !loading ? (
        <>
          <MetricGrid>
            <MetricTile label="Total properties" value={data.count} />
            <MetricTile label="Total purchase value" value={formatCurrency(totals?.total_purchase_value)} />
            <MetricTile label="Total current market value" value={formatCurrency(totals?.total_current_value)} tone="blue" />
            <MetricTile label="My attributable ownership value" value={formatCurrency(totals?.attributable_current_value)} tone="green" hint="Used in net worth" />
            <MetricTile
              label="Total appreciation"
              value={formatCurrency(totals?.total_appreciation)}
              tone={(totals?.total_appreciation || 0) >= 0 ? "green" : "red"}
              hint={totals?.appreciation_pct === null || totals?.appreciation_pct === undefined ? "Purchase value unavailable" : formatPercent(totals.appreciation_pct)}
            />
            <MetricTile
              label="Total rental income"
              value={formatCurrency(totals?.annual_rental_income)}
              hint={`${formatCurrency(totals?.monthly_rent)} per month · net after maintenance ${formatCurrency(totals?.net_annual_rental_income)}`}
            />
            <MetricTile label="Total outstanding property loans" value={formatCurrency(totals?.outstanding_loan_informational)} hint="Linked Loans records + manual fallback" />
            <MetricTile label="Net property equity" value={formatCurrency(totals?.net_property_equity)} hint="Market value − effective property loans" />
            <MetricTile label="My net property equity" value={formatCurrency(totals?.attributable_net_equity)} hint="Ownership value − my share of loan" tone="blue" />
            <MetricTile
              label="Portfolio loan-to-value"
              value={totals?.loan_to_value_pct === null || totals?.loan_to_value_pct === undefined ? "—" : formatPercent(totals.loan_to_value_pct)}
              hint={`Attributable LTV ${totals?.attributable_loan_to_value_pct === null || totals?.attributable_loan_to_value_pct === undefined ? "—" : formatPercent(totals.attributable_loan_to_value_pct)}`}
            />
          </MetricGrid>

          <Notice tone="warn">{data.notes.join(" ")}</Notice>

          <section className="panel">
            <SectionHeader
              title="Multiple property dashboard"
              subtitle={`${data.count} propert${data.count === 1 ? "y" : "ies"} recorded. Filters apply to the table; the summary above covers all properties.`}
              action={<Building2 size={18} />}
            />
            <div className="filter-bar">
              <select
                value={filters.property_type}
                onChange={(e) => setFilters({ ...filters, property_type: e.target.value })}
                aria-label="Filter by property type"
              >
                <option value="">All property types</option>
                {propertyTypes.map((option) => <option key={option.code} value={option.code}>{option.label}</option>)}
              </select>
              <select
                value={filters.location}
                onChange={(e) => setFilters({ ...filters, location: e.target.value })}
                aria-label="Filter by location"
              >
                <option value="">All locations</option>
                {locations.map((location) => <option key={location} value={location}>{location}</option>)}
              </select>
              <select
                value={filters.ownership_type}
                onChange={(e) => setFilters({ ...filters, ownership_type: e.target.value })}
                aria-label="Filter by ownership"
              >
                <option value="">All ownership types</option>
                {ownershipTypes.map((option) => <option key={option.code} value={option.code}>{option.label}</option>)}
              </select>
              {hasFilters ? (
                <button className="button ghost small" type="button" onClick={() => setFilters({ property_type: "", location: "", ownership_type: "" })}>
                  Clear filters
                </button>
              ) : null}
              <span className="small-muted">Showing {filteredProperties.length} of {data.count} properties</span>
            </div>
            <div className="table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>Property</th>
                    <th>Type</th>
                    <th>Location</th>
                    <th>Ownership</th>
                    <th className="right">Purchase value</th>
                    <th className="right">Current market value</th>
                    <th className="right">Appreciation</th>
                    <th className="right">My ownership value</th>
                    <th className="right">Outstanding loan</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredProperties.map((item) => (
                    <PropertyRows
                      key={item.id}
                      item={item}
                      detailsOpen={detailsId === item.id}
                      historyOpen={historyId === item.id}
                      history={valuations[item.id] || []}
                      onToggleDetails={() => toggleDetails(item.id)}
                      onToggleHistory={() => toggleHistory(item.id)}
                      onEdit={() => openEdit(item)}
                      onDelete={() => remove(item)}
                    />
                  ))}
                </tbody>
              </table>
              {!data.count ? (
                <EmptyState
                  title="No properties recorded"
                  detail="Use “Add Property” to record Home 1, Home 2, agricultural land, a plot or any other property. Each property is saved as a separate record with a unique ID."
                />
              ) : null}
              {data.count > 0 && !filteredProperties.length ? (
                <EmptyState title="No properties match the filters" detail="Clear or change the type, location or ownership filters." />
              ) : null}
            </div>
          </section>

          <section className="grid-2">
            <div className="panel">
              <SectionHeader title="By property type" subtitle="Purchase value, current value and attributable value by category." />
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Type</th><th className="right">Count</th><th className="right">Purchase value</th><th className="right">Current value</th><th className="right">Attributable</th></tr></thead>
                  <tbody>
                    {byType.map((row) => (
                      <tr key={row.property_type}>
                        <td>{row.label}</td>
                        <td className="right">{row.count}</td>
                        <td className="right">{formatCurrency(row.purchase_value)}</td>
                        <td className="right">{formatCurrency(row.current_value)}</td>
                        <td className="right">{formatCurrency(row.attributable_value)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!byType.length ? <EmptyState title="No property mix yet" /> : null}
              </div>
            </div>
            <div className="panel">
              <SectionHeader title="Ownership, rent & loans" subtitle="Attributable values and linked-loan summary." />
              <MetricGrid>
                <MetricTile label="Attributable purchase value" value={formatCurrency(totals?.attributable_purchase_value)} />
                <MetricTile label="Attributable appreciation" value={formatCurrency(totals?.attributable_appreciation)} />
                <MetricTile label="Attributable annual rent" value={formatCurrency(totals?.attributable_annual_rental_income)} />
                <MetricTile label="Attributable monthly rent" value={formatCurrency(totals?.attributable_monthly_rent)} />
                <MetricTile label="Total acquisition costs" value={formatCurrency(totals?.total_acquisition_costs)} hint={`Total cost basis ${formatCurrency(totals?.total_purchase_cost)}`} />
                <MetricTile label="Attributable outstanding loan" value={formatCurrency(totals?.attributable_outstanding_loan)} hint={`${totals?.linked_loan_properties || 0} property link(s) to Loans`} />
              </MetricGrid>
              <ul className="tight-list">
                {Object.entries(data.by_occupancy).map(([key, count]) => (
                  <li key={key}>{occupancyTypes.find((option) => option.code === key)?.label || key.replace(/_/g, " ")}: {count}</li>
                ))}
              </ul>
              <p className="tiny">
                Property loans linked to the Loans module use that loan's outstanding principal and are not added again to net-worth liabilities.
                Manual outstanding loans are a fallback when no loan is linked.
              </p>
            </div>
          </section>

          {showForm ? (
            <section className="panel" ref={formRef}>
              <SectionHeader
                title={editId ? `Edit property — ${form.name || "property"}` : "Add Property"}
                subtitle={editId ? `Updating existing property ID ${editId}. Saving updates this record; it does not create a duplicate.` : "All fields are editable after saving. Only your ownership share is included in personal net worth."}
                action={<button className="button ghost small" type="button" onClick={closeForm}>Close</button>}
              />
              <form onSubmit={submit}>
                <h3>Property details</h3>
                <FormGrid>
                  <FormField label="Property name *">
                    <input required value={form.name} onChange={(e) => setField("name", e.target.value)} placeholder="e.g. Home 1 / Kerala Land" />
                  </FormField>
                  <FormField label="Property type">
                    <select value={form.property_type} onChange={(e) => setField("property_type", e.target.value)}>
                      {propertyTypes.map((option) => <option key={option.code} value={option.code}>{option.label}</option>)}
                    </select>
                  </FormField>
                  <FormField label="Location (city, district, state)">
                    <input value={form.location} onChange={(e) => setField("location", e.target.value)} placeholder="e.g. Bangalore, Karnataka" />
                  </FormField>
                  <FormField label="Property address (optional)">
                    <input value={form.address} onChange={(e) => setField("address", e.target.value)} />
                  </FormField>
                  <FormField label="Ownership type">
                    <select value={form.ownership_type} onChange={(e) => setField("ownership_type", e.target.value)}>
                      {ownershipTypes.map((option) => <option key={option.code} value={option.code}>{option.label}</option>)}
                    </select>
                  </FormField>
                  <FormField label="Ownership percentage (%)" hint="Example: 100 or 50. Only this share is used in personal net worth.">
                    <input type="number" min="0" max="100" step="any" value={form.ownership_pct} onChange={(e) => setField("ownership_pct", e.target.value)} />
                  </FormField>
                  <FormField label="Purchase date">
                    <input type="date" value={form.purchase_date} onChange={(e) => setField("purchase_date", e.target.value)} />
                  </FormField>
                  <FormField label="Purchase value">
                    <input type="number" min="0" step="any" value={form.purchase_price} onChange={(e) => setField("purchase_price", e.target.value)} />
                  </FormField>
                  <FormField label="Registration / other costs" hint="Stamp duty, registration, brokerage and other acquisition expenses.">
                    <input type="number" min="0" step="any" value={form.acquisition_costs} onChange={(e) => setField("acquisition_costs", e.target.value)} />
                  </FormField>
                  <FormField label="Current market value" hint="Leave blank only if land area and value per unit are entered below.">
                    <input type="number" min="0" step="any" value={form.current_value} onChange={(e) => setField("current_value", e.target.value)} />
                  </FormField>
                  <FormField label="Valuation date">
                    <input type="date" value={form.valuation_date} onChange={(e) => setField("valuation_date", e.target.value)} />
                  </FormField>
                  <FormField label="Valuation source">
                    <input value={form.valuation_source} onChange={(e) => setField("valuation_source", e.target.value)} placeholder="Manual estimate / registered valuer / online estimate" />
                  </FormField>
                  <FormField label="Valuation remarks (saved to valuation history)" hint="Stored on the new valuation-history row when the value, date, source or remarks change.">
                    <input value={form.valuation_notes} onChange={(e) => setField("valuation_notes", e.target.value)} placeholder="e.g. 2026 registered valuer report / market comparable" />
                  </FormField>
                  <FormField label="Property status">
                    <select value={form.occupancy} onChange={(e) => setField("occupancy", e.target.value)}>
                      {occupancyTypes.map((option) => <option key={option.code} value={option.code}>{option.label}</option>)}
                    </select>
                  </FormField>
                  <FormField label="Monthly rental income">
                    <input type="number" min="0" step="any" value={form.monthly_rent} onChange={(e) => setField("monthly_rent", e.target.value)} />
                  </FormField>
                  <FormField label="Annual maintenance cost">
                    <input type="number" min="0" step="any" value={form.annual_maintenance} onChange={(e) => setField("annual_maintenance", e.target.value)} />
                  </FormField>
                  <FormField label="Linked loan (from Loans module)" hint="When linked, the loan's outstanding principal overrides the manual loan amount for LTV and net equity. It is still counted once in liabilities.">
                    <select value={form.linked_loan_id} onChange={(e) => setField("linked_loan_id", e.target.value)}>
                      <option value="">No linked loan — use manual outstanding loan</option>
                      {loanOptions.map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
                    </select>
                  </FormField>
                  <FormField label="Outstanding loan (manual fallback)" hint={linkedLoan ? `Effective linked loan: ${formatCurrency(linkedLoan.outstanding_principal)}. This manual value is used only if the linked loan is removed.` : "Enter the related property loan if it is not linked to a Loans record."}>
                    <input type="number" min="0" step="any" value={form.outstanding_loan} onChange={(e) => setField("outstanding_loan", e.target.value)} />
                  </FormField>
                  <FormField label="Remarks">
                    <input value={form.notes} onChange={(e) => setField("notes", e.target.value)} placeholder="Additional information" />
                  </FormField>
                </FormGrid>
                {linkedLoan ? (
                  <p className="small-muted">
                    Linked loan: {linkedLoan.loan_label || linkedLoan.loan_type} · {linkedLoan.lender || "Lender not specified"} · outstanding {formatCurrency(linkedLoan.outstanding_principal)}.
                    The property's outstanding loan, loan-to-value and net property equity use this value; liabilities include it once through the Loans module.
                  </p>
                ) : null}

                <h3>Land details (agricultural land, paddy field, plantation, plot)</h3>
                <p className="small-muted">All land fields are optional for residential/commercial properties and editable for any property. If current market value is blank, it is calculated as land area × estimated value per unit.</p>
                <FormGrid>
                  <FormField label="Land area">
                    <input type="number" min="0" step="any" value={form.land_area} onChange={(e) => setField("land_area", e.target.value)} />
                  </FormField>
                  <FormField label="Measurement unit">
                    <select value={form.land_unit} onChange={(e) => setField("land_unit", e.target.value)}>
                      <option value="">Select unit</option>
                      {landUnits.map((unit) => <option key={unit} value={unit}>{landUnitLabel(unit)}</option>)}
                    </select>
                  </FormField>
                  <FormField label="Estimated value per acre / cent / unit">
                    <input type="number" min="0" step="any" value={form.value_per_unit} onChange={(e) => setField("value_per_unit", e.target.value)} />
                  </FormField>
                  <FormField label="Land classification">
                    <input value={form.land_classification} onChange={(e) => setField("land_classification", e.target.value)} placeholder="Agricultural / Paddy field / Plantation / NA / Residential" />
                  </FormField>
                  <FormField label="Water availability / irrigation facility">
                    <input value={form.irrigation} onChange={(e) => setField("irrigation", e.target.value)} placeholder="Borewell / canal / well / rain-fed" />
                  </FormField>
                  <FormField label="Current cultivation or usage">
                    <input value={form.current_usage} onChange={(e) => setField("current_usage", e.target.value)} placeholder="Paddy / coconut / mango / leased / vacant" />
                  </FormField>
                </FormGrid>

                <div className="form-actions">
                  <button className="button" type="submit" disabled={busy}>
                    {editId ? "Save changes to property" : "Save property"}
                  </button>
                  <button className="button ghost" type="button" onClick={closeForm}>Cancel</button>
                </div>
              </form>
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

function PropertyRows({
  item,
  detailsOpen,
  historyOpen,
  history,
  onToggleDetails,
  onToggleHistory,
  onEdit,
  onDelete,
}: {
  item: PropertyRecord;
  detailsOpen: boolean;
  historyOpen: boolean;
  history: PropertyValuation[];
  onToggleDetails: () => void;
  onToggleHistory: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  return (
    <>
      <tr>
        <td>
          <strong>{item.name}</strong>
          <small className="cell-sub">ID {item.id.slice(0, 8)}…</small>
        </td>
        <td>{item.property_type_label}</td>
        <td>{item.location || "—"}</td>
        <td>
          {item.ownership_type_label}
          <small className="cell-sub">{formatNumber(item.ownership_pct, 1)}% share</small>
        </td>
        <td className="right">{formatCurrency(item.purchase_price)}</td>
        <td className="right">{formatCurrency(item.current_value)}</td>
        <td className={`right ${(item.appreciation || 0) >= 0 ? "positive" : "negative"}`}>
          {item.appreciation === null ? "—" : formatCurrency(item.appreciation)}
          <small className="cell-sub">{item.appreciation_pct === null ? "no purchase value" : formatPercent(item.appreciation_pct)}</small>
        </td>
        <td className="right">
          {formatCurrency(item.attributable_value)}
          <small className="cell-sub">Net equity {formatCurrency(item.attributable_net_equity)}</small>
        </td>
        <td className="right">
          {formatCurrency(item.outstanding_loan)}
          <small className="cell-sub">{item.loan_source === "linked" ? "Linked loan" : "Manual loan"}</small>
        </td>
        <td>
          <div className="row-gap">
            <button className="icon-button" title="View details" aria-label={`View details for ${item.name}`} onClick={onToggleDetails}><Eye size={15} /></button>
            <button className="icon-button" title="Edit" aria-label={`Edit ${item.name}`} onClick={onEdit}><Pencil size={15} /></button>
            <button className="icon-button" title="Valuation history" aria-label={`Valuation history for ${item.name}`} onClick={onToggleHistory}><History size={15} /></button>
            <button className="icon-button danger" title="Delete" aria-label={`Delete ${item.name}`} onClick={onDelete}><Trash2 size={15} /></button>
          </div>
        </td>
      </tr>
      {detailsOpen ? (
        <tr>
          <td colSpan={10}>
            <PropertyDetails item={item} />
          </td>
        </tr>
      ) : null}
      {historyOpen ? (
        <tr>
          <td colSpan={10}>
            <PropertyHistory item={item} history={history} />
          </td>
        </tr>
      ) : null}
    </>
  );
}

function PropertyDetails({ item }: { item: PropertyRecord }) {
  return (
    <div className="lt-detail-grid">
      <div>
        <h3>Property details</h3>
        <ul className="tight-list">
          <li><strong>Property name:</strong> {item.name}</li>
          <li><strong>Property ID:</strong> {item.id}</li>
          <li><strong>Property type:</strong> {item.property_type_label}</li>
          <li><strong>Location:</strong> {item.location || "—"}</li>
          <li><strong>Address:</strong> {item.address || "—"}</li>
          <li><strong>Ownership:</strong> {item.ownership_type_label} ({formatNumber(item.ownership_pct, 2)}%)</li>
          <li><strong>Purchase date:</strong> {formatDate(item.purchase_date)}</li>
          <li><strong>Purchase value:</strong> {formatCurrency(item.purchase_price)}</li>
          <li><strong>Registration / other costs:</strong> {formatCurrency(item.acquisition_costs)}</li>
          <li><strong>Total acquisition cost:</strong> {formatCurrency(item.total_acquisition_cost)}</li>
          <li><strong>Current market value:</strong> {formatCurrency(item.current_value)}</li>
          <li><strong>Valuation date:</strong> {formatDate(item.valuation_date)}</li>
          <li><strong>Valuation source:</strong> {item.valuation_source || "—"}</li>
          <li><strong>Property status:</strong> {item.occupancy_label}</li>
          <li><strong>Remarks:</strong> {item.notes || "—"}</li>
        </ul>
      </div>
      <div>
        <h3>Valuation, ownership & loan calculations</h3>
        <ul className="tight-list">
          <li><strong>Appreciation:</strong> {item.appreciation === null ? "—" : `${formatCurrency(item.appreciation)} (${formatPercent(item.appreciation_pct)})`}</li>
          <li><strong>My ownership value:</strong> {formatCurrency(item.attributable_value)} <span className="small-muted">(current value × ownership %)</span></li>
          <li><strong>My share of appreciation:</strong> {item.attributable_appreciation === null ? "—" : formatCurrency(item.attributable_appreciation)}</li>
          <li><strong>Manual outstanding loan (stored):</strong> {formatCurrency(item.manual_outstanding_loan)}</li>
          <li><strong>Effective outstanding loan:</strong> {formatCurrency(item.outstanding_loan)} <span className="small-muted">({item.loan_source === "linked" ? "linked Loans record" : "manual"})</span></li>
          {item.linked_loan ? (
            <li>
              <strong>Linked loan:</strong> {item.linked_loan.loan_label} · {item.linked_loan.lender || "Lender not specified"}
              {item.linked_loan.loan_account_masked ? ` · ${item.linked_loan.loan_account_masked}` : ""} · outstanding {formatCurrency(item.linked_loan.outstanding_principal)} at {formatNumber(item.linked_loan.interest_rate, 2)}%
            </li>
          ) : null}
          <li><strong>My share of outstanding loan:</strong> {formatCurrency(item.attributable_outstanding_loan)}</li>
          <li><strong>Net property equity:</strong> {formatCurrency(item.net_property_equity)}</li>
          <li><strong>My net property equity:</strong> {formatCurrency(item.attributable_net_equity)}</li>
          <li><strong>Loan-to-value:</strong> {item.loan_to_value_pct === null ? "—" : formatPercent(item.loan_to_value_pct)} (attributable {item.attributable_loan_to_value_pct === null ? "—" : formatPercent(item.attributable_loan_to_value_pct)})</li>
        </ul>
      </div>
      <div>
        <h3>Rental income</h3>
        <ul className="tight-list">
          <li><strong>Monthly rental income:</strong> {formatCurrency(item.monthly_rent)}</li>
          <li><strong>Annual rental income:</strong> {formatCurrency(item.annual_rental_income)}</li>
          <li><strong>My share of monthly rent:</strong> {formatCurrency(item.attributable_monthly_rent)}</li>
          <li><strong>My share of annual rent:</strong> {formatCurrency(item.attributable_annual_rental_income)}</li>
          <li><strong>Annual maintenance cost:</strong> {formatCurrency(item.annual_maintenance)}</li>
          <li><strong>Net annual rental income:</strong> {formatCurrency(item.net_annual_rental_income)}</li>
          <li><strong>My share of net annual rental income:</strong> {formatCurrency(item.attributable_net_annual_rental_income)}</li>
          <li><strong>Rental yield:</strong> {item.rental_yield_pct === null ? "Not applicable / no rent recorded" : formatPercent(item.rental_yield_pct)}</li>
        </ul>
        <h3>Land details</h3>
        <ul className="tight-list">
          <li><strong>Land area:</strong> {item.land_area === null ? "—" : `${formatNumber(item.land_area, 4)} ${item.land_unit ? landUnitLabel(item.land_unit) : ""}`}</li>
          <li><strong>Measurement unit:</strong> {item.land_unit ? landUnitLabel(item.land_unit) : "—"}</li>
          <li><strong>Estimated value per unit:</strong> {formatCurrency(item.value_per_unit)}</li>
          <li><strong>Land classification:</strong> {item.land_classification || "—"}</li>
          <li><strong>Water availability / irrigation:</strong> {item.irrigation || "—"}</li>
          <li><strong>Current cultivation or usage:</strong> {item.current_usage || "—"}</li>
          <li><strong>Created / last updated:</strong> {formatDate(item.created_at)} / {formatDate(item.updated_at)}</li>
        </ul>
      </div>
    </div>
  );
}

function PropertyHistory({ item, history }: { item: PropertyRecord; history: PropertyValuation[] }) {
  return (
    <div>
      <h3>Valuation history — {item.name}</h3>
      {history.length ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Valuation date</th><th className="right">Previous market value</th><th className="right">New market value</th><th className="right">Change</th><th>Source</th><th>Remarks</th></tr>
            </thead>
            <tbody>
              {history.map((entry) => {
                const newValue = entry.new_value ?? entry.value;
                const previous = entry.previous_value;
                const change = previous === null || previous === undefined ? null : round2(newValue - previous);
                return (
                  <tr key={entry.id}>
                    <td>{formatDate(entry.valuation_date)}</td>
                    <td className="right">{previous === null || previous === undefined ? "Initial valuation" : formatCurrency(previous)}</td>
                    <td className="right">{formatCurrency(newValue)}</td>
                    <td className={`right ${change === null ? "" : change >= 0 ? "positive" : "negative"}`}>
                      {change === null ? "—" : formatCurrency(change)}
                    </td>
                    <td>{entry.source || "—"}</td>
                    <td className="small-muted">{entry.notes || "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="small-muted">No valuations recorded yet.</p>
      )}
      <p className="tiny">Valuation history is property-wise and ordered newest first. When you edit the current market value, valuation date, valuation source or valuation remarks, the previous value is retained.</p>
    </div>
  );
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}
