from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import BrokerImportCommit
from ..services import broker_portfolio as broker_service
from ..services.broker_parsers import MAX_UPLOAD_BYTES, SUPPORTED_EXTENSIONS

router = APIRouter(tags=["multi-broker portfolio"])


@router.get("/api/brokers")
def brokers(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    return {"brokers": broker_service.list_brokers(conn)}


@router.get("/api/broker-accounts")
def broker_accounts(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    rows = conn.execute(
        "SELECT id, broker_code, broker_name, account_label, account_identifier_masked, created_at FROM broker_accounts WHERE user_id=? ORDER BY broker_name, account_label",
        (user["id"],),
    ).fetchall()
    return {"accounts": [dict(row) for row in rows]}


@router.post("/api/broker-imports/preview")
async def preview_import(
    broker: str = Form(...),
    investment_type: str = Form("both"),
    statement_date: str | None = Form(None),
    broker_account_label: str = Form("Primary"),
    broker_account_identifier: str | None = Form(None),
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    filename = file.filename or "statement"
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Upload a CSV, Excel, TXT or PDF statement")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit")
    try:
        return broker_service.preview_import(
            conn, user["id"],
            broker_code=broker, investment_type=investment_type, filename=filename,
            content=content, statement_date=statement_date,
            broker_account_label=broker_account_label,
            broker_account_identifier=broker_account_identifier,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/broker-imports/commit")
def commit_import(
    payload: BrokerImportCommit,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        result = broker_service.commit_import(conn, user["id"], payload.model_dump())
    except broker_service.DuplicateImportError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(
        conn, user["id"], "broker_import.committed",
        f"{result['broker']['name']} {result['investment_type']} import={result['import_id']} "
        f"new={result['summary']['new_holdings']} updated={result['summary']['existing_holdings']}",
        request,
    )
    return result


@router.get("/api/broker-imports/history")
def import_history(
    limit: int = Query(50, ge=1, le=200),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    items = broker_service.list_imports(conn, user["id"], limit)
    return {"imports": items, "count": len(items)}


@router.get("/api/broker-imports/transactions")
def transactions(
    limit: int = Query(200, ge=1, le=1000),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    rows = conn.execute(
        "SELECT * FROM portfolio_transactions WHERE user_id=? ORDER BY transaction_date DESC, created_at DESC LIMIT ?",
        (user["id"], limit),
    ).fetchall()
    return {"transactions": [dict(row) for row in rows], "count": len(rows)}


@router.get("/api/broker-imports/{import_id}/original")
def download_original_statement(
    import_id: str,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    path, filename = broker_service.original_statement_file(conn, user["id"], import_id)
    if not path:
        raise HTTPException(status_code=404, detail="Original statement file not found")
    return FileResponse(path, filename=filename or path.name, media_type="application/octet-stream")


@router.get("/api/broker-imports/{import_id}")
def import_detail(
    import_id: str,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    item = broker_service.get_import(conn, user["id"], import_id)
    if not item:
        raise HTTPException(status_code=404, detail="Import not found")
    return item


@router.get("/api/broker-portfolio")
def consolidated_portfolio(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    return broker_service.get_consolidated_portfolio(conn, user["id"])
