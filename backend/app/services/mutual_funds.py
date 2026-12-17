"""Mutual-fund portfolio management and analysis.

NAV history and scheme search use MFAPI (AMFI NAV data) when a scheme code is
known. When MFAPI is unavailable, the user-entered NAV is used and performance
metrics remain unavailable rather than estimated. Benchmark and peer-average
datasets are not supplied by MFAPI and are reported as unavailable.
"""

from __future__ import annotations

import io
import json
import math
import re
import statistics
import threading
import time
import uuid
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
from pypdf import PdfReader

from ..config import settings
from .finance_math import (
    hash_identifier,
    mask_identifier,
    parse_date,
    safe_json_load,
    xirr,
)

MFAPI_BASE = "https://api.mfapi.in/mf"
_LOCK = threading.Lock()
_SEARCH_CACHE: dict[str, tuple[float, list[dict]]] = {}

CATEGORY_RISK = {
    "Liquid": "Low",
    "Debt": "Low to Moderate",
    "Gilt": "Low to Moderate",
    "Hybrid": "Moderate",
    "Large Cap": "Moderate",
    "Large & Mid Cap": "Moderate to High",
    "Index": "Moderate",
    "Flexi Cap": "Moderate to High",
    "Multi Cap": "High",
    "Mid Cap": "High",
    "Small Cap": "Very High",
    "ELSS": "High",
    "Sectoral/Thematic": "Very High",
    "International": "High",
    "Other": "Moderate",
}

