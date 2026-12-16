from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import db_dependency
from ..deps import get_current_user
from ..services.dashboard import build_dashboard

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    payload = build_dashboard(conn, user["id"])
    payload["investor"]["name"] = user["name"]
    return payload
