"""Broker-specific portfolio statement parsers.

Every parser converts a broker's file into the same internal draft structure.
Adding a broker means adding a subclass with its column aliases (or overriding a
hook) and registering it in ``PARSERS``; the import service and database logic do
not change.

Brokers with ``format_verified = False`` use best-effort column mappings; the
preview always requires review and reports unrecognised/invalid rows.
"""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .finance_math import parse_date
from .mutual_funds import infer_category, infer_option, infer_plan, normalize_category, search_schemes, fetch_scheme, compute_nav_metrics

SUPPORTED_EXTENSIONS = {".csv", ".txt", ".xlsx", ".xls", ".pdf"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ISIN_RE = re.compile(r"\b(IN[A-Z0-9]{10})\b", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![\w.])-?(?:\(?\d[\d,]*(?:\.\d+)?\)?)")


def _safe_sheet_label(name: str) -> str:
    """Sheet names sometimes embed account/client numbers; keep only the last four digits."""
    text = str(name or "").strip()
    return re.sub(
        r"\d{5,}",
        lambda match: "X" * max(0, len(match.group(0)) - 4) + match.group(0)[-4:],
        text,
    )


def _norm(value) -> str:
    text = str(value if value is not None else "").strip().lower()
    if text in {"nan", "none", "nat"}:
        return ""
    text = text.replace("%", " pct ").replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _clean(value):
    if value is None:
        return None
    if isinstance(value, float) and value != value:  # NaN
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "na", "n/a", "-", "--", "null"}:
        return None
    return text


def _num(value) -> float | None:
    text = _clean(value)
    if text is None:
        return None
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    text = text.replace(",", "").replace("₹", "").replace("rs.", "").replace("rs", "").replace("%", "").strip()
    try:
        number = float(text)
    except ValueError:
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return -number if negative else number


def _iso_date(value) -> str | None:
    parsed = parse_date(_clean(value))
    return parsed.isoformat() if parsed else None


def _merge_aliases(base: dict[str, list[str]], extra: dict[str, list[str]]) -> dict[str, list[str]]:
    fields = set(base) | set(extra)
    return {field: list(dict.fromkeys([*(base.get(field) or []), *(extra.get(field) or [])])) for field in fields}


STOCK_ALIASES: dict[str, list[str]] = {
    "symbol": [
        "stock symbol", "symbol", "nse symbol", "bse symbol", "trading symbol", "ticker",
        "scrip symbol", "instrument", "stock", "scrip code", "security symbol",
    ],
    "company_name": [
        "company name", "stock name", "company", "scrip name", "security name",
        "instrument name", "name of the company", "name",
    ],
    "isin": ["isin", "isin code", "isin no", "isin number"],
    "exchange": ["exchange", "segment", "listing exchange"],
    "sector": ["sector", "industry", "sector name"],
    "quantity": [
        "qty", "quantity", "quantity available", "quantity held", "quantity long term",
        "holding qty", "net qty", "units", "balance quantity",
    ],
    "avg_price": [
        "average cost price", "average price", "avg price", "avg buy price", "average buy price",
        "average cost", "avg cost", "buy average", "purchase price", "cost price",
    ],
    "invested_value": [
        "value at cost", "invested value", "invested amount", "investment amount",
        "total invested", "buy value", "cost value", "amount invested", "investment",
    ],
    "statement_price": [
        "current market price", "current price", "ltp", "last traded price", "closing price",
        "previous closing price", "market price", "cmp", "previous close", "price",
    ],
    "statement_value": [
        "value at market price", "market value", "current value", "present value",
        "current market value", "total value",
    ],
    "statement_pnl": [
        "unrealized profit loss", "unrealized pnl", "unrealized profit and loss",
        "unrealised profit loss", "unrealised pnl", "unrealised profit and loss",
        "p and l", "profit loss", "pnl", "unrealized gain loss",
    ],
    "statement_pnl_pct": [
        "unrealized profit loss pct", "unrealized pnl pct", "unrealised pnl pct",
        "unrealised profit loss pct", "p and l pct", "profit loss pct", "pnl pct",
        "returns", "return pct", "gain loss pct",
    ],
    "realized_pnl": ["realized profit loss", "realized pnl", "realised profit loss", "realised pnl"],
    "day_change_pct": [
        "pct change over prev close", "percent change over prev close", "change over prev close",
        "day change pct", "day change",
    ],
    "statement_date": ["statement date", "as on", "as on date", "portfolio date"],
}

