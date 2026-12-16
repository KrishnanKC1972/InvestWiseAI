from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import get_current_user
from ..services.market_data import (
    get_benchmark_return,
    get_corporate_actions,
    get_history,
    get_indices,
    get_quote,
    provider_status,
)

router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("/quote/{symbol}")
def quote(symbol: str, exchange: str = Query("NSE", pattern="^(NSE|BSE|NSEI|INDEX)$"),
          user: dict = Depends(get_current_user)):
    return get_quote(symbol, "NSE" if exchange in {"NSEI", "INDEX"} else exchange)


@router.get("/history/{symbol}")
def history(
    symbol: str,
    period: str = Query("1y"),
    interval: str = Query("1d", pattern="^(1d|1wk|1mo)$"),
    user: dict = Depends(get_current_user),
):
    return get_history(symbol, period, interval)


@router.get("/actions/{symbol}")
def corporate_actions(
    symbol: str,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    user: dict = Depends(get_current_user),
):
    return get_corporate_actions(symbol, exchange)


@router.get("/indices")
def indices(user: dict = Depends(get_current_user)):
    return {"indices": get_indices()}


@router.get("/benchmark")
def benchmark(period: str = Query("1y"), user: dict = Depends(get_current_user)):
    return {"benchmark": get_benchmark_return(period)}


@router.get("/status")
def status(user: dict = Depends(get_current_user)):
    return provider_status()
