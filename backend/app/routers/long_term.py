from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import get_current_user
from ..services.long_term import build_screen
from ..services.long_term_funds import build_mutual_fund_screen
from ..services.long_term_industry import build_industry_outlook

router = APIRouter(prefix="/api/long-term", tags=["long-term"])


@router.get("")
def long_term_screen(
    refresh: bool = Query(False, description="Force a fresh provider refresh"),
    user: dict = Depends(get_current_user),
):
    return build_screen(force=refresh)


@router.post("/refresh")
def refresh_long_term(user: dict = Depends(get_current_user)):
    return build_screen(force=True)


@router.get("/mutual-funds")
def long_term_mutual_funds(
    refresh: bool = Query(False, description="Force a fresh MFAPI refresh"),
    user: dict = Depends(get_current_user),
):
    return build_mutual_fund_screen(force=refresh)


@router.post("/mutual-funds/refresh")
def refresh_long_term_mutual_funds(user: dict = Depends(get_current_user)):
    return build_mutual_fund_screen(force=True)


@router.get("/industry-outlook")
def long_term_industry_outlook(
    refresh: bool = Query(False, description="Force a fresh provider refresh"),
    user: dict = Depends(get_current_user),
):
    return build_industry_outlook(force=refresh)


@router.post("/industry-outlook/refresh")
def refresh_long_term_industry_outlook(user: dict = Depends(get_current_user)):
    return build_industry_outlook(force=True)
