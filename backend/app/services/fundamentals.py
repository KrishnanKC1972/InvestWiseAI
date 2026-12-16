from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings
from . import alphavantage
from .demo_data import COMPANY_NAMES, DEMO_FUNDAMENTALS, DEMO_SOURCE, SECTORS
from .market_data import get_quote, get_sector, iso, yahoo_symbol
from .symbols import resolve_symbol

try:
    import yfinance as yf
except Exception:  # pragma: no cover
    yf = None

_LOCK = threading.Lock()
_MEMORY: dict[str, dict] = {}
CACHE_VERSION = "v2"


def _disk_path(symbol: str, exchange: str, provider: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "-_&" else "_" for ch in symbol.upper())
    return (
        settings.cache_root / "fundamentals"
        / f"{safe}_{exchange}_{provider}_{CACHE_VERSION}.json"
    )


def _disk_read(path: Path) -> tuple[dict, float] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    stamp = data.get("_cached_at") or data.get("fetched_at")
    try:
        cached_at = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    if cached_at.tzinfo is None:
        cached_at = cached_at.replace(tzinfo=timezone.utc)
    return data, (datetime.now(timezone.utc) - cached_at).total_seconds()


def _disk_write(path: Path, payload: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, default=str), encoding="utf-8")
    except OSError:
        pass

METRIC_LABELS = {
    "revenue": "Revenue",
    "revenue_growth": "Revenue growth",
    "ebitda": "EBITDA",
    "ebitda_margin": "EBITDA margin",
    "operating_profit": "Operating profit",
    "operating_margin": "Operating margin",
    "net_profit": "Net profit",
    "net_margin": "Net margin",
    "roe": "Return on equity (ROE)",
    "roce": "Return on capital employed (ROCE)",
    "roi": "Return on investment (ROI)",
    "eps": "Earnings per share (EPS)",
    "pe": "Price / earnings (P/E)",
    "pb": "Price / book (P/B)",
    "debt_to_equity": "Debt / equity",
    "interest_coverage": "Interest coverage",
    "cfo": "Cash flow from operations",
    "fcf": "Free cash flow",
    "dividend_yield": "Dividend yield",
    "current_ratio": "Current ratio",
    "beta": "Beta (5Y, provider estimate)",
    "week52_high": "52-week high",
    "week52_low": "52-week low",
}

UNIT_BY_METRIC = {
    "revenue": "INR crore", "ebitda": "INR crore", "operating_profit": "INR crore",
    "net_profit": "INR crore", "cfo": "INR crore", "fcf": "INR crore",
    "revenue_growth": "%", "ebitda_margin": "%", "operating_margin": "%",
    "net_margin": "%", "roe": "%", "roce": "%", "roi": "%", "dividend_yield": "%",
    "eps": "INR/share", "pe": "x", "pb": "x", "debt_to_equity": "x",
    "interest_coverage": "x", "current_ratio": "x", "beta": "x",
    "week52_high": "INR", "week52_low": "INR",
}

# Explicit definitions for metrics with more than one accepted interpretation.
METRIC_DEFINITIONS = {
    "roi": (
        "ROI is defined here as net profit divided by invested capital "
        "(total debt + shareholders' equity). Other providers may define ROI differently, "
        "so compare only like-for-like definitions."
    ),
    "roce": "ROCE is EBIT divided by capital employed (total assets - current liabilities).",
    "roe": (
        "ROE is net profit divided by average shareholders' equity when a prior-period "
        "equity value is available; otherwise period-end equity is used."
    ),
}


def _f(value) -> float | None:
    try:
        if value is None:
            return None
        result = float(value)
        if math.isnan(result) or math.isinf(result):
            return None
        return result
    except (TypeError, ValueError):
        return None


