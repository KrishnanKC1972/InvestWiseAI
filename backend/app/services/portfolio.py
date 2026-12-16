from __future__ import annotations

import io
import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from .market_data import get_benchmark_return, get_quote, get_sector, iso

HEADER_ALIASES: dict[str, list[str]] = {
    "symbol": ["symbol", "trading symbol", "tradingsymbol", "ticker", "scrip", "stock"],
    "quantity": [
        "quantity available", "quantity free", "quantity", "qty", "shares", "units",
    ],
    "avg_price": [
        "average price", "avg price", "average cost", "avg cost",
        "purchase price", "buy price", "cost per share", "cost", "price",
    ],
    "exchange": ["exchange", "market"],
    "purchase_date": ["purchase date", "buy date", "date"],
    "sector": ["sector", "industry"],
    "instrument_type": ["instrument type"],
    "isin": ["isin"],
}

SHEET_PRIORITY = ["equity", "combined", "holdings", "stocks"]


@dataclass
class ParseResult:
    items: list[dict]
    sheet: str | None = None
    rows_seen: int = 0
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)


def _normalise_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def _numeric_header_mapping(values: list[Any]) -> dict[str, int]:
    normalised = [_normalise_header(value) for value in values]
    mapping: dict[str, int] = {}
    for expected, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in normalised:
                mapping[expected] = normalised.index(alias)
                break
    return mapping


def _find_header(raw, max_scan: int = 80) -> tuple[int, dict[str, int]] | None:
    for index in range(min(max_scan, len(raw))):
        mapping = _numeric_header_mapping(raw.iloc[index].tolist())
        if {"symbol", "quantity", "avg_price"}.issubset(mapping):
            return index, mapping
    return None


ZERODHA_SEGMENT_SUFFIXES = ("-T", "-BE", "-BZ")


def _clean_symbol(value: Any) -> str | None:
    if value is None:
        return None
    symbol = str(value).strip().upper().replace(" ", "")
    if symbol in {"", "NAN", "NONE", "TOTAL", "SYMBOL"}:
        return None
    if not re.fullmatch(r"[A-Z0-9&_.-]{1,30}", symbol):
        return None
    for suffix in ZERODHA_SEGMENT_SUFFIXES:
        if symbol.endswith(suffix) and len(symbol) > len(suffix):
            symbol = symbol[: -len(suffix)]
            break
    return symbol


