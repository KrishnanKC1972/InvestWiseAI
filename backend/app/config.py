from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")
load_dotenv(PROJECT_DIR / ".env")

_SUPPORTED_LLM_PROVIDERS = {"gemini", "groq", "openrouter", "openai"}
_WEAK_SECRET_PREFIXES = ("dev-only-change-me", "replace-with-", "changeme", "secret", "test-secret")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _csv(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def _provider_order(name: str, default: str) -> list[str]:
    values = [item.strip().lower() for item in os.getenv(name, default).split(",") if item.strip()]
    return [item for item in values if item in _SUPPORTED_LLM_PROVIDERS]


def _path(name: str, default: Path) -> Path:
    """Resolve relative storage paths against the backend directory, not the CWD."""
    raw = Path(os.getenv(name, str(default)))
    if not raw.is_absolute():
        raw = BACKEND_DIR / raw
    return raw.resolve()


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "InvestWise AI")
    environment: str = os.getenv("ENVIRONMENT", "development")
    secret_key: str = os.getenv("SECRET_KEY", "dev-only-change-me-please-32chars!")
    access_token_expire_minutes: int = _int("ACCESS_TOKEN_EXPIRE_MINUTES", 720)
    database_path: Path = _path("DATABASE_PATH", BACKEND_DIR / "data" / "app.db")
    data_dir: Path = _path("DATA_DIR", BACKEND_DIR / "data")
    cors_origins: list[str] = field(
        default_factory=lambda: _csv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        )
    )
    market_provider: str = os.getenv("MARKET_DATA_PROVIDER", "auto").lower()
    news_provider: str = os.getenv("NEWS_PROVIDER", "auto").lower()
    fundamentals_provider: str = os.getenv("FUNDAMENTALS_PROVIDER", "auto").lower()
    market_cache_seconds: int = _int("MARKET_CACHE_SECONDS", 60)
    news_cache_seconds: int = _int("NEWS_CACHE_SECONDS", 900)
    fundamentals_cache_seconds: int = _int("FUNDAMENTALS_CACHE_SECONDS", 21600)
    fundamentals_stale_seconds: int = _int("FUNDAMENTALS_STALE_SECONDS", 604800)
    # In ``auto`` mode, never substitute synthetic seed fundamentals unless this is
    # explicitly enabled. Silent substitution produced misleading research labels.
    allow_illustrative_fallback: bool = _bool("ALLOW_ILLUSTRATIVE_FALLBACK", False)

    # Optional Indian-market provider (Alpha Vantage supports BSE symbols such as
    # RELIANCE.BSE). A key is required; without it the app falls back to yfinance.
    alpha_vantage_api_key: str = os.getenv("ALPHA_VANTAGE_API_KEY", "")
    alpha_vantage_base_url: str = os.getenv(
        "ALPHA_VANTAGE_BASE_URL", "https://www.alphavantage.co/query"
    )
    alpha_vantage_exchange_suffix: str = os.getenv("ALPHA_VANTAGE_EXCHANGE_SUFFIX", "BSE").upper()
    alpha_vantage_daily_limit: int = _int("ALPHA_VANTAGE_DAILY_LIMIT", 25)
    alpha_vantage_min_interval_seconds: float = _float(
        "ALPHA_VANTAGE_MIN_INTERVAL_SECONDS", 12.0
    )
    alpha_vantage_fetch_statements: bool = _bool("ALPHA_VANTAGE_FETCH_STATEMENTS", False)

    # LLM configuration. ``llm_provider`` remains for backwards compatibility and
    # resolves to the explicit LLM_PROVIDER, then LLM_PRIMARY_PROVIDER, then none.
    llm_provider: str = (
        os.getenv("LLM_PROVIDER")
        or os.getenv("LLM_PRIMARY_PROVIDER")
        or "none"
    ).strip().lower()
    llm_primary_provider: str = (
        os.getenv("LLM_PRIMARY_PROVIDER")
        or os.getenv("LLM_PROVIDER")
        or "none"
    ).strip().lower()
    llm_fallback_order: list[str] = field(
        default_factory=lambda: _provider_order("LLM_FALLBACK_ORDER", "gemini,groq,openrouter")
    )
    llm_enable_fallback: bool = _bool("LLM_ENABLE_FALLBACK", True)
    llm_model: str = os.getenv("LLM_MODEL", "gemini-2.5-flash")
    gemini_model: str = os.getenv("GEMINI_MODEL", os.getenv("LLM_MODEL", "gemini-2.5-flash"))
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "")
    temperature: float = _float("TEMPERATURE", 0.2)
    google_api_key: str = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY", "")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "")
    openrouter_model: str = os.getenv("OPENROUTER_MODEL", "google/gemma-3-27b-it:free")
    openrouter_free_only: bool = _bool("OPENROUTER_FREE_ONLY", True)
    llm_max_retries: int = _int("LLM_MAX_RETRIES", 2)
    llm_retry_base_seconds: float = _float("LLM_RETRY_BASE_SECONDS", 0.5)
    llm_retry_max_seconds: float = _float("LLM_RETRY_MAX_SECONDS", 8.0)
    llm_quota_cooldown_seconds: int = _int("LLM_QUOTA_COOLDOWN_SECONDS", 300)
    llm_max_quota_cooldown_seconds: int = _int("LLM_MAX_QUOTA_COOLDOWN_SECONDS", 86400)
    llm_fallback_on_auth_error: bool = _bool("LLM_FALLBACK_ON_AUTH_ERROR", False)
    llm_fallback_on_bad_request: bool = _bool("LLM_FALLBACK_ON_BAD_REQUEST", False)

    seed_demo: bool = _bool("SEED_DEMO", True)
    demo_email: str = os.getenv("DEMO_EMAIL", "demo@investwise.local")
    demo_password: str = os.getenv("DEMO_PASSWORD", "Demo@12345")
    rate_limit_per_minute: int = _int("RATE_LIMIT_PER_MINUTE", 180)

    # LangSmith observability and evaluation (optional; safe no-op without a key).
    langsmith_api_key: str = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY", "")
    langsmith_project: str = (
        os.getenv("LANGSMITH_PROJECT") or os.getenv("LANGCHAIN_PROJECT") or "investwise-ai"
    )
    langsmith_endpoint: str = (
        os.getenv("LANGSMITH_ENDPOINT")
        or os.getenv("LANGCHAIN_ENDPOINT")
        or "https://api.smith.langchain.com"
    )
    langsmith_dataset_name: str = os.getenv("LANGSMITH_DATASET", "investwise-golden-evaluation")
    langsmith_eval_experiment: str = os.getenv("LANGSMITH_EVAL_EXPERIMENT", "investwise-golden-eval")
    langsmith_tracing_v2: bool = _bool("LANGCHAIN_TRACING_V2", False) or _bool("LANGSMITH_TRACING", False)

    # Password reset (email delivery via SMTP).
    app_base_url: str = os.getenv("APP_BASE_URL", "http://localhost:5173").rstrip("/")
    password_reset_expire_minutes: int = _int("PASSWORD_RESET_EXPIRE_MINUTES", 30)
    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = _int("SMTP_PORT", 587)
    smtp_username: str = os.getenv("SMTP_USERNAME", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from: str = os.getenv("SMTP_FROM", "") or os.getenv("SMTP_USERNAME", "")
    smtp_starttls: bool = _bool("SMTP_STARTTLS", True)
    smtp_use_ssl: bool = _bool("SMTP_USE_SSL", False)
    report_max_mb: int = _int("REPORT_MAX_MB", 25)
    report_download_retries: int = _int("REPORT_DOWNLOAD_RETRIES", 3)
    allowed_report_hosts: list[str] = field(
        default_factory=lambda: _csv(
            "ALLOWED_REPORT_HOSTS",
            "nseindia.com,www.nseindia.com,archives.nseindia.com,bseindia.com,www.bseindia.com",
        )
    )
    allow_report_download: bool = _bool("ALLOW_REPORT_DOWNLOAD", False)
    report_manifest_path: Path = _path("REPORT_MANIFEST_PATH", BACKEND_DIR / "data" / "report_manifest.json")
    report_history_years: int = _int("REPORT_HISTORY_YEARS", 5)
    report_latest_boost: float = _float("REPORT_LATEST_BOOST", 1.2)
    report_agentic_max_queries: int = _int("REPORT_AGENTIC_MAX_QUERIES", 5)
    report_agentic_limit: int = _int("REPORT_AGENTIC_LIMIT", 6)

    # Long-term fundamental screen ("Top 30").
    long_term_universe_path: Path = _path(
        "LONG_TERM_UNIVERSE_PATH", BACKEND_DIR / "app" / "defaults" / "long_term_universe.json"
    )
    long_term_cache_seconds: int = _int("LONG_TERM_CACHE_SECONDS", 21600)
    long_term_build_timeout_seconds: int = _int("LONG_TERM_BUILD_TIMEOUT_SECONDS", 60)
    long_term_mutual_funds_path: Path = _path(
        "LONG_TERM_MUTUAL_FUNDS_PATH", BACKEND_DIR / "app" / "defaults" / "long_term_mutual_funds.json"
    )
    long_term_mf_cache_seconds: int = _int("LONG_TERM_MF_CACHE_SECONDS", 21600)
    long_term_mf_count: int = _int("LONG_TERM_MF_COUNT", 10)
    long_term_mf_max_workers: int = _int("LONG_TERM_MF_MAX_WORKERS", 4)
    long_term_industries_path: Path = _path(
        "LONG_TERM_INDUSTRIES_PATH", BACKEND_DIR / "app" / "defaults" / "long_term_industries.json"
    )
    long_term_industry_cache_seconds: int = _int("LONG_TERM_INDUSTRY_CACHE_SECONDS", 21600)
    long_term_industry_top_companies: int = _int("LONG_TERM_INDUSTRY_TOP_COMPANIES", 10)
    long_term_industry_max_workers: int = _int("LONG_TERM_INDUSTRY_MAX_WORKERS", 6)
    long_term_industry_timeout_seconds: int = _int("LONG_TERM_INDUSTRY_TIMEOUT_SECONDS", 60)
    long_term_large_cap_crore: float = _float("LONG_TERM_LARGE_CAP_CRORE", 80000)
    long_term_mid_cap_crore: float = _float("LONG_TERM_MID_CAP_CRORE", 20000)
    long_term_small_cap_crore: float = _float("LONG_TERM_SMALL_CAP_CRORE", 2000)
    long_term_per_category: int = _int("LONG_TERM_PER_CATEGORY", 10)
    long_term_max_workers: int = _int("LONG_TERM_MAX_WORKERS", 4)

    # Wealth-planning reference assumptions (guidelines; verify current official rates).
    ppf_rate_pct: float = _float("PPF_RATE_PCT", 7.1)
    epf_rate_pct: float = _float("EPF_RATE_PCT", 8.25)
    fd_reference_rate_pct: float = _float("FD_REFERENCE_RATE_PCT", 6.5)
    inflation_pct: float = _float("INFLATION_PCT", 5.0)
    equity_return_pct: float = _float("EQUITY_RETURN_PCT", 11.0)
    debt_return_pct: float = _float("DEBT_RETURN_PCT", 7.0)
    life_insurance_return_pct: float = _float("LIFE_INSURANCE_RETURN_PCT", 7.0)
    equity_dividend_yield_default_pct: float = _float("EQUITY_DIVIDEND_YIELD_DEFAULT_PCT", 1.2)
    gold_rate_24k_default_inr: float = _float("GOLD_RATE_24K_DEFAULT_INR", 12000.0)
    gold_rate_cache_seconds: int = _int("GOLD_RATE_CACHE_SECONDS", 21600)
    emergency_fund_months_min: float = _float("EMERGENCY_FUND_MONTHS_MIN", 6.0)

    # ULIP NAV refresh: optional exact-match provider feed. When unset, NAVs are
    # entered/updated manually and flagged for verification.
    ulip_nav_data_url: str = os.getenv("ULIP_NAV_DATA_URL", "").strip()
    ulip_nav_data_token: str = os.getenv("ULIP_NAV_DATA_TOKEN", "").strip()
    ulip_nav_timeout_seconds: float = _float("ULIP_NAV_TIMEOUT_SECONDS", 12.0)

    # Mutual-fund data (MFAPI/AMFI NAV history) and screening thresholds.
    mf_cache_seconds: int = _int("MF_CACHE_SECONDS", 43200)
    mf_risk_free_rate_pct: float = _float("MF_RISK_FREE_RATE_PCT", 6.5)
    mf_expense_direct_max_pct: float = _float("MF_EXPENSE_DIRECT_MAX_PCT", 1.0)
    mf_expense_regular_max_pct: float = _float("MF_EXPENSE_REGULAR_MAX_PCT", 1.5)

    @property
    def reports_root(self) -> Path:
        return self.data_dir / "users"

    @property
    def cache_root(self) -> Path:
        return self.data_dir / "cache"

    @property
    def statements_root(self) -> Path:
        return self.data_dir / "statements"

    def provider_key(self, provider: str) -> str:
        return {
            "gemini": self.google_api_key,
            "groq": self.groq_api_key,
            "openrouter": self.openrouter_api_key,
            "openai": self.openai_api_key,
        }.get(provider, "")

    def provider_model(self, provider: str) -> str:
        return {
            "gemini": self.gemini_model,
            "groq": self.groq_model,
            "openrouter": self.openrouter_model,
            "openai": self.openai_model,
        }.get(provider, self.llm_model)

    def llm_provider_chain(self) -> list[str]:
        """Ordered, de-duplicated list of providers that actually have a key."""
        chain: list[str] = []
        primary = self.llm_primary_provider if self.llm_primary_provider else self.llm_provider
        candidates = [primary]
        if self.llm_enable_fallback:
            candidates.extend(self.llm_fallback_order)
        for provider in candidates:
            provider = (provider or "").strip().lower()
            if provider in _SUPPORTED_LLM_PROVIDERS and provider not in chain:
                chain.append(provider)
        configured = [p for p in chain if self.provider_key(p)]
        # If nothing has a key, return the requested chain so callers can report why.
        return configured or chain

    @property
    def secret_key_is_weak(self) -> bool:
        key = (self.secret_key or "").strip().lower()
        return (
            len(key) < 32
            or any(key.startswith(prefix) for prefix in _WEAK_SECRET_PREFIXES)
            or key in {"dev-only-change-me-please-32chars!"}
        )

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.reports_root.mkdir(parents=True, exist_ok=True)
        self.statements_root.mkdir(parents=True, exist_ok=True)
        self.cache_root.mkdir(parents=True, exist_ok=True)
        (self.cache_root / "market").mkdir(parents=True, exist_ok=True)
        (self.cache_root / "fundamentals").mkdir(parents=True, exist_ok=True)
        (self.cache_root / "news").mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()

DISCLAIMER = (
    "InvestWise AI provides research and educational information, not personalised "
    "investment advice, a recommendation to buy or sell, or a guarantee of returns. "
    "Markets involve risk, including loss of principal. Verify every figure with the "
    "original filing or data provider before acting. The assistant never executes trades."
)
