"""Manual broker-symbol mapping for listed equities.

Broker exports sometimes use internal short codes (for example ADAPOR, AXIBAN or
CANBAN). A user can map a broker symbol to the standard exchange symbol; the
mapping is stored per user and applied when holdings are grouped for valuation,
analysis and financial indicators. Future imports using the same broker symbol
inherit the mapping automatically.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone

from .market_data import get_sector

_ASSET_KIND = "equity"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalise_symbol(value: str) -> str:
    symbol = str(value or "").strip().upper().replace(" ", "")
    if symbol.endswith(".NS") or symbol.endswith(".BO"):
        symbol = symbol[:-3]
    if not re.fullmatch(r"[A-Z0-9&_.-]{1,30}", symbol):
        raise ValueError("Symbol must contain only letters, digits and & _ . -")
    return symbol


def list_equity_mappings(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT source_key, canonical_key, canonical_label, created_at, updated_at "
        "FROM symbol_mappings WHERE user_id=? AND asset_kind=? ORDER BY source_key",
        (user_id, _ASSET_KIND),
    ).fetchall()
    return [dict(row) for row in rows]


def get_equity_mapping_dict(conn: sqlite3.Connection, user_id: str) -> dict[str, str]:
    return {
        row["source_key"]: row["canonical_key"]
        for row in conn.execute(
            "SELECT source_key, canonical_key FROM symbol_mappings WHERE user_id=? AND asset_kind=?",
            (user_id, _ASSET_KIND),
        ).fetchall()
    }


def save_equity_mapping(
    conn: sqlite3.Connection,
    user_id: str,
    source_symbol: str,
    canonical_symbol: str,
    canonical_label: str | None = None,
) -> dict:
    source = normalise_symbol(source_symbol)
    canonical = normalise_symbol(canonical_symbol)
    now = _now()
    if source == canonical:
        conn.execute(
            "DELETE FROM symbol_mappings WHERE user_id=? AND asset_kind=? AND source_key=?",
            (user_id, _ASSET_KIND, source),
        )
        conn.commit()
        return {"source_symbol": source, "canonical_symbol": canonical, "removed": True}
    existing = conn.execute(
        "SELECT id FROM symbol_mappings WHERE user_id=? AND asset_kind=? AND source_key=?",
        (user_id, _ASSET_KIND, source),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE symbol_mappings SET canonical_key=?, canonical_label=COALESCE(?, canonical_label), updated_at=? "
            "WHERE user_id=? AND asset_kind=? AND source_key=?",
            (canonical, canonical_label, now, user_id, _ASSET_KIND, source),
        )
    else:
        conn.execute(
            """INSERT INTO symbol_mappings
               (user_id, asset_kind, source_key, canonical_key, canonical_label, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?)""",
            (user_id, _ASSET_KIND, source, canonical, canonical_label, now, now),
        )
    matched_rows = conn.execute(
        "SELECT COUNT(*) FROM holdings WHERE user_id=? AND UPPER(symbol)=?",
        (user_id, source),
    ).fetchone()[0]
    conn.commit()
    return {
        "source_symbol": source,
        "canonical_symbol": canonical,
        "matched_holdings": matched_rows,
        "removed": False,
    }


def apply_equity_mappings_to_holdings(holdings: list[dict], mappings: dict[str, str]) -> list[dict]:
    mapped: list[dict] = []
    canonical_sectors: dict[str, str] = {}
    for holding in holdings:
        original = str(holding.get("symbol") or "").upper()
        canonical = mappings.get(original, original)
        sector = str(holding.get("sector") or "").strip()
        if sector and canonical not in canonical_sectors:
            canonical_sectors[canonical] = sector
    for holding in holdings:
        item = dict(holding)
        original = str(item.get("symbol") or "").upper()
        canonical = mappings.get(original, original)
        item["source_symbol"] = original
        item["symbol"] = canonical
        # Keep a sector if either broker row (or the canonical holding) has one.
        if not str(item.get("sector") or "").strip() and canonical in canonical_sectors:
            item["sector"] = canonical_sectors[canonical]
        mapped.append(item)
    return mapped