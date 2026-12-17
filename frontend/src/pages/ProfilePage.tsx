import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, RefreshCw, Save, ShieldCheck, Target, Trash2 } from "lucide-react";
import { ApiError, formatDateTime, http } from "../api";
import { useAuth } from "../auth";
import { ErrorBanner, Loading, Notice, SectionHeader } from "../components/ui";
import type { ProfileResponse, RiskAssessment, RiskQuestion } from "../types";

interface ProfileFormState {
  age: string;
  annual_income: string;
  investable_surplus: string;
  goals: string;
  horizon_years: string;
  emergency_fund_months: string;
  obligations: string;
  existing_investments: string;
  liabilities: string;
  experience: string;
  liquidity_need: string;
}

const TOLERANCE_LABELS: Record<string, string> = {
  loss_reaction: "Loss reaction",
  experience: "Investing experience",
  return_preference: "Return preference",
  volatility_comfort: "Volatility comfort",
  knowledge: "Knowledge",
  decision_style: "Decision style",
  horizon_attitude: "Recovery patience",
};

function clampPct(value: number | null | undefined): number {
  return Math.max(0, Math.min(100, Number(value || 0)));
}

const DEFAULTS: ProfileFormState = {
  age: "35",
  annual_income: "1500000",
  investable_surplus: "300000",
  goals: "Retirement, Long-term wealth creation",
  horizon_years: "7",
  emergency_fund_months: "6",
  obligations: "low",
  existing_investments: "0",
  liabilities: "0",
  experience: "beginner",
  liquidity_need: "medium",
};

