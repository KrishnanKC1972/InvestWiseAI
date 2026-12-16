# 16 — Current State Update (Render, LangSmith, Password Reset & UI Changes)

This update reflects the implementation state after the latest product and deployment changes. It supplements the earlier architecture documents where they describe the local-only prototype.

## Deployment

- Production is a **Render web service** built from GitHub `main` with auto-deploy.
- Build: `pip install -r backend/requirements.txt && cd frontend && npm install && npm run build`
- Start: `uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`
- Health check: `GET /api/health`
- Live URL: https://investwise-ai-v0rp.onrender.com
- FastAPI serves the built React SPA through `SPAStaticFiles`; local development still uses Uvicorn + Vite dev proxy.
- Render environment variables hold secrets (`SECRET_KEY`, SMTP, LangSmith, LLM keys). The free instance disk is ephemeral: SQLite, ChromaDB, reports/statements and caches reset on redeploy/restart; persistent disk/PostgreSQL + Redis remain roadmap items.

## Observability & Evaluation (LangSmith)

- `backend/app/services/observability.py` provides a cached LangSmith client and `trace_run()` helper; it is a safe no-op without an API key.
- Traces cover:
  - `advisory.answer_question` parent chain
  - `advisory.node.guard`, `plan`, `tools`, `compose`
  - `tool.<name>` for all 19 user-scoped tools
  - `llm.generate` for provider attempts/fallback
  - `rag.retrieve` and `rag.ask` for AgenticRAG
- `backend/evaluation/run_eval.py` syncs the golden dataset to LangSmith (`investwise-golden-evaluation`) and logs timestamped experiment projects with per-case `golden_pass` and `assertion_accuracy` feedback.
- Golden dataset: **31 LangSmith examples** (29 curated cases + 2 hallucination scenarios) containing **62 deterministic labeled assertions**. Details: `docs/LangSmith_Observability_Evaluation.md`.
- `/api/system/status` exposes LangSmith enabled/project/traces/evaluation metadata.

## Authentication & Password Reset

- New table: `password_reset_tokens` (user_id, SHA-256 token hash, expiry, used_at, created_at).
- Endpoints:
  - `POST /api/auth/forgot-password` — generates a single-use token, invalidates prior tokens, emails a reset link via SMTP; in non-production returns a development reset link; in production without SMTP returns HTTP 503.
  - `POST /api/auth/reset-password` — validates token/expiry/single-use, updates PBKDF2 password hash and invalidates tokens.
- Frontend `LoginPage` adds Forgot password and `/reset-password?token=...` flows.
- SMTP configuration: `APP_BASE_URL`, `PASSWORD_RESET_EXPIRE_MINUTES`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS`, `SMTP_USE_SSL`.

## Navigation & Page Changes

Current sidebar order and labels:

1. **Financial Health** (`/wealth`) — first page; consolidated net worth, 10 ratios, **Overall Summary / Common Opinion & Recommendation**, priority actions, snapshots, PDF/Excel, and inline **Update risk profile** modal.
2. **Portfolio Import** (`/broker-import`) — renamed from Broker Import.
3. **Equity Portfolio** (`/dashboard`) — renamed from Dashboard; the initial Investor cockpit hero was removed; Risk profile/Tolerance/Capacity moved to Financial Health; **Add a holding** and **Realised gains** moved here from the removed Portfolio page.
4. **Mutual Funds Portfolio** (`/mutual-funds`) — renamed from Mutual Funds.
5. **Consolidated Portfolio** (`/broker-portfolio`)
6. **Properties** (`/properties`)
7. **Other Assets** (`/assets`)
8. **Loans** (`/loans`)
9. **Retirement Planning** (`/retirement`) — renamed from Retirement.
10. **Long-Term 30** (`/long-term`)
11. **Advisory Chat** (`/chat`)
12. **Risk Profile** (`/profile`)
13. **Schemes** (`/schemes`)
14. **Architecture** (`/architecture`)

The standalone **Portfolio** page (`/portfolio`, `PortfolioPage.tsx`) has been removed; links now point to Equity Portfolio/Dashboard (`/dashboard`). Bulk CSV/Zerodha import remains on Equity Portfolio/Dashboard flows; broker-statement import is under Portfolio Import.

## Frontend Architecture Inventory Updates

- `WealthPage.tsx` now owns Financial Health first-screen content and inline risk-profile editing.
- `DashboardPage.tsx` (UI name: Equity Portfolio) contains KPIs, charts, filters, news, indicators, schemes, manual holding entry and realised gains.
- `BrokerImportPage.tsx` is labeled Portfolio Import.
- `MutualFundsPage.tsx` is labeled Mutual Funds Portfolio.
- `RetirementPage.tsx` is labeled Retirement Planning.
- `LoginPage.tsx` includes forgot/reset password modes.
- `ArchitecturePage.tsx` reflects the latest deployment, pages, observability, evaluation and data model.

## Testing

- Backend: **93 pytest tests pass** (including password-reset flow and LangSmith-safe paths).
- Golden evaluation: **62/62 deterministic assertions pass** (31 cases) and LangSmith experiment sync succeeds when configured.
- Frontend: TypeScript + Vite production build passes.
