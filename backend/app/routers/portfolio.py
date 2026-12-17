from __future__ import annotations

import sqlite3
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import BulkDeleteRequest, HoldingInput, HoldingUpdate, SellRequest, SymbolMapRequest
from ..services import symbol_mapping
from ..services.market_data import get_sector
from ..services.portfolio import parse_holdings_file, value_holdings

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])
MAX_IMPORT_BYTES = 5 * 1024 * 1024


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rows(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM holdings WHERE user_id=? ORDER BY symbol, COALESCE(broker,'Manual'), COALESCE(broker_account_label,'')",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _realized(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM realized_gains WHERE user_id=? ORDER BY sale_date DESC", (user_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def _portfolio_payload(conn: sqlite3.Connection, user_id: str) -> dict:
    holdings = _rows(conn, user_id)
    valued = value_holdings(holdings)
    realized = _realized(conn, user_id)
    realized_total = round(sum(r["realized_pnl"] for r in realized), 2)
    valued["realized_gains"] = realized
    valued["summary"]["realized_pnl"] = realized_total
    valued["summary"]["total_pnl"] = round(
        (valued["summary"]["unrealized_pnl"] or 0) + realized_total, 2
    )
    return valued


@router.get("")
def portfolio(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    return _portfolio_payload(conn, user["id"])


@router.post("/holdings", status_code=201)
def add_holding(
    payload: HoldingInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    existing = conn.execute(
        "SELECT id FROM holdings WHERE user_id=? AND symbol=? AND exchange=? AND COALESCE(broker,'Manual')='Manual'",
        (user["id"], payload.symbol, payload.exchange),
    ).fetchone()
    if existing:
        raise HTTPException(status_code=409, detail="This manual holding already exists; update it instead")
    holding_id = str(uuid.uuid4())
    now = _now()
    conn.execute(
        """INSERT INTO holdings
           (id,user_id,symbol,exchange,quantity,avg_price,purchase_date,sector,broker,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            holding_id, user["id"], payload.symbol, payload.exchange, payload.quantity,
            payload.avg_price, payload.purchase_date or date.today().isoformat(),
            payload.sector or get_sector(payload.symbol), "Manual", now, now,
        ),
    )
    conn.commit()
    audit(conn, user["id"], "holding.added", f"{payload.symbol}:{payload.exchange}", request)
    row = conn.execute("SELECT * FROM holdings WHERE id=?", (holding_id,)).fetchone()
    return dict(row)


@router.put("/holdings/{holding_id}")
def update_holding(
    holding_id: str,
    payload: HoldingUpdate,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    row = conn.execute(
        "SELECT * FROM holdings WHERE id=? AND user_id=?", (holding_id, user["id"])
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Holding not found")
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return dict(row)
    fields = []
    values = []
    for key, value in updates.items():
        if value is not None:
            fields.append(f"{key}=?")
            values.append(value)
    fields.append("updated_at=?")
    values.append(_now())
    values.extend([holding_id, user["id"]])
    conn.execute(
        f"UPDATE holdings SET {', '.join(fields)} WHERE id=? AND user_id=?", values
    )
    conn.commit()
    audit(conn, user["id"], "holding.updated", holding_id, request)
    return dict(conn.execute("SELECT * FROM holdings WHERE id=?", (holding_id,)).fetchone())


@router.post("/holdings/bulk-delete")
def bulk_delete_holdings(
    payload: BulkDeleteRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    unique_ids = list(dict.fromkeys(payload.ids))
    deleted = 0
    for start in range(0, len(unique_ids), 400):
        chunk = unique_ids[start:start + 400]
        placeholders = ",".join("?" for _ in chunk)
        cursor = conn.execute(
            f"DELETE FROM holdings WHERE user_id=? AND id IN ({placeholders})",
            [user["id"], *chunk],
        )
        deleted += cursor.rowcount
    conn.commit()
    audit(conn, user["id"], "holdings.bulk_deleted", f"deleted={deleted} requested={len(unique_ids)}", request)
    return {"deleted": deleted, "message": f"{deleted} holding(s) deleted"}


@router.delete("/holdings/{holding_id}")
def delete_holding(
    holding_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    row = conn.execute(
        "SELECT symbol FROM holdings WHERE id=? AND user_id=?", (holding_id, user["id"])
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Holding not found")
    conn.execute("DELETE FROM holdings WHERE id=? AND user_id=?", (holding_id, user["id"]))
    conn.commit()
    audit(conn, user["id"], "holding.deleted", row["symbol"], request)
    return {"message": "Holding removed"}


@router.post("/holdings/{holding_id}/sell")
def record_sale(
    holding_id: str,
    payload: SellRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    row = conn.execute(
        "SELECT * FROM holdings WHERE id=? AND user_id=?", (holding_id, user["id"])
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Holding not found")
    if payload.quantity > float(row["quantity"]) + 1e-9:
        raise HTTPException(status_code=400, detail="Sale quantity exceeds the holding")
    realized = round(payload.quantity * (payload.sale_price - float(row["avg_price"])), 2)
    gain_id = str(uuid.uuid4())
    now = _now()
    sale_date = payload.sale_date or date.today().isoformat()
    remaining = round(float(row["quantity"]) - payload.quantity, 6)
    conn.execute(
        """INSERT INTO realized_gains
           (id,user_id,symbol,exchange,quantity,avg_price,sale_price,realized_pnl,sale_date,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            gain_id, user["id"], row["symbol"], row["exchange"], payload.quantity,
            row["avg_price"], payload.sale_price, realized, sale_date, now,
        ),
    )
    if remaining <= 0:
        conn.execute("DELETE FROM holdings WHERE id=? AND user_id=?", (holding_id, user["id"]))
    else:
        conn.execute(
            "UPDATE holdings SET quantity=?, updated_at=? WHERE id=? AND user_id=?",
            (remaining, now, holding_id, user["id"]),
        )
    conn.commit()
    audit(conn, user["id"], "holding.sale_recorded", f"{row['symbol']} qty={payload.quantity}", request)
    return {
        "realized_gain": {
            "id": gain_id, "symbol": row["symbol"], "quantity": payload.quantity,
            "avg_price": row["avg_price"], "sale_price": payload.sale_price,
            "realized_pnl": realized, "sale_date": sale_date,
        },
        "remaining_quantity": max(0, remaining),
        "note": "This records a user-confirmed sale. The application does not execute trades.",
    }


@router.get("/symbol-mappings")
def symbol_mappings(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    mappings = symbol_mapping.list_equity_mappings(conn, user["id"])
    return {"mappings": mappings, "count": len(mappings)}


@router.post("/symbol-map")
def map_symbol(
    payload: SymbolMapRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        result = symbol_mapping.save_equity_mapping(
            conn, user["id"], payload.source_symbol, payload.canonical_symbol, payload.canonical_label
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(
        conn, user["id"], "holding.symbol_mapped",
        f"{result['source_symbol']}->{result['canonical_symbol']}", request,
    )
    message = (
        f"{result['source_symbol']} mapping removed."
        if result.get("removed")
        else f"{result['source_symbol']} now maps to {result['canonical_symbol']}. Duplicate holdings are merged across brokers."
    )
    return {"message": message, **result}


@router.get("/realized")
def realized_gains(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    items = _realized(conn, user["id"])
    return {"items": items, "total_realized_pnl": round(sum(i["realized_pnl"] for i in items), 2)}


@router.post("/import")
async def import_holdings(
    request: Request,
    file: UploadFile = File(...),
    replace_existing: bool = Form(True),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    content = await file.read()
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 5 MB limit")
    try:
        parsed = parse_holdings_file(file.filename or "holdings.csv", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    created, merged, updated = 0, 0, 0
    now = _now()
    for item in parsed.items:
        existing = conn.execute(
            "SELECT * FROM holdings WHERE user_id=? AND symbol=? AND exchange=? AND COALESCE(broker,'Manual')='Manual'",
            (user["id"], item["symbol"], item["exchange"]),
        ).fetchone()
        if existing:
            if replace_existing:
                conn.execute(
                    """UPDATE holdings SET quantity=?, avg_price=?,
                       purchase_date=COALESCE(?, purchase_date),
                       sector=COALESCE(?, sector), updated_at=? WHERE id=?""",
                    (
                        item["quantity"], item["avg_price"], item.get("purchase_date"),
                        item.get("sector"), now, existing["id"],
                    ),
                )
                updated += 1
            else:
                old_qty = float(existing["quantity"])
                new_qty = old_qty + item["quantity"]
                weighted = (
                    old_qty * float(existing["avg_price"])
                    + item["quantity"] * item["avg_price"]
                ) / new_qty
                conn.execute(
                    "UPDATE holdings SET quantity=?, avg_price=?, updated_at=? WHERE id=?",
                    (round(new_qty, 6), round(weighted, 4), now, existing["id"]),
                )
                merged += 1
        else:
            conn.execute(
                """INSERT INTO holdings
                   (id,user_id,symbol,exchange,quantity,avg_price,purchase_date,sector,broker,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), user["id"], item["symbol"], item["exchange"],
                    item["quantity"], item["avg_price"], item["purchase_date"],
                    item["sector"] or get_sector(item["symbol"]), "Manual", now, now,
                ),
            )
            created += 1
    conn.commit()
    audit(
        conn, user["id"], "holdings.imported",
        f"created={created} updated={updated} merged={merged} skipped={parsed.skipped} "
        f"sheet={parsed.sheet} replace={replace_existing}", request,
    )
    payload = _portfolio_payload(conn, user["id"])
    payload["import_summary"] = {
        "created": created,
        "updated": updated,
        "merged": merged,
        "skipped": parsed.skipped,
        "sheet": parsed.sheet,
        "mode": "replace" if replace_existing else "merge",
        "warnings": parsed.warnings,
    }
    return payload
