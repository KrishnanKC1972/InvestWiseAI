from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import get_current_user
from ..services.admin_dashboard import build_admin_dashboard

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/dashboard")
def admin_dashboard(
    refresh: bool = Query(False, description="Re-run evaluation and refresh LangSmith metadata"),
    user: dict = Depends(get_current_user),
):
    return build_admin_dashboard(refresh=refresh)
