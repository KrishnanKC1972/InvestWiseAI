from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from collections.abc import Iterator
from datetime import datetime, timezone

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    age INTEGER,
    annual_income REAL,
    investable_surplus REAL,
    goals_json TEXT NOT NULL DEFAULT '[]',
    horizon_years REAL,
    emergency_fund_months REAL,
    obligations TEXT,
    existing_investments REAL,
    liabilities REAL,
    experience TEXT,
    liquidity_need TEXT,
    risk_answers_json TEXT NOT NULL DEFAULT '{}',
    tolerance_score REAL,
    capacity_score REAL,
    risk_category TEXT,
    risk_rationale_json TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS holdings (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    quantity REAL NOT NULL,
    avg_price REAL NOT NULL,
    purchase_date TEXT,
    sector TEXT,
    broker TEXT NOT NULL DEFAULT 'Manual',
    broker_account_id TEXT,
    broker_account_label TEXT,
    isin TEXT,
    company_name TEXT,
    statement_date TEXT,
    statement_price REAL,
    statement_value REAL,
    statement_pnl REAL,
    statement_pnl_pct REAL,
    use_statement_valuation INTEGER NOT NULL DEFAULT 0,
    import_id TEXT,
    source TEXT,
    source_row_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS realized_gains (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL,
    quantity REAL NOT NULL,
    avg_price REAL NOT NULL,
    sale_price REAL NOT NULL,
    realized_pnl REAL NOT NULL,
    sale_date TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    financial_year TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    source_url TEXT,
    status TEXT NOT NULL DEFAULT 'ready',
    extracted_chars INTEGER NOT NULL DEFAULT 0,
    uploaded_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(user_id, symbol, exchange, financial_year, sha256)
);

CREATE TABLE IF NOT EXISTS report_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    page INTEGER,
    text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT,
    action TEXT NOT NULL,
    detail TEXT,
    ip TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS symbol_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    asset_kind TEXT NOT NULL DEFAULT 'equity',
    source_key TEXT NOT NULL,
    canonical_key TEXT NOT NULL,
    canonical_label TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, asset_kind, source_key)
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profile_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    tolerance_score REAL,
    capacity_score REAL,
    risk_category TEXT,
    overall_score REAL,
    rationale_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mutual_funds (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scheme_code TEXT,
    scheme_name TEXT NOT NULL,
    amc TEXT,
    category TEXT,
    plan_type TEXT,
    option_type TEXT,
    folio_masked TEXT,
    folio_hash TEXT,
    units REAL,
    avg_nav REAL,
    current_nav REAL,
    invested_amount REAL,
    current_value REAL,
    sip_amount REAL,
    sip_frequency TEXT,
    purchase_date TEXT,
    expense_ratio REAL,
    benchmark TEXT,
    fund_manager TEXT,
    exit_load_pct REAL,
    holdings_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT,
    dedupe_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, dedupe_key)
);

