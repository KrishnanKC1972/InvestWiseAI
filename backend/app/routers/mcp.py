from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Body, Depends, Response

from ..db import db_dependency
from ..deps import get_current_user
from ..services import mcp as mcp_service

router = APIRouter(prefix="/api/mcp", tags=["Model Context Protocol"])


@router.get("")
def mcp_info(user: dict = Depends(get_current_user)):
    return mcp_service.server_info()


@router.post("")
async def mcp_rpc(
    payload: dict = Body(...),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if "id" not in payload and str(payload.get("method") or "").startswith("notifications/"):
        return Response(status_code=202)
    return mcp_service.handle_request(conn, user["id"], payload)
