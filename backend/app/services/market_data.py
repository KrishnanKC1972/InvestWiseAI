from __future__ import annotations

import hashlib
import json
import math
import random
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import settings
from . import alphavantage
from .demo_data import DEMO_FUNDAMENTALS, DEMO_INDICES, DEMO_SOURCE, SECTORS
from .symbols import normalise_symbol, resolve_symbol

try:  # yfinance is optional at runtime; the demo provider always works.
    import yfinance as yf
except Exception:  # pragma: no cover - import guard
    yf = None

_LOCK = threading.Lock()
_MEMORY: dict[str, dict] = {}
INDICES = {
    "^NSEI": "NIFTY 50",
    "^BSESN": "SENSEX",
    "^NSEBANK": "BANK NIFTY",
}
BENCHMARK = {"symbol": "^NSEI", "name": "NIFTY 50"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    return (value or utc_now()).isoformat()


def get_sector(symbol: str) -> str:
    key = symbol.upper()
    seeded = DEMO_FUNDAMENTALS.get(key)
    if seeded:
        return seeded["sector"]
    return SECTORS.get(key, "Unclassified")


ZERODHA_SEGMENT_SUFFIXES = ("-T", "-BE", "-BZ")


def yahoo_symbol(symbol: str, exchange: str = "NSE") -> str:
    symbol = normalise_symbol(symbol)
    if symbol.startswith("^"):
        return symbol
    suffix = ""
    if symbol.endswith(".NS") or symbol.endswith(".BO"):
        symbol, suffix = symbol[:-3], symbol[-3:]
    if suffix:
        return symbol + suffix
    return symbol + (".BO" if exchange.upper() == "BSE" else ".NS")


def _cache_path(prefix: str, key: str) -> Path:
    safe = hashlib.sha1(key.encode()).hexdigest()[:20]
    return settings.cache_root / prefix / f"{safe}.json"


def _read_disk_cache(prefix: str, key: str) -> dict | None:
    path = _cache_path(prefix, key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _write_disk_cache(prefix: str, key: str, value: dict) -> None:
    path = _cache_path(prefix, key)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
    except OSError:
        pass


def _from_memory(key: str, ttl: int) -> dict | None:
    with _LOCK:
        item = _MEMORY.get(key)
        if not item:
            return None
        if (utc_now() - datetime.fromisoformat(item["_cached_at"])).total_seconds() > ttl:
            _MEMORY.pop(key, None)
            return None
        return {k: v for k, v in item.items() if not k.startswith("_")}


def _to_memory(key: str, value: dict) -> dict:
    stored = dict(value)
    stored["_cached_at"] = iso()
    with _LOCK:
        _MEMORY[key] = stored
    return value


def _num(value) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, float) and math.isnan(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _unavailable(symbol: str, exchange: str, reason: str) -> dict:
    return {
        "symbol": symbol,
        "exchange": exchange,
        "yahoo_symbol": yahoo_symbol(symbol, exchange),
        "price": None,
        "prev_close": None,
        "change": None,
        "change_pct": None,
        "volume": None,
        "currency": "INR",
        "as_of": None,
        "fetched_at": iso(),
        "source": "No price provider available",
        "data_type": "unavailable",
        "is_live": False,
        "is_stale": True,
        "is_simulated": False,
        "status": "unavailable",
        "note": reason,
    }


def _demo_quote(symbol: str, exchange: str) -> dict:
    key = symbol.upper()
    seeded = DEMO_FUNDAMENTALS.get(key)
    if key in DEMO_INDICES:
        price = float(DEMO_INDICES[key]["price"])
        prev = float(DEMO_INDICES[key]["prev_close"])
    elif seeded:
        price = float(seeded["price"])
        prev = round(price / (1 + ((-1) ** (len(key)) * 0.004)), 2)
    else:
        digest = int(hashlib.sha1(key.encode()).hexdigest()[:8], 16)
        price = float(100 + digest % 4000)
        prev = round(price * 0.996, 2)
    change = round(price - prev, 2)
    change_pct = round(change / prev * 100, 2) if prev else None
    now = utc_now()
    return {
        "symbol": key,
        "exchange": exchange,
        "yahoo_symbol": yahoo_symbol(key, exchange),
        "price": price,
        "prev_close": prev,
        "change": change,
        "change_pct": change_pct,
        "volume": 1_000_000 + (int(hashlib.sha1(key.encode()).hexdigest()[:6], 16) % 9_000_000),
        "currency": "INR",
        "as_of": now.isoformat(),
        "fetched_at": now.isoformat(),
        "source": DEMO_SOURCE,
        "data_type": "simulated",
        "is_live": False,
        "is_stale": False,
        "is_simulated": True,
        "status": "ok",
        "note": "Synthetic demo price. Not a market quote.",
    }


def _live_quote(symbol: str, exchange: str) -> dict:
    if yf is None:
        raise RuntimeError("yfinance is not installed")
    ticker_symbol = yahoo_symbol(symbol, exchange)
    ticker = yf.Ticker(ticker_symbol)
    history = ticker.history(period="7d", interval="1d", auto_adjust=False)
    if history is None or history.empty or "Close" not in history:
        raise RuntimeError("No market history returned")
    closes = history["Close"].dropna()
    if closes.empty:
        raise RuntimeError("No closing prices returned")
    price = float(closes.iloc[-1])
    prev = float(closes.iloc[-2]) if len(closes) > 1 else price
    change = price - prev
    change_pct = (change / prev * 100) if prev else None
    volume = None
    if "Volume" in history and len(history["Volume"].dropna()):
        volume = int(history["Volume"].dropna().iloc[-1])
    as_of = history.index[-1]
    as_of_dt = as_of.to_pydatetime() if hasattr(as_of, "to_pydatetime") else as_of
    if getattr(as_of_dt, "tzinfo", None) is None:
        as_of_dt = as_of_dt.replace(tzinfo=timezone.utc)
    now = utc_now()
    return {
        "symbol": symbol.upper(),
        "exchange": exchange,
        "yahoo_symbol": ticker_symbol,
        "price": round(price, 2),
        "prev_close": round(prev, 2),
        "change": round(change, 2),
        "change_pct": round(change_pct, 2) if change_pct is not None else None,
        "volume": volume,
        "currency": "INR" if exchange.upper() in {"NSE", "BSE"} else "USD",
        "as_of": as_of_dt.isoformat(),
        "fetched_at": now.isoformat(),
        "source": "Yahoo Finance (exchange feed; typically delayed, not real-time)",
        "data_type": "delayed",
        "is_live": False,
        "is_stale": False,
        "is_simulated": False,
        "status": "ok",
        "note": "Delayed market data. Confirm against your broker or exchange feed.",
    }


def get_quote(symbol: str, exchange: str = "NSE", force: bool = False) -> dict:
    resolution = resolve_symbol(symbol, exchange)
    if resolution["status"] != "ok" and not resolution["is_resolved"]:
        key = f"quote:{resolution['symbol']}:{exchange}:symbol_changed"
        result = _unavailable(
            resolution["symbol"], resolution["exchange"],
            resolution["note"] or "Symbol changed and cannot be priced automatically.",
        )
        result.update(
            {
                "status": "symbol_changed",
                "symbol_status": resolution["status"],
                "successors": resolution["successors"],
            }
        )
        return _to_memory(key, result)

    symbol = resolution["symbol"]
    exchange = resolution["exchange"]
    provider = settings.market_provider
    key = f"quote:{yahoo_symbol(symbol, exchange)}:{provider}"
    if not force:
        cached = _from_memory(key, settings.market_cache_seconds)
        if cached:
            return cached

    result: dict | None = None
    reason: str | None = None
    if provider == "demo":
        result = _demo_quote(symbol, exchange)
    elif provider == "disabled":
        result = _unavailable(symbol, exchange, "Market data provider is disabled.")
    else:
        if provider == "alphavantage" or (provider == "auto" and alphavantage.enabled()):
            try:
                result = alphavantage.quote(symbol, exchange)
                _write_disk_cache("market", key, result)
            except Exception as exc:
                reason = f"Alpha Vantage unavailable: {str(exc)[:160]}"
                if provider == "alphavantage":
                    result = _unavailable(symbol, exchange, reason)
        if result is None and provider in {"auto", "yfinance"}:
            try:
                result = _live_quote(symbol, exchange)
                _write_disk_cache("market", key, result)
            except Exception as exc:  # provider outage
                disk = _read_disk_cache("market", key)
                if disk:
                    result = dict(disk)
                    result["is_stale"] = True
                    result["status"] = "stale_cached"
                    result["note"] = (
                        "Live provider unavailable. Showing the last cached price; "
                        "do not treat it as current. " + str(exc)[:180]
                    )
                else:
                    result = _unavailable(
                        symbol, exchange, "Live provider unavailable and no validated cache exists."
                    )
        if result is None:
            result = _unavailable(symbol, exchange, reason or "No market data provider available.")
    result.setdefault("symbol_status", "ok")
    return _to_memory(key, result)


def _demo_history(symbol: str, period: str) -> dict:
    days = {"1mo": 22, "3mo": 66, "6mo": 132, "1y": 252, "2y": 504, "5y": 1260}.get(period, 252)
    base = _demo_quote(symbol, "NSE")["price"] or 1000.0
    seed = int(hashlib.sha1(symbol.upper().encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    points = []
    value = base * 0.82
    today = utc_now().date()
    for i in range(days):
        drift = base * 0.0004
        shock = rng.gauss(0, base * 0.011)
        value = max(1.0, value + drift + shock)
        day = today - timedelta(days=days - i)
        if day.weekday() >= 5:
            continue
        points.append(
            {
                "date": day.isoformat(),
                "close": round(value, 2),
                "volume": rng.randint(500_000, 12_000_000),
            }
        )
    if points:
        scale = base / points[-1]["close"]
        for point in points:
            point["close"] = round(point["close"] * scale, 2)
    return {
        "symbol": symbol.upper(),
        "period": period,
        "points": points,
        "source": DEMO_SOURCE,
        "data_type": "simulated",
        "is_simulated": True,
        "fetched_at": iso(),
        "note": "Synthetic historical series for demonstration only.",
    }


def get_history(symbol: str, period: str = "1y", interval: str = "1d") -> dict:
    resolution = resolve_symbol(symbol)
    if resolution["status"] != "ok" and not resolution["is_resolved"]:
        return {
            "symbol": resolution["symbol"], "period": period, "points": [],
            "source": "Symbol changed", "data_type": "unavailable",
            "is_simulated": False, "fetched_at": iso(),
            "symbol_status": resolution["status"], "successors": resolution["successors"],
            "note": resolution["note"] or "Symbol changed and cannot be priced automatically.",
        }
    symbol = resolution["symbol"]
    period = period if period in {"1mo", "3mo", "6mo", "1y", "2y", "5y"} else "1y"
    key = f"history:{yahoo_symbol(symbol, 'NSE')}:{period}:{interval}:{settings.market_provider}"
    cached = _from_memory(key, settings.market_cache_seconds)
    if cached:
        return cached

    provider = settings.market_provider
    result: dict | None = None
    reason: str | None = None
    if provider == "demo":
        result = _demo_history(symbol, period)
    elif provider == "disabled":
        result = {
            "symbol": symbol.upper(), "period": period, "points": [],
            "source": "No history provider available", "data_type": "unavailable",
            "is_simulated": False, "fetched_at": iso(),
            "note": "Historical data is unavailable.",
        }
    else:
        if provider == "alphavantage" or (provider == "auto" and alphavantage.enabled()):
            try:
                result = alphavantage.history(symbol, period)
            except Exception as exc:
                reason = f"Alpha Vantage history unavailable: {str(exc)[:160]}"
        if result is None and provider in {"auto", "yfinance"} and yf is not None:
            try:
                history = yf.Ticker(yahoo_symbol(symbol)).history(
                    period=period, interval=interval, auto_adjust=False
                )
                points = []
                for index, row in history.iterrows():
                    close = _num(row.get("Close"))
                    if close is None:
                        continue
                    points.append(
                        {
                            "date": index.date().isoformat(),
                            "close": round(close, 2),
                            "volume": int(row.get("Volume", 0) or 0),
                        }
                    )
                result = {
                    "symbol": symbol.upper(),
                    "period": period,
                    "points": points,
                    "source": "Yahoo Finance (historical, adjusted=False)",
                    "data_type": "historical",
                    "is_simulated": False,
                    "fetched_at": iso(),
                    "note": "Historical prices; not a current quote.",
                }
            except Exception as exc:
                reason = f"Could not retrieve history: {str(exc)[:180]}"
        if result is None:
            result = {
                "symbol": symbol.upper(), "period": period, "points": [],
                "source": "History unavailable", "data_type": "unavailable",
                "is_simulated": False, "fetched_at": iso(),
                "note": reason or "Historical data is unavailable.",
            }
    return _to_memory(key, result)


def get_corporate_actions(symbol: str, exchange: str = "NSE") -> dict:
    key = f"actions:{yahoo_symbol(symbol, exchange)}:{settings.market_provider}"
    cached = _from_memory(key, 21600)
    if cached:
        return cached
    if settings.market_provider == "demo":
        result = {
            "symbol": symbol.upper(),
            "actions": [],
            "source": DEMO_SOURCE,
            "data_type": "unavailable",
            "note": "Corporate actions are not fabricated in demo mode.",
            "fetched_at": iso(),
        }
    elif settings.market_provider == "disabled" or yf is None:
        result = {
            "symbol": symbol.upper(), "actions": [], "source": "No provider available",
            "data_type": "unavailable", "note": "Corporate actions are unavailable.",
            "fetched_at": iso(),
        }
    else:
        try:
            actions = yf.Ticker(yahoo_symbol(symbol, exchange)).actions
            output = []
            if actions is not None and not actions.empty:
                for index, row in actions.iterrows():
                    dividend = _num(row.get("Dividends"))
                    split = _num(row.get("Stock Splits"))
                    if not dividend and not split:
                        continue
                    output.append(
                        {
                            "date": index.date().isoformat(),
                            "dividend_per_share": dividend if dividend else None,
                            "stock_split": split if split else None,
                        }
                    )
            output.sort(key=lambda item: item["date"], reverse=True)
            result = {
                "symbol": symbol.upper(),
                "actions": output[:30],
                "source": "Yahoo Finance corporate actions (historical)",
                "data_type": "historical",
                "note": "Verify material corporate actions with the exchange filing.",
                "fetched_at": iso(),
            }
        except Exception as exc:
            result = {
                "symbol": symbol.upper(), "actions": [], "source": "Yahoo Finance unavailable",
                "data_type": "unavailable", "note": f"Corporate actions unavailable: {str(exc)[:180]}",
                "fetched_at": iso(),
            }
    return _to_memory(key, result)


def get_benchmark_return(period: str = "1y") -> dict | None:
    history = get_history("^NSEI", period=period)
    points = history.get("points") or []
    if len(points) < 2:
        return None
    first, last = points[0]["close"], points[-1]["close"]
    if not first:
        return None
    return {
        "symbol": "NIFTY 50",
        "period": period,
        "return_pct": round((last / first - 1) * 100, 2),
        "source": history.get("source"),
        "data_type": history.get("data_type"),
        "is_simulated": history.get("is_simulated", False),
        "note": "Benchmark return over the stated period; portfolio return may cover a different period.",
    }


def get_indices() -> list[dict]:
    output = []
    if settings.market_provider == "demo":
        for symbol, item in DEMO_INDICES.items():
            output.append(
                {
                    "symbol": symbol,
                    "name": item["name"],
                    "price": item["price"],
                    "change_pct": item["change_pct"],
                    "source": DEMO_SOURCE,
                    "data_type": "simulated",
                    "is_simulated": True,
                    "fetched_at": iso(),
                }
            )
        return output
    for symbol, name in INDICES.items():
        try:
            quote = get_quote(symbol, "NSE")
        except Exception:
            continue
        output.append(
            {
                "symbol": symbol,
                "name": name,
                "price": quote.get("price"),
                "change_pct": quote.get("change_pct"),
                "source": quote.get("source"),
                "data_type": quote.get("data_type"),
                "is_simulated": quote.get("is_simulated", False),
                "is_stale": quote.get("is_stale", False),
                "fetched_at": quote.get("fetched_at"),
            }
        )
    return output


def provider_status() -> dict:
    return {
        "market_provider": settings.market_provider,
        "news_provider": settings.news_provider,
        "fundamentals_provider": settings.fundamentals_provider,
        "llm_provider": settings.llm_provider,
        "data_policy": (
            "Quotes are labelled delayed or simulated. The system never presents cached "
            "or historical data as live and never fabricates a missing price."
        ),
        "supported_exchanges": ["NSE", "BSE"],
        "checked_at": iso(),
    }