def _clean_sector(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    return text


def _clean_date(value: Any) -> str | None:
    if value is None:
        return None
    try:
        import pandas as pd

        if pd.isna(value):
            return None
        stamp = pd.Timestamp(value)
        return stamp.date().isoformat()
    except Exception:
        text = str(value).strip()
        return text[:10] if text and text.lower() != "nan" else None


def _read_table(filename: str, content: bytes):
    import pandas as pd

    lower = filename.lower()
    if lower.endswith(".csv"):
        for encoding in ("utf-8-sig", "utf-16", "latin-1"):
            try:
                frame = pd.read_csv(
                    io.BytesIO(content), header=None, dtype=object, encoding=encoding
                )
                return {filename: frame}, "csv"
            except (UnicodeDecodeError, pd.errors.ParserError):
                continue
        raise ValueError("Could not read the CSV file. Save it as UTF-8 and retry.")
    if lower.endswith((".xlsx", ".xls")):
        workbook = pd.ExcelFile(io.BytesIO(content))
        frames = {
            sheet: pd.read_excel(workbook, sheet_name=sheet, header=None, dtype=object)
            for sheet in workbook.sheet_names
        }
        preferred = []
        for wanted in SHEET_PRIORITY:
            preferred.extend(
                name for name in workbook.sheet_names if name.strip().lower() == wanted
            )
        preferred.extend(
            name for name in workbook.sheet_names
            if name not in preferred and "mutual" not in name.lower()
        )
        return {name: frames[name] for name in preferred}, "excel"
    raise ValueError("Only .csv, .xlsx or .xls files are supported")


def _parse_frame(
    raw, mapping: dict[str, int], header_index: int, sheet_name: str
) -> ParseResult:
    items: list[dict] = []
    warnings: list[str] = []
    rows_seen = 0
    skipped = 0
    mutual_fund_rows = 0
    invalid_rows = 0
    missing_dates = 0

    for row_index in range(header_index + 1, len(raw)):
        row = raw.iloc[row_index]
        symbol = _clean_symbol(row.iloc[mapping["symbol"]] if mapping["symbol"] < len(row) else None)
        quantity = _num(row.iloc[mapping["quantity"]] if mapping["quantity"] < len(row) else None)
        price = _num(row.iloc[mapping["avg_price"]] if mapping["avg_price"] < len(row) else None)
        if not symbol and quantity is None and price is None:
            continue
        rows_seen += 1
        instrument = None
        if "instrument_type" in mapping:
            value = row.iloc[mapping["instrument_type"]]
            instrument = _normalise_header(value) if value is not None else ""
        if instrument and instrument not in {"", "-", "nan"}:
            mutual_fund_rows += 1
            skipped += 1
            continue
        if not symbol or quantity is None or price is None or quantity <= 0 or price <= 0:
            invalid_rows += 1
            skipped += 1
            continue
        exchange = "NSE"
        if "exchange" in mapping:
            raw_exchange = str(row.iloc[mapping["exchange"]] or "NSE").strip().upper()
            if raw_exchange in {"NSE", "BSE"}:
                exchange = raw_exchange
        purchase_date = None
        if "purchase_date" in mapping:
            purchase_date = _clean_date(row.iloc[mapping["purchase_date"]])
        if not purchase_date:
            missing_dates += 1
        sector = _clean_sector(row.iloc[mapping["sector"]]) if "sector" in mapping else None
        items.append(
            {
                "symbol": symbol,
                "exchange": exchange,
                "quantity": quantity,
                "avg_price": price,
                "purchase_date": purchase_date,
                "sector": sector,
            }
        )

    if mutual_fund_rows:
        warnings.append(
            f"{mutual_fund_rows} mutual-fund/hybrid row(s) were skipped; this module currently "
            "tracks listed equities only."
        )
    if invalid_rows:
        warnings.append(f"{invalid_rows} row(s) were skipped because symbol, quantity or price was invalid.")
    if missing_dates:
        warnings.append(
            f"{missing_dates} holding(s) have no purchase date in the export; they were imported "
            "without an invented date. You can edit each holding later."
        )
    if sheet_name and sheet_name.strip().lower() != "equity":
        warnings.append(f"Imported the '{sheet_name}' sheet because no usable Equity sheet was found.")
    if not items:
        detail = "; ".join(warnings) if warnings else "No rows with a symbol, quantity and average price were found."
        raise ValueError(detail)
    return ParseResult(
        items=items,
        sheet=sheet_name,
        rows_seen=rows_seen,
        skipped=skipped,
        warnings=warnings,
    )


def _num(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        result = float(str(value).replace(",", "").replace("₹", "").strip())
        return None if math.isnan(result) or math.isinf(result) else result
    except (TypeError, ValueError):
        return None


def value_holdings(holdings: list[dict], parallel: bool = True) -> dict:
    holdings = [dict(item) for item in holdings]

    def fetch(item: dict):
        return get_quote(item["symbol"], item["exchange"])

    if holdings and parallel and len(holdings) > 1:
        with ThreadPoolExecutor(max_workers=min(8, len(holdings))) as pool:
            quotes = list(pool.map(fetch, holdings))
    else:
        quotes = [fetch(item) for item in holdings]

    items = []
    total_invested = 0.0
    total_value_known = 0.0
    total_day_change = 0.0
    priced = 0
    stale = 0
    simulated = 0
    statement_count = 0
    for holding, quote in zip(holdings, quotes):
        quantity = float(holding["quantity"])
        avg_price = float(holding["avg_price"])
        cost = quantity * avg_price
        total_invested += cost
        statement_price = _num(holding.get("statement_price"))
        statement_value = _num(holding.get("statement_value"))
        statement_date = holding.get("statement_date")
        use_statement = bool(holding.get("use_statement_valuation")) and statement_price is not None
        live_price = quote.get("price")

        if (use_statement or live_price is None) and statement_price is not None:
            price = statement_price
            used_statement = True
            statement_count += 1
            source = f"{holding.get('broker') or 'Broker'} statement (imported; verify with live data)"
            data_type = "broker_statement"
            as_of = statement_date
            fetched_at = holding.get("updated_at")
            is_stale = False
            status = "broker_statement"
            note = "Value from the imported broker statement as of the statement date; verify with live market data."
            market_value = statement_value if statement_value is not None else round(quantity * price, 2)
            if holding.get("statement_pnl") is not None:
                pnl = float(holding["statement_pnl"])
                pnl_pct = (
                    float(holding["statement_pnl_pct"])
                    if holding.get("statement_pnl_pct") is not None
                    else ((pnl / cost * 100) if cost else None)
                )
            else:
                pnl = market_value - cost
                pnl_pct = (pnl / cost * 100) if cost else None
            day_pnl = None
            day_change_pct = None
        else:
            price = live_price
            used_statement = False
            source = quote.get("source")
            data_type = quote.get("data_type")
            as_of = quote.get("as_of")
            fetched_at = quote.get("fetched_at")
            is_stale = quote.get("is_stale", True)
            status = quote.get("status")
            note = quote.get("note")
            market_value = round(quantity * price, 2) if price is not None else None
            pnl = market_value - cost if market_value is not None else None
            pnl_pct = (pnl / cost * 100) if pnl is not None and cost else None
            day_pnl = (
                quantity * quote["change"]
                if market_value is not None and quote.get("change") is not None
                else None
            )
            day_change_pct = quote.get("change_pct")

        if market_value is not None:
            total_value_known += market_value
            priced += 1
        if day_pnl is not None:
            total_day_change += day_pnl
        if is_stale:
            stale += 1
        if not used_statement and quote.get("is_simulated"):
            simulated += 1
        sector = holding.get("sector") or get_sector(holding["symbol"])
        items.append(
            {
                "id": holding["id"],
                "symbol": holding["symbol"],
                "exchange": holding["exchange"],
                "company_name": holding.get("company_name"),
                "isin": holding.get("isin"),
                "broker": holding.get("broker") or "Manual",
                "broker_account_id": holding.get("broker_account_id"),
                "broker_account_label": holding.get("broker_account_label"),
                "sector": sector,
                "quantity": round(quantity, 4),
                "avg_price": round(avg_price, 2),
                "purchase_date": holding.get("purchase_date"),
                "invested": round(cost, 2),
                "price": price,
                "market_value": round(market_value, 2) if market_value is not None else None,
                "unrealized_pnl": round(pnl, 2) if pnl is not None else None,
                "unrealized_pnl_pct": round(pnl_pct, 2) if pnl_pct is not None else None,
                "day_change_pct": day_change_pct,
                "day_pnl": round(day_pnl, 2) if day_pnl is not None else None,
                "weight_pct": None,
                "statement_date": statement_date,
                "statement_price": statement_price,
                "statement_value": statement_value,
                "statement_pnl": holding.get("statement_pnl"),
                "valuation_source": "broker_statement" if used_statement else (data_type or "unknown"),
                "quote": {
                    "source": source,
                    "data_type": data_type,
                    "as_of": as_of,
                    "fetched_at": fetched_at,
                    "is_stale": is_stale,
                    "is_simulated": False if used_statement else quote.get("is_simulated", False),
                    "status": status,
                    "note": note,
                },
            }
        )

    for item in items:
        if item["market_value"] is not None and total_value_known:
            item["weight_pct"] = round(item["market_value"] / total_value_known * 100, 2)

    unrealized = total_value_known - sum(
        i["invested"] for i in items if i["market_value"] is not None
    )
    priced_cost = sum(i["invested"] for i in items if i["market_value"] is not None)
    unrealized_pct = (unrealized / priced_cost * 100) if priced_cost else None

    summary = {
        "total_invested": round(total_invested, 2),
        "total_market_value": round(total_value_known, 2),
        "unrealized_pnl": round(unrealized, 2),
        "unrealized_pnl_pct": round(unrealized_pct, 2) if unrealized_pct is not None else None,
        "day_change_value": round(total_day_change, 2),
        "holdings_count": len(items),
        "priced_count": priced,
        "coverage_pct": round(priced / len(items) * 100, 1) if items else 0.0,
        "unavailable_count": len(items) - priced,
    }
    return {
        "items": items,
        "summary": summary,
        "allocation": allocation(items),
        "concentration": concentration(items),
        "data_status": {
            "priced_count": priced,
            "unavailable_count": len(items) - priced,
            "stale_count": stale,
            "simulated_count": simulated,
            "broker_statement_count": statement_count,
            "checked_at": iso(),
            "note": (
                "Values use delayed or simulated prices as labelled per holding. Imported broker holdings "
                "may use the statement price/value with the statement date. Unpriced holdings are excluded "
                "from market value and return calculations."
            ),
        },
        "benchmark": benchmark_comparison(unrealized_pct),
    }


def allocation(items: list[dict]) -> dict:
    total = sum(i["market_value"] or 0 for i in items)
    by_stock_map: dict[str, dict] = {}
    by_sector: dict[str, float] = {}
    for item in items:
        if item["market_value"] is None:
            continue
        symbol = item["symbol"]
        entry = by_stock_map.setdefault(
            symbol,
            {"symbol": symbol, "value": 0.0, "weight_pct": 0.0, "brokers": []},
        )
        entry["value"] += item["market_value"]
        entry["weight_pct"] += item["weight_pct"] or 0
        entry["brokers"].append(
            {
                "broker": item.get("broker") or "Manual",
                "broker_account_label": item.get("broker_account_label"),
                "quantity": item.get("quantity"),
                "avg_price": item.get("avg_price"),
                "market_value": item.get("market_value"),
                "weight_pct": item.get("weight_pct"),
            }
        )
        sector = item["sector"]
        by_sector[sector] = by_sector.get(sector, 0) + item["market_value"]
    by_stock = [
        {
            "symbol": entry["symbol"],
            "value": round(entry["value"], 2),
            "weight_pct": round(entry["weight_pct"], 2),
            "brokers": entry["brokers"],
        }
        for entry in by_stock_map.values()
    ]
    sectors = [
        {
            "sector": sector,
            "value": round(value, 2),
            "weight_pct": round(value / total * 100, 2) if total else 0,
        }
        for sector, value in sorted(by_sector.items(), key=lambda kv: kv[1], reverse=True)
    ]
    return {
        "by_stock": sorted(by_stock, key=lambda x: x["value"] or 0, reverse=True),
        "by_sector": sectors,
        "by_asset_class": [
            {"asset_class": "Listed equity", "value": round(total, 2), "weight_pct": 100.0 if total else 0}
        ],
        "note": "Allocation is calculated on holdings with an available market price; by_stock groups the same stock across brokers.",
    }


def concentration(items: list[dict]) -> dict:
    priced = [i for i in items if i["market_value"] is not None]
    if not priced:
        return {
            "top_holding_pct": None, "top_three_pct": None, "hhi": None,
            "level": "Unknown", "warnings": ["No priced holdings available for concentration analysis."],
        }
    total_value = sum(i["market_value"] for i in priced)
    by_symbol: dict[str, float] = {}
    for item in priced:
        by_symbol[item["symbol"]] = by_symbol.get(item["symbol"], 0.0) + item["market_value"]
    weights = sorted(
        [(value / total_value * 100) for value in by_symbol.values()] if total_value else [],
        reverse=True,
    )
    hhi = round(sum(w * w for w in weights), 1)
    top = round(weights[0], 2)
    top3 = round(sum(weights[:3]), 2)
    warnings = []
    if top > 25:
        warnings.append(f"Largest holding is {top:.1f}% of the portfolio (above 25%, grouped across brokers).")
    if top3 > 60:
        warnings.append(f"Top three holdings represent {top3:.1f}% of the portfolio.")
    sector_values: dict[str, float] = {}
    for item in priced:
        sector_values[item["sector"]] = sector_values.get(item["sector"], 0.0) + item["market_value"]
    if sector_values and total_value:
        sector, value = max(sector_values.items(), key=lambda kv: kv[1])
        weight = value / total_value * 100
        if weight > 40:
            warnings.append(f"{sector} sector exposure is {weight:.1f}% (above 40%).")
    if hhi > 2500:
        level = "High"
    elif hhi > 1500:
        level = "Moderate"
    else:
        level = "Low"
    return {
        "top_holding_pct": top,
        "top_three_pct": top3,
        "hhi": hhi,
        "level": level,
        "warnings": warnings,
        "note": "HHI uses consolidated weights by stock (same stock across brokers is grouped); 0-1500 is relatively diversified.",
    }


def benchmark_comparison(portfolio_return_pct: float | None) -> dict:
    benchmark = get_benchmark_return("1y")
    if not benchmark:
        return {
            "available": False,
            "portfolio_return_pct": portfolio_return_pct,
            "note": "Benchmark data is unavailable.",
        }
    difference = None
    if portfolio_return_pct is not None:
        difference = round(portfolio_return_pct - benchmark["return_pct"], 2)
    return {
        "available": True,
        "benchmark": benchmark["symbol"],
        "benchmark_return_pct": benchmark["return_pct"],
        "portfolio_return_pct": portfolio_return_pct,
        "difference_pct": difference,
        "source": benchmark.get("source"),
        "data_type": benchmark.get("data_type"),
        "is_simulated": benchmark.get("is_simulated", False),
        "note": (
            "The portfolio figure is unrealised return on current holdings since purchase, while the "
            "benchmark uses a one-year window. The periods do not match, so this is directional context, "
            "not a performance attribution."
        ),
    }


def parse_holdings_file(filename: str, content: bytes) -> ParseResult:
    tables, source_type = _read_table(filename, content)
    errors: list[str] = []
    for sheet_name, raw in tables.items():
        if raw is None or raw.empty:
            continue
        found = _find_header(raw)
        if not found:
            errors.append(f"Sheet '{sheet_name}' has no recognizable holdings header")
            continue
        header_index, mapping = found
        try:
            return _parse_frame(raw, mapping, header_index, sheet_name)
        except ValueError as exc:
            errors.append(str(exc))
    details = "; ".join(dict.fromkeys(errors))
    if source_type == "excel":
        raise ValueError(
            "No usable equity holdings were found. Supported layouts: Zerodha Equity sheet with "
            "columns Symbol, Quantity Available and Average Price (or a Combined sheet), or a CSV "
            "with symbol, quantity and avg_price/purchase_price. "
            + (details or "")
        )
    raise ValueError(
        "CSV must include symbol, quantity and avg_price/purchase_price columns. "
        + (details or "")
    )