MF_ALIASES: dict[str, list[str]] = {
    "scheme_name": [
        "scheme name", "scheme", "fund name", "mutual fund name", "fund scheme", "scheme title",
        "symbol",
    ],
    "amc": ["amc", "fund house", "fund", "amc name", "mutual fund", "asset management company"],
    "category": [
        "sub category", "subcategory", "scheme category", "category", "instrument type",
        "fund category",
    ],
    "plan_type": ["plan type", "plan"],
    "option_type": ["option type", "option"],
    "folio": ["folio", "folio number", "folio no", "folio no."],
    "scheme_code": ["scheme code", "amfi code", "amfi scheme code", "code"],
    "isin": ["isin", "isin code"],
    "units": ["units held", "units", "unit balance", "balance units", "quantity", "quantity available"],
    "avg_nav": [
        "average cost price", "average nav", "avg nav", "avg price", "average price",
        "purchase nav", "cost nav", "avg cost",
    ],
    "invested_amount": [
        "value at cost", "invested", "invested amount", "investment", "amount invested",
        "cost value", "invested value",
    ],
    "current_nav": [
        "last recorded nav", "current nav", "latest nav", "nav", "previous closing price",
    ],
    "current_value": [
        "value at nav", "current value", "market value", "current amount", "value",
    ],
    "statement_date": ["last recorded nav on", "nav date", "statement date", "as on", "date"],
    "reported_xirr": ["xirr pct", "xirr"],
    "expense_ratio": ["expense ratio", "ter", "total expense ratio"],
    "research_recommends": ["research recommends", "rating"],
    "notes": ["notes", "remarks"],
}

TRANSACTION_ALIASES: dict[str, list[str]] = {
    "transaction_date": ["transaction date", "trade date", "date"],
    "transaction_type": ["transaction type", "order type", "type", "action", "buy sell", "side"],
    "symbol": ["symbol", "stock symbol", "scrip", "instrument"],
    "isin": ["isin", "isin code"],
    "quantity": ["quantity", "qty", "units"],
    "price": ["price", "rate", "trade price", "avg price"],
    "amount": ["amount", "value", "consideration", "net amount"],
    "charges": ["charges", "brokerage", "fees", "taxes"],
    "notes": ["notes", "remarks", "description"],
}


@dataclass
class ParseResult:
    broker_code: str
    broker_name: str
    investment_type: str
    detected_format: str | None = None
    stock_drafts: list[dict] = field(default_factory=list)
    mf_drafts: list[dict] = field(default_factory=list)
    transaction_drafts: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unrecognized_rows: int = 0
    sheets: list[str] = field(default_factory=list)


