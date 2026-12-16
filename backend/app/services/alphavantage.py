"""Optional Alpha Vantage adapter for Indian (BSE) equities.

Alpha Vantage is a licensed data aggregator that supports BSE tickers with a
``.BSE`` suffix (for example ``RELIANCE.BSE``). NSE coverage on the free tier is
unreliable, so this adapter queries BSE and labels the result accordingly.

The free tier has a low daily quota. Calls are throttled and a small usage
ledger is persisted so the application degrades honestly instead of exhausting
the quota or inventing values.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import date, datetime, timezone

import httpx

from ..config import settings
from .symbols import normalise_symbol


class AlphaVantageError(Exception):
    def __init__(self, message: str, kind: str = "provider") -> None:
        super().__init__(message)
        self.kind = kind


_LOCK = threading.Lock()
_LAST_CALL = 0.0
_USAGE_PATH = settings.cache_root / "alphavantage_usage.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def enabled() -> bool:
    return bool(settings.alpha_vantage_api_key)


def alpha_symbol(symbol: str, exchange: str = "NSE") -> str:
    suffix = (settings.alpha_vantage_exchange_suffix or "BSE").upper()
    return f"{normalise_symbol(symbol)}.{suffix}"


def _f(value) -> float | None:
    try:
        if value in (None, "", "None", "-"):
            return None
        return float(str(value).replace(",", "").replace("%", ""))
    except (TypeError, ValueError):
        return None


def _pct(value) -> float | None:
    number = _f(value)
    return round(number * 100, 2) if number is not None else None


def _crore(value) -> float | None:
    number = _f(value)
    return round(number / 10_000_000, 2) if number is not None else None


def _read_usage() -> dict:
    try:
        return json.loads(_USAGE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_usage(usage: dict) -> None:
    try:
        _USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _USAGE_PATH.write_text(json.dumps(usage, indent=2), encoding="utf-8")
    except OSError:
        pass


def _reserve_call() -> None:
    global _LAST_CALL
    with _LOCK:
        today = date.today().isoformat()
        usage = _read_usage()
        if usage.get("date") != today:
            usage = {"date": today, "count": 0}
        if usage.get("count", 0) >= max(1, settings.alpha_vantage_daily_limit):
            raise AlphaVantageError(
                "Alpha Vantage daily request limit reached; cached data will be used until the next day.",
                kind="quota",
            )
        wait = settings.alpha_vantage_min_interval_seconds - (time.time() - _LAST_CALL)
        if wait > 0:
            time.sleep(wait)
        usage["count"] = int(usage.get("count", 0)) + 1
        _write_usage(usage)
        _LAST_CALL = time.time()


def _request(function: str, **params) -> dict:
    if not enabled():
        raise AlphaVantageError("ALPHA_VANTAGE_API_KEY is not configured", kind="config")
    _reserve_call()
    query = {"function": function, "apikey": settings.alpha_vantage_api_key, **params}
    try:
        response = httpx.get(settings.alpha_vantage_base_url, params=query, timeout=30)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:  # network/HTTP/JSON
        raise AlphaVantageError(f"Alpha Vantage request failed: {str(exc)[:180]}") from exc
    if "Error Message" in data:
        raise AlphaVantageError(str(data["Error Message"])[:240], kind="bad_request")
    if "Note" in data:
        raise AlphaVantageError(str(data["Note"])[:240], kind="quota")
    if "Information" in data:
        raise AlphaVantageError(str(data["Information"])[:240], kind="quota")
    return data


def parse_global_quote(data: dict, symbol: str) -> dict | None:
    raw = data.get("Global Quote") or {}
    price = _f(raw.get("05. price"))
    if price is None:
        return None
    prev_close = _f(raw.get("08. previous close"))
    change = _f(raw.get("09. change"))
    change_pct = _f(raw.get("10. change percent"))
    return {
        "symbol": normalise_symbol(symbol),
        "exchange": normalise_symbol(settings.alpha_vantage_exchange_suffix),
        "yahoo_symbol": None,
        "price": round(price, 2),
        "prev_close": round(prev_close, 2) if prev_close is not None else None,
        "change": round(change, 2) if change is not None else None,
        "change_pct": round(change_pct, 2) if change_pct is not None else None,
        "volume": int(_f(raw.get("06. volume")) or 0),
        "currency": "INR",
        "as_of": raw.get("07. latest trading day"),
        "fetched_at": _now(),
        "source": "Alpha Vantage (BSE; end-of-day/delayed)",
        "data_type": "delayed",
        "is_live": False,
        "is_stale": False,
        "is_simulated": False,
        "status": "ok",
        "symbol_status": "ok",
        "note": "BSE end-of-day or delayed quote from Alpha Vantage. Verify against the exchange before trading.",
    }


def parse_time_series(data: dict, symbol: str, period: str) -> dict:
    series = data.get("Time Series (Daily)") or {}
    points = []
    for day, row in series.items():
        close = _f(row.get("4. close"))
        if close is None:
            continue
        points.append(
            {
                "date": day,
                "close": round(close, 2),
                "volume": int(_f(row.get("5. volume")) or 0),
            }
        )
    points.sort(key=lambda item: item["date"])
    return {
        "symbol": normalise_symbol(symbol),
        "period": period,
        "points": points,
        "source": "Alpha Vantage (BSE daily, adjusted=False)",
        "data_type": "historical",
        "is_simulated": False,
        "fetched_at": _now(),
        "note": "Historical BSE prices; not a current quote.",
    }


def parse_overview(data: dict, symbol: str) -> dict | None:
    if not data or not data.get("Symbol"):
        return None
    revenue = _f(data.get("RevenueTTM"))
    ebitda = _f(data.get("EBITDA"))
    profit_margin = _f(data.get("ProfitMargin"))
    net_income = (
        revenue * profit_margin
        if revenue is not None and profit_margin is not None
        else None
    )
    values = {
        "revenue": _crore(revenue),
        "revenue_growth": _pct(data.get("QuarterlyRevenueGrowthYOY")),
        "ebitda": _crore(ebitda),
        "ebitda_margin": (
            round(ebitda / revenue * 100, 2)
            if ebitda is not None and revenue not in (None, 0)
            else None
        ),
        "operating_profit": None,
        "operating_margin": _pct(data.get("OperatingMarginTTM")),
        "net_profit": _crore(net_income),
        "net_margin": _pct(profit_margin),
        "roe": _pct(data.get("ReturnOnEquityTTM")),
        "roce": None,
        "roi": None,
        "eps": _f(data.get("EPS")) or _f(data.get("DilutedEpsTTM")),
        "pe": _f(data.get("TrailingPE")) or _f(data.get("PERatio")),
        "pb": _f(data.get("PriceToBookRatio")),
        "debt_to_equity": None,
        "interest_coverage": None,
        "cfo": None,
        "fcf": None,
        "dividend_yield": _pct(data.get("DividendYield")),
        "current_ratio": None,
        "beta": _f(data.get("Beta")),
        "week52_high": _f(data.get("52WeekHigh")),
        "week52_low": _f(data.get("52WeekLow")),
    }
    return {
        "symbol": normalise_symbol(symbol),
        "exchange": normalise_symbol(settings.alpha_vantage_exchange_suffix),
        "company_name": data.get("Name") or normalise_symbol(symbol),
        "sector": data.get("Sector") or "Unclassified",
        "industry": data.get("Industry"),
        "currency": "INR",
        "period": "TTM (Alpha Vantage overview)",
        "source": "Alpha Vantage company overview (BSE; verify with the original filing)",
        "data_type": "provider_aggregated",
        "fetched_at": _now(),
        "market_cap": _f(data.get("MarketCapitalization")),
        "market_cap_crore": _crore(data.get("MarketCapitalization")),
        "shares_outstanding": _f(data.get("SharesOutstanding")),
        "promoter_holding_pct": None,
        "institutional_holding_pct": None,
        "cagr": {},
        "margin_trend": None,
        "values": values,
        "trends": [],
        "notes": [
            "Alpha Vantage OVERVIEW supplies valuation and profitability ratios but not debt, "
            "interest coverage, cash-flow or bank-specific metrics. Those remain null rather than estimated.",
            "Promoter/FII/DII holding and multi-year CAGR are not included in OVERVIEW; use filings.",
            "Confirm every figure with the company's audited filing before acting.",
        ],
    }


def quote(symbol: str, exchange: str = "NSE") -> dict:
    data = _request("GLOBAL_QUOTE", symbol=alpha_symbol(symbol, exchange))
    parsed = parse_global_quote(data, symbol)
    if parsed is None:
        raise AlphaVantageError("Alpha Vantage returned no quote for this symbol", kind="unavailable")
    return parsed


def history(symbol: str, period: str = "1y") -> dict:
    data = _request("TIME_SERIES_DAILY", symbol=alpha_symbol(symbol), outputsize="full")
    return parse_time_series(data, symbol, period)


def fundamentals(symbol: str, exchange: str = "NSE") -> dict:
    data = _request("OVERVIEW", symbol=alpha_symbol(symbol, exchange))
    parsed = parse_overview(data, symbol)
    if parsed is None:
        raise AlphaVantageError("Alpha Vantage returned no company overview", kind="unavailable")
    return parsed
