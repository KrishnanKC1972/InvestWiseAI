import { useEffect, useState, type FormEvent } from "react";
import { Calculator, Info, Landmark, Scale, ShieldCheck } from "lucide-react";
import { ApiError, formatCurrency, http } from "../api";
import { EmptyState, ErrorBanner, Loading, SectionHeader } from "../components/ui";
import type { SchemesResponse } from "../types";

export default function SchemesPage() {
  const [data, setData] = useState<SchemesResponse | null>(null);
  const [amount, setAmount] = useState("500000");
  const [horizon, setHorizon] = useState("5");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load(nextAmount = amount, nextHorizon = horizon) {
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams();
      if (Number(nextAmount) > 0) query.set("amount", nextAmount);
      if (Number(nextHorizon) > 0) query.set("horizon_years", nextHorizon);
      setData(await http.get<SchemesResponse>(`/api/schemes?${query.toString()}`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load scheme comparison.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  function submit(event: FormEvent) {
    event.preventDefault();
    void load();
  }

  if (loading && !data) return <Loading label="Comparing schemes against your profile…" />;

  return (
    <div className="page-stack">
      <ErrorBanner message={error} />
      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Investment scheme comparison</span>
          <h2>Compare more than the interest rate.</h2>
          <p>
            Capital protection, credit risk, liquidity, lock-in, tax and horizon all affect suitability.
            Market-linked return ranges are estimates, not promises.
          </p>
          {data ? (
            <div className="hero-badges">
              <span className="badge tone-blue">Profile: {String(data.profile_context.risk_category || "not set")}</span>
              <span className="badge tone-slate">Horizon: {String(data.profile_context.horizon_years || "—")} years</span>
              <span className="badge tone-slate">Liquidity: {String(data.profile_context.liquidity_need || "—")}</span>
            </div>
          ) : null}
        </div>
        <form className="inline-form" onSubmit={submit}>
          <label>
            <span>Amount (INR)</span>
            <input type="number" min="1000" step="1000" value={amount} onChange={(event) => setAmount(event.target.value)} />
          </label>
          <label>
            <span>Horizon (years)</span>
            <input type="number" min="0.25" step="0.25" value={horizon} onChange={(event) => setHorizon(event.target.value)} />
          </label>
          <button className="button primary" type="submit"><Calculator size={16} /> Recalculate</button>
        </form>
      </section>

      {!data ? <EmptyState title="No comparison available" /> : (
        <>
          <section className="grid-2">
            <div className="panel">
              <SectionHeader title="How this is scored" subtitle={data.methodology} />
              <div className="scheme-legend">
                <div><Scale size={17} /><span>Risk alignment and capacity constraints</span></div>
                <div><ShieldCheck size={17} /><span>Capital protection and credit risk</span></div>
                <div><Calculator size={17} /><span>Horizon, liquidity and lock-in</span></div>
                <div><Info size={17} /><span>Return type and rate only as one input</span></div>
              </div>
              <p className="muted tiny">{data.as_of}</p>
            </div>
            <div className="panel">
              <SectionHeader title="Return basis" subtitle="The four labels are not interchangeable." />
              <div className="basis-grid">
                <div><strong>Guaranteed</strong><span>Contractual, subject to issuer and insurance limits.</span></div>
                <div><strong>Market-linked</strong><span>No guaranteed return; capital can fall.</span></div>
                <div><strong>Historical</strong><span>Past performance, not a forecast.</span></div>
                <div><strong>Estimated</strong><span>Illustrative projection using stated assumptions.</span></div>
              </div>
            </div>
          </section>

          <section className="scheme-list">
            {data.schemes.map((scheme) => (
              <article className="scheme-detail" key={scheme.id}>
                <div className="scheme-detail-head">
                  <div>
                    <span className="eyebrow">{scheme.category}</span>
                    <h3>{scheme.name}</h3>
                  </div>
                  <span className={`pill ${scheme.suitability_label === "Strong fit" ? "tone-green" : scheme.suitability_label === "Consider" ? "tone-amber" : "tone-red"}`}>
                    {scheme.suitability_label} · {scheme.suitability_score}/100
                  </span>
                </div>
                <div className="scheme-facts">
                  <div><span>Return indication</span><strong>{scheme.return_range}</strong></div>
                  <div><span>Return type</span><strong>{scheme.return_type}</strong></div>
                  <div><span>Risk level</span><strong>{scheme.risk_level}</strong></div>
                  <div><span>Liquidity</span><strong>{scheme.liquidity}</strong></div>
                  <div><span>Lock-in</span><strong>{scheme.lock_in}</strong></div>
                  <div><span>Tax</span><strong>{scheme.tax_treatment}</strong></div>
                </div>
                <div className="scheme-detail-body">
                  <div>
                    <h4>Why it fits (or does not)</h4>
                    <ul className="tight-list">
                      {scheme.suitability_reasons.length ? scheme.suitability_reasons.map((reason) => <li key={reason}>{reason}</li>) : <li>No strong profile alignment was identified.</li>}
                    </ul>
                    {scheme.warnings.length ? (
                      <div className="alert alert-warn">
                        <div>
                          <strong>Cautions</strong>
                          <ul className="tight-list">
                            {scheme.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                          </ul>
                        </div>
                      </div>
                    ) : null}
                  </div>
                  <div className="projection-box">
                    <span>Illustrative projection</span>
                    {scheme.projection ? (
                      <>
                        <strong>
                          {formatCurrency(scheme.projection.estimated_low_value)} –{" "}
                          {formatCurrency(scheme.projection.estimated_high_value)}
                        </strong>
                        <small>From {formatCurrency(scheme.projection.amount)} over {scheme.projection.horizon_years} years</small>
                        <p>{scheme.projection.basis}</p>
                      </>
                    ) : <p>Enter an amount and horizon to project a range.</p>}
                    <div className="meter large"><span style={{ width: `${scheme.suitability_score}%` }} /></div>
                  </div>
                </div>
                <div className="scheme-footer">
                  <span>Source: {scheme.source}</span>
                  <span>{scheme.notes}</span>
                </div>
              </article>
            ))}
          </section>

          <section className="panel">
            <SectionHeader title="Side-by-side comparison" subtitle="A wide table for detail; suitability determines order, not return alone." />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Scheme</th><th>Return</th><th>Type</th><th>Risk</th>
                    <th>Liquidity</th><th>Lock-in</th><th className="right">Fit</th>
                  </tr>
                </thead>
                <tbody>
                  {data.schemes.map((scheme) => (
                    <tr key={scheme.id}>
                      <td><strong>{scheme.name}</strong><small className="cell-sub">{scheme.category}</small></td>
                      <td>{scheme.return_range}</td>
                      <td>{scheme.return_type}</td>
                      <td>{scheme.risk_level}</td>
                      <td>{scheme.liquidity}</td>
                      <td>{scheme.lock_in}</td>
                      <td className="right">{scheme.suitability_score}/100</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="disclaimer-box">
            <Landmark size={16} />
            <p>{data.disclaimer}</p>
          </div>
        </>
      )}
    </div>
  );
}