EQUITY_CATEGORIES = {
    "Large Cap", "Flexi Cap", "Mid Cap", "Small Cap", "Multi Cap", "ELSS",
    "Sectoral/Thematic", "International", "Index",
}
DEBT_CATEGORIES = {"Debt", "Liquid", "Gilt"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _num(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return None if isinstance(value, float) and math.isnan(value) else float(value)
    text = str(value).replace(",", "").replace("₹", "").strip()
    if not text or text.lower() in {"nan", "none", "-"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def infer_plan(name: str) -> str | None:
    lower = (name or "").lower()
    if "direct" in lower:
        return "Direct"
    if "regular" in lower:
        return "Regular"
    return None


def infer_option(name: str) -> str | None:
    lower = (name or "").lower()
    if "idcw" in lower or "dividend" in lower:
        return "IDCW"
    if "growth" in lower:
        return "Growth"
    return None


def infer_category(name: str, meta_category: str | None = None) -> str:
    text = f"{name or ''} {meta_category or ''}".lower()
    if "elss" in text or "tax saving" in text:
        return "ELSS"
    if "small cap" in text:
        return "Small Cap"
    if "mid cap" in text:
        return "Mid Cap"
    if "large cap" in text or "bluechip" in text or "blue chip" in text:
        return "Large Cap"
    if "flexi cap" in text:
        return "Flexi Cap"
    if "multi cap" in text:
        return "Multi Cap"
    if "index" in text or "nifty" in text or "sensex" in text:
        return "Index"
    if "sectoral" in text or "thematic" in text:
        return "Sectoral/Thematic"
    if "international" in text or "global" in text or "nasdaq" in text or "us equity" in text:
        return "International"
    if any(word in text for word in ["balanced advantage", "hybrid", "arbitrage", "multi asset", "equity savings"]):
        return "Hybrid"
    if "liquid" in text or "overnight" in text or "money market" in text:
        return "Liquid"
    if "gilt" in text:
        return "Gilt"
    if any(word in text for word in ["debt", "bond", "duration", "credit risk", "banking & psu", "corporate"]):
        return "Debt"
    return (meta_category or "Other").split("-")[-1].strip() or "Other"


def normalize_category(value: str | None) -> str | None:
    """Normalise provider strings such as 'Equity - Mid Cap' or
    'Hybrid Scheme - Multi Asset Allocation' to the screen's category labels."""
    if not value:
        return None
    text = str(value).lower()
    for category in CATEGORY_RISK:
        if category.lower() == text.strip():
            return category
    if "elss" in text or "tax saving" in text:
        return "ELSS"
    if "small cap" in text:
        return "Small Cap"
    if "mid cap" in text:
        return "Mid Cap"
    if "large cap" in text or "bluechip" in text or "blue chip" in text:
        return "Large Cap"
    if "flexi cap" in text:
        return "Flexi Cap"
    if "multi cap" in text:
        return "Multi Cap"
    if "index" in text or "etf" in text:
        return "Index"
    if "sectoral" in text or "thematic" in text:
        return "Sectoral/Thematic"
    if "international" in text or "global" in text or "overseas" in text:
        return "International"
    if any(word in text for word in ["balanced advantage", "hybrid", "arbitrage", "multi asset", "equity savings"]):
        return "Hybrid"
    if "liquid" in text or "overnight" in text or "money market" in text:
        return "Liquid"
    if "gilt" in text:
        return "Gilt"
    if any(word in text for word in ["debt", "bond", "duration", "credit risk", "banking & psu", "corporate"]):
        return "Debt"
    return None


def _scheme_cache_path(code: str) -> Path:
    return settings.cache_root / "mfapi" / f"{code}.json"


def _http_json(url: str, params: dict | None = None) -> object:
    response = httpx.get(url, params=params, timeout=20)
    response.raise_for_status()
    return response.json()


def search_schemes(query: str) -> list[dict]:
    query = (query or "").strip()
    if len(query) < 2:
        return []
    key = query.lower()
    now = time.time()
    with _LOCK:
        cached = _SEARCH_CACHE.get(key)
        if cached and now - cached[0] < 3600:
            return cached[1]
    try:
        data = _http_json(f"{MFAPI_BASE}/search", {"q": query})
    except Exception:
        return []
    results = [
        {"scheme_code": str(item.get("schemeCode")), "scheme_name": item.get("schemeName")}
        for item in (data or [])
        if isinstance(item, dict) and item.get("schemeCode")
    ][:30]
    with _LOCK:
        _SEARCH_CACHE[key] = (now, results)
    return results


def fetch_scheme(code: str, force: bool = False) -> dict | None:
    code = str(code).strip()
    if not code:
        return None
    path = _scheme_cache_path(code)
    cached = None
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cached = None
    if cached and not force:
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(cached["_cached_at"])).total_seconds()
            if age <= settings.mf_cache_seconds:
                return cached
        except (KeyError, ValueError):
            pass
    try:
        data = _http_json(f"{MFAPI_BASE}/{code}")
        if not isinstance(data, dict) or not data.get("meta"):
            return cached
        payload = {**data, "_cached_at": _now()}
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass
        return payload
    except Exception:
        return cached


def _nav_points(payload: dict) -> list[tuple[date, float]]:
    points: list[tuple[date, float]] = []
    for row in payload.get("data") or []:
        when = parse_date(row.get("date"))
        nav = _num(row.get("nav"))
        if when and nav is not None and nav > 0:
            points.append((when, nav))
    points.sort(key=lambda item: item[0])
    return points


def _nav_on_or_before(points: list[tuple[date, float]], target: date) -> float | None:
    if not points:
        return None
    dates = [p[0] for p in points]
    idx = bisect_right(dates, target) - 1
    return points[idx][1] if idx >= 0 else None


def compute_nav_metrics(payload: dict) -> dict:
    points = _nav_points(payload)
    if len(points) < 2:
        return {
            "data_available": False,
            "latest_nav": points[-1][1] if points else None,
            "latest_nav_date": points[-1][0].isoformat() if points else None,
            "returns": {}, "volatility_pct": None, "sharpe": None, "sortino": None,
            "max_drawdown_pct": None, "rolling_3y_avg": None, "rolling_3y_min": None,
            "history_years": 0.0,
        }
    latest_date, latest_nav = points[-1]
    first_date, first_nav = points[0]
    returns = {}
    for years in (1, 3, 5, 10):
        target = latest_date - timedelta(days=int(365.25 * years))
        old_nav = _nav_on_or_before(points, target)
        returns[f"{years}y"] = (
            round((latest_nav / old_nav - 1) * 100, 2)
            if old_nav and old_nav > 0 else None
        )
    daily_returns = [
        points[i][1] / points[i - 1][1] - 1
        for i in range(1, len(points))
        if points[i - 1][1] > 0
    ]
    volatility = None
    if len(daily_returns) > 2:
        volatility = round(statistics.stdev(daily_returns) * math.sqrt(252) * 100, 2)
    history_years = round((latest_date - first_date).days / 365.25, 2)
    annualized = (
        round(((latest_nav / first_nav) ** (1 / history_years) - 1) * 100, 2)
        if history_years >= 1 and first_nav > 0 else None
    )
    rf = settings.mf_risk_free_rate_pct
    sharpe = (
        round((annualized - rf) / volatility, 2)
        if annualized is not None and volatility not in (None, 0) else None
    )
    downside = [r for r in daily_returns if r < 0]
    sortino = None
    if len(downside) > 2:
        downside_dev = math.sqrt(sum(r * r for r in downside) / len(downside)) * math.sqrt(252) * 100
        if downside_dev > 0 and annualized is not None:
            sortino = round((annualized - rf) / downside_dev, 2)
    peak = points[0][1]
    max_drawdown = 0.0
    for _, nav in points:
        peak = max(peak, nav)
        drawdown = (nav / peak - 1) * 100
        max_drawdown = min(max_drawdown, drawdown)

    # Monthly samples for rolling 3-year returns.
    monthly: list[tuple[date, float]] = []
    seen_months = set()
    for when, nav in reversed(points):
        key = (when.year, when.month)
        if key not in seen_months:
            seen_months.add(key)
            monthly.append((when, nav))
    monthly.reverse()
    rolling = []
    for i in range(36, len(monthly)):
        base = monthly[i - 36][1]
        if base > 0:
            rolling.append((monthly[i][1] / base - 1) * 100)
    rolling_avg = round(statistics.mean(rolling), 2) if rolling else None
    rolling_min = round(min(rolling), 2) if rolling else None

    return {
        "data_available": True,
        "latest_nav": round(latest_nav, 4),
        "latest_nav_date": latest_date.isoformat(),
        "returns": returns,
        "history_years": history_years,
        "annualized_return_pct": annualized,
        "volatility_pct": volatility,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown_pct": round(max_drawdown, 2),
        "rolling_3y_avg": rolling_avg,
        "rolling_3y_min": rolling_min,
    }


def _dedupe_key(data: dict) -> str:
    folio_hash = data.get("folio_hash") or ""
    if data.get("scheme_code"):
        base = f"code:{str(data['scheme_code']).strip()}"
    else:
        base = "name:" + re.sub(r"\s+", " ", (data.get("scheme_name") or "").strip().lower())
    base_key = f"{base}:{data.get('plan_type') or ''}:{data.get('option_type') or ''}:{folio_hash[:16]}"
    broker = str(data.get("broker") or "Manual").strip() or "Manual"
    account = str(data.get("broker_account_id") or data.get("broker_account_label") or "").strip()
    # Manual records keep the legacy key; broker/platform records are kept separate
    # even when the same scheme is held through another platform or folio.
    if broker.lower() != "manual" or account:
        return f"{base_key}:broker:{broker}:{account}"
    return base_key


def serialize_fund(row) -> dict:
    item = dict(row)
    item["holdings"] = safe_json_load(item.pop("holdings_json", "[]"), [])
    item.pop("dedupe_key", None)
    item.pop("folio_hash", None)
    return item


MF_FIELDS = [
    "scheme_code", "scheme_name", "amc", "category", "plan_type", "option_type",
    "folio_masked", "folio_hash", "units", "avg_nav", "current_nav", "invested_amount",
    "current_value", "sip_amount", "sip_frequency", "purchase_date", "expense_ratio",
    "benchmark", "fund_manager", "exit_load_pct", "holdings_json", "notes", "dedupe_key",
    "broker", "broker_account_id", "broker_account_label", "statement_date", "import_id",
    "source", "source_row_json", "reported_xirr", "isin",
]


def _normalise_fund(data: dict) -> dict:
    name = str(data.get("scheme_name") or "").strip()
    plan = data.get("plan_type") or infer_plan(name)
    option = data.get("option_type") or infer_option(name)
    category = normalize_category(data.get("category")) or infer_category(name)
    folio = data.get("folio")
    folio_masked = data.get("folio_masked") or mask_identifier(folio)
    folio_hash = data.get("folio_hash") or hash_identifier(folio)
    units = _num(data.get("units"))
    avg_nav = _num(data.get("avg_nav"))
    current_nav = _num(data.get("current_nav"))
    invested = _num(data.get("invested_amount"))
    value = _num(data.get("current_value"))
    if invested is None and units is not None and avg_nav is not None:
        invested = round(units * avg_nav, 2)
    if value is None and units is not None and current_nav is not None:
        value = round(units * current_nav, 2)
    holdings = data.get("holdings")
    if holdings is None:
        holdings = safe_json_load(data.get("holdings_json"), [])
    notes = data.get("notes") or None
    isin = str(data.get("isin") or "").strip().upper() or None
    if isin and (not notes or f"ISIN: {isin}" not in notes):
        notes = f"{notes} | ISIN: {isin}".strip(" |") if notes else f"ISIN: {isin}"
    source_row = data.get("source_row_json")
    if isinstance(source_row, (dict, list)):
        source_row = json.dumps(source_row, default=str)
    normalised = {
        "scheme_code": str(data.get("scheme_code") or "").strip() or None,
        "scheme_name": name,
        "amc": (data.get("amc") or "").strip() or None,
        "category": category,
        "plan_type": plan,
        "option_type": option,
        "folio_masked": folio_masked,
        "folio_hash": folio_hash,
        "units": units,
        "avg_nav": avg_nav,
        "current_nav": current_nav,
        "invested_amount": invested,
        "current_value": value,
        "sip_amount": _num(data.get("sip_amount")),
        "sip_frequency": data.get("sip_frequency") or None,
        "purchase_date": data.get("purchase_date") or None,
        "expense_ratio": _num(data.get("expense_ratio")),
        "benchmark": data.get("benchmark") or None,
        "fund_manager": data.get("fund_manager") or None,
        "exit_load_pct": _num(data.get("exit_load_pct")),
        "holdings_json": json.dumps(holdings if isinstance(holdings, list) else []),
        "notes": notes,
        "broker": str(data.get("broker") or "Manual").strip() or "Manual",
        "broker_account_id": str(data.get("broker_account_id") or "").strip() or None,
        "broker_account_label": data.get("broker_account_label") or data.get("broker_account") or None,
        "statement_date": data.get("statement_date") or None,
        "import_id": data.get("import_id") or None,
        "source": data.get("source") or None,
        "source_row_json": source_row if isinstance(source_row, str) else None,
        "reported_xirr": _num(data.get("reported_xirr")),
        "isin": isin,
    }
    normalised["dedupe_key"] = _dedupe_key({**normalised, "folio": folio})
    return normalised


def normalise_fund(data: dict) -> dict:
    """Public normaliser used by the broker import layer."""
    return _normalise_fund(data)


def save_fund(conn, user_id: str, data: dict, fund_id: str | None = None) -> tuple[dict, bool]:
    existing_row = None
    if fund_id:
        existing_row = conn.execute(
            "SELECT * FROM mutual_funds WHERE id=? AND user_id=?", (fund_id, user_id)
        ).fetchone()
        if not existing_row:
            raise ValueError("Mutual fund holding not found")
        merged = dict(data)
        # Editing without re-entering the folio/scheme code must not lose the
        # duplicate-detection key or the scheme identity.
        for field in (
            "folio_masked", "folio_hash", "scheme_code", "broker", "broker_account_id",
            "broker_account_label", "statement_date", "import_id", "source",
            "source_row_json", "reported_xirr", "isin",
        ):
            if not merged.get(field) and existing_row[field] is not None:
                merged[field] = existing_row[field]
        normalised = _normalise_fund(merged)
    else:
        normalised = _normalise_fund(data)
    if not normalised["scheme_name"]:
        raise ValueError("Scheme name is required")
    now = _now()
    existing = conn.execute(
        "SELECT id FROM mutual_funds WHERE user_id=? AND dedupe_key=?",
        (user_id, normalised["dedupe_key"]),
    ).fetchone()
    if fund_id:
        if existing and existing["id"] != fund_id:
            raise ValueError("Another holding with the same scheme/folio already exists")
        assignments = ", ".join(f"{field}=?" for field in MF_FIELDS)
        values = [normalised[field] for field in MF_FIELDS]
        conn.execute(
            f"UPDATE mutual_funds SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*values, now, fund_id, user_id),
        )
        conn.commit()
        created = False
        target_id = fund_id
    elif existing:
        assignments = ", ".join(f"{field}=?" for field in MF_FIELDS)
        values = [normalised[field] for field in MF_FIELDS]
        conn.execute(
            f"UPDATE mutual_funds SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*values, now, existing["id"], user_id),
        )
        conn.commit()
        created = False
        target_id = existing["id"]
    else:
        target_id = fund_id or str(uuid.uuid4())
        conn.execute(
            f"""INSERT INTO mutual_funds
                (id,user_id,{','.join(MF_FIELDS)},created_at,updated_at)
                VALUES (?,?,{','.join(['?'] * len(MF_FIELDS))},?,?)""",
            (target_id, user_id, *[normalised[field] for field in MF_FIELDS], now, now),
        )
        conn.commit()
        created = True
    row = conn.execute(
        "SELECT * FROM mutual_funds WHERE id=? AND user_id=?", (target_id, user_id)
    ).fetchone()
    return serialize_fund(row), created


def list_funds(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM mutual_funds WHERE user_id=? ORDER BY scheme_name", (user_id,)
    ).fetchall()
    return [serialize_fund(row) for row in rows]


def get_fund(conn, user_id: str, fund_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM mutual_funds WHERE id=? AND user_id=?", (fund_id, user_id)
    ).fetchone()
    return serialize_fund(row) if row else None


def delete_fund(conn, user_id: str, fund_id: str) -> bool:
    cursor = conn.execute(
        "DELETE FROM mutual_funds WHERE id=? AND user_id=?", (fund_id, user_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def delete_funds(conn, user_id: str, fund_ids: list[str]) -> int:
    unique_ids = list(dict.fromkeys(fund_ids))
    deleted = 0
    for start in range(0, len(unique_ids), 400):
        chunk = unique_ids[start:start + 400]
        placeholders = ",".join("?" for _ in chunk)
        cursor = conn.execute(
            f"DELETE FROM mutual_funds WHERE user_id=? AND id IN ({placeholders})",
            [user_id, *chunk],
        )
        deleted += cursor.rowcount
    conn.commit()
    return deleted


# --- Upload parsing ---------------------------------------------------------

COLUMN_ALIASES = {
    "scheme_name": ["scheme_name", "scheme", "fund_name", "fund", "mutual_fund", "mutual_fund_name", "fund_scheme", "symbol"],
    "amc": ["amc", "fund_house", "amc_name"],
    "category": ["category", "scheme_category", "instrument_type"],
    "plan_type": ["plan_type", "plan"],
    "option_type": ["option_type", "option"],
    "folio": ["folio", "folio_number", "folio_no"],
    "units": ["units", "quantity", "quantity_available", "unit_balance", "balance_units"],
    "avg_nav": ["avg_nav", "average_nav", "purchase_nav", "avg_price", "average_price", "cost_nav"],
    "current_nav": ["current_nav", "nav", "latest_nav", "previous_closing_price", "closing_price"],
    "invested_amount": ["invested_amount", "investment", "invested", "cost", "amount_invested"],
    "current_value": ["current_value", "market_value", "value", "current_amount"],
    "sip_amount": ["sip_amount", "sip", "monthly_sip"],
    "sip_frequency": ["sip_frequency", "frequency"],
    "purchase_date": ["purchase_date", "start_date", "date", "investment_date"],
    "scheme_code": ["scheme_code", "code"],
    "expense_ratio": ["expense_ratio", "ter"],
    "benchmark": ["benchmark"],
    "fund_manager": ["fund_manager", "manager"],
    "exit_load_pct": ["exit_load", "exit_load_pct"],
    "holdings": ["holdings", "portfolio_holdings", "top_holdings", "companies"],
    "isin": ["isin"],
}


def _normalise_column(value) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _map_columns(columns) -> dict[str, int]:
    mapped: dict[str, int] = {}
    normalised = [_normalise_column(col) for col in columns]
    for field, aliases in COLUMN_ALIASES.items():
        for index, column in enumerate(normalised):
            if column in aliases:
                mapped[field] = index
                break
    return mapped


def _read_table(filename: str, content: bytes):
    import pandas as pd

    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        frame = pd.read_csv(io.BytesIO(content), header=None)
    elif suffix in {".xlsx", ".xls"}:
        frame = pd.read_excel(io.BytesIO(content), header=None)
    else:
        return None
    if frame.empty:
        return frame
    header_index = 0
    best = 0
    tokens = {alias for aliases in COLUMN_ALIASES.values() for alias in aliases}
    for i in range(min(15, len(frame))):
        cells = [_normalise_column(cell) for cell in frame.iloc[i].tolist()]
        matches = sum(1 for cell in cells if cell in tokens)
        if matches > best:
            best = matches
            header_index = i
    if best < 2:
        return None
    frame.columns = [_normalise_column(col) for col in frame.iloc[header_index].tolist()]
    frame = frame.iloc[header_index + 1:]
    frame = frame.dropna(how="all")
    return frame


def _row_to_draft(values: dict) -> dict:
    holdings = values.get("holdings")
    if isinstance(holdings, str):
        holdings = [item.strip() for item in holdings.split(",") if item.strip()]
    draft = _normalise_fund({**values, "holdings": holdings if isinstance(holdings, list) else []})
    # Keep the hash and dedupe key so a reviewed draft can be committed without
    # losing the folio-based duplicate check (the hash is not a readable account number).
    draft["holdings"] = safe_json_load(draft.pop("holdings_json"), [])
    draft["isin"] = str(values.get("isin") or "").strip().upper() or None
    return draft


def _parse_pdf(filename: str, content: bytes) -> tuple[list[dict], list[str]]:
    warnings = ["Best-effort PDF/CAS extraction: verify every field before saving."]
    try:
        reader = PdfReader(io.BytesIO(content))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        return [], [f"Could not read PDF: {str(exc)[:160]}"]
    folio_match = re.search(r"Folio[^A-Za-z0-9]*([A-Za-z0-9/]+)", text, re.IGNORECASE)
    folio = folio_match.group(1) if folio_match else None
    drafts: list[dict] = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if len(line) < 25:
            continue
        lower = line.lower()
        if not any(word in lower for word in ("fund", "scheme", "plan", "growth", "idcw")):
            continue
        numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", line)
        if len(numbers) < 3:
            continue
        name = re.split(r"\d", line, maxsplit=1)[0].strip(" -|")
        if len(name) < 8:
            continue
        parsed = [_num(number) for number in numbers[:6]]
        draft = {
            "scheme_name": name,
            "folio": folio,
            "units": parsed[0],
            "avg_nav": parsed[1],
            "current_nav": parsed[2] if len(parsed) > 2 else None,
            "invested_amount": parsed[3] if len(parsed) > 3 else None,
            "current_value": parsed[4] if len(parsed) > 4 else None,
            "notes": "Extracted from PDF/CAS; verify units, NAV and folio.",
        }
        drafts.append(_row_to_draft(draft))
    if not drafts:
        warnings.append("No tabular rows could be parsed. Use manual entry or a CSV/Excel export.")
    return drafts, warnings


def parse_upload(filename: str, content: bytes) -> dict:
    suffix = Path(filename).suffix.lower()
    warnings: list[str] = []
    if suffix == ".pdf":
        drafts, warnings = _parse_pdf(filename, content)
        return {"drafts": drafts, "warnings": warnings, "format": "pdf"}
    try:
        frame = _read_table(filename, content)
    except Exception as exc:
        return {"drafts": [], "warnings": [f"Could not parse file: {str(exc)[:180]}"], "format": suffix}
    if frame is None or frame.empty:
        return {
            "drafts": [], "warnings": ["No mutual-fund table was recognised. Expected columns such as scheme_name, units, avg_nav, current_nav."],
            "format": suffix,
        }
    mapping = _map_columns(frame.columns)
    if "scheme_name" not in mapping:
        warnings.append("No scheme_name column was recognised.")
    drafts = []
    for _, row in frame.iterrows():
        values = {}
        for field, index in mapping.items():
            values[field] = row.iloc[index]
        if not str(values.get("scheme_name") or "").strip():
            continue
        draft = _row_to_draft(values)
        drafts.append(draft)
    if not drafts:
        warnings.append("No rows with a scheme name were found.")
    if drafts and not any(str(draft.get("purchase_date") or "").strip() for draft in drafts):
        warnings.append("No purchase/SIP start date was found in this file. XIRR will be unavailable until a date is entered for each holding.")
    if drafts and not any(str(draft.get("folio_masked") or "").strip() for draft in drafts):
        warnings.append("No folio number was found. Duplicate holdings are detected by scheme name, plan and option.")
    return {"drafts": drafts, "warnings": warnings, "format": suffix}


def _strip_plan(name: str) -> str:
    original = name or ""
    text = original
    patterns = (
        r"\s*[-\u2013]\s*(?:direct|regular)\s+plan.*$",
        r"\s+(?:direct|regular)\s+plan.*$",
        r"\s*[-\u2013]\s*(?:direct|regular)\s+(?:growth|idcw|dividend|bonus).*$",
        r"\s*[-\u2013]\s*(?:growth|idcw|dividend|bonus)\s+plan.*$",
        r"\s*[-\u2013]\s*(?:growth|idcw|dividend|bonus)(?:\s+(?:option|plan))?(?:\s*[-\u2013]\s*(?:growth|idcw|dividend|bonus))?\s*$",
        r"\s+(?:direct|regular)\s+(?:growth|idcw|dividend|bonus)\s*$",
        r"\s+(?:growth|idcw|dividend|bonus)\s+(?:option|plan)\s*$",
        r"\s+(?:growth|idcw|dividend|bonus)\s*$",
    )
    for pattern in patterns:
        updated = re.sub(pattern, "", text, flags=re.IGNORECASE).strip(" -\u2013")
        if updated and updated != text.strip(" -\u2013"):
            text = updated
            break
    text = re.sub(r"\s+", " ", text).strip()
    return text or original.strip()


def _norm_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _clean_scheme_query(name: str) -> str:
    text = _strip_plan(name)
    for compact, spaced in (
        ("midcap", "mid cap"), ("smallcap", "small cap"), ("largecap", "large cap"),
        ("multicap", "multi cap"), ("flexicap", "flexi cap"), ("bluechip", "blue chip"),
    ):
        text = re.sub(
            rf"\b{compact}\b",
            lambda match, replacement=spaced: replacement.upper() if match.group(0).isupper() else replacement,
            text,
            flags=re.IGNORECASE,
        )
    text = re.sub(r"\s+", " ", text).strip()
    return text or (name or "").strip()


def _apply_mfapi_meta(draft: dict, result: dict, payload: dict, matched_isin: str | None = None) -> dict:
    meta = payload.get("meta") or {}
    full_name = meta.get("scheme_name") or result.get("scheme_name") or draft.get("scheme_name")
    updated = dict(draft)
    original_name = str(updated.get("scheme_name") or "")
    plan = infer_plan(full_name) or updated.get("plan_type") or infer_plan(original_name)
    option = infer_option(full_name) or updated.get("option_type") or infer_option(original_name)
    isin = str(updated.get("isin") or "").strip().upper()
    if matched_isin == str(meta.get("isin_growth") or "").upper():
        option = option or "Growth"
    elif matched_isin == str(meta.get("isin_div_reinvestment") or "").upper():
        option = option or "IDCW"
    # Some AMFI names (for example "Motilal Oswal Midcap Fund") omit plan/option.
    # Build a clear display name from the verified plan/option when missing.
    if plan and "direct" not in full_name.lower() and "regular" not in full_name.lower():
        full_name = f"{full_name} - {plan} Plan"
    if option and not any(token in full_name.lower() for token in ("growth", "idcw", "dividend")):
        full_name = f"{full_name} - {option} Option"
    updated["scheme_code"] = str(result.get("scheme_code"))
    updated["scheme_name"] = full_name
    updated["amc"] = meta.get("fund_house") or updated.get("amc")
    updated["category"] = (
        normalize_category(meta.get("scheme_category"))
        or infer_category(full_name, meta.get("scheme_category"))
        or updated.get("category")
    )
    updated["plan_type"] = plan
    updated["option_type"] = option
    metrics = compute_nav_metrics(payload)
    latest = metrics.get("latest_nav") if metrics else None
    if latest is not None:
        updated["current_nav"] = latest
        if updated.get("units") is not None:
            updated["current_value"] = round(float(updated["units"]) * latest, 2)
    if isin:
        notes = str(updated.get("notes") or "")
        marker = f"ISIN: {isin}"
        if marker not in notes:
            updated["notes"] = f"{notes} | {marker}".strip(" |") if notes else marker
    return updated


def _ordered_search_results(results: list[dict], plan: str | None, base_name: str = "") -> list[dict]:
    base = _norm_name(base_name)

    def rank(result: dict) -> tuple[int, int, int]:
        name = str(result.get("scheme_name") or "")
        norm = _norm_name(name)
        lower = name.lower()
        if base and norm == base:
            name_rank = 0
        elif base and norm.startswith(base):
            name_rank = 1
        elif base and base in norm:
            name_rank = 2
        else:
            name_rank = 3
        if plan and plan.lower() in lower:
            plan_rank = 0
        elif "direct plan" not in lower and "regular plan" not in lower:
            plan_rank = 1
        else:
            plan_rank = 2
        return (name_rank, plan_rank, len(name))

    ordered = sorted(results, key=rank)
    seen: set[str] = set()
    output: list[dict] = []
    for result in ordered:
        code = str(result.get("scheme_code"))
        if code in seen:
            continue
        seen.add(code)
        output.append(result)
    return output


def _option_label(name: str) -> str | None:
    lower = (name or "").lower()
    if any(token in lower for token in ("idcw", "dividend", "payout", "reinvestment")):
        return "IDCW"
    if "bonus" in lower:
        return "Bonus"
    if "growth" in lower:
        return "Growth"
    return None


def _candidate_conflicts(candidate_name: str, plan: str | None, option: str | None) -> bool:
    candidate_plan = infer_plan(candidate_name)
    if plan and candidate_plan and plan.lower() != candidate_plan.lower():
        return True
    candidate_option = _option_label(candidate_name)
    if option and candidate_option and option.lower() != candidate_option.lower():
        return True
    return False


def _nav_near_date(payload: dict, target_date: date | None, max_days: int = 10) -> tuple[float | None, int | None]:
    points = _nav_points(payload)
    if not points:
        return None, None
    if target_date is None:
        return points[-1][1], 0
    dates = [point[0] for point in points]
    idx = bisect_right(dates, target_date)
    neighbours = []
    if idx > 0:
        neighbours.append(points[idx - 1])
    if idx < len(points):
        neighbours.append(points[idx])
    if not neighbours:
        return None, None
    best = min(neighbours, key=lambda point: abs((point[0] - target_date).days))
    gap = abs((best[0] - target_date).days)
    if gap > max_days:
        return None, gap
    return best[1], gap


def _match_candidate_by_nav(draft: dict, fetched: list[tuple[dict, dict, str]]) -> dict | None:
    statement_nav = _num(draft.get("current_nav"))
    if statement_nav is None or statement_nav <= 0:
        return None
    statement_date = parse_date(draft.get("statement_date"))
    scored: list[tuple[float, int, dict, dict]] = []
    for result, payload, _meta_name in fetched:
        candidate_nav, day_gap = _nav_near_date(payload, statement_date)
        if candidate_nav is None:
            continue
        difference = abs(candidate_nav - statement_nav) / statement_nav
        scored.append((difference, day_gap or 0, result, payload))
    if not scored:
        return None
    scored.sort(key=lambda item: (item[0], item[1], len(str(item[2].get("scheme_name") or ""))))
    best_diff, _gap, best_result, best_payload = scored[0]
    if best_diff > 0.01:
        return None
    if len(scored) > 1:
        second_diff = scored[1][0]
        if second_diff <= 0.01 and second_diff < max(0.005, best_diff * 3):
            return None
    return _apply_mfapi_meta(draft, best_result, best_payload)


def enrich_drafts(drafts: list[dict]) -> tuple[list[dict], list[str]]:
    """Best-effort MFAPI enrichment for statements that omit scheme codes.

    Zerodha mutual-fund exports include the scheme symbol and ISIN but no scheme
    code. ICICI/other broker statements may provide only the scheme name and the
    NAV recorded on the statement. We search MFAPI using cleaned name variants,
    prefer an ISIN match when one exists, and otherwise confirm the candidate by
    comparing the scheme's NAV near the statement date. If no confident unique
    match is found, the draft is returned unchanged for manual review.
    """
    enriched: list[dict] = []
    warnings: list[str] = []
    for draft in drafts:
        if draft.get("scheme_code"):
            enriched.append(draft)
            continue
        name = str(draft.get("scheme_name") or "").strip()
        isin = str(draft.get("isin") or "").strip().upper()
        plan = draft.get("plan_type") or infer_plan(name)
        option = draft.get("option_type") or infer_option(name)
        base = _strip_plan(name)
        clean_base = _clean_scheme_query(name)
        queries: list[str] = []
        for query in (clean_base, base, name):
            if query and query not in queries:
                queries.append(query)
        results: list[dict] = []
        for query in queries:
            results = search_schemes(query)
            if results:
                break
        if not results:
            for candidate_query in (clean_base, base):
                short = re.sub(r"\s+fund$", "", candidate_query, flags=re.IGNORECASE).strip()
                if short and short not in queries:
                    results = search_schemes(short)
                    if results:
                        break
        candidates = _ordered_search_results(results, plan, clean_base)
        base_norm = _norm_name(clean_base) or _norm_name(base)

        def name_matches(result: dict) -> bool:
            candidate_norm = _norm_name(str(result.get("scheme_name") or ""))
            if not base_norm or not candidate_norm:
                return False
            return candidate_norm == base_norm or candidate_norm.startswith(base_norm) or base_norm in candidate_norm

        strong = [result for result in candidates if name_matches(result)]
        if not strong:
            strong = candidates
        filtered = [
            result for result in strong
            if not _candidate_conflicts(str(result.get("scheme_name") or ""), plan, option)
        ]
        if filtered:
            strong = filtered

        fetched: list[tuple[dict, dict, str]] = []
        for result in strong[:20]:
            payload = fetch_scheme(result["scheme_code"])
            if not payload:
                continue
            meta = payload.get("meta") or {}
            meta_name = str(meta.get("scheme_name") or result.get("scheme_name") or "")
            fetched.append((result, payload, meta_name))

        matched = None
        if isin:
            for result, payload, _meta_name in fetched:
                meta = payload.get("meta") or {}
                isins = {
                    str(meta.get("isin_growth") or "").upper(),
                    str(meta.get("isin_div_reinvestment") or "").upper(),
                }
                isins.discard("")
                if isin in isins:
                    matched = _apply_mfapi_meta(draft, result, payload, isin)
                    break
        if matched is None:
            matched = _match_candidate_by_nav(draft, fetched)
        if matched is None:
            warnings.append(
                f"Could not confidently match '{name}' to an MFAPI scheme; leave the scheme code blank or search manually."
            )
            enriched.append(draft)
        else:
            enriched.append(matched)
    return enriched, warnings


def annotate_drafts(conn, user_id: str, drafts: list[dict]) -> list[dict]:
    existing = {row["dedupe_key"] for row in conn.execute(
        "SELECT dedupe_key FROM mutual_funds WHERE user_id=?", (user_id,)
    ).fetchall()}
    seen: set[str] = set()
    output = []
    for draft in drafts:
        normalised = _normalise_fund(draft)
        key = normalised["dedupe_key"]
        status = "new"
        if key in existing:
            status = "duplicate_existing"
        elif key in seen:
            status = "duplicate_in_file"
        seen.add(key)
        item = _row_to_draft(draft)
        item["status"] = status
        output.append(item)
    return output


def commit_import(conn, user_id: str, drafts: list[dict]) -> dict:
    created = updated = skipped = 0
    for draft in drafts:
        if not str(draft.get("scheme_name") or "").strip():
            skipped += 1
            continue
        try:
            _, was_created = save_fund(conn, user_id, draft)
            if was_created:
                created += 1
            else:
                updated += 1
        except Exception:
            skipped += 1
    return {"created": created, "updated": updated, "skipped": skipped, "total": len(drafts)}


# --- Analysis ---------------------------------------------------------------

def _fund_risk_level(category: str | None) -> str:
    return CATEGORY_RISK.get(category or "Other", "Moderate")


def _suitability(category: str | None, risk_category: str | None) -> str:
    if not risk_category or risk_category == "Incomplete":
        return "Complete your risk profile to assess suitability."
    fund_risk = _fund_risk_level(category)
    if risk_category == "Conservative":
        if fund_risk in {"High", "Very High", "Moderate to High"}:
            return "Not aligned: high-volatility fund for a Conservative profile."
        return "Aligned: lower-volatility fund fits a Conservative profile."
    if risk_category == "Moderate":
        if fund_risk in {"Very High", "High"}:
            return "Limited fit: suitable only as a small satellite allocation."
        return "Aligned: fits a Moderate allocation."
    if risk_category == "Aggressive":
        if fund_risk == "Low":
            return "Low risk for an Aggressive mandate; may be used for stability or goals."
        return "Aligned: growth-oriented fund fits an Aggressive mandate."
    return "Review suitability against your profile."


def _cashflows(fund: dict, current_value: float | None) -> list[tuple[date, float]]:
    """Single-purchase cashflow used for an annualised return approximation.

    Exact money-weighted XIRR for a SIP requires every contribution date and
    amount. Without a transaction statement, using the invested amount at the
    purchase/start date is transparent and avoids double-counting the SIP.
    """
    start = parse_date(fund.get("purchase_date"))
    if not start or current_value is None:
        return []
    invested = _num(fund.get("invested_amount"))
    if invested is None:
        units, avg = _num(fund.get("units")), _num(fund.get("avg_nav"))
        invested = units * avg if units is not None and avg is not None else None
    if invested is None or invested <= 0:
        return []
    return [(start, -invested), (date.today(), current_value)]


def analyze_fund(fund: dict, risk_category: str | None, overlaps: list[str] | None = None) -> dict:
    overlaps = overlaps or []
    scheme_code = fund.get("scheme_code")
    nav_metrics = None
    mfapi_payload = None
    if scheme_code:
        mfapi_payload = fetch_scheme(scheme_code)
        if mfapi_payload:
            nav_metrics = compute_nav_metrics(mfapi_payload)
    meta = (mfapi_payload or {}).get("meta") or {}
    scheme_name = fund.get("scheme_name") or meta.get("scheme_name") or "Unknown scheme"
    category = fund.get("category") or infer_category(scheme_name, meta.get("scheme_category"))
    plan_type = fund.get("plan_type") or infer_plan(scheme_name)
    option_type = fund.get("option_type") or infer_option(scheme_name)
    amc = fund.get("amc") or meta.get("fund_house")

    units = _num(fund.get("units"))
    avg_nav = _num(fund.get("avg_nav"))
    current_nav = (nav_metrics or {}).get("latest_nav") or _num(fund.get("current_nav"))
    invested = _num(fund.get("invested_amount"))
    if invested is None and units is not None and avg_nav is not None:
        invested = round(units * avg_nav, 2)
    current_value = _num(fund.get("current_value"))
    if units is not None and current_nav is not None:
        current_value = round(units * current_nav, 2)
    pnl = round(current_value - invested, 2) if current_value is not None and invested is not None else None
    absolute_return = (
        round((current_value / invested - 1) * 100, 2)
        if current_value is not None and invested not in (None, 0) else None
    )
    flows = _cashflows({**fund, "purchase_date": fund.get("purchase_date")}, current_value)
    computed_xirr = xirr(flows) if flows else None
    reported_xirr = _num(fund.get("reported_xirr"))
    fund_xirr = computed_xirr if computed_xirr is not None else reported_xirr
    if computed_xirr is not None:
        xirr_basis = "Single invested amount at purchase/start date; exact SIP XIRR needs a transaction statement."
    elif reported_xirr is not None:
        xirr_basis = "XIRR reported by the broker/platform statement; verify with the transaction history."
    else:
        xirr_basis = "Unavailable: no purchase date or reported XIRR."

    returns = (nav_metrics or {}).get("returns") or {}
    returns_1y = returns.get("1y") or _num(fund.get("returns_1y"))
    returns_3y = returns.get("3y") or _num(fund.get("returns_3y"))
    returns_5y = returns.get("5y") or _num(fund.get("returns_5y"))
    returns_10y = returns.get("10y") or _num(fund.get("returns_10y"))
    expense = _num(fund.get("expense_ratio"))
    expense_limit = settings.mf_expense_direct_max_pct if plan_type == "Direct" else settings.mf_expense_regular_max_pct
    expense_flag = expense is not None and expense > expense_limit
    fund_risk = _fund_risk_level(category)
    suit = _suitability(category, risk_category)
    is_equity = category in EQUITY_CATEGORIES

    issues: list[str] = []
    positives: list[str] = []
    if returns_3y is not None:
        threshold = 8.0 if is_equity else 5.0
        if returns_3y < threshold:
            issues.append(f"3-year return {returns_3y:.1f}% is below the {threshold:.0f}% absolute screen.")
        elif returns_3y >= (12.0 if is_equity else 7.0):
            positives.append(f"3-year return {returns_3y:.1f}% is above the absolute screen.")
    if expense_flag:
        issues.append(
            f"Expense ratio {expense:.2f}% exceeds the {expense_limit:.1f}% {plan_type or 'plan'} threshold."
        )
    if (nav_metrics or {}).get("sharpe") is not None:
        sharpe = nav_metrics["sharpe"]
        if sharpe >= 0.8:
            positives.append(f"Risk-adjusted return is healthy (Sharpe {sharpe:.2f}).")
        elif sharpe < 0.2:
            issues.append(f"Risk-adjusted return is weak (Sharpe {sharpe:.2f}).")
    if suit.startswith("Not aligned") or suit.startswith("Limited fit"):
        issues.append(suit)
    if overlaps:
        issues.append("Possible portfolio overlap: " + "; ".join(overlaps))

    data_available = current_nav is not None and invested is not None
    if not current_nav or invested is None:
        action = "Review"
        sip_action = "Pause new SIP until data is verified"
        redemption_action = "Do not redeem without verifying NAV and tax/exit-load impact"
        rationale = ["Unit balance, purchase NAV or current NAV is missing."]
    elif issues:
        action = "Review"
        if expense_flag and plan_type == "Regular":
            action = "Switch/Review"
        if any("Not aligned" in issue or "Limited fit" in issue for issue in issues):
            action = "Reduce exposure"
        sip_action = "Stop future SIP until the issue is reviewed"
        redemption_action = (
            "Do not redeem immediately; check exit load, holding period and capital-gains tax first. "
            "Stopping a SIP and redeeming units are separate decisions."
        )
        rationale = issues + positives
    elif not nav_metrics:
        action = "Review"
        sip_action = "Continue SIP only after confirming the scheme code and benchmark history"
        redemption_action = "Do not redeem based on incomplete performance data"
        rationale = [
            "Scheme code/NAV history is unavailable, so historical returns and risk metrics cannot be analysed. "
            "Statement values and reported XIRR are shown."
        ] + positives
    elif positives and (returns_3y is None or returns_3y >= (12.0 if is_equity else 7.0)):
        action = "Increase SIP"
        sip_action = "Increase SIP gradually if the fund remains aligned with your allocation target"
        redemption_action = "No redemption required"
        rationale = positives or ["Fund is aligned with the profile and has no flagged issue."]
    else:
        action = "Continue"
        sip_action = "Continue existing SIP"
        redemption_action = "No redemption required"
        rationale = positives or ["No rule-based issue was triggered; compare with the benchmark before acting."]

    return {
        "id": fund.get("id"),
        "scheme_code": scheme_code,
        "scheme_name": scheme_name,
        "amc": amc,
        "category": category,
        "plan_type": plan_type,
        "option_type": option_type,
        "folio_masked": fund.get("folio_masked"),
        "broker": fund.get("broker") or "Manual",
        "broker_account_id": fund.get("broker_account_id"),
        "broker_account_label": fund.get("broker_account_label"),
        "statement_date": fund.get("statement_date"),
        "import_id": fund.get("import_id"),
        "source": fund.get("source"),
        "reported_xirr": reported_xirr,
        "isin": fund.get("isin"),
        "units": units,
        "avg_nav": avg_nav,
        "current_nav": current_nav,
        "invested_amount": invested,
        "current_value": current_value,
        "unrealized_pnl": pnl,
        "absolute_return_pct": absolute_return,
        "xirr_pct": fund_xirr,
        "sip_amount": _num(fund.get("sip_amount")),
        "sip_frequency": fund.get("sip_frequency"),
        "expense_ratio": expense,
        "expense_flag": expense_flag,
        "exit_load_pct": _num(fund.get("exit_load_pct")),
        "benchmark": fund.get("benchmark"),
        "fund_manager": fund.get("fund_manager"),
        "fund_risk_level": fund_risk,
        "suitability": suit,
        "returns": {
            "1y": returns_1y, "3y": returns_3y, "5y": returns_5y, "10y": returns_10y,
        },
        "risk_metrics": {
            "volatility_pct": (nav_metrics or {}).get("volatility_pct"),
            "sharpe": (nav_metrics or {}).get("sharpe"),
            "sortino": (nav_metrics or {}).get("sortino"),
            "max_drawdown_pct": (nav_metrics or {}).get("max_drawdown_pct"),
            "rolling_3y_avg": (nav_metrics or {}).get("rolling_3y_avg"),
            "rolling_3y_min": (nav_metrics or {}).get("rolling_3y_min"),
            "annualized_return_pct": (nav_metrics or {}).get("annualized_return_pct"),
            "history_years": (nav_metrics or {}).get("history_years"),
            "latest_nav_date": (nav_metrics or {}).get("latest_nav_date"),
        },
        "benchmark_return_3y": None,
        "category_avg_3y": None,
        "benchmark_note": "Benchmark and category-peer averages require a licensed dataset and are not estimated.",
        "overlaps": overlaps,
        "data_available": data_available,
        "nav_history_available": nav_metrics is not None,
        "xirr_basis": xirr_basis,
        "nav_source": "MFAPI/AMFI NAV history" if nav_metrics else ("User-entered NAV" if current_nav else "Unavailable"),
        "action": action,
        "sip_action": sip_action,
        "redemption_action": redemption_action,
        "rationale": list(dict.fromkeys(rationale))[:6],
        "tax_note": "Redemption may attract capital-gains tax and exit load; verify with a tax adviser before switching or redeeming.",
    }


def _normalised_scheme_name(name: str | None) -> str:
    text = re.sub(r"\s+", " ", (name or "").lower())
    text = re.sub(r"\b(direct|regular|plan|growth|option|idcw|dividend|fund)\b", " ", text)
    return re.sub(r"[^a-z0-9]", "", text)


def _group_funds_by_scheme(funds: list[dict]) -> list[list[dict]]:
    """Union broker rows that represent the same underlying scheme."""
    parent = list(range(len(funds)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(a: int, b: int) -> None:
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[root_b] = root_a

    seen: dict[tuple[str, str], int] = {}
    for index, fund in enumerate(funds):
        keys = []
        code = str(fund.get("scheme_code") or "").strip()
        isin = str(fund.get("isin") or "").strip().upper()
        name_key = _normalised_scheme_name(fund.get("scheme_name"))
        if code:
            keys.append(("code", code))
        if isin:
            keys.append(("isin", isin))
        if name_key:
            keys.append(("name", name_key))
        for key in keys:
            if key in seen:
                union(index, seen[key])
            else:
                seen[key] = index
    groups: dict[int, list[dict]] = {}
    for index, fund in enumerate(funds):
        groups.setdefault(find(index), []).append(fund)
    return list(groups.values())


def _consolidated_raw_fund(group_funds: list[dict], group_id: str) -> dict:
    primary = max(group_funds, key=lambda f: _num(f.get("current_value")) or 0)
    units = sum(_num(f.get("units")) or 0 for f in group_funds)
    invested = sum(_num(f.get("invested_amount")) or 0 for f in group_funds)
    current = sum(_num(f.get("current_value")) or 0 for f in group_funds)
    sip = sum(_num(f.get("sip_amount")) or 0 for f in group_funds)
    dates = [parse_date(f.get("purchase_date")) for f in group_funds]
    dates = [d for d in dates if d is not None]
    brokers = sorted({str(f.get("broker") or "Manual") for f in group_funds})
    expense_values = [_num(f.get("expense_ratio")) for f in group_funds if _num(f.get("expense_ratio")) is not None]
    return {
        **primary,
        "id": group_id,
        "units": units,
        "avg_nav": round(invested / units, 4) if units else primary.get("avg_nav"),
        "current_nav": round(current / units, 4) if units else primary.get("current_nav"),
        "invested_amount": round(invested, 2),
        "current_value": round(current, 2),
        "sip_amount": round(sip, 2) if sip else primary.get("sip_amount"),
        "purchase_date": min(dates).isoformat() if dates else primary.get("purchase_date"),
        "expense_ratio": max(expense_values) if expense_values else primary.get("expense_ratio"),
        "broker": brokers[0] if len(brokers) == 1 else "Multiple brokers",
        "broker_account_id": primary.get("broker_account_id") if len(group_funds) == 1 else None,
        "broker_account_label": primary.get("broker_account_label") if len(group_funds) == 1 else None,
        "folio_masked": primary.get("folio_masked") if len(group_funds) == 1 else None,
        "reported_xirr": None,
        "folio_hash": None,
        "dedupe_key": None,
    }


def _overlap_map(funds: list[dict]) -> dict[str, list[str]]:
    flags: dict[str, list[str]] = {fund["id"]: [] for fund in funds}
    for i, first in enumerate(funds):
        for second in funds[i + 1:]:
            first_key = re.sub(r"\s+", " ", (first.get("scheme_name") or "").lower())
            second_key = re.sub(r"\s+", " ", (second.get("scheme_name") or "").lower())
            # Same fund in direct/regular or growth/IDCW is a duplicate exposure.
            normalized_a = re.sub(r"(direct|regular|plan|growth|idcw|dividend|option|-)+", " ", first_key).strip()
            normalized_b = re.sub(r"(direct|regular|plan|growth|idcw|dividend|option|-)+", " ", second_key).strip()
            if normalized_a and normalized_a == normalized_b:
                flags[first["id"]].append(f"duplicate scheme with {second.get('scheme_name')}")
                flags[second["id"]].append(f"duplicate scheme with {first.get('scheme_name')}")
                continue
            holdings_a = set(str(x).lower() for x in (first.get("holdings") or []))
            holdings_b = set(str(x).lower() for x in (second.get("holdings") or []))
            if holdings_a and holdings_b:
                overlap = len(holdings_a & holdings_b) / len(holdings_a | holdings_b)
                if overlap >= 0.3:
                    flags[first["id"]].append(f"~{overlap * 100:.0f}% holdings overlap with {second.get('scheme_name')}")
                    flags[second["id"]].append(f"~{overlap * 100:.0f}% holdings overlap with {first.get('scheme_name')}")
            elif (
                first.get("amc") and first.get("amc") == second.get("amc")
                and first.get("category") and first.get("category") == second.get("category")
            ):
                flags[first["id"]].append(f"same AMC/category as {second.get('scheme_name')} (potential overlap; holdings not provided)")
                flags[second["id"]].append(f"same AMC/category as {first.get('scheme_name')} (potential overlap; holdings not provided)")
    return flags


def portfolio_summary(conn, user_id: str, risk_category: str | None) -> dict:
    funds = list_funds(conn, user_id)
    overlaps = _overlap_map(funds)
    analysed = [analyze_fund(fund, risk_category, overlaps.get(fund["id"], [])) for fund in funds]
    invested = sum(item["invested_amount"] or 0 for item in analysed)
    current = sum(item["current_value"] or 0 for item in analysed)
    combined_flows: list[tuple[date, float]] = []
    for fund, item in zip(funds, analysed):
        combined_flows.extend(_cashflows(fund, item["current_value"]))
    cashflow_xirr = xirr(combined_flows) if combined_flows else None
    xirr_weighted = [
        (item["xirr_pct"], item["current_value"] or 0)
        for item in analysed
        if item.get("xirr_pct") is not None and (item.get("current_value") or 0) > 0
    ]
    weighted_xirr = (
        round(sum(rate * weight for rate, weight in xirr_weighted) / sum(weight for _, weight in xirr_weighted), 2)
        if xirr_weighted else None
    )
    portfolio_xirr = weighted_xirr if weighted_xirr is not None else cashflow_xirr
    pnl = round(current - invested, 2) if current or invested else 0.0
    absolute = round((current / invested - 1) * 100, 2) if invested else None

    def allocation(key: str) -> list[dict]:
        buckets: dict[str, float] = {}
        for item in analysed:
            label = item.get(key) or "Unknown"
            buckets[label] = buckets.get(label, 0) + (item.get("current_value") or 0)
        total = sum(buckets.values()) or 1
        return [
            {"name": name, "value": round(value, 2), "weight_pct": round(value / total * 100, 2)}
            for name, value in sorted(buckets.items(), key=lambda pair: pair[1], reverse=True)
        ]

    equity_value = sum(
        item["current_value"] or 0 for item in analysed if item.get("category") in EQUITY_CATEGORIES
    )
    debt_value = sum(
        item["current_value"] or 0 for item in analysed if item.get("category") in DEBT_CATEGORIES
    )
    hybrid_value = sum(
        item["current_value"] or 0 for item in analysed if item.get("category") == "Hybrid"
    )
    other_value = sum(
        item["current_value"] or 0 for item in analysed
        if item.get("category") not in EQUITY_CATEGORIES | DEBT_CATEGORIES | {"Hybrid"}
    )
    total_value = current or 1
    analysed_by_id = {item.get("id"): item for item in analysed}
    raw_groups = _group_funds_by_scheme(funds)
    group_entries: list[dict] = []
    for group_index, group_funds in enumerate(raw_groups):
        primary = max(group_funds, key=lambda f: _num(f.get("current_value")) or 0)
        group_id = (
            primary.get("id")
            if len(group_funds) == 1
            else f"scheme:{primary.get('scheme_code') or primary.get('isin') or group_index}:{primary.get('id')}"
        )
        scheme_key = (
            f"code:{primary.get('scheme_code')}" if primary.get("scheme_code") else
            f"isin:{str(primary.get('isin') or '').upper()}" if primary.get("isin") else
            f"name:{_normalised_scheme_name(primary.get('scheme_name')) or primary.get('id')}"
        )
        group_entries.append({
            "key": scheme_key,
            "group_id": group_id,
            "funds": group_funds,
            "unique_raw": _consolidated_raw_fund(group_funds, group_id),
        })

    unique_raw_list = [entry["unique_raw"] for entry in group_entries]
    unique_overlaps = _overlap_map(unique_raw_list)
    consolidated_funds: list[dict] = []
    consolidated: list[dict] = []
    for entry in group_entries:
        group_funds = entry["funds"]
        unique_raw = entry["unique_raw"]
        item = analyze_fund(unique_raw, risk_category, unique_overlaps.get(unique_raw["id"], []))
        raw_items = [analysed_by_id[f["id"]] for f in group_funds if f.get("id") in analysed_by_id]
        broker_rows = [
            {
                "fund_id": raw.get("id"),
                "scheme_name": raw.get("scheme_name"),
                "broker": raw.get("broker") or "Manual",
                "broker_account_label": raw.get("broker_account_label"),
                "folio_masked": raw.get("folio_masked"),
                "plan_type": raw.get("plan_type"),
                "option_type": raw.get("option_type"),
                "units": raw.get("units"),
                "avg_nav": raw.get("avg_nav"),
                "current_nav": raw.get("current_nav"),
                "invested_amount": raw.get("invested_amount"),
                "current_value": raw.get("current_value"),
                "xirr_pct": raw.get("xirr_pct"),
                "statement_date": raw.get("statement_date"),
            }
            for raw in raw_items
        ]
        brokers = sorted({row["broker"] for row in broker_rows if row["broker"]})
        if len(group_funds) > 1:
            xirr_items = [
                (raw.get("xirr_pct"), raw.get("current_value") or 0)
                for raw in raw_items
                if raw.get("xirr_pct") is not None and (raw.get("current_value") or 0) > 0
            ]
            if xirr_items:
                item["xirr_pct"] = round(
                    sum(rate * weight for rate, weight in xirr_items) / sum(weight for _, weight in xirr_items), 2
                )
                item["xirr_basis"] = "Value-weighted average of XIRR across broker/platform rows."
            item["expense_flag"] = any(raw.get("expense_flag") for raw in raw_items)
            item["broker"] = brokers[0] if len(brokers) == 1 else "Multiple brokers"
            item["broker_account_label"] = None
            item["folio_masked"] = None
            item["statement_date"] = None
        item.update({
            "scheme_key": entry["key"],
            "fund_ids": [f["id"] for f in group_funds],
            "broker_rows": broker_rows,
            "broker_count": len(brokers),
            "scheme_codes": sorted({str(f.get("scheme_code")) for f in group_funds if f.get("scheme_code")}),
        })
        consolidated_funds.append(item)

        units = sum(raw.get("units") or 0 for raw in raw_items)
        invested_group = sum(raw.get("invested_amount") or 0 for raw in raw_items)
        current_group = sum(raw.get("current_value") or 0 for raw in raw_items)
        pnl_group = sum(raw.get("unrealized_pnl") or 0 for raw in raw_items)
        consolidated.append({
            "scheme_key": entry["key"],
            "scheme_label": item.get("scheme_name") or unique_raw.get("scheme_name"),
            "scheme_codes": sorted({str(f.get("scheme_code")) for f in group_funds if f.get("scheme_code")}),
            "categories": sorted({raw.get("category") for raw in raw_items if raw.get("category")}),
            "plans": sorted({raw.get("plan_type") for raw in raw_items if raw.get("plan_type")}),
            "units": round(units, 4),
            "invested_amount": round(invested_group, 2),
            "current_value": round(current_group, 2),
            "unrealized_pnl": round(pnl_group, 2),
            "weighted_avg_nav": round(invested_group / units, 4) if units else None,
            "xirr_pct": item.get("xirr_pct"),
            "broker_count": len(brokers),
            "holding_count": len(broker_rows),
            "brokers": broker_rows,
        })
    consolidated.sort(key=lambda item: item["current_value"], reverse=True)

    recommendations = [
        {
            "id": item["id"], "scheme_name": item["scheme_name"], "action": item["action"],
            "sip_action": item["sip_action"], "redemption_action": item["redemption_action"],
            "rationale": item["rationale"],
            "priority": "High" if item["action"] in {"Review", "Reduce exposure", "Switch/Review"} else "Medium",
        }
        for item in consolidated_funds if item["action"] != "Continue"
    ]

    return {
        "as_of": _now(),
        "funds": analysed,
        "consolidated_funds": consolidated_funds,
        "unique_count": len(consolidated_funds),
        "count": len(analysed),
        "summary": {
            "total_invested": round(invested, 2),
            "current_value": round(current, 2),
            "unrealized_pnl": pnl,
            "absolute_return_pct": absolute,
            "xirr_pct": portfolio_xirr,
            "xirr_basis": (
                "Value-weighted average of per-fund XIRRs (computed from purchase date or reported by the statement). "
                "Exact portfolio money-weighted XIRR needs transaction cashflows."
            ),
            "sip_monthly": round(sum(item.get("sip_amount") or 0 for item in analysed), 2),
            "high_expense_count": sum(1 for item in analysed if item.get("expense_flag")),
            "overlap_count": sum(1 for item in consolidated_funds if item.get("overlaps")),
            "data_unavailable_count": sum(1 for item in analysed if not item.get("data_available")),
            "nav_history_unavailable_count": sum(1 for item in analysed if not item.get("nav_history_available")),
            "broker_count": len({item.get("broker") or "Manual" for item in analysed}),
        },
        "allocation": {
            "by_category": allocation("category"),
            "by_amc": allocation("amc"),
            "by_plan": allocation("plan_type"),
            "by_broker": allocation("broker"),
            "by_platform": allocation("broker_account_label"),
            "equity_pct": round(equity_value / total_value * 100, 2),
            "debt_pct": round(debt_value / total_value * 100, 2),
            "hybrid_pct": round(hybrid_value / total_value * 100, 2),
            "other_pct": round(other_value / total_value * 100, 2),
        },
        "consolidated_by_scheme": consolidated,
        "recommendations": recommendations,
        "risk_profile": risk_category,
        "notes": [
            "XIRR uses computed cashflows or the XIRR reported by the broker statement; the portfolio figure is value-weighted across funds.",
            "Broker/platform and folio records are kept separate; the scheme-wise summary is a reporting view only.",
            "Benchmark and category-peer comparisons require a licensed dataset and are left unavailable.",
            "Stopping a SIP is different from redeeming existing units; exit load and tax apply to redemptions.",
        ],
        "disclaimer": "Educational research, not personalised investment advice. Verify NAV, expense ratio and tax treatment with the AMFI/AMC and a tax adviser.",
    }


def refresh_navs(conn, user_id: str) -> dict:
    funds = list_funds(conn, user_id)
    updated = 0
    failed = 0
    for fund in funds:
        code = fund.get("scheme_code")
        if not code:
            failed += 1
            continue
        payload = fetch_scheme(code, force=True)
        metrics = compute_nav_metrics(payload) if payload else None
        if not metrics or metrics.get("latest_nav") is None:
            failed += 1
            continue
        current_nav = metrics["latest_nav"]
        units = fund.get("units")
        current_value = round(units * current_nav, 2) if units is not None else fund.get("current_value")
        conn.execute(
            "UPDATE mutual_funds SET current_nav=?, current_value=?, updated_at=? WHERE id=? AND user_id=?",
            (current_nav, current_value, _now(), fund["id"], user_id),
        )
        updated += 1
    conn.commit()
    return {"updated": updated, "failed": failed, "total": len(funds)}
