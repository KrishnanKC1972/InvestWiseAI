"""Multi-broker portfolio import, reconciliation and consolidated reporting.

Broker-wise holdings remain separate records (keyed by broker account and
ISIN/symbol); consolidated stock and scheme summaries are reporting views only.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from ..config import settings
from . import mutual_funds
from .symbol_mapping import apply_equity_mappings_to_holdings, get_equity_mapping_dict
from .broker_parsers import SUPPORTED_EXTENSIONS, ParseResult, get_parser
from .finance_math import hash_identifier, mask_identifier, parse_date, safe_json_load
from .market_data import get_sector
from .portfolio import value_holdings

INVESTMENT_TYPES = {"equity", "mutual_funds", "both"}


class DuplicateImportError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pending_dir(user_id: str) -> Path:
    path = settings.statements_root / user_id / "pending"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _pending_candidates(user_id: str, file_hash: str, filename: str | None) -> list[Path]:
    directory = _pending_dir(user_id)
    suffix = Path(filename or "").suffix.lower()
    if suffix in SUPPORTED_EXTENSIONS:
        return [directory / f"{file_hash}{suffix}"]
    return sorted(directory.glob(f"{file_hash}.*"))


def _save_pending_statement(user_id: str, file_hash: str, filename: str | None, content: bytes) -> Path | None:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        return None
    target = _pending_dir(user_id) / f"{file_hash}{suffix}"
    temp = target.with_name(f".{target.name}.tmp")
    try:
        temp.write_bytes(content)
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, target)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        return target
    except OSError:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def _promote_pending_statement(user_id: str, import_id: str, file_hash: str | None, filename: str | None) -> str | None:
    if not file_hash:
        return None
    pending = next((path for path in _pending_candidates(user_id, file_hash, filename) if path.is_file()), None)
    if pending is None:
        return None
    destination_dir = settings.statements_root / user_id
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"{import_id}{pending.suffix.lower()}"
    try:
        os.replace(pending, destination)
        try:
            os.chmod(destination, 0o600)
        except OSError:
            pass
        return str(destination.relative_to(settings.data_dir)).replace("\\", "/")
    except OSError:
        return None


def _serialize_import_row(row) -> dict:
    item = dict(row)
    stored_path = item.pop("stored_path", None)
    item["summary"] = safe_json_load(item.pop("summary_json", "{}"), {})
    item["reconciliation"] = safe_json_load(item.pop("reconciliation_json", "{}"), {})
    item["warnings"] = safe_json_load(item.pop("warnings_json", "[]"), [])
    item["has_original_file"] = bool(stored_path and (settings.data_dir / stored_path).is_file())
    return item


def original_statement_file(conn, user_id: str, import_id: str) -> tuple[Path | None, str | None]:
    row = conn.execute(
        "SELECT filename, stored_path FROM portfolio_imports WHERE id=? AND user_id=?",
        (import_id, user_id),
    ).fetchone()
    if not row or not row["stored_path"]:
        return None, None
    root = settings.statements_root.resolve()
    path = (settings.data_dir / row["stored_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None, None
    return path, row["filename"]


def _f(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None


def _iso_date(value, default_today: bool = True) -> str | None:
    if value in (None, ""):
        return date.today().isoformat() if default_today else None
    parsed = parse_date(value)
    if not parsed:
        raise ValueError("statement_date must be a valid date (YYYY-MM-DD)")
    return parsed.isoformat()


def _broker_info(conn: sqlite3.Connection, broker_code: str) -> dict:
    code = (broker_code or "").strip().lower()
    row = conn.execute("SELECT * FROM brokers WHERE code=?", (code,)).fetchone()
    parser = get_parser(code)
    if row:
        return {
            "code": row["code"], "name": row["name"], "supported_types": row["supported_types"],
            "format_verified": bool(row["format_verified"]), "notes": row["notes"],
        }
    return {
        "code": code, "name": parser.broker_name,
        "supported_types": "equity,mutual_funds,both",
        "format_verified": parser.format_verified, "notes": None,
    }


def list_brokers(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM brokers WHERE active=1").fetchall()
    order = ["icici", "zerodha", "groww", "angelone", "upstox", "hdfcsec", "other"]
    items = [
        {
            "code": row["code"], "name": row["name"], "supported_types": row["supported_types"],
            "format_verified": bool(row["format_verified"]), "notes": row["notes"],
        }
        for row in rows
    ]
    items.sort(key=lambda item: order.index(item["code"]) if item["code"] in order else 99)
    return items


def _find_account(conn, user_id: str, broker_code: str, account_label: str) -> dict | None:
    label = (account_label or "Primary").strip() or "Primary"
    row = conn.execute(
        "SELECT * FROM broker_accounts WHERE user_id=? AND broker_code=? AND lower(account_label)=lower(?)",
        (user_id, broker_code, label),
    ).fetchone()
    return dict(row) if row else None


def _get_or_create_account(
    conn, user_id: str, broker_code: str, broker_name: str, account_label: str, account_identifier: str | None = None
) -> dict:
    label = (account_label or "Primary").strip() or "Primary"
    existing = _find_account(conn, user_id, broker_code, label)
    if existing:
        return existing
    now = _now()
    account_id = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO broker_accounts
           (id,user_id,broker_code,broker_name,account_label,account_identifier_masked,account_identifier_hash,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            account_id, user_id, broker_code, broker_name, label,
            mask_identifier(account_identifier), hash_identifier(account_identifier), now, now,
        ),
    )
    conn.commit()
    return {
        "id": account_id, "user_id": user_id, "broker_code": broker_code, "broker_name": broker_name,
        "account_label": label, "account_identifier_masked": mask_identifier(account_identifier),
    }


def _stock_storage_key(row: dict) -> str:
    identifier = (row.get("isin") or f"{row.get('symbol')}|{row.get('exchange') or 'NSE'}").upper()
    return f"{row.get('broker_account_id') or ''}|{identifier}"


def _stock_key(draft: dict, account_id: str | None) -> str:
    identifier = (draft.get("isin") or f"{draft.get('symbol')}|{draft.get('exchange') or 'NSE'}").upper()
    return f"{account_id or ''}|{identifier}"


def _existing_stock_map(conn, user_id: str, account_id: str | None) -> dict[str, dict]:
    if not account_id:
        return {}
    rows = conn.execute(
        "SELECT * FROM holdings WHERE user_id=? AND broker_account_id=?", (user_id, account_id)
    ).fetchall()
    return {_stock_storage_key(dict(row)): dict(row) for row in rows}


def _existing_mf_map(conn, user_id: str, account_id: str | None) -> dict[str, dict]:
    if not account_id:
        return {}
    rows = conn.execute(
        "SELECT * FROM mutual_funds WHERE user_id=? AND broker_account_id=?", (user_id, account_id)
    ).fetchall()
    return {row["dedupe_key"]: dict(row) for row in rows}


def _prepare_stock(
    draft: dict, broker: dict, account_id: str | None, account_label: str, statement_date: str
) -> dict:
    errors = list(draft.get("validation_errors") or [])
    symbol = str(draft.get("symbol") or "").strip() or None
    isin = str(draft.get("isin") or "").strip().upper() or None
    company = draft.get("company_name") or None
    if not symbol and not isin and not company:
        errors.append("Missing stock symbol, ISIN and company name.")
    identifier = symbol or isin or company or ""
    quantity = _f(draft.get("quantity"))
    avg_price = _f(draft.get("avg_price"))
    invested = _f(draft.get("invested_value"))
    statement_price = _f(draft.get("statement_price"))
    statement_value = _f(draft.get("statement_value"))
    statement_pnl = _f(draft.get("statement_pnl"))
    statement_pnl_pct = _f(draft.get("statement_pnl_pct"))
    if quantity is None or quantity <= 0:
        errors.append("Quantity must be greater than zero.")
    if avg_price is None and invested is not None and quantity:
        avg_price = round(invested / quantity, 4)
    if invested is None and avg_price is not None and quantity:
        invested = round(avg_price * quantity, 2)
    if avg_price is None:
        errors.append("Average purchase price is missing.")
    if statement_price is None and statement_value is not None and quantity:
        statement_price = round(statement_value / quantity, 4)
    if statement_value is None and statement_price is not None and quantity:
        statement_value = round(statement_price * quantity, 2)
    if statement_pnl is None and statement_value is not None and invested is not None:
        statement_pnl = round(statement_value - invested, 2)
    if statement_pnl_pct is None and statement_pnl is not None and invested:
        statement_pnl_pct = round(statement_pnl / invested * 100, 2)
    exchange = str(draft.get("exchange") or "NSE").upper()
    if exchange not in {"NSE", "BSE"}:
        exchange = "NSE"
    valid = not errors
    key = _stock_key({"symbol": identifier, "exchange": exchange, "isin": isin}, account_id)
    return {
        "kind": "stock",
        "symbol": identifier,
        "exchange": exchange,
        "company_name": company,
        "isin": isin,
        "sector": draft.get("sector"),
        "quantity": quantity,
        "avg_price": avg_price,
        "invested_value": invested,
        "statement_price": statement_price,
        "statement_value": statement_value,
        "statement_pnl": statement_pnl,
        "statement_pnl_pct": statement_pnl_pct,
        "statement_date": draft.get("statement_date") or statement_date,
        "broker": broker["name"],
        "broker_code": broker["code"],
        "broker_account_label": account_label,
        "source": draft.get("source") or f"{broker['name']} statement",
        "source_row_json": draft.get("source_row_json"),
        "use_statement_valuation": bool(draft.get("use_statement_valuation") and statement_price is not None),
        "valid": valid,
        "validation_errors": list(dict.fromkeys(errors)),
        "dedupe_key": key,
    }


MF_PREVIEW_KEYS = [
    "scheme_code", "scheme_name", "amc", "category", "plan_type", "option_type", "folio_masked",
    "folio_hash", "units", "avg_nav", "current_nav", "invested_amount", "current_value",
    "statement_date", "reported_xirr", "expense_ratio", "notes", "broker", "broker_account_label",
    "source", "source_row_json", "isin",
]


def _prepare_mf(
    draft: dict, broker: dict, account_id: str | None, account_label: str, statement_date: str
) -> dict:
    data = {
        **draft,
        "broker": broker["name"],
        "broker_account_id": account_id,
        "broker_account_label": account_label,
        "statement_date": draft.get("statement_date") or statement_date,
        "source": draft.get("source") or f"{broker['name']} statement",
    }
    normalised = mutual_funds.normalise_fund(data)
    errors: list[str] = []
    if not normalised["scheme_name"]:
        errors.append("Scheme name is missing.")
    if normalised["units"] is None or normalised["units"] <= 0:
        errors.append("Units held must be greater than zero.")
    if normalised["avg_nav"] is None or normalised["invested_amount"] is None:
        errors.append("Average purchase NAV / invested amount is missing.")
    if normalised["current_nav"] is None or normalised["current_value"] is None:
        errors.append("Current NAV / current value is missing.")
    preview = {key: normalised.get(key) for key in MF_PREVIEW_KEYS}
    preview["broker_code"] = broker["code"]
    preview["valid"] = not errors
    preview["validation_errors"] = errors
    preview["dedupe_key"] = normalised["dedupe_key"]
    return preview


def _duplicate_import(conn, user_id: str, broker_code: str, account_id: str | None, file_hash: str | None, investment_type: str) -> dict | None:
    if not file_hash:
        return None
    rows = conn.execute(
        """SELECT id, uploaded_at, filename, summary_json FROM portfolio_imports
           WHERE user_id=? AND broker_code=? AND COALESCE(broker_account_id,'')=COALESCE(?, '')
             AND file_hash=? AND investment_type=? AND status='committed'
           ORDER BY uploaded_at DESC""",
        (user_id, broker_code, account_id, file_hash, investment_type),
    ).fetchall()
    for row in rows:
        # If the user has deleted every holding and mutual fund created by that
        # import, the statement is no longer present in the portfolio and can
        # be imported again. Imports that only produced transactions remain
        # protected until those transactions are removed.
        has_position = conn.execute(
            """SELECT 1 FROM holdings WHERE user_id=? AND import_id=?
               UNION ALL
               SELECT 1 FROM mutual_funds WHERE user_id=? AND import_id=?
               LIMIT 1""",
            (user_id, row["id"], user_id, row["id"]),
        ).fetchone()
        if has_position:
            return dict(row)
        has_transaction = conn.execute(
            "SELECT 1 FROM portfolio_transactions WHERE user_id=? AND import_id=? LIMIT 1",
            (user_id, row["id"]),
        ).fetchone()
        if has_transaction:
            return dict(row)
    return None


def _summary_counts(stock_drafts: list[dict], mf_drafts: list[dict], transaction_drafts: list[dict], parsed: ParseResult, duplicate_statement: bool) -> dict:
    valid_stock = [d for d in stock_drafts if d.get("valid")]
    valid_mf = [d for d in mf_drafts if d.get("valid")]
    all_valid = valid_stock + valid_mf
    new_holdings = sum(1 for d in all_valid if d.get("status") == "new")
    existing_holdings = sum(1 for d in all_valid if d.get("status") == "existing")
    duplicate_in_file = sum(1 for d in valid_stock + valid_mf if d.get("status") == "duplicate_in_file")
    invalid = sum(1 for d in stock_drafts + mf_drafts if not d.get("valid"))
    return {
        "stock_records": len(stock_drafts),
        "mf_records": len(mf_drafts),
        "transaction_records": len(transaction_drafts),
        "new_holdings": new_holdings,
        "existing_holdings": existing_holdings,
        "potential_duplicates": duplicate_in_file + (len(all_valid) if duplicate_statement else 0),
        "duplicate_in_file": duplicate_in_file,
        "invalid_records": invalid,
        "unrecognized_rows": parsed.unrecognized_rows,
        "duplicate_statement": duplicate_statement,
    }


def preview_import(
    conn,
    user_id: str,
    *,
    broker_code: str,
    investment_type: str,
    filename: str,
    content: bytes,
    statement_date: str | None = None,
    broker_account_label: str = "Primary",
    broker_account_identifier: str | None = None,
) -> dict:
    investment_type = (investment_type or "both").strip().lower()
    if investment_type not in INVESTMENT_TYPES:
        raise ValueError("investment_type must be equity, mutual_funds or both")
    broker = _broker_info(conn, broker_code)
    statement_date = _iso_date(statement_date)
    label = (broker_account_label or "Primary").strip() or "Primary"
    account = _find_account(conn, user_id, broker["code"], label)
    account_id = account["id"] if account else None
    parser = get_parser(broker["code"])
    parsed = parser.parse(filename, content, investment_type, statement_date)
    warnings = list(parsed.warnings)
    errors = list(parsed.errors)
    enriched_mf, enrich_warnings = mutual_funds.enrich_drafts(parsed.mf_drafts)
    warnings.extend(enrich_warnings)
    if parsed.mf_drafts:
        warnings.append(
            "Mutual fund scheme codes are matched with MFAPI by ISIN or name where possible; "
            "matched current NAVs may be refreshed while the original statement row is preserved in source_row_json."
        )
    file_hash = hashlib.sha256(content).hexdigest()
    previous = _duplicate_import(conn, user_id, broker["code"], account_id, file_hash, investment_type)
    duplicate_statement = previous is not None
    if not duplicate_statement and (parsed.stock_drafts or parsed.mf_drafts or parsed.transaction_drafts):
        # Keep the original upload in a private per-user pending area until the user commits.
        _save_pending_statement(user_id, file_hash, filename, content)

    include_stocks = investment_type in {"equity", "both"} and bool(parsed.stock_drafts)
    include_mf = investment_type in {"mutual_funds", "both"} and bool(parsed.mf_drafts)
    existing_stock = _existing_stock_map(conn, user_id, account_id) if include_stocks else {}
    existing_mf = _existing_mf_map(conn, user_id, account_id) if include_mf else {}
    stock_drafts: list[dict] = []
    stock_keys: set[str] = set()
    seen_stock: set[str] = set()
    for raw in parsed.stock_drafts:
        prepared = _prepare_stock(raw, broker, account_id, label, statement_date)
        key = prepared["dedupe_key"]
        stock_keys.add(key)
        if not prepared["valid"]:
            prepared["status"] = "invalid"
        elif key in seen_stock:
            prepared["status"] = "duplicate_in_file"
        elif key in existing_stock:
            prepared["status"] = "existing"
        else:
            prepared["status"] = "new"
        seen_stock.add(key)
        stock_drafts.append(prepared)

    mf_drafts: list[dict] = []
    mf_keys: set[str] = set()
    seen_mf: set[str] = set()
    for raw in enriched_mf:
        prepared = _prepare_mf(raw, broker, account_id, label, statement_date)
        key = prepared["dedupe_key"]
        mf_keys.add(key)
        if not prepared["valid"]:
            prepared["status"] = "invalid"
        elif key in seen_mf:
            prepared["status"] = "duplicate_in_file"
        elif key in existing_mf:
            prepared["status"] = "existing"
        else:
            prepared["status"] = "new"
        seen_mf.add(key)
        mf_drafts.append(prepared)

    missing: list[dict] = []
    if account_id:
        for key, row in existing_stock.items():
            if key not in stock_keys:
                missing.append({
                    "kind": "stock", "symbol": row.get("symbol"), "company_name": row.get("company_name"),
                    "isin": row.get("isin"), "quantity": row.get("quantity"), "avg_price": row.get("avg_price"),
                    "broker": row.get("broker"), "broker_account_label": row.get("broker_account_label"),
                    "statement_date": row.get("statement_date"),
                })
        for key, row in existing_mf.items():
            if key not in mf_keys:
                missing.append({
                    "kind": "mutual_fund", "scheme_name": row.get("scheme_name"), "units": row.get("units"),
                    "invested_amount": row.get("invested_amount"), "current_value": row.get("current_value"),
                    "broker": row.get("broker"), "broker_account_label": row.get("broker_account_label"),
                    "statement_date": row.get("statement_date"),
                })

    summary = _summary_counts(stock_drafts, mf_drafts, parsed.transaction_drafts, parsed, duplicate_statement)
    summary["missing_from_statement"] = len(missing)
    if duplicate_statement:
        warnings.append(
            "This exact statement was already imported for this broker account. Committing it again is blocked to prevent duplicates."
        )
    return {
        "broker": broker,
        "investment_type": investment_type,
        "statement_date": statement_date,
        "broker_account": {
            "label": label, "existing": bool(account), "id": account_id,
            "identifier_masked": account.get("account_identifier_masked") if account else mask_identifier(broker_account_identifier),
        },
        "file_hash": file_hash,
        "detected_format": parsed.detected_format,
        "sheets": parsed.sheets,
        "summary": summary,
        "stock_drafts": stock_drafts,
        "mf_drafts": mf_drafts,
        "transaction_drafts": parsed.transaction_drafts,
        "missing_from_statement": missing,
        "duplicate_statement": duplicate_statement,
        "previous_import": (
            {"id": previous["id"], "uploaded_at": previous["uploaded_at"], "filename": previous["filename"]}
            if previous else None
        ),
        "warnings": list(dict.fromkeys(warnings)),
        "errors": errors,
        "note": "Nothing has been saved yet. Review every row, then confirm the import.",
    }


def commit_import(conn, user_id: str, payload: dict) -> dict:
    broker_code = str(payload.get("broker") or "").strip().lower()
    investment_type = str(payload.get("investment_type") or "both").strip().lower()
    if investment_type not in INVESTMENT_TYPES:
        raise ValueError("investment_type must be equity, mutual_funds or both")
    broker = _broker_info(conn, broker_code)
    statement_date = _iso_date(payload.get("statement_date"))
    label = str(payload.get("broker_account_label") or "Primary").strip() or "Primary"
    account = _get_or_create_account(
        conn, user_id, broker["code"], broker["name"], label, payload.get("broker_account_identifier")
    )
    account_id = account["id"]
    file_hash = str(payload.get("file_hash") or "").strip() or None
    previous = _duplicate_import(conn, user_id, broker["code"], account_id, file_hash, investment_type)
    if previous and not bool(payload.get("allow_duplicate")):
        raise DuplicateImportError(
            f"This exact statement was already imported on {previous['uploaded_at']} (import {previous['id']}). "
            "No changes were made."
        )
    stock_drafts = payload.get("stock_drafts") or []
    mf_drafts = payload.get("mf_drafts") or []
    transaction_drafts = payload.get("transaction_drafts") or []
    close_missing = bool(payload.get("close_missing"))
    filename = payload.get("filename") or "statement"
    import_id = str(uuid.uuid4())
    now = _now()
    include_stocks = investment_type in {"equity", "both"} and bool(stock_drafts)
    include_mf = investment_type in {"mutual_funds", "both"} and bool(mf_drafts)
    existing_stock = _existing_stock_map(conn, user_id, account_id) if include_stocks else {}
    existing_mf = _existing_mf_map(conn, user_id, account_id) if include_mf else {}

    stock_reconciliation: list[dict] = []
    mf_reconciliation: list[dict] = []
    statement_stock_keys: set[str] = set()
    statement_mf_keys: set[str] = set()
    seen_stock: set[str] = set()
    seen_mf: set[str] = set()
    created = updated = unchanged = increased = reduced = skipped_invalid = skipped_duplicate = older_skipped = 0

    for raw in stock_drafts:
        prepared = _prepare_stock(raw, broker, account_id, label, statement_date)
        key = prepared["dedupe_key"]
        statement_stock_keys.add(key)
        if not prepared["valid"]:
            skipped_invalid += 1
            continue
        if key in seen_stock:
            skipped_duplicate += 1
            continue
        seen_stock.add(key)
        existing = existing_stock.get(key)
        old_qty = _f(existing.get("quantity")) if existing else None
        new_qty = prepared["quantity"]
        if existing:
            old_date = parse_date(existing.get("statement_date"))
            new_date = parse_date(prepared["statement_date"])
            if old_date and new_date and new_date < old_date:
                older_skipped += 1
                stock_reconciliation.append({
                    "kind": "stock", "symbol": prepared["symbol"], "isin": prepared["isin"],
                    "status": "skipped_older_statement", "old_quantity": old_qty, "new_quantity": new_qty,
                    "delta_quantity": 0, "statement_date": prepared["statement_date"],
                })
                continue
            conn.execute(
                """UPDATE holdings SET symbol=?, exchange=?, quantity=?, avg_price=?, sector=COALESCE(?, sector),
                   broker=?, broker_account_id=?, broker_account_label=?, isin=?, company_name=?,
                   statement_date=?, statement_price=?, statement_value=?, statement_pnl=?, statement_pnl_pct=?,
                   use_statement_valuation=?, import_id=?, source=?, source_row_json=?, updated_at=?
                   WHERE id=? AND user_id=?""",
                (
                    prepared["symbol"], prepared["exchange"], prepared["quantity"], prepared["avg_price"],
                    prepared["sector"], broker["name"], account_id, label, prepared["isin"],
                    prepared["company_name"], prepared["statement_date"], prepared["statement_price"],
                    prepared["statement_value"], prepared["statement_pnl"], prepared["statement_pnl_pct"],
                    1 if prepared["use_statement_valuation"] else 0, import_id, prepared["source"],
                    prepared["source_row_json"], now, existing["id"], user_id,
                ),
            )
            if old_qty is not None and new_qty is not None:
                delta = round(new_qty - old_qty, 6)
                if delta > 1e-6:
                    status = "increased"
                    increased += 1
                elif delta < -1e-6:
                    status = "reduced"
                    reduced += 1
                else:
                    status = "unchanged"
                    unchanged += 1
            else:
                delta = 0.0
                status = "updated"
            updated += 1
            stock_reconciliation.append({
                "kind": "stock", "symbol": prepared["symbol"], "company_name": prepared["company_name"],
                "isin": prepared["isin"], "status": status, "old_quantity": old_qty,
                "new_quantity": new_qty, "delta_quantity": delta, "statement_date": prepared["statement_date"],
                "broker": broker["name"], "broker_account_label": label,
            })
        else:
            sector = prepared["sector"] or get_sector(prepared["symbol"])
            conn.execute(
                """INSERT INTO holdings
                   (id,user_id,symbol,exchange,quantity,avg_price,purchase_date,sector,broker,broker_account_id,
                    broker_account_label,isin,company_name,statement_date,statement_price,statement_value,
                    statement_pnl,statement_pnl_pct,use_statement_valuation,import_id,source,source_row_json,
                    created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), user_id, prepared["symbol"], prepared["exchange"], prepared["quantity"],
                    prepared["avg_price"], None, sector, broker["name"], account_id, label, prepared["isin"],
                    prepared["company_name"], prepared["statement_date"], prepared["statement_price"],
                    prepared["statement_value"], prepared["statement_pnl"], prepared["statement_pnl_pct"],
                    1 if prepared["use_statement_valuation"] else 0, import_id, prepared["source"],
                    prepared["source_row_json"], now, now,
                ),
            )
            created += 1
            stock_reconciliation.append({
                "kind": "stock", "symbol": prepared["symbol"], "company_name": prepared["company_name"],
                "isin": prepared["isin"], "status": "new", "old_quantity": None,
                "new_quantity": new_qty, "delta_quantity": new_qty,
                "statement_date": prepared["statement_date"], "broker": broker["name"], "broker_account_label": label,
            })

    for raw in mf_drafts:
        prepared = _prepare_mf(raw, broker, account_id, label, statement_date)
        key = prepared["dedupe_key"]
        statement_mf_keys.add(key)
        if not prepared["valid"]:
            skipped_invalid += 1
            continue
        if key in seen_mf:
            skipped_duplicate += 1
            continue
        seen_mf.add(key)
        existing = existing_mf.get(key)
        save_data = {k: v for k, v in prepared.items() if k not in {"valid", "validation_errors", "status", "dedupe_key"}}
        save_data["broker_account_id"] = account_id
        save_data["broker_account_label"] = label
        save_data["import_id"] = import_id
        save_data["statement_date"] = prepared.get("statement_date") or statement_date
        save_data["source"] = prepared.get("source") or f"{broker['name']} statement"
        old_units = _f(existing.get("units")) if existing else None
        new_units = _f(prepared.get("units"))
        try:
            saved, was_created = mutual_funds.save_fund(
                conn, user_id, save_data, fund_id=existing["id"] if existing else None
            )
        except Exception:
            skipped_invalid += 1
            continue
        if was_created and not existing:
            created += 1
            status = "new"
        else:
            updated += 1
            if old_units is not None and new_units is not None:
                delta = round(new_units - old_units, 6)
                if delta > 1e-6:
                    status = "increased"
                    increased += 1
                elif delta < -1e-6:
                    status = "reduced"
                    reduced += 1
                else:
                    status = "unchanged"
                    unchanged += 1
            else:
                status = "updated"
        mf_reconciliation.append({
            "kind": "mutual_fund", "scheme_name": prepared.get("scheme_name"), "status": status,
            "old_units": old_units, "new_units": new_units,
            "delta_units": round((new_units or 0) - (old_units or 0), 6) if old_units is not None else (new_units or 0),
            "statement_date": prepared.get("statement_date") or statement_date,
            "broker": broker["name"], "broker_account_label": label,
        })

    transaction_count = 0
    for raw in transaction_drafts:
        if not raw.get("valid", True):
            continue
        tx_type = raw.get("transaction_type")
        if not tx_type:
            continue
        conn.execute(
            """INSERT INTO portfolio_transactions
               (id,user_id,broker_code,broker_account_id,import_id,transaction_date,transaction_type,
                symbol,isin,quantity,price,amount,charges,notes,source,source_row_json,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                str(uuid.uuid4()), user_id, broker["code"], account_id, import_id,
                raw.get("transaction_date") or statement_date, str(tx_type).strip(),
                raw.get("symbol"), raw.get("isin"), _f(raw.get("quantity")), _f(raw.get("price")),
                _f(raw.get("amount")), _f(raw.get("charges")), raw.get("notes"), filename,
                raw.get("source_row_json"), now,
            ),
        )
        transaction_count += 1

    missing_reconciliation: list[dict] = []
    closed_positions: list[dict] = []
    for key, row in existing_stock.items():
        if key in statement_stock_keys:
            continue
        entry = {
            "kind": "stock", "symbol": row.get("symbol"), "company_name": row.get("company_name"),
            "isin": row.get("isin"), "quantity": row.get("quantity"), "avg_price": row.get("avg_price"),
            "statement_date": row.get("statement_date"), "status": "missing_from_statement",
            "broker": broker["name"], "broker_account_label": label,
        }
        if close_missing:
            price = _f(row.get("statement_price")) or _f(row.get("avg_price")) or 0.0
            conn.execute(
                """INSERT INTO portfolio_transactions
                   (id,user_id,broker_code,broker_account_id,import_id,transaction_date,transaction_type,
                    symbol,isin,quantity,price,amount,notes,source,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), user_id, broker["code"], account_id, import_id, statement_date,
                    "closed_in_snapshot", row.get("symbol"), row.get("isin"), row.get("quantity"),
                    price, round((row.get("quantity") or 0) * price, 2),
                    "Closed because it was absent from a user-confirmed complete snapshot.",
                    filename, now,
                ),
            )
            conn.execute("DELETE FROM holdings WHERE id=? AND user_id=?", (row["id"], user_id))
            entry["status"] = "closed"
            closed_positions.append(entry)
        missing_reconciliation.append(entry)

    for key, row in existing_mf.items():
        if key in statement_mf_keys:
            continue
        entry = {
            "kind": "mutual_fund", "scheme_name": row.get("scheme_name"), "units": row.get("units"),
            "invested_amount": row.get("invested_amount"), "current_value": row.get("current_value"),
            "statement_date": row.get("statement_date"), "status": "missing_from_statement",
            "broker": broker["name"], "broker_account_label": label,
        }
        if close_missing:
            conn.execute(
                """INSERT INTO portfolio_transactions
                   (id,user_id,broker_code,broker_account_id,import_id,transaction_date,transaction_type,
                    symbol,quantity,price,amount,notes,source,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), user_id, broker["code"], account_id, import_id, statement_date,
                    "mutual_fund_closed_in_snapshot", row.get("scheme_name"), row.get("units"),
                    row.get("current_nav"), row.get("current_value"),
                    "Closed because it was absent from a user-confirmed complete snapshot.",
                    filename, now,
                ),
            )
            conn.execute("DELETE FROM mutual_funds WHERE id=? AND user_id=?", (row["id"], user_id))
            entry["status"] = "closed"
            closed_positions.append(entry)
        missing_reconciliation.append(entry)

    summary = {
        "stock_records": len(stock_drafts),
        "mf_records": len(mf_drafts),
        "transaction_records": len(transaction_drafts),
        "new_holdings": created,
        "existing_holdings": updated,
        "increased": increased,
        "reduced": reduced,
        "unchanged": unchanged,
        "closed_positions": len(closed_positions),
        "missing_from_statement": len(missing_reconciliation) - len(closed_positions),
        "skipped_invalid": skipped_invalid,
        "skipped_duplicate": skipped_duplicate,
        "skipped_older_statement": older_skipped,
        "transactions_saved": transaction_count,
        "close_missing_confirmed": close_missing,
    }
    reconciliation = {
        "stock": stock_reconciliation,
        "mutual_funds": mf_reconciliation,
        "missing_from_statement": missing_reconciliation,
        "closed_positions": closed_positions,
    }
    stored_path = _promote_pending_statement(user_id, import_id, file_hash, filename)
    conn.execute(
        """INSERT INTO portfolio_imports
           (id,user_id,broker_code,broker_name,broker_account_id,broker_account_label,investment_type,
            filename,file_hash,statement_date,uploaded_at,status,source_format,summary_json,
            reconciliation_json,warnings_json,stored_path)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            import_id, user_id, broker["code"], broker["name"], account_id, label, investment_type,
            filename, file_hash, statement_date, now, "committed",
            payload.get("source_format") or payload.get("detected_format"),
            json.dumps(summary, default=str), json.dumps(reconciliation, default=str),
            json.dumps(payload.get("warnings") or [], default=str), stored_path,
        ),
    )
    conn.commit()
    return {
        "import_id": import_id,
        "status": "committed",
        "broker": broker,
        "broker_account": {
            "id": account_id, "label": label,
            "identifier_masked": account.get("account_identifier_masked"),
        },
        "investment_type": investment_type,
        "statement_date": statement_date,
        "summary": summary,
        "reconciliation": reconciliation,
        "warnings": payload.get("warnings") or [],
    }