def _pct(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return round(numerator / denominator * 100, 2)


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return round(numerator / denominator, 2)


def _crore(value: float | None) -> float | None:
    if value is None:
        return None
    return round(value / 10_000_000, 2)


def compute_ratios(raw: dict[str, Any]) -> dict[str, float | None]:
    """Deterministic ratio calculations from supplied raw values.

    Missing or incompatible inputs always produce ``None`` instead of a guess.
    """
    revenue = _f(raw.get("revenue"))
    prev_revenue = _f(raw.get("prev_revenue"))
    ebitda = _f(raw.get("ebitda"))
    ebit = _f(raw.get("ebit"))
    interest = _f(raw.get("interest_expense"))
    net_income = _f(raw.get("net_income"))
    equity = _f(raw.get("equity"))
    prev_equity = _f(raw.get("prev_equity"))
    total_assets = _f(raw.get("total_assets"))
    current_liabilities = _f(raw.get("current_liabilities"))
    current_assets = _f(raw.get("current_assets"))
    total_debt = _f(raw.get("total_debt"))
    cfo = _f(raw.get("cfo"))
    capex = _f(raw.get("capex"))
    shares = _f(raw.get("shares"))

    roce_capital = None
    if total_assets is not None and current_liabilities is not None:
        roce_capital = total_assets - current_liabilities
    invested_capital = (
        total_debt + equity
        if total_debt is not None and equity is not None
        else None
    )
    average_equity = (
        (equity + prev_equity) / 2
        if equity is not None and prev_equity is not None
        else equity
    )

    return {
        "revenue_growth": (
            round((revenue / prev_revenue - 1) * 100, 2)
            if revenue is not None and prev_revenue not in (None, 0)
            else None
        ),
        "ebitda_margin": _pct(ebitda, revenue),
        "operating_margin": _pct(ebit, revenue),
        "net_margin": _pct(net_income, revenue),
        "roe": _pct(net_income, average_equity),
        "roce": _pct(ebit, roce_capital),
        # ROI is explicitly net profit / (total debt + equity); never estimated.
        "roi": _pct(net_income, invested_capital),
        "debt_to_equity": _ratio(total_debt, equity),
        "interest_coverage": _ratio(ebit, abs(interest)) if interest not in (None, 0) else None,
        "current_ratio": _ratio(current_assets, current_liabilities),
        "fcf": _crore(cfo - capex) if cfo is not None and capex is not None else None,
        "eps": round(net_income / shares, 2) if net_income is not None and shares not in (None, 0) else None,
    }


def _statement_value(statement, names: list[str], column) -> float | None:
    if statement is None or getattr(statement, "empty", True):
        return None
    for name in names:
        if name in statement.index:
            try:
                value = statement.loc[name, column]
            except Exception:
                continue
            if isinstance(value, (list, tuple)):
                continue
            number = _f(value)
            if number is not None:
                return number
    return None


def _fy_label(column) -> str:
    try:
        stamp = column.to_pydatetime() if hasattr(column, "to_pydatetime") else column
        return f"FY ending {stamp.date().isoformat()}"
    except Exception:
        return "Latest reported period"


def _from_yfinance(symbol: str, exchange: str) -> dict | None:
    if yf is None:
        return None
    ticker = yf.Ticker(yahoo_symbol(symbol, exchange))
    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    market_cap = _f(info.get("marketCap"))
    industry = info.get("industry") or info.get("sector")
    promoter_ratio = _f(info.get("heldPercentInsiders"))
    institutional_ratio = _f(info.get("heldPercentInstitutions"))
    try:
        income = ticker.income_stmt
        balance = ticker.balance_sheet
        cashflow = ticker.cashflow
    except Exception:
        return None
    if income is None or income.empty:
        return None
    columns = list(income.columns)
    if not columns:
        return None
    latest, prev = columns[0], columns[1] if len(columns) > 1 else None

    revenue = _statement_value(income, ["Total Revenue", "Operating Revenue"], latest)
    prev_revenue = _statement_value(income, ["Total Revenue", "Operating Revenue"], prev) if prev is not None else None
    ebitda = _statement_value(income, ["EBITDA", "Normalized EBITDA"], latest)
    ebit = _statement_value(income, ["EBIT", "Operating Income"], latest)
    interest = _statement_value(income, ["Interest Expense"], latest)
    net_income = _statement_value(
        income, ["Net Income", "Net Income Common Stockholders", "Net Income From Continuing Operation Net Minority Interest"], latest
    )
    equity = _statement_value(balance, ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"], latest)
    prev_equity = (
        _statement_value(balance, ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"], prev)
        if prev is not None
        else None
    )
    total_assets = _statement_value(balance, ["Total Assets"], latest)
    current_liabilities = _statement_value(balance, ["Current Liabilities"], latest)
    current_assets = _statement_value(balance, ["Current Assets"], latest)
    total_debt = _statement_value(balance, ["Total Debt"], latest)
    if total_debt is None:
        debt_long = _statement_value(balance, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"], latest)
        debt_short = _statement_value(balance, ["Current Debt", "Current Debt And Capital Lease Obligation"], latest)
        if debt_long is not None or debt_short is not None:
            total_debt = (debt_long or 0) + (debt_short or 0)
    cfo = _statement_value(cashflow, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"], latest)
    capex = _statement_value(cashflow, ["Capital Expenditure", "Capital Expenditure Reported"], latest)
    shares = _statement_value(income, ["Diluted Average Shares", "Basic Average Shares"], latest)
    if shares is not None and shares < 1_000_000:
        shares = None

    if revenue is None:
        return None
    ratios = compute_ratios(
        {
            "revenue": revenue, "prev_revenue": prev_revenue, "ebitda": ebitda,
            "ebit": ebit, "interest_expense": interest, "net_income": net_income,
            "equity": equity, "prev_equity": prev_equity, "total_assets": total_assets,
            "current_liabilities": current_liabilities, "current_assets": current_assets,
            "total_debt": total_debt, "cfo": cfo, "capex": abs(capex) if capex is not None else None,
            "shares": shares,
        }
    )
    quote = get_quote(symbol, exchange)
    price = quote.get("price")
    eps = _f(info.get("trailingEps")) or ratios["eps"]
    pe = _f(info.get("trailingPE"))
    if pe is None and price and eps:
        pe = round(price / eps, 2)
    pb = _f(info.get("priceToBook"))
    if pb is None and price and equity and shares:
        book_value = equity / shares
        pb = round(price / book_value, 2) if book_value else None
    dividend = _f(info.get("dividendYield"))
    if dividend is not None and dividend > 20:
        dividend = None

    values = {
        "revenue": _crore(revenue),
        "revenue_growth": ratios["revenue_growth"] if ratios["revenue_growth"] is not None else (
            round(_f(info.get("revenueGrowth")) * 100, 2) if _f(info.get("revenueGrowth")) is not None else None
        ),
        "ebitda": _crore(ebitda),
        "ebitda_margin": ratios["ebitda_margin"],
        "operating_profit": _crore(ebit),
        "operating_margin": ratios["operating_margin"],
        "net_profit": _crore(net_income),
        "net_margin": ratios["net_margin"],
        "roe": ratios["roe"] if ratios["roe"] is not None else (
            round(_f(info.get("returnOnEquity")) * 100, 2) if _f(info.get("returnOnEquity")) is not None else None
        ),
        "roce": ratios["roce"],
        "roi": ratios["roi"],
        "eps": eps,
        "pe": pe,
        "pb": pb,
        "debt_to_equity": ratios["debt_to_equity"],
        "interest_coverage": ratios["interest_coverage"],
        "cfo": _crore(cfo),
        "fcf": ratios["fcf"],
        "dividend_yield": dividend,
        "current_ratio": ratios["current_ratio"],
        "beta": _f(info.get("beta")),
        "week52_high": _f(info.get("fiftyTwoWeekHigh")),
        "week52_low": _f(info.get("fiftyTwoWeekLow")),
    }

    trends = []
    for column in columns[:4]:
        trend_revenue = _statement_value(income, ["Total Revenue", "Operating Revenue"], column)
        trend_ebitda = _statement_value(income, ["EBITDA", "Normalized EBITDA"], column)
        trend_ebit = _statement_value(income, ["EBIT", "Operating Income"], column)
        trend_net = _statement_value(
            income, ["Net Income", "Net Income Common Stockholders"], column
        )
        trend_equity = _statement_value(
            balance, ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"], column
        )
        trend_debt = _statement_value(balance, ["Total Debt"], column)
        trends.append(
            {
                "period": _fy_label(column),
                "revenue_crore": _crore(trend_revenue),
                "net_profit_crore": _crore(trend_net),
                "ebitda_crore": _crore(trend_ebitda),
                "ebitda_margin_pct": _pct(trend_ebitda, trend_revenue),
                "operating_margin_pct": _pct(trend_ebit, trend_revenue),
                "net_margin_pct": _pct(trend_net, trend_revenue),
                "debt_to_equity": _ratio(trend_debt, trend_equity),
            }
        )
    trends.reverse()

    def _column_at(index: int):
        return columns[index] if len(columns) > index else None

    def _cagr(latest_value, older_value, years: int) -> float | None:
        if latest_value is None or older_value in (None, 0) or years <= 0:
            return None
        if latest_value <= 0 or older_value < 0:
            return None
        return round(((latest_value / older_value) ** (1 / years) - 1) * 100, 2)

    def _metric_at(column, names):
        if column is None:
            return None
        return _statement_value(income, names, column)

    def _eps_at(column):
        if column is None:
            return None
        income_value = _statement_value(
            income, ["Net Income", "Net Income Common Stockholders"], column
        )
        share_value = _statement_value(
            income, ["Diluted Average Shares", "Basic Average Shares"], column
        )
        if income_value is None or share_value in (None, 0):
            return None
        return income_value / share_value

    col3, col5 = _column_at(3), _column_at(5)
    revenue_3 = _metric_at(col3, ["Total Revenue", "Operating Revenue"])
    revenue_5 = _metric_at(col5, ["Total Revenue", "Operating Revenue"])
    profit_3 = _metric_at(col3, ["Net Income", "Net Income Common Stockholders"])
    profit_5 = _metric_at(col5, ["Net Income", "Net Income Common Stockholders"])
    eps_latest = _f(info.get("trailingEps")) or ratios["eps"]
    cagr = {
        "revenue_3y": _cagr(revenue, revenue_3, 3),
        "revenue_5y": _cagr(revenue, revenue_5, 5),
        "profit_3y": _cagr(net_income, profit_3, 3),
        "profit_5y": _cagr(net_income, profit_5, 5),
        "eps_3y": _cagr(eps_latest, _eps_at(col3), 3),
        "eps_5y": _cagr(eps_latest, _eps_at(col5), 5),
        "years_available": len(columns),
    }
    margin_trend = None
    if len(trends) >= 2:
        first_margin = trends[0].get("operating_margin_pct")
        last_margin = trends[-1].get("operating_margin_pct")
        if first_margin is not None and last_margin is not None:
            delta = round(last_margin - first_margin, 2)
            margin_trend = {
                "delta_pct": delta,
                "direction": "improving" if delta > 1 else "declining" if delta < -1 else "stable",
            }

    return {
        "symbol": symbol.upper(),
        "exchange": exchange,
        "company_name": info.get("longName") or COMPANY_NAMES.get(symbol.upper(), symbol.upper()),
        "sector": info.get("sector") or SECTORS.get(symbol.upper(), "Unclassified"),
        "industry": industry,
        "currency": "INR",
        "period": _fy_label(latest),
        "source": "Yahoo Finance aggregated financial statements (verify with the original filing)",
        "data_type": "provider_aggregated",
        "fetched_at": iso(),
        "market_cap": market_cap,
        "market_cap_crore": _crore(market_cap),
        "shares_outstanding": shares,
        "promoter_holding_pct": (
            round(promoter_ratio * 100, 2) if promoter_ratio is not None else None
        ),
        "institutional_holding_pct": (
            round(institutional_ratio * 100, 2) if institutional_ratio is not None else None
        ),
        "cagr": cagr,
        "margin_trend": margin_trend,
        "values": values,
        "trends": trends,
        "notes": [
            "Ratios are calculated only where source values are present and compatible.",
            "Provider-aggregated statements may lag or differ from the company's audited filing.",
            "Market cap and insider/institutional holding are provider estimates; validate against AMFI and the shareholding pattern.",
        ],
    }


def _from_seed(symbol: str, exchange: str) -> dict | None:
    seed = DEMO_FUNDAMENTALS.get(symbol.upper())
    if not seed:
        return None
    ratios = compute_ratios(
        {
            "revenue": seed.get("revenue"),
            "prev_revenue": None,  # growth is supplied directly in the seed
            "ebitda": seed.get("ebitda"),
            "ebit": seed.get("operating_profit"),
            "net_income": seed.get("net_profit"),
            "equity": None, "total_assets": None, "current_liabilities": None,
            "current_assets": None, "total_debt": None, "cfo": None, "capex": None,
            "shares": None,
        }
    )
    values = {
        "revenue": seed.get("revenue"),
        "revenue_growth": seed.get("revenue_growth"),
        "ebitda": seed.get("ebitda"),
        "ebitda_margin": seed.get("ebitda_margin"),
        "operating_profit": seed.get("operating_profit"),
        "operating_margin": (
            round(seed["operating_profit"] / seed["revenue"] * 100, 2)
            if seed.get("operating_profit") and seed.get("revenue") else None
        ),
        "net_profit": seed.get("net_profit"),
        "net_margin": (
            round(seed["net_profit"] / seed["revenue"] * 100, 2)
            if seed.get("net_profit") and seed.get("revenue") else None
        ),
        "roe": seed.get("roe"),
        "roce": seed.get("roce"),
        "roi": seed.get("roi"),
        "eps": seed.get("eps"),
        "pe": seed.get("pe"),
        "pb": seed.get("pb"),
        "debt_to_equity": seed.get("debt_to_equity"),
        "interest_coverage": seed.get("interest_coverage"),
        "cfo": seed.get("cfo"),
        "fcf": seed.get("fcf"),
        "dividend_yield": seed.get("dividend_yield"),
        "current_ratio": seed.get("current_ratio"),
        "beta": seed.get("beta"),
        "week52_high": seed.get("week52_high"),
        "week52_low": seed.get("week52_low"),
    }
    quote = get_quote(symbol, exchange)
    if quote.get("price") and values.get("eps"):
        values["pe"] = round(quote["price"] / values["eps"], 2)
    return {
        "symbol": symbol.upper(),
        "exchange": exchange,
        "company_name": seed.get("name", symbol.upper()),
        "sector": seed.get("sector", SECTORS.get(symbol.upper(), "Unclassified")),
        "industry": seed.get("sector"),
        "currency": "INR",
        "period": "FY2025 illustrative snapshot",
        "source": DEMO_SOURCE,
        "data_type": "illustrative_demo",
        "fetched_at": iso(),
        "market_cap": None,
        "market_cap_crore": None,
        "shares_outstanding": None,
        "promoter_holding_pct": None,
        "institutional_holding_pct": None,
        "cagr": {},
        "margin_trend": None,
        "values": values,
        "trends": [],
        "notes": [
            "No validated live fundamentals were available, so an illustrative snapshot is shown.",
            "This is synthetic data for product demonstration, not company-reported data.",
            "Do not use these figures for an investment decision.",
        ],
        "_computed": ratios,
    }


def _clean_output(payload: dict) -> dict:
    values = payload.get("values", {})
    cleaned = {k: _f(v) for k, v in values.items()}
    available = [k for k, v in cleaned.items() if v is not None]
    payload["values"] = cleaned
    payload["available"] = available
    payload["missing"] = [k for k, v in cleaned.items() if v is None]
    notes = payload.setdefault("notes", [])
    if payload.get("sector") == "Financial Services":
        note = (
            "Bank/NBFC note: debt-to-equity, interest coverage and current ratio are not "
            "meaningful for lenders. Review NIM, gross NPA, capital adequacy and liquidity "
            "coverage from the filing instead."
        )
        if note not in notes:
            notes.append(note)
    payload["metric_details"] = {
        key: {
            "label": METRIC_LABELS.get(key, key),
            "unit": UNIT_BY_METRIC.get(key, ""),
            "period": payload.get("period"),
            "source": payload.get("source"),
            "data_type": payload.get("data_type"),
            **({"definition": METRIC_DEFINITIONS[key]} if key in METRIC_DEFINITIONS else {}),
        }
        for key in cleaned
    }
    return payload


def _unavailable_payload(symbol: str, exchange: str, note: str, **extra) -> dict:
    return {
        "symbol": symbol,
        "exchange": exchange,
        "company_name": COMPANY_NAMES.get(symbol, symbol),
        "sector": get_sector(symbol),
        "currency": "INR",
        "period": None,
        "source": "No validated fundamentals source available",
        "data_type": "unavailable",
        "fetched_at": iso(),
        "values": {key: None for key in METRIC_LABELS},
        "trends": [],
        "notes": [note],
        **extra,
    }


def get_fundamentals(symbol: str, exchange: str = "NSE", force: bool = False) -> dict:
    resolution = resolve_symbol(symbol, exchange)
    if resolution["status"] != "ok" and not resolution["is_resolved"]:
        payload = _unavailable_payload(
            resolution["symbol"], resolution["exchange"],
            resolution["note"] or "Symbol changed and cannot be analysed automatically.",
            symbol_status=resolution["status"],
            successors=resolution["successors"],
        )
        return _clean_output(payload)

    symbol = resolution["symbol"].upper()
    exchange = resolution["exchange"].upper()
    provider = settings.fundamentals_provider
    key = f"fundamentals:{CACHE_VERSION}:{symbol}:{exchange}:{provider}"
    disk = _disk_path(symbol, exchange, provider)

    def _public(payload: dict) -> dict:
        return {k: v for k, v in payload.items() if not k.startswith("_")}

    if not force:
        with _LOCK:
            item = _MEMORY.get(key)
            if item:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(item["_cached_at"])).total_seconds()
                ttl = 300 if item.get("is_stale") else settings.fundamentals_cache_seconds
                if age <= ttl:
                    return _public(item)
        disk_item = _disk_read(disk)
        if (
            disk_item
            and not disk_item[0].get("is_stale")
            and disk_item[1] <= settings.fundamentals_cache_seconds
        ):
            with _LOCK:
                _MEMORY[key] = disk_item[0]
            return _public(disk_item[0])

    payload = None
    reason = None
    if provider == "alphavantage":
        try:
            payload = alphavantage.fundamentals(symbol, exchange)
        except Exception as exc:
            reason = str(exc)[:180]
            payload = _unavailable_payload(
                symbol, exchange, f"Alpha Vantage fundamentals unavailable: {reason}"
            )
    elif provider in {"auto", "yfinance", "seed"}:
        if provider == "auto" and alphavantage.enabled():
            try:
                payload = alphavantage.fundamentals(symbol, exchange)
                payload.setdefault("notes", []).append(
                    "Fundamentals loaded from Alpha Vantage (BSE); verify with the filing."
                )
            except Exception as exc:
                reason = f"Alpha Vantage unavailable: {str(exc)[:160]}"
        if payload is None and provider in {"auto", "yfinance"}:
            for attempt in range(2):
                try:
                    payload = _from_yfinance(symbol, exchange)
                except Exception as exc:
                    reason = str(exc)[:180]
                    payload = None
                if payload:
                    payload["notes"].append("Live fundamentals loaded from an aggregated provider.")
                    break
                if attempt == 0:
                    time.sleep(0.25)
        if payload is None and (
            provider == "seed" or (provider == "auto" and settings.allow_illustrative_fallback)
        ):
            payload = _from_seed(symbol, exchange)
            if payload and reason:
                payload["notes"].append(f"Live fundamentals unavailable: {reason}")
        if payload is None:
            payload = _unavailable_payload(
                symbol, exchange,
                reason or "No validated fundamentals are available for this symbol.",
            )
            if provider == "auto" and not settings.allow_illustrative_fallback:
                payload["notes"].append(
                    "Illustrative/synthetic fallback is disabled in auto mode "
                    "(set ALLOW_ILLUSTRATIVE_FALLBACK=true only for demos)."
                )

    if payload is None:
        payload = _unavailable_payload(
            symbol, exchange, "No validated fundamentals are available for this symbol."
        )

    # A transient provider outage should not wipe a previously validated cache.
    if payload.get("data_type") == "unavailable":
        disk_item = _disk_read(disk)
        if disk_item and disk_item[1] <= settings.fundamentals_stale_seconds:
            stale = dict(disk_item[0])
            stale.setdefault("notes", []).append(
                f"Live fundamentals unavailable; using cached provider data from {stale.get('fetched_at')}."
            )
            stale["is_stale"] = True
            stale["status"] = "stale_cached"
            payload = stale

    payload.setdefault("symbol_status", "ok")
    payload = _clean_output(payload)
    payload["_cached_at"] = iso()
    with _LOCK:
        _MEMORY[key] = payload
    if (
        payload.get("data_type") in {"provider_aggregated", "licensed_provider", "user_supplied"}
        and not payload.get("is_stale")
        and payload.get("status") != "stale_cached"
    ):
        _disk_write(disk, payload)
    return _public(payload)


def get_fundamentals_for_symbols(symbols: list[tuple[str, str]]) -> dict[str, dict]:
    return {f"{s}:{e}": get_fundamentals(s, e) for s, e in symbols}


def cached_dividend_yield(symbol: str, exchange: str = "NSE") -> dict:
    """Return a previously cached dividend yield without making a network call.

    Used for rough portfolio dividend estimates on summary pages. Missing or
    non-verified cache entries return None so callers can apply an explicit
    fallback assumption and report coverage.
    """
    resolution = resolve_symbol(symbol, exchange)
    resolved_symbol = str(resolution.get("symbol") or symbol or "").upper()
    resolved_exchange = str(resolution.get("exchange") or exchange or "NSE").upper()
    payload = None
    providers = list(dict.fromkeys([settings.fundamentals_provider, "auto"]))
    for provider in providers:
        disk = _disk_read(_disk_path(resolved_symbol, resolved_exchange, provider))
        if disk:
            payload = disk[0]
            break
    if payload:
        value = (payload.get("values") or {}).get("dividend_yield")
        if value is not None:
            try:
                yield_pct = float(value)
                if 0 <= yield_pct <= 20:
                    return {
                        "dividend_yield_pct": yield_pct,
                        "source": payload.get("source"),
                        "data_type": payload.get("data_type"),
                        "fetched_at": payload.get("fetched_at"),
                    }
            except (TypeError, ValueError):
                pass
    return {"dividend_yield_pct": None, "source": None, "data_type": None}


def get_trend_summary(symbol: str, exchange: str = "NSE") -> dict:
    data = get_fundamentals(symbol, exchange)
    trends = data.get("trends") or []
    if len(trends) < 2:
        return {"available": False, "message": "Insufficient trend data."}
    first, last = trends[0], trends[-1]
    revenue_change = None
    if first.get("revenue_crore") and last.get("revenue_crore"):
        revenue_change = round((last["revenue_crore"] / first["revenue_crore"] - 1) * 100, 2)
    return {
        "available": True,
        "periods": len(trends),
        "revenue_change_pct": revenue_change,
        "trends": trends,
    }
