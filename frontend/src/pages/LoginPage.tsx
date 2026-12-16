import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  BarChart3,
  Database,
  FileSearch,
  Loader2,
  LockKeyhole,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { ApiError, forgotPassword, resetPassword } from "../api";
import { useAuth } from "../auth";

type AuthMode = "login" | "register" | "forgot" | "reset";

const CAPABILITIES = [
  {
    icon: BarChart3,
    title: "Deterministic portfolio analytics",
    text: "Allocation, concentration, P&L and benchmark context calculated in Python — not guessed by an LLM.",
  },
  {
    icon: FileSearch,
    title: "Evidence-linked research",
    text: "Source, reporting period, confidence and freshness attached to every insight.",
  },
  {
    icon: Database,
    title: "Local report intelligence",
    text: "Annual reports cached with SHA-256 integrity checks and searchable RAG passages.",
  },
  {
    icon: ShieldCheck,
    title: "Risk capacity ≠ risk tolerance",
    text: "A structured questionnaire measures willingness; objective fields constrain capacity.",
  },
];

export default function LoginPage() {
  const { login, register } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const resetToken = searchParams.get("token") || "";
  const [mode, setMode] = useState<AuthMode>(resetToken ? "reset" : "login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [devResetUrl, setDevResetUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function switchMode(next: AuthMode) {
    setMode(next);
    setError(null);
    setNotice(null);
    setDevResetUrl(null);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setDevResetUrl(null);
    if (mode === "reset" && password !== confirmPassword) {
      setError("The two passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
        navigate("/dashboard", { replace: true });
      } else if (mode === "register") {
        await register(name.trim(), email.trim(), password);
        navigate("/dashboard", { replace: true });
      } else if (mode === "forgot") {
        const response = await forgotPassword(email.trim());
        setNotice(response.message);
        if (response.reset_url) setDevResetUrl(response.reset_url);
      } else {
        if (!resetToken) {
          setError("This reset link is missing its token. Please request a new link.");
          return;
        }
        const response = await resetPassword(resetToken, password);
        setPassword("");
        setConfirmPassword("");
        setMode("login");
        setNotice(response.message);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function demoLogin() {
    setError(null);
    setBusy(true);
    try {
      await login("demo@investwise.local", "Demo@12345");
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Demo account is unavailable. Register instead.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <section className="auth-hero">
        <div className="auth-brand">
          <div className="brand-mark large">
            <Sparkles size={22} />
          </div>
          <div>
            <strong>InvestWise AI</strong>
            <span>Real-time portfolio intelligence</span>
          </div>
        </div>
        <div className="auth-headline">
          <span className="eyebrow">Explainable by design</span>
          <h1>
            Understand the risk
            <br />
            inside your portfolio.
          </h1>
          <p>
            A LangGraph-orchestrated advisory workspace for Indian equities. It reads your holdings,
            retrieves evidence, scores risk and explains what needs review — without pretending to
            predict prices.
          </p>
        </div>
        <div className="capability-grid">
          {CAPABILITIES.map((item) => (
            <div className="capability" key={item.title}>
              <item.icon size={18} />
              <div>
                <strong>{item.title}</strong>
                <span>{item.text}</span>
              </div>
            </div>
          ))}
        </div>
        <div className="auth-disclosure">
          <LockKeyhole size={15} />
          Research and education only. No trade execution, no guaranteed returns, no invented prices.
        </div>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-card-head">
            <span className="eyebrow">Investor workspace</span>
            <h2>
              {mode === "login"
                ? "Welcome back"
                : mode === "register"
                  ? "Create your account"
                  : mode === "forgot"
                    ? "Reset your password"
                    : "Choose a new password"}
            </h2>
            <p>
              {mode === "login"
                ? "Sign in to review your portfolio, risk profile and evidence-backed research."
                : mode === "register"
                  ? "Start with a clean workspace; add holdings and complete the risk questionnaire."
                  : mode === "forgot"
                    ? "Enter your account email and we will send a secure reset link."
                    : "Enter and confirm a new password for your account."}
            </p>
          </div>

          {mode === "login" || mode === "register" ? (
            <div className="tabs">
              <button
                className={mode === "login" ? "active" : ""}
                onClick={() => switchMode("login")}
                type="button"
              >
                Sign in
              </button>
              <button
                className={mode === "register" ? "active" : ""}
                onClick={() => switchMode("register")}
                type="button"
              >
                Register
              </button>
            </div>
          ) : (
            <button className="button ghost small" type="button" onClick={() => switchMode("login")}>
              Back to sign in
            </button>
          )}

          <form onSubmit={submit} className="form-stack">
            {mode === "register" ? (
              <label>
                <span>Full name</span>
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="Aarav Sharma"
                  minLength={2}
                  required
                  autoComplete="name"
                />
              </label>
            ) : null}
            {mode !== "reset" ? (
              <label>
                <span>Email</span>
                <input
                  type="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@example.com"
                  required
                  autoComplete="email"
                />
              </label>
            ) : null}
            {mode !== "forgot" ? (
              <label>
                <span>{mode === "reset" ? "New password" : "Password"}</span>
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  minLength={8}
                  required
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                />
              </label>
            ) : null}
            {mode === "reset" ? (
              <label>
                <span>Confirm new password</span>
                <input
                  type="password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  placeholder="Re-enter your new password"
                  minLength={8}
                  required
                  autoComplete="new-password"
                />
              </label>
            ) : null}
            {mode === "login" ? (
              <div style={{ display: "flex", justifyContent: "flex-end" }}>
                <button
                  className="button ghost small"
                  type="button"
                  onClick={() => switchMode("forgot")}
                >
                  Forgot password?
                </button>
              </div>
            ) : null}
            {notice ? <div className="alert alert-success">{notice}</div> : null}
            {devResetUrl ? (
              <div className="alert alert-info">
                <a href={devResetUrl} style={{ color: "inherit", textDecoration: "underline" }}>
                  Open password reset link
                </a>
              </div>
            ) : null}
            {error ? <div className="alert alert-error">{error}</div> : null}
            <button className="button primary wide" type="submit" disabled={busy}>
              {busy ? <Loader2 className="spin" size={17} /> : null}
              {mode === "login"
                ? "Sign in securely"
                : mode === "register"
                  ? "Create account"
                  : mode === "forgot"
                    ? "Send reset link"
                    : "Reset password"}
              {!busy ? <ArrowRight size={16} /> : null}
            </button>
          </form>

          {mode === "login" || mode === "register" ? (
            <>
              <div className="divider"><span>or explore the demo</span></div>
              <button className="button secondary wide" onClick={demoLogin} disabled={busy} type="button">
                <Sparkles size={16} />
                Open demo portfolio
              </button>
              <p className="demo-hint">
                Demo: <code>demo@investwise.local</code> · <code>Demo@12345</code>. Demo quotes may be
                simulated and are always labelled.
              </p>
            </>
          ) : null}

          <p className="auth-legal">
            By continuing you acknowledge that this application provides research, does not execute
            trades and does not guarantee returns. You remain responsible for your decisions.
          </p>
        </div>
      </section>
    </div>
  );
}