def list_imports(conn, user_id: str, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        """SELECT * FROM portfolio_imports WHERE user_id=? ORDER BY uploaded_at DESC LIMIT ?""",
        (user_id, limit),
    ).fetchall()
    return [_serialize_import_row(row) for row in rows]


def get_import(conn, user_id: str, import_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM portfolio_imports WHERE id=? AND user_id=?", (import_id, user_id)
    ).fetchone()
    return _serialize_import_row(row) if row else None


def get_consolidated_portfolio(conn, user_id: str) -> dict:
    risk_row = conn.execute("SELECT risk_category FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    risk_category = risk_row["risk_category"] if risk_row else None
    raw_holdings = [dict(row) for row in conn.execute(
        "SELECT * FROM holdings WHERE user_id=? ORDER BY symbol, COALESCE(broker,'Manual'), COALESCE(broker_account_label,'')",
        (user_id,),
    ).fetchall()]
    mappings = get_equity_mapping_dict(conn, user_id)
    holdings = apply_equity_mappings_to_holdings(raw_holdings, mappings)
    valued = value_holdings(holdings)
    brokerwise_stocks = valued["items"]
    source_symbol_by_id = {row["id"]: row.get("source_symbol") for row in holdings}
    for item in brokerwise_stocks:
        item["source_symbol"] = source_symbol_by_id.get(item["id"]) or item.get("symbol")

    stock_groups: dict[str, dict] = {}
    total_stock_value = sum(item.get("market_value") or 0 for item in brokerwise_stocks)
    for item in brokerwise_stocks:
        key = (item.get("isin") or f"{item['symbol']}|{item['exchange']}").upper()
        group = stock_groups.setdefault(
            key,
            {
                "key": key,
                "symbol": item["symbol"],
                "company_name": item.get("company_name"),
                "isin": item.get("isin"),
                "exchange": item["exchange"],
                "sector": item.get("sector"),
                "quantity": 0.0,
                "invested": 0.0,
                "market_value": 0.0,
                "unrealized_pnl": 0.0,
                "brokers": [],
                "broker_count": 0,
            },
        )
        group["quantity"] += item.get("quantity") or 0.0
        group["invested"] += item.get("invested") or 0.0
        if item.get("market_value") is not None:
            group["market_value"] += item["market_value"]
        if item.get("unrealized_pnl") is not None:
            group["unrealized_pnl"] += item["unrealized_pnl"]
        if not group["company_name"] and item.get("company_name"):
            group["company_name"] = item.get("company_name")
        group["brokers"].append({
            "id": item["id"], "symbol": item.get("symbol"), "source_symbol": item.get("source_symbol") or item.get("symbol"), "broker": item.get("broker") or "Manual",
            "broker_account_label": item.get("broker_account_label"),
            "broker_account_id": item.get("broker_account_id"),
            "quantity": item.get("quantity"), "avg_price": item.get("avg_price"),
            "invested": item.get("invested"), "market_value": item.get("market_value"),
            "unrealized_pnl": item.get("unrealized_pnl"), "weight_pct": item.get("weight_pct"),
            "price": item.get("price"), "valuation_source": item.get("valuation_source"),
            "data_type": (item.get("quote") or {}).get("data_type"),
            "statement_date": item.get("statement_date"),
        })
    consolidated_stocks = []
    for group in stock_groups.values():
        # ICICI's export uses internal short codes; prefer a standard exchange symbol when
        # the same ISIN is also held through another broker.
        preferred = next(
            (row for row in group["brokers"] if row.get("broker") != "ICICI Direct" and row.get("symbol")),
            None,
        )
        if preferred:
            group["symbol"] = preferred["symbol"]
        group["broker_count"] = len({row["broker"] for row in group["brokers"]})
        group["weighted_avg_price"] = (
            round(group["invested"] / group["quantity"], 4) if group["quantity"] else None
        )
        group["weight_pct"] = round(group["market_value"] / total_stock_value * 100, 2) if total_stock_value else 0.0
        group["quantity"] = round(group["quantity"], 4)
        group["invested"] = round(group["invested"], 2)
        group["market_value"] = round(group["market_value"], 2)
        group["unrealized_pnl"] = round(group["unrealized_pnl"], 2)
        consolidated_stocks.append(group)
    consolidated_stocks.sort(key=lambda item: item["market_value"], reverse=True)

    mf = mutual_funds.portfolio_summary(conn, user_id, risk_category)
    broker_dist: dict[tuple[str, str], dict] = {}
    for item in brokerwise_stocks:
        key = (item.get("broker") or "Manual", item.get("broker_account_label") or "Manual")
        entry = broker_dist.setdefault(
            key,
            {"broker": key[0], "broker_account_label": key[1], "stock_invested": 0.0,
             "stock_market_value": 0.0, "mf_invested": 0.0, "mf_current_value": 0.0,
             "stock_holdings": 0, "mf_holdings": 0},
        )
        entry["stock_invested"] += item.get("invested") or 0.0
        entry["stock_market_value"] += item.get("market_value") or 0.0
        entry["stock_holdings"] += 1
    for fund in mf.get("funds", []):
        key = (fund.get("broker") or "Manual", fund.get("broker_account_label") or "Manual")
        entry = broker_dist.setdefault(
            key,
            {"broker": key[0], "broker_account_label": key[1], "stock_invested": 0.0,
             "stock_market_value": 0.0, "mf_invested": 0.0, "mf_current_value": 0.0,
             "stock_holdings": 0, "mf_holdings": 0},
        )
        entry["mf_invested"] += fund.get("invested_amount") or 0.0
        entry["mf_current_value"] += fund.get("current_value") or 0.0
        entry["mf_holdings"] += 1
    broker_distribution = []
    for entry in broker_dist.values():
        entry["stock_invested"] = round(entry["stock_invested"], 2)
        entry["stock_market_value"] = round(entry["stock_market_value"], 2)
        entry["mf_invested"] = round(entry["mf_invested"], 2)
        entry["mf_current_value"] = round(entry["mf_current_value"], 2)
        entry["total_invested"] = round(entry["stock_invested"] + entry["mf_invested"], 2)
        entry["total_current_value"] = round(entry["stock_market_value"] + entry["mf_current_value"], 2)
        broker_distribution.append(entry)
    broker_distribution.sort(key=lambda item: item["total_current_value"], reverse=True)

    summary = {
        "total_stock_invested": valued["summary"].get("total_invested"),
        "total_stock_market_value": valued["summary"].get("total_market_value"),
        "total_stock_unrealized_pnl": valued["summary"].get("unrealized_pnl"),
        "total_mf_invested": mf["summary"].get("total_invested"),
        "total_mf_current_value": mf["summary"].get("current_value"),
        "total_mf_unrealized_pnl": mf["summary"].get("unrealized_pnl"),
        "total_broker_investments_invested": round(
            (valued["summary"].get("total_invested") or 0) + (mf["summary"].get("total_invested") or 0), 2
        ),
        "total_broker_investments_current": round(
            (valued["summary"].get("total_market_value") or 0) + (mf["summary"].get("current_value") or 0), 2
        ),
        "stock_holding_rows": len(brokerwise_stocks),
        "consolidated_stock_count": len(consolidated_stocks),
        "mf_fund_count": mf.get("count", 0),
        "consolidated_mf_scheme_count": len(mf.get("consolidated_by_scheme", [])),
        "broker_count": len(broker_distribution),
    }
    return {
        "as_of": _now(),
        "brokers": list_brokers(conn),
        "summary": summary,
        "brokerwise_stocks": brokerwise_stocks,
        "consolidated_stocks": consolidated_stocks,
        "mutual_funds": mf,
        "broker_distribution": broker_distribution,
        "import_history": list_imports(conn, user_id, 20),
        "notes": [
            "Broker-wise holdings are stored separately by broker account and ISIN/symbol.",
            "The consolidated stock and scheme summaries are reporting views; they do not merge or overwrite the broker-wise records.",
            "Imported ICICI stock holdings use the statement price/value on the statement date; other broker holdings use live quotes when available and fall back to the statement value.",
            "Mutual fund XIRR may be computed from purchase dates or reported by the broker statement.",
        ],
    }
