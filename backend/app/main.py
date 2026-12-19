from __future__ import annotations

import logging
import os
import sys
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import DISCLAIMER, PROJECT_DIR, settings
from .db import get_db, init_db
from .runtime import runtime_info
from .seed import seed_demo

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("investwise")

from .routers import (  # noqa: E402
    admin,
    analysis,
    assets,
    auth,
    broker_portfolio,
    chat,
    dashboard,
    insurance,
    loans,
    long_term,
    market,
    mcp,
    mutual_funds,
    news,
    portfolio,
    profile,
    properties,
    reports,
    retirement,
    schemes,
    system,
    ulip,
    wealth,
)

RATE_LOCK = threading.Lock()
RATE_BUCKETS: dict[str, deque] = defaultdict(deque)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with get_db() as conn:
        seed_demo(conn)
    if settings.secret_key_is_weak:
        logger.warning(
            "SECRET_KEY is weak or a placeholder. Generate a random 32+ character key before deployment."
        )
    if settings.environment == "production" and settings.seed_demo:
        logger.warning("SEED_DEMO is enabled in production. Disable the demo account before go-live.")
    runtime = runtime_info()
    project_venv = (PROJECT_DIR / ".venv" / "Scripts" / "python.exe").resolve()
    allow_non_default = os.getenv("ALLOW_NON_DEFAULT_ENV", "").strip().lower() in {
        "1", "true", "yes", "on"
    }
    try:
        current_executable = Path(sys.executable).resolve()
    except OSError:
        current_executable = Path(sys.executable)
    if project_venv.exists() and current_executable != project_venv and not allow_non_default:
        logger.warning(
            "Running from %s instead of the supported project environment %s (Python 3.14). "
            "The app will continue because required packages are present, but the supported setup is "
            "backend\\run_api.ps1 or .\\start.ps1. Using another venv may serve different package versions.",
            current_executable,
            project_venv,
        )
    if runtime["missing_core"]:
        logger.error(
            "Backend is running without core packages %s.\n"
            "Interpreter: %s (Python %s). Live market/fundamental data will fail.\n"
            "Start the backend with the project .venv, for example: backend\\run_api.ps1",
            ", ".join(runtime["missing_core"]),
            runtime["executable"],
            runtime["python"],
        )
    live_providers = (
        settings.market_provider in {"auto", "yfinance"}
        or settings.fundamentals_provider in {"auto", "yfinance"}
    )
    allow_missing = os.getenv("ALLOW_MISSING_DEPENDENCIES", "").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if (
        live_providers
        and "yfinance" in runtime["missing_core"]
        and not settings.alpha_vantage_api_key
        and not allow_missing
    ):
        message = (
            "Refusing to serve misleading research labels: yfinance is not installed in "
            f"{runtime['executable']} (Python {runtime['python']}). "
            "Start the backend with the project .venv (Python 3.14), for example "
            "backend\\run_api.ps1. Set ALLOW_MISSING_DEPENDENCIES=true only if you are "
            "intentionally using another provider."
        )
        logger.critical(message)
        raise RuntimeError(message)
    if settings.llm_provider == "none" and settings.llm_primary_provider == "none":
        logger.info("No LLM provider configured; advisory answers use grounded deterministic composition.")
    else:
        from .agents.llm import available_providers

        llm_state = available_providers()
        if llm_state["configured"]:
            logger.info(
                "LLM chain=%s fallback=%s",
                ",".join(llm_state["chain"]),
                llm_state["fallback_enabled"],
            )
        else:
            logger.warning(
                "LLM providers are configured (%s) but none has an API key; "
                "answers will use deterministic composition.",
                ",".join(llm_state["chain"]) or "none",
            )
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "Real-Time Investment Advisory & Portfolio Intelligence System. "
        "Research classifications only; no trade execution."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_rate_limit_and_trace(request: Request, call_next):
    path = request.url.path
    client = request.client.host if request.client else "unknown"
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    started = time.perf_counter()
    if path.startswith("/api/"):
        now = time.time()
        with RATE_LOCK:
            bucket = RATE_BUCKETS[client]
            while bucket and now - bucket[0] > 60:
                bucket.popleft()
            if len(bucket) >= settings.rate_limit_per_minute:
                logger.warning("rate_limited request_id=%s client=%s path=%s", request_id, client, path)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please retry shortly."},
                )
            bucket.append(now)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request_failed request_id=%s client=%s path=%s", request_id, client, path)
        raise
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    if path.startswith("/api/"):
        logger.info(
            "request request_id=%s client=%s method=%s path=%s status=%s duration_ms=%.1f",
            request_id, client, request.method, path, response.status_code, elapsed_ms,
        )
    return response


app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(portfolio.router)
app.include_router(market.router)
app.include_router(analysis.router)
app.include_router(news.router)
app.include_router(reports.router)
app.include_router(schemes.router)
app.include_router(dashboard.router)
app.include_router(chat.router)
app.include_router(system.router)
app.include_router(ulip.router)
app.include_router(long_term.router)
app.include_router(mutual_funds.router)
app.include_router(assets.router)
app.include_router(insurance.router)
app.include_router(loans.router)
app.include_router(retirement.router)
app.include_router(wealth.router)
app.include_router(properties.router)
app.include_router(broker_portfolio.router)
app.include_router(mcp.router)
app.include_router(admin.router)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "disclaimer": DISCLAIMER,
    }


@app.get("/api/meta")
def meta():
    # Never return demo credentials from a public endpoint. Credentials are documented
    # only in the README and are disabled in production.
    return {
        "app": settings.app_name,
        "version": "1.0.0",
        "disclaimer": DISCLAIMER,
        "trade_execution": False,
        "demo_seeded": bool(settings.seed_demo and settings.environment != "production"),
    }


class SPAStaticFiles(StaticFiles):
    """Serve the Vite build and fall back to index.html for client-side routes."""

    async def get_response(self, path: str, scope):
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and "." not in Path(path).name:
                response = await super().get_response("index.html", scope)
            else:
                raise
        if Path(path).name in {"", "index.html"}:
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response


DIST = PROJECT_DIR / "frontend" / "dist"
if DIST.exists():
    app.mount("/", SPAStaticFiles(directory=str(DIST), html=True), name="frontend")
else:
    @app.get("/")
    def root():
        return {
            "message": f"{settings.app_name} API is running.",
            "docs": "/docs",
            "frontend": "Run the Vite app in frontend/ or build it to frontend/dist.",
        }