def _map_columns(columns: list[str], aliases: dict[str, list[str]]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for field_name, raw_aliases in aliases.items():
        for alias in raw_aliases:
            normalized = _norm(alias)
            if normalized and normalized in columns:
                mapping[field_name] = columns.index(normalized)
                break
    return mapping


class BasePortfolioParser:
    broker_code = "other"
    broker_name = "Other broker"
    format_verified = False
    default_exchange = "NSE"
    prefer_statement_valuation = False
    stock_aliases = STOCK_ALIASES
    mf_aliases = MF_ALIASES
    transaction_aliases = TRANSACTION_ALIASES

    def __init__(self) -> None:
        self.stock_alias_sets = self._alias_set(self.stock_aliases)
        self.mf_alias_sets = self._alias_set(self.mf_aliases)
        self.tx_alias_sets = self._alias_set(self.transaction_aliases)

    @staticmethod
    def _alias_set(aliases: dict[str, list[str]]) -> dict[str, list[str]]:
        return {field: [_norm(alias) for alias in values if _norm(alias)] for field, values in aliases.items()}

    # --- public entry -------------------------------------------------------
    def parse(self, filename: str, content: bytes, investment_type: str = "both", statement_date: str | None = None) -> ParseResult:
        suffix = Path(filename or "").suffix.lower()
        result = ParseResult(self.broker_code, self.broker_name, investment_type)
        if suffix not in SUPPORTED_EXTENSIONS:
            result.errors.append(f"Unsupported file type '{suffix or 'unknown'}'. Use CSV, Excel, TXT or PDF.")
            return result
        if not content:
            result.errors.append("Uploaded file is empty.")
            return result
        if len(content) > MAX_UPLOAD_BYTES:
            result.errors.append("File exceeds the 10 MB limit.")
            return result
        if suffix == ".pdf":
            self._parse_pdf(content, statement_date, result)
            self._finalise(result)
            return result
        try:
            tables = self._load_tables(suffix, content, result)
        except Exception as exc:
            result.errors.append(f"Could not read the file: {str(exc)[:200]}")
            return result
        if not tables:
            result.errors.append("No readable sheet or table was found in the file.")
            return result
        for sheet_name, frame in tables:
            safe_sheet = _safe_sheet_label(sheet_name)
            result.sheets.append(safe_sheet)
            self._parse_frame(frame, safe_sheet, statement_date, result)
        self._finalise(result)
        return result

    # --- table loading ------------------------------------------------------
    def _load_tables(self, suffix: str, content: bytes, result: ParseResult) -> list[tuple[str, object]]:
        import pandas as pd

        if suffix in {".csv", ".txt"}:
            text = content.decode("utf-8-sig", errors="replace")
            lines = [line for line in text.splitlines() if line.strip()]
            if not lines:
                return []
            first = lines[0]
            if first.count("\t") >= max(first.count(","), first.count(";")):
                sep = "\t"
            elif first.count(";") > first.count(","):
                sep = ";"
            else:
                sep = ","
            frame = pd.read_csv(io.StringIO(text), sep=sep, header=None, dtype=str, keep_default_na=False, engine="python")
            return [("file", frame)]
        workbook = pd.ExcelFile(io.BytesIO(content))
        tables = []
        for sheet in workbook.sheet_names:
            frame = pd.read_excel(workbook, sheet_name=sheet, header=None, dtype=str, keep_default_na=False)
            tables.append((sheet, frame))
        return tables

    # --- table parsing ------------------------------------------------------
    def _find_header(self, frame):
        best = None
        for row_index in range(min(20, len(frame))):
            cells = [_norm(value) for value in frame.iloc[row_index].tolist()]
            if not any(cells):
                continue
            stock_map = _map_columns(cells, self.stock_alias_sets)
            mf_map = _map_columns(cells, self.mf_alias_sets)
            tx_map = _map_columns(cells, self.tx_alias_sets)
            stock_score, mf_score, tx_score = len(stock_map), len(mf_map), len(tx_map)
            kind = None
            mapping: dict[str, int] = {}
            if mf_score >= 4 and mf_score >= stock_score and mf_score >= tx_score:
                kind, mapping = "mutual_fund", mf_map
            elif stock_score >= 4 and stock_score >= tx_score:
                kind, mapping = "stock", stock_map
            elif tx_score >= 4:
                kind, mapping = "transaction", tx_map
            if kind is None:
                continue
            if best is None or len(mapping) > best[3]:
                best = (kind, row_index, mapping, len(mapping), cells)
        return best

    def _parse_frame(self, frame, sheet_name: str, statement_date: str | None, result: ParseResult) -> None:
        if frame is None or frame.empty:
            return
        header = self._find_header(frame)
        if not header:
            # A sheet with data but no recognised holdings header is reported, not imported.
            if len(frame) > 1:
                result.warnings.append(f"Sheet '{sheet_name}' was not recognised as a holdings, mutual-fund or transaction table.")
            return
        kind, header_index, mapping, _, _ = header
        raw_headers = [str(value).strip() if _clean(value) else f"column_{i}" for i, value in enumerate(frame.iloc[header_index].tolist())]
        data = frame.iloc[header_index + 1:]
        for _, row in data.iterrows():
            values = [_clean(value) for value in row.tolist()]
            if not any(values):
                continue
            joined = " ".join(str(value).lower() for value in values if value)
            if any(token in joined for token in ("grand total", "subtotal", "sub total")) or (
                values and str(values[0]).strip().lower() in {"total", "grand total", "subtotal", "sub total"}
            ):
                continue
            raw = {raw_headers[i] if i < len(raw_headers) else f"column_{i}": values[i] for i in range(len(values))}
            if kind == "stock":
                draft = self._stock_draft(mapping, values, raw, sheet_name, statement_date, result)
                if draft is not None:
                    result.stock_drafts.append(draft)
            elif kind == "mutual_fund":
                draft = self._mf_draft(mapping, values, raw, sheet_name, statement_date, result)
                if draft is not None:
                    result.mf_drafts.append(draft)
            else:
                draft = self._transaction_draft(mapping, values, raw, statement_date)
                if draft is not None:
                    result.transaction_drafts.append(draft)

    @staticmethod
    def _value(mapping: dict[str, int], values: list, field_name: str):
        index = mapping.get(field_name)
        if index is None or index >= len(values):
            return None
        return values[index]

    def _stock_draft(self, mapping, values, raw, sheet_name, statement_date, result: ParseResult) -> dict | None:
        symbol = self._value(mapping, values, "symbol")
        company = self._value(mapping, values, "company_name")
        isin = self._value(mapping, values, "isin")
        isin = isin.upper() if isin else None
        if isin and not re.match(r"^IN[A-Z0-9]{10}$", isin):
            # Keep a non-standard identifier for review but note it.
            pass
        if not symbol and not isin and not company:
            result.unrecognized_rows += 1
            return None
        errors: list[str] = []
        identifier = symbol or isin or company
        quantity = _num(self._value(mapping, values, "quantity"))
        avg_price = _num(self._value(mapping, values, "avg_price"))
        invested = _num(self._value(mapping, values, "invested_value"))
        statement_price = _num(self._value(mapping, values, "statement_price"))
        statement_value = _num(self._value(mapping, values, "statement_value"))
        statement_pnl = _num(self._value(mapping, values, "statement_pnl"))
        statement_pnl_pct = _num(self._value(mapping, values, "statement_pnl_pct"))
        if quantity is None or quantity <= 0:
            errors.append("Quantity is missing or not greater than zero.")
        if avg_price is None and invested is not None and quantity not in (None, 0):
            avg_price = round(invested / quantity, 4)
        if invested is None and avg_price is not None and quantity:
            invested = round(avg_price * quantity, 2)
        if avg_price is None or invested is None:
            errors.append("Average purchase price and invested value are missing.")
        if statement_price is None and statement_value is not None and quantity not in (None, 0):
            statement_price = round(statement_value / quantity, 4)
        if statement_value is None and statement_price is not None and quantity:
            statement_value = round(statement_price * quantity, 2)
        if statement_pnl is None and statement_value is not None and invested is not None:
            statement_pnl = round(statement_value - invested, 2)
        if statement_pnl_pct is None and statement_pnl is not None and invested:
            statement_pnl_pct = round(statement_pnl / invested * 100, 2)
        exchange = str(self._value(mapping, values, "exchange") or self.default_exchange).upper()
        if exchange not in {"NSE", "BSE"}:
            exchange = self.default_exchange
        row_date = _iso_date(self._value(mapping, values, "statement_date")) or statement_date
        return {
            "kind": "stock",
            "symbol": identifier,
            "exchange": exchange,
            "company_name": company,
            "isin": isin,
            "sector": self._value(mapping, values, "sector"),
            "quantity": quantity,
            "avg_price": avg_price,
            "invested_value": invested,
            "statement_price": statement_price,
            "statement_value": statement_value,
            "statement_pnl": statement_pnl,
            "statement_pnl_pct": statement_pnl_pct,
            "statement_date": row_date,
            "broker": self.broker_name,
            "broker_code": self.broker_code,
            "source": f"{self.broker_name} statement ({sheet_name})",
            "source_row_json": json.dumps(raw, default=str),
            "use_statement_valuation": bool(self.prefer_statement_valuation and statement_price is not None),
            "valid": not errors,
            "validation_errors": errors,
        }

    def _mf_draft(self, mapping, values, raw, sheet_name, statement_date, result: ParseResult) -> dict | None:
        scheme_name = self._value(mapping, values, "scheme_name")
        if not scheme_name:
            if any(self._value(mapping, values, field) for field in ("units", "avg_nav", "current_nav")):
                result.unrecognized_rows += 1
            return None
        errors: list[str] = []
        units = _num(self._value(mapping, values, "units"))
        avg_nav = _num(self._value(mapping, values, "avg_nav"))
        invested = _num(self._value(mapping, values, "invested_amount"))
        current_nav = _num(self._value(mapping, values, "current_nav"))
        current_value = _num(self._value(mapping, values, "current_value"))
        if units is None or units <= 0:
            errors.append("Units held are missing or not greater than zero.")
        if avg_nav is None and invested is not None and units not in (None, 0):
            avg_nav = round(invested / units, 4)
        if invested is None and avg_nav is not None and units:
            invested = round(avg_nav * units, 2)
        if current_nav is None and current_value is not None and units not in (None, 0):
            current_nav = round(current_value / units, 4)
        if current_value is None and current_nav is not None and units:
            current_value = round(current_nav * units, 2)
        if avg_nav is None or invested is None:
            errors.append("Average NAV/purchase cost is missing.")
        if current_nav is None or current_value is None:
            errors.append("Current NAV/value is missing.")
        category = normalize_category(self._value(mapping, values, "category")) or infer_category(scheme_name)
        plan_type = self._value(mapping, values, "plan_type") or infer_plan(scheme_name)
        option_type = self._value(mapping, values, "option_type") or infer_option(scheme_name)
        notes_bits = []
        rating = self._value(mapping, values, "research_recommends")
        if rating:
            notes_bits.append(f"Provider research rating: {rating}")
        notes = self._value(mapping, values, "notes")
        if notes:
            notes_bits.append(notes)
        row_date = _iso_date(self._value(mapping, values, "statement_date")) or statement_date
        return {
            "kind": "mutual_fund",
            "scheme_name": str(scheme_name).strip(),
            "amc": self._value(mapping, values, "amc"),
            "category": category,
            "plan_type": plan_type,
            "option_type": option_type,
            "scheme_code": self._value(mapping, values, "scheme_code"),
            "isin": (self._value(mapping, values, "isin") or "").upper() or None,
            "folio": self._value(mapping, values, "folio"),
            "units": units,
            "avg_nav": avg_nav,
            "invested_amount": invested,
            "current_nav": current_nav,
            "current_value": current_value,
            "statement_date": row_date,
            "reported_xirr": _num(self._value(mapping, values, "reported_xirr")),
            "expense_ratio": _num(self._value(mapping, values, "expense_ratio")),
            "notes": " | ".join(notes_bits) or None,
            "broker": self.broker_name,
            "broker_code": self.broker_code,
            "source": f"{self.broker_name} statement ({sheet_name})",
            "source_row_json": json.dumps(raw, default=str),
            "valid": not errors,
            "validation_errors": errors,
        }

    def _transaction_draft(self, mapping, values, raw, statement_date) -> dict | None:
        transaction_date = _iso_date(self._value(mapping, values, "transaction_date")) or statement_date
        transaction_type = self._value(mapping, values, "transaction_type")
        symbol = self._value(mapping, values, "symbol")
        isin = (self._value(mapping, values, "isin") or "").upper() or None
        if not transaction_type or (not symbol and not isin):
            return None
        quantity = _num(self._value(mapping, values, "quantity"))
        price = _num(self._value(mapping, values, "price"))
        amount = _num(self._value(mapping, values, "amount"))
        if amount is None and quantity is not None and price is not None:
            amount = round(quantity * price, 2)
        return {
            "kind": "transaction",
            "transaction_date": transaction_date,
            "transaction_type": str(transaction_type).strip(),
            "symbol": symbol,
            "isin": isin,
            "quantity": quantity,
            "price": price,
            "amount": amount,
            "charges": _num(self._value(mapping, values, "charges")),
            "notes": self._value(mapping, values, "notes"),
            "source_row_json": json.dumps(raw, default=str),
            "valid": bool(transaction_date and transaction_type and (symbol or isin)),
            "validation_errors": [] if transaction_date else ["Transaction date is missing."],
        }

    # --- PDF best effort ----------------------------------------------------
    def _parse_pdf(self, content: bytes, statement_date: str | None, result: ParseResult) -> None:
        from pypdf import PdfReader

        result.warnings.append(
            "PDF extraction is best-effort. Review every extracted row; quantities, prices and identifiers may need correction."
        )
        try:
            reader = PdfReader(io.BytesIO(content))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:
            result.errors.append(f"Could not read PDF: {str(exc)[:180]}")
            return
        result.detected_format = f"{self.broker_name} PDF (best-effort)"
        found = 0
        for raw_line in text.splitlines():
            line = re.sub(r"\s+", " ", raw_line).strip()
            if len(line) < 20:
                continue
            isin_match = ISIN_RE.search(line)
            if not isin_match:
                continue
            isin = isin_match.group(1).upper()
            name = line[: isin_match.start()].strip(" -|") or None
            numbers = [_num(token) for token in NUMBER_RE.findall(line[isin_match.end():])]
            numbers = [number for number in numbers if number is not None]
            if len(numbers) < 3:
                continue
            if "fund" in (name or "").lower() or "mutual" in (name or "").lower():
                draft = {
                    "kind": "mutual_fund",
                    "scheme_name": name or isin,
                    "isin": isin,
                    "units": numbers[0],
                    "avg_nav": numbers[1],
                    "invested_amount": round(numbers[0] * numbers[1], 2),
                    "current_nav": numbers[2],
                    "current_value": round(numbers[0] * numbers[2], 2) if len(numbers) < 4 else numbers[3],
                    "statement_date": statement_date,
                    "broker": self.broker_name,
                    "broker_code": self.broker_code,
                    "source": f"{self.broker_name} PDF (best-effort)",
                    "source_row_json": json.dumps({"line": line}),
                    "valid": True,
                    "validation_errors": [],
                }
                result.mf_drafts.append(draft)
            else:
                draft = {
                    "kind": "stock",
                    "symbol": name or isin,
                    "exchange": self.default_exchange,
                    "company_name": name,
                    "isin": isin,
                    "quantity": numbers[0],
                    "avg_price": numbers[1],
                    "invested_value": round(numbers[0] * numbers[1], 2),
                    "statement_price": numbers[2],
                    "statement_value": round(numbers[0] * numbers[2], 2),
                    "statement_pnl": round(numbers[0] * (numbers[2] - numbers[1]), 2),
                    "statement_pnl_pct": round((numbers[2] / numbers[1] - 1) * 100, 2) if numbers[1] else None,
                    "statement_date": statement_date,
                    "broker": self.broker_name,
                    "broker_code": self.broker_code,
                    "source": f"{self.broker_name} PDF (best-effort)",
                    "source_row_json": json.dumps({"line": line}),
                    "use_statement_valuation": True,
                    "valid": True,
                    "validation_errors": [],
                }
                result.stock_drafts.append(draft)
            found += 1
        if not found:
            result.warnings.append("No holdings rows could be extracted from the PDF; use a CSV/Excel export or enter records manually.")

    # --- finalisation -------------------------------------------------------
    def _finalise(self, result: ParseResult) -> None:
        if not result.detected_format:
            if result.stock_drafts and result.mf_drafts:
                result.detected_format = f"{self.broker_name} mixed holdings"
            elif result.stock_drafts:
                result.detected_format = f"{self.broker_name} equity holdings"
            elif result.mf_drafts:
                result.detected_format = f"{self.broker_name} mutual fund holdings"
            elif result.transaction_drafts:
                result.detected_format = f"{self.broker_name} transactions"
        if not self.format_verified:
            result.warnings.append(
                f"{self.broker_name} format is supported with a best-effort column mapping; verify every row before committing."
            )
        investment_type = result.investment_type
        if investment_type == "equity":
            if not result.stock_drafts and result.mf_drafts:
                result.warnings.append(
                    "No equity holdings were found. This file appears to contain mutual funds; select 'Mutual Funds' or 'Both'."
                )
            result.mf_drafts = []
            result.transaction_drafts = []
        elif investment_type == "mutual_funds":
            if not result.mf_drafts and result.stock_drafts:
                result.warnings.append(
                    "No mutual fund holdings were found. This file appears to contain equity holdings; select 'Equity' or 'Both'."
                )
            result.stock_drafts = []
            result.transaction_drafts = []
        elif investment_type == "both":
            pass
        else:
            result.errors.append("Investment type must be equity, mutual_funds or both.")


class ICICIDirectParser(BasePortfolioParser):
    broker_code = "icici"
    broker_name = "ICICI Direct"
    format_verified = True
    prefer_statement_valuation = True  # ICICI's stock export uses internal short codes; statement values are reliable.

    stock_aliases = _merge_aliases(
        STOCK_ALIASES,
        {
            "symbol": ["stock symbol"],
            "company_name": ["company name"],
            "isin": ["isin code"],
            "quantity": ["qty"],
            "avg_price": ["average cost price"],
            "statement_price": ["current market price"],
            "invested_value": ["value at cost"],
            "statement_value": ["value at market price"],
            "statement_pnl": ["unrealized profit loss"],
            "statement_pnl_pct": ["unrealized profit loss pct"],
            "realized_pnl": ["realized profit loss"],
            "day_change_pct": ["pct change over prev close"],
        },
    )
    mf_aliases = _merge_aliases(
        MF_ALIASES,
        {
            "amc": ["fund"],
            "scheme_name": ["scheme"],
            "category": ["sub category", "category"],
            "units": ["units held"],
            "avg_nav": ["average cost price"],
            "invested_amount": ["value at cost"],
            "current_nav": ["last recorded nav"],
            "current_value": ["value at nav"],
            "statement_date": ["last recorded nav on"],
            "reported_xirr": ["xirr pct"],
            "research_recommends": ["research recommends"],
        },
    )


class ZerodhaParser(BasePortfolioParser):
    broker_code = "zerodha"
    broker_name = "Zerodha"
    format_verified = True
    prefer_statement_valuation = False

    def _load_tables(self, suffix: str, content: bytes, result: ParseResult):
        tables = super()._load_tables(suffix, content, result)
        names = {name.strip().lower() for name, _ in tables}
        if "combined" in names and ({"equity", "mutual funds"} & names):
            # Prefer the dedicated Equity / Mutual Funds sheets when both exist.
            tables = [(name, frame) for name, frame in tables if name.strip().lower() != "combined"]
        return tables


class GrowwParser(BasePortfolioParser):
    broker_code = "groww"
    broker_name = "Groww"

    stock_aliases = _merge_aliases(
        STOCK_ALIASES,
        {
            "company_name": ["stock name", "company name"],
            "symbol": ["symbol", "nse symbol", "bse symbol", "trading symbol"],
            "avg_price": ["average buy price", "avg buy price", "average price"],
            "statement_price": ["current price", "ltp", "closing price"],
            "invested_value": ["invested value", "invested amount", "investment"],
            "statement_value": ["current value", "market value", "present value"],
            "statement_pnl": ["p and l", "profit and loss", "unrealized p and l", "unrealized pnl"],
            "statement_pnl_pct": ["p and l pct", "returns", "return pct", "pnl pct"],
        },
    )


class AngelOneParser(BasePortfolioParser):
    broker_code = "angelone"
    broker_name = "Angel One"

    stock_aliases = _merge_aliases(
        STOCK_ALIASES,
        {
            "symbol": ["symbol", "trading symbol", "scrip"],
            "company_name": ["company name", "stock name", "scrip name"],
            "avg_price": ["average price", "avg price", "buy average", "average buy price"],
            "statement_price": ["ltp", "current price", "closing price"],
            "invested_value": ["invested value", "invested amount", "buy value"],
            "statement_value": ["current value", "market value"],
            "statement_pnl": ["p and l", "pnl", "unrealized p and l"],
            "statement_pnl_pct": ["p and l pct", "pnl pct", "returns"],
        },
    )


class UpstoxParser(BasePortfolioParser):
    broker_code = "upstox"
    broker_name = "Upstox"

    stock_aliases = _merge_aliases(
        STOCK_ALIASES,
        {
            "symbol": ["instrument", "symbol", "trading symbol"],
            "company_name": ["company name", "instrument name", "stock name"],
            "avg_price": ["average price", "avg price", "buy price"],
            "statement_price": ["ltp", "current price", "closing price"],
            "invested_value": ["invested value", "invested amount"],
            "statement_value": ["current value", "market value"],
            "statement_pnl": ["p and l", "pnl", "unrealized p and l"],
            "statement_pnl_pct": ["p and l pct", "pnl pct", "returns"],
        },
    )


class HDFCSecuritiesParser(BasePortfolioParser):
    broker_code = "hdfcsec"
    broker_name = "HDFC Securities"

    stock_aliases = _merge_aliases(
        STOCK_ALIASES,
        {
            "symbol": ["stock symbol", "symbol", "scrip code"],
            "company_name": ["company name", "stock name", "scrip name"],
            "avg_price": ["average price", "avg price", "average cost", "purchase price"],
            "statement_price": ["current price", "market price", "closing price", "ltp"],
            "invested_value": ["invested value", "value at cost", "invested amount"],
            "statement_value": ["current value", "market value", "value at market price"],
            "statement_pnl": ["unrealized p and l", "unrealized profit loss", "p and l", "pnl"],
            "statement_pnl_pct": ["unrealized p and l pct", "unrealized profit loss pct", "p and l pct"],
        },
    )


class OtherBrokerParser(BasePortfolioParser):
    broker_code = "other"
    broker_name = "Other broker"


PARSERS: dict[str, type[BasePortfolioParser]] = {
    "icici": ICICIDirectParser,
    "zerodha": ZerodhaParser,
    "groww": GrowwParser,
    "angelone": AngelOneParser,
    "upstox": UpstoxParser,
    "hdfcsec": HDFCSecuritiesParser,
    "other": OtherBrokerParser,
}


def get_parser(broker_code: str) -> BasePortfolioParser:
    code = (broker_code or "other").strip().lower()
    parser_cls = PARSERS.get(code)
    if not parser_cls:
        raise ValueError(f"Unsupported broker '{broker_code}'. Supported: {', '.join(sorted(PARSERS))}")
    return parser_cls()