export default function ProfilePage() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [data, setData] = useState<ProfileResponse | null>(null);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [form, setForm] = useState<ProfileFormState>(DEFAULTS);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const response = await http.get<ProfileResponse>("/api/profile");
      setData(response);
      if (response.profile) {
        setForm({
          age: String(response.profile.age),
          annual_income: String(response.profile.annual_income),
          investable_surplus: String(response.profile.investable_surplus),
          goals: (response.profile.goals || []).join(", "),
          horizon_years: String(response.profile.horizon_years),
          emergency_fund_months: String(response.profile.emergency_fund_months),
          obligations: response.profile.obligations,
          existing_investments: String(response.profile.existing_investments),
          liabilities: String(response.profile.liabilities),
          experience: response.profile.experience,
          liquidity_need: response.profile.liquidity_need,
        });
        setAnswers(response.profile.risk_answers || {});
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your profile.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  function update(key: keyof ProfileFormState, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      const response = await http.put<ProfileResponse>("/api/profile", {
        age: Number(form.age),
        annual_income: Number(form.annual_income),
        investable_surplus: Number(form.investable_surplus),
        goals: form.goals.split(",").map((goal) => goal.trim()).filter(Boolean),
        horizon_years: Number(form.horizon_years),
        emergency_fund_months: Number(form.emergency_fund_months),
        obligations: form.obligations,
        existing_investments: Number(form.existing_investments || 0),
        liabilities: Number(form.liabilities || 0),
        experience: form.experience,
        liquidity_need: form.liquidity_need,
        risk_answers: answers,
      });
      setData(response);
      setSaved(`Profile updated ${formatDateTime(new Date().toISOString())}. Your classification has been recalculated.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save your profile.");
    } finally {
      setBusy(false);
    }
  }

  async function deleteAccount(event: FormEvent) {
    event.preventDefault();
    if (!window.confirm("Delete your account, holdings, chat history and locally cached reports? This cannot be undone.")) {
      return;
    }
    setDeleteBusy(true);
    setError(null);
    try {
      await http.post("/api/auth/delete-account", { password: deletePassword });
      logout();
      navigate("/login", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the account.");
    } finally {
      setDeleteBusy(false);
    }
  }

  if (loading) return <Loading label="Loading your investor profile…" />;
  if (!data) return <ErrorBanner message={error || "Profile unavailable"} />;

  const assessment = data.assessment;
  const answered = Object.keys(answers).length;

  return (
    <div className="page-stack">
      <ErrorBanner message={error} />
      {saved ? <div className="alert alert-success"><CheckCircle2 size={16} /> {saved}</div> : null}

      <section className="page-hero compact">
        <div>
          <span className="eyebrow">Structured risk assessment</span>
          <h2>Willingness is measured. Capacity is calculated.</h2>
          <p>
            The questionnaire measures risk tolerance. Objective fields independently constrain financial
            capacity. Casual statements never override these answers.
          </p>
        </div>
        <button className="button secondary" onClick={load}><RefreshCw size={16} /> Reload</button>
      </section>

      <div className="profile-layout">
        <form className="page-stack form-panel" onSubmit={save}>
          <section className="panel">
            <SectionHeader
              title="Financial profile"
              subtitle="Used to calculate risk capacity and suitability. Kept isolated to your account."
            />
            <div className="form-grid">
              <label>
                <span>Age</span>
                <input type="number" min="18" max="100" value={form.age} onChange={(e) => update("age", e.target.value)} required />
              </label>
              <label>
                <span>Annual income (INR)</span>
                <input type="number" min="0" step="1000" value={form.annual_income} onChange={(e) => update("annual_income", e.target.value)} required />
              </label>
              <label>
                <span>Investable surplus / year (INR)</span>
                <input type="number" min="0" step="1000" value={form.investable_surplus} onChange={(e) => update("investable_surplus", e.target.value)} required />
              </label>
              <label>
                <span>Investment horizon (years)</span>
                <input type="number" min="0" max="60" step="0.5" value={form.horizon_years} onChange={(e) => update("horizon_years", e.target.value)} required />
              </label>
              <label>
                <span>Emergency fund (months of expenses)</span>
                <input type="number" min="0" max="60" step="0.5" value={form.emergency_fund_months} onChange={(e) => update("emergency_fund_months", e.target.value)} required />
              </label>
              <label>
                <span>Financial obligations</span>
                <select value={form.obligations} onChange={(e) => update("obligations", e.target.value)}>
                  <option value="none">None</option>
                  <option value="low">Low</option>
                  <option value="moderate">Moderate</option>
                  <option value="high">High</option>
                  <option value="very_high">Very high</option>
                </select>
              </label>
              <label>
                <span>Existing investments (INR)</span>
                <input type="number" min="0" value={form.existing_investments} onChange={(e) => update("existing_investments", e.target.value)} />
              </label>
              <label>
                <span>Liabilities (INR)</span>
                <input type="number" min="0" value={form.liabilities} onChange={(e) => update("liabilities", e.target.value)} />
              </label>
              <label>
                <span>Investment experience</span>
                <select value={form.experience} onChange={(e) => update("experience", e.target.value)}>
                  <option value="none">None</option>
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </label>
              <label>
                <span>Liquidity requirement</span>
                <select value={form.liquidity_need} onChange={(e) => update("liquidity_need", e.target.value)}>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
              </label>
              <label className="span-2">
                <span>Goals (comma separated)</span>
                <input value={form.goals} onChange={(e) => update("goals", e.target.value)} placeholder="Retirement, Child education" />
              </label>
            </div>
          </section>

          <section className="panel">
            <SectionHeader
              title="Risk tolerance questionnaire"
              subtitle={`${answered}/${data.questionnaire.length} answered. At least four are required for a classification.`}
              action={<span className="badge tone-slate">{answered >= 4 ? "Eligible" : "Incomplete"}</span>}
            />
            <div className="question-list">
              {data.questionnaire.map((question, index) => (
                <QuestionBlock
                  key={question.id}
                  question={question}
                  index={index}
                  selected={answers[question.id]}
                  onSelect={(score) => setAnswers((current) => ({ ...current, [question.id]: score }))}
                />
              ))}
            </div>
          </section>

          <div className="sticky-save">
            <span>{answered} of {data.questionnaire.length} questionnaire answers</span>
            <button className="button primary" type="submit" disabled={busy}>
              <Save size={16} /> {busy ? "Saving…" : "Save profile & recalculate"}
            </button>
          </div>
        </form>

        <aside className="profile-rail">
          {assessment ? <AssessmentCard assessment={assessment} /> : (
            <section className="panel">
              <Notice>Complete the form and answers to generate a classification.</Notice>
            </section>
          )}
          <section className="panel danger-panel">
            <h3><Trash2 size={15} /> Data retention</h3>
            <p>Delete your account, holdings, chat history and locally cached annual reports. This cannot be undone.</p>
            <form className="form-stack" onSubmit={deleteAccount}>
              <label>
                <span>Confirm password</span>
                <input
                  type="password"
                  value={deletePassword}
                  onChange={(event) => setDeletePassword(event.target.value)}
                  required
                />
              </label>
              <button className="button danger-button" type="submit" disabled={deleteBusy}>
                <Trash2 size={15} /> {deleteBusy ? "Deleting…" : "Delete account & local data"}
              </button>
            </form>
          </section>
        </aside>
      </div>
    </div>
  );
}

function QuestionBlock({
  question,
  index,
  selected,
  onSelect,
}: {
  question: RiskQuestion;
  index: number;
  selected?: number;
  onSelect: (score: number) => void;
}) {
  return (
    <div className="question">
      <div className="question-head">
        <span>{String(index + 1).padStart(2, "0")}</span>
        <p>{question.prompt}</p>
        {selected !== undefined ? <span className="badge tone-green">Answered</span> : null}
      </div>
      <div className="option-grid">
        {question.options.map((option) => (
          <button
            type="button"
            key={option.label}
            className={`option-button ${selected === option.score ? "selected" : ""}`}
            onClick={() => onSelect(option.score)}
          >
            <span>{option.label}</span>
            <small>{option.score}/4</small>
          </button>
        ))}
      </div>
    </div>
  );
}

function AssessmentCard({ assessment }: { assessment: RiskAssessment }) {
  const categoryTone =
    assessment.risk_category === "Aggressive"
      ? "tone-red"
      : assessment.risk_category === "Moderate"
        ? "tone-amber"
        : assessment.risk_category === "Conservative"
          ? "tone-green"
          : "tone-slate";
  return (
    <section className="panel assessment-card">
      <span className="eyebrow">Current classification</span>
      <div className="assessment-head">
        <h2>{assessment.risk_category}</h2>
        <span className={`pill ${categoryTone}`}>
          <ShieldCheck size={13} /> {assessment.risk_category}
        </span>
      </div>
      <p>{assessment.explanation}</p>

      <div className="risk-flow" aria-label="How the risk category is derived">
        <div className="risk-flow-top">
          <div className="risk-flow-card tolerance">
            <span>Willingness · questionnaire</span>
            <strong>{assessment.tolerance_score ?? "—"}<small>/100</small></strong>
            <em>48% weight</em>
          </div>
          <div className="risk-flow-card capacity">
            <span>Financial capacity</span>
            <strong>{assessment.capacity_score ?? "—"}<small>/100</small></strong>
            <em>52% weight</em>
          </div>
        </div>
        <div className="risk-flow-equation">
          <span>48% willingness + 52% capacity</span>
          <span aria-hidden="true">→</span>
        </div>
        <div className="risk-flow-card result">
          <span>Blended category</span>
          <strong>{assessment.risk_category}</strong>
          <em>Blended score {assessment.overall_score ?? "—"}/100</em>
        </div>
      </div>

      <div className="risk-scale">
        <div className="risk-scale-title">
          <span>Category scale</span>
          <strong>Blended score: {assessment.overall_score ?? "—"}/100</strong>
        </div>
        <div className="risk-scale-track">
          <span className="risk-scale-zone conservative" style={{ width: "42%" }}>Conservative</span>
          <span className="risk-scale-zone moderate" style={{ width: "26%" }}>Moderate</span>
          <span className="risk-scale-zone aggressive" style={{ width: "32%" }}>Aggressive</span>
          {assessment.overall_score !== null && assessment.overall_score !== undefined ? (
            <span
              className="risk-scale-marker"
              style={{ left: `${clampPct(assessment.overall_score)}%` }}
              title={`Blended score ${assessment.overall_score}/100`}
            />
          ) : null}
        </div>
        <div className="risk-scale-ticks"><span>0</span><span>42</span><span>68</span><span>100</span></div>
        <p className="tiny">
          Each parameter is scored 0–100. Willingness and capacity are blended 48:52; below 42 is Conservative,
          42–67.9 is Moderate and 68+ is Aggressive. Low capacity can cap the category.
        </p>
      </div>

      <div className="score-block">
        <div>
          <div className="score-label"><span>Risk tolerance</span><strong>{assessment.tolerance_score ?? "—"}/100</strong></div>
          <div className="meter large"><span style={{ width: `${assessment.tolerance_score || 0}%` }} /></div>
        </div>
        <div>
          <div className="score-label"><span>Risk capacity</span><strong>{assessment.capacity_score ?? "—"}/100</strong></div>
          <div className="meter large"><span style={{ width: `${assessment.capacity_score || 0}%` }} /></div>
        </div>
      </div>

      <div className="risk-param-grid">
        <div className="risk-param-card">
          <h4><ShieldCheck size={14} /> Willingness parameters (questionnaire)</h4>
          {assessment.tolerance_components.length ? assessment.tolerance_components.map((component) => (
            <div className="risk-param-row" key={component.id || component.question}>
              <div className="risk-param-label">
                <span>{TOLERANCE_LABELS[component.id || ""] || component.question || "Question"}</span>
                <strong>{component.score}/{component.max ?? 4}</strong>
              </div>
              <div className="risk-param-meter">
                <span style={{ width: `${clampPct((component.score / (component.max || 4)) * 100)}%` }} />
              </div>
            </div>
          )) : <p className="tiny">Answer at least four questionnaire questions to see this chart.</p>}
        </div>
        <div className="risk-param-card">
          <h4><Target size={14} /> Capacity parameters (financial)</h4>
          {assessment.capacity_components.map((component) => (
            <div className="risk-param-row" key={component.name}>
              <div className="risk-param-label">
                <span>
                  {component.name}
                  {component.weight ? <small> · {Math.round(component.weight * 100)}% weight</small> : <small> · penalty</small>}
                </span>
                <strong className={component.score < 0 ? "negative" : ""}>{component.score}</strong>
              </div>
              <div className="risk-param-meter">
                <span
                  className={component.score < 0 ? "penalty" : ""}
                  style={{ width: `${clampPct(component.score)}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>

      {assessment.strengths?.length ? (
        <div className="assessment-note">
          <strong>Strengths</strong>
          <ul className="tight-list">
            {assessment.strengths.map((item) => <li key={item.name}>{item.name}: {item.score}/100</li>)}
          </ul>
        </div>
      ) : null}
      {assessment.key_constraints?.length ? (
        <div className="assessment-note warn">
          <strong>Constraints</strong>
          <ul className="tight-list">
            {assessment.key_constraints.map((item) => <li key={item.name}>{item.name}: {item.score}/100</li>)}
          </ul>
        </div>
      ) : null}
      {assessment.warnings.length ? (
        <Notice tone="warn">
          <strong>Review these warnings</strong>
          <ul className="tight-list">
            {assessment.warnings.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
        </Notice>
      ) : null}
      <div className="assessment-note">
        <strong>Methodology</strong>
        <p>{assessment.methodology}</p>
      </div>
      <p className="muted tiny">{assessment.disclaimer}</p>
    </section>
  );
}