CREATE TABLE IF NOT EXISTS insurance_policies (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    policy_type TEXT NOT NULL DEFAULT 'health',
    name TEXT NOT NULL,
    provider TEXT,
    identifier_masked TEXT,
    identifier_hash TEXT,
    insured_amount REAL NOT NULL DEFAULT 0,
    premium_amount REAL NOT NULL DEFAULT 0,
    premium_frequency TEXT NOT NULL DEFAULT 'annual',
    invested_amount REAL NOT NULL DEFAULT 0,
    current_value REAL NOT NULL DEFAULT 0,
    maturity_value REAL,
    maturity_date TEXT,
    insured_members_json TEXT NOT NULL DEFAULT '[]',
    start_date TEXT,
    renewal_date TEXT,
    notes TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS other_assets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    asset_type TEXT NOT NULL,
    name TEXT NOT NULL,
    institution TEXT,
    identifier_masked TEXT,
    identifier_hash TEXT,
    invested_amount REAL,
    current_value REAL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ulip_policies (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    policy_name TEXT NOT NULL,
    policy_number_masked TEXT,
    policy_number_hash TEXT,
    start_date TEXT,
    maturity_date TEXT,
    premium_amount REAL,
    premium_frequency TEXT NOT NULL DEFAULT 'annual',
    total_invested_amount REAL,
    policy_status TEXT NOT NULL DEFAULT 'Active',
    data_source TEXT NOT NULL DEFAULT 'manual',
    notes TEXT,
    legacy_asset_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ulip_funds (
    id TEXT PRIMARY KEY,
    policy_id TEXT NOT NULL REFERENCES ulip_policies(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fund_name TEXT NOT NULL,
    fund_code TEXT,
    scheme_identifier TEXT,
    nav REAL,
    nav_date TEXT,
    units REAL NOT NULL DEFAULT 0,
    investment_amount REAL,
    current_fund_value REAL,
    allocation_pct REAL,
    data_source TEXT NOT NULL DEFAULT 'manual',
    nav_status TEXT NOT NULL DEFAULT 'manual',
    nav_last_updated_at TEXT,
    verification_required INTEGER NOT NULL DEFAULT 0,
    legacy_asset_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS loans (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lender TEXT,
    loan_type TEXT NOT NULL,
    loan_account_masked TEXT,
    loan_account_hash TEXT,
    original_amount REAL,
    outstanding_principal REAL NOT NULL,
    interest_rate REAL NOT NULL,
    rate_type TEXT,
    start_date TEXT,
    maturity_date TEXT,
    remaining_tenure_months INTEGER,
    emi_amount REAL,
    emi_frequency TEXT,
    prepayment_terms TEXT,
    foreclosure_charges TEXT,
    collateral TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS retirement_profile (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    current_age INTEGER,
    retirement_age INTEGER,
    monthly_income REAL,
    income_growth_pct REAL,
    monthly_expenses REAL,
    retirement_monthly_expenses REAL,
    current_retirement_savings REAL,
    monthly_retirement_contribution REAL,
    spouse_age INTEGER,
    spouse_retirement_age INTEGER,
    spouse_monthly_income REAL NOT NULL DEFAULT 0,
    spouse_income_growth_pct REAL NOT NULL DEFAULT 6,
    spouse_income_in_retirement INTEGER NOT NULL DEFAULT 0,
    spouse_income_inflation_adjusted INTEGER NOT NULL DEFAULT 1,
    spouse_income_duration_years INTEGER,
    children_json TEXT NOT NULL DEFAULT '[]',
    life_expectancy INTEGER,
    dependants INTEGER,
    desired_lifestyle TEXT,
    inflation_pct REAL,
    pre_retirement_return_pct REAL,
    post_retirement_return_pct REAL,
    withdrawal_rate_pct REAL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pension_schemes (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    owner TEXT NOT NULL DEFAULT 'self',
    scheme_type TEXT NOT NULL,
    name TEXT NOT NULL,
    provider TEXT,
    identifier_masked TEXT,
    identifier_hash TEXT,
    current_balance REAL,
    monthly_contribution REAL,
    employer_contribution REAL,
    commencement_date TEXT,
    expected_monthly_pension REAL,
    pension_type TEXT,
    inflation_adjusted INTEGER NOT NULL DEFAULT 0,
    annuity_options TEXT,
    expected_lumpsum REAL,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wealth_snapshots (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    as_of TEXT NOT NULL,
    net_worth REAL NOT NULL,
    total_assets REAL NOT NULL,
    total_liabilities REAL NOT NULL,
    total_investments REAL NOT NULL DEFAULT 0,
    data_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS brokers (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    supported_types TEXT NOT NULL DEFAULT 'equity,mutual_funds,both',
    format_verified INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS broker_accounts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    broker_code TEXT NOT NULL,
    broker_name TEXT NOT NULL,
    account_label TEXT NOT NULL,
    account_identifier_masked TEXT,
    account_identifier_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_imports (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    broker_code TEXT NOT NULL,
    broker_name TEXT NOT NULL,
    broker_account_id TEXT,
    broker_account_label TEXT,
    investment_type TEXT NOT NULL,
    filename TEXT,
    file_hash TEXT,
    statement_date TEXT,
    uploaded_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'committed',
    source_format TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}',
    reconciliation_json TEXT NOT NULL DEFAULT '{}',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    stored_path TEXT
);

CREATE TABLE IF NOT EXISTS portfolio_transactions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    broker_code TEXT,
    broker_account_id TEXT,
    import_id TEXT,
    transaction_date TEXT,
    transaction_type TEXT NOT NULL,
    symbol TEXT,
    isin TEXT,
    quantity REAL,
    price REAL,
    amount REAL,
    charges REAL,
    notes TEXT,
    source TEXT,
    source_row_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS properties (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    property_type TEXT NOT NULL DEFAULT 'other',
    location TEXT,
    address TEXT,
    ownership_type TEXT NOT NULL DEFAULT 'self',
    ownership_pct REAL NOT NULL DEFAULT 100,
    purchase_date TEXT,
    purchase_price REAL,
    acquisition_costs REAL,
    current_value REAL,
    valuation_date TEXT,
    valuation_source TEXT,
    occupancy TEXT NOT NULL DEFAULT 'self_occupied',
    monthly_rent REAL DEFAULT 0,
    annual_maintenance REAL DEFAULT 0,
    outstanding_loan REAL DEFAULT 0,
    notes TEXT,
    land_area REAL,
    land_unit TEXT,
    land_classification TEXT,
    irrigation TEXT,
    current_usage TEXT,
    value_per_unit REAL,
    linked_loan_id TEXT,
    legacy_asset_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS property_valuations (
    id TEXT PRIMARY KEY,
    property_id TEXT NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    valuation_date TEXT NOT NULL,
    value REAL NOT NULL,
    previous_value REAL,
    source TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_holdings_user ON holdings(user_id);
CREATE INDEX IF NOT EXISTS idx_reports_user_symbol ON reports(user_id, symbol);
CREATE INDEX IF NOT EXISTS idx_chunks_report ON report_chunks(report_id);
CREATE INDEX IF NOT EXISTS idx_chat_conversation ON chat_messages(user_id, conversation_id);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_password_reset_user ON password_reset_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_symbol_mappings_user ON symbol_mappings(user_id, asset_kind);
CREATE INDEX IF NOT EXISTS idx_profile_assessments_user ON profile_assessments(user_id, version);
CREATE INDEX IF NOT EXISTS idx_mf_user ON mutual_funds(user_id);
CREATE INDEX IF NOT EXISTS idx_assets_user_type ON other_assets(user_id, asset_type);
CREATE INDEX IF NOT EXISTS idx_ulip_policies_user ON ulip_policies(user_id);
CREATE INDEX IF NOT EXISTS idx_ulip_funds_policy ON ulip_funds(policy_id);
CREATE INDEX IF NOT EXISTS idx_ulip_funds_user ON ulip_funds(user_id);
CREATE INDEX IF NOT EXISTS idx_insurance_user ON insurance_policies(user_id, policy_type);
CREATE INDEX IF NOT EXISTS idx_loans_user ON loans(user_id);
CREATE INDEX IF NOT EXISTS idx_pension_user ON pension_schemes(user_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_user ON wealth_snapshots(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_broker_accounts_user ON broker_accounts(user_id, broker_code);
CREATE INDEX IF NOT EXISTS idx_imports_user ON portfolio_imports(user_id, uploaded_at);
CREATE INDEX IF NOT EXISTS idx_transactions_user ON portfolio_transactions(user_id, transaction_date);
CREATE INDEX IF NOT EXISTS idx_properties_user ON properties(user_id);
CREATE INDEX IF NOT EXISTS idx_property_valuations_property ON property_valuations(property_id, valuation_date);
"""


HOLDINGS_MIGRATION_SQL = """
ALTER TABLE holdings RENAME TO holdings_legacy;
CREATE TABLE holdings (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    quantity REAL NOT NULL,
    avg_price REAL NOT NULL,
    purchase_date TEXT,
    sector TEXT,
    broker TEXT NOT NULL DEFAULT 'Manual',
    broker_account_id TEXT,
    broker_account_label TEXT,
    isin TEXT,
    company_name TEXT,
    statement_date TEXT,
    statement_price REAL,
    statement_value REAL,
    statement_pnl REAL,
    statement_pnl_pct REAL,
    use_statement_valuation INTEGER NOT NULL DEFAULT 0,
    import_id TEXT,
    source TEXT,
    source_row_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
INSERT INTO holdings
    (id,user_id,symbol,exchange,quantity,avg_price,purchase_date,sector,broker,created_at,updated_at)
SELECT id,user_id,symbol,exchange,quantity,avg_price,purchase_date,sector,'Manual',created_at,updated_at
FROM holdings_legacy;
DROP TABLE holdings_legacy;
"""


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _migrate_holdings(conn: sqlite3.Connection) -> None:
    columns = _table_columns(conn, "holdings")
    if not columns:
        return
    if "broker" not in columns:
        conn.executescript(HOLDINGS_MIGRATION_SQL)
        columns = _table_columns(conn, "holdings")
    additions = {
        "broker": "TEXT NOT NULL DEFAULT 'Manual'",
        "broker_account_id": "TEXT",
        "broker_account_label": "TEXT",
        "isin": "TEXT",
        "company_name": "TEXT",
        "statement_date": "TEXT",
        "statement_price": "REAL",
        "statement_value": "REAL",
        "statement_pnl": "REAL",
        "statement_pnl_pct": "REAL",
        "use_statement_valuation": "INTEGER NOT NULL DEFAULT 0",
        "import_id": "TEXT",
        "source": "TEXT",
        "source_row_json": "TEXT",
    }
    for name, sql_type in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE holdings ADD COLUMN {name} {sql_type}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_holdings_user ON holdings(user_id)")
    # The same stock may exist in two broker accounts, but not twice in the same account.
    conn.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS idx_holdings_broker_key
           ON holdings(user_id, COALESCE(broker_account_id,''), COALESCE(isin, symbol), exchange)"""
    )


def _migrate_insurance_policies(conn: sqlite3.Connection) -> None:
    columns = _table_columns(conn, "insurance_policies")
    if not columns:
        return
    additions = {
        "invested_amount": "REAL NOT NULL DEFAULT 0",
        "current_value": "REAL NOT NULL DEFAULT 0",
        "maturity_value": "REAL",
        "maturity_date": "TEXT",
    }
    for name, sql_type in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE insurance_policies ADD COLUMN {name} {sql_type}")
    conn.commit()


def _migrate_retirement_profile(conn: sqlite3.Connection) -> None:
    columns = _table_columns(conn, "retirement_profile")
    if not columns:
        return
    additions = {
        "spouse_age": "INTEGER",
        "spouse_retirement_age": "INTEGER",
        "spouse_monthly_income": "REAL NOT NULL DEFAULT 0",
        "spouse_income_growth_pct": "REAL NOT NULL DEFAULT 6",
        "spouse_income_in_retirement": "INTEGER NOT NULL DEFAULT 0",
        "spouse_income_inflation_adjusted": "INTEGER NOT NULL DEFAULT 1",
        "spouse_income_duration_years": "INTEGER",
        "children_json": "TEXT NOT NULL DEFAULT '[]'",
    }
    for name, sql_type in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE retirement_profile ADD COLUMN {name} {sql_type}")
    conn.commit()
    pension_columns = _table_columns(conn, "pension_schemes")
    if pension_columns and "owner" not in pension_columns:
        conn.execute("ALTER TABLE pension_schemes ADD COLUMN owner TEXT NOT NULL DEFAULT 'self'")
        conn.commit()


def _migrate_mutual_funds(conn: sqlite3.Connection) -> None:
    columns = _table_columns(conn, "mutual_funds")
    if not columns:
        return
    additions = {
        "broker": "TEXT NOT NULL DEFAULT 'Manual'",
        "broker_account_id": "TEXT",
        "broker_account_label": "TEXT",
        "statement_date": "TEXT",
        "import_id": "TEXT",
        "source": "TEXT",
        "source_row_json": "TEXT",
        "reported_xirr": "REAL",
        "isin": "TEXT",
    }
    for name, sql_type in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE mutual_funds ADD COLUMN {name} {sql_type}")


def _migrate_portfolio_imports(conn: sqlite3.Connection) -> None:
    columns = _table_columns(conn, "portfolio_imports")
    if columns and "stored_path" not in columns:
        conn.execute("ALTER TABLE portfolio_imports ADD COLUMN stored_path TEXT")
        conn.commit()


def _migrate_properties(conn: sqlite3.Connection) -> None:
    columns = _table_columns(conn, "properties")
    if columns and "linked_loan_id" not in columns:
        conn.execute("ALTER TABLE properties ADD COLUMN linked_loan_id TEXT")
        conn.commit()


def _migrate_property_valuations(conn: sqlite3.Connection) -> None:
    columns = _table_columns(conn, "property_valuations")
    if not columns:
        return
    added = "previous_value" not in columns
    if added:
        conn.execute("ALTER TABLE property_valuations ADD COLUMN previous_value REAL")
    rows = conn.execute(
        """SELECT id, property_id, value, previous_value FROM property_valuations
           ORDER BY property_id, valuation_date, created_at, id"""
    ).fetchall()
    previous_by_property: dict[str, float] = {}
    updates: list[tuple[float, str]] = []
    for row in rows:
        previous = previous_by_property.get(row["property_id"])
        if previous is not None and (added or row["previous_value"] is None):
            updates.append((previous, row["id"]))
        previous_by_property[row["property_id"]] = row["value"]
    for previous, valuation_id in updates:
        conn.execute("UPDATE property_valuations SET previous_value=? WHERE id=?", (previous, valuation_id))
    conn.commit()


def _seed_brokers(conn: sqlite3.Connection) -> None:
    rows = [
        ("icici", "ICICI Direct", "equity,mutual_funds,both", 1,
         "Verified against the provided ICICI stock text export and mutual-fund Excel statement."),
        ("zerodha", "Zerodha", "equity,mutual_funds,both", 1,
         "Verified against Zerodha equity and mutual-fund exports."),
        ("groww", "Groww", "equity,mutual_funds,both", 0,
         "Best-effort column mapping; review every row before committing."),
        ("angelone", "Angel One", "equity,mutual_funds,both", 0,
         "Best-effort column mapping; review every row before committing."),
        ("upstox", "Upstox", "equity,mutual_funds,both", 0,
         "Best-effort column mapping; review every row before committing."),
        ("hdfcsec", "HDFC Securities", "equity,mutual_funds,both", 0,
         "Best-effort column mapping; review every row before committing."),
        ("other", "Other broker", "equity,mutual_funds,both", 0,
         "Generic mapping; review every row before committing."),
    ]
    conn.executemany(
        """INSERT OR IGNORE INTO brokers
           (code,name,supported_types,format_verified,notes,active) VALUES (?,?,?,?,?,1)""",
        rows,
    )


def _migrate_other_assets(conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE other_assets SET asset_type='commercial_investment' WHERE asset_type='hospital_investment'"
    )
    conn.commit()


def _legacy_number(details: dict, *keys: str) -> float | None:
    for key in keys:
        value = details.get(key)
        if value in (None, ""):
            continue
        try:
            return float(str(value).replace(",", "").strip())
        except (TypeError, ValueError):
            continue
    return None


def _migrate_legacy_ulips(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT * FROM other_assets WHERE asset_type='ulip' ORDER BY created_at"
    ).fetchall()
    if not rows:
        return
    now = datetime.now(timezone.utc).isoformat()
    migrated = False
    for row in rows:
        existing = conn.execute(
            "SELECT id FROM ulip_policies WHERE user_id=? AND legacy_asset_id=?",
            (row["user_id"], row["id"]),
        ).fetchone()
        if existing:
            conn.execute("DELETE FROM other_assets WHERE id=?", (row["id"],))
            migrated = True
            continue
        try:
            details = json.loads(row["details_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            details = {}
        if not isinstance(details, dict):
            details = {}
        current_value = row["current_value"]
        if current_value is None:
            current_value = _legacy_number(details, "fund_value", "current_fund_value", "surrender_value")
        units = _legacy_number(details, "units")
        nav = _legacy_number(details, "nav")
        if units is None or units < 0:
            units = 0.0
        if units == 0 and current_value is not None and current_value > 0:
            if nav is not None and nav > 0:
                units = round(current_value / nav, 4)
            else:
                units = 1.0
                nav = current_value
        elif nav is None and current_value is not None and units > 0:
            nav = round(current_value / units, 4)
        nav_date = details.get("nav_date") or details.get("rate_date") or details.get("valuation_date")
        invested = row["invested_amount"]
        if invested is None:
            invested = _legacy_number(details, "premiums_paid", "invested_amount")
        policy_id = str(uuid.uuid4())
        fund_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO ulip_policies
               (id,user_id,provider,policy_name,policy_number_masked,policy_number_hash,
                start_date,maturity_date,premium_amount,premium_frequency,total_invested_amount,
                policy_status,data_source,notes,legacy_asset_id,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                policy_id, row["user_id"],
                (row["institution"] or details.get("provider") or "Legacy ULIP provider").strip(),
                row["name"], row["identifier_masked"], row["identifier_hash"],
                details.get("commencement_date") or details.get("start_date"),
                details.get("maturity_date") or details.get("maturity_date"),
                _legacy_number(details, "premium_amount"),
                str(details.get("premium_frequency") or "annual").lower(),
                invested, "Active", "migrated_legacy_asset",
                "Migrated from the legacy Other Assets ULIP record; review policy and fund details.",
                row["id"], row["created_at"] or now, row["updated_at"] or now,
            ),
        )
        conn.execute(
            """INSERT INTO ulip_funds
               (id,policy_id,user_id,fund_name,fund_code,scheme_identifier,nav,nav_date,units,
                investment_amount,current_fund_value,allocation_pct,data_source,nav_status,
                nav_last_updated_at,verification_required,legacy_asset_id,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                fund_id, policy_id, row["user_id"],
                details.get("fund_name") or "Legacy ULIP fund",
                details.get("fund_code"), details.get("scheme_identifier"),
                nav, nav_date, units, invested,
                round(units * nav, 2) if nav is not None and units else current_value,
                100.0 if current_value else 0.0, "migrated_legacy_asset", "manual",
                row["updated_at"] or now, 1 if nav is None else 0, row["id"],
                row["created_at"] or now, row["updated_at"] or now,
            ),
        )
        conn.execute("DELETE FROM other_assets WHERE id=?", (row["id"],))
        migrated = True
    if migrated:
        conn.commit()


def _migrate_legacy_properties(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT * FROM other_assets WHERE asset_type='real_estate'"
    ).fetchall()
    now = datetime.now(timezone.utc).isoformat()
    for row in rows:
        existing = conn.execute(
            "SELECT id FROM properties WHERE user_id=? AND legacy_asset_id=?",
            (row["user_id"], row["id"]),
        ).fetchone()
        if existing:
            continue
        # The user already maintains property records in the Properties module.
        # Do not create an aggregate duplicate from the legacy asset head.
        maintained = conn.execute(
            "SELECT 1 FROM properties WHERE user_id=? AND legacy_asset_id IS NULL LIMIT 1",
            (row["user_id"],),
        ).fetchone()
        if maintained:
            continue
        try:
            details = json.loads(row["details_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            details = {}
        value = row["current_value"]
        property_id = str(uuid.uuid4())
        valuation_date = details.get("valuation_date") or (
            (row["updated_at"] or now)[:10]
        )
        conn.execute(
            """INSERT INTO properties
               (id,user_id,name,property_type,location,address,ownership_type,ownership_pct,
                purchase_date,purchase_price,acquisition_costs,current_value,valuation_date,
                valuation_source,occupancy,monthly_rent,annual_maintenance,outstanding_loan,
                notes,land_area,land_unit,land_classification,irrigation,current_usage,
                value_per_unit,legacy_asset_id,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                property_id, row["user_id"], row["name"],
                details.get("property_type") or "residential_apartment",
                details.get("location"), details.get("address"), "self",
                details.get("ownership_pct") or 100,
                details.get("purchase_date"), details.get("purchase_value"),
                details.get("acquisition_costs") or 0, value, valuation_date,
                details.get("valuation_source") or "Migrated from legacy real-estate asset",
                details.get("occupancy") or "self_occupied",
                details.get("monthly_rent") or 0, details.get("annual_maintenance") or 0,
                details.get("outstanding_loan") or 0,
                "Migrated from the legacy real-estate asset record; review and update details.",
                None, None, None, None, None, None, row["id"],
                row["created_at"] or now, row["updated_at"] or now,
            ),
        )
        if value is not None:
            conn.execute(
                """INSERT INTO property_valuations
                   (id,property_id,user_id,valuation_date,value,source,notes,created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), property_id, row["user_id"], valuation_date, value,
                    details.get("valuation_source") or "Legacy real-estate asset migration",
                    "Initial valuation captured during migration.", now,
                ),
            )


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.database_path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def db_dependency() -> Iterator[sqlite3.Connection]:
    with get_db() as conn:
        yield conn


def init_db() -> None:
    settings.ensure_dirs()
    with get_db() as conn:
        conn.executescript(SCHEMA)
        _migrate_holdings(conn)
        _migrate_insurance_policies(conn)
        _migrate_retirement_profile(conn)
        _migrate_mutual_funds(conn)
        _migrate_portfolio_imports(conn)
        _migrate_properties(conn)
        _migrate_property_valuations(conn)
        _seed_brokers(conn)
        _migrate_other_assets(conn)
        _migrate_legacy_ulips(conn)
        _migrate_legacy_properties(conn)
