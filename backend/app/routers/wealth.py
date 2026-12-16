from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..services import wealth as wealth_service
from ..services import wealth_reports

router = APIRouter(prefix="/api/wealth", tags=["wealth management"])


@router.get("/health")
def financial_health(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    return wealth_service.build_financial_health(conn, user["id"])


@router.get("/snapshots")
def snapshots(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    items = wealth_service.list_snapshots(conn, user["id"])
    return {"snapshots": items, "count": len(items)}


@router.post("/snapshots", status_code=201)
def create_snapshot(
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    snapshot = wealth_service.create_snapshot(conn, user["id"])
    audit(conn, user["id"], "wealth.snapshot", f"net worth {snapshot['net_worth']:.0f}", request)
    return {"snapshot": snapshot, "snapshots": wealth_service.list_snapshots(conn, user["id"])}


@router.post("/ai-plan")
def ai_plan(
    request: Request,
    use_llm: bool = Query(True, description="Use the configured LLM when available"),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    result = wealth_service.build_ai_plan(conn, user["id"], use_llm=use_llm)
    audit(conn, user["id"], "wealth.ai_plan", result.get("provider") or "unknown", request)
    return result


@router.get("/report/excel")
def excel_report(
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    health = wealth_service.build_financial_health(conn, user["id"])
    content = wealth_reports.build_excel_report(health)
    filename = f"financial-plan-{datetime.now(timezone.utc).date().isoformat()}.xlsx"
    audit(conn, user["id"], "wealth.report_excel", filename, request)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/report/pdf")
def pdf_report(
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    health = wealth_service.build_financial_health(conn, user["id"])
    content = wealth_reports.build_pdf_report(health)
    filename = f"financial-plan-{datetime.now(timezone.utc).date().isoformat()}.pdf"
    audit(conn, user["id"], "wealth.report_pdf", filename, request)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
